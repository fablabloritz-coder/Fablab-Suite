# Refonte du parcours graphique de FabHome — étape 5 (Keycloak dans le mode simple, rangement du mode avancé)

Date : 20/12/2026 · Base : branche `beta`, commit `e4720663` (interface v2.65, FabHome 1.53.0) · Branche de travail : `mockup/refonte-gui-sso`.

Ce document est un **premier tour de maquette**. Aucun fichier de `web/` n'est modifié, aucun test n'est changé, rien n'est fusionné ni redéployé. Les captures « avant » viennent des vrais fichiers `web/` du commit `e4720663` ; les captures « après » viennent des mêmes fichiers avec une couche de maquette (`tools/gui_capture/refonte_mockup.css` et `refonte_mockup.js`) qui déplace et renomme les cartes existantes. Le backend n'est pas modifié à ce stade.

---

## 1. Inventaire : doublons, incohérences et pièges

### 1.1 Mode simple (parcours débutant)

| # | Constat | Où aujourd'hui | Effet pour un débutant |
|---|---|---|---|
| S1 | Keycloak est absent du mode simple | Aucune carte Keycloak dans `simpleShell` ; la carte « Connexion (Keycloak) » n'existe que dans `view-sante` en mode avancé | Rien ne dit que la connexion unique a besoin d'un service à installer ni que les applications doivent être branchées |
| S2 | Le choix de connexion est technique et bloqué | `simpleSetup` : radios « Compte admin local » / « SSO » ; le radio SSO est désactivé si `!plan.sso_available` avec le texte « Pas encore disponible sur ce serveur : le SSO n'est pas configuré » | Un débutant ne comprend ni « SSO » ni pourquoi le choix est grisé ; il ne peut pas demander la connexion unique avant de l'avoir configurée à la main |
| S3 | Le bouton unique ne prépare pas Keycloak | `simple_install_update(exposition, connexion)` refuse `sso` si `OIDC_REQUIRED` manque ; `_simple_install_update_worker` écrit seulement `FABSUITE_OIDC_ENABLED` et n'installe ni ne branche Keycloak | Le bouton ne tient pas la promesse « un seul bouton fait le reste » pour la connexion |
| S4 | Aucun récapitulatif d'état | `simple_plan()` expose `installed`, `update_available`, `exposition`, `connexion`, `sso_available` ; il ne dit pas service prêt / applications branchées / premier compte | Impossible de savoir si « la connexion » est vraiment prête avant d'ouvrir les applications |
| S5 | Ordre de lecture inverse | `simpleSetup` est placé après « Alertes de sauvegarde » et « Compte admin » | On demande de régler les alertes et un compte de secours avant la mise en route |
| S6 | Premier compte non traité | La carte « Compte admin » ne crée qu'un compte partagé local de secours ; le premier compte Keycloak n'a pas de chemin guidé | Le débutant ne sait pas avec quel identifiant il va se connecter aux cinq applications |
| S7 | Premier écran non relié | `firstRunSuccess` atterrit sur le mode simple sans poser la question de connexion ; les cartes `firstRunChoice`, `firstRunConnect`, `firstRunTutorial`, `firstRunServer`, `firstRunSuccess` existent déjà | La question Keycloak arrive hors du fil guidé ou pas du tout ; il faut réutiliser ces cartes sans en inventer |

### 1.2 Mode avancé — les 7 vues actuelles

Vues et identifiants présents sur `e4720663` : `view-sante` (Santé), `view-installation` (Installation), `view-sauvegardes` (Sauvegardes), `view-alertes` (Alertes), `view-nettoyage` (Nettoyage), `view-beta` (Canal bêta), `view-journal` (Journal).

| # | Constat | Où aujourd'hui | Pourquoi c'est à corriger |
|---|---|---|---|
| A1 | Mise à jour de la bêta à deux endroits | Santé, `action-grid` : bouton `Mettre à jour` (`data-action="action_install_beta"`) ; `view-beta` : bouton `Installer la bêta` (même `data-action`) | Même action, deux libellés, dont un qui ne parle que d'installation ; `view-beta` ne propose pas « mettre à jour » |
| A2 | Aide fausse sur la bêta | Aide de `view-beta` : « Installe le code de main dans `$HOME/fablab-suite-beta` » ; la bêta suit la branche `beta` (et `action_install_beta` installe **ou** met à jour) | L'utilisateur lit une branche qui n'est plus la bonne ; le bouton réel fait déjà les deux |
| A3 | La frise SSH et les cartes Phase 1/2 font la même chose | `#installFlow` (étapes 1 à 8) + cartes « ① Préparation » et « ② Déploiement » : `action_upload_files`, `action_audit`, `action_cleanup_safe`, `action_prepare_host`, `action_repair_env`, `action_data_safety`, `action_install`, `action_update` sont en double (les étapes de la frise comptent aussi dans le DOM) | Deux endroits pour lancer la même opération, avec des libellés différents (`Upload fichiers` / `Envoi des fichiers`, `Repair env` / `Réparation de l'environnement`, `Data safety` / `Sécurité des données`) |
| A4 | La frise renvoie vers « Canal bêta » pour la mise à jour, mais `view-beta` n'a pas de bouton de mise à jour | Textes de la frise (« vue Canal bêta », boutons de la vue Canal bêta) ; le seul bouton de mise à jour est dans Santé | Le parcours guidé envoie vers un écran incomplet |
| A5 | La carte Keycloak est un couteau suisse dans Santé | `view-sante` : `keycloakCard` avec installer, réinstaller, démarrer, arrêter, réparer, mot de passe partagé, console (afficher/copier/réinitialiser), sauvegarde, restauration, mise à jour, journal, brancher les applications, bascule externe | La santé mélange diagnostic et administration des comptes ; la sauvegarde Keycloak n'est pas avec les sauvegardes |
| A6 | « Acquitter les alertes » est dans Sauvegardes | `view-sauvegardes` : `action_clear_markers` (« Acquitter les alertes ») avec confirmation sur `backup-failed` / `verify-degrade` | On acquitte une alerte dans l'écran des sauvegardes, pas dans Alertes |
| A7 | Alertes en double | Santé : `Tester l'alerte` (`data-health-action="notify-test"`) + contrôles détaillés dynamiques (`configure-notify`, `notify-test`) ; `view-alertes` : mêmes boutons ; `view-sauvegardes` : `action_notify_status` | Trois portes pour configurer/tester les mêmes alertes |
| A8 | Santé duplique les actions des vues dédiées | Boutons dynamiques de `fabsuite_health.py` : `refresh` (×7), `backup` (×4), `verify` (×4), `quarantine`, `pull-offsite`, `choose-offsite-dir`, `disable-offsite-task`, `install-backup-timer`, `install-verify-timer`, `configure-notify` (×2), `notify-test`, `install`, `audit`, `repair-env` (×2), `configure-oidc` (×2), `configure-domaine` + bouton statique `Domaine public` dans le bandeau | Les mêmes actions existent dans Santé et dans leur vue métier ; la vue Santé doit diagnostiquer et renvoyer vers la vue dédiée |
| A9 | Entretien / Nettoyage / Espace & maintenance : trois noms pour un même domaine | Santé : `entretienCard` (Analyser maintenant, Entretenir maintenant, Enregistrer) et `maintenanceCard` (Espace & maintenance, lecture seule) ; `view-nettoyage` : seulement `cleanupCard` (restes d'installation) | On ne sait pas où aller pour « faire de la place » ; la carte Entretien est dans Santé, les restes sont dans Nettoyage, l'espace est ailleurs |
| A10 | Comptes et postes éparpillés | Santé : `suite-admin-card`, `posteCard`, `keycloakCard` ; Installation : `pretgoAdminCard` | Quatre cartes qui parlent de comptes ou d'accès réparties sur deux vues |
| A11 | Journal en double | Santé : `healthJournalCard` (« Journal récent » replié) avec lien vers Journal ; `view-journal` : terminal complet | Le même journal est proposé deux fois ; le journal Keycloak, lui, est contextuel et doit rester dans la carte Connexion |
| A12 | Libellés anglais et symboles incohérents | Locaux/SSH : `Upload fichiers`, `Cleanup Docker`, `Repair env`, `Data safety`, `Status`, `Logs` ; Journal : `Clear` ; titres avec ou sans emoji ; badges d'état sans symbole systématique | Mélange français/anglais et code couleur pas toujours doublé d'un symbole ou d'un mot |
| A13 | Cartes d'action de Santé redondantes avec les statistiques | `action-grid` dans Santé : « Alertes » et « Canal bêta » avec valeur + bouton, alors que les alertes ont leur vue et que la bêta est dans Installation | Doublon visuel et doublon d'action |
| A14 | Mode Local et Serveur SSH partagent des noms d'action | Onglets Local et Serveur SSH : `audit`, `install`, `update`, `restart`, `status`, `logs_all`, `logs_app` | Ce n'est **pas** un doublon : les cibles sont différentes (poste local / serveur SSH). À garder, mais avec des libellés français cohérents et le contexte rappelé dans chaque onglet |

### 1.3 Règles de forme retenues pour la cible

- Une action = un bouton à un seul endroit. Dans les autres vues, un **lien de renvoi** (« → Ouvrir Sauvegardes », « → Ouvrir Alertes ») remplace le bouton.
- Chaque app garde sa couleur d'identité ; l'uniformité porte sur les cartes, en-têtes, badges et espacements.
- Code couleur par information **toujours doublé d'un symbole ou d'un mot** : ✓ prêt/terminé, • à faire/en attente, ⚠ attention, ✕ bloqué. Jamais la couleur seule.
- Accent `#75c4ed`, encre `#292d30`, transitions 120 à 160 ms (la maquette utilise 140 ms).
- Toute commande utile reste faisable dans le GUI ; le terminal reste un secours (Journal).
- Le mode simple garde ses cartes existantes (`simpleSetup`, `simpleHttpsPanel`, `firstRunChoice`, `firstRunConnect`, `firstRunTutorial`, `firstRunServer`, `firstRunSuccess`) et n'ajoute aucune nouvelle carte de premier écran.

---

## 2. Structure cible, vue par vue

### 2.1 Mode simple — « Mise en route » en trois étapes

Ordre visible proposé : `Versions` → `Connexion au serveur` → `État` → **`Mise en route`** → `Vos adresses` → `HTTPS local` (si choisi) → `Alertes de sauvegarde` → `Compte admin` (secours) → `Journal` → `Interface avancée`.

Dans `simpleSetup` (même carte, mêmes identifiants `simpleInstallUpdate`, `simpleSetupNote`, `simpleProgress`, `simpleResult`, mêmes radios `simpleExposition` / `simpleConnexion`) :

1. **« 1 · Comment la suite sera-t-elle jointe ? »** — les 4 choix existants, présentés en grille 2 × 2, avec l'option recommandée conservée.
2. **« 2 · Comment veux-tu te connecter ? »**
   - `Compte admin local` — « Un compte créé sur le serveur. C'est toujours l'issue de secours si le service de connexion tombe. »
   - `Un compte pour tout le monde` (recommandé) — « Chaque personne se connecte une fois et retrouve les cinq applications. Le centre de contrôle installe le service de connexion (Keycloak) et branche les applications : rien à régler à la main. »
   - Le choix « un compte pour tout le monde » **n'est plus désactivé** quand Keycloak n'est pas prêt : le sélectionner suffit, le bouton unique s'occupe de l'installation.
   - Récapitulatif juste en dessous, avec symboles : ✓/• Service de connexion, Applications branchées (5 applications), Premier compte. Si tout est prêt, la ligne est verte ✓ ; sinon • « À installer / À brancher / À créer ».
3. **« 3 · Un seul geste »** — `simpleInstallUpdate` :
   - si tout est prêt : « ✓ Tout est prêt » (grisé) et note « La suite est à jour et la connexion est prête » ;
   - sinon : « ⬇ Installer et préparer la connexion ».
   - **Cible backend (à implémenter après validation)** : quand « Un compte pour tout le monde » est choisi, ce bouton enchaîne installation/mise à jour de la suite → installation Keycloak si besoin → branchement des cinq applications → création du premier compte administrateur (ou réutilisation du compte existant), puis affiche le résultat. `simple_plan()` devra exposer `keycloak_ready`, `apps_connected`, `first_account_ready` et les états de préparation.
   - Le compte admin local reste l'issue de secours ; il n'est plus présenté comme le choix principal.

`firstRunSuccess` mène ensuite à cette carte avec l'étape 2 visible ; `firstRunChoice`, `firstRunConnect`, `firstRunTutorial`, `firstRunServer` restent les seules cartes du premier écran (pas de nouvelle carte).

### 2.2 Mode avancé — 7 vues, dont une nouvelle vue « Connexion »

Menu latéral cible : **Santé**, **Installation**, **Connexion**, **Sauvegardes**, **Alertes**, **Entretien**, **Journal** (7 entrées ; « Canal bêta » devient un onglet d'Installation et « Nettoyage » devient « Entretien »).

#### Santé (`view-sante`)
- En-tête court « 🩺 Santé de la suite » (synthèse).
- Bandeau Centre de contrôle : état, prochaine sauvegarde, dernière vérification, bouton unique **Vérifier**, plus de bouton « Domaine public » ici (déplacé dans Installation).
- 3 statistiques : Sauvegarde, Vérification, Disque.
- Carte **Contrôles détaillés** : chaque ligne garde son badge (avec symbole), sa cause, son détail ; les boutons d'action deviennent des **liens de renvoi** vers la vue compétente. `register-apps`, `restart-container`, `open-fabhome`, `open-pretgo` restent les seules actions directes locales à leur contrôle (uniques).
- Ne contient plus : carte Compte admin, carte Entretien, carte Espace & maintenance, carte Postes de comptoir, carte Keycloak, journal récent, `action-grid` (Alertes / Canal bêta).

#### Installation (`view-installation`)
- Carte **🌐 Adresses et domaine public** : texte + bouton `Domaine public` (`configure-domaine`).
- Onglets : **Mode Local** · **Serveur SSH** · **🧪 Bêta**.
  - **Mode Local** : inchangé (actions propres au poste local).
  - **Serveur SSH** : frise 1→8 (une seule fois), puis carte **Connexion** (identifiants SSH) et carte **📊 Suivi et relance** (Relancer, État, Journaux, Journaux d'une app). Les cartes Phase 1/2 sont supprimées ; « Maintenance dossiers » part dans Entretien ; carte PretGo part dans Connexion.
  - **Bêta** (ex-`view-beta`) : introduction corrigée (branche `beta`), **un seul bouton** « ⬇ Installer ou mettre à jour la bêta » (`action_install_beta`) + « ↩ Revenir au stable », commit bêta/stable et tableau des cinq apps.

#### Connexion (`view-connexion`, nouvelle vue)
- En-tête « 🔐 Connexion et comptes ».
- **Service de connexion** : carte Keycloak existante (`keycloakCard`), avec installer / réinstaller / démarrer / arrêter / réparer / mot de passe partagé / console / mise à jour / journal / brancher les applications / bascule externe. Les boutons Sauvegarder et Restaurer partent dans Sauvegardes.
- **Comptes de secours** : carte Compte admin (même carte que le mode simple, `data-suite-admin`) et carte « 🔑 Compte admin PretGo (secours) » (reset admin PretGo).
- **Postes partagés** : carte Postes de comptoir (déclarer, révoquer, copier les liens).

#### Sauvegardes (`view-sauvegardes`)
- En-tête « 💾 Sauvegardes ».
- Carte **Sauvegarde & restauration** : Sauvegarder, Restaurer un snapshot, Vérifier les snapshots, Tester la restauration, Mettre de côté les invalides, timers vérification/sauvegarde, Régler les heures, dernier snapshot valide. Plus de bouton « Acquitter les alertes » ici.
- Nouvelle carte **🔐 Sauvegarde de la connexion** : boutons `keycloakBackup` / `keycloakRestore` déplacés ici.
- Carte **Copie hors-site (ce poste)** inchangée.

#### Alertes (`view-alertes`)
- En-tête/carte « 🔔 Alertes de sauvegarde et de vérification » avec badge précédé de ⚠.
- Actions : État notifications, Configurer les alertes, Tester l'alerte, **🚩 Acquitter les alertes** (`action_clear_markers`, déplacé depuis Sauvegardes).

#### Entretien (`view-nettoyage` → titre « Entretien »)
- En-tête « 🧰 Entretien et espace ».
- **Outils de diagnostic** : `outilsCard` (Rafraîchir, liste des outils déclarés dans la fiche d'état). Chaque ligne affiche une pastille (🟢 en marche, 🔴 arrêté, 🟡 état inconnu), le nom lisible, une courte description sous le nom quand la fiche en fournit une, la version ou la mémoire quand elle est disponible, et les boutons **Ouvrir**, **Journaux**, **Redémarrer**, **Sauvegarder** et **Réinitialiser le mot de passe <outil>** selon ce que la fiche déclare. Pour chaque outil qui a un compte enregistré dans `~/fabsuite-installer/outils-entretien.json` (600), un bouton **Identifiants** à côté d'**Ouvrir** affiche l'adresse, l'identifiant, le mot de passe masqué (boutons Afficher et Copier), la date de création et la note ; le mot de passe n'est lu qu'au clic, jamais dans le statut ni dans le journal. La description vient du champ facultatif `description` de chaque entrée d'`outils.json` ; aucune phrase d'outil n'est écrite en dur dans le GUI. Une description absente ou vide n'ajoute rien et laisse la ligne lisible. Un outil absent de la fiche n'est pas affiché ; une fiche absente ou illisible donne « État inconnu » et propose de la régénérer, sans annoncer de panne.
  - Source unique : section facultative `outils` de `~/fabsuite-install-state.json`, alimentée par le fichier déclaratif `~/fabsuite-installer/outils.json` (même dossier que `fabsuite-ubuntu.env`, retrouvé aussi pour le canal bêta et conservé par la bascule). Aucune adresse, aucun port ni aucun nom de conteneur n'est écrit en dur dans le GUI ni dans `fabsuite_outils.py` : moteur Docker, conteneurs, URL locale, sonde exacte, sauvegarde et réinitialisation viennent de la fiche. Le bouton **Rafraîchir** force la régénération de la fiche pour relire `outils.json`.
  - `Journaux` ouvre le lecteur déclaré (`logs_viewer: true`, Dozzle aujourd'hui) sur `/show?name=<conteneur>` du conteneur `log_container` de l'outil.
  - `Sauvegarder` n'apparaît que si la fiche porte un bloc `backup` (pg_dump pour GlitchTip aujourd'hui).
  - `Réinitialiser le mot de passe <outil>` est proposé pour chaque outil qui a un compte et une méthode déclarée dans le bloc `reinitialisation` de la fiche (GlitchTip, Dozzle, Beszel, Healthchecks). Sans méthode, le bouton est désactivé et la raison s'affiche à côté ; Diun, sans compte, n'a pas ce bouton. Le clic demande confirmation, change réellement le mot de passe dans l'outil, met à jour le fichier déclaré (droits 600) et le registre `~/fabsuite-installer/outils-entretien.json` (600) sans jamais les laisser désaccordés, puis affiche le nouveau mot de passe une seule fois dans la ligne avec « Copier le mot de passe » et « Fermer » (le champ est vidé à la fermeture). Le mot de passe n'est jamais dans le statut ni dans le journal. Seul le conteneur strictement nécessaire est redémarré, et seulement si l'outil l'exige.
  - Mécanismes déclarés dans `outils.json` : `django` (commande `manage.py shell` dans le conteneur, avec `workdir`), `bcrypt_yaml` (réécriture du hash bcrypt dans `users_file`, vérification de connexion, rechargement à chaud puis redémarrage du seul conteneur si besoin, ancien fichier restauré en cas d'échec) et `pocketbase` (mise à jour des collections `users` et `_superusers` par l'API, vérification des deux connexions, retour arrière en cas d'échec). Aucun nom d'outil n'est écrit en dur dans `fabsuite_outils.py`.
  - Healthchecks (surveillance des tâches planifiées) est déclaré dans `outils.json` (conteneur `healthchecks`, port 5803, sonde `/health`) et apparaît donc dans la carte avec **Ouvrir**, **Journaux**, **Redémarrer** et **Réinitialiser le mot de passe Healthchecks**, sans sauvegarde. Il est installé dans `~/healthchecks`, son `manage.py` est dans `/opt/healthchecks`, et il alerte sans compte via un canal ntfy.sh (topic stocké dans `/home/steven/healthchecks/identifiants-admin.txt`, droits 600) ; les checks « Sauvegarde FabLab Suite », « Reboot hebdo » et « Espace disque » sont pingés par le serveur lui-même. Scrutiny n'est pas installé (SMART NVMe exige des privilèges) : il reste absent de la fiche et de la carte.
  - Captures : `docs/captures/carte-outils/` (six outils avec descriptions, outil arrêté, outil non joignable, description vide, fiche inconnue), produites par `tools/gui_capture/capture_carte_outils.py` ; `docs/captures/2026-12-27-comptes-outils/` pour le panneau Identifiants ; `docs/captures/2026-12-27-reset-mots-de-passe-outils/` pour la réinitialisation (avant, après, bouton désactivé avec raison, confirmation, nouveau mot de passe affiché une fois).
- **GlitchTip — erreurs des cinq apps** : chaque app envoie ses erreurs non gérées à GlitchTip avec le module partagé `fabsuite_core/observabilite.py`, activé par sa variable `GLITCHTIP_DSN_<APP>` (absente ou invalide : aucun envoi, aucun bruit). Les DSN sont dans `/home/steven/glitchtip/dsn.json` (600), recopiées dans `~/fabsuite-installer/fabsuite-ubuntu.env` (600, fichier lu par le lanceur), jamais dans le code. Où la changer et comment lire une erreur : `docs/AUDIT-ETAT-INSTALLATION.md`, section « GlitchTip : erreurs des cinq apps ».
- **Entretien automatique** : `entretienCard` (Analyser maintenant, Entretenir maintenant, réglages, Enregistrer).
- **Espace et lecture seule** : `maintenanceCard` (Espace & maintenance, rafraîchir, onglets journaux).
- **Nettoyage prudent** : `cleanupCard` renommée « 🧹 Restes d'installation » (Analyser, Supprimer la sélection).
- **Dossiers et permissions** : carte « 📁 Dossiers du serveur » (Scanner, Inspecter, Permissions, Archiver, Supprimer) déplacée d'Installation.

#### Journal (`view-journal`)
- En-tête « 📜 Journal ».
- Terminal unique (actions `Effacer` au lieu de `Clear`, `Débloquer`).
- Le « Journal récent » de Santé est supprimé (doublon du terminal). Le journal Keycloak reste dans la carte Connexion.

---

## 3. Matrice action → emplacement actuel → emplacement proposé

### 3.1 Mode simple

| Action / élément | Emplacement actuel | Emplacement proposé |
|---|---|---|
| `simpleConnectionOpen`, `simpleConnection` | Haut du mode simple | Inchangé (avant la mise en route) |
| `simpleExposition` (4 radios) | `simpleSetup`, 1re liste verticale | `simpleSetup` étape 1, grille 2 × 2 |
| `simpleConnexion` (`local`, `sso`) | `simpleSetup`, 2e liste ; SSO désactivé si indisponible | `simpleSetup` étape 2, deux formulations simples, SSO toujours sélectionnable, état prêt/à préparer |
| `simpleInstallUpdate` | `simpleSetup`, après alertes et compte admin | `simpleSetup` étape 3 ; enchaîne suite + Keycloak + branchement + premier compte (cible backend) |
| Récapitulatif connexion / premier compte | Inexistant | Dans `simpleSetup`, sous l'étape 2 (aucune nouvelle carte) |
| `simpleBackupAlerts` | Avant `simpleSetup` | Après `simpleSetup` et les adresses ; reste la version simplifiée du mode simple |
| Carte Compte admin (`data-suite-admin`) | Avant `simpleSetup` | Après les alertes, présentée comme compte de secours |
| `simpleAddresses`, `simpleHttpsPanel`, `simpleCopyAddresses` | Après `simpleSetup` | Inchangés, juste après la mise en route |
| `simpleBackup`, Journal simple, `simpleShortcut`, `simpleRepair`, vérifications de canal, bascule avancée | Mode simple | Inchangés (hors ordre de la mise en route) |
| `firstRunChoice`, `firstRunConnect`, `firstRunTutorial`, `firstRunServer`, `firstRunSuccess` | Premier écran | Réutilisés tels quels ; `firstRunSuccess` mène à l'étape 2 de `simpleSetup` |

### 3.2 Mode avancé

| Action (identifiant / `data-action`) | Emplacement actuel | Emplacement proposé |
|---|---|---|
| `healthRefresh` (`Vérifier`) | Santé, bandeau | Santé, bandeau (unique) |
| `configure-domaine` + bouton statique « Domaine public » | Santé (bouton statique) + contrôles dynamiques | Installation, carte « Adresses et domaine public » |
| Liens dynamiques `backup`, `verify`, `quarantine`, `pull-offsite`, `choose-offsite-dir`, `disable-offsite-task`, `install-backup-timer`, `install-verify-timer` | Santé, contrôles détaillés | Remplacés par un lien « → Ouvrir Sauvegardes » |
| Liens dynamiques `configure-notify`, `notify-test` | Santé (contrôles + `action-grid`) + Alertes | Alertes uniquement ; Santé renvoie vers Alertes |
| Liens dynamiques `install`, `audit`, `repair-env` | Santé, contrôles détaillés | Remplacés par un lien « → Ouvrir Installation » |
| Liens dynamiques `configure-oidc` | Santé, contrôles détaillés | Remplacé par un lien « → Ouvrir Connexion » |
| `register-apps`, `restart-container`, `open-fabhome`, `open-pretgo` | Santé, contrôles détaillés | Inchangés (actions uniques, sans doublon) |
| `action_install_beta` | Santé `action-grid` (« Mettre à jour ») + `view-beta` (« Installer la bêta ») | Installation > onglet Bêta, bouton unique « Installer ou mettre à jour la bêta » |
| `action_back_to_stable` | `view-beta` | Installation > onglet Bêta |
| `action_upload_files`, `action_audit`, `action_cleanup_safe`, `action_prepare_host`, `action_repair_env`, `action_data_safety`, `action_install`, `action_update` (SSH) | Frise 1→8 **et** cartes Phase 1/2 | Frise 1→8 uniquement (cartes Phase 1/2 supprimées) |
| `action_audit`, `action_install`, `action_update`, `action_restart`, `action_status`, `action_logs_all`, `action_logs_app` (local) | Installation > Mode Local | Inchangés (contexte local distinct) |
| `action_restart`, `action_status`, `action_logs_all`, `action_logs_app` (SSH) | Installation > carte Monitoring | Installation > Serveur SSH > carte « Suivi et relance » |
| `action_clear_markers` (« Acquitter les alertes ») | Sauvegardes | Alertes (libellé « 🚩 Acquitter les alertes ») |
| `action_notify_status`, `configure-notify`, `notify-test` | Sauvegardes (état) + Alertes + Santé | Alertes uniquement |
| `action_backup`, `action_restore`, `action_verify_snapshots`, `action_test_restore`, `action_quarantine_invalid_snapshots` | Sauvegardes | Inchangés |
| `action_verify_timer_status`, `action_install_verify_timer`, `action_disable_verify_timer`, `action_backup_timer_status`, `action_install_backup_timer`, `action_disable_backup_timer`, `timerScheduleOpen` | Sauvegardes | Inchangés |
| `action_choose_offsite_dir`, `action_pull_backup`, `action_enable_offsite_task`, `action_disable_offsite_task`, `offsite_status`, `offsite_task_status` | Sauvegardes, carte Copie hors-site | Inchangés |
| `keycloakBackup`, `keycloakRestore` | Santé, carte Keycloak | Sauvegardes, carte « Sauvegarde de la connexion » |
| Keycloak : `keycloakInstall`, `keycloakReinstall`, `keycloakStart`, `keycloakStop`, `keycloakRepair`, `keycloakResetPassword`, console (afficher/copier/réinitialiser), `keycloakUpdate`, `keycloakLogs`, `keycloakRefresh`, `keycloakAppEnv` (Brancher les applications), bascule externe, clients, émetteur, journal Keycloak | Santé, carte Keycloak | Connexion, carte « Service de connexion » |
| Carte Compte admin (`data-suite-admin`, reset) | Santé (avancé) + mode simple | Connexion, « Comptes de secours » (et mode simple inchangé) |
| `pretgoResetOpen` / reset admin PretGo | Installation > Serveur SSH | Connexion, « Comptes de secours » |
| Postes de comptoir : `posteRefresh`, `posteAdd`, `posteRevoke`, copie des liens | Santé | Connexion, « Postes partagés » |
| `entretienAnalyse`, `entretienApply`, `entretienSave` | Santé, carte Entretien | Entretien, « Entretien automatique » |
| `maintenanceRefresh`, onglets et sélecteur de logs | Santé, carte Espace & maintenance | Entretien, « Espace et lecture seule » |
| `cleanupScan`, `cleanupDelete` | `view-nettoyage` | Entretien, « Restes d'installation » |
| `action_scan_dirs`, `action_inspect_dir`, `action_fix_permissions`, `action_archive_dir`, `action_delete_dir` | Installation > Serveur SSH > Maintenance dossiers | Entretien, « Dossiers et permissions » |
| `btnClear` (`Clear`) et `btnUnlock` | `view-journal` | Journal, libellé « 🧹 Effacer » et « ⚡ Débloquer » |
| `healthJournalCard` / `journalToggle` | Santé | Supprimé (doublon du terminal de Journal) |
| `simpleBackupAlerts` | Mode simple | Reste en mode simple uniquement (version simplifiée) |

---

## 4. Maquette avant/après

- Script : `tools/gui_capture/capture_refonte_gui.py` (Playwright headless, Chromium, viewport 1440 × 1000, `device_scale_factor=1`, locale `fr-FR`, animations et transitions gelées pour la photo).
- Source « avant » : export `git archive e4720663 web` (les vrais fichiers du commit bêta, pas `tmpkc/web/index.html`). La même source sert aux deux versions ; la version « après » reçoit en plus `refonte_mockup.css` et `refonte_mockup.js` (déplacement/renommage des nœuds existants, aucun identifiant recréé).
- Jeu de données identique avant/après pour chaque paire :
  - mode simple « prêt » : état de la bêta réelle (serveur `192.168.1.65`, bêta `e472066`, stable `0cad7f7`, Keycloak prêt, 5 applications branchées, compte `admin` existant, 5 adresses sur les ports bêta) ;
  - mode simple « à préparer » : serveur neuf simulé (`installed: false`, Keycloak non prêt, aucune adresse) ;
  - mode avancé : même état bêta réel + journal de santé sain (`state: ok`, 14 contrôles), postes de comptoir d'exemple, sauvegarde/alerte/copie hors-site configurées.
- Aucun secret n'est présent dans les fixtures : les valeurs de démonstration sont fictives (`exemple`), et les mots de passe ne sont jamais affichés.

| Paire | Écran | Avant | Après |
|---|---|---|---|
| 1 | Mode simple, bêta prête | `01-simple-pret-avant.png` | `02-simple-pret-apres.png` |
| 2 | Mode simple, serveur neuf à préparer | `03-simple-a-preparer-avant.png` | `04-simple-a-preparer-apres.png` |
| 3 | Santé | `05-avance-sante-avant.png` | `06-avance-sante-apres.png` |
| 4 | Installation > Serveur SSH | `07-avance-installation-avant.png` | `08-avance-installation-apres.png` |
| 5 | Bêta (vue Canal bêta → onglet Bêta) | `09-avance-beta-avant.png` | `10-avance-beta-apres.png` |
| 6 | Connexion (carte Keycloak dans Santé → vue Connexion) | `11-avance-connexion-avant.png` | `12-avance-connexion-apres.png` |
| 7 | Sauvegardes | `13-avance-sauvegardes-avant.png` | `14-avance-sauvegardes-apres.png` |
| 8 | Alertes | `15-avance-alertes-avant.png` | `16-avance-alertes-apres.png` |
| 9 | Entretien (carte Entretien dans Santé → vue Entretien) | `17-avance-entretien-avant.png` | `18-avance-entretien-apres.png` |
| 10 | Journal | `19-avance-journal-avant.png` | `20-avance-journal-apres.png` |

Les images sont dans `docs/captures/refonte-gui/` (voir le `README.md` du dossier). Pour les paires 5, 6 et 9, l'écran « avant » n'existait pas sous cette forme : l'avant montre la vue ou la carte réelle d'aujourd'hui qui porte le contenu (Canal bêta, carte Keycloak dans Santé, carte Entretien dans Santé), et l'après montre le nouvel emplacement proposé.

### Ce qui n'a pas pu être vérifié visuellement

- Les animations (140 ms) sont présentes dans la feuille de maquette mais **gelées dans les captures** : leur rendu réel n'est pas vérifié.
- Les états d'erreur, les modales, les menus déroulants, le focus clavier, le survol et le responsive étroit (≤ 900 px, mobile) ne sont pas montrés dans ces captures.
- Le rendu des emojis dépend de la police système (Chromium Windows ici) ; il peut varier sur le poste de Steven.
- Le backend n'est pas modifié : le comportement réel du bouton unique (installation Keycloak, branchement des cinq apps, création du premier compte) reste à implémenter et à tester après validation de la maquette.
- Les boutons n'ont pas été cliqués pour déclencher de vraies actions serveur : la maquette est visuelle. Les tests existants n'ont pas été modifiés puisque `web/` est intact.

---

## 5. Décisions à valider par Steven

1. **Fusionner « Canal bêta » dans Installation** (onglet Bêta) au lieu de garder une 7e entrée séparée dans le menu. Le menu garde 7 entrées avec la nouvelle vue Connexion. Avantage : la mise à jour de la bêta n'est plus à deux endroits et la frise renvoie au bon onglet.
2. **Créer la vue « Connexion »** qui rassemble le service de connexion (Keycloak), le compte admin de secours, le compte admin PretGo et les postes de comptoir ; et regrouper dans **« Entretien »** l'entretien automatique, l'espace & maintenance, les restes d'installation et les dossiers. Les sauvegardes Keycloak vont dans Sauvegardes et l'acquittement des alertes dans Alertes.
3. **Mode simple : un seul bouton fait tout** pour « Un compte pour tout le monde » (installer la suite, installer/brancher Keycloak, créer ou réutiliser le premier compte), avec le compte admin local conservé comme issue de secours. Le choix n'est plus grisé quand Keycloak n'est pas encore prêt : c'est le bouton qui le prépare.

Après accord : implémenter la maquette dans `web/` et le backend simple (`simple_plan`, `simple_install_update`, création du premier compte), adapter les tests GUI concernés, mettre à jour la version d'interface et le journal de session.
