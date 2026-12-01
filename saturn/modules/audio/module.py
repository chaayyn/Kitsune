from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.modules.audio.backends import AudioBackend, find_backend

#: Les outils signalent chaque changement ; on regroupe les rafales.
DEBOUNCE = 0.15
KINDS = {"output": "outputs", "input": "inputs", "stream": "streams"}


def _level(value: Any, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ActionError("« volume » : nombre attendu")
    return max(0.0, min(maximum, float(value)))


class AudioModule(Module):
    """Son. Les sorties et le micro ne dépassent jamais 100 % ; seules les applications
    peuvent être amplifiées, jusqu'au réglage ``boost``."""

    backend_factory: Any = staticmethod(find_backend)

    async def start(self) -> None:
        self.backend: AudioBackend | None = self.backend_factory()
        self._lock = asyncio.Lock()
        self._watcher: asyncio.Task[None] | None = None
        self._process: asyncio.subprocess.Process | None = None
        if self.backend is not None:
            self._watcher = asyncio.get_running_loop().create_task(self._watch())

    async def stop(self) -> None:
        if self._watcher is not None:
            self._watcher.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watcher
        if self._process is not None and self._process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self._process.terminate()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._process.wait(), 3)

    # -- lecture ------------------------------------------------------------------------

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        try:
            snapshot = await self._snapshot()
        except ActionError as exc:
            self.ctx.log.debug("Son illisible : %s", exc)
            return {"available": False}
        output = next((o for o in snapshot["outputs"] if o["default"]), None)
        mic = next((i for i in snapshot["inputs"] if i["default"]), None)
        if output is None and not snapshot["streams"]:
            return {"available": False}
        return {
            "available": True, **snapshot,
            "volume": output["volume"] if output else 0.0, "muted": bool(output and output["muted"]),
            "output": output["label"] if output else "", "boost": self.ctx.setting("boost") / 100,
            "mic_volume": mic["volume"] if mic else -1.0, "mic_muted": bool(mic and mic["muted"]),
            "mic": mic["label"] if mic else "", "preferred_mic": self.ctx.setting("preferred_mic"),
        }

    async def _snapshot(self) -> dict[str, Any]:
        if self.backend is None:
            raise ActionError("Ni PipeWire ni PulseAudio : son indisponible")
        try:
            return await self.backend.snapshot()
        except (RuntimeError, ValueError, KeyError, OSError, TimeoutError) as exc:
            raise ActionError(f"Son illisible : {exc}") from exc

    async def _find(self, kind: str, target: str) -> dict[str, Any]:
        """Un identifiant venu d'un client n'est passé aux outils que s'il existe vraiment."""
        if kind not in KINDS:
            raise ActionError("« kind » : output, input ou stream")
        entries = (await self._snapshot())[KINDS[kind]]
        found = next((e for e in entries if (e["id"] == target if target else e.get("default"))), None)
        if found is None:
            raise ActionError("Introuvable : il vient peut-être d'être débranché")
        return found

    # -- réglages -----------------------------------------------------------------------

    @action("set")
    async def set_level(self, params: dict[str, Any]) -> dict[str, Any]:
        """``volume`` et / ou ``muted`` de ``target`` (la sortie courante par défaut)."""
        volume, muted = params.get("volume"), params.get("muted")
        if volume is None and muted is None:
            raise ActionError("Paramètre « volume » ou « muted » requis")
        kind = str(params.get("kind") or "output")
        level = None
        if volume is not None:
            level = _level(volume, self.ctx.setting("boost") / 100 if kind == "stream" else 1.0)
        async with self._lock:  # un curseur envoie beaucoup de valeurs : dans l'ordre, une à la fois
            entry = await self._find(kind, str(params.get("target") or ""))
            await self._do(level is not None, "set_volume", kind, entry["id"], level)
            await self._do(muted is not None, "set_mute", kind, entry["id"], bool(muted))
        return await self.status({})

    @action()
    async def select(self, params: dict[str, Any]) -> dict[str, Any]:
        """Choisit la sortie ou le micro (``kind`` : output ou input) par défaut."""
        kind = str(params.get("kind") or "output")
        if kind == "stream":
            raise ActionError("« kind » : output ou input")
        entry = await self._find(kind, str(params.get("target") or ""))
        await self._do(True, "set_default", kind, entry["id"])
        self.ctx.emit("selected", {"kind": kind, "label": entry["label"]})
        return await self.status({})

    @action()
    async def next_output(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Sortie suivante, pour le raccourci."""
        hidden = set(self.ctx.setting("hidden_outputs"))
        outputs = [o for o in (await self._snapshot())["outputs"] if o["name"] not in hidden or o["default"]]
        if len(outputs) < 2:
            raise ActionError("Une seule sortie audio")
        current = next((i for i, o in enumerate(outputs) if o["default"]), -1)
        return await self.select({"kind": "output", "target": outputs[(current + 1) % len(outputs)]["id"]})

    @action()
    async def route(self, params: dict[str, Any]) -> dict[str, Any]:
        """Envoie une application (``target``) sur ``output`` (vide : la sortie par défaut)."""
        stream = await self._find("stream", str(params.get("target") or "-"))
        output = str(params.get("output") or "")
        if output:
            output = (await self._find("output", output))["id"]
        await self._do(True, "route", stream["id"], output)
        return await self.status({})

    @action()
    async def prefer_mic(self, params: dict[str, Any]) -> dict[str, Any]:
        """Micro à reprendre dès qu'il est là (``target`` vide : aucun)."""
        target = str(params.get("target") or "")
        name = (await self._find("input", target))["name"] if target else ""
        self.ctx.set_setting("preferred_mic", name)
        await self._apply_preferred()
        return await self.status({})

    async def _do(self, wanted: bool, method: str, *args: Any) -> None:
        if not wanted or self.backend is None:
            return
        try:
            await getattr(self.backend, method)(*args)
        except (RuntimeError, OSError, TimeoutError) as exc:
            raise ActionError(str(exc)) from exc

    # -- suivi ----------------------------------------------------------------------------

    async def _apply_preferred(self) -> None:
        """Reprend le micro préféré quand il (ré)apparaît, sans lutter contre un choix manuel."""
        name = self.ctx.setting("preferred_mic")
        inputs = (await self._snapshot())["inputs"]
        here = any(entry["name"] == name for entry in inputs)
        if name and here and not self._mic_here:
            entry = next(e for e in inputs if e["name"] == name)
            if not entry["default"]:
                await self._do(True, "set_default", "input", entry["id"])
        self._mic_here = here

    _mic_here = False
    _announced: Any = None

    async def _refresh(self) -> None:
        """Ne prévient que si ce que l'utilisateur voit a changé."""
        with contextlib.suppress(ActionError):
            await self._apply_preferred()
        state = await self.status({})
        if state != self._announced:
            self._announced = state
            self.ctx.emit("changed", {})

    async def _watch(self) -> None:
        assert self.backend is not None
        loop = asyncio.get_running_loop()
        delay = 1.0
        while True:
            started = time.monotonic()
            try:
                self._process = process = await asyncio.create_subprocess_exec(
                    *self.backend.watch, stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=1 << 22,
                )
                assert process.stdout is not None
                monitor = self.backend.follow()
                while data := await process.stdout.read(1 << 16):
                    if not monitor.feed(data):
                        continue
                    # Laisse finir la rafale avant de relire.
                    end = loop.time() + DEBOUNCE
                    while (left := end - loop.time()) > 0:
                        try:
                            more = await asyncio.wait_for(process.stdout.read(1 << 16), left)
                        except TimeoutError:
                            break
                        if not more:
                            break
                        monitor.feed(more)
                    await self._refresh()
                await process.wait()
            except OSError as exc:
                self.ctx.log.debug("Suivi du son : %s", exc)
            # Le serveur de son redémarre parfois : on s'y rattache, sans insister.
            delay = 1.0 if time.monotonic() - started > 30 else min(delay * 2, 60)
            await asyncio.sleep(delay)
