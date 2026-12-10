import re

import pytest

import core.blackout
from core import protocols
from core.location import weather_location
from core.system1 import build_default_system1


@pytest.mark.parametrize(
    "said,name",
    [
        ("Good morning.", "good morning"),
        ("Hey Friday, work mode", "work mode"),
        ("friday focus mode", "focus mode"),
        ("Focus off", "focus off"),
        ("Go private!", "go private"),
        ("Good night, Friday.", "goodnight"),
    ],
)
def test_phrases_run_their_protocol(monkeypatch, said, name):
    monkeypatch.setattr(protocols, "PROTOCOLS", {k: lambda k=k: k for k in protocols.PROTOCOLS})
    result = build_default_system1().route(said)
    assert result is not None and result["reflex"] == "protocol" and result["content"] == name


@pytest.mark.parametrize("said", ["what is a good morning routine", "explain focus mode on phones", "go private repo"])
def test_ordinary_sentences_do_not_run_a_protocol(said):
    assert not re.search(protocols.TRIGGER, said, re.I)


def test_focus_mode_keeps_only_meeting_reminders():
    protocols.PROTOCOLS["focus mode"]()
    assert protocols.alert_allowed("meeting_reminder")
    assert not protocols.alert_allowed("system_high_memory")
    assert not protocols.alert_allowed("email_urgent")
    protocols.PROTOCOLS["focus off"]()
    assert protocols.alert_allowed("system_high_memory")


def test_go_private_turns_on_blackout(monkeypatch):
    calls: list[bool] = []
    monkeypatch.setattr(core.blackout, "set_blackout", lambda on: calls.append(on))
    protocols.PROTOCOLS["go private"]()
    assert calls == [True]


def test_work_mode_reports_apps_it_could_not_open(monkeypatch):
    monkeypatch.setenv("FRIDAY_WORK_APPS", "Notes; No Such App")
    monkeypatch.setattr(protocols, "_open", lambda app: app == "Notes")
    monkeypatch.setattr(protocols, "_next_meeting", lambda *a: None)
    reply = protocols.PROTOCOLS["work mode"]()
    assert "Opening Notes." in reply and "I couldn't find No Such App." in reply


def test_good_morning_stays_offline_in_blackout(monkeypatch):
    def network():
        raise AssertionError("network used during blackout")

    monkeypatch.setattr(core.blackout, "is_blackout", lambda: True)
    for name in ("_weather", "_headlines", "_calendar_and_email"):
        monkeypatch.setattr(protocols, name, network)
    assert "Blackout mode is on" in protocols.PROTOCOLS["good morning"]()


def test_weather_location_from_env(monkeypatch):
    monkeypatch.setenv("FRIDAY_LATITUDE", "10.5")
    monkeypatch.setenv("FRIDAY_LONGITUDE", "-20")
    monkeypatch.setenv("FRIDAY_CITY", "Testville")
    assert weather_location() == (10.5, -20.0, "Testville")
    monkeypatch.setenv("FRIDAY_LATITUDE", "north")
    assert weather_location()[2] == "Islamabad"
