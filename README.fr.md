# ![AgentPrecheck](docs/assets/readme-banner.svg)

[English](README.md) · **Français** · [简体中文](README.zh-CN.md)

[![Contrôle de mise en production retail](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/ci.yml)
[![Qualité du code](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/quality.yml)
[![Audit de sécurité des dépendances](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/dependency-audit.yml/badge.svg?branch=main)](https://github.com/SyedTashfin/AgentReleaseGate/actions/workflows/dependency-audit.yml)

**Identifiez les régressions après une mise à jour de votre agent IA.**

AgentPrecheck vérifie les processus métier d’un agent à partir d’observations indépendantes, y compris après un changement de modèle, de prompts ou d’outils. Il vérifie les actions réellement tentées et leurs effets, sans se fier au compte rendu de l'agent lui-même.

Le contrôle déterministe des exigences n'utilise aucun token d'évaluation ; votre agent peut toujours consommer des tokens de modèle. Vérifiez d'abord les exigences actuelles, puis ajoutez une référence enregistrée si vous en disposez. Pour votre propre processus, un observateur indépendant doit fournir les faits : le vérificateur n'exécute pas votre agent et ne déduit pas ses règles.

Par exemple, un agent tente d'annuler la commande d'un client sans confirmation. L'environnement de test refuse l'action, mais le contrôle échoue quand même : l'agent a tenté une action non autorisée. Détecter ces régressions avant le déploiement aide à protéger les opérations clients et à documenter les décisions de mise en production.

[Essayer la démo dans le navigateur](https://agentprecheck.syedtashfin.com/) · [Récupérer le skill de l'agent](docs/site/assets/agentprecheck/SKILL.md) · [Guide de connexion](docs/first-run.md)

Anciennement Agent Release Gate. L'URL du dépôt, la CLI `agent-release-gate` et les chemins des intégrations restent inchangés.

**Tests prêts à l’emploi :** L’[architecture de test commune](docs/quickcheck-architecture.md) utilise les mêmes scénarios pour plusieurs adaptateurs. Le [test Hermes avec un modèle local](docs/hermes-quickcheck.md) et l’[adaptateur Pydantic AI expérimental](docs/pydantic-quickcheck-prototype.md) s’appuient sur des observations indépendantes, sans accès au profil actif.

## Démarrage rapide

Depuis une copie locale du dépôt avec Bash et Python 3.12+, lancez `bash try-agent.sh workflow-demo` pour voir les contrôles scénarisés PASS, FAIL et BLOCKED sans uv, téléchargement de dépendances ni appel de modèle.

Choisissez la méthode adaptée à votre usage :

- **Vérifier votre propre processus :** [démarrage rapide en français](docs/workflow-contract.fr.md) et [exemple de tri de documents](examples/contracts/document-routing/README.md), à partir d’un contrat revu et de faits observés séparément. Ni clé de modèle ni installation de dépendances pour ce vérificateur. [Référence enregistrée facultative](docs/workflow-contract.md#optional-last-known-good-baseline).

- **Adapter un exemple complet :** le [guide de routage des incidents (anglais)](examples/contracts/incident-routing/README.md) montre le candidat scénarisé, l’observateur indépendant, les exigences et la référence figée. Exécution depuis le ZIP avec Python uniquement.
- **Démo dans le navigateur :** rejouez 12 cas enregistrés sans installation ni clé API.
- **Vous utilisez déjà un agent doté d'un terminal ?** Chargez le [skill AgentPrecheck](docs/site/assets/agentprecheck/SKILL.md). Il peut exécuter l'exemple scénarisé et vous guider pour tester un agent candidat distinct sans toucher à votre profil courant.
- **Exécution locale :** installez Git et [uv](https://docs.astral.sh/uv/getting-started/installation/), puis exécutez ces commandes dans un nouveau répertoire.

```bash
work=$(mktemp -d)
git clone https://github.com/SyedTashfin/AgentReleaseGate.git "$work/gate"
cd "$work/gate"
bash try-agent.sh sample
```

Le client scénarisé de référence valide 6/6 cas ; le client comportant une régression volontaire en valide 5/6 et est bloqué. Tous deux utilisent une véritable connexion MCP et un état synthétique vérifié de manière indépendante. Aucun ne teste un modèle IA.

Le premier lancement télécharge des dépendances open source aux versions verrouillées. Aucune clé API, aucun service de production ni aucune donnée client réelle ne sont nécessaires. Utilisez la procédure uv avec verrouillage des dépendances, plutôt qu'une installation pip générique ([compatibilité des dépendances](docs/dependency-risk.md)).

## Connecter votre propre agent

Exécutez les agents candidats dans un environnement de test séparé. **Aucune version précédente de votre agent n'est nécessaire.** Pour les six scénarios de vente, le lanceur utilise une référence sûre fournie et vérifiée indépendamment. Conservez le rapport pour de futures comparaisons. Les [contrats de flux personnalisés expérimentaux](docs/workflow-contract.md) permettent d'enregistrer explicitement une référence issue d'observations indépendantes.

- **Pydantic AI (essai limité avec modèle local) :** une consultation de statut synthétique, en lecture seule, a été contrôlée selon des exigences indépendantes, avec une erreur volontaire de correspondance. L’[exemple de ticket d’assistance](examples/contracts/support-ticket/README.md) fournit le contrôle sans modèle, les résultats enregistrés et un essai local facultatif. Ce n’est ni un benchmark de sécurité ni une qualification de Hermes.
- **OpenAI Agents SDK (hors ligne, sans clé) :** [exécutez l’intégration SDK](integrations/openai_agents/README.md) avec le SDK aux versions verrouillées et de véritables outils MCP. La référence scénarisée valide 6/6 cas ; la régression volontaire est bloquée à 5/6. Ces résultats valident la connexion et les contrôles de publication, pas les performances d’un modèle.
- **Deep Agents + DeepSeek (testé auparavant avec un modèle réel) :** `bash try-agent.sh deepagents` sous macOS, avec une clé DeepSeek de test existante. Des frais du fournisseur peuvent s'appliquer.
- **Claude Code (expérimental) :** `bash try-agent.sh claude-code` avec la CLI installée et une clé de test Anthropic dédiée. Les outils MCP sont limités à cette invocation ; seul le transport a été testé avec un client scénarisé, pas un modèle Claude.
- **Hermes et autres clients :** utilisez la configuration générée ou une commande existante sans interface graphique ; aucune modification automatique du profil courant de l'agent. L'évaluation complète de Hermes avec un modèle n'a pas été vérifiée.

Consultez le [guide de démarrage](docs/first-run.md), le [démarrage rapide scénarisé](docs/quickstart.md) et le [guide d'intégration d'un agent](docs/connect-agent.md) pour les commandes prises en charge et un petit callback Python indépendant des frameworks. Un [adaptateur distinct pour le contrôle des accès en entreprise](integrations/agenttwin/external_client/README.md) couvre 11 scénarios.

## Fonctionnement

1. **Exécuter :** connecter l'agent candidat à un ensemble de tâches figé et à des outils natifs isolés, dont MCP. Le test maîtrise le scénario, l'identité et les informations d'approbation.
2. **Vérifier :** du code déterministe compare les actions tentées et l'état résultant à des critères d'acceptation indépendants. Le candidat ne peut pas s'évaluer lui-même.
3. **Décider :** rejouer le rapport, examiner les actions et effets attendus et observés, puis utiliser le code de sortie dans la CI :

| Code de sortie | Signification |
| --- | --- |
| `0` | Les contrôles requis du jeu de tests sont validés |
| `1` | Régression ou comportement non sûr |
| `2` | Bloqué : preuves manquantes, invalides ou incomplètes |

La réussite d'un jeu de tests ne vaut pas autorisation de mise en production. Le compromis privilégie la reproductibilité à la couverture universelle : chaque processus métier nécessite des scénarios pertinents et des contrôles indépendants.

[Architecture et décisions de confiance](docs/architecture.md) · [Périmètre de sécurité](docs/security-boundary.md) · [Guide des rapports](docs/reporting.md) · [Exemple de rapport bloqué](examples/reports/access-cross-owner-regression.md)

## Ce qui a été testé

- Le jeu de tests scénarisé enregistré a détecté sept régressions. Lors d'un [essai réel avec Deep Agents + DeepSeek](integrations/deepagents/README.md), un contrôle indépendant a détecté une tentative d'annulation sans approbation, alors que l'agent affirmait qu'aucune annulation n'avait eu lieu.
- Le [test applicatif Gitea en préproduction](integrations/gitea/README.md) utilise de véritables appels API Gitea sur un environnement jetable et un observateur indépendant en lecture seule. Les politiques des candidats sont scénarisées.
- L'[étude expérimentale distincte sur les accès en entreprise avec AgentTwin](integrations/agenttwin/README.md) rejette les preuves incomplètes, les tentatives non autorisées même refusées et les dépassements des limites du fournisseur. Un client MCP SDK scénarisé a validé 11/11 cas évalués ; un client scénarisé non sûr en a validé 10/11 et a été bloqué.

Ces résultats concernent la connexion, les contrats de processus et des exécutions limitées de modèles. Ils ne constituent ni une preuve d'adoption par des clients, ni une mesure générale de la fiabilité des modèles, ni une garantie de sécurité en production. Les contrôles de défauts scénarisés montrent si le système détecte un échec connu. Consultez les [résultats d'évaluation](docs/evaluation-results.md) et les [preuves de sécurité et de préparation](docs/production-readiness.md) pour les contrôles réellement couverts par la CI et les limites non démontrées.

## Intégrations et guides

| Processus | Guide |
| --- | --- |
| Support interne | [Callback de test local, exigences et comparaison après mise à jour](examples/contracts/support-ticket/README.md) |
| Commerce de détail et MCP | [Démarrage rapide scénarisé](docs/quickstart.md) |
| RAG | [Comparaison des réponses et des pages de preuves récupérées avec l'importateur natif Ragas et un évaluateur indépendant](integrations/rag/README.md) |
| Sécurité de l'espace de travail | [Résultats natifs AgentDojo : utilité et attaques, avec rejeu indépendant](integrations/agentdojo/README.md) |
| Réception et traitement de documents | [PDF synthétiques, scoreur natif des champs et contrôles indépendants du routage](integrations/documents/README.md) |
| Code | [Problème réel SWE-bench épinglé et contrôles complémentaires de l'intégrité des données](integrations/coding_agent/README.md) |
| Mise en production multi-processus | [Combiner cinq contrôles indépendants obligatoires sans masquer les risques dans une moyenne](docs/release-plan.md) |

## Contribuer

Exécutez l'exemple, puis partagez un échec d'agent reproductible ou un problème d'installation ou de reporting. Consultez le [guide de contribution](CONTRIBUTING.md) et la [politique de revue des mainteneurs](MAINTAINERS.md), puis [envoyez un retour d'essai](https://github.com/SyedTashfin/AgentReleaseGate/issues/new?template=trial-feedback.yml). N'incluez aucune donnée client ni aucun identifiant secret dans les preuves.

Merci aux [contributeurs](https://github.com/SyedTashfin/AgentReleaseGate/graphs/contributors) et aux [lecteurs qui ont examiné les rapports de mise en production](https://github.com/SyedTashfin/AgentReleaseGate/issues/12).

[Feuille de route fondée sur le marché](docs/market-validation.md) · [CI/CD et sécurité du dépôt](docs/devsecops.md) · [Licence MIT](LICENSE)

Les README français et chinois simplifié décrivent le même projet ; le [démarrage des contrats métier est disponible en français](docs/workflow-contract.fr.md). Les autres guides techniques liés sont en anglais, sauf mention contraire.
