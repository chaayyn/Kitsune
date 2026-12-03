from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gi.repository import Gio

from saturn import paths
from saturn.errors import ActionError
from saturn.module import Module, action

NOT_GNOME = "Sous GNOME seulement : ailleurs, le bureau ne laisse pas déplacer les fenêtres des autres."
MUTTER = "org.gnome.mutter"
WM = "org.gnome.desktop.wm.preferences"
SETTINGS_KEYS = ("gap", "cycle", "drag", "drag_key", "all_workspaces", "dock_previews", "dock_click", "protect",
                 "protect_close", "protect_apps", "quit_apps", "fixed_workspaces", "workspace_count")


def _schema(name: str) -> Gio.Settings | None:
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(name) if source and source.lookup(name, True) else None


class Workspaces:
    """Espaces de travail fixes : le réglage d'avant est gardé sur disque, pour revenir même après un arrêt brutal."""

    def __init__(self, saved: Path) -> None:
        self.saved = saved
        self.mutter = _schema(MUTTER)
        self.wm = _schema(WM)

    @property
    def available(self) -> bool:
        return self.mutter is not None and self.wm is not None

    def apply(self, count: int) -> None:
        if not self.available:
            return
        if not self.saved.exists():
            previous = {"dynamic": self.mutter.get_boolean("dynamic-workspaces"), "count": self.wm.get_int("num-workspaces")}
            self.saved.parent.mkdir(parents=True, exist_ok=True)
            self.saved.write_text(json.dumps(previous))
        self.mutter.set_boolean("dynamic-workspaces", False)
        self.wm.set_int("num-workspaces", count)
        Gio.Settings.sync()

    def restore(self) -> None:
        if not self.available or not self.saved.exists():
            return
        try:
            previous = json.loads(self.saved.read_text())
            self.wm.set_int("num-workspaces", int(previous["count"]))
            self.mutter.set_boolean("dynamic-workspaces", bool(previous["dynamic"]))
            Gio.Settings.sync()
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.saved.unlink(missing_ok=True)


class WindowsModule(Module):
    """Réglages, et espaces fixes ; placer les fenêtres et le dock sont le travail de l'extension GNOME."""

    async def start(self) -> None:
        self._gnome = str(self.ctx.env.family) == "gnome"
        self._conflicts: list[str] = []
        self._workspaces = Workspaces(paths.state_dir() / "windows-workspaces.json")
        self._sync_workspaces()
        self._notice()

    async def stop(self) -> None:
        # Arrêt de Saturn ou de la fonction : GNOME retrouve son réglage ; il sera repris au démarrage.
        self._workspaces.restore()

    def _sync_workspaces(self) -> None:
        if self.ctx.setting("fixed_workspaces") and self._gnome:
            self._workspaces.apply(int(self.ctx.setting("workspace_count")))
        else:
            self._workspaces.restore()

    def _notice(self) -> None:
        lines = [] if self._gnome else [NOT_GNOME]
        self.ctx.set_notice("\n".join(lines + self._conflicts))

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        settings = self.ctx.settings
        return {key: settings[key] for key in SETTINGS_KEYS} | {"conflicts": list(self._conflicts)}

    @action()
    def environment(self, params: dict[str, Any]) -> dict[str, Any]:
        """Conflits vus par l'extension (autre dock, autre aimantation), montrés sous la fonction."""
        conflicts = [str(line) for line in params.get("conflicts", []) if str(line).strip()][:6]
        if conflicts != self._conflicts:
            self._conflicts = conflicts
            self._notice()
        return {"conflicts": conflicts}

    @action()
    def toggle_app(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ajoute ou retire une appli de ``protect_apps`` ou ``quit_apps`` (depuis l'aperçu du dock)."""
        key = str(params.get("list", ""))
        app = str(params.get("app", "")).strip()
        if key not in {"protect_apps", "quit_apps"} or not app:
            raise ActionError("Paramètres « list » (protect_apps ou quit_apps) et « app » requis")
        apps = list(self.ctx.setting(key))
        on = app not in apps
        apps = [*apps, app] if on else [each for each in apps if each != app]
        self.ctx.set_setting(key, apps)
        return {"list": key, "app": app, "on": on}

    def on_setting_changed(self, key: str, value: Any) -> None:
        if key in {"fixed_workspaces", "workspace_count"}:
            self._sync_workspaces()
        self.ctx.emit("changed", {})
