from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

LAYOUTS = Path(__file__).resolve().parents[1] / "gnome-extension/saturn@chaayyn.github.com/layouts.js"


@pytest.mark.skipif(shutil.which("gjs") is None, reason="gjs absent")
def test_geometry(tmp_path: Path) -> None:
    script = tmp_path / "run.js"
    script.write_text(f"""
import {{LAYOUTS, next, place, snapZone}} from 'file://{LAYOUTS}';
const area = {{x: 100, y: 32, width: 1280, height: 768}};
const all = Object.fromEntries(Object.entries(LAYOUTS).map(([id, each]) => [id, place(area, each.rect, 8)]));
const screen = {{x: 1920, y: 0, width: 1000, height: 600}};
print(JSON.stringify({{all, bare: place(area, LAYOUTS.left.rect, 0),
    cycle: ['left', 'third-left', 'two-thirds-left', 'right', null].map(last => next('left', last)),
    alone: next('center', 'center'),
    zones: [[1921, 300], [1921, 20], [2919, 590], [2400, 2], [2400, 300], [10, 10], [2919, 300]].map(([x, y]) => snapZone(screen, x, y))}}));
""")
    done = subprocess.run(["gjs", "-m", str(script)], capture_output=True, text=True, timeout=30)
    data = json.loads(done.stdout)
    rects = data["all"]
    assert data["bare"] == {"x": 100, "y": 32, "width": 640, "height": 768}
    left, right = rects["left"], rects["right"]
    # 8 pixels entre les deux, et autour.
    assert left["x"] == 108 and left["y"] == 40 and right["x"] - (left["x"] + left["width"]) == 8
    assert right["x"] + right["width"] == 100 + 1280 - 8 and left["height"] == 768 - 16
    for first, second in (("third-left", "third-center"), ("third-center", "third-right"), ("top-left", "top-right"), ("two-thirds-left", "third-right")):
        assert rects[second]["x"] - (rects[first]["x"] + rects[first]["width"]) == 8, (first, second)
    assert rects["bottom-left"]["y"] - (rects["top-left"]["y"] + rects["top-left"]["height"]) == 8
    for rect in rects.values():  # jamais hors de la zone de travail
        assert rect["x"] >= 100 and rect["y"] >= 32 and rect["x"] + rect["width"] <= 1380 and rect["y"] + rect["height"] <= 800
    assert data["cycle"] == ["third-left", "two-thirds-left", "left", "left", "left"] and data["alone"] == "center"
    assert data["zones"] == ["left", "top-left", "bottom-right", "maximize", None, None, "right"]


def test_snap_zone_with_a_held_key(tmp_path: Path) -> None:
    if shutil.which("gjs") is None:
        pytest.skip("gjs absent")
    script = tmp_path / "zones.js"
    script.write_text(f"""
import {{snapZone}} from 'file://{LAYOUTS}';
const m = {{x: 0, y: 0, width: 1200, height: 900}};
const wide = {{edge: 400, corner: 300, top: 225}};
print(JSON.stringify([[100, 450], [1100, 450], [100, 100], [600, 100], [600, 600], [100, 800]].map(([x, y]) => snapZone(m, x, y, wide))));
""")
    done = subprocess.run(["gjs", "-m", str(script)], capture_output=True, text=True, timeout=30)
    assert json.loads(done.stdout) == ["left", "right", "top-left", "maximize", None, "bottom-left"]


def test_windows_settings_lists_and_fixed_workspaces(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    import asyncio

    from gi.repository import Gio

    from saturn.config import Config
    from saturn.errors import ActionError
    from saturn.manager import ModuleManager
    from saturn.registry import Registry

    source = Gio.SettingsSchemaSource.get_default()
    if not (source and source.lookup("org.gnome.mutter", True) and source.lookup("org.gnome.desktop.wm.preferences", True)):
        pytest.skip("schémas GNOME absents")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    mutter, wm = Gio.Settings.new("org.gnome.mutter"), Gio.Settings.new("org.gnome.desktop.wm.preferences")
    mutter.set_boolean("dynamic-workspaces", True)
    wm.set_int("num-workspaces", 5)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("windows", True)
        assert (await manager.call_action("windows", "status", {}))["dock_click"] == "default"
        assert (await manager.call_action("windows", "toggle_app", {"list": "protect_apps", "app": "firefox-esr"}))["on"]
        assert (await manager.call_action("windows", "toggle_app", {"list": "quit_apps", "app": "discord"}))["on"]
        assert not (await manager.call_action("windows", "toggle_app", {"list": "protect_apps", "app": "firefox-esr"}))["on"]
        status = await manager.call_action("windows", "status", {})
        assert status["protect_apps"] == [] and status["quit_apps"] == ["discord"]
        with pytest.raises(ActionError):
            await manager.call_action("windows", "toggle_app", {"list": "autre", "app": "x"})
        # Conflits signalés par l'extension : montrés sous la fonction, puis effacés.
        await manager.call_action("windows", "environment", {"conflicts": ["Dash to Dock montre aussi ses aperçus"]})
        assert "Dash to Dock" in manager.state("windows").notice
        await manager.call_action("windows", "environment", {"conflicts": []})
        assert not manager.state("windows").notice
        # Espaces fixes, puis le réglage d'avant revient.
        manager.set_setting("windows", "workspace_count", 3)
        manager.set_setting("windows", "fixed_workspaces", True)
        assert (mutter.get_boolean("dynamic-workspaces"), wm.get_int("num-workspaces")) == (False, 3)
        manager.set_setting("windows", "fixed_workspaces", False)
        assert (mutter.get_boolean("dynamic-workspaces"), wm.get_int("num-workspaces")) == (True, 5)
        # Arrêt de Saturn pendant qu'ils sont fixes : GNOME retrouve aussi son réglage.
        manager.set_setting("windows", "fixed_workspaces", True)
        await manager.stop()
        assert (mutter.get_boolean("dynamic-workspaces"), wm.get_int("num-workspaces")) == (True, 5)
        assert not (tmp_path / "state/saturn/windows-workspaces.json").exists()

    asyncio.run(scenario())


def test_extension_declares_the_guarded_shortcuts() -> None:
    schema = (LAYOUTS.parent / "schemas/org.gnome.shell.extensions.saturn.gschema.xml").read_text()
    assert "<key name=\"guard-quit\"" in schema and "<Control>q" in schema and "<Control>w" in schema
    dock = (LAYOUTS.parent / "dock.js").read_text()
    # Les réglages des autres docks sont lus, jamais écrits.
    assert not any(f"{name}(" in dock for name in ("set_boolean", "set_string", "set_int", "set_value", "reset"))
