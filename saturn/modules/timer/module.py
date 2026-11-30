from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any

from gi.repository import Gio, GLib

from saturn import dbus_async, paths
from saturn.errors import ActionError
from saturn.module import Module, action

MAX_SECONDS = 24 * 3600
#: Le minuteur se recale sur l'horloge murale : juste même après une mise en veille.
TICK = 20.0
MAX_LAPS = 50


def parse_presets(values: list[str]) -> list[int]:
    minutes = []
    for value in values:
        try:
            number = int(str(value).strip())
        except ValueError:
            continue
        if 1 <= number <= MAX_SECONDS // 60 and number not in minutes:
            minutes.append(number)
    return minutes[:8]


class TimerModule(Module):
    """Un minuteur et un chronomètre. Leur état survit à un redémarrage du démon."""

    async def start(self) -> None:
        self._handle: asyncio.TimerHandle | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        # Minuteur : fin prévue, ou temps restant en pause. Chronomètre : départ, ou temps écoulé.
        self._state: dict[str, Any] = {"until": 0.0, "left": 0.0, "total": 0, "label": "", "started": 0.0,
                                       "elapsed": 0.0, "laps": []}
        self._load()
        self._schedule()

    async def stop(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
        for task in list(self._tasks):
            task.cancel()

    # -- minuteur -------------------------------------------------------------------------

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        s = self._state
        return {
            "running": bool(s["until"]), "paused": bool(s["left"]), "until": float(s["until"]), "left": float(s["left"]),
            "total": int(s["total"]), "label": s["label"], "presets": parse_presets(self.ctx.setting("presets")) or [5],
            "sw_running": bool(s["started"]), "sw_started": float(s["started"]), "sw_elapsed": float(s["elapsed"]),
            "laps": [float(lap) for lap in s["laps"]],
        }

    @action("start")
    def start_timer(self, params: dict[str, Any]) -> dict[str, Any]:
        seconds = params.get("seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 1 <= seconds <= MAX_SECONDS:
            raise ActionError("« seconds » : de 1 à 86400")
        self._state.update(until=time.time() + seconds, left=0.0, total=int(seconds),
                           label=str(params.get("label") or "")[:60])
        return self._commit()

    @action()
    def pause(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self._state["until"]:
            self._state.update(left=max(0.5, self._state["until"] - time.time()), until=0.0)
        return self._commit()

    @action()
    def resume(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self._state["left"]:
            self._state.update(until=time.time() + self._state["left"], left=0.0)
        return self._commit()

    @action()
    def add(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ajoute (ou retire) des secondes au minuteur en cours."""
        seconds = params.get("seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            raise ActionError("« seconds » : nombre attendu")
        s = self._state
        if s["until"]:
            left = min(MAX_SECONDS, max(1.0, s["until"] - time.time() + seconds))
            s.update(until=time.time() + left, total=max(s["total"], int(left)))
        elif s["left"]:
            s["left"] = min(MAX_SECONDS, max(1.0, s["left"] + seconds))
        else:
            raise ActionError("Aucun minuteur en cours")
        return self._commit()

    @action("stop")
    def stop_timer(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._state.update(until=0.0, left=0.0, total=0, label="")
        return self._commit()

    # -- chronomètre ------------------------------------------------------------------------

    @action()
    def sw_toggle(self, _params: dict[str, Any]) -> dict[str, Any]:
        s = self._state
        if s["started"]:
            s.update(elapsed=s["elapsed"] + time.time() - s["started"], started=0.0)
        else:
            s["started"] = time.time()
        return self._commit()

    @action()
    def sw_lap(self, _params: dict[str, Any]) -> dict[str, Any]:
        s = self._state
        if not s["started"]:
            raise ActionError("Le chronomètre est arrêté")
        s["laps"] = [*s["laps"], s["elapsed"] + time.time() - s["started"]][-MAX_LAPS:]
        return self._commit()

    @action()
    def sw_reset(self, _params: dict[str, Any]) -> dict[str, Any]:
        self._state.update(started=0.0, elapsed=0.0, laps=[])
        return self._commit()

    # -- interne ----------------------------------------------------------------------------

    @property
    def _file(self):
        return self.ctx.data_dir / "state.json"

    def _load(self) -> None:
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
            state = {
                **{key: max(0.0, float(saved[key])) for key in ("until", "left", "started", "elapsed")},
                "total": int(saved["total"]), "label": str(saved["label"]),
                "laps": [float(lap) for lap in saved["laps"]][-MAX_LAPS:],
            }
        except (OSError, ValueError, TypeError, KeyError):
            return
        if all(math.isfinite(value) for value in [state["until"], state["left"], state["started"], state["elapsed"]]):
            self._state = state

    def _commit(self) -> dict[str, Any]:
        paths.ensure_dir(self.ctx.data_dir)
        self._file.write_text(json.dumps(self._state), encoding="utf-8")
        self._schedule()
        self.ctx.emit("changed", {})
        return self.status({})

    def _schedule(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None
        if self._state["until"]:
            delay = max(0.0, min(TICK, self._state["until"] - time.time()))
            self._handle = asyncio.get_running_loop().call_later(delay, self._tick)

    def _tick(self) -> None:
        self._handle = None
        if not self._state["until"]:
            return
        if time.time() < self._state["until"] - 0.02:
            self._schedule()
            return
        label, total = self._state["label"], self._state["total"]
        self.stop_timer({})
        self.ctx.emit("finished", {"label": label, "total": total})
        task = asyncio.get_running_loop().create_task(self._notify(label, total))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _notify(self, label: str, total: int) -> None:
        minutes, seconds = divmod(total, 60)
        length = f"{minutes} min" if minutes and not seconds else f"{minutes} min {seconds} s" if minutes else f"{seconds} s"
        hints = {"urgency": GLib.Variant("y", 2), "desktop-entry": GLib.Variant("s", "saturn")}
        if self.ctx.setting("sound"):
            hints["sound-name"] = GLib.Variant("s", "alarm-clock-elapsed")
        try:
            bus = await dbus_async.get_bus(Gio.BusType.SESSION)
            await dbus_async.call(
                bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", ("Saturn", 0, "alarm-symbolic", label or "Minuteur terminé",
                                                 f"Durée : {length}", [], hints, 0)),
                auto_start=True,
            )
        except GLib.Error as exc:
            self.ctx.log.warning("Notification impossible : %s", exc.message)
