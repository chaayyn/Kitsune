"""Paquets Debian (scripts/build-deb.sh) : contenu, construction reproductible, activation
pour les nouveaux comptes et coexistence avec scripts/install.sh. Rien n'est installé."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UUID = "saturn@chaayyn.github.com"
needs_tools = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("dpkg-deb", "glib-compile-schemas", "git")),
    reason="dpkg-deb, glib-compile-schemas et git sont nécessaires")


def build(out: Path) -> dict[str, Path]:
    done = subprocess.run(["bash", str(ROOT / "scripts/build-deb.sh"), str(out)], capture_output=True, text=True,
                          timeout=180, check=True)
    debs = [Path(line) for line in done.stdout.split()]
    return {path.name.split("_")[0]: path for path in debs}


@pytest.fixture(scope="module")
def packages(tmp_path_factory) -> dict[str, Path]:
    if not all(shutil.which(tool) for tool in ("dpkg-deb", "glib-compile-schemas", "git")):
        pytest.skip("dpkg-deb, glib-compile-schemas et git sont nécessaires")
    return build(tmp_path_factory.mktemp("deb"))


@pytest.fixture(scope="module")
def unpacked(packages, tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("root")
    subprocess.run(["dpkg-deb", "-x", str(packages["saturn"]), str(folder)], check=True)
    return folder


def control(deb: Path) -> dict[str, str]:
    text = subprocess.run(["dpkg-deb", "-f", str(deb)], capture_output=True, text=True, check=True).stdout
    fields, key = {}, ""
    for line in text.splitlines():
        if line[:1].isspace():
            fields[key] += "\n" + line
        else:
            key, _, value = line.partition(": ")
            fields[key] = value
    return fields


@needs_tools
def test_two_packages_built_the_same_way_twice(packages, tmp_path: Path) -> None:
    assert set(packages) == {"saturn", "saturn-default-on"}
    again = build(tmp_path)
    for name, path in packages.items():
        assert again[name].name == path.name
        assert again[name].read_bytes() == path.read_bytes(), f"{name} n'est pas reproductible"


@needs_tools
def test_control_fields(packages) -> None:
    main, default_on = control(packages["saturn"]), control(packages["saturn-default-on"])
    assert main["Architecture"] == "all" and main["Version"] == default_on["Version"]
    depends = main["Depends"]
    for package in ("python3-gi", "python3-pyside6.qtquick", "qml6-module-qtquick-controls", "fonts-jetbrains-mono"):
        assert package in depends
    assert "tesseract-ocr" in main["Suggests"] and "gnome-shell" in main["Enhances"]
    assert default_on["Depends"] == f"saturn (= {main['Version']})"


@needs_tools
def test_system_layout(unpacked: Path) -> None:
    root = unpacked
    for path in ("usr/bin/saturn", "usr/bin/saturnd", "usr/share/applications/saturn.desktop",
                 "usr/share/dbus-1/services/org.saturn.Daemon.service", "usr/share/dbus-1/services/org.saturn.Ui.service",
                 "usr/share/icons/hicolor/512x512/apps/saturn.png", "usr/share/fonts/truetype/saturn/SpaceGrotesk[wght].ttf",
                 f"usr/share/gnome-shell/extensions/{UUID}/metadata.json",
                 f"usr/share/gnome-shell/extensions/{UUID}/schemas/gschemas.compiled",
                 f"usr/share/gnome-shell/extensions/{UUID}/icons/ui/clipboard.svg",
                 "usr/share/saturn/saturn/ui/qml/Main.qml", "usr/share/saturn/assets/icons/ui/LICENSE",
                 "usr/share/doc/saturn/copyright", "etc/xdg/autostart/saturn.desktop"):
        assert (root / path).exists(), path
    # Le code installé est celui du dépôt, sans les tests ni les fichiers compilés.
    tracked = subprocess.run(["git", "ls-files", "saturn"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert all((root / "usr/share/saturn" / name).is_file() for name in tracked if (ROOT / name).exists())
    assert not list(root.rglob("__pycache__")) and not (root / "usr/share/saturn/tests").exists()
    # La police est installée une fois ; l'interface Qt la trouve par un lien.
    link = root / "usr/share/saturn/assets/fonts/SpaceGrotesk[wght].ttf"
    assert link.is_symlink() and link.resolve() == (root / "usr/share/fonts/truetype/saturn/SpaceGrotesk[wght].ttf")
    assert "OFL-1.1" in (root / "usr/share/doc/saturn/copyright").read_text()


@needs_tools
def test_nothing_points_to_the_checkout(unpacked: Path) -> None:
    for path in unpacked.rglob("*"):
        if path.is_file() and not path.is_symlink():
            assert str(ROOT).encode() not in path.read_bytes(), path
    launcher = (unpacked / "usr/bin/saturnd").read_text()
    assert 'PYTHONPATH="/usr/share/saturn' in launcher and "exec /usr/bin/python3 -m saturn " in launcher
    assert "Exec=/usr/bin/saturnd" in (unpacked / "usr/share/dbus-1/services/org.saturn.Daemon.service").read_text()
    entry = unpacked / "usr/share/applications/saturn.desktop"
    assert "Exec=/usr/bin/saturn --settings" in entry.read_text() and "@BIN@" not in entry.read_text()
    autostart = (unpacked / "etc/xdg/autostart/saturn.desktop").read_text()
    assert "Exec=/usr/bin/saturn --background" in autostart and "NotShowIn=GNOME;" in autostart
    if shutil.which("desktop-file-validate"):
        for desktop in (entry, unpacked / "etc/xdg/autostart/saturn.desktop"):
            done = subprocess.run(["desktop-file-validate", str(desktop)], capture_output=True, text=True)
            assert done.returncode == 0, done.stdout


@needs_tools
def test_default_on_only_ships_skel_and_one_shot(packages, tmp_path: Path) -> None:
    files = subprocess.run(["dpkg-deb", "-c", str(packages["saturn-default-on"])], capture_output=True, text=True,
                           check=True).stdout
    shipped = sorted(line.split()[-1] for line in files.splitlines() if not line.startswith("d"))
    assert shipped == ["./etc/skel/.config/saturn/enable-on-first-login", "./etc/xdg/autostart/saturn-first-login.desktop",
                       "./usr/libexec/saturn/first-login", "./usr/share/doc/saturn-default-on/changelog.Debian.gz",
                       "./usr/share/doc/saturn-default-on/copyright"]


def _gsettings(env: dict[str, str], *args: str) -> str:
    return subprocess.run(["gsettings", *args], env=env, capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.skipif(not shutil.which("gsettings"), reason="gsettings absent")
def test_first_login_turns_the_extension_on_once(tmp_path: Path) -> None:
    script = ROOT / "packaging/deb/first-login"
    env = {key: value for key, value in os.environ.items() if not key.startswith(("XDG_", "DBUS_"))}
    env |= {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "config"), "GSETTINGS_BACKEND": "keyfile"}
    if subprocess.run(["gsettings", "writable", "org.gnome.shell", "enabled-extensions"], env=env,
                      capture_output=True).returncode != 0:
        pytest.skip("schéma org.gnome.shell absent")
    marker = tmp_path / "config/saturn/enable-on-first-login"

    # Compte existant (pas de marque, copiée depuis /etc/skel à la création seulement) : rien ne change.
    _gsettings(env, "set", "org.gnome.shell", "enabled-extensions", "['dock@example.org']")
    subprocess.run([str(script)], env=env, check=True)
    assert _gsettings(env, "get", "org.gnome.shell", "enabled-extensions") == "['dock@example.org']"

    # Nouveau compte : l'extension s'ajoute à la liste, une seule fois, et la marque disparaît.
    marker.parent.mkdir(parents=True)
    shutil.copy(ROOT / "packaging/deb/enable-on-first-login", marker)
    for _ in range(2):
        subprocess.run([str(script)], env=env, check=True)
    assert _gsettings(env, "get", "org.gnome.shell", "enabled-extensions") == f"['dock@example.org', '{UUID}']"
    assert not marker.exists()


@pytest.fixture
def home(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    calls = tmp_path / "calls"
    for name in ("gnome-extensions", "gsettings", "fc-cache"):
        (stubs / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{calls}"\nexit 0\n')
        (stubs / name).chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    system = tmp_path / "usr-share"
    (system / "saturn").mkdir(parents=True)
    (system / f"gnome-shell/extensions/{UUID}").mkdir(parents=True)
    env = {key: value for key, value in os.environ.items() if not key.startswith("XDG_")}
    env |= {"HOME": str(home), "PATH": f"{stubs}:{home}/.local/bin:/usr/bin:/bin", "SATURN_SYSTEM_SHARE": str(system),
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nulle/part"}
    return home, env, calls


def test_install_script_reports_the_system_package(home) -> None:
    folder, env, calls = home
    done = subprocess.run(["bash", str(ROOT / "scripts/install.sh"), "--no-autostart"], env=env, check=True,
                          capture_output=True, text=True, timeout=60)
    assert "paquet système saturn est aussi installé" in done.stdout and "Attention" not in done.stdout
    env["PATH"] = env["PATH"].replace(f"{folder}/.local/bin:/usr/bin", f"/usr/bin:{folder}/.local/bin")
    done = subprocess.run(["bash", str(ROOT / "scripts/install.sh"), "--no-autostart"], env=env, check=True,
                          capture_output=True, text=True, timeout=60)
    assert "ne vient pas avant /usr/bin" in done.stdout

    calls.write_text("")
    done = subprocess.run(["bash", str(ROOT / "scripts/uninstall.sh")], env=env, check=True, capture_output=True,
                          text=True, timeout=60)
    # Même identifiant d'extension : la désactiver couperait aussi celle du paquet.
    assert "disable" not in calls.read_text() and "prend le relais" in done.stdout
    assert not (folder / ".local/share/gnome-shell/extensions" / UUID).exists()
