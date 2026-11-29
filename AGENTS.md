# AGENTS - FabLab Suite Workflow

Ce fichier definit le workflow agentique standard du projet.

## Objectif

Eviter la perte de contexte dans les sessions longues et reduire les regressions.

## Agents utilises

1. Context Keeper
2. Update Tracker
3. Execution Agent
4. Review Risk Agent
5. Release Logger

Les prompts complets sont dans le dossier `agents/`.

## Skills FabLab Suite

Avant d'agir, charger le skill correspondant :

| Déclencheur | Skill |
|---|---|
| Toute tâche dans le monorepo | `fabsuite-context` |
| Tests, ajout ou débogage de tests | `fabsuite-tests` |
| Version, notes, changelog, tag, release | `fabsuite-release` |
| Route, API, export ou champ sensible FabInventory | `fabinventory-access-review` |
| Sauvegarde, restauration, timers, déploiement | `fabsuite-backup-ops` |

Règle : si plusieurs s'appliquent, commencer par `fabsuite-context`,
puis le skill spécialisé. Ne pas modifier le code avant de l'avoir lu.
Ce routage s'applique à chaque étape du flux rapide ; il complète les règles
ci-dessous sans les remplacer.

## Regles d execution

1. Toujours commencer par Context Keeper.
2. Faire une seule amelioration a la fois, meme si 3 idees sont connues.
3. Apres chaque implementation: tests + review risque.
4. Commit/push seulement apres validation.
5. Clore la session avec Release Logger.
6. **Tags non rétroactifs** : ne jamais créer de tag ou de release pour une
   version intermédiaire. Seules les versions effectivement publiées reçoivent
   `<app>-vX.Y.Z`, et le tag est posé sur la version courante (`APP_VERSION`).
   Une entrée sans tag ne porte pas de clé `url`. Voir la section « Versions
   intermédiaires et tags rétroactifs » du `README.md` racine.

## Definition of Done (DoD)

- Objectif fonctionnel atteint
- Aucun message d erreur local sur les fichiers modifies
- Tests ou smoke tests executes
- Commit explicite et scope propre
- Journal de session mis a jour

## Flux rapide

1. Context Keeper -> resume actuel
2. Update Tracker -> dernieres modifs utiles
3. Execution Agent -> implementation de la tache N
4. Review Risk Agent -> bugs/regressions/tests manquants
5. Release Logger -> resume final + prochaine action
