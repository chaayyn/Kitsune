from __future__ import annotations

import asyncio
import dataclasses
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from saturn.config import Config
from saturn.desktop import Environment, SessionType
from saturn.errors import ActionError
from saturn.manager import ModuleManager
from saturn.modules.capture import module as capture
from saturn.modules.capture import ocr
from saturn.registry import Registry

PNG = b"\x89PNG\r\n\x1a\n" + b"image"


def test_text_tidying_and_languages() -> None:
    assert ocr.tidy("Bonjour  \nà tous\n\n\n\nfin\f", True) == "Bonjour\nà tous\n\nfin"
    assert ocr.tidy("un mot cou-\npé ici\net là\n\nautre", False) == "un mot coupé ici et là\n\nautre"
    assert ocr.choose("fra+eng", ["eng", "fra", "osd"]) == "fra+eng"
    assert ocr.choose("deu", ["fra", "eng"]) == "eng" and ocr.choose("deu", ["fra"]) == "fra" and ocr.choose("fra", []) == ""


def fake_tesseract(folder: Path, text: str = "Texte lu\nsur deux lignes\n\f") -> None:
    script = folder / "tesseract"
    script.write_text(
        "#!/bin/sh\nif [ \"$1\" = --list-langs ]; then echo 'List of available languages in \"/usr/share\" (3):'; echo eng; echo fra; echo osd; exit 0; fi\n"
        f"cat > '{folder}/recu'; echo \"$@\" > '{folder}/args'; printf '%s' '{text}'\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def setup(isolated_xdg: Path, tmp_path: Path, monkeypatch, env: Environment):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir(mode=0o700)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    notes: list[tuple[str, str, str]] = []
    copied: list[str] = []

    async def notify(_self, title, body, path):
        notes.append((title, body, path))

    async def copy(_ctx, text):
        copied.append(text)
        return True

    async def no_image(_self, _image):
        return True

    monkeypatch.setattr(capture.CaptureModule, "_notify", notify)
    monkeypatch.setattr(capture.CaptureModule, "_copy_image", no_image)
    monkeypatch.setattr(capture, "copy_text", copy)
    return bin_, notes, copied


def scenario(env: Environment, body) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    async def main() -> None:
        manager = ModuleManager(Registry(), Config.load(), env)
        manager.discover()
        manager.event_listeners.append(lambda mid, ev, d: mid == "capture" and ev == "captured" and events.append(dict(d)))
        await manager.set_enabled("capture", True)

        async def call(action: str, **params: Any):
            return await manager.call_action("capture", action, params)

        async def idle() -> None:
            for _ in range(200):
                if not (await call("status"))["busy"]:
                    return
                await asyncio.sleep(0.02)
            raise AssertionError("toujours occupé")

        await body(manager, call, idle)
        await manager.stop()

    asyncio.run(main())
    return events


def test_capture_is_saved_once_and_cleaned(setup, env, tmp_path: Path, monkeypatch) -> None:
    _bin, notes, _copied = setup
    pictures = tmp_path / "images"
    modes: list[str] = []

    async def take(self, mode):
        modes.append(mode)
        self._portal_file = ""
        target = tmp_path / "run/brut.png"
        target.write_bytes(PNG)
        return target

    monkeypatch.setattr(capture.CaptureModule, "_take", take)

    async def body(manager, call, idle):
        manager.set_setting("capture", "folder", str(pictures))
        assert (await call("area"))["started"] and not (await call("window"))["started"]
        await idle()
        await call("screen")
        await idle()
        manager.set_setting("capture", "save", False)
        manager.set_setting("capture", "copy", False)
        await call("window")
        await idle()

    events = scenario(env, body)
    files = sorted(pictures.iterdir())
    assert len(files) == 2 and all(f.read_bytes() == PNG and f.name.startswith("Capture du ") for f in files)
    assert modes == ["area", "screen", "window"] and not (tmp_path / "run/brut.png").exists()
    assert [e["status"] for e in events] == ["ok", "ok", "error"] and notes[0][0] == "Capture copiée"


def test_text_is_read_offline(setup, env, tmp_path: Path, monkeypatch) -> None:
    bin_, notes, copied = setup

    async def take(self, _mode):
        target = tmp_path / "run/brut.png"
        target.write_bytes(PNG)
        return target

    monkeypatch.setattr(capture.CaptureModule, "_take", take)
    monkeypatch.setattr(ocr.shutil, "which", lambda name: str(bin_ / name) if (bin_ / name).exists() else None)

    async def body(manager, call, idle):
        assert manager.state("capture").notice and not (await call("status"))["ocr"]
        with pytest.raises(ActionError, match="Tesseract"):
            await call("text")
        fake_tesseract(bin_)
        assert (await call("status"))["ocr"] and not manager.state("capture").notice  # installé en cours de route
        await call("text")
        await idle()
        manager.set_setting("capture", "keep_lines", False)
        await call("text")
        await idle()
        fake_tesseract(bin_, "  \n\f")
        await call("text")
        await idle()

    events = scenario(env, body)
    assert copied == ["Texte lu\nsur deux lignes", "Texte lu sur deux lignes"]
    assert (bin_ / "recu").read_bytes() == PNG and "-l fra+eng" in (bin_ / "args").read_text()
    assert [e["status"] for e in events] == ["ok", "ok", "empty"] and notes[-1][0] == "Aucun texte trouvé"
    assert not (tmp_path / "run/brut.png").exists()


def test_extension_answers_and_old_extension_falls_back(setup, env, tmp_path: Path, monkeypatch) -> None:
    gnome = dataclasses.replace(env, family=capture.Family.GNOME, session=SessionType.WAYLAND)
    asked: list[dict[str, Any]] = []
    portal: list[int] = []

    async def present(_self):
        return True

    async def by_portal(self):
        portal.append(1)
        raise capture.CaptureCancelled

    monkeypatch.setattr(capture.CaptureModule, "_shell_present", present)
    monkeypatch.setattr(capture.CaptureModule, "_portal", by_portal)
    monkeypatch.setattr(capture, "ACK_TIMEOUT", 0.2)

    async def body(manager, call, idle):
        manager.set_setting("capture", "folder", str(tmp_path / "images"))
        manager.event_listeners.append(lambda mid, ev, d: ev == "capture-request" and asked.append(dict(d)))

        async def answer(**params):
            await call("area")
            await asyncio.sleep(0.05)
            request = asked[-1]
            await call("ack", token=request["token"])
            if params.get("status") == "ok":
                Path(request["path"]).write_bytes(params.pop("data", PNG))
            await call("taken", token="faux", status="ok")  # un autre jeton ne compte pas
            await call("taken", token=request["token"], **params)
            await idle()

        await answer(status="ok")
        await answer(status="cancelled")
        await answer(status="error", message="Aucune fenêtre active")
        await answer(status="ok", data=b"pas une image")
        assert not portal
        await call("area")  # personne n'accuse réception
        await idle()
        assert portal == [1]

    events = scenario(gnome, body)
    assert [e["status"] for e in events] == ["ok", "cancelled", "error", "error", "cancelled"]
    assert not list((tmp_path / "run/saturn").glob("*.png"))


def test_x11_capture_goes_through_the_qt_interface(setup, env, tmp_path: Path, monkeypatch) -> None:
    """Sous X11 sans portail de capture, l'interface Qt fige l'écran et dépose l'image."""
    x11 = dataclasses.replace(env, family=capture.Family.OTHER, session=SessionType.X11)
    asked: list[dict[str, Any]] = []
    portal: list[int] = []

    async def present():
        return True

    async def by_portal(self):
        portal.append(1)
        raise capture.CaptureCancelled

    monkeypatch.setattr(capture, "ui_present", present)
    monkeypatch.setattr(capture.CaptureModule, "_portal", by_portal)
    monkeypatch.setattr(capture, "ACK_TIMEOUT", 0.2)

    async def body(manager, call, idle):
        manager.set_setting("capture", "folder", str(tmp_path / "images"))
        manager.event_listeners.append(lambda mid, ev, d: ev == "capture-request" and asked.append(dict(d)))
        await call("window")
        await asyncio.sleep(0.05)
        request = asked[-1]
        assert request["by"] == "ui" and request["mode"] == "window" and request["copy"] is False
        await call("ack", token=request["token"])
        Path(request["path"]).write_bytes(PNG)
        await call("taken", token=request["token"], status="ok")
        await idle()
        assert not portal

    events = scenario(x11, body)
    assert [e["status"] for e in events] == ["ok"]
    assert len(list((tmp_path / "images").glob("*.png"))) == 1
