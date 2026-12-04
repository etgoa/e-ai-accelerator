"""Version-specific Codex wire checks shared by dispatch and qualification."""

from guardrails.attribution import canonical_path as canonical, verify_live_turn_events

from .base import RpcError


PLUGIN_IDS = ("browser", "computer-use", "unified-computer-use", "codex-app-tools",
              "documents", "pdf", "spreadsheets", "presentations", "template-creator", "visualize")


def mcp_inventory(server, thread_id):
    cursor = None
    seen = set()
    inventory = []
    while True:
        params = {"threadId": thread_id}
        if cursor is not None:
            params["cursor"] = cursor
        page = server.request("mcpServerStatus/list", params)
        inventory.extend(page["data"])
        cursor = page.get("nextCursor")
        if cursor is None:
            return inventory
        if cursor in seen:
            raise RpcError("MCP inventory cursor repeated")
        seen.add(cursor)


def check_inventory(server, thread_id, cwd, plugin_ids=PLUGIN_IDS):
    if mcp_inventory(server, thread_id):
        raise RpcError("Managed profile must expose no MCP servers")
    config = server.request("config/read", {"cwd": str(cwd)})["config"]
    plugins = config.get("plugins") or {}
    for plugin_id in plugin_ids:
        entries = [entry for name, entry in plugins.items()
                   if name.split("@", 1)[0] == plugin_id]
        if not entries or any(entry.get("enabled") is not False for entry in entries):
            raise RpcError("Managed plugin exclusion could not be verified")
    if config.get("web_search") != "disabled":
        raise RpcError("Managed web search exclusion could not be verified")


def verify_events(events, thread_id, turn_id, handlers):
    """Adapt the shared live verifier to the app-server qualification result."""
    result = verify_live_turn_events(
        events=events, thread_id=thread_id, turn_id=turn_id, expected_handlers=handlers,
    )
    if result.errors:
        raise RpcError("; ".join(result.errors))
    return result.matched_call_ids, {request["call_id"] for request in result.approval_requests}
