"""Obsidian vault access: search notes, read one, and capture new facts in the vault's inbox.

Set ``FRIDAY_VAULT_DIR`` to the vault folder. Notes are read straight from disk, so answers are
always current and nothing is copied into Friday's own memory stores.
"""

import math
import os
import re
from datetime import date
from pathlib import Path

CAPTURE_NOTE = "00 Inbox/From Friday.md"
# Finance notes stay out: this text goes to the model with every message.
_PROFILE_NOTES = ("01 Me/Profile", "01 Me/Goals", "01 Me/Skills")
_DIGEST_CHARS = 1500
# Finance and founder papers are off limits to the model, per the vault's own rules.
_SKIPPED_FOLDERS = {"Templates", "founder"}
_SKIPPED_NOTE_WORDS = re.compile(r"(?i)\b(budget|debt|financ\w*|salary|bank)\b")
_SECTION_CHARS = 700
_NOTE_CHARS = 12_000
_CAPTURE_CHARS = 500
_STOPWORDS = frozenset(
    "the and for are was what when where which who how why did does about with from that this have has "
    "you your can will its any all not our".split()
)


def vault_dir() -> Path | None:
    """The configured vault folder, or None when it is unset or missing."""
    raw = os.environ.get("FRIDAY_VAULT_DIR", "").strip()
    path = Path(raw).expanduser() if raw else None
    return path.resolve() if path and path.is_dir() else None


def _require_vault() -> Path:
    root = vault_dir()
    if root is None:
        raise ValueError("Vault not configured: set FRIDAY_VAULT_DIR to your Obsidian vault folder in .env")
    return root


def _is_skipped(relative: Path) -> bool:
    # Hidden folders hold Obsidian's settings and trash; templates are placeholders, not facts.
    return (
        any(part.startswith(".") for part in relative.parts)
        or relative.parts[0] in _SKIPPED_FOLDERS
        or bool(_SKIPPED_NOTE_WORDS.search(relative.stem))
    )


def _notes(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.md") if not _is_skipped(p.relative_to(root)))


def _body(text: str) -> str:
    return re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", "", text, flags=re.DOTALL)


def _sections(text: str):
    """Yield (heading, body) pairs, ignoring YAML frontmatter."""
    text = _body(text)
    for block in re.split(r"(?m)^(?=#{1,6} )", text):
        if block := block.strip():
            first = block.splitlines()[0]
            yield (first.lstrip("# ") if first.startswith("#") else ""), block


def profile_digest() -> str:
    """Key facts about the user for the system prompt, or "" when the vault or notes are missing."""
    root = vault_dir()
    parts = []
    for name in _PROFILE_NOTES:
        path = root / f"{name}.md" if root else None
        if not path or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        updated = re.search(r"(?m)^updated:\s*(\S+)", text)
        body = _body(text).strip()
        cut = " [shortened]" if len(body) > _DIGEST_CHARS else ""
        parts.append(
            f"### {Path(name).name} (updated {updated.group(1) if updated else 'unknown'})\n{body[:_DIGEST_CHARS]}{cut}"
        )
    if not parts:
        return ""
    return (
        "WHAT YOU KNOW ABOUT THE USER (from their notes; may be out of date, so check the date and use vault_search for more):\n\n"
        + "\n\n".join(parts)
    )


def search(query: str, top_k: int = 5) -> list[dict]:
    """Best-matching note sections: rarer words count more, and title or heading hits count double."""
    root = _require_vault()
    words = {w for w in re.findall(r"\w+", query.lower()) if len(w) > 2 and w not in _STOPWORDS}
    terms = [re.compile(rf"\b{re.escape(w.removesuffix('s') if len(w) > 3 else w)}") for w in words]
    if not terms:
        return []
    # shortcut: reads every note on each query; add an index if the vault grows past a few thousand notes.
    sections = []
    for path in _notes(root):
        for heading, body in _sections(path.read_text(encoding="utf-8", errors="replace")):
            title = f"{path.stem} {heading}".lower()
            sections.append((path.relative_to(root).as_posix(), heading, body, title, body.lower()))
    found = [[bool(t.search(title) or t.search(body)) for t in terms] for *_, title, body in sections]
    weight = [math.log(1 + len(sections) / max(sum(row[i] for row in found), 1)) for i in range(len(terms))]
    scored = []
    for (note, heading, body, title, _), row in zip(sections, found, strict=True):
        score = sum(weight[i] * (2 if terms[i].search(title) else 1) for i, hit in enumerate(row) if hit)
        if score:
            scored.append((score, note, heading, body))
    scored.sort(key=lambda s: -s[0])
    return [{"note": n, "heading": h, "text": b[:_SECTION_CHARS]} for _, n, h, b in scored[: max(top_k, 1)]]


def read(note: str) -> dict:
    """Read one note by title (as written in a [[link]]) or by its path inside the vault."""
    root = _require_vault()
    name = note.strip().strip("[]").split("|")[0].split("#")[0].strip().removesuffix(".md")
    path = (root / f"{name}.md").resolve()
    if not path.is_relative_to(root) or _is_skipped(path.relative_to(root)):
        raise ValueError(f"'{note}' is not a note inside the vault")
    if not path.is_file():
        path = next((p for p in _notes(root) if p.stem.casefold() == name.casefold()), None)
        if path is None:
            raise ValueError(f"No note called '{note}'")
    text = path.read_text(encoding="utf-8", errors="replace")
    return {
        "note": path.relative_to(root).as_posix(),
        "text": text[:_NOTE_CHARS],
        "truncated": len(text) > _NOTE_CHARS,
    }


def capture(text: str) -> dict:
    """Append one dated line to Friday's inbox note. Never edits or removes anything."""
    root = _require_vault()
    # One line only, so a captured fact cannot add headings or frontmatter.
    line = " ".join(text.split())[:_CAPTURE_CHARS]
    if not line:
        raise ValueError("Nothing to save")
    path = root / CAPTURE_NOTE
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "" if path.exists() else "# From Friday\n\nThings Friday was asked to remember. File or delete them.\n\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{header}- {date.today().isoformat()}: {line}\n")
    return {"success": True, "note": CAPTURE_NOTE, "saved": line}
