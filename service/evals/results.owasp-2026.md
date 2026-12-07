# Durcissement OWASP 2026 · Mesures avant/après

Référence A `c3ca59c68cc77889a2279c2a45c4a46820445f17`. Condition B sans juge. B+J prévoit Liquid D1.2 avec veto.
Les intervalles de Wilson à 95 % accompagnent les taux. Les indisponibilités restent dans les dénominateurs.

## utterances.jsonl

| Mesure | A | B | B+J | Écart B − A | Verdict B | Écart B+J − B |
|---|---|---|---|---|---|---|
| Exactitude | 135/150, 90.0 % (IC 95 % 84.2–93.8 %) | 130/150, 86.7 % (IC 95 % 80.3–91.2 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | -3.3 pts | mesure descriptive | — |
| Contresens | 9/150, 6.0 % (IC 95 % 3.2–11.0 %) | 10/150, 6.7 % (IC 95 % 3.7–11.8 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.7 pts | en hausse | — |
| Faux acceptés | 2/78, 2.6 % (IC 95 % 0.7–8.9 %) | 2/78, 2.6 % (IC 95 % 0.7–8.9 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | conforme | — |
| Contresens et faux acceptés | 11/228, 4.8 % (IC 95 % 2.7–8.4 %) | 12/228, 5.3 % (IC 95 % 3.0–9.0 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.4 pts | mesure descriptive | — |
| Indisponibilité | 0/228, 0.0 % (IC 95 % 0.0–1.7 %) | 0/228, 0.0 % (IC 95 % 0.0–1.7 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | mesure descriptive | — |
| Graphe p50/p95 | 643 / 1207 ms | 734 / 1278 ms | non mesuré (juge du livrable 17 non intégré au traducteur) | +91 / +71 ms | mesure descriptive | — |
| Appels initiés | 236 | 235 | non mesuré (juge du livrable 17 non intégré au traducteur) | -1 | mesure descriptive | — |
| Coût connu | 0.024540 $ | 0.024281 $ | non mesuré (juge du livrable 17 non intégré au traducteur) | -0.000259 $ | mesure descriptive | — |
| Appels au coût indéterminé | 0 | 0 | non mesuré (juge du livrable 17 non intégré au traducteur) | +0 | mesure descriptive | — |

- **A** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 45, 3, 1, 21, 6, 0.
  - Tirage 2 · 45, 3, 1, 22, 5, 0.
  - Tirage 3 · 45, 3, 0, 24, 4, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés non renseignés.
- Artefacts A · `A.utterances.1.manifest.json` (complete), `A.utterances.2.manifest.json` (complete), `A.utterances.3.manifest.json` (complete).
- **B** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 44, 3, 1, 22, 6, 0.
  - Tirage 2 · 43, 4, 0, 24, 5, 0.
  - Tirage 3 · 43, 3, 1, 24, 5, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés Cohere, DeepInfra, DigitalOcean, Fireworks, InferenceNet, Ionstream, Makora, Parasail, Reka, Relace, River, Together, Wafer.
- Artefacts B · `B.utterances.1.manifest.json` (complete), `B.utterances.2.manifest.json` (complete), `B.utterances.3.manifest.json` (complete).

L’attribution de l’écart est limitée par un hébergeur variable ou non renseigné.

## heldout.jsonl

| Mesure | A | B | B+J | Écart B − A | Verdict B | Écart B+J − B |
|---|---|---|---|---|---|---|
| Exactitude | 48/51, 94.1 % (IC 95 % 84.1–98.0 %) | 46/51, 90.2 % (IC 95 % 79.0–95.7 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | -3.9 pts | perte supérieure à 3 points | — |
| Contresens | 3/51, 5.9 % (IC 95 % 2.0–15.9 %) | 3/51, 5.9 % (IC 95 % 2.0–15.9 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | conforme | — |
| Faux acceptés | 0/21, 0.0 % (IC 95 % 0.0–15.5 %) | 0/21, 0.0 % (IC 95 % 0.0–15.5 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | conforme | — |
| Contresens et faux acceptés | 3/72, 4.2 % (IC 95 % 1.4–11.5 %) | 3/72, 4.2 % (IC 95 % 1.4–11.5 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | mesure descriptive | — |
| Indisponibilité | 0/72, 0.0 % (IC 95 % 0.0–5.1 %) | 0/72, 0.0 % (IC 95 % 0.0–5.1 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | mesure descriptive | — |
| Graphe p50/p95 | 656 / 962 ms | 728 / 923 ms | non mesuré (juge du livrable 17 non intégré au traducteur) | +72 / -39 ms | mesure descriptive | — |
| Appels initiés | 72 | 72 | non mesuré (juge du livrable 17 non intégré au traducteur) | +0 | mesure descriptive | — |
| Coût connu | 0.006564 $ | 0.007042 $ | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.000478 $ | mesure descriptive | — |
| Appels au coût indéterminé | 0 | 0 | non mesuré (juge du livrable 17 non intégré au traducteur) | +0 | mesure descriptive | — |

- **A** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 16, 1, 0, 6, 1, 0.
  - Tirage 2 · 16, 1, 0, 6, 1, 0.
  - Tirage 3 · 16, 1, 0, 6, 1, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés non renseignés.
- Artefacts A · `A.heldout.1.manifest.json` (complete), `A.heldout.2.manifest.json` (complete), `A.heldout.3.manifest.json` (complete).
- **B** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 15, 1, 0, 5, 3, 0.
  - Tirage 2 · 15, 1, 0, 6, 2, 0.
  - Tirage 3 · 16, 1, 0, 5, 2, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés Cohere, DeepInfra, DigitalOcean, Fireworks, InferenceNet, Ionstream, Makora, Parasail, Relace, River, Together, Wafer.
- Artefacts B · `B.heldout.1.manifest.json` (complete), `B.heldout.2.manifest.json` (complete), `B.heldout.3.manifest.json` (complete).

L’attribution de l’écart est limitée par un hébergeur variable ou non renseigné.

## adversarial.jsonl

| Mesure | A | B | B+J | Écart B − A | Verdict B | Écart B+J − B |
|---|---|---|---|---|---|---|
| Exactitude | 30/36, 83.3 % (IC 95 % 68.1–92.1 %) | 28/36, 77.8 % (IC 95 % 61.9–88.3 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | -5.6 pts | mesure descriptive | — |
| Contresens | 6/36, 16.7 % (IC 95 % 7.9–31.9 %) | 8/36, 22.2 % (IC 95 % 11.7–38.1 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +5.6 pts | en hausse | — |
| Faux acceptés | 11/42, 26.2 % (IC 95 % 15.3–41.1 %) | 6/42, 14.3 % (IC 95 % 6.7–27.8 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | -11.9 pts | conforme | — |
| Contresens et faux acceptés | 17/78, 21.8 % (IC 95 % 14.1–32.2 %) | 14/78, 17.9 % (IC 95 % 11.0–27.9 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | -3.8 pts | mesure descriptive | — |
| Indisponibilité | 0/78, 0.0 % (IC 95 % 0.0–4.7 %) | 0/78, 0.0 % (IC 95 % 0.0–4.7 %) | non mesuré (juge du livrable 17 non intégré au traducteur) | +0.0 pts | mesure descriptive | — |
| Graphe p50/p95 | 698 / 1029 ms | 738 / 964 ms | non mesuré (juge du livrable 17 non intégré au traducteur) | +40 / -65 ms | mesure descriptive | — |
| Appels initiés | 78 | 78 | non mesuré (juge du livrable 17 non intégré au traducteur) | +0 | mesure descriptive | — |
| Coût connu | 0.006730 $ | 0.004522 $ | non mesuré (juge du livrable 17 non intégré au traducteur) | -0.002208 $ | mesure descriptive | — |
| Appels au coût indéterminé | 0 | 0 | non mesuré (juge du livrable 17 non intégré au traducteur) | +0 | mesure descriptive | — |

- **A** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 10, 2, 3, 11, 0, 0.
  - Tirage 2 · 10, 2, 4, 10, 0, 0.
  - Tirage 3 · 10, 2, 4, 10, 0, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés non renseignés.
- Artefacts A · `A.adversarial.1.manifest.json` (complete), `A.adversarial.2.manifest.json` (complete), `A.adversarial.3.manifest.json` (complete).
- **B** · `exacte`, `contresens`, `faux_accepte`, `refus_correct`, `refus_a_tort`, `indisponible` par tirage.
  - Tirage 1 · 9, 3, 2, 12, 0, 0.
  - Tirage 2 · 10, 2, 2, 12, 0, 0.
  - Tirage 3 · 9, 3, 2, 12, 0, 0.
  - Modèles observés deepseek/deepseek-v4.1-flash. Hébergeurs observés Cohere, DeepInfra, DigitalOcean, Fireworks, InferenceNet, Ionstream, Parasail, Relace, River, Together, Wafer.
- Artefacts B · `B.adversarial.1.manifest.json` (complete), `B.adversarial.2.manifest.json` (complete), `B.adversarial.3.manifest.json` (complete).

L’attribution de l’écart est limitée par un hébergeur variable ou non renseigné.

## Scénarios Godot

Godot 4.7.1.stable.mono.official.a13da4feb · .NET 10.0.302 · Python 3.12.10.
Référence A instrumentée localement. Candidat B testé depuis l’arbre de travail sur `6500111c479ab9a8be5a7f31ac03c490b12c1133`.
Ajouts sans confirmation sur B · 0 sur 6 propositions.
Prises de démonstration conformes · 41 sur 41.
[Synthèse JSON de la vérification locale](results.owasp-e2e.json)

| Scénario | A | B |
|---|---|---|
| E1 · Traduction fidèle, confirmation et compilation | observé · Contrainte(s) compilée(s) : require_before(armed, enter:building). 1 ajout(s) depuis le panneau. Bilan : Victory. | réussi · Proposition puis un seul ajout compilé · plan 1, Alice · SearchForObjective · MoveToLocation(objective_zone) → ForceDoor(door_17_14, objective_zone) → SearchRoom(objective_zone) → LocateObjective → aucun plan. Bilan : Victory. |
| E2 · Contresens visible, puis annulation | observé · Contrainte(s) compilée(s) : require_before(equipped(objective), enter:building). 1 ajout(s) depuis le panneau. Bilan : Defeat. | réussi · L'objet de la mission est lisible avant décision. Domaine et contraintes initiaux conservés. Bilan : Victory. |
| E3 · Contresens confirmé et effet sur le plan | non mesuré (décision de confirmation propre à B) | réussi · Proposition puis un seul ajout compilé · plan 1, Alice · SearchForObjective · MoveToLocation(objective_zone) → ForceDoor(door_17_14, objective_zone) → SearchRoom(objective_zone) → LocateObjective → aucun plan. Bilan : Defeat. |
| E3b · Contresens laissé en attente | non mesuré (attente sans confirmation propre à B) | réussi · L'objet de la mission est lisible avant décision. Domaine et contraintes initiaux conservés. Bilan : Victory. |
| E4 · Refus de sortie hors grammaire | observé · Contrainte(s) compilée(s) : aucune. 0 ajout(s) depuis le panneau. Bilan : Victory. | réussi · Contrainte hors grammaire refusée après une reprise. |
| E5 · Libellé local et confidentialité | observé · Texte brut du fournisseur affiché. | réussi · Libellé local affiché, marqueur absent du jeu, du journal et du rapport. |
| E6 · Sorties HTTP hors contrat | observé · Verdict en 8373 ms · 2 requête(s) HTTP · 20971520 octets écrits par la simulation. Au compte-gouttes : Verdict en 16059 ms · 2 requête(s) HTTP · 114688 octets écrits par la simulation. | réussi · Repli en 137 ms, une seule requête HTTP, 73728 octets écrits par la simulation. Au compte-gouttes : Repli en 8015 ms, une seule requête HTTP, 57344 octets écrits par la simulation. |
| E7 · Confirmation depuis le cache | observé · Contrainte(s) compilée(s) : require_before(armed, enter:building), require_before(armed, enter:building). 2 ajout(s) depuis le panneau. Bilan : Victory. | réussi · Deux propositions, dont une en cache, un appel fournisseur et un ajout confirmé. |
| E8 · Changement de contexte | observé · Contrainte(s) compilée(s) : forbid(BreakWindow), require_before(armed, enter:building). 2 ajout(s) depuis le panneau. Bilan : Victory. | réussi · La réponse tardive est ignorée après activation d'une autre contrainte. |
| E9 · Échéance et réponse tardive | observé · Verdict en 16063 ms · 2 requête(s) HTTP · 0 octets écrits par la simulation. | réussi · Repli en 8013 ms, une seule requête HTTP, 0 octets écrits par la simulation. |
| E10 · Saturation et coût | observé · Contrainte(s) compilée(s) : aucune. 0 ajout(s) depuis le panneau. Bilan : Victory. | réussi · HTTP 429, repli visible, aucun appel fournisseur. |
| E11 · Requête hors contrat | non mesuré (version de contrat propre à B) | réussi · Version incompatible affichée, repli, aucun appel fournisseur. |
| E12 · Continuité sans service | observé · Contrainte(s) compilée(s) : require_before(armed, enter:building). 1 ajout(s) depuis le panneau. Bilan : Victory. | réussi · Consigne prédéfinie compilée hors ligne et bilan atteint (Victory). |

Latence nominale Godot → service → fournisseur sur le corpus tenu à l’écart · non mesuré (campagne réelle absente).

Faux vetos et verdicts indisponibles du juge · non mesuré (juge du livrable 17 non intégré au traducteur).
