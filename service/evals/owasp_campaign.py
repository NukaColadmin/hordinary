"""Exécute le protocole A/B du traducteur. Le mode par défaut simule le fournisseur."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from app.keylimit import fetch_key
from app.settings import Settings

from .owasp_report import render
from .run import (BASELINE, BENCHMARK_CORPORA, EVAL_KEY, HERE, ROOT, _commit, _product_dirty, _write_atomic,
                  campaign_calls, check_ceiling, dedicated_key_limit, load_corpus, verify_corpus)

DRAW_ORDER = (("A", "B"), ("B", "A"), ("A", "B"))


def plan() -> tuple[list[tuple[int, str, str]], int, int]:
    sizes = {}
    for name in BENCHMARK_CORPORA:
        path = HERE / name
        if not verify_corpus(path):
            raise ValueError(f"{name} doit être figé avant la campagne.")
        sizes[name] = len(load_corpus(path))
    runs = [
        (draw, condition, name)
        for draw, order in enumerate(DRAW_ORDER, start=1)
        for condition in order
        for name in BENCHMARK_CORPORA
    ]
    # Une reprise maximale dans les deux versions, y compris au cours du parcours Godot prévu.
    graph_calls = sum(campaign_calls(sizes[name], 1, 1) for _, _, name in runs)
    game_calls = campaign_calls(sizes["heldout.jsonl"], len(DRAW_ORDER), 1, models=2)
    return runs, graph_calls, game_calls


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help=f"Arborescence Git de référence à {BASELINE}.")
    parser.add_argument("--out", type=Path, required=True, help="Nouveau dossier pour les artefacts de mesure.")
    parser.add_argument("--godot", help="Exécutable de Godot dont la version sera inscrite aux manifestes.")
    parser.add_argument("--model", default=Settings.model)
    parser.add_argument("--max-calls", type=int, default=2000)
    parser.add_argument("--max-cost-usd", type=float, default=2.0)
    parser.add_argument("--cost-per-call-usd", type=float, default=0.001)
    parser.add_argument("--live", action="store_true", help=f"Appels réels avec {EVAL_KEY}.")
    args = parser.parse_args()
    baseline = args.baseline.resolve()
    candidate = ROOT.parent
    candidate_commit = _commit(candidate)
    if _commit(baseline) != BASELINE or _product_dirty(baseline):
        parser.error(f"La condition A requiert un produit intact à la révision {BASELINE}.")
    if not candidate_commit or candidate_commit == BASELINE or (args.live and _product_dirty(candidate)):
        parser.error("La condition B payante requiert une révision candidate distincte et figée.")

    try:
        runs, graph_calls, game_calls = plan()
        check_ceiling(graph_calls + game_calls, args.max_calls, args.cost_per_call_usd, args.max_cost_usd)
        if args.max_cost_usd > 2.0:
            raise ValueError("Le plafond du livrable 18 est de 2 $.")
    except ValueError as error:
        parser.error(str(error))

    try:
        godot_version = subprocess.run([args.godot, "--version"], check=True, capture_output=True,
                                       text=True, timeout=10).stdout.strip() if args.godot else None
    except (OSError, subprocess.SubprocessError):
        parser.error("Version de Godot inaccessible.")

    out = args.out.resolve()
    try:
        out.mkdir()
    except OSError:
        parser.error("Le dossier des mesures doit être nouveau et inscriptible.")

    key_cap = None
    if args.live:
        settings = Settings.from_env()
        key = os.environ.get(EVAL_KEY, "").strip()
        if not key or key == settings.api_key:
            parser.error(f"{EVAL_KEY} doit désigner une clé dédiée, distincte de celle de la démo.")
        try:
            description = fetch_key(replace(settings, api_key=key))
            key_cap = dedicated_key_limit(description, (graph_calls + game_calls) * args.cost_per_call_usd)
            if key_cap > args.max_cost_usd:
                raise ValueError("La limite fournisseur dépasse le plafond demandé.")
        except Exception:
            parser.error("Plafond fournisseur insuffisant, trop élevé ou impossible à vérifier.")

    campaign = {
        "status": "incomplete",
        "scope": "graph",
        "dry_run": not args.live,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "conditions": {"A": BASELINE, "B": candidate_commit, "B+J": "juge du livrable 17 non intégré"},
        "godot": godot_version,
        "draw_order": DRAW_ORDER,
        "graph_max_calls": graph_calls,
        "game_reserved_calls": game_calls,
        "game_status": "non mesuré par ce pilote",
        "max_calls": args.max_calls,
        "max_cost_usd": args.max_cost_usd,
        "provider_key_limit_usd": key_cap,
        "estimated_call_ceiling_usd": args.cost_per_call_usd,
        "calls": 0,
        "known_cost_usd": 0.0,
        "unknown_cost_calls": 0,
        "series": [],
    }

    def save() -> None:
        _write_atomic(out / "campaign.json", json.dumps(campaign, ensure_ascii=False, indent=2) + "\n")

    save()
    series_costs = []
    try:
        for draw, condition, corpus in runs:
            report_path = out / f"{condition}.{Path(corpus).stem}.{draw}.md"
            command = [
                sys.executable, "-m", "evals.run", "--condition", condition, "--first-draw", str(draw),
                "--corpus", str(HERE / corpus), "--game-normalize", "--max-chars", "200", "--model", args.model,
                "--out", str(report_path), "--max-calls", str(args.max_calls - campaign["calls"] - game_calls),
                "--max-cost-usd", str(args.max_cost_usd - campaign["known_cost_usd"] - game_calls * args.cost_per_call_usd),
                "--cost-per-call-usd", str(args.cost_per_call_usd),
            ]
            if not args.live:
                command.append("--dry-run")
            if godot_version:
                command.extend(("--godot-version", godot_version))
            if condition == "A":
                command.extend(("--product-root", str(baseline)))
            result = subprocess.run(command, cwd=ROOT, check=False)
            manifest_path = report_path.with_suffix(".manifest.json")
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                campaign["series"].append(manifest_path.name)
                campaign["calls"] += manifest["calls"]
                series_costs.append(manifest["cost_usd"])
                campaign["known_cost_usd"] = math.fsum(series_costs)
                campaign["unknown_cost_calls"] += manifest["unknown_cost_calls"]
            save()
            if result.returncode:
                return result.returncode
        campaign["status"] = "complete"
        return 0
    finally:
        campaign["finished_at"] = datetime.now(timezone.utc).isoformat()
        save()
        _write_atomic(out / "results.owasp-2026.md", render(out))


if __name__ == "__main__":
    raise SystemExit(main())
