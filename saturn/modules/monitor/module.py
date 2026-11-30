from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

from saturn.module import Module, action

#: Écart minimal entre deux mesures pour que les débits aient un sens.
MIN_INTERVAL = 0.2
MAX_INTERVAL = 30.0


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def parse_cpu(text: str) -> tuple[int, int]:
    """(occupé, total) cumulés depuis le démarrage."""
    fields = [int(x) for x in text.split("\n", 1)[0].split()[1:9]]
    total = sum(fields)
    return total - fields[3] - fields[4], total


def parse_meminfo(text: str) -> tuple[int, int]:
    """(utilisé, total) en octets."""
    values = {k: int(v.split()[0]) * 1024 for k, _, v in (line.partition(":") for line in text.splitlines()) if v}
    total = values.get("MemTotal", 0)
    return total - values.get("MemAvailable", 0), total


class MonitorModule(Module):
    """Aucune tâche de fond : chaque ``sample`` compare à la mesure précédente."""

    root = Path("/")  # remplaçable dans les tests

    async def start(self) -> None:
        self._last: dict[str, Any] | None = None

    @action()
    async def sample(self, _params: dict[str, Any]) -> dict[str, Any]:
        last = self._last
        if last is None or time.monotonic() - last["time"] > MAX_INTERVAL:
            last = self._counters()
            await asyncio.sleep(MIN_INTERVAL)
        elif time.monotonic() - last["time"] < MIN_INTERVAL:
            await asyncio.sleep(MIN_INTERVAL)
        now = self._counters()
        self._last = now
        elapsed = max(now["time"] - last["time"], 0.001)
        busy, total = (n - o for n, o in zip(now["cpu"], last["cpu"], strict=True))
        used, memory = parse_meminfo(_read(self.root / "proc/meminfo"))
        result: dict[str, Any] = {
            "cpu": max(0.0, min(1.0, busy / total)) if total > 0 else 0.0,
            "memory": used / memory if memory else 0.0,
            "memory_used": float(used),
            "memory_total": float(memory),
            "down": max(0.0, (now["net"][0] - last["net"][0]) / elapsed),
            "up": max(0.0, (now["net"][1] - last["net"][1]) / elapsed),
        }
        return result | self._disk() | self._gpu() | self._battery()

    # -- mesures --------------------------------------------------------------------------

    def _counters(self) -> dict[str, Any]:
        return {
            "time": time.monotonic(),
            "cpu": parse_cpu(_read(self.root / "proc/stat") or "cpu 0 0 0 0 0 0 0 0"),
            "net": self._network(),
        }

    def _network(self) -> tuple[int, int]:
        """Octets reçus / envoyés, cartes physiques seulement (ni lo, ni ponts, ni VPN en double)."""
        down = up = 0
        for card in (self.root / "sys/class/net").glob("*"):
            if (card / "device").exists():
                down += int(_read(card / "statistics/rx_bytes") or 0)
                up += int(_read(card / "statistics/tx_bytes") or 0)
        return down, up

    def _disk(self) -> dict[str, Any]:
        try:
            stat = os.statvfs(Path.home())
        except OSError:
            return {}
        total, free = stat.f_blocks * stat.f_frsize, stat.f_bavail * stat.f_frsize
        return {"disk_free": float(free), "disk_total": float(total)} if total else {}

    def _gpu(self) -> dict[str, Any]:
        loads = []
        for path in (self.root / "sys/class/drm").glob("card*/device/gpu_busy_percent"):
            text = _read(path)
            if text.isdigit():
                loads.append(int(text) / 100)
        return {"gpu": max(loads)} if loads else {}

    def _battery(self) -> dict[str, Any]:
        for supply in sorted((self.root / "sys/class/power_supply").glob("*")):
            # « Device » : souris, casque… pas la batterie de l'ordinateur.
            if _read(supply / "type") != "Battery" or _read(supply / "scope") == "Device":
                continue
            capacity = _read(supply / "capacity")
            if not capacity.isdigit():
                continue
            result: dict[str, Any] = {
                "battery": int(capacity) / 100,
                "charging": _read(supply / "status") == "Charging",
                "plugged": _read(supply / "status") != "Discharging",
            }
            watts = self._watts(supply)
            if watts > 0:
                result["power"] = watts
            return result
        return {}

    def _watts(self, supply: Path) -> float:
        power = _read(supply / "power_now").lstrip("-")
        if power.isdigit() and int(power):
            return int(power) / 1e6
        current, voltage = _read(supply / "current_now").lstrip("-"), _read(supply / "voltage_now")
        if current.isdigit() and voltage.isdigit():
            return int(current) * int(voltage) / 1e12
        return 0.0
