"""Applications, nettoyeur et ports. Aucune commande qui change le système n'est lancée."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio

from saturn import terminal
from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.apps import sources
from saturn.modules.cleaner import module as cleaner
from saturn.modules.ports import module as ports
from saturn.registry import Registry


@pytest.fixture
def launched(monkeypatch) -> list[list[str]]:
    """Commandes qui auraient été ouvertes dans un terminal."""
    found: list[list[str]] = []
    monkeypatch.setattr(terminal, "run", lambda command: found.append(command) or True)
    return found


def run(env, module: str, body) -> None:
    async def main() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled(module, True)

        async def call(action: str, **params: Any):
            return await manager.call_action(module, action, params)

        await body(manager, call)
        await manager.stop()

    asyncio.run(main())


def test_parsing() -> None:
    text = "Listing...\nvlc/kali-rolling,now 3.0-1 amd64 [upgradable from: 2.9-1]\nN: il y a\nlibc6/stable 2 amd64 [upgradable from: 1]\n"
    assert [(u["name"], u["current"], u["version"]) for u in sources.parse_apt(text)] == [("vlc", "2.9-1", "3.0-1"), ("libc6", "1", "2")]
    assert sources.parse_columns("org.gnome.Maps\tCartes\t45\nAppli\n-x\ty\tz\n", "id", "name", "version") == [
        {"id": "org.gnome.Maps", "name": "Cartes", "version": "45"}]
    owners = sources.parse_dpkg_owners("vlc: /usr/a.desktop\nfoo, bar: /usr/b.desktop\nlib:amd64: /usr/c\ndiversion by x from: /y\n")
    assert owners == {"/usr/a.desktop": "vlc", "/usr/c": "lib"}
    assert sources.kind_of("/var/lib/flatpak/exports/share/applications/org.x.Y.desktop") == ("flatpak", "org.x.Y")
    assert sources.kind_of("/var/lib/snapd/desktop/applications/spotify_spotify.desktop") == ("snap", "spotify")
    assert sources.kind_of("/usr/share/applications/vlc.desktop") == ("apt", "")
    assert sources.kind_of("/home/x/.local/share/applications/a.desktop")[0] == "user"


def test_terminal_never_interprets_arguments(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "xterm"
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}")
    line = terminal.command_line(["echo", "$(touch pirate)", "; rm x"])
    assert line[:4] == [str(fake), "-e", "/bin/sh", "-c"]
    done = subprocess.run(line[2:], input="\n", capture_output=True, text=True, cwd=tmp_path, env={"PATH": "/usr/bin:/bin"})
    assert "$(touch pirate) ; rm x" in done.stdout and not (tmp_path / "pirate").exists()
    monkeypatch.setenv("PATH", "/nulle/part")
    assert terminal.command_line(["x"]) is None and terminal.run(["x"]) is False


class App:
    def __init__(self, id_: str, name: str, path: str) -> None:
        self.id, self.name, self.path = id_, name, path

    def get_id(self):
        return self.id

    def get_filename(self):
        return self.path

    def should_show(self):
        return True

    def get_display_name(self):
        return self.name

    def get_icon(self):
        return None


def test_apps_module(env, isolated_xdg: Path, launched, monkeypatch) -> None:
    monkeypatch.setattr(Gio.AppInfo, "get_all", lambda: [
        App("vlc.desktop", "VLC", "/usr/share/applications/vlc.desktop"),
        App("shell.desktop", "Bureau", "/usr/share/applications/shell.desktop"),
        App("org.x.Y.desktop", "Y", "/var/lib/flatpak/exports/share/applications/org.x.Y.desktop"),
        App("mien.desktop", "Le mien", "/home/x/.local/share/applications/mien.desktop"),
    ])
    asked: list[tuple[str, ...]] = []

    async def output(*args: str) -> str:
        asked.append(args)
        match args[:2]:
            case ("dpkg", "-S"):
                return "vlc: /usr/share/applications/vlc.desktop\ngnome-shell: /usr/share/applications/shell.desktop\n"
            case ("dpkg-query", "-W"):
                return "vlc\t3.0\t2048\toptional\tno\ngnome-shell\t50\t9000\toptional\tno\nbase\t1\t1\trequired\tyes\n"
            case ("apt-get", "-s"):
                if args[2] == "upgrade":
                    return "0 upgraded\n"
                return "Remv vlc [3.0]\n" if args[-1] == "vlc" else "Remv gnome-shell [50]\nRemv base [1]\n"
            case ("apt", "list"):
                return "vlc/x 3.1 amd64 [upgradable from: 3.0]\n"
        return ""

    monkeypatch.setattr(sources, "output", output)
    monkeypatch.setattr(sources.shutil, "which", lambda name: f"/usr/bin/{name}")

    async def body(_manager, call):
        apps = {app["name"]: app for app in (await call("list"))["apps"]}
        assert apps["VLC"]["package"] == "vlc" and apps["VLC"]["size"] == 2048 * 1024
        assert [apps[n]["removable"] for n in ("VLC", "Y", "Le mien")] == [True, True, False]
        plan = await call("preview", id="vlc.desktop")
        assert plan["removed"] == ["vlc"] and plan["command"] == "sudo apt remove -- vlc"
        for bad in ({}, {"confirm": False}, {"confirm": 1}, {"confirm": "oui"}):  # rien sans confirmation explicite
            with pytest.raises(ActionError, match="Confirmation"):
                await call("uninstall", id="vlc.desktop", **bad)
        with pytest.raises(ActionError, match="nécessaire au système"):
            await call("uninstall", id="shell.desktop", confirm=True)
        for other in ("mien.desktop", "absente.desktop"):
            with pytest.raises(ActionError):
                await call("uninstall", id=other, confirm=True)
        with pytest.raises(ActionError):
            await call("update", source="apt")
        with pytest.raises(ActionError):
            await call("update", source="rm", confirm=True)
        with pytest.raises(ActionError):
            await call("refresh")
        assert launched == []
        await call("uninstall", id="vlc.desktop", confirm=True)
        await call("uninstall", id="org.x.Y.desktop", confirm=True)
        await call("update", source="apt", confirm=True)
        assert launched == [["sudo", "apt", "remove", "--", "vlc"], ["flatpak", "uninstall", "--", "org.x.Y"],
                            ["sudo", "apt", "full-upgrade"]]  # « upgrade » n'aurait rien fait
        updates = await call("updates")
        assert updates["total"] == 1 and updates["groups"][0]["command"] == "sudo apt full-upgrade"
        # Uniquement des lectures ou des simulations.
        assert all(args[:2] in {("dpkg", "-S"), ("dpkg-query", "-W"), ("apt-get", "-s"), ("apt", "list"), ("flatpak", "remote-ls")} for args in asked)

    run(env, "apps", body)


def test_cleaner_only_touches_known_caches(env, isolated_xdg: Path, tmp_path: Path, launched, monkeypatch) -> None:
    root = tmp_path / "cache"
    monkeypatch.setenv("XDG_CACHE_HOME", str(root))
    precious = tmp_path / "documents"
    precious.mkdir()
    (precious / "these.odt").write_text("précieux")
    big = b"x" * 2_000_000
    for folder in ("thumbnails/large", "mozilla/firefox/p", "inconnu"):
        (root / folder).mkdir(parents=True)
        (root / folder / "f").write_bytes(big)
    (root / "thumbnails/lien").symlink_to(precious)  # un lien dans un cache ne mène pas dehors
    (root / "pip").symlink_to(precious)  # un cache qui est un lien n'est pas un cache
    proc = tmp_path / "proc"
    (proc / "12").mkdir(parents=True)
    (proc / "12/comm").write_text("firefox-esr\n")
    monkeypatch.setattr(cleaner.CleanerModule, "proc", proc)

    async def nothing(*_args: str) -> str:
        return "Archived and active journals take up 2.5G in the file system.\n" if _args[0] == "journalctl" else ""

    monkeypatch.setattr(cleaner, "output", nothing)

    async def body(_manager, call):
        state = await call("scan")
        assert sorted(c["id"] for c in state["caches"]) == ["firefox", "thumbnails"]
        assert next(c for c in state["caches"] if c["id"] == "firefox")["open"] == ["firefox-esr"]
        with pytest.raises(ActionError, match="Confirmation"):
            await call("clean", id="thumbnails")
        with pytest.raises(ActionError, match="Fermez"):
            await call("clean", id="firefox", confirm=True)
        for bad in ("pip", "inconnu", "../documents", ""):
            with pytest.raises(ActionError):
                await call("clean", id=bad, confirm=True)
        assert (root / "thumbnails/large/f").exists()
        done = await call("clean", id="thumbnails", confirm=True)
        assert done["freed"] >= 1_900_000 and (root / "thumbnails").is_dir() and not any((root / "thumbnails").iterdir())
        assert (precious / "these.odt").read_text() == "précieux" and (root / "inconnu/f").exists() and (root / "mozilla/firefox/p/f").exists()
        with pytest.raises(ActionError):
            await call("system", id="apt")
        with pytest.raises(ActionError):
            await call("system", id="rm", confirm=True)
        await call("system", id="apt", confirm=True)
        assert launched == [["sudo", "apt", "clean"]]
        journal = [e for e in state["system"] if e["id"] == "journal"]
        assert not journal or journal[0]["size"] == 2.5 * 1024**3

    run(env, "cleaner", body)


SS = (
    'tcp LISTEN 0 4096 0.0.0.0:8000 0.0.0.0:* users:(("python3",pid=42,fd=3))\n'
    'tcp LISTEN 0 4096 [::]:8000 [::]:* users:(("python3",pid=42,fd=4))\n'
    'tcp LISTEN 0 128 127.0.0.1:5432 0.0.0.0:*\n'
    'udp UNCONN 0 0 192.168.1.2%wlan0:68 0.0.0.0:* users:(("NetworkManager",pid=9,fd=1))\n'
    'tcp LISTEN 0 128 [::1]:631 [::]:*\nn\'importe quoi\n')


def test_ports_parsing() -> None:
    found = ports.parse_ss(SS)
    assert [(p["port"], p["protocol"], p["process"], p["exposed"], p["service"]) for p in found] == [
        (68, "udp", "NetworkManager", True, ""), (8000, "tcp", "python3", True, "Serveur de développement"),
        (631, "tcp", "", False, "Impression"), (5432, "tcp", "", False, "PostgreSQL")]
    assert found[1]["addresses"] == ["0.0.0.0", "::"]


def test_ports_module_stops_only_the_right_program(env, isolated_xdg: Path, monkeypatch) -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    text = [f'LISTEN 0 5 127.0.0.1:8123 0.0.0.0:* users:(("python3",pid={child.pid},fd=3))\n'
            'LISTEN 0 5 127.0.0.1:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))\n']

    async def output(*args: str) -> str:
        assert args == ("ss", "-Htlnp")
        return text[0]

    monkeypatch.setattr(ports, "output", output)

    async def body(_manager, call):
        state = await call("status")
        assert [(p["port"], p["mine"]) for p in state["ports"]] == [(22, False), (8123, True)] and state["exposed"] == 0
        with pytest.raises(ActionError, match="Confirmation"):
            await call("stop_process", pid=child.pid, port=8123)
        for bad in ({"pid": child.pid, "port": 9}, {"pid": 1, "port": 22}, {"pid": os.getpid(), "port": 8123}, {"pid": "x", "port": 1}, {"pid": True, "port": 8123}):
            with pytest.raises(ActionError):
                await call("stop_process", confirm=True, **bad)
        assert child.poll() is None
        await call("stop_process", pid=float(child.pid), port=8123, confirm=True)
        child.wait(5)
        text[0] = ""
        with pytest.raises(ActionError, match="n'écoute plus"):
            await call("stop_process", pid=child.pid, port=8123, confirm=True)

    try:
        run(env, "ports", body)
    finally:
        child.kill()
