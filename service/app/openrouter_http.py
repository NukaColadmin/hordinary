"""Transport OpenRouter borne par une echeance et par la taille du corps.

**Une boucle asyncio persistante, et non `asyncio.run()` a chaque appel** (revue du livrable 18,
LLM06). `asyncio.run()` ferme sa boucle en attendant l'executeur par defaut, ou tourne la resolution
DNS (`getaddrinfo`, bloquant, sur un fil). L'echeance annulait bien le transport, mais l'appelant
attendait ensuite la fin de la resolution : un appel borne a 100 ms a rendu la main apres 417 ms
devant un resolveur lent, et le seul creneau de traduction du service restait occupe pendant ce temps.
Sur une boucle qui ne se ferme jamais, la resolution abandonnee finit seule dans son fil, et l'appelant
rend la main a l'echeance. `call` borne en plus l'attente cote appelant : meme une boucle bloquee ne
retient personne au-dela de l'echeance.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, Coroutine
from typing import Any

import httpx

from .settings import Settings

MAX_RESPONSE_BYTES = 64 * 1024

_loop: asyncio.AbstractEventLoop | None = None
_loop_lock = threading.Lock()


def _transport_loop() -> asyncio.AbstractEventLoop:
    """La boucle du transport, demarree au premier appel sur un fil demon, puis partagee."""
    global _loop
    with _loop_lock:
        if _loop is None or _loop.is_closed():
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, name="hordinary-transport", daemon=True).start()
            _loop = loop
        return _loop


def call(factory: Callable[[], Coroutine[Any, Any, dict]], timeout_s: float) -> dict:
    """Deroule une coroutine de transport sur la boucle persistante, et rend la main a l'echeance."""
    if timeout_s <= 0:
        raise TimeoutError("Echeance depassee avant l'appel.")
    future = asyncio.run_coroutine_threadsafe(factory(), _transport_loop())
    try:
        return future.result(timeout=timeout_s)
    except TimeoutError:
        future.cancel()
        raise TimeoutError("Echeance de transport depassee.") from None


async def request_json(
    settings: Settings,
    method: str,
    path: str,
    timeout_s: float,
    *,
    body: dict | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    # Le delai HTTP borne une operation de transport ; l'echeance asyncio borne leur somme.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    async with asyncio.timeout_at(deadline), httpx.AsyncClient(
        timeout=timeout_s, follow_redirects=False, trust_env=False, transport=transport
    ) as client:
        if loop.time() >= deadline:
            raise TimeoutError("Echeance depassee avant l'envoi.")
        async with client.stream(
            method,
            settings.base_url.rstrip("/") + path,
            json=body,
            headers={
                "Authorization": f"Bearer {settings.api_key}",
                "Accept-Encoding": "identity",
            },
        ) as response:
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise ValueError("Encodage de reponse fournisseur inattendu.")

            content = bytearray()
            async for chunk in response.aiter_bytes():
                if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise ValueError("Reponse fournisseur trop volumineuse.")
                content.extend(chunk)

    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise ValueError("Reponse fournisseur hors contrat.")
    return payload
