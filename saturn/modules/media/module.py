from __future__ import annotations

import asyncio
import contextlib
import hashlib
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from gi.repository import Gio, GLib

from saturn import dbus_async, paths
from saturn.errors import ActionError
from saturn.module import Module, action

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
ART_MAX = 5 * 1024 * 1024
ART_KEEP = 40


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


def local_art(url: str) -> str:
    """Chemin d'une pochette locale, ou chaîne vide."""
    parts = urlsplit(url)
    if parts.scheme == "file":
        path = Path(unquote(parts.path))
        if path.is_file():
            return str(path)
    return ""


def download_art(url: str, folder: Path) -> str:
    """Pochette en ligne, gardée en cache. Seulement http(s), une image, 5 Mo au plus."""
    if urlsplit(url).scheme not in {"http", "https"}:
        return ""
    target = paths.ensure_dir(folder) / hashlib.sha256(url.encode()).hexdigest()
    if not target.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=8) as reply:  # noqa: S310  (schéma vérifié)
            if not reply.headers.get_content_type().startswith("image/"):
                return ""
            data = reply.read(ART_MAX + 1)
        if not data or len(data) > ART_MAX:
            return ""
        target.write_bytes(data)
        old = sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime)[:-ART_KEEP]
        for path in old:
            path.unlink(missing_ok=True)
    return str(target)


class MediaModule(Module):
    """Lecteurs MPRIS. Celui qui joue passe devant, sinon le dernier à avoir joué."""

    async def start(self) -> None:
        self._players: dict[str, dict[str, Any]] = {}
        self._seen: dict[str, float] = {}
        self._owners: dict[str, str] = {}
        self._art: dict[str, str] = {}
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
        return {"available": True, **state, "art": await self._art_for(state["art_url"])}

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
        return max(shown, key=lambda name: (shown[name]["playing"], self._seen.get(name, 0.0), name))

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
        self._set(name, reply.unpack()[0])

    def _set(self, name: str, props: dict[str, Any]) -> None:
        state = describe(name, props)
        if state["playing"]:
            self._seen[name] = time.monotonic()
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
        elif self._players.pop(name, None) is not None:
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
        if not url:
            return ""
        path = local_art(url)
        if path or not self.ctx.setting("remote_art"):
            return path
        if url not in self._art:
            self._art[url] = ""
            with contextlib.suppress(Exception):
                self._art[url] = await asyncio.to_thread(download_art, url, paths.cache_dir() / "art")
        return self._art[url]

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
