"""Regression tests for the second audit: safe saves, fail-closed blackout, private-read gate, and more."""

import json

import pytest

from agent.core import Agent
from core import blackout, vault
from core.fileio import write_json
from core.security import PermissionManager


def test_failed_save_keeps_the_old_file(tmp_path):
    path = tmp_path / "m.json"
    write_json(str(path), [1])
    with pytest.raises(TypeError):
        write_json(str(path), [object()])  # cannot be turned into JSON, so the write fails midway
    assert json.loads(path.read_text()) == [1]
    assert [p.name for p in tmp_path.iterdir()] == ["m.json"]


def test_damaged_blackout_file_means_blackout_stays_on(tmp_path, monkeypatch):
    path = tmp_path / "blackout.json"
    path.write_text('{"enab', encoding="utf-8")
    monkeypatch.setattr(blackout, "_STORE_PATH", str(path))
    assert blackout._load() is True


def test_vault_skips_finance_and_founder_notes(tmp_path, monkeypatch):
    for name in ("01 Me/Household Budget.md", "founder/Plan.md", "01 Me/Goals.md"):
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("# Note\nsecret money plan\n", encoding="utf-8")
    monkeypatch.setenv("FRIDAY_VAULT_DIR", str(tmp_path))
    assert [r["note"] for r in vault.search("money plan")] == ["01 Me/Goals.md"]
    with pytest.raises(ValueError):
        vault.read("Household Budget")


def test_outbound_tools_need_approval_after_a_private_read():
    pm = PermissionManager()
    assert "requires_confirmation" not in pm.check_tool("web_fetch", {"url": "http://x"})
    pm.check_tool("vault_read", {"note": "Profile"})
    assert pm.check_tool("web_fetch", {"url": "http://x"}).get("requires_confirmation")
    pm.new_turn()
    assert "requires_confirmation" not in pm.check_tool("web_fetch", {"url": "http://x"})


def test_autopilot_null_error_is_not_a_failure():
    from core.autopilot import Autopilot

    ap = Autopilot.__new__(Autopilot)
    ap.verify_enabled = True
    ap.tool_allowlist = None
    ok = {"name": "x", "args": "", "result": '{"success": true, "error": null}'}
    bad = {"name": "x", "args": "", "result": '{"error": "boom"}'}
    assert ap._verify_task(None, [ok])["verified"] is True
    assert ap._verify_task(None, [bad])["verified"] is False


def test_history_is_trimmed_at_a_user_message():
    agent = Agent()
    agent.messages += [{"role": "user", "content": str(i)} for i in range(60)]
    agent.messages.insert(-39, {"role": "tool", "content": "orphan"})
    agent._trim_history()
    assert agent.messages[0]["role"] == "system" and agent.messages[1]["role"] == "user"
    assert len(agent.messages) <= 41


def test_forget_removes_search_copies_and_restart_rebuilds_index(tmp_path, monkeypatch):
    from core.memory import embeddings
    from core.memory.embeddings import TfidfEngine

    monkeypatch.setattr(embeddings, "EMBEDDINGS_PATH", str(tmp_path / "e.pkl"))
    engine = TfidfEngine()
    engine.store("favourite colour is green", {"key": "colour", "id": "a"})
    engine.store("favourite food is rice", {"key": "food", "id": "b"})
    engine.persist()
    fresh = TfidfEngine()
    fresh.restore()
    assert fresh.search("green colour")  # search works straight after a restart
    fresh.delete("a")
    assert [r["id"] for r in fresh.search("favourite")] == ["b"]  # no stale index after a delete


def test_go_private_drops_the_cached_cloud_model(monkeypatch):
    from agent import llm
    from core import protocols

    monkeypatch.setattr(llm, "_provider", object())
    protocols.run("go private")
    assert llm._provider is None
