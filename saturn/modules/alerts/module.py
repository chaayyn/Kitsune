from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.module import Module, action
from saturn.modules.monitor.module import parse_cpu, parse_meminfo
from saturn.modules.sensors import readings

PERIOD = 10.0
#: Une alerte qui dure n'est rappelée qu'après ce délai.
REMIND = 3600.0


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    #: Le seuil doit être dépassé pendant ce temps, pour ignorer les pointes.
    hold: float
    #: Il faut revenir de cet écart sous le seuil avant une nouvelle alerte.
    margin: float
    icon: str = "dialog-warning-symbolic"


RULES = {
    "cpu": Rule("cpu", "Processeur très sollicité", 60.0, 15.0),
    "temperature": Rule("temperature", "Température élevée", 20.0, 8.0),
    "memory": Rule("memory", "Mémoire presque pleine", 20.0, 5.0),
    "disk": Rule("disk", "Disque presque plein", 0.0, 2.0),
    "battery": Rule("battery", "Batterie faible", 0.0, 5.0, "battery-caution-symbolic"),
    "battery_full": Rule("battery_full", "Batterie chargée", 0.0, 5.0, "battery-full-charged-symbolic"),
}


class Trigger:
    """Dépassement tenu, puis silence jusqu'au retour à la normale."""

    def __init__(self, rule: Rule) -> None:
        self.rule = rule
        self._since: float | None = None
        self._fired: float | None = None

    @property
    def active(self) -> bool:
        return self._fired is not None

    def update(self, excess: float | None, now: float) -> bool:
        """``excess`` : écart au-dessus du seuil (négatif en dessous), ``None`` si non mesuré."""
        if excess is None or excess < -self.rule.margin:
            self._since = self._fired = None
            return False
        if excess < 0:
            self._since = None  # dans la marge : ni nouvelle alerte, ni retour à la normale
            return False
        self._since = now if self._since is None else self._since
        if now - self._since < self.rule.hold:
            return False
        if self._fired is not None and now - self._fired < REMIND:
            return False
        self._fired = now
        return True


class AlertsModule(Module):
    root = Path("/")  # remplaçable dans les tests

    async def start(self) -> None:
        self._triggers = {rule.id: Trigger(rule) for rule in RULES.values()}
        self._cpu: tuple[int, int] | None = None
        self._values: dict[str, float] = {}
        self._task = asyncio.get_running_loop().create_task(self._watch())

    async def stop(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {
            "values": {key: float(value) for key, value in self._values.items()},
            "active": sorted(key for key, trigger in self._triggers.items() if trigger.active),
        }

    @action()
    async def test(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Envoie une notification d'essai."""
        await self._notify("Alerte d'essai", "Les alertes de Saturn arrivent bien ici.", "dialog-information-symbolic")
        return {}

    async def _watch(self) -> None:
        while True:
            values = await asyncio.to_thread(self._measure)
            for rule_id, text in self._evaluate(values, time.monotonic()):
                self.ctx.emit("alert", {"id": rule_id, "text": text})
                await self._notify(RULES[rule_id].title, text, RULES[rule_id].icon)
            await asyncio.sleep(PERIOD)

    def _measure(self) -> dict[str, float]:
        settings = self.ctx.settings
        values: dict[str, float] = {}
        if settings["cpu"]:
            now = parse_cpu(_read(self.root / "proc/stat") or "cpu 0 0 0 0 0 0 0 0")
            if self._cpu is not None and now[1] > self._cpu[1]:
                values["cpu"] = 100 * (now[0] - self._cpu[0]) / (now[1] - self._cpu[1])
            self._cpu = now
        if settings["temperature"]:
            heat = readings.cpu_temperature(self.root)
            if heat is not None:
                values["temperature"] = heat
        if settings["memory"]:
            used, total = parse_meminfo(_read(self.root / "proc/meminfo"))
            if total:
                values["memory"] = 100 * used / total
        if settings["disk"]:
            try:
                stat = os.statvfs(Path.home())
                if stat.f_blocks:
                    values["disk"] = 100 * stat.f_bavail / stat.f_blocks
            except OSError:
                pass
        if settings["battery"] or settings["battery_full"]:
            values |= self._battery()
        return values

    def _battery(self) -> dict[str, float]:
        for supply in sorted((self.root / "sys/class/power_supply").glob("*")):
            if _read(supply / "type") != "Battery" or _read(supply / "scope") == "Device":
                continue
            capacity = _read(supply / "capacity")
            if capacity.isdigit():
                return {"battery": float(capacity), "plugged": float(_read(supply / "status") != "Discharging")}
        return {}

    def _evaluate(self, values: dict[str, float], now: float) -> list[tuple[str, str]]:
        self._values = values
        settings = self.ctx.settings
        plugged = bool(values.get("plugged"))

        def above(key: str) -> float | None:
            return values[key] - settings[f"{key}_limit"] if key in values else None

        excess = {
            "cpu": above("cpu"), "temperature": above("temperature"), "memory": above("memory"),
            "disk": settings["disk_limit"] - values["disk"] if "disk" in values else None,
            "battery": settings["battery_limit"] - values["battery"]
            if settings["battery"] and "battery" in values and not plugged else None,
            "battery_full": values["battery"] - settings["battery_full_limit"]
            if settings["battery_full"] and "battery" in values and plugged else None,
        }
        texts = {
            "cpu": "{:.0f} % depuis une minute", "temperature": "{:.0f} °C", "memory": "{:.0f} % utilisés",
            "disk": "Il reste {:.0f} %", "battery": "Il reste {:.0f} %", "battery_full": "{:.0f} %",
        }
        return [
            (key, texts[key].format(values["battery" if key == "battery_full" else key]))
            for key, trigger in self._triggers.items() if trigger.update(excess[key], now)
        ]

    async def _notify(self, title: str, body: str, icon: str) -> None:
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            await dbus_async.call(
                bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                "Notify", GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, icon, title, body, [], {}, -1)), auto_start=True)
        except GLib.Error as exc:
            self.ctx.log.warning("Notification impossible : %s", exc.message)
