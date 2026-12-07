"""Enregistrement d'écran : l'image par l'extension GNOME (service d'enregistrement du Shell),
le son par pw-record (une piste par source), réunis à la fin dans un MKV par GStreamer."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import signal
import time
from pathlib import Path
from typing import Any

from gi.repository import GLib

from saturn.desktop import Family
from saturn.errors import ActionError
from saturn.module import Module, action
from saturn.notify import notify

#: Le Shell répond en quelques secondes au plus ; au-delà, on abandonne.
SHELL_TIMEOUT = 20.0


class RecorderModule(Module):
    async def start(self) -> None:
        self._state = "idle"  # idle, starting, recording, finishing
        self._since = 0.0
        self._video: Path | None = None
        self._audio: list[tuple[asyncio.subprocess.Process, Path]] = []
        self._last = ""
        self._answer: asyncio.Future[dict[str, Any]] | None = None
        self._work = Path(GLib.get_user_cache_dir()) / "saturn" / "recordings"

    async def stop(self) -> None:
        if self._state in {"starting", "recording"}:
            self.ctx.emit("stop-request", {})
        await self._stop_audio()

    # -- actions ------------------------------------------------------------------------

    @action()
    def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        return {"state": self._state, "recording": self._state == "recording", "since": self._since, "last": self._last}

    @action()
    async def screen(self, _params: dict[str, Any]) -> dict[str, Any]:
        return await self._begin("screen")

    @action()
    async def area(self, _params: dict[str, Any]) -> dict[str, Any]:
        return await self._begin("area")

    @action()
    async def toggle(self, _params: dict[str, Any]) -> dict[str, Any]:
        if self._state == "recording":
            return await self.finish({})
        return await self._begin("screen")

    @action()
    async def finish(self, _params: dict[str, Any]) -> dict[str, Any]:
        """Arrête l'enregistrement ; la vidéo finale arrive par l'évènement ``finished``."""
        if self._state != "recording":
            return {"stopping": False}
        self._state = "finishing"
        self._changed()
        self._answer = asyncio.get_running_loop().create_future()
        self.ctx.emit("stop-request", {})
        asyncio.get_running_loop().create_task(self._finalize())
        return {"stopping": True}

    @action()
    def started(self, params: dict[str, Any]) -> dict[str, Any]:
        """Réponse de l'extension : ``path`` de la vidéo, ou ``error``."""
        if self._answer is not None and not self._answer.done():
            self._answer.set_result(dict(params))
        return {}

    @action()
    def stopped(self, params: dict[str, Any]) -> dict[str, Any]:
        if self._answer is not None and not self._answer.done():
            self._answer.set_result(dict(params))
        return {}

    # -- déroulement ---------------------------------------------------------------------

    async def _begin(self, mode: str) -> dict[str, Any]:
        if self._state != "idle":
            return {"started": False}
        env = self.ctx.env
        if not (env.is_wayland and env.family is Family.GNOME):
            raise ActionError("L'enregistrement d'écran passe pour l'instant par GNOME seulement")
        self._work.mkdir(parents=True, exist_ok=True)
        os.chmod(self._work, 0o700)
        stamp = time.strftime("%Y-%m-%d %H-%M-%S")
        self._video = self._work / f"video {stamp}.webm"
        self._state = "starting"
        self._changed()
        self._answer = asyncio.get_running_loop().create_future()
        self.ctx.emit("record-request", {
            "mode": mode, "path": str(self._video), "cursor": bool(self.ctx.setting("cursor")),
            "framerate": int(self.ctx.setting("framerate")),
        })
        try:
            answer = await asyncio.wait_for(self._answer, SHELL_TIMEOUT if mode == "screen" else 300)
        except TimeoutError:
            answer = {"error": "L'extension GNOME n'a pas répondu"}
        if answer.get("error") or answer.get("cancelled"):
            self._state = "idle"
            self._changed()
            if answer.get("error"):
                raise ActionError(str(answer["error"]))
            return {"started": False}
        if answer.get("path"):
            self._video = Path(str(answer["path"]))
        await self._start_audio(stamp)
        self._state = "recording"
        self._since = time.time()
        self._changed()
        return {"started": True}

    async def _start_audio(self, stamp: str) -> None:
        sources = []
        if self.ctx.setting("system_audio"):
            sources.append(("système", ["-P", "{ stream.capture.sink=true }"]))
        if self.ctx.setting("microphone"):
            sources.append(("micro", []))
        for name, extra in sources:
            target = self._work / f"{name} {stamp}.wav"
            try:
                process = await asyncio.create_subprocess_exec(
                    "pw-record", *extra, str(target), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                self._audio.append((process, target))
            except OSError as exc:
                self.ctx.log.warning("Son %s non enregistré : %s", name, exc)

    async def _stop_audio(self) -> list[Path]:
        kept = []
        for process, path in self._audio:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.send_signal(signal.SIGINT)  # pw-record termine proprement son fichier
                try:
                    await asyncio.wait_for(process.wait(), 5)
                except TimeoutError:
                    process.kill()
                    await process.wait()
            if path.exists() and path.stat().st_size > 1024:
                kept.append(path)
        self._audio = []
        return kept

    async def _finalize(self) -> None:
        from saturn.media import gst

        try:
            answer = await asyncio.wait_for(self._answer, SHELL_TIMEOUT)
        except TimeoutError:
            answer = {}
        audio = await self._stop_audio()
        video = Path(str(answer.get("path") or self._video))
        folder = self._folder()
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(self._since or time.time()))
        try:
            # Le Shell finit d'écrire le fichier (un MP4 n'est complet qu'à la fin) : on attend
            # que sa taille ne bouge plus.
            last = -1
            for _ in range(60):
                size = video.stat().st_size if video.exists() else -1
                if size > 0 and size == last:
                    break
                last = size
                await asyncio.sleep(0.3)
            if not video.exists():
                raise gst.MediaError("Vidéo introuvable")
            if audio:
                target = gst.free_name(folder, f"Enregistrement du {stamp}", ".mkv")
                await asyncio.to_thread(gst.mux, video, audio, target)
            else:
                target = gst.free_name(folder, f"Enregistrement du {stamp}", ".webm")
                await asyncio.to_thread(shutil.move, video, target)
            gif = ""
            if self.ctx.setting("gif"):
                gif_target = gst.free_name(folder, f"Enregistrement du {stamp}", ".gif")
                await asyncio.to_thread(gst.to_gif, target, gif_target)
                gif = str(gif_target)
            self._last = str(target)
            self.ctx.emit("finished", {"path": str(target), "gif": gif, "tracks": len(audio)})
            await notify("Enregistrement terminé", f"{target.name}\n{folder}", "media-record-symbolic")
        except Exception as exc:  # noqa: BLE001 - tout échec est rapporté, rien n'est perdu
            self.ctx.log.warning("Enregistrement : %s", exc)
            self.ctx.emit("finished", {"error": str(exc)})
            await notify("Enregistrement non terminé", str(exc), "dialog-warning-symbolic")
        finally:
            for leftover in [video, *audio]:
                if leftover.exists() and leftover.parent == self._work:
                    leftover.unlink(missing_ok=True)
            self._state = "idle"
            self._since = 0.0
            self._changed()

    def _folder(self) -> Path:
        chosen = str(self.ctx.setting("folder")).strip()
        if chosen:
            return Path(os.path.expanduser(chosen))
        videos = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or str(Path.home())
        return Path(videos) / "Enregistrements d'écran"

    def _changed(self) -> None:
        self.ctx.emit("changed", self.status({}))
