import sys

import pytest

sys.path.insert(0, r"F:\Projects\Friday")


@pytest.fixture(autouse=True)
def _temp_blackout_store(tmp_path, monkeypatch):
    # Tests toggle blackout; never write the user's real setting or leak it into other tests.
    from core import blackout

    monkeypatch.setattr(blackout, "_STORE_PATH", str(tmp_path / "blackout.json"))
    monkeypatch.setattr(blackout, "_enabled", False)


@pytest.fixture(autouse=True)
def _restore_permissions():
    # The permission manager is a process-wide singleton.
    from core.security import get_permission_manager

    perm = get_permission_manager()
    before = (perm._interactive_mode, set(perm._allowed_tools), set(perm._denied_tools))
    yield
    perm._interactive_mode, perm._allowed_tools, perm._denied_tools = before


@pytest.fixture(autouse=True)
def _no_real_vault(tmp_path, monkeypatch):
    # A non-empty missing path, so loading .env cannot point tests at the real notes.
    monkeypatch.setenv("FRIDAY_VAULT_DIR", str(tmp_path / "no-vault"))
