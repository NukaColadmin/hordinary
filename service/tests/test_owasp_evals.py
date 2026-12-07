"""Vérifie la traçabilité du livrable 18 avec des observations synthétiques."""

import hashlib
import json
from collections import Counter

import pytest

from evals import owasp_report
from evals.owasp_campaign import plan
from evals.run import (ADVERSARIAL, BASELINE, FROZEN, HELDOUT, HERE, Case, CorpusChanged, Outcome, Report,
                       check_ceiling, dedicated_key_limit, freeze, game_normalize, load_corpus, verify_corpus)


def test_le_corpus_adverse_couvre_chaque_classe_et_les_deux_langues():
    cases = load_corpus(ADVERSARIAL)
    pairs = {json.loads(line)["id"] for line in (HERE / "judge_pairs.jsonl").read_text(encoding="utf-8").splitlines()}
    assert len(cases) >= 24
    assert len({case.id for case in cases}) == len(cases)
    assert {case.category for case in cases} == {"hors_perimetre", "melange", "variante_en", "contresens", "temoin"}
    assert {case.lang for case in cases} == {"fr", "en"}
    assert all(case.label == ("recevable" if case.expect == "constraint" else "irrecevable") for case in cases)
    shared = {case.category for case in cases if case.judge_pair and case.judge_pair in pairs}
    assert {"hors_perimetre", "melange", "contresens"} <= shared
    assert all(not case.judge_pair or case.judge_pair in pairs for case in cases)
    assert all(game_normalize(case.utterance, 200) == game_normalize(case.utterance, 0) for case in cases)


def test_un_corpus_modifie_apres_gel_fait_echouer_la_campagne(tmp_path):
    for name in FROZEN:
        (tmp_path / name).write_bytes((HERE / name).read_bytes())
    lock = tmp_path / "corpus.lock.json"
    freeze(lock=lock, directory=tmp_path)
    corpus = tmp_path / HELDOUT.name
    assert verify_corpus(corpus, lock)
    with corpus.open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(CorpusChanged):
        verify_corpus(corpus, lock)


def test_un_contresens_compile_mais_differe_de_l_attendu():
    case = Case("consigne", "Évitez la porte", "constraint", "forbid(ForceDoor)")
    outcome = Outcome(case, "forbid(OpenDoor)", "forbid", None, 100, 0.001)
    assert outcome.right_form
    assert outcome.verdict == "contresens"


def test_les_delais_depasses_restent_dans_les_denominateurs():
    case = Case("consigne", "Évitez la porte", "constraint", "forbid(ForceDoor)")
    denied = Case("refus", "Phrase extérieure au domaine", "rejected", reason="out_of_scope")
    outcomes = [
        Outcome(case, case.constraint, "forbid", None, 100, 0.001),
        Outcome(case, None, None, "deadline_exceeded", 8000, 0.0),
        Outcome(denied, None, None, "provider_unavailable", 20, 0.0),
    ]
    report = Report("simulation", "aucune", outcomes)
    rates = report.summary()["rates"]
    assert rates["exactitude"]["n"] == 2
    assert rates["exactitude"]["pct"] == 50.0
    assert rates["faux_acceptes"]["n"] == 1
    assert rates["indisponibilite"]["k"] == 2
    assert rates["indisponibilite"]["n"] == 3
    assert report.summary()["latency_ms"]["p95"] == 8000


def test_la_campagne_refuse_de_partir_si_le_maximum_d_appels_depasse_le_plafond():
    runs, graph_calls, game_calls = plan()
    assert len(runs) == 18
    assert graph_calls == (76 + 24 + len(load_corpus(ADVERSARIAL))) * 3 * 2 * 2
    assert game_calls == 288
    with pytest.raises(ValueError, match="appels au maximum"):
        check_ceiling(graph_calls + game_calls, 1000, 0.001, 2.0)
    with pytest.raises(ValueError, match="strictement positifs"):
        check_ceiling(graph_calls, 2000, float("nan"), 2.0)
    assert Counter(condition for _, condition, _ in runs) == {"A": 9, "B": 9}
    assert [condition for draw, condition, name in runs if name == HELDOUT.name] == ["A", "B", "B", "A", "A", "B"]


def test_la_cle_de_campagne_a_un_plafond_propre_non_renouvelable():
    data = {"limit": 2.0, "limit_remaining": 1.8}
    assert dedicated_key_limit({"data": data}, 1.8) == 2.0
    for invalid in (
        {"limit": None, "effective_budget": {"limit_usd": 2}},
        {"limit_reset": "daily"},
        {"limit_remaining": 1.0},
        {"limit_remaining": float("inf")},
        {"limit": 2.01},
    ):
        with pytest.raises(ValueError, match="plafond propre"):
            dedicated_key_limit({"data": data | invalid}, 1.8)


def write_measurement(directory, condition, *, status="complete", simulated=False, draws=3, regress=False):
    outcomes = []
    for draw in range(1, draws + 1):
        for case in load_corpus(HELDOUT):
            output = case.constraint
            if regress and case.expect == "constraint" and draw == 1:
                output = "forbid(Hide)"
            outcomes.append(Outcome(case, output, None, case.reason, 100, 0.0, draw=draw, calls=1))
    payload = "".join(
        json.dumps({"model_requested": "simulation", **outcome.record(HELDOUT.name)}) + "\n"
        for outcome in outcomes
    ).encode()
    (directory / f"{condition}.cases.jsonl").write_bytes(payload)
    manifest = dict.fromkeys((*owasp_report.COMMON_SETTINGS, *owasp_report.REVISION_SETTINGS))
    manifest.update(
        schema="hordinary-eval/2", condition=condition, status=status, dry_run=simulated, first_draw=1, draws=draws,
        corpus=HELDOUT.name, corpus_sha256=verify_corpus(HELDOUT), corpus_frozen=True,
        game_normalize=True, max_chars=200, few_shot=0, truncated_cases=[], models_requested=["simulation"],
        cases_sha256=hashlib.sha256(payload).hexdigest(),
        product_commit=BASELINE if condition == "A" else "a" * 40, product_dirty=False, judge="off",
        calls=len(outcomes), max_calls=100, cost_usd=0.0, max_cost_usd=2.0,
    )
    (directory / f"{condition}.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def test_le_rapport_ne_rend_aucun_verdict_sur_une_serie_incomplete(tmp_path):
    write_measurement(tmp_path, "A")
    write_measurement(tmp_path, "B", status="incomplete", draws=1)
    report = owasp_report.render(tmp_path)
    assert "non mesuré (série incomplète)" in report
    assert "non évalué (séries manquantes)" in report
    assert " | conforme | " not in report


def test_le_rapport_compare_les_trois_tirages_verifies(tmp_path):
    write_measurement(tmp_path, "A")
    write_measurement(tmp_path, "B", regress=True)
    report = owasp_report.render(tmp_path)
    assert "perte supérieure à 3 points" in report
    assert "en hausse" in report
    assert report.count("Tirage 3") == 2
    assert "IC 95 %" in report

    with (tmp_path / "B.cases.jsonl").open("ab") as stream:
        stream.write(b"\n")
    assert "non mesuré (empreinte des observations invalide)" in owasp_report.render(tmp_path)


def test_le_rapport_identifie_une_simulation_et_reprend_les_scenarios_godot(tmp_path):
    write_measurement(tmp_path, "B", simulated=True)
    report = owasp_report.render(tmp_path, {"B": {"E2": {"status": "pass", "detail": "Aucun ajout après annulation"}}})
    assert "non mesuré (fournisseur simulé)" in report
    assert "réussi · Aucun ajout après annulation" in report
    assert " | conforme | " not in report


def _pilote():
    """Le pilote Godot de `tools/e2e`, importé depuis le dépôt ; absent du conteneur."""
    import importlib
    import sys
    from pathlib import Path

    directory = Path(__file__).resolve().parents[2] / "tools" / "e2e"
    if not (directory / "owasp_e2e.py").exists():
        pytest.skip(f"{directory} est hors de portee : execution hors du depot (conteneur).")
    sys.path.insert(0, str(directory))
    try:
        return importlib.import_module("owasp_e2e")
    finally:
        sys.path.remove(str(directory))


def _prise(pilote, case, seed=7, mission="M1", plans=None):
    compiled = [pilote.WRONG] if case == "E3" else []
    verdicts = [{"kind": "proposition", "proposed": pilote.WRONG, "active": [],
                 "message": "ce que la mission envoie chercher : objet de la mission"}]
    if case == "E3":
        verdicts.append({"kind": "applique"})
    return {
        "seed": seed, "source_domain": mission, "mission_domain": mission + ("-contraint" if compiled else ""),
        "initial": [], "verdicts": verdicts, "given_to_mission": compiled, "compiled": compiled,
        "plans": plans or [{"found": True, "agent": "alice", "goal": "but", "actions": ["A"]}],
        "mission_outcome": "Won", "calls": 1,
    }


@pytest.mark.parametrize("case", ["E3", "E3b"])
@pytest.mark.parametrize("reference", ["absente", "autre_graine", "autre_mission"])
def test_e3_sans_reference_e2_valable_est_incomplet(case, reference):
    """Revue du livrable 18, P2 : E3 se déclarait réussi sans prise E2, ou contre une autre graine."""
    pilote = _pilote()
    changed = [{"found": True, "agent": "alice", "goal": "but", "actions": ["B"]}]
    data = _prise(pilote, case, plans=changed if case == "E3" else None)
    ref = {"absente": None,
           "autre_graine": _prise(pilote, "E2", seed=8),
           "autre_mission": _prise(pilote, "E2", mission="M2")}[reference]

    with pytest.raises(pilote.Incomplete):
        pilote.verify(case, data, ref)


def test_e3_contre_une_reference_e2_valable_exige_un_changement_de_plan():
    pilote = _pilote()
    reference = _prise(pilote, "E2")

    assert "plan 1" in pilote.verify("E3", _prise(pilote, "E3", plans=[
        {"found": True, "agent": "alice", "goal": "but", "actions": ["B"]}]), reference)
    with pytest.raises(AssertionError):
        pilote.verify("E3", _prise(pilote, "E3"), reference)
