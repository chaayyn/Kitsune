"""Verrouillage et mise en veille, vus depuis D-Bus."""

from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async

LOGIN = "org.freedesktop.login1"
MANAGER = "org.freedesktop.login1.Manager"
SESSION = "org.freedesktop.login1.Session"
#: Verrouilleurs qui n'avertissent pas logind (GNOME et KDE, eux, posent LockedHint).
SCREENSAVERS = (
    "org.freedesktop.ScreenSaver", "org.cinnamon.ScreenSaver", "org.mate.ScreenSaver", "org.xfce.ScreenSaver",
)


async def session_path(bus: Gio.DBusConnection) -> str:
    """Session graphique de l'utilisateur (le démon, lui, peut tourner hors session)."""
    reply = await dbus_async.call(bus, LOGIN, "/org/freedesktop/login1", MANAGER, "GetUser",
                                  GLib.Variant("(u)", (os.getuid(),)), "(o)")
    reply = await dbus_async.call(
        bus, LOGIN, reply.unpack()[0], "org.freedesktop.DBus.Properties", "Get",
        GLib.Variant("(ss)", ("org.freedesktop.login1.User", "Display")), "(v)",
    )
    return reply.unpack()[0][1]


class PowerWatcher:
    """Prévient au verrouillage, et retient la veille le temps de ``on_sleep``."""

    def __init__(
        self, on_lock: Callable[[], None], on_sleep: Callable[[], Awaitable[None]],
        spawn: Callable[[Any], None], log: logging.Logger,
        on_resume: Callable[[], Awaitable[None]] | None = None, why: str = "Vider le presse-papiers",
    ) -> None:
        self._on_lock, self._on_sleep, self._spawn, self.log = on_lock, on_sleep, spawn, log
        self._on_resume, self._why = on_resume, why
        self._subscriptions: list[tuple[Gio.DBusConnection, int]] = []
        self._system: Gio.DBusConnection | None = None
        self._fd = -1

    async def start(self) -> None:
        try:
            session = await dbus_async.get_bus(Gio.BusType.SESSION)
            for iface in SCREENSAVERS:
                self._listen(session, None, iface, "ActiveChanged", None,
                             lambda params: params.unpack()[0] and self._on_lock())
        except GLib.Error as exc:
            self.log.warning("Bus de session indisponible : %s", exc.message)
        try:
            system = await dbus_async.get_bus(Gio.BusType.SYSTEM)
            self._listen(system, LOGIN, MANAGER, "PrepareForSleep", None, self._sleep_signal)
            path = await session_path(system)
            self._listen(system, LOGIN, SESSION, "Lock", path, lambda _p: self._on_lock())
            self._listen(system, LOGIN, "org.freedesktop.DBus.Properties", "PropertiesChanged", path,
                         lambda params: params.unpack()[1].get("LockedHint") and self._on_lock())
            self._system = system
            await self._hold_sleep()
        except GLib.Error as exc:
            self.log.info("systemd-logind indisponible : %s", exc.message)

    async def stop(self) -> None:
        for bus, subscription in self._subscriptions:
            bus.signal_unsubscribe(subscription)
        self._subscriptions.clear()
        self._system = None
        self._release_sleep()

    def _listen(self, bus, sender, iface, member, path, callback) -> None:
        self._subscriptions.append((bus, bus.signal_subscribe(
            sender, iface, member, path, None, Gio.DBusSignalFlags.NONE,
            lambda _c, _s, _p, _i, _m, params: callback(params),
        )))

    # -- veille ------------------------------------------------------------------------

    async def _hold_sleep(self) -> None:
        if self._system is None or self._fd >= 0:
            return
        try:
            reply, fds = await dbus_async.call_with_fds(
                self._system, LOGIN, "/org/freedesktop/login1", MANAGER, "Inhibit",
                GLib.Variant("(ssss)", ("sleep", "Saturn", self._why, "delay")), "(h)",
            )
        except GLib.Error as exc:
            self.log.info("La veille ne peut pas être retenue : %s", exc.message)
            return
        self._fd = fds[reply.unpack()[0]]

    def _release_sleep(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def _sleep_signal(self, params: GLib.Variant) -> None:
        self._spawn(self._sleeping() if params.unpack()[0] else self._resumed())

    async def _resumed(self) -> None:
        try:
            if self._on_resume is not None:
                await self._on_resume()
        finally:
            await self._hold_sleep()

    async def _sleeping(self) -> None:
        try:
            await self._on_sleep()
        finally:
            self._release_sleep()
