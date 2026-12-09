from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from gi.repository import Gio

from saturn import paths
from saturn.managed import GSettingsBackend, ManagedSettings
from saturn.module import Module, action

A11Y = "org.gnome.desktop.a11y.keyboard"
SOURCES = "org.gnome.desktop.input-sources"
NOT_GNOME = ("Sous GNOME seulement. Ailleurs : l'option xkb (par exemple caps:super) se met dans la configuration "
             "du clavier du bureau, et l'anti-rebond dans ses réglages d'accessibilité.")
#: Option xkb de chaque choix, et les mots qui, dans une autre option, désignent la même touche.
OPTIONS = {
    "caps": ("caps:super", ("caps",)),
    "menu": ("altwin:menu_win", ("menu", "altwin")),
    "rctrl": ("ctrl:swap_rwin_rctl", ("rctrl", "rctl", "rwin")),
    "ralt": ("altwin:swap_ralt_rwin", ("ralt", "rwin", "altwin")),
}


def conflicts(current: list[str], choice: str) -> list[str]:
    option, words = OPTIONS[choice]
    found = []
    for other in current:
        if other == option:
            continue
        group, _, name = other.partition(":")
        if group in words or any(word in name for word in words):
            found.append(other)
    return found


class XkbOption:
    """Ajoute une option à ``xkb-options`` sans toucher aux autres ; ce qui a été ajouté ou mis de côté est noté."""

    def __init__(self, saved: Path) -> None:
        self.saved = saved
        source = Gio.SettingsSchemaSource.get_default()
        self.settings = Gio.Settings.new(SOURCES) if source and source.lookup(SOURCES, True) else None

    def _current(self) -> list[str]:
        return list(self.settings.get_strv("xkb-options")) if self.settings else []

    def _write(self, options: list[str]) -> None:
        if self.settings and options != self._current():
            self.settings.set_strv("xkb-options", options)
            Gio.Settings.sync()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.saved.read_text())
            return {"option": data.get("option"), "added": data.get("added"), "removed": list(data.get("removed", [])),
                    "before": list(data.get("before", []))}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def apply(self, choice: str, replace: bool) -> list[str]:
        """Rend les options en conflit qui empêchent d'appliquer (vide si appliqué)."""
        if not self.settings:
            return []
        data = self._load()
        wanted = OPTIONS[choice][0] if choice in OPTIONS else None
        if data and (data.get("option") != wanted or (data.get("removed") and not replace)):
            self.restore()
        if choice not in OPTIONS:
            return []
        option = OPTIONS[choice][0]
        current = self._current()
        clash = conflicts(current, choice)
        if clash and not replace:
            return clash
        if self._load():
            return []  # déjà appliqué
        options = [each for each in current if each not in clash]
        added = None
        if option not in options:
            options.append(option)
            added = option
        if added or clash:
            self.saved.parent.mkdir(parents=True, exist_ok=True)
            self.saved.write_text(json.dumps({"option": option, "added": added, "removed": clash, "before": current}))
        self._write(options)
        return []

    def restore(self) -> None:
        data = self._load()
        if not data:
            return
        options = [each for each in self._current() if each != data.get("added")]
        before = data.get("before", [])
        if options == [each for each in before if each not in data.get("removed", [])]:
            options = before  # rien changé ailleurs : l'ordre d'origine revient aussi
        else:
            options += [each for each in data.get("removed", []) if each not in options]
        self._write(options)
        self.saved.unlink(missing_ok=True)


class KeyboardModule(Module):
    async def start(self) -> None:
        self._gnome = str(self.ctx.env.family) == "gnome"
        state = paths.state_dir()
        self._bounce = ManagedSettings(state / "keyboard-bounce.json", GSettingsBackend(
            {"bounce_enable": (A11Y, "bouncekeys-enable"), "bounce_delay": (A11Y, "bouncekeys-delay")}))
        self._xkb = XkbOption(state / "keyboard-xkb.json")
        self._clash: list[str] = []
        self._tap_conflict = False
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()
        await self._sync()

    async def stop(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        async with self._lock:
            await self._bounce.restore()
            self._xkb.restore()

    async def _sync(self) -> None:
        async with self._lock:
            bounce = str(self.ctx.setting("bounce"))
            delay = int(bounce) if self._gnome and bounce.isdigit() else 0
            await self._bounce.apply({"bounce_enable": True if delay else None, "bounce_delay": delay or None})
            choice = str(self.ctx.setting("super_key")) if self._gnome else "none"
            self._clash = self._xkb.apply(choice, bool(self.ctx.setting("replace_options")))
        self._notice()

    def _notice(self) -> None:
        lines = [] if self._gnome else [NOT_GNOME]
        if self._clash:
            names = ", ".join(f"« {each} »" for each in self._clash)
            lines.append(f"Touche Super non appliquée : l'option clavier {names} utilise déjà cette touche. "
                         "Activez « Remplacer une option clavier en conflit » pour la mettre de côté tant que la "
                         "fonction est active.")
        if self._tap_conflict:
            lines.append("Une autre extension réagit aussi à l'appui seul sur Super : Saturn la laisse faire et "
                         "n'applique pas son action. Désactivez-la pour utiliser celle choisie ici.")
        self.ctx.set_notice("\n".join(lines))

    def on_setting_changed(self, key: str, value: Any) -> None:
        if key == "tap_action":
            return  # l'extension suit le réglage elle-même
        task = asyncio.get_running_loop().create_task(self._sync())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        options = self._xkb._current()
        return {"gnome": self._gnome, "xkb_options": options, "conflicts": list(self._clash),
                "tap_action": self.ctx.setting("tap_action"), "tap_conflict": self._tap_conflict,
                "bounce": self.ctx.setting("bounce")}

    @action()
    def environment(self, params: dict[str, Any]) -> dict[str, Any]:
        """L'extension dit si une autre extension écoute aussi l'appui seul sur Super."""
        conflict = bool(params.get("tap_conflict", False))
        if conflict != self._tap_conflict:
            self._tap_conflict = conflict
            self._notice()
        return {"tap_conflict": conflict}
