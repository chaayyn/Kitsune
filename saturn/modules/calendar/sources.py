"""D'où viennent les évènements : evolution-data-server, sinon des fichiers .ics.

Rien n'est jamais écrit. ``org.gnome.Shell.CalendarServer`` n'est pas utilisé : il n'a
qu'une période pour tout le monde, et la changer viderait l'agenda de GNOME Shell.
"""

from __future__ import annotations

import asyncio
import configparser
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async

log = logging.getLogger(__name__)

EDS = "org.gnome.evolution.dataserver"
#: Un agenda en ligne qui ne répond pas ne doit pas retenir les autres.
OPEN_TIMEOUT_MS = 8000
MAX_FILE = 20 * 1024 * 1024
MAX_FILES = 3000


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")


def known_paths() -> list[Path]:
    """Agendas locaux des applications courantes."""
    data = _data_home()
    return [
        data / "evolution/calendar", data / "korganizer/std.ics", data / "orage/orage_appt.ics",
        data / "orage/orage.ics", data / "vdirsyncer", data / "calendars", Path.home() / ".calendars",
    ]


def read_files(paths: list[Path]) -> list[dict[str, Any]]:
    """``{"name", "color", "texts"}`` par dossier ou fichier."""
    groups: dict[Path, list[str]] = {}
    count = 0
    for path in paths:
        files = [path] if path.is_file() else sorted(path.rglob("*.ics")) if path.is_dir() else []
        for file in files:
            count += 1
            if count > MAX_FILES:
                log.warning("Plus de %d fichiers .ics : les suivants sont ignorés", MAX_FILES)
                break
            try:
                if file.stat().st_size <= MAX_FILE:
                    key = file if path.is_file() else file.parent
                    groups.setdefault(key, []).append(file.read_text(encoding="utf-8", errors="replace"))
            except OSError as exc:
                log.debug("%s : %s", file, exc)
    return [{"name": key.stem, "color": _folder_color(key), "texts": texts} for key, texts in groups.items()]


def _folder_color(path: Path) -> str:
    try:  # convention de vdirsyncer
        return clean_color((path / "color").read_text(encoding="utf-8").strip())
    except OSError:
        return ""


def clean_color(value: str) -> str:
    return value[:7] if re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?", value) else ""


def describe_source(data: str) -> dict[str, str] | None:
    """Agenda visible décrit par un fichier de source d'evolution, sinon ``None``."""
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        parser.read_string(data)
    except configparser.Error:
        return None
    if not parser.has_section("Calendar"):
        return None
    if parser.get("Data Source", "Enabled", fallback="true") != "true":
        return None
    if parser.get("Calendar", "Enabled", fallback="true") != "true":
        return None
    if parser.get("Calendar", "Selected", fallback="true") != "true":
        return None
    return {
        "name": parser.get("Data Source", "DisplayName", fallback=""),
        "color": clean_color(parser.get("Calendar", "Color", fallback="")),
    }


async def eds_names(bus: Gio.DBusConnection) -> tuple[str, str] | None:
    """Noms de bus des sources et des agendas (leur numéro change d'une version à l'autre)."""
    reply = await dbus_async.call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                  "ListActivatableNames")
    names = reply.unpack()[0]
    found = []
    for kind in ("Sources", "Calendar"):
        match = [n for n in names if re.fullmatch(rf"{re.escape(EDS)}\.{kind}\d+", n)]
        if not match:
            return None
        found.append(max(match, key=lambda n: int(re.sub(r"\D", "", n))))
    return found[0], found[1]


async def read_eds(bus: Gio.DBusConnection, since: datetime, until: datetime) -> list[dict[str, Any]] | None:
    """Agendas d'evolution-data-server, ou ``None`` s'il n'est pas là."""
    names = await eds_names(bus)
    if names is None:
        return None
    sources_name, factory = names
    reply = await dbus_async.call(bus, sources_name, "/org/gnome/evolution/dataserver/SourceManager",
                                  "org.freedesktop.DBus.ObjectManager", "GetManagedObjects",
                                  auto_start=True, timeout_ms=OPEN_TIMEOUT_MS)
    wanted = []
    for interfaces in reply.unpack()[0].values():
        source = interfaces.get(f"{EDS}.Source", {})
        described = describe_source(str(source.get("Data", "")))
        if described and source.get("UID"):
            wanted.append((str(source["UID"]), described))

    def moment(value: datetime) -> str:
        return f'(make-time "{value.astimezone(UTC):%Y%m%dT%H%M%SZ}")'

    query = f"(occur-in-time-range? {moment(since)} {moment(until)})"

    async def one(uid: str, described: dict[str, str]) -> dict[str, Any] | None:
        try:
            opened = await dbus_async.call(
                bus, factory, "/org/gnome/evolution/dataserver/CalendarFactory", f"{EDS}.CalendarFactory",
                "OpenCalendar", GLib.Variant("(s)", (uid,)), auto_start=True, timeout_ms=OPEN_TIMEOUT_MS)
            path, name = opened.unpack()
            await dbus_async.call(bus, name, path, f"{EDS}.Calendar", "Open", timeout_ms=OPEN_TIMEOUT_MS)
            objects = await dbus_async.call(bus, name, path, f"{EDS}.Calendar", "GetObjectList",
                                            GLib.Variant("(s)", (query,)), timeout_ms=OPEN_TIMEOUT_MS)
            return {**described, "texts": ["\n".join(objects.unpack()[0])]}
        except GLib.Error as exc:
            log.debug("Agenda %s : %s", described["name"], exc.message)
            return None

    results = await asyncio.gather(*(one(uid, described) for uid, described in wanted))
    return [result for result in results if result]
