"""Le plafond de la cle chez le fournisseur (livrable 18, LLM06, decision C).

Le budget du service (`Budget`) vit avec le processus : il repart a zero au redemarrage, et le
conteneur est en lecture seule, donc rien ne le persiste. La seule limite qui survive a un redemarrage
— ou a un service lance deux fois — est celle de la **cle**, posee chez OpenRouter. Plutot que de tenir
un registre local, le service refuse donc de faire un appel facture avec une cle sans plafond.

OpenRouter expose cette limite sur `GET /api/v1/key` (documentation « Get current API key »).
Le champ `data.limit` porte le plafond de la cle en dollars. `data.effective_budget.limit_usd`
peut porter une limite partagee avec d'autres cles de la meme organisation.

L'appel est gratuit, local au demarrage, et n'emporte que la cle — c'est la cle qu'il interroge.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from .openrouter_http import call, request_json
from .settings import Settings


class UncappedKey(RuntimeError):
    """La cle fournisseur n'a pas de plafond verifiable : aucun appel facture ne partira."""


def fetch_key(settings: Settings, timeout_s: float = 5.0) -> dict:
    """La description de la cle courante, telle qu'OpenRouter la rend."""
    return call(lambda: request_json(settings, "GET", "/key", timeout_s), timeout_s)


def _finite_positive(value) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None

    return number if math.isfinite(number) and number > 0 else None


def key_limit(description: dict) -> float | None:
    """Le plafond propre a la cle, ou `None` si elle n'en a pas."""
    data = description.get("data") if isinstance(description, dict) else None
    return _finite_positive(data.get("limit")) if isinstance(data, dict) else None


def ensure_capped(settings: Settings, fetch: Callable[[Settings], dict] = fetch_key) -> float:
    """Le plafond de la cle ; leve `UncappedKey` s'il n'y en a pas, ou s'il est impossible de le savoir."""
    try:
        description = fetch(settings)
    except Exception as error:  # noqa: BLE001 — ne pas savoir vaut refus
        raise UncappedKey(f"plafond de cle inverifiable ({type(error).__name__})") from None

    limit = key_limit(description)

    if limit is None:
        raise UncappedKey("cle sans plafond chez le fournisseur")

    return limit
