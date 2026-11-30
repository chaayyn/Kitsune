"""Navigation de la fenêtre Réglages : groupes, pages et recherche (logique pure)."""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from saturn.ui.models import CATEGORIES

#: Pages propres à l'application : (id, groupe, libellé, icône, mots cherchés en plus).
APP_PAGES = (
    ("app:general", "essential", "Général", "settings", "démon version bureau session données"),
    ("app:features", "essential", "Fonctions", "grid", "modules activer désactiver"),
    ("app:shortcuts", "app", "Raccourcis clavier", "command", "touches super"),
    ("app:about", "app", "À propos", "info", "version licence police icônes"),
)
APP_LABEL = "App"


def fold(text: str) -> str:
    """Minuscules sans accents, pour chercher « eveille » et trouver « éveillé »."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def build_nav(
    modules: Iterable[Mapping[str, Any]],
    schemas: Mapping[str, Iterable[Mapping[str, Any]]],
    query: str = "",
) -> list[dict[str, Any]]:
    """Groupes non vides, dans l'ordre. Un module indisponible n'a pas de page ici
    (il reste visible dans « Fonctions », avec ce qui lui manque)."""
    words = fold(query).split()
    groups: dict[str, list[dict[str, Any]]] = {key: [] for key in CATEGORIES}
    groups["app"] = []

    def add(group: str, page: str, label: str, icon: str, enabled: bool, haystack: str) -> None:
        text = fold(f"{label} {haystack}")
        if all(word in text for word in words):
            groups.setdefault(group, []).append({"page": page, "label": label, "icon": icon, "enabled": enabled})

    for page, group, label, icon, extra in APP_PAGES:
        add(group, page, label, icon, True, extra)
    for module in modules:
        if not module["available"]:
            continue
        module_id = module["moduleId"]
        settings = " ".join(
            f"{entry.get('label', '')} {entry.get('description', '')}" for entry in schemas.get(module_id, ())
        )
        add(module["category"], module_id, module["name"], module["icon"], module["isEnabled"],
            f"{module['description']} {settings}")

    labels = {**CATEGORIES, "app": APP_LABEL}
    return [
        {"group": key, "label": labels.get(key, key.capitalize()), "items": items}
        for key, items in groups.items() if items
    ]
