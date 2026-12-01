"""Lecture des capteurs du noyau (``/sys/class/hwmon``, sinon ``/sys/class/thermal``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

#: Pilotes connus : (nom affiché, rang). Le rang choisit la température « du processeur ».
CHIPS = {
    "k10temp": ("Processeur", 0), "coretemp": ("Processeur", 0), "zenpower": ("Processeur", 0),
    "cpu_thermal": ("Processeur", 0), "amdgpu": ("Puce graphique", 1), "nouveau": ("Puce graphique", 1),
    "radeon": ("Puce graphique", 1), "i915": ("Puce graphique", 1), "nvme": ("SSD", 2), "drivetemp": ("Disque", 2),
    "iwlwifi_1": ("Wi-Fi", 3), "iwlwifi": ("Wi-Fi", 3), "acpitz": ("Carte mère", 4), "thinkpad": ("ThinkPad", 4),
    "asus": ("Asus", 4), "dell_smm": ("Dell", 4), "applesmc": ("Mac", 4),
}
#: Au-delà, ce n'est plus une mesure mais un capteur absent ou en panne.
MIN, MAX = -20.0, 150.0


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _number(path: Path) -> float | None:
    try:
        return float(_read(path))
    except ValueError:
        return None


def temperatures(root: Path) -> list[dict[str, Any]]:
    """``{"id", "label", "value", "critical", "rank"}`` en degrés, le plus utile d'abord."""
    found: list[dict[str, Any]] = []
    for chip in sorted((root / "sys/class/hwmon").glob("hwmon*")):
        driver = _read(chip / "name")
        if not driver:
            continue
        name, rank = CHIPS.get(driver, CHIPS.get(driver.split("_")[0], (driver, 9)))
        for path in sorted(chip.glob("temp*_input")):
            value = _number(path)
            if value is None or not MIN < value / 1000 < MAX or value == 0:
                continue
            base = path.name.removesuffix("_input")
            label = _read(chip / f"{base}_label")
            critical = _number(chip / f"{base}_crit")
            found.append({
                "id": f"{driver}/{chip.name}/{base}", "chip": name, "part": label, "value": value / 1000, "rank": rank,
                "critical": critical / 1000 if critical is not None and 40 < critical / 1000 < MAX else 0.0,
            })
    if not found:
        for zone in sorted((root / "sys/class/thermal").glob("thermal_zone*")):
            value = _number(zone / "temp")
            if value is not None and MIN < value / 1000 < MAX and value != 0:
                name, rank = CHIPS.get(_read(zone / "type"), (_read(zone / "type"), 9))
                found.append({"id": zone.name, "chip": name, "part": "", "value": value / 1000, "rank": rank, "critical": 0.0})
    return _simplify(found)


def _simplify(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par puce : « Tctl », « Package » ou « Composite » résument ses autres sondes."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in found:
        groups.setdefault(entry["id"].rpartition("/")[0] or entry["id"], []).append(entry)
    lines = []
    for entries in groups.values():
        summary = next((e for e in entries if e["part"].lower().startswith(("tctl", "tdie", "package", "composite", "edge"))), None)
        best = summary or max(entries, key=lambda e: e["value"])
        lines.append({"id": best["id"], "label": best["chip"], "value": best["value"], "critical": best["critical"], "rank": best["rank"]})
    names = [line["label"] for line in lines]
    seen: dict[str, int] = {}
    for line in lines:
        if names.count(line["label"]) > 1:  # deux SSD : « SSD 1 », « SSD 2 »
            seen[line["label"]] = seen.get(line["label"], 0) + 1
            line["label"] = f"{line['label']} {seen[line['label']]}"
    return sorted(lines, key=lambda line: (line["rank"], line["label"]))


def fans(root: Path) -> list[dict[str, Any]]:
    found = []
    for chip in sorted((root / "sys/class/hwmon").glob("hwmon*")):
        for path in sorted(chip.glob("fan*_input")):
            value = _number(path)
            if value is None or not 0 <= value < 30000:
                continue
            base = path.name.removesuffix("_input")
            found.append({"id": f"{chip.name}/{base}", "label": _read(chip / f"{base}_label"), "rpm": value})
    for number, fan in enumerate(found, 1):
        fan["label"] = fan["label"] or ("Ventilateur" if len(found) == 1 else f"Ventilateur {number}")
    return found


def cpu_temperature(root: Path) -> float | None:
    """Processeur, sinon la carte mère. Ni SSD ni Wi-Fi : leurs limites sont autres."""
    values = [t for t in temperatures(root) if t["rank"] in {0, 4}]
    return values[0]["value"] if values else None
