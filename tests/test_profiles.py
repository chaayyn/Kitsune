from __future__ import annotations

import asyncio
import io
import json

import pytest

from saturn import profiles
from saturn.config import Config
from saturn.manager import ModuleManager
from saturn.registry import Registry
from tests.conftest import call_daemon, needs_dbus, spawn_daemon, stop_process, wait_for_owner


def _manager(env) -> ModuleManager:
    manager = ModuleManager(Registry(), Config.load(), env)
    manager.discover()
    return manager


def test_presets_never_touch_opt_in_features(env, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        manager = _manager(env)
        started: list[tuple[str, bool]] = []

        async def set_enabled(module_id: str, enabled: bool):
            started.append((module_id, enabled))
            manager.config.set_module_enabled(module_id, enabled)

        monkeypatch.setattr(manager, "set_enabled", set_enabled)
        manager.config.set_module_enabled("bluetooth_sleep", True)  # choisi par l'utilisateur

        preview = await profiles.apply_preset(manager, "essential", apply=False)
        assert preview["applied"] is False and started == []
        assert "Agents IA" in preview["disable"] and preview["enable"] == []
        assert all("Bluetooth" not in name for name in preview["disable"])
        summary = await profiles.apply_preset(manager, "essential", apply=True)
        assert summary["changes"] == len(started) > 0
        assert manager.is_enabled("island") and not manager.is_enabled("agents")
        assert manager.is_enabled("bluetooth_sleep")  # ni éteint par un profil…
        assert not manager.is_enabled("clipboard_clear")  # … ni allumé

        await profiles.apply_preset(manager, "everything", apply=True)
        assert manager.is_enabled("agents")
        with pytest.raises(profiles.ProfileError):
            await profiles.apply_preset(manager, "nope", apply=False)

    asyncio.run(scenario())


def test_export_then_import_round_trip(env, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        manager = _manager(env)

        async def set_enabled(module_id: str, enabled: bool):
            manager.config.set_module_enabled(module_id, enabled)

        monkeypatch.setattr(manager, "set_enabled", set_enabled)
        manager.config.set_module_enabled("timer", False)
        manager.config.set_module_setting("clipboard_clear", "delay", 120)
        manager.config.set_module_setting("recorder", "shortcut", "<Control><Alt>r")  # raccourci changé
        exported = profiles.export_settings(manager)
        data = json.loads(exported)
        assert data["format"] == "saturn-settings" and data["modules"]["timer"] == {"enabled": False}
        assert data["modules"]["clipboard_clear"]["settings"] == {"delay": 120}
        assert "settings" not in data["modules"]["island"]  # seulement ce qui a été modifié
        assert data["modules"]["recorder"]["settings"] == {"shortcut": "<Control><Alt>r"}

        other = _manager(env)
        other.config = Config(env_path := manager.config.path.with_name("other.json"))
        monkeypatch.setattr(other, "set_enabled", lambda mid, on: _set(other, mid, on))
        data["modules"]["ghost"] = {"enabled": True}
        data["modules"]["clipboard_clear"]["settings"]["unknown"] = 1
        data["modules"]["timer"]["settings"] = {}
        text = json.dumps(data)
        preview = await profiles.import_settings(other, text, apply=False)
        assert preview["disable"] == ["Minuteur"] and preview["settings"] == 2  # délai + raccourci
        assert other.is_enabled("timer")  # rien n'est appliqué pendant l'aperçu
        assert any("ghost" in s for s in preview["skipped"]) and any("unknown" in s for s in preview["skipped"])
        await profiles.import_settings(other, text, apply=True)
        assert not other.is_enabled("timer")
        assert other.settings("clipboard_clear")["delay"] == 120
        assert other.settings("recorder")["shortcut"] == "<Control><Alt>r"
        assert env_path.exists()

        for bad in ("[]", "not json", json.dumps({"format": "saturn-settings", "version": 99, "modules": {}}),
                    "x" * (profiles.MAX_BYTES + 1)):
            with pytest.raises(profiles.ProfileError):
                await profiles.import_settings(other, bad, apply=False)

    asyncio.run(scenario())


async def _set(manager: ModuleManager, module_id: str, enabled: bool) -> None:
    manager.config.set_module_enabled(module_id, enabled)


@needs_dbus
def test_daemon_and_command_line(bus, tmp_path) -> None:
    from saturn.ui import settings_cli

    address, connection = bus
    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        presets = call_daemon(connection, "ListPresets", None, None)[0]
        assert [p["id"] for p in presets] == ["essential", "developer", "creative", "everything"]
        preview = call_daemon(connection, "ApplyPreset", ("essential", False), "(sb)")[0]
        assert preview["applied"] is False and "Minuteur" not in preview["disable"]

        target = tmp_path / "saturn.json"
        out = io.StringIO()
        assert settings_cli.export_settings(connection, str(target), out) == 0
        data = json.loads(target.read_text())
        data["modules"]["timer"]["enabled"] = False
        target.write_text(json.dumps(data))

        out = io.StringIO()
        assert settings_cli.import_settings(connection, str(target), yes=False, out=out, interactive=False) == 2
        assert "Minuteur" in out.getvalue() and "sans --yes" in out.getvalue()
        assert call_daemon(connection, "GetModule", ("timer",), "(s)")[0]["enabled"] is True
        out = io.StringIO()
        assert settings_cli.import_settings(connection, str(target), yes=False, out=out, interactive=True,
                                            ask=lambda _q: "o") == 0
        assert call_daemon(connection, "GetModule", ("timer",), "(s)")[0]["enabled"] is False

        target.write_text("{}")
        assert settings_cli.import_settings(connection, str(target), yes=True, out=io.StringIO()) == 1
    finally:
        assert stop_process(daemon) == 0, daemon.stderr.read()
