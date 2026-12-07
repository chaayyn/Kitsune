from __future__ import annotations

import asyncio
import os
import stat
from pathlib import Path

import pytest

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.media import gst
from saturn.registry import Registry

FAKE_RECORD = """#!/usr/bin/env python3
import math, signal, struct, sys, time, wave
stop = [False]
signal.signal(signal.SIGINT, lambda *_: stop.__setitem__(0, True))
with wave.open(sys.argv[-1], "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    while not stop[0]:
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(k / 9))) for k in range(1600)))
        time.sleep(0.1)
"""


def video(path: Path) -> Path:
    from gi.repository import Gst

    pipeline = Gst.parse_launch(f"videotestsrc num-buffers=45 ! video/x-raw,width=320,height=200,framerate=30/1 "
                                f"! x264enc ! mp4mux ! filesink location=\"{path}\"")
    gst._wait(pipeline)
    return path


@pytest.fixture
def fake_audio(tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "pw-record"
    script.write_text(FAKE_RECORD)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")


def test_recording_with_separate_tracks(env, isolated_xdg: Path, tmp_path: Path, fake_audio, monkeypatch) -> None:
    notes = []

    async def fake_notify(title, body="", icon=""):
        notes.append(title)

    monkeypatch.setattr("saturn.modules.recorder.module.notify", fake_notify)

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        events: list[tuple[str, dict]] = []
        manager.event_listeners.append(lambda mid, ev, d: mid == "recorder" and events.append((ev, d)))
        manager.discover()
        await manager.set_enabled("recorder", True)
        for key, value in (("folder", str(tmp_path / "videos")), ("microphone", True), ("gif", True)):
            manager.set_setting("recorder", key, value)
        # L'extension GNOME répond à la demande, comme le ferait le service du Shell (il écrit du MP4).
        start = asyncio.create_task(manager.call_action("recorder", "screen", {}))
        await asyncio.sleep(0.2)
        request = next(d for ev, d in events if ev == "record-request")
        recorded = video(tmp_path / "shell.mp4")
        assert request["mode"] == "screen" and request["framerate"] == 30
        await manager.call_action("recorder", "started", {"path": str(recorded)})
        assert (await start)["started"] and (await manager.call_action("recorder", "status", {}))["recording"]
        await asyncio.sleep(1.0)
        assert (await manager.call_action("recorder", "finish", {}))["stopping"]
        await manager.call_action("recorder", "stopped", {})
        for _ in range(100):
            if any(ev == "finished" for ev, _ in events):
                break
            await asyncio.sleep(0.1)
        done = next(d for ev, d in events if ev == "finished")
        assert done["tracks"] == 2 and Path(done["path"]).suffix == ".mkv" and Path(done["gif"]).exists()
        assert not (await manager.call_action("recorder", "status", {}))["recording"]
        # Annulé (zone abandonnée) : rien ne démarre.
        start = asyncio.create_task(manager.call_action("recorder", "area", {}))
        await asyncio.sleep(0.2)
        await manager.call_action("recorder", "started", {"cancelled": True})
        assert not (await start)["started"]
        await manager.stop()

    asyncio.run(scenario())
    assert notes == ["Enregistrement terminé"]


def test_recording_outside_gnome_is_refused(isolated_xdg: Path, fake_audio) -> None:
    env = Environment(Desktop.KDE, Family.KDE, SessionType.WAYLAND, "KDE")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("recorder", True)
        with pytest.raises(ActionError, match="GNOME"):
            await manager.call_action("recorder", "screen", {})
        await manager.stop()

    asyncio.run(scenario())


def test_trim_compress_and_gif(tmp_path: Path) -> None:
    source = video(tmp_path / "a.mp4")
    cut = gst.transcode(source, tmp_path / "cut.webm", start=0.5, end=1.0)
    assert 0.4 < gst.duration(cut) < 0.7
    small = gst.transcode(source, tmp_path / "small.webm", width=160, bitrate=100_000)
    assert small.stat().st_size > 0 and gst.duration(small) > 1
    with pytest.raises(gst.MediaError):
        gst.transcode(source, tmp_path / "x.webm", start=2.0, end=1.0)
    gif = gst.to_gif(source, tmp_path / "a.gif", width=160, fps=5)
    from PIL import Image

    assert Image.open(gif).n_frames >= 6
