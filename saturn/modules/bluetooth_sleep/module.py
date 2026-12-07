"""Bluetooth en veille : BlueZ sur le bus système, mise en veille annoncée par systemd-logind.

Les adaptateurs éteints par Saturn sont notés sur disque : même après un arrêt brutal du démon,
ils sont rallumés au réveil suivant, et seulement eux.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async, paths
from saturn.module import Module, action
from saturn.modules.clipboard_clear.watchers import PowerWatcher

BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"


class BluetoothSleepModule(Module):
    async def start(self) -> None:
        self._saved = paths.state_dir() / "bluetooth-sleep.json"
        self._tasks: set[asyncio.Task[Any]] = set()
        self._watcher = PowerWatcher(lambda: None, self._sleeping, self._spawn, self.ctx.log,
                                     on_resume=self._resumed, why="Éteindre le Bluetooth")
        await self._watcher.start()

    async def stop(self) -> None:
        await self._watcher.stop()

    def _spawn(self, coroutine: Any) -> None:
        task = asyncio.get_running_loop().create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        try:
            adapters = await self._adapters()
        except GLib.Error:
            adapters = {}
        return {"adapters": [{"path": p, "powered": on} for p, on in adapters.items()], "switched_off": self._read()}

    # -- BlueZ -----------------------------------------------------------------------------

    async def _bus(self) -> Gio.DBusConnection:
        return await dbus_async.get_bus(Gio.BusType.SYSTEM)

    async def _adapters(self) -> dict[str, bool]:
        reply = await dbus_async.call(await self._bus(), BLUEZ, "/", "org.freedesktop.DBus.ObjectManager",
                                      "GetManagedObjects", None, "(a{oa{sa{sv}}})")
        return {str(path): bool(ifaces[ADAPTER].get("Powered", False))
                for path, ifaces in reply.unpack()[0].items() if ADAPTER in ifaces}

    async def _power(self, path: str, on: bool) -> None:
        await dbus_async.call(await self._bus(), BLUEZ, path, "org.freedesktop.DBus.Properties", "Set",
                              GLib.Variant("(ssv)", (ADAPTER, "Powered", GLib.Variant("b", on))))

    def _read(self) -> list[str]:
        try:
            return [str(p) for p in json.loads(self._saved.read_text())]
        except (OSError, ValueError, TypeError):
            return []

    async def _sleeping(self) -> None:
        try:
            adapters = await self._adapters()
        except GLib.Error as exc:
            self.ctx.log.info("BlueZ injoignable : %s", exc.message)
            return
        switched = []
        for path in [path for path, on in adapters.items() if on]:
            try:
                await self._power(path, False)
                switched.append(path)
            except GLib.Error as exc:
                self.ctx.log.warning("Bluetooth non éteint (%s) : %s", path, exc.message)
        if switched:
            self._saved.parent.mkdir(parents=True, exist_ok=True)
            self._saved.write_text(json.dumps(switched))
            self.ctx.emit("changed", {"switched_off": switched})

    async def _resumed(self) -> None:
        switched = self._read()
        for path in switched:
            try:
                await self._power(path, True)
            except GLib.Error as exc:
                self.ctx.log.warning("Bluetooth non rallumé (%s) : %s", path, exc.message)
        self._saved.unlink(missing_ok=True)
        if switched:
            self.ctx.emit("changed", {"switched_off": []})
