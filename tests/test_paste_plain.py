from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from gi.repository import Gio, GLib

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.manager import ModuleManager
from saturn.registry import Registry
from tests.conftest import ROOT, needs_dbus, spawn_daemon, stop_process, wait_for_owner

SWAY = Environment(Desktop.SWAY, Family.WLROOTS, SessionType.WAYLAND)
KDE = Environment(Desktop.KDE, Family.KDE, SessionType.WAYLAND)


def _bin(directory: Path, name: str, script: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(0o755)


@pytest.fixture
def wl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Faux wl-paste / wl-copy / wtype : « log » garde tout ce qui est appelé."""
    d = tmp_path / "wl"
    d.mkdir()
    (d / "types").write_text("text/html\ntext/plain;charset=utf-8\n")
    (d / "text").write_text("une ligne")
    _bin(d, "wl-paste", f'case "$*" in *--list-types*) cat {d}/types;; *) cat {d}/text;; esac\n')
    _bin(d, "wl-copy", f'echo "wl-copy $* <$(cat)>" >> {d}/log\n')
    _bin(d, "wtype", f'case "$1" in -) echo "wtype <$(cat)>" >> {d}/log;; *) echo "wtype $*" >> {d}/log;; esac\n')
    _bin(d, "ydotool", f'echo "ydotool $*" >> {d}/log\n')
    (d / "log").write_text("")
    # Seulement nos faux outils et le strict nécessaire : jamais les vrais.
    for tool in ("sh", "cat", "echo"):
        (d / tool).symlink_to(shutil.which(tool))
    monkeypatch.setenv("PATH", str(d))
    return d


def _paste(env: Environment) -> dict:
    results: list[dict] = []

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        manager.event_listeners.append(
            lambda mid, ev, data: mid == "paste_plain" and ev == "pasted" and results.append(data)
        )
        await manager.set_enabled("paste_plain", True)
        assert (await manager.call_action("paste_plain", "paste", {}))["started"]
        for _ in range(100):
            await asyncio.sleep(0.02)
            if results:
                break
        await manager.stop()

    asyncio.run(scenario())
    return results[0]


def test_wlroots_types_a_single_line_without_touching_the_clipboard(wl: Path) -> None:
    assert _paste(SWAY) == {"status": "ok", "restored": True, "message": ""}
    assert (wl / "log").read_text().splitlines() == ["wtype <une ligne>"]


def test_wlroots_multiline_admits_formatting_is_lost(wl: Path) -> None:
    (wl / "text").write_text("une\ndeux")
    result = _paste(SWAY)
    assert result["status"] == "ok" and result["restored"] is False and "non remise" in result["message"]
    assert (wl / "log").read_text().splitlines()[-1] == "wtype -M ctrl v -m ctrl"


def test_plain_text_is_pasted_as_is(wl: Path) -> None:
    (wl / "types").write_text("text/plain\nUTF8_STRING\n")
    assert _paste(SWAY)["restored"] is True
    assert "wl-copy" not in (wl / "log").read_text()


def test_kde_uses_ydotool_or_leaves_the_text_ready(wl: Path) -> None:
    assert _paste(KDE)["status"] == "ok"
    assert "ydotool key" in (wl / "log").read_text()
    (wl / "ydotool").unlink()
    result = _paste(KDE)
    assert result["status"] == "ready" and "Ctrl+V" in result["message"]


def test_nothing_to_paste(wl: Path) -> None:
    (wl / "types").write_text("image/png\n")
    assert _paste(SWAY)["status"] == "empty"


# -- GNOME : la demande part à l'extension, et seulement si elle est là ------------------------


def test_a_silent_extension_is_reported(env, monkeypatch) -> None:
    from saturn.modules.paste_plain import module

    async def present(_self) -> bool:
        return True

    monkeypatch.setattr(module, "SHELL_TIMEOUT", 0.1)
    monkeypatch.setattr(module.PastePlainModule, "_shell_present", present)
    result = _paste(env)
    assert result["status"] == "error" and "reconnectez-vous" in result["message"]


@needs_dbus
def test_gnome_delegates_to_the_extension(bus) -> None:
    address, connection = bus
    events: list[tuple] = []
    connection.signal_subscribe("org.saturn.Daemon", "org.saturn.Daemon1", "ModuleEvent", None, None,
                                Gio.DBusSignalFlags.NONE, lambda *a: events.append(a[5].unpack()))

    def call(action: str, params: dict | None = None):
        return connection.call_sync(
            "org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
            GLib.Variant("(ssa{sv})", ("paste_plain", action, params or {})), None, 0, 5000, None).unpack()[0]

    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        with pytest.raises(GLib.Error, match="extension GNOME"):
            call("paste")
        connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                             "RequestName", GLib.Variant("(su)", ("org.saturn.Shell", 4)), None, 0, -1, None)
        assert call("paste") == {"started": True}
        call("finished", {"status": GLib.Variant("s", "ok"), "restored": GLib.Variant("b", True)})
        deadline = time.monotonic() + 3
        while len(events) < 2 and time.monotonic() < deadline:
            GLib.MainContext.default().iteration(False)
        assert [e[1] for e in events] == ["paste-request", "pasted"]
        assert events[0][2]["delay"] == 500 and "kitty" in events[0][2]["terminals"]
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()


def test_history_ignores_the_swap(env, monkeypatch) -> None:
    from saturn.modules.clipboard import backends

    class Quiet(backends.ClipboardBackend):
        name = "quiet"

    monkeypatch.setattr(backends, "make_backend", Quiet)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("clipboard", True)
        call = manager.call_action
        await call("clipboard", "pause", {"seconds": 5})
        await call("clipboard", "push", {"text": "temporaire"})
        await call("clipboard", "pause", {"seconds": 0})
        await call("clipboard", "push", {"text": "vraie copie"})
        await asyncio.sleep(0.05)
        items = (await call("clipboard", "list", {}))["items"]
        assert [i["text"] for i in items] == ["vraie copie"]
        await manager.stop()

    asyncio.run(scenario())


# -- X11 pour de vrai : Xvfb, une appli « riche » qui préfère le HTML, xdotool -----------------

RICH_APP = textwrap.dedent("""
    import sys, gi
    gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    def key(_w, event):
        if event.keyval in (Gdk.KEY_v, Gdk.KEY_V) and event.state & Gdk.ModifierType.CONTROL_MASK:
            names = [a.name() for a in clip.wait_for_targets()[1] or []]
            t = "text/html" if "text/html" in names else "UTF8_STRING"
            data = clip.wait_for_contents(Gdk.Atom.intern(t, False)).get_data()
            print(t, bytes(data).decode(), flush=True)
    w = Gtk.Window(title="riche"); w.connect("key-press-event", key); w.show_all(); w.present()
    GLib.timeout_add(300, lambda: print("pret", flush=True) and False)
    Gtk.main()
""")


@pytest.mark.skipif(
    not all(shutil.which(t) for t in ("Xvfb", "xdotool")), reason="Xvfb ou xdotool absent"
)
def test_x11_paste_is_plain_and_original_comes_back(tmp_path: Path) -> None:
    display = ":%d" % (150 + os.getpid() % 40)
    env = dict(os.environ, DISPLAY=display, GDK_BACKEND="x11", PYTHONPATH=str(ROOT), NO_AT_BRIDGE="1")
    env.pop("WAYLAND_DISPLAY", None)
    xvfb = subprocess.Popen(["Xvfb", display, "-nolisten", "tcp"], stderr=subprocess.DEVNULL)
    running: list[subprocess.Popen] = []

    def helper(*args: str, data: str | None = None) -> str:
        process = subprocess.Popen([sys.executable, "-m", "saturn.modules.paste_plain.x11_helper", *args],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True)
        running.append(process)
        if data is not None:
            process.stdin.write(data)
        process.stdin.close()
        return process.stdout.readline()

    try:
        time.sleep(0.8)
        app = subprocess.Popen([sys.executable, "-c", RICH_APP], env=env, stdout=subprocess.PIPE, text=True)
        running.append(app)
        assert app.stdout.readline().strip() == "pret"
        window = subprocess.run(["xdotool", "search", "--name", "riche"], env=env, capture_output=True, text=True)
        subprocess.run(["xdotool", "windowfocus", window.stdout.split()[-1]], env=env, check=True)
        time.sleep(0.2)
        press = ["xdotool", "key", "ctrl+v"]

        # « <b>gras</b> » copié avec ses deux formats.
        assert '"ok"' in helper("own", data='{"UTF8_STRING": "Z3Jhcw==", "text/html": "PGI+Z3JhczwvYj4="}')
        subprocess.run(press, env=env, check=True)
        assert app.stdout.readline().strip() == "text/html <b>gras</b>"  # collage normal : avec mise en forme

        result = helper("paste", "--delay", "0.6")
        assert '"restored": true' in result and '"ok"' in result
        assert app.stdout.readline().strip() == "UTF8_STRING gras"  # collage Saturn : texte brut

        subprocess.run(press, env=env, check=True)
        assert app.stdout.readline().strip() == "text/html <b>gras</b>"  # l'original est revenu
    finally:
        for process in running:
            process.kill()
        xvfb.terminate()
        xvfb.wait()
