from __future__ import annotations

import asyncio
import os
import stat
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio, GLib

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.quick_actions import disks, trash
from saturn.modules.quick_actions import module as quick
from saturn.modules.quick_actions.toggles import theme_variant
from saturn.registry import Registry
from tests.conftest import call_daemon, needs_dbus, spawn_daemon, stop_process, wait_for_owner

# -- corbeille (toujours dans un dossier temporaire) ------------------------------------------


@pytest.fixture(autouse=True)
def no_real_mounts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trash, "mount_points", list)


def _fill(root: Path, *names: str) -> None:
    (root / "files").mkdir(parents=True)
    (root / "info").mkdir()
    for name in names:
        (root / "files" / name).write_text(name)
        (root / "info" / f"{name}.trashinfo").write_text("[Trash Info]")


def test_trash_never_leaves_its_folder(isolated_xdg: Path) -> None:
    precious = isolated_xdg / "precieux"
    precious.mkdir()
    (precious / "these.txt").write_text("des années de travail")
    home = isolated_xdg / "data" / "Trash"
    _fill(home, "a.txt", "b.txt")
    (home / "files" / "lien").symlink_to(precious)  # un lien vers un vrai dossier
    nested = home / "files" / "dossier"
    nested.mkdir()
    (nested / "lien").symlink_to(precious)
    (nested / "fichier").write_text("x")
    nested.chmod(0o500)  # lecture seule

    dirs = trash.trash_dirs()
    assert dirs == [home] and trash.count(dirs) == 4
    assert trash.empty(dirs) == (4, 0)
    assert trash.count(dirs) == 0 and os.listdir(home / "info") == []
    assert (precious / "these.txt").read_text() == "des années de travail"
    assert stat.S_IMODE(precious.stat().st_mode) & 0o700 == 0o700


def test_trash_rejects_fake_trash_folders(isolated_xdg: Path) -> None:
    precious = isolated_xdg / "precieux"
    _fill(precious, "garde.txt")
    home = isolated_xdg / "data" / "Trash"
    home.parent.mkdir(parents=True, exist_ok=True)
    home.symlink_to(precious)  # corbeille remplacée par un lien
    assert trash.trash_dirs() == []

    volume = isolated_xdg / "usb"
    uid = os.getuid()
    _fill(volume / f".Trash-{uid}", "x")
    (volume / ".Trash").mkdir()  # sans bit collant : ignorée
    _fill(volume / ".Trash" / str(uid), "y")
    assert trash.trash_dirs([volume]) == [volume / f".Trash-{uid}"]
    (volume / ".Trash").chmod(0o1777)
    assert len(trash.trash_dirs([volume])) == 2

    # « files » lui-même remplacé par un lien : rien n'est supprimé.
    evil = isolated_xdg / "usb2" / f".Trash-{uid}"
    evil.mkdir(parents=True)
    (evil / "files").symlink_to(precious / "files")
    assert trash.empty([evil]) == (0, 0)
    assert (precious / "files" / "garde.txt").exists()


# -- disques ----------------------------------------------------------------------------------


def _drive(bus: str = "usb", **extra: Any) -> dict[str, Any]:
    return {disks.DRIVE: {"ConnectionBus": bus, "MediaAvailable": True, "Vendor": "Demo", "Model": "Clé",
                          "Ejectable": True, "CanPowerOff": True} | extra}


def _block(drive: str, label: str = "", mounts: tuple[str, ...] = (), **extra: Any) -> dict[str, Any]:
    block = {"Drive": drive, "IdLabel": label, "CryptoBackingDevice": "/", "HintSystem": False} | extra
    return {disks.BLOCK: block, disks.FILESYSTEM: {"MountPoints": [m.encode() + b"\0" for m in mounts]}}


def test_system_disks_are_never_ejectable() -> None:
    objects = {
        "/d/usb": _drive(),
        "/b/usb1": _block("/d/usb", "PHOTOS", ("/run/media/moi/PHOTOS",)),
        "/d/ssd": _drive("", Removable=False),
        "/b/ssd1": _block("/d/ssd", "racine", ("/",)),
        "/d/live": _drive(),  # système démarré depuis une clé USB
        "/b/live1": _block("/d/live", "KALI", ("/",)),
        "/d/hint": _drive(),
        "/b/hint1": _block("/d/hint", "SYS", HintSystem=True),
        "/d/home": _drive(),  # /home chiffré sur un disque USB
        "/b/home1": _block("/d/home"),
        "/b/home1c": _block("/", "HOME", ("/home",), CryptoBackingDevice="/b/home1"),
        "/d/luks": _drive(),
        "/b/luks1": _block("/d/luks"),
        "/b/luks1c": _block("/", "COFFRE", ("/run/media/moi/COFFRE",), CryptoBackingDevice="/b/luks1"),
        "/d/vide": _drive(MediaAvailable=False),
    }
    found = {d.path: d for d in disks.find_disks(objects)}
    assert set(found) == {"/d/usb", "/d/luks"}
    assert found["/d/usb"].label == "PHOTOS" and found["/d/usb"].mounted == ["/b/usb1"]
    assert found["/d/luks"].mounted == ["/b/luks1c"] and found["/d/luks"].unlocked == ["/b/luks1"]


def test_a_busy_volume_is_not_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str]] = []

    async def bus(_type):
        return None

    async def call(_bus, _name, path, _iface, method, *_args, **_kw):
        calls.append((path, method))
        if path == "/b/occupe":
            raise GLib.Error("périphérique occupé")

    monkeypatch.setattr(disks.dbus_async, "get_bus", bus)
    monkeypatch.setattr(disks.dbus_async, "call", call)
    with pytest.raises(GLib.Error):
        asyncio.run(disks.eject(disks.Disk("/d/1", "A", True, True, ["/b/occupe"])))
    assert calls == [("/b/occupe", "Unmount")]  # ni éjection, ni coupure
    calls.clear()
    asyncio.run(disks.eject(disks.Disk("/d/2", "B", True, True, ["/b/c"], ["/b/luks"])))
    assert calls == [("/b/c", "Unmount"), ("/b/luks", "Lock"), ("/d/2", "PowerOff")]


# -- thèmes --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "dark", "installed", "expected"),
    [
        ("adw-gtk3-dark", False, {"adw-gtk3"}, "adw-gtk3"),
        ("adw-gtk3", True, {"adw-gtk3-dark"}, "adw-gtk3-dark"),
        ("Kali-Dark", False, {"Kali-Light"}, "Kali-Light"),
        ("Kali-Light", True, {"Kali-Dark"}, "Kali-Dark"),
        ("adw-gtk3-dark", True, {"adw-gtk3-dark-dark"}, "adw-gtk3-dark"),
        ("Autre", True, set(), "Autre"),
    ],
)
def test_gtk3_theme_variants(name, dark, installed, expected) -> None:
    assert theme_variant(name, dark, installed.__contains__) == expected


# -- module : outils simulés ------------------------------------------------------------------


def _bin(directory: Path, name: str, script: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(0o755)


@pytest.mark.parametrize("desktop", ["sway", "kde", "xfce"])
def test_tools_outside_gnome(desktop: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    d = tmp_path / "bin"
    d.mkdir()
    for name in ("wpctl", "makoctl", "plasma-apply-colorscheme", "xfconf-query"):
        _bin(d, name, f'echo "{name} $*" >> {d}/log\n')
    monkeypatch.setenv("PATH", str(d))
    env = {
        "sway": Environment(Desktop.SWAY, Family.WLROOTS, SessionType.WAYLAND),
        "kde": Environment(Desktop.KDE, Family.KDE, SessionType.WAYLAND),
        "xfce": Environment(Desktop.XFCE, Family.OTHER, SessionType.X11),
    }[desktop]

    async def no_bus(_type):
        raise GLib.Error("pas de bus ici")

    monkeypatch.setattr(quick.disks.dbus_async, "get_bus", no_bus)

    async def scenario() -> list[dict]:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("quick_actions", True)
        call = manager.call_action
        items = (await call("quick_actions", "list", {}))["actions"]
        await call("quick_actions", "run", {"id": "mic_mute", "value": True})
        if desktop != "kde":
            await call("quick_actions", "run", {"id": "dnd", "value": True})
        await call("quick_actions", "run", {"id": "dark_theme", "value": True})
        with pytest.raises(ActionError):
            await call("quick_actions", "run", {"id": "night_light"})  # GNOME seulement
        with pytest.raises(ActionError, match="confirmation"):
            await call("quick_actions", "run", {"id": "trash"})
        with pytest.raises(ActionError):
            await call("quick_actions", "run", {"id": "inconnu"})
        await manager.stop()
        return items

    items = asyncio.run(scenario())
    assert "night_light" not in [i["id"] for i in items]
    log = (d / "log").read_text()
    assert "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 1" in log
    expected = {"sway": "makoctl mode -a do-not-disturb", "kde": "plasma-apply-colorscheme BreezeDark",
                "xfce": "xfconf-query -c xfce4-notifyd -p /do-not-disturb -n -t bool -s true"}
    assert expected[desktop] in log


def test_trash_needs_confirmation_and_reports(env, isolated_xdg: Path) -> None:
    home = isolated_xdg / "data" / "Trash"
    _fill(home, "a", "b")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("quick_actions", True)
        call = manager.call_action
        for refused in ({}, {"confirm": False}, {"confirm": "oui"}, {"confirm": 1}):
            with pytest.raises(ActionError):
                await call("quick_actions", "run", {"id": "trash", **refused})
        assert trash.count([home]) == 2
        result = await call("quick_actions", "run", {"id": "trash", "confirm": True})
        assert result["removed"] == 2 and trash.count([home]) == 0
        await manager.stop()

    asyncio.run(scenario())


# -- bout en bout sous GNOME : vrai démon, réglages en mémoire, faux écran de veille ------------


@needs_dbus
def test_gnome_toggles_and_lock(bus) -> None:
    address, connection = bus
    locked: list[str] = []
    node = Gio.DBusNodeInfo.new_for_xml(
        "<node><interface name='org.gnome.ScreenSaver'><method name='Lock'/></interface></node>")

    def on_lock(_c, _s, _p, _i, method, _params, invocation) -> None:
        locked.append(method)
        invocation.return_value(None)

    connection.register_object("/org/gnome/ScreenSaver", node.interfaces[0], on_lock, None, None)
    connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                         GLib.Variant("(su)", ("org.gnome.ScreenSaver", 4)), None, 0, -1, None)

    def run(action_id: str, **params: GLib.Variant) -> dict[str, Any]:
        result: list[Any] = []
        connection.call("org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
                        GLib.Variant("(ssa{sv})", ("quick_actions", "run", {"id": GLib.Variant("s", action_id), **params})),
                        None, 0, 5000, None, lambda c, r: result.append(c.call_finish(r).unpack()[0]))
        while not result:
            GLib.MainContext.default().iteration(True)
        return result[0]

    def states() -> dict[str, bool]:
        (reply,) = call_daemon(connection, "CallAction", ("quick_actions", "list", {}), "(ssa{sv})")
        return {item["id"]: item["active"] for item in reply["actions"]}

    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        before = states()
        assert {"dark_theme", "dnd", "night_light", "lock", "trash"} <= set(before)
        assert "eject" not in before  # pas d'UDisks2 sur ce bus
        for action_id in ("dark_theme", "dnd", "night_light"):
            assert run(action_id)["active"] is not before[action_id]
            assert states()[action_id] is not before[action_id]
            run(action_id, value=GLib.Variant("b", before[action_id]))
        assert states() == before
        run("lock")
        assert locked == ["Lock"]
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()
