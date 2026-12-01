"""Scripts d'installation, dans un dossier personnel factice (jamais le vrai)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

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
