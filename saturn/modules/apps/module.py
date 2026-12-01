from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path
from typing import Any

from gi.repository import Gio

from saturn import terminal
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.apps import sources

#: Au-delà de ce nombre, retirer une appli emporte sans doute une partie du bureau.
MANY = 12


class AppsModule(Module):
    async def start(self) -> None:
        self._lock = asyncio.Lock()

    # -- lecture --------------------------------------------------------------------------

    @action()
    async def updates(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Mises à jour déjà connues de l'ordinateur ; aucune requête n'est envoyée."""
        apt, flatpak = await asyncio.gather(sources.apt_updates(), sources.flatpak_updates())
        groups = []
        command = await sources.apt_update_command() if apt else sources.UPDATE["apt"]
        if shutil.which("apt"):
            groups.append({"id": "apt", "name": "Système (apt)", "updates": apt, "command": " ".join(command),
                           "age": sources.apt_lists_age(Path("/"), time.time())})
        if shutil.which("flatpak"):
            groups.append({"id": "flatpak", "name": "Flatpak", "updates": flatpak, "command": " ".join(sources.UPDATE["flatpak"]), "age": -1.0})
        return {"groups": groups, "total": len(apt) + len(flatpak), "terminal": terminal.find() is not None}

    @action("list")
    async def list_apps(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Applications du menu, avec ce qui les a installées."""
        async with self._lock:
            apps = await asyncio.to_thread(self._desktop_apps)
            paths = [app["path"] for app in apps if app["source"] == "apt"]
            owners = await sources.dpkg_owners(paths)
            for app in apps:
                if app["source"] == "apt":
                    app["package"] = owners.get(app["path"], "")
            packages = sorted({app["package"] for app in apps if app["source"] == "apt" and app["package"]})
            details = await sources.dpkg_details(packages) if packages else {}
        for app in apps:
            detail = details.get(app["package"], {}) if app["source"] == "apt" else {}
            app["version"] = str(detail.get("version", ""))
            app["size"] = float(detail.get("size", 0))
            app["removable"] = bool(app["package"]) and not detail.get("protected", False) and app["source"] in {"apt", "flatpak", "snap"}
        return {"apps": sorted(apps, key=lambda app: app["name"].casefold())}

    @staticmethod
    def _desktop_apps() -> list[dict[str, Any]]:
        found = []
        for app in Gio.AppInfo.get_all():
            path = app.get_filename() if hasattr(app, "get_filename") else ""
            if not path or not app.should_show():
                continue
            source, package = sources.kind_of(path)
            icon = app.get_icon()
            found.append({"id": app.get_id(), "name": app.get_display_name() or app.get_id(), "path": path, "source": source,
                          "package": package, "gicon": (icon.to_string() or "") if icon else ""})
        return found

    @action()
    async def preview(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ce que retirer l'application ferait, avant toute confirmation."""
        app = await self._find(params)
        removed = await sources.apt_removal(app["package"]) if app["source"] == "apt" else [app["package"]]
        if not removed:
            raise ActionError("apt ne sait pas retirer cette application")
        protected: list[str] = []
        if app["source"] == "apt":
            details = await sources.dpkg_details(removed)
            protected = [name for name in removed if details.get(name, {}).get("protected")]
        return {
            "id": app["id"], "name": app["name"], "source": app["source"], "package": app["package"],
            "removed": removed, "protected": protected, "many": len(removed) > MANY,
            "command": " ".join(sources.commands(app["source"], app["package"])),
        }

    # -- opérations : toujours confirmées, toujours dans un terminal -----------------------------

    @action()
    async def uninstall(self, params: dict[str, Any]) -> dict[str, Any]:
        plan = await self.preview(params)
        if params.get("confirm") is not True:
            raise ActionError("Confirmation requise")
        if plan["protected"]:
            raise ActionError(f"Refusé : cela retirerait {', '.join(plan['protected'][:3])}, nécessaire au système")
        self._run(sources.commands(plan["source"], plan["package"]))
        return {"started": True}

    @action()
    async def update(self, params: dict[str, Any]) -> dict[str, Any]:
        source = str(params.get("source") or "")
        if source not in sources.UPDATE or shutil.which(source) is None:
            raise ActionError("« source » : apt, flatpak ou snap")
        if params.get("confirm") is not True:
            raise ActionError("Confirmation requise")
        self._run(await sources.apt_update_command() if source == "apt" else sources.UPDATE[source])
        return {"started": True}

    @action()
    def refresh(self, params: dict[str, Any]) -> dict[str, Any]:
        """Actualise les listes d'apt : c'est la seule opération qui va sur Internet."""
        if params.get("confirm") is not True:
            raise ActionError("Confirmation requise")
        self._run(sources.REFRESH)
        return {"started": True}

    def _run(self, command: list[str]) -> None:
        if not terminal.run(command):
            raise ActionError("Aucun terminal trouvé. Commande : " + " ".join(command))

    async def _find(self, params: dict[str, Any]) -> dict[str, Any]:
        apps = (await self.list_apps({}))["apps"]
        app = next((app for app in apps if app["id"] == params.get("id")), None)
        if app is None:
            raise ActionError("Application introuvable")
        if not app["removable"] or not sources.NAME.match(app["package"]):
            raise ActionError("Cette application ne se désinstalle pas d'ici")
        return app
