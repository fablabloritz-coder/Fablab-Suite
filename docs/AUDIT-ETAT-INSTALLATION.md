# Audit de l'état d'installation de la suite

Date : 26/12/2026 — branche `fix/audit-etat-installation`, base `main` (`9305f44`).

Périmètre : scripts shell et PowerShell, modules du lanceur Python et pages du
GUI (`web/`). But : chaque information d'installation ou de déploiement est lue
là où elle est écrite une seule fois (fiche d'état `fabsuite-install-state.json`
ou registre `fabsuite_modes.py`), jamais recalculée ni recopiée.

Rappel : GlitchTip, Dozzle, Keycloak et les données du lycée ne sont pas touchés
par cette vague. Aucun conteneur n'a été redémarré.

## Résumé par catégorie

### 1. Ports

- **Corrigé** : `run_audit()` lit les cinq ports dans la fiche d'état, puis
  dans le fichier d'environnement, et ne garde les jetons générés que comme
  valeur par défaut d'une installation neuve. Le motif `ss`/`netstat` est
  construit avec ces variables.
- **Corrigé** : `suite_tests.py` dérive les ports de `fabsuite_modes.APPS` au
  lieu de recopier 3001, 5555, 5000, 5580, 5590.
- **Corrigé** : le message du routeur NPM dans `fabsuite_repairs.py` utilise le
  port lu (`router_port`) ou `modes.PORT_ADMIN_NPM` (81), surchargeable par
  `FABSUITE_NPM_ADMIN_PORT`.
- **Laissé (normal)** : `scripts/modeles/*.in` et `fabsuite-ubuntu.sh` généré
  contiennent des jetons remplacés par `fabsuite_deploiement.py` depuis le
  registre. Ce sont les valeurs par défaut d'une installation neuve, pas une
  source parallèle. `smoke_test_apps.py` utilise des ports locaux fixes pour son
  banc de test isolé (FabBoard 5560, FabHome 3000) : ce n'est pas l'état d'une
  installation.

### 2. Noms de conteneurs et de projets Compose

- **Corrigé** : `run_audit()` lit le conteneur FabBoard dans la fiche
  (`fiche_valeur_app fabboard container`) ; `run_cleanup_safe()` lit les noms de
  conteneurs dans la fiche avec repli sur les jetons.
- **Corrigé** : `_repair_docker_candidates`, `_repair_container_details`,
  `_repair_all_container_ports`, `_repair_current_project`,
  `_repair_current_container_names`, `_repair_est_suite`,
  `_repair_port_conflicts` et `_repair_app_du_conteneur` utilisent les noms de
  la fiche, puis le registre (`modes.PROJET_STABLE`, `modes.MARQUES_SUITE`,
  `modes.CONTAINER_BETA_SUFFIX`) au lieu de `fabsuite-{app}-1` ou des noms
  recopiés.
- **Laissé (normal)** : les noms de conteneurs internes des applications et
  l'agent (`fabsuite-keycloak`, `fabsuite-admin-agent`) viennent déjà de
  `fabsuite_modes` ; les Compose générés gardent leurs jetons.

### 3. Moteur Docker et sockets

- **Corrigé** : `_repair_docker_candidates` et le reste de la réparation lisent
  `docker_host` dans la fiche avant l'environnement puis le socket snap ;
  `_docker_distant(commande, moteur)` et `_repair_all_container_ports(fiche)`
  passent le moteur retenu à chaque commande Docker.
- **Corrigé** : `run_audit()` lit le moteur dans la fiche (`fiche_moteur_docker`)
  avant de deviner un socket ; `regenerer_fiche_etat()` conserve le moteur lu
  dans le fichier d'environnement ou la fiche ; `_health_fiche()` régénère la
  fiche quand son `docker_host` diverge du `.env`, et `_repair_switch_docker()`
  met la fiche à jour après une bascule de moteur.
- **Corrigé** : `suite_entretien.py` lit le moteur dans `DOCKER_HOST`, puis dans
  la fiche (`FABSUITE_FICHE_FILE` ou `~/fabsuite-install-state.json`), puis dans
  le socket snap historique.
- **Corrigé** : `fabsuite_demarrage.py` lit `docker_host` dans la fiche quand le
  fichier d'environnement ne porte pas `DOCKER_HOST` ; le moteur affiché est
  celui réellement interrogé.
- **Corrigé** : `fabsuite_beta.py` nomme le premier socket connu depuis
  `modes.SOCKETS_DOCKER` dans son message de panne.
- **Laissé (justifié)** : `scripts/docker_suite_host.sh` est un bootstrap
  autonome envoyé seul avant toute fiche : il essaie `FABSUITE_DOCKER_HOST`,
  `DOCKER_HOST`, puis la liste historique des sockets. Le préfixe
  `DOCKER_DISTANT` reste le dernier repli quand aucun moteur n'est fourni ni
  dans la fiche ; toutes les lectures qui disposent de la fiche passent
  désormais le moteur.

### 4. Canal stable / bêta

- **Corrigé** : `fabsuite_demarrage._canal_beta_actif` lit le marqueur
  `fabsuite-active-channel`, puis la fiche d'état (`channel`). Les conteneurs
  `-beta` ne sont plus une source : un conteneur bêta oublié ne change plus le
  canal, ni dans le contrôle de démarrage, ni dans l'écran simple, ni dans
  l'administration.
- **Corrigé** : `beta_status` du GUI calcule le canal actif depuis le marqueur,
  puis depuis la fiche ; sans marqueur ni fiche, le canal est inconnu (l'écran
  simple ne marque aucun canal actif, et la mise en route, la bascule et
  l'administration refusent d'agir).
- **Laissé (normal)** : `FABSUITE_CHANNEL` dans le fichier d'environnement reste
  lu par les applications pour leur bandeau bêta ; ce n'est pas la source du
  canal actif du lanceur.

### 5. Adresses et URL

- **Corrigé** : `run_audit()` sonde exactement l'URL `health_url` de la fiche
  (fonction `_check_host_health_url`) et prend la base worker/URL hôte dans
  `local_url` de la fiche, avec repli sur le port lu dans la fiche.
- **Corrigé** : `_repair_app_health` sonde `health_url` de la fiche ;
  `_repair_domain` utilise le port routeur et l'URL de santé FabHome de la
  fiche quand elle existe ; `_repair_router_container` utilise le moteur de la
  fiche.
- **Laissé (éditorial)** : les exemples `192.168.1.65`, `192.168.1.50`,
  `192.168.1.74` et `mawheart.fr` dans l'aide, les placeholders et les messages
  de documentation ne représentent pas l'installation. Les URL internes des
  applications (`http://host.docker.internal:<port>`, `http://pretgo:5000`,
  `http://localhost:<port>` dans le conteneur) sont des défauts internes des
  applications, pas l'adresse d'installation du serveur.
- **Laissé (normal)** : `FABSUITE_APPS` dans `web/js/app.js` est un miroir
  déclaré de `fabsuite_modes.APPS`, déjà vérifié par les tests de
  synchronisation ; les ports bêta affichés par `web/index.html` sont recalculés
  depuis ce miroir au chargement et le test GUI vérifie la valeur par défaut.

### 6. Sondes et caches

- **Corrigé** : le cache d'adresse publique `_repair_public_ip` a désormais une
  péremption (`modes.CACHE_ADRESSE_PUBLIQUE_SECONDES = 60` s) ; passé ce délai,
  l'adresse est relue. Un échec n'est pas gardé indéfiniment.
- **Corrigé (27/12/2026, interface v2.70)** : le cache disque du lanceur Windows
  (`FabSuite\ssh-gui`) et le clone `FabSuite\workspace` ont été supprimés. En
  ligne, `run_fabsuite_ssh.ps1` télécharge à chaque lancement l'interface du
  canal installé dans un dossier temporaire unique, vérifie version et
  empreinte, puis supprime ce dossier en `finally`. Aucune copie locale
  persistante ne peut imposer une ancienne interface.
- **Vérifié** : la santé ne garde pas de résultat de sonde sans le rattacher à
  sa lecture.
- **Laissé (normal)** : le secours hors ligne `FabSuite\secours-hors-ligne`
  (`secours.json`, schéma `CACHE_SCHEMA_LANCEUR = 70`) reste sur le disque comme
  filet en cas de panne réseau. Il est remplacé après chaque téléchargement en
  ligne vérifié, n'est jamais lu quand GitHub répond, et son utilisation est
  affichée en clair comme « non vérifiée ».

### 7. Erreurs annoncées sans preuve

- **Corrigé** : `fabsuite_repairs._docker_problems` ajoute le problème
  `docker-unknown` quand la lecture du moteur échoue : le message dit « L'état
  du moteur des applications n'a pas pu être lu » au lieu d'annoncer un moteur
  arrêté. Les gardes de `fabsuite_health.py` (`containers_error`, `apps_error`)
  faisaient déjà de même.
- **Corrigé** : `build_repair_report` renvoie `fiche_note` quand la fiche a été
  régénérée ; l'écran de réparation simple affiche la note dans
  `#simpleRepairFiche`, même quand il n'y a aucun problème, au lieu de la perdre.
- **Corrigé** : le badge Keycloak affiche « État inconnu » quand la réponse ne
  porte pas d'état, au lieu de supposer « Arrêté ».
- **Laissé (normal)** : les messages « vérification impossible » de la santé
  listent déjà la cause lue ; ils ne concluent pas à une panne.

### 8. Chemins et fichiers d'un autre dossier

- **Corrigé** : `beta_status` et `_simple_env_path` lisent l'environnement et la
  fiche du dossier du canal actif ; la fiche bêta laissée dans l'ancien dossier
  bêta ne change pas le canal quand le marqueur de `$HOME` désigne le stable.
- **Corrigé** : `_repair_chemin_normalise` conserve les chemins POSIX distants
  (`/home/...`) même quand le GUI tourne sous Windows ; les chemins de la fiche
  ne sont plus réécrits en chemins Windows.
- **Corrigé** : `_repair_docker_candidates`, `_repair_ports` et les noms de
  conteneurs utilisent les chemins/noms de la fiche du canal actif.
- **Laissé (normal)** : `fabsuite_keycloak.py` lit encore `keycloak/.env` puis
  le `.env` d'installation pour retrouver des secrets et volumes partagés par
  conception entre stable et bêta ; ce n'est pas un marqueur de canal.

## Valeurs par défaut documentées

| Valeur | Source unique | Surcharge |
|---|---|---|
| Projet Compose stable | `modes.PROJET_STABLE = "fabsuite"` | — |
| Marques de conteneurs suite | `modes.MARQUES_SUITE` | — |
| Port admin NPM | `modes.PORT_ADMIN_NPM = 81` | `FABSUITE_NPM_ADMIN_PORT` |
| Péremption cache IP publique | `modes.CACHE_ADRESSE_PUBLIQUE_SECONDES = 60` | — |
| Version du secours hors ligne | `modes.CACHE_SCHEMA_LANCEUR = 70` / `$cacheSchemaVersion = 70` | — |
| Ports et conteneurs des apps | `modes.APPS` / jetons de `fabsuite_deploiement.py` | fiche d'état, puis fichier d'environnement |

## Tests ajoutés

- `tests/test_audit_etat_installation.py` : huit tests, un par catégorie
  (`test_01` à `test_08`), dont la lecture du moteur de la fiche par l'audit et
  la régénération quand fiche et `.env` divergent.
- `tests/test_simple_repairs.py` : affichage de la note de fiche régénérée.
- `tests/js/simple_repair_check.js` : scénarios `fiche` et `ficheVide`.
- Tests existants mis à jour pour le nouveau contrat : canal actif piloté par
  le marqueur/la fiche (`test_demarrage.py`, `test_beta_channel.py`) et
  téléchargement sans cache / secours hors ligne
  (`test_launcher_cache_modules.py`, `test_launcher_cache_refresh.py`,
  `test_launcher_gui_version.py`).

## Vérifications et limites

- Vérifié localement : `ruff check .`, `generer_deploiement.py --check`,
  `bash -n` sur les deux helpers, `node --check web/js/app.js`, tests ciblés
  Python/JS, capture Playwright de la note `simpleRepairFiche` et contrôle du
  texte/style calculés du badge Keycloak « État inconnu » (panneau masqué,
  donc pas de capture de ce badge).
- Non vérifié : aucun essai réel sur `servlefchr` dans cette vague (lecture
  seule locale, aucun conteneur redémarré). Les tests qui invoquent `bash` sous
  Windows (WSL) échouent pour une raison d'environnement déjà connue ; la CI
  Linux reste la validation de référence. Le parcours complet de réparation
  réelle sur serveur n'a pas été rejoué.

## Extension : section facultative `outils` (carte Outils)

La fiche d'état accepte une section facultative `outils` (liste). Chaque entrée
porte `id` (`glitchtip`, `dozzle`, `beszel`, `diun`, `healthchecks` installé,
plus `scrutiny` accepté par le schéma mais non installé), `label`, `containers`,
`port` (ou `null` sans page web), `local_url`, `health_url` / `health_kind`
(sonde exacte), et facultativement `description` (texte court, 200 caractères
maximum, sans caractère de contrôle), `log_container`, `logs_viewer`, `backup`
et `reinitialisation`. Un outil non installé est simplement absent de la liste.
Une fiche sans section `outils` reste valide (compatibilité).

- Le fichier déclaratif serveur `~/fabsuite-installer/outils.json` (ou
  `--outils <chemin>`) est lu par `fabsuite_fiche.py regenerer` ; il est
  optionnel et cherché à côté du fichier d'environnement, puis dans
  `~/fabsuite-installer` (canal bêta compris). La bascule stable/bêta conserve
  la section `outils` dans la fiche. Aucune valeur d'adresse, de port ou de
  conteneur n'est codée dans le GUI ni dans `fabsuite_outils.py`.
- `fabsuite_outils.py` lit le moteur Docker (`docker_host`), les conteneurs,
  l'URL locale, la sonde et la `description` dans la fiche. Il n'utilise que
  des noms de conteneurs listés pour l'outil concerné ; la sonde HTTP est
  exactement `health_url`. Un moteur injoignable, un conteneur introuvable ou
  une sonde en échec donne `unknown` / « état inconnu », jamais `stopped` /
  « arrêté ». La carte affiche `description` sous le nom de l'outil ; une
  description absente ou vide n'ajoute aucun texte et la ligne reste lisible.
  La description des nouveaux outils (`scrutiny` pour plus tard) est fournie
  par la fiche, jamais par le GUI.
  Seul un conteneur arrêté donne `stopped`. Fiche absente ou illisible :
  `unknown` avec proposition de régénérer. « Rafraîchir » force la
  régénération de la fiche pour relire `outils.json`.
- `outils_status`, `outils_restart`, `outils_backup`,
  `outils_reset_password`, `outils_open_url` et `outils_open_logs` exposés par
  `fabsuite_ssh_gui.py` lisent la fiche avant toute action. La réinitialisation
  transmet le nouveau mot de passe au conteneur par l'entrée standard (jamais
  en argument de commande), écrit le fichier déclaré en 600 et ne renvoie
  jamais le mot de passe dans sa réponse ni dans le journal.
- Tests : `tests/test_fiche.py` (description présente, absente, vide, invalide,
  outil inconnu refusé), `tests/test_outils.py` (description transmise ou
  absente, outil inconnu refusé), `tests/test_gui_entretien.py` et
  `tests/js/outils_check.js` (description affichée, vide/absente sans texte,
  outil inconnu du GUI rendu génériquement).
- Captures Playwright : `tools/gui_capture/capture_carte_outils.py` vers
  `docs/captures/carte-outils/`.

### Healthchecks (surveillance des tâches) et décision Scrutiny

- **Healthchecks** est installé sur `servlefchr` dans `/home/steven/healthchecks`
  (`compose.yml`, `.env` et `data/` en 600/700, image
  `healthchecks/healthchecks:v5.0.3`, port 5803, SQLite `/data/hc.sqlite`,
  `mem_limit: 384m`, `GUNICORN_WORKERS=2`). Il est déclaré dans
  `~/fabsuite-installer/outils.json` (conteneur `healthchecks`, port 5803,
  `local_url`/`health_url` sur 127.0.0.1, `log_container: healthchecks`, sans
  `backup` ni `reinitialisation`) puis relu dans la fiche d'état. Mémoire
  mesurée après démarrage : 207 à 260 Mio pour une limite de 384 Mio ; RAM
  disponible 3,1 à 3,2 Gio (3,4 Gio avant l'installation).
- **Alertes sans compte ni courriel** : aucun `EMAIL_HOST` n'est configuré ; le
  canal e-mail par défaut a été supprimé. Un canal natif **ntfy.sh** (sans
  compte, topic aléatoire non devinable) reçoit les alertes de panne (priorité
  haute) et de retour en marche (priorité basse). Le topic et l'adresse se
  lisent dans `/home/steven/healthchecks/identifiants-admin.txt` (600) et dans
  l'interface Healthchecks (Integrations). L'état des checks reste aussi visible
  sur `http://192.168.1.65:5803`.
- **Checks et pings émis par le serveur** : « Sauvegarde FabLab Suite »
  (`30 3 * * *`, Europe/Paris, grâce 1 h) est pingé par
  `fabsuite-backup.service` via l'action `backup` du helper
  (`FABSUITE_HEALTHCHECKS_BACKUP_URL` dans `fabsuite-ubuntu.env` ; `/fail` en
  cas d'échec, jamais de changement du code de sortie) ; « Reboot hebdo »
  (`0 3 * * 0`, grâce 1 h) est pingé par le script `ping-reboot.sh` lancé par
  cron `@reboot` uniquement dans la fenêtre dimanche 03:00–05:30 ; « Espace
  disque » (`*/15 * * * *`, grâce 5 min) est pingé par `ping-disque.sh` (racine
  non en lecture seule et occupation < 90 %). Limite : Healthchecks tourne sur
  le même serveur ; si `servlefchr` est complètement arrêté, il ne peut pas
  envoyer lui-même l'alerte ntfy.
- **Scrutiny refusé** : le disque NVMe unique (`nvme0n1`, WDC PC SN520) n'est pas
  lisible en SMART depuis l'hôte (`smartctl` absent, `/dev/nvme0` réservé à
  root, steven hors groupe `disk`). Les exigences NVMe de Scrutiny imposent
  `--device=/dev/nvme0` et `CAP_SYS_RAWIO` + `CAP_SYS_ADMIN` : conteneur
  privilégié, refusé. Alternative sans privilèges mise en place : check
  Healthchecks « Espace disque » ; une lecture SMART réelle nécessiterait
  l'installation de `smartmontools` sur l'hôte avec accord root explicite.
- Tests dédiés : `tests/test_outils.py` (Healthchecks présent / absent /
  injoignable, Scrutiny absent / injoignable) et `tests/js/outils_check.js`.
- Limites de vérification : le ping `@reboot` réel n'a pas encore été observé
  (script lancé hors fenêtre, puis avec une date simulée dimanche 03:01 pour
  valider le ping ; le reboot réel est attendu dimanche à 03:00) ; le chemin
  `/fail` du backup n'a pas été provoqué sur le serveur (seul le succès réel
  est vérifié, le `/fail` est couvert par test) ; l'échec de `ping-disque.sh`
  n'a pas été provoqué ; le canal ntfy a été testé par un aller-retour
  DOWN/UP manuel sur « Espace disque », qui laisse deux messages de test dans
  le topic ; la carte a été contrôlée par capture Playwright et statut backend
  réel, pas ouverte dans la fenêtre GUI.

### Comptes préconfigurés des outils (27/12/2026)

- **Fichier unique** : `~/fabsuite-installer/outils-entretien.json` (droits 600),
  au format `{"schema": 1, "mis_a_jour": "...", "outils": {"<id>": {"url",
  "identifiant", "mot_de_passe", "cree_le", "note"}}}`. Il est écrit de façon
  atomique par `fabsuite_outils.py` et n'est jamais journalisé. Chaque outil
  d'`outils.json` peut déclarer `comptes.fichier` (fichier texte avec les labels
  `Utilisateur`, `Compte`, `Email`, `Mot de passe`, première ligne `Outil - URL`).
  À chaque lecture du statut des outils (rafraîchissement dans le GUI), le
  serveur importe automatiquement ces fichiers si le registre manque ou si un
  fichier déclaré est plus récent ; la commande `sync-credentials` fait le même
  import à la demande. Aucune commande terminal n'est nécessaire pour créer ou
  mettre à jour le registre.
- **État réel sur `servlefchr` (27/12/2026)** :

  | Outil | Accès | Compte enregistré | Source |
  | --- | --- | --- | --- |
  | GlitchTip | connexion obligatoire | `admin@fabsuite.local` (superuser, membre owner de l'organisation `Admin`) | `~/glitchtip/identifiants-admin.txt` (600) |
  | Dozzle | connexion obligatoire (`DOZZLE_AUTH_PROVIDER: simple`, redirection `/login`) | `dozzle_efae43` | `~/dozzle/identifiants.txt` (600), hachage dans `data/users.yml` (600) |
  | Beszel | connexion obligatoire pour l'administration | `admin@servlefchr.local` | `~/beszel/identifiants.txt` (600) |
  | Healthchecks | connexion obligatoire (redirection `/accounts/login/`) | `s.lefrancois54@gmail.com` (superuser) | `~/healthchecks/identifiants-admin.txt` (600) |
  | Diun | pas de page web | aucun compte | — |

- **GlitchTip : compte dédié plutôt que le compte personnel de Steven.**
  Avant, seul `s.lefrancois54@gmail.com` existait (non superuser) et son mot de
  passe n'était enregistré nulle part ; le bouton « Réinitialiser le mot de
  passe » aurait changé le mot de passe personnel de Steven. Le compte
  `admin@fabsuite.local` a donc été créé le 27/12/2026 (superuser, role owner
  dans l'organisation `Admin`, 5 projets). Le compte personnel de Steven reste
  actif et intact. Le bouton de réinitialisation cible désormais le compte
  dédié et met à jour à la fois `~/glitchtip/identifiants-admin.txt` et
  `~/fabsuite-installer/outils-entretien.json`.
- **Console Keycloak (`kcadmin`)** : déjà affichée et copiable dans la vue
  « Connexion » (vue Connexion, carte Keycloak), elle reste dans
  `keycloak/config.json` (600) et n'est pas dupliquée dans le registre des
  outils.
- **GUI** : `outils_status` renvoie seulement `has_credentials`, `identifiant`
  et `credentials_created_at` (jamais le mot de passe). Un bouton
  **Identifiants** apparaît à côté d'**Ouvrir** pour chaque outil qui a un
  compte ; au clic, `outils_credentials` lit le registre côté serveur avec
  `log_output=False` et renvoie adresse, identifiant, mot de passe et date.
  Le mot de passe reste masqué jusqu'au clic sur « Afficher le mot de passe »
  (ou « Copier le mot de passe ») ; la fermeture du panneau efface le champ.
  La réinitialisation d'un mot de passe met à jour le registre par défaut et
  le GUI affiche un avertissement si ce n'est pas possible.
- Sauvegardes serveur : `outils.json.bak-20261227-145743-comptes` et
  `fabsuite-install-state.json.bak-20261227-145743-comptes` (600). Aucun
  conteneur redémarré, aucune donnée du lycée touchée.
- Tests : `tests/test_outils.py` (registre 600, schéma, import, statut sans
  mot de passe, réinitialisation qui met à jour le registre, CLI),
  `tests/test_fiche.py` (`comptes.fichier` valide/invalide),
  `tests/test_gui_entretien.py` (`outils_credentials`, `--comptes`, mode local),
  `tests/js/outils_check.js` (bouton, panneau, mot de passe masqué, copie,
  fermeture) et `tools/gui_capture/capture_comptes_outils.py`.

### Réinitialisation des mots de passe des outils (27/12/2026)

- **Un seul endroit** : dans Entretien > Outils, chaque outil avec compte et
  méthode a le bouton « Réinitialiser le mot de passe <outil> » à côté de
  « Identifiants ». Le panneau « Identifiants » sert à consulter, le bouton à
  modifier ; les deux lisent et écrivent le même registre
  `~/fabsuite-installer/outils-entretien.json` (600).
- **Mécanismes génériques** déclarés dans `reinitialisation` d'`outils.json`
  (API fiche 3, outils API 3 ; aucun nom d'outil en dur dans
  `fabsuite_outils.py`) :

  | Outil | Type | Fonctionnement réel | Redémarrage |
  | --- | --- | --- | --- |
  | GlitchTip | `django` (`workdir: /code`) | `manage.py shell` dans `glitchtip-web` : `set_password` + `check_password` sur le compte dédié | aucun |
  | Healthchecks | `django` (`workdir: /opt/healthchecks`) | `manage.py shell` dans `healthchecks` : `set_password` + `check_password` ; la ligne ntfy du fichier d'identifiants est conservée | aucun |
  | Dozzle | `bcrypt_yaml` | nouveau hash bcrypt dans `/home/steven/dozzle/data/users.yml` (600), vérification HTTP formulaire `/api/token`, rechargement à chaud puis redémarrage du seul conteneur `dozzle` si nécessaire ; ancien fichier restauré en cas d'échec | `dozzle` seulement si le rechargement à chaud ne suffit pas |
  | Beszel | `pocketbase` | API PocketBase : mise à jour de `users` et `_superusers` avec l'ancien mot de passe du registre, vérification des deux reconnexions, retour arrière en cas d'échec | aucun |

- **Jamais désaccordés** : le nouveau mot de passe est d'abord écrit dans le
  fichier d'identifiants et le registre (600, écriture atomique), puis appliqué
  dans l'outil ; si l'outil refuse, le fichier et le registre sont restaurés à
  l'identique. Si une restauration échoue (disque, droits, redémarrage), la
  réponse le dit explicitement au lieu d'affirmer que l'ancien mot de passe est
  revenu. La mise à jour Django est faite dans `transaction.atomic()` avec
  `select_for_update()` ; le délai du lanceur pour cette action est de 300 s
  (couvre un redémarrage Dozzle). La vérification du dossier d'identifiants ne
  crée jamais de dossier manquant. Le mot de passe n'est jamais renvoyé par
  `reset-password`, ni dans le statut, ni dans le journal ; le GUI l'affiche une
  seule fois via `outils_credentials` (`log_output=False`) avec « Copier le mot
  de passe » et « Fermer » (champ vidé).
- **Bouton désactivé avec raison** : si un outil a un compte mais pas de méthode
  applicable, `status` renvoie `can_reset_password=false` et
  `reset_password_reason` ; le bouton reste visible, désactivé, avec la raison
  à l'écran et en infobulle. Diun, sans compte, n'a pas ce bouton.
- **État réel sur `servlefchr` (27/12/2026)** : `outils.json` sauvegardé puis
  complété (`reinitialisation` pour Dozzle, Beszel, Healthchecks ; `workdir`
  pour GlitchTip et Healthchecks) ; `fabsuite-install-state.json` régénéré en
  API 3. Essai réel d'une réinitialisation par outil : ancien mot de passe
  refusé et nouveau accepté pour les quatre (GlitchTip : connexion HTTP
  allauth + CSRF 200 authentifié ; Dozzle : `POST /api/token` formulaire 200 ;
  Beszel : `users` et `_superusers` 200 ; Healthchecks : `POST
  /accounts/login/` puis redirection `/projects/`), fichier et registre égaux
  et en 600, `users.yml` en 600. **Aucun conteneur redémarré** (Dozzle a
  appliqué le nouveau hash à chaud), conteneurs du lycée inchangés.
- **Sauvegardes serveur** : `outils.json.bak-20261227-155541-reset` et
  `fabsuite-install-state.json.bak-20261227-155541-reset` (600).
- **Tests et captures** : `tests/test_outils.py` (`ReinitialisationOutilsTest`,
  `CarteOutilsFrontTest`), `tests/test_fiche.py` (validation des trois types),
  `tests/test_gui_entretien.py` (les quatre outils transmettent `--comptes` et
  `log_output=False`), `tests/js/outils_check.js` (bouton actif pour les quatre,
  bouton désactivé + raison, affichage unique, copie, fermeture sans fuite dans
  le statut, rollbacks bcrypt/PocketBase en échec signalés, dossier manquant non
  créé) ; captures `docs/captures/2026-12-27-reset-mots-de-passe-outils/`
  produites par `tools/gui_capture/capture_reset_mots_de_passe_outils.py`
  (extraction de l'archive `web` avant sans `extractall`).

## GlitchTip : erreurs des cinq apps

Les cinq applications envoient leurs erreurs non gérées à GlitchTip, projet par
projet dans l'organisation `Admin` : `fabhome`, `fabtrack`, `pretgo`, `fabboard`,
`fabinventory` (plateforme Python). Chaque application possède sa clé d'envoi
(DSN).

### Où est la DSN

- Source serveur : `/home/steven/glitchtip/dsn.json` (droits 600), objet JSON
  `{"fabhome": "http://...", ...}`.
- Fichier lu par le lanceur : `/home/steven/fabsuite-installer/fabsuite-ubuntu.env`
  (droits 600), variables `GLITCHTIP_DSN_FABHOME`, `GLITCHTIP_DSN_FABTRACK`,
  `GLITCHTIP_DSN_PRETGO`, `GLITCHTIP_DSN_FABBOARD`,
  `GLITCHTIP_DSN_FABINVENTORY`. Les fichiers Compose des cinq applications et le
  Compose racine transmettent uniquement la variable de l'application à son
  conteneur (`GLITCHTIP_DSN_FABHOME` pour le service `fabhome`, etc.). Aucune
  DSN n'est écrite dans le code.
- Sans variable, ou avec une valeur vide ou invalide, l'application démarre et
  fonctionne normalement : aucun envoi, aucune erreur et aucun bruit dans ses
  journaux.

### Changer une DSN

1. Dans GlitchTip (`http://192.168.1.65:5800`), organisation `Admin`, ouvrir le
   projet de l'application et copier sa DSN (format
   `http://<cle>@192.168.1.65:5800/<id_projet>`).
2. Reporter la valeur dans `/home/steven/glitchtip/dsn.json` (600) et dans la
   ligne `GLITCHTIP_DSN_<APP>=...` de
   `/home/steven/fabsuite-installer/fabsuite-ubuntu.env` (600), après sauvegarde
   de ce fichier. Ne jamais coller une DSN dans un ticket, un journal ou le
   dépôt.
3. Recréer uniquement l'application concernée (pas de reconstruction d'image si
   seul le secret change) :

   ```bash
   cd /home/steven/fablab-suite/FabHome   # ou Fabtrack, PretGo, FabBoard, FabInventory
   docker compose --env-file /home/steven/fabsuite-installer/fabsuite-ubuntu.env \
     up -d --no-deps fabhome
   ```

   Remplacer `FabHome` et `fabhome` par l'application ciblée (service
   `fabinventory` pour `FabInventory`). Vérifier ensuite que le conteneur est
   sain et que l'URL de l'application répond. Ne redémarrer ni Keycloak ni les
   outils de diagnostic.

### Lire une erreur

- Interface : ouvrir `http://192.168.1.65:5800`, organisation `Admin`, projet de
  l'application (`fabhome`, `fabtrack`, etc.). La liste montre le type d'erreur,
  le nombre d'événements et la dernière date ; le détail affiche la pile
  d'appels (fichier, fonction, ligne), la méthode et le chemin de la requête,
  ainsi que l'horodatage.
- Ce qui est envoyé : le type et le message filtré de l'exception, la pile
  d'appels, la méthode et le chemin de la requête (sans paramètres) et le nom de
  l'application. Ne sont jamais envoyés : corps et contenus de formulaires,
  paramètres de requête, en-têtes, cookies, jetons, mots de passe, variables
  locales, ni adresse IP. Les clés sensibles (`password`, `token`, `cookie`,
  `session`, `authorization`, `api_key`, `eleve`, `nom`, `prenom`,
  `formulaire`, etc.) sont remplacées par `[filtré]` ; les adresses de courriel,
  les affectations sensibles, les contenus entre guillemets et la fin du message après un mot-clé d'identité (élève, étudiant, nom, prénom, etc.) sont
  aussi filtrés.
- Fonctionnement : le module partagé `fabsuite_core/observabilite.py` écoute le
  signal Flask `got_request_exception` sans modifier les gestionnaires d'erreurs
  existants, puis envoie l'événement par HTTP direct à l'API store de GlitchTip
  avec la bibliothèque standard. Un thread daemon consomme une file bornée
  (32 événements), avec un délai de 2,5 s, une seule tentative et sans suivre de
  redirection. Si GlitchTip est lent ou arrêté, la requête de l'application
  n'attend pas ; les événements en excès sont abandonnés. Aucune boucle et
  aucune erreur ne remontent dans l'application.
- Tests : `tests/test_glitchtip.py` (DSN absente, DSN invalide, filtrage des
  champs sensibles, envoi HTTP direct, panne ou ralentissement sans blocage ni
  boucle) et parité des cinq copies de `fabsuite_core` par
  `tests/contract_fabsuite.py`.

### Validation sur servlefchr (27 décembre 2026)

- Cinq projets créés dans l'organisation `Admin` : `fabhome` (id 1), `fabtrack`
  (id 2), `pretgo` (id 3), `fabboard` (id 4), `fabinventory` (id 5), chacun avec
  une clé active. Les DSN sont dans `/home/steven/glitchtip/dsn.json` (600) et
  dans `fabsuite-ubuntu.env` (600, sauvegarde
  `fabsuite-ubuntu.env.bak-20261227-glitchtip-dsn`). Aucune DSN n'est affichée
  dans la documentation ni dans les journaux.
- Redémarrages successifs, une seule fois par application : `fabhome` (01:46:56),
  `fabtrack` (01:47:28), `pretgo` (01:48:00), `fabboard` (01:48:31),
  `fabinventory` (01:49:01), heure de Paris. Chaque conteneur recréé est
  `running/healthy`, l'URL locale répond `HTTP 200`, le manifeste expose la
  nouvelle version (`1.57.0`, `2.34.0`, `1.41.0`, `3.44.0`, `2.26.0`) et la
  variable DSN du conteneur est présente et valide (clé non affichée). Les
  journaux des cinq applications ne montrent aucune erreur au démarrage.
  Keycloak, son conteneur de base, l'agent d'administration et les outils de
  diagnostic (Dozzle, Beszel, Diun, Healthchecks, GlitchTip) n'ont pas été
  redémarrés.
- **Erreur réelle reçue dans GlitchTip** : une exception `RuntimeError`
  contrôlée a été levée dans FabHome le 27/12/2026 à 01:50:57 heure de Paris
  (route de vérification créée uniquement dans un processus de test en mémoire,
  aucun ajout au code déployé). L'événement a été reçu dans le projet `fabhome`,
  problème `short_id 1`, `event_id 86e58452-6074-4cbd-aa72-ffbdc5187dc7` :
  - `timestamp` de l'événement : `2026-12-27T00:50:57.010252+00:00` ;
  - reçu par GlitchTip : `2026-12-27T00:50:57.033000+00:00` ;
  - `first_event` du projet : `2026-12-27T00:51:00.334750+00:00` ;
  - message filtré : `Verification technique GlitchTip fabhome 2026-12-27
    password=[filtré] eleve=[filtré]` ;
  - requête enregistrée : `GET http://localhost/__verification_glitchtip_fabhome`
    (sans paramètres) ; aucun cookie, en-tête, contenu de formulaire, jeton ou
    valeur de test (`form-secret`, `NePasTransmettre`, `query-secret`,
    `cookie-secret`, `bearer-secret`) ne figure dans l'événement.
- Non vérifié sur le serveur : l'envoi réel d'une erreur non gérée depuis les
  quatre autres applications (le même module partagé et le même contrôle de DSN
  valide y sont déployés ; les tests unitaires couvrent le cas commun). Aucune
  capture d'interface n'est nécessaire, aucune interface n'a changé.

## Rotation des journaux Docker (27 décembre 2026)

Passe de redémarrages planifiés du 27/12/2026 entre 02:15 et 02:23 heure de
Paris, sur `servlefchr` uniquement : plafonner les journaux des conteneurs qui
restaient sans limite et recharger le filtre durci de GlitchTip dans les cinq
applications. Chaque conteneur a été recréé une seule fois, jamais deux en
parallèle. Aucune interface n'a changé : aucune capture n'est attendue.

### Plafonds ajoutés ou vérifiés

- `glitchtip-web`, `glitchtip-worker`, `glitchtip-postgres`, `glitchtip-redis` :
  bloc `logging` ajouté dans `/home/steven/glitchtip/compose.yml` (json-file,
  3 × 20 Mo). Les quatre conteneurs sont recréés un par un.
- `dozzle` : bloc ajouté dans `/home/steven/dozzle/compose.yml` (json-file,
  3 × 10 Mo). Conteneur recréé.
- Ces deux Compose (`glitchtip` et `dozzle`) vivent uniquement sur le serveur
  et ne font pas partie du dépôt ; une réinstallation depuis le dépôt ne
  rejoue donc pas ces deux plafonds.
- `fabinventory` : le bloc existait déjà dans le Compose racine ; il manquait
  dans le Compose d'application. Ajouté dans
  `scripts/modeles/FabInventory/docker-compose.yml.in`, régénéré dans
  `FabInventory/docker-compose.yml` et reporté dans le Compose serveur
  (json-file, 3 × 50 Mo). Conteneur recréé avec reconstruction de l'image.
- `healthchecks` : déjà plafonné (json-file, 3 × 10 Mo) et vérifié par
  `docker inspect` ; non recréé.
- `fabsuite-keycloak` et `fabsuite-keycloak-db` : déjà plafonnés (2 × 20 Mo).
  Aucune recréation nécessaire ; leurs `StartedAt` restent au 21/12/2026.
- Les autres conteneurs (`beszel`, `beszel-agent`, `diun`, les quatre applications
  déjà plafonnées, `fabsuite-admin-agent`) étaient conformes et n'ont pas été
  touchés. Total après la passe : 17 conteneurs sur 17 plafonnés, tous vérifiés
  dans `HostConfig.LogConfig`.

### Conteneurs recréés (heure de Paris)

`dozzle` 02:17:13 ; `glitchtip-postgres` 02:17:31 ; `glitchtip-redis`
02:17:42 ; `glitchtip-web` 02:18:01 ; `glitchtip-worker` 02:18:24 ;
`fabinventory` 02:19:40 ; `fabhome` 02:20:21 ; `fabtrack` 02:20:58 ;
`pretgo` 02:21:38 ; `fabboard` 02:22:16.

### Méthode sans perte et contrôles

- Avant toute recréation, les journaux courants des dix conteneurs concernés
  ont été exportés avec `docker logs --timestamps` dans
  `/home/steven/backups-journaux` (dossier 700, fichiers 600, 2,7 Mo), avec les
  sauvegardes des trois Compose modifiés et les relevés `avant-*` / `apres-*`.
  Aucun fichier de journal Docker en cours n'a été supprimé ni tronqué.
- Chaque recréation vise un seul service à la fois : `docker compose up -d
  --force-recreate --no-deps SERVICE` pour Dozzle et les quatre conteneurs
  GlitchTip, et `docker compose up -d --no-deps --build SERVICE` pour les cinq
  applications (le changement d'image déclenche la recréation et charge le
  module `observabilite.py` durci déjà présent dans la source serveur). Les
  volumes nommés ont été conservés (`glitchtip_pg_data`, `glitchtip_uploads`,
  bases SQLite des apps, `hc.sqlite` de Healthchecks) ; aucune donnée n'a été
  supprimée ni remplacée. Le seul ajout est le problème de test GlitchTip
  `short_id 2`.
- Après chaque recréation : état `healthy` attendu, contrôle `LogConfig` par
  `docker inspect`, test HTTP local. Après la passe : les cinq applications
  répondent `HTTP 200` avec leurs versions (`1.57.0`, `2.34.0`, `1.41.0`,
  `3.44.0`, `2.26.0`), la DSN de chaque conteneur est présente et valide (clé
  non affichée), et la fonction `_nettoyer_texte` appelée avec
  `Eleve Jean Dupont absent, password=secret123` renvoie `Eleve [filtré]` dans
  les cinq conteneurs.
- Les cinq projets GlitchTip, leurs problèmes et l'événement du 27/12 à 01:50
  sont toujours présents dans PostgreSQL après recréation ; l'endpoint OIDC
  local de Keycloak (`/realms/master/.well-known/openid-configuration`) répond
  `HTTP 200` et Healthchecks reste `healthy` avec `hc.sqlite` intact (332 Ko).
  Les journaux récents des cinq apps ne montrent aucune erreur.
- **Nouvelle erreur réelle reçue dans GlitchTip** : le 27/12/2026 à 02:22:54
  heure de Paris, depuis FabHome, avec une route éphémère en mémoire (aucune
  route ajoutée au code, `grep` vide). Projet `fabhome`, problème `short_id 2`,
  `event_id f89e677c-18fc-40f3-bf11-fb1bf308df0d`, timestamp
  `2026-12-27T01:22:54.638654+00:00`, `first_seen`
  `2026-12-27T01:22:54.670014+00:00`. Titre filtré : `RuntimeError:
  Verification filtre durci GlitchTip fabhome 2026-12-27 Eleve [filtré]`.
  Requête enregistrée : `GET http://localhost/__verification_glitchtip_fabhome`
  (sans paramètres, corps ni cookie) ; `Jean`, `Dupont` et `secret123` sont
  absents de l'événement. Cela confirme que le filtre durci est actif sur le
  serveur.

### Mesures et restes

- Mémoire hôte (`free -m`) : 2 622 Mio utilisés avant, 2 583 Mio après ;
  disponible 3 251 → 3 291 Mio. `docker stats` : les cinq apps passent de
  327,1 à 280,3 Mio au total ; les quatre conteneurs GlitchTip de 343,8 à
  328,4 Mio ; Dozzle de 11,1 à 10,8 Mio.
- Disque `/` : 48 G utilisés sur 98 G (51 %), 46 G disponibles avant et après
  (arrondi). `docker system df` : images 267 → 272 (19,63 → 19,81 Go), cache
  de construction 1 116 → 1 136 entrées (17,43 → 17,60 Go), volumes 153,6 →
  154 Mo, sauvegardes de journaux 2,7 Mo. Aucun nettoyage de volumes n'a été
  fait.
- Reste à plafonner sur `servlefchr` : aucun conteneur (17/17). Tout nouveau
  conteneur doit recevoir le bloc `logging` json-file avec `max-size` et
  `max-file` dans son Compose avant création. La méthode pour refaire une
  passe et l'état détaillé sont dans `/home/steven/rotation-journaux.md` sur le
  serveur.

## Bilan de santé, sauvegarde des outils et reconstruction (27 décembre 2026)

### Tableau des composants

Contrôles du 27/12/2026 vers 03:10 (heure de Paris), après le reboot hebdomadaire
du serveur et avant la mise à jour finale. Tous les conteneurs ont 0 redémarrage
anormal ; les sondes HTTP locales répondent 200.

| Composant | Port | État | Sonde | Sauvegarde | Réparer |
| --- | --- | --- | --- | --- | --- |
| FabHome 1.57.0 | 3001 | `healthy` | `GET /api/fabsuite/health` (JSON) | Oui — snapshot `FabHome\|data` et `icons` | Centre de contrôle > Mettre à jour, ou `./fabsuite-ubuntu.sh update` ; journaux via Dozzle |
| Fabtrack 2.34.0 | 5555 | `healthy` | `GET /api/fabsuite/health` (JSON) | Oui — snapshot `Fabtrack\|data` et `uploads` | idem |
| PretGo 1.41.0 | 5000 | `healthy` | `GET /api/fabsuite/health` (JSON) | Oui — snapshot `PretGo\|data` et `uploads` | idem |
| FabBoard 3.44.0 | 5580 | `healthy` | `GET /api/fabsuite/health` (JSON) | Oui — snapshot `FabBoard\|data` et `uploads` | idem |
| FabInventory 2.26.0 | 5590 | `healthy` | `GET /admin/login` (page) | Oui — snapshot `FabInventory\|data` | idem |
| Keycloak 26.0 | 8080 | démarré, base `healthy` | `GET /realms/master/.well-known/openid-configuration` | Oui — snapshot `FabSuite\|keycloak` (dump base + `realm-export.json`) | Centre de contrôle > Keycloak (voir `docs/KEYCLOAK.md`) |
| GlitchTip 6.2.6 | 5800 | 4 conteneurs `healthy` | `GET /_health/` | Oui — dump PostgreSQL dans le snapshot et bouton « Sauvegarder » (7 derniers `.sql`) | Carte Outils > Redémarrer, ou `cd /home/steven/glitchtip && docker compose --env-file .env -f compose.yml up -d` |
| Dozzle 11.6.7 | 5801 | `healthy` | `GET /healthcheck` | Non — configuration locale `data/` | Carte Outils > Redémarrer, ou `cd /home/steven/dozzle && docker compose -f compose.yml up -d` |
| Beszel 0.21.2 | 5802 | `healthy` (serveur + agent) | `GET /api/health` | Oui — volumes `beszel_data` et `beszel_agent_data` | Carte Outils > Redémarrer, ou `cd /home/steven/beszel && docker compose --env-file .env -f compose.yml up -d` |
| Healthchecks 5.0.3 | 5803 | `healthy` | `GET /health` | Oui — `data/hc.sqlite` dans le snapshot | Carte Outils > Redémarrer, ou `cd /home/steven/healthchecks && docker compose --env-file .env -f compose.yml up -d` |
| Diun 4.34.0 | — | `healthy` | healthcheck conteneur `diun healthcheck` | Non — historique des images | Carte Outils > Redémarrer, ou `cd /home/steven/diun && docker compose -f compose.yml up -d` |

### Compose des outils dans le dépôt

Les Compose de GlitchTip, Dozzle, Healthchecks, Beszel et Diun sont désormais
dans le dépôt, générés depuis `scripts/modeles/outils/<outil>/docker-compose.yml.in`
vers `outils/<outil>/docker-compose.yml` (23 cibles alignées par
`python scripts/generer_deploiement.py --check`). Chaque gabarit garde le
plafond des journaux (`json-file`, 3 × 10 Mo ou 3 × 20 Mo pour GlitchTip), ne
contient aucun secret et s'appuie sur un `.env` local créé à l'installation en
600 ; `outils/<outil>/.env.example` ne porte que des noms de variables et des
valeurs factices. La procédure de rejeu est dans `outils/README.md`. Aucune
réinstallation n'a été faite sur `servlefchr` : les Compose serveur et les
conteneurs n'ont pas été modifiés par cet ajout.

### Sauvegarde et restauration vérifiées

- **Snapshot initial contrôlé** : `suite-2026-12-27-005953`, créé le
  27/12/2026 à 00:59:57 (Paris), 61 Mo, 11 sources (5 apps + comptoir +
  Keycloak), statut `ok`, 0 erreur, 7 avertissements. Le ping Healthchecks
  « Sauvegarde FabLab Suite » était arrivé (`last_ping`
  2026-12-26 23:59:57 UTC, `n_pings=1`).
- **Extension de la sauvegarde** : `run_suite_backup` prépare, dans un dossier
  temporaire 0700 supprimé après le snapshot, un dump `pg_dump` de GlitchTip
  (PostgreSQL), le chemin SQLite de Healthchecks et une copie des volumes
  Beszel `data` et `agent-data` (le socket `beszel_socket` est exclu). Un outil
  absent est ignoré ; un outil présent dont la sauvegarde échoue (dont
  GlitchTip arrêté) annule le snapshot avec un code 2 et un message explicite.
  Le staging est supprimé par un piège EXIT/INT/TERM/HUP en plus des retours
  normaux ; les branches succès, GlitchTip arrêté, échec de copie Beszel et
  absence d'outils sont couvertes par `tests/test_backup_outils.py`.
- **Nouveau snapshot réel** : `suite-2026-12-27-030439`, créé à 03:04:43
  (Paris), 61 Mo, 15 sources, statut `ok`, 0 erreur, 7 avertissements,
  36 bases SQLite vérifiées. Sources outils : GlitchTip `postgres`
  (681373 octets, 227 `CREATE TABLE`), Healthchecks `data` (339968 octets,
  `integrity=ok`), Beszel `data` (770435 octets, `data.db` et `auxiliary.db`
  `integrity=ok`) et `agent-data` (48 octets). `verify --all` : 7 snapshots
  valides, 0 invalide. Le ping Healthchecks est arrivé après ce snapshot
  (`last_ping` 2026-12-27 02:04:43 UTC, `n_pings=4`).
- **Bouton « Sauvegarder » GlitchTip** : action réelle exécutée sur la fiche
  d'état serveur, résultat `ok`, fichier
  `/home/steven/glitchtip/backups/glitchtip-20261227-020610.sql` (681373
  octets, droits 600). L'ancien dump `glitchtip-20261226-230358.sql`
  (640491 octets, 600) est conservé. Rotation en place : les 7 derniers dumps
  `<prefixe>-*.sql` sont gardés (variable
  `FABSUITE_OUTILS_BACKUP_RETENTION_COUNT`, défaut 7 ; test unitaire de
  suppression des plus anciens dans `tests/test_outils.py`).
- **Répétition à blanc** : `suite_backup.py drill` sur le dernier snapshot :
  0,65 s, 15 volumes restaurés, 117 fichiers, 8 bases vérifiées, staging
  `/tmp/fabsuite-drill-*` supprimé, statut `ok`. Restauration manuelle
  isolée dans `/tmp/fabsuite-restauration-20261227-030535` (supprimé ensuite),
  sans toucher aux données de production : toutes les bases SQLite ont
  `integrity_check=ok`.
- **Compteurs clés de la copie restaurée** : FabHome 22 tables / 7391 lignes
  (`annuaire_humains=3030`, `settings=17`) ; Fabtrack 29 / 3113
  (`missions=212`, `consommations=598`, `referents=410`) ;
  PretGo 23 / 6106 (`personnes=3781`, `prets=509`, `pret_materiels=823`) ;
  FabBoard 10 / 81 (`slides=6`, `slide_widgets=8`) ; FabInventory 27 / 2434
  (`software_catalog=601`, `software_index=1475`) ; Healthchecks
  `api_check=3` ; Beszel `systems=1`, `containers=27`, `system_stats=146` et
  `_logs=5`. Le dump GlitchTip restauré dans un conteneur PostgreSQL 16
  temporaire isolé s'importe sans erreur : `projects_project=5`,
  `django_migrations=166` ; conteneur supprimé ensuite. Le démarrage des cinq
  applications sur la copie restaurée n'a pas été tenté (pas de ports ni de
  volumes de production touchés) ; le contrôle des bases et compteurs ci-dessus
  sert de repli prévu. Tous les dossiers temporaires de la répétition ont été
  supprimés.
- **Mise à jour** : le helper `update` prend d'abord un snapshot vérifié, fait
  `git fetch` + `git reset --hard origin/main`, puis reconstruit et recrée
  uniquement les cinq applications (et l'agent admin) avant de régénérer la
  fiche ; il ne boucle pas sur les outils de diagnostic et ne les redémarre
  pas.
- **Versions et releases** : `APP_VERSION` = FabHome 1.57.0, Fabtrack 2.34.0,
  PretGo 1.41.0, FabBoard 3.44.0, FabInventory 2.26.0 ; têtes de
  `release-notes.json` alignées avec `url` GitHub ; tags
  `fabhome-v1.57.0`, `fabtrack-v2.34.0`, `pretgo-v1.41.0`,
  `fabboard-v3.44.0`, `fabinventory-v2.26.0` présents, et releases GitHub
  publiées (non brouillon, non préversion) le 27/12/2026 vers 01:08 UTC.
  Aucun tag ni release manquant ; aucun tag rétroactif créé.
- **Mémoire observée** (`docker stats`, 27/12 vers 03:10) : FabHome 70,67 Mo /
  640 ; Fabtrack 87,58 / 768 ; PretGo 50,46 / 768 ; FabBoard 61,14 / 768 ;
  FabInventory 67,75 / 768 ; Keycloak 467,3 / 768 ; GlitchTip web 183,9 / 256,
  postgres 46,48 / 96, redis 13,96 / 32, worker 92,28 / 128 ; Dozzle 33,73 /
  64 ; Beszel 35,44 / 64 et agent 18,4 / 32 ; Healthchecks 297,3 / 384 ;
  Diun 35,39 / 64.
