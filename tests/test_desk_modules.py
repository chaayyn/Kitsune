"""Média, volume, luminosité et moniteur."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio, GLib

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.audio.module import parse_pactl, parse_wpctl
from saturn.modules.brightness import module as brightness
from saturn.modules.media.module import describe, download_art, local_art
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


# -- volume -----------------------------------------------------------------------------------


def test_volume_parsing() -> None:
    assert parse_wpctl("Volume: 0.42\n") == (0.42, False)
    assert parse_wpctl("Volume: 0.00 [MUTED]") == (0.0, True)
    assert parse_pactl("Volume: front-left: 32768 /  50% / -18 dB", "Mute: yes") == (0.5, True)
    with pytest.raises(ValueError):
        parse_wpctl("erreur")


@pytest.mark.parametrize("tool", ["wpctl", "pactl"])
def test_volume_never_exceeds_100(tool: str, env, tmp_path: Path, monkeypatch) -> None:
    script = tmp_path / tool
    script.write_text(f'#!/bin/sh\necho "$*" >> {tmp_path}/log\ncase "$*" in get-volume*) echo "Volume: 0.30";; '
                      '*get-sink-volume*) echo "30%";; *get-sink-mute*) echo "Mute: no";; esac\n')
    script.chmod(0o755)
    (tmp_path / "env").write_text(f'#!/bin/sh\nshift\nexec {tmp_path}/"$@"\n')
    (tmp_path / "env").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))

    async def scenario() -> None:
        manager = _manager(env)
        await manager.set_enabled("audio", True)
        call = manager.call_action
        assert await call("audio", "status", {}) == {"available": True, "volume": 0.3, "muted": False}
        await call("audio", "set", {"volume": 4.0})
        await call("audio", "set", {"muted": True})
        for bad in ({}, {"volume": "fort"}, {"volume": True}):
            with pytest.raises(ActionError):
                await call("audio", "set", bad)
        await manager.stop()

    asyncio.run(scenario())
    log = (tmp_path / "log").read_text()
    assert "100%" in log and "400%" not in log and "mute" in log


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
    assert local_art(cover.as_uri()) == str(cover)
    assert local_art("file:///absent.png") == "" and local_art("https://exemple.fr/a.png") == ""
    assert download_art("file:///etc/passwd", tmp_path / "art") == ""


PLAYER_XML = """<node><interface name="org.mpris.MediaPlayer2.Player">
<method name="PlayPause"/><method name="Next"/><method name="Previous"/>
<property name="PlaybackStatus" type="s" access="read"/><property name="Metadata" type="a{sv}" access="read"/>
</interface></node>"""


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
        wait(lambda s: s.get("title") == "Un" and s["art"] == str(cover) and not s["playing"])
        second, change_second = player("second", "Deux", "https://exemple.invalid/a.png")
        change_second(status="Playing")
        wait(lambda s: s["title"] == "Deux" and s["playing"] and s["art"] == "")  # rien n'est téléchargé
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


