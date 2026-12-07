# Control Center MVP - FabLab Suite

**Vérifié le 7 décembre 2026 sur `main` (`a6865fe`).** Les statuts ci-dessous distinguent ce qui est livré, partiel ou encore ouvert ; les décisions produit ne sont pas modifiées.

## Goal
Build a single operator application that can:
- install/update the suite locally
- install/update the suite on Ubuntu servers
- reuse current proven scripts and safety checks

This document defines a pragmatic path, without rewriting the full stack.

## Principles
- One source of truth for code updates: monorepo
- One operator entry point: Control Center UI
- One workflow engine for local and remote modes
- Keep existing helper logic as backend executor

## Existing assets to reuse
- `fabsuite-ubuntu.sh`: server lifecycle and data safety logic
- `fabsuite_ssh_gui.py`: remote connectivity and UX patterns
- Root `docker-compose.yml`: local full-suite run

## Target architecture

### Layer 1 - Workflow core
A Python module builds deterministic workflows as ordered steps.
- Inputs: target mode, operation, options
- Output: list of steps with commands + stop policy

### Layer 2 - Execution adapters
- Local adapter: execute shell commands on workstation
- Remote adapter: execute commands over SSH (through current paramiko layer)

### Layer 3 - UI
Single app with two modes:
- Local mode
- Ubuntu server mode

The UI does not own deployment logic. It only triggers workflows and renders logs.

## MVP scope

### Supported operations
- install
- update
- audit
- status
- logs
- reset du mot de passe admin PretGo (SSH, via `reset-password` du helper)

### Local mode behavior
- install/update: `scripts/ensure_pretgo_token.py .env` (non bloquant) puis `docker compose up -d --build`
- status: `docker compose ps`
- logs: `docker compose logs`
- audit: local diagnostics preset (basic in MVP)

Le jeton `PRETGO_API_TOKEN` est partagé par PretGo et FabBoard et généré une
seule fois s'il est absent/vide. Une valeur existante n'est jamais régénérée ;
une ancienne copie sans script démarre quand même sans jeton, avec un
avertissement dans les applications.

### Ubuntu mode behavior
Use helper actions as canonical backend:
- install: `repair-env`, `check-data-safety`, `install`
- update: `repair-env` (génère `PRETGO_API_TOKEN` si absent), `check-data-safety`, `update`
- audit: `audit`, then post `check-data-safety`
- status/logs: helper direct actions

## Why this approach
- Lowest migration risk
- Preserves tested production behavior
- Enables one-click global updates from one UI
- Lets us refactor incrementally

## Data safety policy
For install/update on Ubuntu:
- always run pre-check safety
- block operation on risk code
- surface warning as first-class UI event

## Config model
Single profile object per environment:
- mode: local or ssh
- repo_url
- branch
- install_dir
- ports
- data paths
- ssh connection fields (if remote)

**État : partiel.** Le GUI persiste une seule configuration dans `~/.fabsuite_ssh_gui.json` (`fabsuite_ssh_gui.py:48`, `:505-563`) avec le mode, le dépôt, le dossier distant, le port, l'authentification SSH et les logs. Les profils multiples, la branche, les ports et les chemins de données ne sont pas portés par cette configuration.

## Delivery phases

### Phase 1 — Fait
- Create `deploy_core` scaffold module
- Encode workflows and adapters
- Keep existing GUI behavior unchanged

Statut : fait. Le module `deploy_core` contient les modèles, workflows, service et adaptateurs local/SSH (`deploy_core/models.py`, `workflows.py`, `service.py`, `adapters/`).

### Phase 2 — Fait
- Plug GUI actions into `deploy_core` service
- Keep helper and existing logs

Statut : fait. Le GUI passe par `deploy_core` pour Statut, Audit, Install et Mise à jour (`fabsuite_ssh_gui.py:1252-1333`, `:1940-2012`).

### Phase 3 — Partiel
- Add Local mode screens in same GUI
- Add profile manager and run history

Statut : partiel. Les écrans Local Docker existent (`web/index.html:30-64`, `web/js/app.js:1278-1316`), mais il n'y a ni gestionnaire de profils ni historique d'exécution dans le GUI.

### Phase 4 — Ouvert
- Package as a standalone desktop app

Statut : ouvert. Aucun packaging desktop n'existe ; `run_fabsuite_ssh.ps1` ouvre le GUI dans le navigateur en mode application, ce n'est pas un exécutable autonome.

## Success criteria
- One-click update works in both modes
- Same safety behavior in both modes
- No duplicated deployment logic between UI and scripts
- Clear logs for each step with exit status

**État : partiel.** La mise à jour en un clic fonctionne dans les deux modes et les logs gardent le code de sortie. En revanche, le mode Local n'exécute pas `check-data-safety` (`deploy_core/workflows.py:36-75`), contrairement au mode SSH (`:77-107`) : la politique de sécurité n'est donc pas identique. Le GUI conserve aussi des commandes git locales et l'appel direct au helper pour `reset-password`, hors du service `deploy_core` (`fabsuite_ssh_gui.py:1155-1250`, `:2278-2300`).

## Current progress snapshot
- Done: `deploy_core` scaffold (models, workflows, service, adapters)
- Done: GUI bridge using `deploy_core` for `Status suite`, `Audit serveur`, `Install suite`, `Mettre à jour la suite`
- Done: GUI Local mode selector (`Serveur SSH` / `Local Docker`) with shared workflows for audit/install/update/status/logs
- Done: séparation UX des actions `communes` vs `SSH serveur uniquement` avec désactivation automatique selon mode
- Done: carte **Maintenance serveur — compte admin PretGo** dans le GUI SSH : confirmation par saisie de `PretGo`, mot de passe saisi transmis par stdin ou temporaire généré, sortie du helper non journalisée et temporaire affiché une seule fois. Le GUI appelle `reset-password` du helper, sans dupliquer la logique.
- Next: brancher les actions de scan/archivage/suppression dossier serveur sur un sous-module `server_maintenance` (même style que `deploy_core`)

## Vérification sur `main` (7 décembre 2026)

| Affirmation | Verdict | Référence |
|---|---|---|
| Un moteur de workflows et deux adaptateurs | **Fait** | `deploy_core/models.py:6-53`, `workflows.py:36-116`, `adapters/local.py`, `adapters/ssh.py` |
| Une seule UI, deux modes Local / SSH | **Fait** | `web/index.html:30-64`, `web/js/app.js:1278-1316` |
| Opérations install/update/audit/status/logs/reset | **Fait** | `deploy_core/workflows.py:36-107` ; reset : `web/index.html:267-280`, `fabsuite_ssh_gui.py:2278-2300`, `fabsuite-ubuntu.sh:2887-2889` |
| Mode local : jeton puis compose, ps, logs, audit basique | **Fait** | `deploy_core/workflows.py:36-75` ; test `tests/test_pretgo_token.py:117-128` |
| Mode Ubuntu : repair-env, data-safety, install/update, audit + post-check | **Fait** | `deploy_core/workflows.py:77-107` ; `fabsuite-ubuntu.sh:2824-2897` |
| Pré-check de sécurité bloquant en cas de risque | **Fait en SSH** | `fabsuite_ssh_gui.py:1947-1981` ; absent du mode Local (`deploy_core/workflows.py:36-75`) |
| Profils multiples et historique d'exécution | **Encore ouvert** | Une seule configuration `~/.fabsuite_ssh_gui.json` (`fabsuite_ssh_gui.py:48`) ; aucune vue d'historique dans `web/` |
| Application desktop packagée | **Encore ouvert** | Aucun packaging dans le dépôt ; lanceur PowerShell uniquement (`README.md:59-77`) |
| Sous-module `server_maintenance` | **Encore ouvert** | Aucun module de ce nom ; seules occurrences dans cette documentation |

La couverture directe de `deploy_core` reste limitée au workflow du jeton (`tests/test_pretgo_token.py:117-128`) et aux actions du GUI ; il n'existe pas de test unitaire dédié aux adaptateurs ni au service.
