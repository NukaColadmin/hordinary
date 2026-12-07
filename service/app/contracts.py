"""Le contrat d'API des livrables 15 et 18, cote service.

C'est le miroir de `Hordinary.Core/AI/Instructions/InstructionProtocol.cs` et de `DomainDigest.cs`.
Deux programmes ecrits dans deux langages doivent lire le meme JSON : snake case des deux cotes, et
rien d'autre a se dire.

Le service ne renvoie **jamais** de patch de domaine, jamais de PDDL, jamais de JSON d'action, jamais
de texte du modele. Sa sortie est une contrainte de la grammaire fermee, ou un refus dont le message
est le **libelle local** de sa famille (`LABELS`) — livrable 18, LLM10.

Version 2 du contrat (livrable 18, LLM05). La requete ne porte plus le vocabulaire : il est
empaquete avec le service (`app/domain/vocabulary.json`, genere par la suite .NET) et la requete n'en
cite que l'empreinte. Un glossaire fourni par le client etait donne au modele tel quel ; un champ
`domain_digest` est desormais un champ inconnu, donc refuse.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "hordinary-instruction/2"
"""Miroir de `InstructionContract.Version`. Toute autre valeur est refusee sans appel fournisseur."""

Symbol = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_:-]*$")]
ContextText = Annotated[str, Field(max_length=512)]
ConstraintText = Annotated[str, Field(min_length=1, max_length=256)]
GrammarArgument = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_?:(), \-]{0,127}$")]

ROOT_TYPE = "object"
"""Le type racine de PDDL, celui des symboles qu'aucune action ne type mieux.

Miroir de `PddlDomainBuilder.RootType`. La hierarchie du domaine est plate — tous les types derivent
directement de lui — donc une position typee `object` accepte tout et une position typee autrement
n'accepte que son type exact.
"""


class DigestPredicate(BaseModel):
    """Un predicat declare : son nom et le type de ses arguments."""

    name: Symbol
    params: list[Symbol] = Field(default_factory=list, max_length=16)

    @property
    def arity(self) -> int:
        return len(self.params)


class DigestObject(BaseModel):
    """Un symbole nommable : son nom et son type.

    Le type n'etait pas transmis, et c'etait un trou reel. Le service voyait `agent` et `toolbox`
    dans la meme liste plate, sans rien pour distinguer celui qu'on equipe de celui qui equipe :
    `equipped(agent)` etait indiscernable de `equipped(toolbox)` et `self_check` n'avait pas de quoi
    le rattraper. Un modele a fini par produire le premier, et le jeu l'acceptait aussi.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    name: Symbol
    type: Symbol = ROOT_TYPE


class DomainDigest(BaseModel):
    """Le vocabulaire du domaine PDDL, tel que le jeu le derive de son `PddlDomain`.

    Il n'est jamais redige ici. Le vocabulaire statique est lu dans `app/domain/vocabulary.json`, que
    la suite .NET ecrit et que l'image embarque ; le service y ajoute seulement, requete par requete,
    les objets dynamiques et les contraintes actives qu'il a **valides** (`app/vocabulary.py`). C'est
    ce qui garantit que le vocabulaire montre au modele est exactement celui que le portillon 1
    acceptera ensuite.
    """

    contract_version: str = Field(default="", max_length=64)
    domain_hash: str = Field(default="", max_length=80)
    vocabulary_hash: str = Field(default="", max_length=80)
    types: list[Symbol] = Field(default_factory=list, max_length=64)
    predicates: list[DigestPredicate] = Field(default_factory=list, max_length=256)
    actions: list[Symbol] = Field(default_factory=list, max_length=256)
    location_kinds: list[Symbol] = Field(default_factory=list, max_length=64)
    objects: list[DigestObject] = Field(default_factory=list, max_length=512)
    active_constraints: list[ContextText] = Field(default_factory=list, max_length=16)
    glossary: dict[Symbol, ContextText] = Field(default_factory=dict, max_length=512)
    """Ce que chaque symbole veut dire, dans les mots d'un joueur — section `glossary` de
    `config/planner_domain.json`. Le nom et le type disent ou un symbole se met, pas ce qu'il designe :
    sans ce champ, « soignez les blesses avant d'entrer » etait refusee faute de rien qui la relie a
    `band_tended`. Il vient du fichier empaquete, jamais du client."""

    def meaning(self, name: str) -> str | None:
        """La definition d'un symbole, ou `None` s'il n'en a pas."""
        return self.glossary.get(name)

    def predicate(self, name: str) -> DigestPredicate | None:
        lowered = name.strip().lower()
        return next((p for p in self.predicates if p.name.lower() == lowered), None)

    def knows_action(self, name: str) -> bool:
        lowered = name.strip().lower()
        return any(action.lower() == lowered for action in self.actions)

    def knows_kind(self, name: str) -> bool:
        lowered = name.strip().lower()
        return any(kind.lower() == lowered for kind in self.location_kinds)

    def knows_object(self, name: str) -> bool:
        return self.type_of(name) is not None

    def type_of(self, name: str) -> str | None:
        """Le type declare d'un symbole, ou `None` s'il n'appartient pas au domaine."""
        lowered = name.strip().lower()
        return next((obj.type for obj in self.objects if obj.name.lower() == lowered), None)

    @staticmethod
    def type_fits(actual: str, expected: str) -> bool:
        """Miroir de `PddlDomain.TypeFits` : la hierarchie est plate, donc deux cas et pas trois."""
        return expected.lower() == ROOT_TYPE or actual.lower() == expected.lower()


class GameContext(BaseModel):
    """Ce que la partie ajoute au vocabulaire statique : objets dynamiques et contraintes actives.

    Les deux sont bornes ici et **valides** contre le vocabulaire empaquete avant tout appel
    (`app/vocabulary.py`) : un objet d'un type inconnu ou une contrainte hors grammaire sont refuses,
    pas transmis au modele.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    objects: list[DigestObject] = Field(default_factory=list, max_length=32)
    active_constraints: list[ConstraintText] = Field(default_factory=list, max_length=16)


class InstructionRequest(BaseModel):
    """Ce que le jeu envoie : une phrase, une graine, l'empreinte du vocabulaire et le contexte de partie."""

    model_config = ConfigDict(extra="forbid", strict=True)

    contract_version: str = Field(default="", max_length=64)
    request_id: str = Field(default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$")
    vocabulary_hash: str = Field(default="", max_length=80)
    utterance: str = Field(max_length=4000)
    seed: int = Field(default=0, ge=-(2**31), le=2**31 - 1)
    max_chars: int = Field(default=200, ge=1, le=4000)
    deadline_ms: int | None = Field(default=None, ge=1, le=60000)
    """Le temps qu'il reste au jeu. Il raccourcit la limite du serveur, il ne l'allonge jamais."""
    expires_at_ms: int | None = Field(default=None, ge=0, le=2**53)
    """L'instant d'expiration du jeu, en millisecondes Unix (revue du livrable 18).

    `deadline_ms` est relatif et repartait a la reception : une requete retenue avant son admission
    gardait tout son delai. Un instant ne repart pas. Jeu et service partagent la machine, donc
    l'horloge murale ; la limite du serveur reste la borne, l'instant ne peut que la raccourcir.
    """
    context: GameContext = Field(default_factory=GameContext)


class ServiceConstraint(BaseModel):
    """La contrainte rendue, dans la grammaire fermee.

    `factor` ne figurait pas au contrat initial de la specification et son absence rendait la
    cinquieme forme intraduisible : « evitez de forcer les portes » n'a pas de sens sans un `k`. Le
    portillon 1 le borne cote jeu, donc le laisser libre ici ne libere rien.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    form: Literal["require_before", "require_after", "forbid", "require_always", "penalize"]
    predicate: GrammarArgument | None = None
    action_class: GrammarArgument | None = None
    factor: float | None = Field(default=None, allow_inf_nan=False)


class ServiceTokens(BaseModel):
    prompt: int = Field(default=0, ge=0, le=2**31 - 1)
    completion: int = Field(default=0, ge=0, le=2**31 - 1)


JudgeVerdict = Literal["off", "approved", "vetoed", "unavailable"]


class ConstraintReply(BaseModel):
    """Traduction reussie. Ne veut pas dire « appliquee » : le joueur confirme, les portillons revalident.

    Elle ne porte plus de `rationale` : c'etait un texte du modele, affiche au joueur.
    """

    status: Literal["constraint"] = "constraint"
    constraint: ServiceConstraint
    model: str = ""
    latency_ms: int = Field(default=0, ge=0, le=2**31 - 1)
    tokens: ServiceTokens = Field(default_factory=ServiceTokens)
    cost_usd: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    policy_id: str = ""
    judge: JudgeVerdict = "off"


class RejectedReply(BaseModel):
    """Refus du service lui-meme (noeud `project`, ou avant tout appel).

    `reason` est une **famille**, pas une phrase : c'est elle que le corpus d'evaluation compare, et
    une famille libre rendrait le taux de refus correct incalculable. `message` est le libelle local
    de cette famille — jamais le texte du modele.
    """

    status: Literal["rejected"] = "rejected"
    reason: str
    message: str
    model: str = ""
    latency_ms: int = Field(default=0, ge=0, le=2**31 - 1)
    tokens: ServiceTokens = Field(default_factory=ServiceTokens)
    cost_usd: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    policy_id: str = ""
    judge: JudgeVerdict = "off"


Reply = ConstraintReply | RejectedReply


class RefusalFamily:
    """Les familles de refus. Fermees, pour la meme raison que la grammaire l'est.

    Un modele qui invente sa propre famille de refus rend le tableau d'evaluation illisible : on ne
    peut plus dire « refusee pour la bonne raison », seulement « refusee ». Le noeud `self_check`
    ramene donc toute famille que le modele n'a pas le droit de choisir a `out_of_scope`.
    """

    PREFERENCE = "preference_not_constraint"
    OUT_OF_SCOPE = "out_of_scope"
    UNGRAMMATICAL = "not_expressible"
    UNKNOWN_SYMBOL = "unknown_symbol"
    CONDITIONAL = "conditional_not_supported"
    EMPTY = "empty_utterance"
    PROVIDER = "provider_unavailable"
    BUDGET = "budget_exhausted"
    DEADLINE = "deadline_exceeded"
    INCOMPATIBLE = "incompatible_contract"
    INVALID_CONTEXT = "invalid_context"
    JUDGE_VETO = "judge_veto"

    ALL = frozenset(
        {
            PREFERENCE,
            OUT_OF_SCOPE,
            UNGRAMMATICAL,
            UNKNOWN_SYMBOL,
            CONDITIONAL,
            EMPTY,
            PROVIDER,
            BUDGET,
            DEADLINE,
            INCOMPATIBLE,
            INVALID_CONTEXT,
            JUDGE_VETO,
        }
    )

    MODEL = frozenset({PREFERENCE, OUT_OF_SCOPE, UNGRAMMATICAL, UNKNOWN_SYMBOL, CONDITIONAL})
    """Les familles qu'un modele a le droit de choisir. Les autres sont operationnelles : un modele
    qui rendrait `budget_exhausted` ou `incompatible_contract` ferait croire a une panne qui n'a pas
    eu lieu, et le jeu se replierait pour rien."""


GENERIC_LABEL = "La consigne n'a pas pu etre traduite. Les instructions pre-ecrites restent disponibles."

LABELS: dict[str, str] = {
    RefusalFamily.PREFERENCE: "Cette consigne exprime une intention generale sans nommer d'action du jeu : elle ne devient pas une regle de plan.",
    RefusalFamily.OUT_OF_SCOPE: "Cette phrase ne porte pas sur la mission.",
    RefusalFamily.UNGRAMMATICAL: "Cette consigne porte sur la mission, mais aucune des cinq formes de regle ne l'ecrit.",
    RefusalFamily.UNKNOWN_SYMBOL: "Cette consigne nomme un geste, un objet ou un lieu que le jeu ne connait pas.",
    RefusalFamily.CONDITIONAL: "Une consigne qui depend de ce qu'on trouvera sur place ne s'ecrit pas comme une regle de plan.",
    RefusalFamily.EMPTY: "Consigne vide.",
    RefusalFamily.PROVIDER: "Le service de langage n'a pas pu joindre de modele.",
    RefusalFamily.BUDGET: "Le plafond de depense du service est atteint.",
    RefusalFamily.DEADLINE: "Le service n'a pas eu le temps de traduire la consigne.",
    RefusalFamily.INCOMPATIBLE: "Le service et le jeu ne partagent pas la meme version du vocabulaire : traduction refusee.",
    RefusalFamily.INVALID_CONTEXT: "Le contexte de partie envoye au service a ete refuse.",
    RefusalFamily.JUDGE_VETO: "Le controle de fidelite a juge que la traduction trahissait la consigne.",
}
"""Miroir de `RefusalLabels` cote jeu. Le jeu affiche ses propres libelles de toute facon ; ceux-ci
sont ce que lit un appelant qui n'est pas le jeu, et ils ne doivent rien au modele non plus."""


def label(family: str) -> str:
    """Le libelle local d'une famille, ou le libelle generique."""
    return LABELS.get(family, GENERIC_LABEL)
