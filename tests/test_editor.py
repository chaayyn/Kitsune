from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtGui")

from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from saturn.ui import editor  # noqa: E402


@pytest.fixture
def qt_app() -> QGuiApplication:
    return QGuiApplication.instance() or QGuiApplication([])


def sample() -> QImage:
    image = QImage(400, 200, QImage.Format.Format_ARGB32)
    image.fill(QColor("#ffffff"))
    for x in range(0, 400, 2):  # des rayures : un flou doit les effacer
        for y in range(200):
            image.setPixelColor(x, y, QColor("#000000"))
    return image


def test_annotations_are_burnt_in(qt_app, tmp_path: Path) -> None:
    image = sample()
    out = editor.render(image, [
        {"type": "hide", "x": 10, "y": 10, "w": 50, "h": 50},
        {"type": "blur", "x": 100, "y": 10, "w": 112, "h": 56},
        {"type": "rect", "x": 250, "y": 20, "w": 100, "h": 60, "color": "#3478f6"},
        {"type": "arrow", "x1": 20, "y1": 180, "x2": 200, "y2": 120, "color": "#ff5f52"},
        {"type": "text", "x": 230, "y": 170, "text": "Ici", "color": "#ffd23f"},
    ])
    assert out.size() == image.size()
    assert out.pixelColor(30, 30) == QColor("#000000")  # masqué
    # Flouté : les rayures noir/blanc deviennent un gris uni.
    grey = out.pixelColor(150, 30)
    assert 60 < grey.red() < 200 and abs(out.pixelColor(151, 30).red() - grey.red()) < 30
    assert out.pixelColor(250, 50).blue() > 200  # bord du cadre
    reds = sum(1 for x in range(20, 200, 4) for y in range(110, 190, 4) if out.pixelColor(x, y).red() > 200 and out.pixelColor(x, y).green() < 140)
    assert reds > 5  # la flèche
    cropped = editor.render(image, [], {"x": 300, "y": 150, "w": -200, "h": -100})  # tracé à l'envers
    assert (cropped.width(), cropped.height()) == (200, 100)
    original = tmp_path / "Capture du 6.png"
    image.save(str(original))
    first, second = editor.save_next_to(original, out), editor.save_next_to(original, out)
    assert first.name == "Capture du 6 annotée.png" and second.name == "Capture du 6 annotée (2).png"
    assert editor.to_data_url(cropped).startswith("data:image/png;base64,")
