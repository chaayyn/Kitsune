from __future__ import annotations

from typing import Any

from saturn.module import Module, action


class QuitAppsModule(Module):
    """Réglages seulement : lister et fermer les applis est le travail de l'extension GNOME."""

    async def start(self) -> None:
        if str(self.ctx.env.family) != "gnome":
            self.ctx.set_notice("Sous GNOME seulement : ailleurs, le bureau ne donne pas la liste des applis ouvertes.")

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"keep": list(self.ctx.setting("keep"))}

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})
