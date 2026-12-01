from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn.errors import ActionError, SaturnError
from saturn.module import Module, action
from saturn.modules.color_picker.copier import copy_text
from saturn.modules.command_bar import calc, files
from saturn.modules.island.catalog import CATALOG, GNOME_ONLY

MAX_RESULTS = 30
#: L'index des fichiers est refait quand il vieillit, et oublié quand on ne s'en sert plus.
INDEX_AGE = 300.0
INDEX_IDLE = 600.0
TIMER = re.compile(r"^(?:minuteur|timer|rappel)\s+(\d+(?:[.,]\d+)?)\s*(s|sec|secondes?|m|min|minutes?|h|heures?)?\s*(.*)$", re.IGNORECASE)
SCHEMA = "CREATE TABLE IF NOT EXISTS used (id TEXT PRIMARY KEY, count INTEGER NOT NULL, last REAL NOT NULL)"


def match(text: str, words: list[str]) -> float:
    """0 si un mot manque ; plus haut si le début du nom, puis d'un de ses mots, correspond."""
    name = files.fold(text)
    parts = re.split(r"[\s\-_.]+", name)
    score = 0.0
    for word in words:
        if name.startswith(word):
            score += 30
        elif any(part.startswith(word) for part in parts):
            score += 22
        elif word in name:
            score += 10
        elif len(word) > 1 and "".join(part[:1] for part in parts).startswith(word):
            score += 14  # initiales : « vsc » pour Visual Studio Code
        else:
            return 0.0
    return score / len(words) + max(0.0, 8 - len(name) / 4)


class CommandBarModule(Module):
    async def start(self) -> None:
        self._db = self.ctx.database().connection
        self._db.execute(SCHEMA)
        self._apps: list[dict[str, str]] | None = None
        self._monitor = Gio.AppInfoMonitor.get()
        self._monitor_id = self._monitor.connect("changed", self._forget_apps)
        self._index: list[tuple[str, str]] = []
        self._indexed = float("-inf")
        self._used_at = 0.0
        self._indexing: asyncio.Task[None] | None = None
        self._release: asyncio.TimerHandle | None = None

    async def stop(self) -> None:
        self._monitor.disconnect(self._monitor_id)
        if self._release is not None:
            self._release.cancel()
        if self._indexing is not None:
            self._indexing.cancel()
            await asyncio.gather(self._indexing, return_exceptions=True)

    def on_setting_changed(self, key: str, value: Any) -> None:
        if key in {"files", "folders"}:
            self._index, self._indexed = [], float("-inf")

    # -- actions --------------------------------------------------------------------------

    @action()
    async def search(self, params: dict[str, Any]) -> dict[str, Any]:
        query = str(params.get("query") or "").strip()[:200]
        self._touch()
        if not query:
            return {"query": query, "results": self._frequent()}
        words = files.fold(query).split()
        results = [*self._calculations(query), *self._timers(query), *self._applications(words), *self._commands(words)]
        results += await self._snippets(query, words)
        results += await self._clipboard(query, words)
        results += self._files(words)
        if self.ctx.setting("learn"):
            used = {row["id"]: row["count"] for row in self._db.execute("SELECT id, count FROM used")}
            for result in results:
                result["score"] += min(18.0, 3.0 * used.get(result["id"], 0))
        results.sort(key=lambda result: -result["score"])
        return {"query": query, "results": results[:MAX_RESULTS]}

    @action()
    def prepare(self, _params: dict[str, Any]) -> dict[str, Any]:
        """À l'ouverture de la barre : prépare l'index sans attendre la première lettre."""
        self._touch()
        return {}

    @action()
    def used(self, params: dict[str, Any]) -> dict[str, Any]:
        """L'interface a ouvert elle-même un résultat."""
        self._remember(str(params.get("id") or ""))
        return {}

    @action()
    async def run(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ouvre une application ou un fichier, ou copie un résultat."""
        result_id = str(params.get("id") or "")
        kind, _, target = result_id.partition(":")
        if kind == "app":
            self._launch(target)
        elif kind == "file":
            path = Path(target)
            if not path.is_absolute() or not path.exists():
                raise ActionError("Ce fichier n'existe plus")
            self._open(path.parent if params.get("folder") else path)
        elif kind == "text":
            if not await copy_text(self.ctx, target):
                raise ActionError("Rien ne permet d'écrire le presse-papiers ici")
            return {"text": target}
        else:
            raise ActionError("Résultat inconnu")
        self._remember(result_id)
        return {}

    @action()
    def forget(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Oublie ce qui a été ouvert."""
        with self._db:
            self._db.execute("DELETE FROM used")
        return {}

    # -- fournisseurs -----------------------------------------------------------------------

    @staticmethod
    def _result(result_id: str, kind: str, title: str, subtitle: str, icon: str, score: float, **extra: Any) -> dict[str, Any]:
        return {"id": result_id, "kind": kind, "title": title, "subtitle": subtitle, "icon": icon, "score": float(score), **extra}

    def _calculations(self, query: str) -> list[dict[str, Any]]:
        converted = calc.convert(query)
        if converted is not None:
            value, unit = converted
            text = value if isinstance(value, str) else calc.show(value)
            copied = value if isinstance(value, str) else calc.plain(value)
            return [self._result(f"text:{copied}", "text", f"{text} {unit}".strip(), "Conversion  ·  Entrée pour copier", "arrow-right-left", 200)]
        value = calc.evaluate(query)
        if value is None:
            return []
        return [self._result(f"text:{calc.plain(value)}", "text", calc.show(value), "Calcul  ·  Entrée pour copier", "calculator", 200)]

    def _timers(self, query: str) -> list[dict[str, Any]]:
        found = TIMER.match(query)
        if not found or not self.ctx.is_module_running("timer"):
            return []
        amount = float(found[1].replace(",", "."))
        unit = (found[2] or "min")[0].lower()
        seconds = amount * {"s": 1, "m": 60, "h": 3600}[unit]
        if not 1 <= seconds <= 86400:
            return []
        label = found[3].strip()[:60]
        name = {"s": "s", "m": "min", "h": "h"}[unit]
        return [self._result("timer", "timer", f"Minuteur de {calc.show(amount)} {name}", label or "Démarrer", "timer", 180,
                             seconds=float(seconds), label=label)]

    def _all_apps(self) -> list[dict[str, str]]:
        if self._apps is None:
            self._apps = []
            for app in Gio.AppInfo.get_all():
                if not app.should_show() or not app.get_id():
                    continue
                icon = app.get_icon()
                keywords = app.get_keywords() if hasattr(app, "get_keywords") else []
                self._apps.append({
                    "id": app.get_id(), "name": app.get_display_name() or app.get_name() or app.get_id(),
                    "about": app.get_description() or "", "keywords": " ".join(keywords or []),
                    "generic": (app.get_generic_name() or "") if hasattr(app, "get_generic_name") else "",
                    "icon": icon.to_string() or "" if icon else "",
                })
        return self._apps

    def _forget_apps(self, *_args: Any) -> None:
        self._apps = None

    def _applications(self, words: list[str]) -> list[dict[str, Any]]:
        found = []
        for app in self._all_apps():
            score = match(app["name"], words)
            if not score:
                # Le nom générique ou un mot-clé comptent, mais moins que le nom.
                other = max(match(app["generic"], words), match(app["keywords"], words))
                score = other * 0.5
            if score:
                found.append(self._result(f"app:{app['id']}", "app", app["name"], app["generic"] or app["about"] or "Application",
                                          "", 60 + score, gicon=app["icon"]))
        return found

    def _commands(self, words: list[str]) -> list[dict[str, Any]]:
        """Ce que montre l'îlot, et les pages de réglages des fonctions actives."""
        found = []
        for item in CATALOG:
            if item.id in GNOME_ONLY and str(self.ctx.env.family) != "gnome":
                continue
            if item.modules and not any(self.ctx.is_module_running(module) for module in item.modules):
                continue
            score = match(item.label, words)
            if score:
                found.append(self._result(
                    f"item:{item.id}", "item", item.label, "Saturn", item.icon, 50 + score,
                    item={"id": item.id, "label": item.label, "icon": item.icon, "kind": item.kind, "target": item.target}))
        score = match("Réglages de Saturn", words)
        if score:
            found.append(self._result("settings:", "settings", "Réglages de Saturn", "Saturn", "settings", 45 + score, target=""))
        return found

    async def _snippets(self, query: str, words: list[str]) -> list[dict[str, Any]]:
        if not self.ctx.is_module_running("snippets"):
            return []
        found = []
        for snippet in (await self.ctx.call_module("snippets", "list"))["snippets"]:
            exact = bool(snippet["trigger"]) and snippet["trigger"].casefold() == query.casefold()
            score = 120 if exact else match(snippet["title"], words) or match(snippet["trigger"], words) or 0.6 * match(snippet["body"][:200], words)
            if score:
                preview = " ".join(snippet["body"].split())[:90]
                found.append(self._result(f"snippet:{snippet['id']}", "snippet", snippet["title"], preview, "text-quote",
                                          (40 if not exact else 60) + score, snippet=int(snippet["id"])))
        return found

    async def _clipboard(self, query: str, words: list[str]) -> list[dict[str, Any]]:
        if not self.ctx.setting("clipboard") or len(query) < 2 or not self.ctx.is_module_running("clipboard"):
            return []
        try:
            items = (await self.ctx.call_module("clipboard", "list", {"query": query, "limit": 6}))["items"]
        except SaturnError as exc:
            self.ctx.log.debug("Historique : %s", exc)
            return []
        return [
            self._result(f"clip:{item['id']}", "clip", item.get("preview") or "—", "Historique du presse-papiers", "clipboard",
                         30 - rank, clip=int(item["id"]))
            for rank, item in enumerate(items)
        ]

    def _files(self, words: list[str]) -> list[dict[str, Any]]:
        if not self.ctx.setting("files") or len("".join(words)) < 2:
            return []
        home = str(Path.home())
        return [
            self._result(f"file:{path}", "file", os.path.basename(path), os.path.dirname(path).replace(home, "~", 1),
                         "folder" if os.path.isdir(path) else "file", 10 + score)
            for score, path in files.search(self._index, words)
        ]

    def _frequent(self) -> list[dict[str, Any]]:
        """Barre vide : ce qu'on ouvre le plus."""
        if not self.ctx.setting("learn"):
            return []
        apps = {f"app:{app['id']}": app for app in self._all_apps()}
        rows = self._db.execute("SELECT id FROM used ORDER BY count DESC, last DESC LIMIT 40").fetchall()
        return [
            self._result(row["id"], "app", apps[row["id"]]["name"], apps[row["id"]]["generic"] or "Application", "", 0,
                         gicon=apps[row["id"]]["icon"])
            for row in rows if row["id"] in apps
        ][:6]

    # -- index des fichiers ---------------------------------------------------------------------

    def _touch(self) -> None:
        loop = asyncio.get_running_loop()
        self._used_at = loop.time()
        if self.ctx.setting("files") and loop.time() - self._indexed > INDEX_AGE and self._indexing is None:
            self._indexing = loop.create_task(self._rebuild())
        if self._release is None:
            self._release = loop.call_later(INDEX_IDLE, self._maybe_release)

    async def _rebuild(self) -> None:
        roots = [Path(os.path.expanduser(entry)) for entry in self.ctx.setting("folders") if entry.strip()] or [Path.home()]
        try:
            self._index = await asyncio.to_thread(files.build, roots)
            self._indexed = asyncio.get_running_loop().time()
        finally:
            self._indexing = None

    def _maybe_release(self) -> None:
        loop = asyncio.get_running_loop()
        idle = loop.time() - self._used_at
        if idle < INDEX_IDLE:
            self._release = loop.call_later(INDEX_IDLE - idle, self._maybe_release)
            return
        self._release = None
        self._index, self._indexed, self._apps = [], float("-inf"), None

    # -- ouverture -------------------------------------------------------------------------------

    def _remember(self, result_id: str) -> None:
        if not self.ctx.setting("learn") or not result_id.startswith(("app:", "item:", "snippet:", "file:")):
            return
        with self._db:
            self._db.execute("INSERT INTO used VALUES (?, 1, ?) ON CONFLICT(id) DO UPDATE SET count = count + 1, last = excluded.last",
                             (result_id[:500], time.time()))

    def _launch(self, app_id: str) -> None:
        app = next((a for a in Gio.AppInfo.get_all() if a.get_id() == app_id), None)
        if app is None:
            raise ActionError("Application introuvable")
        try:
            app.launch([], None)
        except GLib.Error as exc:
            raise ActionError(exc.message) from exc

    def _open(self, path: Path) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
        except GLib.Error as exc:
            raise ActionError(exc.message) from exc
