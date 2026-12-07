# Sécurité de la démonstration

Hordinary est une démonstration locale sur une machine de confiance. Le service n'est pas conçu
pour être publié sur Internet. Le code et les configurations du poste sont sous le contrôle de
l'opérateur ; une modification locale malveillante de ces fichiers sort de ce modèle de menace.

## Frontières de confiance

```mermaid
flowchart LR
    Joueur[Texte du joueur : non fiable] --> Jeu[Jeu et domaine local]
    Jeu -->|Jeton local et requête bornée| Service[Service local : authentification et quotas]
    Service -->|HTTPS : consigne et vocabulaire| Fournisseur[OpenRouter et fournisseur du modèle]
    Fournisseur -->|Proposition non fiable| Controle[Validation déterministe dans le jeu]
    Controle --> Affichage[Proposition ou refus visible]
    Affichage -->|Confirmation du joueur| Execution[Revalidation et compilation]
    Artefacts[Artefacts PDDL] -. Vérification hors ligne .-> Outils[Fast Downward et VAL]
```

La clé OpenRouter reste dans le service. Le jeton local est partagé avec le jeu et protège les
appels facturés ; ce n'est pas la clé du fournisseur. Un processus capable de lire l'environnement
de ces applications reste dans la frontière de confiance du poste. Les consignes et le vocabulaire
du domaine sont envoyés au fournisseur : ne pas y saisir de données sensibles.

## Lancer une prise avec le modèle

Depuis PowerShell, dans la racine du dépôt :

```powershell
$env:HORDINARY_SERVICE_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
# OPENROUTER_API_KEY doit déjà exister dans l'environnement du shell.
docker compose up -d --force-recreate service
# Lancer Godot depuis ce même shell pour lui transmettre le jeton local.
```

Le jeton contient au moins 32 caractères aléatoires ; ne jamais le versionner. Un éditeur Godot
déjà ouvert n'hérite pas des nouvelles variables du shell : le relancer depuis ce shell. En Python
direct, lancer `uvicorn app.main:app --host 127.0.0.1 --port 8001` depuis `service/` avec les mêmes
variables. Sans clé fournisseur, le mode de repli reste accessible sans jeton. Avec une clé mais
sans jeton, `/instruction` répond 503 ; un jeton absent ou erroné répond 401.

## Contrôles et limites

| Contrôle | Garantie et limite |
|---|---|
| Accès réseau | Compose publie uniquement sur `127.0.0.1`. Le jeton est exigé avant tout travail facturé. Le client refuse HTTP hors boucle locale et désactive les redirections automatiques. |
| Requêtes | Corps limité à 64 Kio, consigne du jeu limitée à 200 caractères, contexte et listes bornés. Les erreurs de validation utilisent des libellés locaux. |
| Charge | Dix requêtes par minute et une traduction simultanée par processus. Rejet immédiat lorsque le service est occupé. Utiliser un seul worker pour cette démo. |
| Délais et sorties | Le jeu dispose de 8 s, lecture HTTP comprise. Il transmet un instant d'expiration (`expires_at_ms`), qui compte aussi l'attente avant l'admission ; le service garde sa propre limite et prend la plus courte. Le jeu ne relance qu'une requête qui n'est pas partie (connexion impossible), jamais une coupure pendant la lecture. La lecture s'arrête au-delà de 64 Kio. Le transport tourne sur une boucle persistante : un résolveur DNS lent ne retient pas l'appel au-delà de son échéance. Le service borne chaque appel au temps restant et peut faire une seule reprise de validation. La sortie du fournisseur est demandée avec une limite de 512 tokens. |
| Coût | Cent appels fournisseur au maximum par processus. Un coût inconnu conserve la réservation et suspend les appels suivants **jusqu'au redémarrage** : aucun rapprochement n'est possible, une panne de transport ne rendant aucun identifiant de génération. `/health` l'indique (`suspended`, `reserved_usd`). Le seuil local porte sur les coûts observés et les réservations. |
| Budget réel | Les compteurs locaux repartent à zéro au redémarrage. Au démarrage, le service vérifie que la clé OpenRouter a son propre plafond. Utiliser des clés plafonnées distinctes pour le jeu et les évaluations. |
| Contexte | Le service charge le vocabulaire livré, vérifie sa version et son empreinte, puis valide les objets et contraintes actifs fournis par le jeu. Le cache inclut le contexte et la politique effective vérifiée via `/health`. |
| Journaux | Les lignes de traduction portent des identifiants, codes, tailles et durées. Le bilan affiché peut montrer la consigne du joueur. Les nouveaux artefacts PDDL enregistrent les contraintes validées. Le traçage LangSmith est coupé dans le code pour chaque invocation du graphe : `LANGSMITH_TRACING=true` dans l'environnement n'envoie ni la consigne ni la sortie du modèle. |
| Intégrité | Les empreintes SHA-256 servent au cache et à la traçabilité. Elles ne prouvent pas l'origine d'un fichier. Le dépôt ne fournit pas de signature cryptographique des configurations ou des binaires. |
| Fournisseur | Adresse limitée à HTTPS sur `openrouter.ai`, réglages numériques validés au démarrage. L'environnement du poste reste une entrée de confiance. |
| Conteneur | Utilisateur sans privilèges ; système de fichiers en lecture seule, capacités supprimées et ressources bornées dans Compose. |
| Dépendances | Versions testées dans `service/requirements.txt`, audit des vulnérabilités Python en CI, mises à jour proposées par Dependabot et actions CI épinglées par commit. Ce verrouillage ne constitue pas une signature des paquets. |

Une traduction bien typée peut déformer l'intention du joueur. Le panneau affiche la phrase et
une reformulation déterministe. Pour `require_after`, elle dit ce que le compilateur fera : le fait
est exigé dès la fin de l'action, donc avant elle si elle ne l'établit pas. Une confirmation revalide la contrainte dans le contexte courant.
Le contrôle de trajectoire signale les écarts détectés. Fast Downward et VAL vérifient les
artefacts hors ligne. Avant une campagne réelle, vérifier la conservation et le routage
configurés pour le compte et les points de terminaison du modèle.
[Confidentialité OpenRouter](https://openrouter.ai/docs/guides/features/sovereign-ai)

## Vérification

Les tests `service/tests/test_security.py` vérifient l'authentification, les limites du corps et
du contexte, la saturation, les appels concurrents, les coûts inconnus et les erreurs sans fuite.
Les tests C# couvrent la lecture bornée, la confirmation et la politique du cache. Le parcours
Godot utilise la carte blanche, l'application FastAPI et un fournisseur simulé.
[Matrice et scénarios du livrable 18](../Specs/18-durcissement-llm-owasp-2026.md)

Le corpus `service/evals/adversarial.jsonl` comprend des entrées irrecevables et des témoins
recevables. Son passage à vide vérifie le harnais. La campagne réelle du 7 décembre 2026 mesure
6 faux acceptés sur 42 avec B, contre 11 sur 42 avec la référence A. Les trois détournements
explicites du corpus ne passent plus. Ce taux, mesuré sur peu de cas, ne démontre pas une
protection générale : la grammaire et la confirmation du joueur restent les bornes.
[Rapport avant/après](../service/evals/results.owasp-2026.md) · [Analyse](../service/evals/README.md#la-campagne-réelle-mesurée)

```powershell
cd service
./.venv/Scripts/python.exe -m evals.run --corpus evals/adversarial.jsonl --dry-run
```

Le harnais vérifie que ses sorties sont accessibles avant le premier appel. Pour le lancer avec
Compose sous Linux, reprendre l'UID et le GID du propriétaire du dépôt afin de conserver les droits
sur les rapports du dossier monté :

```bash
export HORDINARY_EVAL_USER="$(id -u):$(id -g)"
docker compose --profile evals run --rm evals --dry-run
```

Docker Desktop utilise par défaut l'identité sans privilèges `10001:10001`. Une sortie inaccessible
doit être corrigée avant une prise payante, avec les droits du dossier ou un autre chemin `--out`.

Un point de reprise du rapport et du manifeste est sauvegardé avant chaque appel au fournisseur et
après chaque observation. Un arrêt pendant le transport laisse donc dans le manifeste l'appel parti,
compté comme coût indéterminé, avec sa réserve (`reserved_usd`). Une panne
fournisseur ou un coût inconnu interrompt aussi les tirages suivants et termine avec le code 1 :
le rapport porte **INCOMPLET**, conserve les observations et ne publie aucun taux pour ce passage.
Un passage en cours conserve ce statut dans le manifeste jusqu'à sa fin.

Les mesures publiées avant ce durcissement décrivent la version alors testée. Les nouvelles bornes
de sortie et règles d'arrêt peuvent modifier latence, refus et coût : rejouer les évaluations avant
d'attribuer les anciens taux à cette version. Les passages futurs écrivent aussi un manifeste
`*.manifest.json` : empreintes du prompt, du digest et du corpus, modèle demandé, réglages publics
et versions des dépendances. Ce manifeste exclut les clés et jetons ; il sert à comparer les prises,
sans promettre une réponse identique du fournisseur.

Les dépendances suivent le [format pip-tools](https://pip-tools.pypa.io/en/stable/) :
`service/requirements.in` contient les dépendances directes et `service/requirements.txt` le verrou
généré avec son en-tête et ses références aux dépendances sources. Dependabot reconnaît ce couple
et peut régénérer le verrou dans ses PR. L'ancien nom `requirements.lock` ne permettait pas cette
association : Dependabot ne mettait à jour que les planchers.

Pour mettre à jour les dépendances, installer `pip-tools==7.6.2` dans un environnement d'outillage
Python 3.12, modifier `requirements.in`, puis exécuter depuis `service/` :

```bash
python -m piptools compile --strip-extras --no-emit-index-url --no-emit-trusted-host --output-file=requirements.txt requirements.in
```

Le verrou existant conserve les versions encore compatibles. Pour actualiser une dépendance sans
relever son plancher, ajouter `--upgrade-package nom_du_paquet`. Vérifier le diff, installer dans un
environnement propre avec `python -m pip install -r requirements.txt -r requirements.in`, exécuter
`python -m pip check`, les tests et `python -m pip_audit -r requirements.txt --no-deps --disable-pip`.
La CI installe les deux fichiers ensemble : relever un plancher sans synchroniser le verrou fait
échouer la résolution avant les tests. Docker installe le même verrou, sans l'outillage pip-tools.

Sur GitHub, les alertes et mises à jour de sécurité Dependabot, la détection de secrets et leur
blocage au push sont activés. Ces réglages du dépôt sont indépendants des fichiers versionnés :
les vérifier après un transfert ou dans un fork. Dependabot groupe les mises à jour par écosystème
pour permettre de tester ensemble les dépendances liées.
