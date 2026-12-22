# Audit des valeurs en dur du GUI du lanceur

Date : 21/12/2026 — branche `audit/gui-valeurs-en-dur`, base `beta`.

Périmètre : pages et cartes du mode simple et du mode avancé, écriture des
environnements, installation/mise à jour, santé, Keycloak, sauvegarde/restauration,
bascule stable ↔ bêta, raccourci Bureau, notifications, et scripts appelés par le
GUI (`run_fabsuite_ssh.ps1`, `fabsuite-ubuntu.sh`, `fabsuite_beta.sh`,
`scripts/tls_ports_check.py`, `scripts/verifier_cookie_secure.py`).

## Résumé pour Steven

**40 cas examinés : 28 corrigés, 12 laissés en place volontairement** (dont 3
à trancher). Aucun changement de comportement visible n'est voulu : les libellés,
messages et valeurs produites restent identiques. Les corrections regroupent les
listes recopiées (applications, ports, chemins, fichiers, conteneurs, services)
dans `fabsuite_modes.py`, déjà livré partout et lu par les scripts et le cache.

Les 11 cas restants sont soit des scripts shell volumineux ou des modèles Compose
(risque trop fort pour cet audit), soit des textes rédactionnels/exemples, soit
des points à trancher :

1. `FabTrack` / `Fabtrack` : les deux orthographes existent dans l'interface
   (onglet OIDC contre listes). L'audit conserve l'existant ; faut-il uniformiser ?
2. `CACHE_SCHEMA_LANCEUR = 64` côté GUI contre `$cacheSchemaVersion = 65` côté
   PowerShell : écart préexistant ; faut-il aligner le GUI sur 65 ?
3. Les scripts `fabsuite-ubuntu.sh` / `fabsuite_beta.sh` et les modèles Compose
   gardent leurs littéraux : faut-il les faire générer par `fabsuite_modes.py` ?

### Suivi du 22/12/2026

- Point 1 tranché : « FabTrack » partout dans l'interface humaine du lanceur ;
  les dossiers, variables, conteneurs et identifiants techniques restent
  `Fabtrack` / `fabtrack`.
- Point 2 tranché : le lanceur vérifie le distant à chaque lancement et
  `CACHE_SCHEMA_LANCEUR` vaut 65 des deux côtés.
- Point 3 traité le 22/12/2026 : les scripts shell et les modèles Compose sont générés depuis `fabsuite_deploiement.py` et `scripts/modeles/` ; voir `docs/GENERATION-VALEURS-DEPLOIEMENT.md` (fichiers générés inchangés, 203 valeurs centralisées).

## Trois catégories

- **(a)** valeur ou liste recopiée à plusieurs endroits, devenue constante
  centrale ou dérivée du registre `modes.APPS` : **corrigée**.
- **(b)** vraie constante métier légitime (chemin de retour OIDC
  `/oidc/callback`, chemins d'API de santé, fichiers de version/schéma, noms de
  services et conteneurs) : **regroupée dans un module unique** (`fabsuite_modes.py`
  ou le module métier qui la possède déjà, comme `fabsuite_keycloak.py`).
- **(c)** reste en dur volontairement, avec la raison ci-dessous : **non corrigé**.

## Tableau des cas

| # | Fichier / fonction | Valeur trouvée | Décision | Corrigé |
|---|---|---|---|---|
| 1 | `fabsuite_modes.py` | ajout des constantes techniques : fichiers (`docker-compose.yml`, `fabsuite-ubuntu.env`, `.env`, noms de scripts), dossiers (`fablab-suite`, `fablab-suite-beta`), dépôt GitHub/URL brute, services/timers, conteneurs, sockets Docker, loopback/bind, chemins santé/manifeste, fichiers de version/schéma, chemins de données ; appliquées aussi aux fonctions du module | (b) constantes métier regroupées dans le module unique | Oui |
| 2 | `fabsuite_health.py` `OIDC_REQUIRED` | 16 clés `*_OIDC_*` recopiées | (a) dérivées de `modes.APPS` | Oui |
| 3 | `fabsuite_health.py` `MEMORY_LIMIT_VARS` | 5 clés `*_MEM_LIMIT` recopiées | (a) dérivées de `modes.APPS` | Oui |
| 4 | `fabsuite_health.py` messages/env | `fabsuite-ubuntu.env`, `fabsuite_beta.sh repair-env` | (a) constantes `modes` | Oui |
| 5 | `fabsuite_repairs.py` en-tête | `APP_LABELS`, `APP_IDS`, `DEFAULT_PORTS`, noms de scripts | (a) dérivés de `modes` | Oui |
| 6 | `fabsuite_repairs.py` `_diagnostic_domaine` | `fabhome.{nom}` | (a) `modes.sous_domaine_public` | Oui |
| 7 | `fabsuite_demarrage.py` en-tête | tuple `APPS` (5 apps, ports, fichiers version), sockets Docker | (a) dérivés de `modes` | Oui |
| 8 | `fabsuite_demarrage.py` chemins/agent/santé | `~/fablab-suite`, `fabsuite-admin-agent[-beta]`, `127.0.0.1`, `/api/fabsuite/health`, `/api/fabsuite/manifest` | (a) constantes `modes` | Oui |
| 9 | `fabsuite_bascule.py` en-tête et boucle | `DOSSIERS`, `SCHEMA_FICHIER`, `DONNEES`, `VERSION_FICHIER`, `127.0.0.1`, `/api/fabsuite/manifest` | (a) dérivés de `modes` | Oui |
| 10 | `fabsuite_bascule.py` `_cmd_*`/vérifications | `fabsuite_beta.sh`, `fabsuite-ubuntu.sh`, `docker-compose.yml` | (a) constantes `modes` | Oui |
| 11 | `fabsuite_beta.py` en-tête et `refus()` | `DATA_PATHS`, `CONTAINER_URLS`, `OIDC_PREFIXES`, chemins stable/bêta, `.env`, agent bêta | (a) dérivés de `modes` | Oui |
| 12 | `fabsuite_keycloak.py` | conteneurs, `docker-compose.keycloak.yml`, valeurs par défaut du template (images, port `8080`, bind `0.0.0.0`) | (a) alias de `modes` et template construit depuis les constantes | Oui |
| 13 | `fabsuite_ssh_gui.py` constantes haut | `~/fabsuite-installer`, URL brute/raw, dépôt Git, `docker-compose.keycloak.yml`, `fabsuite_beta.sh`, `PretGo` | (a) constantes `modes` | Oui |
| 14 | `fabsuite_ssh_gui.py` maintenance | `MAINTENANCE_APPS`, journal par défaut `Fabtrack` (7 endroits) | (a) dérivés de `modes` | Oui |
| 15 | `fabsuite_ssh_gui.py` envois de modules | noms `fabsuite_*`/`suite_*` recopiés dans les tuples d'upload et listes de contrôle | (a) constantes `modes` | Oui |
| 16 | `fabsuite_ssh_gui.py` `_enforce_remote_apps_list` | `APPS="FabHome Fabtrack PretGo FabBoard FabInventory"` | (a) généré depuis `modes.APPS` | Oui |
| 17 | `fabsuite_ssh_gui.py` dossiers/versions bêta | `$HOME/fablab-suite[-beta]`, liste des fichiers de version | (a) constantes `modes` | Oui |
| 18 | `fabsuite_ssh_gui.py` ports TLS | `TLS_PORT_*` et défauts `3443..3447`, messages « ports 3443 à 3447 » | (a) dérivés de `modes.APPS` et `modes.plage_ports_tls()` | Oui |
| 19 | `fabsuite_ssh_gui.py` santé/postes | `HEALTH_APP_PORTS`, port 3001, `127.0.0.1`, ports `5555`/`5000`, chemins `/api/*`, contrôle `APPS` de la dernière application | (a) dérivés de `modes` | Oui |
| 20 | `fabsuite_ssh_gui.py` journaux/maintenance | `fabsuite-backup.service`, `fabsuite-verify.service`, `docker-compose.yml`, `_health_env_path` | (a) constantes `modes` | Oui |
| 21 | `fabsuite_ssh_gui.py` Keycloak/bascule/entretien | noms de modules et scripts, chemins `env`, commandes `report`/`prepare-host` | (a) constantes `modes` | Oui |
| 22 | `web/js/app.js` registre | 5 copies de la liste des apps (`KEYCLOAK_APP_NAMES`, `DOMAINE_APPS`, versions, `suiteAdminAppName`, `BETA_VIEW_IDS`, choix Keycloak) | (a) une seule constante `FABSUITE_APPS` | Oui |
| 23 | `web/js/app.js` OIDC | 15 champs et placeholders avec IP/ports/`/oidc/callback` en dur | (a) construits depuis `FABSUITE_APPS`, constantes d'exemple et chemin de retour | Oui |
| 24 | `web/js/app.js` textes apps | listes « FabHome, FabTrack… », confirmation `PretGo`, libellés de branchement | (a) dérivés du registre | Oui |
| 25 | `web/js/app.js` textes fichiers | `fabsuite-ubuntu.env`, `fabsuite-ubuntu.sh`, `$HOME/fablab-suite-beta` | (a) constantes JS | Oui |
| 26 | `web/index.html` listes apps | 5 `<option>` recopiées et valeurs par défaut `Fabtrack` | (a) générées par `peuplerListesApplications()` depuis le registre JS | Oui |
| 27 | `web/index.html` version interface | `interface v2.68 · 21/12/2026` répétée 3 fois et `v2.68` sidebar | (c) HTML statique lu par la regex du lanceur avant JS et attendu par les tests existants ; une génération demanderait de changer ce contrat | Non |
| 28 | `scripts/tls_ports_check.py` | `DEFAULT_PORTS = (80, 443, 3443..3447)` | (a) dérivé de `modes.APPS` (le script reste dans le dépôt, à côté du module) | Oui |
| 29 | `fabsuite_modes.py` constantes métier | `/oidc/callback`, chemins `/api/...`, fichiers de version/schéma, clés de données | (b) regroupées dans un module unique | Oui |
| 30 | `keycloak/docker-compose.keycloak.yml` et template Compose du dépôt | versions images `26.0`, `postgres:16-alpine`, port `8080` | (c) modèle de déploiement, risque de casser le Compose ; le runtime Python est corrigé | Non |
| 31 | `fabsuite-ubuntu.sh`, `fabsuite_beta.sh` | ~566 littéraux techniques (ports, noms d'apps, fichiers, chemins, versions) | (c) scripts shell volumineux exécutés sans Python au bootstrap ; refonte hors audit | Non |
| 32 | `run_fabsuite_ssh.ps1` | `$requiredFiles`, liste d'apps, `$cacheSchemaVersion = 66`, `$RepoOwner/$RepoName` | (c) bootstrap avant Python, listes lues par les tests de cache ; variables locales déjà nommées | Non |
| 33 | `fabsuite_ssh_gui.py` `_installer_local_files` | liste littérale des 9 fichiers du paquet | (c) manifeste lu littéralement par `test_launcher_cache_modules.py` et `run_fabsuite_ssh.ps1` ; à unifier avec le test si on veut le dériver | Non |
| 34 | `web/index.html` prose/aide/modales | mentions rédactionnelles des 5 apps et de `PretGo` | (c) contenu éditorial, pas une liste fonctionnelle | Non |
| 35 | Exemples dans messages, docs et `scripts/verifier_cookie_secure.py` | IP `192.168.1.65`, ports `3443/3444`, URL GitHub, exemples `serveur` | (c) exemples pédagogiques, volontairement fixes | Non |
| 36 | Fichiers Compose de déploiement | images et ports (`caddy:2.11.9-alpine`, `TLS_PORT_*`, etc.) | (c) modèles d'infrastructure versionnés | Non |
| 37 | `fabsuite_adresses.py` | copie autonome du registre d'adresses | (c) documentée identique octet pour octet pour exécution autonome ; ne pas casser | Non |
| 38 | `fabsuite_ssh_gui.py` docstrings/commentaires/messages d'erreur | noms d'apps/scripts dans textes non fonctionnels | (c) prose restante, sans effet sur les valeurs envoyées | Non |
| 39 | `fabsuite_ssh_gui.py` `DOCKER_DISTANT` | socket Docker snap littéral | (c) préfixe shell de secours ; variante centralisable ultérieurement | Non |
| 40 | `fabsuite_ssh_gui.py` `CACHE_SCHEMA_LANCEUR` | `64` contre `65` dans `run_fabsuite_ssh.ps1` | (a) aligné à 66 et dérivé de `fabsuite_modes.CACHE_SCHEMA_LANCEUR` | Oui |

## Vérifications

- `python -m ruff check` sur les modules Python et le script TLS modifiés.
- `python -m py_compile` sur les modules modifiés et `node --check web/js/app.js`.
- Tests ciblés existants (modes, adresses, Keycloak, bascule, réparation,
  cache lanceur, refonte GUI, TLS) + `tests/test_audit_valeurs_en_dur.py`
  (13 tests, dont un pilote Node `tests/js/audit_helpers_check.js` qui vérifie
  les listes d'applications générées par le DOM).
- `test_ssh_gui_pretgo_reset.py` vérifie désormais le message de confirmation
  via la constante `PRETGO_LABEL` au lieu du nom recopié.
- Les 4 échecs locaux `EcartVersionDepotsReelsTest` (git/version) et l'échec
  Windows du test de port TLS sont préexistants et sans lien avec ce diff.
- Aucun changement visuel voulu : la vérification visuelle navigateur n'a pas été
  faite ; le rendu DOM des helpers générés est couvert par le pilote Node.
- Aucun `.env` réel sur `servlefchr` n'a été modifié.
