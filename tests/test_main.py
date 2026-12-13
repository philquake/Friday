import pytest

from main import _ensure_voice, _launch_ui


@pytest.fixture(autouse=True)
def no_voice_download(monkeypatch):
    monkeypatch.setattr("voice.kokoro_tts.ensure_model", lambda: True)


def test_ensure_voice_skips_in_blackout_and_survives_failure(monkeypatch):
    calls: list[int] = []

    def offline():
        calls.append(1)
        raise OSError("offline")

    monkeypatch.setattr("voice.kokoro_tts.ensure_model", offline)
    monkeypatch.setattr("core.blackout.is_blackout", lambda: True)
    _ensure_voice()
    assert calls == []

    monkeypatch.setattr("core.blackout.is_blackout", lambda: False)
    _ensure_voice()
    assert calls == [1]


def test_launch_ui_builds_commands(monkeypatch):
    """--ui should spawn the API server and frontend dev server, then open the browser."""
    spawned: list[list[str]] = []
    opened: list[str] = []

    class FakeProc:
        def __init__(self, cmd):
            self._cmd = cmd
            self._polls = 0

        def poll(self):
            self._polls += 1
            return None if self._polls < 3 else 0

        def terminate(self):
            self._terminated = True

    def fake_popen(cmd, **kwargs):
        spawned.append(cmd)
        return FakeProc(cmd)

    def fake_sleep(_secs):
        pass

    def fake_open(url):
        opened.append(url)

    monkeypatch.setattr("main._already_running", lambda: False)
    monkeypatch.setattr("main._stop", lambda p: p.terminate())
    monkeypatch.setattr("main.subprocess.Popen", fake_popen)
    monkeypatch.setattr("main.time.sleep", fake_sleep)
    monkeypatch.setattr("main.webbrowser.open", fake_open)
    monkeypatch.setattr("main.os.path.exists", lambda _p: False)  # no Electron installed -> browser fallback
    monkeypatch.setattr("main.os.path.isfile", lambda _p: False)  # no UI build -> Vite

    _launch_ui()

    assert len(spawned) == 2
    assert "api_server.py" in " ".join(spawned[0])
    assert any("dev" in str(c) for c in spawned[1])
    assert opened == ["http://localhost:5173"]


def _electron_run(monkeypatch, built):
    spawned: list[tuple[list[str], dict]] = []
    opened: list[str] = []

    class FakeProc:
        def __init__(self):
            self._polls = 0

        def poll(self):
            self._polls += 1
            return None if self._polls < 3 else 0

        def wait(self):
            return 0

        def terminate(self):
            pass

    class FakeFile:
        def close(self):
            pass

    def fake_popen(cmd, **kwargs):
        spawned.append((cmd, kwargs))
        return FakeProc()

    monkeypatch.setattr("main._already_running", lambda: False)
    monkeypatch.setattr("main._stop", lambda p: p.terminate())
    monkeypatch.setattr("main.subprocess.Popen", fake_popen)
    monkeypatch.setattr("main.time.sleep", lambda _s: None)
    monkeypatch.setattr("main.webbrowser.open", opened.append)
    monkeypatch.setattr("main.os.path.exists", lambda _p: True)
    monkeypatch.setattr("main.os.path.isfile", lambda _p: built)
    monkeypatch.setattr("main.os.makedirs", lambda *a, **k: None)
    monkeypatch.setattr("main.open", lambda *a, **k: FakeFile(), raising=False)
    monkeypatch.setenv("ELECTRON_RUN_AS_NODE", "1")

    _launch_ui()
    return spawned, opened


def test_built_app_leaves_the_server_to_electron(monkeypatch):
    spawned, opened = _electron_run(monkeypatch, built=True)
    assert len(spawned) == 1 and "electron" in spawned[0][0][0].lower()
    assert "ELECTRON_RUN_AS_NODE" not in spawned[0][1]["env"]
    assert opened == []


def test_unbuilt_electron_run_uses_vite_and_logs(monkeypatch):
    spawned, opened = _electron_run(monkeypatch, built=False)
    assert len(spawned) == 3
    api_kwargs, front_kwargs = spawned[0][1], spawned[1][1]
    assert api_kwargs["stdout"] is not None and front_kwargs["stdout"] is not None  # for the console drawer
    assert "FRIDAY_PARENT_PID" in api_kwargs["env"]
    assert opened == []
