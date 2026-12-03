from __future__ import annotations

import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_PLATFORMTHEME", "")

from saturn.registry import Registry  # noqa: E402
from saturn.ui.models import ModuleListModel  # noqa: E402
from saturn.ui.settings_nav import APP_PAGES, build_nav, fold  # noqa: E402
from saturn.ui.theme import ICONS, icon_url  # noqa: E402
from tests.conftest import ROOT  # noqa: E402


def rows(*modules: dict) -> list[dict]:
    return [ModuleListModel._row(m) for m in modules]


AWAKE = {"id": "keep_awake", "name": "Rester éveillé", "category": "energy", "enabled": True, "icon": "moon"}
WTYPE = {"id": "x", "name": "Absent", "category": "tools", "available": False}


def pages(nav: list[dict]) -> list[str]:
    return [item["page"] for group in nav for item in group["items"]]


def test_groups_hide_what_is_unavailable() -> None:
    nav = build_nav(rows(AWAKE, WTYPE), {})
    assert [g["label"] for g in nav] == ["Essentiel", "Énergie et écran", "App"]  # aucun groupe vide
    assert "x" not in pages(nav) and "keep_awake" in pages(nav)


def test_search_ignores_accents_and_reads_settings() -> None:
    schemas = {"keep_awake": [{"key": "b", "label": "Arrêt sur batterie faible", "description": "Seuil"}]}
    assert pages(build_nav(rows(AWAKE), schemas, "EVEILLE")) == ["keep_awake"]
    assert pages(build_nav(rows(AWAKE), schemas, "faible batterie")) == ["keep_awake"]
    assert build_nav(rows(AWAKE), schemas, "zzz") == []
    assert fold("Éàç") == "eac"


def test_every_icon_exists() -> None:
    registry = Registry()
    registry.discover()
    names = {info.icon for info in registry.infos.values()} | {page[3] for page in APP_PAGES}
    for qml in (ROOT / "saturn/ui/qml").glob("*.qml"):
        names |= set(re.findall(r'\b(?:icon|name): "([a-z-]+)"', qml.read_text()))
    missing = {n for n in names if not (ICONS / f"{n}.svg").is_file()}
    assert not missing
    assert icon_url("moon", "#3478F6").startswith("data:image/svg+xml;base64,")
    assert icon_url("inconnue", "#fff") == ""


def test_icons_are_licensed_lucide() -> None:
    assert (ICONS / "LICENSE").read_text().startswith("ISC License")
    source = (ICONS / "SOURCE.md").read_text()
    for icon in ICONS.glob("*.svg"):
        text = icon.read_text()
        # Lucide, ou dessinée pour Saturn au même trait (et signalée comme telle).
        assert text.startswith(("<!-- lucide ", "<!-- saturn ")) and f"`{icon.stem}`" in source
        assert "currentColor" in text and "<script" not in text and "href" not in text
