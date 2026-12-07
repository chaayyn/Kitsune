"""Rendu de l'éditeur de capture : les annotations sont rejouées sur l'image d'origine.

Les coordonnées sont celles de l'image (pixels). Opérations :
``arrow`` (x1, y1, x2, y2), ``rect`` / ``blur`` / ``hide`` (x, y, w, h), ``text`` (x, y, text, size),
avec ``color`` et ``width`` pour ce qui se dessine. Le recadrage s'applique en dernier.
"""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QLineF, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF

#: Taille des pavés du flou : assez gros pour qu'un texte ne se lise plus.
PIXEL = 14


def _rect(op: dict[str, Any], image: QImage) -> QRect:
    x, y = float(op.get("x", 0)), float(op.get("y", 0))
    w, h = float(op.get("w", 0)), float(op.get("h", 0))
    if w < 0:
        x, w = x + w, -w
    if h < 0:
        y, h = y + h, -h
    return QRect(round(x), round(y), round(w), round(h)).intersected(image.rect())


def _pixelate(image: QImage, area: QRect) -> QImage:
    if area.isEmpty():
        return QImage()
    small = image.copy(area).scaled(max(1, area.width() // PIXEL), max(1, area.height() // PIXEL),
                                    Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return small.scaled(area.width(), area.height(), Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation)


def _arrow(painter: QPainter, op: dict[str, Any], scale: float) -> None:
    color = QColor(str(op.get("color", "#ff5f52")))
    width = float(op.get("width", 5)) * scale
    line = QLineF(float(op["x1"]), float(op["y1"]), float(op["x2"]), float(op["y2"]))
    if line.length() < 2:
        return
    head = max(14.0 * scale, width * 3.2)
    angle = math.atan2(line.dy(), line.dx())
    tip = line.p2()
    left = tip - QPointF(head * math.cos(angle - math.pi / 7), head * math.sin(angle - math.pi / 7))
    right = tip - QPointF(head * math.cos(angle + math.pi / 7), head * math.sin(angle + math.pi / 7))
    shaft_end = tip - QPointF(head * 0.8 * math.cos(angle), head * 0.8 * math.sin(angle))
    painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QLineF(line.p1(), shaft_end))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPolygon(QPolygonF([tip, left, right]))


def render(source: QImage, ops: list[dict[str, Any]], crop: dict[str, Any] | None = None) -> QImage:
    image = source.convertToFormat(QImage.Format.Format_ARGB32)
    # L'épaisseur suit la taille de l'image : une flèche se voit sur un écran 4K comme sur un petit.
    scale = max(1.0, max(image.width(), image.height()) / 1600)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    for op in ops:
        kind = op.get("type")
        if kind == "blur":
            area = _rect(op, image)
            painter.drawImage(area.topLeft(), _pixelate(image, area))
        elif kind == "hide":
            painter.fillRect(_rect(op, image), QColor("#000000"))
        elif kind == "rect":
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(str(op.get("color", "#ff5f52"))), float(op.get("width", 5)) * scale))
            painter.drawRoundedRect(QRectF(_rect(op, image)), 6 * scale, 6 * scale)
        elif kind == "arrow":
            _arrow(painter, op, scale)
        elif kind == "text" and str(op.get("text", "")).strip():
            font = QFont("Space Grotesk")
            font.setPixelSize(round(float(op.get("size", 28)) * scale))
            font.setWeight(QFont.Weight.Bold)
            path = QPainterPath()
            path.addText(QPointF(float(op["x"]), float(op["y"])), font, str(op["text"]))
            # Contour sombre : le texte reste lisible sur un fond clair comme sur un sombre.
            painter.setPen(QPen(QColor(0, 0, 0, 170), 4 * scale, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.fillPath(path, QColor(str(op.get("color", "#ffffff"))))
    painter.end()
    if crop:
        area = _rect(crop, image)
        if not area.isEmpty():
            image = image.copy(area)
    return image


def to_data_url(image: QImage) -> str:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return "data:image/png;base64," + data.toBase64().toStdString()


def save_next_to(original: Path, image: QImage) -> Path:
    """« <nom> annotée.png » à côté de l'original, sans jamais remplacer un fichier."""
    folder = original.parent if original.parent.is_dir() else Path.home()
    stem = original.stem.removesuffix(" annotée")
    for number in range(1, 1000):
        target = folder / (f"{stem} annotée.png" if number == 1 else f"{stem} annotée ({number}).png")
        if not target.exists():
            if not image.save(str(target), "PNG"):
                raise OSError("écriture impossible")
            return target
    raise OSError(f"aucun nom libre ({time.strftime('%H%M%S')})")
