"""L'adaptateur vers le fournisseur de modeles, et le plafond de depense.

OpenRouter donne acces aux familles de modeles comparees par le harnais. Le transport lit le corps
HTTP par morceaux, sous une echeance globale, avant de projeter ses seuls champs utiles.

Le protocole `Provider` existe pour que le graphe n'ait jamais besoin d'un reseau. Les tests lui
passent un `ScriptedProvider` : ils eprouvent le graphe, la grammaire, les familles de refus et le
plafond, sans cle d'API et sans connexion.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock
from typing import Protocol

import httpx

from .openrouter_http import call, request_json
from .policy import MAX_OUTPUT_TOKENS
from .settings import Settings


class BudgetExhausted(RuntimeError):
    """Le plafond de depense est atteint. Ce n'est pas une panne : c'est une decision qui tient."""


@dataclass
class Completion:
    """Ce qu'un appel rend : du texte, et ce qu'il a coute."""

    text: str
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    cost_known: bool = True
    latency_ms: int = 0
    provider: str = ""


class Provider(Protocol):
    """Ce que le graphe attend d'un fournisseur : une completion, et rien d'autre.

    `timeout_s` est le delai de transport de cet appel, borne au temps qui reste a la requete.
    """

    def complete(self, system: str, user: str, timeout_s: float | None = None) -> Completion: ...


@dataclass
class Budget:
    """Le compteur de depense du processus.

    Il est ici et non dans le graphe parce qu'il survit a une requete : un plafond par requete ne
    plafonnerait rien du tout.

    **Livrable 18 : un cout indetermine se reserve, et suspend le service jusqu'au redemarrage.** Un
    appel dont la facture est inconnue — panne apres envoi, cout absent, cout invalide — reserve
    `reserve` dollars sur le plafond, et le coupe-circuit refuse tous les appels suivants : on ne sait
    pas ce qu'on a deja paye.

    **Il n'y a pas de rapprochement, et c'est un choix** (revue du livrable 18). Une methode
    `reconcile` existait, qu'aucun chemin de production n'appelait : elle promettait une reprise qui
    n'avait pas lieu. Rapprocher demanderait l'identifiant de generation d'OpenRouter, et c'est
    precisement ce qui manque dans le cas qui motive la reserve — une panne de transport ne rend
    aucune reponse, donc aucun identifiant. La suspension dure donc jusqu'au redemarrage, qui remet
    les compteurs a zero ; ce qui borne la depense a travers les redemarrages est le plafond **de la
    cle chez le fournisseur**, verifie a chaque demarrage (`app/keylimit.py`). `/health` le montre
    (`suspended`, `reserved_usd`), pour qu'un service qui refuse tout ne passe pas pour une panne.
    """

    ceiling: float
    spent: float = 0.0
    calls: int = 0
    max_calls: int = 100
    reserve: float = 0.01
    #: Les reserves des appels au cout indetermine. Elles ne se liberent qu'avec le processus.
    unsettled: list[float] = field(default_factory=list)
    _lock: object = field(default_factory=Lock, repr=False)

    @property
    def reserved(self) -> float:
        """Ce qui est reserve pour des appels au cout indetermine."""
        return sum(self.unsettled.copy())

    @property
    def uncertain(self) -> bool:
        """Vrai des qu'un appel a un cout indetermine : le coupe-circuit reste ouvert jusqu'au redemarrage."""
        return bool(self.unsettled)

    @property
    def exhausted(self) -> bool:
        return (
            self.uncertain
            or self.spent + self.reserved >= self.ceiling
            or (self.max_calls > 0 and self.calls >= self.max_calls)
        )

    def complete(
        self,
        provider: Provider,
        system: str,
        user: str,
        timeout_s: float | None = None,
        *,
        deadline: float | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Completion:
        # Verification et facturation serialisees, y compris entre requetes concurrentes.
        with self._lock:
            if self.exhausted:
                raise BudgetExhausted("Budget indisponible.")

            if deadline is not None:
                remaining = deadline - clock()
                if remaining <= 0:
                    raise TimeoutError("Echeance depassee avant l'appel.")
                timeout_s = remaining if timeout_s is None else min(remaining, timeout_s)

            reservation = min(self.reserve, self.ceiling - self.spent)
            self.calls += 1

            try:
                # Sans echeance, l'appel garde sa forme d'origine : un fournisseur qui ne connait pas
                # `timeout_s` reste utilisable hors du service (outillage, tests anterieurs).
                completion = (
                    provider.complete(system, user)
                    if timeout_s is None
                    else provider.complete(system, user, timeout_s=timeout_s)
                )
            except Exception:
                # Une panne ne prouve pas l'absence de facturation : la reserve tient.
                self.unsettled.append(reservation)
                raise

            if not completion.cost_known or _cost(completion.cost_usd) is None:
                self.unsettled.append(reservation)
                completion.cost_known = False
                completion.cost_usd = 0.0
            else:
                self.spent += completion.cost_usd

            return completion

    def charge(self, amount: float) -> None:
        self.spent += max(0.0, amount)
        self.calls += 1


@dataclass
class ScriptedProvider:
    """Un fournisseur de test : il rend les reponses qu'on lui a donnees, dans l'ordre.

    Il n'est pas un bouchon de commodite mais la condition pour que le graphe soit testable. Le noeud
    `self_check` a une reprise : l'eprouver demande un fournisseur qui se trompe d'abord et se corrige
    ensuite, ce qu'aucun vrai modele ne fait sur commande.
    """

    replies: list[str] = field(default_factory=list)
    model: str = "test/modele"
    cost_each: float = 0.0
    seen: list[tuple[str, str]] = field(default_factory=list)
    timeouts: list[float | None] = field(default_factory=list)

    def complete(self, system: str, user: str, timeout_s: float | None = None) -> Completion:
        self.seen.append((system, user))
        self.timeouts.append(timeout_s)

        text = self.replies.pop(0) if self.replies else "{}"

        return Completion(
            text=text,
            model=self.model,
            prompt_tokens=len(user) // 4,
            completion_tokens=len(text) // 4,
            cost_usd=self.cost_each,
        )


class OpenRouterProvider:
    """Projection du contrat HTTP OpenRouter vers les donnees utiles au graphe et au budget."""

    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        if not settings.configured:
            raise RuntimeError(
                "Aucune cle d'API. Renseignez OPENROUTER_API_KEY dans l'environnement du service — "
                "jamais dans un fichier de configuration."
            )

        self._settings = settings
        self._transport = transport

    def complete(self, system: str, user: str, timeout_s: float | None = None) -> Completion:
        started = time.perf_counter()
        settings = self._settings
        timeout = settings.timeout_s if timeout_s is None else min(settings.timeout_s, timeout_s)
        if timeout <= 0:
            raise TimeoutError("Echeance depassee avant l'appel.")
        body = {
            "model": settings.model,
            "temperature": settings.temperature,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
            "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            **_extra_body(settings),
        }
        response = call(lambda: request_json(
            settings, "POST", "/chat/completions", timeout, body=body, transport=self._transport
        ), timeout)
        elapsed = int((time.perf_counter() - started) * 1000)
        usage = response.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        cost = _cost(usage.get("cost", response.get("cost")))

        return Completion(
            text=_text_of(response),
            model=_identity(response.get("model")),
            provider=_identity(response.get("provider"), spaces=True),
            prompt_tokens=_token_count(usage.get("prompt_tokens")),
            completion_tokens=_token_count(usage.get("completion_tokens")),
            cost_usd=cost if cost is not None else 0.0,
            cost_known=cost is not None,
            latency_ms=elapsed,
        )


def _extra_body(settings: Settings) -> dict:
    """Les champs propres a OpenRouter, hors du vocabulaire OpenAI.

    `usage.include` fait renvoyer le cout reel **dans la reponse**. Sans lui il faut interroger la
    generation apres coup, ce que ce service ne fait pas — d'ou une colonne de cout vide dans les
    tableaux d'evaluation, qui est la seule chose qu'on ne peut pas reconstituer plus tard.

    `reasoning` n'est ajoute que si `Settings.reasoning` n'est pas vide. Le defaut livre est
    desormais `off` — le modele livre sait raisonner, et le p95 qui a decide de son choix a ete
    mesure sans reflexion. Passer `HORDINARY_REASONING=` vide rend chaque modele a son reglage
    d'usine, ce qu'il faut faire pour comparer : on ne compare pas des modeles en en bridant un seul.
    """
    body: dict = {"usage": {"include": True}}

    mode = (settings.reasoning or "").strip().lower()

    if mode in ("off", "false", "disabled"):
        body["reasoning"] = {"enabled": False}
    elif mode:
        body["reasoning"] = {"effort": mode}

    return body


def _cost(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _token_count(value: object) -> int:
    return value if type(value) is int and 0 <= value <= 2**30 - 1 else 0


def _identity(value: object, *, spaces: bool = False) -> str:
    pattern = r"[A-Za-z0-9][A-Za-z0-9._:/ -]{0,127}" if spaces else r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}"
    return value if isinstance(value, str) and re.fullmatch(pattern, value) else ""


def _text_of(response: dict) -> str:
    """Lit la premiere sortie, en chaine ou blocs de texte selon le fournisseur."""
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None

    if isinstance(content, str):
        return content

    if isinstance(content, list):
        return "".join(
            part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)
        )

    return ""


def parse_json(text: str) -> dict | None:
    """Lit le JSON d'une completion, y compris quand le modele l'a enrobe de prose ou de balises.

    Ce rattrapage n'est pas une faveur faite au modele : c'est la difference entre un taux de
    compilation qui mesure la comprehension et un taux qui mesure la discipline de formatage. Ce qui
    est verifie ensuite, ce sont les symboles — et la, rien n'est rattrape.
    """
    if not text:
        return None

    stripped = text.strip()

    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        _, _, stripped = stripped.partition("\n")

    try:
        parsed = json.loads(stripped)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    end = stripped.rfind("}")

    if start < 0 or end <= start:
        return None

    try:
        parsed = json.loads(stripped[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None
