from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import os
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import unquote, unquote_to_bytes, urlsplit

from gi.repository import Gio, GLib

from saturn import dbus_async, paths
from saturn.errors import ActionError
from saturn.module import Module, action

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
ART_MAX = 5 * 1024 * 1024
ART_KEEP = 40
#: Le lecteur annonce parfois l'image avant de l'avoir écrite.
ART_RETRY = (0.5, 1.5, 4.0)
#: Une image en ligne qui n'a pas pu être chargée n'est redemandée qu'après ce délai.
DOWNLOAD_RETRY = 60.0


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value if item)
    return str(value or "")


def describe(name: str, props: dict[str, Any]) -> dict[str, Any]:
    metadata = props.get("Metadata") or {}
    return {
        "player": name.removeprefix(PREFIX).split(".")[0],
        "title": _text(metadata.get("xesam:title")),
        "artist": _text(metadata.get("xesam:artist")) or _text(metadata.get("xesam:albumArtist")),
        "album": _text(metadata.get("xesam:album")),
        "art_url": _text(metadata.get("mpris:artUrl")),
        "playing": props.get("PlaybackStatus") == "Playing",
        "stopped": props.get("PlaybackStatus") == "Stopped",
        "can_next": bool(props.get("CanGoNext", True)),
        "can_previous": bool(props.get("CanGoPrevious", True)),
    }


def local_path(url: str) -> Path | None:
    """Chemin d'une pochette ``file://``, qu'elle existe ou non."""
    parts = urlsplit(url)
    return Path(unquote(parts.path)) if parts.scheme == "file" and parts.path else None


def is_remote(url: str) -> bool:
    return urlsplit(url).scheme in {"http", "https"}


def keep(folder: Path, name: str, data: bytes) -> str:
    """Range une image dans le cache, les plus anciennes s'en vont."""
    target = paths.ensure_dir(folder) / name
    target.write_bytes(data)
    for path in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime)[:-ART_KEEP]:
        path.unlink(missing_ok=True)
    return str(target)


def copy_art(path: Path, folder: Path) -> str:
    """Copie d'une pochette locale, ou chaîne vide si elle n'est pas (encore) lisible.

    Copiée, car un navigateur réécrit ou efface la sienne : le nom suit le contenu, une
    image remplacée sous le même chemin se voit donc tout de suite.
    """
    try:
        stat = path.stat()
        if not path.is_file() or not 0 < stat.st_size <= ART_MAX:
            return ""
        name = hashlib.sha256(f"{path}\0{stat.st_mtime_ns}\0{stat.st_size}".encode()).hexdigest()
        target = folder / name
        if target.exists():
            os.utime(target)
            return str(target)
        return keep(folder, name, path.read_bytes())
    except OSError:
        return ""


def inline_art(url: str, folder: Path) -> str:
    """Pochette ``data:image/…`` contenue dans l'adresse elle-même."""
    head, _, body = url.partition(",")
    if not head.startswith("data:image/") or len(body) > ART_MAX * 2:
        return ""
    try:
        data = base64.b64decode(body) if head.endswith(";base64") else unquote_to_bytes(body)
    except ValueError:
        return ""
    if not 0 < len(data) <= ART_MAX:
        return ""
    return keep(folder, hashlib.sha256(url.encode()).hexdigest(), data)


def download_art(url: str, folder: Path) -> str:
    """Pochette en ligne, gardée en cache. Seulement http(s), une image, 5 Mo au plus."""
    if not is_remote(url):
        return ""
    name = hashlib.sha256(url.encode()).hexdigest()
    target = folder / name
    if target.exists():
        os.utime(target)
        return str(target)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=8) as reply:  # noqa: S310  (schéma vérifié)
        # Une redirection ne doit pas mener ailleurs que sur le web.
        if not is_remote(reply.geturl()) or not reply.headers.get_content_type().startswith("image/"):
            return ""
        data = reply.read(ART_MAX + 1)
    if not data or len(data) > ART_MAX:
        return ""
    return keep(folder, name, data)


def app_icon(entry: str, identity: str, player: str) -> str:
    """Icône de l'application qui joue : nom de thème ou chemin, vide si inconnue."""
    wanted = {name.lower().removesuffix(".desktop") for name in (entry, player) if name}
    best, score = None, 0
    for app in Gio.AppInfo.get_all():
        app_id = (app.get_id() or "").lower().removesuffix(".desktop")
        points = 0
        if app_id in wanted:
            points = 3
        elif {app_id.rpartition("_")[2], app_id.rpartition(".")[2]} & wanted:  # snap, flatpak
            points = 2
        elif identity and (app.get_name() or "").lower() == identity.lower():
            points = 1
        elif any(app_id.startswith(f"{name}-") for name in wanted):  # firefox-esr
            points = 1
        if points > score and app.get_icon() is not None:
            best, score = app, points
    icon = best.get_icon() if best else None
    return icon.to_string() or "" if icon is not None else ""


class MediaModule(Module):
    """Lecteurs MPRIS. Celui qui joue passe devant, sinon le dernier à avoir joué."""

    async def start(self) -> None:
        self._players: dict[str, dict[str, Any]] = {}
        self._seen: dict[str, float] = {}
        self._owners: dict[str, str] = {}
        #: Adresse → (image, instant du dernier essai).
        self._art: dict[str, tuple[str, float]] = {}
        self._apps: dict[str, dict[str, str]] = {}
        self._loading: set[str] = set()
        self._tasks: set[asyncio.Task[Any]] = set()
        self._pending: asyncio.TimerHandle | None = None
        self._subscriptions: list[int] = []
        self._bus: Gio.DBusConnection | None = None
        self._spawn(self._connect())

    async def stop(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
        for task in list(self._tasks):
            task.cancel()
        if self._bus is not None:
            for subscription in self._subscriptions:
                self._bus.signal_unsubscribe(subscription)

    def on_setting_changed(self, key: str, value: Any) -> None:
        self._art.clear()
        self._changed()

    # -- actions ------------------------------------------------------------------------

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        current = self._current()
        if current is None:
            return {"available": False}
        state = self._players[current]
        url = state["art_url"]
        return {
            "available": True, **state, **self._apps.get(current, {"app": "", "icon": ""}),
            "art": await self._art_for(url),
            # L'image existe, mais il faudrait la télécharger.
            "art_blocked": is_remote(url) and not self.ctx.setting("remote_art"),
        }

    @action()
    async def play_pause(self, _params: dict[str, Any]) -> dict[str, Any]:
        return await self._command("PlayPause")

    @action("next")
    async def next_track(self, _params: dict[str, Any]) -> dict[str, Any]:
        return await self._command("Next")

    @action()
    async def previous(self, _params: dict[str, Any]) -> dict[str, Any]:
        return await self._command("Previous")

    # -- lecteurs -----------------------------------------------------------------------

    def _current(self) -> str | None:
        shown = {name: p for name, p in self._players.items() if p["title"] and not p["stopped"]}
        if not shown:
            return None
        # À égalité, une vraie musique (avec pochette) passe devant un onglet sans nom d'artiste.
        return max(shown, key=lambda name: (shown[name]["playing"], bool(shown[name]["art_url"]),
                                            self._seen.get(name, 0.0), name))

    async def _connect(self) -> None:
        try:
            self._bus = bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            self._subscriptions = [
                bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", None, None,
                                     Gio.DBusSignalFlags.NONE, self._on_owner),
                bus.signal_subscribe(None, "org.freedesktop.DBus.Properties", "PropertiesChanged", PATH, PLAYER,
                                     Gio.DBusSignalFlags.NONE, self._on_properties),
            ]
            reply = await dbus_async.call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                          "org.freedesktop.DBus", "ListNames", None, "(as)")
        except GLib.Error as exc:
            self.ctx.log.warning("Bus de session indisponible : %s", exc.message)
            return
        for name in reply.unpack()[0]:
            if name.startswith(PREFIX):
                await self._add(name)

    async def _add(self, name: str) -> None:
        assert self._bus is not None
        try:
            owner = await dbus_async.call(self._bus, "org.freedesktop.DBus", "/org/freedesktop/DBus",
                                          "org.freedesktop.DBus", "GetNameOwner", GLib.Variant("(s)", (name,)), "(s)")
            reply = await dbus_async.call(self._bus, name, PATH, "org.freedesktop.DBus.Properties", "GetAll",
                                          GLib.Variant("(s)", (PLAYER,)), "(a{sv})")
        except GLib.Error as exc:
            self.ctx.log.debug("%s : %s", name, exc.message)
            return
        self._owners[owner.unpack()[0]] = name
        if name not in self._apps:
            await self._identify(name)
        self._set(name, reply.unpack()[0])

    async def _identify(self, name: str) -> None:
        assert self._bus is not None
        player = name.removeprefix(PREFIX).split(".")[0]
        props: dict[str, Any] = {}
        with contextlib.suppress(GLib.Error):
            reply = await dbus_async.call(self._bus, name, PATH, "org.freedesktop.DBus.Properties", "GetAll",
                                          GLib.Variant("(s)", (ROOT,)), "(a{sv})")
            props = reply.unpack()[0]
        identity = _text(props.get("Identity"))
        # Un navigateur peut donner le nom de bus « chromium » à une tout autre application.
        guess = player if not identity or player.lower() in identity.lower() else ""
        icon = await asyncio.to_thread(app_icon, _text(props.get("DesktopEntry")), identity, guess)
        self._apps[name] = {"app": identity or player, "icon": icon}

    def _set(self, name: str, props: dict[str, Any]) -> None:
        state = describe(name, props)
        if state["playing"]:
            self._seen[name] = time.monotonic()
        # Un lecteur qui réannonce la même pochette l'a peut-être réécrite.
        path = local_path(state["art_url"])
        with contextlib.suppress(OSError):
            state["art_stamp"] = float(path.stat().st_mtime) if path is not None else 0.0
        if self._players.get(name) != state:
            self._players[name] = state
            self._changed()

    def _on_owner(self, _c, _s, _p, _i, _m, params: GLib.Variant) -> None:
        name, _old, new = params.unpack()
        if not name.startswith(PREFIX):
            return
        self._owners = {owner: n for owner, n in self._owners.items() if n != name}
        if new:
            self._spawn(self._add(name))
        else:
            self._apps.pop(name, None)
            if self._players.pop(name, None) is not None:
                self._changed()

    def _on_properties(self, _c, sender: str, _p, _i, _m, _params: GLib.Variant) -> None:
        # Les lecteurs n'envoient que ce qui change : on relit tout, c'est plus sûr.
        name = self._owners.get(sender)
        if name is not None:
            self._spawn(self._add(name))

    async def _command(self, method: str) -> dict[str, Any]:
        current = self._current()
        if current is None or self._bus is None:
            raise ActionError("Aucun lecteur")
        try:
            await dbus_async.call(self._bus, current, PATH, PLAYER, method)
        except GLib.Error as exc:
            Gio.DBusError.strip_remote_error(exc)
            raise ActionError(exc.message) from exc
        return {}

    # -- pochette -----------------------------------------------------------------------

    async def _art_for(self, url: str) -> str:
        """Image à montrer tout de suite ; si elle arrive plus tard, « changed » le dira."""
        if not url:
            return ""
        folder = paths.cache_dir() / "art"
        path = local_path(url)
        if path is not None:
            found = await asyncio.to_thread(copy_art, path, folder)
            if not found and url not in self._loading and url not in self._art:
                self._loading.add(url)
                self._spawn(self._wait_for(url, path, folder))
            return found
        if url.startswith("data:"):
            if url not in self._art:
                self._art[url] = (await asyncio.to_thread(inline_art, url, folder), 0.0)
            return self._art[url][0]
        if not is_remote(url) or not self.ctx.setting("remote_art"):
            return ""
        found, at = self._art.get(url, ("", float("-inf")))
        if found and not Path(found).exists():
            found = ""
        if not found and url not in self._loading and time.monotonic() - at > DOWNLOAD_RETRY:
            self._loading.add(url)
            self._spawn(self._download(url, folder))
        return found

    async def _wait_for(self, url: str, path: Path, folder: Path) -> None:
        try:
            for delay in ART_RETRY:
                await asyncio.sleep(delay)
                if await asyncio.to_thread(copy_art, path, folder):
                    self._changed()
                    return
            self._art[url] = ("", time.monotonic())  # n'est plus attendue
        finally:
            self._loading.discard(url)

    async def _download(self, url: str, folder: Path) -> None:
        found = ""
        try:
            with contextlib.suppress(Exception):
                found = await asyncio.to_thread(download_art, url, folder)
            self._art[url] = (found, time.monotonic())
        finally:
            self._loading.discard(url)
        if found:
            self._changed()

    # -- interne ------------------------------------------------------------------------

    def _changed(self) -> None:
        if self._pending is None:
            self._pending = asyncio.get_running_loop().call_later(0.1, self._notify)

    def _notify(self) -> None:
        self._pending = None
        self.ctx.emit("changed", {})

    def _spawn(self, coro: Any) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
