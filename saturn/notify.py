"""Notification de bureau, partagée par les modules qui n'ont pas besoin de boutons."""

from __future__ import annotations

import logging

from gi.repository import Gio, GLib

from saturn import dbus_async

log = logging.getLogger(__name__)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def notify(title: str, body: str = "", icon: str = "dialog-information-symbolic") -> None:
    try:
        bus = await dbus_async.get_bus(Gio.BusType.SESSION)
        await dbus_async.call(
            bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify",
            GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, icon, title, _escape(body), [], {}, -1)),
            auto_start=True,
        )
    except GLib.Error as exc:
        log.warning("Notification impossible : %s", exc.message)
