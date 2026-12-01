"""Média, volume, luminosité et moniteur."""

from __future__ import annotations

import asyncio
import http.server
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio, GLib

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.brightness import module as brightness
from saturn.modules.media.module import ART_MAX, app_icon, copy_art, describe, download_art, inline_art, local_path
from saturn.modules.monitor import module as monitor
from saturn.registry import Registry
from tests.conftest import needs_dbus, spawn_daemon, stop_process, wait_for_owner


def _manager(env) -> ModuleManager:
    manager = ModuleManager(Registry(), Config.load(), env)
    manager.discover()
    return manager


def _write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


# -- moniteur ---------------------------------------------------------------------------------


def test_monitor_reads_and_hides_what_is_missing(env, tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, {
        "proc/stat": "cpu  100 0 100 800 0 0 0 0\ncpu0 1\n",
        "proc/meminfo": "MemTotal:       1000 kB\nMemFree: 1 kB\nMemAvailable:    250 kB\n",
        "sys/class/net/wlan0/statistics/rx_bytes": "1000", "sys/class/net/wlan0/statistics/tx_bytes": "0",
        "sys/class/net/wlan0/device/x": "",
        "sys/class/net/docker0/statistics/rx_bytes": "999999", "sys/class/net/docker0/statistics/tx_bytes": "0",
        "sys/class/power_supply/souris/type": "Battery", "sys/class/power_supply/souris/scope": "Device",
        "sys/class/power_supply/souris/capacity": "5",
    })
    monkeypatch.setattr(monitor.MonitorModule, "root", tmp_path)

    async def scenario() -> None:
        manager = _manager(env)
        await manager.set_enabled("monitor", True)

        async def later() -> None:
            await asyncio.sleep(0.1)
            _write(tmp_path, {"proc/stat": "cpu  150 0 100 850 0 0 0 0\n", "sys/class/net/wlan0/statistics/rx_bytes": "3000"})

        task = asyncio.create_task(later())
        first = await manager.call_action("monitor", "sample", {})
        await task
        assert first["cpu"] == 0.5 and first["memory"] == 0.75
        assert 5000 < first["down"] <= 10500 and first["up"] == 0  # ni lo, ni docker
        assert "gpu" not in first and "battery" not in first and "power" not in first

        _write(tmp_path, {
            "sys/class/drm/card1/device/gpu_busy_percent": "13\n",
            "sys/class/power_supply/BAT1/type": "Battery", "sys/class/power_supply/BAT1/capacity": "85",
            "sys/class/power_supply/BAT1/status": "Discharging", "sys/class/power_supply/BAT1/power_now": "8200000",
        })
        second = await manager.call_action("monitor", "sample", {})
        assert second["gpu"] == 0.13 and second["battery"] == 0.85 and second["power"] == 8.2
        assert second["plugged"] is False and second["cpu"] == 0
        await manager.stop()

    asyncio.run(scenario())


# -- luminosité -------------------------------------------------------------------------------


def test_brightness_device_choice(tmp_path: Path, env, monkeypatch) -> None:
    _write(tmp_path, {
        "backlight/raw0/max_brightness": "100", "backlight/raw0/brightness": "1", "backlight/raw0/type": "raw",
        "backlight/fw0/max_brightness": "200", "backlight/fw0/brightness": "50", "backlight/fw0/type": "firmware",
        "leds/input3::capslock/max_brightness": "1",
    })
    assert brightness.find_device("display", tmp_path).name == "fw0"
    assert brightness.find_device("keyboard", tmp_path) is None
    monkeypatch.setattr(brightness.BrightnessModule, "sys", tmp_path)
    sent: list[tuple] = []

    async def fake(*args: Any, **_kw: Any) -> Any:
        if args and args[-1].__class__ is GLib.Variant:
            sent.append(args[-1].unpack())
        return "/session"

    monkeypatch.setattr(brightness.dbus_async, "get_bus", fake)
    monkeypatch.setattr(brightness.dbus_async, "call", fake)
    monkeypatch.setattr(brightness, "session_path", fake)

    async def scenario() -> None:
        manager = _manager(env)
        await manager.set_enabled("brightness", True)
        call = manager.call_action
        assert await call("brightness", "status", {}) == {"available": True, "display": 0.25, "keyboard": -1.0}
        await call("brightness", "set", {"value": 0.0})
        await call("brightness", "set", {"value": 2})
        for bad in ({"value": True}, {"value": 0.5, "target": "keyboard"}, {"value": 0.5, "target": "../../etc"}):
            with pytest.raises(ActionError):
                await call("brightness", "set", bad)
        await manager.stop()

    asyncio.run(scenario())
    assert sent == [("backlight", "fw0", 2), ("backlight", "fw0", 200)]  # jamais tout noir


# -- média ------------------------------------------------------------------------------------


def test_media_metadata_and_art(tmp_path: Path) -> None:
    state = describe("org.mpris.MediaPlayer2.vlc.instance7", {
        "PlaybackStatus": "Playing",
        "Metadata": {"xesam:title": "Titre", "xesam:artist": ["A", "B"], "mpris:artUrl": "file:///x"},
    })
    assert state["player"] == "vlc" and state["artist"] == "A, B" and state["playing"]
    cover = tmp_path / "é c.png"
    cover.write_bytes(b"x")
    assert local_path(cover.as_uri()) == cover and local_path("https://exemple.fr/a.png") is None
    folder = tmp_path / "art"
    first = copy_art(cover, folder)
    assert Path(first).read_bytes() == b"x" and copy_art(cover, folder) == first
    cover.write_bytes(b"autre")  # même chemin, autre image : autre copie
    assert Path(copy_art(cover, folder)).read_bytes() == b"autre" != Path(first).read_bytes()
    assert copy_art(tmp_path / "absent.png", folder) == "" and copy_art(tmp_path, folder) == ""
    cover.write_bytes(b"0" * (ART_MAX + 1))
    assert copy_art(cover, folder) == ""
    assert Path(inline_art("data:image/png;base64,eHk=", folder)).read_bytes() == b"xy"
    assert inline_art("data:text/html;base64,eHk=", folder) == "" == inline_art("data:image/png;base64,é", folder)
    assert download_art("file:///etc/passwd", folder) == ""


def test_application_icon(tmp_path: Path, monkeypatch) -> None:
    class App:
        def __init__(self, id_: str, name: str) -> None:
            self.id, self.name = id_, name

        def get_id(self):
            return self.id

        def get_name(self):
            return self.name

        def get_icon(self):
            return Gio.ThemedIcon.new(f"icone-{self.id}")

    apps = [App("spotify_spotify.desktop", "Spotify"), App("org.gnome.Music.desktop", "Musique"),
            App("firefox-esr.desktop", "Firefox ESR"), App("claude.desktop", "Claude"), App("chromium.desktop", "Chromium")]
    monkeypatch.setattr(Gio.AppInfo, "get_all", lambda: apps)
    assert app_icon("spotify", "Spotify", "spotify") == "icone-spotify_spotify.desktop"
    assert app_icon("org.gnome.Music", "Musique", "") == "icone-org.gnome.Music.desktop"
    assert app_icon("", "Mozilla Firefox", "firefox") == "icone-firefox-esr.desktop"
    assert app_icon("", "Claude", "") == "icone-claude.desktop"  # Electron : nom de bus « chromium »
    assert app_icon("", "Inconnu", "") == ""


PLAYER_XML = """<node><interface name="org.mpris.MediaPlayer2.Player">
<method name="PlayPause"/><method name="Next"/><method name="Previous"/>
<property name="PlaybackStatus" type="s" access="read"/><property name="Metadata" type="a{sv}" access="read"/>
</interface></node>"""


@needs_dbus
def test_media_art_late_replaced_and_remote(bus, tmp_path: Path) -> None:
    address, connection = bus
    picture = b"\x89PNG image"
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200 if self.path == "/a.png" else 404)
            self.send_header("Content-Type", "image/png")
            self.end_headers()
            self.wfile.write(picture)

        def log_message(self, *_args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    late = tmp_path / "chromium.png"
    state = {"status": "Playing", "title": "Titre", "art": late.as_uri()}
    link = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def get(_c, _s, _p, _i, prop):
        return GLib.Variant("s", state["status"]) if prop == "PlaybackStatus" else GLib.Variant(
            "a{sv}", {"xesam:title": GLib.Variant("s", state["title"]), "mpris:artUrl": GLib.Variant("s", state["art"])})

    link.register_object("/org/mpris/MediaPlayer2", Gio.DBusNodeInfo.new_for_xml(PLAYER_XML).interfaces[0],
                         lambda *a: None, get, None)
    link.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                   GLib.Variant("(su)", ("org.mpris.MediaPlayer2.chromium.instance1", 4)), None, 0, -1, None)

    def change(**values: str) -> None:
        state.update(values)
        link.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                         GLib.Variant("(sa{sv}as)", ("org.mpris.MediaPlayer2.Player", {}, ["Metadata"])))

    def call(method: str, *args) -> Any:
        result: list[Any] = []
        connection.call("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", method, GLib.Variant(*args),
                        None, 0, 5000, None, lambda c, r: result.append(c.call_finish(r).unpack()))
        while not result:
            GLib.MainContext.default().iteration(True)
        return result[0]

    def status() -> dict[str, Any]:
        return call("CallAction", "(ssa{sv})", ("media", "status", {}))[0]

    def wait(predicate) -> None:
        deadline = time.monotonic() + 6
        while not predicate(status()):
            assert time.monotonic() < deadline, status()
            time.sleep(0.05)

    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        wait(lambda s: s["available"] and s["art"] == "" and s["art_blocked"] is False)
        late.write_bytes(b"une")  # annoncée avant d'être écrite
        wait(lambda s: s["art"] and Path(s["art"]).read_bytes() == b"une")
        before = status()["art"]
        late.write_bytes(b"deux !")  # même chemin
        change(title="Suivant")
        wait(lambda s: s["art"] != before and Path(s["art"]).read_bytes() == b"deux !")
        late.unlink()  # le navigateur l'efface : notre copie reste affichable jusqu'au morceau suivant
        assert Path(before).exists()

        url = f"http://127.0.0.1:{server.server_port}"
        change(art=f"{url}/a.png")
        wait(lambda s: s["art_blocked"] is True and s["art"] == "")
        assert not hits  # rien sans accord
        call("SetSetting", "(ssv)", ("media", "remote_art", GLib.Variant("b", True)))
        wait(lambda s: s["art"] and Path(s["art"]).read_bytes() == picture and not s["art_blocked"])
        change(art=f"{url}/absente.png")
        wait(lambda s: s["art_url"].endswith("absente.png"))
        for _ in range(5):
            status()
            time.sleep(0.1)
        assert hits.count("/absente.png") == 1 and status()["art"] == ""  # pas redemandée en boucle
    finally:
        server.shutdown()
        link.close_sync(None)
        assert stop_process(daemon) == 0, daemon.stderr.read()


@needs_dbus
def test_media_follows_real_players(bus, tmp_path: Path) -> None:
    address, connection = bus
    cover = tmp_path / "cover.png"
    cover.write_bytes(b"x")
    calls: list[str] = []
    context = GLib.MainContext.default()

    def player(name: str, title: str, art: str):
        link = Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None)
        state = {"status": "Paused", "title": title}

        def get(_c, _s, _p, _i, prop):
            if prop == "PlaybackStatus":
                return GLib.Variant("s", state["status"])
            return GLib.Variant("a{sv}", {"xesam:title": GLib.Variant("s", state["title"]),
                                          "mpris:artUrl": GLib.Variant("s", art)})

        def call(_c, _s, _p, _i, method, _params, invocation):
            calls.append(f"{name}.{method}")
            invocation.return_value(None)

        iface = Gio.DBusNodeInfo.new_for_xml(PLAYER_XML).interfaces[0]
        link.register_object("/org/mpris/MediaPlayer2", iface, call, get, None)
        link.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                       GLib.Variant("(su)", (f"org.mpris.MediaPlayer2.{name}", 4)), None, 0, -1, None)

        def change(**values: str) -> None:
            state.update(values)
            link.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", ("org.mpris.MediaPlayer2.Player", {}, ["PlaybackStatus"])))

        return link, change

    def action(name: str) -> dict[str, Any]:
        result: list[Any] = []
        connection.call("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
                        GLib.Variant("(ssa{sv})", ("media", name, {})), None, 0, 5000, None,
                        lambda c, r: result.append(c.call_finish(r).unpack()[0]))
        while not result:
            context.iteration(True)
        return result[0]

    def wait(predicate) -> None:
        deadline = time.monotonic() + 5
        while not predicate(action("status")):
            assert time.monotonic() < deadline, action("status")
            time.sleep(0.05)

    first, change_first = player("premier", "Un", cover.as_uri())
    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        wait(lambda s: s.get("title") == "Un" and Path(s["art"]).read_bytes() == b"x" and not s["playing"])
        second, change_second = player("second", "Deux", "https://exemple.invalid/a.png")
        change_second(status="Playing")
        wait(lambda s: s["title"] == "Deux" and s["playing"] and s["art"] == "" and s["art_blocked"])  # rien n'est téléchargé
        action("play_pause")
        action("next")
        assert calls == ["second.PlayPause", "second.Next"]
        change_second(status="Paused")
        change_first(status="Playing")
        wait(lambda s: s["title"] == "Un" and s["playing"])
        first.close_sync(None)
        wait(lambda s: s.get("title") == "Deux")
        second.close_sync(None)
        wait(lambda s: s == {"available": False})
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()


