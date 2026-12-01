from __future__ import annotations

from typing import Any

from saturn.module import Module, action


class WindowsModule(Module):
    """Réglages seulement : placer les fenêtres est le travail de l'extension GNOME."""

    async def start(self) -> None:
        if str(self.ctx.env.family) != "gnome":
            self.ctx.set_notice("Sous GNOME seulement : ailleurs, le bureau ne laisse pas déplacer les fenêtres des autres.")

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        settings = self.ctx.settings
        return {"gap": settings["gap"], "cycle": settings["cycle"], "drag": settings["drag"], "all_workspaces": settings["all_workspaces"]}

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})
