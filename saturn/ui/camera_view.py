"""Type QML ``CameraFrame`` : montre l'image écrite par le module Miroir."""

from __future__ import annotations

from PySide6.QtCore import Property, QRectF, QSize, QTimer, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

QML_IMPORT_NAME = "Saturn.Camera"
QML_IMPORT_MAJOR_VERSION = 1
FRAME_MS = 33


@QmlElement
class CameraFrame(QQuickPaintedItem):
    sourceChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._path = ""
        self._size = QSize()
        self._image = QImage()
        self._timer = QTimer(self, interval=FRAME_MS)
        self._timer.timeout.connect(self._read)

    def _get_path(self) -> str:
        return self._path

    def _set_path(self, path: str) -> None:
        if path == self._path:
            return
        self._path = path
        self._image = QImage()
        if path:
            self._timer.start()
        else:
            self._timer.stop()
        self.update()
        self.sourceChanged.emit()

    def _get_size(self) -> QSize:
        return self._size

    def _set_size(self, size: QSize) -> None:
        self._size = size
        self.sourceChanged.emit()

    #: Fichier à lire, vide pour s'arrêter.
    path = Property(str, _get_path, _set_path, notify=sourceChanged)
    frameSize = Property(QSize, _get_size, _set_size, notify=sourceChanged)

    def _read(self) -> None:
        width, height = self._size.width(), self._size.height()
        if width <= 0 or height <= 0 or not self.isVisible():
            return
        try:
            with open(self._path, "rb") as file:
                data = file.read(width * height * 4)
        except OSError:
            return
        if len(data) == width * height * 4:
            # copy() : l'image ne doit pas dépendre de la durée de vie de « data ».
            self._image = QImage(data, width, height, width * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()
            self.update()

    def paint(self, painter: QPainter) -> None:
        if not self._image.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(QRectF(0, 0, self.width(), self.height()), self._image)
