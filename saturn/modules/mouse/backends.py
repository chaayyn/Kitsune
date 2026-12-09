"""Où se règle la souris selon le bureau : GSettings (GNOME), swaymsg (Sway), hyprctl (Hyprland).

Noms communs : ``natural_scroll`` (bool), ``accel_profile`` (``flat`` / ``adaptive``), ``speed`` (−1 à 1),
``middle_emulation`` (bool), ``middle_paste`` (bool), ``scroll_button`` (numéro de bouton, 0 = aucun).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
from typing import Any

from saturn.managed import GSettingsBackend

MOUSE = "org.gnome.desktop.peripherals.mouse"
GNOME_KEYS = {
    "natural_scroll": (MOUSE, "natural-scroll"),
    "accel_profile": (MOUSE, "accel-profile"),
    "speed": (MOUSE, "speed"),
    "middle_emulation": (MOUSE, "middle-click-emulation"),
    "middle_paste": ("org.gnome.desktop.interface", "gtk-enable-primary-paste"),
    "scroll_button": (MOUSE, "scroll-wheel-emulation-button"),
}
#: Boutons X (1 à 9) et codes evdev, pour les compositeurs qui veulent ces derniers.
EVDEV = {1: 272, 3: 273, 2: 274, 8: 275, 9: 276}
TIMEOUT = 5


async def run(*args: str) -> tuple[int, str]:
    if shutil.which(args[0]) is None:
        return 127, ""
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "LC_ALL": "C.UTF-8"})
    try:
        out, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return 124, ""
    return process.returncode or 0, out.decode(errors="replace")


class GnomeMouse(GSettingsBackend):
    def __init__(self) -> None:
        super().__init__(GNOME_KEYS)


class SwayMouse:
    """``swaymsg input type:pointer …`` : valable jusqu'au prochain rechargement de la configuration de Sway."""

    NAMES = {"natural_scroll", "accel_profile", "speed", "middle_emulation", "scroll_button"}

    def names(self) -> set[str]:
        return set(self.NAMES) if shutil.which("swaymsg") else set()

    async def _libinput(self) -> dict[str, Any]:
        code, out = await run("swaymsg", "-t", "get_inputs", "-r")
        if code:
            raise RuntimeError("swaymsg ne répond pas")
        for device in json.loads(out):
            if device.get("type") == "pointer" and isinstance(device.get("libinput"), dict):
                return device["libinput"]
        raise RuntimeError("aucune souris dans swaymsg")

    async def read(self, name: str) -> Any:
        info = await self._libinput()
        if name == "natural_scroll":
            return info.get("natural_scroll") == "enabled"
        if name == "middle_emulation":
            return info.get("middle_emulation") == "enabled"
        if name == "accel_profile":
            return str(info.get("accel_profile", "adaptive"))
        if name == "speed":
            return float(info.get("accel_speed", 0.0))
        if info.get("scroll_method") != "on_button_down":
            return 0
        evdev = int(info.get("scroll_button", 0) or 0)
        return next((button for button, code in EVDEV.items() if code == evdev), 0)

    async def write(self, name: str, value: Any) -> None:
        if name in {"natural_scroll", "middle_emulation"}:
            commands = [[name, "enabled" if value else "disabled"]]
        elif name == "accel_profile":
            commands = [["accel_profile", str(value)]]
        elif name == "speed":
            commands = [["pointer_accel", f"{float(value):.3f}"]]
        elif int(value):
            commands = [["scroll_method", "on_button_down"], ["scroll_button", f"button{int(value)}"]]
        else:
            commands = [["scroll_method", "none"]]
        for command in commands:
            code, out = await run("swaymsg", "input", "type:pointer", *command)
            if code:
                raise RuntimeError(out.strip() or "swaymsg a refusé le réglage")


class HyprlandMouse:
    """``hyprctl keyword input:…`` : valable jusqu'au prochain rechargement de la configuration."""

    OPTIONS = {"natural_scroll": "input:natural_scroll", "accel_profile": "input:accel_profile",
               "speed": "input:sensitivity"}

    def names(self) -> set[str]:
        return set(self.OPTIONS) if shutil.which("hyprctl") else set()

    async def read(self, name: str) -> Any:
        code, out = await run("hyprctl", "getoption", self.OPTIONS[name], "-j")
        if code:
            raise RuntimeError("hyprctl ne répond pas")
        option = json.loads(out)
        if name == "natural_scroll":
            return bool(option.get("int", 0))
        if name == "speed":
            return float(option.get("float", 0.0))
        return str(option.get("str", ""))

    async def write(self, name: str, value: Any) -> None:
        if name == "natural_scroll":
            text = "true" if value else "false"
        elif name == "speed":
            text = f"{float(value):.3f}"
        else:
            text = str(value) or "[[EMPTY]]"
        code, out = await run("hyprctl", "keyword", self.OPTIONS[name], text)
        if code or "error" in out.lower():
            raise RuntimeError(out.strip() or "hyprctl a refusé le réglage")


class NoMouse:
    def names(self) -> set[str]:
        return set()

    async def read(self, name: str) -> Any:
        raise KeyError(name)

    async def write(self, name: str, value: Any) -> None:
        raise KeyError(name)
