from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

import pytest
from gi.repository import Gio

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.command_bar import calc, files
from saturn.modules.command_bar import module as bar
from saturn.modules.snippets.module import expand
from saturn.registry import Registry


@pytest.mark.parametrize(("text", "expected"), [
    ("2+2", "4"), ("12 000 * 1,5", "18 000"), ("20% de 150", "30"), ("150 + 20%", "180"), ("2^10", "1 024"),
    ("5!", "120"), ("max(3;7)", "7"), ("(1,5+2)×3", "10,5"), ("0.1+0.2", "0,3"), ("-5+3", "-2"), ("10/4 =", "2,5"),
])
def test_calculations(text: str, expected: str) -> None:
    value = calc.evaluate(text)
    assert value is not None and calc.show(value) == expected


@pytest.mark.parametrize("text", [
    "firefox", "42", "1/0", "9**9**9", "__import__('os')", "a+b", "2(3)", "200!", "1e308*10", "().__class__", "'a'*9", "",
    "[x for x in (1,)]", "lambda: 1", "10**1000", "e", "1+" * 150, "(" * 190 + "1", "open('/etc/passwd')",
])
def test_not_calculations(text: str) -> None:
    began = time.monotonic()
    assert calc.evaluate(text) is None
    assert time.monotonic() - began < 0.5


@pytest.mark.parametrize(("text", "value", "unit"), [
    ("10 km en miles", 6.2137119, "mi"), ("72 F en C", 22.2222, "°C"), ("3 Go en Mio", 2861.0229, "Mio"), ("2 h en min", 120, "min"),
    ("100 cm en pouces", 39.370079, "in"), ("255 en hex", "0xff", ""), ("0xff en décimal", "255", ""), ("90 km/h → m/s", 25, "m/s"),
    ("1 mo en ko", 1000, "ko"), ("1 h to s", 3600, "s"),
])
def test_conversions(text: str, value: Any, unit: str) -> None:
    assert calc.convert(text) == (value, unit)


@pytest.mark.parametrize("text", ["5 kg en m", "chien en chat", "en", "10 en", "bonjour", "10 km en zzz"])
def test_not_conversions(text: str) -> None:
    assert calc.convert(text) is None


def test_matching() -> None:
    assert bar.match("Firefox", ["fire"]) > bar.match("Campfire", ["fire"]) > 0
    assert bar.match("Éditeur de texte", ["editeur"]) and bar.match("Visual Studio Code", ["vsc"])
    assert bar.match("Firefox", ["fire", "zz"]) == 0.0


def test_file_index(tmp_path: Path) -> None:
    for path in ("Documents/Rapport été.pdf", "Documents/rapport final 2026.odt", ".cache/rapport.txt", "app/node_modules/rapport.js", "a/b/c/rapport"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).touch()
    (tmp_path / "boucle").symlink_to(tmp_path)
    index = files.build([tmp_path])
    names = [Path(path).name for _, path in files.search(index, ["rapport"])]
    assert sorted(names) == ["Rapport été.pdf", "rapport", "rapport final 2026.odt"]
    assert [Path(p).name for _, p in files.search(index, ["ete", "rapport"])] == ["Rapport été.pdf"]
    assert len(files.build([tmp_path], limit=3)) == 3 and files.build([tmp_path / "absent"]) == []


def test_expand() -> None:
    now = time.strptime("2026-12-01 09:05", "%Y-%m-%d %H:%M")
    assert expand("Le {date} à {heure}, {jour} {autre}", now) == "Le 01/12/2026 à 09:05, mardi 1 décembre 2026 {autre}"


def test_snippets(env, isolated_xdg: Path, monkeypatch) -> None:
    copied: list[str] = []

    async def copy(_ctx, text):
        copied.append(text)
        return True

    monkeypatch.setattr("saturn.modules.snippets.module.copy_text", copy)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("snippets", True)

        async def call(action: str, **params: Any):
            return await manager.call_action("snippets", action, params)

        first = (await call("save", title="Signature", trigger=";sig", body="Cordialement,\nLéa"))["id"]
        second = (await call("save", body="Sans titre\nsuite"))["id"]
        assert [s["title"] for s in (await call("list"))["snippets"]] == ["Sans titre", "Signature"]
        for bad in ({"body": "  "}, {"body": "x", "trigger": ";SIG"}, {"body": "x", "trigger": "a b"}, {"body": "x" * 20001},
                    {"id": 99, "body": "x"}, {"id": True, "body": "x"}):
            with pytest.raises(ActionError):
                await call("save", **bad)
        await call("save", id=first, title="Signature", trigger=";sig", body="Bien à vous")  # garde son abréviation
        assert (await call("copy", id=first))["text"] == "Signature" and copied == ["Bien à vous"]
        # Sans « coller en texte brut », l'insertion copie.
        assert (await call("insert", id=second))["copied"] is True
        assert len((await call("delete", id=second))["snippets"]) == 1
        with pytest.raises(ActionError):
            await call("copy", id=second)
        await manager.stop()
        again = ModuleManager(Registry(), Config.load(), env)
        again.discover()
        await again.set_enabled("snippets", True)
        assert (await again.call_action("snippets", "list", {}))["snippets"][0]["body"] == "Bien à vous"
        await again.stop()

    asyncio.run(scenario())


class App:
    def __init__(self, id_: str, name: str, generic: str = "", keywords: tuple[str, ...] = ()) -> None:
        self.id, self.name, self.generic, self.keywords = id_, name, generic, keywords
        self.launched = 0

    def get_id(self):
        return self.id

    def should_show(self):
        return self.name != "Caché"

    def get_display_name(self):
        return self.name

    def get_name(self):
        return self.name

    def get_description(self):
        return ""

    def get_generic_name(self):
        return self.generic

    def get_keywords(self):
        return list(self.keywords)

    def get_icon(self):
        return None

    def launch(self, _files, _context):
        self.launched += 1


def test_command_bar(env, isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    (home / "Documents/firme.txt").touch()
    monkeypatch.setattr(Path, "home", lambda: home)
    apps = [App("firefox.desktop", "Firefox", "Navigateur web", ("internet",)), App("files.desktop", "Fichiers"), App("x.desktop", "Caché")]
    monkeypatch.setattr(Gio.AppInfo, "get_all", lambda: apps)
    copied: list[str] = []

    async def copy(_ctx, text):
        copied.append(text)
        return True

    monkeypatch.setattr(bar, "copy_text", copy)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        for module in ("command_bar", "snippets", "timer", "quick_actions"):
            await manager.set_enabled(module, True)

        async def search(query: str) -> list[dict[str, Any]]:
            return (await manager.call_action("command_bar", "search", {"query": query}))["results"]

        await manager.call_action("command_bar", "prepare", {})
        await asyncio.sleep(0.3)
        ids = [r["id"] for r in await search("fir")]
        assert ids[0] == "app:firefox.desktop" and f"file:{home}/Documents/firme.txt" in ids
        assert (await search("internet"))[0]["id"] == "app:firefox.desktop" and not any(r["title"] == "Caché" for r in await search("cach"))
        assert (await search("2*21"))[0]["title"] == "42" and (await search("1 h en min"))[0]["title"] == "60 min"
        timer = (await search("minuteur 10 thé"))[0]
        assert timer["seconds"] == 600.0 and timer["label"] == "thé"
        assert (await search("timer 90s"))[0]["seconds"] == 90.0
        # Catalogue : seulement ce qui tourne.
        assert "item:dark_theme" in [r["id"] for r in await search("theme")] and not await search("pipette")
        await manager.call_action("snippets", "save", {"title": "Adresse", "trigger": "adr", "body": "12 rue des Lilas"})
        assert (await search("adr"))[0]["kind"] == "snippet" and (await search("lilas"))[0]["title"] == "Adresse"

        await manager.call_action("command_bar", "run", {"id": "app:firefox.desktop"})
        assert apps[0].launched == 1
        assert (await manager.call_action("command_bar", "run", {"id": "text:42"}))["text"] == "42" and copied == ["42"]
        for bad in ("app:absente", "file:/nulle/part", "file:relatif", "sh:rm", ""):
            with pytest.raises(ActionError):
                await manager.call_action("command_bar", "run", {"id": bad})
        # Barre vide : ce qu'on ouvre souvent.
        assert [r["id"] for r in await search("")] == ["app:firefox.desktop"]
        for _ in range(8):
            await manager.call_action("command_bar", "used", {"id": "app:files.desktop"})
        assert [r["id"] for r in await search("fi") if r["kind"] == "app"][0] == "app:files.desktop"
        await manager.call_action("command_bar", "forget", {})
        assert await search("") == []
        manager.set_setting("command_bar", "files", False)
        assert not any(r["kind"] == "file" for r in await search("firme"))
        await manager.stop()

    asyncio.run(scenario())
