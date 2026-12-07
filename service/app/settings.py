"""Les reglages du service, lus dans l'environnement.

La cle d'API n'est **jamais** dans un fichier : `config/game_config.json` ne porte que le *nom* de la
variable d'environnement qui la contient, et ce fichier-ci ne porte rien du tout. Un depot est
publie ; une cle qui y entre est publiee avec lui.

Le reste — modele, plafond de depense, temperature — a un defaut utilisable et se surcharge par
l'environnement, pour que comparer deux modeles ne demande pas de toucher au code.
"""

from __future__ import annotations

import os
import math
from urllib.parse import urlsplit
from dataclasses import dataclass, field


def _float(name: str, fallback: float) -> float:
    return float(os.environ[name]) if name in os.environ else fallback


def _int(name: str, fallback: int) -> int:
    return int(os.environ[name]) if name in os.environ else fallback


@dataclass(frozen=True)
class Settings:
    """Ce dont le service a besoin pour tourner. Immuable : relu au demarrage, jamais en cours."""

    api_key: str = field(default="", repr=False)
    service_token: str = field(default="", repr=False)
    model: str = "deepseek/deepseek-v4.1-flash"
    base_url: str = "https://openrouter.ai/api/v1"

    #: Seuil de depense observee, en dollars, pour la duree du processus. Atteint, le service refuse
    #: avec la famille `budget_exhausted` — et le jeu bascule sur les instructions pre-ecrites en le
    #: signalant au joueur. Le meme plafond existe cote jeu : deux garde-fous pour deux pannes
    #: differentes, un service oublie allume et un jeu qui boucle.
    max_cost_usd: float = 0.50

    #: Zero par defaut. Le determinisme du jeu ne vient jamais de la, mais du cache cote client —
    #: une temperature basse reduit seulement la dispersion des traductions d'une phrase a l'autre.
    temperature: float = 0.0

    #: Le mode de raisonnement demande a OpenRouter, pour les modeles qui en ont un.
    #:
    #: **`off` par defaut, et c'est un changement.** Le defaut etait vide — « laisser chaque modele a
    #: son reglage d'usine » — ce qui se defendait tant que ce champ ne servait qu'a comparer. Il ne
    #: se defend plus depuis que le modele livre (`deepseek/deepseek-v4.1-flash`) sait raisonner : le
    #: p95 de 2 771 ms qui a decide de son choix a ete **mesure avec `off`**, et livrer le modele sans
    #: le reglage rendrait la mesure sans rapport avec ce que le joueur attend. Un defaut qui ne
    #: reproduit pas le chiffre publie est un defaut qui ment.
    #:
    #: Il existe parce qu'un modele a raisonnement facture ses tokens de reflexion en sortie **et**
    #: les fait attendre. Sur une tache dont la sortie utile fait cent tokens, c'est la difference
    #: entre trois secondes et trois minutes — mesure : un passage a 32 s de latence mediane et
    #: 267 s en p95, pour un `timeout_s` de 20. Le jeu, lui, coupe a `timeout_ms` = 8 000.
    #:
    #: **Pour mesurer un modele a son reglage d'usine, passer `HORDINARY_REASONING=` vide en
    #: environnement** : le harnais d'evaluation lit le meme champ, et comparer des modeles en en
    #: bridant un seul ne dirait rien.
    #:
    #: `off` coupe la reflexion ; `minimal` / `low` / `medium` / `high` la bornent. Attention, tous ne
    #: l'acceptent pas : `z-ai/glm-5.3-flash`, `z-ai/glm-5.3-flashx` et `google/gemini-3.8-flash`
    #: repondent `400 — Reasoning is mandatory for this endpoint and cannot be disabled`.
    #:
    #: **Ne pas confondre avec `exclude`**, qui est le piege : sur OpenRouter, `reasoning.exclude`
    #: dit « ne me renvoie pas la trace », pas « ne reflechis pas ». Mesure sur qwen3.7-flash, une
    #: phrase triviale : sans reglage 6 454 ms et 268 tokens de reflexion, avec `exclude` 4 843 ms
    #: et les memes 268 tokens — factures et attendus pour rien. Avec `off` : 983 ms, zero token de
    #: reflexion, 22 fois moins cher. `effort: minimal` ne coupe rien non plus.
    reasoning: str = "off"

    #: Une reprise, puis abandon (noeud `self_check`).
    self_check_retries: int = 1

    #: Le delai de transport d'un appel au fournisseur. Il est en plus **borne au temps restant** de
    #: la requete (livrable 18) : un appel ne dure jamais plus longtemps que ce qu'il reste au jeu
    #: pour en lire la reponse.
    timeout_s: float = 20.0

    #: La limite d'une requete entiere cote serveur, reprise comprise (livrable 18). Le `deadline_ms`
    #: du client la raccourcit, il ne l'allonge jamais. Aucun appel n'est entame au-dela.
    deadline_s: float = 8.0

    #: Le montant reserve sur le plafond pour un appel dont le cout reste indetermine — fournisseur
    #: en panne, cout absent ou invalide (livrable 18). Il reste reserve, et le coupe-circuit suspend
    #: les appels suivants, jusqu'au redemarrage du service : aucun cout verifiable ne permet de le
    #: rapprocher (voir `Budget`).
    reserve_usd_per_call: float = 0.01

    def __post_init__(self):
        endpoint = urlsplit(self.base_url)
        if (
            endpoint.scheme != "https"
            or endpoint.netloc not in ("openrouter.ai", "openrouter.ai:443")
            or endpoint.path.rstrip("/") != "/api/v1"
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("Le fournisseur doit utiliser HTTPS sur openrouter.ai.")
        if not math.isfinite(self.max_cost_usd) or self.max_cost_usd <= 0:
            raise ValueError("Le budget doit etre fini et positif.")
        if not math.isfinite(self.timeout_s) or not 0 < self.timeout_s <= 60:
            raise ValueError("Le delai doit etre compris entre 0 et 60 secondes.")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise ValueError("Temperature invalide.")
        if not 0 <= self.self_check_retries <= 1:
            raise ValueError("Au plus une reprise est autorisee.")
        if not math.isfinite(self.deadline_s) or not 0 < self.deadline_s <= 60:
            raise ValueError("La limite d'une requete doit etre comprise entre 0 et 60 secondes.")
        if not math.isfinite(self.reserve_usd_per_call) or not 0 < self.reserve_usd_per_call <= self.max_cost_usd:
            raise ValueError("La reserve par appel doit etre positive et sous le plafond.")
        if self.service_token and (
            not 32 <= len(self.service_token) <= 256 or any(not "!" <= c <= "~" for c in self.service_token)
        ):
            raise ValueError("Le jeton local doit contenir 32 a 256 caracteres ASCII sans espace.")

    @property
    def configured(self) -> bool:
        """Faux si aucune cle n'est presente : le service repond alors, mais refuse tout appel."""
        return bool(self.api_key)

    @staticmethod
    def from_env(api_key_env: str = "OPENROUTER_API_KEY") -> "Settings":
        return Settings(
            api_key=os.environ.get(api_key_env, "").strip(),
            service_token=os.environ.get("HORDINARY_SERVICE_TOKEN", ""),
            model=os.environ.get("HORDINARY_MODEL", Settings.model),
            base_url=os.environ.get("HORDINARY_BASE_URL", Settings.base_url),
            max_cost_usd=_float("HORDINARY_MAX_COST_USD", Settings.max_cost_usd),
            temperature=_float("HORDINARY_TEMPERATURE", Settings.temperature),
            reasoning=os.environ.get("HORDINARY_REASONING", Settings.reasoning),
            self_check_retries=_int("HORDINARY_SELF_CHECK_RETRIES", Settings.self_check_retries),
            timeout_s=_float("HORDINARY_TIMEOUT_S", Settings.timeout_s),
            deadline_s=_float("HORDINARY_DEADLINE_S", Settings.deadline_s),
            reserve_usd_per_call=_float("HORDINARY_RESERVE_USD_PER_CALL", Settings.reserve_usd_per_call),
        )
