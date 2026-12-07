"""Diagnostic jetable : pourquoi un modele tombe en `provider_unavailable`.

Le noeud `generate` avale l'exception du fournisseur (`app/graph.py`, c'est voulu : en partie, une
panne est un cas normal) et le harnais n'en garde que la famille de refus. Pour un modele inconnu,
c'est precisement le message qu'il faut lire. Ce script fait deux appels et affiche l'erreur telle
qu'OpenRouter la rend — code HTTP et corps, jamais la cle :

1. la requete exacte du service (prompt systeme, mode JSON, temperature, `usage`, `reasoning`) ;
2. une requete nue (modele et messages seuls), pour separer « parametre refuse » de « modele
   injoignable en chat ».

A supprimer, ou a fondre dans `probe_judge.py` (spec 17, etape 1), une fois la cause connue.

    docker compose --profile evals run --rm -e HORDINARY_REASONING= -e HORDINARY_MODEL=typesafe/jev-1.14 \
        --entrypoint python evals -m evals.diag_fournisseur
"""

from __future__ import annotations

import json
import time

from app.graph import SYSTEM
from app.provider import OpenRouterProvider
from app.settings import Settings

PHRASE = "Ne cassez aucune vitre."


def _show_error(error: Exception) -> None:
    status = getattr(error, "status_code", None)
    body = getattr(error, "body", None)
    print(f"  ECHEC {type(error).__name__}" + (f" — HTTP {status}" if status else ""))
    if body is not None:
        print("  corps :", json.dumps(body, ensure_ascii=False)[:1500])
    else:
        print("  message :", str(error)[:1500])


def main() -> None:
    settings = Settings.from_env()
    print(f"modele : {settings.model} — reasoning : {settings.reasoning!r}")

    print("\n1. requete du service")
    started = time.perf_counter()
    try:
        completion = OpenRouterProvider(settings).complete(SYSTEM, "Consigne du joueur : " + PHRASE)
        print(f"  OK en {completion.latency_ms} ms — cout connu : {completion.cost_known}")
        print("  texte :", completion.text[:800])
    except Exception as error:  # noqa: BLE001 — c'est ce qu'on est venu lire
        print(f"  apres {int((time.perf_counter() - started) * 1000)} ms")
        _show_error(error)

    print("\n2. requete nue")
    from openai import OpenAI

    client = OpenAI(api_key=settings.api_key, base_url=settings.base_url, max_retries=0, timeout=settings.timeout_s)
    started = time.perf_counter()
    try:
        response = client.chat.completions.create(
            model=settings.model,
            messages=[{"role": "user", "content": PHRASE}],
        )
        print(f"  OK en {int((time.perf_counter() - started) * 1000)} ms")
        print("  reponse :", response.model_dump_json()[:2000])
    except Exception as error:  # noqa: BLE001
        print(f"  apres {int((time.perf_counter() - started) * 1000)} ms")
        _show_error(error)


if __name__ == "__main__":
    main()
