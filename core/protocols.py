"""Protocols: fixed multi-step routines started by one phrase ("Friday, work mode").

Each is a plain list of steps rather than an LLM plan, so a small local model cannot improvise them.
"""

import asyncio
import glob
import os
import re
import shutil
import time
from datetime import datetime, timedelta

from core import blackout

TRIGGER = (
    r"^\s*(?:(?:hey\s+)?friday[,.!]?\s+)?"
    r"(good morning|work mode|focus mode|(?:end|stop|exit) focus(?: mode)?|focus (?:mode )?off|go private|good ?night)"
    r"(?:[,.!]?\s*friday)?[.!?]*\s*$"
)

_focus = False


def alert_allowed(alert_type: str) -> bool:
    """Focus mode lets only meeting reminders through."""
    return not _focus or alert_type == "meeting_reminder"


def run(said: str) -> str | None:
    match = re.search(TRIGGER, said, re.I)
    if not match:
        return None
    name = match.group(1).lower()
    if name.startswith(("end", "stop", "exit")) or name.endswith("off"):
        name = "focus off"
    elif name == "good night":
        name = "goodnight"
    return PROTOCOLS[name]()


def _weather() -> str | None:
    from core.location import weather_location
    from core.system1 import _handle_weather

    report = _handle_weather("")
    return f"In {weather_location()[2]}: {report}" if report else None


def _headlines() -> str | None:
    from core.system1 import _handle_news

    return _handle_news("")


def _calendar_and_email() -> list[str]:
    from core.auth.google import is_authenticated
    from core.briefing import BriefingEngine

    if not is_authenticated():
        return ["Calendar and email are not connected."]

    async def fetch():
        engine = BriefingEngine()
        return [await engine._get_calendar_text(), await engine._get_email_text()]

    return [text for text in asyncio.run(fetch()) if text]


def _next_meeting(start: datetime, end: datetime) -> str | None:
    """First timed meeting starting in the window, or None if there is none or no calendar."""
    from core.auth.google import get_calendar_service, is_authenticated

    try:
        if not is_authenticated():
            return None
        events = (
            get_calendar_service()
            .events()
            .list(
                calendarId="primary",
                timeMin=start.astimezone().isoformat(),
                timeMax=end.astimezone().isoformat(),
                maxResults=5,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
        for event in events.get("items", []):
            begins = event["start"].get("dateTime")
            if begins and datetime.fromisoformat(begins) >= start.astimezone():
                at = datetime.fromisoformat(begins).astimezone().strftime("%I:%M %p").lstrip("0")
                return f"{event.get('summary', 'Untitled meeting')} at {at}"
    except Exception:
        return None
    return None


def _open(app: str) -> bool:
    """Open an app by its Start Menu name (Windows) or command name."""
    for root in (os.getenv("APPDATA"), os.getenv("PROGRAMDATA")):
        if not root:
            continue
        pattern = os.path.join(glob.escape(root), "Microsoft", "Windows", "Start Menu", "Programs", "**")
        found = glob.glob(os.path.join(pattern, glob.escape(app) + ".lnk"), recursive=True)
        target = found[0] if found else None
        if target:
            os.startfile(target)  # type: ignore[attr-defined]
            return True
    command = shutil.which(app)
    if command and os.name == "nt":
        os.startfile(command)  # type: ignore[attr-defined]
        return True
    return False


def _good_morning() -> str:
    parts = [f"Good morning. It's {time.strftime('%I:%M %p').lstrip('0')}."]
    if blackout.is_blackout():
        parts.append("Blackout mode is on, so I skipped weather, news, calendar and email.")
    else:
        parts.append(_weather() or "I couldn't get the weather.")
        parts.extend(_calendar_and_email())
        parts.append(_headlines() or "I couldn't get the headlines.")
    return "\n".join(parts)


def _work_mode() -> str:
    import config.providers  # noqa: F401  # loads .env

    apps = [a.strip() for a in os.getenv("FRIDAY_WORK_APPS", "").split(";") if a.strip()]
    opened, missing = [], []
    for app in apps:
        try:
            (opened if _open(app) else missing).append(app)
        except OSError:
            missing.append(app)
    parts = ["Work mode."]
    if opened:
        parts.append(f"Opening {' and '.join(opened)}.")
    if missing:
        parts.append(f"I couldn't find {' or '.join(missing)}.")
    if not apps:
        parts.append("No work apps are set. Add FRIDAY_WORK_APPS to your .env file.")
    if not blackout.is_blackout():
        meeting = _next_meeting(datetime.now(), datetime.now() + timedelta(hours=12))
        if meeting:
            parts.append(f"Next up: {meeting}.")
    try:
        import psutil

        parts.append(f"CPU is at {psutil.cpu_percent(0.2):.0f}%, memory at {psutil.virtual_memory().percent:.0f}%.")
    except ImportError:
        pass
    return " ".join(parts)


def _focus_mode() -> str:
    global _focus
    _focus = True
    return "Focus mode on. Only meeting reminders will interrupt you. Say focus off when you're done."


def _focus_off() -> str:
    global _focus
    _focus = False
    return "Focus mode off. Warnings and email alerts are back."


def _go_private() -> str:
    blackout.set_blackout(True)
    return "Going private. Blackout mode is on, so everything stays on this computer. Turn it off in Settings."


def _goodnight() -> str:
    from core.diary import get_diary

    entries = re.findall(r"^## .* — conversation\n\n(.+)$", get_diary().read(), re.M)
    topics = [t for t in dict.fromkeys(entries) if not re.search(TRIGGER, t, re.I)]
    parts = ["Goodnight."]
    if topics:
        parts.append(f"Today you asked me about: {'; '.join(t.rstrip('.?!') for t in topics[-3:])}.")
    if not blackout.is_blackout():
        tomorrow = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        meeting = _next_meeting(tomorrow, tomorrow + timedelta(days=1))
        if meeting:
            parts.append(f"Tomorrow starts with {meeting}.")
    return " ".join(parts)


PROTOCOLS = {
    "good morning": _good_morning,
    "work mode": _work_mode,
    "focus mode": _focus_mode,
    "focus off": _focus_off,
    "go private": _go_private,
    "goodnight": _goodnight,
}
