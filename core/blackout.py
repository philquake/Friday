"""Blackout mode (P5) — one-toggle local-only privacy.

When enabled:
- LLM provider is forced to a local endpoint (Ollama by default)
- only tools known to stay on this machine can run
- the frontend shows a privacy seal on the orb

State persists to ``memory_store/blackout.json`` so it survives restarts.
"""

import json
import os
import threading

from core.fileio import write_json

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STORE_PATH = os.path.join(os.path.join(_APP_DIR, "memory_store"), "blackout.json")

_lock = threading.Lock()
_enabled: bool | None = None

# Tools that stay on this machine. Everything else is blocked, so new, custom and community
# tools are off until someone checks them and adds them here.
_LOCAL_TOOLS = {
    "ask_user", "read_file", "write_file", "list_dir", "search_files", "grep_files",
    "parse_file", "function_info", "find_references", "rename_symbol", "project_index",
    "project_search", "project_structure", "run_lint", "run_format",
    "remember", "recall", "forget", "list_memories", "search_memory", "ingest_document", "rag_search",
    "capture_screen", "analyze_screen", "list_windows", "focus_window", "close_app", "desktop_summary",
    "get_cursor", "get_screen_size", "toggle_floating_orb", "speak",
    "get_metrics", "get_timeline", "reset_metrics", "get_system_info", "get_current_datetime",
    "vault_search", "vault_read", "vault_note",
    "sandbox_check", "permission_list", "permission_deny", "permission_allow",
}  # fmt: skip

_LOCAL_PROVIDER = "ollama"


def _load() -> bool:
    if not os.path.exists(_STORE_PATH):
        return False
    try:
        with open(_STORE_PATH, encoding="utf-8") as f:
            return bool(json.load(f).get("enabled", False))
    except Exception:
        return True  # a damaged file must not switch the privacy mode off


def _save(enabled: bool):
    os.makedirs(os.path.dirname(_STORE_PATH), exist_ok=True)
    write_json(_STORE_PATH, {"enabled": enabled})


def is_blackout() -> bool:
    global _enabled
    with _lock:
        if _enabled is None:
            _enabled = _load()
        return _enabled


def set_blackout(enabled: bool) -> dict:
    global _enabled
    with _lock:
        _enabled = bool(enabled)
        _save(_enabled)
    # The cached model client may be a cloud one; every way of switching must drop it.
    from agent import llm

    llm.reset_provider()
    return {"enabled": bool(enabled)}


def get_blackout_status() -> dict:
    from core.registry import get_tool_map

    enabled = is_blackout()
    return {
        "enabled": enabled,
        "local_provider": _LOCAL_PROVIDER,
        "blocked_tools": sorted(set(get_tool_map()) - _LOCAL_TOOLS),
    }


def is_tool_blocked(tool: str) -> bool:
    return is_blackout() and tool not in _LOCAL_TOOLS


def resolve_provider(requested: str | None) -> str:
    """Force the local provider while blackout is active."""
    if is_blackout():
        return _LOCAL_PROVIDER
    return requested
