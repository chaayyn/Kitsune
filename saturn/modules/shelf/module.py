"""Étagère : fichiers (par leur chemin, jamais copiés), textes et liens, gardés entre deux glisser-déposer."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.color_picker.copier import copy_text

MAX_TEXT = 100_000


def classify(text: str) -> tuple[str, str]:
    """« link » pour une adresse web seule, « file » pour un chemin ou une URI file://, sinon « text »."""
    value = text.strip()
    if value.startswith("file://") and "\n" not in value:
        return "file", unquote(urlparse(value).path)
    if "\n" not in value and " " not in value and urlparse(value).scheme in {"http", "https", "ftp", "mailto"}:
        return "link", value
    return "text", text


class ShelfModule(Module):
    async def start(self) -> None:
        self._file = self.ctx.data_dir / "shelf.json"
        try:
            self._items: list[dict[str, Any]] = json.loads(self._file.read_text())
        except (OSError, ValueError):
            self._items = []

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(self._items, ensure_ascii=False))
        os.chmod(temp, 0o600)
        temp.replace(self._file)
        self.ctx.emit("changed", {})

    def _described(self) -> list[dict[str, Any]]:
        out = []
        for item in self._items:
            entry = dict(item)
            if item["kind"] == "file":
                path = Path(item["value"])
                entry["exists"] = path.exists()
                entry["folder"] = path.is_dir()
                entry["name"] = path.name or str(path)
                content_type = Gio.content_type_guess(str(path), None)[0] if not entry["folder"] else "inode/directory"
                entry["icons"] = list(Gio.content_type_get_icon(content_type).get_names())
            else:
                entry["name"] = " ".join(item["value"].split())[:120]
            out.append(entry)
        return out

    def _find(self, params: dict[str, Any]) -> dict[str, Any]:
        item = next((each for each in self._items if each["id"] == str(params.get("id", ""))), None)
        if item is None:
            raise ActionError("Élément introuvable sur l'étagère")
        return item

    # -- actions ---------------------------------------------------------------------------

    @action()
    def list(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"items": self._described()}

    @action()
    def add(self, params: dict[str, Any]) -> dict[str, Any]:
        """``uris`` (liste) et/ou ``text`` : un élément par fichier, un pour le texte."""
        added = []
        for uri in [str(u) for u in params.get("uris", []) if str(u).strip()]:
            kind, value = classify(uri)
            added.append({"kind": kind, "value": value})
        text = params.get("text")
        if isinstance(text, str) and text.strip():
            if len(text) > MAX_TEXT:
                raise ActionError("Texte trop long pour l'étagère")
            kind, value = classify(text)
            added.append({"kind": kind, "value": value})
        if not added:
            raise ActionError("Rien à poser : « uris » ou « text » requis")
        known = {(each["kind"], each["value"]) for each in self._items}
        fresh = [dict(entry, id=uuid.uuid4().hex[:12], added=time.time())
                 for entry in added if (entry["kind"], entry["value"]) not in known]
        self._items = (fresh + self._items)[: int(self.ctx.setting("max_items"))]
        self._save()
        return {"added": len(fresh)}

    @action()
    def remove(self, params: dict[str, Any]) -> dict[str, Any]:
        item = self._find(params)
        self._items.remove(item)
        self._save()
        return {"removed": True}

    @action()
    def clear(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._items = []
        self._save()
        return {"cleared": True}

    @action()
    async def copy(self, params: dict[str, Any]) -> dict[str, Any]:
        """Texte et liens tels quels ; un fichier, par son chemin."""
        item = self._find(params)
        if not await copy_text(self.ctx, item["value"]):
            raise ActionError("Rien ne permet d'écrire le presse-papiers ici")
        return {"copied": True}

    @action()
    def open(self, params: dict[str, Any]) -> dict[str, Any]:
        item = self._find(params)
        if item["kind"] == "text":
            raise ActionError("Un texte ne s'ouvre pas : copiez-le")
        uri = item["value"] if item["kind"] == "link" else Gio.File.new_for_path(item["value"]).get_uri()
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error as exc:
            raise ActionError(f"Ouverture impossible : {exc.message}") from exc
        return {"opened": True}

    @action()
    async def reveal(self, params: dict[str, Any]) -> dict[str, Any]:
        """Montre le fichier dans le gestionnaire de fichiers (interface FileManager1)."""
        item = self._find(params)
        if item["kind"] != "file":
            raise ActionError("Seul un fichier se montre dans son dossier")
        uri = Gio.File.new_for_path(item["value"]).get_uri()
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            await dbus_async.call(bus, "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                  "org.freedesktop.FileManager1", "ShowItems", GLib.Variant("(ass)", ([uri], "")),
                                  auto_start=True)
        except GLib.Error:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(item["value"]).get_parent().get_uri(), None)
        return {"revealed": True}
