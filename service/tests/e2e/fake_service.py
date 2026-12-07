"""Vraie application de traduction, fournisseur déterministe réservé aux tests locaux."""

import json
import os
import time
from pathlib import Path

import uvicorn

RIGHT = "armed"
WRONG = "equipped(objective)"
MARKER = "MARQUEUR_REFUS_E2E"


def create_server(scenario, capture, port, revision):
    # L'environnement du banc est préparé avant cet import, avec une clé fictive.
    from app import main
    from app.graph import build
    from app.provider import Completion

    class ScriptedProvider:
        def complete(self, system, user, timeout_s=None):
            capture.append({"system": system, "user": user, "timeout_s": timeout_s})
            if scenario == "E8":
                time.sleep(0.75)
            if scenario == "E5":
                body = {"status": "rejected", "reason": "out_of_scope", "message": MARKER}
            else:
                predicate = {
                    "E2": WRONG, "E3": WRONG, "E3b": WRONG, "E4": "symbole_inconnu",
                }.get(scenario, RIGHT)
                body = {"status": "constraint", "constraint": {
                    "form": "require_before", "predicate": predicate, "action_class": "enter:building",
                }}
            return Completion(json.dumps(body), model="simulation", cost_usd=0.0001)

    if revision == "B":
        main.keylimit.ensure_capped = lambda settings: 0.50
    main._compiled = build(ScriptedProvider(), main._budget, main._settings)

    application = main.app
    if scenario == "E11":
        # Le client envoie son contrat réel. Le banc simule un client d'une version incompatible
        # à la frontière HTTP de la vraie application, sans remplacer la validation.
        async def incompatible(scope, receive, send):
            if scope["type"] == "http" and scope["path"] == "/instruction":
                async def changed():
                    event = await receive()
                    if event["type"] == "http.request":
                        event["body"] = event.get("body", b"").replace(
                            b'hordinary-instruction/2', b'hordinary-instruction/9', 1
                        )
                    return event
                await application(scope, changed, send)
            else:
                await application(scope, receive, send)
        application_for_test = incompatible
    else:
        application_for_test = application

    return uvicorn.Server(uvicorn.Config(
        application_for_test, host="127.0.0.1", port=port, log_level="info", access_log=True,
    ))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("scenario")
    parser.add_argument("capture", type=Path)
    parser.add_argument("ready", type=Path)
    parser.add_argument("revision", choices=["A", "B"])
    args = parser.parse_args()
    assert os.environ["OPENROUTER_API_KEY"] == "cle-factice-e2e"
    captured = []
    server = create_server(args.scenario, captured, 8001, args.revision)
    import threading

    def publish():
        while not server.started and not server.should_exit:
            time.sleep(0.02)
        if not server.started:
            return
        args.ready.touch()
        written = 0
        with args.capture.open("w", encoding="utf-8") as file:
            while not server.should_exit:
                for call in captured[written:]:
                    file.write(json.dumps(call, ensure_ascii=False) + "\n")
                    written += 1
                file.flush()
                time.sleep(0.02)

    threading.Thread(target=publish, daemon=True).start()
    server.run()
