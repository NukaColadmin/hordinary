# Vérification Godot du livrable 18

Le pilote joue la carte blanche dans Godot Mono. Il soumet la phrase dans le panneau, actionne
les boutons de décision et enregistre ce que la mission a reçu et compilé. Les cas simulés
utilisent des données synthétiques et une clé fictive. Le port local 8001 doit être libre.

Depuis la racine du dépôt, avec les dépendances Python de `service/` et Godot Mono installés.

~~~bash
export GODOT=/chemin/vers/godot-mono
bash tools/e2e/owasp_e2e.sh . --out _work/owasp-b
~~~

Sous PowerShell, le même pilote se lance directement.

~~~powershell
service/.venv/Scripts/python.exe tools/e2e/owasp_e2e.py . --godot $env:GODOT --out _work/owasp-b
~~~

L'option `--cases E1 E2 E3 E3b` sélectionne les prises liées à la confirmation. Le script
reconstruit la solution par défaut. Sur un checkout neuf, importer les ressources Godot avant
le premier passage avec `godot --headless --path <produit> --editor --import`.

La référence A est un arbre séparé. Le correctif ajoute le même pilote et des points
d'observation au panneau historique. La soumission, le service et la compilation suivent leur
code d'origine.

~~~bash
git worktree add --detach _work/owasp-reference c3ca59c68cc77889a2279c2a45c4a46820445f17
git -C _work/owasp-reference apply "$(pwd)/tools/e2e/reference-a.patch"
cp Scripts/Game/GameRoot.InstructionProbe.cs _work/owasp-reference/Scripts/Game/
"$GODOT" --headless --path _work/owasp-reference --editor --import
bash tools/e2e/owasp_e2e.sh _work/owasp-reference --revision A --out _work/owasp-a
~~~

Chaque répertoire contient un rapport JSON par prise, les journaux Godot et FastAPI, les appels
capturés et `summary.json`. Le pilote compare les plans d'E1 et E3 à la prise annulée E2. Pour
E3 et E3b, cette référence est exigée : une prise E2 **réussie**, sur la même mission et la même
graine. Sinon la prise est marquée `incomplete`, ce qui fait échouer la série B comme un échec. En
mode A, il relève les comportements de la référence. En mode B, une assertion échouée donne
un code de sortie non nul. Les rapports locaux contiennent les verdicts affichés, y compris les
marqueurs synthétiques reproduits par la version de référence.

Dans une version de développement en headless, `--demo --quitter --ia
--consigne-libre=<phrase> --decision=confirmer|annuler|attendre
--rapport-instructions=<fichier.json>` emprunte le même parcours. Le délai visible de chaque
soumission se lit dans `verdicts[].elapsed_ms`. Les mesures en conditions nominales nécessitent
la clé d'évaluation plafonnée et le protocole de campagne. [Livrable 18](../../Specs/18-durcissement-llm-owasp-2026.md)
