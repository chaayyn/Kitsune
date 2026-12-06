from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.shelf.module import classify
from saturn.registry import Registry


def test_classify() -> None:
    assert classify("https://example.org/a?b=1") == ("link", "https://example.org/a?b=1")
    assert classify("file:///home/x/Mon%20fichier.pdf") == ("file", "/home/x/Mon fichier.pdf")
    assert classify("deux mots https://example.org")[0] == "text"
    assert classify("ligne 1\nligne 2")[0] == "text"


def test_shelf_keeps_items_between_restarts(env, isolated_xdg: Path, tmp_path: Path) -> None:
    doc = tmp_path / "Rapport final.pdf"
    doc.write_bytes(b"%PDF")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("shelf", True)
        assert (await manager.call_action("shelf", "add", {"uris": [doc.as_uri(), "https://example.org"]}))["added"] == 2
        assert (await manager.call_action("shelf", "add", {"text": "Une note à reprendre"}))["added"] == 1
        # Déjà posé : pas de doublon.
        assert (await manager.call_action("shelf", "add", {"uris": [doc.as_uri()]}))["added"] == 0
        items = (await manager.call_action("shelf", "list", {}))["items"]
        assert [item["kind"] for item in items] == ["text", "file", "link"]
        pdf = items[1]
        assert pdf["name"] == "Rapport final.pdf" and pdf["exists"] and pdf["icons"]
        doc.unlink()
        assert not (await manager.call_action("shelf", "list", {}))["items"][1]["exists"]
        with pytest.raises(ActionError):
            await manager.call_action("shelf", "open", {"id": items[0]["id"]})  # un texte
        with pytest.raises(ActionError):
            await manager.call_action("shelf", "add", {})
        await manager.call_action("shelf", "remove", {"id": items[0]["id"]})
        await manager.stop()

        again = ModuleManager(Registry(), Config.load(), env)
        again.discover()
        await again.set_enabled("shelf", True)
        assert len((await again.call_action("shelf", "list", {}))["items"]) == 2
        await again.call_action("shelf", "clear", {})
        assert (await again.call_action("shelf", "list", {}))["items"] == []
        # Au-delà de la limite, les plus anciens partent.
        again.set_setting("shelf", "max_items", 5)
        for k in range(8):
            await again.call_action("shelf", "add", {"text": f"note {k}"})
        names = [item["name"] for item in (await again.call_action("shelf", "list", {}))["items"]]
        assert names == ["note 7", "note 6", "note 5", "note 4", "note 3"]
        await again.stop()

    asyncio.run(scenario())
