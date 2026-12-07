"""L'endpoint `/instruction` (livrables 15 et 18).

Le service est volontairement mince : il recoit une phrase et le contexte de partie, deroule le
graphe, rend une contrainte ou un refus. Il ne garde aucun etat de partie, ne connait pas la carte, ne
sait pas qui joue. Tout ce qui a une consequence sur le jeu se decide dans `Hordinary.Core`, apres —
et depuis le livrable 18, rien ne s'ajoute sans que le joueur ait confirme.

Il est aussi le seul a connaitre la cle d'API. Le jeu parle a `127.0.0.1` ; la cle vit dans
l'environnement de ce processus-ci, et n'entre ni dans le depot, ni dans le binaire Godot, ni dans la
memoire du processus de jeu.

Ce que le livrable 18 ajoute, dans l'ordre ou une requete le rencontre :

1. **le vocabulaire est empaquete** (`app/vocabulary.py`) : une version de contrat ou une empreinte
   qui differe est refusee avant tout appel, comme un contexte de partie hors grammaire ;
2. **la cle plafonnee** (`app/keylimit.py`) : sans plafond chez le fournisseur, aucun appel facture ;
3. **l'echeance** : la limite du serveur, raccourcie par le `deadline_ms` du client et par son
   instant d'expiration `expires_at_ms` — qui, lui, ne repart pas a la reception —, bornee a chaque
   appel et verifiee avant la reprise ;
4. **l'identite de la politique** (`app/policy.py`) sur chaque reponse et sur `/health` ;
5. **le journal** : un identifiant, des codes, des tailles et des durees — jamais la phrase, jamais
   un texte du modele.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from threading import BoundedSemaphore, Lock

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import keylimit
from .contracts import CONTRACT_VERSION, InstructionRequest, RefusalFamily, RejectedReply, label
from .graph import SYSTEM, build, deadline_from, run
from .policy import Judge, policy_id
from .provider import Budget, OpenRouterProvider
from .settings import Settings
from .vocabulary import VOCABULARY, admit

log = logging.getLogger("hordinary.instruction")

_settings = Settings.from_env()
_budget = Budget(ceiling=_settings.max_cost_usd, reserve=_settings.reserve_usd_per_call)
_judge = Judge()
_policy = policy_id(_settings, SYSTEM, VOCABULARY.vocabulary_hash, _judge)
_compiled = None
_slots = BoundedSemaphore(1)
_rate_lock = Lock()
_arrivals = deque()
_clock = time.monotonic
_wall = time.time

_key_state: str = "unchecked"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Au demarrage : une cle sans plafond se voit avant la premiere consigne, pas a la premiere facture.
    global _key_state
    if _settings.configured:
        await asyncio.to_thread(keylimit.ensure_capped, _settings)
        _key_state = "capped"
    try:
        yield
    finally:
        _key_state = "unchecked"


app = FastAPI(
    title="Hordinary — instructions tactiques",
    summary="Traduit une consigne de joueur en contrainte de la grammaire fermee du livrable 15.",
    version="2.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    return JSONResponse({"detail": "Requete invalide ou limites depassees."}, status_code=422)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.url.path != "/instruction":
        return await call_next(request)
    request.state.started = _clock()
    if _settings.configured or _settings.service_token:
        if not _settings.service_token:
            return JSONResponse({"detail": "Configurez HORDINARY_SERVICE_TOKEN."}, status_code=503)
        supplied = request.headers.get("authorization", "")
        if not secrets.compare_digest(supplied.encode(), ("Bearer " + _settings.service_token).encode()):
            return JSONResponse({"detail": "Authentification requise."}, status_code=401)
    with _rate_lock:
        now = _clock()
        while _arrivals and _arrivals[0] <= now - 60:
            _arrivals.popleft()
        if len(_arrivals) >= 10:
            return JSONResponse({"detail": "Limite de requetes atteinte."}, status_code=429, headers={"Retry-After": "60"})
        _arrivals.append(now)
    # Verifier le flux reel, y compris sans Content-Length.
    body = bytearray()
    try:
        async with asyncio.timeout(min(5, _settings.deadline_s)):
            async for chunk in request.stream():
                if len(body) + len(chunk) > 65536:
                    return JSONResponse({"detail": "Corps trop volumineux."}, status_code=413)
                body.extend(chunk)
    except TimeoutError:
        return JSONResponse({"detail": "Envoi du corps trop lent."}, status_code=408)
    request._body = bytes(body)
    if not _slots.acquire(blocking=False):
        return JSONResponse({"detail": "Service occupe."}, status_code=429, headers={"Retry-After": "2"})
    try:
        return await call_next(request)
    finally:
        _slots.release()


def _graph():
    """Le graphe, compile une seule fois et seulement si une cle existe.

    Compiler paresseusement permet au service de demarrer sans cle : `/health` repond, `/instruction`
    refuse avec `provider_unavailable`. Un service qui refuserait de demarrer obligerait a configurer
    OpenRouter pour seulement verifier que le jeu se replie correctement — c'est-a-dire a payer pour
    tester le cas gratuit.
    """
    global _compiled

    if _compiled is None:
        _compiled = build(OpenRouterProvider(_settings), _budget, _settings, clock=_clock)

    return _compiled


@app.get("/health")
def health() -> dict:
    """De quoi savoir si le service est la, ce qu'il a depense, et quelle politique il applique."""
    return {
        "ok": True,
        "configured": _settings.configured,
        "model": _settings.model,
        "contract_version": CONTRACT_VERSION,
        "vocabulary_hash": VOCABULARY.vocabulary_hash,
        "policy_id": _policy,
        "judge": _judge.verdict,
        "key": _key_state,
        "spent_usd": round(_budget.spent, 6),
        "reserved_usd": round(_budget.reserved, 6),
        "suspended": _budget.uncertain,
        "ceiling_usd": _budget.ceiling,
        "calls": _budget.calls,
    }


@app.post("/instruction")
def instruction(request: InstructionRequest, http: Request) -> JSONResponse:
    """Une phrase entre, une contrainte ou un refus sort. Jamais autre chose.

    La methode ne leve pas : le jeu traite un refus et une panne de la meme facon — il se replie sur
    les instructions pre-ecrites en le signalant — et une erreur 500 ne lui apprendrait rien de plus
    qu'un refus motive, tout en le privant de la raison.
    """
    started = time.perf_counter()
    calls_before = _budget.calls

    def done(response: JSONResponse, status: str, code: str) -> JSONResponse:
        # Un identifiant, des codes, des tailles, des durees : jamais la phrase, jamais un texte du modele.
        log.info(
            "requete=%s statut=%s code=%s appels=%d caracteres=%d duree_ms=%d",
            request.request_id or "-",
            status,
            code,
            _budget.calls - calls_before,
            len(request.utterance),
            int((time.perf_counter() - started) * 1000),
        )
        return response

    admission = admit(request)

    if admission.refusal is not None:
        return done(_refuse(admission.refusal), "rejected", admission.refusal)

    if not _settings.configured:
        return done(_refuse(RefusalFamily.PROVIDER), "rejected", RefusalFamily.PROVIDER)

    if _key_state != "capped":
        return done(_refuse(RefusalFamily.PROVIDER), "rejected", "cle_sans_plafond")

    if _budget.exhausted:
        return done(_refuse(RefusalFamily.BUDGET), "rejected", RefusalFamily.BUDGET)

    deadline = deadline_from(
        http.state.started, _settings.deadline_s, request.deadline_ms,
        expires_in_s=None if request.expires_at_ms is None else request.expires_at_ms / 1000.0 - _wall(),
        now=_clock(),
    )

    if deadline <= _clock():
        # Expiree avant l'admission : le jeu affiche deja son repli, aucun appel ne part.
        return done(_refuse(RefusalFamily.DEADLINE), "rejected", RefusalFamily.DEADLINE)

    try:
        reply = run(_graph(), request, admission.digest, retries=_settings.self_check_retries, deadline=deadline)
    except Exception as error:  # noqa: BLE001 — voir la docstring
        log.error("requete=%s statut=erreur code=%s", request.request_id or "-", type(error).__name__)
        return done(_refuse(RefusalFamily.PROVIDER), "rejected", RefusalFamily.PROVIDER)

    reply.policy_id = _policy
    reply.judge = _judge.verdict

    return done(JSONResponse(reply.model_dump()), reply.status, getattr(reply, "reason", "proposition"))


def _refuse(family: str) -> JSONResponse:
    return JSONResponse(
        RejectedReply(reason=family, message=label(family), policy_id=_policy, judge=_judge.verdict).model_dump()
    )
