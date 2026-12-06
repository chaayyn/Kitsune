from __future__ import annotations

import asyncio
import io
import os
import stat
from pathlib import Path

import pytest
from PIL import Image

from saturn.config import Config
from saturn.desktop import Desktop, Environment, Family, SessionType
from saturn.manager import ModuleManager
from saturn.modules.paste_plain import images
from saturn.registry import Registry


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "#3478f6").save(out, "JPEG")
    return out.getvalue()


def test_png_conversion_and_names(tmp_path: Path) -> None:
    png = images.to_png(jpeg())
    assert png.startswith(b"\x89PNG") and Image.open(io.BytesIO(png)).size == (40, 20)
    with pytest.raises(ValueError):
        images.to_png(b"pas une image")
    first, second = images.save_png(png, tmp_path / "a"), images.save_png(png, tmp_path / "a")
    assert first != second and first.read_bytes() == png and second.name.endswith("(2).png")


def test_saved_from_wl_paste_outside_gnome(isolated_xdg: Path, tmp_path: Path, monkeypatch) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    data = tmp_path / "copie.jpg"
    data.write_bytes(jpeg())
    script = folder / "wl-paste"
    script.write_text(f"#!/bin/sh\nif [ \"$1\" = --list-types ]; then echo text/plain; echo image/jpeg; exit 0; fi\ncat '{data}'\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    for name in ("wl-copy", "wtype"):
        (folder / name).write_text("#!/bin/sh\nexit 0\n")
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    notes = []

    async def fake_notify(title, body="", icon=""):
        notes.append(title)

    monkeypatch.setattr("saturn.modules.paste_plain.module.notify", fake_notify)
    env = Environment(Desktop.KDE, Family.KDE, SessionType.WAYLAND, "KDE")

    async def scenario() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        await manager.set_enabled("paste_plain", True)
        manager.set_setting("paste_plain", "image_folder", str(tmp_path / "images"))
        result = await manager.call_action("paste_plain", "save_image", {})
        saved = Path(result["path"])
        assert result["saved"] and saved.parent == tmp_path / "images" and saved.read_bytes().startswith(b"\x89PNG")
        # Image envoyée par l'extension GNOME (paramètre data), même dossier.
        again = await manager.call_action("paste_plain", "save_image", {"data": jpeg()})
        assert again["saved"] and Path(again["path"]) != saved
        assert not (await manager.call_action("paste_plain", "save_image", {"data": b""}))["saved"]
        await manager.stop()

    asyncio.run(scenario())
    assert notes == ["Image enregistrée", "Image enregistrée", "Aucune image copiée"]
