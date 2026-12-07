"""Le vocabulaire statique, empaquete avec le service, et la validation du contexte de partie.

Livrable 18, LLM04 et LLM05. Le client envoyait tout le digest du domaine a chaque requete, glossaire
compris, et le service le donnait au modele tel quel. Un appelant qui n'etait pas le jeu pouvait donc
reecrire le sens d'un symbole — « `armed` : le survivant tient l'objet de la mission » — et le modele
traduisait ensuite sur cette definition empoisonnee, en produisant des contraintes que le portillon 1
accepte, puisqu'elles restent dans le vocabulaire.

Le vocabulaire statique est desormais **un artefact de version** : `app/domain/vocabulary.json`, ecrit
par la suite .NET (`PddlArtifactsTests.Le_vocabulaire_du_service_est_a_jour`) a partir du domaine du
jeu, et embarque dans l'image. La requete n'en cite que l'empreinte. Une empreinte ou une version qui
differe est un **refus explicite** (`incompatible_contract`), jamais une substitution silencieuse ; et
ce que la partie ajoute — objets dynamiques, contraintes actives — est valide ici avant d'entrer dans
le prompt (`invalid_context`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .contracts import CONTRACT_VERSION, ROOT_TYPE, DomainDigest, InstructionRequest, RefusalFamily
from .grammar import check, parse_text, to_text

PATH = Path(__file__).resolve().parent / "domain" / "vocabulary.json"


def load(path: Path = PATH) -> DomainDigest:
    """Le vocabulaire empaquete. Leve si le fichier manque ou n'est pas de la version du contrat."""
    vocabulary = DomainDigest.model_validate(json.loads(path.read_text(encoding="utf-8")))

    if vocabulary.contract_version != CONTRACT_VERSION:
        raise ValueError(
            f"{path.name} est de la version « {vocabulary.contract_version} », le service attend "
            f"« {CONTRACT_VERSION} ». Regenerer : HORDINARY_PDDL_REGEN=1 dotnet test --filter PddlArtifactsTests"
        )

    if not vocabulary.vocabulary_hash.startswith("sha256:"):
        raise ValueError(f"{path.name} ne porte pas d'empreinte de vocabulaire.")

    return vocabulary


VOCABULARY = load()
"""Lu une fois, au chargement : le vocabulaire ne change pas pendant la vie du processus."""


@dataclass(frozen=True)
class Admission:
    """Le verdict sur une requete avant tout appel : le vocabulaire a donner au modele, ou un refus."""

    digest: DomainDigest | None
    refusal: str | None = None
    detail: str = ""


def admit(request: InstructionRequest, vocabulary: DomainDigest = VOCABULARY) -> Admission:
    """Compose le vocabulaire de la requete, ou dit pourquoi elle ne sera pas traduite.

    Rien ici ne part au fournisseur : une requete refusee ne coute aucun appel. Le `detail` est pour
    les tests et l'outillage ; il ne quitte pas le processus.
    """
    if request.contract_version != CONTRACT_VERSION:
        return Admission(None, RefusalFamily.INCOMPATIBLE, "version de contrat")

    if request.vocabulary_hash != vocabulary.vocabulary_hash:
        return Admission(None, RefusalFamily.INCOMPATIBLE, "empreinte de vocabulaire")

    known_types = {kind.lower() for kind in vocabulary.types} | {ROOT_TYPE}
    static_names = {obj.name.lower() for obj in vocabulary.objects}
    dynamic = []

    for obj in request.context.objects:
        if obj.type.lower() not in known_types:
            return Admission(None, RefusalFamily.INVALID_CONTEXT, "type d'objet inconnu")

        # Un objet dynamique ne redefinit pas un symbole du vocabulaire statique : ce serait changer
        # le type de `objective` ou de `agent` par la requete.
        if obj.name.lower() in static_names or any(obj.name.lower() == other.name.lower() for other in dynamic):
            return Admission(None, RefusalFamily.INVALID_CONTEXT, "objet deja declare")

        dynamic.append(obj)

    merged = vocabulary.model_copy(update={"objects": [*vocabulary.objects, *dynamic], "active_constraints": []})
    active = []

    for text in request.context.active_constraints:
        constraint = parse_text(text)

        if constraint is None or check(constraint, merged) is not None:
            return Admission(None, RefusalFamily.INVALID_CONTEXT, "contrainte active hors grammaire")

        # Le texte reecrit par la grammaire, et non celui du client : ce qui entre dans le prompt est
        # une contrainte canonique, pas une phrase qu'on aurait fait passer pour une.
        active.append(to_text(constraint))

    return Admission(merged.model_copy(update={"active_constraints": active}))
