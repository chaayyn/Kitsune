"""L'extension chargée par GNOME Shell est-elle celle qui est installée ?

Sous Wayland, GNOME ne recharge une extension qu'à la connexion. Après une mise à jour,
l'ancienne reste donc en mémoire avec un démon récent. L'extension annonce l'empreinte
des fichiers qu'elle a chargés ; il suffit de la comparer à celle des fichiers présents.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)

BUS_NAME = "org.saturn.Shell"
OBJECT_PATH = "/org/saturn/Shell"
INTERFACE = "org.saturn.Shell1"
MESSAGE = "Saturn a été mis à jour : fermez la session et reconnectez-vous pour charger la nouvelle extension."


def build_id(folder: Path) -> str:
    """Empreinte du code de l'extension. Même calcul dans ``build.js``."""
    files = sorted([*folder.glob("*.js"), *folder.glob("*.css"), folder / "metadata.json", *folder.glob("schemas/*.xml")],
                   key=lambda path: path.relative_to(folder).as_posix())
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def is_outdated(loaded: str, folder: str) -> bool:
    try:
        return build_id(Path(folder)) != loaded
    except OSError as exc:  # extension retirée du disque : rien à dire
        log.debug("Extension illisible : %s", exc)
        return False


class ShellWatch:
    """Appelle ``on_change(présente, périmée)`` quand l'extension apparaît, disparaît ou est relue."""

    def __init__(self, connection: Gio.DBusConnection, on_change: Callable[[bool, bool], None]) -> None:
        self._connection = connection
        self._on_change = on_change
        self._present = False
        self._watch_id = Gio.bus_watch_name_on_connection(
            connection, BUS_NAME, Gio.BusNameWatcherFlags.NONE,
            lambda *_: self._appeared(), lambda *_: self._vanished())

    def close(self) -> None:
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
            self._watch_id = 0

    def check(self) -> None:
        if not self._present:
            return

        def done(connection: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            if not self._watch_id:
                return
            try:
                props = connection.call_finish(result).unpack()[0]
                outdated = is_outdated(str(props["BuildId"]), str(props["Folder"]))
            except KeyError:
                outdated = True
            except GLib.Error as exc:
                # Une extension d'avant cette interface. Un Shell qui ne répond pas n'apprend rien.
                outdated = not exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT)
            if self._present:
                self._on_change(True, outdated)

        self._connection.call(
            BUS_NAME, OBJECT_PATH, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (INTERFACE,)),
            GLib.VariantType.new("(a{sv})"), Gio.DBusCallFlags.NO_AUTO_START, 5000, None, done)

    def _appeared(self) -> None:
        self._present = True
        self.check()

    def _vanished(self) -> None:
        self._present = False
        self._on_change(False, False)


class UpdateNotice:
    """Côté démon : une notification par mise à jour non chargée, pas une par démarrage."""

    def __init__(self, connection: Gio.DBusConnection, state: Path) -> None:
        self._connection = connection
        self._state = state
        self._watch = ShellWatch(connection, self._changed)

    def close(self) -> None:
        self._watch.close()

    def _changed(self, _present: bool, outdated: bool) -> None:
        if not outdated:
            return
        try:
            owner = self._shell_owner()
            if self._state.exists() and self._state.read_text(encoding="utf-8") == owner:
                return
            self._state.parent.mkdir(parents=True, exist_ok=True)
            self._state.write_text(owner, encoding="utf-8")
        except OSError as exc:
            log.debug("%s", exc)
        self._connection.call(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
            GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, "system-reboot-symbolic", "Reconnexion nécessaire", MESSAGE, [], {}, -1)),
            None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, None)

    def _shell_owner(self) -> str:
        """Une même session du Shell : elle n'est prévenue qu'une fois."""
        try:
            reply = self._connection.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
                GLib.Variant("(s)", (BUS_NAME,)), None, 0, 2000, None)
            guid = self._connection.get_guid() or ""
            return f"{guid} {reply.unpack()[0]}"
        except GLib.Error:
            return ""
