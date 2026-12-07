"""Lecture des écrans branchés et de ddcutil : fonctions pures, testées sur des sorties réelles."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

BUILTIN = re.compile(r"^(eDP|LVDS|DSI)", re.IGNORECASE)


@dataclass
class Monitor:
    connector: str
    vendor: str = ""
    product: str = ""
    serial: str = ""
    label: str = ""
    builtin: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        """Stable d'un branchement à l'autre quand l'écran donne son numéro de série."""
        serial = self.serial if self.serial.strip("0x") else ""
        parts = [p for p in (self.vendor, self.product, serial) if p]
        return ":".join(parts) if len(parts) >= 2 else self.connector


@dataclass
class DdcDisplay:
    bus: int
    connector: str = ""
    vendor: str = ""
    model: str = ""
    serial: str = ""


def parse_mutter(state: tuple) -> list[Monitor]:
    """Réponse de ``org.gnome.Mutter.DisplayConfig.GetCurrentState`` (déballée)."""
    _serial, monitors, logical, _props = state
    shown = {spec[0] for lm in logical for spec in lm[5]}
    found = []
    for (connector, vendor, product, serial), _modes, props in monitors:
        if shown and connector not in shown:
            continue  # branché mais éteint
        found.append(Monitor(connector, vendor, product, serial, str(props.get("display-name", "")),
                             bool(props.get("is-builtin", BUILTIN.match(connector)))))
    return found


def parse_xrandr(text: str) -> list[Monitor]:
    found = []
    for line in text.splitlines():
        match = re.match(r"^(\S+) connected(?: primary)? (\d+)x(\d+)\+", line)
        if match:
            found.append(Monitor(match.group(1), builtin=bool(BUILTIN.match(match.group(1)))))
    return found


def parse_wlr_randr(text: str) -> list[Monitor]:
    try:
        outputs = json.loads(text)
    except ValueError:
        return []
    return [Monitor(o.get("name", ""), o.get("make", "") or "", o.get("model", "") or "", o.get("serial", "") or "",
                    o.get("description", "") or "", bool(BUILTIN.match(o.get("name", ""))))
            for o in outputs if isinstance(o, dict) and o.get("enabled", True) and o.get("name")]


def parse_kscreen(text: str) -> list[Monitor]:
    try:
        outputs = json.loads(text).get("outputs", [])
    except (ValueError, AttributeError):
        return []
    return [Monitor(o.get("name", ""), builtin=o.get("type") == 7 or bool(BUILTIN.match(o.get("name", ""))))
            for o in outputs if isinstance(o, dict) and o.get("connected") and o.get("enabled") and o.get("name")]


def parse_ddc_detect(text: str) -> list[DdcDisplay]:
    """``ddcutil detect --brief`` (versions 1 et 2) ; les écrans invalides sont ignorés."""
    found: list[DdcDisplay] = []
    current: DdcDisplay | None = None
    for line in text.splitlines():
        if re.match(r"^Display \d+", line):
            current = None
            found.append(current := DdcDisplay(-1))
        elif re.match(r"^\S", line):
            current = None  # « Invalid display », « Phantom display »…
        elif current is not None:
            key, _, value = line.strip().partition(":")
            value = value.strip()
            if key == "I2C bus" and (bus := re.search(r"i2c-(\d+)", value)):
                current.bus = int(bus.group(1))
            elif key.replace("_", " ") == "DRM connector":
                current.connector = re.sub(r"^card\d+-", "", value)
            elif key == "Monitor":
                vendor, _, rest = value.partition(":")
                model, _, serial = rest.partition(":")
                current.vendor, current.model, current.serial = vendor.strip(), model.strip(), serial.strip()
    return [d for d in found if d.bus >= 0]


def parse_vcp(text: str) -> tuple[int, int] | None:
    """``ddcutil getvcp 10 --brief`` : « VCP 10 C 50 100 » → (50, 100)."""
    match = re.search(r"VCP 10 C (\d+) (\d+)", text)
    if not match or int(match.group(2)) <= 0:
        return None
    return int(match.group(1)), int(match.group(2))


def match_ddc(monitor: Monitor, displays: list[DdcDisplay]) -> DdcDisplay | None:
    """Par le connecteur, sinon par le fabricant et le numéro de série (les noms de sorties X11 diffèrent)."""
    for display in displays:
        if display.connector and display.connector == monitor.connector:
            return display
    for display in displays:
        if monitor.vendor and display.vendor == monitor.vendor and (
                (display.serial and display.serial == monitor.serial) or display.model == monitor.product):
            return display
    return None
