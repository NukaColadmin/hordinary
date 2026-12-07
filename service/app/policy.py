"""L'identite de la politique de traduction effective (livrable 18, exigence 4).

Le cache du jeu reutilisait une traduction pour la meme phrase, la meme graine et le meme contexte,
sans rien savoir de ce qui l'avait produite : un autre prompt, un autre modele, ou — le cas qui a
motive ce module — un juge de fidelite allume entre-temps. Une proposition jamais jugee aurait ete
resservie comme si elle l'avait ete.

L'identite couvre tout ce qui change la traduction : la version du contrat, l'empreinte du prompt
systeme, celle du vocabulaire empaquete, le modele, le raisonnement, la temperature, la reprise, la
borne de sortie et le juge (activation, modele, role). Elle accompagne chaque reponse et `/health`,
et le jeu en fait un terme de la cle de son cache.

Le juge n'est pas integre dans ce livrable (decision A de la specification 18) : il figure ici a
`off`, et le jour ou le livrable 17 le branchera, son activation changera l'identite d'elle-meme.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .contracts import CONTRACT_VERSION
from .settings import Settings

MAX_OUTPUT_TOKENS = 512
POLICY_REVISION = 1
"""A augmenter si la composition du message ou les controles changent sans modifier le prompt."""


@dataclass(frozen=True)
class Judge:
    """Le juge de fidelite du livrable 17. Coupe par defaut."""

    enabled: bool = False
    model: str | None = None
    role: str | None = None

    @property
    def verdict(self) -> str:
        """Le verdict porte par une reponse produite sans juge."""
        return "off" if not self.enabled else "unavailable"


def describe(settings: Settings, system_prompt: str, vocabulary_hash: str, judge: Judge = Judge()) -> dict:
    """Ce que l'identite couvre, en clair : c'est aussi ce que les manifestes de campagne consignent."""
    return {
        "contract_version": CONTRACT_VERSION,
        "policy_revision": POLICY_REVISION,
        "system_sha256": hashlib.sha256(system_prompt.encode("utf-8")).hexdigest(),
        "vocabulary_hash": vocabulary_hash,
        "model": settings.model,
        "reasoning": settings.reasoning,
        "temperature": settings.temperature,
        "self_check_retries": settings.self_check_retries,
        "deadline_s": settings.deadline_s,
        "timeout_s": settings.timeout_s,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "judge": {"enabled": judge.enabled, "model": judge.model, "role": judge.role},
    }


def policy_id(settings: Settings, system_prompt: str, vocabulary_hash: str, judge: Judge = Judge()) -> str:
    """Une empreinte courte et stable de `describe`. Aucun secret n'y entre : ni cle, ni jeton."""
    canonical = json.dumps(describe(settings, system_prompt, vocabulary_hash, judge), sort_keys=True, separators=(",", ":"))

    return "pol-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
