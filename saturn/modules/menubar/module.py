from __future__ import annotations

from typing import Any

from saturn.module import Module, action

#: Ce que la barre sait montrer, et le module qui le donne.
ITEMS = {
    "cpu": "monitor", "memory": "monitor", "network": "monitor", "battery": "monitor",
    "timer": "timer", "agents": "agents",
}


class MenubarModule(Module):
    """Choix des valeurs ; l'extension GNOME les affiche et les mesure."""

    async def start(self) -> None:
        if str(self.ctx.env.family) != "gnome":
            self.ctx.set_notice("Visible seulement sous GNOME : ce bureau n'a pas de barre que Saturn puisse remplir.")

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})

    @action()
    def layout(self, _params: dict[str, Any]) -> dict[str, Any]:
        settings = self.ctx.settings
        return {
            "items": [item for item, module in ITEMS.items() if settings[item] and self.ctx.is_module_running(module)],
            "interval": settings["interval"],
        }
