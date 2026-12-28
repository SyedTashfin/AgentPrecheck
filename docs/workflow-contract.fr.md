# Vérifier son agent avant une mise à jour

Vous avez déjà un agent de support, de tri de documents ou de traitement de dossiers ? AgentPrecheck vous aide à vérifier les exigences métier avant de déployer une nouvelle version. Par exemple, un ticket urgent doit être escaladé et un ticket ordinaire doit rester dans la file d'attente.

Le vérificateur compare des faits observés à des règles définies à l'avance. Il ne lance pas votre agent, ne déduit pas vos règles et ne remplace pas un test de production. Il n'appelle aucun modèle pour noter les résultats ; l'exécution de votre propre agent peut toutefois consommer des tokens.

## 1. Essayer sans clé ni installation de dépendances

Prérequis : Git et Python 3 (3.12 recommandé). Ouvrez un terminal, puis copiez les commandes suivantes. Le dossier de résultats est créé à part pour ne pas modifier le dépôt.

```bash
WORK=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$WORK/gate"
cd "$WORK/gate"
EXAMPLE=examples/contracts/document-routing
RESULTS="$WORK/results"
mkdir "$RESULTS"
cat "$EXAMPLE/draft.json" "$EXAMPLE/profile.json"
```

Le premier fichier contient les règles de classement ; le second identifie le jeu de tests et l'observateur. Lisez-les avant de valider la préparation du contrat.

```bash
python3 scripts/workflow_starter.py --draft "$EXAMPLE/draft.json" \
  --profile "$EXAMPLE/profile.json" --reviewed --out "$RESULTS/contract.json"
python3 scripts/workflow_contract.py check --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-pass.json" --report "$RESULTS/pass.json" --summary
```

Résultat attendu : PASS (code 0). Ces observations fictives sont fournies à titre d'exemple ; aucun agent n'a été exécuté. L'option `--reviewed` atteste seulement que l'opérateur indique avoir relu les fichiers.

Pour voir comment une anomalie est détectée, exécutez les deux commandes suivantes séparément (elles renvoient volontairement des codes non nuls) :

```bash
python3 scripts/workflow_contract.py check --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-fail.json" --report "$RESULTS/fail.json" --summary
python3 scripts/workflow_contract.py check --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-blocked.json" --report "$RESULTS/blocked.json" --summary
```

| Code | Signification | Décision |
| --- | --- | --- |
| 0 | Toutes les exigences du jeu de tests sont satisfaites. | Examiner les preuves avant toute mise en production. |
| 1 | Au moins une exigence échoue. | Ne pas promouvoir cette version. |
| 2 | Preuve manquante, invalide ou résultat bloqué. | Ne pas promouvoir ; résoudre le problème de preuve. |

Ouvrez les fichiers de rapport locaux dans votre éditeur. La liste `cases` indique les exigences échouées, et `comparison` détaille les changements lorsqu'une référence est utilisée. Le rapport évite de reproduire les valeurs observées ; l'opérateur conserve séparément les preuves sources correspondant aux empreintes `evidence_sha256`.

Vous pouvez également lancer un vrai callback synthétique en lecture seule, sans modèle :

```bash
python3 examples/contracts/support-ticket/run.py --out "$WORK/support-ticket"
```

Le résumé `$WORK/support-ticket/summary.json` doit indiquer référence 0, erreur de correspondance volontaire 1 et absence de callback 2. Le lanceur lui-même termine avec 0 lorsque ces trois contrôles produisent les résultats attendus. Il ne faut pas interpréter ce 0 comme la réussite de la version volontairement défectueuse. Le [guide du callback](../examples/contracts/support-ticket/README.md) explique aussi l'essai facultatif avec un modèle local.

## 2. Utiliser votre propre agent

Commencez par un seul processus métier, avec quelques cas synthétiques et un résultat observable.

1. Définissez les cas et les règles, indépendamment de la version candidate : identifiant du ticket, décision attendue, autorisation requise ou nombre maximal d'appels. Copiez et adaptez `draft.json` ; les opérations disponibles sont l'égalité typée (`eq`) et les seuils numériques (`gte`, `lte`).
2. Versionnez les entrées, l'état initial, le code de l'observateur et les règles. Reprenez la structure de `profile.json` et remplacez les références par celles de vos propres artefacts de test. Préparez le contrat avec `workflow_starter.py` après relecture.
3. Exécutez votre agent dans un environnement de test séparé, sans secrets de production, données clients, accès non nécessaires ni pouvoir d'exécuter des actions réelles. Un observateur de confiance, extérieur à l'agent, recueille les effets ou réponses du système de test, pas une déclaration de réussite rédigée par l'agent.
4. Adaptez votre observateur pour exporter l'enveloppe JSON décrite dans le [contrat des observations](workflow-contract.md). Les identifiants de cas, le nom du processus, les champs et l'empreinte du profil doivent correspondre au contrat. Pour chaque cas observé, conservez la preuve originale et calculez son SHA-256 ; pour un cas non terminé, exportez explicitement un résultat bloqué. Ne fabriquez pas de faits pour compléter un cas manquant.
5. Appelez `workflow_contract.py check` sur ce contrat et les observations de la version candidate. Utilisez un nouveau chemin de rapport à chaque fois : les fichiers existants ne sont pas écrasés.

Le travail d'adaptation concerne l'observateur, pas la réécriture du vérificateur. Consultez l'[exemple de frameworks](../examples/contracts/frameworks/README.md) si votre application utilise OpenAI Agents SDK, LangGraph ou Pydantic AI. Le vérificateur générique contrôle la cohérence des faits fournis ; il n'authentifie pas leur origine ni les empreintes des preuves originales. La fiabilité de l'observateur et l'isolation restent de votre responsabilité.

## 3. Comparer à une référence approuvée (facultatif)

Une première version peut être vérifiée sans historique. Lorsque vous avez relu et accepté un résultat passant, choisissez-le explicitement comme référence. Une référence n'est pas promue automatiquement.

Exemple à partir des fichiers de l'étape 1 :

```bash
python3 scripts/workflow_contract.py pin-baseline --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-pass.json" --baseline "$RESULTS/known-good.json"
python3 scripts/workflow_contract.py check --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-fail.json" \
  --baseline "$RESULTS/known-good.json" \
  --baseline-observations "$EXAMPLE/observations-pass.json" \
  --report "$RESULTS/comparison.json"
```

Résultat attendu : code 1 ; le cas `invoice` présente un nouvel échec de la règle `missing_fields`, tandis que `ambiguous` reste passant. Conservez les observations de référence intactes. Un changement du contrat ou du profil d'évaluation exige une nouvelle référence ; une référence incompatible n'autorise pas de comparaison.

## 4. Utiliser les mêmes règles dans votre CI

Faites produire les observations par votre observateur de test en amont. Puis exécutez le vérificateur comme une étape requise de votre pipeline. Le bloc suivant est directement utilisable dans Bash pour le jeu d'exemple préparé ci-dessus ; il teste volontairement la version défectueuse.

```bash
set -e
python3 scripts/workflow_contract.py check --contract "$RESULTS/contract.json" \
  --observations "$EXAMPLE/observations-fail.json" \
  --baseline "$RESULTS/known-good.json" \
  --baseline-observations "$EXAMPLE/observations-pass.json" \
  --report "$RESULTS/ci-report.json"
echo "Étape suivante : uniquement si code 0"
```

Attendez-vous ici à un code 1 et à l'absence du dernier message. Pour votre application, remplacez les chemins par les artefacts versionnés du contrat et les observations effectivement générées par votre tâche de test. Le rapport doit être créé dans un emplacement inédit. Si vous n'avez pas de référence, omettez les deux options `--baseline` et `--baseline-observations`. Ni un code 1 ni un code 2 ne doit être ignoré par la CI.

Conservez le rapport même en cas d'échec, si vos règles de confidentialité l'autorisent. Les observations et les preuves peuvent contenir des informations sensibles ; ne les publiez pas par défaut. Utilisez des identifiants synthétiques ou minimisés et un stockage réservé aux personnes autorisées.

[Documentation technique complète en anglais](workflow-contract.md) · [Périmètre de sécurité](security-boundary.md)

Pour préparer vos propres observations à partir de résultats et de preuves locales, consultez le [guide de préparation des observations (anglais)](../examples/contracts/observer-packaging/README.md). L’option `--summary` affiche le résultat dans le terminal, sans modifier le code de sortie ni le rapport JSON.
