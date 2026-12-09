"""Embedding profile persistence, owner isolation, event selection, and API parity."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from http.server import ThreadingHTTPServer

from rmm_embeddings import (EmbeddingError, EmbeddingStore, default_profile, embedding_api, profile_config,
                             plugin_request, result_payload, validate_limits, encode_continuation_token,
                             decode_continuation_token, plugin_command, DEFAULT_LIMITS, HARD_CEILINGS)
import rmm_embeddings as _rmm_embeddings_mod
from rmm_tools import tool_embedding_profiles, tool_run_embeddings, tool_embedding_results, OPENAI_TOOLS
from rmm_cli import RmmApiClient, build_parser
from server_rmm import RMMHandler
from workspace_service import WorkspaceService, WorkspaceRequestHandler

CONFIG = json.loads((Path(__file__).resolve().parents[1] / "examples/embedding-profile.json").read_text())


def output_event(event_id=4, has_more=False, continuation_token=None, command=None, progress=None):
    """Return one embedding output fixture, independent of unrelated events."""
    body = {
        "model": CONFIG["model"]["repo"], "revision": CONFIG["model"]["revision"],
        "results": [{"path": "C:\\Lab\\a.txt", "embedding": [0.6, 0.8]},
                    {"path": "C:\\Lab\\missing.txt", "error": "not found", "embedding": None}],
    }
    if has_more:
        body["has_more"] = True
    if continuation_token is not None:
        body["continuation_token"] = continuation_token
    if progress is not None:
        body["progress"] = progress
    event = {"id": event_id, "type": "output", "body": json.dumps(body)}
    if command is not None:
        event["command"] = command
    return event


class EmbeddingValidationTests(unittest.TestCase):
    """Reject invalid model contracts, credential fields, and oversized requests."""

    def test_defaults_report_missing_or_invalid_repository_configuration(self):
        """A bad packaged preset returns a server error rather than hidden fallback values."""
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "preset.json"
            with patch("rmm_embeddings.DEFAULT_PROFILE_PATH", path):
                for contents in (None, "not JSON", '{"model": {}}'):
                    if contents is not None:
                        path.write_text(contents, encoding="utf-8")
                    self.assertEqual(embedding_api(None, "GET", ["embeddings", "defaults"]),
                                     (500, {"error": "default_embedding_profile_unavailable"}))
                path.write_text(json.dumps(CONFIG), encoding="utf-8")
                self.assertEqual(embedding_api(None, "GET", ["embeddings", "defaults"]),
                                 (200, {"config": profile_config(CONFIG)}))
                self.assertEqual(embedding_api(None, "POST", ["embeddings", "defaults"])[0], 405)

    def test_profile_round_trip_and_agent_environment_preference(self):
        config = profile_config(CONFIG)
        self.assertEqual(config["model"], CONFIG["model"])
        config["auth"]["method"] = "env"
        request = plugin_request(config, ["C:\\Lab\\a.txt"])
        self.assertEqual(json.loads(request["input"])["auth"], {"method": "env"})
        self.assertLessEqual(len(request["input"].encode()), 4096)

    def test_rejects_secrets_unknown_fields_paths_and_nonfinite_values(self):
        mutations = [
            lambda c: c.update(token="secret"),
            lambda c: c["auth"].update(token="secret"),
            lambda c: c.update(workspace_id="bob"),
            lambda c: c["model"].update(onnx_file="../model.onnx"),
            lambda c: c["model"].update(revision="main"),
            lambda c: c["model"].update(input_names=["x", "x"]),
            lambda c: c.update(max_tokens=True),
            lambda c: c["auth"].update(method="token"),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                config = copy.deepcopy(CONFIG); mutate(config)
                with self.assertRaises(EmbeddingError):
                    profile_config(config)
        event = output_event(); data = json.loads(event["body"])
        data["results"][0]["embedding"] = [float("nan")]
        event["body"] = json.dumps(data)
        with self.assertRaises(EmbeddingError):
            result_payload(event)
        data["results"][0]["embedding"] = [10 ** 400]
        event["body"] = json.dumps(data)
        with self.assertRaises(EmbeddingError):
            result_payload(event)

    def test_accepts_enumeration_failures_alongside_embeddings(self):
        """Directory enumeration may add per-path error rows to embedded files."""
        event = output_event()
        data = json.loads(event["body"])
        max_docs = HARD_CEILINGS["max_documents"]
        data["results"] = [{"path": f"C:\\Lab\\f{i}.txt", "embedding": [0.6, 0.8]} for i in range(max_docs)]
        data["results"] += [{"path": f"C:\\Lab\\d{i}", "error": "directory contains no supported documents"}
                            for i in range(4)]
        event["body"] = json.dumps(data)
        self.assertEqual(len(result_payload(event)["results"]), max_docs + 4)
        data["results"].append({"path": "C:\\Lab\\extra.txt", "embedding": [0.6, 0.8]})
        event["body"] = json.dumps(data)
        with self.assertRaisesRegex(EmbeddingError, "too many embedded"):
            result_payload(event)

    def test_copy_documents_profile_and_result_fields(self):
        """Local copying is an explicit profile switch with dedicated result fields."""
        config = copy.deepcopy(CONFIG)
        config["copy_documents"] = True
        request = plugin_request(profile_config(config), ["C:\\Lab\\a.txt"])
        self.assertIs(json.loads(request["input"])["copy_documents"], True)
        event = output_event()
        data = json.loads(event["body"])
        data["copy_directory"] = "C:\\Windows\\Temp\\rmm-embeddings-x"
        data["results"][0]["copied_to"] = "C:\\Windows\\Temp\\rmm-embeddings-x\\sensitive\\a.txt"
        event["body"] = json.dumps(data)
        value = result_payload(event)
        self.assertEqual(value["copy_directory"], "C:\\Windows\\Temp\\rmm-embeddings-x")
        data["results"][1]["copied_to"] = "C:\\Windows\\Temp\\rmm-embeddings-x\\a.txt"
        event["body"] = json.dumps(data)
        with self.assertRaisesRegex(EmbeddingError, "failed document"):
            result_payload(event)
        config["copy_documents"] = "yes"
        with self.assertRaises(EmbeddingError):
            profile_config(config)

    def test_result_progress_is_bounded_and_monotonic(self):
        progress = {
            "phase": "embedding",
            "enumerated_files": 4,
            "processed_files": 2,
            "copied_files": 1,
            "current_path": r"C:\Lab\next.txt",
        }
        event = output_event(has_more=True, continuation_token=encode_continuation_token([r"C:\Lab"], 1),
                             progress=progress)
        self.assertEqual(result_payload(event)["progress"]["processed_files"], 2)
        for mutation in (
            lambda p: p.update(phase="waiting"),
            lambda p: p.update(enumerated_files=-1),
            lambda p: p.update(processed_files=5),
            lambda p: p.update(copied_files=3),
        ):
            with self.subTest(mutation=mutation):
                event = output_event(has_more=True, continuation_token=encode_continuation_token([r"C:\Lab"], 1),
                                     progress=progress)
                data = json.loads(event["body"])
                mutation(data["progress"])
                event["body"] = json.dumps(data)
                with self.assertRaisesRegex(EmbeddingError, "progress"):
                    result_payload(event)
        terminal = output_event(progress={**progress, "phase": "complete"})
        self.assertEqual(result_payload(terminal)["progress"]["phase"], "complete")
        with self.assertRaisesRegex(EmbeddingError, "progress phase"):
            result_payload(output_event(has_more=True, continuation_token=encode_continuation_token([r"C:\Lab"], 1),
                                        progress={**progress, "phase": "complete"}))

    def test_copy_filters_select_labels_and_threshold(self):
        """Copies stay on documents matching the selected label names."""
        config = copy.deepcopy(CONFIG)
        config["copy_documents"] = True
        names = [label["name"] for label in config["labels"]]
        config["copy_labels"] = names
        config["copy_threshold"] = 0.4
        request = plugin_request(profile_config(config), ["C:\\Lab\\a.txt"])
        payload = json.loads(request["input"])
        self.assertEqual(payload["copy_labels"], names)
        self.assertEqual(payload["copy_threshold"], 0.4)

        config = copy.deepcopy(CONFIG)
        config["copy_documents"] = True
        config["copy_labels"] = ["absent"]
        with self.assertRaisesRegex(EmbeddingError, "defined label"):
            profile_config(config)

        config = copy.deepcopy(CONFIG)
        config["copy_documents"] = False
        config["copy_labels"] = names
        with self.assertRaisesRegex(EmbeddingError, "require copy_documents"):
            profile_config(config)

        config = copy.deepcopy(CONFIG)
        config["copy_documents"] = True
        config["copy_threshold"] = 1.5
        with self.assertRaisesRegex(EmbeddingError, "between 0 and 1"):
            profile_config(config)

    def test_utf8_byte_limit_and_empty_batches(self):
        with self.assertRaisesRegex(EmbeddingError, "4096 bytes"):
            plugin_request(CONFIG, ["C:\\" + "é" * 400 + str(i) for i in range(5)])
        for docs in ([], ["a"] * (DEFAULT_LIMITS["max_documents"] + 1), "a"):
            with self.assertRaises(EmbeddingError):
                plugin_request(CONFIG, docs)

    def test_profiles_and_results_survive_reopen_and_delete(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "embeddings.db"
            store = EmbeddingStore(path)
            self.assertEqual(embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})[0], 200)
            status, saved = embedding_api(store, "POST", ["embeddings", "results"], {"session_ref": "abc", "event_id": 4}, event=lambda ref, eid: ("abc-full", output_event(eid)))
            self.assertEqual(status, 200)
            name = saved["record"]["name"]
            store.close(); store = EmbeddingStore(path)
            self.assertEqual(store.get("profiles", "strategy")["config"]["model"], CONFIG["model"])
            self.assertEqual(store.get("results", name)["event_id"], 4)
            self.assertNotIn("result", store.get("results")[0])
            self.assertTrue(store.delete("results", name)); self.assertFalse(store.delete("results", name))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            for suffix in ("-wal", "-shm"):
                self.assertEqual(Path(str(path) + suffix).stat().st_mode & 0o777, 0o600)
            store.close()

    def test_existing_run_tables_gain_progress_without_losing_rows(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "embeddings.db"
            db = sqlite3.connect(path)
            db.execute("""CREATE TABLE embedding_runs (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                profile TEXT NOT NULL,
                request TEXT NOT NULL,
                expected_command TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                batch_count INTEGER NOT NULL DEFAULT 0,
                event_ids TEXT NOT NULL DEFAULT '[]',
                document_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                copied_count INTEGER NOT NULL DEFAULT 0,
                copy_directories TEXT NOT NULL DEFAULT '[]',
                error TEXT
            )""")
            db.execute(
                "INSERT INTO embedding_runs "
                "(id,session_id,profile,request,expected_command,state,created_at,updated_at) "
                "VALUES('old','s1','strategy','{}','cmd','succeeded','now','now')"
            )
            db.commit()
            db.close()
            store = EmbeddingStore(path)
            self.addCleanup(store.close)
            run = store.get_run("old")
            self.assertEqual(run["status"], "succeeded")
            self.assertEqual(run["progress"], {})


class EmbeddingWorkspaceTests(unittest.TestCase):
    """Exercise real local HTTP routing, authentication, and storage ownership."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = WorkspaceService("http://unused.invalid", "alice", "upstream-secret", self.temp.name, local_token="local-secret")
        self.service.store.sync_sessions([{"id": "alice-session", "hostname": "lab", "agent_type": "go", "capabilities": ["pe"]}])
        self.service.store.apply_event("alice-session", output_event())
        self.service.store.apply_event("alice-session", {"id": 5, "type": "output", "body": "unrelated command"})
        handler = type("EmbeddingTestHandler", (WorkspaceRequestHandler,), {"service": self.service})
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True); self.thread.start()
        self.client = RmmApiClient(f"http://127.0.0.1:{self.http.server_port}", "local-secret")

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        self.service.pivots.stop_all(); self.service.store.close(); self.temp.cleanup()

    def test_mcp_copy_profile_dispatch_and_saved_result_projection(self):
        config = copy.deepcopy(CONFIG)
        config.update(copy_documents=True, copy_labels=[config['labels'][0]['name']], copy_threshold=0.4)
        saved = json.loads(tool_embedding_profiles(self.client, 'save', 'copy-profile', config))
        self.assertTrue(saved['ok'])
        with patch.object(self.service, '_proxy', side_effect=[
                (200, {'plugins': [{'name': 'document-embeddings-autonomous.dll'}]}, 'application/json'),
                (200, {'session_id': 'alice-session', 'ok': True}, 'application/json')]) as proxy:
            queued = json.loads(tool_run_embeddings(self.client, 'alice-session', 'copy-profile', [r'C:\Lab']))
            self.assertTrue(queued['ok'])
            request = proxy.call_args.args[2]
            self.assertEqual(request['export'], 'Run')
            self.assertNotIn('command', request)
            dispatched = json.loads(request['input'])
            self.assertTrue(dispatched['copy_documents'])
            self.assertEqual(dispatched['copy_labels'], config['copy_labels'])
            self.assertEqual(dispatched['copy_threshold'], 0.4)
        event = output_event(8)
        result = json.loads(event['body'])
        result['copy_directory'] = r'C:\Temp\embedding-copy'
        result['results'][0]['copied_to'] = r'C:\Temp\embedding-copy\a.txt'
        event['body'] = json.dumps(result)
        self.service.store.apply_event('alice-session', event)
        response = json.loads(tool_embedding_results(self.client, 'save', session_ref='alice-session', event_id=8))
        self.assertTrue(response['ok'])
        record = response['data']['record']
        self.assertEqual(record['result']['copied_count'], 1)
        self.assertNotIn('embedding', record['result']['results'][0])
        raw = self.client.embedding_results('get', record['name'])[1]['record']['result']
        self.assertEqual(raw, result, 'REST/export retains complete vectors and copy evidence')

    def test_local_http_crud_run_save_export_and_isolation(self):
        def upstream(method, path, body=None):
            if path == "/api/v1/plugins":
                return 200, {"plugins": [{"name": "document-embeddings-autonomous.dll"}]}, "application/json"
            return 200, {"session_id": "alice-session", "ok": True}, "application/json"
        with patch.object(self.service, "_proxy", side_effect=upstream) as proxy:
            self.assertEqual(self.client.embedding_profiles("save", "strategy", CONFIG)[0], 200)
            proxy.assert_not_called()
            self.assertEqual(self.client.run_embeddings("alice-session", "strategy", ["C:\\Lab\\a.txt"])[0], 200)
            self.assertEqual(proxy.call_args.args[1], "/api/v1/sessions/alice-session/pe")
            self.assertEqual(json.loads(proxy.call_args.args[2]["input"])["documents"], ["C:\\Lab\\a.txt"])
            self.assertEqual(proxy.call_args.args[2]["export"], "Run")
            self.assertNotIn("command", proxy.call_args.args[2])
            self.assertEqual(self.client.run_embeddings("bob-session", "strategy", ["a"])[0], 404)
            proxy.reset_mock()
            code, payload = self.client.embedding_results("save", session_ref="alice-session", event_id=4)
            self.assertEqual(code, 200)
            name = payload["record"]["name"]
            self.assertEqual(self.client.embedding_results("get", name)[1]["record"]["result"]["results"][0]["embedding"], [0.6, 0.8])
            self.assertEqual(self.client.embedding_results("save", session_ref="alice-session", event_id=5)[0], 400)
            self.assertEqual(self.client.embedding_results("save", session_ref="bob-session", event_id=4)[0], 404)
            self.assertEqual(self.client.embedding_results("save", session_ref="alice-session", event_id=3)[0], 404)
            self.assertEqual(self.client.embedding_results("delete", name)[0], 200)
            self.assertEqual(self.client.embedding_profiles("delete", "strategy")[0], 200)
            proxy.assert_not_called()
        with tempfile.TemporaryDirectory() as bob:
            store = EmbeddingStore(Path(bob) / "workspace.db")
            self.assertEqual(store.get("results"), []); self.assertEqual(store.get("profiles"), [])
            store.close()

    def test_missing_autonomous_plugin_blocks_execution_without_legacy_fallback(self):
        self.service.store.embeddings.put("profiles", "strategy", {"config": profile_config(CONFIG)})
        for catalog in ({"plugins": []}, {"plugins": [{"name": "document-embeddings.dll"}]}):
            with self.subTest(catalog=catalog), patch.object(self.service, "_proxy", return_value=(200, catalog, "application/json")) as proxy:
                code, payload = self.client.run_embeddings("alice-session", "strategy", ["C:\\Lab\\a.txt"])
                self.assertEqual(code, 409)
                self.assertEqual(payload["error"], "embedding_plugin_unavailable")
                self.assertEqual(payload["required_plugin"], "document-embeddings-autonomous.dll")
                proxy.assert_called_once_with("GET", "/api/v1/plugins")

    def test_unavailable_or_malformed_plugin_catalog_never_queues_work(self):
        self.service.store.embeddings.put("profiles", "strategy", {"config": profile_config(CONFIG)})
        for status, catalog, expected in ((503, {}, 503), (200, {}, 502), (200, {"plugins": "bad"}, 502)):
            with self.subTest(status=status, catalog=catalog), patch.object(self.service, "_proxy", return_value=(status, catalog, "application/json")) as proxy:
                code, payload = self.client.run_embeddings("alice-session", "strategy", ["C:\\Lab\\a.txt"])
                self.assertEqual(code, expected)
                self.assertEqual(payload["error"], "embedding_plugin_catalog_unavailable")
                proxy.assert_called_once_with("GET", "/api/v1/plugins")
    def test_authentication_and_central_workspace_rejection(self):
        self.client.token = "wrong"
        self.assertEqual(self.client.embedding_profiles()[0], 401)
        self.assertEqual(self.client.embedding_profiles("defaults")[0], 401)
        handler = SimpleNamespace(server_instance=SimpleNamespace(storage_mode="workspace", embedding_store=Mock()), _json=Mock())
        for method in ("GET", "POST", "DELETE"):
            RMMHandler._handle_embeddings(handler, method, ["embeddings", "profiles"])
            self.assertEqual(handler._json.call_args.args[0], 409)
        handler.server_instance.embedding_store.assert_not_called()
        handler.server_instance.storage_mode = "server"
        handler._workspace_scope = lambda: "alice"
        RMMHandler._handle_embeddings(handler, "GET", ["embeddings", "results"])
        self.assertEqual(handler._json.call_args.args[0], 409)
        handler.server_instance.embedding_store.assert_not_called()

    def test_cli_import_and_export(self):
        parser = build_parser()
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "export.json"
            args = parser.parse_args(["embeddings", "profiles", "save", "strategy", "--file", str(Path(__file__).resolve().parents[1] / "examples/embedding-profile.json")])
            with patch("rmm_cli.print_json"):
                args.func(self.client, {}, args)
            args = parser.parse_args(["embeddings", "profiles", "get", "strategy", "--output", str(output)])
            args.func(self.client, {}, args)
            self.assertEqual(json.loads(output.read_text())["record"]["config"]["model"], CONFIG["model"])

    def test_shared_defaults_through_cli_and_mcp_do_not_change_workspace_profiles(self):
        """CLI and MCP read the same repository preset without implicitly saving it."""
        expected = profile_config(CONFIG)
        self.assertEqual(default_profile(), expected)
        code, response = self.client.embedding_profiles("defaults")
        self.assertEqual(code, 200)
        self.assertEqual(response, {"config": expected})
        mcp = json.loads(tool_embedding_profiles(self.client, action="defaults"))
        self.assertTrue(mcp["ok"])
        self.assertEqual(mcp["data"], response)
        tool = next(item["function"] for item in OPENAI_TOOLS if item["function"]["name"] == "embedding_profiles")
        self.assertIn("defaults", tool["parameters"]["properties"]["action"]["enum"])
        self.assertEqual(self.client.embedding_profiles()[1]["profiles"], [])
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "defaults.json"
            args = build_parser().parse_args(["embeddings", "profiles", "defaults", "--output", str(output)])
            args.func(self.client, {}, args)
            self.assertEqual(json.loads(output.read_text()), response)
            args = build_parser().parse_args(["embeddings", "profiles", "save", "financial", "--file", str(output)])
            with patch("rmm_cli.print_json"):
                args.func(self.client, {}, args)
            changed = copy.deepcopy(expected)
            changed.update(copy_documents=False, copy_labels=[], copy_threshold=0)
            self.client.embedding_profiles("save", "financial", changed)
            self.client.embedding_profiles("defaults")
            self.assertEqual(self.client.embedding_profiles("get", "financial")[1]["record"]["config"], changed)

    def test_cli_copy_profile_directory_run_and_result_round_trip(self):
        """CLI JSON workflows preserve copy filters, UNC paths, and error rows."""
        parser = build_parser()
        config = copy.deepcopy(CONFIG)
        config.update(copy_documents=True, copy_labels=[config["labels"][0]["name"]], copy_threshold=0.4)
        with tempfile.TemporaryDirectory() as root, patch("rmm_cli.print_json"):
            source = Path(root) / "profile.json"
            exported = Path(root) / "export.json"
            for value in (config, {"config": config}, {"record": {"config": config}}):
                source.write_text(json.dumps(value), encoding="utf-8")
                args = parser.parse_args(["embeddings", "profiles", "save", "copy-profile", "--file", str(source)])
                args.func(self.client, {}, args)
                args = parser.parse_args(["embeddings", "profiles", "get", "copy-profile", "--output", str(exported)])
                args.func(self.client, {}, args)
                self.assertEqual(json.loads(exported.read_text())["record"]["config"], profile_config(config))

            args = parser.parse_args(["embeddings", "profiles", "save", "reimported", "--file", str(exported)])
            args.func(self.client, {}, args)
            paths = [r"C:\Lab Docs", r"\\fileserver\share\Lab Docs"]
            with patch.object(self.service, "_proxy", side_effect=[
                    (200, {"plugins": [{"name": "document-embeddings-autonomous.dll"}]}, "application/json"),
                    (200, {"session_id": "alice-session", "ok": True}, "application/json")]) as proxy:
                args = parser.parse_args(["embeddings", "run", "reimported", "--session", "alice-session",
                                         "--document", paths[0], "--document", paths[1]])
                args.func(self.client, {}, args)
                payload = proxy.call_args.args[2]
                self.assertEqual(payload["plugin"], "document-embeddings-autonomous.dll")
                dispatched = json.loads(payload["input"])
                self.assertEqual(dispatched["documents"], paths)
                # Default limits are not serialized (backward compat).
                self.assertNotIn("limits", dispatched)
                self.assertTrue(dispatched["copy_documents"])

            event = output_event(6)
            result = json.loads(event["body"])
            result["copy_directory"] = r"C:\Temp\rmm-embeddings-test"
            result["results"][0].update(copied_to=r"C:\Temp\rmm-embeddings-test\lab\a.txt",
                                        classification={"label": config["labels"][0]["name"], "score": 0.8})
            result["results"][1]["path"] = r"\\fileserver\missing"
            event["body"] = json.dumps(result)
            self.service.store.apply_event("alice-session", event)
            args = parser.parse_args(["embeddings", "results", "save", "--session", "alice-session", "--event", "6"])
            args.func(self.client, {}, args)
            code, listing = self.client.embedding_results()
            self.assertEqual(code, 200)
            name = listing["results"][0]["name"]
            args = parser.parse_args(["embeddings", "results", "get", name, "--output", str(exported)])
            args.func(self.client, {}, args)
            record = json.loads(exported.read_text())["record"]
            self.assertEqual(record["result"], result)
            self.assertEqual(record["event_id"], 6)


class EmbeddingServerTests(unittest.TestCase):
    """Exercise server-mode dispatch, plugin prerequisites, and archived output."""

    def test_server_routes_share_profile_validation_and_exact_result_selection(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            session = SimpleNamespace(id="server-session", agent_type="go", capabilities=["pe"])
            server = SimpleNamespace(storage_mode="server", embedding_store=lambda: store,
                                     resolve_session=lambda ref: session, set_command=Mock(return_value=True),
                                     record_operator_action=Mock(), get_history_events=Mock(return_value=(session.id, [output_event()])))
            handler = SimpleNamespace(server_instance=server, _json=Mock(), _api_authorized=lambda *args: True,
                                      _api_path_parts=lambda path: path.removeprefix("/api/v1/").split("/"))
            handler._handle_embeddings = RMMHandler._handle_embeddings.__get__(handler)
            RMMHandler._handle_api_get(handler, "/api/v1/embeddings/defaults", {})
            self.assertEqual(handler._json.call_args.args, (200, {"config": profile_config(CONFIG)}))
            RMMHandler._handle_api_post(handler, "/api/v1/embeddings/profiles/test", {"config": CONFIG})
            self.assertEqual(handler._json.call_args.args[0], 200)
            with patch("server_rmm.plugin_path_for_session", return_value=None):
                RMMHandler._handle_api_post(handler, "/api/v1/embeddings/run", {"session_ref": session.id, "profile": "test", "documents": ["a.txt"]})
                self.assertEqual(handler._json.call_args.args[0], 409)
                server.set_command.assert_not_called()
            with patch("server_rmm.plugin_path_for_session", return_value="/fixture/plugin.dll"):
                RMMHandler._handle_api_post(handler, "/api/v1/embeddings/run", {"session_ref": session.id, "profile": "test", "documents": ["a.txt"]})
                self.assertEqual(handler._json.call_args.args[0], 200)
                self.assertTrue(server.set_command.call_args.args[1].startswith("__PE_LOAD__ document-embeddings-autonomous.dll Run "))
            RMMHandler._handle_api_post(handler, "/api/v1/embeddings/results", {"session_ref": session.id, "event_id": 4})
            self.assertEqual(handler._json.call_args.args[0], 200)
            server.get_history_events.assert_called_once_with(session.id, since_id=3, limit=0)
            RMMHandler._handle_api_get(handler, "/api/v1/embeddings/results", {})
            self.assertEqual(len(handler._json.call_args.args[1]["results"]), 1)
            RMMHandler._handle_api_delete(handler, "/api/v1/embeddings/profiles/test")
            self.assertEqual(handler._json.call_args.args[0], 200)


class EmbeddingLimitsAndContinuationTests(unittest.TestCase):
    """Validate configurable limits, continuation tokens, and omit_vectors."""

    def setUp(self):
        # Enable extended fields for tests that exercise them.
        self._orig = _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED
        _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED = True

    def tearDown(self):
        _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED = self._orig

    # -- plugin gate -----------------------------------------------------

    def test_extended_fields_rejected_when_plugin_unsupported(self):
        _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED = False
        with self.assertRaisesRegex(EmbeddingError, "deployed plugin"):
            plugin_request(CONFIG, ["C:\\a.txt"], limits={"max_documents": 8})
        with self.assertRaisesRegex(EmbeddingError, "deployed plugin"):
            plugin_request(CONFIG, ["C:\\a.txt"], omit_vectors=True)
        with self.assertRaisesRegex(EmbeddingError, "deployed plugin"):
            plugin_request(CONFIG, ["C:\\a.txt"], report_progress=True)
        # Default request (no extended fields) must still work.
        req = plugin_request(CONFIG, ["C:\\a.txt"])
        self.assertIn("input", req)

    def test_automatic_continuation_bypasses_legacy_gate_only_after_plugin_output(self):
        _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED = False
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            queued = []

            def fake_queue(session_ref, request):
                queued.append(request)
                return 200, {"ok": True, "session_id": session_ref}

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"]},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            token = encode_continuation_token([r"C:\Lab"], 1)
            store.advance_run("s1", output_event(9, has_more=True, continuation_token=token,
                                                 command=plugin_command(queued[0])), fake_queue)
            self.assertEqual(len(queued), 2)
            run = store.get_run(payload["run_id"])
            self.assertEqual(run["status"], "queued")
            self.assertEqual(run["progress"]["phase"], "embedding")
            self.assertEqual(run["progress"]["processed_files"], 2)

    def test_automatic_continuation_reuses_accepted_extended_fields_without_gate(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            queued = []

            def fake_queue(session_ref, request):
                queued.append(request)
                return 200, {"ok": True, "session_id": session_ref}

            status, _ = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"],
                 "limits": {"max_documents": 16}, "omit_vectors": True},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            _rmm_embeddings_mod._PLUGIN_EXTENDED_FIELDS_SUPPORTED = False
            token = encode_continuation_token([r"C:\Lab"], 1)
            store.advance_run("s1", output_event(10, has_more=True, continuation_token=token,
                                                 command=plugin_command(queued[0])), fake_queue)
            self.assertEqual(len(queued), 2)
            payload = json.loads(queued[1]["input"])
            self.assertEqual(payload["limits"]["max_documents"], 16)
            self.assertIs(payload["omit_vectors"], True)
            self.assertEqual(payload["continuation_token"], token)

    # -- validate_limits -------------------------------------------------

    def test_none_returns_defaults(self):
        self.assertEqual(validate_limits(None), DEFAULT_LIMITS)

    def test_partial_override_merges_with_defaults(self):
        merged = validate_limits({"max_documents": 64})
        self.assertEqual(merged["max_documents"], 64)
        self.assertEqual(merged["max_file_bytes"], DEFAULT_LIMITS["max_file_bytes"])

    def test_all_keys_accepted_at_ceiling(self):
        merged = validate_limits(dict(HARD_CEILINGS))
        self.assertEqual(merged, HARD_CEILINGS)

    def test_rejects_above_ceiling(self):
        for key, ceiling in HARD_CEILINGS.items():
            with self.subTest(key=key):
                with self.assertRaisesRegex(EmbeddingError, "hard ceiling"):
                    validate_limits({key: ceiling + 1})

    def test_rejects_zero_and_negative(self):
        for bad in (0, -1):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(EmbeddingError, "positive integer"):
                    validate_limits({"max_documents": bad})

    def test_rejects_non_int(self):
        for bad in (3.14, "10", True):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(EmbeddingError, "integer"):
                    validate_limits({"max_documents": bad})

    def test_max_tokens_per_document_zero_means_disabled(self):
        """Zero is valid for max_tokens_per_document (opt-in disabled)."""
        merged = validate_limits({"max_tokens_per_document": 0})
        self.assertEqual(merged["max_tokens_per_document"], 0)
        # Zero is NOT valid for other limits.
        with self.assertRaisesRegex(EmbeddingError, "positive integer"):
            validate_limits({"max_file_bytes": 0})

    def test_rejects_unknown_keys(self):
        with self.assertRaisesRegex(EmbeddingError, "unknown limit"):
            validate_limits({"max_documents": 10, "bogus": 1})

    def test_rejects_non_dict(self):
        with self.assertRaisesRegex(EmbeddingError, "must be an object"):
            validate_limits([1, 2])

    # -- continuation token encoding/decoding ----------------------------

    def test_round_trip(self):
        paths = [r"C:\Lab\Data", r"C:\Lab\Other"]
        token = encode_continuation_token(paths, 42)
        self.assertIsInstance(token, str)
        path_hash, cursor = decode_continuation_token(token)
        from rmm_embeddings import _hash_document_paths
        self.assertEqual(path_hash, _hash_document_paths(paths))
        self.assertEqual(cursor, 42)

    def test_round_trip_unicode_path(self):
        paths = ["/données/été"]
        token = encode_continuation_token(paths, 0)
        path_hash, cursor = decode_continuation_token(token)
        from rmm_embeddings import _hash_document_paths
        self.assertEqual(path_hash, _hash_document_paths(paths))
        self.assertEqual(cursor, 0)

    def test_decodes_resumable_v3_token_progress(self):
        import base64
        payload = "v3\0deadbeefdeadbeef\0" + "7\0" + "a" * 32
        token = base64.urlsafe_b64encode(payload.encode()).rstrip(b"=").decode()
        self.assertEqual(decode_continuation_token(token), ("deadbeefdeadbeef", 7))

    def test_rejects_invalid_token(self):
        for bad in (None, 123, "", "x" * 2049, "!!!"):
            with self.subTest(value=bad):
                with self.assertRaises(EmbeddingError):
                    decode_continuation_token(bad)

    def test_rejects_wrong_version(self):
        import base64
        payload = "v99\0path\0123"
        token = base64.urlsafe_b64encode(payload.encode()).rstrip(b"=").decode()
        with self.assertRaisesRegex(EmbeddingError, "version"):
            decode_continuation_token(token)

    # -- plugin_request with limits and continuation ---------------------

    def test_request_carries_merged_limits(self):
        req = plugin_request(CONFIG, ["C:\\a.txt"], limits={"max_documents": 64})
        payload = json.loads(req["input"])
        self.assertEqual(payload["limits"]["max_documents"], 64)
        self.assertEqual(payload["limits"]["max_depth"], DEFAULT_LIMITS["max_depth"])
        self.assertNotIn("continuation_token", payload)
        self.assertNotIn("omit_vectors", payload)

    def test_request_default_limits_omitted_from_payload(self):
        """Default requests must not include new fields — backward compat."""
        req = plugin_request(CONFIG, ["C:\\a.txt"])
        payload = json.loads(req["input"])
        self.assertNotIn("limits", payload)
        self.assertNotIn("continuation_token", payload)
        self.assertNotIn("omit_vectors", payload)
        self.assertNotIn("report_progress", payload)

    def test_request_with_continuation_token(self):
        docs = [r"C:\Lab"]
        token = encode_continuation_token(docs, 10)
        req = plugin_request(CONFIG, docs, continuation_token=token)
        payload = json.loads(req["input"])
        self.assertEqual(payload["continuation_token"], token)
        self.assertEqual(payload["documents"], docs)

    def test_request_with_omit_vectors(self):
        req = plugin_request(CONFIG, ["C:\\a.txt"], omit_vectors=True)
        payload = json.loads(req["input"])
        self.assertIs(payload["omit_vectors"], True)

    def test_request_with_report_progress(self):
        req = plugin_request(CONFIG, ["C:\\a.txt"], report_progress=True)
        payload = json.loads(req["input"])
        self.assertIs(payload["report_progress"], True)

    def test_api_run_drops_optional_progress_when_it_alone_exceeds_input_limit(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [f"C:\\{i}-" + "a" * 779 + ".txt" for i in range(4)]
            queued = []

            def fake_queue(session_ref, request):
                queued.append(request)
                return 200, {"ok": True, "session_id": session_ref}

            status, result = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": docs},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            payload = json.loads(queued[0]["input"])
            self.assertNotIn("report_progress", payload)
            self.assertLessEqual(len(queued[0]["input"].encode()), 4096)
            with store.lock:
                request_spec = json.loads(store.db.execute(
                    "SELECT request FROM embedding_runs WHERE id=?", (result["run_id"],)
                ).fetchone()[0])
            self.assertIs(request_spec["report_progress"], False)

    def test_continuation_drops_optional_progress_when_it_alone_exceeds_input_limit(self):
        import base64
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [f"C:\\{i}-" + "a" * 755 + ".txt" for i in range(4)]
            queued = []

            def fake_queue(session_ref, request):
                queued.append(request)
                return 200, {"ok": True, "session_id": session_ref}

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": docs},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            self.assertIs(json.loads(queued[0]["input"])["report_progress"], True)
            token_payload = f"v3\0{_rmm_embeddings_mod._hash_document_paths(docs)}\0" + "1\0" + "a" * 32
            token = base64.urlsafe_b64encode(token_payload.encode()).rstrip(b"=").decode()
            store.advance_run(
                "s1",
                output_event(31, has_more=True, continuation_token=token,
                             command=plugin_command(queued[0])),
                fake_queue,
            )
            self.assertEqual(len(queued), 2)
            next_payload = json.loads(queued[1]["input"])
            self.assertEqual(next_payload["continuation_token"], token)
            self.assertNotIn("report_progress", next_payload)
            self.assertLessEqual(len(queued[1]["input"].encode()), 4096)
            self.assertEqual(store.get_run(payload["run_id"])["status"], "queued")

    def test_request_omit_vectors_requires_labels(self):
        """omit_vectors without labels produces no useful output."""
        no_labels = copy.deepcopy(CONFIG)
        no_labels["labels"] = []
        no_labels["copy_documents"] = False
        no_labels["copy_labels"] = []
        no_labels["copy_threshold"] = 0
        with self.assertRaisesRegex(EmbeddingError, "omit_vectors requires"):
            plugin_request(no_labels, ["C:\\a.txt"], omit_vectors=True)
        # With labels it works fine.
        req = plugin_request(CONFIG, ["C:\\a.txt"], omit_vectors=True)
        self.assertIs(json.loads(req["input"])["omit_vectors"], True)

    def test_request_without_continuation_rejects_empty_docs(self):
        with self.assertRaises(EmbeddingError):
            plugin_request(CONFIG, [])

    def test_request_respects_custom_max_documents(self):
        docs = [f"C:\\f{i}.txt" for i in range(64)]
        req = plugin_request(CONFIG, docs, limits={"max_documents": 64})
        payload = json.loads(req["input"])
        self.assertEqual(len(payload["documents"]), 64)

    def test_request_rejects_over_custom_max_documents(self):
        docs = [f"C:\\f{i}.txt" for i in range(65)]
        with self.assertRaises(EmbeddingError):
            plugin_request(CONFIG, docs, limits={"max_documents": 64})

    # -- result_payload with continuation --------------------------------

    def test_result_with_continuation_fields(self):
        token = encode_continuation_token([r"C:\Lab"], 32)
        event = output_event(has_more=True, continuation_token=token)
        result = result_payload(event)
        self.assertIs(result["has_more"], True)
        self.assertEqual(result["continuation_token"], token)

    def test_result_without_continuation_fields(self):
        result = result_payload(output_event())
        self.assertNotIn("has_more", result)
        self.assertNotIn("continuation_token", result)

    def test_result_accepts_progress_only_continuation_batch(self):
        import base64
        payload = "v3\0deadbeefdeadbeef\0" + "1\0" + "a" * 32
        token = base64.urlsafe_b64encode(payload.encode()).rstrip(b"=").decode()
        event = output_event(has_more=True, continuation_token=token)
        data = json.loads(event["body"])
        data["results"] = []
        event["body"] = json.dumps(data)
        self.assertEqual(result_payload(event)["results"], [])

    def test_result_accepts_empty_terminal_deduplication_batch(self):
        event = output_event()
        data = json.loads(event["body"])
        data["results"] = []
        event["body"] = json.dumps(data)
        self.assertEqual(result_payload(event)["results"], [])

    def test_result_rejects_bad_has_more(self):
        event = output_event()
        data = json.loads(event["body"])
        data["has_more"] = "yes"
        event["body"] = json.dumps(data)
        with self.assertRaisesRegex(EmbeddingError, "has_more"):
            result_payload(event)

    def test_result_accepts_high_document_count_within_ceiling(self):
        event = output_event()
        data = json.loads(event["body"])
        data["results"] = [{"path": f"C:\\f{i}.txt", "embedding": [0.5, 0.5]}
                           for i in range(HARD_CEILINGS["max_documents"])]
        event["body"] = json.dumps(data)
        result = result_payload(event)
        self.assertEqual(len(result["results"]), HARD_CEILINGS["max_documents"])

    # -- result_payload with omit_vectors (classification-only rows) -----

    def test_result_accepts_classification_only_rows(self):
        """omit_vectors mode: rows have classification but no embedding."""
        event = output_event()
        data = json.loads(event["body"])
        for row in data["results"]:
            if "error" not in row:
                row.pop("embedding", None)
                row["classification"] = {"label": "sensitive", "score": 0.95}
        event["body"] = json.dumps(data)
        result = result_payload(event)
        for row in result["results"]:
            if "error" not in row:
                self.assertNotIn("embedding", row)
                self.assertIn("classification", row)

    def test_result_rejects_row_with_neither_embedding_nor_classification(self):
        """A successful row must have at least one of embedding or classification."""
        event = output_event()
        data = json.loads(event["body"])
        data["results"] = [{"path": r"C:\a.txt"}]
        event["body"] = json.dumps(data)
        with self.assertRaisesRegex(EmbeddingError, "neither embedding nor classification"):
            result_payload(event)

    def test_result_mixed_embedding_and_classification_only(self):
        """Some rows have vectors, some are classification-only — both accepted."""
        event = output_event()
        data = json.loads(event["body"])
        data["results"] = [
            {"path": r"C:\a.txt", "embedding": [0.1, 0.2], "classification": {"label": "public", "score": 0.7}},
            {"path": r"C:\b.txt", "classification": {"label": "sensitive", "score": 0.9}},
        ]
        event["body"] = json.dumps(data)
        result = result_payload(event)
        self.assertEqual(len(result["results"]), 2)
        self.assertIn("embedding", result["results"][0])
        self.assertNotIn("embedding", result["results"][1])

    # -- embedding_api run handler with new fields -----------------------

    def test_api_run_passes_limits_and_continuation(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [r"C:\Lab"]
            token = encode_continuation_token(docs, 5)
            queued = []

            def fake_queue(session_ref, request):
                queued.append(request)
                return 200, {"ok": True}

            status, _ = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1",
                 "documents": docs, "continuation_token": token,
                 "limits": {"max_documents": 100}, "omit_vectors": True},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            payload = json.loads(queued[0]["input"])
            self.assertEqual(payload["continuation_token"], token)
            self.assertEqual(payload["limits"]["max_documents"], 100)
            self.assertIs(payload["omit_vectors"], True)
            self.assertEqual(payload["documents"], docs)

    def test_api_run_automatically_queues_continuations_and_tracks_status(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [r"C:\Lab"]
            queued = []

            def fake_queue(session_ref, request):
                queued.append((session_ref, request))
                return 200, {"ok": True, "session_id": session_ref}

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "short", "documents": docs},
                queue=fake_queue, resolve=lambda ref: "session-full",
            )
            self.assertEqual(status, 200)
            self.assertTrue(payload["automatic_continuation"])
            run_id = payload["run_id"]
            self.assertEqual(store.get_run(run_id)["status"], "queued")
            self.assertEqual(queued[0][0], "session-full")
            self.assertIs(json.loads(queued[0][1]["input"])["report_progress"], True)

            token = encode_continuation_token(docs, 2)
            first = output_event(11, has_more=True, continuation_token=token,
                                 command=plugin_command(queued[0][1]),
                                 progress={"phase": "embedding", "enumerated_files": 6,
                                           "processed_files": 2, "copied_files": 1,
                                           "current_path": r"C:\Lab\c.txt"})
            store.advance_run("session-full", first, fake_queue)
            self.assertEqual(len(queued), 2)
            self.assertEqual(json.loads(queued[1][1]["input"])["continuation_token"], token)
            running = store.get_run(run_id)
            self.assertEqual(running["status"], "queued")
            self.assertEqual(running["batch_count"], 1)
            self.assertEqual(running["event_ids"], [11])
            self.assertEqual(running["progress"]["phase"], "embedding")
            self.assertEqual(running["progress"]["processed_files"], 2)
            self.assertEqual(running["copied_count"], 1)

            second = output_event(12, command=plugin_command(queued[1][1]),
                                  progress={"phase": "complete", "enumerated_files": 6,
                                            "processed_files": 4, "copied_files": 1})
            store.advance_run("session-full", second, fake_queue)
            completed = store.get_run(run_id)
            self.assertEqual(completed["status"], "succeeded")
            self.assertEqual(completed["batch_count"], 2)
            self.assertEqual(completed["event_ids"], [11, 12])
            self.assertEqual(completed["document_count"], 4)
            self.assertEqual(completed["error_count"], 2)
            self.assertEqual(completed["progress"]["phase"], "complete")
            self.assertEqual(embedding_api(store, "GET", ["embeddings", "runs", run_id])[1]["run"]["id"], run_id)
            self.assertEqual(embedding_api(store, "GET", ["embeddings", "runs"])[1]["runs"][0]["id"], run_id)

    def test_api_run_rejects_regressing_progress_across_batches(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [r"C:\Lab"]
            queued = []

            def fake_queue(session_ref, request):
                queued.append((session_ref, request))
                return 200, {"ok": True, "session_id": session_ref}

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": docs},
                queue=fake_queue,
            )
            self.assertEqual(status, 200)
            token = encode_continuation_token(docs, 1)
            first = output_event(21, has_more=True, continuation_token=token,
                                 command=plugin_command(queued[0][1]),
                                 progress={"phase": "embedding", "enumerated_files": 5,
                                           "processed_files": 2, "copied_files": 1})
            store.advance_run("s1", first, fake_queue)
            second = output_event(22, command=plugin_command(queued[1][1]),
                                  progress={"phase": "complete", "enumerated_files": 4,
                                            "processed_files": 2, "copied_files": 1})
            store.advance_run("s1", second, fake_queue)
            run = store.get_run(payload["run_id"])
            self.assertEqual(run["status"], "failed")
            self.assertEqual(run["event_ids"], [21, 22])
            self.assertEqual(run["progress"]["enumerated_files"], 5)

    def test_api_run_queues_progress_only_v3_continuation(self):
        import base64
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            docs = [r"C:\Lab"]
            queued = []

            def fake_queue(session_ref, request):
                queued.append((session_ref, request))
                return 200, {"ok": True, "session_id": session_ref}

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "short", "documents": docs},
                queue=fake_queue, resolve=lambda ref: "session-full",
            )
            self.assertEqual(status, 200)
            token_payload = "v3\0deadbeefdeadbeef\0" + "1\0" + "a" * 32
            token = base64.urlsafe_b64encode(token_payload.encode()).rstrip(b"=").decode()
            first = output_event(11, has_more=True, continuation_token=token,
                                 command=plugin_command(queued[0][1]))
            data = json.loads(first["body"])
            data["results"] = []
            first["body"] = json.dumps(data)
            store.advance_run("session-full", first, fake_queue)
            running = store.get_run(payload["run_id"])
            self.assertEqual(len(queued), 2)
            self.assertEqual(running["status"], "queued")
            self.assertEqual(running["document_count"], 0)

    def test_api_rejects_parallel_automatic_runs_for_one_session(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            queue = lambda session_ref, request: (200, {"ok": True, "session_id": session_ref})
            body = {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"]}
            self.assertEqual(embedding_api(store, "POST", ["embeddings", "run"], body, queue=queue)[0], 200)
            status, payload = embedding_api(store, "POST", ["embeddings", "run"], body, queue=queue)
            self.assertEqual(status, 409)
            self.assertEqual(payload["error"], "embedding_run_active")

    def test_api_marks_run_failed_when_initial_queue_raises(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})

            def broken_queue(_session_ref, _request):
                raise OSError("offline")

            status, payload = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"]},
                queue=broken_queue,
            )
            self.assertEqual(status, 503)
            self.assertEqual(payload["error"], "queue_failed")
            self.assertEqual(store.list_runs()[0]["status"], "failed")

    def test_reopen_interrupts_unfinished_runs_without_replay(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "embeddings.db"
            store = EmbeddingStore(path)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            queue = lambda session_ref, request: (200, {"ok": True, "session_id": session_ref})
            status, first = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"]},
                queue=queue,
            )
            self.assertEqual(status, 200)
            status, second = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s2", "documents": [r"C:\Other"]},
                queue=queue,
            )
            self.assertEqual(status, 200)
            with store.lock:
                store.db.execute("UPDATE embedding_runs SET state='running' WHERE id=?", (second["run_id"],))
                store.db.commit()
            store.close()

            reopened = EmbeddingStore(path)
            self.addCleanup(reopened.close)
            for run_id in (first["run_id"], second["run_id"]):
                run = reopened.get_run(run_id)
                self.assertEqual(run["status"], "interrupted")
                self.assertIn("restarted", run["error"])
                self.assertIsNotNone(run["completed_at"])

            replacement_status, _ = embedding_api(
                reopened, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1", "documents": [r"C:\Lab"]},
                queue=queue,
            )
            self.assertEqual(replacement_status, 200)

    def test_api_run_rejects_bad_omit_vectors(self):
        with tempfile.TemporaryDirectory() as root:
            store = EmbeddingStore(Path(root) / "embeddings.db")
            self.addCleanup(store.close)
            embedding_api(store, "POST", ["embeddings", "profiles", "strategy"], {"config": CONFIG})
            status, body = embedding_api(
                store, "POST", ["embeddings", "run"],
                {"profile": "strategy", "session_ref": "s1",
                 "documents": ["C:\\a.txt"], "omit_vectors": "yes"},
                queue=lambda *a: (200, {"ok": True}),
            )
            self.assertEqual(status, 400)

    # -- CLI parser picks up new flags -----------------------------------

    def test_cli_parser_has_limit_and_continuation_flags(self):
        parser = build_parser()
        args = parser.parse_args([
            "embeddings", "run", "strategy", "--session", "s1",
            "--document", "C:\\a.txt",
            "--max-file-bytes", "1048576",
            "--max-documents", "64",
            "--max-depth", "4",
            "--continuation-token", "abc123",
            "--omit-vectors",
        ])
        self.assertEqual(args.max_file_bytes, 1048576)
        self.assertEqual(args.max_documents, 64)
        self.assertEqual(args.max_depth, 4)
        self.assertEqual(args.continuation_token, "abc123")
        self.assertTrue(args.omit_vectors)

    # -- OPENAI_TOOLS schema includes new fields -------------------------

    def test_openai_schema_includes_limits_and_continuation(self):
        tool = next(t["function"] for t in OPENAI_TOOLS if t["function"]["name"] == "run_embeddings")
        props = tool["parameters"]["properties"]
        self.assertIn("limits", props)
        self.assertIn("max_documents", props["limits"]["properties"])
        self.assertIn("continuation_token", props)
        self.assertIn("omit_vectors", props)
        runs = next(t["function"] for t in OPENAI_TOOLS if t["function"]["name"] == "embedding_runs")
        self.assertEqual(runs["parameters"]["properties"]["action"]["enum"], ["list", "get"])
