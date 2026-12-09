from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.managed import ManagedSettings


class FakeBackend:
    def __init__(self, values: dict[str, Any]) -> None:
        self.values = dict(values)
        self.writes: list[tuple[str, Any]] = []

    def names(self) -> set[str]:
        return set(self.values)

    async def read(self, name: str) -> Any:
        return self.values[name]

    async def write(self, name: str, value: Any) -> None:
        self.values[name] = value
        self.writes.append((name, value))


def test_managed_settings_restore_and_respect_outside_changes(tmp_path: Path) -> None:
    saved = tmp_path / "state.json"
    backend = FakeBackend({"a": False, "b": 0.0, "c": "x"})

    async def scenario() -> None:
        managed = ManagedSettings(saved, backend)
        assert await managed.apply({"a": True, "b": 0.5, "zzz": 1}) == ["zzz"]
        assert backend.values == {"a": True, "b": 0.5, "c": "x"}
        assert json.loads(saved.read_text())["originals"] == {"a": False, "b": 0.0}
        # Retour à « Système » pour a : la valeur d'origine revient, b reste tenu.
        await managed.apply({"a": None, "b": 0.5})
        assert backend.values["a"] is False and managed.changed() == {"b": 0.5}
        # Changé ailleurs entre-temps : le choix de l'utilisateur est gardé.
        backend.values["b"] = -0.2
        await managed.restore()
        assert backend.values["b"] == -0.2 and not saved.exists()
        # Arrêt brutal : une nouvelle instance retrouve et rend la valeur d'origine.
        await ManagedSettings(saved, backend).apply({"c": "y"})
        await ManagedSettings(saved, backend).restore()
        assert backend.values["c"] == "x" and not saved.exists()
        # Une valeur déjà en place n'est pas réécrite.
        backend.writes.clear()
        await managed.apply({"c": "x"})
        assert backend.writes == []
        await managed.restore()

    asyncio.run(scenario())


def _manager(env: Environment):
    from saturn.config import Config
    from saturn.manager import ModuleManager
    from saturn.registry import Registry

    manager = ModuleManager(Registry(), Config.load(), env)
    manager.discover()
    return manager


def test_mouse_module_on_gnome(env, isolated_xdg: Path) -> None:
    from gi.repository import Gio

    source = Gio.SettingsSchemaSource.get_default()
    if not (source and source.lookup("org.gnome.desktop.peripherals.mouse", True)):
        pytest.skip("schémas GNOME absents")
    mouse = Gio.Settings.new("org.gnome.desktop.peripherals.mouse")
    interface = Gio.Settings.new("org.gnome.desktop.interface")
    mouse.set_boolean("natural-scroll", False)
    mouse.set_string("accel-profile", "default")
    mouse.set_double("speed", 0.25)
    mouse.set_boolean("middle-click-emulation", False)
    mouse.set_int("scroll-wheel-emulation-button", 0)
    interface.set_boolean("gtk-enable-primary-paste", True)
    before = {k: mouse.get_value(k).unpack() for k in mouse.props.settings_schema.list_keys()}

    async def settle() -> None:
        for _ in range(20):
            await asyncio.sleep(0.01)

    async def scenario() -> None:
        manager = _manager(env)
        assert not manager.registry.info("mouse").default_enabled
        await manager.set_enabled("mouse", True)
        # Activée sans rien choisir : rien ne change.
        assert {k: mouse.get_value(k).unpack() for k in mouse.props.settings_schema.list_keys()} == before
        assert not manager.state("mouse").notice
        for key, value in (("scroll", "natural"), ("accel", "flat"), ("speed", "-30"),
                           ("middle_emulation", "on"), ("middle_paste", "off"), ("scroll_button", "8")):
            manager.set_setting("mouse", key, value)
        await settle()
        assert mouse.get_boolean("natural-scroll") and mouse.get_string("accel-profile") == "flat"
        assert abs(mouse.get_double("speed") + 0.3) < 1e-6 and mouse.get_boolean("middle-click-emulation")
        assert mouse.get_value("scroll-wheel-emulation-button").unpack() == 8
        assert not interface.get_boolean("gtk-enable-primary-paste")
        status = await manager.call_action("mouse", "status", {})
        assert status["changed"]["accel_profile"] == "flat" and not status["unsupported"]
        manager.set_setting("mouse", "scroll", "system")
        await settle()
        assert not mouse.get_boolean("natural-scroll")
        # Désactivation : tout revient.
        await manager.set_enabled("mouse", False)
        assert {k: mouse.get_value(k).unpack() for k in mouse.props.settings_schema.list_keys()} == before
        assert interface.get_boolean("gtk-enable-primary-paste")
        assert not (isolated_xdg / "state/saturn/mouse-settings.json").exists()
        # Arrêt de Saturn pendant qu'un réglage est tenu : il revient aussi.
        await manager.set_enabled("mouse", True)
        manager.set_setting("mouse", "accel", "adaptive")
        await settle()
        assert mouse.get_string("accel-profile") == "adaptive"
        await manager.stop()
        assert mouse.get_string("accel-profile") == "default"

    asyncio.run(scenario())


def _fake(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text("#!/usr/bin/env python3\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def test_mouse_on_sway_and_hyprland(isolated_xdg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from saturn.modules.mouse.backends import HyprlandMouse, SwayMouse

    bin_dir = isolated_xdg / "bin"
    bin_dir.mkdir()
    log = isolated_xdg / "calls.log"
    _fake(bin_dir, "swaymsg", f"""import json, sys
open({str(log)!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["-t", "get_inputs"]:
    print(json.dumps([{{"type": "keyboard"}}, {{"type": "pointer", "libinput": {{"natural_scroll": "disabled",
        "accel_profile": "adaptive", "accel_speed": 0.0, "middle_emulation": "disabled",
        "scroll_method": "on_button_down", "scroll_button": 275}}}}]))
""")
    _fake(bin_dir, "hyprctl", f"""import json, sys
open({str(log)!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] == "getoption":
    print(json.dumps({{"input:natural_scroll": {{"int": 1}}, "input:sensitivity": {{"float": -0.5}},
                      "input:accel_profile": {{"str": ""}}}}[sys.argv[2]]))
else:
    print("ok")
""")
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    async def scenario() -> None:
        sway = SwayMouse()
        assert "middle_paste" not in sway.names()
        assert await sway.read("natural_scroll") is False and await sway.read("scroll_button") == 8
        await sway.write("natural_scroll", True)
        await sway.write("speed", 0.25)
        await sway.write("scroll_button", 9)
        await sway.write("scroll_button", 0)
        hypr = HyprlandMouse()
        assert await hypr.read("natural_scroll") is True and await hypr.read("speed") == -0.5
        assert await hypr.read("accel_profile") == ""
        await hypr.write("accel_profile", "flat")
        await hypr.write("accel_profile", "")

    asyncio.run(scenario())
    calls = log.read_text().splitlines()
    assert "input type:pointer natural_scroll enabled" in calls
    assert "input type:pointer pointer_accel 0.250" in calls
    assert "input type:pointer scroll_button button9" in calls and "input type:pointer scroll_method none" in calls
    assert "keyword input:accel_profile flat" in calls and "keyword input:accel_profile [[EMPTY]]" in calls


def test_mouse_elsewhere_says_so(isolated_xdg: Path) -> None:
    kde = Environment(Desktop.KDE, Family.KDE, SessionType.WAYLAND, "KDE")

    async def scenario() -> None:
        manager = _manager(kde)
        await manager.set_enabled("mouse", True)
        assert "Configuration du système" in manager.state("mouse").notice
        manager.set_setting("mouse", "scroll", "natural")
        await asyncio.sleep(0.05)
        await manager.stop()

    asyncio.run(scenario())
