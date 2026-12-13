"""Launcher helpers in main.py: duplicate-start probe and whole-tree shutdown."""

import subprocess
import sys
import time

import pytest

import main


def test_already_running_needs_a_friday_health_reply(monkeypatch):
    class Reply:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return self.body

    monkeypatch.setattr(main.urllib.request, "urlopen", lambda url, timeout: Reply(b'{"status":"ok"}'))
    assert main._already_running() is True
    monkeypatch.setattr(main.urllib.request, "urlopen", lambda url, timeout: Reply(b"<html>other app</html>"))
    assert main._already_running() is False

    def refuse(url, timeout):
        raise OSError

    monkeypatch.setattr(main.urllib.request, "urlopen", refuse)
    assert main._already_running() is False


@pytest.mark.skipif(sys.platform != "win32", reason="taskkill tree kill is the Windows path")
def test_stop_kills_the_children_of_the_process_too(tmp_path):
    marker = tmp_path / "child.pid"
    child = f"import os,time;open(r'{marker}','w').write(str(os.getpid()));time.sleep(60)"
    parent = f"import subprocess,sys,time;subprocess.Popen([sys.executable,'-c',{child!r}],stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL);time.sleep(60)"
    proc = subprocess.Popen(
        [sys.executable, "-c", parent], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    for _ in range(50):
        if marker.exists() and marker.read_text():
            break
        time.sleep(0.1)
    grandchild = int(marker.read_text())
    main._stop(proc)
    proc.wait(timeout=10)
    time.sleep(0.5)
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {grandchild}"], stdin=subprocess.DEVNULL, capture_output=True, text=True
    ).stdout
    assert str(grandchild) not in out
