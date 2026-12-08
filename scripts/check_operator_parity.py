#!/usr/bin/env python3
"""
Verify operator surface alignment across MCP, web AI tools, API client, and web shell.

Run: make check-parity
See: docs/mcp-parity.md
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Canonical MCP / OPENAI_TOOLS / TOOL_HANDLERS tool names.
REQUIRED_MCP_TOOLS = frozenset({
    "bloodhound",
    "list_ai_jobs",
    "get_ai_job",
    "settings",
    "embedding_profiles", "embedding_runs", "embedding_results", "run_embeddings",
    "health",
    "list_sessions",
    "get_session",
    "exec_command",
    "queue_command",
    "patch_config",
    "get_events",
    "kill_session",
    "queue_download",
    "queue_exfil",
    "get_rclone_config",
    "queue_screenshot",
    "list_plugins",
    "list_plugin_release",
    "install_plugin_release",
    "list_plugin_sources",
    "save_plugin_source",
    "remove_plugin_source",
    "list_assets",
    "add_asset",
    "set_asset_enabled",
    "remove_asset",
    "profile_status",
    "start_profile",
    "stop_profile",
    "queue_pe_load",
    "queue_upload",
    "list_socks",
    "start_socks",
    "stop_socks",
    "list_tun",
    "start_tun",
    "stop_tun",
    "queue_persistent",
    "stop_persistent",
    "list_history",
    "get_history_session",
    "get_history_events",
    "delete_history",
    "clear_history",
    "list_session_downloads",
    "list_artifacts",
    "get_agent_script",
    "deploy_agent_script",
    "build_go_agent",
    "stage_status",
    "queue_keylog",
    "install_persistence",
    "remove_persistence",
    "spawn_session",
    "make_token",
    "rev2self",
    "lateral_move",
    "list_lateral_deployments",
    "retry_lateral_cleanup",
    "session_uid",
    "session_uidx",
    "session_whoami",
    "creds_add",
    "creds_update",
    "creds_del",
    "creds_list",
    "creds_purge",
    "spawnas",
    "runas",
})

# MCP tool -> RmmApiClient method (wrappers may share queue_command).
TOOL_CLIENT_METHOD: dict[str, str] = {
    "bloodhound": "bloodhound",
    "list_ai_jobs": "list_ai_jobs",
    "get_ai_job": "get_ai_job",
    "settings": "settings",
    "embedding_profiles": "embedding_profiles",
    "embedding_runs": "embedding_runs",
    "embedding_results": "embedding_results",
    "run_embeddings": "run_embeddings",
    "health": "health",
    "list_sessions": "list_sessions",
    "get_session": "get_session",
    "exec_command": "exec_command",
    "queue_command": "queue_command",
    "patch_config": "patch_config",
    "get_events": "get_events",
    "kill_session": "kill_session",
    "queue_download": "queue_download",
    "queue_exfil": "queue_exfil",
    "get_rclone_config": "get_rclone_config",
    "queue_screenshot": "queue_screenshot",
    "list_plugins": "list_plugins",
    "list_plugin_release": "list_plugin_release",
    "install_plugin_release": "install_plugin_release",
    "list_plugin_sources": "list_plugin_sources",
    "save_plugin_source": "save_plugin_source",
    "remove_plugin_source": "remove_plugin_source",
    "list_assets": "list_assets",
    "add_asset": "add_asset",
    "set_asset_enabled": "set_asset_enabled",
    "remove_asset": "remove_asset",
    "profile_status": "profile_status",
    "start_profile": "start_profile",
    "stop_profile": "stop_profile",
    "queue_pe_load": "queue_pe_load",
    "queue_upload": "upload_file",
    "list_socks": "list_socks",
    "start_socks": "start_socks",
    "stop_socks": "stop_socks",
    "list_tun": "list_tun",
    "start_tun": "start_tun",
    "stop_tun": "stop_tun",
    "queue_persistent": "queue_command",
    "stop_persistent": "queue_command",
    "list_history": "list_history",
    "get_history_session": "get_history_session",
    "get_history_events": "get_history_events",
    "delete_history": "delete_history",
    "clear_history": "clear_history",
    "list_session_downloads": "list_session_downloads",
    "list_artifacts": "list_artifacts",
    "get_agent_script": "get_agent_script",
    "deploy_agent_script": "deploy_agent_script",
    "build_go_agent": "build_go_agent",
    "stage_status": "stage_status",
    "queue_keylog": "queue_command",
    "install_persistence": "queue_command",
    "remove_persistence": "queue_command",
    "spawn_session": "spawn_session",
    "make_token": "make_token",
    "rev2self": "rev2self",
    "lateral_move": "lateral_move",
    "list_lateral_deployments": "list_lateral_deployments",
    "retry_lateral_cleanup": "retry_lateral_cleanup",
    "session_uid": "session_uid",
    "session_uidx": "session_uidx",
    "session_whoami": "session_whoami",
    "creds_add": "creds_add",
    "creds_update": "creds_update",
    "creds_del": "creds_del",
    "creds_list": "creds_list",
    "creds_purge": "creds_purge",
    "spawnas": "spawnas",
    "runas": "runas",
}

# Web shell meta verbs -> MCP tool (web/app.js dispatchShellMetaCommand).
WEB_SHELL_META: dict[str, str] = {
    "bloodhound": "bloodhound",
    "download": "queue_download",
    "exfil": "queue_exfil",
    "screenshot": "queue_screenshot",
    "pe": "queue_pe_load",
    "spawn": "spawn_session",
    "make_token": "make_token",
    "rev2self": "rev2self",
    "lateral": "lateral_move",
    "uid": "session_uid",
    "uidx": "session_uidx",
    "whoami": "session_whoami",
    "embeddings": "run_embeddings",
    "creds": "creds_list",
    "spawnas": "spawnas",
    "runas": "runas",
}

# Browser-local shell commands do not have an operator API or MCP equivalent.
WEB_SHELL_LOCAL = frozenset({"help", "?"})


def _load_module(name: str, path: Path):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def mcp_tools_from_server() -> set[str]:
    """Discover registered functions even when execution decorators are stacked."""
    text = (ROOT / "mcp_rmm_server.py").read_text(encoding="utf-8")
    return {
        node.name for node in ast.parse(text).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and isinstance(decorator.func.value, ast.Name)
            and decorator.func.value.id == "mcp"
            and decorator.func.attr == "tool"
            for decorator in node.decorator_list
        )
    }


def openai_tool_names(tools_mod) -> set[str]:
    names: set[str] = set()
    for entry in tools_mod.OPENAI_TOOLS:
        name = entry.get("function", {}).get("name")
        if name:
            names.add(name)
    return names


def client_methods() -> set[str]:
    cli = _load_module("rmm_cli_parity", ROOT / "rmm_cli.py")
    return {
        name
        for name, member in inspect.getmembers(cli.RmmApiClient, predicate=inspect.isfunction)
        if not name.startswith("_")
    }


def web_shell_meta_commands() -> set[str]:
    text = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    match = re.search(
        r'const SHELL_META_COMMANDS = \[(.*?)\];',
        text,
        re.DOTALL,
    )
    if not match:
        raise RuntimeError("SHELL_META_COMMANDS not found in web/app.js")
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def main() -> int:
    errors: list[str] = []

    tools_mod = _load_module("rmm_tools_parity", ROOT / "rmm_tools.py")
    handler_tools = set(tools_mod.TOOL_HANDLERS)
    openai_tools = openai_tool_names(tools_mod)
    mcp_tools = mcp_tools_from_server()
    # MCP advertises docstrings, while web AI advertises OPENAI_TOOLS descriptions.
    mcp_tree = ast.parse((ROOT / "mcp_rmm_server.py").read_text(encoding="utf-8"))
    exec_doc = next((ast.get_docstring(node) or "" for node in mcp_tree.body
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and node.name == "exec_command"), "")
    exec_schema = next(entry["function"] for entry in tools_mod.OPENAI_TOOLS
                       if entry["function"]["name"] == "exec_command")
    for label, description in (("MCP", exec_doc), ("web AI", exec_schema["description"])):
        for required in ("PS:", "powershell:", "pwsh:", "cmd:", "cmd.exe", "falls back", "Windows-only"):
            if required not in description:
                errors.append(f"{label} exec_command description missing shell guidance: {required}")
    if " ".join(exec_doc.split()) != " ".join(exec_schema["description"].split()):
        errors.append("exec_command shell guidance differs between MCP and web AI")
    api_methods = client_methods()
    cli = sys.modules["rmm_cli_parity"]
    cli_parser = cli.build_parser()
    subparsers = next(action for action in cli_parser._actions if hasattr(action, "choices") and isinstance(action.choices, dict))
    bh_cli_actions = set(next(action for action in subparsers.choices["bloodhound"]._actions if action.dest == "action").choices)
    bh_schema = next(tool["function"]["parameters"] for tool in tools_mod.OPENAI_TOOLS if tool["function"]["name"] == "bloodhound")
    bh_ai_actions = set(bh_schema["properties"]["action"]["enum"])
    web_source = (ROOT / "web" / "app.js").read_text()
    bh_web = re.search(r"const BLOODHOUND_ACTIONS = \[(.*?)\];", web_source, re.DOTALL)
    bh_web_actions = set(re.findall(r'"([^"]+)"', bh_web.group(1))) if bh_web else set()
    broker = _load_module("rmm_bloodhound_broker_parity", ROOT / "rmm_bloodhound_broker.py")
    if not bh_cli_actions == bh_ai_actions == bh_web_actions == set(broker.ACTIONS) | {"result"}:
        errors.append("BloodHound action sets differ between CLI, WebUI, AI/MCP tool schema, and workspace broker")
    if "bloodhound" not in cli.RMM_CLI_COMMANDS:
        errors.append("Interactive CLI missing BloodHound completion")
    shell_meta = web_shell_meta_commands()
    # Embeddings uses a dedicated WebUI command; the CLI REPL exposes /pe.
    missing_interactive = shell_meta - {"embeddings"} - set(cli.RMM_CLI_COMMANDS)
    if missing_interactive:
        errors.append(f"Web shell commands missing from interactive CLI: {sorted(missing_interactive)}")
    mcp_ast = ast.parse((ROOT / "mcp_rmm_server.py").read_text())
    mcp_parameters = {node.name: {arg.arg for arg in node.args.args}
                      for node in mcp_ast.body if isinstance(node, ast.FunctionDef)}
    for name in ("spawnas", "spawn_session", "lateral_move", "build_go_agent"):
        schema = next(entry["function"]["parameters"]["properties"]
                      for entry in tools_mod.OPENAI_TOOLS if entry["function"]["name"] == name)
        client_parameters = inspect.signature(getattr(cli.RmmApiClient, name)).parameters
        if name == "lateral_move":
            for option in ("https", "insecure", "independent"):
                if (schema.get(option, {}).get("type") != "boolean" or
                        option not in mcp_parameters.get(name, set()) or option not in client_parameters):
                    errors.append(f"lateral_move must expose boolean {option} in client, MCP and AI schemas")
            if (schema.get("loader", {}).get("type") != "string" or
                    "loader" not in mcp_parameters.get(name, set()) or "loader" not in client_parameters):
                errors.append("lateral_move must expose string loader in client, MCP and AI schemas")
        if name == "build_go_agent":
            if schema.get("debug", {}).get("type") != "boolean" or "debug" not in mcp_parameters.get(name, set()):
                errors.append("build_go_agent must expose boolean debug in MCP and AI schemas")
            if "debug" not in client_parameters:
                errors.append("build_go_agent must expose debug in RmmApiClient")
        elif "debug" in schema or "debug" in mcp_parameters.get(name, set()) or "debug" in client_parameters:
            errors.append(f"{name} must inherit build mode without a debug parameter")
    for name in ("spawn", "spawnas", "lateral"):
        if any({"-d", "--debug"} & set(action.option_strings)
               for action in subparsers.choices[name]._actions):
            errors.append(f"{name} must not expose per-command debug flags")
    for name in ("get_events", "get_history_events"):
        schema = next(entry["function"]["parameters"]["properties"]
                      for entry in tools_mod.OPENAI_TOOLS if entry["function"]["name"] == name)
        if "forward" not in schema or "forward" not in mcp_parameters.get(name, set()):
            errors.append(f"{name} must expose forward pagination in MCP and AI schemas")
        if "forward" not in inspect.signature(getattr(tools_mod.RmmApiClient, name)).parameters:
            errors.append(f"{name} must expose forward pagination in RmmApiClient")

    for label, actual, expected in (
        ("TOOL_HANDLERS", handler_tools, REQUIRED_MCP_TOOLS),
        ("OPENAI_TOOLS", openai_tools, REQUIRED_MCP_TOOLS),
        ("mcp_rmm_server.py", mcp_tools, REQUIRED_MCP_TOOLS),
    ):
        missing = expected - actual
        extra = actual - expected
        if missing:
            errors.append(f"{label} missing tools: {sorted(missing)}")
        if extra:
            errors.append(f"{label} unexpected tools (update scripts/check_operator_parity.py): {sorted(extra)}")

    for tool, method in TOOL_CLIENT_METHOD.items():
        if method not in api_methods:
            errors.append(f"RmmApiClient missing method {method!r} required by MCP tool {tool!r}")

    for verb, mcp_tool in WEB_SHELL_META.items():
        if verb not in shell_meta:
            errors.append(f"web shell missing meta command {verb!r} (expected in SHELL_META_COMMANDS)")
        if mcp_tool not in REQUIRED_MCP_TOOLS:
            errors.append(f"web shell meta {verb!r} maps to unknown MCP tool {mcp_tool!r}")

    for verb in shell_meta:
        if verb not in WEB_SHELL_META and verb not in WEB_SHELL_LOCAL:
            errors.append(
                f"web shell meta command {verb!r} has no entry in WEB_SHELL_META "
                f"(update scripts/check_operator_parity.py and docs/mcp-parity.md)"
            )

    if errors:
        print("Operator parity check FAILED:\n", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        print("\nSee docs/mcp-parity.md", file=sys.stderr)
        return 1

    print(
        f"Operator parity OK: {len(REQUIRED_MCP_TOOLS)} MCP tools, "
        f"{len(WEB_SHELL_META)} web shell meta commands"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
