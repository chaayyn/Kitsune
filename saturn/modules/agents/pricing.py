"""Valeur API d'un usage, au prix public : une estimation, jamais une facture.

Un abonnement (Pro, Max…) ne se paie pas au jeton : ce montant dit seulement ce que les
mêmes jetons auraient coûté via l'API. Les prix changent : la table est datée, et un modèle
absent n'est pas chiffré plutôt que deviné.
"""

from __future__ import annotations

#: Date des prix ci-dessous (tarifs publics de l'API Anthropic).
DATE = "2026-11-03"

#: Écriture du cache, en multiple du prix d'entrée, selon la durée de vie.
WRITE_5M = 1.25
WRITE_1H = 2.0

#: Préfixe du modèle → (entrée, sortie, lecture du cache), en dollars par million de jetons.
#: Le préfixe le plus long l'emporte. Claude Haiku 5.5 : tarif des requêtes de 100 k jetons
#: ou moins (au-delà, le prix est plus élevé : l'estimation est alors basse).
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.20),
    "claude-mythos-5-2": (8.0, 40.0, 0.20),
    "claude-fable-5-1": (10.0, 50.0, 0.25),
    "claude-mythos-5-1": (10.0, 50.0, 0.25),
    "claude-fable-5": (10.0, 50.0, 1.0),
    "claude-mythos-5": (10.0, 50.0, 1.0),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50),
    "claude-opus-4-7": (5.0, 25.0, 0.50),
    "claude-opus-4-6": (5.0, 25.0, 0.50),
    "claude-opus-4-5": (5.0, 25.0, 0.50),
    "claude-opus-4": (15.0, 75.0, 1.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5": (2.0, 10.0, 0.20),
    "claude-sonnet-4": (3.0, 15.0, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-haiku-4-5": (1.0, 5.0, 0.10),
    "claude-3-5-haiku": (0.80, 4.0, 0.08),
}

#: Messages produits par l'outil lui-même, sans appel au modèle.
FREE = {"<synthetic>"}

_ORDER = sorted(PRICES, key=len, reverse=True)


def price(model: str) -> tuple[float, float, float] | None:
    model = model.lower()
    for prefix in _ORDER:
        if model.startswith(prefix):
            return PRICES[prefix]
    return None


def cost(model: str, uncached: int, output: int, read: int, write_5m: int, write_1h: int) -> float | None:
    """Dollars, ou ``None`` si le modèle n'est pas dans la table."""
    if model in FREE:
        return 0.0
    rates = price(model)
    if rates is None:
        return None
    entry, out, cached = rates
    return (uncached * entry + write_5m * entry * WRITE_5M + write_1h * entry * WRITE_1H
            + read * cached + output * out) / 1e6
