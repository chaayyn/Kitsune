"""Capture d'écran et pipette sous X11, sans portail ni outil externe.

X11 laisse toute appli lire l'écran : on fige chaque écran dans une image, on la pose en plein écran
par-dessus le bureau, et l'utilisateur choisit une zone, une fenêtre ou un point. Rien ne tourne
entre deux demandes. (Sous Wayland, c'est l'extension GNOME ou le portail qui s'en chargent.)
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import re
from pathlib import Path
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPen, QPixmap, QScreen
from PySide6.QtWidgets import QWidget

from saturn import paths

log = logging.getLogger(__name__)

ACCENT = QColor("#3478F6")
VEIL = QColor(0, 0, 0, 110)
#: Loupe de la pipette : pixels de part et d'autre du point visé, et taille d'un pixel agrandi.
LOUPE_RADIUS = 5
LOUPE_ZOOM = 11
#: Une zone plus petite est un clic manqué, pas une sélection.
MIN_AREA = 4
#: Le temps que le panneau ou le menu de Saturn disparaisse avant de figer l'écran.
GRAB_DELAY_MS = 300
CAPTURE_NAME = re.compile(r"capture-[0-9a-f]{32}\.png")

Done = Callable[[str, Any], None]  # (statut, image ou couleur) ; statut ok ou cancelled


# -- fenêtres posées sur l'écran (pour viser une fenêtre) ------------------------------------------


class _Attributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
        ("border_width", ctypes.c_int), ("depth", ctypes.c_int), ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong), ("class_", ctypes.c_int), ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int), ("backing_store", ctypes.c_int), ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong), ("save_under", ctypes.c_int), ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int), ("map_state", ctypes.c_int), ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int), ("screen", ctypes.c_void_p),
    ]


IS_VIEWABLE = 2


def window_frames() -> list[QRect]:
    """Cadres des fenêtres visibles, de la plus haute à la plus basse (coordonnées X11).

    Les enfants directs de la racine sont, avec un gestionnaire de fenêtres, les cadres décorés.
    Les menus et bulles (override-redirect) sont laissés de côté. Liste vide si libX11 manque.
    """
    name = ctypes.util.find_library("X11")
    if not name:
        return []
    try:
        x11 = ctypes.CDLL(name)
    except OSError:
        return []
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                               ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
                               ctypes.POINTER(ctypes.c_uint)]
    x11.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_Attributes)]
    x11.XFree.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        return []
    frames: list[QRect] = []
    try:
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        children, count = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
        if not x11.XQueryTree(display, x11.XDefaultRootWindow(display), ctypes.byref(root), ctypes.byref(parent),
                              ctypes.byref(children), ctypes.byref(count)):
            return []
        try:
            for index in range(count.value):  # de bas en haut
                attributes = _Attributes()
                if not x11.XGetWindowAttributes(display, children[index], ctypes.byref(attributes)):
                    continue
                if attributes.map_state != IS_VIEWABLE or attributes.override_redirect:
                    continue
                border = attributes.border_width
                frames.append(QRect(attributes.x, attributes.y, attributes.width + 2 * border,
                                    attributes.height + 2 * border))
        finally:
            if children:
                x11.XFree(children)
    finally:
        x11.XCloseDisplay(display)
    frames.reverse()
    return frames


def frame_at(frames: list[QRect], point: QPoint) -> QRect | None:
    return next((frame for frame in frames if frame.contains(point)), None)


def span(start: QPoint, end: QPoint) -> QRect:
    """Rectangle entre deux points, dans n'importe quel sens."""
    return QRect(min(start.x(), end.x()), min(start.y(), end.y()), abs(end.x() - start.x()), abs(end.y() - start.y()))


def selection(start: QPoint, end: QPoint) -> QRect | None:
    """Rectangle tiré à la souris ; ``None`` pour un simple clic."""
    rect = span(start, end)
    return rect if rect.width() >= MIN_AREA and rect.height() >= MIN_AREA else None


def crop(image: QImage, rect: QRect) -> QImage:
    """``rect`` en pixels logiques de l'écran ; l'image peut être plus fine (écran HiDPI)."""
    ratio = image.devicePixelRatio()
    return image.copy(QRect(round(rect.x() * ratio), round(rect.y() * ratio),
                            round(rect.width() * ratio), round(rect.height() * ratio)))


def color_at(image: QImage, point: QPoint) -> str:
    ratio = image.devicePixelRatio()
    x = min(max(round(point.x() * ratio), 0), image.width() - 1)
    y = min(max(round(point.y() * ratio), 0), image.height() - 1)
    return QColor(image.pixel(x, y)).name().upper()


def capture_target(path: str) -> Path | None:
    """Le démon dit où poser l'image : seulement un nom qu'il a fabriqué, dans son dossier (comme lui)."""
    target = Path(path)
    if not target.is_absolute() or not CAPTURE_NAME.fullmatch(target.name) or target.parent.name != "saturn":
        return None
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    allowed = {Path(runtime) / "saturn"} if runtime else set()
    allowed.add(Path(paths.cache_dir()) / "saturn")
    return target if target.parent in allowed else None


def write_png(target: Path, image: QImage) -> None:
    """Fichier neuf seulement (pas de lien suivi, pas d'écrasement), lisible par l'utilisateur seul."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise OSError("encodage PNG impossible")
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(bytes(data))


# -- voile plein écran ---------------------------------------------------------------------------------


class _Veil(QWidget):
    """Un par écran : l'image figée de cet écran, et ce que l'utilisateur vise dessus."""

    def __init__(self, session: GrabSession, screen: QScreen, image: QImage) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.X11BypassWindowManagerHint | Qt.WindowType.Tool)
        self.session = session
        self.image = image
        self.pixmap = QPixmap.fromImage(image)
        self.origin = screen.geometry().topLeft()
        self.start: QPoint | None = None
        self.pointer: QPoint | None = None
        self.setWindowTitle("Saturn — Capture")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())

    # Évènements
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.session.finish("cancelled", None)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.session.mode == "area":
            self.session.finish("ok", self.image)  # Entrée sans zone : tout l'écran

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.session.finish("cancelled", None)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = event.position().toPoint()
        if self.session.mode == "pick":
            self.session.finish("ok", color_at(self.image, point))
        elif self.session.mode == "window":
            frame = self._frame(point)
            if frame is not None:
                self.session.finish("ok", crop(self.image, frame))
        else:
            self.start = point

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self.session.pointer_moved(self)
        self.pointer = event.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.start is None or self.session.mode != "area":
            return
        rect = selection(self.start, event.position().toPoint())
        self.start = None
        if rect is None:
            self.update()
            return
        self.session.finish("ok", crop(self.image, rect.intersected(self.rect())))

    def leaveEvent(self, _event: Any) -> None:
        self.pointer = None
        self.update()

    # Dessin
    def _frame(self, point: QPoint) -> QRect | None:
        frame = frame_at(self.session.frames, point + self.origin)
        return frame.translated(-self.origin).intersected(self.rect()) if frame is not None else None

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self.pixmap)
        mode = self.session.mode
        if mode == "pick":
            if self.pointer is not None:
                self._loupe(painter, self.pointer)
            return
        lit: QRect | None = None
        if mode == "window" and self.pointer is not None:
            lit = self._frame(self.pointer)
        elif mode == "area" and self.start is not None and self.pointer is not None:
            lit = span(self.start, self.pointer)
        if lit is None:
            painter.fillRect(self.rect(), VEIL)
            self._hint(painter)
            return
        # Voile autour de la zone, zone nette au milieu.
        for part in (QRect(0, 0, self.width(), lit.top()), QRect(0, lit.bottom() + 1, self.width(), self.height()),
                     QRect(0, lit.top(), lit.left(), lit.height()),
                     QRect(lit.right() + 1, lit.top(), self.width(), lit.height())):
            painter.fillRect(part, VEIL)
        painter.setPen(QPen(ACCENT, 2))
        painter.drawRect(lit.adjusted(1, 1, -1, -1))
        if mode == "area":
            self._label(painter, f"{lit.width()} × {lit.height()}", lit.bottomLeft() + QPoint(0, 8))

    def _hint(self, painter: QPainter) -> None:
        text = ("Tirez une zone · Entrée : tout l'écran · Échap : annuler" if self.session.mode == "area"
                else "Cliquez une fenêtre · Échap : annuler")
        self._label(painter, text, QPoint(self.width() // 2, 28), centered=True)

    def _label(self, painter: QPainter, text: str, at: QPoint, centered: bool = False) -> None:
        font = QFont(painter.font())
        font.setPixelSize(13)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 20
        box = QRect(at.x() - (width // 2 if centered else 0), at.y(), width, 26)
        box.moveLeft(min(max(box.left(), 4), self.width() - box.width() - 4))
        box.moveTop(min(max(box.top(), 4), self.height() - box.height() - 4))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 10, 12, 230))
        painter.drawRoundedRect(box, 6, 6)
        painter.setPen(QColor("#F2F2F2"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _loupe(self, painter: QPainter, point: QPoint) -> None:
        cells = 2 * LOUPE_RADIUS + 1
        side = cells * LOUPE_ZOOM
        source = crop(self.image, QRect(point.x() - LOUPE_RADIUS, point.y() - LOUPE_RADIUS, cells, cells))
        box = QRect(point + QPoint(24, 24), QRect(0, 0, side, side).size())
        if box.right() > self.width():
            box.moveRight(point.x() - 24)
        if box.bottom() + 30 > self.height():
            box.moveBottom(point.y() - 24 - 30)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(box, source)
        painter.setPen(QPen(QColor(255, 255, 255, 200), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        middle = box.topLeft() + QPoint(LOUPE_RADIUS * LOUPE_ZOOM, LOUPE_RADIUS * LOUPE_ZOOM)
        painter.drawRect(QRect(middle, QRect(0, 0, LOUPE_ZOOM, LOUPE_ZOOM).size()))
        painter.setPen(QPen(ACCENT, 2))
        painter.drawRect(box)
        hex_value = color_at(self.image, point)
        self._label(painter, hex_value, box.bottomLeft() + QPoint(0, 6))


class GrabSession:
    """Une demande : fige les écrans, attend le choix, rend la main par ``done`` une seule fois."""

    def __init__(self, mode: str, done: Done) -> None:
        self.mode = mode  # pick, area, window ou screen
        self.done: Done | None = done
        self.frames: list[QRect] = []
        self.veils: list[_Veil] = []
        self._focused: _Veil | None = None

    def begin(self) -> None:
        try:
            self._begin()
        except Exception as exc:  # noqa: BLE001 - une erreur ne doit pas bloquer les demandes suivantes
            log.exception("Capture X11")
            self.finish("error", f"Capture impossible : {exc}")

    def _begin(self) -> None:
        screens = QGuiApplication.screens()
        if self.mode == "screen":
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            self.finish("ok", screen.grabWindow(0).toImage())
            return
        if self.mode == "window":
            self.frames = window_frames()
            if not self.frames:
                self.mode = "area"  # libX11 introuvable : on tire une zone
        images = [(screen, screen.grabWindow(0).toImage()) for screen in screens]
        if not images or any(image.isNull() for _screen, image in images):
            self.finish("error", "Lecture de l'écran refusée par le serveur graphique")
            return
        for screen, image in images:
            veil = _Veil(self, screen, image)
            self.veils.append(veil)
            veil.show()
        under = QGuiApplication.screenAt(QCursor.pos())
        self._focus(next((v for v, (s, _i) in zip(self.veils, images) if s is under), self.veils[0]))

    def _focus(self, veil: _Veil) -> None:
        if veil is self._focused:
            return
        self._focused = veil
        veil.activateWindow()
        veil.raise_()
        # Fenêtre hors gestionnaire : elle ne reçoit le clavier (Échap) que si on le prend.
        QTimer.singleShot(0, lambda: veil.grabKeyboard() if veil.isVisible() else None)

    def pointer_moved(self, veil: _Veil) -> None:
        self._focus(veil)

    def finish(self, status: str, value: Any) -> None:
        done, self.done = self.done, None
        for veil in self.veils:
            veil.releaseKeyboard()
            veil.close()
        self.veils = []
        if done is not None:
            done(status, value)
