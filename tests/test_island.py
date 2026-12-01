from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.island.catalog import CATALOG, GNOME_ONLY, ZONES, clean_zone
from saturn.registry import Registry
from saturn.ui.backend import ISLAND_KNOWS, ISLAND_PAGES
from saturn.ui.theme import ICONS


def test_catalog_is_consistent() -> None:
    registry = Registry()
    registry.discover()
    assert len({item.id for item in CATALOG}) == len(CATALOG)
    for item in CATALOG:
        assert (ICONS / f"{item.icon}.svg").is_file(), item.icon
        assert set(item.modules) <= set(registry.infos), item.id  # rien qui n'existe pas
        assert item.kind in {"page", "open", "call", "quick", "awake", "mute", "settings"}
        if item.kind == "call":
            module, _, action = item.target.partition(".")
            assert module in item.modules and action
    info = registry.info("island")
    for zone in ZONES:  # la disposition par défaut est valable telle quelle
        assert clean_zone(zone, info.setting(zone).default) == info.setting(zone).default


def test_clean_zone() -> None:
    assert clean_zone("left", ["media", "media", "inconnu", "home", "notes"]) == ["media", "notes"]
    assert len(clean_zone("tiles", [item.id for item in CATALOG])) == ZONES["tiles"][1]


def test_layout_follows_modules_and_placement(env, isolated_xdg: Path) -> None:
    changed: list[str] = []

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        manager.event_listeners.append(lambda mid, ev, _d: mid == "island" and changed.append(ev))
        for module in ("island", "quick_actions", "scratchpad"):
            await manager.set_enabled(module, True)

        async def call(action: str, **params):
            return await manager.call_action("island", action, params)

        layout = await call("layout")
        ids = {item["id"] for item in layout["items"]}
        assert "media" not in ids and layout["left"] == ["panel"]  # média ne tourne pas : absent partout
        assert "clipboard" not in layout["panel"] and layout["media"] is False
        assert "dark_theme" in layout["tools"] and layout["scale"] == 1.0

        # Un bouton n'est qu'à un endroit ; une tuile peut doubler un bouton.
        await call("remove", id="mixer", zone="tiles")
        for item in ("notes", "dark_theme"):
            await call("place", id=item, zone="left" if item == "notes" else "tiles")
        layout = await call("place", id="notes", zone="bottom", index=0)
        assert layout["bottom"][0] == "notes" and "notes" not in layout["left"]
        layout = await call("place", id="notes", zone="tiles", index=0)
        assert "notes" in layout["tiles"] and "notes" in layout["bottom"]
        assert (await call("place", id="lock", zone="right", index=99))["right"][-1] == "lock"
        assert "notes" not in (await call("remove", id="notes", zone="bottom"))["bottom"]

        for bad in ({"id": "home", "zone": "left"}, {"id": "x", "zone": "left"}, {"id": "lock", "zone": "nord"}):
            with pytest.raises(ActionError):
                await call("place", **bad)
        with pytest.raises(ActionError, match="Plus de place"):
            for item in ("dnd", "night_light", "mic_mute", "lock", "settings"):
                await call("place", id=item, zone="left")

        # Un module arrêté garde sa place : elle revient avec lui.
        await manager.set_enabled("quick_actions", False)
        assert "dark_theme" not in (await call("layout"))["tiles"]
        await manager.set_enabled("quick_actions", True)
        assert "dark_theme" in (await call("layout"))["tiles"]

        await call("reset")
        assert (await call("layout"))["bottom"] == ["settings"]  # « awake » attend son module
        await manager.stop()

    asyncio.run(scenario())
    assert changed
    # La disposition est enregistrée.
    assert "tiles" in Config.load().module_settings("island")


def test_older_interfaces_only_get_pages_they_know(env, isolated_xdg: Path) -> None:
    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        for module in ("island", "timer", "keep_awake", "command_bar", "apps"):
            await manager.set_enabled(module, True)
        old = await manager.call_action("island", "layout", {})  # extension d'avant la liste des pages
        assert "timer" not in {item["id"] for item in old["items"]} and old["tiles"] == ["awake"]
        ids = {item["id"] for item in old["items"]}
        assert "command" not in ids and "apps" not in ids and "settings" in ids  # ni fenêtre ni genre inconnus
        new = await manager.call_action("island", "layout", ISLAND_KNOWS)
        assert "timer" in new["tiles"] and {"command", "apps"} <= {item["id"] for item in new["items"]}
        # Version intermédiaire : elle annonçait ses pages, rien d'autre.
        between = {item["id"] for item in (await manager.call_action("island", "layout", {"pages": ISLAND_PAGES}))["items"]}
        assert "timer" in between and "command" not in between and "apps" not in between
        # L'éditeur reçoit la même liste après une modification.
        placed = await manager.call_action("island", "place", {"id": "timer", "zone": "left", **ISLAND_KNOWS})
        assert "timer" in placed["left"]
        await manager.stop()

    asyncio.run(scenario())


def test_every_page_of_the_catalog_is_known_everywhere() -> None:
    root = Path(__file__).resolve().parents[1]
    pages = {item.target for item in CATALOG if item.kind == "page"}
    gnome = {item.target for item in CATALOG if item.kind == "page" and item.id in GNOME_ONLY}
    assert pages - gnome <= set(ISLAND_PAGES)
    qml = (root / "saturn/ui/qml/IslandView.qml").read_text()
    extension = (root / "gnome-extension/saturn@chaayyn.github.com/island.js").read_text()
    block = extension[extension.index("const PAGES"):]
    block = block[:block.index("};")]
    for page in ISLAND_PAGES:
        assert f"{page}: {page}Page" in qml and f"{page}: " in block, page
    for page in gnome:
        assert f"{page}: " in block, page
    core = (root / "gnome-extension/saturn@chaayyn.github.com/core.js").read_text()
    opens = {item.target for item in CATALOG if item.kind == "open"}
    assert all(f"'{target}'" in core[core.index("const OPENS"):core.index("const ITEM_KINDS")] for target in opens)
    assert all(f"'{item.kind}'" in core[core.index("const ITEM_KINDS"):][:200] for item in CATALOG)
    assert opens - set(ISLAND_KNOWS["opens"]) == {"switcher"} and {item.kind for item in CATALOG} <= set(ISLAND_KNOWS["kinds"])
