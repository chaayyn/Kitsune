from __future__ import annotations

import asyncio
import bisect
import time
from pathlib import Path
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async
from saturn.module import Module, action
from saturn.modules.agents import pricing
from saturn.modules.agents.tools import Session, Tool, Usage, all_tools, day_start, midnight, summary, totals

POLL = 4.0
#: Périodes du tableau de bord : nombre de jours, aujourd'hui compris.
PERIODS = {"today": 1, "week": 7, "month": 30}
#: Les compteurs sont relus à la demande, et de temps en temps pendant une tâche.
SCAN = 60.0
STALE = 5.0


class AgentsModule(Module):
    home: Path | None = None  # remplaçable dans les tests

    async def start(self) -> None:
        self._tools: list[Tool] = all_tools(self.home or Path.home())
        self._sessions: dict[str, list[Session]] = {}
        self._busy_since: dict[str, float] = {}
        self._scanned = float("-inf")
        self._lock = asyncio.Lock()
        self._shown: Any = None
        self._task = asyncio.get_running_loop().create_task(self._watch())

    async def stop(self) -> None:
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})

    # -- actions ----------------------------------------------------------------------------

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        await self._scan(STALE)
        await self._poll()
        return await asyncio.to_thread(self._describe)

    # -- suivi ---------------------------------------------------------------------------------

    async def _watch(self) -> None:
        while True:
            # Codex n'annonce ses tâches que dans ses journaux : ils sont relus plus souvent.
            codex = any(tool.id == "codex" and tool.present for tool in self._tools)
            await self._scan(POLL - 0.5 if codex else SCAN if self._busy_since else 10 * SCAN)
            await self._poll()
            await asyncio.sleep(POLL)

    async def _scan(self, max_age: float) -> None:
        async with self._lock:
            loop = asyncio.get_running_loop()
            if loop.time() - self._scanned < max_age:
                return
            now = time.time()
            await asyncio.to_thread(lambda: [tool.scan(now) for tool in self._tools if tool.present])
            self._scanned = loop.time()

    async def _poll(self) -> None:
        now = time.time()
        found = await asyncio.to_thread(
            lambda: {tool.id: tool.sessions(now) for tool in self._tools if tool.present})
        first = self._shown is None
        seen = set()
        for tool in self._tools:
            for session in found.get(tool.id, []):
                key = f"{tool.id}:{session.id}"
                seen.add(key)
                if session.busy:
                    self._busy_since.setdefault(key, session.since or now)
                elif key in self._busy_since:
                    self._ended(tool, session, now - self._busy_since.pop(key))
        for key in self._busy_since.keys() - seen:
            # Codex : la session disparaît de la liste quand sa tâche finit. Claude Code :
            # la session a été fermée, il n'y a rien à annoncer.
            began = self._busy_since.pop(key)
            tool_id, _, session_id = key.partition(":")
            before = next((s for s in self._sessions.get(tool_id, []) if s.id == session_id), None)
            tool = next(t for t in self._tools if t.id == tool_id)
            if before and tool_id == "codex":
                self._ended(tool, before, now - began)
        self._sessions = found
        shown = [(tool_id, s.id, s.busy, s.waiting, s.name) for tool_id, items in found.items() for s in items]
        if shown != self._shown:
            self._shown = shown
            if not first:
                self.ctx.emit("changed", {})

    def _ended(self, tool: Tool, session: Session, seconds: float) -> None:
        label = self._label(session)
        self.ctx.emit("finished", {"tool": tool.id, "label": label, "seconds": int(seconds), "waiting": session.waiting})
        if self.ctx.setting("notify") and seconds >= self.ctx.setting("long_task") * 60:
            verb = "attend votre réponse" if session.waiting else "a terminé"
            minutes = max(1, round(seconds / 60))
            length = f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"
            task = asyncio.get_running_loop().create_task(self._notify(f"{tool.name} {verb}", f"{label}  ·  {length}"))
            task.add_done_callback(lambda done: done.cancelled() or done.exception())

    async def _notify(self, title: str, body: str) -> None:
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            await dbus_async.call(
                bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, "dialog-information-symbolic", title,
                                                 body.replace("&", "&amp;").replace("<", "&lt;"), [], {}, -1)),
                auto_start=True,
            )
        except GLib.Error as exc:
            self.ctx.log.warning("Notification impossible : %s", exc.message)

    # -- description ------------------------------------------------------------------------------

    def _label(self, session: Session) -> str:
        folder = Path(session.folder).name or "Session"
        return (session.name if self.ctx.setting("names") else "") or folder

    def _describe(self) -> dict[str, Any]:
        now = time.time()
        described = []
        everything: list[Usage] = []
        starts = {period: day_start(now, days - 1) for period, days in PERIODS.items()}
        for tool in self._tools:
            if not tool.present:
                continue
            usage = tool.usage()
            everything += usage
            limits = tool.limits(now)
            active = tool.last_active()
            sessions = sorted(self._sessions.get(tool.id, []), key=lambda s: (not s.busy, not s.waiting, -s.since))
            described.append({
                "id": tool.id, "name": tool.name,
                "sessions": [
                    {"id": s.id, "label": self._label(s), "folder": Path(s.folder).name, "busy": s.busy,
                     "waiting": s.waiting, "since": float(s.since)}
                    for s in sessions
                ],
                "busy": sum(s.busy for s in sessions),
                "five_hours": totals(usage, now - 5 * 3600),
                "today": totals(usage, midnight(now)),
                "week": totals(usage, now - 7 * 86400),
                "limits": [{"label": x.label, "percent": x.percent, "resets": x.resets, "at": x.at} for x in limits],
                "icons": list(tool.icons),
                "plan": tool.plan(),
                "last_active": active,
                # Date des chiffres affichés : la lecture des limites, sinon la dernière activité.
                "updated": max((x.at for x in limits), default=0.0) or active,
                "periods": {period: summary(usage, start) for period, start in starts.items()},
            })
        spend = {}
        for period in PERIODS:
            parts = [tool["periods"][period] for tool in described]
            spend[period] = {
                "cost": round(sum(part["cost"] for part in parts), 4),
                "tokens": sum(part["tokens"] for part in parts),
                "input": sum(part["input"] for part in parts),
                "cache": sum(part["cache"] for part in parts),
                # Outils utilisés sur la période dont les modèles ne sont pas dans la table des prix.
                "unpriced": [tool["name"] for tool in described
                             if not tool["periods"][period]["priced"] and tool["periods"][period]["messages"]],
            }
        return {
            "tools": described, "busy": sum(tool["busy"] for tool in described),
            "spend": spend, "trend": self._trend(everything, now), "prices_date": pricing.DATE,
        }

    @staticmethod
    def _trend(usage: list[Usage], now: float) -> dict[str, list[dict[str, Any]]]:
        """Histogrammes : par heure aujourd'hui, par jour sur 7 et 30 jours."""
        midnight_today = day_start(now)
        bounds = {
            "today": [midnight_today + hour * 3600 for hour in range(24)],
            "week": [day_start(now, back) for back in range(6, -1, -1)],
            "month": [day_start(now, back) for back in range(29, -1, -1)],
        }
        trend = {}
        for period, starts in bounds.items():
            bars = [{"start": start, "cost": 0.0, "tokens": 0} for start in starts]
            for item in usage:
                index = bisect.bisect_right(starts, item.at) - 1
                if index < 0:
                    continue
                bar = bars[index]
                bar["tokens"] += item.input + item.output + item.cache
                value = pricing.cost(item.model, item.input - item.write - item.write_1h, item.output, item.cache,
                                     item.write, item.write_1h)
                bar["cost"] += value or 0.0
            for bar in bars:
                bar["cost"] = round(bar["cost"], 4)
            trend[period] = bars
        return trend
