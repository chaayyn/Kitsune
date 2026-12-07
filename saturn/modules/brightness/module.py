from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.clipboard_clear.watchers import LOGIN, SESSION, session_path

SYS = Path("/sys/class")
#: L'écran ne descend jamais jusqu'au noir.
MIN_DISPLAY = 0.01
_TYPES = {"firmware": 0, "platform": 1, "raw": 2}


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _int(path: Path) -> int:
    text = _read(path)
    return int(text) if text.isdigit() else 0


def find_device(target: str, sys: Path) -> Path | None:
    if target == "display":
        found = [p for p in (sys / "backlight").glob("*") if _int(p / "max_brightness") > 0]
        return min(found, key=lambda p: (_TYPES.get(_read(p / "type"), 3), p.name), default=None)
    found = [p for p in (sys / "leds").glob("*kbd_backlight*") if _int(p / "max_brightness") > 0]
    return min(found, key=lambda p: p.name, default=None)


async def set_backlight(target: str, value: float, sys: Path = SYS) -> None:
    """Par systemd-logind (sans droits root). ``target`` : display ou keyboard ; ``value`` de 0 à 1."""
    device = find_device(target, sys)
    if device is None:
        raise ActionError("Rien à régler sur cet ordinateur")
    maximum = _int(device / "max_brightness")
    floor = MIN_DISPLAY if target == "display" else 0.0
    level = round(max(floor, min(1.0, value)) * maximum)
    if target == "display":
        level = max(1, level)
    try:
        bus = await dbus_async.get_bus(Gio.BusType.SYSTEM)
        await dbus_async.call(
            bus, LOGIN, await session_path(bus), SESSION, "SetBrightness",
            GLib.Variant("(ssu)", ("backlight" if target == "display" else "leds", device.name, level)),
        )
    except GLib.Error as exc:
        Gio.DBusError.strip_remote_error(exc)
        raise ActionError(exc.message) from exc


def backlight_level(target: str, sys: Path = SYS) -> float:
    """De 0 à 1, ou -1 si rien n'est réglable."""
    device = find_device(target, sys)
    return -1.0 if device is None else _int(device / "brightness") / _int(device / "max_brightness")


class BrightnessModule(Module):
    sys: Path = SYS  # remplaçable dans les tests

    async def start(self) -> None:
        self._lock = asyncio.Lock()

    def _level(self, target: str) -> float:
        return backlight_level(target, self.sys)

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        display, keyboard = self._level("display"), self._level("keyboard")
        return {"available": display >= 0 or keyboard >= 0, "display": display, "keyboard": keyboard}

    @action("set")
    async def set_level(self, params: dict[str, Any]) -> dict[str, Any]:
        """``target`` (``display`` ou ``keyboard``) et ``value`` de 0 à 1."""
        target, value = params.get("target", "display"), params.get("value")
        if target not in {"display", "keyboard"}:
            raise ActionError("« target » : display ou keyboard")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ActionError("« value » : nombre de 0 à 1")
        async with self._lock:
            await set_backlight(target, float(value), self.sys)
        return self.status({})
