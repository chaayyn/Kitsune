"""Toute l'interface QML se charge sans erreur : une faute dans une fenêtre empêche sinon Saturn de démarrer."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import subprocess  # noqa: E402

from gi.repository import Gio  # noqa: E402

from saturn.ui import app as ui_app  # noqa: E402
from saturn.ui.backend import Backend  # noqa: E402
from saturn.ui.client import DaemonClient  # noqa: E402
from saturn.ui.theme import Theme  # noqa: E402


@pytest.fixture
def private_bus(isolated_xdg, monkeypatch):
    """Un dbus-daemon à part : l'interface y ouvre ses connexions, il est tué à la fin."""
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"],
                              stdout=subprocess.PIPE, text=True)
    address = daemon.stdout.readline().strip()
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    connection = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    yield connection
    daemon.kill()
    daemon.wait()


def test_main_qml_loads_without_warnings(private_bus) -> None:
    application = QApplication.instance() or QApplication([])
    problems: list[str] = []

    def handler(kind, _context, message) -> None:
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) and "qml" in message.lower():
            problems.append(message)

    previous = qInstallMessageHandler(handler)
    try:
        backend = Backend(DaemonClient(private_bus))
        theme = Theme(application)
        engine = QQmlApplicationEngine()
        context = engine.rootContext()
        context.setContextProperty("Saturn", backend)
        context.setContextProperty("Theme", theme)
        context.setContextProperty("SaturnIcon", QUrl.fromLocalFile(str(ui_app.ICONS_DIR / "saturn-symbolic.svg")))
        engine.load(QUrl.fromLocalFile(str(ui_app.QML_DIR / "Main.qml")))
        for _ in range(10):
            application.processEvents()
        assert engine.rootObjects(), problems
        # Les fenêtres ouvertes à la demande se créent aussi.
        for name, argument in (("shelf", ""), ("editor", str(ui_app.ICONS_DIR / "saturn-256.png")), ("media", ""),
                               ("media", str(ui_app.ICONS_DIR / "saturn-256.png")), ("pin", str(ui_app.ICONS_DIR / "saturn-256.png"))):
            backend.openWindow(name, argument)
            for _ in range(10):
                application.processEvents()
        assert problems == []
        del engine
    finally:
        qInstallMessageHandler(previous)
