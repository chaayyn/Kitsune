from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio, GLib

from saturn.config import Config
from saturn.manager import ModuleManager
from saturn.modules.clipboard import backends
from saturn.modules.clipboard_clear import module as clear_module
from saturn.registry import Registry
from tests.conftest import ROOT, call_daemon, needs_dbus, spawn_daemon, stop_process, wait_for_owner


class FakeBackend(backends.ClipboardBackend):
    last: FakeBackend

    def __init__(self, ctx, on_copy) -> None:
        super().__init__(ctx, on_copy)
        self.cleared = 0
        FakeBackend.last = self

    async def clear(self) -> None:
        self.cleared += 1
        self.on_content(None, ())  # un vidage provoque lui-même un changement


class FakeWatcher:
    last: FakeWatcher

    def __init__(self, on_lock, on_sleep, _spawn, _log) -> None:
        self.on_lock, self.on_sleep = on_lock, on_sleep
        FakeWatcher.last = self

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


def test_delay_lock_and_sleep(env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clear_module.ClipboardClearModule, "backend_factory", staticmethod(FakeBackend))
    monkeypatch.setattr(clear_module.ClipboardClearModule, "watcher_factory", FakeWatcher)
    monkeypatch.setattr(clear_module, "ECHO_SECONDS", 0.2)
    reasons: list[str] = []

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        manager.event_listeners.append(
            lambda mid, ev, data: mid == "clipboard_clear" and ev == "cleared" and reasons.append(data["reason"]))
        assert not manager.is_enabled("clipboard_clear")  # rien n'est vidé sans l'avoir choisi
        manager.set_setting("clipboard_clear", "delay", 1)
        await manager.set_enabled("clipboard_clear", True)
        backend, watcher = FakeBackend.last, FakeWatcher.last

        backend.on_content(None, ())
        await asyncio.sleep(0.6)
        backend.on_content(None, ())  # nouvelle copie : le délai repart
        await asyncio.sleep(0.6)
        assert backend.cleared == 0
        await asyncio.sleep(0.6)
        assert backend.cleared == 1
        status = await manager.call_action("clipboard_clear", "status", {})
        assert status["remaining"] == -1  # le vidage n'a pas relancé le délai

        await asyncio.sleep(0.3)
        watcher.on_lock()
        await asyncio.sleep(0.05)
        await watcher.on_sleep()
        assert backend.cleared == 3
        for key in ("on_lock", "on_sleep"):
            manager.set_setting("clipboard_clear", key, False)
        watcher.on_lock()
        await watcher.on_sleep()
        manager.set_setting("clipboard_clear", "delay", 0)
        await asyncio.sleep(0.3)
        backend.on_content(None, ())
        await asyncio.sleep(0.1)
        assert backend.cleared == 3
        assert (await manager.call_action("clipboard_clear", "status", {}))["remaining"] == -1
        await manager.stop()

    asyncio.run(scenario())
    assert reasons == ["delay", "lock", "sleep"]


@needs_dbus
def test_real_lock_sleep_and_gnome_extension(bus, monkeypatch: pytest.MonkeyPatch) -> None:
    """Vrai démon, faux logind ; ce processus joue l'extension GNOME."""
    address, connection = bus
    monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", address)
    fakes = subprocess.Popen([sys.executable, str(Path(__file__).with_name("fake_desktop_services.py"))],
                             env=dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address))
    events: list[tuple[str, Any]] = []
    ack = [True]

    def on_event(*args: Any) -> None:
        module_id, event, data = args[5].unpack()
        if module_id != "clipboard_clear":
            return
        events.append((event, data))
        if event == "clear" and ack[0]:
            connection.call("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
                            GLib.Variant("(ssa{sv})", ("clipboard_clear", "cleared", {})), None, 0, -1, None)

    connection.signal_subscribe("org.saturn.Daemon", "org.saturn.Daemon1", "ModuleEvent", None, None,
                                Gio.DBusSignalFlags.NONE, on_event)

    def name(method: str) -> None:
        sig = GLib.Variant("(su)", ("org.saturn.Shell", 4)) if method == "RequestName" else \
            GLib.Variant("(s)", ("org.saturn.Shell",))
        connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                             method, sig, None, 0, -1, None)

    def test(method: str, params: GLib.Variant | None = None):
        reply = connection.call_sync("org.saturn.Test", "/org/saturn/Test", "org.saturn.Test1", method, params,
                                     None, 0, 5000, None)
        return reply.unpack()

    def held() -> list[str]:
        return list(json.loads(test("State")[0])["logind"].values())

    def wait(predicate, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not predicate():
            assert time.monotonic() < deadline, events
            GLib.MainContext.default().iteration(False)
            time.sleep(0.01)

    time.sleep(0.4)
    name("RequestName")
    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        call_daemon(connection, "SetModuleEnabled", ("clipboard_clear", True), "(sb)")
        notice = lambda: call_daemon(connection, "GetModule", ("clipboard_clear",), "(s)")[0]["notice"]  # noqa: E731
        wait(lambda: "trop ancienne" in notice(), 6)  # l'extension ne s'est pas annoncée
        call_daemon(connection, "CallAction", ("clipboard_clear", "hello", {}), "(ssa{sv})")
        wait(lambda: notice() == "")
        wait(lambda: held() == ["sleep/delay"])  # la veille sera retenue le temps de vider

        test("Lock")
        wait(lambda: ("cleared", {"reason": "lock"}) in events)

        test("Sleep", GLib.Variant("(b)", (True,)))
        wait(lambda: ("cleared", {"reason": "sleep"}) in events)
        wait(lambda: held() == [])  # … puis elle est relâchée
        test("Sleep", GLib.Variant("(b)", (False,)))
        wait(lambda: held() == ["sleep/delay"])  # et retenue à nouveau au réveil

        # Une extension muette ne bloque pas la veille.
        ack[0] = False
        events.clear()
        test("Sleep", GLib.Variant("(b)", (True,)))
        wait(lambda: held() == [], 4)
        assert "cleared" not in [event for event, _ in events]  # jamais annoncé sans confirmation
        test("Sleep", GLib.Variant("(b)", (False,)))
        wait(lambda: held() == ["sleep/delay"])

        # Extension désactivée (écran verrouillé) : le vidage est fait à son retour.
        name("ReleaseName")
        events.clear()
        time.sleep(0.2)
        test("Lock")
        time.sleep(0.5)
        GLib.MainContext.default().iteration(False)
        assert events == []
        name("RequestName")
        wait(lambda: "clear" in [event for event, _ in events])
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()
        stop_process(fakes)


@pytest.mark.skipif(not (shutil.which("Xvfb") and shutil.which("xclip")), reason="Xvfb ou xclip absent")
def test_x11_really_clears_and_keeps_history(tmp_path: Path) -> None:
    script = tmp_path / "check.py"
    script.write_text(textwrap.dedent("""
        import asyncio, subprocess
        from gi.events import GLibEventLoop
        from gi.repository import GLib
        from saturn.config import Config
        from saturn.desktop import Desktop, Environment, Family, SessionType
        from saturn.manager import ModuleManager
        from saturn.modules.clipboard_clear import module
        from saturn.registry import Registry

        class Quiet:
            def __init__(self, *a): pass
            async def start(self): pass
            async def stop(self): pass

        module.ClipboardClearModule.watcher_factory = Quiet

        async def main():
            m = ModuleManager(Registry(), Config.load(), Environment(Desktop.XFCE, Family.OTHER, SessionType.X11))
            m.discover()
            m.set_setting("clipboard_clear", "delay", 1)
            await m.set_enabled("clipboard", True)
            await m.set_enabled("clipboard_clear", True)
            assert m.is_running("clipboard_clear"), m.state("clipboard_clear").error
            await asyncio.sleep(0.3)
            subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=b"secret", check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            read = lambda: asyncio.to_thread(subprocess.run, ["timeout", "2", "xclip", "-selection", "clipboard",
                                             "-o"], capture_output=True)
            await asyncio.sleep(0.5)
            assert (await read()).stdout == b"secret"
            await asyncio.sleep(1.5)
            assert (await read()).stdout == b""
            items = (await m.call_action("clipboard", "list", {}))["items"]
            assert [i["text"] for i in items] == ["secret"]
            await m.stop()
            print("ok")

        asyncio.run(main(), loop_factory=lambda: GLibEventLoop(GLib.MainContext.default()))
    """))
    display = ":%d" % (200 + os.getpid() % 40)
    xvfb = subprocess.Popen(["Xvfb", display, "-nolisten", "tcp"], stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        env = dict(os.environ, DISPLAY=display, GDK_BACKEND="x11", PYTHONPATH=str(ROOT), NO_AT_BRIDGE="1")
        env.pop("WAYLAND_DISPLAY", None)
        done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=30)
        assert done.returncode == 0 and "ok" in done.stdout, done.stdout + done.stderr
    finally:
        xvfb.terminate()
        xvfb.wait()
