"""Processus de capture : écrit la dernière image dans un fichier en mémoire.

Séparé du démon et de l'interface : GStreamer n'y est jamais chargé, et tuer ce
processus éteint la caméra à coup sûr. Chaque image recouvre la précédente : rien n'est
gardé. Le fichier est réservé en entier à la création et jamais tronqué, car GNOME Shell
le projette en mémoire : lire une page disparue le ferait planter.

    python3 -m saturn.modules.camera.capture SOURCE FICHIER
"""

from __future__ import annotations

import os
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

WIDTH = 640
FPS = 30
#: Coins arrondis de l'image, en pixels.
RADIUS = 24
#: Temps laissé à une caméra pour donner sa première image.
FIRST_FRAME = 8.0
#: Formats essayés dans l'ordre : compressé d'abord, il va plus vite sur un port USB.
FORMATS = (
    "image/jpeg,width=1280,framerate=[20/1,60/1] ! jpegdec",
    "video/x-raw,width=[320,1280],framerate=[10/1,60/1]",
    "decodebin",
)


def pipelines(source: str) -> list[str]:
    sink = (
        f"videoconvert ! videoscale ! videorate drop-only=true ! "
        f"video/x-raw,format=RGBA,width={WIDTH},pixel-aspect-ratio=1/1,framerate=[0/1,{FPS}/1] ! "
        "appsink name=sink max-buffers=1 drop=true sync=false emit-signals=true"
    )
    if source.startswith("/dev/"):
        return [f"v4l2src device={source} ! {fmt} ! {sink}" for fmt in FORMATS]
    return [f"{source} ! {sink}"]


def corners(width: int, height: int, radius: int = RADIUS) -> Iterator[tuple[int, int]]:
    """Plages d'octets à rendre transparentes pour arrondir les coins."""
    for row in range(radius):
        cut = radius - int((radius * radius - (radius - row - 0.5) ** 2) ** 0.5)
        for line in (row, height - 1 - row):
            yield line * width * 4, cut * 4
            yield ((line + 1) * width - cut) * 4, cut * 4


class Capture:
    def __init__(self, source: str, target: Path) -> None:
        import gi

        gi.require_version("Gst", "1.0")
        from gi.repository import GLib, Gst

        self.Gst, self.GLib = Gst, GLib
        Gst.init(None)
        self.target = target
        self.file = -1
        self.attempts = pipelines(source)
        self.loop = GLib.MainLoop()
        self.pipeline = None
        self.shape: tuple[int, int] | None = None
        self.error = "La caméra ne répond pas"
        self.code = 1

    def run(self) -> int:
        try:
            from gi.repository import GLibUnix

            watch = GLibUnix.signal_add
        except ImportError:
            watch = self.GLib.unix_signal_add
        for number in (signal.SIGTERM, signal.SIGINT):
            watch(self.GLib.PRIORITY_DEFAULT, number, self._quit, 0)
        # Le démon ferme notre entrée en s'arrêtant, même brutalement : on éteint alors la caméra.
        self.GLib.io_add_watch(0, self.GLib.PRIORITY_DEFAULT, self.GLib.IOCondition.HUP, lambda *_: self._quit(0) or False)
        self.GLib.timeout_add(int(FIRST_FRAME * 1000), lambda: self.shape is None and self._quit(1))
        self._next()
        try:
            self.loop.run()
        finally:
            self._close()
            self.target.unlink(missing_ok=True)
        if self.code:
            print(f"error {self.error}", flush=True)
        return self.code

    def _quit(self, code: int) -> bool:
        self.code = code
        self.loop.quit()
        return False

    def _close(self) -> None:
        if self.pipeline is not None:
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline = None

    def _next(self) -> bool:
        self._close()
        if not self.attempts:
            return self._quit(1)
        try:
            self.pipeline = self.Gst.parse_launch(self.attempts.pop(0))
        except self.GLib.Error as exc:
            self.error = exc.message
            self.GLib.idle_add(self._next)
            return False
        self.pipeline.get_by_name("sink").connect("new-sample", self._sample)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._failed, self.pipeline)
        bus.connect("message::eos", self._failed, self.pipeline)
        self.pipeline.set_state(self.Gst.State.PLAYING)
        return False

    def _failed(self, _bus: object, message: object, pipeline: object) -> None:
        if pipeline is not self.pipeline:
            return
        if message.type == self.Gst.MessageType.ERROR:
            self.error = message.parse_error()[0].message
        if self.shape is None:
            self._next()
        else:
            self._quit(1)  # caméra débranchée

    def _sample(self, sink: object) -> object:
        sample = sink.emit("pull-sample")
        structure = sample.get_caps().get_structure(0)
        shape = (structure.get_value("width"), structure.get_value("height"))
        ok, data = sample.get_buffer().map(self.Gst.MapFlags.READ)
        if not ok:
            return self.Gst.FlowReturn.OK
        pixels = bytearray(data.data)
        sample.get_buffer().unmap(data)
        if self.shape is None:
            self._create(len(pixels))
            self.corners = list(corners(*shape))
        elif shape != self.shape:
            return self.Gst.FlowReturn.ERROR
        for start, length in self.corners:
            pixels[start:start + length] = bytes(length)
        os.pwrite(self.file, pixels, 0)
        if self.shape is None:
            self.shape = shape
            print(f"ready {shape[0]} {shape[1]}", flush=True)
        return self.Gst.FlowReturn.OK

    def _create(self, size: int) -> None:
        self.target.unlink(missing_ok=True)
        self.file = os.open(self.target, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        os.posix_fallocate(self.file, 0, size)


if __name__ == "__main__":
    sys.exit(Capture(sys.argv[1], Path(sys.argv[2])).run())
