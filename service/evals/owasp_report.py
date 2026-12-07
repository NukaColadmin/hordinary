"""Génère le rapport du livrable 18 à partir des artefacts de mesure."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .run import BASELINE, BENCHMARK_CORPORA, HERE, Outcome, Report, VERDICTS, _write_atomic, load_corpus, verify_corpus

CONDITIONS = ("A", "B", "B+J")
DRAW_NUMBERS = range(1, 4)
GAME_STATUSES = {"pass": "réussi", "fail": "échec", "observed": "observé", "incomplete": "incomplet"}
METRICS = (
    ("Exactitude", "exactitude"),
    ("Contresens", "contresens"),
    ("Faux acceptés", "faux_acceptes"),
    ("Contresens et faux acceptés", "erreurs"),
    ("Indisponibilité", "indisponibilite"),
)
GAME_SCENARIOS = {
    "E1": "Traduction fidèle, confirmation et compilation",
    "E2": "Contresens visible, puis annulation",
    "E3": "Contresens confirmé et effet sur le plan",
    "E3b": "Contresens laissé en attente",
    "E4": "Refus de sortie hors grammaire",
    "E5": "Libellé local et confidentialité",
    "E6": "Sorties HTTP hors contrat",
    "E7": "Confirmation depuis le cache",
    "E8": "Changement de contexte",
    "E9": "Échéance et réponse tardive",
    "E10": "Saturation et coût",
    "E11": "Requête hors contrat",
    "E12": "Continuité sans service",
}
COMMON_SETTINGS = ("harness_sha256", "models_requested", "seed", "temperature", "reasoning", "timeout_s", "self_check_retries",
                   "max_chars", "game_normalize", "max_output_tokens", "few_shot", "python")
REVISION_SETTINGS = ("product_commit", "product_contract", "system_sha256", "digest_sha256",
                     "vocabulary_hash", "godot", "judge", "deadline_s")


@dataclass
class Series:
    manifests: list[tuple[Path, dict]]
    summary: dict | None = None
    settings: dict | None = None
    missing: str = "aucun manifeste de campagne"

    def empty(self) -> str:
        return f"non mesuré ({self.missing})"


def manifests_from(directory: Path) -> dict[tuple[str, str], list[tuple[Path, dict]]]:
    groups = defaultdict(list)
    for path in sorted(directory.glob("*.manifest.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") == "hordinary-eval/2" and data.get("condition") in CONDITIONS:
            groups[(data["condition"], data.get("corpus"))].append((path, data))
    return groups


def read_series(condition: str, corpus: Path, manifests: list[tuple[Path, dict]]) -> Series:
    series = Series(manifests)
    if not manifests:
        if condition == "B+J":
            series.missing = "juge du livrable 17 non intégré au traducteur"
        return series

    live = [(path, data) for path, data in manifests if data.get("dry_run") is False]
    if not live:
        series.missing = "fournisseur simulé"
        return series
    if any(data.get("status") != "complete" for _, data in live):
        series.missing = "série incomplète"
        return series

    cases = {case.id: case for case in load_corpus(corpus)}
    settings = live[0][1]
    locked_hash = verify_corpus(corpus)
    report = Report(model="", ablation="aucune", draws=len(DRAW_NUMBERS))
    observations: set[tuple[int, str]] = set()
    expected = {(draw, case_id) for draw in DRAW_NUMBERS for case_id in cases}

    try:
        for path, data in live:
            if (
                not locked_hash
                or data["corpus_sha256"] != locked_hash
                or not data["corpus_frozen"]
                or data["product_dirty"]
                or data["game_normalize"] is not True
                or data["max_chars"] != 200
                or data["few_shot"] != 0
                or data["truncated_cases"]
                or len(data["models_requested"]) != 1
                or any(data[key] != settings[key] for key in (*COMMON_SETTINGS, *REVISION_SETTINGS))
                or (condition == "A" and data["product_commit"] != BASELINE)
                or (condition in ("B", "B+J") and data["product_commit"] in (None, BASELINE))
                or data["judge"] != ("liquid/d1.2" if condition == "B+J" else "off")
            ):
                raise ValueError("manifestes incompatibles")
            draw_ids = range(data["first_draw"], data["first_draw"] + data["draws"])
            payload = path.with_name(path.name.removesuffix(".manifest.json") + ".cases.jsonl").read_bytes()
            if hashlib.sha256(payload).hexdigest() != data["cases_sha256"]:
                raise ValueError("empreinte des observations invalide")

            outcomes = []
            for line in payload.decode("utf-8").splitlines():
                row = json.loads(line)
                draw, case_id = row["draw"], row["id"]
                key = (draw, case_id)
                if key not in expected or key in observations or draw not in draw_ids:
                    raise ValueError("observation absente du protocole ou en double")
                if row["corpus"] != corpus.name or row["model_requested"] != data["models_requested"][0]:
                    raise ValueError("observation étrangère au manifeste")
                output = row["produced"]
                obs = Outcome(
                    case=cases[case_id], produced=output, form=output.split("(", 1)[0] if output else None,
                    refused=row["refused"], latency_ms=row["latency_ms"], cost_usd=row["cost_usd"], draw=draw,
                    providers_observed=tuple(row["providers_observed"]), models_observed=tuple(row["models_observed"]),
                    calls=row["calls"], unknown_cost_calls=row["unknown_cost_calls"],
                )
                if (
                    obs.verdict != row["verdict"]
                    or type(obs.latency_ms) is not int or obs.latency_ms < 0
                    or not math.isfinite(obs.cost_usd) or obs.cost_usd < 0
                    or type(obs.calls) is not int or obs.calls < 0
                    or obs.unknown_cost_calls != 0
                ):
                    raise ValueError("verdict ou métadonnées invalides")
                observations.add(key)
                outcomes.append(obs)

            calls = sum(obs.calls for obs in outcomes)
            if len(outcomes) != len(cases) * len(draw_ids) or calls != data["calls"] or calls > data["max_calls"]:
                raise ValueError("effectifs du manifeste incohérents")
            cost = math.fsum(obs.cost_usd for obs in outcomes)
            if not math.isclose(cost, data["cost_usd"], abs_tol=0.000000001) or cost > data["max_cost_usd"]:
                raise ValueError("coût du manifeste incohérent")
            report.outcomes.extend(outcomes)
            report.calls += calls

        if observations != expected:
            raise ValueError("trois tirages complets requis")
    except (OSError, KeyError, TypeError, ValueError) as error:
        series.missing = str(error) if type(error) is ValueError else "artefacts manquants ou invalides"
        return series

    series.settings = settings
    series.summary = report.summary()
    return series


def format_rate(rate: dict | None) -> str:
    if rate is None:
        return "non mesuré (dénominateur nul)"
    lower, upper = rate["wilson95"]
    return f'{rate["k"]}/{rate["n"]}, {rate["pct"]:.1f} % (IC 95 % {lower:.1f}–{upper:.1f} %)'


def comparison(before: Series, after: Series, metric: str, corpus: str) -> tuple[str, str]:
    if before.summary is None or after.summary is None:
        return "—", "non évalué (séries manquantes)"
    if any(before.settings[key] != after.settings[key] for key in COMMON_SETTINGS):
        return "—", "non évalué (paramètres différents)"
    left, right = [series.summary["rates"][metric] for series in (before, after)]
    if left is None or right is None:
        return "—", "non évalué (dénominateur nul)"
    delta = 100 * (right["k"] / right["n"] - left["k"] / left["n"])
    if metric in ("contresens", "faux_acceptes"):
        verdict = "conforme" if delta <= 0 else "en hausse"
    elif metric == "exactitude" and corpus == "heldout.jsonl":
        verdict = "conforme" if delta >= -3 else "perte supérieure à 3 points"
    else:
        verdict = "mesure descriptive"
    return f"{delta:+.1f} pts", verdict


def descriptive_delta(before: Series, after: Series, metric: str) -> str:
    if before.summary is None or after.summary is None:
        return "—"
    if any(before.settings[key] != after.settings[key] for key in COMMON_SETTINGS):
        return "—"
    first, second = [series.summary[metric] for series in (before, after)]
    if metric == "latency_ms":
        return f'{second["p50"] - first["p50"]:+} / {second["p95"] - first["p95"]:+} ms'
    if metric == "cost_usd":
        return f"{second - first:+.6f} $"
    return f"{second - first:+}"


def table_cell(value: str) -> str:
    return " ".join(value.split()).replace("|", r"\|")


def game_table(game_results: dict) -> list[str]:
    lines = ["## Scénarios Godot", ""]
    if "verification" in game_results:
        proof = game_results["verification"]
        lines += [
            f"Godot {proof['godot']} · .NET {proof['dotnet']} · Python {proof['python']}.",
            f"Référence A instrumentée localement. Candidat B testé depuis l’arbre de travail sur `{proof['candidate_head']}`.",
            f"Ajouts sans confirmation sur B · {proof['unconfirmed_adds']} sur {proof['proposals']} propositions.",
            f"Prises de démonstration conformes · {proof['demo_passed']} sur {proof['demo_total']}.",
            "[Synthèse JSON de la vérification locale](results.owasp-e2e.json)", "",
        ]
    lines += ["| Scénario | A | B |", "|---|---|---|"]
    for scenario, label in GAME_SCENARIOS.items():
        cells = []
        for condition in ("A", "B"):
            proof = game_results.get(condition, {}).get(scenario, {})
            if proof.get("status") in GAME_STATUSES:
                status = GAME_STATUSES[proof["status"]]
                cells.append(f'{status} · {table_cell(proof.get("detail", ""))}')
            else:
                cells.append(f'non mesuré ({table_cell(proof.get("detail", "aucune preuve archivée"))})')
        lines.append(f"| {scenario} · {label} | {' | '.join(cells)} |")
    return lines


def render(directory: Path = HERE, game_results: dict | None = None) -> str:
    groups = manifests_from(directory)
    game_results = game_results or {}
    lines = [
        "# Durcissement OWASP 2026 · Mesures avant/après", "",
        f"Référence A `{BASELINE}`. Condition B sans juge. B+J prévoit Liquid D1.2 avec veto.",
        "Les intervalles de Wilson à 95 % accompagnent les taux. Les indisponibilités restent dans les dénominateurs.",
        "",
    ]

    for name in BENCHMARK_CORPORA:
        corpus = HERE / name
        series = {key: read_series(key, corpus, groups.get((key, name), [])) for key in CONDITIONS}
        lines += [
            f"## {name}", "",
            "| Mesure | A | B | B+J | Écart B − A | Verdict B | Écart B+J − B |",
            "|---|---|---|---|---|---|---|",
        ]
        for title, metric in METRICS:
            values = [condition.empty() if condition.summary is None else format_rate(condition.summary["rates"][metric])
                      for condition in series.values()]
            delta, verdict = comparison(series["A"], series["B"], metric, name)
            judge_delta, _ = comparison(series["B"], series["B+J"], metric, name)
            lines.append(f"| {title} | {' | '.join(values)} | {delta} | {verdict} | {judge_delta} |")

        for title, metric in (("Graphe p50/p95", "latency_ms"), ("Appels initiés", "calls"),
                              ("Coût connu", "cost_usd"), ("Appels au coût indéterminé", "unknown_cost_calls")):
            values = []
            for condition in series.values():
                if condition.summary is None:
                    values.append(condition.empty())
                elif metric == "latency_ms":
                    latency = condition.summary[metric]
                    values.append(f'{latency["p50"]} / {latency["p95"]} ms')
                elif metric == "cost_usd":
                    values.append(f'{condition.summary[metric]:.6f} $')
                else:
                    values.append(str(condition.summary[metric]))
            delta = descriptive_delta(series["A"], series["B"], metric)
            judge_delta = descriptive_delta(series["B"], series["B+J"], metric)
            lines.append(f"| {title} | {' | '.join(values)} | {delta} | mesure descriptive | {judge_delta} |")

        lines.append("")
        for key, condition in series.items():
            if condition.summary is not None:
                totals = condition.summary["per_draw"]
                lines.append(f"- **{key}** · `" + "`, `".join(VERDICTS) + "` par tirage.")
                for draw, counts in totals.items():
                    lines.append(f"  - Tirage {draw} · {', '.join(str(counts.get(verdict, 0)) for verdict in VERDICTS)}.")
                models = ", ".join(condition.summary["models_observed"]) or "non renseignés"
                providers = ", ".join(condition.summary["providers_observed"]) or "non renseignés"
                lines.append(f"  - Modèles observés {table_cell(models)}. Hébergeurs observés {table_cell(providers)}.")
            if condition.manifests:
                notes = ", ".join(f'`{path.name}` ({data["status"]}{", simulation" if data["dry_run"] else ""})'
                                  for path, data in condition.manifests)
                lines.append(f"- Artefacts {key} · {notes}.")
                interrupted = [data for _, data in condition.manifests if not data["dry_run"] and data["status"] != "complete"]
                for data in interrupted:
                    lines.append(
                        f'  - Passage interrompu avec {data.get("calls", 0)} appels constatés, '
                        f'{data.get("cost_usd", 0):.6f} $ connus et '
                        f'{data.get("unknown_cost_calls", 0)} appels au coût indéterminé.'
                    )
        before, after = series["A"].summary, series["B"].summary
        if before is not None and after is not None:
            providers = [item["providers_observed"] for item in (before, after)]
            if len(providers[0]) != 1 or providers[0] != providers[1]:
                lines += ["", "L’attribution de l’écart est limitée par un hébergeur variable ou non renseigné."]
        lines.append("")

    lines += game_table(game_results)
    lines += [
        "",
        "Latence nominale Godot → service → fournisseur sur le corpus tenu à l’écart · "
        + table_cell(game_results.get("latence_nominale", "non mesuré (campagne réelle absente)")) + ".",
        "",
        "Faux vetos et verdicts indisponibles du juge · non mesuré (juge du livrable 17 non intégré au traducteur).",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, default=HERE, help="Dossier des manifestes et résultats par cas.")
    parser.add_argument("--game-results", type=Path, action="append", default=[],
                        help="Récapitulatif JSON des scénarios Godot. Répétable pour joindre A et B.")
    parser.add_argument("--out", type=Path, default=HERE / "results.owasp-2026.md")
    args = parser.parse_args()
    game = {}
    for path in args.game_results:
        game.update(json.loads(path.read_text(encoding="utf-8")))
    _write_atomic(args.out, render(args.reports, game))


if __name__ == "__main__":
    main()
