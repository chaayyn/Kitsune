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
from saturn.modules.timer.module import TimerModule, parse_presets
from saturn.registry import Registry
from tests.conftest import needs_dbus, spawn_daemon, stop_process, wait_for_owner


def _manager(env) -> ModuleManager:
    manager = ModuleManager(Registry(), Config.load(), env)
    manager.discover()
    return manager


def test_presets() -> None:
    assert parse_presets(["5", " 10 ", "x", "0", "5", "99999"]) == [5, 10]


def test_timer_and_stopwatch(env, monkeypatch, isolated_xdg: Path) -> None:
    events: list[str] = []
    notified: list[tuple] = []

    async def notify(_self, label, total):
        notified.append((label, total))

    monkeypatch.setattr(TimerModule, "_notify", notify)

    async def scenario() -> None:
        manager = _manager(env)
        manager.event_listeners.append(lambda mid, ev, _d: mid == "timer" and events.append(ev))
        await manager.set_enabled("timer", True)

        async def call(action: str, **params: Any):
            return await manager.call_action("timer", action, params)

        state = await call("start", seconds=1, label="Thé")
        assert state["running"] and state["total"] == 1
        await asyncio.sleep(1.2)
        assert not (await call("status"))["running"] and notified == [("Thé", 1)]

        await call("start", seconds=100)
        paused = await call("pause")
        assert paused["paused"] and 98 < paused["left"] <= 100
        await asyncio.sleep(0.3)
        assert (await call("status"))["left"] == paused["left"]  # figé
        await call("resume")
        assert 150 < (await call("add", seconds=60))["until"] - time.time() <= 160
        assert (await call("add", seconds=-9999))["until"] - time.time() <= 1  # jamais négatif
        await call("stop")
        for bad in ({"seconds": 0}, {"seconds": True}, {"seconds": 1e9}, {}):
            with pytest.raises(ActionError):
                await call("start", **bad)
        with pytest.raises(ActionError):
            await call("add", seconds=5)

        await call("sw_toggle")
        await asyncio.sleep(0.2)
        assert len((await call("sw_lap"))["laps"]) == 1
        stopped = await call("sw_toggle")
        assert 0.15 < stopped["sw_elapsed"] < 1 and not stopped["sw_running"]
        with pytest.raises(ActionError):
            await call("sw_lap")

        # L'état survit à un redémarrage du démon, minuteur compris.
        await call("start", seconds=500, label="Long")
        await manager.stop()
        again = _manager(env)
        await again.set_enabled("timer", True)
        state = await again.call_action("timer", "status", {})
        assert state["running"] and state["label"] == "Long" and 495 < state["until"] - time.time() <= 500
        assert state["sw_elapsed"] == stopped["sw_elapsed"] and len(state["laps"]) == 1
        assert (await again.call_action("timer", "sw_reset", {}))["laps"] == []
        await again.stop()

        # Fichier abîmé : on repart de zéro, sans planter.
        (isolated_xdg / "data/saturn/modules/timer/state.json").write_text('{"until": "x", "laps": [{}]}')
        third = _manager(env)
        await third.set_enabled("timer", True)
        assert (await third.call_action("timer", "status", {}))["laps"] == []
        await third.stop()

    asyncio.run(scenario())
    assert "finished" in events and "changed" in events


@needs_dbus
def test_real_notification(bus) -> None:
    address, connection = bus
    seen: list[tuple] = []
    xml = """<node><interface name="org.freedesktop.Notifications"><method name="Notify">
      <arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/>
      <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/>
      <arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/>
    </method></interface></node>"""

    def on_call(_c, _s, _p, _i, _m, params, invocation) -> None:
        seen.append(params.unpack())
        invocation.return_value(GLib.Variant("(u)", (1,)))

    connection.register_object("/org/freedesktop/Notifications", Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0],
                               on_call, None, None)
    connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                         GLib.Variant("(su)", ("org.freedesktop.Notifications", 4)), None, 0, -1, None)
    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        connection.call_sync("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
                             GLib.Variant("(ssa{sv})", ("timer", "start", {"seconds": GLib.Variant("x", 1),
                                                                           "label": GLib.Variant("s", "Pâtes")})),
                             None, 0, 5000, None)
        deadline = time.monotonic() + 4
        while not seen and time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.01)
        assert seen[0][3] == "Pâtes" and seen[0][6]["sound-name"] == "alarm-clock-elapsed"
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()
