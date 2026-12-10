from __future__ import annotations

from typing import Any

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.island.catalog import BY_ID, CATALOG, GNOME_ONLY, PANEL, SLIDERS, TOOL, ZONES, Item, clean_zone

#: Pages des versions qui n'annonçaient pas encore les leurs.
LEGACY_PAGES = {"home", "media", "clipboard", "system", "tools", "panel"}
LEGACY_OPENS = {"settings", "scratchpad"}
LEGACY_KINDS = {"page", "open", "call", "quick", "awake", "mute"}


class IslandModule(Module):
    """Disposition de l'îlot. L'affichage est fait par l'extension GNOME ou l'interface Qt."""

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})

    # -- actions ------------------------------------------------------------------------

    @action()
    def layout(self, params: dict[str, Any]) -> dict[str, Any]:
        """``pages``, ``opens``, ``kinds`` : ce que l'interface sait montrer, ouvrir et exécuter.

        Une liste absente vient d'une extension restée chargée d'une version antérieure : seul
        ce qu'elle connaissait lui est proposé."""
        def known(name: str, legacy: set[str]) -> set[str]:
            given = params.get(name)
            return set(given) if isinstance(given, (list, tuple)) else legacy

        pages, opens, kinds = known("pages", LEGACY_PAGES), known("opens", LEGACY_OPENS), known("kinds", LEGACY_KINDS)
        items = [
            item for item in CATALOG
            if self._available(item) and item.kind in kinds
            and (item.kind != "page" or item.target in pages) and (item.kind != "open" or item.target in opens)
        ]
        ids = {item.id for item in items}
        settings = self.ctx.settings
        return {
            "items": [self._describe(item) for item in items],
            **{zone: [i for i in clean_zone(zone, settings[zone]) if i in ids] for zone in ZONES},
            "panel": [item.id for item in items if PANEL in item.places],
            "tools": [item.id for item in items if TOOL in item.places],
            "sliders": list(SLIDERS) if settings["sliders"] else [],
            "media": bool(settings["media"]) and self.ctx.is_module_running("media"),
            "scale": settings["scale"] / 100,
            "trigger": settings["trigger"],
        }

    @action()
    def place(self, params: dict[str, Any]) -> dict[str, Any]:
        """Met ``id`` dans ``zone`` à la position ``index`` (à la fin par défaut).

        Un bouton n'est qu'à un seul endroit autour de l'îlot : il est déplacé.
        """
        item_id, zone = str(params.get("id", "")), str(params.get("zone", ""))
        if zone not in ZONES or item_id not in BY_ID:
            raise ActionError("Élément ou zone inconnu")
        accepted, limit = ZONES[zone]
        if accepted not in BY_ID[item_id].places:
            raise ActionError(f"« {BY_ID[item_id].label} » ne va pas ici")
        current = clean_zone(zone, self.ctx.setting(zone))
        if item_id not in current and len(current) >= limit:
            raise ActionError("Plus de place ici")
        index = params.get("index")
        current = [i for i in current if i != item_id]
        position = len(current) if not isinstance(index, (int, float)) else max(0, min(len(current), int(index)))
        current.insert(position, item_id)
        if zone != "tiles":
            for other in ("left", "right", "bottom"):
                kept = clean_zone(other, self.ctx.setting(other))
                if other != zone and item_id in kept:
                    self.ctx.set_setting(other, [i for i in kept if i != item_id])
        self.ctx.set_setting(zone, current)
        return self.layout(params)

    @action()
    def remove(self, params: dict[str, Any]) -> dict[str, Any]:
        zone = str(params.get("zone", ""))
        if zone not in ZONES:
            raise ActionError("Zone inconnue")
        self.ctx.set_setting(zone, [i for i in clean_zone(zone, self.ctx.setting(zone)) if i != params.get("id")])
        return self.layout(params)

    @action()
    def reset(self, params: dict[str, Any]) -> dict[str, Any]:
        for zone in ZONES:
            self.ctx.set_setting(zone, list(self.ctx.info.setting(zone).default))
        return self.layout(params)

    # -- interne ------------------------------------------------------------------------

    def _available(self, item: Item) -> bool:
        if item.id in GNOME_ONLY and str(self.ctx.env.family) != "gnome":
            return False
        return not item.modules or any(self.ctx.is_module_running(module) for module in item.modules)

    def _describe(self, item: Item) -> dict[str, Any]:
        return {
            "id": item.id, "label": item.label, "icon": item.icon, "kind": item.kind, "target": item.target,
            "places": sorted(item.places), "shortcut": self.ctx.shortcut_label(item.shortcut),
        }
