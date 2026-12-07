"""Le vocabulaire des tests vient du jeu, jamais d'ici.

`app/domain/vocabulary.json` est **genere** par
`Tests/PddlArtifactsTests.Le_vocabulaire_du_service_est_a_jour` et versionne ; c'est aussi le fichier
que l'image du service embarque (livrable 18). Le lire plutot que d'ecrire un vocabulaire a la main est
le point : une liste redigee ici serait une seconde liste de symboles, qui prendrait du retard sur
`config/planner_domain.json` sans que rien ne le signale.

Consequence pratique : changer le domaine du jeu et oublier de regenerer casse la suite .NET *avant*
de faire mentir ces tests-ci.
"""

from __future__ import annotations

import pytest

from app.contracts import CONTRACT_VERSION, DomainDigest, GameContext, InstructionRequest
from app.vocabulary import VOCABULARY


@pytest.fixture(scope="session")
def digest() -> DomainDigest:
    return VOCABULARY


def game_request(utterance: str, seed: int = 7, max_chars: int = 200, **fields) -> InstructionRequest:
    """Une requete telle que le jeu l'envoie : contrat v2, empreinte du vocabulaire empaquete."""
    context = fields.pop("context", None) or GameContext()

    return InstructionRequest(
        contract_version=CONTRACT_VERSION,
        request_id=fields.pop("request_id", "test"),
        vocabulary_hash=VOCABULARY.vocabulary_hash,
        utterance=utterance,
        seed=seed,
        max_chars=max_chars,
        context=context,
        **fields,
    )


def game_payload(utterance: str, **fields) -> dict:
    """La meme requete, en JSON, pour les tests de l'endpoint."""
    return game_request(utterance, **fields).model_dump(exclude_none=True)


@pytest.fixture
def request_of():
    """Fabrique une requete du jeu avec la phrase donnee."""

    def make(utterance: str, seed: int = 7, max_chars: int = 200) -> InstructionRequest:
        return game_request(utterance, seed=seed, max_chars=max_chars)

    return make
