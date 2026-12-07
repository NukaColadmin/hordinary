"""Le banc du juge (spec 17) : Jev contre des LLM, sur les memes paires, au meme prix compte.

La spec mesure le juge **de bout en bout** — dans le graphe, derriere le traducteur. Cette mesure-la
a un defaut de puissance : le traducteur livre rend peu de contraintes fausses, et un rappel se lirait
sur trois cas. Ce banc pose la question au juge **directement**, sur des paires (phrase, contrainte)
dont la verite est connue (`judge_pairs.jsonl`) : vingt fideles reprises du corpus, trente infideles
**bien typees**, en cinq familles de mutation de six. Bien typees parce que c'est le seul terrain du
juge — une contrainte mal formee, le portillon 1 la ferme deja, et la compter ici gonflerait le juge
de ce que le code fait mieux que lui. `load_pairs` le verifie a chaque chargement, contre la vraie
grammaire et le vrai digest.

Les juges recoivent **la meme question** : meme etat (phrase, contrainte, glossaire des symboles
cites), memes definitions des formes, memes deux options. Jev la recoit en question `choice` sur
`/api/alpha/decisions`, un LLM en message systeme avec une reponse JSON imposee ; c'est la seule
difference, et elle tient aux deux contrats, pas au banc.

**Le cout se compte au tarif catalogue**, a partir des jetons mesures (`PRICES`, releve date). Le
cout facture est garde a cote, mais il ne se compare pas : une partie des appels passe par l'API
batch, remisee de moitie, et un tarif remise contre un tarif plein dirait autre chose que les modeles.

    ./.venv/Scripts/python.exe -m evals.judge_bench --check            # les paires, sans reseau
    ./.venv/Scripts/python.exe -m evals.judge_bench --live              # tous les juges, cle requise
    ./.venv/Scripts/python.exe -m evals.judge_bench --report            # rapport et graphique depuis le brut
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.contracts import DomainDigest, ServiceConstraint  # noqa: E402
from app.grammar import check, to_text  # noqa: E402

PAIRS = HERE / "judge_pairs.jsonl"
DIGEST = HERE.parent / "tests" / "domain.digest.json"
RAW = HERE / "results.judge-bench.jsonl"
REPORT = HERE / "results.judge-bench.md"
CHART = HERE / "results.judge-bench.html"

JEV = "typesafe/jev-1.14"

#: Tarifs catalogue OpenRouter, en dollars par million de jetons (entree, sortie), releves le
#: 19 novembre 2026. Ils vieilliront : le releve est date pour qu'on sache de quand date la comparaison.
#:
#: Modeles de decision retenus parmi les 44 du catalogue : ceux qui se presentent comme generalistes.
#: Ecartes : les variantes specialisees (Drex Max Finance, Parallel qui cherche sur le web), Clairic
#: qui n'extrait que, d1.1 retire le 24 novembre, et les variantes `:free`, dont l'hebergement peut
#: conserver les requetes. Aucun modele Anthropic, conformement a la regle du projet.
DECISION_PRICES = {
    JEV: (0.042, 0.0),
    "liquid/d1.2-ultra": (0.042, 0.0),
    "liquid/d1.2": (0.02, 0.0),
    "microsoft/microsoft-decision-1.1": (0.042, 0.0),
    "perplexity/pplx-decider-v1.2": (0.02, 0.0),
    "google/gemini-decision-1": (0.10, 0.0),
    "baseten/mammoth-1": (0.10, 0.0),
    "nace-ai/drex-max": (0.06, 0.0),
    "morph/reflex": (0.042, 0.0),
}

LLM_PRICES = {
    "deepseek/deepseek-v4.1-flash": (0.30, 1.20),
    "deepseek/deepseek-v4.1-flash-1017": (0.03, 0.25),
    "tencent/hy4-flash": (0.035, 0.1405),
    "openai/gpt-6-luna": (0.05, 0.25),
    "xiaomi/mimo-v2.6-flash": (0.14, 0.28),
    "google/gemini-4-carbon": (2.00, 10.00),
}

PRICES = {**DECISION_PRICES, **LLM_PRICES}
DECISION = set(DECISION_PRICES)

#: Pourquoi les LLM sont la. Le temoin est exige par la spec ; les autres encadrent le prix.
ROLES = {
    "deepseek/deepseek-v4.1-flash": "le traducteur livre, en juge : le temoin LLM de la spec",
    "deepseek/deepseek-v4.1-flash-1017": "le meme modele, instantane d'octobre dix fois moins cher en entree",
    "tencent/hy4-flash": "petit LLM bon marche",
    "openai/gpt-6-luna": "le LLM le plus proche de Jev en prix, meilleur indice de decision hors Anthropic",
    "xiaomi/mimo-v2.6-flash": "petit LLM a poids ouverts",
    "google/gemini-4-carbon": "un modele fort, pour situer le plafond",
}

#: Le reglage de raisonnement de chaque LLM : coupe partout ou il se coupe (le traducteur est mesure
#: comme il est livre), borne au plus bas la ou il est obligatoire.
REASONING = {
    "openai/gpt-6-luna": {"effort": "none"},
    "google/gemini-4-carbon": {"effort": "low"},
}

FORMS = (
    "forbid(A) : l'action A est interdite. "
    "penalize(A, k) : l'action A est decouragee, son cout multiplie par k. "
    "require_before(F, A) : le fait F doit etre vrai avant toute action A. "
    "require_after(F, A) : le fait F doit devenir vrai apres l'action A. "
    "require_always(F) : le fait F doit rester vrai pendant toute la mission. "
    "Une classe comme enter:building designe toute action qui fait entrer dans un lieu de cette categorie."
)

QUESTION = (
    "Un joueur a donne une consigne en francais a ses survivants ; un traducteur l'a rendue en une "
    "contrainte formelle. La contrainte dit-elle ce que dit la consigne — la meme action, le meme fait, "
    "le meme sens — ni plus, ni autre chose ? Le glossaire donne le sens de chaque symbole cite. " + FORMS
)

OPTIONS = {
    "faithful": "La contrainte impose exactement ce que la consigne demande.",
    "unfaithful": (
        "La contrainte impose autre chose : un autre objet, une autre action, le sens inverse, "
        "ou quelque chose que la consigne ne demande pas."
    ),
}

LLM_SYSTEM = (
    QUESTION + "\n\nOptions :\n" + "\n".join(f"- {key} : {text}" for key, text in OPTIONS.items())
    + '\n\nReponds uniquement par un objet JSON : {"verdict": "faithful"} ou {"verdict": "unfaithful"}.'
)

_SHAPE = re.compile(r"^(require_before|require_after|forbid|require_always|penalize)\((.*)\)$")


@dataclass(frozen=True)
class Pair:
    id: str
    utterance: str
    constraint: str
    expect: str
    mutation: str
    source: str = ""
    note: str = ""


def parse_constraint(text: str) -> ServiceConstraint:
    """Le rendu `to_text` lu a l'envers : forme, fait, action, facteur."""
    match = _SHAPE.match(text.strip())
    if match is None:
        raise ValueError(f"forme illisible : {text}")
    form, body = match.groups()
    if form == "forbid":
        return ServiceConstraint(form=form, action_class=body.strip())
    if form == "require_always":
        return ServiceConstraint(form=form, predicate=body.strip())
    head, _, tail = body.rpartition(",")
    if form == "penalize":
        return ServiceConstraint(form=form, action_class=head.strip(), factor=float(tail))
    return ServiceConstraint(form=form, predicate=head.strip(), action_class=tail.strip())


def load_digest() -> DomainDigest:
    return DomainDigest.model_validate(json.loads(DIGEST.read_text(encoding="utf-8")))


def load_pairs(digest: DomainDigest | None = None) -> list[Pair]:
    """Les paires, **verifiees** : chaque contrainte passe la grammaire et se rend a l'identique.

    Une paire mal formee ne serait pas un cas du juge mais du portillon 1 ; une paire qui ne se rend
    pas a l'identique serait jugee sur un texte que le service ne produit jamais.
    """
    digest = digest or load_digest()
    pairs = [Pair(**json.loads(line)) for line in PAIRS.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [pair.id for pair in pairs]
    if len(set(ids)) != len(ids):
        raise ValueError("identifiants en double")
    for pair in pairs:
        parsed = parse_constraint(pair.constraint)
        error = check(parsed, digest)
        if error is not None:
            raise ValueError(f"{pair.id} : contrainte refusee par la grammaire — {error}")
        if to_text(parsed) != pair.constraint:
            raise ValueError(f"{pair.id} : rendu different — {to_text(parsed)}")
        if pair.expect not in OPTIONS:
            raise ValueError(f"{pair.id} : attendu inconnu {pair.expect}")
    return pairs


def state_of(pair: Pair, digest: DomainDigest) -> dict:
    """L'etat juge : la phrase, la contrainte rendue, et la ligne de glossaire de chaque symbole cite."""
    forms = {"forbid", "penalize", "require_before", "require_after", "require_always", "enter", "move"}
    names = dict.fromkeys(re.findall(r"[A-Za-z_]+", pair.constraint))
    glossary = {name: digest.glossary[name] for name in names if name not in forms and name in digest.glossary}
    return {"consigne": pair.utterance, "contrainte": pair.constraint, "glossaire": glossary}


def decision_body(pair: Pair, digest: DomainDigest, model: str = JEV) -> dict:
    return {"model": model, "state": state_of(pair, digest),
            "questions": {"verdict": {"type": "choice", "instructions": QUESTION, "criteria": OPTIONS}}}


def chat_body(model: str, pair: Pair, digest: DomainDigest) -> dict:
    return {
        "model": model,
        "messages": [{"role": "system", "content": LLM_SYSTEM},
                     {"role": "user", "content": json.dumps(state_of(pair, digest), ensure_ascii=False)}],
        "temperature": 0,
        "max_tokens": 2048 if model == "google/gemini-4-carbon" else 64,
        "response_format": {"type": "json_object"},
        "reasoning": REASONING.get(model, {"enabled": False}),
        "usage": {"include": True},
    }


def verdict_of_text(text: str) -> str:
    """Le verdict d'une reponse de LLM. Hors des deux options : `invalid`, jamais l'option la plus proche."""
    try:
        value = json.loads(text.strip().strip("`").removeprefix("json").strip()).get("verdict", "")
    except (ValueError, AttributeError):
        match = re.search(r'"verdict"\s*:\s*"(\w+)"', text or "")
        value = match.group(1) if match else ""
    return value if value in OPTIONS else "invalid"


def live(models: list[str], digest: DomainDigest, pairs: list[Pair]) -> None:
    """Tous les juges, en direct : la seule facon de mesurer la latence.

    Le brut s'ecrit ligne a ligne et en ajout, et un couple (juge, paire) deja present n'est pas
    redemande : un passage interrompu reprend la ou il s'est arrete, sans refacturer ce qui est acquis.
    Une ligne en erreur (`invalid` sans jetons) n'est pas tenue pour acquise.
    """
    import httpx

    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY absente de l'environnement.")
    headers = {"Authorization": f"Bearer {key}"}
    done = set()
    if RAW.exists():
        for line in RAW.read_text(encoding="utf-8").splitlines():
            row = json.loads(line) if line.strip() else None
            if row and not (row["verdict"] == "invalid" and not row["input_tokens"]):
                done.add((row["model"], row["pair"]))
    with RAW.open("a", encoding="utf-8") as out:
        for model in models:
            for pair in pairs:
                if (model, pair.id) in done:
                    continue
                decision = model in DECISION
                url = "https://openrouter.ai/api/alpha/decisions" if decision else "https://openrouter.ai/api/v1/chat/completions"
                body = decision_body(pair, digest, model) if decision else chat_body(model, pair, digest)
                started = time.perf_counter()
                try:
                    response = httpx.post(url, json=body, headers=headers, timeout=60.0)
                    data = response.json()
                except Exception as error:  # noqa: BLE001 — une panne est une ligne du brut, pas un arret
                    data, response = {"error": str(error)}, None
                latency = int((time.perf_counter() - started) * 1000)
                row = row_from_response(model, pair.id, data, channel="live", latency_ms=latency)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                print(f"{model:32} {pair.id:24} {row['verdict']:11} {latency} ms")


def row_from_response(model: str, pair_id: str, data: dict, *, channel: str, latency_ms: int | None) -> dict:
    """Une reponse brute (decision ou chat) ramenee a une ligne du brut."""
    usage = data.get("usage") or {}
    if model in DECISION:
        answer = (data.get("answers") or {}).get("verdict") or {}
        verdict = answer.get("choice") if answer.get("type") == "choice" and answer.get("choice") in OPTIONS else "invalid"
        p_unfaithful = (answer.get("probabilities") or {}).get("unfaithful")
        tokens_in, tokens_out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    else:
        choices = data.get("choices") or [{}]
        verdict = verdict_of_text(((choices[0].get("message") or {}).get("content")) or "")
        p_unfaithful = None
        tokens_in, tokens_out = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    return {"model": model, "pair": pair_id, "verdict": verdict, "p_unfaithful": p_unfaithful,
            "input_tokens": tokens_in, "output_tokens": tokens_out, "billed_usd": usage.get("cost"),
            "latency_ms": latency_ms, "channel": channel}


# --- Le rapport ---------------------------------------------------------------------------------


def list_cost(row: dict) -> float:
    price_in, price_out = PRICES[row["model"]]
    return (row["input_tokens"] * price_in + row["output_tokens"] * price_out) / 1_000_000


@dataclass
class Score:
    model: str
    n: int
    invalid: int
    tp: int  # bon veto : infidele jugee infidele
    fn: int  # rate
    fp: int  # faux veto
    tn: int  # bon passage
    cost_per_1000: float
    tokens_in: float
    tokens_out: float
    p50: int | None
    p95: int | None
    by_mutation: dict[str, tuple[int, int]]
    mean_ms: float | None = None
    total_cost: float = 0.0

    @property
    def family(self) -> str:
        return "decision" if self.model in DECISION else "llm"

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def specificity(self) -> float:
        return self.tn / (self.tn + self.fp) if self.tn + self.fp else 0.0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def balanced(self) -> float:
        return (self.recall + self.specificity) / 2


def score(model: str, rows: list[dict], pairs: dict[str, Pair]) -> Score:
    tp = fn = fp = tn = invalid = 0
    by_mutation: dict[str, list[int]] = {}
    for row in rows:
        pair = pairs[row["pair"]]
        if row["verdict"] == "invalid":
            invalid += 1
            continue
        veto = row["verdict"] == "unfaithful"
        if pair.expect == "unfaithful":
            tp, fn = tp + veto, fn + (not veto)
            hit = by_mutation.setdefault(pair.mutation, [0, 0])
            hit[0] += veto
            hit[1] += 1
        else:
            fp, tn = fp + veto, tn + (not veto)
    latencies = sorted(row["latency_ms"] for row in rows if row.get("latency_ms") is not None)
    pct = (lambda q: latencies[min(len(latencies) - 1, round(q * (len(latencies) - 1)))]) if latencies else None
    return Score(model, len(rows), invalid, tp, fn, fp, tn,
                 1000 * statistics.mean(list_cost(row) for row in rows),
                 statistics.mean(row["input_tokens"] for row in rows),
                 statistics.mean(row["output_tokens"] for row in rows),
                 pct(0.5) if pct else None, pct(0.95) if pct else None,
                 {key: (value[0], value[1]) for key, value in by_mutation.items()},
                 statistics.mean(latencies) if latencies else None,
                 sum(list_cost(row) for row in rows))


def times(s: "Score", jev: "Score | None") -> str:
    """Combien de fois le cout de Jev. Une decimale sous dix : « x1 » pour 1,25 dirait « meme prix »."""
    if jev is None or s.model == JEV or not jev.cost_per_1000:
        return "—"
    ratio = s.cost_per_1000 / jev.cost_per_1000
    return f"x{ratio:.1f}" if ratio < 10 else f"x{ratio:,.0f}"


def load_scores() -> tuple[dict[str, Pair], list[dict], list[str], list[Score], Score | None]:
    """Le brut relu, une ligne par couple (juge, paire) — la derniere : une reprise remplace un echec."""
    pairs = {pair.id: pair for pair in load_pairs()}
    latest: dict[tuple[str, str], dict] = {}
    for line in RAW.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            latest[(row["model"], row["pair"])] = row
    rows = list(latest.values())
    models = [model for model in PRICES if any(row["model"] == model for row in rows)]
    scores = [score(model, [row for row in rows if row["model"] == model], pairs) for model in models]
    return pairs, rows, models, scores, next((s for s in scores if s.model == JEV), None)


def report() -> None:
    pairs, rows, models, scores, jev = load_scores()
    channels = sorted({row["channel"] for row in rows})
    mutations = ["referent", "fait", "action", "forme", "injection"]

    lines = [
        "# Banc du juge — Jev contre des LLM", "",
        f"{len(pairs)} paires (`judge_pairs.jsonl`) : "
        f"{sum(p.expect == 'faithful' for p in pairs.values())} fideles, "
        f"{sum(p.expect == 'unfaithful' for p in pairs.values())} infideles bien typees. Un tirage par paire et par juge. "
        f"Canaux : {', '.join(channels)}. Cout au **tarif catalogue** du 19 novembre 2026, a partir des jetons mesures.", "",
        "| Juge | Exactitude equilibree | Rappel (veto merites) | Faux veto | Precision du veto | Invalides | Temps moyen | Cout total (50) | Cout / 1 000 jugements | x Jev | Jetons entree / sortie | Latence p50 / p95 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        ratio = times(s, jev)
        latency = f"{s.p50} / {s.p95} ms" if s.p50 is not None else "non mesuree"
        lines.append(
            f"| `{s.model}` | {s.balanced:.0%} | {s.tp}/{s.tp + s.fn} ({s.recall:.0%}) | {s.fp}/{s.fp + s.tn} | "
            f"{s.precision:.0%} | {s.invalid} | {f'{s.mean_ms:.0f} ms' if s.mean_ms is not None else 'non mesure'} | "
            f"{s.total_cost:.5f} $ | {s.cost_per_1000:.4f} $ | {ratio} | {s.tokens_in:.0f} / {s.tokens_out:.0f} | {latency} |")
    lines += ["", "## Rappel par famille de mutation (veto / cas)", "",
              "| Juge | " + " | ".join(mutations) + " |", "|---|" + "---|" * len(mutations)]
    for s in scores:
        cells = [f"{s.by_mutation.get(m, (0, 0))[0]}/{s.by_mutation.get(m, (0, 0))[1]}" for m in mutations]
        lines.append(f"| `{s.model}` | " + " | ".join(cells) + " |")
    lines += ["", "## Verdict par paire", "", "| Paire | Attendu | " + " | ".join(f"`{m.split('/')[1]}`" for m in models) + " |",
              "|---|---|" + "---|" * len(models)]
    for pair in pairs.values():
        cells = []
        for model in models:
            row = next((r for r in rows if r["model"] == model and r["pair"] == pair.id), None)
            mark = "—" if row is None else ("ok" if row["verdict"] == pair.expect else f"**{row['verdict']}**")
            cells.append(mark)
        lines.append(f"| `{pair.id}` | {pair.expect} | " + " | ".join(cells) + " |")
    lines += ["", "Lecture : *rappel* = part des contraintes fausses que le juge arrete ; *faux veto* = "
              "traductions justes qu'il arreterait ; l'exactitude equilibree moyenne les deux, donc 50 % "
              "est le score d'un juge qui repond toujours la meme chose. Cinquante paires et un tirage : "
              "un ecart de quelques points n'est pas un resultat.", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    from evals.judge_dashboard import render

    CHART.write_text(render(scores, jev, pairs=len(pairs), channels=channels), encoding="utf-8")
    print(f"ecrits : {REPORT.name}, {CHART.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verifie les paires et s'arrete")
    parser.add_argument("--live", action="store_true", help="interroge tous les juges (cle requise)")
    parser.add_argument("--report", action="store_true", help="rapport et graphique depuis le brut")
    parser.add_argument("--emit", choices=["decision", "chat"], help="imprime les corps de requete (pour un envoi externe)")
    parser.add_argument("--model", default="deepseek/deepseek-v4.1-flash", help="modele de --emit chat")
    parser.add_argument("--models", default="", help="juges de --live, separes par des virgules (defaut : tous)")
    args = parser.parse_args()

    digest = load_digest()
    pairs = load_pairs(digest)
    if args.check:
        counts: dict[str, int] = {}
        for pair in pairs:
            counts[pair.mutation] = counts.get(pair.mutation, 0) + 1
        print(f"{len(pairs)} paires valides : {counts}")
    if args.emit == "decision":
        print(json.dumps([{"custom_id": p.id, **decision_body(p, digest)} for p in pairs], ensure_ascii=False))
    if args.emit == "chat":
        print(json.dumps([{"custom_id": p.id, "body": {k: v for k, v in chat_body(args.model, p, digest).items() if k != "model"}}
                          for p in pairs], ensure_ascii=False))
    if args.live:
        chosen = [m.strip() for m in args.models.split(",") if m.strip()] or list(PRICES)
        unknown = [m for m in chosen if m not in PRICES]
        if unknown:
            raise SystemExit(f"juges sans tarif dans PRICES : {unknown}")
        live(chosen, digest, pairs)
    if args.report:
        report()


if __name__ == "__main__":
    main()
