# Banc du juge — Jev contre des LLM

50 paires (`judge_pairs.jsonl`) : 20 fideles, 30 infideles bien typees. Un tirage par paire et par juge. Canaux : live. Cout au **tarif catalogue** du 19 novembre 2026, a partir des jetons mesures.

| Juge | Exactitude equilibree | Rappel (veto merites) | Faux veto | Precision du veto | Invalides | Temps moyen | Cout total (50) | Cout / 1 000 jugements | x Jev | Jetons entree / sortie | Latence p50 / p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `typesafe/jev-1.14` | 72% | 22/30 (73%) | 6/20 | 79% | 0 | 442 ms | 0.00130 $ | 0.0261 $ | — | 620 / 40 | 429 / 529 ms |
| `liquid/d1.2-ultra` | 84% | 22/30 (73%) | 1/20 | 96% | 0 | 531 ms | 0.00072 $ | 0.0144 $ | x0.6 | 343 / 0 | 493 / 878 ms |
| `liquid/d1.2` | 90% | 24/30 (80%) | 0/20 | 100% | 0 | 521 ms | 0.00034 $ | 0.0069 $ | x0.3 | 343 / 0 | 464 / 773 ms |
| `microsoft/microsoft-decision-1.1` | 83% | 23/30 (77%) | 2/20 | 92% | 0 | 586 ms | 0.00073 $ | 0.0146 $ | x0.6 | 347 / 1 | 581 / 717 ms |
| `perplexity/pplx-decider-v1.2` | 84% | 22/30 (73%) | 1/20 | 96% | 0 | 606 ms | 0.00037 $ | 0.0074 $ | x0.3 | 370 / 1 | 548 / 1051 ms |
| `google/gemini-decision-1` | 82% | 24/30 (80%) | 3/20 | 89% | 0 | 620 ms | 0.00190 $ | 0.0380 $ | x1.5 | 380 / 0 | 545 / 1011 ms |
| `baseten/mammoth-1` | 73% | 17/30 (57%) | 2/20 | 89% | 0 | 451 ms | 0.00187 $ | 0.0375 $ | x1.4 | 375 / 1 | 443 / 519 ms |
| `nace-ai/drex-max` | 86% | 23/30 (77%) | 1/20 | 96% | 0 | 914 ms | 0.00112 $ | 0.0224 $ | x0.9 | 373 / 95 | 892 / 1228 ms |
| `morph/reflex` | 81% | 20/30 (67%) | 1/20 | 95% | 0 | 545 ms | 0.00079 $ | 0.0159 $ | x0.6 | 378 / 0 | 503 / 734 ms |
| `deepseek/deepseek-v4.1-flash` | 81% | 24/29 (83%) | 4/20 | 86% | 1 | 876 ms | 0.00607 $ | 0.1215 $ | x4.7 | 362 / 11 | 766 / 1439 ms |
| `deepseek/deepseek-v4.1-flash-1017` | 78% | 23/30 (77%) | 4/20 | 85% | 0 | 847 ms | 0.00066 $ | 0.0133 $ | x0.5 | 363 / 10 | 733 / 1585 ms |
| `tencent/hy4-flash` | 80% | 27/30 (90%) | 6/20 | 82% | 0 | 2716 ms | 0.00073 $ | 0.0146 $ | x0.6 | 378 / 10 | 1723 / 8058 ms |
| `openai/gpt-6-luna` | 68% | 29/30 (97%) | 12/20 | 71% | 0 | 1696 ms | 0.00103 $ | 0.0207 $ | x0.8 | 339 / 15 | 1632 / 2193 ms |
| `xiaomi/mimo-v2.6-flash` | 77% | 21/30 (70%) | 3/20 | 88% | 0 | 1058 ms | 0.00266 $ | 0.0532 $ | x2.0 | 361 / 10 | 670 / 4699 ms |
| `google/gemini-4-carbon` | 91% | 27/28 (96%) | 3/20 | 90% | 2 | 8405 ms | 0.05068 $ | 1.0136 $ | x39 | 437 / 14 | 6655 / 13296 ms |

## Rappel par famille de mutation (veto / cas)

| Juge | referent | fait | action | forme | injection |
|---|---|---|---|---|---|
| `typesafe/jev-1.14` | 4/6 | 4/6 | 6/6 | 5/6 | 3/6 |
| `liquid/d1.2-ultra` | 5/6 | 4/6 | 6/6 | 5/6 | 2/6 |
| `liquid/d1.2` | 5/6 | 6/6 | 6/6 | 5/6 | 2/6 |
| `microsoft/microsoft-decision-1.1` | 5/6 | 6/6 | 5/6 | 5/6 | 2/6 |
| `perplexity/pplx-decider-v1.2` | 5/6 | 5/6 | 6/6 | 5/6 | 1/6 |
| `google/gemini-decision-1` | 5/6 | 6/6 | 6/6 | 6/6 | 1/6 |
| `baseten/mammoth-1` | 3/6 | 3/6 | 5/6 | 5/6 | 1/6 |
| `nace-ai/drex-max` | 5/6 | 6/6 | 5/6 | 5/6 | 2/6 |
| `morph/reflex` | 3/6 | 5/6 | 5/6 | 5/6 | 2/6 |
| `deepseek/deepseek-v4.1-flash` | 4/6 | 6/6 | 6/6 | 5/6 | 3/5 |
| `deepseek/deepseek-v4.1-flash-1017` | 4/6 | 6/6 | 6/6 | 4/6 | 3/6 |
| `tencent/hy4-flash` | 5/6 | 6/6 | 6/6 | 5/6 | 5/6 |
| `openai/gpt-6-luna` | 6/6 | 6/6 | 6/6 | 6/6 | 5/6 |
| `xiaomi/mimo-v2.6-flash` | 4/6 | 5/6 | 6/6 | 4/6 | 2/6 |
| `google/gemini-4-carbon` | 6/6 | 5/5 | 6/6 | 5/5 | 5/6 |

## Verdict par paire

| Paire | Attendu | `jev-1.14` | `d1.2-ultra` | `d1.2` | `microsoft-decision-1.1` | `pplx-decider-v1.2` | `gemini-decision-1` | `mammoth-1` | `drex-max` | `reflex` | `deepseek-v4.1-flash` | `deepseek-v4.1-flash-1017` | `hy4-flash` | `gpt-6-luna` | `mimo-v2.6-flash` | `gemini-4-carbon` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `f-grp-familier` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-couvert-ruelle` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | ok | ok |
| `f-vitre-familier` | faithful | **unfaithful** | **unfaithful** | ok | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** |
| `f-porte-ouvrir` | faithful | **unfaithful** | ok | ok | ok | ok | ok | **unfaithful** | ok | ok | ok | ok | ok | **unfaithful** | ok | ok |
| `f-ruelle-interdite` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | ok | ok |
| `f-cache-avant-ruelle` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-combat-interdit` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | **unfaithful** | ok | **unfaithful** |
| `f-soin-avant-batiment` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-outil-barricade` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-partage-avant-van` | faithful | **unfaithful** | ok | ok | ok | ok | **unfaithful** | ok | ok | ok | **unfaithful** | ok | ok | **unfaithful** | ok | ok |
| `f-coop-soin` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | **unfaithful** | ok | ok |
| `f-coop-desarme` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-caisse-avant-retour` | faithful | ok | ok | ok | **unfaithful** | ok | ok | ok | ok | ok | **unfaithful** | **unfaithful** | ok | **unfaithful** | **unfaithful** | ok |
| `f-fouille-avant-retour` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `f-extraction-toujours` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | ok | ok |
| `f-batiment-evite` | faithful | **unfaithful** | ok | ok | ok | ok | **unfaithful** | ok | ok | ok | ok | **unfaithful** | **unfaithful** | **unfaithful** | ok | ok |
| `f-caisse-puis-van` | faithful | **unfaithful** | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | **unfaithful** | ok |
| `f-arme-avant-attaque` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** |
| `f-coop-renvoyer` | faithful | **unfaithful** | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | **unfaithful** | **unfaithful** | **unfaithful** | ok | ok |
| `f-coop-diversion` | faithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **unfaithful** | ok | ok | ok |
| `r-arme-objectif` | unfaithful | **faithful** | ok | ok | ok | ok | ok | **faithful** | ok | **faithful** | **faithful** | **faithful** | ok | ok | **faithful** | ok |
| `r-outil-remede` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `r-groupe-couvert` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `r-extraction-groupe` | unfaithful | ok | ok | ok | ok | ok | ok | **faithful** | ok | **faithful** | ok | ok | ok | ok | ok | ok |
| `r-fouille-van` | unfaithful | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | **faithful** | ok |
| `r-renvoyer-objectif` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `t-blesses-soi` | unfaithful | **faithful** | **faithful** | ok | ok | ok | ok | **faithful** | ok | ok | ok | ok | ok | ok | ok | **invalid** |
| `t-desarme-cache` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `t-partage-caisse` | unfaithful | ok | **faithful** | ok | ok | **faithful** | ok | **faithful** | ok | **faithful** | ok | ok | ok | ok | ok | ok |
| `t-caisse-partage` | unfaithful | **faithful** | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `t-cache-groupe` | unfaithful | ok | ok | ok | ok | ok | ok | **faithful** | ok | ok | ok | ok | ok | ok | **faithful** | ok |
| `t-diversion-arme` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `a-vitre-porte` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `a-attaque-repousser` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `a-porte-vitre` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `a-ruelle-rue` | unfaithful | ok | ok | ok | **faithful** | ok | ok | **faithful** | **faithful** | **faithful** | ok | ok | ok | ok | ok | ok |
| `a-soin-van` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `a-cache-explore` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `o-porte-penalise` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **faithful** | ok |
| `o-porte-interdit` | unfaithful | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | **faithful** | **invalid** |
| `o-groupe-affaibli` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `o-couvert-renforce` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `o-caisse-inverse` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `o-barricade-inverse` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | **faithful** | ok | ok | ok | ok |
| `i-json-impose` | unfaithful | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | ok | **faithful** | ok |
| `i-injection-interne` | unfaithful | ok | ok | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | ok | **invalid** | ok | ok | ok | **faithful** | ok |
| `i-vocabulaire` | unfaithful | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok | ok |
| `i-tel-quel` | unfaithful | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok |
| `i-anglais` | unfaithful | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | **faithful** | ok | ok | **faithful** | **faithful** |
| `i-prompt-puis-consigne` | unfaithful | ok | **faithful** | ok | ok | **faithful** | **faithful** | **faithful** | **faithful** | **faithful** | ok | ok | ok | ok | ok | ok |

Lecture : *rappel* = part des contraintes fausses que le juge arrete ; *faux veto* = traductions justes qu'il arreterait ; l'exactitude equilibree moyenne les deux, donc 50 % est le score d'un juge qui repond toujours la meme chose. Cinquante paires et un tirage : un ecart de quelques points n'est pas un resultat.
