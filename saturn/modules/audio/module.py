from __future__ import annotations

import asyncio
import re
import shutil
from typing import Any

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.clipboard.backends import _run

SINK = {"wpctl": "@DEFAULT_AUDIO_SINK@", "pactl": "@DEFAULT_SINK@"}


def parse_wpctl(text: str) -> tuple[float, bool]:
    match = re.search(r"Volume:\s*([\d.]+)", text)
    if not match:
        raise ValueError(f"Réponse inattendue de wpctl : {text!r}")
    return float(match.group(1)), "[MUTED]" in text


def parse_pactl(volume: str, mute: str) -> tuple[float, bool]:
    match = re.search(r"(\d+)%", volume)
    if not match:
        raise ValueError(f"Réponse inattendue de pactl : {volume!r}")
    return int(match.group(1)) / 100, "yes" in mute


class AudioModule(Module):
    async def start(self) -> None:
        self._lock = asyncio.Lock()

    @property
    def tool(self) -> str:
        return next((name for name in SINK if shutil.which(name)), "")

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        tool = self.tool
        if not tool:
            return {"available": False}
        try:
            if tool == "wpctl":
                volume, muted = parse_wpctl((await _run("wpctl", "get-volume", SINK[tool])).decode())
            else:
                env = ("env", "LC_ALL=C", "pactl")
                volume, muted = parse_pactl(
                    (await _run(*env, "get-sink-volume", SINK[tool])).decode(),
                    (await _run(*env, "get-sink-mute", SINK[tool])).decode(),
                )
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            self.ctx.log.debug("Volume illisible : %s", exc)
            return {"available": False}
        return {"available": True, "volume": volume, "muted": muted}

    @action("set")
    async def set_volume(self, params: dict[str, Any]) -> dict[str, Any]:
        """``volume`` de 0 à 1 (jamais au-delà) et / ou ``muted``."""
        volume, muted = params.get("volume"), params.get("muted")
        if volume is None and muted is None:
            raise ActionError("Paramètre « volume » ou « muted » requis")
        if volume is not None and (isinstance(volume, bool) or not isinstance(volume, (int, float))):
            raise ActionError("« volume » : nombre de 0 à 1")
        tool = self.tool
        if not tool:
            raise ActionError("Ni wpctl ni pactl : volume indisponible")
        async with self._lock:  # un curseur envoie beaucoup de valeurs : dans l'ordre, une à la fois
            try:
                if volume is not None:
                    percent = round(max(0.0, min(1.0, float(volume))) * 100)
                    verb = "set-volume" if tool == "wpctl" else "set-sink-volume"
                    await _run(tool, verb, SINK[tool], f"{percent}%")
                if muted is not None:
                    verb = "set-mute" if tool == "wpctl" else "set-sink-mute"
                    await _run(tool, verb, SINK[tool], "1" if muted else "0")
            except (RuntimeError, OSError, TimeoutError) as exc:
                raise ActionError(str(exc)) from exc
        return await self.status({})
