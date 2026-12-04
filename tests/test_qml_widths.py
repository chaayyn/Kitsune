"""Rien ne dépasse : les cartes Qt, chargées avec des contenus démesurés, tiennent dans leur largeur.

Pas de démon : un faux « Saturn » donne l'état. Chaque élément visible doit rester dans la carte,
et un texte qui ne se coupe pas (ni « … », ni retour à la ligne) doit tenir dans sa propre largeur.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6.QtQuick")

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QFont, QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402

from saturn.ui.theme import Theme  # noqa: E402

QML = Path(__file__).resolve().parents[1] / "saturn/ui/qml"
#: États relevés dans un démon isolé, sur des données inventées (adresses de documentation).
STATES = Path(__file__).resolve().parent / "data/qml_states.json"
NOW = time.time()
LONG = " — un libellé vraiment très long, sans fin, pour voir où il s'arrête"
#: Textes à allonger ; les identifiants et les valeurs codées restent tels quels.
LONG_KEYS = {"name", "label", "title", "location", "summary", "calendar", "app", "media", "chip", "description", "artist"}


def stretched(value: Any, key: str = "") -> Any:
    if isinstance(value, dict):
        return {k: stretched(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [stretched(v, key) for v in value]
    if isinstance(value, str) and key in LONG_KEYS and value:
        return value + LONG
    return value


def huge_states() -> dict[str, Any]:
    states = stretched(json.loads(STATES.read_text()))
    states["agents"] = huge_agents()
    return states


def huge_agents() -> dict[str, Any]:
    period = {"input": 912_345_678, "output": 98_765_432, "cache": 45_678_901_234, "messages": 98_765, "cost": 123_456.78,
              "priced": True, "tokens": 46_690_012_344}
    tool = {
        "name": "Un outil d'agents au nom vraiment très très long", "busy": 12, "icons": [], "plan": "Entreprise illimitée",
        "last_active": NOW - 86400 * 20, "updated": NOW - 3600 * 23,
        "sessions": [{"id": f"s{k}", "label": "Refonte complète de l'îlot, du menu et du tableau de bord " * 2,
                      "folder": "x", "busy": True, "waiting": False, "since": NOW - 83_700} for k in range(7)],
        "limits": [{"label": "Semaine", "percent": 99.9, "resets": NOW + 6 * 86400, "at": NOW - 7200},
                   {"label": "5 heures", "percent": 3.0, "resets": NOW + 4 * 3600, "at": NOW - 7200}],
        "five_hours": period, "today": period, "week": period, "periods": {"today": period, "week": period, "month": period},
    }
    spend = {"cost": 1_234_567.89, "tokens": 98_765_432_100, "input": 912_345_678, "cache": 45_678_901_234,
             "unpriced": ["Codex", "Gemini CLI", "Un autre outil au nom long"]}
    bars = [{"start": NOW - k * 3600, "cost": 99_999.0 * (k % 3), "tokens": 10**9} for k in range(24)]
    days = [{"start": NOW - k * 86400, "cost": 50_000.0, "tokens": 10**9} for k in range(30)]
    return {"tools": [tool, dict(tool, id="b", name="Codex"), dict(tool, id="c", plan="")], "busy": 36,
            "spend": {"today": spend, "week": spend, "month": spend},
            "trend": {"today": bars, "week": days[:7], "month": days}, "prices_date": "2026-11-03"}


class FakeSaturn(QObject):
    statesRevisionChanged = Signal()

    def __init__(self, states: dict[str, Any]) -> None:
        super().__init__()
        self._states = states

    @Property(int, notify=statesRevisionChanged)
    def statesRevision(self) -> int:
        return 1

    @Slot(str, int, result="QVariant")
    def state(self, module_id: str, _revision: int) -> Any:
        return json.loads(json.dumps(self._states.get(module_id, {})))

    @Slot(str)
    def loadState(self, _module_id: str) -> None:
        pass

    @Slot(str, result=str)
    def appIcon(self, _name: str) -> str:
        return ""

    modulesRevisionChanged = Signal()

    @Property(int, notify=modulesRevisionChanged)
    def modulesRevision(self) -> int:
        return 1

    @Slot(str, result=bool)
    def running(self, _module_id: str) -> bool:
        return True

    @Slot(str, str, "QVariantMap")
    def act(self, *_args: Any) -> None:
        pass

    @Slot(str)
    def copyAddress(self, _text: str) -> None:
        pass

    quickChanged = Signal()

    @Property("QVariantList", notify=quickChanged)
    def quickActions(self) -> list:
        return self._states.get("quick_actions", {}).get("actions", [])

    @Slot()
    def refreshQuick(self) -> None:
        pass

    @Slot(str, "QVariant", bool)
    def runQuick(self, *_args: Any) -> None:
        pass


@pytest.fixture
def qt_app() -> QGuiApplication:
    return QGuiApplication.instance() or QGuiApplication([])


def overflows(root: QQuickItem) -> list[str]:
    found = []
    width = root.width()

    def walk(item: QQuickItem) -> None:
        for child in item.childItems():
            if not child.isVisible() or child.width() <= 0 or child.height() <= 0:
                continue
            left = child.mapToItem(root, 0, 0).x()
            name = f"{child.metaObject().className()} {child.property('text') or ''}"[:70]
            if left < -0.5 or left + child.width() > width + 0.5:
                found.append(f"{name} : {left:.0f} → {left + child.width():.0f} / {width:.0f}")
            # Un texte coupé (« … ») ou renvoyé à la ligne occupe au plus sa largeur ; sinon il déborde.
            if child.metaObject().className().startswith("QQuickText") and \
                    (child.property("contentWidth") or 0) > child.width() + 0.5:
                found.append(f"{name} : texte de {child.property('contentWidth'):.0f} dans {child.width():.0f}")
            walk(child)

    walk(root)
    return found


def load(qt_app: QGuiApplication, card: str, width: int, states: dict[str, Any], scale: float = 1.0) -> tuple:
    font = QFont(qt_app.font())
    font.setPointSizeF(max(1.0, font.pointSizeF()) * scale)
    qt_app.setFont(font)
    engine = QQmlEngine()
    theme = Theme(engine)
    saturn = FakeSaturn(states)
    engine.rootContext().setContextProperty("Theme", theme)
    engine.rootContext().setContextProperty("Saturn", saturn)
    component = QQmlComponent(engine)
    component.setData(f'import QtQuick\nimport "file:{QML}"\nItem {{ width: {width}; height: 3000\n'
                      f'  {card} {{ width: parent.width }} }}'.encode(), QUrl.fromLocalFile(str(QML / "harness.qml")))
    root = component.create()
    assert root is not None, component.errorString()
    for _ in range(20):
        qt_app.processEvents()
    # Le moteur doit vivre tant que la carte est examinée.
    return root, (engine, theme, saturn, component)


# Largeurs utiles : carte du panneau (344 - marges - remplissage), volets de l'îlot (largeur - 28).
CARDS = [
    ("AgentsCard", 298), ("AgentsDashboard", 532), ("CalendarCard", 298), ("CalendarCard", 412),
    ("TimerCard", 298), ("TimerCard", 380), ("MonitorGrid", 298), ("MonitorGrid", 504), ("NetworkCard", 298),
    ("NetworkCard", 412), ("SensorsCard", 298), ("SensorsCard", 380), ("MixerList", 298), ("MixerList", 412),
    ("SoundSection", 298), ("QuickSection", 298),
]


@pytest.mark.parametrize("scale", [1.0, 1.5])
@pytest.mark.parametrize(("card", "width"), CARDS)
def test_cards_stay_inside_with_huge_content(qt_app, card: str, width: int, scale: float) -> None:
    root, _keep = load(qt_app, card, width, huge_states(), scale)
    try:
        assert overflows(root) == []
    finally:
        qt_app.setFont(QFont())
