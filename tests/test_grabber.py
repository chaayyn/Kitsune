"""Capture et pipette de l'interface sous X11 : calculs et écriture du fichier (sans écran)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage

from saturn.ui import grabber


def _image(ratio: float = 1.0) -> QImage:
    image = QImage(int(40 * ratio), int(20 * ratio), QImage.Format.Format_RGB32)
    image.fill(QColor("#101820"))
    for x in range(int(20 * ratio), int(40 * ratio)):
        for y in range(image.height()):
            image.setPixel(x, y, QColor("#E8B44A").rgb())
    image.setDevicePixelRatio(ratio)
    return image


def test_selection_ignores_a_plain_click() -> None:
    assert grabber.selection(QPoint(5, 5), QPoint(7, 6)) is None
    assert grabber.selection(QPoint(30, 20), QPoint(10, 4)) == QRect(10, 4, 20, 16)


@pytest.mark.parametrize("ratio", [1.0, 2.0])
def test_crop_and_color_follow_the_pixel_ratio(ratio: float) -> None:
    image = _image(ratio)
    assert grabber.color_at(image, QPoint(5, 5)) == "#101820"
    assert grabber.color_at(image, QPoint(25, 5)) == "#E8B44A"
    assert grabber.color_at(image, QPoint(500, -3)) == "#E8B44A"  # bord de l'écran
    part = grabber.crop(image, QRect(20, 0, 10, 10))
    assert (part.width(), part.height()) == (int(10 * ratio), int(10 * ratio))
    assert QColor(part.pixel(0, 0)).name().upper() == "#E8B44A"


def test_topmost_frame_wins() -> None:
    frames = [QRect(100, 100, 50, 50), QRect(0, 0, 400, 300)]  # de la plus haute à la plus basse
    assert grabber.frame_at(frames, QPoint(120, 120)) == frames[0]
    assert grabber.frame_at(frames, QPoint(10, 10)) == frames[1]
    assert grabber.frame_at(frames, QPoint(900, 10)) is None


def test_capture_target_only_where_the_daemon_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    good = tmp_path / "saturn" / f"capture-{'a' * 32}.png"
    assert grabber.capture_target(str(good)) == good
    for bad in (tmp_path / "saturn" / "notes.png", tmp_path / "autre" / good.name,
                Path("saturn") / good.name, tmp_path / "saturn" / f"capture-{'a' * 32}.png.sh"):
        assert grabber.capture_target(str(bad)) is None


def test_write_png_never_overwrites_nor_follows_links(tmp_path: Path) -> None:
    target = tmp_path / "capture.png"
    grabber.write_png(target, _image())
    assert target.read_bytes().startswith(b"\x89PNG") and (target.stat().st_mode & 0o777) == 0o600
    with pytest.raises(FileExistsError):
        grabber.write_png(target, _image())
    victim = tmp_path / "victime"
    victim.write_text("intact")
    link = tmp_path / "lien.png"
    os.symlink(victim, link)
    with pytest.raises(OSError):
        grabber.write_png(link, _image())
    assert victim.read_text() == "intact"
