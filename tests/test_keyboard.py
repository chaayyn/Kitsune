from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from saturn.modules.keyboard.module import XkbOption, conflicts


def _schemas(*names: str) -> None:
    from gi.repository import Gio

    source = Gio.SettingsSchemaSource.get_default()
    if not (source and all(source.lookup(name, True) for name in names)):
        pytest.skip("schémas GNOME absents")


def test_conflicting_options() -> None:
    current = ["caps:escape", "compose:ralt", "grp:alt_shift_toggle", "ctrl:nocaps", "lv3:menu_switch"]
    assert conflicts(current, "caps") == ["caps:escape", "ctrl:nocaps"]
    assert conflicts(current, "menu") == ["lv3:menu_switch"]
    assert conflicts(current, "ralt") == ["compose:ralt"]
    assert conflicts(current, "rctrl") == []
    assert conflicts(["caps:super"], "caps") == []


def test_xkb_option_keeps_the_user_options(tmp_path: Path) -> None:
    _schemas("org.gnome.desktop.input-sources")
    from gi.repository import Gio

    sources = Gio.Settings.new("org.gnome.desktop.input-sources")
    original = ["caps:escape", "compose:ralt"]
    sources.set_strv("xkb-options", original)
    xkb = XkbOption(tmp_path / "xkb.json")
    # Conflit : rien n'est appliqué tant qu'on ne choisit pas de remplacer.
    assert xkb.apply("caps", replace=False) == ["caps:escape"]
    assert list(sources.get_strv("xkb-options")) == original
    assert xkb.apply("caps", replace=True) == []
    assert list(sources.get_strv("xkb-options")) == ["compose:ralt", "caps:super"]
    # Ne plus remplacer : l'option de l'utilisateur revient, la nôtre attend.
    assert xkb.apply("caps", replace=False) == ["caps:escape"]
    assert list(sources.get_strv("xkb-options")) == original
    # Autre touche, sans conflit, puis une option ajoutée ailleurs entre-temps est gardée.
    assert xkb.apply("menu", replace=False) == []
    assert list(sources.get_strv("xkb-options")) == [*original, "altwin:menu_win"]
    sources.set_strv("xkb-options", [*sources.get_strv("xkb-options"), "terminate:ctrl_alt_bksp"])
    xkb.restore()
    assert list(sources.get_strv("xkb-options")) == [*original, "terminate:ctrl_alt_bksp"]
    assert not (tmp_path / "xkb.json").exists()
    # L'option déjà mise par l'utilisateur lui-même n'est jamais retirée.
    sources.set_strv("xkb-options", ["caps:super"])
    xkb.apply("caps", replace=False)
    xkb.restore()
    assert list(sources.get_strv("xkb-options")) == ["caps:super"]
    sources.set_strv("xkb-options", [])


def test_keyboard_module(env, isolated_xdg: Path) -> None:
    _schemas("org.gnome.desktop.a11y.keyboard", "org.gnome.desktop.input-sources")
    from gi.repository import Gio

    from saturn.config import Config
    from saturn.manager import ModuleManager
    from saturn.registry import Registry

    a11y = Gio.Settings.new("org.gnome.desktop.a11y.keyboard")
    sources = Gio.Settings.new("org.gnome.desktop.input-sources")
    a11y.set_boolean("bouncekeys-enable", False)
    a11y.set_int("bouncekeys-delay", 300)
    sources.set_strv("xkb-options", ["caps:escape"])

    async def settle() -> None:
        for _ in range(20):
            await asyncio.sleep(0.01)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        assert not manager.registry.info("keyboard").default_enabled
        await manager.set_enabled("keyboard", True)
        assert not a11y.get_boolean("bouncekeys-enable") and list(sources.get_strv("xkb-options")) == ["caps:escape"]
        manager.set_setting("keyboard", "bounce", "100")
        manager.set_setting("keyboard", "super_key", "caps")
        await settle()
        assert a11y.get_boolean("bouncekeys-enable") and a11y.get_int("bouncekeys-delay") == 100
        # Conflit signalé sous la fonction, rien de remplacé.
        assert "caps:escape" in manager.state("keyboard").notice
        assert list(sources.get_strv("xkb-options")) == ["caps:escape"]
        manager.set_setting("keyboard", "replace_options", True)
        await settle()
        assert list(sources.get_strv("xkb-options")) == ["caps:super"] and not manager.state("keyboard").notice
        await manager.call_action("keyboard", "environment", {"tap_conflict": True})
        assert "autre extension" in manager.state("keyboard").notice
        await manager.call_action("keyboard", "environment", {"tap_conflict": False})
        status = await manager.call_action("keyboard", "status", {})
        assert status["tap_action"] == "overview" and status["xkb_options"] == ["caps:super"]
        # Désactivation : tout revient comme avant.
        await manager.set_enabled("keyboard", False)
        assert not a11y.get_boolean("bouncekeys-enable") and a11y.get_int("bouncekeys-delay") == 300
        assert list(sources.get_strv("xkb-options")) == ["caps:escape"]
        await manager.stop()

    asyncio.run(scenario())
    sources.set_strv("xkb-options", [])
