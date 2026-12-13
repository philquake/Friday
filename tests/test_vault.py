"""Obsidian vault search, read and capture, against a temporary vault."""

import pytest

from core import vault
from core.system1 import _handle_memory_recall


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name, text in {
        "01 Me/Profile.md": "---\ntype: me\n---\n# Profile\n\n## Running\nTraining for a sailing exam.\n",
        "03 Projects/Lantern.md": "# Lantern\n\nA reading app.\n",
        ".trash/Old.md": "# Old\nsailing\n",
        "Templates/Daily.md": "# {{date}}\nsailing\n",
    }.items():
        path = tmp_path / "vault" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (tmp_path / "secret.md").write_text("outside", encoding="utf-8")
    monkeypatch.setenv("FRIDAY_VAULT_DIR", str(tmp_path / "vault"))
    return tmp_path / "vault"


def test_search_finds_section_and_skips_hidden_and_templates(root):
    results = vault.search("what about my sailing?")
    assert [(r["note"], r["heading"]) for r in results] == [("01 Me/Profile.md", "Running")]


def test_read_by_link_title(root):
    assert "reading" in vault.read("[[lantern]]")["text"]


@pytest.mark.parametrize("note", ["../secret", "{outside}", ".trash/Old"])
def test_read_stays_inside_vault(root, note):
    with pytest.raises(ValueError):
        vault.read(note.replace("{outside}", str(root.parent / "secret")))


def test_capture_only_appends_one_line(root):
    vault.capture("likes tea")
    path = root / vault.CAPTURE_NOTE
    before = path.read_text(encoding="utf-8")
    vault.capture("runs\n## Fake heading")
    after = path.read_text(encoding="utf-8")
    assert after.startswith(before)
    assert after[len(before) :].count("\n") == 1
    assert "\n## Fake" not in after


def test_unconfigured_vault_says_how_to_set_it(monkeypatch):
    monkeypatch.delenv("FRIDAY_VAULT_DIR", raising=False)
    with pytest.raises(ValueError, match="FRIDAY_VAULT_DIR"):
        vault.search("anything")


def test_memory_shortcut_steps_aside_for_the_vault(root):
    assert _handle_memory_recall("what do you know about me") is None


def test_profile_digest_strips_frontmatter_skips_missing_and_caps(root):
    (root / "01 Me").mkdir(exist_ok=True)
    (root / "01 Me" / "Goals.md").write_text("---\nupdated: 2026-12-04\n---\n" + "goal " * 600, encoding="utf-8")
    (root / "01 Me" / "Household Budget.md").write_text("private figure", encoding="utf-8")
    digest = vault.profile_digest()
    assert "Profile (updated unknown)" in digest and "Goals (updated 2026-12-04)" in digest
    assert "type: me" not in digest and "private figure" not in digest and "Skills" not in digest
    assert "[shortened]" in digest and len(digest) < 3500


def test_agent_prompt_follows_note_edits_without_growing(root):
    from agent.core import Agent

    agent = Agent()
    assert "sailing exam" in agent.messages[0]["content"]
    (root / "01 Me" / "Profile.md").write_text("# Profile\nNow learning Rust.\n", encoding="utf-8")
    list(agent.run("what time is it"))  # a reflex answers, so no model is called
    assert "learning Rust" in agent.messages[0]["content"]
    assert sum(m["role"] == "system" for m in agent.messages) <= 2  # prompt + at most one memory context
