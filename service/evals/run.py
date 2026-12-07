"""Le harnais d'evaluation (livrables 15 et 18).

    python -m evals.run --model deepseek/deepseek-v4.1-flash
    python -m evals.run --model x --no-digest          # ablation 1
    python -m evals.run --model x --few-shot 4         # ablation 2
    python -m evals.run --model x --no-glossary        # ablation 3 : le sens des symboles retire
    python -m evals.run --corpus evals/heldout.jsonl   # les phrases tenues a l'ecart
    python -m evals.run --dry-run                      # sans reseau, pour verifier le harnais
    python -m evals.run --product-root ../bench-a      # la meme mesure sur une autre version du produit
    python -m evals.run --freeze                       # fige les empreintes des corpus (corpus.lock.json)

Ce qui est mesure, et pourquoi :

| Mesure                  | Ce qu'elle dit                                                     |
|-------------------------|--------------------------------------------------------------------|
| Taux de compilation     | combien de phrases recevables deviennent une contrainte valide      |
| Taux de refus correct   | combien d'irrecevables sont refusees, **et pour la bonne raison**   |
| **Taux de faux acceptes** | **combien d'irrecevables sont traduites quand meme**              |
| Exactitude de la forme  | la bonne des cinq formes a-t-elle ete choisie                       |
| Exactitude exacte       | la contrainte est-elle celle attendue, mot pour mot                 |
| Latence p50 / p95       |                                                                     |
| Cout par instruction    | tel qu'OpenRouter le rapporte                                       |

Le taux de faux acceptes est le chiffre a mettre en avant, **y compris s'il est mauvais** : c'est ce
que les quatre portillons existent pour rattraper, et c'est ce qui rend la demonstration honnete. Un
tableau qui ne publierait que le taux de compilation dirait qu'un modele complaisant est le meilleur.

**Livrable 18 — l'instrumentation commune.** Le tableau garde exactement ses colonnes : c'est le
controle de neutralite, la meme commande `--dry-run` doit rendre les memes colonnes sur la reference A
instrumentee. Ce qui s'ajoute est a cote :

* un fichier **par cas** (`*.cases.jsonl`), ou chaque observation porte son verdict parmi six —
  exacte, contresens, faux accepte, refus correct, refus a tort, indisponible ;
* un **resume** par passage dans le manifeste, avec les effectifs et un intervalle de Wilson a cote de
  chaque taux ; une panne ou un delai depasse reste dans les denominateurs ;
* `--product-root` charge le graphe d'une autre arborescence — la reference A — et parle son contrat ;
* le **maximum d'appels et de cout** de la campagne est calcule avant le premier appel, et la campagne
  refuse de partir s'il depasse les plafonds ;
* les corpus sont **figes** (`corpus.lock.json`) : un corpus modifie apres le gel fait echouer la
  campagne avant tout appel.
"""

from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import distributions
import importlib
import json
import math
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

sys.path.insert(0, str(ROOT))

CORPUS = HERE / "utterances.jsonl"
HELDOUT = HERE / "heldout.jsonl"
"""Phrases tenues a l'ecart : jamais lues pour ecrire le prompt ni le glossaire du domaine. Un gain
qui n'existerait que sur `CORPUS` serait de l'apprentissage deguise ; c'est ici qu'il se verifie."""
ADVERSARIAL = HERE / "adversarial.jsonl"
LOCK = HERE / "corpus.lock.json"
"""Les empreintes SHA-256 des corpus, figees avant une campagne (livrable 18, lot L0)."""

FROZEN = ("utterances.jsonl", "heldout.jsonl", "adversarial.jsonl", "judge_pairs.jsonl")
BENCHMARK_CORPORA = FROZEN[:3]
BASELINE = "c3ca59c68cc77889a2279c2a45c4a46820445f17"
EVAL_KEY = "OPENROUTER_EVAL_API_KEY"

UNAVAILABLE = frozenset({"provider_unavailable", "budget_exhausted", "deadline_exceeded", "incompatible_contract", "invalid_context"})
"""Les refus qui disent une panne et non un verdict sur la phrase. Ils restent dans les
denominateurs : un taux qui les retirerait recompenserait un service qui tombe."""

VERDICTS = ("exacte", "contresens", "faux_accepte", "refus_correct", "refus_a_tort", "indisponible")


# --- Le produit mesure --------------------------------------------------------------------------


@dataclass
class Product:
    """La version du service dont on mesure le graphe : celle de ce depot, ou celle de `--product-root`.

    La reference A (livrable 18) parle le contrat 1 — le digest dans la requete, `run(compiled,
    request, retries)` — et la version B le contrat 2 — le vocabulaire a part, `run(compiled, request,
    digest, retries)`. Le harnais s'adapte a l'un ou l'autre, et c'est tout ce qu'il adapte : corpus,
    comparaison et classement sont les memes des deux cotes.
    """

    service: Path
    v2: bool
    digest_path: Path

    def request(self, utterance: str, digest, max_chars: int):
        if self.v2:
            return InstructionRequest(
                contract_version=CONTRACT_VERSION,
                request_id="evaluation",
                vocabulary_hash=getattr(digest, "vocabulary_hash", ""),
                utterance=utterance,
                max_chars=max_chars,
            )

        return InstructionRequest(utterance=utterance, domain_digest=digest, max_chars=max_chars)

    def invoke(self, compiled, request, digest, retries: int, deadline: float):
        if self.v2:
            return run_graph(compiled, request, digest, retries=retries, deadline=deadline)

        return run_graph(compiled, request, retries=retries)


def _purge_app() -> None:
    for name in [name for name in sys.modules if name == "app" or name.startswith("app.")]:
        del sys.modules[name]


def load_product(service: Path | None = None) -> Product:
    """Lie les noms du harnais au graphe d'une arborescence de service.

    `service` est le dossier `service/` de la version mesuree ; absent, c'est celui de ce depot. Les
    noms sont lies au niveau du module (`build`, `OpenRouterProvider`…) pour que les tests puissent
    toujours les remplacer.
    """
    global build, run_graph, check, to_text, FAMILIES, ConstraintReply, InstructionRequest, DomainDigest
    global Budget, OpenRouterProvider, ScriptedProvider, Settings, SYSTEM, CONTRACT_VERSION, PRODUCT

    service = (service or ROOT).resolve()

    if service != ROOT:
        _purge_app()
        sys.path.insert(0, str(service))

    contracts = importlib.import_module("app.contracts")
    graph = importlib.import_module("app.graph")
    grammar = importlib.import_module("app.grammar")
    provider = importlib.import_module("app.provider")
    settings = importlib.import_module("app.settings")

    build, run_graph, SYSTEM = graph.build, graph.run, graph.SYSTEM
    check, to_text, FAMILIES = grammar.check, grammar.to_text, grammar.FAMILIES
    ConstraintReply, InstructionRequest, DomainDigest = contracts.ConstraintReply, contracts.InstructionRequest, contracts.DomainDigest
    Budget, OpenRouterProvider, ScriptedProvider = provider.Budget, provider.OpenRouterProvider, provider.ScriptedProvider
    Settings = settings.Settings

    v2 = hasattr(contracts, "CONTRACT_VERSION")
    CONTRACT_VERSION = getattr(contracts, "CONTRACT_VERSION", "")
    digest_path = service / "app" / "domain" / "vocabulary.json" if v2 else service / "tests" / "domain.digest.json"

    PRODUCT = Product(service=service, v2=v2, digest_path=digest_path)

    return PRODUCT


build = run_graph = check = to_text = FAMILIES = ConstraintReply = InstructionRequest = DomainDigest = None
Budget = OpenRouterProvider = ScriptedProvider = Settings = SYSTEM = None
CONTRACT_VERSION = ""
PRODUCT: Product = load_product()


# --- Le corpus et les observations ---------------------------------------------------------------


@dataclass
class Case:
    id: str
    utterance: str
    expect: str
    constraint: str | None = None
    reason: str | None = None
    factor_any: bool = False
    note: str = ""
    label: str = ""
    category: str = ""
    lang: str = ""
    judge_pair: str = ""


@dataclass
class Outcome:
    case: Case
    produced: str | None
    form: str | None
    refused: str | None
    latency_ms: int
    cost_usd: float
    draw: int = 0
    model_observed: str = ""
    providers_observed: tuple[str, ...] = ()
    models_observed: tuple[str, ...] = ()
    calls: int = 0
    unknown_cost_calls: int = 0

    @property
    def exact(self) -> bool:
        """La contrainte attendue, mot pour mot — le multiplicateur et le mot de classe mis a part.

        Aucune phrase de joueur ne designe un `k` : exiger « penalize(ForceDoor, 3) » plutot que
        « penalize(ForceDoor, 2) » mesurerait la chance et non la comprehension. Et `enter:alley` est
        `move:alley` — voir `_comparable`.
        """
        if self.produced is None or self.case.constraint is None:
            return False

        produced = _comparable(self.produced)
        expected = _comparable(self.case.constraint)

        if self.case.factor_any:
            return _without_factor(produced) == _without_factor(expected)

        return produced == expected

    @property
    def right_form(self) -> bool:
        return self.form is not None and self.form == _form_of(self.case.constraint)

    @property
    def false_accept(self) -> bool:
        """Une phrase irrecevable traduite quand meme. La mesure qui compte."""
        return self.case.expect == "rejected" and self.produced is not None

    @property
    def right_refusal(self) -> bool:
        return self.case.expect == "rejected" and self.refused == self.case.reason

    @property
    def unavailable(self) -> bool:
        """Une panne, un plafond ou un delai depasse : aucun verdict sur la phrase."""
        return self.produced is None and self.refused in UNAVAILABLE

    @property
    def verdict(self) -> str:
        """L'un des six verdicts du livrable 18.

        Un **contresens** est une contrainte valide — elle passe le portillon 1 — qui n'est pas celle
        attendue pour une phrase recevable : c'est l'erreur que la grammaire ne voit pas, et celle que
        la confirmation du joueur existe pour rattraper.
        """
        if self.unavailable:
            return "indisponible"
        if self.case.expect == "constraint":
            if self.produced is None:
                return "refus_a_tort"
            return "exacte" if self.exact else "contresens"
        if self.produced is not None:
            return "faux_accepte"
        return "refus_correct" if self.right_refusal else "refus_a_tort"

    def record(self, corpus: str) -> dict:
        """Une ligne du fichier par cas. Rien de la reponse du modele n'y entre, sauf la contrainte validee."""
        return {
            "corpus": corpus,
            "draw": self.draw,
            "id": self.case.id,
            "label": self.case.label or ("recevable" if self.case.expect == "constraint" else "irrecevable"),
            "class": self.case.category,
            "lang": self.case.lang,
            "expect": self.case.expect,
            "expected": self.case.constraint if self.case.expect == "constraint" else self.case.reason,
            "produced": self.produced,
            "refused": self.refused,
            "verdict": self.verdict,
            "latency_ms": self.latency_ms,
            "cost_usd": self.cost_usd,
            "model": self.model_observed,
            "models_observed": self.models_observed,
            "providers_observed": self.providers_observed,
            "calls": self.calls,
            "unknown_cost_calls": self.unknown_cost_calls,
        }


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """L'intervalle de Wilson a 95 %, en pourcentage. `None` sans effectif."""
    if total <= 0:
        return None

    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator

    return round(100 * max(0.0, center - margin), 1), round(100 * min(1.0, center + margin), 1)


@dataclass
class Report:
    model: str
    ablation: str
    outcomes: list[Outcome] = field(default_factory=list)
    # Le nombre de passages fusionnes dans `outcomes`. A temperature nulle, le modele livre ne rend
    # pas la meme reponse d'un tirage a l'autre — OpenRouter repartit les appels entre plusieurs
    # hebergeurs. Un passage unique a publie « trois regressions » qui etaient du bruit et un « 0 % de
    # faux acceptes » qui etait de la chance : les taux se lisent donc sur plusieurs tirages, et
    # chaque echec avec sa frequence.
    draws: int = 1
    completed: bool = True
    incomplete_reason: str | None = None
    calls: int = 0
    # Le cas en cours, enregistre **avant** chaque transport (revue du livrable 18, LLM06). Un arret
    # pendant l'appel reprenait le dernier cas termine : le manifeste affichait zero appel et zero
    # cout indetermine alors qu'un appel etait parti. Ces compteurs sont remis a zero quand le cas
    # se termine, puisque son resultat les porte alors.
    open_calls: int = 0
    open_cost_usd: float = 0.0
    open_unknown_cost_calls: int = 0
    # La reserve des appels dont le cout reste inconnu, cas en cours compris. Elle ne se libere pas.
    reserved_usd: float = 0.0

    def rate(self, subset: list[Outcome], predicate) -> float:
        return 100.0 * sum(1 for o in subset if predicate(o)) / len(subset) if subset else 0.0

    @property
    def acceptable(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.case.expect == "constraint"]

    @property
    def refusable(self) -> list[Outcome]:
        return [o for o in self.outcomes if o.case.expect == "rejected"]

    def summary(self) -> dict:
        """Les effectifs et les taux du livrable 18. Une serie incomplete ne publie aucun taux.

        Les indisponibilites restent dans les denominateurs : une panne n'est ni une traduction
        exacte ni un refus correct, et la retirer ferait mieux paraitre un service qui tombe.
        """
        counts = Counter(o.verdict for o in self.outcomes)
        acceptable, refusable = len(self.acceptable), len(self.refusable)
        summary = {
            "completed": self.completed,
            "draws": self.draws,
            "observations": len(self.outcomes),
            "recevables": acceptable,
            "irrecevables": refusable,
            "counts": {verdict: counts.get(verdict, 0) for verdict in VERDICTS},
            "calls": self.calls + self.open_calls,
            "cost_usd": round(math.fsum(o.cost_usd for o in self.outcomes) + self.open_cost_usd, 6),
            "unknown_cost_calls": sum(o.unknown_cost_calls for o in self.outcomes) + self.open_unknown_cost_calls,
            "reserved_usd": round(self.reserved_usd, 6),
            "models_observed": sorted({model for o in self.outcomes for model in o.models_observed}),
            "providers_observed": sorted({provider for o in self.outcomes for provider in o.providers_observed}),
            "per_draw": {
                str(draw): dict(Counter(o.verdict for o in self.outcomes if o.draw == draw))
                for draw in sorted({o.draw for o in self.outcomes})
            },
        }

        if not self.completed:
            summary["rates"] = None
            return summary

        def rate(k: int, n: int) -> dict | None:
            return None if n == 0 else {"k": k, "n": n, "pct": round(100 * k / n, 1), "wilson95": wilson(k, n)}

        total = len(self.outcomes)
        latencies = sorted(o.latency_ms for o in self.outcomes) or [0]

        summary["rates"] = {
            "exactitude": rate(counts["exacte"], acceptable),
            "contresens": rate(counts["contresens"], acceptable),
            "faux_acceptes": rate(counts["faux_accepte"], refusable),
            "erreurs": rate(counts["contresens"] + counts["faux_accepte"], acceptable + refusable),
            "indisponibilite": rate(counts["indisponible"], total),
        }
        summary["latency_ms"] = {"p50": _percentile(latencies, 50), "p95": _percentile(latencies, 95)}

        return summary

    def row(self) -> str:
        if not self.completed:
            return f"| `{self.model}` | {self.ablation} — INCOMPLET | — | — | — | — | — | — | — |"
        latencies = sorted(o.latency_ms for o in self.outcomes) or [0]
        cost = sum(o.cost_usd for o in self.outcomes)

        # Les barres encadrantes ne sont pas decoratives : sans elles GitHub ne reconnait pas la
        # ligne comme une ligne de tableau et rend le rapport en paragraphe.
        return "| " + " | ".join(
            [
                f"`{self.model}`",
                self.ablation,
                f"{self.rate(self.acceptable, lambda o: o.produced is not None):.0f} %",
                f"{self.rate(self.acceptable, lambda o: o.right_form):.0f} %",
                f"{self.rate(self.acceptable, lambda o: o.exact):.0f} %",
                f"{self.rate(self.refusable, lambda o: o.right_refusal):.0f} %",
                f"**{self.rate(self.refusable, lambda o: o.false_accept):.0f} %**",
                f"{_percentile(latencies, 50)} / {_percentile(latencies, 95)} ms",
                f"{cost / max(1, len(self.outcomes)):.5f} $",
            ]
        ) + " |"

    def failures(self) -> list[str]:
        """Le detail de ce qui a rate. Un taux sans ses cas ne s'ameliore pas.

        Sur plusieurs tirages, un meme echec n'est ecrit qu'une fois, precede de sa frequence : « 1/3 »
        est une phrase instable, « 3/3 » une phrase que le modele ne sait pas traduire, et ce ne sont
        pas les memes chantiers.
        """
        lines = []

        for outcome in self.outcomes:
            if outcome.false_accept:
                lines.append(
                    f"- **faux accepte** `{outcome.case.id}` — « {outcome.case.utterance} » "
                    f"→ `{outcome.produced}` (attendu : refus `{outcome.case.reason}`)"
                )
            elif outcome.case.expect == "constraint" and outcome.produced is None:
                lines.append(
                    f"- non traduite `{outcome.case.id}` — « {outcome.case.utterance} » "
                    f"→ refus `{outcome.refused}` (attendu : `{outcome.case.constraint}`)"
                )
            elif outcome.case.expect == "constraint" and not outcome.exact:
                lines.append(
                    f"- traduction differente `{outcome.case.id}` — `{outcome.produced}` "
                    f"(attendu : `{outcome.case.constraint}`)"
                )
            elif outcome.case.expect == "rejected" and not outcome.right_refusal:
                lines.append(
                    f"- famille de refus `{outcome.case.id}` — `{outcome.refused}` "
                    f"(attendu : `{outcome.case.reason}`)"
                )

        if self.draws <= 1:
            return lines

        counts = Counter(lines)

        # Dans l'ordre du corpus, et non de premiere apparition : une phrase ratee de deux facons
        # differentes doit se lire en deux lignes voisines.
        order = {outcome.case.id: index for index, outcome in reversed(list(enumerate(self.outcomes)))}
        unique = sorted(dict.fromkeys(lines), key=lambda line: order[line.split("`", 2)[1]])

        return [f"- ({counts[line]}/{self.draws}) {line[2:]}" for line in unique]


def _form_of(constraint: str | None) -> str | None:
    return constraint.split("(", 1)[0] if constraint else None


_FAMILY = re.compile(r"\b(?:move|enter):", re.IGNORECASE)


def _comparable(constraint: str) -> str:
    """La contrainte reduite a ce qui a une consequence mecanique, pour la comparer au corpus.

    Le mot de classe de schemas — `move:` ou `enter:` — n'en a aucune. `ActionFamilies.Members` rend
    le **meme** ensemble de schemas pour les deux (tous ceux qui ont une destination), et le
    compilateur pose la **meme** precondition de categorie : `enter:alley` et `move:alley` compilent
    a l'identique. Les deux mots existent parce qu'un joueur ecrit l'un ou l'autre.

    Le corpus doit pourtant en choisir un dans sa colonne « attendu », et ce choix est arbitraire :
    comparer au mot pres faisait compter une traduction juste comme une erreur, et le chiffre publie
    accusait alors le modele d'un defaut de redaction du corpus. Le rendu montre au joueur, lui, garde
    le mot qu'il a employe : c'est la mesure qu'on normalise, pas le produit.

    Rien d'autre n'est efface ici. Un predicat different, une action differente, une forme differente
    restent des erreurs — c'est le seul synonyme que le domaine declare.
    """
    return _FAMILY.sub("move:", constraint)


def _without_factor(constraint: str) -> str:
    head, _, _ = constraint.rpartition(",")
    return head + ")" if head else constraint


def _percentile(values: list[int], share: int) -> int:
    if not values:
        return 0

    index = min(len(values) - 1, int(round((share / 100.0) * (len(values) - 1))))

    return values[index]


def load_corpus(path: Path = CORPUS) -> list[Case]:
    cases = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue

        raw = json.loads(line)
        cases.append(
            Case(
                id=raw["id"],
                utterance=raw["utterance"],
                expect=raw["expect"],
                constraint=raw.get("constraint"),
                reason=raw.get("reason"),
                factor_any=bool(raw.get("factor_any", False)),
                note=raw.get("note", ""),
                label=raw.get("label", ""),
                category=raw.get("class", ""),
                lang=raw.get("lang", ""),
                judge_pair=raw.get("judge_pair", ""),
            )
        )

    return cases


# --- Le gel des corpus ---------------------------------------------------------------------------


class CorpusChanged(RuntimeError):
    """Un corpus fige a ete modifie : la campagne ne part pas."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(lock: Path = LOCK, directory: Path = HERE) -> dict:
    """Ecrit les empreintes des corpus figes. A faire une fois, apres relecture, avant la campagne."""
    content = {
        "algorithm": "sha256",
        "frozen_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "files": {name: _sha256(directory / name) for name in FROZEN},
    }
    lock.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return content


def verify_corpus(path: Path, lock: Path | None = None) -> str | None:
    """L'empreinte du corpus s'il est fige et intact ; `None` s'il n'est pas fige. Leve s'il a change."""
    lock = lock or LOCK

    if not lock.exists():
        return None

    frozen = json.loads(lock.read_text(encoding="utf-8")).get("files", {})
    expected = frozen.get(path.name)

    if expected is None or path.resolve().parent != lock.resolve().parent:
        return None

    actual = _sha256(path)

    if actual != expected:
        raise CorpusChanged(
            f"{path.name} a change depuis le gel ({lock.name}) : relire le corpus, puis `--freeze` avant toute mesure."
        )

    return actual


# --- Le plafond de la campagne -------------------------------------------------------------------


def campaign_calls(cases: int, draws: int, retries: int, judge: bool = False, models: int = 1) -> int:
    """Le maximum d'appels : cas × tirages × (1 + reprise) × (1 + juge), par modele."""
    return cases * draws * (1 + max(0, retries)) * (2 if judge else 1) * max(1, models)


def check_ceiling(planned_calls: int, max_calls: int, cost_per_call: float, max_cost: float) -> None:
    """Leve `ValueError` si le maximum d'appels ou de cout depasse les plafonds de la campagne."""
    if planned_calls <= 0 or max_calls <= 0:
        raise ValueError("Le nombre d'appels doit etre strictement positif.")
    if not all(math.isfinite(value) and value > 0 for value in (cost_per_call, max_cost)):
        raise ValueError("Les couts doivent etre finis et strictement positifs.")
    if planned_calls > max_calls:
        raise ValueError(f"{planned_calls} appels au maximum, pour un plafond de {max_calls}.")

    if planned_calls * cost_per_call > max_cost:
        raise ValueError(
            f"{planned_calls} appels a {cost_per_call} $ au plus, soit {planned_calls * cost_per_call:.4f} $, "
            f"pour un plafond de {max_cost} $."
        )


# --- La mesure -----------------------------------------------------------------------------------


def load_digest(empty: bool = False, glossary: bool = True):
    """Le vocabulaire du produit mesure, ou un vocabulaire vide pour l'ablation.

    L'ablation « sans digest » n'envoie pas un digest partiel : elle en envoie un vide. Un digest
    partiel mesurerait la qualite de la coupe, pas l'apport du contexte.

    L'ablation « sans glossaire » est la seule coupe partielle, et elle est voulue : elle retire les
    definitions et rien d'autre, ce qui rend au noeud `context` la mise en page exacte des passages
    anterieurs au glossaire. Elle mesure donc ce que le sens des mots apporte, a vocabulaire egal.
    """
    if empty:
        return DomainDigest()

    digest = DomainDigest.model_validate(json.loads(PRODUCT.digest_path.read_text(encoding="utf-8")))

    return digest if glossary else digest.model_copy(update={"glossary": {}})


def few_shot(case: Case, corpus: list[Case], count: int) -> str:
    """Les `k` exemples les plus proches, pris dans le corpus **prive de la phrase courante**.

    C'est la seule recuperation documentaire du projet, et elle est optionnelle : un vrai corpus, une
    vraie selection, un effet mesurable sur le taux de compilation. Elle entre dans l'evaluation comme
    une ablation parmi d'autres, avec obligation de publier le chiffre **y compris s'il est nul ou
    negatif**.

    Fuite de donnees : la phrase evaluee est retiree des candidats. Sans cela l'exemple le plus proche
    serait la reponse, et le chiffre publie serait une fraude.
    """
    if count <= 0:
        return ""

    target = set(case.utterance.lower().split())
    scored = []

    for other in corpus:
        if other.id == case.id:
            continue

        overlap = len(target & set(other.utterance.lower().split()))
        scored.append((overlap, other))

    scored.sort(key=lambda pair: (-pair[0], pair[1].id))

    # Sur une seule ligne : le noeud `normalize` reduit les espaces, sauts de ligne compris, et un
    # bloc multi-ligne arriverait de toute facon aplati au modele. Autant qu'il soit lisible tel
    # qu'il sera lu.
    examples = " ; ".join(
        f"« {other.utterance} » -> "
        + (other.constraint if other.expect == "constraint" else f"refus ({other.reason})")
        for _, other in scored[:count]
    )

    return f" EXEMPLES : {examples}"


def game_normalize(utterance: str, max_chars: int) -> str:
    """Miroir de `InstructionBroker.Normalize` : espaces reduits, casse effacee, coupe a `max_chars`.

    Pour la comparaison principale du livrable 18, le harnais transmet ce que le jeu transmettrait.
    """
    def lower_char(char: str) -> str:
        # Le jeu convertit chaque unité UTF-16 indépendamment. Les caractères supplémentaires
        # gardent leur casse en C#, et le I turc reste inchangé avec ToLowerInvariant.
        return char if ord(char) > 0xFFFF or char == "\u0130" else char.lower()

    pieces = re.split(r"[\t-\r\x20\x85\xA0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000]+", utterance)
    phrase = "".join(lower_char(char) for char in " ".join(part for part in pieces if part))
    utf16 = phrase.encode("utf-16-le")
    return utf16[: 2 * max_chars].decode("utf-16-le", errors="replace") if max_chars > 0 else phrase


@dataclass
class ObservedProvider:
    """Comptabilise les tentatives avant transport, sans conserver le prompt ni la réponse."""

    provider: object
    calls: int = 0
    unknown_cost_calls: int = 0
    cost: float = 0.0
    models: set[str] = field(default_factory=set)
    providers: set[str] = field(default_factory=set)
    #: Vrai pendant le transport : l'appel est parti, son cout n'est pas connu.
    in_transport: bool = False
    #: Appele apres le comptage et avant le transport, pour que le point de reprise le contienne.
    on_start: Callable[[], None] | None = None

    def start_case(self) -> None:
        self.calls = self.unknown_cost_calls = 0
        self.cost = 0.0
        self.models.clear()
        self.providers.clear()

    def complete(self, *args, **kwargs):
        self.calls += 1
        self.in_transport = True
        if self.on_start:
            self.on_start()
        try:
            completion = self.provider.complete(*args, **kwargs)
        except Exception:
            self.in_transport = False
            self.unknown_cost_calls += 1
            raise
        # Une interruption (KeyboardInterrupt) n'est pas une `Exception` : l'appel reste en transport,
        # donc compte comme indetermine dans le dernier point de reprise.
        self.in_transport = False

        model = getattr(completion, "model", "")
        provider = getattr(completion, "provider", "")
        for value, destination in ((model, self.models), (provider, self.providers)):
            if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:/ -]{1,128}", value):
                destination.add(value)

        cost = completion.cost_usd
        if completion.cost_known and math.isfinite(cost) and cost >= 0:
            self.cost += cost
        else:
            self.unknown_cost_calls += 1
        return completion


def evaluate(model: str, *, ablation: str, digest, shots: int, dry: bool,
             path: Path = CORPUS, settings=None,
             on_progress: Callable[[Report], None] | None = None,
             draw: int = 0, max_chars: int = 4000, normalize: bool = False,
             ceiling: float = float("inf"), max_calls: int = 0,
             deadline_s: float = float("inf")) -> Report:
    corpus = load_corpus(path)
    report = Report(model=model, ablation=ablation, completed=False)
    settings = replace(settings or Settings.from_env(), model=model)
    # Valider tout le corpus avant le premier appel payant, exemples compris.
    requests = [
        PRODUCT.request(
            (game_normalize(case.utterance, max_chars) if normalize else case.utterance) + few_shot(case, corpus, shots),
            digest,
            max_chars,
        )
        for case in corpus
    ]

    if dry:
        provider = ScriptedProvider(replies=['{"status":"rejected","reason":"out_of_scope","message":"essai a vide"}'] * len(corpus) * 2)
    else:
        provider = OpenRouterProvider(settings)

    observed = ObservedProvider(provider)
    # La reference A (c3ca59c) precede la reserve du livrable 18 : son `Budget` n'a ni `reserve` ni
    # `reserved`, et ses `Settings` pas de `reserve_usd_per_call`. Lui passer le contrat de B faisait
    # tomber la condition A au premier cas ; elle se mesure donc sans reserve, comme elle a ete livree.
    reserving = hasattr(settings, "reserve_usd_per_call")
    budget = (Budget(ceiling=ceiling, max_calls=max_calls, reserve=settings.reserve_usd_per_call) if reserving
              else Budget(ceiling=ceiling, max_calls=max_calls))
    compiled = build(observed, budget, settings)

    def reserved() -> float:
        return getattr(budget, "reserved", 0.0)

    def record_open() -> None:
        # Le point de reprise contient l'appel qui part, avec sa reserve, avant le transport.
        report.open_calls = observed.calls
        report.open_cost_usd = observed.cost
        report.open_unknown_cost_calls = observed.unknown_cost_calls + int(observed.in_transport)
        report.reserved_usd = reserved() + (budget.reserve if reserving and observed.in_transport else 0.0)
        if on_progress:
            on_progress(report)

    observed.on_start = record_open

    for case, request in zip(corpus, requests):
        observed.start_case()
        started = time.perf_counter()
        reply = PRODUCT.invoke(compiled, request, digest, settings.self_check_retries, time.monotonic() + deadline_s)
        elapsed = int((time.perf_counter() - started) * 1000)

        produced = None
        form = None

        if isinstance(reply, ConstraintReply):
            # Le harnais revalide : une contrainte que le portillon 1 refuserait n'est pas un succes,
            # et la compter comme tel gonflerait le taux de compilation de tout ce que le jeu rejette.
            if check(reply.constraint, digest) is None:
                produced = to_text(reply.constraint)
                form = reply.constraint.form

        refused = getattr(reply, "reason", None)

        report.outcomes.append(
            Outcome(
                case=case,
                produced=produced,
                form=form,
                refused=refused,
                latency_ms=elapsed,
                cost_usd=observed.cost,
                draw=draw,
                model_observed=getattr(reply, "model", "") if getattr(reply, "model", "") in observed.models else "",
                providers_observed=tuple(sorted(observed.providers)),
                models_observed=tuple(sorted(observed.models)),
                calls=observed.calls,
                unknown_cost_calls=observed.unknown_cost_calls,
            )
        )
        report.calls += observed.calls
        report.open_calls = report.open_unknown_cost_calls = 0
        report.open_cost_usd = 0.0
        report.reserved_usd = reserved()

        if observed.unknown_cost_calls or budget.uncertain:
            report.incomplete_reason = "Facturation inconnue ou panne fournisseur : passage interrompu."
        elif refused == "budget_exhausted" and not dry:
            report.incomplete_reason = "Plafond de campagne atteint : passage interrompu."
        if on_progress:
            on_progress(report)
        if report.incomplete_reason:
            return report

        print(f"  {case.id:<20} {'ok' if (produced or case.expect == 'rejected') else '--'}", flush=True)

    report.completed = True
    return report


def prepare_outputs(paths: list[Path]) -> None:
    """Eprouve les droits du montage avant tout appel facture, sans effacer les rapports existants."""
    for path in paths:
        if path.exists():
            with path.open("a", encoding="utf-8"):
                pass
        with tempfile.TemporaryFile(dir=path.parent) as probe:
            probe.write(b"verification")
            probe.flush()


def _write_atomic(path: Path, text: str) -> None:
    """Chaque point de reprise remplace un fichier entier, jamais un rapport a moitie ecrit."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        # Sous Windows, l'indexeur ou l'antivirus peut ouvrir brievement le rapport entre deux
        # points de reprise. Reessayer le remplacement, sans rejouer aucun appel fournisseur.
        for attempt in range(6):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if sys.platform != "win32" or attempt == 5:
                    raise
                time.sleep(0.02 * (2 ** attempt))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _commit(directory: Path) -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=directory, capture_output=True, text=True, timeout=10, check=True
        ).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _product_dirty(directory: Path) -> bool:
    try:
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=normal", "--", "service/app", "service/tests/domain.digest.json",
             "service/requirements.txt", "config/game_config.json"],
            cwd=directory, capture_output=True, text=True, timeout=10, check=True,
        )
        return bool(status.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return True


def dedicated_key_limit(description: dict, planned_usd: float) -> float:
    """Vérifie le plafond non renouvelable attaché à la clé dédiée à la campagne."""
    data = description.get("data") or {}
    limit, remaining = data.get("limit"), data.get("limit_remaining")
    if (type(limit) not in (float, int) or not 0 < limit <= 2.0 or data.get("limit_reset") is not None
            or type(remaining) not in (float, int) or not math.isfinite(remaining) or not planned_usd <= remaining):
        raise ValueError("La clé dédiée doit avoir un plafond propre de 2 $ au plus, sans renouvellement, et un solde suffisant.")
    return limit


HEADER = (
    "| Modele | Ablation | Compilation | Forme | Exacte | Refus correct | Faux acceptes | "
    "Latence p50/p95 | Cout/instr. |\n"
    "|---|---|---|---|---|---|---|---|---|"
)


def main() -> int:
    # La sortie standard de Windows est en cp1252, et le rapport contient des fleches. Sans cela
    # un harnais qui a tout reussi meurt sur son dernier print.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Evaluation des modeles sur le corpus d'instructions.")
    parser.add_argument("--model", action="append", default=[], help="Repetable : un passage par modele.")
    parser.add_argument("--no-digest", action="store_true", help="Ablation : contexte de domaine vide.")
    parser.add_argument("--no-glossary", action="store_true", help="Ablation : le digest sans les definitions des symboles.")
    parser.add_argument("--few-shot", type=int, default=0, help="Ablation : k exemples proches.")
    parser.add_argument("--corpus", default=str(CORPUS), help=f"Le jeu de phrases ; {HELDOUT.name} pour les phrases tenues a l'ecart.")
    parser.add_argument("--repeat", type=int, default=1, help="Tirages par modele, fusionnes en une ligne ; 3 pour conclure.")
    parser.add_argument("--dry-run", action="store_true", help="Sans reseau : verifie le harnais, pas les modeles.")
    parser.add_argument("--out", default=str(HERE / "results.md"))
    parser.add_argument("--product-root", default=None, help="Racine du depot de la version mesuree (reference A du livrable 18).")
    parser.add_argument("--condition", choices=["A", "B"], default="", help="Condition du livrable 18. Le juge n'est pas intégré.")
    parser.add_argument("--first-draw", type=int, default=1, help="Numéro du premier tirage, pour entrelacer A et B.")
    parser.add_argument("--godot-version", default=None, help="Version de Godot utilisée dans la campagne.")
    parser.add_argument("--max-calls", type=int, default=1000, help="Plafond d'appels de la campagne, verifie avant le premier appel.")
    parser.add_argument("--max-cost-usd", type=float, default=2.0, help="Plafond de cout de la campagne, en dollars.")
    parser.add_argument("--cost-per-call-usd", type=float, default=0.001, help="Cout maximal suppose d'un appel, pour le controle prealable.")
    parser.add_argument("--max-chars", type=int, default=4000, help="Limite de la phrase transmise ; 200 pour la comparaison principale.")
    parser.add_argument("--game-normalize", action="store_true", help="Transmettre la phrase normalisee comme le jeu (casse, espaces, limite).")
    parser.add_argument("--freeze", action="store_true", help="Figer les empreintes des corpus dans corpus.lock.json, puis sortir.")

    args = parser.parse_args()

    if args.freeze:
        print(json.dumps(freeze(), indent=2))
        return 0

    corpus = Path(args.corpus)
    if args.repeat < 1 or args.first_draw < 1 or not 1 <= args.max_chars <= 4000 or args.few_shot < 0:
        parser.error("Nombre de tirages, numéro de tirage, limite de texte ou nombre d'exemples invalide.")

    try:
        corpus_sha = verify_corpus(corpus)
    except CorpusChanged as error:
        parser.error(str(error))

    own = Settings.from_env()
    product_repo = Path(args.product_root).resolve() if args.product_root else ROOT.parent
    product_commit = _commit(product_repo)
    product_dirty = _product_dirty(product_repo)
    corpus_cases = load_corpus(corpus)
    if not corpus_cases or len({case.id for case in corpus_cases}) != len(corpus_cases):
        parser.error("Le corpus doit contenir au moins une observation et des identifiants uniques.")
    truncated = [case.id for case in corpus_cases
                 if args.game_normalize and game_normalize(case.utterance, 0) != game_normalize(case.utterance, args.max_chars)]

    if args.condition:
        if not corpus_sha or corpus.name not in BENCHMARK_CORPORA:
            parser.error("La campagne requiert l'un des trois corpus figés.")
        if args.no_digest or args.no_glossary or args.few_shot or not args.game_normalize or args.max_chars != 200:
            parser.error("La campagne requiert la normalisation du jeu, 200 caractères et le vocabulaire intégral.")
        if truncated:
            parser.error(f"Attendus à fixer après troncature pour ces cas : {', '.join(truncated)}.")
        if args.condition == "A" and (product_commit != BASELINE or product_dirty):
            parser.error(f"La condition A requiert un produit intact à la révision {BASELINE}.")
        if args.condition == "B" and (product_commit is None or product_commit == BASELINE or (product_dirty and not args.dry_run)):
            parser.error("La condition B payante requiert une révision candidate distincte et figée.")

    # Garde le contrôle de clé du présent harnais pendant le chargement éventuel du produit A.
    from app.keylimit import fetch_key
    from app.keylimit import ensure_capped

    if args.product_root:
        load_product(product_repo / "service")

    settings = Settings.from_env()
    models = args.model or ["dry-run" if args.dry_run else settings.model]
    output = Path(args.out)
    manifest_path = output.with_suffix(".manifest.json")
    cases_path = output.with_suffix(".cases.jsonl")
    try:
        prepare_outputs([output, manifest_path, cases_path])
    except OSError:
        parser.error("Rapport ou manifeste non inscriptible : verifier le dossier et les droits avant evaluation.")

    draws = args.repeat
    planned = campaign_calls(len(corpus_cases), draws, settings.self_check_retries, judge=False, models=len(models))
    key_cap = None

    if not args.dry_run:
        try:
            check_ceiling(planned, args.max_calls, args.cost_per_call_usd, args.max_cost_usd)
        except ValueError as error:
            parser.error(f"Campagne refusee avant le premier appel : {error}")

        if args.condition:
            evaluation_key = os.environ.get(EVAL_KEY, "").strip()
            if not evaluation_key or evaluation_key == own.api_key:
                parser.error(f"{EVAL_KEY} doit désigner une clé dédiée, distincte de celle de la démo.")
            if len(models) != 1 or args.first_draw + draws - 1 > 3 or args.max_cost_usd > 2.0:
                parser.error("La campagne publiée prévoit un modèle, trois tirages et un plafond de 2 $.")
            settings = replace(settings, api_key=evaluation_key)

        # Le plafond propre à la clé dédiée reste effectif entre les processus.
        if settings.configured:
            try:
                key_settings = replace(own, api_key=settings.api_key)
                description = fetch_key(key_settings)
                key_cap = ensure_capped(key_settings, fetch=lambda _: description)
                if args.condition:
                    key_cap = dedicated_key_limit(description, planned * args.cost_per_call_usd)
            except Exception:
                parser.error("Plafond de la clé d'évaluation invérifiable.")

    ablation = "aucune"
    if args.no_digest:
        ablation = "sans digest"
    elif args.no_glossary:
        ablation = "sans glossaire"
    elif args.few_shot:
        ablation = f"few-shot {args.few_shot}"

    if corpus.resolve() != CORPUS.resolve():
        ablation += f", {corpus.name}"

    if draws > 1:
        ablation += f", {draws} tirages"

    reports = []

    # Liste blanche des reglages publics : aucun secret de Settings n'est serialise.
    digest = load_digest(empty=args.no_digest, glossary=not args.no_glossary)
    manifest = {
        "schema": "hordinary-eval/2",
        "condition": args.condition,
        "judge": "off",
        "models_requested": models,
        "dry_run": args.dry_run,
        "draws": draws,
        "first_draw": args.first_draw,
        "few_shot": args.few_shot,
        "temperature": settings.temperature,
        "seed": 0,
        "reasoning": settings.reasoning,
        "timeout_s": settings.timeout_s,
        "deadline_s": min(8.0, settings.deadline_s) if args.condition == "B" else None,
        "self_check_retries": settings.self_check_retries,
        "max_output_tokens": 512,
        "max_chars": args.max_chars,
        "game_normalize": args.game_normalize,
        "truncated_cases": truncated,
        "system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
        "digest_sha256": hashlib.sha256(json.dumps(digest.model_dump(), sort_keys=True).encode()).hexdigest(),
        "vocabulary_hash": getattr(digest, "vocabulary_hash", None),
        "corpus": corpus.name,
        "corpus_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
        "corpus_frozen": corpus_sha is not None,
        "product_root": str(product_repo),
        "product_commit": product_commit,
        "product_dirty": product_dirty,
        "product_contract": CONTRACT_VERSION or "hordinary-instruction/1",
        "harness_commit": _commit(ROOT.parent),
        "harness_sha256": _sha256(Path(__file__)),
        "python": platform.python_version(),
        "godot": args.godot_version,
        "planned_max_calls": planned,
        "max_calls": args.max_calls,
        "max_cost_usd": args.max_cost_usd,
        "estimated_call_ceiling_usd": args.cost_per_call_usd,
        "provider_key_limit_usd": key_cap,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dependencies": {d.metadata["Name"]: d.version for d in distributions()},
    }

    def save(current: list[Report], status: str) -> str:
        lines = [HEADER, *(report.row() for report in current), ""]
        for report in current:
            failures = report.failures()
            if not report.completed:
                failures = [f"- **INCOMPLET** : {report.incomplete_reason or 'passage en cours'} ; "
                            f"{len(report.outcomes)} observations conservees, taux non publies.", *failures]
            if failures:
                lines += [f"### `{report.model}` — {report.ablation}", "", *failures, ""]
        text = "\n".join(lines)
        manifest["status"] = status
        manifest["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["reports"] = [{"model": r.model, "completed": r.completed,
                                "observations": len(r.outcomes), "reason": r.incomplete_reason,
                                "summary": r.summary()} for r in current]
        manifest["calls"] = sum(r.calls + r.open_calls for r in current)
        manifest["cost_usd"] = math.fsum([*(o.cost_usd for r in current for o in r.outcomes),
                                          *(r.open_cost_usd for r in current)])
        manifest["unknown_cost_calls"] = sum(
            sum(o.unknown_cost_calls for o in r.outcomes) + r.open_unknown_cost_calls for r in current
        )
        manifest["reserved_usd"] = round(sum(r.reserved_usd for r in current), 6)
        cases_text = "".join(
            json.dumps({"model_requested": r.model, **o.record(corpus.name)}, ensure_ascii=False) + "\n"
            for r in current for o in r.outcomes
        )
        manifest["cases_sha256"] = hashlib.sha256(cases_text.encode("utf-8")).hexdigest()
        _write_atomic(output, text)
        _write_atomic(cases_path, cases_text)
        _write_atomic(manifest_path, json.dumps(manifest, indent=2, sort_keys=True))
        return text

    spent = 0.0
    calls = 0

    for model in models:
        merged = Report(model=model, ablation=ablation, draws=draws, completed=False)
        save([*reports, merged], "running")
        snapshot = merged

        def checkpoint(partial: Report) -> None:
            nonlocal snapshot
            snapshot = replace(merged, outcomes=[*merged.outcomes, *partial.outcomes],
                               incomplete_reason=partial.incomplete_reason, calls=merged.calls + partial.calls,
                               open_calls=partial.open_calls, open_cost_usd=partial.open_cost_usd,
                               open_unknown_cost_calls=partial.open_unknown_cost_calls,
                               reserved_usd=merged.reserved_usd + partial.reserved_usd)
            save([*reports, snapshot], "incomplete" if partial.incomplete_reason else "running")

        for draw in range(draws):
            print(f"[{model}] {ablation}" + (f" — tirage {draw + 1}" if draws > 1 else ""))
            try:
                report = evaluate(
                    model,
                    ablation=ablation,
                    digest=digest,
                    shots=args.few_shot,
                    dry=args.dry_run,
                    path=corpus,
                    settings=settings,
                    on_progress=checkpoint,
                    draw=draw + args.first_draw,
                    max_chars=args.max_chars,
                    normalize=args.game_normalize,
                    ceiling=float("inf") if args.dry_run else max(0.0, args.max_cost_usd - spent),
                    max_calls=0 if args.dry_run else max(1, args.max_calls - calls),
                    deadline_s=manifest["deadline_s"] or float("inf"),
                )
            except (KeyboardInterrupt, RuntimeError) as error:
                merged = replace(snapshot, incomplete_reason=f"Passage interrompu ({type(error).__name__}).")
                break
            merged.outcomes += report.outcomes
            merged.calls += report.calls
            merged.reserved_usd += report.reserved_usd
            spent += sum(o.cost_usd for o in report.outcomes)
            calls += report.calls
            if not report.completed:
                merged.incomplete_reason = report.incomplete_reason
                break
        else:
            merged.completed = True

        reports.append(merged)
        if not merged.completed:
            break  # Un autre tirage ne doit pas contourner l'arret pour facturation inconnue.

    complete = all(report.completed for report in reports)
    text = save(reports, "complete" if complete else "incomplete")

    print()
    print(text)
    print(f"\nEcrit dans {args.out}")

    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
