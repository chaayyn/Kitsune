from __future__ import annotations

import asyncio
import contextlib
import fcntl
import os
import struct
import sys
from pathlib import Path
from typing import Any

from saturn.module import Module, action

#: Sans nouvel appel de « start » pendant ce temps, la caméra s'éteint : l'interface a pu planter.
KEEP = 4.0
CHECK = 1.0

VIDIOC_QUERYCAP = 0x80685600
CAP_CAPTURE, CAP_DEVICE_CAPS = 0x00000001, 0x80000000


def captures(path: Path) -> bool:
    """Le périphérique donne-t-il des images ? (les webcams ont aussi un nœud de métadonnées)."""
    try:
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        # struct v4l2_capability : driver 16, card 32, bus 32, version, capabilities, device_caps, réservé 3.
        data = fcntl.ioctl(fd, VIDIOC_QUERYCAP, bytes(104))
        capabilities, device = struct.unpack_from("<II", data, 84)
        return bool((device if capabilities & CAP_DEVICE_CAPS else capabilities) & CAP_CAPTURE)
    except OSError:
        return False
    finally:
        os.close(fd)


def list_cameras(sys_root: Path = Path("/sys/class/video4linux"), check: Any = captures) -> list[dict[str, str]]:
    found = []
    nodes = sorted(sys_root.glob("video*"), key=lambda p: int(p.name.removeprefix("video") or 0))
    for node in nodes:
        device = Path("/dev") / node.name
        if not check(device):
            continue
        try:
            label = (node / "name").read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            label = node.name
        head, _, tail = label.partition(": ")
        found.append({"id": str(device), "label": head if tail and head.startswith(tail[:8]) else label})
    return found


class CameraModule(Module):
    """La caméra ne tourne que dans un processus à part, tant que l'interface la réclame."""

    async def start(self) -> None:
        self._process: asyncio.subprocess.Process | None = None
        self._device = ""
        self._shape = (0, 0)
        self._error = ""
        self._asked = 0.0
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[Any]] = set()
        #: Image de test à la place d'une caméra : élément GStreamer.
        self._test = os.environ.get("SATURN_CAMERA_SOURCE", "")
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent")
        self._folder = runtime / "saturn"
        self._frame = self._folder / "camera.rgba"

    async def stop(self) -> None:
        async with self._lock:
            await self._close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def on_setting_changed(self, key: str, value: Any) -> None:
        self.ctx.emit("changed", {})

    # -- actions -----------------------------------------------------------------------

    @action()
    async def status(self, _params: dict[str, Any]) -> dict[str, Any]:
        devices = await self._devices()
        return {
            "running": self._running, "ready": self._running and self._shape[0] > 0, "error": self._error,
            "device": self._device, "devices": devices, "path": str(self._frame),
            "width": self._shape[0], "height": self._shape[1], "mirror": self.ctx.setting("mirror"),
        }

    @action("start")
    async def start_camera(self, params: dict[str, Any]) -> dict[str, Any]:
        """Allume la caméra, ou la garde allumée : à rappeler au moins toutes les 4 secondes."""
        self._asked = asyncio.get_running_loop().time()
        async with self._lock:
            devices = await self._devices()
            ids = [device["id"] for device in devices]
            wanted = str(params.get("device") or "")
            if wanted in ids:
                self.ctx.set_setting("device", wanted)
            else:
                wanted = self._device if self._running else self.ctx.setting("device")
            if wanted not in ids:
                wanted = ids[0] if ids else ""
            if not wanted:
                await self._close()
                self._error = "Aucune caméra"
            elif not self._running or wanted != self._device:
                # Une caméra en panne n'est pas réessayée à chaque rappel.
                if not self._error or wanted != self._device or params.get("retry"):
                    await self._close()
                    await self._open(wanted)
        return await self.status({})

    @action("stop")
    async def stop_camera(self, _params: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            await self._close()
            self._error = ""
        return await self.status({})

    # -- interne -------------------------------------------------------------------------

    @property
    def _running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def _devices(self) -> list[dict[str, str]]:
        if self._test:
            return [{"id": self._test, "label": "Mire"}]
        return await asyncio.to_thread(list_cameras)

    async def _open(self, device: str) -> None:
        self._device, self._shape, self._error = device, (0, 0), ""
        try:
            self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "saturn.modules.camera.capture", device, str(self._frame),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                env={**os.environ, "PYTHONPATH": os.pathsep.join(
                    [str(Path(__file__).resolve().parents[3]), os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)},
            )
        except OSError as exc:
            self._error = f"Capture impossible : {exc.strerror or exc}"
            return
        for coroutine in (self._read(self._process), self._guard(self._process)):
            task = asyncio.get_running_loop().create_task(coroutine)
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _read(self, process: asyncio.subprocess.Process) -> None:
        async for raw in process.stdout:
            word, _, rest = raw.decode(errors="replace").strip().partition(" ")
            if process is not self._process:
                return
            if word == "ready":
                width, height = rest.split()
                self._shape = (int(width), int(height))
            elif word == "error":
                self._error = rest
            self.ctx.emit("changed", {})
        await process.wait()
        if process is self._process:
            self._process, self._shape = None, (0, 0)
            # GStreamer ou son pont Python absent : le processus meurt sans un mot.
            if process.returncode and not self._error:
                self._error = "GStreamer est introuvable (gir1.2-gstreamer-1.0, gstreamer1.0-plugins-good)"
            self.ctx.emit("changed", {})

    async def _guard(self, process: asyncio.subprocess.Process) -> None:
        while process.returncode is None and process is self._process:
            await asyncio.sleep(CHECK)
            if asyncio.get_running_loop().time() - self._asked > KEEP:
                self.ctx.log.info("Miroir : plus personne ne regarde, caméra éteinte")
                async with self._lock:
                    if process is self._process:
                        await self._close()
                return

    async def _close(self) -> None:
        process, self._process, self._shape = self._process, None, (0, 0)
        if process is None:
            return
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 2.0)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        self._frame.unlink(missing_ok=True)
        self.ctx.emit("changed", {})
