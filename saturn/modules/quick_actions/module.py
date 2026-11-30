from __future__ import annotations

import asyncio
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.desktop import Family
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.clipboard_clear.watchers import LOGIN, SESSION, session_path
from saturn.modules.quick_actions import disks, trash
from saturn.modules.quick_actions.toggles import TOGGLES, Toggle


class QuickActionsModule(Module):
    """Raccourcis du bureau. ``list`` dit ce qui est possible ici, ``run`` l'exécute."""

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._busy: set[str] = set()
        self._notified: asyncio.TimerHandle | None = None
        self._toggles: dict[str, Toggle] = {
            cls.id: cls(self.ctx.env, self._changed) for cls in TOGGLES
        }

    async def stop(self) -> None:
        if self._notified is not None:
            self._notified.cancel()
        for toggle in self._toggles.values():
            try:
                await toggle.close()
            except Exception as exc:
                self.ctx.log.debug("%s : %s", toggle.id, exc)

    # -- actions ------------------------------------------------------------------------

    @action("list")
    async def list_actions(self, _params: dict[str, Any]) -> dict[str, Any]:
        items = []
        for toggle in self._toggles.values():
            if not toggle.available:
                continue
            try:
                state = await toggle.get()
            except Exception as exc:
                self.ctx.log.debug("%s : %s", toggle.id, exc)
                continue
            items.append({"id": toggle.id, "label": toggle.label, "kind": "toggle", "active": state, "count": 0})
        items.append({"id": "lock", "label": "Verrouiller", "kind": "run", "active": False, "count": 0})
        dirs = await asyncio.to_thread(trash.trash_dirs)
        items.append({
            "id": "trash", "label": "Vider la corbeille", "kind": "danger", "active": False,
            "count": await asyncio.to_thread(trash.count, dirs),
        })
        try:
            found = await disks.list_disks()
        except GLib.Error as exc:
            self.ctx.log.debug("UDisks2 : %s", exc.message)
        else:
            items.append({"id": "eject", "label": "Éjecter les disques", "kind": "run", "active": False,
                          "count": len(found), "detail": ", ".join(d.label for d in found)})
        return {"actions": items}

    @action()
    async def run(self, params: dict[str, Any]) -> dict[str, Any]:
        """``id`` ; pour une bascule, ``value`` (sinon on inverse) ; ``confirm`` pour la corbeille."""
        action_id = str(params.get("id", ""))
        if action_id in self._busy:
            raise ActionError("Déjà en cours")
        self._busy.add(action_id)
        try:
            result = await self._dispatch(action_id, params)
        except GLib.Error as exc:
            Gio.DBusError.strip_remote_error(exc)
            raise ActionError(exc.message) from exc
        except (OSError, RuntimeError, TimeoutError) as exc:
            raise ActionError(str(exc)) from exc
        finally:
            self._busy.discard(action_id)
        self._changed()
        return result

    async def _dispatch(self, action_id: str, params: dict[str, Any]) -> dict[str, Any]:
        toggle = self._toggles.get(action_id)
        if toggle is not None:
            if not toggle.available:
                raise ActionError(f"« {toggle.label} » n'est pas possible sur ce bureau")
            value = params["value"] if isinstance(params.get("value"), bool) else not await toggle.get()
            await toggle.set(value)
            return {"active": value, "message": ""}
        match action_id:
            case "lock":
                await self._lock()
                return {"message": ""}
            case "trash":
                return await self._empty_trash(params)
            case "eject":
                return await self._eject()
        raise ActionError(f"Raccourci inconnu : {action_id!r}")

    # -- verrouillage, corbeille, disques --------------------------------------------------

    async def _lock(self) -> None:
        session = await dbus_async.get_bus(Gio.BusType.SESSION)
        services = [("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver")]
        if self.ctx.env.family is Family.GNOME:
            services.insert(0, ("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver"))
        for name, path in services:
            try:
                await dbus_async.call(session, name, path, name, "Lock")
                return
            except GLib.Error as exc:
                self.ctx.log.debug("%s : %s", name, exc.message)
        # Ailleurs (swaylock, hyprlock…) : logind prévient le verrouilleur en place.
        system = await dbus_async.get_bus(Gio.BusType.SYSTEM)
        await dbus_async.call(system, LOGIN, await session_path(system), SESSION, "Lock")

    async def _empty_trash(self, params: dict[str, Any]) -> dict[str, Any]:
        if params.get("confirm") is not True:
            raise ActionError("Vider la corbeille est définitif : confirmation requise (confirm)")
        dirs = await asyncio.to_thread(trash.trash_dirs)
        removed, failed = await asyncio.to_thread(trash.empty, dirs)
        message = f"{removed} élément(s) supprimé(s)" + (f", {failed} impossible(s) à supprimer" if failed else "")
        return {"removed": removed, "failed": failed, "message": message}

    async def _eject(self) -> dict[str, Any]:
        done, errors = [], []
        for disk in await disks.list_disks():
            try:
                await disks.eject(disk)
                done.append(disk.label)
            except GLib.Error as exc:
                Gio.DBusError.strip_remote_error(exc)
                errors.append(f"{disk.label} : {exc.message}")
        if errors:
            raise ActionError("Éjection impossible — " + " ; ".join(errors))
        return {"message": f"Éjecté : {', '.join(done)}" if done else "Aucun disque amovible"}

    # -- changements ----------------------------------------------------------------------

    def _changed(self) -> None:
        """Regroupe les changements rapprochés en un seul évènement."""
        if self._notified is None:
            self._notified = self._loop.call_later(0.05, self._notify)

    def _notify(self) -> None:
        self._notified = None
        self.ctx.emit("changed", {})
