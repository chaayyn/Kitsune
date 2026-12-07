"""Menu radial : profils d'éléments, choisis selon l'appli au premier plan.

Le démon garde les profils et dit quoi montrer ; l'extension GNOME dessine la roue et exécute
(lancer une appli, ouvrir un fichier ou un lien, taper un raccourci, lancer un outil de Saturn).
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from gi.repository import Gio

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.island.catalog import BY_ID, CATALOG, GNOME_ONLY, TOOL

MAX_ITEMS = 8
MAX_PROFILES = 12
KINDS = ("app", "file", "url", "keys", "tool")
#: Format des raccourcis GNOME : <Control><Shift>t, <Alt>F4, <Super>Return…
KEYS = re.compile(r"^(<(Control|Primary|Shift|Alt|Super)>)*[A-Za-z0-9_]{1,24}$")
#: Ce que la roue sait exécuter d'un outil de Saturn (une page de l'îlot n'a pas de sens ici).
TOOL_KINDS = {"open", "call", "quick", "awake", "mute", "settings"}
_TERMINALS = ("org.gnome.Console.desktop", "org.gnome.Ptyxis.desktop", "org.gnome.Terminal.desktop",
              "org.kde.konsole.desktop", "kitty.desktop", "Alacritty.desktop", "qterminal.desktop",
              "xfce4-terminal.desktop")
_FILES = ("org.gnome.Nautilus.desktop", "org.kde.dolphin.desktop", "thunar.desktop", "nemo.desktop")


def _apps() -> dict[str, Gio.AppInfo]:
    return {app.get_id(): app for app in Gio.AppInfo.get_all() if app.get_id()}


def _icon(app: Gio.AppInfo) -> str:
    gicon = app.get_icon()
    return gicon.to_string() if gicon is not None else "application-x-executable"


class RadialModule(Module):
    async def start(self) -> None:
        if str(self.ctx.env.family) != "gnome":
            self.ctx.set_notice("Sous GNOME seulement : ailleurs, une appli ne peut ni lire la position du pointeur "
                                "ni poser une fenêtre dessous sous Wayland.")
        self._path = self.ctx.data_dir / "profiles.json"
        self._profiles = self._load()

    # -- profils ----------------------------------------------------------------------------

    def _defaults(self) -> list[dict[str, Any]]:
        apps = _apps()
        items: list[dict[str, Any]] = []
        for choices in (_FILES, _TERMINALS):
            found = next((a for a in choices if a in apps), None)
            if found:
                items.append({"kind": "app", "target": found})
        browser = Gio.AppInfo.get_default_for_type("x-scheme-handler/https", False)
        if browser is not None and browser.get_id():
            items.append({"kind": "app", "target": browser.get_id()})
        downloads = Path.home() / "Téléchargements"
        downloads = downloads if downloads.is_dir() else Path.home() / "Downloads"
        if downloads.is_dir():
            items.append({"kind": "file", "target": str(downloads)})
        items += [{"kind": "tool", "target": t} for t in ("capture_area", "pipette", "notes", "shelf")]
        return [{"id": "general", "name": "Général", "apps": [], "items": items[:MAX_ITEMS]}]

    def _load(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return self._clean(raw.get("profiles"))
        except (OSError, ValueError, AttributeError, ActionError):
            return self._defaults()

    def _clean(self, profiles: Any) -> list[dict[str, Any]]:
        """Vérifie tout ce qui vient d'un fichier ou d'une interface ; refuse plutôt que de deviner."""
        if not isinstance(profiles, list) or not profiles or len(profiles) > MAX_PROFILES:
            raise ActionError(f"De 1 à {MAX_PROFILES} profils")
        clean, seen = [], set()
        for profile in profiles:
            if not isinstance(profile, dict):
                raise ActionError("Profil illisible")
            name = " ".join(str(profile.get("name", "")).split())[:40] or "Profil"
            pid = str(profile.get("id") or uuid.uuid4().hex[:8])
            if pid in seen:
                pid = uuid.uuid4().hex[:8]
            seen.add(pid)
            apps = [str(a) for a in profile.get("apps", []) if isinstance(a, str) and a.strip()][:40]
            items = profile.get("items", [])
            if not isinstance(items, list) or len(items) > MAX_ITEMS:
                raise ActionError(f"{MAX_ITEMS} éléments au plus par roue")
            clean.append({"id": pid, "name": name, "apps": apps, "items": [self._clean_item(i) for i in items]})
        return clean

    @staticmethod
    def _clean_item(item: Any) -> dict[str, Any]:
        if not isinstance(item, dict) or item.get("kind") not in KINDS or not isinstance(item.get("target"), str):
            raise ActionError("Élément illisible")
        kind, target = item["kind"], item["target"].strip()
        if kind == "file" and not Path(target).expanduser().is_absolute():
            raise ActionError("Un fichier se donne par son chemin complet")
        if kind == "url" and urlparse(target).scheme not in ("http", "https", "mailto"):
            raise ActionError("Un lien commence par http://, https:// ou mailto:")
        if kind == "keys" and not KEYS.match(target):
            raise ActionError("Raccourci au format <Control><Shift>t")
        if kind == "tool" and (target not in BY_ID or BY_ID[target].kind not in TOOL_KINDS):
            raise ActionError("Outil inconnu")
        clean = {"kind": kind, "target": str(Path(target).expanduser()) if kind == "file" else target}
        label = " ".join(str(item.get("label", "")).split())[:40]
        if label:
            clean["label"] = label
        return clean

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({"profiles": self._profiles}, ensure_ascii=False, indent=2), encoding="utf-8")

    # -- ce que montre la roue ----------------------------------------------------------------

    def _tool_ok(self, tool_id: str) -> bool:
        item = BY_ID.get(tool_id)
        if item is None or (item.id in GNOME_ONLY and str(self.ctx.env.family) != "gnome"):
            return False
        return not item.modules or any(self.ctx.is_module_running(m) for m in item.modules)

    def _resolve(self, item: dict[str, Any], apps: dict[str, Gio.AppInfo]) -> dict[str, Any] | None:
        """Libellé et icône ; ``None`` si l'élément ne peut pas servir maintenant."""
        kind, target, label = item["kind"], item["target"], item.get("label", "")
        if kind == "app":
            app = apps.get(target)
            if app is None:
                return None
            return {**item, "label": label or app.get_name(), "gicon": _icon(app)}
        if kind == "file":
            path = Path(target)
            if not path.exists():
                return None
            return {**item, "label": label or path.name or str(path), "icon": "folder" if path.is_dir() else "file",
                    "uri": path.as_uri()}
        if kind == "url":
            return {**item, "label": label or urlparse(target).netloc or target, "icon": "globe", "uri": target}
        if kind == "keys":
            return {**item, "label": label or target.replace("><", "+").strip("<").replace(">", "+"), "icon": "keyboard"}
        if not self._tool_ok(target):
            return None
        tool = BY_ID[target]
        return {**item, "label": label or tool.label, "icon": tool.icon,
                "run": {"id": tool.id, "kind": tool.kind, "target": tool.target, "icon": tool.icon, "label": tool.label}}

    def _pick(self, params: dict[str, Any]) -> dict[str, Any]:
        wanted, app_id = params.get("profile"), str(params.get("app", ""))
        if wanted:
            found = next((p for p in self._profiles if p["id"] == wanted), None)
            if found:
                return found
        bare = app_id.removesuffix(".desktop")
        for profile in self._profiles:
            if any(a.removesuffix(".desktop") == bare for a in profile["apps"]) and bare:
                return profile
        return self._profiles[0]

    @action()
    def wheel(self, params: dict[str, Any]) -> dict[str, Any]:
        """``app`` (appli au premier plan) ou ``profile`` : la roue à montrer."""
        profile = self._pick(params)
        apps = _apps()
        items = [r for r in (self._resolve(i, apps) for i in profile["items"]) if r is not None]
        return {"profile": {"id": profile["id"], "name": profile["name"]},
                "profiles": [{"id": p["id"], "name": p["name"]} for p in self._profiles], "items": items}

    @action()
    def profiles(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Pour l'éditeur des Réglages : profils, applis installées et outils proposés."""
        apps = _apps()
        def describe(item: dict[str, Any]) -> dict[str, Any]:
            found = self._resolve(item, apps) or {**item, "label": item.get("label") or item["target"], "icon": "info",
                                                  "missing": True}
            return {**found, "custom": item.get("label", "")}  # le nom choisi, à renvoyer tel quel

        resolved = [{**p, "items": [describe(i) for i in p["items"]]} for p in self._profiles]
        def fold(text: str) -> str:
            return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()

        shown = sorted(((a.get_name(), i) for i, a in apps.items() if a.should_show()), key=lambda x: fold(x[0]))
        tools = [{"id": t.id, "label": t.label, "icon": t.icon} for t in CATALOG
                 if TOOL in t.places and t.kind in TOOL_KINDS and self._tool_ok(t.id)]
        return {"profiles": resolved, "apps": [{"id": i, "name": n} for n, i in shown], "tools": tools,
                "max_items": MAX_ITEMS, "max_profiles": MAX_PROFILES}

    @action()
    def save(self, params: dict[str, Any]) -> dict[str, Any]:
        """``profiles`` : la liste complète, en JSON."""
        try:
            profiles = json.loads(str(params.get("profiles", "")))
        except ValueError as exc:
            raise ActionError("Profils illisibles") from exc
        self._profiles = self._clean(profiles)
        self._save()
        self.ctx.emit("changed", {})
        return self.profiles({})

    @action()
    def reset(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._profiles = self._defaults()
        self._save()
        self.ctx.emit("changed", {})
        return self.profiles({})
