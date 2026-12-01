from __future__ import annotations

import time
from typing import Any

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.color_picker.copier import copy_text

MAX_SNIPPETS = 500
MAX_TITLE, MAX_TRIGGER, MAX_BODY = 80, 32, 20000
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")
SCHEMA = """CREATE TABLE IF NOT EXISTS snippets (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, trigger TEXT NOT NULL DEFAULT '', body TEXT NOT NULL,
    updated REAL NOT NULL)"""


def expand(body: str, now: time.struct_time) -> str:
    """Remplace les variables. Une accolade inconnue reste telle quelle."""
    values = {
        "{date}": time.strftime("%d/%m/%Y", now),
        "{heure}": time.strftime("%H:%M", now),
        "{jour}": f"{DAYS[now.tm_wday]} {now.tm_mday} {MONTHS[now.tm_mon - 1]} {now.tm_year}",
        "{date-iso}": time.strftime("%Y-%m-%d", now),
    }
    for name, value in values.items():
        body = body.replace(name, value)
    return body


class SnippetsModule(Module):
    async def start(self) -> None:
        self._db = self.ctx.database().connection
        self._db.execute(SCHEMA)

    # -- actions ------------------------------------------------------------------------

    @action("list")
    def list_snippets(self, params: dict[str, Any]) -> dict[str, Any]:
        rows = self._db.execute("SELECT * FROM snippets ORDER BY title COLLATE NOCASE").fetchall()
        return {"snippets": [dict(row) for row in rows]}

    @action()
    def save(self, params: dict[str, Any]) -> dict[str, Any]:
        """Crée (sans ``id``) ou modifie un extrait."""
        title = str(params.get("title") or "").strip()[:MAX_TITLE]
        trigger = str(params.get("trigger") or "").strip()[:MAX_TRIGGER]
        body = str(params.get("body") or "")
        if not body.strip():
            raise ActionError("Le texte est vide")
        if len(body) > MAX_BODY:
            raise ActionError(f"Texte trop long ({MAX_BODY} caractères au plus)")
        if any(char.isspace() for char in trigger):
            raise ActionError("L'abréviation ne contient pas d'espace")
        title = title or body.strip().splitlines()[0][:MAX_TITLE]
        snippet_id = params.get("id")
        if snippet_id is not None:
            snippet_id = self._get(snippet_id)["id"]
        if trigger:
            other = self._db.execute("SELECT id FROM snippets WHERE trigger = ? COLLATE NOCASE", (trigger,)).fetchone()
            if other is not None and other["id"] != snippet_id:
                raise ActionError(f"« {trigger} » sert déjà à un autre extrait")
        with self._db:
            if snippet_id is None:
                if self._db.execute("SELECT count(*) FROM snippets").fetchone()[0] >= MAX_SNIPPETS:
                    raise ActionError(f"{MAX_SNIPPETS} extraits au plus")
                cursor = self._db.execute("INSERT INTO snippets (title, trigger, body, updated) VALUES (?, ?, ?, ?)",
                                          (title, trigger, body, time.time()))
                snippet_id = cursor.lastrowid
            else:
                self._db.execute("UPDATE snippets SET title = ?, trigger = ?, body = ?, updated = ? WHERE id = ?",
                                 (title, trigger, body, time.time(), snippet_id))
        self.ctx.emit("changed", {})
        return {**self.list_snippets({}), "id": int(snippet_id)}

    @action()
    def delete(self, params: dict[str, Any]) -> dict[str, Any]:
        snippet = self._get(params.get("id"))
        with self._db:
            self._db.execute("DELETE FROM snippets WHERE id = ?", (snippet["id"],))
        self.ctx.emit("changed", {})
        return self.list_snippets({})

    @action()
    async def copy(self, params: dict[str, Any]) -> dict[str, Any]:
        snippet = self._get(params.get("id"))
        if not await copy_text(self.ctx, expand(snippet["body"], time.localtime())):
            raise ActionError("Rien ne permet d'écrire le presse-papiers ici")
        return {"text": snippet["title"]}

    @action()
    async def insert(self, params: dict[str, Any]) -> dict[str, Any]:
        """Colle l'extrait dans l'appli active ; à défaut, le copie."""
        snippet = self._get(params.get("id"))
        if not self.ctx.is_module_running("paste_plain"):
            return {**await self.copy(params), "copied": True}
        await self.ctx.call_module("paste_plain", "paste", {"text": expand(snippet["body"], time.localtime())})
        return {"text": snippet["title"], "copied": False}

    def _get(self, snippet_id: Any) -> dict[str, Any]:
        row = None
        if isinstance(snippet_id, float) and snippet_id.is_integer():  # nombre venu du QML
            snippet_id = int(snippet_id)
        if isinstance(snippet_id, int) and not isinstance(snippet_id, bool):
            row = self._db.execute("SELECT * FROM snippets WHERE id = ?", (snippet_id,)).fetchone()
        if row is None:
            raise ActionError("Extrait introuvable")
        return dict(row)
