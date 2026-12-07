from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.radial import module as radial
from saturn.registry import Registry


class FakeApp:
    def __init__(self, app_id: str, name: str, shown: bool = True) -> None:
        self._id, self._name, self._shown = app_id, name, shown

    def get_id(self) -> str:
        return self._id

    def get_name(self) -> str:
        return self._name

    def get_icon(self):
        return None

    def should_show(self) -> bool:
        return self._shown


APPS = [FakeApp("org.gnome.Nautilus.desktop", "Fichiers"), FakeApp("org.gnome.Console.desktop", "Console"),
        FakeApp("org.gnome.TextEditor.desktop", "Éditeur de texte"), FakeApp("hidden.desktop", "Caché", False)]


@pytest.fixture
def apps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(radial, "_apps", lambda: {a.get_id(): a for a in APPS})
    monkeypatch.setattr(radial.Gio.AppInfo, "get_default_for_type", staticmethod(lambda *_a: None))


def _run(env, scenario) -> None:
    async def main() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("radial", True)
        await manager.set_enabled("capture", True)
        try:
            await scenario(manager, lambda action, **p: manager.call_action("radial", action, p))
        finally:
            await manager.stop()

    asyncio.run(main())


def test_default_wheel_and_profiles_by_app(env, apps, tmp_path: Path) -> None:
    folder = tmp_path / "Projets"
    folder.mkdir()

    async def scenario(manager, call) -> None:
        wheel = await call("wheel")
        kinds = [(i["kind"], i["target"]) for i in wheel["items"]]
        assert ("app", "org.gnome.Nautilus.desktop") in kinds and ("app", "org.gnome.Console.desktop") in kinds
        assert ("tool", "capture_area") in kinds and wheel["profile"]["name"] == "Général"
        tool = next(i for i in wheel["items"] if i["kind"] == "tool" and i["target"] == "capture_area")
        assert tool["run"] == {"id": "capture_area", "kind": "call", "target": "capture.area", "icon": "crop",
                               "label": "Capturer une zone"}

        edited = await call("profiles")
        assert [a["name"] for a in edited["apps"]] == ["Console", "Éditeur de texte", "Fichiers"]  # pas les cachées
        profiles = [{"id": p["id"], "name": p["name"], "apps": p["apps"],
                     "items": [{"kind": i["kind"], "target": i["target"]} for i in p["items"]]}
                    for p in edited["profiles"]]
        profiles.append({"name": "  Écriture   ", "apps": ["org.gnome.TextEditor"], "items": [
            {"kind": "file", "target": str(folder)},
            {"kind": "url", "target": "https://example.org/docs", "label": "Docs"},
            {"kind": "keys", "target": "<Control><Shift>t", "label": "Onglet rouvert"},
            {"kind": "app", "target": "gone.desktop"},
        ]})
        saved = await call("save", profiles=json.dumps(profiles))
        assert saved["profiles"][1]["name"] == "Écriture"
        assert saved["profiles"][1]["items"][3]["missing"] is True  # gardé dans l'éditeur, signalé

        wheel = await call("wheel", app="org.gnome.TextEditor.desktop")
        assert wheel["profile"]["name"] == "Écriture"
        assert [i["label"] for i in wheel["items"]] == ["Projets", "Docs", "Onglet rouvert"]  # l'appli absente sautée
        assert wheel["items"][0]["uri"] == folder.as_uri() and wheel["items"][0]["icon"] == "folder"
        assert (await call("wheel", app="org.gnome.Console.desktop"))["profile"]["name"] == "Général"
        assert (await call("wheel", profile=wheel["profiles"][1]["id"]))["profile"]["name"] == "Écriture"

        await manager.set_enabled("capture", False)  # un outil dont le module est éteint disparaît
        assert all(i["target"] != "capture_area" for i in (await call("wheel"))["items"])

        reset = await call("reset")
        assert len(reset["profiles"]) == 1

    _run(env, scenario)


@pytest.mark.parametrize("item, message", [
    ({"kind": "file", "target": "relatif/chemin"}, "chemin complet"),
    ({"kind": "url", "target": "javascript:alert(1)"}, "http"),
    ({"kind": "keys", "target": "rm -rf /"}, "Raccourci"),
    ({"kind": "tool", "target": "home"}, "Outil inconnu"),  # une page de l'îlot n'a rien à faire dans la roue
    ({"kind": "shell", "target": "ls"}, "illisible"),
])
def test_rejects_bad_items(env, apps, item, message) -> None:
    async def scenario(_manager, call) -> None:
        with pytest.raises(ActionError, match=message):
            await call("save", profiles=json.dumps([{"name": "x", "items": [item]}]))

    _run(env, scenario)


def test_limits_and_persistence(env, apps) -> None:
    async def scenario(manager, call) -> None:
        nine = [{"kind": "url", "target": f"https://example.org/{n}"} for n in range(9)]
        with pytest.raises(ActionError, match="8 éléments"):
            await call("save", profiles=json.dumps([{"name": "x", "items": nine}]))
        with pytest.raises(ActionError, match="profils"):
            await call("save", profiles=json.dumps([]))
        await call("save", profiles=json.dumps([{"name": "Seul", "items": nine[:2]}]))
        await manager.set_enabled("radial", False)
        await manager.set_enabled("radial", True)
        assert (await call("wheel"))["profile"]["name"] == "Seul"  # gardé sur disque

    _run(env, scenario)


def test_notice_outside_gnome(apps) -> None:
    sway = Environment(Desktop.SWAY, Family.WLROOTS, SessionType.WAYLAND)

    async def main() -> None:
        manager = ModuleManager(Registry(), Config.load(), sway)
        manager.discover()
        await manager.set_enabled("radial", True)
        assert "GNOME seulement" in manager.state("radial").notice
        await manager.stop()

    asyncio.run(main())
