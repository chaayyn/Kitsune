"""Profils de départ, export et import des réglages.

Un profil choisit les fonctions actives parmi celles qui sont actives par défaut. Les fonctions
qui changent un comportement habituel (désactivées par défaut) ne sont jamais touchées par un
profil : elles restent comme l'utilisateur les a laissées.

L'export est un fichier JSON lisible, à garder dans ses dotfiles : l'état de chaque fonction et
les seuls réglages modifiés. L'import est d'abord simulé (``apply=False``) pour montrer ce qui
changera, puis appliqué.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from saturn.errors import InvalidSettingError, SaturnError

if TYPE_CHECKING:
    from saturn.manager import ModuleManager

FORMAT = "saturn-settings"
VERSION = 1
#: Garde-fou : un fichier de réglages n'a aucune raison d'être plus gros.
MAX_BYTES = 1_000_000

_BASE = ("island", "menubar", "command_bar", "monitor", "audio", "media", "brightness", "quick_actions",
         "keep_awake", "timer", "calendar")


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    description: str
    modules: frozenset[str]


PRESETS = (
    Preset("essential", "Essentiel", "Le menu, l'îlot, le son, l'écran et la barre de commande. Le reste est éteint.",
           frozenset(_BASE)),
    Preset("developer", "Développement",
           "L'essentiel, plus les agents IA, les ports, les notes, les extraits, le collage en texte brut, "
           "les fenêtres et la capture.",
           frozenset(_BASE + ("agents", "ports", "network", "sensors", "scratchpad", "snippets", "paste_plain",
                              "clean_url", "windows", "quit_apps", "shelf", "capture"))),
    Preset("creative", "Création",
           "L'essentiel, plus la capture et son éditeur, l'enregistrement d'écran, les outils médias, la pipette, "
           "le miroir caméra et l'étagère.",
           frozenset(_BASE + ("capture", "recorder", "media_tools", "color_picker", "camera", "shelf", "windows"))),
    Preset("everything", "Tout", "Toutes les fonctions actives par défaut.", frozenset()),
)


class ProfileError(SaturnError):
    dbus_name = "org.saturn.Error.InvalidArgs"


def presets(manager: ModuleManager) -> list[dict[str, Any]]:
    return [{"id": p.id, "name": p.name, "description": p.description,
             "modules": sorted(_preset_modules(manager, p))} for p in PRESETS]


def _preset_modules(manager: ModuleManager, preset: Preset) -> set[str]:
    usual = {mid for mid, info in manager.registry.infos.items() if info.default_enabled}
    return usual if not preset.modules else usual & preset.modules


async def apply_preset(manager: ModuleManager, preset_id: str, *, apply: bool) -> dict[str, Any]:
    preset = next((p for p in PRESETS if p.id == preset_id), None)
    if preset is None:
        raise ProfileError(f"Profil inconnu : {preset_id}")
    wanted = _preset_modules(manager, preset)
    target = {mid: mid in wanted for mid, info in manager.registry.infos.items() if info.default_enabled}
    return await _switch(manager, target, {}, [], apply=apply)


# -- export / import -------------------------------------------------------------------------


def export_settings(manager: ModuleManager) -> str:
    modules: dict[str, Any] = {}
    for module_id, info in sorted(manager.registry.infos.items()):
        entry: dict[str, Any] = {"enabled": manager.is_enabled(module_id)}
        stored = manager.config.module_settings(module_id)
        values = manager.settings(module_id)
        custom = {s.key: values[s.key] for s in info.settings if s.key in stored}
        if custom:
            entry["settings"] = custom
        modules[module_id] = entry
    return json.dumps({"format": FORMAT, "version": VERSION, "modules": modules}, indent=2, ensure_ascii=False,
                      sort_keys=True) + "\n"


def _parse(text: str) -> dict[str, Any]:
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise ProfileError("Fichier trop gros pour des réglages")
    try:
        raw = json.loads(text)
    except ValueError as exc:
        raise ProfileError("Ce fichier n'est pas du JSON valide") from exc
    if not isinstance(raw, dict) or raw.get("format") != FORMAT or not isinstance(raw.get("modules"), dict):
        raise ProfileError("Ce fichier n'est pas un export de réglages Saturn")
    if not isinstance(raw.get("version"), int) or raw["version"] > VERSION:
        raise ProfileError("Export fait par une version plus récente de Saturn")
    return raw["modules"]


async def import_settings(manager: ModuleManager, text: str, *, apply: bool) -> dict[str, Any]:
    modules = _parse(text)
    target: dict[str, bool] = {}
    values: dict[tuple[str, str], Any] = {}
    skipped: list[str] = []
    for module_id, entry in modules.items():
        info = manager.registry.infos.get(module_id) if isinstance(module_id, str) else None
        if info is None or not isinstance(entry, dict):
            skipped.append(f"{module_id} : fonction inconnue")
            continue
        if isinstance(entry.get("enabled"), bool):
            target[module_id] = entry["enabled"]
        settings = entry.get("settings", {})
        if not isinstance(settings, dict):
            skipped.append(f"{info.name} : réglages illisibles")
            continue
        for key, value in settings.items():
            setting = next((s for s in info.settings if s.key == key), None)
            if setting is None:
                skipped.append(f"{info.name} : réglage inconnu « {key} »")
                continue
            try:
                checked = setting.validate(value)
            except InvalidSettingError:
                skipped.append(f"{info.name} : valeur refusée pour « {setting.label} »")
                continue
            if manager.settings(module_id)[key] != checked:
                values[(module_id, key)] = checked
    return await _switch(manager, target, values, skipped, apply=apply)


async def _switch(manager: ModuleManager, target: dict[str, bool], values: dict[tuple[str, str], Any],
                  skipped: list[str], *, apply: bool) -> dict[str, Any]:
    enable, disable = [], []
    for module_id, enabled in sorted(target.items()):
        if enabled == manager.is_enabled(module_id):
            continue
        state = manager.state(module_id)
        if enabled and state.missing:
            skipped.append(f"{state.info.name} : il manque " + ", ".join(state.missing))
            continue
        (enable if enabled else disable).append(module_id)
    if apply:
        for (module_id, key), value in values.items():
            manager.set_setting(module_id, key, value)
        for module_id in disable:
            await manager.set_enabled(module_id, False)
        for module_id in enable:
            await manager.set_enabled(module_id, True)
    name = lambda mid: manager.registry.info(mid).name  # noqa: E731
    return {"enable": [name(m) for m in enable], "disable": [name(m) for m in disable],
            "settings": len(values), "skipped": skipped, "applied": apply,
            "changes": len(enable) + len(disable) + len(values)}
