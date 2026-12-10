"""Pont entre le QML et le démon : état, modèles et commandes.

Exposé au QML sous le nom ``Saturn``. Toute la logique métier reste dans
``saturnd`` ; ici on ne fait que relayer, mettre en forme et signaler les erreurs.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import shiboken6
from gi.repository import Gio, GLib
from PySide6.QtCore import Property, QBuffer, QByteArray, QIODevice, QLibraryInfo, QObject, QPoint, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QIcon, QImage
from PySide6.QtQuick import QQuickWindow

from saturn import paths
from saturn import shortcuts as shortcut_table
from saturn.ui import camera_view  # noqa: F401  (type QML)
from saturn.ui import grabber
from saturn.shell_extension import ShellWatch
from saturn.ui.client import CallError, DaemonClient
from saturn.ui.settings_nav import build_nav, fold
from saturn.ui.models import ClipboardModel, ModuleListModel, NotesModel, SettingsModel, module_status

log = logging.getLogger(__name__)

#: Délai après lequel un démarrage du démon est considéré comme raté.
START_TIMEOUT_MS = 8000


def daemon_command() -> list[str]:
    """Commande pour lancer ``saturnd`` : l'exécutable installé, sinon le paquet courant."""
    installed = shutil.which("saturnd")
    if installed:
        return [installed]
    return [sys.executable, "-m", "saturn"]


def launch_daemon() -> Path:
    """Lance le démon détaché de l'interface. Renvoie le chemin de son journal."""
    log_path = paths.ensure_dir(paths.state_dir()) / "saturnd.log"
    env = dict(os.environ)
    package_root = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [package_root, env.get("PYTHONPATH")]))
    with open(log_path, "ab") as log_file:
        subprocess.Popen(
            daemon_command(),
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=log_file,
            env=env,
            start_new_session=True,
        )
    return log_path


def coerce_setting(signature: str, value: Any) -> Any:
    """Convertit une valeur venue du QML (nombres JS en float, tableaux…) vers le type D-Bus."""
    match signature:
        case "b":
            return bool(value)
        case "x":
            number = float(value)
            if not number.is_integer():
                raise ValueError(f"{value} n'est pas un nombre entier")
            return int(number)
        case "d":
            return float(value)
        case "s":
            return str(value)
        case "as":
            if isinstance(value, str) or not isinstance(value, (list, tuple, type(None))):
                raise ValueError(f"{value!r} n'est pas une liste")
            return [str(item) for item in (value or [])]
    raise ValueError(f"Type de réglage inconnu : {signature}")


#: Marge après la fin annoncée du nettoyage avant de retirer le voile sans le démon.
CLEANING_SAFETY_MS = 5000

#: Pourquoi le mode « Rester éveillé » s'est arrêté sans qu'on le demande.
AWAKE_STOP_MESSAGES = {
    "timer": "Durée écoulée : la mise en veille est de nouveau permise.",
    "battery": "Batterie faible : « Rester éveillé » s'est arrêté.",
    "error": "« Rester éveillé » s'est arrêté : plus aucun service ne bloque la veille.",
}


#: Modules dont l'état est gardé ici : (action de lecture, évènement qui le change).
STATES = {
    "media": ("status", "changed"),
    "audio": ("status", "changed"),
    "brightness": ("status", ""),
    "displays": ("status", "changed"),
    "monitor": ("sample", ""),
    "timer": ("status", "changed"),
    "calendar": ("upcoming", "changed"),
    "agents": ("status", "changed"),
    "camera": ("status", "changed"),
    "menubar": ("layout", "changed"),
    "snippets": ("list", "changed"),
    "network": ("status", ""),
    "sensors": ("status", ""),
    "alerts": ("status", "alert"),
    "island": ("layout", "changed"),
    "shelf": ("list", "changed"),
    "recorder": ("status", "changed"),
    "media_tools": ("status", "changed"),
}

#: Pages de l'îlot que ``IslandView.qml`` sait montrer.
ISLAND_PAGES = ["home", "media", "clipboard", "system", "tools", "panel", "mixer", "timer", "calendar", "agents", "camera",
                "network", "sensors"]

#: Ce que le QML de l'îlot sait montrer, ouvrir et exécuter.
ISLAND_KNOWS = {
    "pages": ISLAND_PAGES, "opens": ["settings", "scratchpad", "command", "shelf", "media"],
    "kinds": ["page", "open", "call", "quick", "awake", "mute", "settings"],
}

#: Actions qui rendent le nouvel état de leur module.
STATE_ACTIONS = {
    "audio": {"set", "select", "route", "prefer_mic", "next_output"},
    "brightness": {"set"},
    "displays": {"set", "rename", "refresh"},
    "island": {"place", "remove", "reset"},
    "camera": {"start", "stop"},
    "snippets": {"save", "delete"},
    "timer": {"start", "pause", "resume", "add", "stop", "sw_toggle", "sw_lap", "sw_reset"},
}


class Backend(QObject):
    connectedChanged = Signal()
    startingChanged = Signal()
    infoChanged = Signal()
    currentModuleChanged = Signal()
    panelToggleRequested = Signal()
    panelShowRequested = Signal()
    settingsRequested = Signal(str)
    clipboardRequested = Signal()
    clipboardCopied = Signal()
    clipboardStateChanged = Signal()
    scratchpadRequested = Signal()
    #: Autres fenêtres (étagère, éditeur de capture, outils médias…) : nom, argument.
    windowRequested = Signal(str, str)
    scratchpadStateChanged = Signal()
    noteLoaded = Signal(int, str)  # id, texte : le QML remplace le contenu de l'éditeur
    noteExported = Signal(str)
    awakeChanged = Signal()
    cleaningChanged = Signal()
    pickerChanged = Signal()
    quickChanged = Signal()
    navChanged = Signal()
    modulesRevisionChanged = Signal()
    awakeSettingsChanged = Signal()
    recentChanged = Signal()
    statesChanged = Signal()
    shellOutdatedChanged = Signal()
    commandBarRequested = Signal()
    commandResults = Signal(str, "QVariantList")  # requête, résultats
    answered = Signal(str, str, "QVariantMap")  # module, action, réponse
    islandRequested = Signal()
    islandPageRequested = Signal(str)
    pageChanged = Signal()
    shortcutsChanged = Signal()
    notify = Signal(str, str)  # message, niveau ("error" ou "info")
    profilesChanged = Signal()

    def __init__(self, client: DaemonClient, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.client = client
        self._modules = ModuleListModel(self)
        self._settings = SettingsModel(self)
        self._clipboard = ClipboardModel(self)
        self._clip_query = ""
        self._clip_total = 0
        self._clip_visible = False
        self._clip_was_active = False
        self._notes = NotesModel(self)
        self._current_note = -1
        self._note_font = 14
        self._saving = 0
        self._edits = 0
        self._origin = f"ui-{os.getpid()}"
        self._pad_was_active = False
        self._awake: dict[str, Any] = {}
        self._awake_busy = False
        self._awake_was_running = False
        self._cleaning: dict[str, Any] = {}
        self._cleaning_was_running = False
        self._colors: list[str] = []
        self._picking_from_panel = False
        self._grab: grabber.GrabSession | None = None
        self._shortcut_values: dict[tuple[str, str], str] = {}
        self._shortcut_conflicts: dict[tuple[str, str], list[str]] = {}
        self._system_bindings: list[shortcut_table.Binding] | None = None
        self._picker_was_running = False
        self._quick: list[dict[str, Any]] = []
        self._quick_was_running = False
        self._revision = 0
        self._states: dict[str, dict[str, Any]] = {}
        self._states_revision = 0
        self._live: set[str] = set()
        self._icons: dict[str, str] = {}
        self._awake_settings: dict[str, Any] = {}
        self._recent: list[dict[str, Any]] = []
        self._presets: list[dict[str, Any]] = []
        self._profile_preview: dict[str, Any] = {}
        self._import_text = ""
        self._page = "app:general"
        self._history: list[str] = [self._page]
        self._history_at = 0
        self._nav_query = ""
        self._schemas: dict[str, list[dict[str, Any]]] = {}
        # Filet de sécurité : si le démon ne dit plus rien, le voile tombe quand même.
        self._cleaning_safety = QTimer(self, singleShot=True)
        self._cleaning_safety.timeout.connect(lambda: self._set_cleaning({}))
        self._connected = False
        self._starting = False
        self._version = ""
        self._environment: dict[str, Any] = {}
        self._current_id = ""
        self._start_timer = QTimer(self, singleShot=True, interval=START_TIMEOUT_MS)
        self._start_timer.timeout.connect(self._on_start_timeout)
        self._modules.dataChanged.connect(self._on_modules_changed)
        self._modules.modelReset.connect(self._on_modules_changed)
        self._modules.dataChanged.connect(self.clipboardStateChanged)
        self._modules.modelReset.connect(self.clipboardStateChanged)
        self._modules.rowsInserted.connect(self.clipboardStateChanged)
        for signal in (self._modules.dataChanged, self._modules.modelReset, self._modules.rowsInserted):
            signal.connect(self.scratchpadStateChanged)
            signal.connect(self.awakeChanged)
            signal.connect(self.cleaningChanged)
            signal.connect(self.pickerChanged)
            signal.connect(self.navChanged)
            signal.connect(self._bump_revision)
            signal.connect(self._sync_states)

        self._shell_outdated = False
        connection = getattr(client, "connection", None)
        self._shell_watch = ShellWatch(connection, self._on_shell) if isinstance(connection, Gio.DBusConnection) else None
        client.on_available_changed = self._on_available_changed
        client.on_module_changed = self._on_module_changed
        client.on_setting_changed = self._on_setting_changed
        client.on_module_event = self._on_module_event
        if client.available:
            self._on_available_changed(True)

    # -- extension GNOME ---------------------------------------------------------------

    @Property(bool, notify=shellOutdatedChanged)
    def shellOutdated(self) -> bool:
        """GNOME garde une ancienne extension jusqu'à la déconnexion."""
        return self._shell_outdated

    def _on_shell(self, _present: bool, outdated: bool) -> None:
        if outdated != self._shell_outdated:
            self._shell_outdated = outdated
            self.shellOutdatedChanged.emit()

    # -- propriétés ------------------------------------------------------------------

    @Property(bool, notify=connectedChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(bool, notify=startingChanged)
    def starting(self) -> bool:
        return self._starting

    @Property(QObject, constant=True)
    def modules(self) -> ModuleListModel:
        return self._modules

    @Property(QObject, constant=True)
    def settings(self) -> SettingsModel:
        return self._settings

    @Property(str, notify=infoChanged)
    def version(self) -> str:
        return self._version

    @Property(str, notify=infoChanged)
    def desktop(self) -> str:
        return str(self._environment.get("desktop", ""))

    @Property(str, notify=infoChanged)
    def session(self) -> str:
        return str(self._environment.get("session", ""))

    @Property(str, notify=currentModuleChanged)
    def currentModuleId(self) -> str:
        return self._current_id

    @Property("QVariantMap", notify=currentModuleChanged)
    def currentModule(self) -> dict[str, Any]:
        return self._modules.module(self._current_id) or {}

    @Property(QObject, constant=True)
    def clipboard(self) -> ClipboardModel:
        return self._clipboard

    @Property(bool, notify=clipboardStateChanged)
    def clipboardActive(self) -> bool:
        module = self._modules.module("clipboard")
        return bool(module and module["status"] == "running")

    @Property(bool, notify=clipboardStateChanged)
    def clipboardInstalled(self) -> bool:
        return self._modules.module("clipboard") is not None

    @Property(str, notify=clipboardStateChanged)
    def clipboardNotice(self) -> str:
        module = self._modules.module("clipboard") or {}
        return str(module.get("notice") or module.get("error") or "")

    @Property(int, notify=clipboardStateChanged)
    def clipboardTotal(self) -> int:
        return self._clip_total

    @Property(QObject, constant=True)
    def notes(self) -> NotesModel:
        return self._notes

    @Property(bool, notify=scratchpadStateChanged)
    def scratchpadActive(self) -> bool:
        module = self._modules.module("scratchpad")
        return bool(module and module["status"] == "running")

    @Property(int, notify=scratchpadStateChanged)
    def currentNoteId(self) -> int:
        return self._current_note

    @Property(int, notify=scratchpadStateChanged)
    def noteFontSize(self) -> int:
        return self._note_font

    @Property(bool, notify=scratchpadStateChanged)
    def noteSaving(self) -> bool:
        return self._saving > 0

    @Property(bool, notify=awakeChanged)
    def awakeAvailable(self) -> bool:
        module = self._modules.module("keep_awake")
        return bool(self._connected and module and module["status"] == "running")

    @Property(bool, notify=awakeChanged)
    def awakeActive(self) -> bool:
        return self.awakeAvailable and bool(self._awake.get("active"))

    @Property(float, notify=awakeChanged)
    def awakeUntil(self) -> float:
        """Fin de la session en millisecondes depuis l'epoch (0 = sans fin), pour ``Date`` en QML."""
        return float(self._awake.get("until", 0.0)) * 1000

    @Property(int, notify=awakeChanged)
    def awakeSeconds(self) -> int:
        return int(self._awake.get("seconds", 0))

    @Property(bool, notify=awakeChanged)
    def awakeDisplay(self) -> bool:
        return bool(self._awake.get("display", False))

    @Property(bool, notify=awakeChanged)
    def awakeBusy(self) -> bool:
        return self._awake_busy

    @Property(str, notify=awakeChanged)
    def awakeNotice(self) -> str:
        module = self._modules.module("keep_awake") or {}
        return str(module.get("notice") or "")

    @Property(bool, notify=cleaningChanged)
    def cleaningAvailable(self) -> bool:
        module = self._modules.module("cleaning")
        return bool(self._connected and module and module["status"] == "running")

    @Property(bool, notify=cleaningChanged)
    def cleaningActive(self) -> bool:
        """Le voile Qt est à afficher (sous GNOME, c'est l'extension qui s'en charge)."""
        return (
            self.cleaningAvailable
            and bool(self._cleaning.get("active"))
            and self._cleaning.get("surface") == "ui"
        )

    @Property(float, notify=cleaningChanged)
    def cleaningUntil(self) -> float:
        return float(self._cleaning.get("until", 0.0)) * 1000

    @Property(int, notify=cleaningChanged)
    def cleaningSeconds(self) -> int:
        return int(self._cleaning.get("seconds", 0))

    @Property(bool, notify=cleaningChanged)
    def cleaningPointerBlocked(self) -> bool:
        return bool(self._cleaning.get("block_pointer", False))

    @Property(bool, notify=pickerChanged)
    def pickerAvailable(self) -> bool:
        module = self._modules.module("color_picker")
        return bool(self._connected and module and module["status"] == "running")

    @Property("QStringList", notify=pickerChanged)
    def pickerColors(self) -> list[str]:
        """Derniers prélèvements, du plus récent au plus ancien (HEX)."""
        return list(self._colors)

    @Property("QVariantList", notify=quickChanged)
    def quickActions(self) -> list[dict[str, Any]]:
        return list(self._quick)

    @Property(int, notify=modulesRevisionChanged)
    def modulesRevision(self) -> int:
        """Change à chaque état de module : à passer à ``running()`` pour que le QML se réévalue."""
        return self._revision

    def _bump_revision(self, *_args: Any) -> None:
        self._revision += 1
        self.modulesRevisionChanged.emit()

    @Slot(str, int, result=bool)
    def running(self, module_id: str, _revision: int = 0) -> bool:
        module = self._modules.module(module_id)
        return bool(self._connected and module and module["status"] == "running")

    @Property(int, notify=statesChanged)
    def statesRevision(self) -> int:
        return self._states_revision

    @Slot(str, int, result="QVariantMap")
    def state(self, module_id: str, _revision: int = 0) -> dict[str, Any]:
        """Dernier état lu d'un module actif (média, volume, luminosité…)."""
        return dict(self._states.get(module_id, {})) if self.running(module_id) else {}

    @Slot(str)
    def loadState(self, module_id: str) -> None:
        if self.running(module_id) and module_id in STATES:
            params = ISLAND_KNOWS if module_id == "island" else {}
            self.client.call_action(
                module_id, STATES[module_id][0], params, functools.partial(self._set_state, module_id), None
            )

    @Slot(str, str, "QVariantMap")
    def act(self, module_id: str, action_name: str, params: dict[str, Any]) -> None:
        """Action dont la réponse est le nouvel état (curseurs), ou sans réponse utile."""
        if module_id == "island":
            params = {**params, **ISLAND_KNOWS}

        def done(result: dict[str, Any]) -> None:
            if action_name in STATE_ACTIONS.get(module_id, ()):
                self._set_state(module_id, result)

        self.client.call_action(module_id, action_name, dict(params), done, self._report)

    def _set_state(self, module_id: str, state: dict[str, Any]) -> None:
        if self._states.get(module_id) == state:
            return  # rien de neuf : le QML n'a pas à se refaire
        self._states[module_id] = dict(state)
        self._states_revision += 1
        self.statesChanged.emit()

    def _sync_states(self, *_args: Any) -> None:
        live = {module_id for module_id in STATES if self.running(module_id)}
        for module_id in live - self._live:
            self.loadState(module_id)
        self._live = live
        # Leur contenu dépend des modules actifs.
        self.loadState("island")
        self.loadState("menubar")

    @Property("QVariantMap", notify=awakeSettingsChanged)
    def awakeSettings(self) -> dict[str, Any]:
        return dict(self._awake_settings)

    @Property("QVariantList", notify=recentChanged)
    def recentClips(self) -> list[dict[str, Any]]:
        return list(self._recent)

    @Property("QVariantList", notify=navChanged)
    def settingsNav(self) -> list[dict[str, Any]]:
        return build_nav(self._modules.rows(), self._schemas, self._nav_query)

    @Property("QVariantList", notify=navChanged)
    def features(self) -> list[dict[str, Any]]:
        """Tous les modules, indisponibles compris, pour la page « Fonctions »."""
        return self._modules.rows()

    @Property(str, notify=pageChanged)
    def currentPage(self) -> str:
        return self._page

    @Property(bool, notify=pageChanged)
    def canGoBack(self) -> bool:
        return self._history_at > 0

    @Property(bool, notify=pageChanged)
    def canGoForward(self) -> bool:
        return self._history_at < len(self._history) - 1

    # -- raccourcis clavier --------------------------------------------------------------

    @Property("QVariantList", notify=shortcutsChanged)
    def shortcuts(self) -> list[dict[str, Any]]:
        """Tous les raccourcis de Saturn, groupés par fonction (page « Raccourcis clavier »)."""
        rows = []
        for item in shortcut_table.SHORTCUTS:
            module = self._modules.module(item.module) or {}
            if not module.get("available", False):
                continue
            value = self._shortcut_values.get((item.module, item.key), item.default)
            rows.append({
                "module": item.module, "key": item.key, "label": item.label,
                "moduleName": module.get("name", item.module), "icon": module.get("icon", "command"),
                "enabled": bool(module.get("isEnabled")), "value": value, "defaultValue": item.default,
                "display": shortcut_table.display(value), "command": item.command,
                "conflicts": self._shortcut_conflicts.get((item.module, item.key), []),
            })
        return rows

    @Slot(str, result="QVariantList")
    def shortcutConflicts(self, key: str) -> list[str]:
        """Conflits d'un raccourci du module ouvert dans les Réglages."""
        return self._shortcut_conflicts.get((self._current_id, key), [])

    @Slot(str, result=str)
    def shortcutCommand(self, key: str) -> str:
        item = shortcut_table.find(self._current_id, key)
        return item.command if item else ""

    @Slot(str, result=str)
    def foldText(self, text: str) -> str:
        """Minuscules sans accents, pour les recherches en QML."""
        return fold(text)

    @Slot(str, result=str)
    def shortcutDisplay(self, accel: str) -> str:
        return shortcut_table.display(accel)

    @Slot(int, int, result=str)
    def shortcutFromKey(self, key: int, modifiers: int) -> str:
        """« » : touche de modification seule (attendre) ; « ? » : touche inconnue ; « ! » : sans Super, Ctrl ni Alt."""
        accel = shortcut_table.from_qt(key, modifiers)
        if accel is None:
            return ""
        if not accel:
            return "?"
        return accel if shortcut_table.usable(accel) else "!"

    @Slot(str, str, str)
    def setShortcut(self, module_id: str, key: str, accel: str) -> None:
        self.client.set_setting(module_id, key, "s", accel, None, self._report)

    @Slot(str, str)
    def resetShortcut(self, module_id: str, key: str) -> None:
        self.client.reset_setting(module_id, key, None, self._report)

    @Slot(bool)
    def suspendShortcuts(self, on: bool) -> None:
        """Pendant la saisie d'une combinaison, l'extension GNOME lâche les raccourcis de Saturn :
        sinon la combinaison déclencherait la fonction au lieu d'arriver ici."""
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call("org.saturn.Shell", "/org/saturn/Shell", "org.saturn.Shell1", "SuspendShortcuts",
                     GLib.Variant("(b)", (on,)), None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None, None, None)
        except GLib.Error:
            pass  # pas d'extension (autre bureau) ou extension plus ancienne

    @Slot()
    def refreshShortcuts(self) -> None:
        """Relit les valeurs, et les raccourcis de GNOME et des extensions (conflits)."""
        if self.desktop == "gnome":
            self._system_bindings = shortcut_table.system_bindings()
        else:
            self._system_bindings = []
        modules = {item.module for item in shortcut_table.SHORTCUTS}
        for module_id in modules:
            def got(values: dict[str, Any], module_id: str = module_id) -> None:
                for item in shortcut_table.for_module(module_id):
                    if isinstance(values.get(item.key), str):
                        self._shortcut_values[(module_id, item.key)] = values[item.key]
                self._update_shortcut_conflicts()

            self.client.get_settings(module_id, got, None)

    def _update_shortcut_conflicts(self) -> None:
        self._shortcut_conflicts = shortcut_table.conflicts(self._shortcut_values, self._system_bindings or [])
        self.shortcutsChanged.emit()

    @Property(bool, constant=True)
    def hasLayerShell(self) -> bool:
        """Module QML de LayerShellQt installé (et session Wayland)."""
        folder = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath)) / "org/kde/layershell"
        return QGuiApplication.platformName() == "wayland" and folder.is_dir()

    @Property(str, constant=True)
    def dataFolder(self) -> str:
        return str(paths.data_dir())

    @Property(bool, constant=True)
    def canPosition(self) -> bool:
        """Sous Wayland, seule le compositeur place les fenêtres."""
        return QGuiApplication.platformName() != "wayland"

    # -- commandes appelées par le QML -----------------------------------------------

    @Slot()
    def togglePanel(self) -> None:
        self.panelToggleRequested.emit()

    @Slot()
    def showPanel(self) -> None:
        self.panelShowRequested.emit()

    @Slot(str)
    def openSettings(self, module_id: str = "") -> None:
        if module_id:
            self.openPage(module_id)
        if self._shell_watch is not None:
            self._shell_watch.check()
        self.refreshShortcuts()
        self.settingsRequested.emit(module_id)

    @Slot(str, result=str)
    def appIcon(self, name: str) -> str:
        """Adresse d'une icône d'application (chemin ou nom de thème), vide si introuvable."""
        if name.startswith("/"):
            return QUrl.fromLocalFile(name).toString() if os.path.isfile(name) else ""
        if name not in self._icons:
            pixmap = QIcon.fromTheme(name).pixmap(128, 128)
            data = QByteArray()
            if not pixmap.isNull():
                buffer = QBuffer(data)
                buffer.open(QIODevice.OpenModeFlag.WriteOnly)
                pixmap.save(buffer, "PNG")
            self._icons[name] = f"data:image/png;base64,{data.toBase64().toStdString()}" if data.size() else ""
        return self._icons[name]

    @Slot(str, str, "QVariantMap")
    def ask(self, module_id: str, action_name: str, params: dict[str, Any]) -> None:
        """Action dont la réponse revient par ``answered`` (pages de réglages)."""
        def done(result: dict[str, Any]) -> None:
            self.answered.emit(module_id, action_name, result)

        def failed(error: CallError) -> None:
            self._report(error)
            self.answered.emit(module_id, action_name, {"error": error.message})

        self.client.call_action(module_id, action_name, dict(params), done, failed)

    # -- barre de commande et extraits ------------------------------------------------------

    @Slot()
    def openCommandBar(self) -> None:
        if not self.running("command_bar"):
            self.notify.emit("La barre de commande est désactivée", "error")
            return
        self.client.call_action("command_bar", "prepare", {}, None, None)
        self.commandBarRequested.emit()

    @Slot(str)
    def searchCommands(self, query: str) -> None:
        self.client.call_action("command_bar", "search", {"query": query},
                                lambda answer: self.commandResults.emit(query, list(answer["results"])), None)

    @Slot("QVariantMap", bool)
    def runCommand(self, result: dict[str, Any], alternate: bool) -> None:
        """Ouvre un résultat (les éléments de l'îlot sont exécutés par le QML)."""
        kind, result_id = str(result.get("kind", "")), str(result.get("id", ""))

        def copied(answer: dict[str, Any]) -> None:
            if answer.get("text"):
                self.notify.emit(f"{answer['text']} copié", "info")

        match kind:
            case "clip":
                self.client.call_action("clipboard", "copy", {"id": int(result["clip"])}, None, self._report)
            case "snippet":
                self.insertSnippet(int(result["snippet"]), alternate)
            case "timer":
                params = {"seconds": float(result["seconds"]), "label": str(result.get("label", ""))}
                self.client.call_action("timer", "start", params, None, self._report)
            case "settings":
                self.openSettings(str(result.get("target", "")))
            case _:
                self.client.call_action("command_bar", "run", {"id": result_id, "folder": alternate}, copied, self._report)
                return
        self.client.call_action("command_bar", "used", {"id": result_id}, None, None)

    @Slot(int, bool)
    def insertSnippet(self, snippet_id: int, copy: bool = False) -> None:
        def done(answer: dict[str, Any]) -> None:
            if copy or answer.get("copied"):
                self.notify.emit(f"{answer.get('text', '')} copié", "info")

        self.client.call_action("snippets", "copy" if copy else "insert", {"id": snippet_id}, done, self._report)

    @Slot(str)
    def copyAddress(self, what: str) -> None:
        self.client.call_action("network", "copy", {"what": what},
                                lambda result: self.notify.emit(f"{result['text']} copié", "info"), self._report)

    @Slot(str)
    def openIsland(self, page: str) -> None:
        """Îlot de l'extension si elle est là, sinon le nôtre."""
        def done(connection: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            try:
                connection.call_finish(result)
            except GLib.Error:
                self.islandPageRequested.emit(page)

        self.client.connection.call(
            "org.saturn.Shell", "/org/saturn/Shell", "org.saturn.Shell1", "OpenIsland", GLib.Variant("(s)", (page,)),
            None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None, done,
        )

    @Slot()
    def toggleIsland(self) -> None:
        self.islandRequested.emit()

    @Slot(str, str)
    def runAction(self, module_id: str, action_name: str) -> None:
        self.client.call_action(module_id, action_name, {}, None, self._report)

    @Slot(str, str, bool)
    def setModuleSetting(self, module_id: str, key: str, value: bool) -> None:
        self.client.set_setting(module_id, key, "b", value, None, self._report)

    @Slot()
    def refreshRecent(self) -> None:
        if not self.clipboardActive:
            return

        def listed(result: dict[str, Any]) -> None:
            self._recent = [
                {"id": item["id"], "kind": item["kind"], "preview": item.get("preview", "")}
                for item in result.get("items", [])
            ]
            self.recentChanged.emit()

        self.client.call_action("clipboard", "list", {"limit": 5}, listed, None)

    # -- navigation des réglages ------------------------------------------------------------

    @Slot(str)
    def openPage(self, page: str) -> None:
        if page == self._page:
            return
        del self._history[self._history_at + 1:]
        self._history.append(page)
        self._history_at = len(self._history) - 1
        self._show_page(page)

    @Slot()
    def goBack(self) -> None:
        if self.canGoBack:
            self._history_at -= 1
            self._show_page(self._history[self._history_at])

    @Slot()
    def goForward(self) -> None:
        if self.canGoForward:
            self._history_at += 1
            self._show_page(self._history[self._history_at])

    @Slot(str)
    def searchSettings(self, query: str) -> None:
        if query != self._nav_query:
            self._nav_query = query
            self.navChanged.emit()

    def _show_page(self, page: str) -> None:
        self._page = page
        if page == "app:shortcuts":
            self.refreshShortcuts()
        if not page.startswith("app:"):
            self.selectModule(page)
        self.pageChanged.emit()

    def _load_schemas(self, modules: list[dict[str, Any]]) -> None:
        """Schémas de tous les modules : la recherche porte aussi sur les réglages."""
        def store(module_id: str, schema: list[dict[str, Any]]) -> None:
            self._schemas[module_id] = schema
            self.navChanged.emit()

        for module in modules:
            module_id = str(module["id"])
            if module_id not in self._schemas:
                self.client.get_settings_schema(module_id, functools.partial(store, module_id), None)

    @Slot()
    def openDataFolder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.ensure_dir(paths.data_dir()))))

    # -- presse-papiers ----------------------------------------------------------------

    @Slot()
    def openClipboard(self) -> None:
        self.clipboardRequested.emit()
        self.searchClipboard(self._clip_query)

    @Slot(bool)
    def setClipboardVisible(self, visible: bool) -> None:
        self._clip_visible = visible

    @Slot(str)
    def searchClipboard(self, query: str) -> None:
        self._clip_query = query
        if not (self._connected and self.clipboardActive):
            self._clipboard.clear()
            return

        def done(result: dict[str, Any]) -> None:
            if query == self._clip_query:
                self._clipboard.load(result.get("items", []))
                self._clip_total = int(result.get("total", 0))
                self.clipboardStateChanged.emit()

        self.client.call_action("clipboard", "list", {"query": query, "limit": 200}, done, self._report)

    @Slot(int)
    def copyEntry(self, entry_id: int) -> None:
        self.client.call_action(
            "clipboard", "copy", {"id": entry_id}, lambda _r: self.clipboardCopied.emit(), self._report
        )

    @Slot(int, bool)
    def pinEntry(self, entry_id: int, pinned: bool) -> None:
        self.client.call_action("clipboard", "pin", {"id": entry_id, "pinned": pinned}, None, self._report)

    @Slot(int)
    def deleteEntry(self, entry_id: int) -> None:
        self.client.call_action("clipboard", "delete", {"id": entry_id}, None, self._report)

    @Slot()
    def clearClipboard(self) -> None:
        self.client.call_action("clipboard", "clear", {"keep_pinned": True}, None, self._report)

    # -- bloc-notes ------------------------------------------------------------------------

    # -- éditeur de capture -------------------------------------------------------------

    @Slot(str, str, str, result=str)
    def renderEdit(self, path: str, ops: str, crop: str) -> str:
        """Aperçu de l'image annotée (adresse data:), sans le recadrage : il se montre à part."""
        from saturn.ui import editor

        source = QImage(path)
        if source.isNull():
            return ""
        return editor.to_data_url(editor.render(source, json.loads(ops or "[]"), None))

    @Slot(str, str, str, str, result=str)
    def exportEdit(self, path: str, ops: str, crop: str, mode: str) -> str:
        """``copy``, ``save`` ou ``pin`` : rend l'image finale ; rend le chemin écrit, ou un message."""
        from saturn.ui import editor

        source = QImage(path)
        if source.isNull():
            return ""
        image = editor.render(source, json.loads(ops or "[]"), json.loads(crop) if crop else None)
        if mode == "copy":
            QGuiApplication.clipboard().setImage(image)
            return "copied"
        target = editor.save_next_to(Path(path), image)
        if mode == "pin":
            self.windowRequested.emit("pin", str(target))
        return str(target)

    @Slot(bool, result="QVariantList")
    def pickFiles(self, pictures: bool) -> list[str]:
        """Sélecteur de fichiers du bureau (Qt Widgets : QtQuick.Dialogs n'est pas toujours installé)."""
        from PySide6.QtWidgets import QFileDialog

        filters = ("Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)" if pictures
                   else "Vidéos (*.mkv *.webm *.mp4 *.mov *.avi *.ogv)")
        if pictures:
            chosen, _ = QFileDialog.getOpenFileNames(None, "Choisir des images", str(Path.home()), filters)
            return list(chosen)
        chosen, _ = QFileDialog.getOpenFileName(None, "Choisir une vidéo", str(Path.home()), filters)
        return [chosen] if chosen else []

    @Slot(bool, result=str)
    def pickPath(self, folder: bool) -> str:
        """Un fichier ou un dossier, pour le menu radial."""
        from PySide6.QtWidgets import QFileDialog

        if folder:
            return QFileDialog.getExistingDirectory(None, "Choisir un dossier", str(Path.home()))
        chosen, _ = QFileDialog.getOpenFileName(None, "Choisir un fichier", str(Path.home()))
        return chosen

    @Slot(str)
    def revealFile(self, path: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    @Slot(str, str)
    def openWindow(self, name: str, argument: str = "") -> None:
        self.windowRequested.emit(name, argument)

    @Slot()
    def openScratchpad(self) -> None:
        self.scratchpadRequested.emit()
        self._reload_notes(select=self._current_note)
        self.client.get_settings("scratchpad", self._apply_pad_settings, None)

    @Slot(int)
    def selectNote(self, note_id: int) -> None:
        if note_id == self._current_note:
            return
        self._current_note = note_id
        self.scratchpadStateChanged.emit()
        self._load_note(note_id)

    @Slot()
    def createNote(self) -> None:
        def created(result: dict[str, Any]) -> None:
            self._reload_notes(select=int(result["id"]))

        self.client.call_action("scratchpad", "create", {"origin": self._origin}, created, self._report)

    @Slot(int, str)
    def saveNote(self, note_id: int, body: str) -> None:
        self._saving += 1
        self._edits += 1
        self.scratchpadStateChanged.emit()

        def finished(_result: Any = None) -> None:
            self._saving -= 1
            self.scratchpadStateChanged.emit()
            self._reload_notes()

        def failed(error: CallError) -> None:
            self._saving -= 1
            self.scratchpadStateChanged.emit()
            self._report(error)

        self.client.call_action(
            "scratchpad", "save", {"id": note_id, "body": body, "origin": self._origin}, finished, failed
        )

    @Slot(int)
    def deleteNote(self, note_id: int) -> None:
        ids = self._notes.ids()
        neighbour = -1
        if note_id in ids and len(ids) > 1:
            index = ids.index(note_id)
            neighbour = ids[index + 1] if index + 1 < len(ids) else ids[index - 1]

        def deleted(_result: Any) -> None:
            self._reload_notes(select=neighbour)

        self.client.call_action("scratchpad", "delete", {"id": note_id, "origin": self._origin}, deleted, self._report)

    @Slot(int)
    def exportNote(self, note_id: int) -> None:
        def exported(result: dict[str, Any]) -> None:
            self.noteExported.emit(str(result["path"]))
            self.notify.emit(f"Exportée dans {result['path']}", "info")

        self.client.call_action("scratchpad", "export", {"id": note_id}, exported, self._report)

    def _reload_notes(self, select: int = -1) -> None:
        if not (self._connected and self.scratchpadActive):
            self._notes.clear()
            return

        edits = self._edits

        def listed(result: dict[str, Any]) -> None:
            self._notes.load(result.get("notes", []))
            ids = self._notes.ids()
            target = select if select in ids else (self._current_note if self._current_note in ids else -1)
            if target == -1 and ids:
                target = ids[0]
            # Une frappe est passée entre-temps : la note ouverte n'est pas relue par-dessus.
            stale = target == self._current_note and edits != self._edits
            if target != self._current_note or (select != -1 and not stale):
                self._current_note = target
                self.scratchpadStateChanged.emit()
                self._load_note(target)

        self.client.call_action("scratchpad", "list", {}, listed, self._report)

    def _load_note(self, note_id: int) -> None:
        if note_id < 0:
            self.noteLoaded.emit(-1, "")
            return

        edits = self._edits

        def got(result: dict[str, Any]) -> None:
            # Une lecture partie avant la dernière frappe ne doit pas l'effacer.
            if note_id == self._current_note and edits == self._edits:
                self.noteLoaded.emit(note_id, str(result["note"].get("body", "")))

        self.client.call_action("scratchpad", "get", {"id": note_id}, got, self._report)

    # -- rester éveillé ------------------------------------------------------------------

    @Slot(int)
    def startAwake(self, minutes: int) -> None:
        """Démarre (ou relance) le mode ; ``minutes`` < 0 = durée par défaut, 0 = sans fin."""
        params = {} if minutes < 0 else {"minutes": int(minutes)}
        self._awake_call("start", params)

    @Slot(int)
    def startAwakeSeconds(self, seconds: int) -> None:
        self._awake_call("start", {"seconds": int(seconds)})

    @Slot()
    def stopAwake(self) -> None:
        self._awake_call("stop", {})

    @Slot()
    def toggleAwake(self) -> None:
        self._awake_call("toggle", {})

    def _awake_call(self, action_name: str, params: dict[str, Any]) -> None:
        self._set_awake_busy(True)

        def failed(error: CallError) -> None:
            self._set_awake_busy(False)
            self._report(error)

        self.client.call_action("keep_awake", action_name, params, self._set_awake, failed)

    def _set_awake(self, state: dict[str, Any]) -> None:
        self._awake = dict(state)
        self._awake_busy = False
        self.awakeChanged.emit()

    def _set_awake_settings(self, values: dict[str, Any]) -> None:
        self._awake_settings = dict(values)
        self.awakeSettingsChanged.emit()

    def _set_awake_busy(self, busy: bool) -> None:
        if busy != self._awake_busy:
            self._awake_busy = busy
            self.awakeChanged.emit()

    def _refresh_awake(self) -> None:
        if self.awakeAvailable:
            self.client.call_action("keep_awake", "status", {}, self._set_awake, None)
            self.client.get_settings("keep_awake", self._set_awake_settings, None)
        elif self._awake:
            self._awake = {}
            self.awakeChanged.emit()

    # -- raccourcis rapides ----------------------------------------------------------------

    @Slot()
    def refreshQuick(self) -> None:
        module = self._modules.module("quick_actions")
        if not (self._connected and module and module["status"] == "running"):
            if self._quick:
                self._quick = []
                self.quickChanged.emit()
            return

        def listed(result: dict[str, Any]) -> None:
            self._quick = [dict(item) for item in result.get("actions", [])]
            self.quickChanged.emit()

        self.client.call_action("quick_actions", "list", {}, listed, None)

    @Slot(str, bool)
    def runQuick(self, action_id: str, confirm: bool) -> None:
        params: dict[str, Any] = {"id": action_id}
        if confirm:
            params["confirm"] = True

        def done(result: dict[str, Any]) -> None:
            if result.get("message"):
                self.notify.emit(str(result["message"]), "info")

        self.client.call_action("quick_actions", "run", params, done, self._report)

    # -- pipette ------------------------------------------------------------------------

    @Slot()
    def pickColor(self) -> None:
        """Le panneau se ferme pour laisser viser ; il revient avec le résultat."""
        self._picking_from_panel = True
        self.client.call_action("color_picker", "pick", {}, None, self._report)

    @Slot(str)
    def copyColor(self, hex_value: str) -> None:
        def done(result: dict[str, Any]) -> None:
            self.notify.emit(f"{result['text']} copié", "info")

        def failed(_error: CallError) -> None:
            # Sans relais du démon (GNOME sans l'extension), la fenêtre au premier plan peut copier.
            QGuiApplication.clipboard().setText(hex_value)
            self.notify.emit(f"{hex_value} copié", "info")

        self.client.call_action("color_picker", "copy", {"hex": hex_value}, done, failed)

    def _on_picked(self, data: dict[str, Any]) -> None:
        from_panel, self._picking_from_panel = self._picking_from_panel, False
        status = data.get("status")
        if status == "error":
            self.notify.emit(str(data.get("message", "")), "error")
        if status != "ok" or not from_panel:
            return
        self.panelShowRequested.emit()
        text = str(data.get("text") or data.get("hex"))
        if data.get("copied"):
            self.notify.emit(f"{text} copié", "info")
        else:
            QTimer.singleShot(250, lambda: QGuiApplication.clipboard().setText(text))
            self.notify.emit(f"{text} copié", "info")

    # -- capture et pipette sous X11 (sans portail) -----------------------------------------

    def _start_grab(self, mode: str, done: Any) -> bool:
        if self._grab is not None:
            return False
        session = self._grab = grabber.GrabSession(mode, done)
        # Le panneau ou le menu se ferme d'abord : ils ne doivent pas figurer sur l'image.
        QTimer.singleShot(grabber.GRAB_DELAY_MS, session.begin)
        return True

    def _grab_for_capture(self, data: dict[str, Any]) -> None:
        token = str(data.get("token", ""))
        target = grabber.capture_target(str(data.get("path", "")))
        mode = str(data.get("mode", "area"))
        if target is None or mode not in {"area", "window", "screen"}:
            log.warning("Demande de capture refusée : %s", data.get("path"))
            return
        reply = functools.partial(self.client.call_action, "capture", "taken")

        def done(status: str, value: Any) -> None:
            self._grab = None
            if status == "ok":
                try:
                    grabber.write_png(target, value)
                except OSError as exc:
                    status, value = "error", f"Image non enregistrée : {exc}"
            reply({"token": token, "status": status, **({"message": str(value)} if status == "error" else {})})

        if self._start_grab(mode, done):
            self.client.call_action("capture", "ack", {"token": token})

    def _grab_for_pick(self, data: dict[str, Any]) -> None:
        token = str(data.get("token", ""))

        def done(status: str, value: Any) -> None:
            self._grab = None
            answer: dict[str, Any] = {"token": token, "status": status}
            answer["hex" if status == "ok" else "message"] = str(value or "")
            self.client.call_action("color_picker", "chosen", answer)

        if self._start_grab("pick", done):
            self.client.call_action("color_picker", "ack", {"token": token})

    def _load_colors(self) -> None:
        if not self.pickerAvailable:
            if self._colors:
                self._colors = []
                self.pickerChanged.emit()
            return

        def listed(result: dict[str, Any]) -> None:
            self._colors = [str(color["hex"]) for color in result.get("colors", [])]
            self.pickerChanged.emit()

        self.client.call_action("color_picker", "list", {}, listed, None)

    # -- mode nettoyage ----------------------------------------------------------------

    @Slot()
    def startCleaning(self) -> None:
        self.client.call_action("cleaning", "start", {}, self._set_cleaning, self._report)

    @Slot()
    def finishCleaning(self) -> None:
        """Le voile a été quitté (bouton maintenu) : on prévient le démon et on le retire."""
        self.client.call_action("cleaning", "stop", {"reason": "user"}, self._set_cleaning, None)
        self._set_cleaning({})

    @Slot(QObject)
    def grabCleaningInput(self, window: QObject) -> None:
        """Capture clavier et souris pour le voile (effectif sous X11 ; sous Wayland,
        le plein écran au premier plan reçoit déjà les touches)."""
        quick = shiboken6.wrapInstance(shiboken6.getCppPointer(window)[0], QQuickWindow)
        attempts = [0]

        def grab() -> None:
            if not self.cleaningActive or not quick.isVisible():
                return
            quick.requestActivate()
            keyboard = quick.setKeyboardGrabEnabled(True)
            pointer = quick.setMouseGrabEnabled(True)
            attempts[0] += 1
            log.debug("Voile : capture clavier %s, souris %s (essai %d)", keyboard, pointer, attempts[0])
            # La fenêtre n'est pas encore affichée par le serveur X : on réessaie.
            if not (keyboard and pointer) and attempts[0] < 20 and QGuiApplication.platformName() == "xcb":
                QTimer.singleShot(100, grab)

        QTimer.singleShot(50, grab)

    def _set_cleaning(self, state: dict[str, Any]) -> None:
        self._cleaning = dict(state)
        self._cleaning_safety.stop()
        if self._cleaning.get("active"):
            remaining_ms = float(self._cleaning.get("until", 0.0)) * 1000 - time.time() * 1000
            self._cleaning_safety.start(int(max(0.0, remaining_ms)) + CLEANING_SAFETY_MS)
        self.cleaningChanged.emit()

    def _refresh_cleaning(self) -> None:
        if self.cleaningAvailable:
            self.client.call_action("cleaning", "status", {}, self._set_cleaning, None)
        elif self._cleaning:
            self._set_cleaning({})

    def _apply_pad_settings(self, values: dict[str, Any]) -> None:
        self._note_font = int(values.get("font_size", self._note_font))
        self.scratchpadStateChanged.emit()

    @Slot()
    def quit(self) -> None:
        if self._connected:
            self.client.call("Quit", None, lambda *_: QGuiApplication.quit(), lambda *_: QGuiApplication.quit())
        else:
            QGuiApplication.quit()

    @Slot(int, int, result=QPoint)
    def panelPosition(self, width: int, height: int) -> QPoint:
        """Coin haut droit de l'écran sous le curseur (X11 seulement)."""
        cursor = QCursor.pos()
        screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = min(max(cursor.x() - width // 2, area.left() + 8), area.right() - width - 8)
        return QPoint(x, area.top() + 8)

    @Slot()
    def refresh(self) -> None:
        if not self._connected:
            return
        def listed(modules: list[dict[str, Any]]) -> None:
            self._modules.reset(modules)
            self._load_schemas(modules)

        self.client.list_modules(listed, self._report)
        self.client.get_environment(self._set_environment, self._report)
        self.client.get_version(self._set_version, self._report)

    @Slot()
    def startDaemon(self) -> None:
        if self._connected or self._starting:
            return
        try:
            log_path = launch_daemon()
        except OSError as exc:
            self.notify.emit(f"Impossible de lancer saturnd : {exc}", "error")
            return
        log.info("saturnd lancé, journal : %s", log_path)
        self._set_starting(True)
        self._start_timer.start()

    @Slot(str, bool)
    def setModuleEnabled(self, module_id: str, enabled: bool) -> None:
        self._modules.set_pending(module_id, True)

        def done(state: dict[str, Any]) -> None:
            self._modules.update(state)
            self._modules.set_pending(module_id, False)

        def failed(error: CallError) -> None:
            self._modules.set_pending(module_id, False)
            self._report(error)

        self.client.set_module_enabled(module_id, enabled, done, failed)

    @Slot(str)
    def selectModule(self, module_id: str) -> None:
        if module_id != self._current_id:
            self._current_id = module_id
            self._settings.clear()
            self.currentModuleChanged.emit()
        self._load_settings(module_id)

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value: Any) -> None:
        module_id = self._current_id
        signature = self._settings.signature(key)
        if not module_id or signature is None:
            return
        try:
            converted = coerce_setting(signature, value)
        except (TypeError, ValueError) as exc:
            self._settings.refresh(key)
            self.notify.emit(str(exc), "error")
            return

        def failed(error: CallError) -> None:
            self._settings.refresh(key)
            self._report(error)

        self.client.set_setting(module_id, key, signature, converted, None, failed)

    @Slot(str)
    def resetSetting(self, key: str) -> None:
        if self._current_id:
            self.client.reset_setting(self._current_id, key, None, self._report)

    # -- évènements du client -------------------------------------------------------------

    def _on_available_changed(self, available: bool) -> None:
        self._connected = available
        self.connectedChanged.emit()
        if available:
            self._start_timer.stop()
            self._set_starting(False)
            self.refresh()
            self.refreshShortcuts()
            if self._current_id:
                self._load_settings(self._current_id)
        else:
            self._modules.clear()
            self._settings.clear()

    def _on_module_changed(self, module_id: str, state: dict[str, Any]) -> None:
        self._modules.update(state)

    def _on_setting_changed(self, module_id: str, key: str, value: Any) -> None:
        if shortcut_table.find(module_id, key) is not None and isinstance(value, str):
            self._shortcut_values[(module_id, key)] = value
            self._update_shortcut_conflicts()
        if module_id == self._current_id:
            self._settings.set_value(key, value)
        if module_id == "keep_awake":
            self._set_awake_settings({**self._awake_settings, key: value})
        if module_id == "scratchpad" and key == "font_size":
            self._note_font = int(value)
            self.scratchpadStateChanged.emit()

    def _on_module_event(self, module_id: str, event: str, data: dict[str, Any]) -> None:
        if module_id in STATES and STATES[module_id][1] == event:
            self.loadState(module_id)
        if module_id == "clipboard" and event == "history-changed":
            self.refreshRecent()
        if module_id == "clipboard" and event == "history-changed" and self._clip_visible:
            self.searchClipboard(self._clip_query)
        elif module_id == "scratchpad" and event == "notes-changed" and data.get("origin") != self._origin:
            # Modifiée ailleurs (autre fenêtre, autre client) : on relit la liste et la note ouverte.
            self._reload_notes()
            if int(data.get("id", -1)) == self._current_note:
                self._load_note(self._current_note)
        elif module_id == "quick_actions" and event == "changed":
            self.refreshQuick()
        elif module_id == "capture" and event == "capture-request" and data.get("by") == "ui":
            self._grab_for_capture(data)
        elif module_id == "color_picker" and event == "pick-request" and data.get("by") == "ui":
            self._grab_for_pick(data)
        elif module_id == "color_picker" and event == "picked":
            self._on_picked(data)
        elif module_id == "color_picker" and event == "history-changed":
            self._load_colors()
        elif module_id == "cleaning" and event == "state-changed":
            self._set_cleaning(data)
        elif module_id == "keep_awake" and event == "state-changed":
            self._set_awake(data)
            message = AWAKE_STOP_MESSAGES.get(str(data.get("reason", "")))
            if message:
                self.notify.emit(message, "error" if data.get("reason") == "error" else "info")

    def _on_modules_changed(self, *_args: Any) -> None:
        self.currentModuleChanged.emit()
        self.shortcutsChanged.emit()  # noms, disponibilité
        # Le module presse-papiers vient de démarrer (ou de s'arrêter) : on recharge la fenêtre.
        active = self.clipboardActive
        if active != self._clip_was_active:
            self._clip_was_active = active
            if self._clip_visible:
                self.searchClipboard(self._clip_query)
        pad = self.scratchpadActive
        if pad != self._pad_was_active:
            self._pad_was_active = pad
            self._reload_notes(select=self._current_note)
        awake = self.awakeAvailable
        if awake != self._awake_was_running:
            self._awake_was_running = awake
            self._refresh_awake()
        module = self._modules.module("quick_actions")
        quick = bool(module and module["status"] == "running")
        if quick != self._quick_was_running:
            self._quick_was_running = quick
            self.refreshQuick()
        picker = self.pickerAvailable
        if picker != self._picker_was_running:
            self._picker_was_running = picker
            self._load_colors()
        cleaning = self.cleaningAvailable
        if cleaning != self._cleaning_was_running:
            self._cleaning_was_running = cleaning
            self._refresh_cleaning()

    def _on_start_timeout(self) -> None:
        if not self._connected:
            self._set_starting(False)
            log_path = paths.state_dir() / "saturnd.log"
            self.notify.emit(f"saturnd n'a pas démarré. Journal : {log_path}", "error")

    # -- interne ---------------------------------------------------------------------

    def _load_settings(self, module_id: str) -> None:
        if not self._connected or not module_id:
            return

        def got_schema(schema: list[dict[str, Any]]) -> None:
            def got_values(values: dict[str, Any]) -> None:
                if module_id == self._current_id:
                    self._settings.load(schema, values)

            self.client.get_settings(module_id, got_values, self._report)

        self.client.get_settings_schema(module_id, got_schema, self._report)

    def _set_environment(self, environment: dict[str, Any]) -> None:
        self._environment = dict(environment)
        self.infoChanged.emit()

    def _set_version(self, version: str) -> None:
        self._version = str(version)
        self.infoChanged.emit()

    def _set_starting(self, starting: bool) -> None:
        if starting != self._starting:
            self._starting = starting
            self.startingChanged.emit()

    # -- profils, export et import des réglages -----------------------------------------

    @Property("QVariantList", notify=profilesChanged)
    def presets(self) -> list[dict[str, Any]]:
        return list(self._presets)

    @Property("QVariantMap", notify=profilesChanged)
    def profilePreview(self) -> dict[str, Any]:
        """Ce qu'un profil ou un import changerait, en attente de confirmation."""
        return dict(self._profile_preview)

    def _set_preview(self, preview: dict[str, Any]) -> None:
        self._profile_preview = preview
        self.profilesChanged.emit()

    @Slot()
    def loadPresets(self) -> None:
        def done(result: list[dict[str, Any]]) -> None:
            self._presets = list(result)
            self.profilesChanged.emit()

        self.client.call("ListPresets", None, done, self._report)

    @Slot(str)
    def previewPreset(self, preset_id: str) -> None:
        name = next((p["name"] for p in self._presets if p["id"] == preset_id), preset_id)
        self.client.call("ApplyPreset", GLib.Variant("(sb)", (preset_id, False)),
                         lambda r: self._set_preview({**r, "kind": "preset", "id": preset_id, "name": name}),
                         self._report)

    @Slot()
    def cancelProfile(self) -> None:
        self._import_text = ""
        self._set_preview({})

    @Slot()
    def confirmProfile(self) -> None:
        preview = self._profile_preview
        if not preview:
            return

        def done(result: dict[str, Any]) -> None:
            self.cancelProfile()
            self.refresh()
            self.notify.emit(f"{result['changes']} changement(s) appliqué(s)", "info")

        if preview.get("kind") == "import":
            self.client.call("ImportSettings", GLib.Variant("(sb)", (self._import_text, True)), done, self._report)
        else:
            self.client.call("ApplyPreset", GLib.Variant("(sb)", (preview["id"], True)), done, self._report)

    @Slot()
    def exportSettings(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        target, _ = QFileDialog.getSaveFileName(None, "Exporter les réglages", str(Path.home() / "saturn-reglages.json"),
                                                "Réglages Saturn (*.json)")
        if not target:
            return

        def done(text: str) -> None:
            try:
                Path(target).write_text(text, encoding="utf-8")
            except OSError as exc:
                self.notify.emit(f"Export impossible : {exc.strerror}", "error")
                return
            self.notify.emit(f"Réglages exportés dans {Path(target).name}", "info")

        self.client.call("ExportSettings", None, done, self._report)

    @Slot()
    def importSettings(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        source, _ = QFileDialog.getOpenFileName(None, "Importer des réglages", str(Path.home()),
                                                "Réglages Saturn (*.json)")
        if source:
            self.previewImport(source)

    @Slot(str)
    def previewImport(self, source: str) -> None:
        try:
            with open(source, "rb") as handle:
                raw = handle.read(1_000_001)
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            self.notify.emit("Fichier illisible", "error")
            return
        self._import_text = text
        self.client.call("ImportSettings", GLib.Variant("(sb)", (text, False)),
                         lambda r: self._set_preview({**r, "kind": "import", "name": Path(source).name}),
                         self._report)

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.notify.emit("Commande copiée", "info")

    def _report(self, error: CallError) -> None:
        self.notify.emit(error.message, "error")


__all__ = ["Backend", "coerce_setting", "daemon_command", "launch_daemon", "module_status"]
