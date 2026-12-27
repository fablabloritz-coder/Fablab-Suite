# Audit des valeurs en dur du GUI du lanceur (2ᵉ passe)

Date : 22/12/2026 — branche `audit/gui-valeurs-en-dur-beta`, base `beta`.
Mise à jour 27/12/2026 (interface v2.70) : le cache local du lanceur
(`ssh-gui`, `cache-manifest.json`) est supprimé. Les chemins et le schéma ne
concernent plus que le secours hors ligne `secours-hors-ligne` / `secours.json`.

Périmètre : GUI du lanceur (`fabsuite_ssh_gui.py`, `web/js/app.js`,
`web/index.html`) et script PowerShell appelé par le GUI
(`run_fabsuite_ssh.ps1`). Les scripts shell, modèles Compose et l'audit
précédent (`docs/AUDIT-VALEURS-EN-DUR.md`) ne sont pas refaits ici.

## Résumé pour Steven

**35 cas examinés : 24 corrigés, 11 laissés en place avec leur raison.**
Aucun changement visible : mêmes écrans, mêmes textes, mêmes fonctions, même
vérification GitHub, même compte de secours unique, même fermeture du terminal.

Les corrections regroupent dans `fabsuite_modes.py` les derniers identifiants
techniques recopiés (nom du script lanceur, socket Docker, ports 80/443,
certificat local, dossier de sauvegarde, nom de la clé SSH, chemins comptoir,
verrou Windows, schéma de cache, chemins du cache). Le GUI et le JS les lisent
au lieu de les réécrire ; deux valeurs affichées dans la page (ports bêta et
dossier bêta) sont maintenant générées depuis le registre JS au chargement,
avec le même texte qu'avant en repli statique.

Les 11 cas laissés sont : le bootstrap PowerShell (listes et paramètres lus
avant tout Python, déjà en variables et vérifiés par les tests de
synchronisation), la liste littérale des fichiers envoyés au serveur (lue par
les tests du cache, déjà actée dans l'audit précédent), les textes et exemples
de la page/du JS, et le nom des actions internes du helper (contrat imposé).

## Tableau des cas

| # | Fichier / fonction | Valeur trouvée | Décision | Corrigé |
|---|---|---|---|---|
| 1 | `fabsuite_ssh_gui.py` `url_script_lanceur`, `_script_raccourci`, `analyser_raccourci_lanceur` | `run_fabsuite_ssh.ps1` et branches `main`/`beta`/`stable` recopiés dans l'URL, les regex et le contrôle du raccourci | Lues dans `modes.SCRIPT_LANCEUR` et `branche_pour_canal()` | Oui |
| 2 | `fabsuite_ssh_gui.py` `DOCKER_DISTANT`, `_cleanup_remote_command` | socket snap `/run/snap.docker/docker.sock` et `unix:///run/snap.docker/docker.sock` | Dérivés de `modes.SOCKETS_DOCKER[0]` | Oui |
| 3 | `fabsuite_ssh_gui.py` `_repair_docker_candidates` | `unix:///run/snap.docker/docker.sock`, `unix:///var/run/docker.sock` | `modes.SOCKETS_DOCKER[0]` et `modes.SOCKET_DOCKER_DEFAUT` | Oui |
| 4 | `fabsuite_ssh_gui.py` `SUITE_ADMIN_API_MARKER`, 2 sondes shell | `compte-secours-v2` recopié 3 fois | `modes.SUITE_ADMIN_CAPACITES` ; `suite_admin.py` reste autonome et un test vérifie qu'il porte le même marqueur | Oui |
| 5 | `fabsuite_ssh_gui.py` `_cle_locale_existante`, `_retirer_cle_serveur`, `_cle_locale` | `fabsuite_ed25519` et `fabsuite_ed25519.pub` (4 endroits) | `modes.CLE_SSH_NOM` (+ `.pub` dérivé) | Oui |
| 6 | `fabsuite_ssh_gui.py` `CONFIG_PATH` | `.fabsuite_ssh_gui.json` | `modes.FICHIER_CONFIG_GUI` | Oui |
| 7 | `fabsuite_ssh_gui.py` `CACHE_CORE_FILES`, `analyser_cache_lanceur` | `web/index.html`, `web/js/app.js`, `cache-manifest.json` | Supprimés en v2.70 avec le cache local ; les chemins viennent de `modes.FICHIER_INDEX_WEB` / `FICHIER_APP_JS` | Oui (retiré) |
| 8 | `fabsuite_ssh_gui.py` cache, workspace, icône | `FabSuite`, `ssh-gui`, `FabLabSuite`, `fabsuite.ico` | Cache et workspace supprimés en v2.70 ; `modes.DOSSIER_CACHE_LANCEUR`, `SOUS_DOSSIER_SECOURS_LANCEUR`, `DOSSIER_ICONE_LOCAL`, `ICONE_FABSUITE_NOM` | Oui |
| 9 | `fabsuite_ssh_gui.py` raccourci et commandes PowerShell | `FabLab Suite.lnk`, cible `powershell.exe`/`pwsh.exe`, icône `powershell.exe,0`, commande `powershell` (6 endroits) | `modes.RACCOURCI_BUREAU_NOM`, `RACCOURCI_BARRE_TACHES_DOSSIER`, `RACCOURCI_MENU_DEMARRER_DOSSIER` et constantes locales `SHELL_WINDOWS`, `SHELLS_WINDOWS`, `SHELL_COMMANDE` | Oui |
| 10 | `fabsuite_ssh_gui.py` `GUI_INSTANCE_MUTEX_NAME` | `Local\FabLabSuiteGui` | `modes.GUI_MUTEX_NAME` (le PowerShell garde son littéral de bootstrap, vérifié par test) | Oui |
| 11 | `fabsuite_ssh_gui.py` workspace local | `FABSUITE_LOCAL_WORKSPACE` (variable et message) | `modes.ENV_LOCAL_WORKSPACE` | Oui |
| 12 | `fabsuite_ssh_gui.py` lanceur Windows | `FABSUITE_LAUNCH_CHANNEL/SOURCE/VERSION/LOCAL_IGNORED` | `modes.ENV_LAUNCH_*` | Oui |
| 13 | `fabsuite_ssh_gui.py` sauvegarde | `$HOME/backup-fabsuite` (3 endroits et 2 scripts embarqués) | `modes.DOSSIER_BACKUP_HORS_SITE` | Oui |
| 14 | `fabsuite_ssh_gui.py` certificat local | `/etc/caddy/custom/cert.pem`, `key.pem`, clés `TLS_CERT_FILE`/`TLS_KEY_FILE` | `modes.CHEMIN_CERT_LOCAL`, `CHEMIN_KEY_LOCAL`, `ENV_TLS_CERT_FILE`, `ENV_TLS_KEY_FILE` | Oui |
| 15 | `fabsuite_ssh_gui.py` `_repair_port_conflicts`, `_repair_certificate` | ports `80`/`443` et clés `TLS_HTTP_PORT`/`TLS_HTTPS_PORT`, sonde `:443` | `modes.PORT_HTTP_DEFAUT`, `PORT_HTTPS_DEFAUT`, `ENV_TLS_HTTP_PORT`, `ENV_TLS_HTTPS_PORT` | Oui |
| 16 | `fabsuite_ssh_gui.py` lecture/écriture d'environnement | `FABSUITE_DOMAINE`, `FABSUITE_EXPOSITION`, `FABSUITE_OIDC_ENABLED`, `FABSUITE_OIDC_ISSUER`, `TLS_HOST`, `FABSUITE_BIND_IP`, `fabsuite_local_ip` | Constantes déjà présentes dans `modes` | Oui |
| 17 | `fabsuite_ssh_gui.py` postes de comptoir | `comptoir_admin.py`, dossier `comptoir`, `FABSUITE_COMPTOIR_DIR`, `/fabsuite/poste/activer?poste=` | `modes.SCRIPT_COMPTOIR_ADMIN`, `DOSSIER_COMPTOIR`, `ENV_COMPTOIR_DIR`, `CHEMIN_ACTIVATION_POSTE` | Oui |
| 18 | `fabsuite_ssh_gui.py` `_update_without_backup_worker` | `FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1` | `modes.ENV_UPDATE_ALLOW_UNVERIFIED_BACKUP` | Oui |
| 19 | `fabsuite_ssh_gui.py` messages d'action | `run_fabsuite_ssh.ps1` dans 3 messages | `modes.SCRIPT_LANCEUR` (texte affiché identique) | Oui |
| 20 | `fabsuite_ssh_gui.py` `OFFSITE_HEURE_DEFAUT` | `"12:30"` | `modes.HEURE_COPIE_HORS_SITE_DEFAUT` | Oui |
| 21 | `web/js/app.js` copie hors-site | `"12:30"` (2 replis) | `FABSUITE_OFFSITE_HEURE_DEFAUT`, synchronisé par test avec `modes` | Oui |
| 22 | `web/js/app.js` clé du poste | `~/.ssh/fabsuite_ed25519` dans le texte de repli | `FABSUITE_CLE_SSH_NOM`, synchronisé par test avec `modes` | Oui |
| 23 | `web/index.html` + `web/js/app.js` ports bêta | `3101, 5655, 5100, 5680 et 5690` écrits en dur dans l'aide | Générés depuis `FABSUITE_APPS` + `FABSUITE_PORT_OFFSET_BETA` ; même texte en repli HTML | Oui |
| 24 | `web/index.html` + `web/js/app.js` dossier bêta | `$HOME/fablab-suite-beta` dans la carte bêta | Rempli depuis `FABSUITE_BETA_DIR` ; même texte en repli HTML | Oui |
| 25 | `run_fabsuite_ssh.ps1` bootstrap | `$RepoOwner`/`$RepoName`, `$requiredFiles`/`$optionalFiles`, `docker-compose.yml`, liste des 5 dossiers | Bootstrap lu avant Python ; variables locales et tests de cache existants (déjà laissé dans l'audit précédent) | Non |
| 26 | `run_fabsuite_ssh.ps1` chemins/verrou/schéma | `Local\FabLabSuiteGui`, `FabSuite\secours-hors-ligne`, `secours.json`, `$cacheSchemaVersion = 70`, `FABSUITE_LOCAL_WORKSPACE`, `FABSUITE_LAUNCH_*` | Littéraux de bootstrap sans import Python ; alignés sur `modes` et vérifiés par les tests de synchronisation | Non |
| 27 | `fabsuite_ssh_gui.py` `_installer_local_files` | liste littérale des 9 fichiers du paquet | Lue littéralement par `test_launcher_cache_modules.py` et le script PowerShell (déjà laissé dans l'audit précédent) | Non |
| 28 | `web/index.html` valeurs statiques | `value="~/fabsuite-installer"`, `value="12:30"`, placeholder Keycloak `26.0`, `kcadmin`/`master`/`fabsuite`/`admin`, titre `FabSuite Installer`, exemples IP/clé | Repli ou texte statique ; écrasés par l'état backend ou purement rédactionnels ; titre et replis principaux verrouillés par test de synchronisation | Non |
| 29 | `web/js/app.js` exemples | `192.168.1.65`, port `8080`, `mawheart.fr`, `https://exemple.invalid/hook/fabsuite`, `https://discord.com/api/webhooks/...` | Exemples pédagogiques volontairement fixes (déjà laissé dans l'audit précédent) | Non |
| 30 | `fabsuite_ssh_gui.py` exemples et textes | `loritz@192.168.1.74`, `192.168.1.50`, `mawheart.fr`, `~/.ssh/id_ed25519`, `admin / 1234` | Messages d'aide/erreur, contenu éditorial | Non |
| 31 | GUI + JS actions internes | `enable-https-local`, `https-local-status`, `renew-https-local`, `disable-https-local`, `configure-domaine`, `fabsuite.raccourciPropose` | Contrat entre helper, Eel et page ; noms d'API imposés, un seul endroit par côté | Non |
| 32 | `fabsuite_ssh_gui.py` commandes système | `journalctl`, `schtasks`, `curl`, `openssl`, `docker`, `python3`, `bash` | Noms d'outils et syntaxe shell imposés, locaux aux commandes distantes | Non |
| 33 | `fabsuite_ssh_gui.py` prose, docstrings, commentaires | noms d'apps/scripts dans des textes non fonctionnels | Contenu éditorial, sans effet sur les valeurs envoyées (déjà laissé dans l'audit précédent) | Non |
| 34 | `web/index.html` prose et aide | mentions des cinq apps, ports 80/443 en texte, textes Keycloak/comptoir | Contenu éditorial (déjà laissé dans l'audit précédent) | Non |
| 35 | GUI + JS valeurs de modes | `local-only`, `local`, `https-local`, `domaine`, `sso` dans les comparaisons | Identifiants de contrat partagés avec le JS, la page et le helper ; référencés par `modes.EXPOSITIONS`/`CONNEXIONS` pour la validation, mais recopiés dans les comparaisons locales ; les changer demande une bascule coordonnée | Non |

## Vérifications

- Nouveau test `tests/test_audit_valeurs_en_dur_gui.py` : 25 tests OK
  (synchronisation Python ↔ JS ↔ HTML ↔ `suite_admin.py` ↔
  `run_fabsuite_ssh.ps1`, plus pilote Node `tests/js/audit_gui_check.js` pour
  les textes générés dans le DOM).
- Audit précédent `test_audit_valeurs_en_dur.py` : OK.
- Tests lanceur (`test_launcher_*.py`) : 73 OK (28 ignorés localement sans
  `pwsh`). Tests des modes de connexion : `test_modes_harmonisation.py`
  18 OK, `test_config_modes.py` 15 OK, `test_gui_simple_mode.py` 20 OK,
  `test_adresses*.py` 22 OK, `test_bascule.py` 20 OK, `test_keycloak.py`
  95 OK, `test_installation_flow.py` 14 OK, `test_suite_no_home_icon.py`
  4 OK, `test_ssh_gui_suite_admin.py` 48 OK.
- Scénarios Playwright existants (`python tests/e2e/run_smoke.py`) : OK sur
  ce poste, y compris les références visuelles (aucune application modifiée).
  Ces scénarios couvrent les cinq applications, pas la page du lanceur ; la
  page du lanceur est couverte par le pilote Node `audit_gui_check.js`, sans
  test navigateur dédié.
- `ruff check` sur les fichiers modifiés, `py_compile`, `node --check` sur le
  JS et le pilote Node : OK. `run_fabsuite_ssh.ps1` se parse sans erreur sous
  Windows PowerShell 5.1 et reste ASCII sans BOM (`test_launcher_console.py`).
- Échecs locaux Windows préexistants, sans lien avec ce diff : tests qui
  appellent `bash`/WSL absent (`test_ssh_key_install`, `test_tls_local`,
  `test_first_run`, `test_ssh_gui_backup`, `test_beta_channel`), permissions
  `0600` non applicables sous Windows (`test_persistance_connexion`,
  `test_tls_local`), lecture de dossier non inscriptible
  (`test_offsite_pull`), encodage console `Comptoir prêts`
  (`test_gui_comptoir_card`), `os.geteuid` absent (`test_backup_states_js`),
  tests git réels (`EcartVersionDepotsReelsTest`), verrou POSIX
  (`test_pannes`).
- `pwsh` est absent de ce poste : les tests PowerShell réels restent exécutés
  par la CI (`Script PowerShell (pwsh)`).
- Aucun test Playwright ni test UI navigateur n'a été ajouté ou modifié :
  aucune capture avant/après n'est donc nécessaire. La génération des textes
  bêta dans la page est couverte par le pilote Node `audit_gui_check.js`.
