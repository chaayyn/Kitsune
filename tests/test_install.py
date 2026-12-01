"""Scripts d'installation, dans un dossier personnel factice (jamais le vrai)."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from gi.repository import GLib

from tests.conftest import needs_dbus, wait_for_owner

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    # Rien ne doit toucher la session : ni extensions, ni GSettings.
    for name in ("gnome-extensions", "gsettings", "fc-cache"):
        (stubs / name).write_text("#!/bin/sh\nexit 0\n")
        (stubs / name).chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {key: value for key, value in os.environ.items() if not key.startswith("XDG_")}
    env |= {"HOME": str(home), "PATH": f"{stubs}:{os.environ['PATH']}", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nulle/part"}
    return home, env


def test_application_entry(home) -> None:
    folder, env = home
    script = ROOT / "scripts/install.sh"
    for _ in range(2):  # relancer est sans danger
        subprocess.run(["bash", str(script)], env=env, check=True, capture_output=True, timeout=60)
    entry = folder / ".local/share/applications/saturn.desktop"
    text = entry.read_text()
    assert f"Exec={folder}/.local/bin/saturn --settings" in text and "@BIN@" not in text
    if shutil.which("desktop-file-validate"):
        done = subprocess.run(["desktop-file-validate", str(entry)], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout
    icon = folder / ".local/share/icons/hicolor/128x128/apps/saturn.png"
    assert icon.resolve() == ROOT / "assets/icons/saturn-128.png"

    subprocess.run(["bash", str(ROOT / "scripts/uninstall.sh")], env=env, check=True, capture_output=True, timeout=60)
    assert not entry.exists() and not icon.exists() and not icon.is_symlink()
    assert not (folder / ".local/bin/saturn").exists()


def test_autostart_is_for_other_desktops(home) -> None:
    folder, env = home
    script = str(ROOT / "scripts/install.sh")
    entry = folder / ".config/autostart/saturn.desktop"

    def install(*args: str) -> None:
        subprocess.run(["bash", script, *args], env=env, check=True, capture_output=True, timeout=60)

    install()
    text = entry.read_text()
    assert "NotShowIn=GNOME;" in text and f"Exec={folder}/.local/bin/saturn --background" in text
    if shutil.which("desktop-file-validate"):
        assert subprocess.run(["desktop-file-validate", str(entry)]).returncode == 0
    info = GLib.KeyFile()
    info.load_from_file(str(entry), GLib.KeyFileFlags.NONE)
    assert info.get_string_list("Desktop Entry", "NotShowIn") == ["GNOME"]
    entry.write_text(text + "Hidden=true\n")  # désactivé par l'utilisateur : on n'y revient pas
    install()
    assert "Hidden=true" in entry.read_text()
    install("--no-autostart")
    assert not entry.exists()
    install()
    subprocess.run(["bash", str(ROOT / "scripts/uninstall.sh")], env=env, check=True, capture_output=True, timeout=60)
    assert not entry.exists()


@needs_dbus
def test_background_starts_the_daemon_without_windows(bus, tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    address, connection = bus
    env = os.environ | {"DBUS_SESSION_BUS_ADDRESS": address, "DBUS_SYSTEM_BUS_ADDRESS": address, "QT_QPA_PLATFORM": "offscreen",
                        "QT_QPA_PLATFORMTHEME": "", "GSETTINGS_BACKEND": "memory", "PYTHONPATH": str(ROOT),
                        "PATH": str(tmp_path) + ":/usr/bin:/bin", "XDG_CURRENT_DESKTOP": "KDE"}
    process = subprocess.Popen([sys.executable, "-m", "saturn.ui", "--background"], env=env, stderr=subprocess.PIPE, text=True)
    try:
        wait_for_owner(connection)  # le démon est là
        second = subprocess.run([sys.executable, "-m", "saturn.ui", "--background"], env=env, timeout=20, capture_output=True)
        assert second.returncode == 0 and process.poll() is None
    finally:
        with contextlib.suppress(GLib.Error):
            connection.call_sync("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "Quit", None, None, 0, 3000, None)
        process.terminate()
        process.wait(10)
