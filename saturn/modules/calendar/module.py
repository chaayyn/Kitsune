from __future__ import annotations

import asyncio
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.module import Module, action
from saturn.modules.calendar import ical, sources

#: Un agenda change peu : relu de temps en temps, et à l'ouverture de sa page.
REFRESH = 300.0
STALE = 20.0
MAX_EVENTS = 60


class CalendarModule(Module):
    async def start(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._calendars = 0
        self._source = ""
        self._read_at = float("-inf")
        self._lock = asyncio.Lock()
        self._task = asyncio.get_running_loop().create_task(self._watch())

    async def stop(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

    def on_setting_changed(self, key: str, value: Any) -> None:
        self._read_at = float("-inf")
        self._task.cancel()
        self._task = asyncio.get_running_loop().create_task(self._watch())

    # -- actions --------------------------------------------------------------------------

    @action()
    async def upcoming(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Évènements en cours et à venir, par ordre de début."""
        if asyncio.get_running_loop().time() - self._read_at > STALE:
            await self._read()
        now = datetime.now().timestamp()
        return {
            "events": [event for event in self._events if event["end"] > now or event["start"] >= now],
            "calendars": self._calendars, "source": self._source, "days": self.ctx.setting("days"),
        }

    @action()
    async def refresh(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._read_at = float("-inf")
        return await self.upcoming({})

    # -- lecture --------------------------------------------------------------------------

    async def _watch(self) -> None:
        while True:
            await self._read()
            await asyncio.sleep(REFRESH)

    async def _read(self) -> None:
        async with self._lock:
            loop = asyncio.get_running_loop()
            if loop.time() - self._read_at < 1.0:
                return
            since = datetime.now().astimezone()
            until = datetime.combine(since.date() + timedelta(days=self.ctx.setting("days")), time()).astimezone()
            groups: list[dict[str, Any]] | None = None
            try:
                bus = await dbus_async.get_bus(Gio.BusType.SESSION)
                groups = await sources.read_eds(bus, since, until)
            except GLib.Error as exc:
                self.ctx.log.debug("evolution-data-server : %s", exc.message)
            names = []
            if groups is not None:
                names.append("Agendas du bureau")
            paths = [Path(os.path.expanduser(entry)) for entry in self.ctx.setting("files") if entry.strip()]
            missing = [str(path) for path in paths if not path.exists()]
            self.ctx.set_notice(f"Introuvable : {', '.join(missing)}" if missing else "")
            if groups is None:
                paths = [*paths, *(path for path in sources.known_paths() if path.exists())]
            files = await asyncio.to_thread(sources.read_files, paths) if paths else []
            if files:
                names.append("Fichiers .ics")
            groups = [*(groups or []), *files]
            events = await asyncio.to_thread(self._expand, groups, since, until)
            self._read_at = loop.time()
            self._calendars, self._source = len(groups), ", ".join(names)
            if events != self._events:
                self._events = events
                self.ctx.emit("changed", {})

    @staticmethod
    def _expand(groups: list[dict[str, Any]], since: datetime, until: datetime) -> list[dict[str, Any]]:
        events = []
        for group in groups:
            parsed = [event for text in group["texts"] for event in ical.parse_events(text)]
            for occurrence in ical.occurrences(parsed, since, until):
                events.append({**occurrence, "calendar": group["name"], "color": group["color"]})
        events.sort(key=lambda event: (event["start"], not event["all_day"], event["title"]))
        return events[:MAX_EVENTS]
