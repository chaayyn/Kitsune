from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from gi.repository import Gio, GLib

from saturn.modules.camera.capture import pipelines
from saturn.modules.camera.module import captures, list_cameras
from tests.conftest import needs_dbus, spawn_daemon, stop_process, wait_for_owner

ROOT = Path(__file__).resolve().parents[1]


def gst_available() -> bool:
    code = ("import gi; gi.require_version('Gst', '1.0'); from gi.repository import Gst; Gst.init(None); "
            "import sys; sys.exit(not all(Gst.ElementFactory.find(n) for n in "
            "('videotestsrc', 'videoconvert', 'videoscale', 'videorate', 'appsink')))")
    return subprocess.run([sys.executable, "-c", code], capture_output=True).returncode == 0


def test_cameras_are_listed_once(tmp_path: Path) -> None:
    for number, name in ((10, "B: B"), (0, "Integrated Camera: Integrated C"), (1, "Integrated Camera: Integrated I")):
        (tmp_path / f"video{number}").mkdir()
        (tmp_path / f"video{number}/name").write_text(name + "\n")
    found = list_cameras(tmp_path, lambda path: path.name != "video1")  # video1 : métadonnées
    assert found == [{"id": "/dev/video0", "label": "Integrated Camera"}, {"id": "/dev/video10", "label": "B"}]
    assert captures(Path("/dev/null")) is False and captures(Path("/nulle/part")) is False
    assert len(pipelines("/dev/video0")) == 3 and len(pipelines("videotestsrc")) == 1


@needs_dbus
@pytest.mark.skipif(not gst_available(), reason="GStreamer absent")
def test_camera_runs_only_while_watched(bus, tmp_path: Path, monkeypatch) -> None:
    address, connection = bus
    monkeypatch.setenv("SATURN_CAMERA_SOURCE", "videotestsrc is-live=true ! video/x-raw,width=320,height=180")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir(mode=0o700)
    frame = tmp_path / "run/saturn/camera.rgba"

    def call(action: str, **params) -> dict:
        return connection.call_sync(
            "org.saturn.Daemon", "/org/saturn/Daemon", "org.saturn.Daemon1", "CallAction",
            GLib.Variant("(ssa{sv})", ("camera", action, {k: GLib.Variant("s", v) for k, v in params.items()})),
            None, 0, 10000, None).unpack()[0]

    def wait(condition, seconds: float = 8.0) -> None:
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, call("status")
            time.sleep(0.1)

    def children() -> list[int]:
        found = []
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                if b"camera.capture" in path.read_bytes() and str(frame).encode() in path.read_bytes():
                    found.append(int(path.parent.name))
            except OSError:
                continue
        return found

    daemon = spawn_daemon(address)
    try:
        wait_for_owner(connection)
        assert call("status")["running"] is False and not children()
        call("start")
        wait(lambda: call("start")["ready"])
        state = call("start")
        assert (state["width"], state["height"]) == (640, 360) and len(children()) == 1
        assert frame.stat().st_size == 640 * 360 * 4 and frame.stat().st_mode & 0o777 == 0o600
        first = frame.stat().st_mtime_ns
        wait(lambda: frame.stat().st_mtime_ns != first)
        data = frame.read_bytes()
        assert data[:4] == b"\0\0\0\0" and data[640 * 4 * 180 + 640 * 2 + 3] == 255  # coin arrondi, centre opaque
        # Plus personne ne regarde : éteinte toute seule, image effacée.
        wait(lambda: not call("status")["running"], 9)
        wait(lambda: not children() and not frame.exists(), 4)  # le processus finit de s'éteindre
        # Arrêt demandé.
        call("start")
        wait(lambda: call("start")["ready"])
        assert call("stop")["running"] is False
        assert not children() and not frame.exists()
        # Le démon tué brutalement éteint aussi la caméra.
        call("start")
        wait(lambda: call("start")["ready"])
        os.kill(daemon.pid, 9)
        wait_end = time.monotonic() + 5
        while children() and time.monotonic() < wait_end:
            time.sleep(0.1)
        assert not children()
    finally:
        stop_process(daemon)


@pytest.mark.skipif(not gst_available(), reason="GStreamer absent")
def test_broken_source_reports_an_error(tmp_path: Path) -> None:
    target = tmp_path / "f"
    process = subprocess.Popen([sys.executable, "-m", "saturn.modules.camera.capture", "/dev/video-absent", str(target)],
                               cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        line = process.stdout.readline()  # l'entrée reste ouverte : sinon, la capture s'arrête
        assert line.startswith("error ") and process.wait(10) == 1 and not target.exists()
    finally:
        process.kill()
        process.communicate()
