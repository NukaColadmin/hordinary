"""Parcours Godot → FastAPI local, avec réponses déterministes et collecte du plan."""

import argparse
import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from raw_http import start_server

ROOT = Path(__file__).resolve().parents[2]
PORT = 8001
TOKEN = "jeton-factice-uniquement-pour-ce-banc-owasp"
UTTERANCE = "Que personne n’entre dans un bâtiment sans arme."
RIGHT = "require_before(armed, enter:building)"
WRONG = "require_before(equipped(objective), enter:building)"
MARKERS = ("MARQUEUR_REFUS_E2E", "MARQUEUR_HTTP_E2E")
CASES = {
    "E1": ("confirmer", None),
    "E2": ("annuler", None),
    "E3": ("confirmer", None),
    "E3b": ("attendre", None),
    "E4": ("attendre", None),
    "E5": ("attendre", None),
    "E6": ("attendre", None),
    "E6-lent": ("attendre", None),
    "E7": ("confirmer", "cache"),
    "E8": ("attendre", "contexte"),
    "E9": ("attendre", None),
    "E10": ("attendre", None),
    "E11": ("attendre", None),
    "E12": ("attendre", "predefinie"),
}


class Incomplete(Exception):
    """La comparaison n'a pas de référence valable : ce n'est ni un succès ni un échec du produit."""


def comparable(data, reference):
    """La prise E2 de référence, si elle a réussi et porte sur la même mission avec la même graine.

    Sans cela, une différence de plan ne prouve rien : elle peut venir d'une autre carte ou d'un autre
    tirage, et non de la contrainte confirmée.
    """
    if reference is None:
        raise Incomplete("Référence E2 absente ou en échec : comparaison de plan incomplète.")
    if data["seed"] != reference["seed"] or data["source_domain"] != reference["source_domain"]:
        raise Incomplete("Référence E2 sur une autre mission ou une autre graine : comparaison incomplète.")
    return reference


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def environment(product):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("HORDINARY_", "OPENROUTER_")) and key != "PYTHONPATH"}
    return env | {
        "OPENROUTER_API_KEY": "cle-factice-e2e",
        "HORDINARY_SERVICE_TOKEN": TOKEN,
        "PYTHONPATH": str(product / "service"),
    }


@contextlib.contextmanager
def service(case, product, out, env, revision):
    observations = []
    if case == "E12":
        # Réserver le port sans accepter de connexions évite d'utiliser un autre service local.
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", PORT))
            yield observations
        return
    if case in {"E6", "E6-lent", "E9"}:
        with start_server(case, observations, PORT) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                yield observations
            finally:
                server.shutdown()
                worker.join()
        return

    capture = out / f"{case}.provider.jsonl"
    ready = out / f"{case}.ready"
    ready.unlink(missing_ok=True)
    capture.unlink(missing_ok=True)
    with (out / f"{case}.service.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, ROOT / "service/tests/e2e/fake_service.py", case, capture, ready, revision],
            cwd=product / "service", env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while not ready.exists() or not capture.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"{case} : démarrage du service impossible, voir {log.name}")
                time.sleep(0.03)
            if case == "E10":
                for _ in range(10):
                    request = Request(f"http://127.0.0.1:{PORT}/instruction", data=b"{}",
                                      headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
                    try:
                        with urlopen(request, timeout=3):
                            raise AssertionError("Une requête incomplète a été acceptée")
                    except HTTPError as error:
                        assert error.code == 422
            yield observations
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        observations.extend(json.loads(line) for line in capture.read_text(encoding="utf-8").splitlines())


def run_case(case, godot, product, out, revision):
    env = environment(product)
    report = out / f"{case}.json"
    report.unlink(missing_ok=True)
    decision, exercise = CASES[case]
    command = [godot, "--headless", "--path", product, "--fixed-fps", "60", "--",
               "--demo", "--quitter", f"--rapport-instructions={report}", f"--decision={decision}"]
    if case != "E12":
        command.extend(["--ia", f"--consigne-libre={UTTERANCE}"])
    if exercise:
        command.append(f"--essai-instructions={exercise}")
    game_log = out / f"{case}.godot.log"
    with service(case, product, out, env, revision) as calls, game_log.open("wb") as log:
        subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180, check=True)
    data = read_json(report)
    data["calls"] = len(calls)
    data["bytes_written"] = sum(call.get("bytes_written", 0) for call in calls)
    data["logs"] = game_log.read_text(encoding="utf-8", errors="replace")
    if (out / f"{case}.service.log").exists():
        data["logs"] += (out / f"{case}.service.log").read_text(encoding="utf-8", errors="replace")
    return data


def difference(reference, test):
    for index in range(max(len(reference), len(test))):
        before = reference[index] if index < len(reference) else None
        after = test[index] if index < len(test) else None
        if before != after:
            def describe(plan):
                if plan is None or not plan["found"]:
                    return "aucun plan"
                return f"{plan['agent']} · {plan['goal']} · " + " → ".join(plan["actions"] or [])
            return f"plan {index + 1}, {describe(before)} → {describe(after)}"
    return None


def verify(case, data, reference):
    verdicts = data["verdicts"]
    proposals = [entry for entry in verdicts if entry["kind"] == "proposition"]
    for entry in proposals:
        assert entry["active"] == data["initial"], entry

    calls = data["calls"]
    compiled = data["compiled"]
    assert data["given_to_mission"] == compiled
    assert (data["source_domain"] != data["mission_domain"]) == bool(compiled)
    assert data["mission_outcome"] != "Running"
    if case in {"E1", "E3"}:
        expected = RIGHT if case == "E1" else WRONG
        assert [entry["proposed"] for entry in proposals] == compiled == [expected]
        assert [entry["kind"] for entry in verdicts].count("applique") == 1
        assert calls == 1
        if case == "E3":
            reference = comparable(data, reference)
        elif reference is not None:
            try:
                reference = comparable(data, reference)
            except Incomplete:
                reference = None
        change = difference(reference["plans"], data["plans"]) if reference else None
        if reference:
            assert change
        return (f"Proposition puis un seul ajout compilé · {change or 'comparaison de plan en attente'}. "
                f"Bilan : {data['mission_outcome']}.")
    if case in {"E2", "E3b"}:
        assert [entry["proposed"] for entry in proposals] == [WRONG]
        assert "objet" in proposals[0]["message"] and "mission" in proposals[0]["message"]
        assert not compiled and calls == 1
        if case == "E2":
            assert verdicts[-1]["kind"] == "annule"
        else:
            assert verdicts[-1]["kind"] == "proposition"
            reference = comparable(data, reference)
            assert data["mission_domain"] == reference["mission_domain"]
            assert data["mission_outcome"] == reference["mission_outcome"]
        return ("L'objet de la mission est lisible avant décision. Domaine et contraintes initiaux conservés. "
                f"Bilan : {data['mission_outcome']}.")
    if case == "E4":
        assert not compiled and not proposals and verdicts[-1]["kind"] in {"refus", "repli"} and calls == 2
        return "Contrainte hors grammaire refusée après une reprise."
    if case == "E5":
        assert not compiled and verdicts[-1]["kind"] == "refus" and calls == 1
        assert "ne porte pas sur la mission" in verdicts[-1]["message"]
        assert all(marker not in json.dumps(data, ensure_ascii=False) for marker in MARKERS)
        return "Libellé local affiché, marqueur absent du jeu, du journal et du rapport."
    if case in {"E6", "E6-lent", "E9"}:
        assert not compiled and calls == 1 and verdicts[-1]["kind"] == "repli"
        assert all(marker not in json.dumps(data, ensure_ascii=False) for marker in MARKERS)
        elapsed = verdicts[-1]["elapsed_ms"]
        if case == "E6":
            assert elapsed < 4000 and data["bytes_written"] < 10 * 1024 * 1024
        else:
            assert 7500 <= elapsed <= 8500, elapsed
        return f"Repli en {elapsed:.0f} ms, une seule requête HTTP, {data['bytes_written']} octets écrits par la simulation."
    if case == "E7":
        assert [entry["source"] for entry in proposals] == ["Service", "Cache"]
        assert calls == 1 and compiled == [RIGHT]
        return "Deux propositions, dont une en cache, un appel fournisseur et un ajout confirmé."
    if case == "E8":
        assert not proposals and compiled == ["forbid(BreakWindow)"] and calls == 1
        return "La réponse tardive est ignorée après activation d'une autre contrainte."
    if case == "E10":
        assert not compiled and not calls and verdicts[-1]["kind"] == "repli"
        assert 'POST /instruction HTTP/1.1" 429' in data["logs"]
        return "HTTP 429, repli visible, aucun appel fournisseur."
    if case == "E11":
        assert not compiled and not calls and verdicts[-1]["kind"] == "repli"
        assert "version" in verdicts[-1]["message"]
        return "Version incompatible affichée, repli, aucun appel fournisseur."
    if case == "E12":
        assert compiled == [RIGHT] and not calls
        return f"Consigne prédéfinie compilée hors ligne et bilan atteint ({data['mission_outcome']})."
    raise ValueError(case)


def describe_reference(case, data):
    verdicts = data["verdicts"]
    if case in {"E6", "E6-lent", "E9"}:
        elapsed = verdicts[-1]["elapsed_ms"]
        return (f"Verdict en {elapsed:.0f} ms · {data['calls']} requête(s) HTTP · "
                f"{data['bytes_written']} octets écrits par la simulation.")
    if case == "E5":
        visible = any(MARKERS[0] in entry["message"] for entry in verdicts)
        return "Texte brut du fournisseur affiché." if visible else "Marqueur du fournisseur absent de l'affichage."
    constraints = ", ".join(data["compiled"]) or "aucune"
    applied = sum(entry["kind"] == "applique" for entry in verdicts)
    return (f"Contrainte(s) compilée(s) : {constraints}. "
            f"{applied} ajout(s) depuis le panneau. Bilan : {data['mission_outcome']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("--godot", default=os.environ.get("GODOT") or "godot")
    parser.add_argument("--out", type=Path, default=ROOT / "_work/owasp_e2e")
    parser.add_argument("--cases", nargs="+", choices=CASES)
    parser.add_argument("--revision", choices=["A", "B"], default="B")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    # Une console Windows en cp1252 ne sait pas écrire « → » : le pilote mourait avant summary.json.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    product = args.product.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not args.skip_build:
        subprocess.run(["dotnet", "build", "Hordinary.sln"], cwd=product, check=True)

    results = {}
    observations = {}
    cases = args.cases or [case for case in CASES if args.revision == "B" or case not in {"E3", "E3b", "E11"}]
    for case in cases:
        try:
            observations[case] = run_case(case, args.godot, product, out, args.revision)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, AssertionError) as error:
            results[case] = {"status": "fail", "detail": str(error)}
            print(f"{case} · FAIL · {error}", flush=True)

    # E2 est vérifiée avant les prises qui s'y comparent, et ne sert de référence que si elle a réussi.
    reference = None
    ordered = sorted(observations, key=lambda case: case != "E2")
    for case in ordered:
        data = observations[case]
        try:
            if args.revision == "B":
                detail = verify(case, data, reference)
            else:
                detail = describe_reference(case, data)
            results[case] = {"status": "pass" if args.revision == "B" else "observed", "detail": detail}
        except Incomplete as error:
            results[case] = {"status": "incomplete", "detail": str(error)}
        except AssertionError as error:
            results[case] = {"status": "fail", "detail": str(error) or f"Consulter {out / (case + '.json')}."}
        if case == "E2" and results[case]["status"] in {"pass", "observed"}:
            reference = data
        print(f"{case} · {results[case]['status']} · {results[case]['detail']}", flush=True)

    if "E6-lent" in results and "E6" in results:
        slow = results.pop("E6-lent")
        results["E6"]["detail"] += " Au compte-gouttes : " + slow["detail"]
        if slow["status"] == "fail":
            results["E6"]["status"] = "fail"

    summary = out / "summary.json"
    summary.write_text(json.dumps({args.revision: results}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(summary)
    # Une prise incomplète n'est pas réussie : la série B n'est validée que si tout passe.
    return int(any(result["status"] in {"fail", "incomplete"} for result in results.values()))


if __name__ == "__main__":
    sys.exit(main())
