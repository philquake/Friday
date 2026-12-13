from typing import Any

from core import vault
from plugins.base import ToolPlugin


class VaultSearchPlugin(ToolPlugin):
    name = "vault_search"
    description = (
        "Search the user's Obsidian vault (their second brain: profile, goals, projects, decisions, study and "
        "daily notes). Use it first for any question about the user or their work."
    )
    category = "memory"

    def get_parameters_schema(self):
        return {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Words to look for, e.g. 'career goals'"}},
            "required": ["query"],
        }

    def execute(self, query: str) -> dict[str, Any]:
        try:
            results = vault.search(query)
        except (ValueError, OSError) as e:
            return {"error": str(e)}
        return {"results": results, "count": len(results)}


class VaultReadPlugin(ToolPlugin):
    name = "vault_read"
    description = "Read one note from the user's Obsidian vault, by title (as in a [[link]]) or path in the vault."
    category = "memory"

    def get_parameters_schema(self):
        return {
            "type": "object",
            "properties": {"note": {"type": "string", "description": "Note title or path, e.g. 'Profile'"}},
            "required": ["note"],
        }

    def execute(self, note: str) -> dict[str, Any]:
        try:
            return vault.read(note)
        except (ValueError, OSError) as e:
            return {"error": str(e)}


class VaultNotePlugin(ToolPlugin):
    name = "vault_note"
    description = (
        "Save one short fact or idea about the user to the inbox of their Obsidian vault. "
        "Use it when they ask you to remember or note something. Never save passwords, money details or contacts."
    )
    category = "memory"

    def get_parameters_schema(self):
        return {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "The fact to save, in one sentence"}},
            "required": ["text"],
        }

    def execute(self, text: str) -> dict[str, Any]:
        try:
            return vault.capture(text)
        except (ValueError, OSError) as e:
            return {"error": str(e)}
