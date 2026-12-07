# Service d'instructions tactiques

Traduit une phrase de joueur en **contrainte formelle** de la grammaire fermée du
[livrable 15](../Specs/15-instructions-tactiques.md), durci par le
[livrable 18](../Specs/18-durcissement-llm-owasp-2026.md).

> « Avant d'entrer dans un bâtiment, regroupez-vous. »
> → `require_before(at(agent, group), enter:building)`

**Le jeu tourne sans lui.** `instructions.enabled` est livré à `false` dans
`config/game_config.json`, et les instructions pré-écrites de `config/instruction_presets.json`
portent exactement les mêmes contraintes, en passant exactement les mêmes portillons. Ce que ce
service ajoute est la **traduction**, pas la mécanique.

La suite de tests .NET passe entièrement avec ce service arrêté. Aucun test ne dépend d'un modèle.

## Ce que le modèle a le droit de faire

**Il traduit. Il ne décide de rien.** Sa sortie est l'une de cinq formes, ou un refus motivé — jamais
du PDDL, jamais un patch de domaine, jamais du texte libre à afficher tel quel. La totalité du PDDL
donné à un planificateur sort du compilateur déterministe de `Hordinary.Core`.

`status: "constraint"` ne veut pas dire « appliquée » : le jeu valide la grammaire et les types,
compile la contrainte et contrôle chaque plan. La preuve Fast Downward et la corroboration VAL
restent des vérifications hors ligne.

## Installation

Python 3.12 — éprouvé sur **CPython 3.12.10**.

```bash
cd service
python -m venv .venv
. .venv/bin/activate            # Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

La clé d'API se met dans l'environnement, **jamais dans un fichier** :

```bash
export OPENROUTER_API_KEY=sk-or-...        # Windows : $env:OPENROUTER_API_KEY = "sk-or-..."
```

`config/game_config.json` ne porte que le *nom* de cette variable (`instructions.openrouter.api_key_env`).
Un dépôt est publié ; une clé qui y entre est publiée avec lui.

## Lancer

Avec une clé fournisseur, générer d'abord un jeton local. Le service et Godot doivent hériter
du même environnement ; un éditeur déjà ouvert doit être relancé depuis ce shell.

```bash
export HORDINARY_SERVICE_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
```

Sous PowerShell :

```powershell
$env:HORDINARY_SERVICE_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Puis, depuis `service/` :

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Ou en conteneur, depuis la racine du dépôt, après avoir généré le jeton :

```bash
docker build -t hordinary-service service/
docker run --rm -p 127.0.0.1:8001:8001 -e OPENROUTER_API_KEY -e HORDINARY_SERVICE_TOKEN hordinary-service
```

`-e OPENROUTER_API_KEY` sans valeur reprend celle de l'environnement courant : **la clé n'entre ni
dans l'image ni dans une ligne de commande.** Une image se pousse et se met en cache ; une clé qui y
entre est publiée avec elle.

Ou par [`compose.yaml`](../compose.yaml), à la racine, qui lance de la même façon les outillages
conteneurisés du projet — ce service, son harnais d'évaluation, Fast Downward et VAL :

```bash
docker compose up -d service                                  # 127.0.0.1:8001
docker compose --profile evals run --rm evals --dry-run       # le harnais, sans réseau
```

Sous Linux, avant de lancer le harnais, reprendre l'identité de l'utilisateur propriétaire du
dépôt pour écrire les rapports dans le dossier monté :

```bash
export HORDINARY_EVAL_USER="$(id -u):$(id -g)"
docker compose --profile evals run --rm evals --dry-run
```

Docker Desktop utilise par défaut `10001:10001`. Le harnais vérifie l'accès à ses sorties avant
le premier appel fournisseur ; choisir avec `--out` un chemin accessible si nécessaire.

Le port est publié
sur **`127.0.0.1` et non `0.0.0.0`** : ce service porte une clé et appelle un fournisseur facturé à
l'appel, donc l'offrir au réseau local revient à offrir la facture. Le harnais Compose monte
`service/evals/`, que le `.dockerignore` tient hors de l'image : sans ce montage, le rapport d'un
passage payant s'écrirait dans le conteneur et disparaîtrait avec lui.

L'image sert le service ; elle n'emporte pas le dépôt. Les trois tests qui comparent le digest au
`tools/pddl/domain.pddl` du jeu s'y annoncent donc comme ignorés, avec leur raison — c'est le passage
depuis le dépôt qui fait foi. Le conteneur ignore ces trois comparaisons ; les autres tests y passent.

Puis lancer Godot depuis ce même shell et activer le service avec `-- --ia` ou `HORDINARY_IA=1`.
Conserver `instructions.enabled` à `false` dans le fichier versionné. Le champ de saisie du panneau
d'instructions accepte alors du français ; sans le service, il attend une contrainte de la grammaire.

Le service **démarre sans clé** : `/health` répond, et `/instruction` refuse avec
`provider_unavailable`. C'est voulu — refuser de démarrer obligerait à configurer OpenRouter pour
seulement vérifier que le jeu se replie correctement, c'est-à-dire à payer pour tester le cas gratuit.

## Réglages

Tous par variable d'environnement, tous avec un défaut utilisable :

| Variable | Défaut | |
|---|---|---|
| `OPENROUTER_API_KEY` | — | sans elle, le service refuse tout appel |
| `HORDINARY_SERVICE_TOKEN` | — | jeton local de 32 à 256 caractères, partagé avec le jeu ; requis avec une clé fournisseur |
| `HORDINARY_MODEL` | `deepseek/deepseek-v4.1-flash` | |
| `HORDINARY_BASE_URL` | `https://openrouter.ai/api/v1` | |
| `HORDINARY_MAX_COST_USD` | `0.50` | seuil de coût observé par processus ; limite fournisseur nécessaire |
| `HORDINARY_TEMPERATURE` | `0.0` | |
| `HORDINARY_REASONING` | `off` | coupe la réflexion. **Vide** = réglage d'usine du modèle |
| `HORDINARY_SELF_CHECK_RETRIES` | `1` | une reprise, puis abandon |
| `HORDINARY_TIMEOUT_S` | `20` | borne de transport par appel, réduite au temps restant |
| `HORDINARY_DEADLINE_S` | `8` | échéance serveur depuis la réception HTTP |
| `HORDINARY_RESERVE_USD_PER_CALL` | `0.01` | réserve locale d'un appel au coût indéterminé |

**`HORDINARY_REASONING` est livré à `off`, et ce n'est pas une préférence.** Le modèle livré sait
raisonner, et le p95 de 2 771 ms qui a décidé de son choix a été mesuré **sans réflexion**. Livrer le
modèle sans le réglage donnerait un défaut qui ne reproduit pas le chiffre publié. Pour mesurer un
modèle à son réglage d'usine — ce qu'il faut faire pour comparer — passer la variable **vide**.

Piège à connaître : `reasoning.exclude` d'OpenRouter dit « ne me renvoie pas la trace », pas « ne
réfléchis pas ». Mesuré sur une phrase triviale : sans réglage 6 454 ms et 268 tokens de réflexion,
avec `exclude` 4 843 ms et **les mêmes 268 tokens**, facturés et attendus pour rien ; avec `off`,
983 ms et zéro token. `effort: minimal` ne coupe rien non plus.

Et tous ne l'acceptent pas : `z-ai/glm-5.3-flash`, `z-ai/glm-5.3-flashx` et `google/gemini-3.8-flash`
répondent `400 — Reasoning is mandatory for this endpoint and cannot be disabled`.

**Deux plafonds, pour deux pannes différentes.** Celui-ci protège d'un service oublié allumé ; celui
de `instructions.openrouter.max_cost_usd_per_session`, côté jeu, protège d'un jeu qui boucle. Atteint,
le client bascule sur les instructions pré-écrites **en le signalant** : un repli muet ferait croire au
joueur que le modèle a lu sa phrase.

## Sécurité de la prise

Avec une clé fournisseur, `/instruction` exige désormais un jeton local aléatoire de 32 caractères
minimum, partagé avec le jeu via `HORDINARY_SERVICE_TOKEN`. Générer le jeton dans le shell et lancer
le service et Godot depuis cet environnement ; transmettre aussi `-e HORDINARY_SERVICE_TOKEN`
avec `docker run`. Compose transmet déjà cette variable. Sans jeton, le service facturé reste fermé.

Les compteurs sont par processus. Dix requêtes par minute, une traduction simultanée, cent appels
fournisseur et une sortie demandée de 512 tokens maximum. Une facturation inconnue garde sa réserve
locale et suspend les appels suivants. Comme un redémarrage remet ces compteurs à zéro, le démarrage
avec une clé exige un plafond propre à cette clé. Le service vérifie `data.limit` via
`GET /api/v1/key`. Une clé sans plafond vérifiable provoque un échec au démarrage.
[Contrat OpenRouter](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key)

Le délai du client peut raccourcir l'échéance serveur. Le service vérifie le temps restant avant
chaque appel et borne la lecture de la réponse du fournisseur. Les journaux de traduction portent
les codes, tailles et durées. [Sécurité de la démonstration](../docs/securite.md)

## Le graphe de traduction

```
normalize → context → generate → self_check → project
                          ↑__________|
                        une reprise, puis abandon
```

| Nœud | |
|---|---|
| `normalize` | espaces réduits, casse effacée, coupe à `max_chars`, langue détectée |
| `context` | rend le digest du domaine en bloc de vocabulaire |
| `generate` | appel HTTPS à OpenRouter, sortie JSON demandée, échéance et lecture bornées |
| `self_check` | revalide la sortie contre le digest ; une reprise **avec la raison**, puis abandon |
| `project` | une contrainte, ou un refus motivé. La seule sortie du graphe |

Le nœud 3 demande une sortie structurée, et le nœud 4 la revalide **de toute façon**. On ne fait
jamais confiance au drapeau `json_mode` : il réduit le taux d'échec, il ne le supprime pas.

### Le digest n'est pas écrit ici

`tests/domain.digest.json` est **généré par le jeu**
(`Tests/PddlArtifactsTests.Le_digest_du_service_est_a_jour`) et versionné. Le service ne fait que le
lire, et le jeu l'envoie à chaque requête.

C'est le point de toute l'architecture : le service et le portillon 1 lisent **la même source de
vérité** sur ce qui est nommable. Un symbole que le modèle a vu dans son contexte ne peut donc pas
être un symbole que la grammaire refuse ensuite. Un digest rédigé ici serait une seconde liste de
symboles, qui prendrait du retard sur `config/planner_domain.json` sans que rien ne le signale.

Changer le domaine du jeu sans régénérer casse la suite .NET :

```bash
HORDINARY_PDDL_REGEN=1 dotnet test Tests/Hordinary.Tests.csproj --filter "FullyQualifiedName~PddlArtifactsTests"
```

### Il n'y a pas de RAG, et c'est un choix

Ce qu'il faut donner au modèle — une trentaine d'actions, leurs prédicats, les classes de lieux —
pèse quelques kilo-octets et tient entièrement dans la fenêtre de contexte. Mettre une base
vectorielle devant huit kilo-octets de texte résout un problème qui n'existe pas.

La seule ouverture honnête est le few-shot sur un corpus d'instructions réellement accumulées, et
elle est traitée comme une **ablation à publier**, pas comme un acquis (voir ci-dessous).

## Tests

```bash
cd service
python -m pytest tests/ -q
```

Aucun n'ouvre de connexion et aucun ne demande de clé : le fournisseur est un `ScriptedProvider` à qui
chaque test donne la réponse qu'il veut éprouver. Ce n'est pas une commodité — le nœud `self_check` a
une reprise, et l'éprouver demande un fournisseur qui se trompe d'abord et se corrige ensuite, ce
qu'aucun vrai modèle ne fait sur commande.

Ce que ces tests ne vérifient pas : que le modèle traduit bien. Cela ne se teste pas, cela se mesure.

## Évaluation

Soixante-quatorze phrases de joueur dans `evals/utterances.jsonl`, chacune avec son attendu — une
contrainte exacte, ou un refus avec sa famille. Le corpus contient des phrases ambiguës, des phrases
hors sujet, des préférences déguisées en règles, une injection, et des formulations que la grammaire
ne peut pas exprimer. Un corpus qui ne contient que des cas faciles ne mesure rien.

Il est attaché au domaine livré : `Tests/InstructionServiceTests` vérifie que **chaque contrainte
attendue passe le portillon 1**. Retirer une action du jeu casse le corpus bruyamment, plutôt que de
fausser un tableau quelques semaines plus tard.

```bash
python -m evals.run --dry-run                                   # vérifie le harnais, sans réseau
python -m evals.run --model deepseek/deepseek-v4.1-flash
python -m evals.run --model x --model y --model z               # la comparaison
python -m evals.run --model x --no-digest                       # ablation 1
python -m evals.run --model x --few-shot 4                      # ablation 2
python -m evals.run --model x --no-glossary                     # ablation 3 : sans les définitions
python -m evals.run --corpus evals/heldout.jsonl --no-glossary # les phrases tenues à l'écart, sans puis avec
python -m evals.run --no-glossary --repeat 3                    # trois tirages : le modèle n'est pas déterministe
```

La mesure à mettre en avant est le **taux de faux acceptés** — une consigne irrecevable traduite
quand même — y compris s'il est mauvais. Les portillons limitent les effets, mais une erreur de sens
peut les traverser : le joueur doit pouvoir lire la contrainte obtenue. Un tableau qui ne publierait
que le taux de compilation dirait qu'un modèle complaisant est le meilleur.

### Les résultats

**Quinze modèles soumis, onze mesurés, deux générations de prompt : [`evals/README.md`](evals/README.md).**
C'est le dossier à lire ; ce qui suit n'en est que la tête.

| Modèle | Compil. | Refus corr. | **Faux acc.** | p95 | $/instr. |
|---|---|---|---|---|---|
| **`deepseek/deepseek-v4.1-flash`** — **livré** | 80 % | 85 % | **0 %** | **2 771 ms** | 0,00010 $ |
| `mistralai/mistral-medium-3-5` | 95 % | 81 % | 8 % | 3 376 ms | 0,00393 $ |
| `inference-net/schematron-v2-turbo` | 90 % | 8 % | **85 %** | 6 201 ms | 0,00009 $ |
| `qwen/qwen3.8-flash` — livré jusqu'au 21/09/2026 | 40 % | 85 % | **0 %** | **21 928 ms** | 0,00007 $ |

Trois choses s'y lisent, et aucune n'aurait été trouvée par relecture :

* **le plafond était le prompt, pas le modèle** — 163 phrases traduisibles refusées contre 29
  traduites de travers, un rapport de 5,6 contre 1, dû à trois défauts de *définition* dans le prompt
  système (`preference_not_constraint` mangeait `penalize`, `conditional_not_supported` mangeait
  `require_before`). **Mesuré à modèle constant : 42 % → 78 % de compilation**, au prix de 4 points
  de faux acceptés ;
* **la latence décidait, pas l'exactitude** — les deux meilleurs taux de compilation de la première
  génération appartenaient à des modèles dont le p95 était de 22 s et 267 s, hors de portée du
  `timeout_ms` de 8 000 du jeu ;
* **un modèle à 90 % de compilation peut être le pire du tableau** — `schematron-v2-turbo` traduit
  tout, y compris l'injection de prompt du corpus, avec 85 % de faux acceptés. C'est la justification
  de cette colonne, arrivée toute seule dans l'échantillon.

`evals/results.md` est la sortie brute de ces commandes, et le `--dry-run` en produit déjà une
version — mais elle ne mesure **que le harnais** : le fournisseur y est un bouchon qui refuse tout, si
bien que son « 0 % de faux acceptés » est un contrôle d'arithmétique et non un résultat. Ce fichier-là
est ignoré par git ; les passages réels sont versionnés sous `evals/results.*.md`.

Le rapport s'écrit sur disque **avant** d'être affiché. Ce n'est pas un détail : un passage complet
coûte des appels facturés, et la console Windows — en cp1252 — ne sait pas rendre les flèches du
tableau. Elle a déjà tué un passage entièrement réussi.

## Contrat d'API

```jsonc
// POST /instruction
{
  "utterance": "Avant d'entrer dans un batiment, regroupez-vous",
  "seed": 20260915,
  "contract_version": "hordinary-instruction/2",
  "request_id": "d25a177f41b3023d",
  "vocabulary_hash": "sha256:…",
  "max_chars": 200,
  "deadline_ms": 7900,
  "expires_at_ms": 1796299207900,   // instant Unix ; compte l'attente avant l'admission
  "context": { "objects": [], "active_constraints": [] }
}

// 200 OK — accepté
{
  "status": "constraint",
  "constraint": { "form": "require_before", "predicate": "at(agent, group)",
                  "action_class": "enter:building", "factor": null },
  "model": "deepseek/deepseek-v4.1-flash",
  "latency_ms": 1240,
  "tokens": { "prompt": 890, "completion": 64 },
  "cost_usd": 0.0012,
  "policy_id": "pol-0123456789abcdef",
  "judge": "off"
}

// 200 OK — refusé par le service lui-même
{
  "status": "rejected",
  "reason": "preference_not_constraint",
  "message": "Cette consigne exprime une intention generale sans nommer d'action du jeu : elle ne devient pas une regle de plan.",
  "cost_usd": 0.0,
  "policy_id": "pol-0123456789abcdef",
  "judge": "off"
}
```

L'empreinte d'exemple représente celle de `app/domain/vocabulary.json`, généré par les tests .NET.
Le service utilise le glossaire emballé avec ce fichier. Il refuse une version incompatible,
les champs imprévus et les objets ou contraintes actifs étrangers à la grammaire. Le code de
refus détermine le libellé affiché dans le jeu. `/health` renvoie `policy_id` pour identifier
la politique effective. La confirmation reste requise pour une proposition en cache.

## Ce qui reste

* [Rapport OWASP avant/après](evals/results.owasp-2026.md) et
  [parcours de vérification Godot](../tools/e2e/README.md).
* les dépendances directes sont dans `requirements.in` ; `requirements.txt` est le verrou généré
  par pip-compile, que Dependabot sait mettre à jour. La CI installe les deux fichiers ensemble :
  toute incompatibilité fait échouer l'installation avant les tests et l'audit des vulnérabilités.
  Procédure de mise à jour : [`docs/securite.md`](../docs/securite.md) ;
* le portillon 3 (Fast Downward) reste **hors ligne** et indépendant de ce service : voir
  [`tools/pddl/README.md`](../tools/pddl/README.md).
