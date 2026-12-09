"""Demander une fenêtre à l'interface Qt depuis le démon (éditeur de capture, outils médias…)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys

from gi.repository import Gio, GLib

from saturn import dbus_async

log = logging.getLogger(__name__)

UI_BUS_NAME = "org.saturn.Ui"
UI_OBJECT_PATH = "/org/saturn/Ui"
UI_INTERFACE = "org.saturn.Ui1"


async def open_window(name: str, argument: str = "") -> bool:
    """Par D-Bus si l'interface tourne (ou s'active), sinon en la lançant avec ``--open``."""
    try:
        bus = await dbus_async.get_bus(Gio.BusType.SESSION)
        await dbus_async.call(bus, UI_BUS_NAME, UI_OBJECT_PATH, UI_INTERFACE, "OpenWindow",
                              GLib.Variant("(ss)", (name, argument)), auto_start=True)
        return True
    except GLib.Error as exc:
        log.debug("Interface injoignable (%s) : lancement", exc.message)
    program = shutil.which("saturn")
    argv = [program] if program else [sys.executable, "-m", "saturn.ui"]
    try:
        await asyncio.create_subprocess_exec(*argv, "--open", name, *([argument] if argument else []),
                                             stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        return True
    except OSError as exc:
        log.warning("Interface introuvable : %s", exc)
        return False


async def ui_present() -> bool:
    """L'interface Qt tourne-t-elle ? (Sous X11, elle sait capturer l'écran et prélever une couleur.)"""
    try:
        bus = await dbus_async.get_bus(Gio.BusType.SESSION)
        reply = await dbus_async.call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                      "NameHasOwner", GLib.Variant("(s)", (UI_BUS_NAME,)), "(b)")
    except GLib.Error:
        return False
    return bool(reply.unpack()[0])
