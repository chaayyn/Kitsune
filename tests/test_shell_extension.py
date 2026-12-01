from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest
from gi.repository import Gio, GLib

from saturn import shell_extension
from tests.conftest import needs_dbus

SOURCE = Path(__file__).resolve().parents[1] / "gnome-extension/saturn@chaayyn.github.com"
XML = """<node><interface name="org.saturn.Shell1">
<property name="BuildId" type="s" access="read"/><property name="Folder" type="s" access="read"/>
</interface></node>"""


def _copy(tmp_path: Path) -> Path:
    folder = tmp_path / "ext"
    shutil.copytree(SOURCE, folder, ignore=shutil.ignore_patterns("icons", "gschemas.compiled"))
    return folder


def test_build_id_follows_the_code(tmp_path: Path) -> None:
    folder = _copy(tmp_path)
    first = shell_extension.build_id(folder)
    assert not shell_extension.is_outdated(first, str(folder))
    (folder / "schemas/gschemas.compiled").write_bytes(b"x")  # produit localement : ne compte pas
    assert shell_extension.build_id(folder) == first
    (folder / "core.js").write_text("// autre")
    assert shell_extension.is_outdated(first, str(folder))
    assert not shell_extension.is_outdated(first, str(tmp_path / "absente"))


@pytest.mark.skipif(shutil.which("gjs") is None, reason="gjs absent")
def test_javascript_and_python_agree(tmp_path: Path) -> None:
    folder = _copy(tmp_path)
    script = tmp_path / "run.js"
    script.write_text(f"globalThis.logError = e => printerr(e);\n"
                      f"const m = await import('file://{folder}/build.js');\nprint(m.LOADED_BUILD, m.EXTENSION_FOLDER);\n")
    done = subprocess.run(["gjs", "-m", str(script)], capture_output=True, text=True, timeout=30)
    assert done.stdout.split() == [shell_extension.build_id(folder), str(folder)], done.stderr


@needs_dbus
def test_watch_reports_old_and_current_extensions(bus, tmp_path: Path) -> None:
    address, connection = bus
    folder = _copy(tmp_path)
    seen: list[tuple[bool, bool]] = []

    def link():
        return Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def own(conn):
        conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                       GLib.Variant("(su)", (shell_extension.BUS_NAME, 4)), None, 0, -1, None)

    def wait(expected) -> None:
        end = time.monotonic() + 5
        while not seen or seen[-1] != expected:
            assert time.monotonic() < end, seen
            GLib.MainContext.default().iteration(False)
            time.sleep(0.01)

    watch = shell_extension.ShellWatch(connection, lambda *state: seen.append(state))
    try:
        wait((False, False))
        old = link()  # aucune interface : extension d'avant
        own(old)
        wait((True, True))
        old.close_sync(None)
        wait((False, False))
        new = link()
        values = {"BuildId": shell_extension.build_id(folder), "Folder": str(folder)}
        new.register_object(shell_extension.OBJECT_PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                            lambda *a: None, lambda _c, _s, _p, _i, name: GLib.Variant("s", values[name]), None)
        own(new)
        wait((True, False))
        (folder / "core.js").write_text("// mise à jour")
        watch.check()
        wait((True, True))
        new.close_sync(None)
    finally:
        watch.close()
