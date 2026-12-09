"""Réglages système changés par Saturn, et rendus tels qu'ils étaient.

Avant le premier changement d'un réglage, sa valeur d'origine est écrite sur disque : elle revient quand
l'utilisateur repasse sur « Système », désactive la fonction ou quitte Saturn, et même au démarrage suivant
après un arrêt brutal. Si le réglage a été changé ailleurs entre-temps (Paramètres de GNOME…), on garde
le choix de l'utilisateur au lieu de remettre l'ancien.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from gi.repository import Gio, GLib

log = logging.getLogger(__name__)


class Backend(Protocol):
    """Lit et écrit des réglages par nom ; ``None`` = réglage absent sur ce bureau."""

    def names(self) -> set[str]: ...

    async def read(self, name: str) -> Any: ...

    async def write(self, name: str, value: Any) -> None: ...


class GSettingsBackend:
    """Réglages GSettings : ``{nom: (schéma, clé)}``. Un schéma absent rend le nom indisponible."""

    def __init__(self, keys: Mapping[str, tuple[str, str]]) -> None:
        source = Gio.SettingsSchemaSource.get_default()
        self._keys: dict[str, tuple[Gio.Settings, str]] = {}
        cache: dict[str, Gio.Settings] = {}
        for name, (schema_id, key) in keys.items():
            schema = source.lookup(schema_id, True) if source else None
            if schema is None or not schema.has_key(key):
                continue
            settings = cache.setdefault(schema_id, Gio.Settings.new(schema_id))
            self._keys[name] = (settings, key)

    def names(self) -> set[str]:
        return set(self._keys)

    async def read(self, name: str) -> Any:
        settings, key = self._keys[name]
        return settings.get_value(key).unpack()

    async def write(self, name: str, value: Any) -> None:
        settings, key = self._keys[name]
        kind = settings.get_value(key).get_type_string()
        if kind == "d":
            value = float(value)
        settings.set_value(key, GLib.Variant(kind, value))
        Gio.Settings.sync()


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-6
        except (TypeError, ValueError):
            return False
    return bool(a == b)


class ManagedSettings:
    """Applique les valeurs voulues et garde les valeurs d'origine dans ``saved`` (JSON)."""

    def __init__(self, saved: Path, backend: Backend) -> None:
        self.saved = saved
        self.backend = backend

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.saved.read_text())
            return {"originals": dict(data["originals"]), "written": dict(data["written"])}
        except (OSError, ValueError, KeyError, TypeError):
            return {"originals": {}, "written": {}}

    def _store(self, data: dict[str, dict[str, Any]]) -> None:
        if not data["originals"]:
            self.saved.unlink(missing_ok=True)
            return
        self.saved.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.saved.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.saved)

    def changed(self) -> dict[str, Any]:
        """Les réglages que Saturn tient en ce moment : ``{nom: valeur écrite}``."""
        return dict(self._load()["written"])

    async def apply(self, wanted: Mapping[str, Any]) -> list[str]:
        """``wanted`` : ``{nom: valeur}`` ; ``None`` ou un nom absent = rendre la valeur d'origine.

        Rend les noms que ce bureau ne sait pas régler.
        """
        data = self._load()
        available = self.backend.names()
        unsupported = []
        for name, value in wanted.items():
            if value is None:
                continue
            if name not in available:
                unsupported.append(name)
                continue
            try:
                current = await self.backend.read(name)
                if name not in data["originals"]:
                    data["originals"][name] = current
                # Le changement est noté avant l'écriture : un arrêt brutal au milieu reste réparable.
                data["written"][name] = value
                self._store(data)
                if not _same(current, value):
                    await self.backend.write(name, value)
            except Exception:  # noqa: BLE001 - un réglage refusé n'empêche pas les autres
                log.exception("Réglage %s non appliqué", name)
        for name in [n for n in data["originals"] if wanted.get(n) is None]:
            await self._restore(data, name)
        self._store(data)
        return unsupported

    async def restore(self) -> None:
        data = self._load()
        for name in list(data["originals"]):
            await self._restore(data, name)
        self._store(data)

    async def _restore(self, data: dict[str, dict[str, Any]], name: str) -> None:
        original = data["originals"].pop(name, None)
        written = data["written"].pop(name, None)
        if name not in self.backend.names():
            return
        try:
            current = await self.backend.read(name)
            if _same(current, written) and not _same(current, original):
                await self.backend.write(name, original)
        except Exception:  # noqa: BLE001
            log.exception("Réglage %s non restauré", name)
