from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from PIL import Image

from saturn.config import Config
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.media import gst
from saturn.modules.media_tools import images
from saturn.registry import Registry


def picture(path: Path, size=(1200, 800), color="#3478f6") -> Path:
    Image.new("RGB", size, color).save(path)
    return path


def test_image_helpers(tmp_path: Path) -> None:
    png = picture(tmp_path / "photo.png")
    jpg = images.convert(png, "jpeg", max_width=600)
    with Image.open(jpg) as out:
        assert out.format == "JPEG" and out.size == (600, 400)
    again = images.convert(png, "png", max_width=600)
    assert again.name == "photo réduite.png" and png.exists()
    marked = images.watermark(png, "Démo Saturn", "bottom-right")
    with Image.open(marked) as out, Image.open(png) as original:
        changed = sum(1 for x in range(0, 1200, 8) for y in range(600, 800, 8) if out.getpixel((x, y))[:3] != original.getpixel((x, y)))
        assert changed > 5 and out.getpixel((10, 10))[:3] == original.getpixel((10, 10))
    with pytest.raises(ValueError):
        images.watermark(png, "  ")


def test_media_jobs_run_one_at_a_time(env, isolated_xdg: Path, tmp_path: Path) -> None:
    from gi.repository import Gst

    clip = tmp_path / "clip.webm"
    gst._wait(Gst.parse_launch(f"videotestsrc num-buffers=60 ! video/x-raw,width=640,height=360,framerate=30/1 "
                               f"! vp8enc deadline=1 ! webmmux ! filesink location=\"{clip}\""))
    pngs = [picture(tmp_path / f"p{k}.png", (300, 200)) for k in range(3)]

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        done: list[dict] = []
        manager.event_listeners.append(lambda mid, ev, d: mid == "media_tools" and ev == "done" and done.append(d))
        manager.discover()
        await manager.set_enabled("media_tools", True)

        async def job(action: str, params: dict) -> dict:
            count = len(done)
            await manager.call_action("media_tools", action, params)
            for _ in range(200):
                if len(done) > count:
                    return done[-1]
                await asyncio.sleep(0.05)
            raise AssertionError("pas de résultat")

        cut = await job("trim", {"path": str(clip), "start": 0.5, "end": 1.5})
        assert not cut["error"] and 0.9 < gst.duration(Path(cut["results"][0])) < 1.1
        small = await job("compress", {"path": str(clip), "quality": "strong"})
        assert Path(small["results"][0]).name == "clip compressée.webm"
        gif = await job("gif", {"path": str(clip), "width": 200})
        assert Path(gif["results"][0]).suffix == ".gif"
        converted = await job("convert", {"paths": [str(p) for p in pngs], "format": "webp"})
        assert sorted(Path(r).name for r in converted["results"]) == ["p0.webp", "p1.webp", "p2.webp"]
        manager.set_setting("media_tools", "watermark", "Démo")
        marked = await job("watermark", {"paths": [str(pngs[0])]})
        assert Path(marked["results"][0]).name == "p0 filigrane.png"
        with pytest.raises(ActionError, match="pas une vidéo"):
            await manager.call_action("media_tools", "trim", {"path": str(pngs[0]), "start": 0, "end": 1})
        fake = tmp_path / "abîmée.webm"
        fake.write_bytes(b"pas une video")
        broken = await job("compress", {"path": str(fake), "quality": "light"})
        assert broken["error"] and broken["results"] == []
        with pytest.raises(ActionError):
            await manager.call_action("media_tools", "convert", {"paths": [], "format": "png"})
        with pytest.raises(ActionError):
            await manager.call_action("media_tools", "compress", {"path": str(clip), "quality": "ultra"})
        await manager.stop()

    asyncio.run(scenario())
