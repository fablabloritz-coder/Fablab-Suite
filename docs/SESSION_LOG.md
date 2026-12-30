# Journal de session — FabLab Suite

Une entree par chantier livre, la plus recente en premier. Format issu de
`agents/05-release-logger.agent.md` : court, operationnel, avec une prochaine
action imperative.

## 2026-12-30 — Doublons de logiciels dans FabInventory (2.27.4)

**Fait**
- Enquête sur la remarque de Steven (« un même logiciel apparaissait deux fois ») : import de scans (dédoublonnage par identité du master déjà en place), catalogue technique `software_catalog` (clé `software_name_norm` unique, choix de préparation regroupés), migration 13 et fusions de masters vérifiés ; deux défauts reproductibles trouvés.
- **Ajout manuel sur un master** : la comparaison au dernier scan et aux ajouts manuels existants se faisait sur le nom exact (la table `software_manual` ne gère que la casse). Ajouter « Firefox » quand le scan contient « Mozilla Firefox », ou « Blender » quand « Blender 4.2 » est déjà ajouté, créait une seconde ligne visible dans la fiche et l'export CSV. La comparaison passe désormais par la clé normalisée partagée (`FabInventory/FabInventory/software_names.py`, extraite de `app.py`) : un nom déjà collecté sous une variante est refusé avec le message « figure déjà dans le dernier scan », une variante d'un ajout manuel met à jour l'entrée existante, et la fiche master (tableau et carte « Logiciels ajoutés à la main », compteur compris) comme l'export CSV ne montrent chaque logiciel qu'une fois, y compris pour les doublons déjà en base (masqués à l'affichage sans perte de donnée).
- **Catalogue des logiciels (`logiciels`)** : le garde-fou anti-doublon de 2.x compare les noms normalisés mais ignorait les alias. Ajouter l'alias « VLC » à « VLC media player » puis créer un logiciel « VLC » était accepté ; un alias pouvait aussi reprendre le nom ou l'alias d'une autre fiche, et le même scan comptait alors pour deux logiciels. Le nom d'un nouveau logiciel ou d'une modification est refusé s'il correspond au nom ou à un alias d'un autre logiciel ; un alias est refusé s'il est déjà utilisé (nom ou alias) par un autre logiciel. Le test existant `test_alias_admin_ajoute_et_retire_la_couverture` est isolé du pack de base (il créait « VLC » à côté du « VLC media player » de démo) pour continuer à tester l'ajout d'alias sans ce conflit.
- **Nettoyage des données déjà en double** : nouvel outil manuel `FabInventory/FabInventory/tools/nettoyer_doublons_logiciels.py`, idempotent. Sans option, il ouvre la base en lecture seule et affiche seulement le rapport (aucune écriture). Avec `--apply`, il fusionne dans une transaction les fiches `logiciels` qui partagent une clé normalisée ou un alias (garde la plus ancienne, déplace versions, plugins, guide, demandes et alias, complète les champs vides et fusionne guides, versions et notes en double au lieu de les perdre), les ajouts manuels en double sur un même master (garde le plus ancien et concatène les notes) et supprime les ajouts manuels qui recoupent déjà le dernier scan. Une base absente ou illisible donne un message clair. Aucune installation réelle n'est touchée tant que l'outil n'est pas lancé à la main ; sauvegarde conseillée avant `--apply`.
- Version FabInventory 2.27.4, notes et changelog générés, README racine et README FabInventory mis à jour. Aucun changement de déploiement, de données du lycée, de Keycloak ni d'interface (pas de capture nécessaire) ; identité couleur FabInventory inchangée.
- Tests : `tests/test_software_manual.py` (+3 : variante collectée refusée, variante manuelle mise à jour, doublons existants masqués dans la fiche et l'export), `tests/test_logiciels_robustesse.py` (+3 : nom égal à un alias refusé, modification vers un alias refusée, alias en conflit avec un autre logiciel refusé), nouveau module `tests/test_doublons_logiciels.py` (simulation en lecture seule sans écriture, fusion d'un groupe de trois fiches avec versions/plugins/guides/demandes/alias, ajout manuel recouvrant le scan, idempotence, base absente ou illisible). Revue de code passée avant commit : carte manuelle filtrée avec la même clé normalisée que le tableau et l'export, fusion sans perte des guides et métadonnées, simulation en lecture seule, tests complétés.

**Vérifié**
- FabInventory : `python tests/run_all.py` — 58 modules, 446 tests OK (dont les 6 nouveaux tests dans `test_software_manual`, `test_logiciels_robustesse`, le nouveau module `test_doublons_logiciels` et les tests existants).
- Suite racine complète (hors `test_release_versions.py`, comme la CI) : 2288 tests OK (29 ignorés).
- `ruff check .`, `py_compile` des fichiers modifiés/nouveaux, `release_notes_gen.py --check` et `changelog_gen.py --check` des cinq applications, `scripts/generer_deploiement.py --check`, `git diff --check` OK.
- Sonde manuelle avant/après sur base temporaire : ajout manuel « Firefox » sur un scan « Mozilla Firefox » et création catalogue « VLC » après alias « VLC » étaient acceptés avant, refusés après ; l'outil de nettoyage a été essayé en simulation (aucune écriture) puis avec `--apply` puis rejoué (aucune modification).
- Revue de code (Review Risk Agent) passée avant commit ; corrections intégrées : carte des ajouts manuels filtrée avec le même dédoublonnage que le tableau et l'export, fusion sans perte des guides, versions, plugins et notes, simulation en lecture seule et erreurs de base claires, couverture de test élargie (groupe de trois fiches, ajout manuel recouvrant le scan, base vide).

**Non vérifié**
- Aucune base de production ni copie de la base du lycée n'a été inspectée : les doublons réels de Steven restent à confirmer (quel écran, quel logiciel). L'outil de nettoyage a été testé sur des bases temporaires fabriquées, pas sur une copie réelle.
- Le cas « même logiciel, deux fiches catalogue de noms réellement différents sans alias commun » (ex. « VLC » et « VLC media player » sans alias) n'est pas fusionné automatiquement : il faut un alias ou un choix manuel dans le catalogue.

**Prochaine action**
- Steven : dire sur quel écran le doublon a été vu (fiche master, catalogue `/admin/logiciels`, liste de préparation, export CSV) et de quel logiciel il s'agit ; si le doublon existe encore sur la base réelle, sauvegarder puis lancer `python tools/nettoyer_doublons_logiciels.py --db <chemin> --apply` (simulation d'abord sans `--apply`).

## 2026-12-30 — Rafraîchissement automatique des cartes du lanceur FabHome (1.58.0)

**Fait**
- `FabHome/static/js/launcher.js` : toutes les 60 s, un tour met à jour les cartes du lanceur `/` sans recharger la page (état et version des outils, pastilles « À jour / Mise à jour », bandeau de mise à jour, compteur et liste de la cloche). Le tour réutilise les routes existantes, sans nouvelle route : `POST /api/suite/apps/refresh` relit d'abord les manifestes (statut et version réels), puis `GET /api/suite/apps`, `GET /api/suite/updates` (cache GitHub 300 s conservé) et `GET /api/suite/notifications` partent en parallèle en `cache: no-store`.
- Discrétion : seules les valeurs qui changent sont réécrites (carte et cloche jamais reconstruites, les mêmes nœuds DOM restent), le défilement est conservé, un panneau de notifications ouvert reste ouvert et le focus ne bouge pas ; la liste de notifications n'est réécrite que si son contenu change.
- Échec ou requête figée : chaque requête est bornée à 8 s (`fetchBorne` + `Promise.race`, `AbortController` si disponible). Les dernières valeurs restent affichées avec un petit `⚠️ Actualisation indisponible` à côté de « TES OUTILS » (`FabHome/templates/launcher.html`, `FabHome/static/css/launcher.css` : ambre `#b45309`, `#fbbf24` en thème sombre, aucune animation), et le tour suivant réessaie puis efface l'avertissement. Aucun blocage si le backend ou une route ne répond jamais.
- Onglet masqué (`document.visibilityState === 'hidden'`) : minuteur suspendu, aucun appel ; au retour, un seul tour part immédiatement puis le minuteur de 60 s repart. Le bouton manuel « Vérifier » garde sa priorité (le tour automatique n'écrase pas sa lecture des mises à jour).
- Version FabHome 1.58.0 (`FabHome/routes/__init__.py`), notes et changelog générés (`release_notes_gen.py`, `changelog_gen.py`), README racine et README FabHome complétés. Aucun changement d'authentification, de Keycloak, de données ni de déploiement ; l'intervalle reste fixe à 60 s (le réglage `refresh_interval` du tableau de bord n'est pas réutilisé, les réglages gardent leurs onglets Apparence/Données allégés).
- Passe de revue (Review Risk Agent) : le premier jet ne lisait que `GET /api/suite/apps` (état en base, jamais rafraîchi sans clic sur « Vérifier ») et pouvait se figer sur une requête qui ne répond rien ; corrigé par le `POST /api/suite/apps/refresh` existant avant les lectures et le délai borné de 8 s, avec tests de requête figée et de reprise. Test existant `test_launcher.py` (littéral `badge.textContent = 'À jour'`) préservé.
- Tests : `FabHome/tests/test_launcher_refresh.py` (11 tests) + pilote `FabHome/tests/js/launcher_refresh_dom_check.js` (intervalle 60 s, tour de 4 routes existantes, mêmes nœuds DOM, panneau/focus/défilement conservés, onglet masqué + retour, échec réseau avec valeurs gardées et ⚠️, reprise, requête figée libérée à 8 s) ; `launcher_bell_states_check.js` adapté au cache de signature de la cloche.
- Captures : `tools/gui_capture/capture_rafraichissement_fabhome.py` → `docs/captures/2026-12-30-rafraichissement-cartes-fabhome/` (8 PNG + `mesures.json` + README) : avant (`launcher.js` de `main`, aucun changement après 60 s), après (FabTrack v2.34.0 → v2.35.0 et « À jour », PretGo « En ligne » → « Hors ligne », cloche 1 → 2, bandeau « À jour », sans rechargement, même nœud DOM), échec réseau (⚠️ + valeurs gardées), panneau ouvert + défilement 74 px conservés, téléphone 390 px.

**Vérifié**
- FabHome : suite complète `unittest discover -s tests` 513 tests OK, dont les 11 nouveaux `test_launcher_refresh` et les 190 tests ciblés (`test_launcher`, `test_launcher_badge_states`, `test_launcher_update_controls`, `test_launcher_theme`, `test_launchpad`).
- Suite racine complète (hors `test_release_versions.py`, comme la CI) : 2288 tests OK (29 ignorés) ; `tests/test_codeql_config.py` liste la capture dans `AUTRES_BINDS` (port libre sur 127.0.0.1).
- `ruff check .`, `node --check FabHome/static/js/launcher.js`, `release_notes_gen.py --check`, `changelog_gen.py --check`, `scripts/generer_deploiement.py --check`, `git diff --check` OK.
- Captures relues visuellement : « avant » 60 s après changement serveur identique à l'état initial (FabTrack v2.34.0 / « Mise à jour disponible », PretGo « En ligne », cloche 1, bandeau « Mise à jour disponible ») ; « après » FabTrack v2.35.0 / « À jour », PretGo « Hors ligne », cloche 2, bandeau « À jour », mêmes nœuds DOM et une seule navigation ; échec réseau : « ⚠️ Actualisation indisponible » discret à côté de « TES OUTILS », valeurs et panneau conservés, défilement 74 px inchangé, focus toujours sur le panneau ; téléphone 390 px lisible.

**Non vérifié**
- Vraies apps arrêtées/redémarrées et vrai réseau : les manifestes, releases GitHub et notifications sont simulés dans les captures ; l'horloge Playwright est avancée de 60 s.
- Vrai onglet masqué dans un navigateur : couvert par les tests à minuteurs simulés, pas par une capture.
- `/tableau-de-bord` (santé, météo, widgets, services) garde ses propres intervalles et n'est pas modifié par ce chantier.

**Prochaine action**
- Steven : laisser le lanceur ouvert plus d'une minute avec une app qui change d'état ou de version pour voir les cartes se mettre à jour seules ; couper le réseau du poste un instant pour voir « ⚠️ Actualisation indisponible » puis son effacement au tour suivant ; dire si 60 s convient ou s'il faut un réglage d'intervalle.

## 2026-12-29 — Écran de chargement du lanceur avec l'étape en cours (interface v2.71)

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` (interface v2.71 · 29/12/2026) : écran de chargement sobre `#chargementLanceur` par-dessus le lanceur, une ligne par étape : « Connexion au serveur… », « Vérification de la version… », « Vérifications de la suite… », « Ouverture de <app>… ». ✅ sur une étape passée, anneau discret sur celle en cours, cercle vide sur les étapes à venir ; ⚠️ et phrase claire si une vérification échoue ou dépasse son délai (version : 4 s ; suite : plafond existant de 8 s). Aucune étape ne bloque le lanceur.
- Même écran au clic sur « Se reconnecter » (titre « Reconnexion au serveur », mêmes quatre étapes) et au clic sur « Ouvrir » dans « Vos adresses » (trois premières étapes cochées, dernière ligne « Ouverture de FabHome… », carte à la couleur et au symbole de l'application : FabHome jaune 🏠, FabTrack vert 🛠️, PretGo bleu 📦, FabBoard violet 📺, FabInventory orange 💻 ; FabLab Suite garde encre et bleu ⚒). Échec d'ouverture du navigateur : ⚠️ lisible puis fermeture.
- `prefers-reduced-motion` : anneau arrêté, symbole fixe ⏳ ; aucune autre animation ajoutée. `refreshChannelCheck` partage une seule lecture du canal à la fois et renvoie son résultat ; `refreshHealthPanel` renvoie le rapport lu (ou `null`).
- Tests : `tests/js/chargement_lanceur_check.js` + `tests/test_chargement_lanceur.py` (16 tests : une ligne par étape, coche ✅, version lente ou en échec → ⚠️ sans blocage, reprise d'une vérification après le plafond, échec de connexion, reconnexion, mouvement réduit, ouverture d'application, identités, HTML/CSS/JS sans secret ni ressource externe) ; versions d'interface mises à jour dans les tests en dur (`test_beta_channel`, `test_refonte_gui_sso`, `test_audit_valeurs_en_dur`, `test_simple_setup`).
- Passe de revue (Review Risk Agent) : verrou de lecture du canal libéré au plafond (sinon un backend figé bloquait les vérifications suivantes), étape « terminé / en cours / en attente / avertissement » annoncée aux lecteurs d'écran, conteneurs derrière l'écran rendus inertes avec focus sur la carte, contraste des lignes en attente porté à 5,7:1, code mort retiré (`chargementNote`, couleurs JS dupliquées). Précision : l'étape « Vérification de la version… » lit le canal et le helper du lanceur (`launcher_channel_status`) ; la version GitHub de l'interface est vérifiée par `run_fabsuite_ssh.ps1` avant l'ouverture de la fenêtre.
- Captures Playwright : `tools/gui_capture/capture_chargement_lanceur.py` → `docs/captures/2026-12-29-chargement-lanceur/` (avant v2.70 et après v2.71 du démarrage, de « Se reconnecter », de l'ouverture FabHome/FabTrack, version non vérifiée, téléphone 390 px, mouvement réduit). Documentation : README des captures, README racine, `docs/VALIDATION-MAISON.md`.
- Aucun changement d'authentification, de Keycloak, des données ni du déploiement.

**Vérifié**
- Tests ciblés : `tests.test_chargement_lanceur` (16 OK), `tests.test_persistance_connexion`, `tests.test_interface_ids`, `tests.test_simple_setup`, `tests.test_audit_valeurs_en_dur`, `tests.test_refonte_gui_sso`, `tests.test_beta_channel` : 303 tests OK ; `node --check web/js/app.js` OK.
- Suite racine complète (hors `test_release_versions.py`, comme la CI) : 2288 tests OK (29 ignorés) ; `ruff check .`, `release_notes_gen.py --check` (5 apps), `scripts/generer_deploiement.py --check`, `git diff --check` OK.
- Captures relues visuellement : écran centré et lisible, textes nets, coches ✅ et avertissement ⚠️ visibles, cartes FabHome jaune 🏠 et FabTrack vert 🛠️ distinctes, 390 px lisible, mouvement réduit avec ⏳ ; avant = simple ligne d'état sans écran dédié.

**Non vérifié**
- Vraie fenêtre Windows (Edge/WebView2) et vraie connexion SSH ; la capture utilise le vrai HTML/CSS/JS dans Chromium avec un faux `/eel.js`.
- Vraie coupure réseau ou GitHub réellement lent : simulé par des promesses en attente.
- Côté CI : résultats à confirmer après poussée.

**Prochaine action**
- Steven : lancer le lanceur avec le serveur allumé pour voir l'écran de chargement au démarrage ; couper le serveur puis cliquer sur « Se reconnecter » pour voir le même écran ; vérifier que le retour dans l'interface est automatique.

## 2026-12-29 — Page de secours locale des postes kiosque (FabBoard, PretGo)

**Fait**
- `scripts/poste_secours.py` (bibliothèque standard seulement) : petit serveur HTTP sur `127.0.0.1` qui sert la page de secours (`/`), l'état de la surveillance (`/etat`) et la redirection de retour (`/ouvrir`, uniquement vers l'adresse d'application configurée), sonde le serveur sur `/api/fabsuite/health` (réponse < 500 = joignable) et pilote le navigateur kiosque (Edge/Chrome `--kiosk`, profil dédié `%LOCALAPPDATA%\FabSuite\kiosque-<app>`) : relance sur la page de secours quand le serveur tombe, retour automatique dans l'application quand il revient, relance si le navigateur meurt. Copie locale de la page et manifeste dans `%LOCALAPPDATA%\FabSuite\secours-poste` (même principe que `secours-hors-ligne` du lanceur).
- Page sobre et lisible à 3 m : nom, symbole/emoji et couleurs d'identité des cinq applications (FabTrack vert, FabBoard violet, PretGo bleu, FabHome jaune, FabInventory orange), message « Serveur injoignable. Nouvel essai… », compteur d'essais, nouvel essai toutes les 5 s par défaut, retour automatique via `/etat` puis `/ouvrir`, aucune ressource externe, aucun secret, animations coupées si `prefers-reduced-motion`.
- `FabBoard/ecran_kiosque.bat` et `PretGo/comptoir_kiosque.bat` (CRLF) : lanceur plein écran avec boucle de relance (`:boucle` … `goto boucle`, 3 s), adresse du serveur réglable en tête (`URL_SERVEUR`) ou en argument, message clair si Python manque, aucun `pause`.
- Tests `tests/test_poste_secours.py` (32 tests) : contenu et couleurs de la page, absence de secret/ressource externe, serveur local et en-têtes, `/etat` et `/ouvrir` sans redirection ouverte, logique de nouvel essai et décisions du navigateur, cycle complet, copie locale, `.bat`.
- Captures Playwright : `tools/gui_capture/capture_poste_secours.py` vers `docs/captures/2026-12-29-poste-secours/` (avant page blanche du navigateur, après FabBoard/PretGo/FabTrack en 1920 × 1080, retour automatique vérifié). Documentation : `docs/POSTE-SECOURS.md`, README racine, README PretGo et FabBoard, captures README.
- Versions et notes : PretGo 1.43.0 et FabBoard 3.45.0 (`APP_VERSION`, tête de `static/release-notes.json`, changelog README). Aucune autre application touchée ; aucun changement d'authentification, de Keycloak, des règles d'accès ni des données.

**Vérifié**
- `python3 -m unittest tests.test_poste_secours` : 32 OK ; `ruff check` sur les fichiers Python ajoutés OK ; `python3 changelog_gen.py --app ./PretGo --check` et `--app ./FabBoard --check` OK.
- Essai réel du script CLI sans navigateur : `/etat` renvoie `en_ligne` vrai quand un serveur local répond, `/ouvrir` redirige vers l'application, `/` sert la page.
- Captures relues visuellement : page blanche avant ; page FabBoard violette avec 📺, page PretGo bleue avec 📦, page FabTrack verte avec 🛠️, textes nets en 1920 × 1080 ; retour automatique : après démarrage du serveur simulé, la page passe seule sur l'URL de l'application sans clic ni touche.

**Non vérifié**
- Poste kiosque Windows réel : exécution des `.bat`, lancement réel d'Edge/Chrome en `--kiosk`, arrêt ciblé du navigateur kiosque par `taskkill /PID … /T /F`, retour visuel sur l'écran mural. Coupure réseau réelle et session Keycloak réelle non rejouées. `release_notes_gen.py --check` local non concluant faute de tags dans le clone de travail (CI avec tags complets).

**Prochaine action**
- Steven : sur le PC de l'écran mural et sur le comptoir, placer les `.bat` dans le dépôt, vérifier `URL_SERVEUR`, lancer `FabBoard/ecran_kiosque.bat` puis `PretGo/comptoir_kiosque.bat`, couper le serveur (ou débrancher le réseau) pour voir la page de secours, puis rétablir et confirmer le retour automatique dans l'application.

## 2026-12-27 — Réinitialisation du mot de passe des quatre outils d'entretien (API 3)

**Fait**
- `fabsuite_fiche.py` (API 3) : bloc `reinitialisation` étendu à trois types génériques — `django` (avec `workdir`), `bcrypt_yaml` (`users_file`, `login_path`) et `pocketbase` — avec validation des chemins, comptes et URL locale.
- `fabsuite_outils.py` (API 3) : `reinitialiser_mot_de_passe` applique réellement le changement dans l'outil, d'abord en écrivant le fichier d'identifiants et le registre `~/fabsuite-installer/outils-entretien.json` (600, atomique), puis dans l'outil ; restauration locale à l'identique si l'outil refuse. `django` : `set_password` + `check_password` par `manage.py shell` dans le conteneur. `bcrypt_yaml` (Dozzle) : réécriture du hash bcrypt dans `users.yml`, vérification HTTP formulaire, rechargement à chaud puis redémarrage du seul conteneur si nécessaire, ancien fichier restauré en cas d'échec. `pocketbase` (Beszel) : mise à jour API des collections `users` et `_superusers`, vérification des deux reconnexions, retour arrière en cas d'échec. Le fichier d'identifiants conserve les autres lignes (ntfy de Healthchecks, labels, URL). Statut : `can_reset_password`, `reset_password_reason`, aucun mot de passe. Aucun nom d'outil en dur dans ce module.
- `fabsuite_ssh_gui.py` : marqueurs `FICHE_API_MARKER` et `OUTILS_API_MARKER` en version 3.
- GUI (`web/js/app.js`, `web/css/app.css`) : bouton « Réinitialiser le mot de passe <outil> » pour les quatre outils avec compte ; bouton désactivé avec raison visible et en infobulle si la méthode manque ; confirmation ; après succès, bloc « Nouveau mot de passe de <outil> » affiché une seule fois avec identifiant, mot de passe, « Copier le mot de passe » et « Fermer » (champ vidé) ; le mot de passe n'apparaît jamais dans le statut. Libellés homogènes entre les quatre outils.
- `servlefchr` : sauvegarde `outils.json` et `fabsuite-install-state.json` (`.bak-20261227-155541-reset`, 600), ajout de `reinitialisation` pour Dozzle, Beszel et Healthchecks et `workdir` pour GlitchTip (`/code`) et Healthchecks (`/opt/healthchecks`), régénération de la fiche en API 3, copie des modules API 3.
- Tests : `tests/test_outils.py` (`ReinitialisationOutilsTest` : Django/Healthchecks avec conservation ntfy, bcrypt_yaml succès/rechargement/redémarrage/échec/autre compte, PocketBase succès/4 échecs, rollback local, statut avec raison ; `CarteOutilsFrontTest` : boutons, désactivation, mot de passe affiché une fois, copie, fermeture, aucune fuite dans le statut), `tests/test_fiche.py` (validation des trois types et rejets), `tests/test_gui_entretien.py` (les quatre outils transmettent `--comptes` et `log_output=False`), `tests/js/outils_check.js`.
- Captures Playwright : `tools/gui_capture/capture_reset_mots_de_passe_outils.py` vers `docs/captures/2026-12-27-reset-mots-de-passe-outils/` (avant, après, bouton désactivé avec raison, confirmation, nouveau mot de passe). Documentation : `docs/AUDIT-ETAT-INSTALLATION.md`, `docs/REFONTE_GUI_SSO.md`, `docs/VALIDATION-MAISON.md`, README des captures.

**Vérifié**
- `python -m unittest tests.test_outils tests.test_fiche tests.test_gui_entretien` : 81 OK ; `python -m ruff check .` OK ; `node --check web/js/app.js` OK.
- Essai réel sur `servlefchr`, une réinitialisation par outil : GlitchTip, Dozzle, Beszel, Healthchecks — ancien mot de passe refusé et nouveau accepté (GlitchTip : connexion HTTP allauth avec CSRF 200 authentifié ; Dozzle : `POST /api/token` formulaire 200 avec cookie ; Beszel : `users` et `_superusers` 200 ; Healthchecks : `POST /accounts/login/` puis redirection `/projects/`). Fichier d'identifiants = registre = bouton `credentials` pour les quatre, modes 600 (dont `users.yml`). Statut : 4 outils `has_credentials` et `can_reset_password` vrais, Diun faux avec raison,   aucun `mot_de_passe`. **Aucun conteneur redémarré** (Dozzle a rechargé le hash à chaud), conteneurs du lycée inchangés, aucune donnée du lycée touchée. Après durcissement (transaction Django), GlitchTip et Healthchecks réessayés avec succès : ancien refusé, nouveau accepté, fichiers et registre synchronisés.

- Captures relues : bouton présent seulement pour GlitchTip avant, les quatre après ; bouton Dozzle grisé avec raison ; modale de confirmation ; bloc nouveau mot de passe affiché une fois et absent du statut ; fermeture OK.
- Revue de code : échecs de rollback bcrypt, PocketBase (`users`) et restauration locale désormais signalés explicitement ; vérification de dossier sans création de dossier ; mise à jour Django dans `transaction.atomic()` ; délai lanceur 300 s ; extraction `tar` de la capture durcie (CodeQL).

**Non vérifié**
- Fenêtre du lanceur ouverte et clic réel sur « Réinitialiser le mot de passe » dans l'interface Windows : le backend, les modules serveur, les tests et les captures Playwright avec données simulées sont validés ; le clic depuis la fenêtre réelle reste à faire par Steven. Le redémarrage de Dozzle n'a pas été nécessaire lors de l'essai (le rechargement à chaud a suffi) ; le chemin avec redémarrage automatique est couvert par les tests unitaires.

**Prochaine action**
- Steven : ouvrir le lanceur, aller dans Entretien > Outils, cliquer sur « Réinitialiser le mot de passe <outil> » pour un outil, confirmer, copier le nouveau mot de passe affiché une fois, puis vérifier la connexion à la page de l'outil avec ce nouveau mot de passe ; le retrouver ensuite avec « Identifiants ».

## 2026-12-27 — Raccourci Bureau « Validation FabLab Suite » vers le dossier docs

**Fait**
- PC Windows : raccourci `C:\Users\natah\Desktop\Validation FabLab Suite.lnk` créé (cible `explorer.exe`, argument `E:\Fablab-suite\repo\docs`, icône Explorateur). Le raccourci existant `FabLab Suite.lnk` (lanceur stable) n'a pas été modifié.
- `docs/VALIDATION-MAISON.md` : nouvelle étape « 0. Retrouver cette fiche » (raccourci Bureau, dossier attendu, chemin de secours).

**Vérifié**
- Lancement réel du raccourci via `Start-Process` : une fenêtre Explorateur s'ouvre sur `file:///E:/Fablab-suite/repo/docs`, dossier nommé `docs`, contient `VALIDATION-MAISON.md` (32 éléments). Fenêtre refermée après contrôle. `FabLab Suite.lnk` toujours cible du lanceur (`/main/run_fabsuite_ssh.ps1`).

**Non vérifié**
- Double-clic physique de Steven sur l'icône (lancement effectué par `Start-Process` sur le vrai `.lnk`).

**Prochaine action**
- Steven : double-cliquer sur le raccourci « Validation FabLab Suite » du Bureau pour ouvrir le dossier `docs` et le fichier `VALIDATION-MAISON.md`.

## 2026-12-27 — Comptes préconfigurés des outils d'entretien (GlitchTip, Dozzle, Beszel, Healthchecks)

**Fait**
- `fabsuite_modes.py` : constante `FICHIER_COMPTES_OUTILS = "outils-entretien.json"`.
- `fabsuite_fiche.py` : un outil peut déclarer `comptes: {"fichier": "/chemin/absolu"}` (chemin absolu validé).
- `fabsuite_outils.py` (API 2) : registre unique `~/fabsuite-installer/outils-entretien.json` (écriture atomique 600, schéma 1) ; `status` importe automatiquement les fichiers texte déclarés si le registre manque ou est plus ancien (même logique que `sync-credentials`) ; `credentials` rend un compte à la demande ; `status` expose seulement `has_credentials`, `identifiant`, `credentials_created_at` ; `reset-password` met à jour le fichier texte ET le registre (chemin par défaut si `--comptes` absent), sans jamais renvoyer le mot de passe dans le journal ou dans la réponse de statut, et conserve l'URL existante. CLI : `--comptes` sur `status`, `reset-password`, `credentials`, `sync-credentials`. Repli `getattr` pour `fabsuite_modes` si une vieille copie est encore sur le serveur.
- `fabsuite_ssh_gui.py` : marqueur `OUTILS_API_VERSION = 2`, `comptes_path` transmis dans `outils_status` et `reset-password`, nouvelle méthode exposée `outils_credentials(outil_id)` qui lit le registre côté serveur avec `log_output=False` et renvoie l'URL publique, l'identifiant, le mot de passe et la date.
- GUI (`web/js/app.js`, `web/css/app.css`) : bouton **Identifiants** à côté d'**Ouvrir** pour chaque outil avec compte ; panneau avec adresse, identifiant (+ Copier), mot de passe masqué (+ Afficher/Masquer, Copier), date et note ; fermeture du panneau qui efface le champ.
- `servlefchr` : `outils.json` sauvegardé puis complété (`comptes.fichier` pour GlitchTip, Dozzle, Beszel, Healthchecks) ; `outils.json` et `fabsuite-install-state.json` régénérés. Compte GlitchTip dédié `admin@fabsuite.local` créé (superuser, role owner dans l'organisation `Admin`, 5 projets) et enregistré dans `~/glitchtip/identifiants-admin.txt` (600) ; le compte personnel `s.lefrancois54@gmail.com` reste actif et intact. Registre `~/fabsuite-installer/outils-entretien.json` (600) créé avec les 4 comptes (Diun : aucun compte).
- Décision GlitchTip : compte admin dédié plutôt que le compte personnel de Steven, car son mot de passe n'était enregistré nulle part et le bouton de réinitialisation aurait changé son mot de passe personnel. La console Keycloak `kcadmin` reste dans la vue Connexion (pas de doublon dans le registre).
- Tests : `tests/test_outils.py` (registre 600, schéma, import, statut sans mot de passe, reset qui met à jour le registre, CLI), `tests/test_fiche.py` (`comptes.fichier`), `tests/test_gui_entretien.py` (`outils_credentials`, `--comptes`, mode local), `tests/js/outils_check.js` (bouton, panneau, mot de passe masqué, copie, fermeture). Captures Playwright : `tools/gui_capture/capture_comptes_outils.py` vers `docs/captures/2026-12-27-comptes-outils/`.
- Documentation : `docs/AUDIT-ETAT-INSTALLATION.md`, `docs/VALIDATION-MAISON.md`, `docs/REFONTE_GUI_SSO.md`.

**Vérifié**
- `python -m unittest tests.test_outils tests.test_fiche tests.test_gui_entretien` : 64 OK ; `test_launcher_cache_modules`, `test_launcher_canal`, `test_refonte_gui_sso`, `test_audit_valeurs_en_dur` : 68 OK (1 ignoré) ; `ruff check` OK ; `py_compile` et `node --check web/js/app.js` OK.
- Captures avant/après relues : bouton Identifiants absent avant, présent après pour GlitchTip, Dozzle, Beszel et Healthchecks ; panneau avec identifiant et URL, mot de passe masqué puis affiché au clic ; fermeture qui retire le panneau.
- `servlefchr` : registre `outils-entretien.json` en 600 ; `sync-credentials` importe les 4 outils ; `status` ne contient aucun `mot_de_passe` et marque `has_credentials=True` pour les 4 outils (Diun `False`). `credentials` rend un compte pour les 4 ; GlitchTip : mot de passe du registre = fichier texte et `check_password` vrai, compte superuser/staff/actif, role owner dans l'organisation 3, 5 projets, compte de Steven intact ; Healthchecks : `check_password` vrai, superuser ; Beszel : `auth-with-password` HTTP 200 ; Dozzle, Beszel, Healthchecks redirigent ou exigent une connexion. `reset-password` réel sur GlitchTip : nouveau mot de passe écrit dans le fichier et dans le registre (même valeur, `check_password` vrai), `cree_le` conservé, modes 600. Aucun conteneur redémarré, aucune donnée du lycée touchée.

**Non vérifié**
- Fenêtre du lanceur ouverte et connectée en SSH à `servlefchr` pour cliquer « Identifiants » : le backend et le module serveur sont testés (tests + commandes réelles identiques côté serveur) et le rendu est vérifié par captures Playwright avec données simulées ; la connexion dans chaque page web des outils depuis le panneau reste à faire par Steven.

**Prochaine action**
- Steven : ouvrir le lanceur, aller dans Entretien > Outils, cliquer sur « Identifiants » pour GlitchTip (compte `admin@fabsuite.local`), Dozzle, Beszel et Healthchecks, puis confirmer que chaque page web s'ouvre et se connecte.

## 2026-12-27 — Retour 13:31 : ancien raccourci épinglé de la barre des tâches réparé (interface v2.70)

**Fait**
- Diagnostic sur le PC Windows : à 13:29, l'ancien raccourci épinglé de la barre des tâches (`%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\FabLab Suite.lnk`, daté du 20/12) lançait encore `beta/run_fabsuite_ssh.ps1 -Branch beta` ; l'ancien script a recréé `FabSuite\ssh-gui` (cache v2.68 bêta, schéma 66) et `FabSuite\workspace`. Le raccourci du Bureau était déjà correct. Aucun temporaire, aucune tâche planifiée ni secours hors ligne en cause.
- `fabsuite_modes.py` : constantes `RACCOURCI_BARRE_TACHES_DOSSIER` et `RACCOURCI_MENU_DEMARRER_DOSSIER`.
- `fabsuite_ssh_gui.py` : `desktop_shortcut_status` contrôle aussi les raccourcis épinglés existants (barre des tâches, menu Démarrer) et signale un ancien canal ou un vieux script ; `create_desktop_shortcut` réécrit le raccourci du Bureau ET les raccourcis épinglés existants avec le script du canal installé. Message et libellé adaptés (« Le raccourci épinglé (barre des tâches) ne suit pas le canal installé… »).
- Tests `test_launcher_canal` : détection d'un raccourci épinglé bêta ancien, mise à jour du raccourci épinglé avec le Bureau, `test_ssh_key_install` isolé des raccourcis épinglés réels.
- PC : ancien raccourci épinglé sauvegardé dans `artifacts\sauvegarde-pc-lanceur-20261227\raccourcis\`, puis raccourcis Bureau et barre des tâches réécrits vers `main` stable ; `ssh-gui` et `workspace` supprimés à nouveau.
- Documentation : `docs/captures/2026-12-27-lanceur-sans-cache/README.md`, `docs/VALIDATION-MAISON.md`, `docs/AUDIT-VALEURS-EN-DUR-GUI.md`.

**Vérifié**
- `python -m ruff check` OK ; `test_launcher_canal` 24 OK ; tests raccourci de `test_ssh_key_install` OK (5 échecs préexistants bash/chmod Windows).
- PC Windows : lancement réel du raccourci épinglé de la barre des tâches réécrit → fenêtre « FabSuite Installer » avec « interface v2.70 · stable » et « Interface 2.70 utilisée · stable (téléchargée à chaque lancement). » ; aucun avertissement de raccourci. Lancement réel du raccourci du Bureau → même résultat. Après fermeture : aucun processus Python/PowerShell du lanceur, aucun `FabSuite\ssh-gui` ni `FabSuite\workspace`, aucun temporaire `FabSuite-lancement-*` ; `secours-hors-ligne` en schéma 70, version 2.70. Captures : `diagnostic-1331-fenetre-268.png`, `apres-correction-raccourci-barre-taches.png`, `apres-correction-raccourci-bureau.png`.

**Non vérifié**
- Clic physique de Steven sur l'icône de la barre des tâches (lancement effectué par `Start-Process` sur le vrai `.lnk`) ; coupure réseau totale non simulée ; session Keycloak réelle non rejouée. Aucun conteneur `servlefchr` redémarré.

**Prochaine action**
- Steven : fermer toutes les fenêtres du lanceur puis rouvrir par le raccourci du Bureau ou l'icône de la barre des tâches ; vérifier l'en-tête « interface v2.70 · stable ».

## 2026-12-27 — Lanceur sans cache local : interface retéléchargée à chaque lancement (interface v2.70)

**Fait**
- `run_fabsuite_ssh.ps1` : suppression du cache persistant `%LOCALAPPDATA%\FabSuite\ssh-gui` et du clone `FabSuite\workspace`. En ligne, l'interface complète du canal installé (`main` ou `beta`) est TOUJOURS téléchargée dans un dossier temporaire unique `%TEMP%\FabSuite-lancement-<guid>`, version et SHA-256 de `web/index.html` vérifiés, puis le dossier est supprimé en `finally`. Le fichier `run_fabsuite_ssh.ps1` fait partie des fichiers obligatoires téléchargés.
- Un seul repli persistant : `%LOCALAPPDATA%\FabSuite\secours-hors-ligne` avec `secours.json` (schéma 70), remplacé après chaque téléchargement vérifié et jamais lu quand GitHub répond. Hors ligne (panne réseau ou `-Offline`) : message « Pas de reseau : interface locale vX utilisee (canal ..., non verifiee). », lancement du secours s'il est complet et du bon canal ; sinon erreur claire et code non nul.
- Raccourci Bureau : la commande tente `Invoke-RestMethod` (20 s) et, en cas d'échec réseau, lance explicitement `secours-hors-ligne\run_fabsuite_ssh.ps1 -Offline` (avec `-Branch beta` sur le canal bêta).
- `fabsuite_ssh_gui.py` : retrait de `analyser_cache_lanceur`, `repair_launcher_cache`, `_cache_gui_dossier`, `CACHE_CORE_FILES` et du candidat `FabSuite\workspace` ; le helper attendu est d'abord celui de l'interface courante (téléchargée ou secours) ; la tâche planifiée `--pull-backup` vise le secours persistant (repli sur le script courant). `launcher_channel_status` ne renvoie plus d'état `cache`.
- `fabsuite_modes.py` : `CACHE_SCHEMA_LANCEUR = 70`, `SOUS_DOSSIER_SECOURS_LANCEUR = "secours-hors-ligne"`, `MANIFESTE_SECOURS_LANCEUR = "secours.json"` (remplace les constantes du cache).
- `web/index.html` v2.70 : retrait des boutons « Réparer le cache » (`simpleCacheRepair`, `channelCheckRepairCache`). `web/js/app.js` : plus de bloc cache dans la vérification du canal ; en-tête « Interface X utilisée · stable (téléchargée à chaque lancement) » ou, hors ligne, « Pas de réseau : interface locale X utilisée · stable (non vérifiée) ».
- Tests : `test_launcher_cache_refresh` et `test_launcher_gui_version` réécrits pour le téléchargement systématique, le temporaire supprimé, le secours hors ligne, le refus d'un mauvais canal/un ancien schéma et le raccourci avec repli ; tests canal, modules, audit, Python, simple setup, persistance, bêta et offsite adaptés.
- Documentation : `docs/VALIDATION-MAISON.md`, `README.md`, audits des valeurs en dur et état d'installation, `docs/captures/2026-12-27-lanceur-sans-cache/README.md`.

**Vérifié**
- CI de la PR #586 verte : `Script PowerShell (pwsh)`, `unittest (racine)`, `unittest FabInventory`, `Cinq scénarios Playwright`, `Analyse python`, `Analyse javascript-typescript`, `Dependances vulnerables`, `CodeQL`. Fusionnée dans `main` (`7fa884a`).
- PowerShell 5.1 réel (`powershell.exe`) contre serveur HTTP local : 16 scénarios OK (téléchargement systématique, temp supprimé, absence de `ssh-gui`, secours créé/remplacé, hors ligne, mauvais canal/sans canal/ancien schéma/incomplet refusés, fichier distant absent, canal bêta, raccourci sans BOM).
- PC Windows : sauvegarde `E:\Fablab-suite\artifacts\sauvegarde-pc-lanceur-20261227` (archive `FabSuite-localappdata.zip`, 2 550 fichiers, CRC vérifié, raccourcis et icône copiés) ; nettoyage `ssh-gui`, `workspace`, ancien backup et deux vieux raccourcis. Raccourci Bureau réécrit, puis lancé en vrai : fenêtre « FabSuite Installer » avec « interface v2.70 · stable » et « Interface 2.70 utilisée · stable (téléchargée à chaque lancement). » ; `secours-hors-ligne` créé (schéma 70, version 2.70, SHA-256), temporaire supprimé à la fermeture, aucun `ssh-gui` ni `workspace` recréé. Repli réel : `secours-hors-ligne/run_fabsuite_ssh.ps1 -Offline -RefreshOnly` → « Pas de reseau : interface locale v2.70 utilisee (canal stable, non verifiee). » (code 0).
- Captures réelles avant/après : `docs/captures/2026-12-27-lanceur-sans-cache/` (`avant-vraie-fenetre.png` avec l'ancien cache, `apres-vraie-fenetre.png` avec v2.70 téléchargée).

**Non vérifié**
- Coupure réseau totale du PC non simulée pour ne pas couper la session : le repli est vérifié par `-Offline`, serveur injoignable et le script PowerShell local. Session Keycloak réelle non rejouée. Tests bash/git sous Windows locaux non concluants pour raison d'environnement (validés en CI Linux).

**Prochaine action**
- Relancer le raccourci du Bureau et vérifier l'en-tête « interface v2.70 · stable » ; en cas de coupure Internet, vérifier le message « Pas de réseau : interface locale … utilisée (non vérifiée) » puis relancer une fois le réseau revenu. Aucun conteneur `servlefchr` redémarré.

## 2026-12-27 — Lanceur stable : canal actif, sonde FabInventory, icône et SSO FabInventory (interface v2.69)

**Fait**
- `fabsuite_ssh_gui.py` : le raccourci et le cache attendus suivent le canal actif/installé (`active_channel`) et non plus `beta_installed`. Sur un serveur stable avec une bêta arrêtée, le lanceur exige donc stable et propose « Réparer le raccourci » / « Réparer le cache ».
- Sonde santé : `_repair_app_health` et `fabsuite_demarrage._sonde_http` acceptent 2xx, 3xx et 401 comme preuve que l'application répond (FabInventory admin-only renvoie 401 sur `/api/fabsuite/health` et 200 sur `/admin/login`). Fini la fausse alerte « FabInventory ne répond plus ».
- Interface v2.69 · 27/12/2026 et cache lanceur schéma 69 (`fabsuite_modes.py`, `run_fabsuite_ssh.ps1`, `web/index.html`) ; tests en dur et `docs/AUDIT-VALEURS-EN-DUR.md` mis à jour.
- FabInventory : routes publiques `/favicon.ico` et `/apple-touch-icon.png` (icône `icon-inventory.png`), liens `<link rel="icon">` sur la page de connexion, redirection automatique des pages anonymes vers `/oidc/login` quand le SSO est actif (mode secours/local inchangé). Tests accès/SSO mis à jour.
- FabHome : la carte Outils utilise l'icône `icon` du manifeste enregistré (repli `bi-pc-display` pour FabInventory au lieu de `bi-database`), le favicon de la carte vient de FabInventory, et le test d'URL `/api/suite/test-url` accepte un 401 comme preuve que l'application répond.
- Décalage v2.25.1 de la carte FabHome : la base et le HTML live servaient déjà 2.26.0 ; c'était un rendu/onglet antérieur à la mise à jour, pas un cache serveur.
- Publication : FabHome 1.57.1 et FabInventory 2.27.0 (`APP_VERSION`, `static/release-notes.json`, changelog README) pour satisfaire le contrôle CI des notes en attente.
- Captures avant/après : `docs/captures/2026-12-27-interface-stable/` ; `docs/VALIDATION-MAISON.md` indique l'en-tête attendu « interface v2.69 · stable » et les boutons de réparation.

**Vérifié**
- Tests ciblés racine : `test_launcher_canal` 26 OK, `test_launcher_cache_modules` 12 OK, `test_fiche` 18 OK, `test_simple_repairs` 117 OK, `test_audit_valeurs_en_dur` 14 OK, `test_gui_simple_mode` 20 OK, `test_refonte_gui_sso` 18 OK ; FabHome `test_launcher` 90 OK, `test_launchpad` 63 OK, `test_outbound_safety` OK ; FabInventory `test_admin_roles`, `test_sso_mode`, `test_csrf_protection`, `test_read_privacy`, `test_oidc_sso`, `test_access_policy`, `test_security_xss`, `test_phase4_dashboard` OK ; `python -m ruff check` OK sur les fichiers modifiés ; `release_notes_gen.py --check` et `changelog_gen.py --check` OK pour FabHome et FabInventory.
- Sonde rejouée sur `servlefchr` : 200 sur `/admin/login`, 302 sur `/`, 401 sur `/api/fabsuite/health` ; scripts de sonde fiche et secours → 5 apps `APP|...|1`.
- Captures synthétiques avant (v2.68 · bêta) / après (v2.69 · stable) relues.

**Non vérifié**
- Déploiement serveur, session Keycloak réelle et clic « Ouvrir » depuis FabHome (à faire après fusion) ; tests Windows lançant bash/git (validés en CI Linux).

**Prochaine action**
- Fusionner la PR, reconstruire/récréer `fabhome` et `fabinventory` sur `servlefchr`, réparer le raccourci Bureau et le cache Windows, puis rouvrir le lanceur.

## 2026-12-24 — Bascule stable lycée : sonde FabInventory, export realm Keycloak, runbook et empreintes

**Fait**
- `fabsuite_bascule.py` : le contrôle de fin de bascule ne sonde plus le manifeste de FabInventory (toujours 401 sans session) mais sa page publique `/admin/login` (`SONDES_PUBLIQUES`). Sans ce correctif, toute bascule était annulée avec « FabInventory : application injoignable ». Test ajouté dans `tests/test_bascule.py` (sonde et refus de version différente).
- `fabsuite_keycloak.py` : `exporter_sauvegarde()` appelle `partial-export` en `POST` (Keycloak 26 répondait 404 en `GET`, `realm-export.json` n'était jamais écrit). Le faux serveur de `tests/test_keycloak.py` refuse désormais `GET` sur cet endpoint.
- `docs/DEPLOIEMENT-STABLE-LYCEE.md` : runbook de déploiement de la nouvelle stable sur `servlefchr` avec reprise des données du lycée (sauvegardes stable et bêta, mise à jour du code stable, bascule bêta → stable, Keycloak partagé, contrôles, retour arrière par snapshot, résultat de la répétition).
- `scripts/empreintes_bases.py` + `tests/test_empreintes_bases.py` : relevé (nombre de lignes, SHA-256 par colonne de chaque table, empreintes des uploads/icônes) et comparaison avant/après (ajouts de tables/colonnes acceptés et signalés).

**Vérifié**
- Répétition à blanc sur copies des données du lycée (export du 21/12/2026), vrais conteneurs du dépôt, vrai Keycloak 26 isolé : bascule bêta → stable OK après correctif (5 conteneurs sains, 5 connexions OIDC, données et empreintes identiques hors cache FabBoard et ligne `audit_log`), retour arrière par snapshot identique, bascule inverse stable → bêta OK, installation neuve (5 bases créées, 5 connexions OIDC, FabTrack `/setup`).
- Export Keycloak réel : `GET` 404 / `POST` 200, `realm-export.json` écrit.
- `python -m unittest tests.test_bascule tests.test_keycloak tests.test_empreintes_bases` et ruff sur les fichiers modifiés.

**Non vérifié**
- Exécution sur `servlefchr` (non touché) ; boutons du GUI réels sur le serveur ; changement de mot de passe imposé au premier compte lors d'une installation Keycloak sans mot de passe fourni.

**Prochaine action**
- Fusionner la PR dans `beta`, puis refusionner `beta` → `main` (le correctif de bascule doit être dans `main` avant le 26), et dérouler `docs/DEPLOIEMENT-STABLE-LYCEE.md` le 26.

## 2026-12-24 — Correctifs audit naïf/chaos : sauvegarde (PR #527), FabInventory (#528), FabHome (#529), FabTrack (#530), FabBoard (#531), PretGo (#532), docs (#533)

**Fait**
- Sauvegarde (PR #527) : `suite_backup.py` supprime uniquement les sidecars `-wal`/`-shm` créés par la sauvegarde hôte (nouveaux, appartenant à l'opérateur, WAL vide), conserve les sidecars actifs et utilise `immutable=1` pour les contrôles d'intégrité. Tests ajoutés pour la sauvegarde et la restauration (aucun sidecar, écriture SQLite possible après) ; cas 30 et 31 dans `docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md` et §7 de `docs/RESTAURATION_RUNBOOK.md`.
- FabHome (PR #529) : fiche Annuaire idempotente (rejeu sans doublon, message clair), profil en doublon refusé en 409 avec message français, erreurs JSON/SQLite propres (plus de 500), boutons désactivés pendant l'envoi.
- FabTrack (PR #530) : validation serveur de `date_saisie` et `date_echeance` (date invalide ou future refusée avec message français), erreurs JSON/SQLite propres, « Aucun référent trouvé » dans la recherche, `completed_at`/`timeline_finished_at` cohérents, boutons verrouillés pendant l'envoi.
- FabBoard (PR #531) : URL publique FabTrack au lieu de `host.docker.internal` pour l'avatar préparateur, jeton d'idempotence des slides (table `idempotence_soumissions`), JSON malformé → 400, nom de slide `.strip()`, message d'erreur explicite du dashboard quand l'API échoue.
- PretGo (PR #532) : index O(n) de l'autocomplétion (latence locale 152,5 ms → 20,4 ms ; pire cas 33 977 ms → 30,0 ms ; bêta ~4,2 s → 0,08–0,28 s), lien public FabHome (plus de `host.docker.internal`), idempotence des prêts (jeton, table `soumissions_idempotence`, schéma `2026122402`), second retour et prêt inexistant refusés, dates de retour invalides refusées, erreurs JSON/SQLite propres, états « Recherche… » et « Recherche impossible (réseau ou serveur indisponible). ».
- FabInventory (PR #528) : contrôles d'existence avant édition, suppression et ajout de version (message « Logiciel introuvable. » au lieu d'une erreur d'intégrité 500), jetons de soumission dans `app_meta`, boutons désactivés pendant l'envoi.
- Documentation (PR #533) : constats cochés « Corrigé (PR #…) » dans `AUDIT-NAIF-CHAOS.md`, captures avant/après clair/sombre dans `docs/captures/2026-12-24-correctifs-audit/` (README par app + README global), runbook et matrice de restauration complétés.

**Vérifié**
- CI des six PR d'apps et sauvegarde verte (racine, Playwright, CodeQL, PowerShell, FabInventory, analyses) ; toutes fusionnées dans `beta` (#527 `b3cf1e7`, #529 `c1f218a`, #530 `344c9bc`, #531 `2891c0a`, #532 `b583449`, #528 `d58a466`).
- `ruff check .` OK dans FabHome, FabTrack, FabBoard, PretGo et FabInventory.
- Tests : racine `test_suite_backup.py` (3 nouveaux) via CI Linux ; FabHome 9 tests ciblés OK (7 échecs préexistants Windows santé/sockets/TLS) ; FabTrack 13 nouveaux + 47 ciblés OK (suite 365 tests, 1 échec préexistant Windows) ; FabBoard 523 tests OK (9 nouveaux) ; PretGo 12 nouveaux OK (suite 602 tests, 4 échecs préexistants Windows séparés) ; FabInventory 14 nouveaux OK et `tests/run_all.py` 56 modules OK.
- Captures relues visuellement (clair et sombre selon l'écran) : états d'attente/erreur PretGo, « Aucun référent trouvé » FabTrack, doublon profil et rejeu fiche FabHome, message « Logiciel introuvable. » FabInventory.
- Bêta redéployée (`d58a4669`, `DEPLOY_EXIT=0`) : conteneurs `*-beta` healthy ; FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680 → 200 ; FabInventory 5690 → 302 vers sa connexion.
- Point 1 prouvé sur la bêta : `./fabsuite_beta.sh backup` → `suite-2026-12-24-074603`, statut ok (35 bases SQLite vérifiées), aucun `-wal`/`-shm` dans `FabHome/data` après sauvegarde ; puis `PUT /api/theme` 200 (dark puis light), valeur `light` relue en base, base toujours en 100:101.
- Latence bêta après correctif : `GET /api/annuaire/emprunteurs?q=a` en 0,277 s à froid puis 0,078 s, `q=du` 0,133 s, `q=mar` 0,097 s (contre ~4,2 s avant).

**Non vérifié**
- Parcours admin authentifié sur la bêta réelle (pas de compte admin bêta) : les formulaires d'écriture sont couverts par les tests et captures synthétiques locales.
- Deux vrais onglets simultanés : approché par requêtes concurrentes/séquentielles ; multi-onglets réels non piloté.
- Restauration réelle sur la bêta : non exécutée (seule la sauvegarde l'a été) ; restauration + écriture après restaurée couvertes par les tests et le script local.
- Hors périmètre volontairement non traité : favicon FabHome, URL inconnue 200, bornes de longueur (champs/notes/titres/réglages/slides), pages hors ligne/indicateur chargement, lien public correspondance FabTrack, message Keycloak, alertes natives des formulaires vides (PretGo/FabTrack).

**Prochaine action** : tester la bêta avec un compte admin réel (formulaires d'écriture, annuaire, slides) puis planifier un essai de restauration encadré avec Steven.

## 2026-12-24 — Plus aucun lien mort : PT-1/PT-10 (PR #521), FT-10 (PR #522), fiche absente FabHome (PR #523), FB-3 (PR #524), FI-3 (PR #525)

**Fait**
- PretGo (PR #521) : PT-1 — la recherche sans résultat de `/admin/liste-rouge` renvoie vers l'ajout d'une fiche dans l'Annuaire (`/annuaire/ajouter`, nouvel onglet), ou affiche « Aucune fiche existante. » si FabHome n'est pas configuré, au lieu du lien mort `/personnes/ajouter`. PT-10 — la reprise d'un brouillon de prêt relit la fiche par son identifiant stable (`GET /api/annuaire/emprunteurs?fiche_id=…`) et affiche le nom courant, sinon « Fiche absente »/« Fiche indisponible » en vidant les identifiants périmés ; un cookie de poste dont la fiche a disparu n'affiche plus l'ancien nom, affiche « Fiche absente » et les cookies périmés sont retirés. Tables et fichiers historiques intacts.
- FabTrack (PR #522) : FT-10 — `onReferenceDataLoaded()` traite `#donnees_test` comme `#personnalisation` et `#fablab` ; le lien « Ouvrir Paramètres → Données de test » de `/export` ouvre directement la section Données de test.
- FabHome (PR #523) : une fiche absente ou supprimée affiche une page 404 propre « Fiche absente » (identifiant, retour à l'Annuaire, bouton Ajouter une fiche) sur `/annuaire/personne/<id>` et `/annuaire/personne/<id>/modifier` ; un POST `compte-keycloak` sur fiche absente redirige vers `/annuaire` avec un message clair, sans modification.
- FabBoard (PR #524) : FB-3 — suppression des fichiers orphelins `templates/widgets/missions.html`, `static/js/dashboard_legacy.js`, `test_api.py` et `create_demo_slide.py` ; `/api/missions` répond une 404 JSON propre ; compatibilité des slides existantes conservée.
- FabInventory (PR #525) : FI-3 — `MEMORY.md` aligné sur l'accès admin unique (toutes pages/écritures avec session admin, sauf `/admin/login`, OIDC et statiques ; portail professeur par jeton supprimé ; `/api/compare` exige une session).
- Tests : nouveaux `PretGo/tests/test_liens_morts.py`, `Fabtrack/tests/test_liens_morts.py`, `FabHome/tests/test_liens_morts.py`, `FabBoard/tests/test_liens_morts.py` et cas ajoutés dans `test_liste_rouge.py`, `test_emprunteur_annuaire.py`, `test_personnes_comptoir_personne.py`, `test_security_xss.py`. Chaque test vérifie qu'une route retirée répond proprement (404 HTML/JSON, sans trace) et qu'aucun gabarit ne référence de route morte, d'endpoint `url_for` absent ou de lien littéral cassé.
- Docs : `AUDIT-GLOBAL-SUITE.md` marque FT-10, PT-1, PT-10, FB-3 et FI-3 « Corrigé (PR #…) » et signale la page Fiche absente FabHome ; captures avant/après clair/sombre : `docs/captures/2026-12-24-liens-morts/` (12 images + README).

**Vérifié**
- `ruff check .` OK dans chaque app touchée (PretGo, FabTrack, FabHome, FabBoard, FabInventory) ; `tests/test_codeql_config.py` racine OK (aucun `.bind(` hors liste).
- Suites : PretGo 590 tests (4 échecs préexistants connus : 3 tests de jeton inter-apps dans `test_correspondance_annuaire.py` + `test_erreur_500_sans_base`, 200 au lieu de 500), E2E brouillon `FABSUITE_E2E=1 python -m unittest tests.test_brouillon_navigateur` OK ; FabTrack 352 tests (1 échec préexistant `test_page_500_en_francais_sans_base`, 302 au lieu de 500 sous Windows) ; FabHome 483 tests (7 échecs préexistants liés à l'environnement : santé 501, sockets de `test_password_suite`, `port_state` Windows) ; FabBoard 512 tests OK ; FabInventory `python tests/run_all.py` OK (55 modules).
- Captures relues visuellement : liste rouge PretGo (lien `/personnes/ajouter` avant, lien Annuaire après), Paramètres FabTrack depuis `/export` (Types d'activité avant, Données de test après), fiche `h-9999` FabHome (redirection accueil avant, page 404 « Fiche absente » après), en clair et en sombre.
- CI des PR #521 à #525 verte ; PR fusionnées dans `beta` (`6cfeb00`, `6be4244`, `52693e4`, `4a8d643`, `4d64d4a`).
- Bêta `servlefchr` : `prepare` sur `4d64d4a2` ; images PretGo, FabTrack, FabHome, FabBoard et FabInventory reconstruites et conteneurs recréés ; cinq conteneurs `*-beta` healthy ; FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680 → HTTP 200 ; FabInventory 5690 → `/admin/login` 302 → OIDC → Keycloak 200 ; marqueurs vérifiés dans les conteneurs (lien Annuaire liste rouge, `#donnees_test`, `annuaire_fiche_absente.html`, fichiers orphelins absents, `MEMORY.md` aligné) ; `GET /api/template/classes` FabTrack et `GET /api/missions` FabBoard → 404 JSON ; `/admin/liste-rouge` PretGo → 302 connexion. Rien sur `main`, stable non touchée.

**Non vérifié**
- Le parcours authentifié sur la bêta réelle (pas de session admin ouverte) : seuls les réponses HTTP, marqueurs et journaux des conteneurs ont été contrôlés à distance ; les écrans sont couverts par les tests et captures locales synthétiques.
- Le rendu réel de la bêta déployée n'est pas couvert par les captures ; les captures « après » viennent du code bêta fusionné en local.

**Prochaine action** : se connecter en admin sur la bêta pour confirmer visuellement la liste rouge PretGo, le lien Données de test FabTrack et la page Fiche absente FabHome, puis traiter les constats restants de `AUDIT-GLOBAL-SUITE.md`.

## 2026-12-24 — Imports de personnes fermés : FabTrack FT-1 (PR #518) et PretGo PT-3 (PR #519)

**Fait**
- FabTrack (`routes/api_consommations.py`, `routes/pages.py`, `templates/export.html`) : `classes`, `referents` et `preparateurs` retirés des gabarits, du sélecteur et de l'import CSV ; ces routes répondent `404` JSON avec un message clair et `annuaire_url`. L'écran `/export` affiche l'alerte « Les personnes viennent uniquement de l'Annuaire FabHome » et un bouton vers `/annuaire/ajouter`. Machines, matériaux, stock et missions inchangés ; exports et imports machines/matériaux conservés.
- PretGo (`routes/personnes.py`, `templates/importer.html`, `admin_dashboard.html`, `admin_rentree.html`, `annuaire_sync.html`) : mode « ajouter » supprimé ; `/personnes/importer` devient un rapprochement CSV → Annuaire en lecture seule (trouvées, homonymes, absentes, incomplètes), avec renvoi vers `/annuaire/ajouter` et vers la correspondance. Aucune écriture base (personnes, prêts, réservations, journaux) ; un ancien POST `mode=ajouter` est refusé avec un message, sans création. Tables, colonnes et fichiers historiques conservés en lecture (`personnes`, `comptoir_personnes.json`, `personnes_import.py`, routes Pronote, correspondance FabTrack).
- Tests : nouveau `Fabtrack/tests/test_import_personnes.py` (7 tests : refus gabarits/imports personnes sans création, entité inconnue, machines/matériaux inchangés, page `/export` et lien Annuaire) ; `PretGo/tests/test_personnes_import.py` réécrit (11 tests : zéro création/modification/désactivation locale, prêts/réservations avec `emprunteur_fiche_id` et `emprunteur_nom` intacts, homonymes, absente, Annuaire indisponible, fichier vide, nom incomplet, CSV virgule/majuscules) ; `test_annuaire_sync.py` et `test_liste_rouge.py` adaptés.
- Docs : `Fabtrack/README.md`, `PretGo/README.md`, `docs/ANNUAIRE_SYNC_PRETGO.md`, `docs/ANNUAIRE-CHAMPS-LIES.md` ; `AUDIT-GLOBAL-SUITE.md` marque FT-1 « Corrigé (PR #518) » et PT-3 « Corrigé (PR #519) ». Captures avant/après clair/sombre : `docs/captures/2026-12-24-imports-personnes/` (10 images + README).

**Vérifié**
- `python -m ruff check Fabtrack PretGo` OK ; `test_import_personnes` 7/7 OK ; `test_personnes_import` 11/11 OK ; modules ciblés PretGo (`test_personnes_import`, `test_annuaire_sync`, `test_liste_rouge`, `test_pronote_desactive`) OK ; `release_notes_gen.py --check` OK pour FabTrack et PretGo.
- Suites complètes : FabTrack 349 tests (1 échec préexistant `test_page_500.py::test_page_500_en_francais_sans_base`, 302 au lieu de 500 sous Windows) ; PretGo 583 tests (4 échecs préexistants : 3 tests de jeton inter-apps dans `test_correspondance_annuaire.py` et `test_erreur_500_sans_base.test_page_500_en_francais_sans_base`, 200 au lieu de 500). Aucun échec lié à ces changements.
- Captures relues visuellement : `/export` FabTrack et `/personnes/importer` PretGo avant/après en clair et sombre ; résultat de rapprochement avec DUPONT trouvée et NOUVEAU absente + lien d'ajout.
- CI des PR #518 et #519 verte (racine, Playwright, CodeQL, PowerShell, FabInventory, analyses) ; PR fusionnées dans `beta` (`07a4d3b`, `f0036d7`).
- Bêta `servlefchr` : `prepare` sur `f0036d7`, images FabTrack et PretGo reconstruites et conteneurs recréés ; cinq apps HTTP 200 (FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680, FabInventory 5690 → `/admin/login` 302 → `/oidc/login` → Keycloak 200) ; cinq conteneurs `*-beta` healthy ; marqueurs FT-1/PT-3 présents dans les conteneurs ; `GET /api/template/classes` FabTrack → `404` JSON avec `annuaire_url` ; `/personnes/importer` PretGo → `302` vers la connexion. Rien sur `main`, stable non touchée.

**Non vérifié**
- Le parcours authentifié sur la bêta réelle (pas de session admin ouverte) : l'écran `/export` et le formulaire `/personnes/importer` avec un compte et un CSV réel sont couverts par les tests et captures locales, pas par une connexion sur la bêta.
- La vérification visuelle de la bêta déployée elle-même (seuls les marqueurs dans les conteneurs et les réponses HTTP ont été contrôlés à distance).

**Prochaine action** : se connecter en admin sur la bêta, ouvrir `/export` FabTrack et `/personnes/importer` PretGo pour confirmer visuellement les nouveaux écrans, puis traiter les constats suivants de `AUDIT-GLOBAL-SUITE.md`.

## 2026-12-24 — FabBoard : réglages réservés admin, affichage TV public (pièce 5, PR #516)

**Fait**
- `FabBoard/admin_guard.py` : garde locale qui enveloppe `fabsuite_core.auth.admin_required` (page sans session → `/admin/login`, API → `401` JSON) et ajoute le contrôle du rôle `admin` (`403` JSON ou page française « Accès refusé » pour une session non admin ou sans rôle). Elle déclare les endpoints d'affichage public et les flux de connexion exemptés.
- `FabBoard/app.py` : garde centrale `_require_admin_for_settings` fermant toutes les pages et API hors affichage public, contrôle du rôle sur `_require_admin_for_api_writes`, complétion du rôle admin après connexion locale réussie et pour la session partagée d'un admin local (le SSO porte déjà `admin_role`), gestionnaire `403` français, nouveau gabarit `templates/403.html`.
- Routes de réglages fermées et décorées `@admin_required` : `GET /api/slides`, `GET /api/slides/<id>`, `/api/layouts`, `/api/widgets`, `/api/medias`, `/api/sources`, `/api/sources/by-type/<type>`, `/api/sources/types`, `/api/worker/status`, `/api/cache/<id>`, `/api/tenor/search`, `GET /api/parametres` (les écritures l'étaient déjà), plus pages `/slides`, `/parametres`, `/medias`, `/test-api` et `/acces-admin` via le contrôle de rôle.
- Nouvelle route publique `/api/display/config` limitée à `refresh_interval`, `police_dashboard`, `font_family`, `ecran_1_orientation`, `ecran_2_orientation`, `animations_reduites`, `transition_slides` ; `static/js/dashboard.js` et `templates/base.html` l'utilisent au lieu de `/api/parametres`.
- Affichage public assaini : `/api/widget-data/<id>` ne renvoie plus `source_nom` (ni identifiants) et le détail d'erreur FabTrack de `/api/dashboard/data` devient générique. Les lectures TV restent publiques : `/`, `/ecran/<n>`, `/api/display/config`, `/api/display/slides`, `/api/display/status-banner`, `/api/display/override-status`, `/api/theme` GET, `/api/server-time`, `/api/dashboard/data`, `/api/widget-data/<id>`, `/api/meteo`, `/api/gif/resolve`, `POST /api/widgets/<code>/render`, `/api/fabtrack/summary`, `/api/fabtrack/consommations`, `/api/pretgo/tournee`, `/api/pretgo/menus`, plus `/api/fabsuite/*`, connexion/OIDC/profil et statiques.
- Tests : `test_admin_only.py` exhaustif (chaque règle non publique porte la garde, refus anonyme 401/302, rôle non admin 403, absence de rôle 403, session partagée admin, config minimale, absence de nom/jeton dans `widget-data`, erreur FabBoard masquée) ; `test_public_usage.py` adapté (lectures d'affichage publiques, lectures de réglages fermées, rôle non admin) ; sessions admin complétées dans `test_contract_fabsuite`, `test_sql_budget`, `test_pretgo_widgets`, `test_csrf_autonome` ; rôle admin vérifié après connexion locale dans `test_oidc_sso`.
- Docs : `docs/IDENTITY.md` §3, `docs/APPLICATIONS.md`, `FabBoard/README.md`. Captures synthétiques avant/après clair/sombre : `docs/captures/fabboard-admin-only/` (10 images + README).

**Vérifié**
- `cd FabBoard && python -m unittest discover -s tests` : 508 tests OK ; `python -m ruff check .` OK.
- E2E ciblés FabBoard : `test_smoke.SmokeTests.test_fabboard` et `test_acces_admin.AccesAdminTests.test_reglages_et_demande_de_mot_de_passe_fabboard` OK (captures `docs/captures/acces-admin/` restaurées).
- Captures relues visuellement (avant API lisible, après 401 JSON, page 403 français, Board public clair/sombre).
- CI PR #516 verte (racine, Playwright, CodeQL, PowerShell, FabInventory, analyses) ; PR fusionnée dans `beta` (`3fa2a84`).
- Bêta redéployée après fusion (`DEPLOY_EXIT=0`) : cinq apps HTTP 200 (FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680, FabInventory `/admin/login` → OIDC → Keycloak 200) ; conteneurs `*-beta` healthy.
- FabBoard bêta sans compte : `/`, `/ecran/2`, `/api/display/config` (seuls `font_family`, `police_dashboard`, `refresh_interval` renvoyés), `/api/display/slides?ecran=1`, `/api/theme`, `/api/display/status-banner`, `/api/display/override-status`, `/api/server-time`, `/api/dashboard/data` → 200 ; `/slides`, `/parametres`, `/medias`, `/test-api` → 302 `/admin/login` ; `/api/slides`, `/api/slides/1`, `/api/parametres`, `/api/sources`, `/api/sources/types`, `/api/sources/by-type/fabtrack`, `/api/layouts`, `/api/widgets`, `/api/medias`, `/api/worker/status`, `/api/cache/1`, `/api/tenor/search` → 401 JSON `{"error":"Authentification administrateur requise"}`.

**Non vérifié**
- La vérification du compte Keycloak rattaché au profil admin de l'Annuaire depuis FabBoard : le contrôle commun existant pose `admin_role=admin` pour tout compte SSO du realm, comme sur les autres applications hors FabHome.
- Le parcours administrateur authentifié sur la bêta réelle (pas de session admin sur la bêta) : couvert par les tests et E2E locaux ; la bêta est vérifiée sans compte (Board public et refus des réglages).

**Prochaine action** : se connecter à FabBoard sur la bêta avec un compte admin de la suite pour confirmer visuellement les réglages, puis vérifier le rattachement au profil admin de l'Annuaire pour les comptes Keycloak (hors FabHome).

## 2026-12-24 — FabInventory : professeurs retirés et accès admin unique (pièce 4, PR #514)

**Fait**
- Gestion des professeurs retirée de `FabInventory/FabInventory/app.py` : routes `/admin/profs*`, `/prof/<token>`, `/prof/<token>/guide/<id>`, `/api/prof/<token>/demandes*` supprimées ; gabarits `templates/admin/profs.html` et `templates/prof/{catalogue,guide,token_invalide}.html` supprimés ; compteur « Professeurs actifs » et entrée de menu retirés. Les tables `prof_tokens` et `demandes.prof_token_id` restent en place, sans suppression ; dashboard, `/admin/demandes` et l'export PDF affichent le professeur en lecture seule avec la mention « l'Annuaire de FabHome fait foi ».
- Accès d'outil interne : garde globale `_require_admin_for_all` fermant toutes les pages et API sans session admin, hors `/admin/login`, parcours OIDC (`/oidc/login`, `/oidc/callback`) et fichiers statiques ; sans session, une page renvoie `302` vers `/admin/login` et une API répond `401` ; un rôle non admin reçoit `403`. Routes publiques historiques fermées (`/`, `/search`, `/compare`, `/roadmaps`, `/sante`, `/reseau`, `/rapports`, `/healthz`, `/robots.txt`, `/api/software`, `/api/category-stats`, `/api/compare`, `/api/fabsuite/*`, exports). Healthchecks Docker et générateur `fabsuite_deploiement.py` alignés sur `/admin/login`.
- Tests : modules FabInventory adaptés (anonyme / staff / admin) + test exhaustif de toutes les routes existantes anonymes, conservation des données historiques et absence des routes professeurs ; E2E racine (`tests/e2e/apps.py`, `support.py`) adapté au parcours anonyme redirigé vers la connexion. Docs : `README.md`, `docs/FABINVENTORY_FONCTIONNEMENT.md`, `docs/IDENTITY.md`, `docs/APPLICATIONS.md`. Captures synthétiques avant/après clair/sombre : `docs/captures/fabinventory-admin-only/` (9 images + README).

**Vérifié**
- `cd FabInventory/FabInventory && python -m ruff check .` OK ; `python tests/run_all.py` : 55 modules OK ; `python scripts/generer_deploiement.py --check` : 18 fichiers alignés.
- E2E ciblés FabInventory : `test_smoke.SmokeTests.test_fabinventory` OK et `test_acces_admin.AccesAdminTests.test_reglages_et_demande_de_mot_de_passe_fabinventory` OK. Captures relues visuellement (clair/sombre).
- CI PR #514 verte (unittest racine, unittest FabInventory, Playwright, CodeQL, analyses, PowerShell, Parc 500 PC) après alignement du healthcheck généré. PR fusionnée dans `beta` (`621f0d8`).
- Bêta redéployée après fusion (`DEPLOY_EXIT=0`) : FabHome 200, FabTrack 200, PretGo 200, FabBoard 200, FabInventory `/admin/login` → OIDC → Keycloak 200 (conteneur `fabinventory-beta` healthy). Sans session : `/`, `/admin/`, `/healthz`, `/robots.txt` → 302 `/admin/login` ; `/admin/profs`, `/prof/prof-token` → 404 ; `/api/software`, `/api/fabsuite/health` → 401 JSON ; `/static/css/style.css` → 200. Templates professeurs absents du conteneur ; base bêta `prof_tokens=0`, `demandes=0` (aucune donnée existante supprimée).

**Non vérifié**
- Le parcours administrateur authentifié sur la bêta réelle (pas de session admin sur la bêta) : catalogue, demandes et dashboard sont couverts par la suite FabInventory et les E2E locaux. FabInventory ne porte ni stock ni prêts ; FabTrack et PretGo répondent 200 sur la bêta, sans parcours métier authentifié réel.
- Le thème sombre des captures est simulé dans le navigateur (FabInventory n'a pas de bascule de thème intégrée).

**Prochaine action** : se connecter à FabInventory sur la bêta avec un compte admin de la suite et confirmer visuellement le dashboard, le catalogue et les demandes historiques en lecture seule.

## 2026-12-24 — FabTrack : réglages Référents et Préparateurs en consultation (PR #512)

**Fait**
- `Fabtrack/templates/parametres.html` : onglets **Référents** et **Préparateurs** transformés en consultation seule ; formulaires d'ajout/modification, cases à cocher, boutons de modification/suppression et sélection de masse retirés ; recherche conservée ; chaque ligne garde sa pastille ✅ Relié / 🟡 À confirmer / ❌ Sans fiche cliquable vers `/correspondance-annuaire?cle=...` ; phrase et renvoi `/annuaire/ajouter` calculé depuis `FABHOME_URL` (`annuaire_personnes.url_ajout_fiche`). Les autres onglets FabTrack (matériaux, machines, classes, types d'activité, champs perso, stock, missions) restent inchangés ; aucun autre écran de réglages de personnes trouvé (habitués du poste et utilisateur actif viennent déjà de l'Annuaire).
- `Fabtrack/routes/api_reference.py` : `_enrichir_rattachement` pointe toujours les pastilles vers la correspondance ; routes `POST/PUT/DELETE /api/referents...` et `/api/preparateurs...` retirées ; suppression de masse, remplacement et compteur d'usage refusés pour `referents`/`preparateurs` (entités retirées de `ENTITY_FK_MAP` et `api_mass_delete`). Mapping d'accès `app.py` nettoyé. Données et historique intacts, aucune suppression.
- Tests : `test_referents_annuaire` (consultation seule/routes retirées, pastilles vers la correspondance, ancien référent sans fiche toujours utilisable en saisie et marqué ❌ « Sans fiche » à rattacher) ; `test_preparateurs_annuaire` (mission + historique avec fiches Annuaire) ; `test_correspondance_annuaire`, `test_mission_steps`, `test_missions_history`, `test_write_auth`, `test_brouillon_navigateur` adaptés aux routes retirées ; E2E racine `tests/e2e/test_acces_admin.py` déclenche la confirmation via `/api/classes`.
- Docs : `docs/ANNUAIRE-CHAMPS-LIES.md`. Captures Playwright synthétiques avant/après clair/sombre : `docs/captures/fabtrack-reglages-personnes/` (8 images + README).

**Vérifié**
- `cd Fabtrack && python -m ruff check .` OK. Tests ciblés séparés (7 modules) : 105 OK. Suite FabTrack : 342 tests, 1 échec préexistant `test_page_500_en_francais_sans_base` (`chmod 000` inopérant sous Windows, hors diff).
- CI PR #512 verte (racine, Playwright, CodeQL, PowerShell, FabInventory, analyses) après correction du scénario E2E accès admin.
- Bêta redéployée après fusion de la PR #512 (`DEPLOY_EXIT=0`) : cinq apps en HTTP 200 (FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680, FabInventory 5690) ; `GET /api/reference` 200 (415 personnes, 0 pastille hors correspondance), `GET /parametres` redirige vers la connexion (302) sans session ; `PERSON_RULES []` dans le conteneur FabTrack (routes personnes retirées) ; template bêta sans `refForm`, avec renvoi `annuaire_ajouter_url`.
- Captures synthétiques relues visuellement (avant/après, clair/sombre).

**Non vérifié**
- Le parcours navigateur authentifié sur la bêta réelle (écran `/parametres` après connexion admin, clic sur les pastilles) : captures faites sur serveur temporaire local avec données et Annuaire fictifs ; pas de session admin sur la bêta.
- La suite E2E longue `FABSUITE_E2E=1` (`test_brouillon_navigateur`) localement ; le scénario racine Playwright a tourné en CI.

**Prochaine action** : ouvrir FabTrack → Paramètres → Référents/Préparateurs sur la bêta pour confirmer visuellement les pastilles et le renvoi Annuaire, puis cliquer une pastille vers la correspondance.

## 2026-12-24 — PretGo : Personnes en consultation et barre « Je suis… » (pièce 3b, PR #510)

**Fait**
- Écran **Personnes** (`PretGo/routes/personnes.py`, `templates/personnes.html`) : consultation seule des personnes en base, pastilles ✅ Relié / 🟡 À confirmer / ❌ Sans fiche toutes cliquables vers `/correspondance-annuaire` (personne et filtre d'activité pré-sélectionnés), bouton « Relancer le rapprochement » qui appelle `annuaire_personnes.synchroniser(confirmer_surs=True)` (liens sûrs confirmés, cas 🟡 conservés), phrase et renvoi `/annuaire/ajouter` calculé depuis `FABHOME_URL`. Raccourci « Personnes » ajouté dans « Accès rapide » de `admin_reglages.html`. Routes `ajouter_personne`, `modifier_personne` et `supprimer_personne` retirées (404) ainsi que toutes leurs entrées ; gabarits `ajouter_personne.html` et `modifier_personne.html` supprimés. Les personnes existantes et leur historique de prêts restent intacts ; aucune suppression de personne.
- Barre **« Je suis… »** des postes de comptoir PretGo (`PretGo/poste_personne.py`, même composant et principe que FabTrack, style repris dans `style.css` et `dark-mode.css`) : liste des fiches actives non génériques de l'Annuaire filtrée par `pretgo.comptoir_personne` (défaut : profil Administrateur), recherche, 5 habitués par poste (`poste_personnes_recentes`, schéma `2026122401`), choix en un clic mémorisé par identifiant de fiche stable dans un cookie durable `pg_poste_personne` (365 j, lié au poste) synchronisé avec le cookie partagé du socle. La trace des prêts/retours garde `fiche:h-XXXX`, le nom figé et le poste (`auteur_trace_comptoir` dans `routes/prets.py`). Le provider du socle passe en mode `liste` alimenté par `poste_personne.personnes_socle()`. Correctif au passage : le cache de `annuaire_personnes.fiches_annuaire()` ne mémorise plus les fiches brutes avant filtrage actif/générique.
- Fichier de noms libres `comptoir_personnes.json` : `comptoir_personnes.py` est neutralisé (`lister()` renvoie `[]`, `enregistrer()` ne fait rien, aucun accès au fichier). Le fichier reste en place s'il existe, intact et non lu ; sur la bêta, aucun `/app/data/comptoir_personnes.json` n'était présent avant ni après le déploiement (rien supprimé).
- Tests : nouveau `PretGo/tests/test_personnes_comptoir_personne.py` (consultation sans boutons et routes 404, lien `/annuaire/ajouter`, rapprochement par lot, règle `pretgo.comptoir_personne`, barre filtrée, cookie durable par fiche, habitués) ; `test_pret_comptoir.py` adapté (snapshot Annuaire admin, `POST /comptoir/je-suis`, clé `fiche:h-9001`, test de neutralisation du fichier) ; `test_correspondance_annuaire.py` adapté aux écrans sans modification de personne. Mapping d'accès `personnes.relancer_rapprochement` ajouté (`pretgo.people.manage`) et `correspondance_annuaire.api_filtre` complété.
- Documentation : `docs/ANNUAIRE-CHAMPS-LIES.md`. Captures Playwright synthétiques avant/après clair/sombre : `docs/captures/pretgo-personnes-comptoir/` (8 images + README).

**Vérifié**
- Tests ciblés séparés : `test_personnes_comptoir_personne` 3 OK, `test_pret_comptoir` 10 OK, `test_correspondance_annuaire` 47 OK, `test_access_policy` 6 OK, `test_emprunteur_annuaire` 7 OK, `test_personnes_compteurs` 6 OK, `test_profile_selector` 4 OK, `test_droits_comptoir` 6 OK. `ruff check .` OK ; `git diff --check` OK.
- Suite PretGo complète : 588 tests, 4 échecs non liés à la diff — `test_page_500_en_francais_sans_base` (`chmod 000` inopérant sous Windows, préexistant) et 3 tests de jeton inter-apps de `test_correspondance_annuaire` qui passent seuls (pollution d'ordre préexistante).
- CI PR #510 verte (racine après relance d'un test `test_admin_agent` instable, Playwright, CodeQL, PowerShell, FabInventory, analyses). Captures synthétiques relues.
- Bêta redéployée après fusion de la PR #510 (`DEPLOY_EXIT=0`) : cinq apps en HTTP 200 (FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680, FabInventory 5690), `/nouveau-pret` en 200 ; `/personnes/ajouter` et `/personnes/modifier/1` en 404 ; schéma PretGo `2026122401` et table `poste_personnes_recentes` présentes.

**Non vérifié**
- Le parcours navigateur cliqué sur la bêta réelle après redéploiement (captures et tests sur base synthétique locale) : écran Personnes authentifié, clic sur « Relancer le rapprochement » et choix dans la barre sur un poste de comptoir réel.
- La neutralisation d'un `comptoir_personnes.json` réellement présent sur un autre déploiement (absent de la bêta, couvert par les tests sur fichier temporaire).

**Prochaine action**
- Vérifier visuellement l'écran Personnes et la barre « Je suis… » sur la bêta réelle avec un poste déclaré, puis traiter la pièce suivante.

## 2026-12-23 — PretGo : champ emprunteur lié à l'Annuaire (pièce 3a)

**Fait**
- `PretGo/annuaire_personnes.py` lit la règle `pretgo.emprunteur` des champs liés (même mécanisme que `fabtrack.referents`) : fiches actives non génériques de l'Annuaire, recherche par nom/prénom/classe/type via `GET /api/annuaire/emprunteurs?q=`, repli sur les personnes locales actives si FabHome est absent. La saisie libre n'est acceptée que si `texte_libre` est coché. Le renvoi vers l'ajout de fiche pointe sur `/annuaire/ajouter`, calculé depuis `FABHOME_URL` et les autres variables de la Suite (aucune adresse en dur).
- Écrans « Enregistrer un nouveau prêt », Réservations et leurs modifications : composant de recherche des référents FabTrack (classe + type affichés), bouton « Nouvelle personne » retiré, renvoi vers l'Annuaire à la place.
- Schéma PretGo `2026122301` : migration additive `personnes.annuaire_id`, `personnes.annuaire_nom`, `prets.emprunteur_fiche_id`, `prets.emprunteur_nom`, `reservations.emprunteur_fiche_id`, `reservations.emprunteur_nom`. À l'enregistrement, la fiche est liée à la personne PretGo sans écraser son nom, son prénom, sa classe ni son historique ; le prêt ou la réservation fige l'identifiant `h-XXXX` et le nom.
- Rapprochement de l'existant avec le moteur `correspondance_annuaire` (snapshot rafraîchi, liens déjà confirmés recopiés sur `personnes.annuaire_id`, aucun cas 🟡 confirmé ni modifié). Comptes bêta après rejeu avec les classements FabHome : **2 901 personnes suivies dont 2 883 actives** ; **reliés ✅ 2 780** (2 771 actifs), **à confirmer 🟡 37** (37 actifs, tous laissés en attente) + **ambigus 🟡 16** (16 actifs), **sans fiche ❌ 68** (59 actifs) ; 875 ignorées par les règles de tri et 5 techniques, hors total. Les 2 771 personnes actives reliées ont reçu `annuaire_id` et `annuaire_nom`.
- Tests : nouveau `PretGo/tests/test_emprunteur_annuaire.py` (règle tout/types/profils, miroir et nom figé, personne existante et historique intacts, texte libre, URL d'ajout, création prêt/réservation). Documentation : `docs/ANNUAIRE-CHAMPS-LIES.md`. Captures synthétiques avant/après : `docs/captures/pretgo-emprunteur-annuaire/`.

**Vérifié**
- PretGo ciblé : `test_emprunteur_annuaire` + `test_saisie_pret` + `test_reservations_admin` 19 OK ; `test_correspondance_annuaire` 47 OK ; `ruff check .` OK ; `node --check PretGo/static/js/app.js` OK ; `git diff --check` OK. CI PR #508 verte (racine, Playwright, CodeQL, PowerShell, FabInventory, analyse Python/JS).
- Captures Playwright synthétiques relues (recherche Annuaire avec classe et type, sélection, absence de résultat avec lien d'ajout FabHome, réservation clair/sombre).
- Suite PretGo complète : 586 tests, 5 échecs non liés à la diff — `test_page_500_en_francais_sans_base` (`chmod 000` inopérant sous Windows, préexistant) et 4 tests de jeton inter-apps de `test_correspondance_annuaire` qui passent seuls (pollution d'ordre préexistante). Contrat FabSuite : 5 échecs `oidc_routes` préexistants hors de cette diff.
- Bêta redéployée après fusion de la PR #508 (`DEPLOY_EXIT=0`) : cinq apps en HTTP 200 (FabHome 3101, FabTrack 5655, PretGo 5100, FabBoard 5680, FabInventory 5690), `/nouveau-pret` et `/reservations` en 200 ; schéma PretGo `2026122301` et colonnes `annuaire_id`/`annuaire_nom`/`emprunteur_fiche_id`/`emprunteur_nom` présentes ; rapprochement exécuté dans `pretgo-beta` (snapshot rafraîchi, 2 771 personnes actives liées).

**Non vérifié**
- Le parcours navigateur cliqué sur la bêta réelle après redéploiement (captures faites sur base synthétique locale).

**Prochaine action**
- Vérifier visuellement le champ emprunteur sur la bêta réelle, puis traiter la pièce suivante (onglet « Personnes » et barre « Je suis… »).

## 2026-12-23 — FabTrack : champ Référent lié à l'Annuaire et rapprochement des référents (PR #507)

**Fait**
- Le champ Référent de FabTrack (saisie, modification dans l'historique, filtre Statistiques) choisit désormais une fiche de l'Annuaire via la règle `fabtrack.referents` du tableau « Champs liés aux apps » : aujourd'hui les enseignants actifs, recherche par nom et classe, choix multiple. Le bouton d'ajout local `+` est retiré du formulaire de saisie. Le module partagé `fabsuite_core/annuaire_champs.py` est réutilisé avec repli sur les défauts puis sur les référents locaux si FabHome ou l'Annuaire ne répond pas. Si la case texte libre de la règle est cochée, un nom libre est accepté ; sinon il est refusé avec un message.
- Stockage : `consommations.referent_fiche_id`, `consommation_referents.fiche_id` et `referent_fiche_id` gardent l'identifiant stable `h-XXXX` et le nom figé au moment du choix ; `consommations.referent_id` et `consommation_referents.referent_id` restent remplis quand un référent local est relié. Aucune fiche n'est jamais créée dans l'Annuaire. Les requêtes d'affichage, d'export et de statistiques préfèrent le nom figé. Schéma FabTrack `2026122302`.
- Rapprochement par lot (`referents_annuaire.py`) : le moteur existant (`correspondance_annuaire`) est rejoué sur tous les référents existants (normalisation `* _ @ #`, nom + prénom, rôle compatible) dès que FabHome répond. Les fiches actives uniques sont reliées automatiquement (`✅`), les homonymies et rôles divergents passent en `🟡`, les archives en `🟡`, les sans-fiche restent `❌` avec lien vers `/correspondance-annuaire?cle=referent:<id>`. L'historique et le nom figé ne changent pas ; `referents.annuaire_id` mémorise le lien.
- L'écran de correspondance explique où ajouter une personne absente (FabHome → Annuaire → Ajouter une fiche, type Enseignant) et recharge l'Annuaire automatiquement quand FabHome est joignable. Documentation : `docs/ANNUAIRE-CHAMPS-LIES.md` (référents lus dans le tableau), `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` (R17 à R19).
- Tests : nouveau `Fabtrack/tests/test_referents_annuaire.py` (règle, filtrage par type, règle changée, repli, stockage fiche/nom figé/id local, texte libre, rapprochement net/ambigu/sans fiche, historique et nom figé).
- Captures Playwright avant/après dans `docs/captures/fabtrack-referents-annuaire/` (thèmes clair et sombre).

**Vérifié**
- FabTrack : 339 tests, 1 échec d'environnement Windows préexistant (`test_page_500_en_francais_sans_base`, `chmod 000` inopérant), 5 ignorés ; dont `test_referents_annuaire.py` 11/11 OK, `test_brouillon_saisie.py` 7/7 OK, `ruff check .` OK. Les tests ciblés préparateurs (10/10), multi-référents (9/9) et correspondance (36/36) sont verts.
- FabHome : 479 tests, 7 échecs d'environnement Windows préexistants (santé `psutil`, sockets/ports occupés, permissions), aucun fichier FabHome modifié.
- Racine : 1 793 tests, 118 échecs et 15 erreurs d'environnement Windows préexistants (WSL/bash absent, `chmod`/`chown`, scripts `.sh`), aucun lié à l'Annuaire ou aux référents ; `tests/contract_fabsuite.py` : 32 tests, 5 échecs `oidc_routes` préexistants hors de cette diff.
- Captures Playwright examinées (12 images + README) : avant depuis le code bêta `80019b3` (bouton `+` local, clair/sombre), après avec liste Annuaire par nom et classe, sélection, pastilles ✅/🟡/❌ clair/sombre, correspondance d'un référent à rattacher et modification dans l'historique. Deux bugs JS de la modification (`normalizeLookup` et `hideLookupSuggestions` absents de `historique.html`) ont été corrigés grâce au banc navigateur.

**Non vérifié**
- La validation visuelle sur la bêta réelle sera confirmée après le redéploiement (captures faites sur base temporaire sans donnée du lycée, avec un Annuaire fictif). Les suites navigateur E2E existantes (`FABSUITE_E2E=1`, >65 s) n'ont pas été relancées en entier.

**Prochaine action** : après fusion de la PR et redéploiement de la bêta, ouvrir `/correspondance-annuaire` pour vérifier les compteurs de référents reliés / à rattacher et la liste Enseignants dans la saisie.

## 2026-12-23 — Annuaire : tableau « Champs liés aux apps » et module partagé `fabsuite_core` (PR #506)

**Fait**
- FabHome gagne l'écran Annuaire → **Champs liés aux apps** (`/annuaire/champs-lies`, admin, CSRF, action `fabhome.profiles.manage`) et sa table `annuaire_champs_lies` (schéma `2026122301`). Une ligne par champ avec un résumé en clair (« Type : Enseignant · Choix multiple · Texte libre : non ») et le formulaire seulement à l'ouverture : liste source tout l'Annuaire / types / profils, choix simple ou multiple, texte libre oui/non. Les champs `modifiable = 0` sont listés en lecture seule.
- Migration : les six champs connus sont semés depuis `fabsuite_core/annuaire_champs.json` uniquement s'ils manquent (`INSERT OR IGNORE` par clé), donc un choix enregistré n'est jamais écrasé. Départs : `fabtrack.referents` = type Enseignant, multiple, texte libre non ; `fabtrack.preparateur_supplementaire` = tout l'Annuaire, multiple, texte libre non ; `pretgo.emprunteur` = tout l'Annuaire, simple, texte libre non ; `pretgo.comptoir_personne` = profil Administrateur, simple, texte libre non ; `fabtrack.preparateur_principal` et `fabtrack.je_suis` en lecture seule (type `preparateur`, simple).
- Module partagé `fabsuite_core/annuaire_champs.py` + fichier lisible `annuaire_champs.json` copiés à l'identique dans les cinq apps (contrat). API FabHome `GET /api/annuaire/champs-lies` (admin ou `X-FabSuite-Token`), lecture sans cache de succès, repli sur les défauts si FabHome absent, en erreur ou sans jeton (cache d'échec 5 s) ; filtrage par type, par profil (insensible à la casse, plusieurs valeurs) et `resume_regle`.
- Preuve réelle : `Fabtrack/annuaire_personnes.choix_personnes_supplementaires()` lit `fabtrack.preparateur_supplementaire` via le module partagé et filtre les fiches actives non génériques. Comportement par défaut inchangé (tout l'Annuaire). Le préparateur principal (`choix_personnes`) et la barre « Je suis… » ne changent pas.
- Documentation : `docs/ANNUAIRE-CHAMPS-LIES.md` (modèle, format exact, champs connus et défauts, lecture par une app, ajout d'un champ, limites). Captures Playwright dans `docs/captures/fabhome-champs-lies/`.

**Vérifié**
- `FabHome/tests/test_annuaire_champs.py` 8/8 OK ; `Fabtrack/tests/test_preparateurs_annuaire.py` 10/10 OK ; `tests/contract_fabsuite.py` nouveaux tests 6/6 OK (les 5 échecs `oidc_routes` préexistants hors de cette diff sont signalés séparément).
- Suites complètes FabHome, FabTrack et racine : résultats détaillés dans le rapport de la PR.

**Non vérifié**
- PretGo, FabBoard et FabInventory ne lisent pas encore leurs champs dans ce tableau (règles enregistrées et affichées seulement, branchement prévu aux étapes suivantes).
- Aucune règle réelle de la bêta n'est modifiée par la mission ; la preuve avant/après est faite sur bases et serveurs temporaires (captures Playwright).

**Prochaine action** : après fusion de la PR et redéploiement de la bêta, ouvrir Annuaire → Champs liés aux apps sur la bêta (lecture seule, sans enregistrer) pour vérifier les six lignes et l'API.

## 2026-12-23 — FabTrack : liste « + ajouter un préparateur » au-dessus de la page et tout l'Annuaire (PR #504)

**Fait**
- Empilement : la liste de suggestions est déplacée dans `<body>` et positionnée en `position: fixed` avec `z-index: 2000` (`ftPlacerSuggestions` dans `base.html`), sur la saisie et dans la modal de mission. Elle échappe au `transform` de survol des cartes, au cadre et au défilement de la modal, et reste au-dessus du bloc « Type d'activité » et du pied de la modal.
- Contenu : nouveau choix `choix_personnes_supplementaires()` (toutes les fiches actives de l'Annuaire hors comptes génériques : élèves, enseignants, personnels, préparateurs), exposé dans `active_user_context.personnes_supplementaires` et utilisé uniquement par « + ajouter un préparateur » sur la saisie et les missions. La barre « Je suis… », le préparateur principal et le sélecteur provisoire restent sur la liste de rôle `preparateur`. Recherche par nom, classe et type conservée ; comptes génériques toujours exclus.
- Fiche non préparateur : l'API `resoudre_supplementaires` accepte toute fiche active non générique ; la ligne de lien (`consommation_preparateurs` / `mission_preparateurs`) garde `fiche_id` `h-XXXX`, le nom figé et `preparateur_id` vide s'il n'y a pas de lien local, sans créer de fiche ni de préparateur local. Détail, liste et historique exposent le nom.
- Documentation : section SSO de `Fabtrack/README.md` mise à jour.
- Captures Playwright avant/après clair/sombre dans `docs/captures/fabtrack-preparateur-liste/` (8 images : saisie et modal de mission).

**Prochaine action** : après fusion de la PR, déployer la bêta et vérifier la liste sur l'Annuaire réel (présence des élèves, enseignants, personnels et absence des comptes génériques).

## 2026-12-23 — FabHome : console Keycloak accessible depuis le menu « Connexion » déconnecté (PR #503)

**Fait**
- Le bouton « Connexion » reste un lien direct vers la connexion. Quand personne n'est connecté, un chevron ouvre un menu déroulant contenant « Console Keycloak » (nouvel onglet, `rel="noopener noreferrer"`), avec fermeture au clic extérieur et à Échap. Quand un compte est connecté, le bouton « Console Keycloak » reste dans l'en-tête et le menu du compte ne change pas.
- Adresse toujours déduite de l'issuer OIDC actif (`FABSUITE_OIDC_ISSUER`) ou de la configuration Keycloak existante via `keycloak_comptes.url_console()` ; aucune adresse en dur, aucun secret exposé. Le contexte fournit l'URL séparément pour la session admin et pour le menu déconnecté ; l'Annuaire garde son comportement admin.
- Documentation : ligne « Console Keycloak » mise à jour dans `FabHome/README.md`.
- Captures Playwright avant/après clair/sombre dans `docs/captures/fabhome-console-keycloak/` (8 images : déconnecté et connecté).

**Vérifié**
- `FabHome/tests/test_launcher.py` 89/89 OK, dont lien présent dans le menu « Connexion » déconnecté, lien présent connecté dans l'en-tête, adresse correcte depuis l'issuer OIDC, absence si non configuré, bouton « Connexion » et page d'accueil inchangés. `node --check` sur `launcher.js` OK.
- FabHome complet : 471 tests, 7 échecs d'environnement Windows (`psutil` absent pour `/api/health`, socket agent introuvable ×4, port occupé, permissions) ; aucun autre échec. Racine : 1793 tests, 118 échecs et 15 erreurs d'environnement Windows (WSL/bash absent, `chmod`/`chown`, scripts `.sh`), aucun fichier racine modifié.
- Captures examinées : menu déconnecté ouvert avec « Console Keycloak » lisible en clair et en sombre, page connectée avec bouton « Console Keycloak » et menu du compte inchangés, aucun message `ERREURS_JS`.

**Non vérifié**
- Connexion Keycloak réelle non cliquée pour les captures (session admin locale du navigateur de test) ; lien vers la console non ouvert sur la bêta avant déploiement.

**Prochaine action** : après fusion de la PR #503 et déploiement de la bêta, vérifier le HTML déconnecté de la bêta (lien « Console Keycloak » avec l'adresse issue de l'issuer actif).

## 2026-12-23 — FabTrack : préparateurs de l'Annuaire et barre « Je suis… » au comptoir (PR #502)

**Fait**
- Préparateur principal = personne connectée (SSO relié) ou personne active du poste de comptoir, affiché et imposé côté interface et API ; un seul contrôle « + ajouter un préparateur » (facultatif) accepte 0, 1 ou plusieurs fiches de l'Annuaire sur les saisies et les missions. Traces stables : `consommations.preparateur_fiche_id`, `missions.preparateur_fiche_id`, `mission_steps.auteur_fiche_id`, tables `consommation_preparateurs` et `mission_preparateurs` ; aucune donnée existante réécrite. Schéma `2026122301` (migration idempotente).
- Listes de personnes depuis les fiches actives `preparateur` non génériques de l'Annuaire (`annuaire_personnes.py`), avec identifiant stable `h-XXXX` et repli local non générique si l'Annuaire est indisponible. Comptes génériques masqués des choix (saisie, missions, historique, statistiques, comptoir) sans suppression ; refus côté API pour une fiche générique ou générique locale.
- Postes de comptoir (`poste_personne.py`) : barre « Je suis… » sur les écrans de saisie et de missions, 5 habitués max en un clic (avatars à initiales, table `poste_personnes_recentes`) plus recherche Annuaire ; changement immédiat sans mot de passe par cookie durable signé `ft_poste_personne` (365 j) lié au poste et synchronisé avec le cookie partagé du socle ; trace `fiche:h-XXXX` + poste. Route `POST /comptoir/je-suis` (endpoint `fabsuite_poste.je_suis`) ; `g.ft_personne_poste` mis à jour pour la requête.
- Documentation : sections « Utilisateur actif et compte connecté » et « Postes de comptoir » de `Fabtrack/README.md`.
- Captures Playwright avant/après clair/sombre dans `docs/captures/fabtrack-preparateurs-comptoir/` (12 images : saisie, missions, comptoir).

**Vérifié**
- Tests dédiés `Fabtrack/tests/test_preparateurs_annuaire.py` 6/6 OK et tests ciblés 53/53 OK (principal imposé, extras 0/1/plusieurs, génériques absents, barre avec habitués + recherche, changement en un clic, cookie durable, traces).
- FabTrack complet : 324 tests, seul échec `test_page_500_en_francais_sans_base` lié à Windows (`chmod 000` inopérant), 5 ignorés.
- FabHome : 468 tests, 7 échecs d'environnement Windows (socket agent, port occupé, permissions), aucun fichier FabHome modifié. Racine : 1793 tests, échecs/erreurs d'environnement Windows (WSL/bash absent, `chmod`/`chown`, scripts `.sh`), aucun fichier racine modifié.
- Captures examinées : thème clair/sombre, barre avec 3 habitués et recherche « Camille », picker avec Axel BRUA et Benjamin HIRTZ, modal mission avec Axel BRUA, aucun message ERREURS JS au banc Playwright.

**Non vérifié**
- Parcours réel sur la bêta après déploiement (compte SSO relié, poste de comptoir réel) et connexion Keycloak réelle non cliquée ; Annuaire bêta simulé par un serveur HTTP local pour les captures (repli local couvert par les tests).

**Prochaine action** : après fusion de la PR #502, déployer la bêta puis vérifier la barre « Je suis… » sur un vrai poste de comptoir et le refus des comptes génériques.

## 2026-12-23 — FabTrack : « Utilisateur actif » issu du compte connecté et de sa fiche Annuaire

**Fait**
- FabTrack résout la personne connectée (session SSO Keycloak `oidc_sub` ou compte admin local `admin`) via la lecture seule de l'API FabHome `/api/annuaire/humains` (jeton `PRETGO_API_TOKEN`, `FABHOME_URL`), retrouve la fiche active par `keycloak_sub`, puis le préparateur FabTrack relié par la correspondance existante (`preparateurs_pour_fiche`, même lien que les pastilles ✅🟡❌).
- Compte relié : fiche et préparateur imposés dans l'interface (nom et `fiche h-XXXX` affichés, sélecteur masqué) et côté API (`api_consommations` création simple/batch et `api_missions` étapes refusent un autre choix) ; les traces gardent `identite_cle` = `sub` (ou `admin`) en plus de l'identifiant du préparateur.
- Compte admin local partagé (`raison=admin_partage`) ou compte Keycloak sans fiche/préparateur : aucune fiche inventée, bandeau « 🏷️ compte non rattaché à une fiche » avec lien vers `/correspondance-annuaire`, choix manuel conservé et marqué « choix provisoire — non attribué à la personne connectée ». Visiteur non connecté : ancien sélecteur inchangé.
- PretGo : aucun sélecteur « Utilisateur actif » équivalent (le choix de la personne y concerne l'emprunteur d'un prêt) ; non modifié.
- Documentation : section « Utilisateur actif et compte connecté » dans `Fabtrack/README.md`.
- Bêta : PR #500 fusionnée sur `beta` (`afdecad`), déployée.

**Vérifié**
- Tests : `Fabtrack/tests/test_utilisateur_actif.py` 11/11 OK (compte relié, compte non relié, admin local, anonyme, garde-fous API) ; FabTrack complet 318 tests, seul échec `test_page_500_en_francais_sans_base` lié à Windows (`chmod 000` inopérant, 302 au lieu de 500), 5 ignorés ; FabHome 468 tests, 7 échecs d'environnement Windows (socket agent, port occupé, permissions), aucun fichier FabHome modifié ; racine ciblé 43 OK (hors modules non compatibles Windows) ; CI PR #500 verte (racine, Playwright, CodeQL, PowerShell, FabInventory, parc 500 PC).
- Bêta : compte admin local → bandeau + choix provisoire visibles, aucun préparateur imposé ; compte SSO de Steven (`sub 63feeb26-ea5a-4d79-afd6-654c7981c69e`, session signée) → état `relie`, fiche `h-2961` (Steven LE FRANCOIS) et préparateur FabTrack 1 imposés, bandeau absent, sélecteur masqué.
- Captures Playwright clair/sombre dans `docs/captures/fabtrack-utilisateur-actif/` : `avant-clair.png`, `avant-sombre.png` (avant) ; `apres-clair.png`, `apres-sombre.png` (admin local, bandeau + choix provisoire) ; `apres-relie-clair.png`, `apres-relie-sombre.png` (compte relié, fiche imposée).

**Non vérifié**
- Parcours de connexion Keycloak réel dans un navigateur non cliqué (session SSO simulée par cookie signé avec le `sub` de Steven) ; aucun enregistrement réel créé sur la bêta pour tester les garde-fous API en direct (couverts par les tests unitaires). Thème sombre et rendu vérifiés sur la page Saisie uniquement.

**Prochaine action** : Steven se connecte avec son vrai compte Keycloak sur la bêta et vérifie que l'utilisateur actif affiché est bien sa fiche `h-2961` ; pour les comptes non rattachés, ouvrir le lien « Ouvrir la correspondance » pour rattacher la fiche.

## 2026-12-23 — Annuaire : 14 règles de tri activées sur la bêta, critère « ancien compte » recalculé et seuil 8 mois réglable

**Fait**
- Critère `ancien_compte` (règle 11) : plus aucune date fixe (le « lot du 04/03 » disparaît), recalculé à chaque évaluation — compte `actif = 0` ET aucun prêt en cours ET dernière activité > seuil (8 mois par défaut, mois calendaires). Dernière activité = maximum de `personnes.date_creation`, du dernier `prets.date_emprunt` et du dernier `prets.date_retour`, exposée par PretGo (`/api/fabsuite/comptes-annuaire`) avec `pret_en_cours`. Migration idempotente des règles encore au défaut (`compte_actif=non`, action `ignorer`) vers `ancien_compte`, sans toucher une règle personnalisée.
- Seuil réglable stocké en base (`annuaire_meta.regles_tri_seuil_ancien_compte_mois`, défaut 8, bornes 1..60) et formulaire dans l'écran « Annuaire → Règles de tri » de FabHome ; l'aperçu et « Appliquer » relisent le seuil à chaque appel, sans redémarrage.
- Documentation : `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` § 6 (définition de `actif` dans PretGo : création/import/synchronisation/réactivation = 1 ; suppression/import départ/synchronisation désactivation = 0 sauf prêt non rendu ou réservation à venir ; pas de case à cocher dans PretGo ; date du 2026-12-23), ligne de la règle 11 mise à jour (seuil 8 mois réglable) et § 7 (activation bêta, tableau avant/après).
- Compose : `FABHOME_URL`, `PRETGO_API_TOKEN` et `FABSUITE_LOCAL_IP` passés à FabTrack, `FABTRACK_URL` et `PRETGO_API_TOKEN` à FabHome ; `FABHOME_PORT` non injecté dans les applications (garde-fou P39). La bêta génère automatiquement `FABHOME_URL=http://host.docker.internal:<port bêta>` (`beta_urls`).
- Bêta : PR #495 fusionnée sur `beta` (`bd2186d`), déployée ; 14 règles actives, 1 073 classements appliqués (5 classés à part, 72 copies secondaires, 884 ignorés, 37 proposés à confirmer, 16 liens auto interdits, 59 à rattacher). Avant : 0 règle active, 0 classement. Compteurs PretGo : inactifs 897 → 18, ignorés 0 → 875, techniques 0 → 5, sans fiche 948 → 68, actifs 2 884 → 2 883, total 3 781 → 2 901. Désactivation en un clic et classement manuel prioritaire conservés.

**Vérifié**
- Tests ciblés : FabHome `test_annuaire_regles_tri` + `test_annuaire` + `test_access_policy` + `test_admin_writes` 94 OK (dont seuil par défaut 8 mois, seuil réglable, changement d'aperçu sans redémarrage, aucune règle liée à une date fixe, migration) ; PretGo `test_correspondance_annuaire` 47 OK ; FabTrack `test_correspondance_annuaire.py` 36 OK ; racine `test_generation_deploiement`, `test_annuaire_regles_doc`, `test_suite_no_home_icon`, `test_audit_valeurs_en_dur`, `test_beta_channel` (partie Python) OK ; CI PR #495 verte (dont `unittest (racine)` et Playwright).
- Bêta : 5 applications en HTTP 200 (3101, 5655, 5100, 5680, 5690), conteneurs `healthy`, `FABHOME_URL=http://host.docker.internal:3101` dans FabTrack et PretGo, seuil 8, 14 règles actives, 1 073 classements.

**Non vérifié**
- Captures Playwright clair/sombre de l'écran « Règles de tri » et du nouvel encart « Critère ancien compte » non refaites (à ajouter et regarder) ; parcours cliqué dans l'interface bêta non fait (activation faite par le module `annuaire_tri` en secours terminal).

**Prochaine action** : Steven ouvre « Annuaire → Règles de tri » sur la bêta, relit le bilan et le seuil 8 mois, puis ajuste ou désactive une règle en un clic si besoin.

## 2026-12-23 — Annuaire : actions des règles de tri branchées sur la correspondance PretGo/FabTrack (règles toujours désactivées)

**Fait**
- PretGo `correspondance_annuaire.py` : application effective des classements des règles actives dans `construire_etat` — `ignorer` (statut `ignore`, hors compteurs et hors candidats, trace dans le filtre « Ignorés »), `classer_a_part` (statut `technique`, hors compteurs personnes, filtre « Techniques / tests »), `copie_secondaire` (jamais candidate au lien automatique, fiche active prioritaire), `proposer_a_confirmer` (reste 🟡), `interdire_lien_auto` (reste 🟠 ambigu, jamais relié même à candidat unique), `a_rattacher` (statut sans fiche « à rattacher », aucune fiche créée). Nouveaux compteurs `ignores`/`techniques` et `actifs_*` ; `est_lien_sur` et `confirmer_liens_surs` excluent ignorés, techniques, copies et liens interdits ; un lien confirmé ou « laissé tel quel » reste toujours prioritaire (`prioritaire_manuel`).
- FabTrack `correspondance_annuaire.py` : mêmes effets dans `construire_table` (statuts `ignore`/`technique`, motifs `copie_secondaire`, `regle_a_confirmer`, `lien_auto_interdit`, `a_rattacher_regle`), compteurs par rôle recalculés, priorité des décisions manuelles, lecture live des classements FabHome (`recuperer_classements_fabhome`) et remplacement des anciens champs `tri_*` pour un retour arrière immédiat à la désactivation. Pastilles enrichies des états ⏭️ Ignoré, 🧪 Classé à part, 👥 Copie secondaire, 🟠 Ambiguë, 🏷️ À rattacher (CSS et JS `parametres.html` mis à jour).
- Bilan du bouton « Appliquer » dans FabHome : `annuaire_tri.appliquer_regles` lit les compteurs de correspondance avant/après via les nouveaux endpoints `GET /api/fabsuite/compteurs-correspondance?fresh=1` (PretGo et FabTrack, jeton obligatoire), puis stocke un bilan en session affiché sur l'écran des règles : compteurs par action, ajouts/changements/retraits et tableau Avant/Après/Variation par application (état « indisponible » signalé sans bloquer l'application).
- Configuration : `FABTRACK_URL` passée à FabHome, `PRETGO_API_TOKEN`/`FABHOME_URL`/`FABHOME_PORT`/`FABSUITE_LOCAL_IP` passés à FabTrack, `FABHOME_PORT` passé à PretGo (compose racine et par application).
- Documentation : section 7 « Comportement effectif des actions de tri » dans `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` (tableau des six actions, priorité manuelle, retour arrière, bilan) ; journal de session.

**Vérifié**
- Tests ciblés : PretGo `tests.test_correspondance_annuaire` 45 OK (dont actions ignorer, classer à part, copie secondaire, proposer, interdire, à rattacher, priorité manuelle, retour arrière, endpoint compteurs/jeton/droits admin) ; FabTrack `test_correspondance_annuaire.py` 34 OK (mêmes actions, compteurs avant/après, pastilles, endpoint compteurs, page) ; FabHome `test_annuaire_regles_tri` 16 OK (dont bilan actions + compteurs avant/après et affichage après « Appliquer », contrôle anonyme) ; `tests.test_annuaire_regles_doc` OK ; `py_compile`, `node --check`, `git diff --check` OK.
- Revue de code et CI à faire avant fusion ; captures Playwright synthétiques clair/sombre à ajouter et regarder.
- **État bêta attendu après déploiement : 14 règles désactivées, 0 règle active, 0 classement dans `annuaire_tri_classements`.**

**Non vérifié**
- Aucune règle n'a été activée ni appliquée sur les données réelles de la bêta (Steven n'a pas validé la liste). Les vraies liaisons manuelles et l'historique de prêts ne sont pas modifiés par cette mission ; aucun mot de passe n'a été utilisé. Déploiement bêta et cinq ports à vérifier après fusion.

**Prochaine action** : Steven valide la liste des 14 règles, en active une ou plusieurs depuis l'écran, clique sur « Appliquer » et relit le bilan Avant/Après ; toute règle laissée inactive reste sans effet.

## 2026-12-23 — Annuaire : moteur de règles de tri (écran Admin FabHome, aperçu seul, 14 règles désactivées)

**Fait**
- FabHome `annuaire_tri.py` (nouveau) : vocabulaire fermé de conditions en français simple (nom/prénom/nom ou prénom avec contient, commence par, est exactement ; compte actif ou non ; fiche archivée ; type élève/enseignant/personnel ; classe contient ; nom sans aucune lettre ; prénom vide ; situation de correspondance candidat unique / plusieurs candidats / aucun candidat) et six actions sans aucun lien automatique (classer à part, copie secondaire, ignorer, proposer à confirmer, interdire le lien automatique, marquer « à rattacher »). Conditions en ET, ordre d'application (première règle qui correspond gagne), R1 (lettres normalisées pour les valeurs ; motifs techniques `*`, `_`, `#`, `_10`, `S0` conservés). Évaluation pure, aperçu sans écriture, application séparée qui ne remplace que `annuaire_tri_classements`.
- Tables `annuaire_regles_tri` et `annuaire_tri_classements` (migration `models.py`) ; liste initiale de **14 règles insérées désactivées** par marqueur `annuaire_meta.regles_tri_initialisees` (jamais réinsérées après suppression volontaire). Application refusée si PretGo est indisponible ou si aucune règle n'est active ; désactiver une règle retire ses classements ; supprimer une règle retire ses classements. Aucun lien de correspondance n'est créé ni modifié.
- Écran Admin `GET/POST /annuaire/regles-tri` (réservé admin, CSRF) : liste ordonnée avec état actif/inactif, conditions et portée (Nom / Prénom / Nom et prénom / Compte / Fiche / Correspondance), action, date d'ajout, nombre de comptes concernés ; créer, modifier, monter/descendre, activer/désactiver, supprimer ; bouton « Tester sur les données actuelles » (`?apercu=1`) avec compteurs par action, simulation ordonnée de toutes les règles et liste des comptes touchés par règle ; bouton « Appliquer » séparé avec confirmation claire du nombre de comptes modifiés. Liens ajoutés dans la navigation Annuaire.
- API `GET /api/annuaire/regles-tri/classements` (admin ou jeton inter-apps) ; `GET /api/annuaire/humains` enrichi de `tri_action`, `tri_action_libelle`, `tri_regle_id`, `tri_regle_nom`. Les snapshots PretGo et FabTrack conservent ces champs ; l'écran de correspondance affiche « ⚖️ Règle : … » et la pastille ajoute `⚖️` avec l'infobulle « Règle : … ».
- Documentation : section 6 « Moteur de règles de tri » dans `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` (vocabulaire, R1, aperçu/application, tableau des 14 règles et renvoi R7/R8/R11/R6) ; captures synthétiques clair/sombre dans `docs/captures/annuaire-regles-tri/` (écran règles, aperçu, correspondance PretGo et personnes avec règle).
- Revue de code : application refusée sur lecture partielle, classements retirés à la désactivation, valeur courante conservée dans les listes déroulantes d'édition, R1 corrigé pour tirets/apostrophes/chiffres d'une valeur alphabétique, marqueur anti-réinsertion, code mort supprimé.

**Vérifié**
- Tests ciblés : FabHome `test_annuaire_regles_tri` 15 OK + `test_annuaire`, `test_access_policy`, `test_admin_writes` (88 OK au total) ; PretGo `tests.test_correspondance_annuaire` 37 OK (nouveau test classements affichés, pastille et endpoint jeton) ; FabTrack `test_correspondance_annuaire.py` 28 OK (nouveau test snapshot `tri_*`, `/api/reference` et pastille) ; `tests.test_annuaire_regles_doc` OK ; `py_compile`, `node --check`, `git diff --check` OK.
- Captures Playwright synthétiques (noms `FICTIF …`, aucune donnée réelle) regardées en clair et en sombre : règles désactivées avec compteurs, aperçu sans écriture et liste des comptes touchés, correspondance PretGo avec « ⚖️ Règle : … », pastille avec `⚖️`. Aucune erreur JavaScript.

- PR #494 ouverte sur `beta` (branche `feat/annuaire-regles-tri-beta`, commit `2cce616`) ; CI à vérifier avant fusion.

**Non vérifié**
- Les actions métier dans PretGo/FabTrack (ignorer, classer à part, interdire le lien automatique) ne changent pas encore les compteurs, les propositions ou les liens : cette mission livre le moteur, l'aperçu et l'affichage de la règle, sans écrire ni modifier les liens. Aucune règle n'a été activée ni appliquée sur les données de la bêta ; les compteurs réels seront relevés via l'aperçu après déploiement. Déploiement bêta et cinq ports à vérifier après fusion.

**Prochaine action** : Steven valide la liste des 14 règles et les compteurs de l'aperçu, puis active seulement les règles retenues et clique sur « Appliquer » ; le branchement comportemental des actions dans les apps fera l'objet d'une mission dédiée.

## 2026-12-23 — Annuaire : filtre « comptes actifs seulement » et pastilles de rattachement

**Fait**
- PretGo `/correspondance-annuaire` : bascule « Comptes actifs seulement (N) » appliquée côté serveur (`_payload(actifs_seulement)`), qui filtre les listes de candidats et le tableau des personnes, recalcule les compteurs du haut, garde la vue complète et mémorise le choix dans la session (`corr_actifs_seulement`, `POST /api/correspondance-annuaire/filtre`, `?actifs=1|0`). La confirmation en lot des liens sûrs respecte le filtre actif (elle ne confirme pas les inactifs masqués). Aucune écriture en base ni dans le stockage local pendant le filtrage ; les liens de sélection (`personne_id`, `q`, `actifs`) surlignent la ligne et proposent « Effacer la sélection ».
- Pastille unique de rattachement dans PretGo (liste des personnes, fiche d'une personne, historique) et FabTrack (listes des référents et préparateurs, en-tête du formulaire d'édition) : ✅ vert « Relié » (fiche active sans divergence), 🟡 ambre « À confirmer » (candidat, archive, divergence, homonymie ou rôle divergent), ❌ rouge sobre « Sans fiche ». Le badge « archivée » reste dans le détail de correspondance ; l'infobulle précise archive/divergence et « compte inactif ». Pastille cliquable vers la fiche Annuaire quand relié, sinon vers la correspondance avec le compte sélectionné (`?personne_id=…` côté PretGo, `?cle=referent:<id>`/`?cle=preparateur:<id>` côté FabTrack).
- Comptes inactifs tranchés : exclus de l'affichage quand le filtre « Comptes actifs seulement » est actif ; dans les vues qui montrent un compte inactif (fiche personne), la pastille est grisée avec la mention « compte inactif » dans l'infobulle. Aucun lien automatique créé par l'affichage.
- FabTrack : `adresse_fabhome()` déduit l'adresse FabHome (`FABHOME_URL`, `FABHOME_OIDC_REDIRECT_URL`, `FABSUITE_LOCAL_IP` + `FABHOME_PORT`, repli Docker `host.docker.internal`/`127.0.0.1` selon `FABHOME_PORT`, sinon `fabsuite_core.adresses.url_app("fabhome")`) ; `/api/reference` enrichit chaque référent et préparateur d'un bloc `rattachement` en lecture seule. La pastille FabTrack utilise la table locale, avec repli par nom tant qu'elle n'est pas validée, et aucun fichier de table n'est créé si seul le snapshot existe. Le détail de correspondance FabTrack affiche le badge « archivée » sur une fiche ou un candidat archivé.
- Documentation : `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` complété par les règles R15 (filtre actifs) et R16 (pastille unique), avec renvoi depuis R11 ; captures synthétiques clair/sombre dans `docs/captures/annuaire-rattachement-pastilles/`.

**Vérifié**
- Tests ciblés : PretGo `tests.test_correspondance_annuaire` 36 OK (dont 4 nouveaux tests : trois états/archive/ambigu, filtre actifs + session + compteurs sans écriture, pastilles liste/fiche/historique/liens/inactif grisé, confirmation en lot sous filtre actifs) ; FabTrack `test_correspondance_annuaire.py` 27 OK (dont 2 nouveaux tests : indicateurs trois états/archive/ambigu avec snapshot seul sans table, `/api/reference` enrichi + repli table non validée + archive + liens + pages) ; contrôle `tests.test_annuaire_regles_doc` OK ; `py_compile` et `git diff --check` OK ; revue de code effectuée et écarts corrigés (confirmation en lot sous filtre, badge « archivée » FabTrack, repli table non validée et adresse Docker, libellé « Effacer la sélection », CSS sombre dédupliqué).
- Captures Playwright synthétiques (noms `FICTIF …`, aucune donnée réelle) regardées en clair et en sombre : PretGo liste des personnes (✅/🟡/❌), fiche Alpha, correspondance filtrée actifs (5 affichées sur 6, compteur 5) ; FabTrack référents et préparateurs (pastille dans la liste et dans l'en-tête d'édition), correspondance avec le référent #3 sélectionné et « Tout afficher », et détail d'une fiche archivée avec badge « archivée ». Aucune erreur JavaScript.
- PR #493 ouverte sur `beta` (branche `feat/annuaire-filtre-actifs-pastilles-beta`, commit `5be7af6`) ; CI à vérifier avant fusion.

**Non vérifié**
- Les clics réels sur les liens de pastille vers la fiche FabHome et vers l'écran de correspondance n'ont pas été faits dans un navigateur connecté à la bêta (vérifiés par tests d'URL et captures); les données réelles de la bêta n'ont pas été modifiées ni parcourues à la main. Le déploiement bêta et les cinq ports seront vérifiés après fusion.

**Prochaine action** : fusionner la PR sur `beta`, déployer la bêta, vérifier les cinq applications en 200, puis Steven clique les pastilles et le filtre sur les données réelles.

## 2026-12-23 — Annuaire : document vivant des règles de rapprochement

**Fait**
- Création de `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` : 14 règles datées (normalisation, archives candidates et priorité de la fiche active, refus des archives incompatibles, inactifs conservés/masqués, comptes de test/service, copies techniques, Keycloak/profils, archive sans compte, « à rattacher », e-mail facultatif, import protégé), avec raison, exemples anonymisés, comportement attendu et état d'application.
- Sections « Cas en attente de décision » (16 ambiguës PretGo, 60 sans fiche actifs, 29 archives hors classe 1, 19 cas FabTrack) et « Comment tenir à jour » (procédure, modèle de règle, lien PR).
- Contrôle automatisé `tests/test_annuaire_regles_doc.py` : existence du document, renvoi README, sections obligatoires, date ISO valide et champs obligatoires pour chaque règle, détection d'une règle sans date ou avec date impossible.
- Renvois ajoutés dans `README.md` et `FabHome/README.md`. PR #492 vers `beta`.

**Vérifié**
- `python -m unittest tests.test_annuaire_regles_doc -v` : 8 tests OK ; `git diff --check` OK.
- Aucun nom réel dans le document : exemples fictifs/anonymisés ; seuls les libellés techniques de comptes de test/service fournis par Steven sont cités.

**Non vérifié**
- Les règles 23/12 sur les comptes de test/service et les copies secondaires sont décidées mais pas encore toutes codées ; elles sont marquées comme telles (R7, R8).
- Aucune table FabTrack validée sur la bêta : le cas à 19 entrées est une simulation sur copies.

**Prochaine action** : Steven tranche les points listés dans le document (sort des 29 archives, 37 liens sûrs, 19 cas FabTrack, 16 ambiguës et 60 actifs sans fiche).

## 2026-12-23 — Correspondance Annuaire : caractères spéciaux et fiches archivées

**Fait**
- Règle Steven (2026-12-23) appliquée dans `PretGo/correspondance_annuaire.py` et `Fabtrack/correspondance_annuaire.py` : `tokens_identite` ne garde que les lettres des noms/prénoms (accents, casse, ordre, chiffres et `*`, `_`, `@`, `#`, ponctuation ignorés).
- Les fiches `archive` de l'Annuaire entrent dans les snapshots et les index de candidats sans être désarchivées. Une archive de même identité normalisée qu'une fiche active (`_LAMBERT`/`LAMBERT`, `_LEBOUBE`/`LEBOUBE`, `_THOMAS`/`THOMAS`, `#DORN`/`DORN`, `LEROY_10`/`LEROY`, `LIU_10`/`LIU`) reste hors candidats et hors décisions manuelles (refus explicite dans les deux API) ; la fiche active est prioritaire. Une archive de catégorie/rôle incompatible est refusée côté PretGo et non rattachée automatiquement côté FabTrack ; deux archives même nom restent ambiguës.
- Diagnostic des 37 comptes PretGo classe 1 : 37/37 sont des enseignants actifs sans équivalent actif dans l'Annuaire ; chacun correspond à une unique fiche archivée de type enseignant (préfixe `_` ou `*`, sans accès ni compte Keycloak), par exemple AGENOR → h-2582 `_AGENOR` Laurent. Sur les 72 archives : 6 doublons d'une active, 37 cas classe 1, 29 autres (dont comptes service à prénom vide). Aucune archive supprimée ni désarchivée.
- Écrans : compteurs `actifs` + `archivees`, badge « archivée » sur les candidats/fiches PretGo, libellés « fiche active ou archivée », info snapshot et messages mis à jour ; FabTrack aligné pour l'info snapshot et les libellés de candidats. Documentation `docs/ANNUAIRE_SYNC_PRETGO.md` mise à jour.
- Aucun changement FabHome/Keycloak : les archives n'ont ni `keycloak_sub` ni `profil_code` et ne captent aucun compte de connexion.

**Vérifié**
- Tests ciblés : PretGo `tests.test_correspondance_annuaire` 32 OK ; FabTrack `test_correspondance_annuaire.py` 25 OK ; `py_compile`, `git diff --check` OK ; revue de code effectuée, écart FabTrack sur décision manuelle vers archive doublon corrigé.
- PR #490 fusionnée dans `beta` (commit 607f0e4) après CI verte (racine, FabInventory, analyse Python/JS, Playwright, CodeQL). Bêta `servlefchr` déployée, cinq applications en 200.
- Snapshot PretGo bêta rafraîchi depuis FabHome : 2957 actives + 72 archivées. Compteurs réels : 3781 personnes, 2780 reliées, 37 à confirmer (tous actifs), 16 ambiguës, 948 sans fiche (948 à rattacher, 0 laissées ; dont 60 actifs sans fiche). Aucun lien confirmé en plus (2780 liens enregistrés inchangés, 37 liens sûrs en attente).
- Simulation FabTrack sur copies bêta : 327 rattachés / 19 à vérifier / 70 non rattachés (contre 290 / 19 / 107), dont 37 nouvelles archives uniques rattachées via les 37 cas classe 1.
- Captures Playwright clair/sombre synthétiques (données fictives) dans `docs/captures/pretgo-correspondance-speciaux/` : compteurs, info « 5 fiches actives + 2 archivées », candidat archivé avec badge « archivée », priorité de la fiche active sur l'archive doublon.

**Non vérifié**
- Le clic réel sur « Confirmer les liens sûrs » n'a pas été fait sur la bêta (volontaire : les 37 liens restent à confirmer par Steven).
- FabTrack bêta n'a pas de table de correspondance enregistrée : l'effet a été vérifié par tests et simulation sur copies, pas par une validation réelle de table.
- Les captures sont synthétiques (noms fictifs), pas une capture des données réelles de la bêta.

**Prochaine action** : Steven ouvre `/correspondance-annuaire` sur la bêta, vérifie les 37 propositions 🟡 (dont les archives uniques), confirme le lot s'il valide, puis décide du sort des 72 archives (les laisser archivées et rapprochables ou envisager une fusion/nettoyage ultérieur).

## 2026-12-21 — Bascule : schéma plus récent accepté + parcours local sans domaine (interface v2.68)

**Fait**
- `fabsuite_bascule.py` : plus de refus sur le seul numéro de schéma. Si la source est plus récente que le code cible, la structure copiée est comparée à celle que la cible savait lire/écrire (`structure_base`, `compatibilite_structure`) : colonnes et tables en plus acceptées ; colonne renommée/supprimée, type changé, colonne `NOT NULL` sans défaut ajoutée ou table découpée refusés après démarrage, avec rollback automatique et message nommant l'app et la raison. La copie se fait toujours de la source vers la cible (stable → bêta ou bêta → stable).
- `fabsuite_ssh_gui.py` : en exposition `local`, `local-only` ou `https-local`, le worker efface `FABSUITE_DOMAINE` de l'environnement de la version choisie (aucun DNS/NPM requis) ; le champ domaine et l'aperçu `beta.mawheart.fr` / `*.beta.mawheart.fr` restent dans le mode simple quand « Nom de domaine » est choisi.
- Tests : `tests/test_bascule.py` (schéma 9 lisible → bascule réussie, structure incompatible à numéro égal ou supérieur → rollback + message, cas colonne/type/obligatoire/table) ; `tests/test_simple_setup.py` et `tests/js/simple_setup_check.js` (parcours local bêta compte local et SSO, sans domaine). Captures `docs/captures/simple-v268/05-beta-local-sans-domaine.png` (adresses http locales visibles).
- Passe de code review : contrôle structurel appliqué dès qu'une base cible d'avant existe (même numéro de schéma), colonne existante devenue obligatoire refusée. Limite connue : une cible neuve sans base d'avant n'a pas de structure de référence, les contrôles apps/intégrité/compteurs s'appliquent seuls.
- Docs mises à jour : `README.md`, `docs/CANAL_BETA.md`, `docs/MODES-INSTALLATION.md`.

**Vérifié**
- Tests ciblés bascule/mode simple/pilote JS, `py_compile`, `node --check`, `ruff check`, `git diff --check` ; capture Playwright synthétique locale regardée. Passe de code review effectuée. Aucune action réelle sur servlefchr, DNS, NPM ou Keycloak : bêta 1.55.1 et 3029 fiches intactes.

**Non vérifié**
- Bascule réelle et parcours local réel sur serveur : non exécutés. Mobile non vérifié.

**Prochaine action** : Steven teste la bascule en local (exposition locale, SSO ou compte local) sans DNS ni NPM.

## 2026-12-21 — Mode simple par version + bascule stable ↔ bêta (interface v2.68)

**Fait**
- `fabsuite_ssh_gui.py` : `simple_plan(canal)` et `simple_install_update(exposition, connexion, canal, domaine)` ciblent l'environnement, le dossier, les conteneurs et le script de la version choisie (`~/fabsuite-installer/fabsuite-ubuntu.env` pour la stable, `~/fablab-suite-beta/.env` pour la bêta). Défaut = version active. `health_save_env(values, canal)` écrit dans le bon env. Le SSO bêta appelle `fabsuite_keycloak.py --base ~/fablab-suite/keycloak --env-file ~/fablab-suite-beta/.env app-env` sans retirer les URL stable. `simple_switch(canal)` et son worker lancent la bascule.
- `fabsuite_bascule.py` (nouveau) : preflight lecture seule (dossiers, schémas source/cible, intégrité), refus avant tout arrêt si source > cible, sauvegardes des deux versions, arrêt source, copie SQLite `.backup` + uploads/icônes, réécriture URL FabHome, démarrage cible, contrôles (apps/manifeste, intégrité, compteurs, marqueur) et rollback (arrêt cible, restauration de ses données, relance source).
- `fabsuite_beta.py` : `fusionner_env_beta()` conserve domaine/exposition/SSO/TLS de la bêta lors d'une mise à jour.
- `web/` : sélecteur STABLE/BÊTA avec cartes installée/active, rappel « Les réglages suivants s'appliquent à : … », champ domaine validé et prévisualisé (DNS/NPM manuels expliqués), bouton unique « Appliquer à la stable/bêta », section et confirmation de bascule, simplification du mode avancé (onglet Bêta en lecture + lien, plus de saisie domaine/SSO dans la modale, boutons de réparation conservés). Interface v2.68.
- `run_fabsuite_ssh.ps1` : `fabsuite_bascule.py` dans le cache, schéma 64.
- Tests : `tests/test_bascule.py` (schémas, refus, copie WAL, rollback, fusion env), `tests/test_simple_setup.py` (par version, domaine, isolement, Keycloak bêta, bascule), pilote JS étendu.

**Vérifié**
- `py_compile`, `node --check`, `ruff check` OK ; tests simples/bascule/cache/GUI/Keycloak/refonte ciblés OK (hors tests shell WSL et tags absents locaux, préexistants).
- Captures Playwright synthétiques `docs/captures/simple-v268/` : sélecteur stable, bêta avec rappel/domaine/aperçu, confirmation de bascule, résultat. Aucune action sur servlefchr : bêta 1.55.1 et ses 3029 fiches intactes.

**Non vérifié**
- Bascule réelle, DNS/NPM et Keycloak sur servlefchr : non exécutés (à faire à la main par Steven après validation). Mobile non vérifié. Les tests shell/`bash` locaux échouent sous Windows (WSL sans distribution), préexistant.

**Prochaine action** : Steven valide les six choix (domaine bêta, Keycloak partagé, refus de schéma, une seule version active, copie après sauvegarde, DNS/NPM manuels), puis teste une bascule réelle.

## 2026-12-21 — Annuaire FabHome : bouton d'archivage des fiches affichées visible au-dessus de la liste (FabHome 1.55.1, bêta uniquement)

**Objectif** : corriger le retour de Steven sur la bêta 1.55.0 — après le filtre « contient », aucune option d'archivage évidente depuis l'Annuaire. Le contrôle existait dans le HTML mais c'était un petit bouton gris placé loin de la liste.

**Fait**
- `FabHome/templates/annuaire_liste.html` : panneau « Archivage groupé » déplacé juste au-dessus de la liste, visible dès que le filtre « contient » est actif, avec bouton `btn-primary` « Archiver les N fiches affichées » (ou « Archiver la fiche affichée »), dialogue de confirmation inchangé et fenêtre de mot de passe admin. Messages explicites si aucune fiche ne correspond (« Aucune fiche à archiver ») ou si les fiches sont déjà archivées. Aide au-dessus de la liste quand « contient » n'est pas actif. Le `<dialog>` redevient un frère du panneau (il était étiré dans le conteneur flex).
- `FabHome/static/js/annuaire.js` : ne rouvre plus la confirmation quand `acces.js` rejoue l'envoi natif d'une action déjà déverrouillée (`data-fs-acces-envoi="1"`), ce qui évitait l'archivage en boucle chez un admin déjà déverrouillé.
- `FabHome/static/css/annuaire.css` : styles du panneau, du bouton principal et de l'aide.
- `FabHome/tests/test_annuaire.py` : libellés mis à jour, test sur la position du panneau au-dessus de la liste et sur les cas sans résultat / déjà archivé.
- Version FabHome 1.55.1, notes et changelog régénérés (`--max-entries 0`, URLs existantes conservées). PR #470 et #471 fusionnées dans `beta` (commits `df6f530`, `bfa3cb9`), bêta redéployée sur `192.168.1.65:3101` (image FabHome reconstruite). Rien sur `main`, stable non touchée.

**Vérifié**
- `tests.test_annuaire` 52 OK ; `test_release_notes` 3 OK ; `ruff`, `py_compile`, `node --check`, `release_notes_gen --check`, `changelog_gen --check`, `git diff --check` OK ; 8 checks GitHub verts sur chaque PR.
- Navigateur local Playwright (données synthétiques) : admin déverrouillé → confirmation → archivage réussi sans boucle ; admin verrouillé → fenêtre de mot de passe → annulation → fiche intacte ; dialogue 210 px.
- Bêta réelle `192.168.1.65:3101` (FabHome 1.55.1, base réelle 3029 fiches) : `/annuaire?contient=_` en 200 avec 39 lignes, bouton « Archiver les 39 fiches affichées » visible au-dessus de la liste, dialogue de confirmation normal (230 px), fenêtre « Mot de passe administrateur demandé » ouverte puis annulée sans POST ni écriture (`archiver-filtre` non appelé, base restée 3029 actives / 0 archivée). Captures `docs/captures/annuaire-beta/07..09` (données personnelles floutées).

**Non vérifié** : saisie du vrai mot de passe administrateur et clic final d'archivage sur la bêta réelle (non exécuté volontairement pour ne pas archiver 39 fiches réelles) ; compte admin réel utilisé via une session créée côté conteneur pour la lecture seule. Aperçu mobile non testé ; cas JavaScript désactivé (repli statique `confirmation_requise.html` sans champ mot de passe). Le libellé de l'action admin reste « Créer ou supprimer un profil » (mapping existant inchangé).

**Prochaine action** : Steven teste sur la bêta `/annuaire`, filtre `contient` avec `_`, puis clique sur « Archiver les N fiches affichées » au-dessus de la liste.

## 2026-12-21 — Annuaire FabHome : fenêtre de mot de passe réparée, filtre contient, archivage groupé et import filtré (FabHome 1.55.0, bêta uniquement)

**Objectif** : débloquer le rattachement d'un compte Keycloak depuis `/annuaire/personne/<id>/compte-keycloak` en rouvrant la fenêtre de mot de passe admin sans couper la session, ajouter le filtre « contient » nom/prénom avec archivage groupé confirmé, et un réglage GUI d'import ignorant les fiches dont le nom ou le prénom contient `_`, `#` ou `*`.

**Fait**
- `FabHome/templates/annuaire_base.html` : ajout de `acces.css` et `acces.js` du socle `fabsuite_core` (cause du cul-de-sac : le script n'était pas chargé sur les pages de l'Annuaire). La protection par mot de passe administrateur est conservée (`annuaire.compte_keycloak` et nouvelle route `annuaire.archive_filter` mappées sur `fabhome.profiles.manage`).
- `FabHome/annuaire.py` : `list_humains(..., contient='')` filtre littéral (sans jokers SQL) sur le nom ou le prénom via `_fold` ; réglage persistant dans `annuaire_meta` (`import_ignore_actif` défaut `1`, `import_ignore_chars` défaut `_#*`), espaces de séparation retirés à l'enregistrement, `_ignore_par_caractere` teste nom et prénom séparément ; `analyze_import`/`apply_import` appliquent l'option, comptent les lignes ignorées (`counts.ignore`, `ignorees_caractere`, action `ignore`) sans écriture ni proposition de départ.
- `FabHome/routes/annuaire.py` + `FabHome/app.py` : filtre `contient` et compteur `archive_count` dans `index` ; route POST `/annuaire/archiver-filtre` qui réapplique tous les filtres affichés (`q`, `contient`, type, classe, statut) et archive seulement les fiches actives correspondantes (`archive_humains`, statut `archive`, aucun appel Keycloak) ; action POST `regler_ignore` sur `/annuaire/import`.
- `FabHome/templates/annuaire_liste.html`, `annuaire_import.html`, `static/js/annuaire.js`, `static/css/annuaire.css` : champ « Nom ou prénom contient », bandeau d'archivage groupé, dialogue `<dialog>` de confirmation clair (aucune suppression définitive, profil/Keycloak intacts), remise à zéro de la confirmation après annulation du mot de passe, formulaire et libellés du réglage d'import.
- `FabHome/tests/test_annuaire.py` : 4 tests ajoutés (pages Annuaire chargent la fenêtre admin, filtre littéral `_`/`#`/`*`, archivage groupé limité aux fiches affichées dont `q` + `contient`, import ignoré avec réglage GUI persistant). Version FabHome 1.55.0, notes et changelog régénérés (`--max-entries 0`, historique complet conservé), captures dans `docs/captures/annuaire-beta/`.

**Vérifié**
- Tests ciblés : `test_annuaire` + `test_access_policy` + `test_admin_writes` + `test_adresses` 71 OK ; `tests.test_release_notes` 3 OK ; `py_compile`, `ruff check`, `node --check`, `git diff --check`, `release_notes_gen --check`, `changelog_gen --check` OK.
- Suite FabHome complète : 429 tests, 7 échecs d'environnement préexistants sous Windows (5 sockets agent Unix de `test_password_suite`, port occupé `test_tls_access`, santé `test_api`), sans rapport avec le diff.
- Revue de code `freebuff_auditor` faite et défauts corrigés : prise en compte de `q` dans l'archivage groupé, nettoyage des espaces dans les caractères ignorés, confirmation redemandée après annulation du mot de passe, test `q` + `contient`.
- Parcours navigateur réel Chrome headless/Playwright sur instance locale temporaire (v1.55.0, base et données synthétiques, Keycloak simulé) : clic Rattacher → fenêtre « Mot de passe administrateur demandé » → confirmation → flash de succès et compte `alice` rattaché ; `/annuaire?contient=_` → une seule fiche, dialogue de confirmation puis annulation ; annulation de la fenêtre de mot de passe suivie d'un nouveau clic → confirmation redemandée ; page `/annuaire/import` avec `_#*` coché. Captures `docs/captures/annuaire-beta/01..06` contrôlées visuellement (v1.55.0).

**Non vérifié** : déploiement et parcours sur la bêta réelle (`192.168.1.65`, h-2961 et vraie base) pas encore faits au moment de la rédaction ; aperçu mobile non testé ; cas JavaScript désactivé (le repli `confirmation_requise.html` reste un message statique avec retour arrière, sans champ mot de passe).

**Prochaine action** : fusionner la PR vers `beta`, déployer la bêta, puis Steven teste le rattachement de `h-2961` par la fenêtre, le filtre `_`/`#`/`*` avec archivage groupé après confirmation, et le réglage d'import `_#*`.

## 2026-12-21 — Keycloak s'annonce sur son URL publique, console locale conservée (interface v2.67 ; versions apps inchangées)

**Objectif** : corriger la découverte OIDC qui annonçait encore `http://192.168.1.65:8080/realms/fabsuite` malgré le HTTPS public `https://keycloak.mawheart.fr`, garder la console locale et les apps bêta fonctionnelles, déclarer les URL de retour publiques des cinq clients.

**Fait**
- `fabsuite_keycloak.py` : réglages Keycloak 26 « hostname v2 » — `KEYCLOAK_HOSTNAME=https://keycloak.<domaine>`, `KEYCLOAK_HOSTNAME_ADMIN=http://<hôte_local>:<port>` (déduit de `FABSUITE_LOCAL_IP`, de l'IP locale du serveur puis de `TLS_HOST` seulement s'il est local, ou fixé explicitement ; la valeur dérivée est suivie dans `KEYCLOAK_HOSTNAME_ADMIN_AUTO` pour qu'un changement d'IP soit pris en compte), `KC_PROXY_HEADERS=xforwarded` ; le domaine réglé dans le lanceur est la référence : `frontendUrl` et `config["issuer"]` publics, un ancien émetteur local enregistré est remplacé par l'émetteur public à l'installation/réparation, et « Brancher les applications » refuse un émetteur local différent quand un domaine public est réglé. Retrait du domaine : l'émetteur public déduit est retiré de `config.json` et les deux variables d'hôte de l'environnement sont vidées. « Brancher les applications » fusionne les URL de retour et origines de déconnexion déjà déclarées (bêta, local, ajoutées) au lieu de les écraser. L'état détecte un compose ou un conteneur Keycloak sans les bons `KC_HOSTNAME` / `KC_HOSTNAME_ADMIN` et demande « Réparer » ; la note affiche l'adresse publique et la console locale (ou signale si l'hôte local n'est pas déduit).
- `fabsuite_ssh_gui.py` : le mode simple (« Préparer la connexion ») choisit l'émetteur résolu par le backend (public quand le domaine est réglé), avec repli sur l'émetteur local seulement s'il n'y a pas d'émetteur réglé ; il n'envoie plus l'émetteur local qui était refusé avec un domaine public.
- `keycloak/docker-compose.keycloak.yml`, `docker-compose.yml` et `COMPOSE_KEYCLOAK_CONTENU` : `KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}`, `KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}` et `KC_PROXY_HEADERS: xforwarded`.
- `web/js/app.js`, `web/index.html` : préremplissage de l'émetteur avec l'émetteur public (`reponse.issuer || reponse.issuer_local`), note mise à jour, interface v2.67.
- `tests/test_keycloak.py` et `tests/test_simple_setup.py` : tests complets OK (dont `url_retour_oidc_publique` sans module `fabsuite_adresses`, l'hôte admin local et son suivi d'IP, le refus de l'émetteur local avec domaine, la migration d'émetteur, la détection conteneur, le retrait du domaine, la conservation des URL bêta par « Brancher les applications » et le choix de l'émetteur public par le mode simple).
- `docs/KEYCLOAK.md` : section « Console locale et hostname public », retour arrière et ligne « Réparer » mises à jour ; résultats réels du 21 décembre ajoutés.

**Vérifié sur `servlefchr` (réel)**
- Réparation via `fabsuite_keycloak.py --base ~/fablab-suite/keycloak --env-file ~/fabsuite-installer/fabsuite-ubuntu.env repair` (sauvegardes dans `~/kc-backup-public`, supprimées après contrôle) : conteneur recréé avec `KC_HOSTNAME=https://keycloak.mawheart.fr`, `KC_HOSTNAME_ADMIN=http://192.168.1.65:8080`, `KC_PROXY_HEADERS=xforwarded` ; `config.json` `issuer` public ; realm `fabsuite` `frontendUrl=https://keycloak.mawheart.fr`.
- Découverte publique : `issuer`, `authorization_endpoint`, `token_endpoint`, `userinfo_endpoint`, `jwks_uri`, `end_session_endpoint` tous sur `https://keycloak.mawheart.fr/realms/fabsuite/...`. Découverte locale : même émetteur public (jetons cohérents). Page de connexion publique (`client_id=fabhome`, PKCE, retour `https://fabhome.mawheart.fr/oidc/callback`) : 200, titre « Se connecter à FabLab Suite », champs utilisateur/mot de passe et formulaire pointant sur `https://keycloak.mawheart.fr`. Capture Playwright : `~/export-pronote/capture-keycloak-login-public.png`.
- Console locale : `http://192.168.1.65:8080/` → `/admin/` → `/admin/master/console/` en 200 ; `/realms/fabsuite/.well-known/openid-configuration` en 200.
- Cinq clients (`fabhome`, `fabtrack`, `pretgo`, `fabboard`, `fabinventory`) : `https://<app>.mawheart.fr/oidc/callback` et `https://<app>.mawheart.fr/` (déconnexion) ajoutés, URL locales et bêta conservées. Les cinq apps publiques `https://<app>.mawheart.fr/` répondent 200 (stables en mode local, non activées SSO).
- Apps bêta : `FABSUITE_OIDC_ISSUER=https://keycloak.mawheart.fr/realms/fabsuite` dans `~/fablab-suite-beta/.env`, seuls les cinq conteneurs bêta recréés ; ports 3101, 5655, 5100, 5680, 5690 en 200 et `/oidc/login` redirige vers `https://keycloak.mawheart.fr/...`. Les cinq conteneurs stables n'ont pas été touchés (mêmes heures de démarrage).

**Non vérifié** : soumission réelle d'un compte sur la page de connexion publique, parcours SSO complet des apps stables (SSO non activé sur le stable, non touché), clic réel dans le GUI du lanceur (le backend et le JS sont couverts par les tests ; la réparation a été lancée avec le même module que le bouton).

**Prochaine action** : fusionner la PR vers `beta`, puis Steven vérifie la page publique depuis un navigateur externe et branche le stable sur l'émetteur public quand il le souhaite (réglage déjà prérempli dans le GUI).

## 2026-12-21 — FabTrack : table de correspondance vers l'Annuaire et écran d'arbitrage (versions apps inchangées)

**Objectif** : construire une table FabTrack → Annuaire FabHome (`referent_id`/`preparateur_id` → `h-XXXX`) sans modifier aucune donnée FabTrack, avec lecture par la table, repli par nom tant que la table n'est pas validée, écran d'arbitrage sans terminal et rapport dépersonnalisé des cas à trancher.

**Fait**
- `Fabtrack/correspondance_annuaire.py` : normalisation des noms (accents, casse, ordre, espaces collés), rapprochement unique par nom complet + rôle compatible, cas ambigus ou incomplets jamais rattachés automatiquement, décisions manuelles, table JSON déterministe sans aucun nom (`schema`, empreintes Annuaire et référentiels, décisions, entrées triées, compteurs, validation), CLI `--fabtrack-db` / `--annuaire-db` ou `--annuaire` (JSON/CSV) vers table + rapport, résolution pour les consommations.
- `Fabtrack/routes/correspondance_annuaire.py` + `Fabtrack/templates/correspondance_annuaire.html` : page administrateur `/correspondance-annuaire` (compteurs rattachées / à vérifier / non rattachées, import JSON ou CSV, choix d'une fiche candidate, recherche par nom sans affichage du nom, décision, régénération, validation/invalidation, téléchargement du rapport) et API associées protégées par `admin_required` + politique d'accès `fabtrack.ref.manage`.
- `Fabtrack/routes/api_consommations.py` : `/api/consommations` et `/api/consommations/<id>` exposent `preparateur_annuaire_id`, `referent_annuaire_id` et `referent_annuaire_ids` sans requête SQL supplémentaire ; lecture fail-open si la table locale est illisible, repli par nom sur le snapshot, puis table seule dès qu'elle est validée. La validation vérifie l'absence de cas à vérifier, la fraîcheur de l'Annuaire et celle des référentiels.
- Tests `Fabtrack/tests/test_correspondance_annuaire.py` : 17 tests (unicité, homonymies, rôles divergents dont préparateur/enseignant et rôle inconnu, noms incomplets, ordre/casse/accents/compact, déterminisme, idempotence, décisions, validation, fraîcheur, repli, table corrompue, multi-référents, CLI sans écriture dans les bases, absence de noms, routes admin/API/CSRF/politique d'accès, consommations).
- Rapport réel produit sur copies SQLite en lecture seule (puis supprimées) : `~/export-pronote/cas-a-trancher.md` (22 cas : 16 homonymies et 6 rôles divergents) et `~/export-pronote/correspondance-annuaire-fabtrack.json` (416 entrées : 324 rattachées, 22 à vérifier, 70 non rattachées ; aucun champ nominatif). Capture visuelle : `~/export-pronote/capture-correspondance-annuaire.png`.
- `Fabtrack/README.md` : section Correspondance Annuaire (écran, fichiers locaux, lecture, CLI). Aucune donnée FabTrack, aucun prêt, aucune mission modifiés ; rien sur `main`.

**Vérifié** : 17 tests ciblés et suite FabTrack complète (285 tests, 6 ignorés) OK dans l'image Docker bêta ; revue de code effectuée et défauts corrigés (rôle préparateur, fail-open, fraîcheur); CLI sur copies live sans écriture dans les bases ; rapport contrôlé sans nom ni champ nominatif ; parcours navigateur Chrome (agent-browser) sur instance temporaire avec données synthétiques : import du snapshot, compteurs, choix d'une fiche et régénération (compteurs mis à jour), bouton Régénérer, capture pleine page.

**Prochaine action** : fusionner la PR vers `beta`, puis Steven ouvre `/correspondance-annuaire` sur la bêta, charge l'Annuaire, tranche les 22 cas de `~/export-pronote/cas-a-trancher.md`, régénère et valide la table.

## 2026-12-21 — Annuaire FabHome : import Pronote avec clé Pronote et date de naissance, essai à blanc (FabHome 1.54.0)

**Objectif** : permettre à l'Annuaire bêta d'importer `annuaire-import.csv` (12 colonnes) sans perdre la clé Pronote, avec migration additive et essai à blanc sur une copie de la base bêta, sans écriture dans la vraie base.

**Fait**
- `FabHome/models.py` (schéma 2026122101) : colonnes `pronote_id` et `date_naissance` dans `annuaire_humains` (création et migration additive `ALTER TABLE` sans perte), index unique partiel `idx_annuaire_humains_pronote_id_unique` sur `pronote_id` non vide.
- `FabHome/annuaire.py` : colonnes facultatives `pronote_id` et `date_naissance` acceptées en plus des 10 colonnes obligatoires ; validation de `date_naissance` au format ISO `AAAA-MM-JJ` et refus des `pronote_id` en double dans le fichier (messages sans recopier les valeurs) ; association par `id` prioritaire puis par `pronote_id` ; conservation de la clé et de la date existantes si le CSV ne les fournit pas ; conflits si clé différente ou déjà portée par une autre fiche ; `acces`, `profil_code` et colonnes Keycloak retirés de la comparaison et de l'UPDATE ; une fiche sans `pronote_id` n'est jamais proposée en départ.
- Écran `/annuaire/import` : colonnes facultatives et règles d'association, de préservation et de blocage affichées.
- Tests `FabHome/tests/test_annuaire.py` : 6 nouveaux tests (import des deux colonnes, date invalide et doublon Pronote dans le fichier, mise à jour par `pronote_id` et second import idempotent, fiche sans `pronote_id` jamais archivée, préservation `acces`/profil/Keycloak, migration d'une base ancienne et index unique partiel) ; test de départ existant adapté. Total 47 tests OK.
- Essai à blanc sur `servlefchr` : copie cohérente en lecture seule de la vraie base bêta, migration et import simulés sur la copie uniquement, puis copie supprimée. Diff chiffré sans aucune donnée nominative dans `~/export-pronote/diff-import.json` : 3029 ajouts (2581 Élève, 292 Enseignant, 156 Personnel), 0 modification, 0 conflit, 0 erreur, 0 départ, 0 doublon ; 42 lignes avec avertissement non bloquant (38 noms en double, 8 courriels partagés). Sur la copie, import simulé : 3029 fiches et 3029 `pronote_id` uniques ; second import identique : 3029 inchangées, 0 ajout. Vraie base bêta intacte (empreintes et schéma identiques, 0 fiche, pas de nouvelles colonnes).

**Vérifié** : 47 tests `test_annuaire.py`, 12 tests `test_pronote_annuaire.py`, `py_compile` et `ruff check` OK ; diff relu sans PII ; vraie base bêta non modifiée après l'essai ; capture Playwright de `/annuaire/import` sur une instance locale temporaire (v1.54.0) : colonnes facultatives et règles visibles, mise en page correcte à 1440 px.

**Prochaine action** : après fusion sur `beta`, déployer la bêta puis valider l'import réel du CSV (ou corriger d'abord les noms en double et courriels partagés signalés dans l'essai à blanc).

## 2026-12-21 — Convertisseur d'exports Pronote vers l'Annuaire (script racine ; versions apps inchangées)

**Objectif** : convertir les exports Pronote du lycée (élèves, professeurs, personnels) au format d'import de l'Annuaire FabHome sur la bêta, sans rien importer ni modifier de base.

**Fait**
- `scripts/pronote_annuaire.py` : convertisseur autonome (stdlib) qui repère les colonnes par leur nom (ordre libre, en-tête sur 1 ou 2 lignes, sous-colonnes `Fonction` / `Libellé` / `Genre`, guillemets Pronote), gère UTF-8 BOM, UTF-8, cp1252, latin-1, UTF-16 et les séparateurs `;`, tabulation, `,`. Sortie 12 colonnes (`id` à `note` + `pronote_id` + `date_naissance` en ISO), `;` en UTF-8 BOM, plus un rapport JSON chiffré sans aucune donnée nominative. Conserve les lignes sans `pronote_id`, vide et compte les classes qui contiennent une date, recopie le libellé de fonction des personnels dans la note, reconnaît les lignes d'élèves ajoutées dans l'export Personnels et les dédoublonne par `pronote_id`.
- `tests/test_pronote_annuaire.py` : 12 tests avec fichiers factices (encodages, séparateurs, en-têtes 1/2 lignes, colonnes réordonnées, classes date, lignes d'élèves dans Personnels, doublons, sans `pronote_id`, absence de donnée dans le rapport, CLI).
- Conversion sur la bêta : `~/export-pronote/annuaire-import.csv` (3029 lignes : 2581 Élève, 292 Enseignant, 156 Personnel) et `~/export-pronote/rapport-annuaire.json` ; exports bruts copiés puis effacés du PC.
- Constats sur les exports : colonnes `Identifiant PRONOTE-ENT` et `Né(e) le` présentes ; 3029 lignes avec identifiant Pronote, 0 sans ; dates de naissance 2575 élèves et 172 enseignants, aucune colonne date pour les personnels ; classes 1810 élèves (73 libellés distincts), 105 classes remplacées par une date vidées, 666 classes vides ; 2424 lignes d'élèves identiques dans l'export Personnels dédoublonnées ; 11 groupes même nom+prénom (6 paires d'élèves, 5 paires Enseignant/Personnel), 0 doublon nom+prénom+date renseignée ; 4 adresses partagées (8 lignes) ; 45 prénoms vides ; 25 noms d'enseignants commençant par `_`.
- Non fait (étape suivante) : `annuaire_humains` n'a pas encore `pronote_id` ni `date_naissance` ; l'import Annuaire actuel refuse ces colonnes, associe par `id` seulement et réécrirait `acces` ; l'Annuaire bêta contient 0 fiche.

**Vérifié** : les 12 tests ciblés passent, `py_compile`, `ruff check` ; rapport et CSV contrôlés sur la bêta (3029 lignes, 12 colonnes, 0 doublon d'identifiant Pronote).

**Prochaine action** : ajouter `pronote_id` et `date_naissance` à `annuaire_humains` et à l'import CSV, puis faire un essai à blanc avant tout import réel.

## 2026-12-21 — Refonte du GUI : 7 vues, mode simple en 3 étapes, bouton unique connexion (interface v2.66 ; versions apps inchangées)

**Objectif** : implémenter dans le vrai lanceur la refonte validée par Steven (PR #462, `docs/REFONTE_GUI_SSO.md`) : mode avancé à 7 vues rangées, mode simple sans jargon avec un seul bouton qui prépare la suite, le service de connexion, les applications et le premier compte.

**Fait**
- Mode avancé : sept vues dans l'ordre **Santé, Installation, Connexion, Sauvegardes, Alertes, Entretien, Journal**. Santé redevient une vue de synthèse (liens `→ Ouvrir …` vers les vues dédiées, sans doublon dans une ligne) et renvoie vers Installation, Sauvegardes, Connexion, Alertes ou Entretien. Canal bêta fusionné dans Installation (onglet **Bêta**), un seul bouton « Installer ou mettre à jour la bêta » (branche `beta` dans l'aide et la confirmation), cartes Phase 1/2 supprimées au profit de la frise 1→8. Une seule action par chose : Domaine public dans Installation, acquittement des alertes dans Alertes, sauvegarde/restauration de la connexion dans Sauvegardes, comptes et postes dans Connexion, entretien/espace/nettoyage/dossiers dans Entretien, terminal complet dans Journal (`🧹 Effacer`, `⚡ Débloquer`). `healthJournalCard` et l'aperçu de journal de Santé sont supprimés.
- Mode simple : trois étapes numérotées, choix « Un compte pour tout le monde (recommandé) » coché par défaut et toujours sélectionnable, sans jargon visible ; récapitulatif `Service de connexion`, `Applications branchées`, `Premier compte` (✓ / ○) ; le bouton unique s'adapte (« Installer et préparer la connexion », « Mettre à jour et préparer la connexion », « Préparer la connexion », « Tout est prêt »).
- Backend : `simple_plan()` expose `keycloak_ready`, `apps_connected`, `first_account_ready`, `keycloak_etat/mode/message`, `connexion_suggeree` (SSO sur serveur neuf), `first_account_username`. `_simple_preparer_connexion()` enchaîne état réel, installation/démarrage/réparation de Keycloak, branchement des cinq applications, redémarrage, puis rend le premier compte ; le mot de passe créé n'est affiché qu'une fois (bloc compte de `afficherSimpleResultat`) et n'est jamais journalisé. En cas d'échec, message simple + action, compte admin local de secours toujours cité. `simple_install_update()` accepte `sso` sans prérequis OIDC préalable.
- Tests et outillage : `tests/test_refonte_gui_sso.py` (7 vues, une seule action par chose, matrice complète des actions, mode simple 3 étapes), adaptations des tests ciblés (`test_simple_setup`, `test_health_center`, `test_simple_repairs`, `test_beta_channel`, `test_interface_ids`, `test_keycloak`, `test_maintenance_panel`, `test_ssh_gui_backup`, `tests/js/health_check.js` et `simple_setup_check.js`). Outils de captures : `tools/gui_capture/capture_refonte_reelle.py` (vrai `web/`, sans maquette) et `capture_refonte_gui.py` complété.
- Checks du commit de boot-garde-fou `c206601` : les quatre checks hors `unittest (racine)` sont verts ; les échecs racine sont corrigés côté tests (schéma de cache 63 dans `test_launcher_cache_refresh`, arguments `-Branch`/`-RawBase` dans `test_launcher_python_command` pour que la copie locale gagne sur `beta`, stubs `_ensure_remote_demarrage_module` dans `test_ssh_gui_backup`, faux `docker` répondant à `info` et `ps` dans `test_suite_backup`).
- Documentation : README racine (section interface v2.66), `docs/KEYCLOAK.md` (mode simple et bouton unique ; carte dans Connexion ; sauvegarde dans Sauvegardes), `docs/captures/refonte-gui/README.md` et captures `docs/captures/refonte-gui/reel/`.

**Vérifié**
- CI de la PR #463 vers `beta` entièrement verte : `unittest (racine)` (les échecs de `c206601` sont corrigés), `unittest FabInventory`, `Cinq scénarios Playwright`, `Script PowerShell (pwsh)`, CodeQL, `Parc 500 PC et budgets`. PR fusionnée dans `beta` au commit `d73eae9` (rien sur `main`).
- Tests ciblés locaux (Windows, `PYTHONUTF8=1 PYTHONPATH=tests`) : 439 tests passés sauf les cas d'environnement connus (`bash` WSL cassé, chemins Windows, tags git locaux absents) ; `node --check web/js/app.js`, `tests/js/simple_setup_check.js`, `tests/js/health_check.js`, `py_compile` et `git diff --check` verts ; générateurs de notes et de changelogs `--check` verts pour les cinq apps (aucune app modifiée).
- Bêta `servlefchr` mise à jour : `fabsuite_beta.sh preflight`, `prepare` (commit `d73eae9e`), `start` ; les cinq ports bêta 3101, 5655, 5100, 5680 et 5690 répondent 200, les conteneurs bêta sont sains. Stable intacte : commit `0cad7f7`, cinq ports 3001, 5555, 5000, 5580 et 5590 en 200, conteneurs stables non recréés ; Keycloak non modifié.
- Captures Playwright du vrai GUI déployé (`capture_refonte_reelle.py --web-dir <copie web de ~/fablab-suite-beta>`) : vérification OK (7 vues, 3 ✓ / 3 ○, liens de Santé, une action par chose) ; captures dans `docs/captures/refonte-gui/reel/`.
- `docs/REFONTE_GUI_SSO.md` : les 36 actions de la matrice sont présentes et couvertes par `test_refonte_gui_sso.py`.

**Non vérifié** : exécution réelle du bouton unique sur `servlefchr` (le parcours est couvert par les tests simulés ; un essai réel modifie Keycloak et redémarre les applications bêta, laissé à Steven), animations, navigation clavier, mobile et modales (non testés).

**Prochaine action** : Steven ouvre le GUI bêta depuis son navigateur, essaie le bouton unique du mode simple et les sept vues, puis signale ce qui bloque.

## 2026-12-21 — Garde-fou des deux moteurs Docker, bêta qui redémarre, contrôle de démarrage (helper v50, cache lanceur 63 ; versions apps inchangées)

**Objectif** : sur `servlefchr`, deux moteurs Docker (apt et snap) pouvaient servir de vieilles images après un redémarrage ; la bêta ne repartait pas seule ; un contrôle devait signaler clairement une ancienne image.

**Fait**
- `fabsuite-ubuntu.sh` (helper v50) et `fabsuite_beta.sh` : avant `install`, `update`, `start` et `restart` (et `install`, `start`, `repair-env` pour la bêta), `nettoyer_homonymes_autres_moteurs` retire des autres sockets les conteneurs homonymes (noms exacts du canal, volumes et données conservés). `check_port_free` et `verifier_ports_beta` refusent un port tenu par un conteneur d'un autre moteur, par un conteneur étranger du bon moteur ou par un autre programme. Ces contrôles se déclenchent automatiquement depuis les boutons du GUI (aucun terminal requis).
- Bêta : les cinq `docker-compose.beta.yml` forcent `restart: always` pour que les cinq conteneurs repartent avec le serveur, comme la stable ; nouvelle action `fabsuite_beta.sh start` (relance sans copie ni build) pour les opérations et les tests.
- `fabsuite_demarrage.py` (module autonome + CLI) : vérifie pour stable et bêta que chaque port est tenu par le bon moteur/conteneur, que chaque app répond (`/api/fabsuite/manifest` et `/api/fabsuite/health`) et que la version servie correspond à `APP_VERSION` du code installé. Messages français simples, dont « Une ancienne image a pris la place de … » avec versions servie/attendue et moteur fautif ; code 0 si tout est vert, 1 sinon.
- Centre de santé : contrôle « Démarrage (ports, moteur, versions) » ajouté (`fabsuite_health.py::_check_demarrage`), alimenté par `fabsuite_demarrage.py` lancé en lecture seule via SSH (`fabsuite_ssh_gui.py::_health_demarrage`) ; boutons « Installer la suite » et « Audit serveur ». Le module est envoyé par `_ensure_remote_helper_ready` et ajouté aux fichiers installateur + cache lanceur (`run_fabsuite_ssh.ps1`, schéma 63).
- Tests : `tests/test_demarrage.py` (18 tests) et mise à jour des tests de santé, de cache lanceur et de canal bêta.

**Vérifié**
- `tests/test_demarrage.py` : 18 OK ; `test_health_center` OK hors test shell préexistant WSL sans distribution ; `ruff check` OK ; `bash -n` sur les deux scripts OK ; `test_launcher_cache_modules` et `test_launcher_cache_refresh` OK.
- Sur `servlefchr` : commit `39a5532` déployé dans `~/fablab-suite-beta`, helper v50 + `fabsuite_demarrage.py` copiés dans `~/fabsuite-installer`, bêta relancée par `fabsuite_beta.sh start` (cinq conteneurs recréés, `restart=always`, tous `healthy`). Vérification `fabsuite_demarrage.py` (texte et JSON, code 0) : stable FabHome 1.45.5, Fabtrack 2.30.0, PretGo 1.38.5, FabBoard 3.30.0, FabInventory 2.23.5 sur 3001/5555/5000/5580/5590 ; bêta FabHome 1.53.0, Fabtrack 2.33.0, PretGo 1.40.0, FabBoard 3.43.0, FabInventory 2.25.0 sur 3101/5655/5100/5680/5690 ; toutes sur `unix:///run/snap.docker/docker.sock`. Stable intacte (`unless-stopped`, `healthy`) ; aucun ancien conteneur de la suite sur le moteur apt. `https://beta.mawheart.fr/` et `https://fabhome.mawheart.fr/` en 200.
- Sur `servlefchr`, test fonctionnel avec faux `docker` et sockets UNIX temporaires : la bêta retire `fabhome-beta` de l'autre moteur puis démarre ; un conteneur `intrus` sur le port 5100 est refusé (code 2) ; le helper stable refuse de démarrer FabHome quand `intrus` tient 13001 et retire les doublons de l'autre moteur.

**Limites**
- Le redémarrage réel de `servlefchr` (reboot) n'a pas pu être déclenché via SSH : `systemctl reboot` répond « Interactive authentication required ». `restart: always` est posé et vérifié sur les cinq conteneurs bêta, le test après reboot reste à faire par Steven.
- Les tests racine qui lancent `bash` sous Windows échouent ici (relais WSL sans distribution), limite d'environnement déjà connue ; les tests fonctionnels POSIX ci-dessus ont été joués sur `servlefchr`.

**Prochaine action** : Steven lance `sudo reboot` sur `servlefchr`, puis vérifie avec `python3 ~/fabsuite-installer/fabsuite_demarrage.py --env-file ~/fabsuite-installer/fabsuite-ubuntu.env --beta-env-file ~/fablab-suite-beta/.env` que les cinq apps stable et les cinq apps bêta répondent avec la bonne version.

## 2026-12-20 — Finitions SSO : Console Keycloak admin, retour après déconnexion, Keycloak en français (FabHome 1.53.0, FabTrack 2.33.0, PretGo 1.40.0, FabBoard 3.43.0, FabInventory 2.25.0 ; interface et helper inchangés)

**Objectif** : trois finitions demandées par Steven après l'essai de la console Keycloak, sur `beta` uniquement : raccourci admin vers la console dans FabHome, retour automatique dans l'application après déconnexion, et Keycloak en français par défaut.

**Fait**
- Console Keycloak : `FabHome/keycloak_comptes.py::url_console(config=None)` déduit l'adresse de `FABSUITE_OIDC_ISSUER` en priorité (base avant `/realms/`), sinon de l'issuer ou de l'URL externe de `keycloak/config.json`. Bouton « Console Keycloak » dans l'en-tête du lanceur (`lz-kc-console`) et de l'Annuaire (`ann-kc-console`), accent `#75c4ed`, ouvert dans un nouvel onglet, rendu uniquement si la session est admin et qu'une URL est connue ; absent pour les autres et en mode local.
- Déconnexion : le socle commun `fabsuite_core/oidc_routes.py` mémorise l'`id_token` au callback et expose `url_deconnexion_fournisseur(config, id_token=None)` avec `id_token_hint` et `post_logout_redirect_uri` (origine de l'application déduite de `redirect_url`). Le middleware `after_request` et la sortie JSON de `auth.py::_sso_logout_url` utilisent cette URL ; les cinq copies `fabsuite_core` restent identiques et le SHA256 du contrat `OIDC_ROUTES_SHA256` est mis à jour.
- Keycloak : `fabsuite_keycloak.py` règle le realm `fabsuite` avec `internationalizationEnabled=true`, `supportedLocales=["fr"]` et `defaultLocale="fr"` ; les cinq clients déclarent leurs origines de retour après déconnexion (`post.logout.redirect.uris`, séparateur `##`) dans `_preparer` et `reconcilier`. La réparation et la réinstallation conservent aussi les origines déjà présentes dans les `redirect_uris` / `post_logout_redirect_uris` déclarées (PR #461), pour ne pas perdre les ports bêta quand l'environnement lu est celui de la stable.
- Versions et documentation : FabHome 1.53.0, FabTrack 2.33.0, PretGo 1.40.0, FabBoard 3.43.0, FabInventory 2.25.0 ; notes de version et changelogs générés, anciennes URLs préservées ; `docs/KEYCLOAK.md` et READMEs mis à jour.
- PR #460 fusionnée dans `beta` (`a015e621`, commit `e3aad6d`) et PR #461 fusionnée (`6f25c54`, commit `6dc8bda`). Bêta `servlefchr` mise à jour au commit `6f25c54`, `keycloak-repair` relancé avec le module corrigé.

**Vérifié**
- Tests ciblés : `tests/test_keycloak.py` 82 OK, contrat `fabsuite_core` 26 OK, `test_oidc` 53 OK, tests OIDC des cinq apps OK (FabHome 22, FabTrack 22, PretGo 22, FabBoard OK, FabInventory 19), tests FabHome `test_oidc_sso` + `test_keycloak_comptes` + `test_launcher` 119 OK ; `py_compile`, `node --check`, `git diff --check`, `changelog_gen --check` et `release_notes_gen --check` OK. Les 8 checks GitHub sont verts sur #460 et #461. Échec local préexistant de `tests.test_release_versions` / `release_publish.py --check` faute de tags locaux 1.52.0/2.32.0/1.39.0/3.42.0/2.24.0, exclu de la CI normale.
- API Admin Keycloak après réparation : `i18n: True ['fr'] fr` ; chaque client contient les origines bêta `http://192.168.1.65:<port>/` (3101, 5655, 5100, 5680, 5690) en plus des origines stables.
- Essai réel bêta avec compte jetable supprimé ensuite : pages de connexion et de déconnexion Keycloak en français (`lang=fr`), connexion SSO sur les cinq apps, bouton « Console Keycloak » sur le lanceur et l'Annuaire pour l'admin puis absent après déconnexion, déconnexion HTML et JSON retournant automatiquement sur chaque application (`id_token_hint` + `post_logout_redirect_uri`). Mode secours vérifié avec Keycloak arrêté et session admin active : formulaire local et bandeau « mode secours », déconnexion locale, puis Keycloak redémarré et compte jetable supprimé (0 compte restant).
- Captures Playwright Chromium headless contre la bêta réelle (compte jetable supprimé après) : page de connexion Keycloak en français, lanceur FabHome admin avec bouton « Console Keycloak » (lien `http://192.168.1.65:8080`), Annuaire admin avec le même bouton. Les captures ont été ouvertes et contrôlées.
- Cinq apps bêta HTTP 200 sur 3101/5655/5100/5680/5690, Keycloak HTTP 200, cinq apps stables HTTP 200 sur 3001/5555/5000/5580/5590 ; stable non modifiée.

**Limites**
- Les captures sont des rendus Chromium headless ; aucun clic dans le navigateur de Steven, aucune capture mobile ni mode sombre, et la page de déconnexion Keycloak n'a pas été capturée (textes et `lang=fr` vérifiés par requêtes).
- Le cas d'un utilisateur non admin a été couvert par les tests et par l'absence du bouton après fermeture de session, pas par une capture visuelle dédiée.
- La bascule future vers une URL publique de Keycloak n'a pas été testée en réel ; elle est couverte par le calcul depuis l'issuer et les tests.

**Prochaine action** : Steven ouvre la bêta dans son navigateur pour valider visuellement le bouton « Console Keycloak » et la page de connexion française, puis confirme que le retour automatique après déconnexion lui convient.

## 2026-12-20 — Annuaire FabHome : comptes Keycloak rattachés en lecture seule (FabHome 1.52.0, interface 2.65 et helper v49 inchangés)

**Objectif** : étape 4 du chantier SSO sur `beta` uniquement : rattacher les profils et droits de l'Annuaire FabHome aux comptes Keycloak, en lecture seule, sans toucher aux quatre autres apps ni à `/app/comptoir`.

**Fait**
- `FabHome/keycloak_comptes.py` : lecture seule de la liste des comptes par l'API Admin Keycloak avec le compte de service `console_admin` de `keycloak/config.json` monté en lecture seule dans `/keycloak` (copie mémoire par l'entrypoint), cache 15 s, timeout 3 s, pagination, mode simulé `FABSUITE_KEYCLOAK_COMPTES_MODE=simule` (JSON, fichier ou comptes de démo). Aucune création, modification ou suppression de compte depuis FabHome ; seuls `sub`, `username`, nom, courriel et état activé sont conservés, aucun secret n'est affiché ni journalisé.
- Schéma FabHome 2026122003 : colonnes `annuaire_humains.keycloak_sub` (index unique partiel sur les valeurs non vides) et `keycloak_username`, migration idempotente dans la chaîne existante.
- Annuaire : champ « Compte Keycloak » par personne avec recherche, rattacher/détacher, fiche avec profil et droits détaillés, avertissement visible quand un compte Keycloak n'est rattaché à personne, personnes extérieures sans compte toujours listées. Si Keycloak ne répond pas, l'écran reste lisible, les rattachements enregistrés s'affichent et l'édition est désactivée avec explication ; les POST sont refusés.
- SSO FabHome : rattachement de la fiche uniquement par `keycloak_sub`, jamais par courriel ; `oidc_annuaire_rattache` et `oidc_profil` vides pour un compte non rattaché, avec bandeau d'avertissement. Les profils et cases de droits restent dans `annuaire_profils_autorisations`, `annuaire_profils_droits` et `profil_code`.
- Composes racine et FabHome, `entrypoint.sh`, `.env.example`, `fabsuite-ubuntu.env.example`, README, `docs/KEYCLOAK.md`, `docs/IDENTITY.md` ; version FabHome 1.52.0 et notes/changelog générés (79 entrées conservées).
- PR #457 fusionnée (`0140376`) ; la première installation bêta a échoué sur l'ordre `chmod`/`chown` du point d'entrée (pas de `CAP_FOWNER`), corrigé par la PR #458 fusionnée (`bf4f564`).
- Bêta `servlefchr` : `FABSUITE_KEYCLOAK_DIR=/home/steven/fablab-suite/keycloak` ajouté au `.env`, `prepare` puis `install` au commit `bf4f564` ; stable `~/fablab-suite` non modifiée. Interface et helper inchangés.

**Vérifié**
- Tests ciblés FabHome (`test_keycloak_comptes`, `test_annuaire`, `test_oidc_sso`) : 72 tests OK. Suite FabHome complète : 416 tests, 7 échecs environnementaux préexistant hors diff sous Windows (`psutil` absent, socket agent Unix, détection port occupé). `py_compile`, `node --check`, `git diff --check`, `changelog_gen --check`, `release_notes_gen --check` OK. Contrat `fabsuite_core` non modifié ; l'échec local de hash SHA256 vient des fins de ligne CRLF du checkout Windows (les cinq copies sont identiques).
- Les 8 checks GitHub sont verts sur les PR #457 et #458.
- Bêta : cinq apps et agent sains, `http://127.0.0.1` 3101/5655/5100/5680/5690 en HTTP 200 ; stable toujours saine. Captures Chromium headless locales de la liste et de la fiche en mode simulé et Keycloak injoignable : champ de recherche, comptes liés/non liés, avertissement sans personne, profil et droits, champs désactivés et message lisible quand Keycloak est arrêté.
- Essai réel bêta avec un compte Keycloak et une personne `h-0001` jetables : connexion SSO non rattachée avec avertissement, création de la personne, rattachement par l'écran, profil `Lecteur` et droits lus sur la fiche et l'API, seconde connexion SSO confirmée rattachée par `sub` dans l'audit, détachement (profil conservé, avertissement revenu), puis suppression des deux éléments et contrôle d'absence (API 404, base 0 personne, compte Keycloak HTTP 404). Aucun secret affiché.

**Limites**
- Les captures sont des rendus Chromium headless locaux ; aucun clic dans un vrai navigateur n'a été fait pour les écrans de l'étape 4. L'essai réel bêta a utilisé des requêtes HTTP et SSO réelles contre FabHome et Keycloak, pas une navigation cliquée.
- La personne jetable a été supprimée directement en base bêta (l'Annuaire ne propose pas de suppression de fiche), après détachement.
- FabTrack, PretGo, le compte `admin` partagé et la bascule vers l'URL publique n'ont pas été retestés dans ce tour.

**Prochaine action** : Steven ouvre `/annuaire` et une fiche sur la bêta dans son navigateur pour valider visuellement le champ « Compte Keycloak », puis rattache ses comptes réels ; il peut aussi faire tourner le mot de passe de la console Keycloak par prudence (voir compte rendu).

## 2026-12-20 — FabBoard et FabInventory sur Keycloak via le socle OIDC commun (interface 2.65, helper v49)

**Objectif** : terminer l'étape 3b du chantier SSO en branchant FabBoard et FabInventory sur le même socle Keycloak/OIDC que FabHome, FabTrack et PretGo, sur `beta` uniquement.

**Fait**
- Socle `fabsuite_core/oidc_routes.py` : endpoints de connexion et de déconnexion paramétrables (`login_endpoint` / `logout_endpoint`, défauts inchangés `fabsuite_admin.login` / `fabsuite_admin.logout`), recopié à l'identique dans les cinq copies `fabsuite_core` (contrat SHA256 vert).
- FabBoard 3.42.0 : `routes/oidc.py` devient une enveloppe du socle commun (PKCE S256, `state`, `nonce`, session, déconnexion fournisseur, bandeau et connexion locale de secours) ; tout compte valide du realm ouvre la session, sans groupe ni rôle dans Keycloak. Aucune colonne d'auteur n'est inventée pour FabBoard.
- FabInventory 2.24.0 : `oidc_routes.py` devient une enveloppe du socle commun avec les routes historiques `admin_login` / `admin_logout` ; la session reçoit `auth_epoch` et `last_activity`, l'audit `login_sso` est journalisé après ouverture de session, et les traces existantes (`created_by` / `created_by_identifiant`, journal d'audit) lisent l'auteur OIDC via `auteur_courant()`.
- Helper et GUI : `fabsuite_keycloak.py` gère les cinq applications (`APPS_BRANCHES`, préfixes `FABBOARD_*` et `FABINVENTORY_*`, secrets par client) ; `fabsuite_health.OIDC_REQUIRED` demande les seize valeurs des cinq apps ; le bouton « Brancher les applications » branche les cinq apps en local et FabHome seul en mode Keycloak externe ; le formulaire de santé affiche les cinq apps sans jamais réafficher un secret. Interface v2.65, helper `2026-12-20-keycloak-v49`.
- Composes et exemples d'environnement : fallbacks `${FABBOARD_OIDC_CLIENT_SECRET:-${FABSUITE_OIDC_CLIENT_SECRET:-}}` et `${FABINVENTORY_OIDC_CLIENT_SECRET:-${FABSUITE_OIDC_CLIENT_SECRET:-}}`, variables OIDC FabInventory ajoutées aux composes racine et autonome.
- Documentation : `docs/KEYCLOAK.md`, `README.md`, `INSTALL_UBUNTU.md`, `FabHome/README.md`, `FabBoard/README.md`, `FabInventory/FabInventory/README.md` ; notes et changelogs FabBoard / FabInventory générés.
- PR #454 fusionnée dans `beta` ; PR #455 ajoute `requests` à l'image FabInventory (le socle OIDC commun l'utilise pour l'échange de code et les jetons), avec un test des cinq requirements.
- Déploiement bêta sur `servlefchr` (`~/fablab-suite-beta`, commit `2b8ff89`) et branchement serveur des cinq applications sur le Keycloak partagé (`~/fablab-suite/keycloak`), secrets écrits uniquement dans le `.env` bêta. Aucun changement de `~/fablab-suite` (hors arrêt bref du conteneur Keycloak partagé pour l'essai du mode secours).

**Vérifié**
- FabBoard : 490 tests OK ; FabInventory : 55 modules de tests OK ; racine : `test_keycloak` (79 tests), `test_security_common`, contrat `fabsuite_core` (26 tests avec verrou SHA256 `oidc_routes.py`), tests OIDC/identité/session (197 tests), `test_requirements_consistency` (5 tests), `test_pretgo_token`, contrôles de notes et changelogs, `py_compile`, `node --check`, `git diff --check`. Les échecs locaux restants de `test_beta_channel` / `test_health_center` / `test_simple_setup` viennent de `bash` indisponible sous Windows (WSL), pas du diff. Les 8 checks GitHub sont verts sur les PR #454 et #455.
- Essai OIDC réel sur la bêta : compte jetable du realm `fabsuite` connecté sur FabBoard (port 5680) et FabInventory (port 5690), redirection `/admin/login` → `/oidc/login`, callback Keycloak, session ouverte (`/parametres` et `/admin/`), déconnexion vers Keycloak, audit FabInventory `login_sso` vérifié (`username="Test Beta454"`, `identifiant=sub`), puis compte supprimé et contrôlé absent. Le premier essai a révélé `requests` absent de l'image FabInventory, corrigé par la PR #455.
- Essai réel du mode secours sur les deux apps bêta pendant un arrêt bref du Keycloak partagé : HTTP 200, bandeau « Mode secours » et formulaire local présents ; Keycloak redémarré, retour automatique en mode SSO confirmé. Captures Chromium headless des écrans SSO (page Keycloak) et secours des deux apps.

**Limites**
- L'essai réel n'a pas retesté FabHome, FabTrack et PretGo, ni le rattachement de la fiche de l'Annuaire, l'attribution des étapes/prêts/checklists, le compte `admin` partagé ou la bascule vers l'URL publique de Keycloak ; ces points restent à vérifier sur la machine.
- Les captures sont des rendus Chromium headless ; aucun clic navigateur interactif n'a été fait au-delà des parcours HTTP réels décrits ci-dessus.

## 2026-12-20 — Comptes Keycloak clairs dans le GUI (interface 2.62, helper v46)

**Objectif** : après « Réparer » puis « Démarrer » sur `servlefchr`, la console s'ouvrait sur `http://192.168.1.65:8080` mais Steven ne pouvait pas s'y connecter : le GUI n'affichait que le mot de passe du compte partagé `admin` (realm `fabsuite`), alors que la console `master` demande le compte technique `kcadmin`, dont le mot de passe n'était que dans `~/fablab-suite/keycloak/config.json` sur le serveur.

**Trouvé**
- Lecture seule de `servlefchr` : `config.json` contient `console_admin.username=kcadmin` avec un mot de passe ; la connexion au realm `master` avec `kcadmin` et `console_admin.password` rend un jeton (HTTP 200). `admin` est refusé sur `master` (HTTP 401) : c'est le compte du realm `fabsuite`, pas de la console. Aucune modification du serveur, aucun secret affiché.

**Fait**
- `fabsuite_keycloak.py` : `etat()` expose `console_username`, `console_password_configure` et `shared_username` (jamais le mot de passe). Nouvelle action `console-password` (`mot_de_passe_console`) : lit `console_admin` dans `config.json` et le rend au GUI à la demande ; nouvelle action `console-reset-password` (`reinitialiser_mot_de_passe_console`) : change le mot de passe de `kcadmin` dans le realm `master` via l'API Admin (`/admin/realms/master/users/<id>/reset-password`), met à jour `config.json` et l'environnement, puis le rend une fois. Le realm `fabsuite`, les cinq clients, leurs secrets et le compte partagé `admin` ne changent pas. Les réponses portent `password_target` (`shared` ou `console`).
- `fabsuite-ubuntu.sh` (helper v46) et `fabsuite_ssh_gui.py` : nouvelles actions `keycloak-console-password` et `keycloak-console-reset-password`, délais, libellés et messages ; aucun mot de passe journalisé (`log_output=False`).
- GUI `web/index.html`, `web/js/app.js`, `web/css/app.css` : libellés sans ambiguïté « Console d'administration Keycloak : kcadmin » + « Adresse de la console », et « Compte partagé des applications : admin ». Nouveau bloc console avec « Afficher le mot de passe de la console » (bascule Afficher/Masquer), « Copier » (presse-papiers avec repli sur la sélection) et « Réinitialiser le mot de passe de la console » (confirmation, affichage une seule fois dans le bloc console, pas dans le bloc du compte partagé). Le bloc partagé précise qu'il ne sert pas à la console. Interface v2.62 (20/12/2026), schéma du cache inchangé (62).
- Documentation : `docs/KEYCLOAK.md` (section « Comptes : console d'administration et compte partagé », tableau, commandes, limites) et `README.md` (entrée v2.62). La lecture de `config.json` au terminal n'est plus nécessaire.
- Tests `tests/test_keycloak.py` : état avec comptes sans mot de passe, lecture du mot de passe console, refus en mode externe, réinitialisation console sans toucher au realm ni aux clients ni au compte partagé, CLI `console-password`, backend sans journalisation, carte et JS. Fixtures v2.62 et helper v46 ajustées.

**Vérifié**
- `tests/test_keycloak.py` complet, tests ciblés canaux/interface et sauvegarde, `py_compile`, `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`, ruff, `git diff --check` ; à confirmer après exécution.

**Limites**
- La réinitialisation du mot de passe de la console via l'API Admin et l'affichage/copie dans le GUI n'ont pas été exécutés contre un vrai conteneur Keycloak ni cliqués dans le GUI réel ; seuls la connexion `kcadmin`/`admin` en lecture seule sur `servlefchr` et les tests simulés ont tourné. Après fusion, Steven doit relancer le GUI bêta (helper v46), ouvrir la carte Keycloak, cliquer sur « Afficher le mot de passe de la console » ou « Copier », puis ouvrir `http://192.168.1.65:8080` et se connecter avec `kcadmin`.

## 2026-12-20 — Console Keycloak accessible sans DNS public (interface 2.61)

**Objectif** : après l'installation de Keycloak sur `servlefchr`, la console affichée par le GUI (`http://192.168.1.65:8080`) redirigeait vers `https://keycloak.mawheart.fr`, introuvable car les DNS `*.mawheart.fr` étaient retirés. Le domaine réglé (`FABSUITE_DOMAINE=mawheart.fr`) fixait `KEYCLOAK_HOSTNAME=https://keycloak.mawheart.fr`, donc `KC_HOSTNAME` global dans le compose Keycloak : la console et la connexion admin suivaient ce nom public, sans DNS ni reverse proxy.

**Trouvé**
- Lecture seule de `servlefchr` : `~/fabsuite-installer/fabsuite-ubuntu.env` contient `FABSUITE_DOMAINE='mawheart.fr'`, `KEYCLOAK_PORT=8080` et `KEYCLOAK_HOSTNAME=https://keycloak.mawheart.fr` ; `~/fablab-suite/keycloak/docker-compose.keycloak.yml` contient encore `KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}` ; `curl http://127.0.0.1:8080/` répond `302 Location: https://keycloak.mawheart.fr/admin/` et la découverte OIDC du realm `fabsuite` annonce l'issuer `https://keycloak.mawheart.fr/realms/fabsuite`. Aucune modification n'a été faite sur le serveur.
- Avec Keycloak 26.0, `KC_HOSTNAME` global fixe aussi la découverte OIDC et la connexion de la console (le realm `master` utilise l'URL frontend). `KC_HOSTNAME_ADMIN` seul ne suffit donc pas : la page de connexion admin utilise encore l'URL frontend publique.

**Fait**
- `fabsuite_keycloak.py` et `keycloak/docker-compose.keycloak.yml` (ainsi que le compose racine) : suppression du `KC_HOSTNAME` global. Keycloak reste en `start-dev --hostname-strict=false` et résout la console et la connexion admin sur l'adresse demandée par le navigateur (IP LAN ou nom local), sans DNS public. Nouvelle vérification `compose_keycloak_a_jour` : un compose qui contient encore `KC_HOSTNAME:` est jugé obsolète et reposé avant toute action.
- Le realm `fabsuite` reçoit désormais `attributes.frontendUrl=https://keycloak.<domaine>` via l'API Admin quand `FABSUITE_DOMAINE` est réglé (et l'attribut est retiré sans domaine). L'issuer `https://keycloak.mawheart.fr/realms/fabsuite` et les URL de retour HTTPS `https://<app>.<domaine>/oidc/callback` sont conservés ; les URL locales restent aussi enregistrées. `KEYCLOAK_HOSTNAME` reste dans l'environnement comme base publique du realm, mais n'est plus imposé à tout Keycloak.
- État et GUI : `etat()` renvoie `hostname_public`, `issuer`, `console_note` et `config_a_reappliquer` (vrai si le compose ou le conteneur Keycloak lui-même porte encore un `KC_HOSTNAME` non vide). La carte affiche une note claire dans les deux cas (domaine réglé : console locale, émetteur OIDC et URL de retour conservés ; sans domaine : adresse locale) et demande de cliquer sur « Réparer » si l'ancien compose est encore en place. Le bouton « Réparer » réapplique le compose, recrée le conteneur (`up -d`), réécrit l'environnement et met à jour le realm sans changer les mots de passe. `keycloak_state()` continue d'afficher l'adresse locale `http://<hôte>:<port>` de la connexion GUI.
- Tests `tests/test_keycloak.py` : compose sans `KC_HOSTNAME` global, compose obsolète reposé, `frontendUrl` avec domaine, absence de `frontendUrl` sans domaine, retrait de `frontendUrl` sur un realm existant, issuer et URL de retour HTTPS conservés, réparation d'une installation cassée, détection d'un ancien `KC_HOSTNAME` dans le conteneur, note et champs d'état, note affichée par le JS, backend. Interface `web/index.html` : v2.60 → v2.61 (20/12/2026), schéma du cache inchangé (62), helper inchangé (v45).

**Vérifié**
- `tests/test_keycloak.py` : 57 tests OK ; `py_compile`, `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`, ruff. Aucun test réel contre un conteneur Keycloak 26.0 ni aucune modification du serveur `servlefchr`.

**Limites**
- Le comportement réel de Keycloak 26.0 avec `attributes.frontendUrl` et sans `KC_HOSTNAME` global n'a pas été exécuté ici (pas de machine Docker disponible) ; il s'appuie sur le code source Keycloak 26.0. Après fusion, Steven doit mettre à jour le GUI puis cliquer sur « Réparer » dans la carte Keycloak pour appliquer la correction sur `servlefchr`.

## 2026-12-20 — Raccourci Bureau : lanceur sans BOM et erreur lisible (interface 2.60)

**Objectif** : le clic sur le raccourci Bureau affichait une erreur rouge qui disparaissait aussitôt, juste après la fusion de la PR #448 (interface 2.59, cache 62, helper v45). Le lanceur venait d'ajouter `keycloak/docker-compose.keycloak.yml` dans les fichiers du cache ; l'hypothèse d'un chemin en sous-dossier était à vérifier.

**Trouvé**
- En reproduisant la commande exacte du raccourci (`[scriptblock]::Create((Invoke-RestMethod '.../beta/run_fabsuite_ssh.ps1')) -Branch beta -Update`) depuis ce poste Windows, l'erreur réelle est une erreur d'analyse PowerShell : `[string]$RepoOwner = ... L'expression d'affectation n'est pas valide`, lignes 2 à 4 du bloc `param`. Le fichier `run_fabsuite_ssh.ps1` sur `beta` commençait par un BOM UTF-8 (`EF BB BF`) ; `Invoke-RestMethod` le conserve dans la chaîne et `[scriptblock]::Create` ne reconnaît plus `param(`. Le même fichier sur `main` n'a pas de BOM.
- Le téléchargement du fichier dans un sous-dossier du cache (`keycloak/docker-compose.keycloak.yml`), l'empreinte et le manifeste fonctionnent : une fois le script exécuté sans BOM, le cache passe en schéma 62, interface v2.59, 30 fichiers, et `keycloak/docker-compose.keycloak.yml` est bien présent. Le sous-dossier n'était pas la cause de l'erreur rouge.
- La fenêtre du raccourci se ferme dès que le script échoue : le message rouge n'avait pas le temps d'être lu.

**Fait**
- `run_fabsuite_ssh.ps1` : BOM UTF-8 retiré (le fichier reste en ASCII pur ; `bêta` est construit avec `[char]0xEA` pour un affichage correct sous Windows PowerShell 5.1 sans BOM). Gestionnaire d'erreur `Show-ErreurLanceur` et `trap` : affiche `[ERREUR] <message>` en rouge puis attend « Appuie sur Entrée pour fermer » quand la sortie n'est pas redirigée ; les tests et appels automatiques ne sont jamais bloqués. Un code retour non nul de Python au lancement du GUI affiche le même message lisible avant de quitter avec ce code.
- Tests `tests/test_launcher_cache_refresh.py` : fichier de sous-dossier effectivement téléchargé et déclaré dans le manifeste ; lancement fidèle du raccourci via `[scriptblock]::Create((Invoke-RestMethod ...))` ; message clair sans pause si le fichier du sous-dossier est absent ; code retour Python non nul (42) affiché par `[ERREUR]` sans pause en sortie redirigée ; contrôle que le lanceur n'a ni BOM ni caractère non ASCII. Exécutés ici sous Windows PowerShell 5.1 réel (11 tests OK) et sous `pwsh` en CI.
- Interface `web/index.html` : v2.59 → v2.60 (20/12/2026). Schéma du cache inchangé (62), helper inchangé (v45), aucune des cinq applications modifiée, `main` non touchée.

**Vérifié**
- Reproduction de l'erreur exacte avant correction ; après correction, `run_fabsuite_ssh.ps1 -Branch beta -Update -RefreshOnly` remplit le cache réel en schéma 62 / v2.59 (puis v2.60 après fusion) avec le fichier `keycloak/docker-compose.keycloak.yml` ; tests sous Windows PowerShell 5.1 : `test_launcher_cache_refresh` 11 OK, `test_launcher_canal` + `test_launcher_cache_modules` 34 OK (1 ignoré), `test_simple_setup -k MiseEnRoute` 65 OK ; ruff et `py_compile`.

**Limites**
- La pause interactive n'a pas été vue dans une vraie fenêtre de raccourci : elle est testée par le code et par la sortie redirigée qui, elle, ne bloque pas. Le lancement réel du raccourci après fusion reste à confirmer par Steven.

## 2026-12-20 — Keycloak s'installe depuis son propre compose (interface 2.59)

**Objectif** : le clic « Installer » de la carte Keycloak échouait sur le serveur avec « no such service: keycloak-db ». La carte lançait `docker compose ... up keycloak keycloak-db` dans le dossier de la suite installée, dont le `docker-compose.yml` stable ne contient pas ces services (ajoutés seulement sur la bêta). Le module était bien copié, mais le fichier Docker de la cible ne connaissait pas ces services.

**Fait**
- Nouveau fichier `keycloak/docker-compose.keycloak.yml` : compose autonome de Keycloak et PostgreSQL (projet distinct `fabsuite-keycloak` pour ne jamais viser les conteneurs des cinq applications, services `keycloak` et `keycloak-db`, conteneurs `fabsuite-keycloak-db` et `fabsuite-keycloak`, réseau `fabsuite` externe, volumes `keycloak_db` et `keycloak_data` par défaut, surchargeables par `KEYCLOAK_DB_VOLUME`/`KEYCLOAK_DATA_VOLUME`). Ajouté à `$requiredFiles` de `run_fabsuite_ssh.ps1` (cache schéma 62) et constant `COMPOSE_KEYCLOAK_CONTENU` dans `fabsuite_keycloak.py`.
- `fabsuite_keycloak.py` : utilise toujours son propre fichier `keycloak/docker-compose.keycloak.yml`, jamais le `docker-compose.yml` de la suite. Avant chaque commande Docker, `assurer_compose_keycloak` vérifie la présence des services `keycloak` et `keycloak-db` et repose le fichier s'il manque ou est incomplet (`compose_placed` et message clair dans le GUI). Erreur « no such service » traduite en phrase claire, code 1 conservé ; pose impossible ou réseau/Docker impossible code 2. Le réseau `fabsuite` est créé s'il manque pour toutes les commandes compose. Le projet `fabsuite-keycloak` n'utilise jamais `--remove-orphans`. Si d'anciens conteneurs Keycloak d'un autre projet compose existent, le module lit leurs volumes réels, les inscrit dans `keycloak/.env` (`KEYCLOAK_DB_VOLUME`, `KEYCLOAK_DATA_VOLUME`), retire les anciens conteneurs sans toucher aux volumes puis recrée sur ces volumes ; reprise au démarrage, à la réparation, à la mise à jour, à la sauvegarde, à la restauration et à l'arrêt.
- `fabsuite_ssh_gui.py` : envoie `fabsuite_keycloak.py` et `keycloak/docker-compose.keycloak.yml` sur le serveur avec la même action ; interface v2.59 (20/12/2026), `CACHE_SCHEMA_LANCEUR=62`.
- `fabsuite-ubuntu.sh` (v45) : le helper préfère le module `fabsuite_keycloak.py` envoyé par le GUI dans son dossier (`SCRIPT_DIR`), sinon la copie du dépôt installé. L'export de sauvegarde (`run_keycloak_backup_export`) transmet le même `--env-file` que `run_keycloak`, et le module fusionne `--env-file`, `keycloak/.env` et le `.env` de l'installation pour retrouver volumes et secrets.
- Tests : `tests/test_keycloak.py` complété (cible stable sans services Keycloak, cible bêta avec, compose propre présent/incomplet/manquant, réseau créé, message clair sans « no such service » brut, code 1 et code 2, reprise d'anciens conteneurs sans toucher aux volumes, upload module + compose par le GUI, compose du dépôt identique à la constante, helper préfère le module envoyé). Schémas 62 et interface 2.59 mis à jour dans les tests du lanceur et de mise en route.
- README racine, `docs/KEYCLOAK.md` et ce journal à jour. Aucune des cinq applications ne change de version ; pas de tag GUI.

**Vérifié**
- `test_keycloak` (45 tests), `test_launcher_canal` + `test_launcher_cache_modules` (34 tests, 1 ignoré), `test_simple_setup -k MiseEnRoute` (65 tests), ruff, `py_compile`, `node --check`.

**Limites**
- Aucun essai contre un vrai Docker ni contre le serveur : l'installation réelle sur la cible stable, la création des conteneurs sur les volumes `keycloak_db`/`keycloak_data`, la console et le mot de passe affiché une seule fois restent à confirmer par Steven.

**Prochaine action** : Steven relance le GUI (interface v2.59), ouvre la carte « Connexion (Keycloak) » et clique « Installer ». Il garde le mot de passe `admin` affiché une seule fois, puis ouvre la console sur http://192.168.1.65:8080.

## 2026-12-20 — Raccourci Bureau et cache du lanceur suivent le canal installé (interface 2.58)

**Objectif** : le raccourci du Bureau de FabLab Suite a encore lancé un vieux GUI sans la carte Keycloak. Il pointait vers le script de `main`, et la version d'interface v2.57, identique sur les deux branches, laissait l'ancien cache gagner. Corriger la cause dans le dépôt, pas seulement sur le PC.

**Fait**
- `fabsuite_ssh_gui.py` : le raccourci créé lance le helper du canal installé (`beta` si la bêta est installée, `main` sinon), avec `-Branch beta` pour la bêta. Lecture du `.lnk` par Windows (`_lire_raccourci_windows`) et analyse pure (`analyser_raccourci_lanceur`) : mauvais canal, autre dossier, ancien script local, dossier de travail ancien ou absence de `-Update` sont détectés et expliqués.
- Vérification au démarrage `launcher_channel_status` : raccourci du Bureau, cache local (`analyser_cache_lanceur`, schéma et fichiers de base contrôlés) et helper du serveur sont comparés au canal installé ; le helper attendu est celui du canal (cache sain ou dépôt du canal sur le serveur), pas celui du vieux GUI ouvert. Bandeau visible en mode simple et en mode avancé, avec boutons « Réparer le raccourci », « Réparer le cache » (`repair_launcher_cache`, sans terminal) et « Mettre à jour le helper » (`repair_launcher_helper`). Sans serveur ni réseau, la vérification reste locale et le GUI démarre.
- `run_fabsuite_ssh.ps1` : manifeste du cache avec canal, version et empreinte SHA-256 de `web/index.html` ; comparaison version et empreinte avec le bon canal à chaque lancement (`-Update` ou cache daté) ; rafraîchissement si elles diffèrent ; mode `-RefreshOnly` pour la réparation sans terminal ; `-RawBase` pour les tests locaux. Le choix local/cache compare d'abord le canal : un même numéro sur `main` et `beta` ne masque plus l'autre canal.
- Interface `web/` : version affichée avec le canal (`Interface 2.58 utilisée · bêta`), badge latéral, bandeau de vérification dans les deux modes, bouton « Réparer le raccourci » quand le raccourci existe mais ne suit pas le canal.
- Tests : `tests/test_launcher_canal.py` (22 tests : analyse et création du raccourci, vieux dossier, réparation du cache et du helper, vérification sans serveur), `tests/test_launcher_cache_refresh.py` (serveur HTTP local sous pwsh : premier téléchargement, cache à jour, même version avec empreinte différente, nouvelle version, bascule de canal, hors-ligne), tests JS de mise en route complétés, comparaison inter-canaux du lanceur ajoutée à `tests/test_launcher_gui_version.py`, tests de version et schéma mis à jour (61, v2.58).
- Version interface `v2.57 → v2.58` (20/12/2026) ; cache du lanceur `60 → 61`. Aucune des cinq applications ne change de version. Pas de tag GUI (pas de `release-notes.json` pour le lanceur). README racine et ce journal à jour.

**Vérifié**
- `test_launcher_canal` (19 tests), `test_simple_setup` (-k MiseEnRoute, 65 tests), tests JS de mise en route et de persistance, ruff et compilation Python/JS.
- Exécution réelle de `run_fabsuite_ssh.ps1` sous Windows PowerShell 5.1 contre un serveur HTTP local : téléchargement initial, cache à jour, même version avec empreinte différente, nouvelle version, bascule main → bêta, vérification distante impossible avec cache conservé, choix de la copie locale bêta devant un cache stable au même numéro.

**Limites**
- Pas de validation sur un vrai poste Windows avec le raccourci du Bureau recréé ni avec la fenêtre Eel ouverte : la lecture COM du `.lnk` et les boutons de réparation passent par des doubles et la CI Linux. Steven doit vérifier son raccourci sur son PC.
- Les tests pwsh du rafraîchissement (`test_launcher_cache_refresh`) sont ignorés sur un poste sans `pwsh` ; la CI Linux les exécute.

**Prochaine action** : Steven relance le GUI, vérifie que le raccourci du Bureau lance la bêta (bandeau vert ou aucune alerte) et que la carte « Connexion (Keycloak) » apparaît en mode avancé.

## 2026-12-20 — L'Annuaire : accès, types, année automatique et gabarit CSV (FabHome 1.47.0)

**Objectif** : retours de Steven sur l'Annuaire de la bêta FabHome 1.46.0 : carte d'accès visible admin, types Responsable et Préparateur, année scolaire automatique avec dates réglables et rappel de rentrée, gabarit CSV dynamique.

**Fait**
- Carte « Annuaire » sur l'accueil FabHome pour les admins, avec le même composant que les cartes d'apps (`_tool_card.html`) : icône, forme, accent et version FabHome ; lien interne, pas d'onglet d'app séparé. Rien pour les visiteurs.
- Types par défaut : `responsable` (Responsable) et `preparateur` (Préparateur) ajoutés aux quatre existants. Migration idempotente dans `models.init_db` : seuls les codes manquants sont ajoutés, sans modifier les libellés renommés ni dupliquer un libellé déjà présent sous un autre code. Anciens noms CSV `parent` et `fabmanager` résolus vers `responsable` et `preparateur` seulement si aucun type ne porte déjà ce code ou ce libellé ; les fiches existantes gardent leur `type_code`.
- Année scolaire (`/annuaire/annee`) : date de début récurrente réglable (1er septembre par défaut), date de fin calculée (veille de la date l'année suivante, 31 août par défaut). Le changement d'année est automatique à cette date, sans bouton « Passer à » ; corriger la date fonctionne dans les deux sens et conserve l'historique des classes. Aucune fiche n'est archivée automatiquement : un formulaire séparé permet de cocher et valider l'archivage. Rappel de rentrée discret et non bloquant sur les écrans de l'Annuaire, masquable pour l'année active et réaffiché à la nouvelle année. Schéma FabHome `2026122001`.
- Import CSV : route `GET /annuaire/import/gabarit` et bouton « Télécharger le gabarit CSV ». Le gabarit suit les types configurés (en-tête complet, un exemple par type, y compris Responsable et Préparateur, classe seulement pour élève). Réimporté tel quel, il passe l'essai à blanc sans blocage. Anciens noms signalés sur l'écran d'import.
- Tests : `FabHome/tests/test_annuaire.py` et `test_launcher.py` (carte admin) complétés.
- Version FabHome `1.47.0`, notes, changelog et README à jour.

**Vérifié**
- Tests Annuaire + politique d'accès verts, tests lanceur verts, contrats racine 25 verts, ruff OK, CI de la PR à confirmer avant fusion.
- Captures Playwright avant/après sur serveurs locaux temporaires.

**Limites**
- Les autres applications ne lisent toujours pas l'Annuaire ; `acces` ne donne aucun droit réel.
- Vérification sur la bêta déployée `servlefchr:3101` à faire par Steven après reconstruction.

---

## 2026-12-19 — L'Annuaire dans FabHome (FabHome 1.46.0)

**Objectif** : créer dans FabHome le répertoire de référence des humains de la FabLab Suite, avec import CSV sécurisé, types éditables, année scolaire et historique des classes, sans toucher aux autres applications.

**Fait**
- Tables `annuaire_types`, `annuaire_humains`, `annuaire_annees`, `annuaire_historique_classes`, `annuaire_meta` dans la base FabHome (schéma `2026121901`). Identifiants `h-0001`... jamais réutilisés ; aucun humain supprimé (archive seulement).
- Module `FabHome/annuaire.py` : CRUD, types à code stable et libellé modifiable, année scolaire active, historique par année, import CSV (séparateur `;` ou `,`, essai à blanc sans écriture, rapport ligne par ligne, validation, conflits, départs en archive, blocages d'en-tête et de ligne, courriel vide/partagé accepté, nom en double signalé). Contrat de lecture `get_humains_for_apps()` et `GET /api/annuaire/humains`.
- Écrans admin `/annuaire` (recherche et filtres type/classe/statut), fiche détail, ajout/modification, `/annuaire/types`, `/annuaire/annee`, `/annuaire/import`, style encre `#292d30` et accent `#75c4ed`. Note visible : `acces` ne donne encore aucun droit dans les autres apps.
- Routes d'écriture mappées dans la politique d'accès existante FabHome ; lien « Annuaire » ajouté au mode édition du lanceur.
- Tests `FabHome/tests/test_annuaire.py` (22 tests) ; version FabHome `1.46.0`, notes et changelog à jour. Aucune autre app modifiée.
- Revue de code : correction du double comptage des avertissements de nom/courriel en double, ajout du bouton « Ajouter les types manquants » sur l'import (l'exemple CSV se débloque sans écrire de fiches), message des conflits non appliqués, isolation de `models.DB_PATH` dans les tests.

**Vérifié**
- `tests.test_annuaire` (22 tests) et `tests.test_access_policy` verts, dans les deux ordres. Contrats racine `contract_*.py` : 25 tests verts. Suite FabHome : 386 tests, 7 échecs liés à l'environnement local Windows (`psutil` absent, agent de mot de passe/socket, détection de port) hors fichiers modifiés.

**Limites**
- Rendu visuel contrôlé par captures sur serveur local temporaire ; non vérifié sur la bêta déployée tant que la PR n'est pas fusionnée et reconstruite.
- Les autres apps ne lisent pas encore l'Annuaire ; `acces` reste déclaratif.

**Prochaine action** : Steven ouvre `/annuaire` sur la bêta, ajoute les types `parent` et `partage` si besoin, puis teste l'import du CSV exemple en essai à blanc avant validation.

---

## 2026-12-18 — FabBoard : jeton CSRF autonome sur une page restée ouverte

**Objectif** : corriger l'écran TV FabBoard du lycée qui affiche « HTTP 403 error jeton CSRF manquant ou invalide » sur tous les widgets après expiration de la session pendant que la page reste ouverte.

**Diagnostic**
- La page `/` gardait le jeton de la session chargée au départ ; cookie de session expiré ou secret changé : la session est vide, le jeton de la page ne correspond plus et tous les POST `/api/widgets/*/render` prennent 403.
- Même symptôme sur `/slides` et les autres écritures (jeton périmé), sur la page de connexion et sur le mot de passe/déverrouillage (formulaire expiré). Le bug voisin FabTrack après connexion admin reste couvert par `7678033`.
- `main` n'avait aucun correctif pour ce cas.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : `GET /admin/csrf-token` rend un jeton lié à la session (JSON, `Cache-Control: no-store`), autorisé même quand le changement de mot de passe est requis.
- `_CSRF_SCRIPT` : sur un 403 « Jeton CSRF manquant ou invalide », demande un jeton frais, met à jour le jeton de la page puis rejoue la requête une seule fois ; les appels parallèles partagent une seule demande ; un corps non rejouable, un autre 403 ou un 401 ne sont pas rejoués.
- `_CSRF_FORM_SCRIPT` ajouté aux pages de connexion, de mot de passe et de déverrouillage : jeton frais demandé avant l'envoi, sans rechargement ; verrou anti double clic, délai maximal de 5 s et repli sur l'envoi normal avec l'ancien jeton si la demande échoue.
- FabBoard `3.30.0` : notes de version, changelog `FabBoard/README.md`, tableau des versions du `README.md` racine. Aucune autre application ne change de version.
- Tests : `tests/test_security_common.py` (jeton frais après expiration, pages de connexion), `FabBoard/tests/test_csrf_autonome.py` (serveur, widgets, `/slides`, connexion), `FabBoard/tests/test_csrf_autonome_js.py` + `FabBoard/tests/js/csrf_autonome_check.js` (reprise, parallélisme, anti-boucle, formulaires). Revue de code passée en revue, double soumission corrigée.

**Vérifié**
- FabBoard : 420 tests OK ; racine ciblés (`test_security_common`, `test_session_partagee`, `test_auth_sessions`, `test_profile`) : 101 OK ; contrat FabSuite : 25 OK ; FabTrack reconnexion CSRF : 3 OK.
- Navigateur réel sur serveur FabBoard local : après invalidation de la session, un rendu de widget reçoit 403, la page appelle `GET /admin/csrf-token` puis rejoue le POST en 200, jeton de la page mis à jour, aucun rechargement (marqueur conservé) ; connexion depuis une page devenue périmée : jeton frais puis POST 302 vers `/admin/password`.

**Limites**
- Pas de test sur le déploiement réel du lycée (3.27.0) ni derrière proxy/TLS ; l'interface ne change pas, pas de capture avant/après ; `/slides` est couvert côté serveur et sous Node, pas par un scénario navigateur dédié.

**Prochaine action** : déployer FabBoard 3.30.0 sur le serveur du lycée, puis vérifier l'écran mural après une expiration de session.

## 2026-12-18 — Raccourci Bureau : dossier Bureau réel via Windows (interface 2.57)

**Objectif** : fiabiliser `_dossier_bureau()` après le signalement de Steven : le raccourci semblait absent du Bureau.

**Diagnostic sur le poste (lecture seule)**
- Cache du lanceur en schéma 58, GUI avec l'icône embarquée, `%LOCALAPPDATA%\FabLabSuite\fabsuite.ico` présent (25 006 octets, SHA-256 attendu).
- Bureau Windows réel : `C:\Users\StevenFABLAB\Desktop` (identique dans `[Environment]::GetFolderPath('Desktop')` et le registre `User Shell Folders`).
- Le raccourci existait déjà à `C:\Users\StevenFABLAB\Desktop\FabLab Suite.lnk` (modifié le 18/12/2026 à 10:35:55), avec `IconLocation` pointant sur `%LOCALAPPDATA%\FabLabSuite\fabsuite.ico,0`. Le dossier OneDrive ne contient pas de Bureau.
- Cause probable de l'absence perçue : affichage non rafraîchi côté Explorer ; `HideIcons` vaut 0 et le raccourci n'est pas caché.

**Fait**
- `fabsuite_ssh_gui.py` : `_dossier_bureau()` demande d'abord le dossier Bureau réel à Windows via `SHGetKnownFolderPath` (`FOLDERID_Desktop`), puis garde le repli `%OneDrive%\Desktop`, `%OneDrive%\Bureau`, `%USERPROFILE%\Desktop`, `%USERPROFILE%\Bureau`.
- Le bouton du centre de contrôle appelle bien `create_desktop_shortcut` et affiche l'erreur renvoyée ; aucun échec silencieux côté GUI.
- Tests `test_ssh_key_install.py` : priorité au dossier connu de Windows, repli si Windows ne répond pas, repli `Bureau` français, dossier Windows réel.
- Version interface `v2.56 → v2.57` (18/12/2026) ; cache du lanceur `58 → 59`. Aucune des cinq applications ne change de version.

**Vérifié**
- Tests ciblés sous Windows et vérification réelle : `_dossier_bureau()` rend `C:\Users\StevenFABLAB\Desktop`, identique à `[Environment]::GetFolderPath('Desktop')`.

**Limites**
- Le diagnostic n'a pas modifié le Bureau de Steven ; le rafraîchissement de l'affichage (F5 / redémarrer Explorer) reste à faire par lui.

**Prochaine action** : rafraîchir le Bureau Windows (F5 ou clic droit > Actualiser) et vérifier la présence de « FabLab Suite.lnk » avec la nouvelle icône.

## 2026-12-18 — Raccourci Bureau : icône FabLab Suite personnalisée (interface 2.56)

**Objectif** : remplacer l'icône PowerShell du raccourci « FabLab Suite.lnk » créé par le lanceur graphique par une icône FabLab Suite, sans dépendre du dépôt ni du réseau.

**Fait**
- `fabsuite_ssh_gui.py` embarque le `.ico` multi-tailles (16, 24, 32, 48, 64, 128, 256 px) en base64 ; aucune ressource externe n'est nécessaire dans le cache du lanceur.
- `create_desktop_shortcut` écrit l'icône dans `%LOCALAPPDATA%\FabLabSuite\fabsuite.ico` si elle manque ou diffère, puis le script du raccourci pointe `IconLocation` dessus (`<chemin>,0`). Si l'écriture échoue, le raccourci est quand même posé avec le repli `powershell.exe,0`, sans message d'erreur.
- Le chemin de l'icône ne dépend pas du dossier Bureau (y compris Bureau OneDrive) ; le raccourci existant est mis à jour comme avant.
- Tests `test_ssh_key_install.py` : validité du `.ico` embarqué (signature, 7 tailles, empreinte SHA-256), chemin d'icône dans le script, écriture/réécriture du `.ico`, repli PowerShell, dossier local `LOCALAPPDATA`.
- Version interface `v2.55 → v2.56` (18/12/2026) ; cache du lanceur `57 → 58`. Aucune des cinq applications ne change de version. Pas de tag GUI (pas de `release-notes.json` pour le lanceur).

**Vérifié**
- Tests ciblés (`test_ssh_key_install`, `test_launcher_cache_modules`, `test_beta_channel`, `test_simple_setup`), contrôle PowerShell et Windows réel dans un dossier temporaire (`.ico` lisible, `.lnk` avec `IconLocation` pointant sur l'icône).

**Limites**
- Le rendu visuel de l'icône sur le Bureau de Steven n'est pas contrôlé : le test réel crée le raccourci dans un dossier temporaire.

**Prochaine action** : recréer le raccourci depuis le centre de contrôle sur le poste Windows de Steven pour afficher la nouvelle icône.

## 2026-12-17 — Échelle d'affichage fine des widgets FabBoard

**Objectif** : donner à Steven un contrôle plus fin que la liste fixe 1× / 1,25× / 1,5× / 2× / 2,5× / 3× / 4× pour ajuster les widgets sur sa disposition TV actuelle.

**Fait**
- FabBoard 3.29.0 : le réglage « Échelle d'affichage (TV) » devient un curseur de 0,50× à 4× par pas de 0,05× avec boutons − / + et valeur lisible en français (« 1,10× »).
- Le rendu TV applique la valeur fine via `--ws` en style inline et garde la classe `widget-scale-*` qui déclenche les règles de tailles de `dashboard.css` (y compris `cqw`, thèmes clair/sombre et anciennes classes fixes). Défaut 1× inchangé.
- L'aperçu de l'éditeur `/slides` reflète l'échelle et affiche un badge ; la valeur est normalisée côté client (`normaliserEchelle` dans `utils.js`) et côté serveur (`normaliser_echelle` dans `routes/api_slides.py`) : 0,5 à 4, nombre fini, valeur invalide retombée sur 1, anciennes valeurs conservées.
- Tests de régression (`tests/test_echelle_widgets.py`, `tests/js/echelle_widget_check.js`) et captures Playwright avant/après à 1×, 1,10× et 1,25× dans `tools/bug_hunter/captures/2026-12-17-echelle-fine-widgets/`.

**Vérifié**
- Suite FabBoard complète (410 tests OK), `node --check`, `git diff --check`, contrôles notes/changelog/version.
- Captures relues : 1× identique avant/après, 1,10× sans effet avant (ancienne liste fixe) et actif après (Timer 96 → 105,6 px, Texte libre 48 → 52,8 px), 1,25× identique avant/après ; modale avant = menu déroulant, après = curseur « 1,10× » et bouton + → « 1,15× ».

**Limites**
- Pas d'écran TV physique ni de vrais serveurs : banc local avec Horloge, Timer et Texte libre ; autres widgets non recapturés un par un ; thème clair non recapturé ; bouton « Appliquer » non cliqué dans le navigateur (enregistrement couvert par les tests API) ; aucun déploiement.

**Prochaine action** : mettre à jour la stable au lycée, puis régler l'échelle d'un widget dans Slides (curseur ou − / +) et contrôler le rendu sur l'écran TV.

## 2026-12-17 — Widget Missions : mission de service épinglée dans le filtre « externes »

**Objectif** : corriger le signalement de Steven : une mission rattachée à un service et épinglée n'apparaissait pas dans le widget Missions réglé sur « Uniquement avec service externe » (`filtre_dependances: externes`), alors qu'elle apparaissait en « Toutes les missions ».

**Cause**
- La rotation des bandeaux chauds introduite en 3.28.0 était globale à tout le widget : en mode `externes`, chaque groupe de service a son propre bandeau `.missions-chaudes`, mais le minuteur ne laissait qu'un seul `.mission-chaud-banniere.est-active` tous les 9 s. Les bandeaux des autres services passaient en `display: none` ; leurs missions chaudes, absentes du tableau par conception, disparaissaient totalement (et le compteur affichait `2 / 3` au lieu de `2 / 2`).

**Fait**
- FabBoard 3.28.1 : `configurerBanniere()` fait tourner chaque conteneur `.missions-chaudes` indépendamment et met à jour son propre compteur ; une mission épinglée d'un service reste visible quand un autre service tourne, et la pause sur slide fixe est conservée.
- Détection de service rendue tolérante (`service_id`, `depend_service_externe` booléen/chaîne, `service_nom`, objet `service` imbriqué) sans changer les filtres ni les réglages existants.
- Tests de régression dans `tests/js/missions_widget_check.js` (DOM minimal + minuteur simulé) et `tests/test_missions_widget_dependances.py` : mission de service épinglée visible dans la bannière chaude avec son épingle en `externes`, absente en `sans_externe`, mission sans service à l'inverse, rotation par groupe et pause sur slide fixe.
- Captures Playwright avant/après des trois modes avec une mission de service épinglée et mesures dans `tools/bug_hunter/captures/2026-12-17-missions-filtre-service/`.

**Vérifié**
- Suite FabBoard complète (395 tests OK), `node --check`, `git diff --check`, contrôles notes/changelog ; le test de rotation échoue bien sur l'ancien template (Rectorat masqué, compteur `2 / 3`).
- Captures avant/après relues : avant, le groupe Rectorat est vide après 9 s ; après, « Courrier Rectorat épinglé » reste visible avec son épingle et le compteur CMIL passe à `2 / 2`.

**Limites**
- Pas de serveur FabTrack réel ni d'écran TV physique : données fixture et rendu du template réel dans Chromium ; modale `/slides` non cliquée ; thème clair non recapturé (CSS inchangé) ; aucun déploiement.

**Prochaine action** : mettre à jour la stable au lycée depuis le GUI, puis contrôler le widget Missions en mode « Uniquement avec service externe » avec une mission épinglée.

## 2026-12-17 — Widgets FabBoard : Horloge, Timer, Missions et défilement TV

**Objectif** : appliquer les propositions d'amélioration restantes de l'audit des widgets FabBoard 3.27.0 (Horloge, Timer, Missions, listes TV) sans toucher aux autres apps ni réactiver PrêtGo.

**Fait**
- FabBoard 3.28.0 — Horloge : date sobre « jeudi 17 décembre » en minuscules sans année, option date masquée sans trou (`.horloge-top` retiré), heure serveur unique `getServerNow()` attendue avant le premier affichage (`startClockTimer()` asynchrone), format 12 h avec période AM/PM discrète et casse identique.
- Timer : affichage compact automatique débrayable (`affichage_compact`) — jours + heures au-delà de 24 h, heures + minutes entre 1 h et 24 h, minutes + secondes sous 1 h — chiffres agrandis, échéance « Terminé depuis … » ou message `message_fin` à la place des zéros, même heure serveur que l'Horloge.
- Missions : bannière chaude unique colorée par service avec « En retard X j » et auteur (rotation des missions chaudes toutes les 9 s, pause hors rotation auto), réglage `nombre_chaudes` 1 à 3 conservé, filtre par service en pastilles défilantes avec compteurs, filtre externe/groupement et thème clair/sombre conservés.
- Listes TV : helper partagé `static/js/auto_scroll.js` (pagination douce toutes les 9 s, pause sur slide fixe/écran de pause, page conservée au rafraîchissement sans changement) intégré à Activités, Consommations, Stats, Imprimantes, Missions, Dépendances et Menus PrêtGo ; zones qui débordaient déjà en 3.27.0 vérifiées.
- PrêtGo toujours masqué par défaut (17 widgets sans le drapeau) ; tests adaptés/ajoutés (`test_propositions_widgets.py`, pilotes Node Timer/auto-scroll/Missions) ; captures Playwright avant/après et mesures dans `tools/bug_hunter/captures/2026-12-17-propositions-widgets/`.

**Vérifié**
- Suite FabBoard complète (389 tests OK), `node --check` sur les JS, contrôles de notes/changelog et captures avant/après (Horloge, Timer, Missions, listes, PrêtGo) : dates/casses, unités compactes, expiration, bannière unique et rotation, pastilles, défilement/pause, thèmes clair/sombre.

**Limites**
- Données réelles et vrais serveurs non testés (fixtures, faux FabTrack et API PrêtGo simulée) ; modale `/slides` non cliquée ; aucun déploiement. PrêtGo n'est vérifié visuellement qu'avec le drapeau de test et une route simulée, jamais exposé par défaut.

**Prochaine action** : mettre à jour la stable au lycée depuis le GUI, puis contrôler FabBoard 3.28.0 (Horloge, Timer, Missions et défilement des listes).

## 2026-12-17 — Widgets FabBoard : thème clair/sombre pour tous, correctifs de l'audit

**Objectif** : corriger les problèmes relevés par l'audit des widgets FabBoard 3.26.0 (décisions de Steven du 17/12 : thème Clair/Sombre pour tous les widgets, PrêtGo toujours masqué par défaut).

**Fait**
- FabBoard 3.27.0 : tous les widgets proposent `Affichage` (Sombre par défaut / Clair) via `widgets-theme.css` et les jetons `--fs-w-*` ; surcharges claires pour chaque widget (fonds, textes, tableaux, jauges, puces, états), PrêtGo inclus.
- Dépassements de seuil : `depassements` exposé dans `/api/dashboard/data`, config `source_id`/`max_items`/`theme`, ligne type/date/projet repliée.
- Missions en tuile étroite : cartes chaudes sur une colonne et tableau en liste à deux lignes sans débordement ; mots longs (`overflow-wrap: anywhere`) dans Missions et Dépendances ; texte libre ajusté ; compteurs plafonnés en `cqw` ; machines et imprimantes en grille 2 colonnes compacte.
- Météo : °F effectif, `source_id` OpenWeatherMap, description en casse de phrase, icône brouillard 🌫️ ; page web replacée sous le bandeau ; Timer : intervalle coupé au démontage, `timer-expired` retiré, date validée sans `NaN` ; image/GIF locaux cassés avec états propres ; accents corrigés ; `filtre_urgence` retiré.
- Sources : plus de repli sur `store.data` ni sur une autre source quand `source_id` est défini ; états « Source indisponible » et « Fabtrack non connecté » ; imprimantes Repetier/PrusaLink normalisées, `afficher_inactives`, choix PrusaLink ; menus PrêtGo sans en-têtes tronqués ni plats coupés.
- Tests ciblés (`tests/test_correctifs_widgets.py`, test source inconnue), guideline `docs/STYLE-FABSUITE.md` §11, captures avant/après et mesures dans `tools/bug_hunter/captures/2026-12-17-correctifs-widgets/`.

**Vérifié**
- Suite FabBoard complète (367 tests OK) et `node --check` sur `slides.js`/`dashboard.js`.
- Captures Playwright aux 4 résolutions en sombre et clair : 236 captures après + mesures (API, thèmes, débordements, bannière/iframe, intervalle Timer, grilles machines/imprimantes, PrêtGo masqué par défaut).

**Limites**
- Données réelles et vrais serveurs FabTrack/Repetier/PrusaLink/PrêtGo/météo non testés (fixtures et faux serveurs locaux) ; modale `/slides` non cliquée ; média Vidéo réel absent (`ffmpeg` absent). Aucun déploiement serveur.

**Prochaine action** : mettre à jour la stable au lycée depuis le GUI, puis contrôler FabBoard 3.27.0 et le thème clair des widgets.

## 2026-12-17 — Widget Missions (avatar, retour à la ligne, filtre externe) et Horloge/Timer adaptatifs

**Objectif** : adapter le widget Missions et les widgets Horloge/Timer de FabBoard à partir du retour de Steven sur la stable 3.25.0.

**Fait**
- FabBoard 3.26.0 : colonne Dernière étape avec photo ronde du préparateur (repli initiales + couleur, nom complet retiré, infobulle), retour à la ligne automatique dans le tableau et carte chaude sur 3 lignes au plus ; `sync_worker.py` expose `source_url` pour résoudre les chemins d'images FabTrack.
- Widget Missions : réglage `filtre_dependances` (Toutes / Uniquement avec service externe / Masquer celles avec service externe), groupement par service en mode « uniquement » avec pastille de service, missions chaudes et tableau conservés ; ancienne clé `afficher_dependances` lue en repli.
- Horloge et Timer : conteneurs de requête (`container-type: size`, unités `cqw`/`cqh`), grille 2 × 2 du Timer sous 330 px, masquage progressif du badge, de la puce et de la date dans les tuiles basses ; plus de débordement à la taille minimale x1.
- Tests JS/Python, guideline `docs/STYLE-FABSUITE.md` §11, captures Playwright avant/après et note de captures `tools/bug_hunter/captures/2026-12-17-widgets-missions-horloge-timer/`.

**Vérifié**
- Tests FabBoard ciblés puis suite complète, tests racine, `ruff`, contrôles locaux des notes/changelogs et CI de la PR vers `main`.
- Captures Playwright : photos chargées, 0 nom d'auteur, textes sur plusieurs lignes, 3 groupes de services, aucun débordement Horloge/Timer après (5 avant à 1920 × 1080).

**Limites**
- Aucun déploiement serveur ; Horloge et Timer gardent leur fond sombre d'origine, sans réglage Clair/Sombre.

**Prochaine action** : mettre à jour la stable au lycée depuis le GUI, puis contrôler FabBoard 3.26.0 et le widget Missions.

## 2026-12-17 — Livraison stable : missions chaudes épinglées, widget Missions et socle d'accès

**Objectif** : livrer en stable la bêta validée (PR #411, #412, #414) : missions épinglées, widget Missions en disposition G avec thème Clair/Sombre, correctifs CSRF et déverrouillage admin.

**Fait**
- Fabtrack 2.30.0 : colonne `epingle` (migration idempotente), API et bascule accessible dans la vue Missions et la fenêtre de détail.
- FabBoard 3.25.0 : widget Missions en disposition G (bandeau de 1 à 3 missions chaudes et tableau compact) et réglage Clair/Sombre par widget (défaut Sombre), jetons dans `static/css/widgets-theme.css`, guideline `docs/STYLE-FABSUITE.md` §11.
- Socle d'accès commun (FabHome 1.45.5, PretGo 1.38.5, FabInventory 2.23.5) : plus de faux refus CSRF après connexion sur un brouillon restauré ; déverrouillage admin de 30 minutes porté par le cookie commun et rejeu des requêtes sans nouveau dialogue ; migration 19 `auth_epoch_changed_at` côté FabInventory.
- Notes de version, changelogs README et tableau des versions du README racine synchronisés.

**Vérifié**
- Contrôles locaux (notes en attente, changelogs, tests racine ciblés) et CI de la PR `beta` → `main` ; tags `<app>-vX.Y.Z` et releases GitHub publiés par `Auto release`, sans tag rétroactif.

**Limites**
- Aucun déploiement serveur : la stable du lycée se met à jour depuis le GUI.

**Prochaine action** : mettre à jour la stable au lycée depuis le GUI, puis contrôler les cinq versions affichées.

## 2026-12-16 — Slides FabBoard : plus de redemande du mot de passe admin à chaque modification

**Objectif** : une fois l'admin déverrouillé pour les réglages, enchaîner ajout, édition, réordonnancement et suppression de slides sans redemander le mot de passe à chaque changement, jusqu'à la fin de la fenêtre de 30 min ; les autres actions protégées et l'accès non déverrouillé restent inchangés.

**Cause**
- Le déverrouillage admin (`admin_unlocked_at`) ne vivait que dans la session locale de chaque app. Avec `FABSUITE_SESSION_SECRET`, la session locale est reconstruite depuis le cookie commun signé quand elle est perdue ou sur une autre app ; `_sync_shared_admin` y remettait l'heure de connexion comme heure de déverrouillage. Passé 30 min depuis le login, chaque écriture redemandait donc le mot de passe, et une confirmation sur une app n'ouvrait pas la fenêtre sur les autres.
- Côté navigateur, `acces.js` ne répondait qu'à la requête rejetée en cours : les autres requêtes parallèles déjà parties en 403 (par ex. les PUT en série de `saveParametres()`) rouvraient le dialogue en file après une confirmation pourtant réussie.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : le cookie commun signé porte le champ `a` (heure du dernier déverrouillage admin) ; `_sync_shared_admin` reprend la plus récente entre la session locale et le cookie ; borne toujours `deverrouillage_admin_valide()` (30 min, non rallongée).
- `fabsuite_core/static/acces.js` (cinq copies identiques) : après une confirmation réussie, la file de requêtes en attente rejoue sans redemander le mot de passe et les requêtes rejetées dans les 5 s qui suivent (403 sans jeton) sont retentées une fois sans jeton ; le jeton de préflight n'est ajouté que s'il existe ; téléchargements rejoués dans la même fenêtre.
- Restent protégés comme avant : accès anonyme/non déverrouillé, actions sensibles (suppression de toutes les slides, démo), exports, saisie du mot de passe PretGo pour la liste rouge (`nouveau_pret.html`) et confirmation volontaire ; le dialogue revient dès que la fenêtre de 30 min est expirée.
- Tests : `tests/test_session_partagee.py` (cookie `a`, session locale reconstruite, expiration 31 min), `FabBoard/tests/test_access_policy.py` (`test_admin_deverrouille_enchaine_les_modifications_de_slides`), scénario Playwright `test_reglages_et_demande_de_mot_de_passe_fabboard` étendu (édition, création, suppression enchaînées sans dialogue ; 2 PUT simultanés après expiration → 1 seule confirmation, `[200, 200]`) et captures `docs/captures/acces-admin/14-...` et `15-...`.

**Limites**
- Serveur bêta (`servlefchr`) et serveur du lycée non touchés ; la bêta doit être reconstruite depuis le GUI pour prendre le correctif. Si la demande venait de la bêta non reconstruite après PR #404, la mise à jour reste nécessaire.
- Tests exécutés sous Windows uniquement ; les autres apps ne sont couvertes que par le socle commun et le scénario Playwright `test_acces_admin`.

**Vérifié**
- `tests/contract_fabsuite.py` (25 OK), `tests/test_session_partagee.py` (31 OK), `tests/test_auth_sessions.py` (36 OK), FabBoard `test_access_policy` (6 OK), `node --check` sur les cinq `acces.js`, `git diff --check`.
- Playwright `tests/e2e/test_acces_admin.py` : 6 tests OK, captures 14 et 15 relues.
- PR #412 vers `beta` (commit 1ef81ba).

## 2026-12-16 — Brouillon FabTrack restauré : validation CSRF après connexion

**Objectif** : corriger le refus « Jeton CSRF manquant ou invalide » après connexion admin sur une mission saisie en visiteur, sans désactiver ni affaiblir la protection CSRF, dans les cinq applications.

**Cause**
- Socle `fabsuite_core/auth.py` commun aux cinq apps : avec `FABSUITE_SESSION_SECRET`, une application ouverte dont la version n'était pas dans le cookie commun (`v`) supprimait ce cookie et vidait la session locale (`_drop`), y compris `_csrf_token`. La requête d'enregistrement suivante était alors refusée en 403 CSRF au lieu de demander la connexion (401 / redirection). Depuis le reset `reset-suite-admin`, les cinq apps ont `session_version > 0` : une simple visite sur une autre app du même canal (FabHome, notifications, `/api/status`…) déclenchait le défaut.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : `_drop` conserve `_csrf_token` dans la session vidée (401 / redirection vers `/admin/login?next=...`, mauvais jeton toujours refusé 403) ; `AdminAuth.credential_changed_at()` lit `password_changed_at` (microsecondes, UTC) ; `init_shared_admin_session(..., changed_at_getter=...)` ; une app absente de `v` et déjà réinitialisée est liée si le cookie a été émis après son dernier changement de mot de passe, sinon refus comme avant ; les gardes ne font rien sans secret et lisent le magasin de l'app à chaque requête.
- FabInventory : `auth_epoch_changed_at` dans `app_meta` (écrit par `_bump_auth_epoch`, `suite_admin._reset_fabinventory`), migration 19, `SCHEMA_VERSION` 19.
- `suite_admin.py` : `password_changed_at` des resets JSON en microsecondes ; `auth_epoch_changed_at` écrit au reset FabInventory.
- Tests : `tests/test_session_partagee.py` (liaison avant/après reset, date inconnue, jeton CSRF conservé avec CSRF actif, lecture des dates), `tests/test_suite_admin.py` (microsecondes, `auth_epoch_changed_at`), `FabInventory/tests/test_session_isolation.py` (liaison/refus par date, migration 19), `Fabtrack/tests/test_mission_csrf_reconnexion.py` (visiteur → 401 → connexion → 201 ; cookie commun supprimé → 401 → reconnexion → 201, `TESTING=False`), scénario Playwright `test_visiteur_connexion_puis_validation_avec_csrf_actif` (`Fabtrack/tests/test_brouillon_navigateur.py`) et captures `Fabtrack/docs/captures/csrf-reconnexion/`.

**Limites**
- Le défaut venait du socle partagé : les cinq apps étaient concernées et sont corrigées par le même changement.
- Les fichiers `admin_auth.json` antérieurs gardent `password_changed_at` à la seconde près jusqu'à leur prochain reset (fenêtre < 1 s).
- Serveur bêta (`servlefchr`) et serveur du lycée non touchés ; tests Linux (docker, `os.chown`, `fcntl`, socket de l'agent) non exécutés sous Windows.

**Vérifié**
- `tests/contract_fabsuite.py` (25 OK), `tests/test_session_partagee.py` (30 OK), `tests/test_security_common.py`, `tests/test_auth_sessions.py`, `tests/test_admin_agent.py`, `tests/test_admin_agent_chemins.py` OK ; `tests/test_suite_admin.py` OK sauf 3 tests `os.chown` (Windows).
- FabTrack : suite complète 251/252 OK (seul `test_page_500_en_francais_sans_base` échoue sous Windows, `chmod 0o000` sans effet) ; `test_brouillon_saisie` OK ; Playwright `FABSUITE_E2E=1` : 401 → connexion → brouillon restauré → cookie commun supprimé → 401 → reconnexion → 201, captures 01–03 relues.
- FabInventory : `test_schema_migrations`, `test_admin_roles`, `test_catalog_inventory_category`, `test_csrf_protection`, `test_session_isolation` (14 OK), `test_admin_accounts`, `test_admin_password_page`, `test_login_rate_limit`, `test_oidc_sso` OK. FabHome `test_auth_common` OK (`test_password_suite` : socket Unix absente sous Windows) ; FabBoard `test_contract_fabsuite`, `test_sso_mode`, `test_oidc_sso` OK ; PretGo `test_sso_mode`, `test_oidc_sso`, `contract_fabsuite.py` OK.
- PR #411 vers `beta` (commit 7678033).

## 2026-12-16 — Intégration Pronote coupée par défaut dans toute la suite

**Objectif** : après la réponse d'Index Education sur l'API Pronote non documentée, couper tous les canaux sortants et l'affichage lié à Pronote dans PretGo, FabBoard, FabHome et le centre de contrôle/GUI, sans supprimer le code, les routes, les tables ni les données, et en gardant une réactivation simple.

**Fait**
- Socle `fabsuite_core/pronote.py` (cinq copies identiques) : drapeau partagé `FABSUITE_PRONOTE_ENABLED` désactivé par défaut, valeurs vraies `1/true/yes/on/oui`, lu à chaque appel depuis l'environnement ou la config Flask ; message neutre `Cette fonctionnalité est désactivée.` et code JSON `feature_disabled`.
- PretGo : `pronote_config.py` et `pronote_gate.py` (`pronote_html_required` redirige avec flash, `pronote_api_required` répond `503`) ; gardes basses dans `pronote_tournee`, `pronote_connection_test`, `pronote_annuaire`, `menus_service`, `tournee_service` ; routes `annuaire`, `personnes` (import Pronote), `tournee.*`, `admin` (enregistrement et test Pronote refusés) et `api_pronote` (503, pas d'avertissement de jeton) gardées ; onglet Tournée, boutons d'import Pronote, bouton et section `#section-pronote` masqués ; sources d'import Pronote neutralisées.
- FabBoard : widgets `pretgo_tournee` et `pretgo_menus` retirés de la liste disponible, des slides servies/rendues, de la création et de la génération de démo ; une slide devenue vide après filtrage quitte la rotation sans être supprimée ; les associations existantes restent en base et sont préservées à la mise à jour même si un widget visible réutilise leur position (pas de collision `UNIQUE`) ; proxies `/api/pretgo/*` en `503` sans appel à PretGo ni Pronote.
- FabHome : raccourci Pronote exclu des raccourcis par défaut, filtré des vues, de l'édition et des compteurs, sans suppression en base ; bandeau PretGo de l'accueil coupé sans appel.
- Centre de contrôle/GUI : contrôle « Droits d'accès Pronote » et problèmes `pronote-unreachable` omis quand désactivé ; le drapeau est lu dans le fichier d'environnement du serveur (transmis par le GUI) et non plus seulement dans l'environnement local ; `_repair_pronote` ne lit plus les logs ; lien PretGo vers `/admin/reglages` ; actions Pronote masquées de la page `/acces-admin` ; libellé partagé `access_policy.py` « Réglages (Zebra, rappels par mail) » dans les cinq copies.
- Configuration : `FABSUITE_PRONOTE_ENABLED: ${FABSUITE_PRONOTE_ENABLED:-0}` dans `docker-compose.yml` et dans les compose autonomes `FabHome/docker-compose.yml`, `PretGo/docker-compose.yml`, `FabBoard/docker-compose.yml` ; `.env.example`, `PretGo/.env.example`, `FabBoard/.env.example`, `fabsuite-ubuntu.env.example` documentent le drapeau et la réactivation par `FABSUITE_PRONOTE_ENABLED=1` puis redémarrage ; README et notes `ANNUAIRE_SYNC_PRETGO.md` / `MENUS_SOURCES_PRETGO.md` / `APPLICATIONS.md` annotés.
- Tests : nouveau `PretGo/tests/test_pronote_desactive.py` (8 tests, dont page `/personnes` et actions `/acces-admin`) ; tests de masquage, mise à jour avec collision et démo FabBoard ; tests de masquage FabHome ; tests racine centre de contrôle/réparations adaptés et complétés (drapeau lu depuis `env_text` / fichier serveur) ; anciens tests Pronote activent explicitement le drapeau.
- Playwright avant/après (worktree `e2c4905` contre arbre courant) : `docs/captures/pronote-off/` (PretGo accueil/personnes/import/réglages, FabBoard slides/sélecteur de widgets/paramètres, FabHome accueil/raccourcis) ; `avant` montre les éléments Pronote, `après` ne les montre plus, aucune requête externe vers Pronote.
- Versions : FabHome 1.45.4, Fabtrack 2.29.1, PretGo 1.38.4, FabBoard 3.24.4, FabInventory 2.23.4 ; notes et changelogs README synchronisés.

**Limites**
- La réactivation n'est pas testée sur un compte Pronote réel ; les tests existants la couvrent avec des passerelles simulées.
- Captures limitées aux interfaces web PretGo, FabBoard et FabHome : le centre de contrôle/GUI (Tkinter) n'est pas capturé par Playwright.

**Vérifié**
- `tests/contract_fabsuite.py` (25 tests, copies `fabsuite_core` identiques), `git diff --check`.
- PretGo : `test_pronote_desactive` (8 tests), `test_access_policy` (5 tests), suite ciblée Pronote/tournée (264 tests) OK ; suite complète 525 tests avec les 9 échecs connus sous Windows (`test_page_500_en_francais_sans_base` et 8 sous-tests `test_droits_comptoir` qui passent seuls).
- FabBoard : suite complète 297 tests OK ; FabHome : `test_launcher` + `test_access_policy` (90 tests) OK (suite complète 7 échecs d'environnement : agent de mots de passe, port/TLS, santé) ; Fabtrack : `test_access_policy` (22 tests) OK ; FabInventory : `run_all.py` 55 modules OK.
- Racine : tests ciblés santé/réparations/SSH/notifications 397 tests, nouveaux tests Pronote OK ; seuls les échecs d'environnement Windows connus subsistent (helper bash/WSL, chemins et nettoyage temporaire).
- Playwright avant/après : rapports `docs/captures/pronote-off/` (aucune requête vers un domaine Pronote, éléments Pronote absents du texte visible après, 17 widgets FabBoard au lieu de 19).
- PR #402 fusionnée dans `beta` (commit `d76773b`) après tous les checks verts, y compris les cinq scénarios Playwright : le scénario d'en-tête PretGo attend désormais cinq onglets (sans Tournée) et 12 entrées dans le menu Admin.
- Bêta `servlefchr` installée sur `d76773b` : `FABSUITE_PRONOTE_ENABLED` absent du `.env` bêta et résolu à `0` dans les conteneurs FabHome, PretGo et FabBoard ; `/api/fabsuite/tournee`, `/api/fabsuite/menus` et `/api/pretgo/menus` répondent `503 feature_disabled`, `/tournee` redirige, FabBoard expose 17 widgets sans `pretgo_tournee` ni `pretgo_menus` ; journaux des conteneurs bêta sans aucune occurrence Pronote et sans erreur, 0 redémarrage ; 5 conteneurs stables restés intacts ; bêta arrêtée ensuite, données conservées.

## 2026-12-16 — Exports CSV/PDF branchés sur la confirmation admin

**Objectif** : appliquer aux téléchargements CSV/PDF la politique d'accès admin existante (action « Exporter les données depuis un écran (CSV, PDF) »), avec fenêtre de confirmation, mot de passe admin et jeton court signé lié à l'action, sur les cinq applications.

**Fait**
- Socle `fabsuite_core/access_policy.py` (cinq copies identiques) : `init_access_policy(..., export_routes=...)` configure `FABSUITE_ACCESS_EXPORT_ROUTES` ; la garde s'applique aussi aux GET mappés, refuse sans jeton (`403` JSON ou page), vérifie le jeton lié à l'action et laisse passer en niveau libre. Un mapping peut être une fonction avec les arguments de requête (FabInventory `/search?export=csv`). `/acces-admin/api/verifier` accepte `method=GET` sur les routes d'export et un appel par `action_id` pour les exports générés dans le navigateur.
- `fabsuite_core/static/acces.js` (cinq copies) : interception des liens/routeurs d'export, `FabSuiteAcces.telecharger(url)` (fetch, fenêtre de confirmation sur 403, rejeu avec `X-FabSuite-Access-Token`, téléchargement Blob avec le nom du serveur, page et état conservés) et `FabSuiteAcces.autoriserExport(afterId)` pour les statistiques FabTrack générées côté client. En niveau libre, le fetch renvoie directement le fichier.
- FabTrack : `/api/export/csv`, `/api/export/depassements.csv`, nouveau `/api/export/stats.csv` (résumé auparavant généré côté navigateur) et `/missions/api/history/export` (CSV/HTML/PDF) branchés ; templates `export.html`, `historique.html`, `statistiques.html`, `missions/index.html` passent par `FabSuiteAcces` ; les exports PDF/HTML/CSV des statistiques client demandent la confirmation.
- PretGo : `/export-prets`, `/export-prets-en-cours`, `/export-alertes`, `/export-personnes`, `/export-inventaire`, `/export-reservations`, `/statistiques/export`, `/api/admin/rappels-export` branchés.
- FabInventory : `/admin/journal/export.csv`, `/rapports/export/licences.csv`, `/rapports/export/importants.csv`, `/rapports/export/importants/pdf`, `/master/<id>/export`, `/master/<id>/export/importants.csv`, `/master/<id>/export/importants/checklist.csv`, `/master/<id>/export/importants/pdf`, `/master/<id>/historique.csv`, `/master/<id>/historique.pdf`, `/search?export=csv` branchés ; la checklist imprimable du parc charge le socle d'accès pour que son lien PDF ouvre la confirmation.
- FabHome et FabBoard : socle commun aligné ; aucun export CSV/PDF à brancher (l'export JSON de configuration FabHome garde son contrôle admin).
- Tests : `tests/test_access_policy.py` des apps (GET direct 403 sans jeton y compris anonyme, mauvais mot de passe, jeton d'une autre action refusé, contenu CSV/PDF réel derrière confirmation, niveau libre, préflight GET/action, query callable FabInventory, liste des endpoints), helpers `tests/access_support.py` (jeton automatique sur les GET d'export pour les tests métier), tests FabTrack/PretGo/FabInventory ajustés et `PretGo/test_routes.py` muni du jeton d'export.
- Playwright : nouveau scénario FabTrack (403 en GET direct pour admin comme anonyme, fenêtre, mauvais mot de passe, CSV téléchargé et contenu vérifié sans quitter `/export`, confirmation sur les statistiques client PDF et HTML, puis niveau libre) et étapes d'export CSV PretGo et PDF FabInventory ; captures `11-export-demande-mot-de-passe-fabtrack.png`, `12-export-csv-pretgo.png`, `13-export-pdf-fabinventory.png` relues.
- Versions : FabHome 1.45.2, Fabtrack 2.28.2, PretGo 1.38.2, FabBoard 3.24.2, FabInventory 2.23.2 ; notes et changelogs README synchronisés.

**Limites**
- Toutes les routes d'export branchées refusent `403` sans jeton, pour un administrateur connecté comme pour un visiteur anonyme, même en GET direct ; les pages HTML et les exports non CSV/PDF gardent leur contrôle existant (redirection `302` vers la connexion pour les pages admin anonymes).
- Les pages HTML imprimables (`/admin/export-pdf`, checklists HTML) ne sont pas des téléchargements CSV/PDF et gardent leur contrôle existant ; l'export JSON de FabHome et l'export JSON de tournée PretGo, les gabarits CSV, sauvegardes et scripts ne sont pas branchés.
- Les exports PDF/HTML/CSV des statistiques FabTrack générés dans le navigateur (hors résumé CSV passé en route serveur) passent la fenêtre de confirmation et le jeton court, mais n'ont pas de route fichier serveur propre à refuser en GET direct.
- Parcours manuel sur `servlefchr` : non touché.

**Vérifié**
- Contrat `contract_fabsuite`, Ruff et tests ciblés : FabTrack (`test_access_policy`, `test_missions_history`, `test_statistiques_ui`), PretGo (`test_access_policy`, `test_prets_longue_duree`, `test_droits_comptoir`), FabInventory (politique, rapports, recherche, confidentialité, checklists, CSV, snapshots, etc.), FabHome/FabBoard politique : OK.
- Playwright (`FABSUITE_E2E=1`) : `test_exports_confirmes_fabtrack` (CSV, PDF via `window.print` après confirmation, HTML téléchargé et vérifié, niveau libre), `test_reglages_et_demande_de_mot_de_passe_pretgo` et `test_reglages_et_demande_de_mot_de_passe_fabinventory` OK ; captures 11–13 relues à l'œil.
- Refus sans jeton vérifié aussi pour un visiteur anonyme (403) sur les exports branchés, notamment FabInventory `test_read_privacy`.
- `git diff --check` et `release_publish.py --check` ; CI de la PR avant fusion.

**Non vérifié**
- Les parcours Playwright FabHome et FabBoard n'ont pas été rejoués après le changement du socle commun (aucun export CSV/PDF concerné, tests unitaires de politique OK).
- Les applications réelles déployées sur `servlefchr` ne sont pas touchées ici.

## 2026-12-16 — « Quitter le poste » reste sur la page avec un message

**Objectif** : après confirmation de « Quitter le poste », ne plus renvoyer vers `/admin/login` ; rester sur la page en cours avec un message qui dit que le poste est verrouillé et la session fermée, sur les cinq applications.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : `/admin/logout` répond en JSON quand la requête le demande (`Accept: application/json` ou `X-Requested-With`). La session d'administration est vidée et le cookie commun supprimé comme avant ; le jeton CSRF de la page est conservé, sans aucun marqueur admin, pour que les écritures protégées redemandent la connexion au lieu d'un formulaire expiré. La réponse porte `login_url` (avec `next` interne validé), `sso_url` et `sso_logout_url` si le SSO est réellement actif. Le GET classique garde son 302 vers `/admin/login?deconnexion=1`.
- `FabInventory/FabInventory/app.py` : `/admin/logout` applique la même réponse JSON (session vidée, cookie commun supprimé, `next` validé par `_safe_internal_next`).
- `fabsuite_core/static/profil.js` et `profil.css` (cinq copies) : la confirmation envoie la déconnexion en arrière-plan, vide les brouillons, laisse la page affichée et montre un bandeau « Le poste est verrouillé. La session est fermée. » avec boutons Connexion et Fermer. Le menu repasse en non connecté (« Se connecter » avec retour sur la page courante, FabDesk si configuré) ; sur un poste de comptoir, le formulaire de déclaration reste en place et le lien devient « Connexion administrateur » ; sur le lanceur FabHome, le compte devient le bouton « Connexion ». En SSO actif, la fin de session fournisseur est conservée.
- Gabarits FabInventory `base.html` et `admin/base_admin.html` : le menu admin et « Quitter le poste » basculent vers le bouton « Connexion » déjà prévu par le gabarit.
- Tests : `tests/test_auth_sessions.py` et `tests/test_session_partagee.py` (réponse JSON, session fermée, jeton CSRF gardé, cookie partagé supprimé, page protégée qui redemande la connexion), `tests/test_profile.py`, `FabInventory/FabInventory/tests/test_profile_selector.py`, et `Fabtrack/tests/test_brouillon_navigateur.py` (Chromium : reste sur `/missions/`, bandeau, menu non connecté, brouillons vides, écriture refusée 401, bouton Connexion avec `next` qui ramène sur la page).
- Captures Playwright Fabtrack : `docs/captures/session-poste/8-fabtrack-avant-quitter-poste.png` (avant, écran de connexion) et `9-fabtrack-apres-quitter-poste.png` (après, page Missions et bandeau).
- Versions : FabHome 1.45.1, Fabtrack 2.28.1, PretGo 1.38.1, FabBoard 3.24.1, FabInventory 2.23.1 ; notes et changelogs README synchronisés.

**Vérifié**
- Contrat `contract_fabsuite`, tests ciblés racine (`test_profile`, `test_auth_sessions`, `test_session_partagee`), FabInventory (`test_profile_selector`, `test_session_policy`, `test_oidc_sso`), sélecteurs et OIDC des cinq apps : OK.
- Preuve Chromium Fabtrack (`FABSUITE_E2E=1`) : rester sur `/missions/`, bandeau visible, menu non connecté, brouillons effacés, écriture anonyme refusée en 401, bouton Connexion avec `next=/missions/` qui ramène sur la page après reconnexion.
- Captures relues à l'œil : avant (écran de connexion) et après (page Missions avec bandeau « Le poste est verrouillé. La session est fermée. » et bouton Connexion).

**Non vérifié**
- Les quatre autres applications ne sont pas capturées à l'œil ; leurs gabarits et sélecteurs sont couverts par les tests unitaires.
- Session FabDesk active (SSO) : la fin de session fournisseur reste une redirection vers le fournisseur, non rejouée ici en navigateur ; en mode secours (fournisseur injoignable), la page reste affichée et aucune redirection fournisseur n'est proposée.
- Parcours manuel sur `servlefchr` : non touché.

## 2026-12-16 — Agent des mots de passe : mise à jour applique le helper frais (v43, interface 2.55)

**Objectif** : après la mise à jour du matin sur `servlefchr`, les cinq applications affichaient de nouveau « L'agent des mots de passe n'est pas installé sur le serveur ».

**Cause** : le centre de contrôle du poste gardait en cache le helper v41 (`$cacheSchemaVersion` non incrémenté lors de la livraison v42). « Mettre à jour la suite » a envoyé ce helper v41 dans `~/fabsuite-installer`, puis l'a lancé : le `git pull` a bien amené le dépôt en v42 (versions 1.45.0 / 2.28.0 / 1.38.0 / 3.24.0 / 2.23.0 confirmées), mais le script déjà lancé a appelé son propre `ensure_admin_agent` sans résolution des chemins. `suite-admin` a monté `~/fablab-suite/data` (vide, root:root) au lieu de `~/fablab-suite/FabHome/data`, et a créé socket et jeton en root:root. L'ordre « réinitialiser avant première connexion » n'est pas en cause : la réinitialisation de 06:23 a bien écrit les cinq comptes ; l'erreur est apparue sur le changement de mot de passe, qui passe par l'agent.

**Fait**
- `run_fabsuite_ssh.ps1` : `$cacheSchemaVersion` 55 -> 56 pour que le lanceur télécharge le helper v43 après une mise à jour du helper.
- `fabsuite_ssh_gui.py` : l'upload des fichiers d'installation n'écrase plus un helper serveur plus récent que la copie locale (cache ancien), avec journal explicite.
- `fabsuite-ubuntu.sh` : après le `git pull` de `update`, si le helper du dépôt a une autre version que celui qui tourne, l'agent est relancé par le helper du dépôt (nouvelle action `admin-agent`) ; sinon `ensure_admin_agent` reste inchangé. `HELPER_VERSION` -> `2026-12-16-agent-chemins-v43`.
- `web/index.html` : interface v2.55 (16/12/2026).
- Tests : nouveau test d'upload qui ne rétrograde pas le helper serveur, test de l'action `admin-agent` et de la délégation de `update`, cache 56, interface 2.55.

**Vérifié sur `servlefchr`**
- Conteneur `suite-admin` recréé avec les cinq vrais dossiers (`FabHome/data`, `Fabtrack/docker-data/data`, `PretGo/docker-data/data`, `FabBoard/docker-data/data`, `FabInventory/docker-data/data`) ; socket et dossier `run` en `100:101` ; `agent_status()` répond `available: True` dans les cinq applications.
- Changement de mot de passe par l'agent : `ok=true` sur les cinq applications. Connexion admin en HTTP acceptée sur les cinq (302 vers l'administration). Réinitialisation `reset-suite-admin --confirm --generate` : cinq résultats, aucune erreur.
- Versions serveur confirmées : FabHome 1.45.0, Fabtrack 2.28.0, PretGo 1.38.0, FabBoard 3.24.0, FabInventory 2.23.0. Le compose et le helper v42 du serveur ont été réappliqués ; le helper v42 a été recopié dans `~/fabsuite-installer`.

**Non vérifié**
- Le lanceur PowerShell et l'upload GUI ne sont pas exécutés sur le poste Windows de Steven ; la CI Linux les couvre.

## 2026-12-16 — Accès admin réglable : PretGo, FabInventory, FabBoard et FabHome branchés

**Objectif** : `/acces-admin` agit dans les quatre autres applications comme dans FabTrack (libre, coché avec confirmation ponctuelle décochable, verrouillé non décochable avec cadenas et refus serveur), avec les défauts du document validé par Steven, sans toucher aux formulaires ni aux pages et sans brancher les exports CSV/PDF.

**Fait**
- `fabsuite_core` (cinq copies) : `access_policy.py` accepte un hook `confirm_password` et une configuration `FABSUITE_ACCESS_CONFIRM_PASSWORD`, reconnaît `Sec-Fetch-Mode` non `navigate`, accepte un mapping callable pour les réglages FabInventory, ajoute le préflight `GET /acces-admin/api/verifier` (action d'un formulaire, niveau, libellé, cas libres ou exemptés) et lit le jeton court dans le champ de formulaire `_fabsuite_access_token` ; `auth.py` ajoute un repli `BuildError` vers `/admin/login?next=...` ; `acces.js` n'intercepte que les formulaires POST dont l'action est réellement protégée (changement de mot de passe, actions libres ou exemptées : envoi natif), ouvre la fenêtre sans quitter la page ni perdre la saisie, puis joint le jeton en champ caché et soumet nativement le formulaire ; `acces.css` recentre la fenêtre modale avec `margin: auto` (FabBoard remet `* { margin: 0 }`).
- Blueprints `create_access_blueprint()` enregistrés dans PretGo, FabBoard, FabHome et FabInventory ; assets `acces.css`/`acces.js` ajoutés aux gabarits de base (et à la checklist autonome FabInventory, avec son jeton CSRF).
- Mappings : PretGo 52 routes (prêts, réservations, personnes, inventaire, annuaire, liste rouge, réglages), FabBoard 18 (diapos, médias, sources, thème), FabHome 46 (raccourcis, pages et widgets, applis de la Suite, services, profils, configuration ; aucune section « fonds »), FabInventory environ 51 + callable `admin_settings` (masters, feuille de route, demandes d'installation).
- Choix prudents sur les ambiguïtés : PretGo `tournee.etablissement` → `pretgo.settings` ; FabHome `api_update_settings` → `fabhome.config.import_icon`, `/api/profiles/switch` → `fabhome.profile.display`, `/api/theme` libres, `tool_update` → `fabhome.suite_apps.manage` ; FabBoard `delete_all_slides` → `fabboard.slides.delete_all`, `generate_demo_slides` → `fabboard.demo`, `update_parametre`/`update_theme_config` → `fabboard.settings`.
- Exemptions d'écriture : PretGo `password_reset.request_reset/form` ; FabBoard `api_slides.render_widget` (lecture POST) ; FabHome `api_suite_refresh_all` (lecture des manifestes) ; FabInventory `admin_login`, `admin_unlock`, `admin_password`, `admin_password_retry`, `api_compare` ; le changement de mot de passe admin (`old_password`/`new_password`) n'est pas soumis à la politique.
- FabInventory garde son compte admin en base : hook `_confirmer_mot_de_passe_admin_acces()` vérifiant `admin_users` (rôle admin, actif, `check_password_hash`, limitation des tentatives) sans fermer la session.
- Tests : `test_access_policy.py` dans les quatre applications (défauts du document, couverture des écritures, case refusée puis acceptée avec mot de passe/jeton, session conservée, verrou API `action_locked`, page `/acces-admin`, hook et `admin_settings`) ; dans FabInventory, un test dédié vérifie qu'un compte admin secondaire confirme avec son propre mot de passe ; helper `access_support.py` copié dans chaque dossier `tests/` pour ajouter le jeton des actions mappées aux tests métier existants ; contrat des cinq copies `fabsuite_core` à jour.
- E2E `tests/e2e/test_acces_admin.py` : cinq tests (FabTrack + quatre applications), plus un contrôle FabInventory qu'un formulaire d'authentification exempté affiche bien son erreur HTML ; parcours métier adaptés (`liberer_actions_proposees` rend les actions proposées libres pour les seuls scénarios métier, `confirmer_acces` confirme les rares formulaires verrouillés en attendant la navigation) ; captures `docs/captures/acces-admin/1..10-*.png`, relues à l'œil.
- Revue de code `freebuff_auditor` : historique complet des `static/release-notes.json` conservé (régénéré avec `--max-entries 0`), réécriture du document dans `acces.js` supprimée (elle causait un doublon `ICON_DEFAULTS` sur FabTrack) au profit du préflight et de la soumission native avec jeton, contrepartie de test du compte admin secondaire ajoutée, helper de test nettoyé, README des captures corrigé.
- Versions et notes : FabTrack 2.28.0, FabBoard 3.24.0, PretGo 1.38.0, FabHome 1.45.0, FabInventory 2.23.0 ; notes de version (historique complet) et changelogs README synchronisés.

**Vérifié**
- `ruff check .`, `git diff --check`, `py_compile` des fichiers Python touchés, `PYTHONPATH="$PWD/tests" python -m unittest contract_fabsuite` (25 tests) : OK.
- Tests métier : PretGo (512 tests, seul échec local préexistant `test_page_500_en_francais_sans_base` dû à `chmod 000` sous Windows), FabBoard 289 OK, FabHome 353 (7 échecs locaux environnementaux : `test_sante_de_l_application` 501, cinq `test_password_suite` socket Unix, `test_port_occupe_est_signale` socket Windows), FabInventory `tests/run_all.py` 54 modules OK, `test_access_policy.py` (5 tests, dont compte admin secondaire) et `test_admin_roles.py` (17 tests) OK.
- E2E Chromium complets (`tests/e2e/run_smoke.py`, 14 tests) : OK. `test_acces_admin` 5/5 (cinq onglets `/acces-admin`, fenêtre de confirmation avec saisie conservée pour une écriture par app, création effective après confirmation, erreur HTML du formulaire d'authentification FabInventory affichée sans recharger) ; parcours métier, liste rouge, en-têtes PretGo et régression visuelle FabHome OK. Le scénario bento FabHome attend la fin complète de la fermeture Bootstrap (`modal-open` retiré) avant le survol suivant, pour éviter une grille qui se replace sous le curseur.
- `node --check` sur `acces.js`, `release_notes_gen.py --check` et `changelog_gen.py --check` : OK sur les cinq applications.

**Non vérifié**
- Aucune écriture ni déploiement sur le serveur de Steven (tout est dans le dépôt) ; les captures sont celles du banc local à base temporaire.
- `tests/test_release_versions.py` compare la version publiée au dernier tag : il reste rouge localement tant qu'`Auto release` n'a pas posé les nouveaux tags après la fusion (contrôle prévu après `Auto release`).
- Les exports CSV/PDF ne sont pas branchés (classés « coché »), en attente de l'arbitrage de Steven.

## 2026-12-15 — Agent des mots de passe : vrais dossiers de données des apps

**Objectif** : l'agent des mots de passe prend le propriétaire de sa socket sur les vrais dossiers de données des cinq applications, même quand le fichier d'environnement donne des chemins relatifs au dossier de chaque app.

**Cause** : sur `servlefchr`, `FABHOME_DATA_PATH=./data` (relatif au dossier de l'app pour `with_repo`) était résolu depuis la racine par `compose_root` : le service `suite-admin` montait `~/fablab-suite/data` (vide, root:root) au lieu de `~/fablab-suite/FabHome/data` (uid 100). L'agent créait socket et jeton en root:root dans un dossier 700, et les cinq apps en uid 100 affichaient « L'agent des mots de passe n'est pas installé sur le serveur ». Le défaut FabInventory du compose racine (`./FabInventory/FabInventory/docker-data/data`) créait le même piège.

**Fait**
- `fabsuite-ubuntu.sh` : `ensure_admin_agent` résout les cinq chemins absolus via `resolve_bind_source_path` (défauts app-relative `./data` et `./docker-data/data`) et les exporte dans le sous-shell limité à `compose_root ... up -d suite-admin`. `HELPER_VERSION` -> `2026-12-15-agent-chemins-v42`.
- `docker-compose.yml` et `.env.example` : défauts FabInventory corrigés en `./FabInventory/docker-data/data`.
- `docs/MODES-INSTALLATION.md` : explication de la résolution des chemins avant lancement de l'agent.
- `tests/test_admin_agent_chemins.py` : le vrai helper est lancé avec un faux Docker ; vérifie les cinq montages absolus, le cas variable relative, le cas chemin absolu legacy et les défauts du compose/exemple FabInventory.
- Captures serveur réel relues à l'œil : `docs/captures/session-poste/3-fabtrack-premiere-connexion-serveur.png`, `4-fabtrack-premiere-connexion-reussie-serveur.png`, `5-fabtrack-menu-quitter-poste-serveur.png`, `6-fabtrack-confirmation-quitter-poste-serveur.png`, `7-fabtrack-apres-quitter-poste-serveur.png`.

**Vérifié**
- `servlefchr` : conteneur `suite-admin` recréé avec `/home/steven/fablab-suite/FabHome/data` et `/home/steven/fablab-suite/FabInventory/docker-data/data`, socket et jeton en `100:101`, dossier `run` en `700` `100:101` ; `agent_status()` disponible dans les cinq apps. Reset de l'agent sur les cinq apps : `ok=true`, cinq résultats, aucun échec. Première connexion Fabtrack réussie sans avertissement, cookies local et partagé à 24 h, menu « Quitter le poste », confirmation, Annuler puis sortie vers la connexion ; comptes d'origine restaurés à l'identique. `FABSUITE_SHARED_SESSION_HOURS` serveur aligné à 24.
- Local : `bash -n fabsuite-ubuntu.sh`, `ruff check`, `git diff --check`, test du compose ; les deux tests bash du nouveau module sont exécutés par la CI Linux (ignorés sous Windows).

**Non vérifié**
- Les quatre autres applications n'ont pas été capturées à l'œil sur le serveur après réparation ; leurs copies de l'agent et le sélecteur commun sont couverts par les tests.
- Déploiement du helper v42 sur le serveur via le centre de contrôle : à faire lors de la prochaine mise à jour.

## 2026-12-15 — Session de poste jusqu'à « Quitter le poste »

**Objectif** : un poste se connecte une fois pour la journée et reste connecté jusqu'à « Quitter le poste », sans code court, sans verrou automatique et sans nouvelle demande pendant la journée ; le verrou des réglages de 30 minutes reste limité aux réglages.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : `SESSION_IDLE_DEFAULT_MINUTES` passe à 1440 (24 h) et `SHARED_SESSION_DEFAULT_HOURS` à 24 ; cookie de session permanent (`SESSION_PERMANENT` et `PERMANENT_SESSION_LIFETIME` alignés sur la même durée, lus depuis `FABSUITE_SESSION_IDLE_MINUTES`, `0` pour désactiver) posé à la connexion locale, SSO/OIDC et session partagée. La déconnexion revient à `/admin/login?deconnexion=1&next=…` en local ; en SSO, la fin de session fournisseur est conservée.
- Purge commune des brouillons locaux : `fabsuite:brouillon:` effacé dans `sessionStorage` et `localStorage` par le script partagé (`window.FabSuiteBrouillon.clearAll`), par la page de connexion marquée `deconnexion=1`, et de façon proactive par `profil.js` au clic sur la confirmation.
- `selecteur.html`, `profil.js`, `profil.css` (cinq copies) : libellé « Quitter le poste » dans le menu, dialogue sobre « Le poste sera verrouillé. » avec les choix « Quitter le poste » et « Annuler ». Le lien de la page mot de passe suit la même confirmation.
- Cinq applications : menus mis à jour dans `FabHome/templates/launcher.html`, `PretGo/templates/admin_dashboard.html`, `FabInventory/FabInventory/templates/base.html` et `admin/base_admin.html`, et via le sélecteur commun pour Fabtrack, PretGo et FabBoard ; FabInventory charge aussi `profil.css` et `profil.js`.
- Variables, compose, `.env.example`, `fabsuite-ubuntu.env.example`, `fabsuite-ubuntu.sh`, `README.md`, `SECURITY.md`, `docs/IDENTITY.md`, `docs/APPLICATIONS.md` et READMEs des apps alignés sur 24 h / 1440 minutes.
- Tests : `tests/test_auth_sessions.py` (défaut 24 h, 2 h et 23 h ouvertes, cookie persistant repris dans un nouveau client, écriture refusée sans session puis acceptée, verrou sans effet sur une mission, déconnexion vers `/admin/login`), `tests/test_session_partagee.py`, `tests/test_profile.py`, `FabInventory/FabInventory/tests/test_session_policy.py`, `Fabtrack/tests/test_write_auth.py` (mission et mouvement de stock après verrou expiré), `PretGo/tests/test_droits_comptoir.py` (prêt, retour et réservation après verrou expiré), `Fabtrack/tests/test_brouillon_navigateur.py` (Annuler garde session et brouillon ; confirmer coupe la session côté serveur et vide les brouillons des deux stockages).
- Reviews `freebuff_auditor` : lien de la page mot de passe harmonisé, purge mutualisée via `FabSuiteBrouillon.clearAll`, tests retour/réservation/mouvement de stock ajoutés, notes de version adaptées à chaque application.
- Versions et notes : FabHome 1.44.2, Fabtrack 2.27.2, PretGo 1.37.2, FabBoard 3.23.2, FabInventory 2.22.2 ; changelogs README synchronisés.
- Captures relues à l'œil : `docs/captures/session-poste/1-fabtrack-menu-quitter-poste.png` et `2-fabtrack-confirmation-quitter-poste.png` (menu et confirmation Fabtrack).

**Vérifié**
- `ruff check .`, `node --check` de `profil.js` et du script de connexion, contrats `contract_*.py` : OK.
- Tests ciblés racine (`test_auth_sessions`, `test_session_partagee`, `test_profile`, `test_security_common`, `test_identity`, `test_oidc`) et applications (`profile_selector`, `oidc_sso`, `sso_mode` sur les cinq apps ; `session_policy`, `session_isolation`, `write_auth`, `brouillon_saisie`, `droits_comptoir`, `launcher`) : OK (hors échecs Windows connus `0600` de `test_persistance_connexion` et `test_poste`).
- Preuve Chromium Fabtrack (`FABSUITE_E2E=1`) : « Quitter le poste » → Annuler conserve la session et le brouillon ; confirmer affiche la connexion, vide `sessionStorage`/`localStorage` et une écriture anonyme répond 401.
- `changelog_gen.py --check` et `release_notes_gen.py --check` : OK sur les cinq applications.

**Non vérifié**
- Suites complètes des applications sous Windows (échecs propres à Windows déjà connus) ; la CI Linux tranche.
- Les cinq scénarios Playwright (`tests/e2e/run_smoke.py`) passent en local (9 tests, code 0) avant les derniers ajustements de la page mot de passe ; la CI rejoue l'ensemble sur la PR et reste la référence.
- Parcours manuel sur le serveur réel : fermeture/réouverture du vrai navigateur, SSO FabDesk, postes de comptoir.
- Vérification visuelle limitée à Fabtrack (menu et confirmation) : les quatre autres applications n'ont pas été capturées à l'œil, même si leurs gabarits et sélecteurs sont couverts par les tests ciblés.

**Prochaine action** : sur le serveur réel, se connecter une fois le matin, fermer puis rouvrir le navigateur et vérifier que le poste reste connecté jusqu'à « Quitter le poste ».

**Objectif** : ne plus perdre la saisie Fabtrack (référent, surface, grammage, actions multiples) quand la connexion admin s'ouvre, et faire repartir un nouveau prêt PretGo sans la personne ni les objets du précédent.

**Cause** : le script de brouillon commun ne restaurait que les champs présents au chargement, sans clé stable pour les champs dynamiques ni pour les champs cachés autorisés ; `mark_draft_saved` n'était branché que dans FabInventory, donc le brouillon de `/nouveau-pret` n'était jamais effacé après un prêt réussi.

**Fait**
- `fabsuite_core/auth.py` (cinq copies identiques) : clés `data-draft-key` / `id` / `name` avec rang, champs cachés `data-draft-keep`, restauration dynamique par `MutationObserver` et reprises différées, API `FabSuiteBrouillon` (`appliquer`, `valeur`, `nombreValeursNom`, `data`) et événement `fabsuite:brouillon-applique`.
- Brouillon commun : `mark_draft_saved` est branché dans `init_admin_auth`, ignore les endpoints de connexion et ne marque que la page d'origine de l'écriture ; une réponse `401` enregistre la saisie avant la redirection vers la connexion.
- Fabtrack `templates/index.html` et `base.html` : `referent_ids`, `actionCount` et `classe_id` conservés, clés stables sur tous les champs des cartes d'action (type, machine, matériau, poids, dimensions, surface, unité, papier, occurrences, commentaires), reprise des cartes et référents après chargement des données, date saisie non écrasée.
- PretGo `templates/nouveau_pret.html` : `personne_id` et les identifiants d'objets liés conservés, reprise de la sélection de personne et des lignes du brouillon, effacement du brouillon après prêt réussi, sur « Annuler » et sur un départ explicite vers une autre page ; un rechargement ou une redirection de connexion le garde. L'enregistrement met aussi à jour l'instantané en mémoire pour ne pas réinjecter une ligne supprimée.
- Tests : `tests/test_auth_sessions.py` (marquage du brouillon), `Fabtrack/tests/test_brouillon_saisie.py`, `Fabtrack/tests/test_brouillon_navigateur.py` (parcours Chromium avec référent, poids, surface et unité après connexion admin), `PretGo/tests/test_saisie_pret.py` (cookie après prêt réussi, formulaire vierge, réservation explicite), `PretGo/tests/test_brouillon_navigateur.py` (rechargement avec plusieurs lignes, suppression/ajout de ligne, prêt suivant vierge, brouillon abandonné vidé).
- Revue `freebuff_auditor` : écart principal corrigé (brouillon PretGo abandonné restauré automatiquement et réinjection d'une ligne supprimée), test navigateur complété.
- Versions et notes : FabHome 1.44.1, Fabtrack 2.27.1, PretGo 1.37.1, FabBoard 3.23.1, FabInventory 2.22.1 ; changelogs README synchronisés.

**Vérifié**
- `ruff check .`, `node --check FabHome/static/js/app.js`, syntaxe des scripts de `auth.py` : OK.
- `tests/test_auth_sessions.py` (28), contrat FabSuite (25), `Fabtrack/tests/test_brouillon_saisie.py` (7), `PretGo/tests/test_saisie_pret.py` + `test_public_usage.py` (13), `FabInventory/tests/test_session_policy.py` (14) : OK.
- Navigateur (`FABSUITE_E2E=1`) : les trois tests Fabtrack (`test_brouillon_navigateur.py`) et le test PretGo passent ; captures relues à l'œil pour la saisie Fabtrack restaurée et le formulaire PretGo vierge.
- Modes SSO locaux : `test_sso_mode.py` + `test_oidc_sso.py` OK sur les cinq applications ; `release_notes_gen.py --check` et `changelog_gen.py --check` OK sur les cinq applications.

**Non vérifié**
- Suites complètes FabHome/Fabtrack/PretGo sous Windows : échecs propres à Windows (ports/agent local, `chmod 000` sans effet, `os.geteuid`) ; la CI Linux tranche.
- Parcours manuel sur le serveur réel avec le compte admin partagé/SSO et les postes de comptoir.

## 2026-12-15 — Entretien hebdomadaire : routine intégrée, analyse par défaut

**Objectif** : Steven veut une routine d'entretien qui tourne seule une fois par semaine sur chaque installation, et qu'il puisse tester depuis l'interface, sans terminal.

**Fait**
- `suite_entretien.py` (nouveau module, même style que `suite_backup.py`) : sous-commandes `analyse` (défaut) et `appliquer`, options `--dry-run`, `--backup-dir`, `--invalid-age-days` (14), `--docker-until` (168h), `--journal-max` (300M), `--json`, codes 0 / 2 / 3.
- Snapshots : seuls les dossiers `suite-YYYY-MM-DD-HHMMSS` **sans** `snapshot.ok` et plus vieux que l'âge réglé partent. Suppression fichier par fichier, jamais `rm -rf`, refus d'un lien symbolique ou d'un chemin hors dossier, et refus explicite si `snapshot.ok` apparaît au dernier moment.
- Images Docker : `image prune -f --filter until=<filtre>`, jamais `-a`; les images des conteneurs sont relevées avant l'action, `caddy` et `curlimages/curl` restent protégées.
- Journaux : `journalctl --vacuum-size=<taille>`; services : `systemctl reset-failed` sur les unités de la suite en `failed`. Sans root, ces deux étapes sont signalées « non faite, mot de passe requis », jamais contournées.
- Rapport : inventaire, suppressions, espace récupéré, refus motivés ; `entretien.state` et `entretien.log` dans le dossier des sauvegardes.
- `fabsuite-ubuntu.sh` : actions `entretien-analyse`, `entretien-appliquer`, `install-maintenance-timer`, `maintenance-timer-status` ; service root `fabsuite-maintenance.service` et timer `Sun *-*-* 04:00:00` (`FABSUITE_MAINTENANCE_ON_CALENDAR`), délai aléatoire 15 min. Le timer de sauvegarde n'est pas touché.
- `fabsuite_ssh_gui.py` : `entretien_status`, `entretien_run(dry_run)`, `entretien_save_settings` ; `suite_entretien.py` est envoyé avec les fichiers d'installation.
- `web/index.html`, `web/js/app.js`, `web/css/app.css` : carte « 🧹 Entretien » dans Santé (dernier passage, espace récupéré, prochain passage, deux boutons, trois réglages).
- Tests : `tests/test_suite_entretien.py` (15) dont `test_snapshot_valide_jamais_supprime` ; `tests/test_gui_entretien.py` (11).

**Vérifié**
- `python -m unittest tests.test_suite_entretien tests.test_gui_entretien` : 26 OK. `ruff`, `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`, `py_compile` OK.
- Captures 1440 et 390 px : carte absente avant, présente après (`docs/captures` non alimenté, captures hors dépôt), analyse simulée affichée.

**Non vérifié**
- Exécution réelle de `journalctl --vacuum-size` et `systemctl reset-failed` (droits root indisponibles sur le poste) ; le timer n'a été ni installé ni déclenché sur un serveur.

## 2026-12-14 — Le lanceur ne confond plus la bêta avec la suite installée

**Objectif** : « Mettre à jour la suite » répondait « La suite est déjà à jour. Installé le 2026-12-14 (8b4a2c0) · disponible le 2026-12-14 (8b4a2c0) » alors que le stable était resté au 12/12 (`e924639`) et que `main` était à `2562fe1`.

**Cause** : `_simple_install_update_worker` prenait la bêta comme cible dès qu'un conteneur bêta tournait (`beta_containers > 0`), puis comparait `~/fablab-suite-beta` à `origin/beta`. `simple_plan` faisait la même confusion pour la version « installée ».

**Fait**
- `fabsuite_ssh_gui.py` : la cible de « Mettre à jour la suite » est le dossier du stable `~/fablab-suite` et sa branche réelle (`main`) ; la bêta n'est la cible que si le stable n'est pas installé. `simple_plan` lit la version installée dans ce dossier et la version disponible sur le canal de ce même dossier, puis renvoie `installed_channel`, `installed_commit`, `beta_running`, `state_mismatch` et `state_mismatch_message`.
- Message : quand une bêta tourne à une autre version, la phrase le dit (« La bêta qui tourne (…) n'est pas le dossier installé (…) ») au lieu de laisser croire que « déjà à jour » parle de la suite.
- `web/js/app.js` : l'encart et la note de mise en route affichent ce désaccord et laissent « Mettre à jour la suite » actif.
- Tests : `test_beta_qui_tourne_ne_cache_pas_un_stable_en_retard`, `test_a_jour_nomme_la_beta_qui_differe_du_stable`, `test_plan_compare_le_stable_meme_si_la_beta_tourne`, `test_plan_sans_desaccord_quand_les_deux_canaux_sont_identiques` ; l'ancien test « beta active » devient « beta seule ».

**Vérifié**
- `python -m unittest tests.test_simple_setup` : 63 tests, 59 OK ; les 4 échecs `EcartVersionDepotsReelsTest` sont antérieurs et propres à Windows (chemins `C:\` passés à `bash`), identiques sans la modification.
- `ruff check` OK ; `node tests/js/simple_setup_check.js` OK.
- Captures : message d'origine rejoué avec l'ancien code (`git show HEAD:`) et nouveau message ; encart ambre et bouton actif en 1440 px.

**Non vérifié**
- Exécution sur le serveur réel (la CI Linux tranche) ; suite racine complète impossible sous Windows (`os.geteuid`).

## 2026-12-14 — En-tête collant et filet d'accent en bas (cinq applications)

**Objectif** : Steven veut le filet plein de 5 px en bas de l'en-tête sur les cinq applications, et un en-tête qui reste visible pendant le défilement, sans double trait ni saut de mise en page.

**Fait**
- `FabHome/static/css/style.css` : le trait de 1 px du tableau de bord devient un filet de 5 px `#f9dd70` ; fond opaque `#141414` ; la palette d'édition collante passe de `top: 2rem` à `calc(52px + 1rem)`.
- `Fabtrack/static/css/style.css` et `FabBoard/static/css/style.css` : filet dans l'accent des jetons partagés (`#99e38a`, `#caade5`), puis `position: sticky; top: 0; z-index: 1020` déclaré dans le CSS de l'application.
- `PretGo/static/css/style.css` : le filet `#0369a1` passe du haut vers le bas ; l'en-tête devient `sticky` et garde son `z-index: 3`.
- `FabInventory/FabInventory/static/css/style.css` : `sticky`, `z-index: 1020`, filet `#fea087`.
- `docs/STYLE-FABSUITE.md` (1.3 et 1.8), `tests/e2e/test_pretgo_entete.py`, `tests/e2e/README.md` et `PretGo/README.md` suivent le nouveau filet.
- Versions : FabHome 1.44.0, Fabtrack 2.27.0, PretGo 1.37.0, FabBoard 3.23.0, FabInventory 2.22.0 ; notes et changelogs régénérés avec `--max-entries 200` (aucune version perdue).

**Vérifié**
- Playwright sur les cinq applications : en-tête à `top: 0` après défilement, filet de 5 px en bas, aucun débordement horizontal à 1280 et 390 px ; menu FabInventory au-dessus du contenu ; `test_pretgo_entete` et `test_pretgo_menu` verts.
- Captures avant/après dans `docs/captures/entete-*` : en haut, page défilée, 390 px.
- Racine 1562 tests : seuls les 10 tests de tags de `test_release_versions.py` échouent (exclus en CI avant tag) ; Fabtrack 208 OK.

**Non vérifié**
- L'application réelle sur le poste de Steven ; les menus de FabBoard et Fabtrack (aucun menu ouvert dans la barre à 1280 px).

## 2026-12-14 — CodeQL : onze alertes corrigées (hachage, droits, journal, redirections)

**Objectif** : la PR `beta` → `main` est verte partout sauf CodeQL, qui signale onze alertes nouvelles. Ce lot les corrige sans changer l'interface ni les données enregistrées.

**Fait**
- **Hachage** : l'empreinte de reprise du changement de mot de passe n'est plus un SHA-256 du mot de passe. `empreinte_reprise` garde un vrai hachage werkzeug (scrypt) dans la session, et `reprise_correspond` le vérifie. Correction dans `fabsuite_core/auth.py` (cinq copies) et dans `FabInventory/FabInventory/app.py`.
- **Ancien format** : un hash d'une ancienne méthode werkzeug (`pbkdf2:`) reste accepté, puis réenregistré en scrypt à la première connexion réussie, sans toucher à `session_version`. Une reprise ouverte avant la mise à jour (ancien SHA-256) est refusée avec « La reprise a expiré » : la personne recommence le changement.
- **Droits** : `comptoir_admin.py` écrit `postes.json` en `0600` dans un dossier `0700`, et `ensure_comptoir_dir` passe le dossier en `0700`. Les conteneurs ne lisent plus ce fichier directement : les points d'entrée Fabtrack et PretGo déposent une copie privée en mémoire (`/tmp/comptoir`, `0700`, fichier `0600`, propriétaire `app`), rafraîchie en une seconde quand le registre change.
- **Journal** : `comptoir_admin.py add` n'affiche plus le code d'activation, seulement sa longueur ; le lien complet reste dans la carte « Postes de comptoir » et dans `--json`.
- **Redirections** : `fabsuite_core/security.py` gagne `chemin_interne`, seule garde des redirections (barre oblique initiale, jamais `//`, ni schéma, ni domaine, ni antislash, ni caractère de contrôle), et `cible_redirection`, qui réécrit la cible en « / » + le reste du chemin : le début de l'URL vient du code, jamais de la valeur reçue. `poste.py` les utilise pour les trois redirections (activation, personne, connexion) et `auth.py` s'appuie sur la même garde.
- Tests ajoutés : chemins internes acceptés et refusés, redirection externe refusée à l'activation et à la déclaration, `0600`/`0700` du registre, journal sans secret, empreinte de reprise et ancien format, migration `pbkdf2:` → `scrypt:`, bloc des deux points d'entrée.

**Vérifié**
- Racine : 1550 tests OK (13 ignorés), hors `test_release_versions.py` (tags absents ici).
- FabInventory : 54 modules OK avec `tests/run_all.py`. FabHome `test_auth_common` 19 OK, `test_password_suite` 6 OK ; Fabtrack `test_write_auth` + `test_traces_comptoir` 13 OK ; PretGo `test_pret_comptoir` + `test_password_reset` 23 OK ; FabBoard `test_oidc_sso` OK.
- `py_compile`, `bash -n fabsuite-ubuntu.sh`, `sh -n` des deux points d'entrée : OK.

**Non vérifié**
- Le CodeQL de la PR (il tourne sur GitHub) et le démarrage réel des conteneurs : pas de Docker ici.

**Prochaine action** : ouvrir la PR vers `beta`, puis vérifier que CodeQL est vert et que Steven voit les postes de comptoir fonctionner sur le serveur.

## 2026-12-14 — Sept correctifs du pont des mots de passe (GUI 2.50, helper v39)

**Objectif** : le pont « un changement, cinq applications » marche sur le vrai serveur, mais six défauts empêchent Steven de s'en servir depuis l'interface, et un septième casse la sauvegarde. Tout est corrigé dans le même lot ; le stable garde le même code.

**Fait**
- `docker-compose.yml` : le service `suite-admin` était indenté sous `networks:` ; il repasse sous `services:`. Le fichier complet est de nouveau accepté par Compose, donc `ensure_admin_agent` peut lancer l'agent.
- Capacité `FOWNER` ajoutée à l'agent : au redémarrage, il peut rechmoder `run` déjà donné à l'utilisateur des applications. Plus de boucle « Operation not permitted ».
- `fabsuite_beta.sh` installe, démarre et arrête le même agent que le stable, dans `~/fablab-suite-beta`, avec son propre socket et ses propres dossiers.
- Garde-fou de branche : une bêta divergente n'est plus refusée quand les commits de `main` absents de `beta` sont des fusions déjà présentes dans `beta`. Le journal le dit. Un commit ordinaire ou une fusion inconnue reste refusé, avec le code 6.
- `/admin/password` existe maintenant dans les cinq applications : FabInventory gagne la page (mêmes textes, même agent, même panneau d'échec et « Réessayer ces applications ») ; FabHome, Fabtrack, PretGo et FabBoard la servaient déjà et répondent 302 vers la connexion sans session.
- `./suite-admin` créé en `root:root` par Docker : le helper explique que l'agent root crée `run` lui-même, au lieu d'échouer en silence ; le cas sans droit d'écriture garde une cause et une action.
- Sauvegarde : les copies `.bak-*` d'un reset reviennent au propriétaire d'origine comme le fichier principal, et un échec de chown est signalé (`backup_owner_error`). `suite_backup.py` ignore un reste `.bak-*` avec un seul avertissement au lieu d'invalider le snapshot par cinq erreurs.
- Interface 2.50, cache du lanceur 52, `HELPER_VERSION` -> `2026-12-14-correctifs-agent-v39`.
- Tests ajoutés : deux cas `prepare` sur un vrai dépôt (fusions seulement acceptées, commit ordinaire refusé), quatre cas `.bak-*` (snapshot, verify, chown, hors root), six cas FabInventory (`/admin/password`, succès simulé, règle avant écriture, échec partiel, reprise, SSO).

**Vérifié**
- `docker-compose.yml` relu comme YAML : sept services, `suite-admin` sous `services`, réseau `default` seul, `FOWNER` présent.
- `bash -n` sur les deux scripts ; 333 tests racine ciblés OK ; FabInventory 54 modules OK ; `ruff` propre.
- `/admin/password` interrogé en HTTP avec un client Flask dans les cinq apps : 302 vers `/admin/login?next=/admin/password`, jamais 404.

**Non vérifié**
- Pas de vrai Docker ici : le redémarrage réel du conteneur, la création de `run` en `root:root`, et l'installation de l'agent bêta restent à confirmer sur `servlefchr`.
- Pas de navigateur : la page FabInventory n'a pas été regardée à l'écran (couleur, alignement).

## 2026-12-14 — Un seul mot de passe pour les cinq applications (GUI 2.49, helper v38)

**Objectif** : en administration locale (sans SSO), un changement de mot de passe fait dans n'importe laquelle des cinq applications — changement forcé `must_change_password` comme changement volontaire — s'applique aux cinq d'un coup. Fin des cinq saisies et des mots de passe divergents.

**Fait**
- `suite_admin.py` reste le seul écrivain. Il accepte une liste d'applications (`--app fabhome,pretgo`), applique la même règle que les cinq apps (`MIN_PASSWORD_LENGTH`, liste de mots de passe faibles, refus de `1234`) avant toute écriture, et gagne `auth verify` : relecture des comptes, sans sauvegarde, sans version de session, sans audit. Le mot de passe arrive par `--password-stdin` uniquement.
- `fabsuite_admin_agent.py` : agent local dans un conteneur root dédié (service Compose `suite-admin`), sans réseau (`network_mode: none`), sans socket Docker. Il monte les cinq dossiers de données en écriture et `suite_admin.py` en lecture seule, puis exécute `auth reset --app … --data-dirs … --password-stdin` et `auth verify`. Socket Unix `./suite-admin/run/admin.sock` et jeton `./suite-admin/run/token` en 0600, propriétaire fixé sur l'utilisateur des applications (lu sur les dossiers de données). uid du pair vérifié (`SO_PEERCRED`), jeton comparé en temps constant, une seule action à la fois (`flock`), action inconnue refusée. Le mot de passe n'est jamais un argument, jamais journalisé.
- `fabsuite_core/suite_password.py` (5 copies identiques) : client de la socket. Il ne contient aucune logique d'écriture. Il dit si l'agent est absent (cause + action en français simple, jamais un code), envoie le mot de passe sur sa propre ligne et fait une reprise automatique des applications en échec.
- `fabsuite_core/auth.py` (5 copies identiques) : l'écran `/admin/password` passe par l'agent pour les deux cas de changement. Textes : « 🔑 Ce mot de passe sera celui des cinq applications. » et, en mode SSO, « 🛡️ Le SSO est actif. Ce changement ne touche que les comptes de secours locaux. ». Le succès reste sur l'écran : « ✅ Mot de passe enregistré. Les sessions ouvertes sur les cinq applications sont fermées. ». Échec partiel : une reprise automatique, puis la liste des applications en échec avec leur cause et le bouton « Réessayer ces applications ». La reprise exige le même mot de passe (empreinte SHA-256 en session, 15 minutes) et ne touche que les applications listées.
- FabInventory (`app.py`, `admin/settings.html`) : le compte `admin` passe par le même chemin ; les autres comptes locaux restent locaux. Mêmes textes, même panneau d'échec, même bouton.
- Sessions fermées partout : `session_version` des quatre JSON et `auth_epoch` de FabInventory sont incrémentés par `suite_admin.py` ; l'application qui a fait le changement réécrit sa propre session, les autres refusent le cookie périmé.
- Déploiement : service Compose `suite-admin` (racine et cinq compose d'application), montage `./suite-admin:/suite-admin` dans les cinq apps, variables `FABSUITE_ADMIN_SOCKET` et `FABSUITE_ADMIN_TOKEN_FILE`. `fabsuite-ubuntu.sh` installe l'agent dans `install`, `update`, `start` et `restart` ; `HELPER_VERSION` -> `2026-12-14-mot-de-passe-partage-v38`. Un échec de l'agent n'empêche pas la suite de démarrer : l'écran de mot de passe nomme la cause et l'action.
- `web/index.html` : interface 2.49, note sous la carte « Compte admin » (un changement s'applique aux cinq ; si l'agent manque, lancer « Mettre à jour la suite »). Cache du lanceur 50 -> 51.
- Docs : `docs/MODES-INSTALLATION.md` §1 (agent, socket, mise à jour de la bêta) et cette entrée.
- Tests : `tests/test_suite_password_bridge.py` (8 tests : cinq bases temporaires, aucune application en marche, un changement cinq apps, relecture, mot de passe trop court et trop simple sans écriture, échec partiel puis reprise, jeton refusé, action inconnue, une action à la fois, agent absent) et `FabHome/tests/test_password_suite.py` (6 tests : textes, session fermée sur les cinq, SSO, échec partiel et bouton, agent absent).

**Limite assumée**
- Aucun vrai serveur : pas de vrai `docker`, pas de `servlefchr`. Le lancement réel du conteneur `suite-admin`, le chown de la socket vers l'uid des applications et l'invalidation des sessions sur cinq instances réelles restent à vérifier sur `~/fablab-suite-beta`.
- La copie de `fabsuite_core` reste vendored : cinq copies identiques, contrôlées par les tests de contrat.

**Prochaine action** : sur `~/fablab-suite-beta`, mettre à jour (helper v38), vérifier que `docker ps` montre `fabsuite-admin-agent`, puis changer le mot de passe depuis FabHome et vérifier que les cinq l'acceptent et que les autres sessions sont fermées.


## 2026-12-13 — Une seule connexion admin pour les cinq applications

**Objectif** : en administration locale (sans SSO), se connecter sur une des cinq applications ouvre les quatre autres, sans ressaisir le mot de passe. Une déconnexion les ferme toutes. Une réinitialisation du compte admin révoque les sessions partout.

**Fait**
- `fabsuite_core/auth.py` (5 copies identiques) gagne une session admin partagée : un cookie signé `fabsuite_suite_admin_<clé>` (HMAC-SHA256, clé dérivée de `FABSUITE_SESSION_SECRET`). Le nom porte les 10 premiers caractères de la clé : stable et bêta, qui partagent le même hôte, ne s'écrasent pas le cookie.
- Le cookie ne remplace pas les cookies Flask : il porte seulement l'identité admin (`u`), la version de session de chaque application (`v`), l'émission (`iat`), la dernière activité (`l`) et un nonce. Aucun mot de passe, aucun hash.
- Chaque application vérifie **sa** version : `session_version` de son `admin_auth.json`, `auth_epoch` de la base pour FabInventory. Une application jamais visitée depuis la connexion est liée à la version 0 ; si elle a déjà été réinitialisée (version > 0), le cookie est refusé. Une version qui ne correspond plus supprime le cookie : les cinq se déconnectent.
- Déconnexion : `session.clear()` plus suppression du cookie commun, dans les cinq applications. Une session locale marquée sans cookie commun est fermée à la requête suivante.
- Durée : inactivité `FABSUITE_SESSION_IDLE_MINUTES` (120 min) et plafond absolu `FABSUITE_SHARED_SESSION_HOURS` (12 h, 0 désactive). `HttpOnly`, `SameSite=Lax`, `Secure` dès que la requête est HTTPS. Niveau 3 : le domaine vient de `FABSUITE_SHARED_SESSION_DOMAIN`, sinon de `FABSUITE_DOMAINE` lu par l'application elle-même (un simple redémarrage suffit, sans réécrire le fichier d'env).
- Changement de mot de passe obligatoire : chaque application applique **son** fichier. Une application encore sur le mot de passe temporaire le redemande, même en arrivant d'une autre ; une application dont le mot de passe est déjà choisi ne le redemande pas (pas de boucle). Le verrou court des réglages (30 min) s'applique aussi à une session venue d'une autre application.
- FabInventory : le cookie commun ouvre son administration (rôle admin, epoch courant). Le compte `admin` encore sur le mot de passe par défaut impose le changement dans Paramètres, même en arrivant d'une autre application. La connexion avec le compte `admin` FabInventory pose le cookie commun ; un autre administrateur FabInventory reste local. Sa déconnexion supprime le cookie commun.
- SSO inchangé : un parcours FabDesk ne pose ni ne lit le cookie commun ; le mode SSO garde le comportement application par application.
- Verrouillage après 5 échecs : reste par application et par IP. Un compteur partagé serait plus strict, mais il demanderait un fichier commun inscriptible par les cinq conteneurs ; le besoin n'est pas démontré.
- Déploiement : `FABSUITE_SESSION_SECRET` généré par `fabsuite-ubuntu.sh`, transmis aux cinq services Compose (racine et par application), secret propre à la bêta (`fabsuite_beta.py`). Sans la variable, rien ne change.
- Tests : `tests/test_session_partagee.py` (21 tests : partage, liaison de version, révocation, déconnexion, signature, falsification, deux canaux, inactivité, plafond, changement forcé, SSO, Secure) et 4 tests dans `FabInventory/tests/test_session_isolation.py`.
- Versions : FabHome 1.43.0, Fabtrack 2.26.0, PretGo 1.36.0, FabBoard 3.22.0, FabInventory 2.21.0. Notes et changelogs générés.

**Limite assumée**
- Aucun déploiement réel à cinq conteneurs n'a été lancé : le partage est prouvé par deux applications Flask de test sur le même hôte. Le comportement derrière Caddy (niveau 2 et niveau 3) reste à confirmer sur `servlefchr`.
- Une copie volée du cookie reste valide jusqu'à l'expiration : la déconnexion supprime le cookie du navigateur, pas les copies. Le plafond de 12 h et la réinitialisation du compte admin bornent le risque (voir `SECURITY.md`).
- Le changement de mot de passe reste par application : chaque `admin_auth.json` est distinct. Après un reset, chaque application redemande son propre changement ; le cookie commun supprime les cinq connexions, pas les cinq changements imposés.

**Prochaine action** : sur `servlefchr`, mettre à jour, vérifier que `FABSUITE_SESSION_SECRET` est présent dans `.env`, puis se connecter une fois et ouvrir les quatre autres applications.


## 2026-12-13 — GUI 2.48 : la carte « Compte admin » passe par Docker quand le compte SSH n'a pas sudo

**Objectif** : la carte 2.47 montre enfin la vraie sortie, et le vrai problème apparaît sur `servlefchr` : les cinq dossiers de données appartiennent à root (écrits par les conteneurs), le compte SSH `steven` n'a aucun sudo, et la base FabInventory est en lecture seule. La réinitialisation côté hôte ne pouvait donc jamais marcher.

**Cause exacte**
- `admin_auth.json` est écrit par le conteneur, en root. Le compte SSH ne peut ni le lire ni le remplacer : `[Errno 13] Permission denied` sur les quatre fichiers JSON, `attempt to write a readonly database` pour FabInventory.
- Le helper lançait `python3 suite_admin.py` avec les droits du compte SSH. Aucun repli n'existait alors que `docker` est utilisable sans sudo : c'est la seule porte d'écriture en root du serveur.

**Fait**
- `fabsuite-ubuntu.sh` teste les cibles exactes (dossiers, `admin_auth.json`, base SQLite) avant d'écrire. Si tout est accessible, rien ne change : `suite_admin.py` tourne sur l'hôte comme avant.
- Sinon, un seul conteneur jetable fait le même travail : `docker run --rm -u 0 --network none -w / -v <dossier>:<dossier> … -v <suite_admin.py>:/opt/fabsuite/suite_admin.py:ro --entrypoint python3 <image> /opt/fabsuite/suite_admin.py auth reset --app all --data-dirs … --generate --show-password --json --yes`. Même CLI, même JSON préfixé `[suite-admin] `, même mot de passe unique affiché une fois, applications arrêtées comprises.
- L'image est celle d'une application déjà construite (`fabhome`, `fabtrack`, `pretgo`, `fabboard` ou `fabinventory`), retrouvée par `docker inspect` du conteneur puis par nom. Rien n'est téléchargé, le serveur peut être hors ligne. Module monté en lecture seule : une seule version du code. Surcharge possible par `FABSUITE_ADMIN_IMAGE`.
- `suite_admin.py` rend chaque fichier écrit à son propriétaire d'origine (`admin_auth.json`, sauvegarde, `audit.log`, base SQLite et ses journaux `-wal`/`-shm`). Sans ce rappel, un fichier `0600` créé en root resterait illisible pour l'application, qui tourne en `app`.
- Échecs nommés, chacun avec l'action faisable : docker absent (dossier exact, propriétaire, `sudo chown -R` ou installer docker), docker installé mais refusé au compte (groupe docker), aucune image de la suite (lancer `install`/`update`). La carte affiche le bloc entier, jamais un code nu.
- La carte affiche la ligne « Méthode : Docker (conteneur root jetable, image …), car le compte SSH ne peut pas écrire dans les dossiers de données. » en succès comme en échec.
- Revue de code : la ligne `ACTION` du helper est reprise même quand le JSON contient déjà les erreurs app par app ; un `chown` refusé en root devient un avertissement (le fichier resterait illisible pour l'application) ; un moteur Docker arrêté n'est plus confondu avec un refus de droit ; un dossier `-w` sans `+x` passe par Docker ; les tests vérifient `-u 0`, `--network none`, `--entrypoint python3` et chaque montage.
- Tests : faux `docker` qui reproduit le privilège de root (dossiers rendus inscriptibles) — succès complet avec cinq apps, base SQLite en lecture seule seule cible, docker absent, docker sans droit, aucune image, absence de `--password-stdin` ; tests du propriétaire conservé (fichier existant et compte créé).
- Captures : `apres-compte-admin-docker-{succes,echec}-{1440,390}.png` (`tools/gui_capture/capture_admin_docker.py`).
- `HELPER_VERSION` v36 -> v37, version GUI 2.47 -> 2.48, cache du lanceur 49 -> 50.

**Limite assumée**
- Rien n'a été lancé sur un vrai Ubuntu avec Docker : le faux `docker` simule le privilège de root, pas le moteur. Le nom exact de l'image, le montage des dossiers et le `chown` restent à confirmer par la sortie complète de Steven.


## 2026-12-13 — GUI 2.47 : un code 2 sans texte dit enfin sa cause

**Objectif** : après la 2.46, Steven a relancé le centre de contrôle et vu seulement « Réinitialisation du compte admin en échec : La commande a échoué (code 2). » Aucune ligne `[suite-admin]`, aucune app, aucun dossier.

**Cause exacte**
- Le helper v36 est bien envoyé par le GUI, mais il lance `${INSTALL_DIR}/suite_admin.py`. Cette copie vient du dernier `update` complet et ne connaît pas `--data-dirs`, ajouté avec la carte en 2.45. Python `argparse` refuse l'option, écrit `usage: ...` et `suite_admin.py: error: unrecognized arguments: --data-dirs ...` sur stderr, puis sort en **2**.
- Le helper capture bien ce texte (`2>&1`) et le préfixe `[suite-admin] `. Le parseur ne cherchait que `ERREUR` (pas `error`) : il tombait sur la branche de secours et remplaçait tout par « La commande a échoué (code 2). ».
- Le test `test_un_code_2_argparse_dit_que_suite_admin_est_ancien` reproduit cette sortie exacte.

**Fait**
- `_parse_suite_admin_output(sortie, code, commande)` : sans erreur structurée, la carte affiche la cause probable, la commande distante, le code et les **15 dernières lignes** du serveur. « La commande a échoué (code N). » seul n'est plus jamais la réponse.
- Causes nommées : `suite_admin.py` plus ancien (argparse), helper incomplet (erreur de syntaxe), disque plein, droits refusés, commande absente, dossier distant absent, sortie vide (canal fermé avant le premier écho).
- Avant l'appel, `_ensure_remote_admin_module` vérifie que le `suite_admin.py` utilisé par le helper contient `--data-dirs`. Sinon il envoie la version du GUI au chemin exact (`INSTALL_DIR` ou dossier des scripts), le journalise, et la carte le dit. `HELPER_VERSION` reste comparé et mis à jour par `_ensure_remote_helper_ready`.
- La carte affiche le `HELPER_VERSION` du serveur en cas d'échec, et un bouton « Afficher la sortie complète » ouvre une zone sélectionnable (Ctrl+C, aucun presse-papiers JavaScript) avec la commande, le code et toute la sortie. Elle ne s'affiche que sur un échec.
- `run_fabsuite_ssh.ps1` : `suite_admin.py` ajouté aux fichiers obligatoires du cache. Sans lui, le GUI ne pouvait pas envoyer la version à jour au serveur.
- Le mot de passe généré et `SUDO_PASSWORD` sont masqués (`***`) dans le message, la commande et la sortie complète.
- Tests : code 2 sans sortie, code 2 argparse, 15 dernières lignes, masquage du secret et du sudo, envoi d'un `suite_admin.py` ancien, absence d'envoi quand il est à jour, bouton présent dans les deux cartes.
- Captures : `avant-`/`apres-compte-admin-code2-{1440,390}.png` (`tools/gui_capture/capture_admin_code2.py`).
- Version GUI 2.46 -> 2.47, cache du lanceur 48 -> 49.

**Limite assumée**
- Rien n'a été lancé sur `servlefchr` ni sur un vrai Ubuntu. La sortie argparse, le code 2 et l'envoi du module sont simulés. La cause reste à confirmer par la sortie complète de Steven si le message revient.


## 2026-12-13 — GUI 2.46 : la carte « Compte admin » garde le mot de passe et dit la vraie cause

**Objectif** : Steven a vu « Réinitialisation incomplète : lis les lignes ci-dessus », « Exit code: 2 » et « Réinitialisation du compte admin en échec ». La carte n'affichait pas les lignes, donc ni l'app en échec, ni la cause, ni le mot de passe.

**Cause exacte**
- `suite_admin._reset_json` écrit d'abord `admin_auth.json` avec `_write_json_atomic`, puis appelle `_append_audit`. Si `audit.log` ou son dossier appartient à root, l'append lève `PermissionError` : l'app est classée en erreur alors que le mot de passe est déjà changé. Le mot de passe est alors perdu et le helper dit « incomplète ».
- Le test `test_audit_refuse_garde_le_mot_de_passe_et_la_version` reproduit ce cas : `_append_audit` lève `PermissionError`, le hash est déjà écrit, et la version de session est incrémentée.

**Fait**
- `_reset_json` traite l'audit comme un avertissement : le mot de passe et la version restent valides, `audit_error` est renvoyé, et le CLI sort en 0. La sauvegarde utilise `copyfile` puis `copystat` au mieux : un `chmod` refusé sur `.bak-` ou sur le fichier temporaire ne bloque plus. FabInventory écrit l'audit après le commit, donc un audit refusé ne retire pas le mot de passe.
- Les erreurs de pré-vol du helper (dossier absent, `suite_admin.py` introuvable) sont lues et affichées. Une erreur qui n'est pas un problème de droits (disque plein, base verrouillée) est nommée pour ce qu'elle est.
- `_parse_suite_admin_output` renvoie `apps` (nom, version, état), `errors` app par app et `warnings` pour l'audit. Le message ne reprend plus « lis les lignes ci-dessus ».
- La carte affiche une ligne par fait : « Mot de passe changé pour FabHome (version 2), Fabtrack (version 2). », « Échec pour FabBoard : dossier de données non accessible en écriture (droits root) : /srv/... Propriétaire : root:root (uid 0, gid 0). Action : ... », et « FabHome : audit non écrit : ... ». Le mot de passe reste affiché même en échec partiel.
- Pour un dossier root, l'action donne la commande `sudo chown` exacte et le chemin Docker sans sudo : `docker run --rm -v <dossier>:<dossier> alpine chown -R <uid>:<gid> <dossier>`. Aucun simple « relance avec sudo ».
- Tests : audit refusé mais mot de passe changé, `chmod` refusé, échec partiel (deux apps réussies, une en erreur), `errors` vides, dossier non inscriptible simulé avec dossier/propriétaire/action.
- Captures : `avant-`/`apres-compte-admin-echec-partiel-{1440,390}.png` dans `docs/captures/gui-mode-simple/` (`tools/gui_capture/capture_admin_partial.py`).
- Version GUI 2.45 -> 2.46, cache du lanceur 47 -> 48.

**Limite assumée**
- Rien n'a été lancé sur un vrai serveur Ubuntu ni sur `servlefchr`. Les droits root, l'audit refusé et le dossier non inscriptible sont simulés par des tests et des réponses figées. La commande Docker proposée n'a pas été exécutée ici.


## 2026-12-13 — GUI 2.45 : le lanceur Windows ne peut plus exécuter une vieille copie locale

**Objectif** : Steven a lancé le centre de contrôle et vu « interface v2.37 ·
13/12/2026 » et « Canal non lu », alors que la bêta était en 2.44. Il a cru que
les quatre corrections n'étaient pas arrivées.

**Cause exacte**
- `run_fabsuite_ssh.ps1` téléchargeait le cache, puis calculait `$scriptRoot`
  depuis le dossier du `.ps1`. Dès qu'il trouvait `fabsuite_ssh_gui.py`,
  `fabsuite-ubuntu.sh` et `web\index.html` à côté du lanceur, il exécutait ces
  fichiers locaux sans comparer leur version à celle du cache. Un vieux dossier
  copié à côté du raccourci gagnait donc contre la 2.44. Ces fichiers ne
  connaissaient pas l'info de canal : d'où « Canal non lu ».

**Fait**
- Le lanceur lit `interface vX.YY` dans `web/index.html` du cache et de la copie
  locale. Il garde la plus récente, en comparant deux nombres (`2.100` > `2.99`).
  En cas d'égalité, ou si une version est illisible, le cache gagne.
- Une copie locale plus ancienne est ignorée avec un journal explicite :
  « Copie locale en 2.37 ignoree, interface 2.44 du cache utilisee. »
- Le lanceur transmet à la fenêtre le canal, la source (cache ou dossier local),
  la version réellement exécutée et la version locale ignorée. Le mode simple
  affiche « Canal bêta (lanceur) », « Interface 2.45 utilisée (cache du
  lanceur) — copie locale 2.37 ignorée ». Une déconnexion ne remet plus
  « Canal non lu » à la place de ces informations.
- Tests : `tests/test_launcher_gui_version.py` exécute le vrai script sous pwsh
  (copie locale plus ancienne, plus récente, égalité, versions `2.100`/`2.99`,
  versions illisibles, canal bêta). `tests/test_persistance_connexion.py`
  vérifie que le canal du lanceur reste affiché après une déconnexion. `tests/test_launcher_python_command.py` garde son cache ancien
  pour vérifier le résolveur Python.
- Capture : `avant-`/`apres-version-utilisee-lanceur-{1440,390}.png` dans
  `docs/captures/gui-mode-simple/` (`tools/gui_capture/capture_launcher_version.py`).
- Version GUI 2.44 -> 2.45, cache du lanceur 46 -> 47.

**Limite assumée**
- Le test pwsh tourne sous Linux avec un faux `python` : il vérifie le choix du
  fichier et les variables transmises, pas l'ouverture de la fenêtre Windows.
  Rien n'a été lancé sur le poste de Steven ni sur `servlefchr`.


## 2026-12-13 — GUI 2.44 : quatre faux problèmes du centre de contrôle

**Objectif** : Steven a testé la bêta sur `servlefchr` (Ubuntu 24.04, Docker) et
vu quatre défauts : la suite stable prise pour une « ancienne installation », le
domaine derrière la box signalé à tort, la connexion seulement en mode avancé,
et la case d'alerte de sauvegarde décochée après connexion.

**Fait**
- Ports : `_repair_est_suite` reconnaît FabLab Suite au nom du conteneur, à
  l'image ou au projet compose `fabsuite*`, même quand le dossier diffère. Le
  stable (`~/fablab-suite`) vu depuis la bêta (`~/fablab-suite-beta`) devient
  `running-suite` : « FabLab Suite est déjà en marche sur les ports 3001, 5555,
  5580 et 5590. », avec le dossier et « Mettre à jour la suite ». Aucun rapport
  ne propose plus d'arrêter une suite qui tourne (`old-suite` est traité comme
  `running-suite`). `_repair_container_details` lit aussi l'image.
- Domaine : la comparaison se fait avec l'adresse publique lue sur le serveur,
  jamais avec l'adresse locale. Si l'adresse publique n'est pas lisible, le
  centre de contrôle dit qu'il ne peut pas confirmer, sans conclure. Le
  sous-domaine suit la même règle. Lecture publique mise en cache 60 s : le
  scan et l'ouverture de l'onglet ne relancent pas deux requêtes.
- Connexion : le mode simple affiche une carte « Connexion au serveur » avec
  l'adresse, la clé du poste et « Se connecter ». Le bouton ouvre le même écran
  de connexion, déjà rempli, mot de passe vide. La reprise automatique de la
  2.43 est conservée ; aucun parcours ne demande le mode avancé.
- Alertes : une lecture en échec ne décoche plus la case et ne change plus le
  canal. La case est relue à la connexion, à l'ouverture de l'onglet Alertes et
  au retour depuis le mode avancé ; l'échec s'affiche en clair (« Configuration
  des alertes non lue : … »).
- Tests : `tests/test_simple_repairs.py` (stable sur les quatre ports vu depuis
  la bêta, aucun « ancienne installation », aucun arrêt ; domaine comparé à
  l'adresse publique ; case gardée après échec) et
  `tests/js/persistance_connexion_check.js` (carte du mode simple avec mode
  local gardé). `tests/test_persistance_connexion.py` étendu.
- Captures : `avant-`/`apres-connexion-mode-simple-{1440,390}.png`,
  `avant-`/`apres-problemes-suite-en-marche-1440.png` et
  `avant-`/`apres-alertes-lecture-ratee-1440.png` dans
  `docs/captures/gui-mode-simple/` (`tools/gui_capture/capture_beta_fixes.py`).
- Version GUI 2.43 -> 2.44, cache du lanceur 45 -> 46.

**Limite assumée**
- Rien n'a été lancé sur `servlefchr` ni sur le vrai `192.168.1.65` : les cas
  « suite stable vue depuis la bêta », le domaine NAT et les échecs de lecture
  sont couverts par les tests et des réponses figées, pas par une vérification
  réelle sur le serveur.


## 2026-12-13 — GUI 2.43 : la connexion au serveur est reprise au lancement

**Objectif** : après le webhook, Steven a signalé que la connexion SSH n'était
pas gardée non plus : fermer puis rouvrir la fenêtre oblige à se reconnecter.

**Cause exacte**
- L'identité était bien gardée. Deux `FabSuiteBackend` neufs sur le même
dossier de préférences prouvent que le second relit adresse, identifiant, port,
chemin de clé et mode (`tests/test_persistance_connexion.py`). Le fichier est
`~/.fabsuite_ssh_gui.json`.
- Mais au lancement, personne ne rouvrait la session : la page lisait l'état
(serveur, identifiant, clé, mode), remplissait les champs, puis s'arrêtait. Le
backend n'avait aucune reprise, et la clé n'était jamais essayée sans un clic.
`currentMode` / `sshConnected` restaient donc à « non connecté ».
- Le fichier était écrit en 0644 (umask du poste), alors qu'il dit où est le
serveur et quel compte l'administre.

**Fait**
- `fabsuite_ssh_gui.py` : `demarrer_connexion()`, exposé en
`connexion_au_demarrage()` : une tentative avec la clé déjà posée, sans mot de
passe et sans fenêtre d'alerte. Réponse simple : `connecte`, `injoignable`,
`cle-refusee`, `mot-de-passe-requis`, `cle-absente`, `mode-local`,
`aucun-serveur`. Le fichier local passe en écriture atomique et 0600.
- `web/js/app.js` : une seule règle de relecture au démarrage,
`restaurerPreferencesDuPoste(state)` (champs, mode local/SSH, premier écran,
puis une seule tentative de connexion). Un réglage ajouté plus tard se branche
ici. L'encart d'état gagne une ligne (`simpleConnState`) et un bouton
(`simpleConnRetry`) : « ✓ Connecté à … », « Serveur injoignable : … » +
« Se reconnecter », ou « Se connecter » qui ouvre le formulaire déjà rempli
(mot de passe vide : il n'est jamais gardé).
- Tests : `tests/test_persistance_connexion.py` (deux backends neufs ; clé
présente / clé absente / clé refusée / serveur injoignable / mode local ;
fichier en 0600, sans mot de passe ni condensat SHA-256, SHA-1 ou MD5) et
`tests/js/persistance_connexion_check.js` (six scénarios d'écran, une seule
tentative par lancement).
- Captures : `avant-connexion-perdue-{1440,390}.png` (code de la 2.42) et
`apres-connexion-reprise-{1440,390}.png` dans `docs/captures/gui-mode-simple/`.
- Version GUI 2.42 -> 2.43, cache du lanceur 44 -> 45.

**Limite assumée**
- Rien n'a été lancé sur `servlefchr` : la connexion SSH est simulée (faux
client paramiko, vrai code de connexion), les captures viennent d'une page
locale.


## 2026-12-13 — GUI 2.42 : le webhook enregistré reste visible après relance

**Objectif** : Steven a signalé qu'un webhook Discord enregistré dans
« Alertes de sauvegarde » n'apparaissait plus comme enregistré après un
redémarrage du centre de contrôle.

**Cause exacte**
- Le webhook était bien écrit dans `fabsuite-ubuntu.env` et bien relu par
  `notify-status`. Deux `FabSuiteBackend` neufs sur une fausse installation le
  prouvent (`tests/test_webhook_persistance.py`). Le serveur n'était pas en
  cause.
- La section restait figée sur « Connecte-toi au serveur pour régler les
  alertes. » : `refreshSimpleBackupAlerts` n'était appelée qu'à la connexion,
  et seulement si `currentMode !== "local"`. La page garde sa propre copie du
  mode, initialisée à « local » et jamais mise à jour par la connexion. Quand
  la connexion arrivait avant la lecture de l'état, la section ne relisait
  jamais le serveur.
- Second défaut : `simple_save_backup_settings` écrit l'environnement **puis**
  règle les deux timers. Un timer en échec (sudo absent, par exemple) rendait
  « Enregistrement impossible », alors que le webhook était gardé.

**Fait**
- `web/js/app.js` : la connexion fixe `currentMode = "ssh"` (le backend ne
  connecte qu'en mode SSH) ; `applyBackendState` relit la section quand la
  connexion est déjà là ; une seule phrase `notifySavedState` :
  « ✓ Webhook Discord enregistré sur le serveur. », « ✓ Adresse e-mail
  enregistrée sur le serveur. » ou « Aucune alerte enregistrée sur le
  serveur. ». Le mode simple et la fenêtre « Canaux d'alerte » lisent le même
  texte (nouvelle ligne `healthNotifySavedState`) ; l'adresse n'est jamais
  affichée ni journalisée.
- `fabsuite_ssh_gui.py` : résultat partiel honnête quand un timer échoue
  (`saved: True`, `timer_error`, `timer_service`). L'écran dit « Enregistré :
  les alertes sont gardées sur le serveur. Seule l'heure de … n'a pas pu être
  réglée : … ».
- Tests : `tests/test_webhook_persistance.py` (deux backends neufs, vrai
  helper : le webhook est relu ; le bouton Enregistrer garde le webhook même
  si le timer échoue ; l'adresse ne finit ni dans le journal ni dans une ligne
  de commande), scénarios JS `connexion_avant_etat`, `enregistrement_partiel`
  et `avance_etat` dans `tests/js/simple_backup_check.js`, test du résultat
  partiel côté backend.
- Captures : `avant-` et `apres-webhook-connecte-{simple,avance}-{1440,390}.png`
  dans `docs/captures/gui-mode-simple/`.
- Version GUI 2.41 -> 2.42, cache du lanceur 43 -> 44.

**Limite assumée**
- Rien n'a été lancé sur `servlefchr` ni contre un vrai webhook Discord : la
  connexion SSH et le fichier d'environnement sont simulés, le helper est le
  vrai.


## 2026-12-13 — GUI 2.41 : le compte admin des cinq apps depuis le centre de contrôle

**Objectif** : créer ou réinitialiser le compte admin partagé des cinq apps
depuis le centre de contrôle, sans terminal, même quand aucune app ne tourne.

**Fait**
- `suite_admin.py` : `MIN_PASSWORD_LENGTH = 6`, refus avant toute écriture
  (aucune sauvegarde créée), et option `--data-dirs app=/dossier,…` pour viser
  les vrais dossiers serveur (`FabHome/data`, les autres
  `*/docker-data/data`). Un dossier absent est une erreur : jamais de
  retombée sur `--root`, donc jamais d'écriture au mauvais endroit.
- `fabsuite-ubuntu.sh` : action `reset-suite-admin` qui résout les quatre
  dossiers JSON (`resolve_bind_source_path`), exporte `FABINVENTORY_DB_PATH`,
  puis lance `suite_admin.py auth reset --app all --data-dirs … --generate
  --show-password --json --yes`. Un seul mot de passe pour les cinq apps,
  sortie JSON préfixée `[suite-admin] `.
  - Pré-vol : si un dossier de données manque, refus **avant** la moindre
    écriture. Sans cela, quatre apps changeaient de mot de passe et la
    cinquième échouait : personne ne voyait le mot de passe.
  - `|| code=$?` autour de la capture : `set -e` coupait le script dès que
    `suite_admin.py` sortait en 1, et le JSON (donc le mot de passe) restait
    invisible.
- `HELPER_VERSION` -> `2026-12-13-admin-compte-v36` : sans ce bump, un serveur
  déjà en v35 n'aurait jamais reçu l'action `reset-suite-admin`.
- `fabsuite_ssh_gui.py` : un seul reset à la fois (`_suite_admin_en_cours`),
  et le mot de passe est rendu même sur échec partiel (les apps déjà changées
  restent accessibles).
- `fabsuite_ssh_gui.py` : `suite_admin_state` (connexion + `FABSUITE_OIDC_ENABLED`),
  `_parse_suite_admin_output` et `suite_admin_reset` (timeout 300 s,
  `log_output=False`, aucun mot de passe journalisé ni gardé dans l'état).
- `web/index.html` : carte « Compte admin » montée deux fois (mode simple et
  santé), une seule initialisation. `web/js/app.js` : état, reset, phrases SSO
  et local, succès vert « ✓ C'est fait pour FabHome, … Les sessions ouvertes
  sont fermées : il faut se reconnecter. ». `web/css/app.css` : styles de la
  carte.
- Mot de passe affiché une seule fois dans une zone `readonly` :
  « Sélectionne le texte, puis fais Ctrl+C ». Aucun presse-papiers JavaScript.
- Tests : `CinqBasesTest` (cinq bases, même mot de passe, aucune commande
  lancée, mot de passe court refusé, dossier absent = erreur),
  `test_helper_reset_suite_admin.py` (le vrai bash sur une fausse
  installation : cinq apps, refus avant écriture),
  `test_ssh_gui_suite_admin.py` (commande du helper, parsing, mot de passe hors
  journal, échec partiel, double clic, mode local refusé, SSO, carte dans les
  deux modes, pas de `navigator.clipboard`), et `reset-suite-admin` dans la
  table d'arguments du helper.
- Captures : `apres-compte-admin-simple-1440.png` (mode simple, après le clic)
  et `apres-compte-admin-avance-1440.png` (mode santé). L'avant est
  `apres-mode-simple-1440.png`, sans la carte.
- Version GUI 2.40 -> 2.41, cache du lanceur 42 -> 43.

**Limite assumée**
- Rien n'a été lancé sur un vrai serveur : le reset cinq apps est vérifié en
  local sur un faux dossier d'installation (bases JSON et SQLite), pas sur
  `servlefchr`.
- Le mode SSO est vérifié par le texte et l'état (`FABSUITE_OIDC_ENABLED`), pas
  par une connexion OIDC réelle.

---

## 2026-12-13 — GUI 2.40 : la suite en marche n'est plus une « ancienne installation »

**Objectif** : le mode simple disait que les ports 3001, 5555, 5580 et 5590
étaient « pris par une ancienne installation », alors que c'est le FabLab Suite
stable qui tourne. Un faux problème qui inquiétait Steven.

**Fait**
- `fabsuite_ssh_gui.py` : `_repair_container_details` et
  `_repair_all_container_ports` lisent aussi le dossier de l'installation
  (`com.docker.compose.project.working_dir`). `_repair_port_conflicts` reçoit le
  dossier inspecté et reconnaît la même installation par le dossier **ou** par
  le projet compose (`_repair_chemin_normalise`, `meme_installation`,
  `autre_installation`). Un conteneur de la suite laissé sur ce dossier ou ce
  projet devient `running-suite` : plus aucun arrêt proposé.
- `fabsuite_repairs.py` : `_port_problems` réunit ces ports en une seule
  information, « FabLab Suite est déjà installée et en marche sur les ports
  3001, 5555, 5580 et 5590. », avec la mise à jour comme action
  (`repair="update-suite"`, `command="run_fabsuite_ssh.ps1 -Update"`). Un projet
  ou un dossier qui prouve une autre suite garde le message « ancienne
  installation » et l'arrêt sur accord. Un conteneur dont l'identité est
  inconnue reste une information, jamais une ancienne installation.
- `web/js/app.js` : l'information seule laisse l'encart vert
  (`simple-repair--info` et badge vert « Information »), et le bouton « Mettre à
  jour la suite » amène au bouton d'installation. Aucun bouton d'arrêt.
- Tests : `MemeInstallationPortTest` (même dossier, même projet, identité
  inconnue, autre projet et autre dossier, autre programme) et le scénario JS
  `port_suite` (badge « Information », boutons « Mettre à jour la suite » et
  « Voir le mode avancé », pas d'arrêt).
- Captures : `avant-reparation-port-suite-en-marche-1440.png` (capture
  antérieure du même écran : « déjà pris par une ancienne installation » et
  bouton d'arrêt) et `apres-reparation-port-suite-en-marche-1440.png`
  (information, mise à jour proposée). Les trois autres captures de port sont
  régénérées en 2.40.
- Version GUI 2.39 -> 2.40, cache du lanceur 41 -> 42.

**Limite assumée**
- Aucun vrai serveur avec deux installations ici : la reconnaissance est
  vérifiée par les tests (dossier, projet, identité inconnue), pas par une box
  ni un vrai `docker compose` distant.
- Le libellé « ancienne installation » reste possible quand le projet compose
  et le dossier sont tous deux connus et différents : c'est le cas d'une vraie
  seconde installation, pas du stable.

---

## 2026-12-13 — GUI 2.39 : le mot de passe est le choix normal

**Objectif** : deux corrections vues par Steven. À la première connexion, il a
cru devoir fournir un fichier de clé privée alors que « Mot de passe » suffit.
Et le mode simple criait « Le domaine pointe vers une autre adresse » alors
que son serveur est derrière une box, ce qui est un montage normal.

**Fait**
- `web/index.html` : sous les deux options de « Connexion », une phrase
  visible en permanence : « Le mot de passe sert une seule fois. Ensuite, la
  fenêtre crée sa propre clé pour ce poste : tu n'as plus rien à taper. » Le
  badge « recommandé » de « Clé SSH » disparaît, il contredisait cette phrase.
- `web/index.html` : « Clé SSH » cochée, l'aide du champ dit « Seulement si
  tu as déjà une clé sur ce poste. Sinon, laisse « Mot de passe » : la clé sera
  créée toute seule. » avec le chemin d'exemple. « Mot de passe » cochée,
  l'aide ajoute « C'est normal : ensuite, la clé sera posée automatiquement ».
- `fabsuite_ssh_gui.py` : `_message_cle` rédige le message de succès. Clé
  posée : « C'est bon. La prochaine fois, plus de mot de passe : ce poste a
  maintenant sa clé. » Clé déjà présente : « C'est bon. Ce poste avait déjà sa
  clé : la prochaine fois, plus de mot de passe. » Connexion par clé existante :
  « Ce poste se connecte déjà par sa clé. » La connexion ne change pas : la clé
  est posée et le mot de passe reste en mémoire comme avant. Seul l'écran de
  succès attend « Continuer » quand une phrase sur la clé s'affiche, pour
  qu'elle reste lisible.
- `web/css/app.css` : style sobre de la phrase, en petit sous les options.
- `fabsuite_ssh_gui.py` : `_repair_public_ip` lit l'adresse publique du serveur
  depuis le serveur lui-même (`api.ipify.org`, puis `ifconfig.me`), et refuse
  une adresse privée ou une page d'erreur. `_repair_dns` lit le domaine nu **et**
  le sous-domaine `fabhome.<domaine>` en un seul appel. `_repair_domain` renvoie
  l'adresse publique, `resolves_public`, `reaches_server` (adresse locale ou
  publique), le sous-domaine et les deux noms vérifiés.
- `fabsuite_repairs.py` : le domaine derrière une box n'est plus une alerte.
  L'alerte bloquante ne reste que si le domaine ne résout vers rien, ou s'il
  répond avec une adresse qui n'est ni l'adresse locale ni l'adresse publique.
  Sans Internet, un seul point d'information : rien n'est affirmé. Un
  sous-domaine qui mène ailleurs est signalé à part, en « à surveiller ».
  Le détail dit toujours l'adresse locale, l'adresse publique, puis l'adresse
  du domaine et du sous-domaine.
- `web/js/app.js` : l'encart d'état ne passe plus en rouge pour une simple
  information. Rouge = un point bloquant, orange = à surveiller, vert sinon.
- Tests : `tests/test_first_run.py` (phrase permanente, aide des deux états,
  trois messages de succès), `tests/js/first_run_check.js` aligné. Pour le
  domaine : cas NAT (IP publique différente de l'IP locale, pas d'alerte),
  domaine réellement ailleurs (alerte juste, adresses comparées dans le
  détail), serveur sans Internet (information, aucune alerte bloquante),
  sous-domaine ailleurs, sous-domaine derrière la box, et lecture de l'adresse
  publique sans Internet par le backend. Suite racine : 1363 tests OK
  (5 ignorés), `ruff` OK, `node --check` OK. Le seul échec local est
  `test_suite_cleanup.test_chemin_hors_racine_est_refuse`, bloqué par un
  fichier `/tmp/hors-racine.zip` d'un autre dossier de travail. FabInventory :
  53 modules OK.
- Captures : `apres-premier-ecran-connexion-1440.png` (mot de passe),
  `apres-premier-ecran-connexion-cle-1440.png` (clé SSH), le succès,
  `apres-mode-simple-domaine-box-1440.png` (domaine derrière une box, écran
  vert) et `apres-reparation-domaine-autre-adresse-1440.png` (alerte réelle
  avec les trois adresses).
- Version GUI 2.38 -> 2.39, cache du lanceur 40 -> 41.

**Limite assumée**
- Aucune connexion à un vrai serveur SSH : les captures viennent d'un faux
  `/eel.js` et les messages sont vérifiés par les tests du backend.
- Aucune vraie box ni vrai serveur derrière un routeur : le NAT, l'adresse
  publique et les résolutions DNS sont simulés dans les tests et les captures.
- Derrière une box, le contrôle du certificat HTTPS reste sauté (il compare
  encore l'adresse locale seule). Il ne bloque rien, mais il ne surveille pas
  le certificat public dans ce montage : à traiter dans un lot séparé.

**Reste à faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 41), puis regarder l'écran de
  connexion : la phrase sous les options, l'aide de « Clé SSH » et le message
  après une connexion en mot de passe.
- Sur le serveur derrière la box, lancer une vérification du mode simple :
  aucune alerte sur le domaine ne doit plus apparaître.


---

## 2026-12-13 — Une seule règle de droits dans les cinq apps

**Objectif** : deux profils seulement, visiteur et administrateur. Une fois
admin, la lecture, le filtrage, l'export et l'impression ne redemandent pas le
mot de passe ; seules les écritures gardent le verrou. Un poste de comptoir
n'ouvre aucune lecture de plus que ce qui est déjà public.

**Fait**
- FabBoard : les écritures de slides, médias, réglages, thème et sources sont
  explicitement en `@admin_required` ; l'écran TV, les lectures et le rendu des
  widgets restent publics.
- FabHome : déplacer une carte, réordonner les pages ou les liens et déplacer
  un widget de grille passe en admin ; le tableau de bord et les tuiles restent
  publics.
- Fabtrack : la saisie d'une consommation, d'une mission et d'une étape garde
  `require_poste_ou_admin` ; un visiteur sans poste n'écrit pas. Les exports
  `/export` et `/api/history/export` restent publics.
- PretGo : créer un prêt et enregistrer un retour restent ouverts ; modifier,
  prolonger et supprimer redeviennent admin, comme les exports, les
  statistiques et la tournée.
- FabInventory : `ROLE_TECHNICIEN`, `staff_required` et `is_technicien` sont
  supprimés. La migration 18 convertit les comptes techniciens en
  administrateurs ; un rôle vide ou inconnu est refusé à la connexion. Une
  seule page Comptes crée des administrateurs, sans action sur le compte
  connecté.
- `docs/IDENTITY.md` : la règle des exports est écrite noir sur blanc — un
  seul export public, Fabtrack ; PretGo et FabInventory restent admin.
- Versions : FabBoard 3.21.0, FabHome 1.42.2, PretGo 1.35.0, FabInventory
  2.20.0. Fabtrack reste 2.25.0 (comportement déjà livré). Notes et changelogs
  générés, aucun tag poussé.

**Vérifié**
- Tests : racine, contrat, Fabtrack (208), FabBoard (289), FabHome (347),
  PretGo (505), FabInventory (53 modules) ; `ruff` sur les fichiers changés.
- Captures réelles : `docs/captures/droits/1-fabtrack-poste-declare.png`
  (saisie sur poste déclaré, « Alice Fablab » dans l'en-tête),
  `2-fabboard-sans-admin.png` (écran TV public),
  `3-fabinventory-comptes.png` (page Comptes après fusion).

**Non vérifié**
- Le serveur de Steven, un poste physique et le SSO réel ; la mise en page
  mobile de la page Comptes.

**Prochaine action** : fusionner vers `beta`, puis vérifier sur le serveur
qu'un visiteur ne peut plus écrire dans FabBoard ni FabHome et qu'un ancien
compte technicien FabInventory voit les rapports.

---

## 2026-12-13 — Postes de comptoir Fabtrack et PretGo

**Objectif** : un poste declare par un admin ouvre Fabtrack et PretGo sans mot
de passe ; la personne qui agit se declare, et chaque trace garde la cle
stable, le nom fige et le poste d'origine. Un poste n'ouvre que les ecritures
reversibles et ne cree jamais de session administrateur.

**Fait**
- `comptoir/postes.json` : registre unique, ecrit seulement par
  `comptoir_admin.py` (`list`, `add`, `revoke`, JSON, verrou, ecriture
  atomique), monte en lecture seule dans les deux conteneurs (0644/0755).
- `fabsuite_core/poste.py` : activation signee, deux cookies par application
  (`fabsuite_poste_<app>` 365 j, `fabsuite_poste_personne_<app>` pour la
  journee), `require_poste_ou_admin`, `auteur_trace`, `normaliser_nom`. La
  revocation coupe l'acces a la requete suivante, sans attente.
- Selecteur de profil partage : sur un poste il devient la declaration de la
  personne. Fabtrack propose les preparateurs actifs ; PretGo accepte un nom
  tape librement, propose les noms deja utilises et garde le nom affiche tel
  qu'il a ete saisi. Aucune liste d'adultes, aucun ecran d'administration.
- Traces : `consommations` et `mission_steps` (Fabtrack), `prets` (PretGo :
  modification, prolongation, retour) gagnent `identite_cle`, `identite_nom`,
  `poste_id` et `poste_nom`. Les traces anterieures ne sont pas reecrites.
- Centre de controle : carte « Postes de comptoir » dans l'interface avancee
  (liste, creation, liens d'activation, revocation), fonctions Eel
  `postes_list`, `poste_add`, `poste_revoke`.
- Installation : `docker-compose.yml`, `fabsuite-ubuntu.sh` (dossier comptoir
  cree au premier demarrage, sauvegarde `comptoir/`), `.env.example`,
  `docs/IDENTITY.md` (postes, exports Fabtrack publics, traces).
- Versions : Fabtrack 2.25.0, PretGo 1.34.0, interface 2.38, notes et
  changelogs generes.

**Verifie**
- Captures Chromium reelles du selecteur Fabtrack sur poste declare
  (`docs/captures/postes-comptoir/1-poste-avant-declaration.png`,
  `2-liste-personnes.png`, `3-personne-declaree.png`) et de la carte du centre
  de controle (`carte-centre-controle.png`, donnees d'exemple).

**Non verifie**
- Le serveur de Steven, un vrai poste physique et le mode SSH reel ; le SSO.

**Prochaine action** : fusionner vers `beta`, puis verifier sur le serveur que
la revocation coupe bien la requete suivante.

---

## 2026-12-13 — GUI 2.36 : HTTPS local automatique

**Objectif** : la phase 5e. Cocher « HTTPS local » dans le mode simple suffit :
le serveur fabrique son certificat, l'installe et l'affiche en `https://`, sans
nom de domaine et sans manipulation.

**Fait**
- `fabsuite_tls.py` : un seul certificat `openssl` avec plusieurs noms dans le
  SAN (`localhost`, `127.0.0.1`, `::1`, IP et nom d'hôte), une clé en `0600`
  dans un dossier `0700`, écriture atomique, statut, empreinte SHA-256 et date
  de fin. `status` ne lit jamais le contenu de la clé.
- `fabsuite-ubuntu.sh` : actions `enable-https-local`, `https-local-status`,
  `renew-https-local`, `disable-https-local`, `import-tls-certificate`,
  `install-tls-timer`, `tls-timer-status`, `disable-tls-timer`. Le
  renouvellement recharge Caddy avec `caddy reload` : aucun redémarrage
  visible. `import-tls-certificate` vérifie que la clé correspond au certificat
  avant de l'installer.
- `deploy/caddy/Caddyfile.interne` : blocs `https://:3443` à `3447`, certificat
  manuel multi-SAN, `admin localhost:2019`, `default_sni`. Le cas domaine
  (`Caddyfile.acme`) et le mode local-only ne changent pas.
- `fabsuite_ssh_gui.py` : le mode simple active le HTTPS après l'installation,
  enregistre `TLS_HOST`, désactive Caddy au retour HTTP, lit l'état du
  certificat et expose l'import d'un certificat d'établissement. Le mode
  simple affiche l'empreinte, les noms, la fin de validité, l'avertissement du
  navigateur et le renouvellement automatique.
- `fabsuite_repairs.py` : le certificat local proche de la fin est signalé
  comme les cas 5c, avec « le serveur le renouvelle seul » et un renouvellement
  sans redémarrage.
- Tests : `tests/test_tls_local.py` (SAN multiples, permissions, non-
  régénération, renouvellement, import, clé absente des sorties, validation des
  noms et chemins, Caddy). Suite complète : 1301 tests OK (5 ignorés),
  `ruff` OK, `node --check` OK. Version GUI 2.35 -> 2.36, cache 38 -> 39.
- Captures : choix HTTPS coché, certificat et adresses https, avertissement
  expliqué, empreinte, renouvellement, retour à HTTP, mode avancé avec les deux
  fichiers.

**Limite assumée**
- Aucun vrai serveur SSH, Docker, systemd ni navigateur du réseau local : le
  démarrage réel de Caddy, le timer et l'avertissement du navigateur ne sont
  pas exécutés ici. Le certificat et le Caddyfile sont testés localement avec
  `openssl` et le binaire Caddy.

**Reste à faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 39), puis cocher HTTPS local dans le
  mode simple sur le serveur.
- Accepter l'avertissement dans un vrai navigateur et vérifier que l'empreinte
  affichée correspond à celle du centre de contrôle.
- Vérifier `systemctl list-timers fabsuite-tls.timer`, puis forcer
  `./fabsuite-ubuntu.sh renew-https-local` et constater que Caddy recharge sans
  redémarrer.
- Essayer le retour à HTTP et, si l'établissement en a un, l'import de son
  certificat dans le mode avancé.

---

## 2026-12-12 — GUI 2.35 : sauvegardes et alertes au choix

**Objectif** : la phase 5d. Le mode simple voit une sauvegarde en echec, trop
vieille ou absente ; l'utilisateur choisit d'etre prevenu, sans jamais y etre
oblige.

**Fait**
- `fabsuite_repairs.py` : `backup-failed` (bloque, priorite 80, avant le disque
  plein mais apres un acces casse), `backup-stale` (attention, seuil lu dans
  `FABSUITE_BACKUP_MAX_AGE_DAYS`, repli 7), `backup-none` (information, pas une
  panne) et `backup-broken` (renvoi au mode avance, aucune suppression). Le
  detail technique du marqueur est traduit en francais simple et jamais
  recopie. Une sauvegarde en echec propose une relance unique, sans boucle.
- `fabsuite_ssh_gui.py` : lecture du rapport `report`, du marqueur
  `backup-failed` et du seuil configure. `_repair_run_backup` lance le helper
  une seule fois et journalise `[réparation]`. `simple_backup_settings` lit les
  alertes et les deux heures. `simple_save_backup_settings` enregistre les
  alertes et les deux timers avec un seul bouton ; une case decochee ou
  « aucune alerte » efface explicitement les cibles, un champ de cible vide
  garde la valeur deja enregistree (le webhook Discord existant continue).
- La signature de la derniere alerte vue est gardee dans
  `~/.fabsuite_ssh_gui.json` : une meme panne ne revient pas a chaque
  ouverture, une nouvelle panne si. Aucun secret n'y est ecrit.
- `web/index.html`, `web/js/app.js`, `web/css/app.css` : section « Alertes de
  sauvegarde » dans le mode simple. Case decochee par defaut, trois choix
  (Discord, e-mail, aucune alerte), champ webhook/e-mail, texte avant et apres,
  apercu, bouton d'essai avec raison en clair, heures de sauvegarde et de
  controle, un seul bouton d'enregistrement. L'information de sauvegarde
  absente est bleue, pas rouge.
- Tests : 5d ajoute aux tests du moteur et du backend, nouveau pilote
  `tests/js/simple_backup_check.js` (case decochee, apercu Discord, essai
  reussi, essai refuse, aucun envoi quand la case est decochee, heure invalide).
  Tests de balisage et de rendu. Suite complete : 1281 tests OK (5 ignores),\n  `ruff` OK, `node --check` OK. Version GUI 2.34 -> 2.35, cache 37 -> 38.
- Captures : sauvegarde en echec, trop vieille, absente, case decochee,
  Discord avec apercu, essai reussi, essai refuse.

**Limite assumee**
- Aucun serveur SSH, timer systemd, webhook Discord ni boite e-mail reels :
  l'envoi et le format sont verifies par les tests et les captures, pas
  executes. Le webhook Discord de Steven n'a pas ete rejoue ici.
- La relance de sauvegarde sur un vrai serveur, le timer reinstalle et l'envoi
  e-mail restent a essayer.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 38), puis ouvrir le mode simple.
- Sur le serveur : provoquer une sauvegarde en echec, une sauvegarde trop
  vieille et un serveur neuf, puis verifier les trois bandeaux.
- Cocher « Me prévenir », garder le webhook Discord existant, envoyer un essai
  et verifier le message recu. Refuser volontairement une adresse pour voir la
  raison en clair.
- Regler les deux heures, enregistrer, puis verifier la prochaine execution
  dans le mode avance.

---

## 2026-12-12 — GUI 2.34 : acces, certificat et heure

**Objectif** : les trois familles demandees par Steven pour la phase 5c —
le domaine qui ne repond pas, le certificat HTTPS et l'heure du serveur —
plus Pronote injoignable comme information.

**Fait**
- `fabsuite_repairs.py` : nouveaux cas dans le meme classement. Domaine non
  regle : renvoi au champ du centre de controle, sans reparation. Domaine
  vers une autre adresse : l'adresse est ecrite, rien n'est touche. Routeur
  NPM arrete : relance proposee avec accord. Routeur qui tourne mais suite
  absente : dit sans action. Certificat bientot perime ou expire :
  renouvellement propose avec accord, jamais d'office ; l'expiration est
  expliquee comme « pas une attaque ». Heure decalee de plus d'une minute :
  ecart et consequence dits, resynchronisation proposee. Pronote injoignable :
  information, dernier etat connu, aucune boucle de reessai.
- `fabsuite_ssh_gui.py` : lecture du domaine, de l'IP du serveur, de la
  resolution DNS, du routeur port 81, du conteneur NPM et de la suite
  derriere lui. Le certificat est lu uniquement par `openssl s_client` et
  `openssl x509` : aucune cle privee n'est lue, affichee ni journalisee.
  L'heure est lue par `timedatectl` ou `chronyc`. Pronote est detecte par
  motifs dans les journaux PretGo des dernieres 24 h, sans recopier les
  lignes brutes. Trois reparations avec accord : `restart-router`,
  `renew-cert` (certbot puis relance du routeur en secours) et
  `resync-time` (NTP puis nouvel ecart affiche).
- `web/js/app.js` : boutons « Relancer le routeur », « Renouveler le
  certificat » et « Resynchroniser l'heure », textes de progression adaptes,
  et l'identifiant du probleme transmis au backend.
- Tests : `tests/test_simple_repairs.py` (62 tests) couvre chaque cas, dont
  l'absence de cle privee et de mot de passe dans le journal, et la
  non-repetition d'une reparation echouee. Suite complete a relancer.
  Version GUI 2.33 -> 2.34, cache 36 -> 37.
- Captures : domaine non regle, domaine vers une autre adresse, routeur
  arrete, certificat bientot perime, certificat expire, heure decalee avant
  et apres, Pronote injoignable.

**Limite assumee**
- Aucun serveur SSH, Docker, NPM, domaine public ni Pronote reel : les
  lectures et les commandes sont construites et verifiees par les tests,
  pas executees. Le renouvellement certbot et la resynchronisation d'heure
  restent a essayer sur le serveur.
- Le certificat HTTPS local automatique et les sauvegardes restent hors
  perimetre.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 37), puis ouvrir le mode simple.
- Sur le serveur : verifier le domaine non regle, un domaine qui pointe
  ailleurs, le routeur arrete, puis un certificat bientot perime ou expire.
- Decaler l'heure de plus d'une minute, verifier l'ecart affiche, accepter la
  resynchronisation et lire le nouvel ecart.
- Couper Pronote et verifier que le bandeau parle d'une information, pas
  d'une panne du serveur.

---

## 2026-12-12 — GUI 2.33 : moteur absent et port deja pris

**Objectif** : les deux cas demandes par Steven pour la phase 5b — le moteur
des applications n'est pas installe, et un port est deja occupe.

**Fait**
- `fabsuite_repairs.py` : deux nouveaux cas dans le meme classement de
  gravite. `docker-missing` est auto : le moteur est installe, puis la
  verification reprend. Si les droits manquent, le probleme devient une
  ligne exacte a lancer par un administrateur, jamais une erreur brute.
  Les ports sont classes en trois : ancienne installation de la suite
  (arret propose, jamais d'office), autre logiciel (port libre choisi et
  ecrit, adresses mises a jour), ou programme inconnu (rien n'est touche).
- `fabsuite_ssh_gui.py` : lecture de `docker ps -a` pour tous les conteneurs,
  lecture de `ss -ltnp` pour les processus de l'hote, choix d'un port libre
  qui n'est ni configure ni deja en ecoute, arret propre par `docker stop`,
  changement de port dans `fabsuite-ubuntu.env` puis recreation de
  l'application par `docker compose up -d --no-build`. Aucune suppression,
  aucune base touchee. `simple_repair_scan(force=True)` permet de relancer
  l'installation apres avoir lance la ligne a la main.
- `web/js/app.js`, `web/css/app.css` : bouton adapte a chaque reparation
  (« Arreter l'ancienne installation », « Choisir un port libre »), ligne de
  commande lisible, bouton « J'ai lance la ligne, reverifier », et mise a jour
  de « Vos adresses » apres un changement de port.
- Tests : `tests/test_simple_repairs.py` (38 tests, dont le port choisi jamais
  deja pris, l'absence de `rm`/`down` dans les commandes, et l'installation
  qui ne tourne pas deux fois). Suite complete : 1232 tests OK (5 ignores).
  Version GUI 2.32 -> 2.33, cache 35 -> 36.
- Captures : moteur installe, moteur sans droits, port tenu par une ancienne
  installation, port tenu par Apache avec adresses sur 4001, port inconnu.

**Limite assumee**
- Aucun serveur SSH reel ni Docker reel : les commandes sont construites et
  verifiees par les tests, pas executees sur un serveur. L'installation
  `prepare-host` et la recreation `docker compose` restent a essayer.
- Le port libre est choisi a partir du port d'origine + 1000, puis 20000, en
  evitant les ports configures, les ports Docker et les ports en ecoute. Un
  port tenu par un programme invisible sans droits administrateur reste
  « inconnu » et n'est pas touche.
- Reseau, domaine, certificat HTTPS local, sauvegardes, heure du serveur et
  Pronote restent hors perimetre.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 36), puis ouvrir le mode simple.
- Sur un serveur sans Docker : verifier l'installation automatique, puis le
  cas sans droits avec la ligne exacte.
- Occuper le port 3001 avec Apache, puis verifier que le bandeau propose 4001,
  que FabHome redemarre sur 4001 et que « Vos adresses » change.
- Laisser une ancienne installation sur le port 3001 : verifier que le
  conteneur est nomme et que l'arret attend l'accord.

---

## 2026-12-12 — GUI 2.32 : le mode simple repare ce qui est sur

**Objectif** : quand quelque chose ne va pas, reparer tout seul ce qui est
reparable sans risque, sinon dire quoi faire en une phrase.

**Fait**
- `fabsuite_repairs.py` : moteur de verification pur. Il classe les problemes
du plus grave au moins grave, rend un seul probleme principal et les autres
en une ligne. Six cas : moteur des applications arrete, mauvais moteur,
application arretee ou muette, redemarrage au boot, disque presque plein,
ports partages. Chaque message dit la cause, la consequence et l'action.
- `fabsuite_ssh_gui.py` : `simple_repair_scan` lit le moteur, les conteneurs,
les reponses HTTP locales, le disque, les ports et l'uptime, puis execute les
reparations sures une seule fois. `simple_repair_action` ne redemarre une
application qu'apres l'accord de l'ecran. Le moteur retenu est ecrit dans
`fabsuite-ubuntu.env` avec une copie de sauvegarde. Aucune base n'est touchee,
aucune donnee n'est supprimee.
- `web/index.html`, `web/js/app.js`, `web/css/app.css` : bandeau de reparation
avec un probleme en grand, les autres en une ligne, un bandeau vert quand la
reparation a reussi, et un bouton « Redemarrer les applications » quand il
faut demander. Le scan part a l'ouverture du mode simple et apres chaque
action.
- Tests : `tests/test_simple_repairs.py` (17 tests : detection, ordre,
messages, rendu JS, et la preuve qu'une reparation echouee ou qui laisse le
probleme en place n'est pas relancee). Version GUI 2.31 -> 2.32, cache du
lanceur 34 -> 35.
- Captures : reparation automatique, decision (disque plein), plusieurs
problemes, telephone.

**Limite assumee**
- Aucun serveur SSH reel : les lectures et les reparations sont simulees dans
les tests et les captures. Le demarrage du moteur et le changement d'adresse
sont verifies par les commandes construites, pas executes sur un vrai Docker.
- Le redemarrage d'une application qui tourne mais ne repond plus demande
l'accord de l'ecran ; une application deja arretee est relancee une fois.
- Reseau, domaine, sauvegardes, heure du serveur et Pronote restent hors
perimetre (phase 5b).

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 35), puis ouvrir le mode simple.
- Provoquer un cas sur : arreter le moteur des applications, ou arreter
Fabtrack, ou remplir le disque. Verifier que le bandeau dit la cause et que
la reparation ne tourne qu'une fois.
- Verifier le cas des deux moteurs : le GUI doit garder celui qui voit la
suite et l'ecrire dans `fabsuite-ubuntu.env`.

---

## 2026-12-12 — GUI 2.31 : cle SSH automatique et raccourci du bureau

**Objectif** : ne plus ressaisir le mot de passe, et ouvrir la fenetre en
double-clic sans retenir de commande.

**Fait**
- `fabsuite_ssh_gui.py` : apres une premiere connexion par mot de passe, le
  GUI cree une cle Ed25519 dediee dans le profil du poste, puis ajoute sa
  moitie publique a `~/.ssh/authorized_keys` du serveur. Le script distant
  utilise `grep -qxF` et `>>` : aucune ligne existante n'est ecrasee, aucune
  cle n'est dupliquee. La moitie privee ne quitte jamais le poste.
- Si la cle est posee (ou deja presente), la connexion suivante utilise la
  cle. Si elle ne peut pas etre posee, la session continue avec le mot de
  passe et l'ecran le dit sans alarmer. Le mot de passe reste accepte cote
  serveur.
- `web/index.html`, `web/js/app.js`, `web/css/app.css` : phrase de confort sur
  l'ecran de succes, puis proposition unique « Poser un raccourci sur le
  bureau » dans le mode simple. Sur Windows seulement, avec « Plus tard ».
  Le raccourci met a jour le meme fichier `.lnk` et lance le lanceur avec
  `-Update` : il va toujours chercher la derniere version.
- Tests : `tests/test_ssh_key_install.py` (12 tests, dont un vrai `bash` qui
  prouve qu'une cle existante n'est jamais ecrasee et qu'un fichier sans
  saut de ligne final reste lisible), `tests/test_first_run.py` et
  `tests/test_simple_setup.py` etendus. Version GUI 2.30 -> 2.31, cache du
  lanceur 33 -> 34.
- Captures : cle posee, cle impossible, raccourci propose, raccourci existant,
  telephone.

**Limite assumee**
- Aucun serveur SSH reel : la pose de cle est testee avec un faux client et
  un vrai `bash` local. Aucun `.lnk` n'est cree sur un vrai Windows ; le
  script PowerShell est verifie par lecture et par test.
- La cle est dediee au GUI (`fabsuite_ed25519`), pas la cle personnelle de
  l'utilisateur : aucune cle existante n'est modifiee.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache 34), se connecter une fois par
  mot de passe, verifier la phrase, puis fermer et rouvrir : la connexion
  doit se faire sans mot de passe.
- Cliquer « Poser un raccourci sur le bureau », puis double-cliquer l'icone.
  Verifier que la fenetre s'ouvre et que le lanceur recupere la derniere
  version.

---

## 2026-12-12 — GUI 2.30 : adresses, encart d'etat et mode local honnete

**Objectif** : apres la mise en route, voir les cinq adresses de la suite et
savoir en un coup d'oeil si tout va bien ou si une mise a jour attend.

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` : bloc « Vos adresses »
  dans le mode simple, cinq lignes dans l'ordre FabHome, Fabtrack, PretGo,
  FabBoard, FabInventory. Chaque ligne donne le nom, l'adresse et un bouton
  « Ouvrir » qui passe par `simple_open_url` (navigateur du poste, pas la
  fenetre du centre de controle). Bouton « Copier la liste » : une adresse par
  ligne, en texte simple.
- Encart d'etat en haut : vert « Tout va bien, la suite est a jour. » avec la
  date de la version active ; ambre « Une mise a jour est disponible. » avec
  ce qu'elle apporte et un lien vers le bouton unique ; rouge avec la raison
  en une phrase, le detail restant dans le bandeau existant. Un blocage passe
  avant une mise a jour.
- Mode local honnete : nouvelle valeur `local-only`. Le GUI ecrit
  `FABSUITE_BIND_IP=127.0.0.1` et les cinq ports de `docker-compose.yml`
  suivent `${FABSUITE_BIND_IP:-0.0.0.0}`. Les autres postes ne joignent plus
  la suite. Le mode reseau (`local`) garde le comportement precedent. Un
  serveur neuf sans cle ni domaine propose `local-only` ; une installation
  existante sans cle reste en reseau pour ne pas changer son fichier.
- `fabsuite_ssh_gui.py` : `simple_addresses` (local-only, reseau, HTTPS local,
  domaine) et `simple_open_url` (http/https seulement). `simple_plan` renvoie
  les adresses.
- Tests : `tests/test_simple_addresses.py` (11 tests : adresses des quatre
  modes, refus des URL non http, navigateur, bind IP, compose, ecriture du
  fichier) et `tests/test_simple_setup.py` etendu (52 tests au total avec le
  pilote Node : adresses, copie, ouverture, encarts vert/ambre/rouge). Version
  GUI 2.29 -> 2.30, cache du lanceur 32 -> 33.
- Captures : six nouveaux etats (adresses local, domaine, local seulement,
  encart vert, encart mise a jour, telephone).

**Limite assumee**
- Aucun Docker ni SSH reel ici : la preuve « local-only » est le rendu du
  compose et l'ecriture de `FABSUITE_BIND_IP`, pas une execution sur le
  serveur.
- En mode local-only, les liens ne repondent que sur le serveur. Le GUI le dit
  dans le bloc ; ouvrir l'adresse depuis un autre poste echouera.
- Le certificat HTTPS local et le routeur du domaine restent manuels.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache schema 33), puis essayer le mode
  local sur le serveur : depuis un autre poste, les cinq adresses doivent
  refuser la connexion. Revenir ensuite en reseau pour les collegues.

---

## 2026-12-12 — GUI 2.29 : mise en route en un seul geste

**Objectif** : apres la connexion, un debutant choisit l'exposition et la
connexion, puis appuie sur un seul bouton qui installe ou met a jour.

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` : section « Mise en
  route » dans le mode simple. Trois expositions (local, HTTPS local, nom de
  domaine) avec une phrase simple chacune et un « En savoir plus » ; deux
  connexions (compte admin local, SSO). Le SSO non configure est affiche
  desactive avec une phrase honnete, et le compte local reste disponible.
- Un seul bouton : « Installer la suite », « Mettre a jour la suite »,
  « Appliquer les choix » ou « Tout est a jour » selon l'etat lu sur le
  serveur. L'ancien bouton « Mettre a jour » du mode simple est retire ;
  l'interface avancee garde tous ses boutons.
- Deroule visible : etape en francais simple, barre de progression, puis
  « C'est pret » ou une phrase d'echec avec l'action a faire. L'avertissement
  « les applications vont redemarrer, comptez une minute » est affiche avant
  l'action.
- `fabsuite_ssh_gui.py` : `simple_plan` (installe, mise a jour disponible,
  exposition, SSO) et `simple_install_update` (choix, fichiers, audit, puis
  install ou update ; redemarrage seulement si les choix changent). Les
  echecs sont traduits en une phrase et une action.
- Tests : `tests/test_simple_setup.py` (29 tests : balisage, pilote Node,
  ordre impose, refus du SSO non configure, messages d'echec). Version GUI
  2.28 -> 2.29, cache du lanceur 31 -> 32.
- Captures : huit nouveaux etats dans `docs/captures/gui-mode-simple/`.

**Limite assumee**
- Le mode « local » reste joignable sur le reseau du FabLab : le centre de
  controle ne sait pas encore limiter la suite a un seul poste. L'interface
  le dit dans « En savoir plus » au lieu de le promettre.
- Aucun test contre un vrai serveur SSH ni un vrai Docker : l'ordre et les
  messages sont testes avec des methodes simulees.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache schema 32), puis essayer la mise
  en route sur le serveur : exposition locale, compte admin, puis SSO si le
  serveur est configure.

## 2026-12-12 — GUI 2.28 : premier ecran, serveur existant ou guide

**Objectif** : le centre de controle devient la seule porte d'entree, meme
sans serveur. Au premier lancement, deux choix seulement.

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` : premier ecran affiche
  seulement si aucun serveur n'est enregistre. « J'ai deja un serveur » ouvre
  l'ecran de connexion ; « Je n'en ai pas encore » ouvre un guide en quatre
  etapes (Ubuntu, adresse IP, SSH, noter l'adresse), avec « ce que tu dois
  voir » et « ou verifier » a chaque etape, puis retour a la connexion avec
  l'adresse notee.
- `fabsuite_ssh_gui.py` : `test_ssh_connection` (lecture seule) classe quatre
  echecs distincts : injoignable, SSH ferme, identifiants refuses, droits
  insuffisants. Au succes seulement, l'adresse et le compte sont enregistres
  et la session s'ouvre.
- Identite SSH (hote, utilisateur, port, methode, chemin de cle) desormais
  enregistree dans `~/.fabsuite_ssh_gui.json`. Le mot de passe n'y est
  jamais ecrit : il reste en memoire pour la session ; l'ecran propose la cle
  SSH et le dit.
- Mode simple et interface avancee inchanges : le premier ecran s'ajoute
  devant.
- Captures : dix nouveaux etats dans `docs/captures/gui-mode-simple/`.
- Tests : `tests/test_first_run.py` (21 tests : balisage, pilote Node,
  classement des echecs, config sans mot de passe). Version GUI 2.27 -> 2.28,
  cache du lanceur 30 -> 31.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache schema 31), puis essayer le
  premier ecran sur une machine sans configuration : adresse, identifiant,
  mot de passe ou cle.

**Prochaine action** : valider la connexion reelle et le guide sur le serveur,
puis passer a la phase suivante (exposition des applications).

## 2026-12-12 — GUI 2.27 : quelle version est active, et laquelle est la plus recente

**Objectif** : dans le mode simple, comprendre d'un coup d'oeil quelle version
est active et laquelle des deux (stable ou beta) est la plus recente.

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` : sous le nom de la
  suite, « Version active en ce moment : ● Stable du 12/12 » (pastille verte ou
  ambre), puis « Stable du 12/12 · Beta du 11/12 -> la plus recente : Stable »,
  puis une phrase qui dit ce que cela implique. La version non active reste
  lisible mais plus discrete. Aucun tableau.
- Ecart dit en clair : « La beta a 3 nouveautes que le stable n'a pas encore »,
  « Les deux versions sont identiques » ou « La beta n'est pas installee ».
  Sans date lisible, la version seule est affichee ; rien n'est invente.
- `fabsuite_ssh_gui.py` : `beta_status` lit, dans le meme appel SSH et sans
  ecrire, la date du commit installe et le nombre de commits d'avance de chaque
  cote (`rev-list --count`), plus la presence de chaque installation. Une
  installation absente n'a pas de date.
- Le mode simple informe seulement : changer de canal reste dans l'onglet
  « Canal beta », inchange.
- Captures : trois nouveaux etats dans `docs/captures/gui-mode-simple/`.
- Tests : date et ecart couverts par le pilote Node et par
  `GuiBetaStatusTest` (dont « la lecture ne modifie rien »). Version GUI
  2.26 -> 2.27, cache du lanceur 29 -> 30.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (cache schema 30), puis se connecter en
  SSH : les dates des deux canaux viennent du serveur.

**Prochaine action** : verifier sur le serveur que le stable et la beta sont
bien dates, puis passer a la phase 2.

## 2026-12-12 — GUI 2.26 : mode simple par defaut, journal visible, interface avancee intacte

**Objectif** : un collegue qui n'a jamais vu la suite doit comprendre le centre
de controle. Le journal quitte son onglet : les cinq dernieres lignes restent
visibles et un probleme s'affiche en haut, en clair, avec l'action a faire.

**Fait**
- `web/index.html`, `web/css/app.css`, `web/js/app.js` : mode simple affiche par
  defaut (nom, canal, version ; ligne d'etat ; « Mettre a jour » et
  « Sauvegarder » ; cinq lignes de journal et « tout afficher »).
- Bandeau de probleme : cause et action en une phrase, lignes d'erreur du
  journal, lien vers l'interface avancee. Jamais une ligne de journal seule.
- Case « Interface avancee » dans le mode simple et au bas du menu : sept
  rubriques et tous les boutons inchanges. Choix memorise dans `localStorage`
  (`fabsuite.modeAvance`).
- Aucun appel backend ajoute : le mode simple lit `health_report`,
  `beta_status` et le journal deja en memoire, et declenche les actions
  existantes (`action_update` ou `action_install_beta`, `action_backup`).
- Captures Playwright et script de regeneration :
  `docs/captures/gui-mode-simple/`, `tools/gui_capture/capture_gui.py`.
- Tests : `tests/test_gui_simple_mode.py` (14 tests, pilote Node) ;
  `tests/js/fake_dom.js` synchronise `className`/`classList` et `innerHTML`,
  ajoute `localStorage`. Version GUI 2.25 -> 2.26, cache du lanceur 28 -> 29.

**Reste a faire (Steven)**
- Relancer le lanceur avec `-Update` (le cache passe en schema 29) et ouvrir une
  connexion SSH : le mode simple lit l'etat une fois connecte.
- La « date de version » affichee est celle de l'interface (v2.26, 12/12/2026).
  La date de la version installee sur le serveur n'est pas exposee par les
  appels actuels : elle demande une lecture serveur, hors de cette couche.

**Prochaine action** : valider le mode simple sur le serveur, puis passer a la
phase 2 (commande unique d'installation).

## 2026-12-12 — L'audit serveur suit le socket Docker de la suite

**Objectif** : l'audit visait `/var/run/docker.sock` alors que la suite tourne
sur le socket snap. Le rapport s'arretait sur `docker ps` avant les autres
sections.

**Fait**
- `fabsuite-ubuntu.sh` : `resoudre_socket_docker_audit` lit d'abord
  `DOCKER_HOST` (variable puis fichier), ignore le chemin par defaut, puis
  cherche `/run/snap.docker/docker.sock`, `/var/run/docker.sock`,
  `$XDG_RUNTIME_DIR/docker.sock` et le contexte du CLI Docker. Le socket
  retenu et sa source sont affiches une fois.
- Un moteur injoignable affiche « Moteur Docker injoignable », la cause en
  francais et la reparation (fichier d'environnement, commande de lecture,
  sans sudo). L'audit continue avec les ports, les liens inter-apps, les
  sauvegardes, les timers et les notifications, puis sort en code 0.
- `HELPER_VERSION` -> `2026-12-12-audit-socket-v35`. Aucun tag ni release.
- Tests : `tests/test_audit_docker_socket.py` (6 : variable, fichier, socket
  present, chemin par defaut remplace, contexte Docker, rapport degrade).
  Aucun vrai moteur Docker n'est requis.

**Non verifie**
- Aucun acces au serveur `servlefchr` : le socket snap et le rendu reel sur
  la machine de Steven restent a confirmer apres deploiement du helper v35.

**Prochaine action** : fusionner la PR vers `beta`, puis relancer
« Audit server » sur `servlefchr`.

## 2026-12-12 — Flux beta -> main : la beta installe beta et refuse une branche decalee

**Objectif** : depuis la PR #300, le canal beta installait le `main` du moment ;
la beta doublait le stable au lieu de le precéder. `main` redevient le stable,
`beta` devient l'integration.

**Fait**
- Branche `beta` remise sur `main` (avance rapide) : elle n'avait aucun commit
  propre, aucun contenu perdu.
- `fabsuite_beta.sh` et `fabsuite_beta.py` : source `beta` ; le preflight publie
  `beta_branche_etat`, le retard et l'avance ; `prepare` et `install` refusent
  une beta en retard, divergente ou absente avant toute copie (code 6).
- Messages du GUI en francais : cause (N commits) et action « ouvrir une PR
  main -> beta et la fusionner » sur GitHub, sans ligne de shell. Une ancienne copie du GUI ne contourne pas
  le refus : le script refait le controle.
- Docs : README (schema PR -> beta -> main), `docs/CANAL_BETA.md` (flux,
  garde-fou, commande de mise a jour), `INSTALL_UBUNTU.md` (deux canaux).
- Tests : 107 tests du canal beta, dont beta a jour, en retard, divergente,
  absente, et un depot git local reel pour les deux cas de refus.
- Tags et releases restent sur `main`. Aucune installation, aucun redemarrage
  sur le serveur.

**Reste a faire (Steven)**
- Viser `beta` pour les PR de travail ; avant un chantier, remettre `beta` sur
  le `main` a jour.
- Proteger `beta` avec les memes controles que `main` : commande dans
  `docs/CANAL_BETA.md` (le jeton disponible ne modifie pas la protection).

**Prochaine action** : ouvrir une PR vers `beta`, puis « Installer la beta ».

## 2026-12-11 — PretGo 1.33.8 : le retard affiché est le vrai retard

**Objectif** : l'accueil affichait « 17j » en rouge pour le prêt #423, en retard
de quelques heures seulement. 17 était le nombre de jours depuis l'emprunt, pas
le retard. La pastille doit dire le retard réel, et l'ancienneté ne doit plus
jamais être rouge.

**Fait**
- `PretGo/utils.py` : `retard_pret(pret)` calcule le retard sur l'échéance
  (date de retour prévue, durée en heures ou en jours) et renvoie `(False, 0)`
  pour la longue durée, le type « aucune » et les lignes incomplètes.
  `format_retard()` produit le libellé court « 45min », « 6h », « 3j ».
- `PretGo/templates/index.html` : la colonne « Durée » affiche le retard réel en
  rouge (`badge-urgent`) quand le prêt est dépassé, l'ancienneté en gris sinon.
- `PretGo/templates/retour.html` : la bordure de la carte suit le même calcul —
  rouge au-delà de 24 h de retard, orange en deçà, aucune bordure sinon. La
  pastille de la carte utilise le même helper.
- `PretGo/tests/test_retard_affichage.py` : 13 tests (calcul, cas limites,
  rendu de l'accueil et de la page des retours).
- Version 1.33.8, note de version, changelog README, README racine.

**Vérifié**
- Suite PretGo complète : 435 tests OK. `ruff` OK. Changelog et notes à jour.
- Rendu réel (Playwright, Chromium) de l'accueil et de la page des retours avec
  un prêt ancien non échu, un prêt en retard de quelques heures et un prêt
  longue durée.

**Non vérifié**
- Firefox, Safari et un vrai écran tactile : Chromium seulement.
- Le type « aucune » reste compté dans le badge d'alertes (durée d'alerte
  admin, comme l'annonce le formulaire) : seule la couleur de l'accueil et de
  la page des retours change.

---

## 2026-12-11 — PretGo 1.33.7 : les actions de l'en-tête respirent

**Objectif** : Steven trouve les boutons d'action trop collés — « Nouveau pret,
Retour, Alerte, Code barre, Admin ». Augmenter l'écart horizontal, régulier et
identique entre chaque bouton, sans toucher aux libellés, aux icônes de 20 px,
aux couleurs, à la hauteur, ni au logo, aux onglets et au bloc Connexion.

**Fait**
- `PretGo/static/css/style.css` : `.pg-actions` passe d'un écart de 2 px à
  **6 px**. Le tiroir vertical garde son écart de 6 px : rien ne change sous
  1440 px.
- `tests/e2e/test_pretgo_entete.py` : scénario `entete-ecart-actions` (6 px
  entre chaque action à 1920 et à 1440 px, hauteur de 32 px, une seule ligne,
  aucun chevauchement).
- Version 1.33.7, note de version, changelog README, README racine, règle 1.13
  de `docs/STYLE-FABSUITE.md`, cache CSS.

**Mesures** (Playwright, Chromium, base de test à 6 actions)
- Espace libre à 1440 px avec l'écart de 2 px : 53 px sans pastille, 25 px avec
  « 3 », 8 px avec « 99+ ». Chaque pixel d'écart coûte 5 px (5 gouttières).
- Écart retenu 6 px : 0 px de débordement à 1920 et 1440 px, y compris avec
  la pastille « 99+ » (il reste 2 px). À 7 px, la pastille « 99+ » déborde
  déjà de 3 px ; à 8 px, de 8 px. Sans pastille, 12 px tiendraient.
- 1366 px : la barre est repliée, hamburger affiché, tiroir vertical intact.

**Non vérifié**
- Firefox, Safari et un vrai écran tactile : Chromium seulement.
- La pastille « 99+ » est posée par le test : le compteur du serveur vaut 0 sur
  la base de test.

---

## 2026-12-11 — La beta part toujours du `main` du moment (GUI 2.25)

**Objectif** : la branche distante `beta` se figeait entre deux fusions.
`prepare` faisait `fetch origin beta` puis `merge --ff-only` : la beta
installait donc du code plus ancien que le stable, ce qui avait casse le
reseau FabHome le 11/12/2026. Le depot disait aussi a tort que GitHub
supprime `beta` a chaque fusion.

**Fait**
- `fabsuite_beta.sh` : `BRANCHE_SOURCE="main"`. `prepare` recupere `main`
  (`fetch origin main`, puis `merge --ff-only` ou `checkout -B main
  FETCH_HEAD`), et le journal affiche `code: beta sur main, commit <sha>`.
  L'argument `beta` reste accepte pour une ancienne copie du GUI et designe
  `main` ; toute autre valeur est refusee avant tout appel git.
- `preflight` publie `beta_branche_cible=main` et le SHA de `main` dans
  `beta_distant_commit` : « Bêta déjà à jour » compare donc la beta au `main`
  du moment. La ligne `beta_branche`, `branche_beta_absente`,
  `message_branche_absente` et la confirmation `beta_confirm_main`
  disparaissent : une seule source, plus de branche a maintenir.
- `docs/CANAL_BETA.md` : la phrase « GitHub supprime `beta` a chaque fusion »
  est remplacee par la section « Source du code : `main` », qui decrit le
  comportement reel et le SHA journalise. Le bandeau explique qu'il vient du
  code de `main`, et le cache du lanceur passe a 27 dans la doc.
- Version : GUI 2.24 -> **2.25** ; cache du lanceur 26 -> **27**. Aucune des
  cinq applications ne change de version.

**Tests**
- `PrepareSourceMainTest` (git reel, depot local) : `beta` est en retard sur un
  ancien commit et `main` a avance ; apres `prepare`, le dossier beta est sur
  le commit de `main`, sur la branche `main`, et le journal donne ce SHA.
  Installation neuve verifiee de la meme facon.
- `PrepareBrancheTest` : `prepare` sans argument et `prepare beta` clonent
  `main` ; branche `main` absente dite comme telle, pas comme un reseau coupe ;
  branche inconnue refusee avant tout appel git.
- `RefusBetaTest` : `branche_a_installer` rend `main` quel que soit l'etat de
  `beta` ; le GUI n'envoie plus `beta_confirm_main`.
- Garde beta (`refuser_si_pas_beta`) et plages 10.83.21 a 25 inchangees ;
  `ReseauxBetaTest` passe toujours.

**Verifie**
- `tests/test_beta_channel.py` sur `servlefchr` (copie dans `/tmp`, python3
  3.12, bash reel) : 100 tests OK.
- `ruff check` sur les fichiers touches : OK ; `bash -n fabsuite_beta.sh` : OK.

**Non verifie**
- Un clic reel dans le GUI 2.25 : la prochaine installation sera suivie avec
  les memes commandes que le bouton, sans redemarrer le stable ni la beta.
- La suite racine complete hors CI : la copie de test n'a ni Flask ni le
  module `support_env` du lanceur de tests.

**Prochaine action** : relancer le lanceur Windows (cache 27), puis
« Installer la bêta » doit afficher dans le journal
`code: beta sur main, commit <sha>`.


## 2026-12-11 — La beta demarre meme sur une branche beta ancienne (GUI 2.24)

**Objectif** : « Installer la bêta » a rendu « le service FabHome ne demarre
pas ». Le journal ne nommait pas la cause ; le serveur la donnait.

**Cause** : la beta venait de passer sur la branche `beta` (`15ce0ab`), plus
ancienne que la correction des sous-réseaux. Sa surcouche FabHome n'a pas de
section `networks`, compose reprend 10.83.1.0/24, deja pris par le stable, et
echoue : « invalid pool request: Pool overlaps with other one on this address
space ». Le conteneur `fabhome-beta` a ete arrete par `compose up`, puis la
creation du reseau a echoue.

**Fait**
- `fabsuite_beta.sh` : `sous_reseau_beta` (21 a 25 par application) et
  `fragment_reseaux_beta`, un fragment compose ecrit dans
  `${XDG_CACHE_HOME:-~/.cache}/fabsuite-beta/`, passe apres les fichiers du
  dossier beta. Le dossier beta reste intact ; toute branche beta, meme
  ancienne, demarre sur sa propre plage.
- Tests : `ReseauxBetaTest` (sous-réseau par application en bash reel,
  fragment ecrit, `compose_app` passe le fragment, plages disjointes du stable
  et accord entre le script et les surcouches du depot).
- Version : GUI 2.23 -> **2.24** ; cache du lanceur 25 -> **26**.
  `docs/CANAL_BETA.md` explique le fragment et l'incident.

**Verifie**
- Reprise sur `servlefchr` avec la commande exacte du bouton : le reseau
  `fabsuite-beta-fabhome_default` est cree en 10.83.21.0/24, `fabhome-beta`
  redemarre sain, les quatre autres restent sains.
- `curl` sur les cinq ports beta ; le stable n'est ni arrete ni recree.

**Non verifie**
- Un clic reel dans le GUI 2.24 : la reprise a ete faite avec les memes
  commandes que le bouton, pas depuis la fenetre.

## 2026-12-11 — Deux questions dans la fenêtre de configuration (GUI 2.23)

**Objectif** : dans le centre de contrôle, une bande **Exposition** à trois
boutons (un seul actif) et une liste **Connexion** à deux valeurs. Le mode
choisi décide des champs affichés, sans jamais effacer une valeur enregistrée.

**Fait**
- `web/js/app.js`, `web/css/app.css` : la fenêtre de configuration ouvre sur
  « Connexion » (liste : Compte local, SSO OIDC) puis « Exposition » (trois
  boutons : Réseau local (HTTP), HTTPS local (certificat maison), Nom de
  domaine). Un bloc masqué garde ses valeurs : le retour sur le mode les
  retrouve intactes.
- Le mode affiche les champs utiles : OIDC (émetteur, identifiant, secret,
  URL de retour) seulement avec le SSO ; domaine public et aperçu des cinq
  adresses seulement avec « Nom de domaine ».
- `fabsuite_health.py` : nouvelle clé `FABSUITE_EXPOSITION` (`local`,
  `https-local`, `domaine`), whitelistée comme le domaine, refusée hors liste
  avec la correction. Le rapport porte `exposition`, `exposition_explicite` et
  `oidc_enabled` ; sans clé, le mode est déduit (domaine renseigné = domaine,
  sinon local).
- `fabsuite_ssh_gui.py` : la valeur est validée puis écrite comme les autres
  clés, sans toucher aux lignes ni aux commentaires du fichier.
- La connexion reste `FABSUITE_OIDC_ENABLED` : aucune variable en double. La
  clé d'exposition n'est écrite que si l'opérateur clique un mode ; une
  installation existante n'en reçoit pas par surprise.
- Le bouton **Domaine public** de l'onglet Santé ouvre la même fenêtre sur le
  mode « Nom de domaine », curseur dans le champ (capture vérifiée).
- Version : GUI 2.22 -> **2.23** ; cache du lanceur 24 -> **25**. Helper
  inchangé (`2026-12-11-moteur-ecrit-v34`). Docs : `README.md`,
  `fabsuite-ubuntu.env.example`, `docs/MODES-INSTALLATION.md`.
- Tests : `tests/test_config_modes.py` (17 : lecture, déduction, écriture,
  refus, rendu réel) et `tests/js/config_modes_check.js` (trois modes, deux
  connexions, aucune perte, clé non écrite sans choix). `fake_dom.js` porte
  `classList` et `setAttribute` réels pour ces vérifications.

**Vérifié**
- Captures Playwright sur un rapport simulé : domaine + compte local, local +
  compte local, HTTPS local + compte local, domaine + SSO, local + SSO, et le
  clic « Domaine public » (champ actif = `healthConfig-FABSUITE_DOMAINE`).
  Images : `docs/IMAGES/configuration-*.png`. Le champ domaine n'apparaît que
  dans le mode domaine ; aucune erreur JS.

**Non vérifié**
- Aucune écriture réelle dans `fabsuite-ubuntu.env` d'un serveur et aucun
  redémarrage : l'écriture est testée sur un fichier temporaire.
- Un clic réel dans le GUI installé : le poste garde la version précédente
  jusqu'à la relance du lanceur (cache 25).

---

## 2026-12-11 — Le journal ne crie plus Docker quand tout va bien (GUI 2.22)

**Objectif** : Steven lit, pour `report`, `backup-timer-status`,
`verify-timer-status` et `notify-status`, des lignes
`failed to connect to the docker API at unix:///var/run/docker.sock`, en triple,
alors que chaque commande rend 0. Il en a déduit que tout était en erreur.

**Cause** : trois sources parlaient au mauvais moteur.
- Les lectures Docker du GUI (`docker ps -a`, `docker system df`,
  `docker logs`, `docker exec`, relance, nettoyage) ne passaient pas par le
  helper : elles visaient `/var/run/docker.sock`, absent. La suite tourne sur
  le moteur du snap.
- Le helper ne retenait pas son choix : le GUI et les timers n'avaient aucun
  moyen de lire le moteur retenu.
- Le profil snap et le dossier `scripts/` manquant étaient annoncés à chaque
  commande, même quand la valeur du fichier était déjà correcte.

**Fait**
- `fabsuite-ubuntu.sh` : `retenir_moteur_docker` écrit `DOCKER_HOST` dans
  `fabsuite-ubuntu.env`, une seule fois, avec une seule ligne ; si la valeur
  est déjà bonne, aucune écriture et aucun message. `valeur_env_fichier` lit
  une clé du fichier. `choisir_demon_suite` signale le dossier `scripts/`
  absent une seule fois par commande.
- `ensure_docker_security_profile` : silence quand
  `FABSUITE_NO_NEW_PRIVILEGES=false` est déjà écrit ; sinon une seule ligne
  au lieu de trois.
- `verifier_moteur_docker` et `check_port_free` : une ligne, avec le socket
  essayé et l'ordre exact à relancer.
- `fabsuite_ssh_gui.py` : `DOCKER_DISTANT` et `_docker_distant` exportent
  `DOCKER_HOST=unix:///run/snap.docker/docker.sock` avant chaque lecture
  Docker distante (conteneurs, occupation, journaux, icônes, relance,
  nettoyage, bêta).
- `web/index.html`, `web/js/app.js`, `web/css/app.css` : bouton **Domaine
  public** dans l'onglet Santé, à côté de **Vérifier**. Il ouvre la fenêtre de
  configuration, place le curseur sur le champ « Domaine public des
  applications » et l'entoure deux secondes.
- Version : GUI 2.21 -> **2.22** ; cache du lanceur 23 -> **24**.
  `README.md` (interface du GUI) et `INSTALL_UBUNTU.md` (moteur nommé) à jour.
- Tests : `MessageMoteurDockerTest` (+4 : une seule ligne, une seule écriture
  de `DOCKER_HOST`, silence du profil snap, mention unique de `scripts/`),
  `MoteurDockerGuiTest` (3) et `BoutonDomainePublicTest` (2).

**Vérifié**
- Sur `servlefchr`, connection SSH comme le GUI : `report`, `notify-status` et
  `backup-timer-status` n'écrivent plus d'erreur Docker ; codes 0.

**Non vérifié**
- Un clic réel sur **Domaine public** dans le GUI 2.20 : le poste garde la
  version 2.19 jusqu'au prochain lancement du cache.

---
## 2026-12-11 — L'ancien nom fabsuite est retire

**Objectif** : Steven a tranche : `fabsuite` n'a jamais ete partage, la suite
est encore en periode de test. L'ancien nom a ete supprime cote serveur (hote
proxy et zone DNS) le 11 decembre 2026. Une adresse « toujours valable » qui ne
repond plus est pire que rien.

**Fait**
- `fabsuite_adresses.py` et les cinq copies : `ANCIENS_SOUS_DOMAINES` et
  `ancienne_url_app` retires. Seule reste `PREFIXES_RETIRES` : une valeur
  `FABSUITE_DOMAINE` qui contient encore `fabsuite.<domaine>` est ramenee au
  domaine nu, puis chaque application deduit son nom (`fabhome.<domaine>` pour
  FabHome), sans que l'ancien nom soit affiche.
- Aperçu du centre de controle : les cinq adresses seulement, `fabhome` en tete.
  La ligne « Ancienne adresse de FabHome, toujours valable » est retiree.
- Docs : README, `docs/MODES-INSTALLATION.md`, exemples d'environnement : plus
  aucune mention de `fabsuite.<domaine>` comme adresse. Ce journal garde la
  trace datee de la suppression.
- Version : GUI 2.20 -> **2.21** ; cache du lanceur 22 -> **23**. Aucune version
  d'application ne change.

**Vérifié**
- `tests/test_adresses.py` : `fabhome` deduit, les quatre autres inchanges,
  domaine vide en repli local, `fabsuite.mawheart.fr` -> `fabhome.mawheart.fr`,
  aucune assertion sur une ancienne adresse.
- Aperçu ouvert dans le navigateur : cinq lignes, aucune sixieme.

**Pas vérifié**
- Rien sur le serveur : `fabsuite.mawheart.fr` est deja supprime cote proxy et
  DNS ; la correction ne touche a aucune machine.

**Prochaine action** : creer le nom DNS et le certificat `fabhome.mawheart.fr`,
puis regler le domaine dans le centre de controle et redemarrer la suite.

## 2026-12-11 — FabHome s'appelle fabhome

**Objectif** : FabHome est le portail d'entree de la suite, pas la suite
entiere. Son adresse publique devient `https://fabhome.<domaine>` ; les quatre
autres applications gardent leur nom.

**Fait**
- `fabsuite_adresses.py` et les cinq copies : FabHome deduit
  `fabhome.<domaine>`. Une valeur `FABSUITE_DOMAINE` deja prefixee par
  `fabsuite.` donne `fabhome.<domaine>` sans double prefixe.
- Le lanceur FabHome, les liens internes et l'URL de retour SSO suivent la
  valeur deduite.
- Centre de controle : l'apercu montre les cinq adresses, `fabhome` en tete.
- Version : GUI 2.21 -> **2.22** ; cache du lanceur 23 -> **24**. Aucune des
  cinq applications ne change de version.
- Docs : README, `docs/MODES-INSTALLATION.md`, `docs/CANAL_BETA.md`,
  `.env.example`, `fabsuite-ubuntu.env.example`.

**Vérifié**
- `tests/test_adresses.py`, `FabHome/tests/test_adresses.py`, apercu navigateur.

**Pas vérifié**
- Aucune action sur le serveur.

**Prochaine action** : voir l'entree precedente, qui retire l'ancien nom.

## 2026-12-11 — « Mettre à jour » : moteur Docker injoignable, pas ports occupés

**Objectif** : Steven a cliqué « Mettre à jour » sur le stable (GUI 2.18). Les
cinq applications ont été refusées sur leurs ports, alors que c'étaient leurs
propres conteneurs qui les tenaient, et rien n'a redémarré.

**Cause** : deux défauts, une même origine. Le GUI copie le helper seul dans
`~/fabsuite-installer`, où le dossier `scripts/` n'existe pas.
- `choisir_demon_suite` ne trouvait pas `scripts/docker_suite_host.sh` et
  laissait `DOCKER_HOST` vide : le CLI visait `/var/run/docker.sock`, absent.
  Le moteur qui sert la suite est celui du snap,
  `/run/snap.docker/docker.sock`. `docker ps` muet, donc chaque port a paru
  tenu par un inconnu (`check_port_free`), puis `print_status` a affiché
  l'erreur d'API en fin de log.
- `ensure_docker_security_profile` ne trouvait pas
  `scripts/docker_snap_check.sh` et gardait `no-new-privileges:true` : sur le
  Docker du snap, cette option fait échouer tout `exec` (« exec
  /entrypoint.sh: operation not permitted ») et les cinq conteneurs bouclaient.

**Fait**
- `fabsuite-ubuntu.sh` : `choisir_demon_suite_sans_script` (même liste de
  sockets, `FABSUITE_DOCKER_SOCKETS` pour la remplacer) ; le profil snap est
  reconnu par `/snap/docker` quand le détecteur manque.
- `verifier_moteur_docker` : « ERROR: moteur Docker injoignable (socket …) »,
  le socket essayé, la marche à suivre. Appelé au début de `install` et dans
  `check_port_free`, avant toute accusation de port.
- `fabsuite_beta.sh` : même choix sans `scripts/`, même vérification dans
  `cmd_install`, `beta_ports=injoignable:<socket>` au lieu de `occupe`.
- `fabsuite_beta.py` : ce cas devient un refus qui nomme le moteur.
- Docs : `INSTALL_UBUNTU.md`, section « Un seul moteur Docker, nommé ».
- Tests : `MessageMoteurDockerTest` (7 cas : message qui nomme le socket sans
  accuser les ports, ordre avant `ss`, avant `start_app`, moteur choisi sans
  `scripts/`, profil snap reconnu sans détecteur).

**Vérifié sur `servlefchr`**
- Diagnostic en lecture seule : le `dockerd` du snap (pid 280371) tient les dix
  conteneurs de la suite ; celui d'apt tient Nginx Proxy Manager et frigoscan ;
  `/run/docker.sock` absent, `/run/snap.docker/docker.sock` vivant.
- Réparation : `scripts/` copié dans `~/fabsuite-installer`, puis `stop`,
  `install`, `update`. `install` et `update` rendent 0 ; cinq conteneurs sains ;
  cinq ports en 200 ; bases de mêmes tailles qu'avant (FabHome 126 976 o,
  Fabtrack 446 464 o, PretGo 897 024 o, FabBoard 110 592 o, FabInventory
  1 658 880 o).
- Stable recréé sur `10.83.1.0/24` à `10.83.5.0/24` ; bêta intacte sur
  `10.83.21.0/24` à `10.83.25.0/24`.
- Snapshots : `suite-2026-12-11-200008` (avant tout arrêt) et
  `suite-2026-12-11-200908` (pré-mise à jour), tous deux `statut: ok`.

**Reste** : `/run/docker.sock` (moteur apt) n'est toujours pas recréé. Nginx
Proxy Manager fonctionne, mais son API n'a pas de chemin. Un
`systemctl restart docker.service docker.socket` la rétablit, au prix d'un bref
redémarrage de NPM et frigoscan : à faire à un moment calme.

---

## 2026-12-11 — Une bêta installée depuis `main` est reconnue, pas refusée

**Objectif** : Steven a cliqué « Installer la bêta » et le GUI a répondu
« dossier déjà occupé : renomme ou déplace `~/fablab-suite-beta` ». Ce dossier
était sa bêta légitime, installée depuis `main` (branche `beta` supprimée),
avec cinq conteneurs sains. Suivre le message aurait détruit la bêta.

**Fait**
- `fabsuite_beta.sh` : `classer_dossier_beta` distingue `libre`, `present`
  (beta sur `beta` ou `main`), `branche_autre`, `autre_canal` et `etranger`.
  Le preflight publie `beta_branche_actuelle`, `beta_commit`,
  `beta_branche_cible`, `beta_distant_commit` et `beta_etat`.
- Une bêta sur une autre branche n'est plus refusée : `prepare` la bascule sur
  la branche demandée, sans supprimer le dossier ni les données. Seuls des
  fichiers locaux modifiés bloquent, avec un message qui ne parle plus de
  renommer.
- `fabsuite_beta.py` : `beta_deja_a_jour` et `message_beta_a_jour`. Le GUI
  affiche « Bêta déjà à jour » (dossier, branche, commit) et ne reconstruit
  rien quand tout est déjà bon. Les refus nomment ce qui a été trouvé ; le
  dossier étranger ne conseille plus de renommer, le dossier du stable est
  nommé comme tel.
- Tests : `ClassementDossierBetaTest` (bash réel, dépôts git temporaires),
  cas bêta sur `main`, sur `beta`, autre branche, canal stable, dossier
  étranger, dossier absent, et cas « déjà à jour » côté GUI.
- Version : GUI 2.18 -> **2.19** ; cache du lanceur 20 -> **21**.
  `docs/CANAL_BETA.md` décrit les cinq cas et l'action de chacun.

**Vérifié**
- Tests racine complets hors `test_release_versions.py` ; `ruff` propre.
- Sur `servlefchr`, `preflight` en lecture seule reconnaît le dossier bêta
  comme `present` sur `main` au commit `d72fc30`, sans rien modifier.

**Non vérifié**
- Un clic réel sur « Installer la bêta » dans le GUI 2.19 avec mise à jour
  effective : la bêta tourne et n'a pas été recréée pour ce test.

## 2026-12-11 — Le domaine se règle depuis le centre de contrôle

**Objectif** : ne plus demander l'édition de `fabsuite-ubuntu.env` à la main.
Le domaine public se règle dans l'interface, avec un aperçu des cinq adresses,
et un champ vidé revient aux adresses locales.

**Fait**
- `web/js/app.js` : champ « Domaine public des applications » dans la fenêtre
  SSO, prérempli avec la valeur lue sur le serveur. Aperçu des cinq adresses
  pendant la saisie et message d'erreur français sous le champ (schéma, `/`,
  espace, nom invalide). Un champ vidé est accepté : repli local, sans erreur.
  Une valeur absente ou illisible n'est jamais inventée : le champ reste vide
  et désactivé, et propose « Reparer l'environnement ».
- `fabsuite_adresses.py` : `erreur_domaine`, règle partagée par le formulaire
  et l'écriture ; copie identique dans les cinq `fabsuite_core/adresses.py`.
- `fabsuite_health.py` : `FABSUITE_DOMAINE` parmi les clés modifiables,
  `validate_domain_setting`, et `domaine` / `env_error` dans le rapport pour
  que le formulaire affiche la valeur actuelle.
- `health_save_env` : refuse un schéma, un chemin ou un espace avec le message
  exact ; enregistre la valeur normalisée ; une valeur vide efface la clé et
  revient au repli. Les autres lignes et commentaires restent intacts.
- Version : GUI 2.17 -> **2.18** ; cache du lanceur 19 -> **20**. Aucune des
  cinq applications ne change de version.
- `docs/MODES-INSTALLATION.md` §2, §6 et §7 ; cette entrée.

**Vérifié**
- `tests/test_adresses.py` : validation vide, simple, sous-domaines, schéma,
  chemin, espace, IP et nom sans point ; identité des cinq copies.
- `tests/test_health_center.py` : écriture réelle dans un fichier temporaire
  qui garde ses autres lignes et commentaires, valeur vide, valeurs invalides
  refusées, valeur existante relue.
- Page rendue en local par Playwright : champ et aperçu avec un domaine, puis
  champ vide. Pas de serveur SSH réel.

**Pas vérifié**
- L'écriture réelle dans le fichier du serveur et le redémarrage réel : aucun
  serveur dans la session. La capture utilise un rapport simulé.

**Prochaine action** : ouvrir « Renseigner le SSO », écrire le domaine quand
les cinq noms DNS existent, enregistrer, puis cliquer sur « Redemarrer ».

## 2026-12-11 — Stable et bêta : une plage de sous-réseaux par canal

**Objectif** : le déploiement de `main` sur `servlefchr` a supprimé les cinq
conteneurs stables sans pouvoir les recréer. Docker refusait leurs réseaux :
le stable et la bêta fixaient les mêmes plages `10.83.1.0/24` à
`10.83.5.0/24` (`Pool overlaps with other one on this address space`).
`install` affichait pourtant `0`.

**Fait**
- Les cinq `docker-compose.beta.yml` ont leur propre plage : FabHome
  `10.83.21.0/24`, Fabtrack `10.83.22.0/24`, PretGo `10.83.23.0/24`,
  FabBoard `10.83.24.0/24`, FabInventory `10.83.25.0/24`. Le stable garde
  `10.83.1.0/24` à `10.83.5.0/24`. Les deux canaux peuvent donc tourner sur le
  même moteur Docker, sans réglage ni intervention.
- Tout reste dans `10.83.0.0/16` : `TRUSTED_PROXIES` couvre les passerelles des
  deux canaux, donc les cookies `Secure` et l'adresse client restent corrects.
- `tests/test_canaux_isoles.py` : deux plages disjointes, dix sous-réseaux
  distincts, chacun dans `10.83.0.0/16`, une seule entrée par fichier Compose.
- `fabsuite-ubuntu.sh` : `install` attend que chaque conteneur soit `healthy`
  (`attendre_sante_app`, 120 s) ; si une app ne l'est pas, il écrit
  `ECHEC: installation incomplete. Applications non saines : <App>` et sort en
  code 1. Le message donne la commande de journaux à lire.
- `INSTALL_UBUNTU.md` (§ « Deux canaux ») et `docs/CANAL_BETA.md` : tableau des
  deux plages, cause du conflit, et marche à suivre pour une bêta créée avant
  le correctif.
- `HELPER_VERSION` : `2026-12-11-reseaux-par-canal-v33`.
- Documentation : `INSTALL_UBUNTU.md` explique le code 0 / code 1 de
  `install` et la ligne `ECHEC`, `README.md` renvoie aux plages par canal.

**Vérifié**
- Tests racine complets hors `test_release_versions.py`.
- Fusion Compose réelle (`docker compose config`) sur un projet jetable : un
  seul sous-réseau par service, plage bêta appliquée.

**Non vérifié**
- Un redémarrage complet des cinq conteneurs stables et des cinq bêta sur
  `servlefchr` : non lancé pour ne pas gêner les tests de Steven.

**Prochaine action** : recréer d'abord la bêta (`./fabsuite_beta.sh stop`,
puis `install`) pour qu'elle passe sur `10.83.21.0/24` à `10.83.25.0/24`,
puis retirer les cinq `docker-compose.override.yml` du serveur (pansement du
11/12) et relancer `./fabsuite-ubuntu.sh install` : le stable reprend
`10.83.1.0/24` à `10.83.5.0/24`. Dans l'autre ordre, le stable et la bêta se
disputeraient encore les mêmes plages.

## 2026-12-11 — Une seule source de vérité pour les adresses des cinq apps

**Objectif** : remplacer les adresses `IP:port` écrites à la main par une
variable d'exposition unique, `FABSUITE_DOMAINE`, pour que les apps trouvent
leurs adresses publiques et que changer de domaine demande une ligne et un
redémarrage, sans réinstallation.

**Fait**
- `fabsuite_adresses.py` : dérivation pure. Domaine renseigné, chaque app
  obtient `https://<nom>.<domaine>` (`fabsuite` pour FabHome) ; vide, aucune
  adresse n'est déduite et le repli local `IP:port` reste utilisé. Une valeur
  déjà préfixée n'est pas doublée ; une IP, un nom sans point ou un libellé
  invalide est refusé.
- Cinq copies `fabsuite_core/adresses.py`, identiques octet pour octet ;
  `tests/test_adresses.py` le vérifie.
- `fabsuite_core/oidc.py` : quand `FABSUITE_OIDC_REDIRECT_URL` est vide,
  l'URL de retour est déduite du domaine et de `FABSUITE_APP_ID`. Une URL
  écrite à la main garde la priorité, et sans domaine le SSO reste inactif
  comme avant.
- `FabHome/models.py` : le lien du lanceur (`browser_url`) prend le domaine ;
  l'URL stockée reste l'adresse interne que FabHome interroge.
- `fabsuite_health.py` : ligne « Adresses des applications » dans le centre de
  contrôle, cinq adresses résolues (domaine) ou locales (variable vide).
- Compose racine et composes par application : `FABSUITE_DOMAINE` et
  `FABSUITE_APP_ID` transmis aux cinq services. `.env.example` et
  `fabsuite-ubuntu.env.example` documentent la variable.
- `docs/MODES-INSTALLATION.md` §2 (variable, priorités, ce qu'elle ne fait
  pas), README (tableau et retour SSO) et cette entrée.
- `fabsuite-ubuntu.sh` : `restart` passe de `docker compose restart` à
  `docker compose up -d`. Un `restart` gardait l'environnement du premier
  démarrage : la nouvelle valeur de `FABSUITE_DOMAINE` (et des variables SSO
  enregistrées par le GUI) ne s'appliquait pas. Le bouton « Redemarrer » du
  GUI appelle cette action.
- FabHome 1.42.0, notes et changelog générés ; aucune autre version changée.

**Vérifié**
- `tests/test_adresses.py` : 17 tests OK (dérivation, OIDC, centre de
  contrôle, copies identiques, refus d'une IP en dur dans les fichiers de
  configuration, présence de `FABSUITE_DOMAINE` et `FABSUITE_APP_ID`).
- Suite racine identique à la CI (932 tests, `test_release_versions.py`
  exclu) : OK, 5 ignorés. Suite FabHome complète : 342 tests OK.
- Captures Playwright du centre de contrôle, domaine `mawheart.fr` puis
  variable vide : `captures/sante-adresses-domaine.png` et
  `captures/sante-adresses-locales.png`. Le rendu utilise le vrai `app.js` et
  le vrai `build_health_report` ; le pont eel est simulé.
- `changelog_gen.py --app ./FabHome --check` : à jour.

**Non vérifié**
- Aucun vrai domaine basculé, ni certificat, ni Nginx Proxy Manager : la
  dérivation est testée, pas le HTTPS réel.
- Le centre de contrôle n'a pas été branché à un serveur SSH réel : les deux
  captures viennent d'un pont local simulé.
- `./fabsuite-ubuntu.sh restart` n'a pas été exécuté : le script est vérifié
  par `bash -n` et les tests racine, sans Docker.
- Aucun `docker compose` exécuté (pas de binaire Docker ici).

**Prochaine action** : après fusion, renseigner `FABSUITE_DOMAINE` sur le
serveur, puis vérifier la ligne « Adresses des applications » et les cinq
liens du lanceur.

## 2026-12-11 — Documentation : deux choix d'installation, pas trois

**Objectif** : documenter les modes d'installation avec le schéma de Steven,
et séparer deux questions que les lecteurs confondent : « comment on
s'identifie » et « comment on expose ». Documentation seulement, aucune
fonctionnalité ni comportement modifié.

**Fait**
- `docs/IMAGES/installation-modes.png` : le schéma, 1400 × 860. La pièce jointe
  n'était pas dans l'espace de travail : il a été redessiné à l'identique, avec
  deux corrections de fond (compte admin par application, bloc tout-en-un
  marqué « direction, pas encore disponible »).
- `docs/MODES-INSTALLATION.md` : les deux axes, le tableau des six combinaisons,
  les quatre profils (pour qui / ce qu'il faut / ce qui change / à faire à la
  main), l'état réel du SSO et du HTTPS, et une section « Ce qui n'existe pas
  encore » qui nomme l'assistant tout-en-un et le cas FabInventory.
- `README.md` : section « Comment installer » avec le schéma en haut et le lien
  vers le document ; entrée ajoutée à la liste des documents.

**Vérifié dans le code**
- Compte local : un `admin_auth.json` et un cookie par application, pas
  d'annuaire partagé ; FabInventory est la seule app à créer plusieurs comptes
  locaux avec rôles.
- SSO : code présent dans les cinq apps, mais le Compose ne transmet les
  variables qu'à FabHome, Fabtrack, PretGo et FabBoard.
- HTTPS : trois niveaux Caddy, `TLS_HOST` / `TLS_DOMAIN`, certificat interne ou
  ACME. Le panneau `/acces-securise` enregistre le niveau et affiche les
  commandes, il ne les applique pas.
- Assistant tout-en-un : absent ; le mot « profil » ne désigne que les profils
  d'affichage du lanceur FabHome.

**Non vérifié**
- Aucune connexion réelle à un Keycloak : le parcours est testé avec un
  fournisseur simulé.
- Pas de test de bout en bout du SSO en HTTP simple, ni du niveau 3 avec un vrai
  domaine ; pas de binaire Docker dans cet environnement.

**Prochaine action** : décider si un profil d'installation choisi en une fois
(côté GUI) devient un chantier, et brancher FabInventory dans le Compose pour le
SSO.

## 2026-12-11 — PretGo 1.33.5 : une seule taille d'icône dans la barre

**Objectif** : Steven a tranché après la 1.33.4 — les icônes d'action passent à
20 px, comme celles des onglets. Une seule taille d'icône dans la barre.

**Fait**
- `PretGo/static/css/style.css` : `.pg-action i` à 20 px (au lieu de 12,8 px
  hérités du texte), écart de 8 px avec le libellé, même règle dans le tiroir.
  Bouton à icône seule ramené à 32 × 32 px (6 px de marge + 20 px d'icône).
  Espacements resserrés pour les 61 px ajoutés : bord 18 px, onglet 5 px,
  action 7 px, gouttière 4 px.
- `tests/e2e/test_pretgo_entete.py` : scénario `entete-icones-actions` (20 px
  pour les six actions, écart de 8 px, Webcam/Douchette carrés et centrés,
  pastille d'alertes centrée à droite du texte).
- Version 1.33.5, note de version, changelog README, README racine, règle 1.12
  de `docs/STYLE-FABSUITE.md`.

**Vérifié**
- Mesures Playwright : 0 px de débordement à 1920, 1440, 1400, 1280 et 390 px ;
  icônes de 20 px et écart de 8 px sur les six onglets et les six actions ;
  Webcam et Douchette à 32 × 32 px, icône centrée.
- `test_pretgo_entete.py` et `test_pretgo_menu.py` verts.

**Non vérifié**
- Firefox, Safari et un vrai écran tactile : Chromium seulement.
- La pastille d'alertes est mesurée avec une pastille posée par le test (le
  compteur du serveur vaut 0 sur la base de test), pas avec un vrai compteur.

---

## 2026-12-11 — PretGo 1.33.4 : une icône sur chaque onglet

**Objectif** : Steven a validé l'en-tête 1.33.3 sur la bêta et demande une seule
chose de plus : remettre une icône devant chaque libellé d'onglet, comme dans la
maquette d'origine, pour une lecture plus rapide. Rien d'autre ne change.

**Fait**
- `PretGo/templates/base.html` : une icône décorative (`aria-hidden="true"`)
  devant chacun des six onglets, dans le même ordre. `bi-house-door`
  (Accueil, FabInventory), `bi-calendar-check` (Réservations, déjà dans PretGo),
  `bi-printer` (Étiquettes, déjà dans les Réglages), `bi-search` (Recherche,
  FabInventory et FabHome), `bi-clock-history` (Historique, Fabtrack),
  `bi-signpost-split` (Tournée, widget FabBoard « Tournée du jour »).
- `PretGo/static/css/style.css` : icône d'onglet de 20 px, 8 px avant le libellé,
  couleur du libellé via `currentColor`, même règle dans le tiroir. Marges et
espacements resserrés pour absorber les 168 px ajoutés par les six icônes :
  bord à 20 px, onglet à 6 px, action à 9 px, gouttières à 5 px.
- `tests/e2e/test_pretgo_entete.py` : scénario d'icônes (six onglets, une icône
  chacun, `aria-hidden`, largeur 20 px, écart de 8 px avec le libellé, couleur
  du libellé, icône blanche sur l'onglet actif, police d'icônes chargée, icônes
  alignées dans le tiroir, aucune image cassée dans la barre) ; la barre est
  aussi mesurée à 1920 px.
- Version 1.33.4, note de version, changelog README, README racine, règle 1.9
  amendée et règle 1.11 de `docs/STYLE-FABSUITE.md`.

**Vérifié**
- Mesures Playwright avant/après à 1920, 1440, 1400 et 1280 px : 0 px de
  débordement dans les quatre cas, compte et Admin dans la fenêtre.
- `test_pretgo_entete.py` et `test_pretgo_menu.py` verts ; captures dans
  `artifacts/header-icones/` (non versionné).

**Non vérifié**
- Firefox, Safari et un vrai écran tactile : Chromium seulement.

---

## 2026-12-11 — Bêta bloquée : deux démons Docker, choisir celui de la suite

**Objectif** : débloquer « Installer la bêta » sur `servlefchr`. Le contrôle
annonçait les ports 3101, 5655, 5100, 5680 et 5690 occupés, alors que c'était la
bêta elle-même qui les tenait.

**Cause**
- Le 11 décembre à 07:21, `docker.socket` d'apt a pris `/var/run/docker.sock`
  (mise à jour de Docker). La suite, stable compris, tourne dans le démon du
  snap, qui a perdu son socket.
- Le GUI et le script parlaient donc au démon d'apt. `beta_tourne_app` ne
  voyait pas `fabhome-beta`, et `port_occupe` désignait la bêta comme un
  occupant inconnu.

**Fait**
- `scripts/docker_suite_host.sh` : rend le `DOCKER_HOST` du premier démon local
  qui fait tourner un conteneur de la suite (`FABSUITE_DOCKER_HOST`,
  `DOCKER_HOST`, socket du snap, socket par défaut). Sans suite visible, rien
  ne change : une première installation garde le démon par défaut.
- `fabsuite_beta.sh` : `choisir_demon_suite` avant `preflight`, `install`,
  `stop` et `repair-env`.
- `fabsuite-ubuntu.sh` : même choix dans `load_env` et `load_env_readonly`,
  pour que le stable et ses timers visent le même démon.
- `fabsuite_beta.py` : le refus « ports occupés » parle d'« un autre service du
  serveur », plus d'un occupant inconnu.
- Tests : `DemonDockerTest` (8 cas : démon nommé, `DOCKER_HOST`, mode `--beta`,
  repli sans bêta, socket absent, aucun conteneur, choix dans les deux scripts,
  ordre avant le contrôle des ports).
- Docs : `docs/CANAL_BETA.md` (section « Deux démons Docker (snap et apt) ») et
  `docs/ACCES_TLS.md`.

**Vérifié**
- `bash -n` sur les deux scripts et `ruff check` : OK.
- Helper sur `servlefchr`, avec un faux docker : socket snap en mode `--beta`,
  repli sur le démon apt quand aucun conteneur `-beta`, socket absent → code 1.
- Bêta réinstallée depuis `main` (`40dfe83`) : cinq conteneurs sains, cinq ports
  en 200, PretGo **1.33.3**, FabBoard **3.20.2**, GUI **2.17**.
- Capture Playwright de `http://192.168.1.65:5100` : filet bleu en haut, onglets
  à droite du logo, actions pleines à droite, « Connexion » à l'extrême droite.
- Stable : cinq conteneurs sains, cinq ports en 200, mêmes volumes.

**Effet de bord à traiter** : l'arrêt du démon snap a supprimé
`/run/docker.sock`. Le démon apt (Nginx Proxy Manager, frigoscan) tourne
encore, mais son socket systemd ne le recrée pas : son API n'a plus de chemin.
Un `systemctl restart docker.service docker.socket` la rétablit, au prix d'un
bref redémarrage de NPM et frigoscan. À faire à un moment calme.

**Prochaine action** : ouvrir `http://servlefchr:5100` et vérifier l'en-tête
PretGo 1.33.3 (filet bleu en haut, onglets à droite du logo).

---

## 2026-12-10 — PretGo 1.33.3 : l'en-tête de la maquette validée

**Objectif** : refaire la coquille de l'en-tête PretGo selon la maquette que
Steven a validée (« GO »). Changement de coquille seulement : aucune fonction
retirée, aucun contenu de page modifié.

**Fait**
- `PretGo/templates/base.html` : deux zones. Onglets de section à droite du logo
  (`Accueil`, `Réservations`, `Étiquettes`, `Recherche`, `Historique`,
  `Tournée`), puis actions pleines à droite (`Nouveau Prêt` `#0369a1`,
  `Retour` `#1c7a4b`, `Alertes` `#b23b3b` avec sa pastille, outils de scan en
  icône seule, `Admin` `#4a4f55`), puis le compte. Plus aucun libellé nu.
- `PretGo/static/css/style.css` : filet de 5 px `#0369a1` remonté en haut de la
  barre ; onglet actif = fond blanc à 10 % (teinte du fond glissant) et texte
  blanc en gras ; actions de 32 px, rayon 8 px. Sous 1440 px, tiroir vertical
  (onglets empilés, puis actions, puis compte).
- `PretGo/static/js/app.js` : l'onglet actif est marqué sur `.pg-onglet` au lieu
  de `.btn-nav`. Tous les ids du scanner sont conservés.
- `PretGo/templates/tournee.html` : bouton « Prêts longue durée » : l'entrée
  « Longue durée » n'est plus un onglet.
- `tests/e2e/test_pretgo_entete.py` : filet en haut, zéro débordement à 1440,
  1400 et 1280, logo/Admin/compte dans la fenêtre, ordre et couleurs des onglets
  et des actions, fond de l'onglet actif, tiroir vertical à 900 px.
- Version 1.33.3, note de version, changelog README, README racine, règles 1.3,
  1.9 et 1.10 de `docs/STYLE-FABSUITE.md`.

**Vérifié**
- Avant : à 1440 × 900 la barre débordait de 119 px et le compte sortait de
  l'écran. Après : 0 px de débordement à 1440, 1400 et 1280, 0 entrée hors
  fenêtre.
- `test_pretgo_entete.py` échoue sur l'en-tête 1.33.2 (filet en bas) et passe
  sur 1.33.3. `test_pretgo_menu.py` reste vert : menu Admin au-dessus des cartes,
  0 entrée recouverte.
- Captures avant/après dans `artifacts/header-refonte/` (non versionné).

**Non vérifié**
- Rendu sur un vrai écran tactile du FabLab, sur Firefox et sur Safari : mesuré
  et capturé avec Chromium seulement.
- Mode sombre : l'en-tête reste encre dans les deux thèmes, mais seules les
  pages claires ont été capturées.
## 2026-12-10 — FabBoard 3.20.2 : Médias et Slides vérifiées sur une base vide

**Objectif** : `/medias` et `/slides` n'avaient jamais été ouvertes depuis leur création. Vérifier qu'elles s'affichent, que leurs boutons répondent et qu'elles ne tombent pas en erreur sur une base neuve, puis figer cela par des tests.

**Constaté, navigateur réel**
- FabBoard lancé sur une copie avec base neuve (compte admin, mot de passe changé à la première connexion).
- `/medias` : grille vide « Aucun média », filtres Tous / Images / Vidéos répondent, upload d'une image réelle puis suppression par la modale fonctionnent. Aucune erreur 500, aucune exception JavaScript.
- `/slides` : la slide par défaut s'affiche, le bouton Ajouter ouvre la modale avec les 17 gabarits et les 2 écrans, la suppression de toutes les slides affiche « Aucune slide créée » et la page tient au rechargement.
- Défaut trouvé : après « supprimer toutes les slides » (ou une seule), le pied de l'aperçu gardait « Grille (3×2) · Durée : 30s · Écran 1 » alors que rien n'est sélectionné.
- La modale « Nouveautés » s'ouvre une fois par version et par navigateur : comportement voulu, fermé par « J'ai compris » avant les captures.

**Corrigé**
- `FabBoard/static/js/slides.js` : `resetPreviewInfo()` remet « Aucune slide » et vide la durée après suppression d'une slide ou de toutes.
- `FabBoard/tests/test_pages_medias_slides.py` : 9 tests sur base vide (pages 200, `/api/medias` vide, upload puis suppression, `/api/slides` vide avec gabarits et widgets, suppression totale idempotente, redirection sans connexion, pied d'aperçu réinitialisé).
- Version FabBoard 3.20.2 avec sa note ; changelog README régénéré.
- Captures dans `artifacts/fabboard-medias-slides/`.

**Vérifié**
- Suite FabBoard : 267 tests OK. Nouveau module : 9 tests OK.
- Navigateur : pied d'aperçu passé de « Petit (1×1) · Durée : 5s » à « Aucune slide » après la suppression, capture `slides-base-vide-corrige.png`.
- `changelog_gen.py --check` et `release_notes_gen.py --check` verts.

**Non vérifié**
- Les icônes des widgets sont des emojis (📊, 📋) : dans le navigateur de test, sans police emoji, elles s'affichent en carrés vides. Rendu normal attendu sur un poste Windows, non observable ici.
- Le glisser-déposer de l'ordre des slides dépend de SortableJS chargé depuis un CDN. CDN bloqué (mesuré) : la liste et la modale des gabarits fonctionnent, mais le glisser-déposer reste inactif sans message.
- Suppression d'un média : le message d'erreur en cas d'échec serveur n'est pas affiché, défaut non corrigé (comportement à décider).
- `/api/medias` reste lisible sans connexion ; les écritures sont protégées. Non modifié (décision d'accès).

**Prochaine action** : fusionner la PR après CI verte ; décider si `/api/medias` doit demander la connexion et si les messages d'erreur d'upload et de suppression doivent être visibles.

## 2026-12-10 — PretGo 1.33.2 : le menu Admin repasse au-dessus du contenu

**Objectif** : sur `/etiquettes`, le menu déroulant « Admin » passait derrière la première carte de la page ; Steven signalait le même défaut sur d'autres onglets. Corriger à la source, une seule règle, et le couvrir par un test navigateur.

**Cause**
- `.fs-onglets` (barre d'onglets de l'en-tête, `fabsuite-anim.css`) porte `isolation: isolate`, nécessaire au fond glissant de l'onglet actif. Ce contexte d'empilement enferme le `z-index: 1000` du `.dropdown-menu`.
- Les cartes Bootstrap sont `position: relative` sans `z-index` : peintes après l'en-tête dans l'ordre du document, elles recouvrent la fin du menu.
- Mesuré à 1440 × 900 : 8 entrées recouvertes sur `/etiquettes` (jusqu'à « Liste rouge »), 2 sur l'accueil, 5 sur `/personnes`. Retirer `isolation` suffisait à tout débloquer, mais cassait le fond glissant de l'onglet : le contexte a donc été posé sur l'en-tête.

**Corrigé**
- `PretGo/static/css/style.css`, règle `.navbar.pg-entete` : `position: relative` et `z-index: 3`, une seule fois pour tous les écrans. Sous les modales (1050) et sous le menu de profil (1080).
- Les cinq copies de `fabsuite_core` restent identiques : aucune n'est modifiée, le contrat `test_les_copies_de_fabsuite_core_sont_identiques` reste vert.
- `tests/e2e/test_pretgo_menu.py` : sur `/etiquettes` et l'accueil en 1600 × 900, chaque entrée du menu doit recevoir le clic au point central de son rectangle, puis la dernière entrée est cliquée et doit ouvrir `/admin/rentree`.
- Version PretGo 1.33.2 avec sa note ; changelog README régénéré ; `docs/STYLE-FABSUITE.md` gagne la règle 1.8.

**Vérifié**
- Test rouge sans le correctif (échec sur `menu-admin-au-dessus-etiquettes`), vert avec.
- Captures avant/après 1440 × 900 sur `/etiquettes`, l'accueil, `/personnes` et `/prets/nouveau` : menu entier et cliquable après.

**Non vérifié**
- Les quatre autres applications gardent leur copie de `fabsuite-anim.css` avec `isolation: isolate` : la même famille de défaut peut y exister, hors du périmètre de cette mission.
- À 1440 px l'en-tête déborde (logo rogné à gauche, « Admin » et le compte coupés à droite) : la barre ne bascule en hamburger que jusqu'à 1439,98 px. Défaut distinct, non corrigé ici.

**Prochaine action** : fusionner la PR après CI verte, puis décider si la règle d'en-tête rejoint les autres applications et si le palier 1400–1439 px doit s'étendre.

## 2026-12-10 — Le job « Versions et tags » installe Flask pour le contrat FabSuite

**Objectif** : le job `release-versions` du workflow `Version consistency` echouait sur `main` a chaque passage, a l'etape « Contrat FabSuite ». Ce job ne lancait aucune installation de dependances.

**Cause, reproduite**
- Reproduction locale, commande exacte du workflow (`python3 -m unittest discover -s tests -p 'contract_*.py' -v`) dans un environnement virtuel vide : 25 tests, 10 erreurs, toutes `ModuleNotFoundError: No module named 'flask'`.
- Le contrat charge les copies vendored `fabsuite_core/identity.py` et `profile.py` avec `importlib` : ces modules importent Flask au chargement. Sans Flask, cinq apps x deux modules echouent.
- `pip install flask` seul suffit : le contrat repasse a 25 tests OK. Les autres etapes du job (versions, changelogs, notes) passaient deja sans dependance.

**Corrige**
- `.github/workflows/version-consistency.yml` : nouvelle etape « Dependance du contrat FabSuite » avant le contrat, `python3 -m pip install --disable-pip-version-check flask`. Une seule dependance, celle qu'importent reellement les modules charges ; pas les paquets des cinq applications. Le commentaire qui affirmait « ce job ne depend d'aucun paquet » est corrige.
- `tests/contract_fabsuite.py` : la docstring ne dit plus « sans Flask » ; elle nomme la dependance et explique pourquoi.
- Aucun fichier de `fabsuite_core/` modifie, aucune application touchee, aucune version changee.

**Non verifie au moment de la redaction**
- Python du job = 3.11 ; la reproduction locale utilise 3.12 (versions indisponibles ici). La cause est un import manquant, independant de la version.

**Prochaine action** : fusionner la PR, puis relancer `Version consistency` sur `main` (`workflow_dispatch`) et montrer le job vert.

## 2026-12-10 — Mission 19 : hygiene du depot (branche beta absente, messages faux, CodeQL)

**Objectif** : trois correctifs d'hygiene, sans nouvelle fonctionnalite : le canal beta ne se bloque plus quand GitHub a supprime `beta` ; les messages de `fabsuite_beta.sh` disent ce que le script fait ; les alertes CodeQL « socket sur toutes les interfaces » sont traitees sans masquer de risque.

**Corrige**
- **Branche `beta` absente** : `fabsuite_beta.refus` ne refuse plus ce cas ; `branche_a_installer` rend `main`, `message_branche_absente` porte la proposition lisible. Le GUI la montre en confirmation (`beta_confirm_main`) ; OK rappelle `action_install_beta(true)`, Annuler journalise `beta_main_refusee`. `fabsuite_beta.sh prepare [beta|main]` clone ou bascule la branche (passage `beta` <-> `main` seulement), et `GIT_BRANCH` du `.env` beta suit la branche installee. Le stable, ses conteneurs et ses donnees ne changent pas.
- **Messages** : TRUSTED_PROXIES choisi (le script ne lit pas un CIDR : il exige `10.83.0.0/16` au lieu d'affirmer que la valeur ne couvre pas les passerelles), `FABSUITE_NO_NEW_PRIVILEGES` deja false (dit « fichier inchange »), ecriture de la cle snap (dit qu'elle s'applique au prochain demarrage), fin de `repair-env` (nomme les deux controles au lieu de « environnement verifie »), et echec de `prepare` : branche absente, reseau coupe et autre cause sont distingues au lieu d'annoncer « reseau indisponible » a tort.
- **CodeQL** : la sonde de port lie `''` parce que Docker publie sur `0.0.0.0` ; elle n'ecoute jamais et ferme le socket aussitot. Commentaire `# codeql[py/bind-socket-all-network-interfaces]` sur les six occurrences (FabHome, script de controle et leurs tests), exclusion de la regle dans `.github/codeql/codeql-config.yml`, et `tests/test_codeql_config.py` qui echoue si un autre fichier lie toutes les interfaces sans justification. Aucun service n'est ouvert : rien ne change sur le serveur.
- Version : GUI 2.16 -> **2.17** ; cache du lanceur 18 -> **19**. Aucune des cinq applications ne change de version.

**Tests**
- `tests/test_beta_channel.py` : branche absente ne bloque plus et propose main ; `beta_env` suit la branche installee ; `prepare main` clone `main` ; bascule beta -> main ; branche absente dite comme telle (pas « reseau ») ; reseau coupe dit reseau ; branche inconnue refusee avant tout appel git ; câblage JS/GUI de la confirmation.
- `tests/test_codeql_config.py` : regle exclue, aucune ecoute hors sondes, chaque sonde porte son commentaire.

**Non verifie**
- Connexion SSH reelle : `prepare main` n'a pas tourne sur le depot de `servlefchr`.
- Effet du filtre CodeQL a confirmer par l'analyse apres fusion ; les alertes existantes doivent alors se fermer.

**Prochaine action** : fusionner la PR apres CI verte, puis lancer `run_fabsuite_ssh.ps1 -Update` sur le poste Windows (cache 19).

## 2026-12-10 — Mission 18 : l'onglet Installation lit comme une procedure (GUI 2.16)

**Objectif** : rendre l'onglet Installation lisible comme une procedure. La frise guide, elle ne remplace aucun bouton.

**Modifie**
- `web/index.html` : frise de huit etapes numerotees en tete de la vue Serveur SSH — 1 Envoi des fichiers, 2 Audit serveur, 3 Nettoyage Docker, 4 Preparation de l'hote, 5 Reparation de l'environnement, 6 Securite des donnees, 7 Installation, 8 Mise a jour. Les etapes 1, 3 et 5 portent « si besoin » ; 7 et 8 sont au choix, selon que le serveur est neuf ou deja installe.
- Chaque etape est un bouton `action-btn ssh-btn` avec le `data-action` du bouton d'origine : le clic passe par `dispatchAction`, sans second chemin ni appel EEL direct. Les confirmations existantes (Nettoyage Docker) sont conservees a l'identique.
- Sous chaque bouton, une phrase courte et visible. Une infobulle donne le detail (ce qu'elle touche, ne touche pas, en cas d'echec), s'ouvre au survol et au focus clavier, et est reliee au bouton par `aria-describedby`.
- L'etape obligatoire suivante ressort (`is-next`), les etapes terminees sont cochees (`is-done`), une etape dont le journal contient une erreur passe en « a revoir ». Cet etat vaut pour la session en cours ; rien n'est ecrit sur le serveur.
- La frise dit ce qui change selon le canal : preparation commune, etapes 7 et 8 pour le stable, boutons de la vue « Canal beta » pour la beta. Aucune nouvelle notion de canal.
- Version : GUI 2.15 → **2.16** ; cache du lanceur 17 → **18**. Aucune des cinq applications ne change de version. Aucune dependance ajoutee.
- `tests/test_installation_flow.py` : ordre, libelles, actions, phrases courtes, infobulles et etats de la frise. Le pilote `tests/js/installation_flow_check.js` rejoue succes, echec apres succes, reprise et annulation, et verifie que seul le tag `log_err` marque une erreur. `tests/test_ssh_gui_backup.py` lit la confirmation sur la ligne qui porte `data-confirm`.

**Verifie**
- Suite racine : OK (5 ignores).
- Captures Playwright avant/apres a 1440x900, a 880 px menu replie, et infobulles au survol et au clavier : `captures/gui-installation/` (non versionne). Aucun debordement horizontal, aucune erreur JavaScript.
- Le clic sur l'etape 2 appelle bien `action_audit` ; l'infobulle s'ouvre aussi au clavier (`display: block` apres Tab).
- Non verifie : rendu sur le poste Windows de Steven, connexion SSH reelle et action reellement executee.

**Prochaine action** : lancer `run_fabsuite_ssh.ps1 -Update` sur le poste de Steven, puis suivre la frise dans l'onglet Installation.

## 2026-12-10 — Bêta arrêtée : Docker snap refuse `no-new-privileges`, garde-fou dans les deux scripts

**Objectif** : la bêta ne démarrait plus sur `servlefchr` après la fusion de `beta` dans `main` (PR #262). Trouver la cause, la corriger et l'inscrire dans le dépôt pour qu'elle ne revienne pas.

**Cause**
- Docker vient du **snap** sur `servlefchr` (29.10.0, rev 3681). Son profil AppArmor refuse `no-new-privileges`.
- Les cinq conteneurs bêta bouclaient : `exec /entrypoint.sh: operation not permitted`, code 255, puis `install` échouait à `attendre_ports` (code 4 du GUI).
- Noyau : `apparmor="DENIED" operation="exec" info="no new privs" profile="snap.docker.dockerd" name="/entrypoint.sh"`.
- Le `.env` réécrit par le GUI n'avait pas la clé : le Compose retombait sur `:-true`. Les conteneurs de 18:59 n'avaient pas l'option (aucun refus AppArmor entre 18:40 et 19:10) ; ceux de 20:27 la portaient et mouraient.

**Corrigé**
- `fabsuite_beta.sh` : nouvelle fonction `profil_securite_docker`, appelée par `repair-env` et par `install`. Elle lit `scripts/docker_snap_check.sh` (même détecteur que le stable) ; sur Docker snap, elle écrit `FABSUITE_NO_NEW_PRIVILEGES=false` dans le `.env` bêta, dit `deja false` quand c'est déjà le cas, et ne touche à rien sur Docker apt.
- `fabsuite-ubuntu.sh` : **inchangé**. Son `ensure_docker_security_profile` faisait déjà exactement cela : même détecteur, même clé, même valeur `false`.
- Le GUI réécrit le `.env` à chaque « Installer la bêta » : le garde-fou placé dans `install` répare donc l'environnement même quand la clé manque.

**Tests**
- `tests/test_migration_proxies.py`, classe `ProfilSecuriteDockerTest` : snap sans clé → `false` ; snap avec `true` → remplacé sans doublon ; snap avec `false` → `deja false` ; apt → fichier inchangé (sans clé, ou avec `true`) ; espaces autour du `=` ; les deux scripts partagent le détecteur et la clé, et `repair-env` comme `install` appellent le garde-fou. Le détecteur est remplacé par un faux dans un dossier temporaire : aucun test ne dépend de l'hôte.

**Docs**
- `INSTALL_UBUNTU.md` (étape Docker) et `docs/ACCES_TLS.md` : pourquoi le snap refuse l'option, ce que font les deux scripts, renvoi vers Docker apt.

**Vérifié**
- Sur `servlefchr` : `repair-env` code 0 puis `install` code 0 ; cinq conteneurs `healthy`, `restart=0`, 200 sur 3101/5655/5100/5680/5690 en local et sur `192.168.1.65` ; aucun refus AppArmor depuis.
- Cas GUI rejoué : clé retirée du `.env`, `install` la réécrit et les cinq services restent sains.

**Non vérifié**
- Le démarrage réel sur un hôte Docker apt : seule l'absence d'écriture de la clé est testée, pas un `docker compose up`.
- Une bascule snap → apt laisse la clé `false` en place ; les deux scripts se comportent de la même façon, ce n'est pas corrigé ici.

**Prochaine action** : fusionner la PR, puis remettre `~/fablab-suite-beta` sur la tête de `main`.

## 2026-12-10 — Mission 17 : beta passe dans main, GUI 2.15 et cinq releases

**Objectif** : rendre `main` à jour pour que `run_fabsuite_ssh.ps1 -Update` télécharge le GUI 2.15 sur le poste de Steven.

**Fait**
- PR #262 `beta` → `main` fusionnée en `4929ab8` (42 commits, sans conflit : `main` était un ancêtre de `beta`).
- CI complète verte sur `bf4fbec` : tests racine, contrat FabSuite, notes et changelogs, FabInventory, cinq scénarios Playwright.
- `Auto release` a posé les cinq tags sur `4929ab8` et publié leurs releases : FabHome 1.41.1, Fabtrack 2.24.1, FabBoard 3.20.1, PretGo 1.33.1, FabInventory 2.19.1.
- Correction avant fusion : l'animation de page gardait un `transform` sur `<main>`, ce qui plaçait les modales Bootstrap sous leur voile et rendait leurs boutons inaccessibles. Les cinq copies de `fabsuite-anim.css` ne le conservent plus ; la note figure dans les cinq versions.
- `main` : `$cacheSchemaVersion = 17`, badge du GUI `v2.15`.

**Vérifié**
- `origin/main` = `4929ab8` ; les cinq tags pointent `4929ab8` et chaque release a un corps non vide.
- `fabhome-v1.40.0` et `fabinventory-v2.17.0` existaient déjà depuis le 08/12 ; aucun tag rétroactif créé.

**Prochaine action** : lancer `run_fabsuite_ssh.ps1 -Update` sur le poste de Steven et vérifier le badge `v2.15` dans la fenêtre.

## 2026-12-10 — Mission 16 : debug coupé, limite de connexion unique, cookie Secure vérifié

**Objectif** : trois durcissements sur `beta`, sans nouvelle fonctionnalité et sans changer l'interface. `main` intacte, aucun tag.

**Modifié**
- **Mode debug** : `fabsuite_core/config.py` (cinq copies identiques) gagne `debug_enabled()` ; les cinq `app.py` l'appellent. Sans `FLASK_DEBUG=1`, le serveur démarre sans la console Werkzeug. Fabtrack et FabBoard passaient par défaut à `1` hors Docker ; FabInventory lisait `DEBUG`, elle lit maintenant `FLASK_DEBUG` comme les autres. `FLASK_DEBUG=true` ou `yes` ne suffit plus.
- **Limite de connexion** : la règle du noyau passe de 5 échecs par minute à **5 échecs par IP sur 15 minutes**, la plus stricte des deux. FabInventory garde son propre compteur (Réponse 429 et `Retry-After`) mais lit `LOGIN_MAX_FAILURES`, `LOGIN_WINDOW_SECONDS` et `LOGIN_LOCKOUT_SECONDS` depuis `fabsuite_core.auth` : aucun chiffre recopié.
- **Cookie Secure** : déjà en place sur `beta` depuis les missions TLS 6 et 7. Vérifié et couvert : `TRUSTED_PROXIES` + `X-Forwarded-Proto: https` suffit, sans `COOKIE_SECURE` ; en HTTP simple, le cookie reste sans `Secure`. Le critère est écrit dans `docs/ACCES_TLS.md`.

**Tests**
- `tests/test_hardening.py` : défaut coupé dans les cinq `app.py`, `FLASK_DEBUG=1` active encore le debug, cinquième échec puis blocage encore présent après 61 secondes, FabInventory sans chiffre recopié, cookie `Secure` derrière un proxy de confiance et absent pour un pair non fiable.
- Les cinq versions passent en patch (FabHome 1.41.1, Fabtrack 2.24.1, PretGo 1.33.1, FabBoard 3.20.1, FabInventory 2.19.1), avec notes de version et changelog.

**Non vérifié**
- Aucun accès HTTPS réel derrière un proxy dans cette session : le cookie est vérifié par le client de test Flask, pas par Caddy sur `servlefchr`.

## 2026-12-10 — Coquille du GUI en sept vues, menu fixe à gauche

**Objectif** : quinzième mission sur `beta`. La maquette validée par Steven (« celle du bas me plait beaucoup plus ») remplace la colonne unique du GUI par une fenêtre à menu latéral fixe. Aucune fonction perdue, aucune app touchée, `main` intacte, aucun tag.

**Modifié (`web/index.html`, `web/css/app.css`, `web/js/app.js`)**
- **Menu fixe 248 px** : « FabSuite », l'état du serveur (pastille + texte de connexion), puis sept entrées — Santé, Installation, Sauvegardes, Alertes, Nettoyage, Canal bêta, Journal — avec l'entrée active surlignée. Le menu ne défile pas.
- **Barre haute 56 px** : titre de la vue à gauche, pastille d'état globale à droite (`Tout est sain · N / N`, ambre ou rouge avec le nombre en cause).
- **Vue Santé** : bandeau (prochaine sauvegarde, dernière vérification, résumé, bouton Vérifier), trois cartes Sauvegarde / Vérification / Disque, deux cartes Alertes / Canal bêta avec une action principale chacune, les contrôles détaillés existants, la carte Espace & maintenance (Applications / Timers), puis le journal replié en monospace.
- **Déplacements** : Installation locale + Serveur SSH + Connexion et les phases Préparation / Déploiement / Monitoring + compte admin PretGo + maintenance dossiers dans **Installation** ; snapshots, test de restauration et copie hors-site dans **Sauvegardes** ; webhook, e-mail et leurs tests dans **Alertes** ; inventaire inchangé dans **Nettoyage** ; boutons bêta + commit et état des cinq apps dans **Canal bêta** ; terminal plein écran dans **Journal**. Aucun bouton, champ ou gestionnaire supprimé ; seules les trois enveloppes de la coquille (`sshViewTabs`, `sshInstallView`, `sshCleanupView`) sont remplacées par les vues.
- **Responsive** : sous 900 px, le menu se replie en hamburger avec fond cliquable ; l'état de l'action et Annuler restent dans la barre haute.
- **Version** : GUI 2.14 → **2.15** (badge de la coquille, ligne README, cache du lanceur 16 → **17** pour forcer le téléchargement de la nouvelle coquille).

**Ajouté (`fabsuite_ssh_gui.py`)**
- `beta_status()` et son exposition Eel : lecture seule, sans upload ni action, du dossier bêta, des commits bêta et stable (`git rev-parse`), de la branche et du nombre de conteneurs `-beta`. Les cinq apps viennent des contrôles `container-*` déjà rendus par `health_report()`.

**Vérifié**
- `python3 -m py_compile fabsuite_ssh_gui.py` OK ; `node --check web/js/app.js` OK.
- Tests ciblés : canal bêta (version v2.15), panneau maintenance (carte désormais dans Santé), sauvegarde / restauration, PretGo, centre de santé.
- Captures Chromium headless des sept vues en 1440×900 et du menu replié à 900 px : `captures/gui-refonte/` (non versionnées).

**Non vérifié**
- Fenêtre Windows réelle et Eel : la coquille est vérifiée sur le HTML servi en Chromium headless, pas dans la fenêtre Edge/Chrome en mode application.
- Aucun serveur SSH : les captures injectent des valeurs simulées (commit, disque, états des apps) ; elles ne prouvent pas une lecture réelle sur `servlefchr`.
- Pas de thème clair/sombre séparé : le GUI garde sa charte actuelle (contenu clair, menu clair, terminal sombre).

---

## 2026-12-10 — FabInventory aligné sur la politique de session des cinq apps

**Objectif** : treizième mission sur `beta`. La mission 12 laissait un écart : FabInventory n'avait ni expiration d'inactivité ni verrou de `/admin/settings`. Décision de Steven : « j'aime l'uniformité, donc il faut appliquer la même règle partout ». Même règle exactement, dans les cinq applications. Aucun tag, `main` intacte.

**Corrigé**
- **Une seule règle** : `fabsuite_core/auth.py` (5 copies identiques) expose `init_session_policy`, avec la même expiration et la même garde de zone que `init_admin_auth`. FabInventory l'appelle avec ses propres `login_endpoint`, `unlock_endpoint` et `zone_applies` ; il garde ses comptes en base et ne duplique plus la règle.
- **Inactivité 120 min** : `last_activity` est posé à la connexion locale et SSO FabInventory. La durée vient de `FABSUITE_SESSION_IDLE_MINUTES`, lue à chaque requête (`0` désactive) ; à l'expiration, retour à `/admin/login?session=expired&next=…` avec le message commun.
- **Verrou `/admin/settings`** : nouvelle page `/admin/unlock` (mot de passe redemandé, 30 min par défaut, `FABSUITE_ADMIN_UNLOCK_MINUTES`, `0` désactive). `admin_unlocked_at = 0` à la connexion : la première entrée demande le mot de passe. Les pages courantes, les lectures d'API et les écritures d'inventaire ne demandent rien. Un technicien reçoit 403, sans écran de déverrouillage. La page de changement de mot de passe imposé reste ouverte, et un changement réussi ouvre la zone.
- **Saisie** : FabInventory utilise désormais le script commun (`CSRF_SCRIPT`) au lieu d'une copie locale. Le brouillon disparaît aussi après une écriture pleine page réussie : le serveur dépose un marqueur court (`fabsuite_brouillon_soumis`) que le script consomme au chargement suivant. La clé est la page d'origine (`Referer` de même origine, chemin et requête), donc une action qui poste vers une autre route efface bien le brouillon de la page. Une redirection d'erreur ou vers la connexion ne l'efface pas. La déconnexion revient avec `deconnexion=1`, même si la session a déjà expiré, pour vider les brouillons du poste.
- **Compose** : les deux fichiers FabInventory transmettent `FABSUITE_ADMIN_UNLOCK_MINUTES` (défaut 30).
- **Version** : FabInventory 2.19.0, notes de release P62 et changelog README générés.
- **Docs** : `docs/APPLICATIONS.md` corrigé — FabInventory n'est plus exclu de la règle de synchronisation de `fabsuite_core` (le dossier y est depuis le socle commun), les cinq copies doivent rester identiques.

**Vérifié**
- `FabInventory/tests/test_session_policy.py` : 16 tests OK (défaut 120, variable qui surcharge, `0` désactive, entrée dans les réglages, mauvais mot de passe, ouverture, expiration à 31 min avec session normale encore ouverte, `0` désactive le verrou, technicien 403, lectures d'API et écriture d'inventaire ouvertes, script de brouillon, déconnexion et déconnexion expirée, marqueur d'écriture pleine page sur la page d'origine, absence de marqueur sur erreur ou connexion).
- `tests/run_all.py` FabInventory : 52 modules OK (51 → 52 avec le nouveau module).
- `tests/test_brouillon_navigateur.py` (`FABSUITE_E2E=1`) : preuve Chromium réelle en 83 s — expiration à 1 minute, reconnexion, champs et libellé restaurés, toast affiché, `/admin/settings` redirigé vers `/admin/unlock`, mauvais puis bon mot de passe, brouillon absent après une création réussie. Captures : `captures/brouillon-fabinventory/`.
- Racine : 918 tests OK (5 ignorés), contrat inclus. `ruff check .` OK.

**Portée retenue**
- Le verrou couvre la page `/admin/settings`, nommée par Steven ; les autres pages `/admin` gardent leur contrôle de rôle. Si « zone d'administration » doit couvrir aussi les comptes, le journal ou la sauvegarde, c'est une décision à prendre, pas un oubli.
- `FABSUITE_ADMIN_UNLOCK_MINUTES` est transmise par les deux Compose FabInventory et par les cinq services du Compose racine, et documentée dans `.env.example`.

**Non vérifié**
- Aucune attente réelle de 2 h : la limite a été réglée à 1 minute pour la preuve, et la mécanique est la même que celle testée à 121 minutes en unitaire.
- Aucun Docker ici : comportement observé sur le serveur de développement, pas sur `servlefchr`.
- Le parcours SSO FabInventory est couvert par les tests existants et la présence des marqueurs, pas par une connexion réelle à FabDesk.

---

## 2026-12-10 — Session longue, réglages verrouillés, saisie jamais perdue

**Objectif** : douzième mission sur `beta`. Une session expirée pendant la saisie d'une mission Fabtrack obligeait à se reconnecter et perdait le formulaire. Décision validée : 2 h d'inactivité pour l'usage normal, 30 min de verrou sur les seuls réglages d'administration, brouillon de saisie restauré après reconnexion. Aucun tag, aucune version, `main` intacte.

**Corrigé**
- **Inactivité 2 h** : `SESSION_IDLE_DEFAULT_MINUTES` passe de 30 à 120 dans les cinq copies de `fabsuite_core/auth.py`. `FABSUITE_SESSION_IDLE_MINUTES` reste lue à chaque requête (`0` désactive). Défaut Compose aligné (`:-120}`).
- **Verrou des réglages** : nouvel argument `admin_zone_paths` de `init_admin_auth`. Entrer dans la zone (session authentifiée) redirige vers `/admin/unlock`, qui redemande le mot de passe ; le déverrouillage dure `FABSUITE_ADMIN_UNLOCK_MINUTES` (30 par défaut, `0` désactive) puis expire. Une API de la zone répond 403 JSON avec `unlock_url`. Zones : FabHome `/admin`, `/api/settings`, `/api/config/` ; Fabtrack `/parametres`, `/setup`, `/api/settings/`, `/api/admin/`, `/api/backup/` ; PretGo `/admin/reglages`, champs personnalisés, sauvegarde, restauration, remises à zéro, démonstration ; FabBoard `/parametres`, `/api/parametres`. Connexion classique et SSO posent `admin_unlocked_at = 0` : la première entrée demande le mot de passe. Une session antérieure à la mise à jour garde l'accès jusqu'à sa prochaine connexion.
- **Saisie jamais perdue** : le script commun (`_CSRF_SCRIPT`, cinq apps dont FabInventory) garde les champs dans `sessionStorage` (`fabsuite:brouillon:`) à chaque frappe et sur `pagehide`. Au retour sur la même page, il restaure les champs vides, rouvre la fenêtre concernée et affiche « Saisie restaurée après reconnexion. ». Les mots de passe, fichiers et champs cachés sont exclus. Le brouillon est effacé après une écriture réussie (fetch 2xx, drapeau « soumis » : aucun doublon de mission), à la déconnexion (`/admin/logout` revient avec `deconnexion=1`, qui vide tous les brouillons du poste) et au plus tard après deux heures.
- **Écritures et lectures séparées** : `admin_zone_write_paths` verrouille les seules écritures d'une API lue à chaque chargement. FabBoard garde `GET /api/parametres` ouvert (dashboard) et verrouille ses PUT ; Fabtrack et FabHome font de même pour leurs API de réglages.
- **Réponse 403** : un 403 portant `unlock_url` est suivi par le script commun, donc une page dont l'écriture est refusée amène au déverrouillage au lieu d'échouer en silence.
- **/missions/api et /stock/api** : `_wants_json` reconnaît tout chemin contenant `/api/`. Une session expirée pendant un appel fetch Fabtrack répond 401 JSON (au lieu d'une redirection HTML), donc le navigateur renvoie vers la connexion.

**Vérifié**
- `tests/test_auth_sessions.py` : 26 tests OK, dont 11 nouveaux (défaut 120 min, verrou : redemande, mauvais mot de passe, ouverture puis expiration à 31 min, pages normales intactes, API 403, lecture ouverte et écriture verrouillée, marqueur de déconnexion, `0` désactive, session antérieure tolérée) et l'identité des cinq copies de `auth.py`.
- `Fabtrack/tests/test_brouillon_saisie.py` : 5 tests OK (script livré, mots de passe exclus, vidage à la déconnexion, pas de retour après écriture réussie, écriture expirée refusée en 401 avec `login_url` et aucune mission créée).
- `Fabtrack/tests/test_brouillon_navigateur.py` (`FABSUITE_E2E=1`) : preuve Chromium réelle, jouée ici — saisie conservée, mission non créée à l'expiration, un seul enregistrement après reconnexion, brouillon absent au retour.
- Suites complètes : Fabtrack OK, FabHome 340 OK, FabBoard OK, PretGo OK.
- Preuve navigateur Playwright sur Fabtrack (serveur isolé, `FABSUITE_SESSION_IDLE_MINUTES=1`) : formulaire de mission rempli, expiration pendant la saisie, clic Enregistrer, reconnexion, la fenêtre se rouvre avec titre, description et priorité intacts. Captures : `captures/brouillon/`.

**Non vérifié**
- Aucun Docker ici : comportement observé sur le serveur de développement, pas sur `servlefchr`.
- FabInventory garde son authentification propre : son code ne lit pas `FABSUITE_SESSION_IDLE_MINUTES` et n'a **aucune expiration d'inactivité** (déjà le cas avant cette mission), et `/admin/settings` n'est pas branché sur le verrou. Seul le brouillon de saisie y a été ajouté. À traiter dans une mission dédiée si Steven veut la même politique.
- Les formulaires classiques (POST pleine page) gardent leur brouillon après un enregistrement réussi tant que la page n'est pas rechargée : le nettoyage automatique ne couvre que les écritures fetch.

**Prochaine action** : sur la bêta déployée, ouvrir Paramètres (mot de passe demandé), remplir une mission puis attendre l'expiration pour confirmer le parcours réel.

## 2026-12-10 — Contraste des pastilles d'état

**Objectif** : onzième mission sur `beta` — le bilan accessibilité relève 3,69:1 sur la pastille de FabInventory et 3,07:1 sur celle de PretGo pour un texte à 11 px. Cible WCAG AA : 4,5:1 pour le texte, 3:1 pour les éléments graphiques. Aucun tag, aucune version, `main` intacte.

**Corrigé**
- **Texte de pastille par application** : nouvel ensemble de jetons `--fs-app-*-pastille` dans les cinq copies de `fabsuite_core/static/fabsuite-tokens.css` : FabHome `#8a5205`, FabTrack `#3f6212` (inchangé), FabBoard `#5b1a8f`, PretGo `#0b3d55`, FabInventory `#7a2a0e`. Le fond reste l'accent clair de l'app.
- **Lanceur FabHome** : `launcher.css` applique chaque paire par `data-suite-app-key`, donc sur le lanceur et sur la page des outils. Le point et la flèche de la pastille reprennent le texte. Une app inconnue garde les accents de son manifeste.
- **Raccourcis** : chaque couleur reçoit `--sc-color-fort`, ton plus foncé de la même teinte. L'icône de la tuile et le point du sélecteur l'utilisent ; le point garde son rôle de choix de couleur.
- **Docs** : `docs/STYLE-FABSUITE.md` gagne le texte de pastille dans le tableau des accents (règle 5.5), la règle 6.4 mise à jour, et les ratios avant/après (règle 8.4).

**Ratios mesurés** (texte sur le fond de la pastille) : FabHome 3,66 → 4,74 ; FabTrack 4,62 → 4,62 ; FabBoard 4,41 → 5,34 ; PretGo 3,07 → 6,00 ; FabInventory 3,69 → 4,89.

**Vérifié**
- `FabHome/tests/test_contraste_pastilles.py` : 5 tests (4,5:1 sur les cinq paires, copies identiques, règles du lanceur, 3:1 sur les cinq tuiles, ton fort utilisé). Suite FabHome : 340 OK.
- CI racine : OK (5 ignorés), contrat inclus. `ruff` : code 0.
- Captures Playwright réelles du lanceur, avant (CSS de `HEAD`) et après, sur PretGo, Fabtrack, FabBoard et FabInventory : le navigateur rend 3,07 / 4,62 / 4,41 / 3,69 avant, 6,00 / 4,62 / 5,34 / 4,89 après. Tuiles de raccourci : pire cas 2,45 avant, 4,58 après. En-tête FabHome : 6,75, inchangé.

**Non vérifié**
- Pas de Docker ici : rendu sur le serveur de développement, pas sur `servlefchr`.
- Les pastilles de FabHome ne figurent pas sur sa propre carte : mesurées dans la barre encre (6,75:1) et dans les jetons partagés.

**Prochaine action** : vérifier les cinq pastilles dans le navigateur sur la bêta déployée.

## 2026-12-10 — Migration des .env existants et scripts exécutables

**Objectif** : dixième mission sur `beta` — corriger deux défauts d'outillage laissés par le test réel : un `.env` existant garde `TRUSTED_PROXIES=10.83.0.0/24`, et les deux scripts n'ont pas le bit exécutable. Aucun tag, aucune version, `main` intacte.

**Corrigé**
- **Migration stable** : `ensure_trusted_proxies_network` reconnaît aussi nos anciennes valeurs `10.83.0.0/24` à `10.83.5.0/24` (plus `172.16.0.0/12` et `192.168.0.0/16`) et les remplace par `10.83.0.0/16`, avec `MIGRATION TRUSTED_PROXIES`. Une valeur choisie reste signalée, jamais écrasée. Les commentaires, les commentaires de fin de ligne, les espaces autour du `=` et les CRLF sont préservés.
- **Migration bêta** : nouvelle action `fabsuite_beta.sh repair-env`, utilisable sans le helper stable. Elle redémarre les conteneurs bêta en marche pour appliquer la valeur ; `fabsuite_beta.sh install` l'exécute aussi avant de démarrer. Le helper stable redémarre de la même façon les conteneurs stables en marche.
- **Centre de contrôle** : `TRUSTED_PROXIES` trop étroite → état « Bloqué », cause en français (passerelles `10.83.1.1` à `10.83.5.1`), bouton « Réparer l'environnement ». Valeur choisie → « Attention », sans bouton de réparation. Valeur absente → aucune ligne, le défaut s'applique.
- **Bit exécutable** : `fabsuite-ubuntu.sh` et `fabsuite_beta.sh` passent en mode `100755` dans l'index Git. `bootstrap_repo` et `fabsuite_beta.sh prepare` font `chmod +x` après merge ou clone, pour les installations existantes. Un fichier modifié localement bloque le `git merge --ff-only` : le script refuse la mise à jour, rien n'est écrasé, et le `chmod` ne s'applique qu'après un merge réussi.

**Vérifié**
- `tests/test_migration_proxies.py` : 19 tests (ancienne `/24`, espaces autour du `=`, commentaire de fin de ligne, valeur inconnue, valeur absente, `/16` déjà juste, commentaires, CRLF, action `repair-env` réelle sur une bêta, redémarrage après migration, centre de contrôle, mode Git `100755`, rattrapage `chmod`).
- `bash -n` sur les deux scripts : code 0. CI racine : OK (5 ignorés). Contrat inclus. `ruff` : code 0.

**Non vérifié**
- Aucun Docker ici : la migration est prouvée sur de vrais fichiers `.env`, pas sur un serveur déployé.
- Le changement de mode après un merge Git réel sur `servlefchr` n'est pas observé ; le rattrapage `chmod` est testé comme texte.

**Prochaine action** : sur une bêta existante, lancer `cd ~/fablab-suite-beta && ./fabsuite_beta.sh repair-env`.

## 2026-12-10 — Canaux étanches, update répare l'environnement, confiance proxy élargie

**Objectif** : neuvième mission sur `beta` — corriger trois défauts de nos outils révélés par le déploiement réel de `7108596` sur `servlefchr`. Aucun tag, aucune version, `main` intacte.

**Corrigé**
- **`fabsuite-ubuntu.sh` refuse la bêta** : `refuser_canal_beta_fichier` lit le fichier avant toute écriture, puis `refuser_canal_beta` vérifie les variables chargées. Signaux lus : `FABSUITE_CHANNEL=beta`, `GIT_BRANCH=beta`, `FABSUITE_BACKUP_DIR`/`FABSUITE_RESTORE_DIR` en `-beta`, `COMPOSE_PROJECT_NAME` en `fabsuite-beta`. Jamais le nom du dossier. Message français : conteneurs stables, risque concret, action `fabsuite_beta.sh`, code 2, aucune action Docker. `repair-env` est refusé aussi (garde interne).
- **`fabsuite_beta.sh` refuse le stable** : `refuser_si_pas_beta` avant `prepare`, `install`, `stop`, `backup`. Refus si `BETA_DIR == STABLE_DIR`, ou si le `.env` beta n'a pas `FABSUITE_CHANNEL=beta`, ou si son `INSTALL_DIR` ne pointe pas sur `BETA_DIR`.
- **Sauvegarde beta** : nouvelle action `fabsuite_beta.sh backup`, puisqu'un environnement beta n'est plus piloté par le helper stable. Même module `suite_backup.py`, conteneurs `-beta`.
- **`update` exécute `repair-env`** après le `git fetch` et avant le redémarrage : la migration `TRUSTED_PROXIES` ne dépend plus d'un geste manuel.
- **`TRUSTED_PROXIES=10.83.0.0/16`** : couvre le réseau stable (`10.83.0.0/24`, passerelle `10.83.0.1`) et les cinq sous-réseaux de la bêta (`10.83.1.0/24` à `10.83.5.0/24`, passerelles `10.83.1.1` à `10.83.5.1`). Sept Compose, cinq Dockerfiles, `repair-env` et le panneau FabHome. Le sous-réseau `FABSUITE_SUBNET` reste `10.83.0.0/24`.
- **Sonde** : `scripts/verifier_cookie_secure.py` lit les `Set-Cookie` et sort 0 (tous `Secure`), 1 (au moins un sans `Secure`), 3 (aucun cookie), 2 (erreur réseau).
- **Docs** : tableau dossier/installation/mise à jour/sauvegarde dans `INSTALL_UBUNTU.md`, `docs/CANAL_BETA.md` et `README.md` ; les deux canaux cohabitent ; `docs/ACCES_TLS.md` décrit les deux déploiements et la sonde.

**Vérifié**
- `tests/test_canaux_isoles.py` : 26 tests (gardes exécutées en bash réel, refus sans écriture y compris en CRLF, ports +100 seuls, `$HOME` dans `INSTALL_DIR`, noms de conteneurs `-beta`, ordre `bootstrap` → `repair-env` → redémarrage, `/16`, docs, sonde avec faux serveur).
- `fabsuite-ubuntu.sh update --env-file <env beta>` : code 2, message de refus, fichier identique avant/après (aucune clé générée). `repair-env` : code 2. `bash -n` sur les deux scripts : code 0.
- FabHome : 335 tests OK. CI racine : OK (5 ignorés). `ruff check .` : code 0.

**Non vérifié**
- Aucun Docker ici : les passerelles `10.83.x.1` et le cookie `Secure` à travers Caddy dans la bêta ne sont pas observés.
- `fabsuite_beta.sh backup` et `scripts/verifier_cookie_secure.py` ne sont pas lancés contre une vraie bêta sur `servlefchr`.

**Prochaine action** : sur `servlefchr`, lancer la bêta par `cd ~/fablab-suite-beta && ./fabsuite_beta.sh prepare && ./fabsuite_beta.sh install`, puis `python3 scripts/verifier_cookie_secure.py --url https://<hôte>:3443/ --insecure`.

## 2026-12-10 — Mémoire par application et dossier de sauvegarde réel

**Objectif** : huitième mission sur `beta` — le durcissement de la mission 4 étouffait PretGo (497,6 Mo sur 512, tué par le noyau le 10/12), et la bêta n'avait aucune sauvegarde parce que son dossier annoncé n'existait pas. Aucun tag, aucune version, `main` intacte.

- **Limites mémoire par application** : l'ancien plafond uniforme de 512 Mo est remplacé dans les sept Compose. PretGo passe à 768 Mo (497,6 Mo mesurés sur `servlefchr` + 54 % de marge). Quatre processus `waitress-serve` ont été tués en 8 jours, seul PretGo est identifié : Fabtrack, FabBoard et FabInventory reçoivent le même plafond de 768 Mo par prudence, sans être nommées dans le journal. FabHome garde 640 Mo (43 Mo au repos et 73 Mo au pic local ; son point d'entrée n'est pas `waitress-serve`). Chaque limite se règle par variable : `FABHOME_MEM_LIMIT`, `FABTRACK_MEM_LIMIT`, `PRETGO_MEM_LIMIT`, `FABBOARD_MEM_LIMIT`, `FABINVENTORY_MEM_LIMIT`. Le calcul est dans un commentaire de `docker-compose.yml`, dans `README.md` (« Mémoire des conteneurs ») et dans les deux exemples d'environnement. Caddy garde 512 Mo : il ne charge ni base ni modèle. `/tmp` est un `tmpfs` limité à 128 Mo dans les sept Compose d'application : il compte dans la limite mémoire et ne peut plus grossir sans borne.
- **Mesures locales** (waitress, 4 fils, au repos puis 40 requêtes) : FabHome 43-44 Mo, Fabtrack 44-46, PretGo 50-52, FabBoard 46, FabInventory 63-65 Mo de RSS. Elles servent de plancher : la mesure serveur de PretGo est dix fois plus haute, car la limite du conteneur compte aussi le cache de fichiers.
- **Autres limites** : `cpus: 1.0` ralentit mais ne tue pas ; `pids_limit: 256` reste très au-dessus des 5 ou 6 fils observés. Seule la mémoire peut produire le code 137. Le centre de contrôle reconnaît désormais `Exited (137)` et `Restarting` : message en français, cause « manque de mémoire », variable à augmenter nommée.
- **Dossier de sauvegarde** : `fabsuite-ubuntu.sh` gagne `ensure_backup_dir`, appelé par `install`, `backup` et `install-backup-timer`. Il crée le dossier annoncé, dit qu'il est prêt, ou échoue avec `destination non inscriptible` et le dossier parent à vérifier. `fabsuite_beta.sh` crée le `FABSUITE_BACKUP_DIR` de la bêta au moment de l'installation (avec `$HOME` et `~` développés) et refuse clairement si le dossier ne peut pas être créé. La bêta n'installe aucun timer : `docs/CANAL_BETA.md` donne la commande manuelle avec l'environnement beta.

**Vérifié**
- `ensure_backup_dir` exécuté pour de vrai : dossier créé (code 0), échec sur un parent qui est un fichier (code 2, message avec `FABSUITE_BACKUP_DIR`).
- `tests/test_memoire_et_sauvegarde.py` : 9 tests (limites par application, ancienne limite disparue, calcul documenté, variables documentées, dossier de sauvegarde, code 137, redémarrage en boucle).
- `bash -n fabsuite-ubuntu.sh` et `bash -n fabsuite_beta.sh` : code 0. Compose relus par PyYAML.
- Suites racine, apps, contrat et `ruff` : codes de sortie consignés dans le compte rendu de mission.

**Non vérifié**
- Aucun Docker ici : les chiffres de `servlefchr` (PretGo 497,6 Mo, quatre tués) sont la seule référence réelle. Les 768 Mo et 640 Mo sont un calcul sur cette mesure, pas une observation après redémarrage.
- Le code 137 réellement affiché par `docker ps` : simulé dans les tests, pas observé sur le serveur.
- La création du dossier sur `servlefchr` : la fonction est testée localement, pas exécutée sur le serveur.

---

## 2026-12-10 — Cookie `Secure` déterministe, ports vérifiés, Caddy propre

**Objectif** : septième mission sur `beta` — corriger trois défauts du second test réel sur `servlefchr` : le cookie `Secure` ne sort que sur FabHome selon l'adressage Docker, `scripts/tls_ports_check.py` annonce libres des ports qu'il n'a pas pu tester, `caddy fmt` et l'avertissement QUIC. Aucun tag, aucune version, `main` intacte.

- **Cookie `Secure` sur les cinq applications** : le réseau de la suite a désormais un sous-réseau fixe. `docker-compose.yml` déclare `networks.default` avec `name: fabsuite` et `subnet: ${FABSUITE_SUBNET:-10.83.0.0/24}` ; `TRUSTED_PROXIES` a le même défaut `10.83.0.0/24`. Le pair vu par chaque application derrière Caddy est la passerelle `10.83.0.1` ou l'adresse de Caddy sur ce même réseau : les deux sont dans la plage, donc les cinq sortent un cookie `Secure`. La confiance reste un seul `/24`, jamais `0.0.0.0/0`. Le nom de réseau neuf évite de dépendre d'un ancien réseau créé au hasard. Chaque Compose d'application lancée seule fixe son propre `/24` (`10.83.1.0/24` à `10.83.5.0/24`) avec le même défaut de `TRUSTED_PROXIES` ; deux applications seules côte à côte ne se gênent pas. Les cinq images passent `ENV TRUSTED_PROXIES=10.83.0.0/24`.
- **Ancienne valeur sur le serveur** : `fabsuite-ubuntu.env` peut encore contenir `TRUSTED_PROXIES=172.16.0.0/12,192.168.0.0/16` ; elle passe avant le défaut et rendrait le correctif inutile. `repair-env` remplace cet ancien contournement par `10.83.0.0/24` (`MIGRATION TRUSTED_PROXIES`) et signale un réseau `fabsuite` existant avec une autre plage. Une valeur volontairement différente n'est pas écrasée. Le panneau n'écrit plus de ligne `TRUSTED_PROXIES` et avertit quand la valeur en vigueur ne couvre pas `10.83.0.1`.
- **Contrôle des ports honnête** : `scripts/tls_ports_check.py` lit d'abord `/proc/net/tcp` et `/proc/net/tcp6` (lisibles sans droits) pour les ports déjà liés, puis tente un bind. Trois états : libre, occupé, non vérifiable (droits). Codes de sortie : `0` libre, `1` occupé, `2` argument illisible, `3` contrôle incomplet. Un port non vérifiable n'est plus jamais annoncé libre. Le message donne la règle sudoers limitée à `ss` et `lsof` (`NOPASSWD`) pour identifier le processus sans mot de passe. Le panneau FabHome rappelle le code 3.
- **Caddy** : les deux Caddyfiles passent `caddy fmt --overwrite` (plus aucune différence). HTTP/3 est coupé par `servers { protocols h1 h2 }` dans les deux fichiers : l'avertissement de tampon UDP QUIC au démarrage disparaît, HTTP/1.1 et HTTP/2 restent disponibles.

**Vérifié**
- `caddy fmt --diff` : code 0 sur les deux fichiers ; `caddy validate` : code 0 sur les deux, aucune mention QUIC dans la sortie.
- Les cinq applications servies par le vrai binaire Caddy sur `127.0.0.1` (ports 4443 à 4447, `TRUSTED_PROXIES=127.0.0.1/32`) renvoient un cookie `Secure` ; en HTTP direct, aucune ne le fait. Journal de Caddy : zéro avertissement QUIC.
- Cookie de session `Secure` produit par les cinq applications quand la requête arrive avec `X-Forwarded-Proto: https` depuis un pair de `TRUSTED_PROXIES`, et sans `Secure` en HTTP simple.
- `scripts/tls_ports_check.py` : port occupé → code 1 ; port libre → code 0 ; port non vérifiable simulé → code 3 avec « incomplet », sans phrase « tous libres » ; port listé dans un faux `/proc/net/tcp` → occupé même si le bind dirait libre.
- Tests des applications touchées, contrat, CI racine, `ruff`, codes de sortie consignés dans le compte rendu de mission.

**Non vérifié**
- Le démarrage réel des conteneurs et le réseau Docker `fabsuite` : aucun binaire `docker` ici. Le cookie est prouvé au niveau des applications, pas à travers Caddy dans Docker.
- La règle sudoers : décrite et testée comme texte, pas installée sur un serveur.
- La migration `repair-env` : le code et ses messages sont testés comme texte, pas exécutés sur un vrai `fabsuite-ubuntu.env`. Le réseau Docker `10.83.0.0/24` n'est pas observé (pas de Docker ici).
- Un port réellement occupé par un conteneur dans un autre espace de noms : simulé par un faux `/proc/net/tcp` et par un port réellement écouté ici.
- Le niveau 3 réel (DNS public, ACME), le nom mDNS de bout en bout et l'import du certificat par système.

---

## 2026-12-10 — Trois correctifs du déploiement TLS réel (cookie, IP, ports)

**Objectif** : sixième mission sur `beta` — corriger les trois défauts constatés sur le serveur `servlefchr` (cookie de session sans `Secure` derrière le proxy, `TLS_HOST` en IP qui échoue, ports 80/443 déjà pris). Aucun tag, aucune version, `main` intacte.

- **Cookie `Secure`** : waitress 3 efface les en-têtes `X-Forwarded-*` de tout pair non fiable, même du proxy ; c'était la cause. Les cinq `Dockerfile` passent `--no-clear-untrusted-proxy-headers` et déclarent `ENV TRUSTED_PROXIES=172.16.0.0/12`. La confiance reste décidée dans `fabsuite_core.auth` par le filtre CIDR de `TRUSTED_PROXIES` : `ProxyFix` ne s'applique que si le pair appartient au réseau, et le cookie passe en `Secure` à chaque requête HTTPS. `--trusted-proxy` de waitress n'est pas utilisé : il n'accepte qu'une IP exacte ou `*`, un CIDR y est ignoré (mesuré sur 3.0.2). Un seul réglage reste : `TRUSTED_PROXIES`, avec `172.16.0.0/12` par défaut dans les sept Compose.
- **Adresse en IP** : `Caddyfile.interne` gagne `default_sni {$TLS_HOST}` : le certificat porte `IP Address:` dans son SAN et Caddy le présente quand le client n'envoie pas de SNI. Le panneau avertit pour une IP (clients anciens, renvoi vers un nom mDNS type `servlefchr.local`) et le niveau 3 refuse désormais une IP ou un nom en `.local`, `.lan`, `.home`, `.internal`, `.localhost`, `.test` (aucune autorité publique ne les signe).
- **Ports** : `docker-compose.yml` ne publie plus aucun port de Caddy. Chaque niveau a son fichier, et rien d'autre : `docker-compose.tls-interne.yml` publie les cinq ports HTTPS du niveau 2 (réglables : `TLS_PORT_FABHOME`…`TLS_PORT_FABINVENTORY`), `docker-compose.tls-acme.yml` publie `TLS_HTTP_PORT`/`TLS_HTTPS_PORT` (80/443) et sélectionne `Caddyfile.acme`. `TLS_CADDYFILE` disparaît : un seul fichier décide du niveau. Le panneau gagne trois champs de ports, une table « ports publiés par ce niveau » avec état (libre / déjà utilisé / non vérifiable dans un conteneur), l'avertissement, `scripts/tls_ports_check.py` et la commande `ss` de contrôle. Les valeurs saisies sont réaffichées après une erreur.
- **Application** : passerelle vers `deploy/caddy` inchangée ; FabHome joint toujours les applications par `host.docker.internal`.

**Vérifié**
- FabHome sous waitress 3.0.2 derrière Caddy (`https://127.0.0.1:3443`) : `set-cookie: …; Secure; HttpOnly; Path=/; SameSite=Lax` ; en HTTP direct, le même cookie reste sans `Secure`.
- Sans `--no-clear-untrusted-proxy-headers`, waitress 3.0.2 efface `X-Forwarded-Proto` (`None` côté WSGI) : défaut reproduit avant correctif.
- `--trusted-proxy=172.16.0.0/12` mesuré : en-têtes effacés (CIDR ignoré) ; `--trusted-proxy=127.0.0.1` fonctionne, d'où le choix du filtre applicatif.
- `caddy validate` OK sur les deux Caddyfiles ; avec `TLS_HOST=127.0.0.1`, certificat `IP Address:127.0.0.1` et `curl -k` sans SNI → 200, y compris avec deux certificats sur le même port.
- Tests : FabHome 334, FabTrack 163, PretGo 422, FabBoard 258, FabInventory 50 modules, CI racine 845 OK (5 ignorés), `ruff check .` OK. Nouveaux tests : option waitress et absence de joker dans les cinq images, ports par niveau, `default_sni`, refus d'une IP ou d'un nom `.local` au niveau 3, avertissement IP, port occupé / libre / dans un conteneur, script de contrôle des ports, valeurs conservées après erreur.

**Non vérifié**
- Le démarrage réel des conteneurs et le message Docker d'un port occupé : aucun binaire `docker` ici.
- L'erreur exacte `alert internal error` observée en production : non reproduite ; `default_sni` est le réglage prévu pour un client sans SNI, et il est validé.
- Un nom mDNS de bout en bout, le niveau 3 réel, l'import du certificat local par système.

---

## 2026-12-10 — Accès HTTPS optionnel (trois niveaux) et Docker snap

**Objectif** : cinquième mission sur `beta` — un accès chiffré optionnel sans imposer de nom de domaine, un panneau dans FabHome pour le choisir, et le correctif de portabilité Docker snap (`no-new-privileges` refusé par AppArmor). Aucun tag, aucune version, `main` intacte.

- **Trois niveaux** : 1 Simple (HTTP réseau local, défaut inchangé), 2 Chiffré sans domaine (Caddy `tls internal`, un port HTTPS par application : 3443 FabHome, 3444 FabTrack, 3445 PretGo, 3446 FabBoard, 3447 FabInventory), 3 Domaine + certificat public (ACME, sous-domaines `fabhome.<domaine>`, `fabtrack.`, `pretgo.`, `fabboard.`, `fabinventory.` sur 80/443). Chaque application garde sa propre adresse et reste à la racine : aucun chemin n'est réécrit.
- **Service Caddy optionnel** : `docker-compose.yml` gagne un service `caddy` dans le profil `tls` (`caddy:2.11.9-alpine`, `cap_drop: ALL` + `NET_BIND_SERVICE`, `read_only`, `no-new-privileges`, 512 Mo / 1 CPU). `docker compose up -d` ne le démarre jamais ; il faut `docker compose --profile tls up -d caddy`. Il joint les applications par les ports publiés de l'hôte (`host.docker.internal`), donc il fonctionne aussi quand chaque application est lancée seule. Caddyfiles dans `deploy/caddy/` (`Caddyfile.interne`, `Caddyfile.acme`), choisis par `TLS_CADDYFILE`.
- **Panneau FabHome** : `/acces-securise` (lien « Accès sécurisé » dans la barre d'édition du lanceur et dans la page Raccourcis). Trois cartes, champs adresse / domaine / courriel, validation, explication en français de chaque niveau, blocs de commandes à copier, adresses obtenues, marche à suivre pour télécharger et installer le certificat de l'autorité locale par système, et les limites. Le choix est enregistré dans `FABHOME_DATA/tls_access.json` (0600) ; FabHome ne redémarre pas les conteneurs.
- **Côté applications** : `fabsuite_core/auth.py` (5 copies identiques) gagne `init_proxy_support`. `TRUSTED_PROXIES` (liste CIDR) : `ProxyFix` ne s'applique que si le pair TCP appartient à ces réseaux, et le cookie de session passe en `Secure` à chaque requête quand la requête arrive en HTTPS par le proxy. Sans variable, le HTTP simple ne change pas. FabInventory appelle aussi `init_proxy_support`. Les sept fichiers Compose transmettent `TRUSTED_PROXIES`.
- **Docker snap** : `scripts/docker_snap_check.sh` reconnaît Docker snap (`/snap/docker`, `/var/snap/docker`, binaire sous `/snap`, sinon `docker info`). `fabsuite-ubuntu.sh` l'appelle à chaque `load_env` et, si le snap est détecté, écrit `FABSUITE_NO_NEW_PRIVILEGES=false` (variable lue par les sept Compose, défaut `true`) avec un message clair et le renvoi vers Docker apt. Le durcissement reste complet sur Docker apt.
- **Documentation** : `docs/ACCES_TLS.md` (les trois niveaux, commandes exactes, plan d'adressage, limites honnêtes, recommandation du dépôt apt) ; `.env.example` et `fabsuite-ubuntu.env.example` documentent les nouvelles variables.

**Vérifié**
- Les deux Caddyfiles passent `caddy validate` (Caddy 2.11.9).
- Niveau 2 servi en vrai : FabHome sur 3001, Caddy sur `https://127.0.0.1:3443` → 200, certificat émis par « Caddy Local Authority - ECC Intermediate ».
- Cookie de session `Secure` obtenu à travers Caddy (`Set-Cookie: …; Secure; HttpOnly; SameSite=Lax`), panneau accessible en HTTPS avec ce cookie ; `TRUSTED_PROXIES=127.0.0.1/32` nécessaire.
- Tests : FabHome 324, FabTrack 163, PretGo 422, FabBoard 258, FabInventory 50 modules, CI racine OK (5 ignorés), `ruff check .` OK.
- Captures : panneau 1440 et 390 (`captures/tls-panneau-1440.png`, `captures/tls-panneau-390.png`).

**Non vérifié**
- Le niveau 3 avec un vrai domaine et un vrai certificat public : il faut un DNS public et les ports 80/443 joignables.
- Le démarrage des conteneurs (`docker compose --profile tls up -d caddy`) : aucun binaire `docker` dans cet environnement.
- L'import du certificat local sur Windows, macOS, Firefox, Android et iOS.
- La capture navigateur de la page HTTPS : le navigateur de prévisualisation refuse `127.0.0.1` (`ERR_BLOCKED_BY_ADMINISTRATOR`) et n'accepte pas l'autorité locale. La preuve HTTPS est `curl` + `openssl s_client`.

---

## 2026-12-10 — Sécurité : session inactive, conteneurs durcis, dépendances surveillées

**Objectif** : quatrième mission sur `beta`, sur l'hygiène et la sécurité de la suite — expiration de session par inactivité, durcissement des fichiers Compose, contrôle hebdomadaire des dépendances, et deux défauts visibles (titre d'onglet, icône de raccourci). Aucun tag, aucune version, `main` intacte.

- **Session inactive** : `fabsuite_core/auth.py` (5 copies identiques) gagne `_expire_idle_session`, enregistré en tête des `before_request`. L'heure `last_activity` est avancée à chaque requête authentifiée, hors fichiers statiques. `FABSUITE_SESSION_IDLE_MINUTES` règle la durée (30 par défaut, `0` désactive, lue à chaque requête). À l'expiration : session vidée, audit `session_expired_idle`, retour à `/admin/login?session=expired&next=…` avec le message « Session expirée après inactivité. Reconnectez-vous. » ; une API répond 401 JSON. `_safe_next` refuse toujours une URL externe et la cible n'est jamais la connexion elle-même (pas de boucle).
- **Compose** : sept fichiers (racine, cinq apps, copie imbriquée FabInventory) — `mem_limit: 512m`, `cpus: 1.0`, `pids_limit: 256`, `cap_drop: [ALL]` puis quatre capacités minimales (`CHOWN`, `DAC_OVERRIDE`, `SETGID`, `SETUID`) pour le `chown` des volumes et `gosu`, `no-new-privileges`, `read_only: true`, `tmpfs: /tmp`. Les chemins d'écriture relevés dans le code restent tous dans des volumes : `data`, `static/uploads`, `/data`. FabBoard reçoit le volume `uploads` dans le Compose racine (sinon `read_only` cassait ses médias). `PretGo/docker-compose.dev.yml` reste inchangé : c'est un sur-couche de développement qui monte le code source.
- **Dépendances** : `.github/workflows/dependency-audit.yml` lance `pip-audit` sur les cinq `requirements.txt` avec `constraints.txt`, le lundi à 6h UTC et à la demande. Aucun déclencheur `pull_request` : une PR n'est jamais bloquée par une faille tierce.
- **Titres d'onglet** : « nom de la page · nom de l'app » partout. FabHome ne prend plus le titre du site comme titre d'onglet (`/installer` affiche « Installer les applications · FabHome », l'accueil « Accueil · FabHome ») ; FabTrack, PretGo, FabBoard et FabInventory suivent le même ordre, 65 gabarits de page nettoyés de leur suffixe d'app.
- **Icône du raccourci** : le modèle de données ne contient qu'une classe Bootstrap (`bi-globe`) pour « Mon Bureau Numérique » ; l'image cassée vient d'une icône image (`/uploads/icons/…` ou URL distante) dont le fichier manque. Aucun repli n'existait : l'image cassée restait. Le serveur remplace maintenant un fichier local absent par l'icône générique (`_shortcut_views`), et `launcher.js` fait de même pour une URL distante en échec.

**Verifié**
- FabHome 314 OK, FabBoard 258 OK, FabTrack 163 OK, PretGo 422 OK, FabInventory 50 modules OK, contrat 25 OK, CI racine 820 OK (5 ignores), `ruff` propre, 0 template KO sur les cinq apps, `node --check launcher.js` OK.
- Captures avant/apres 1440 et 390 (`artifacts/securite-2026-12-10/`) : image cassée du raccourci (avant, `naturalWidth = 0`) puis icône generique et titre « Accueil · FabHome » (apres) ; page de connexion avec « Session expirée après inactivité. Reconnectez-vous. » et `next=/raccourcis` (expiration obtenue avec `FABSUITE_SESSION_IDLE_MINUTES=1`).
- Compose relu par `yaml.safe_load` : chaque service porte `read_only`, `cap_drop`, `tmpfs`, `cpus`, et recoit `FABSUITE_SESSION_IDLE_MINUTES`.

**Non verifie**
- Le demarrage reel des cinq conteneurs : Docker n'est pas disponible dans cet environnement (aucun binaire `docker`). Le durcissement est valide par lecture du code et par le YAML, pas par un `docker compose up`.
- Le serveur de Steven ; le rendu des titres d'onglet dans un vrai navigateur n'a ete vu qu'en Chromium headless.

---

## 2026-12-10 — Coquille : le fond d'onglet glisse, la commande du GUI, le « A » en trop

**Objectif** : trois corrections de la revue de Steven sur `beta` — la transition d'onglet dans l'en-tete commun, la commande du GUI dans « Installer l'application », et la pastille « A » collee sous le bandeau beta du Dashboard FabBoard. Aucun tag, aucun merge sur `main`, versions inchangees.

- **Onglets** : `fabsuite-anim.css` gagne `.fs-onglets` / `.fs-onglets-fond` (mouvement 8) et un `fabsuite-anim.js` partage (5 copies identiques) pose un fond mobile sur l'onglet actif, memorise l'onglet quitte dans `sessionStorage` et le fait glisser a l'arrivee en 140 ms (`--fs-motion`), une seule fois. Sans JS, sans feuille ou barre repliee, l'onglet actif garde son fond d'origine ; `prefers-reduced-motion` coupe tout. Couleur par app via `--fs-onglet-couleur` : FabTrack `rgba(153,227,138,.16)`, PretGo `#75c4ed`, FabBoard `rgba(255,255,255,.14)`, FabInventory `#fea087`.
- **Branchement** : les quatre gabarits `base.html` (FabTrack, PretGo, FabBoard, FabInventory) portent `fs-onglets`, le `li.fs-onglets-fond` et le script ; FabInventory recoit aussi la feuille commune.
- **/animations** : huitieme essai `#a8` avec un menu cliquable ; les sept existants ne bougent pas.
- **Commande du GUI** : `GUI_LAUNCHER_COMMAND` dans `routes/api_suite.py`, source unique avec `gui_launcher_command()` (`-Update`) ; le panneau `#gui` de `/installer` affiche la commande du README en monospace, avec un bouton « Copier » (repli `execCommand`) et son etat annonce.
- **« A »** : c'etait la pastille d'initiales du selecteur de profil flottant de l'ecran TV (`FabBoard/templates/dashboard.html`). Bloc et regles `.fs-profil-flottant` supprimes ; le compte reste sur Slides, Parametres et Medias. Test `test_la_tv_ne_montre_aucun_compte_meme_connecte`.

**Verifie**
- Captures avant/apres 1440 et 390 (`artifacts/coquille-onglets-gui-2026-12-10/`) : encart GUI et sa copie (« Commande copiee. »), huitieme essai, glissement mesure image par image sur FabTrack (237→245→250→253→254→255 px) et sur la demo (170→189→…→325 px), Dashboard FabBoard admin connecte sans pastille et bandeau beta intact.
- FabHome 313 OK, FabBoard 258 OK, FabTrack 163 OK, PretGo 422 OK, FabInventory 50 modules OK, contrat 25 OK, CI racine OK (5 ignores), `ruff` propre.
- `test_release_versions` reste hors perimetre (tags `fabhome` 1.41.0 et `fabinventory` 2.18.0 non pousses).

**Non verifie**
- Le rendu sur le serveur de Steven ; l'animation avec un vrai pointeur humain et un lecteur d'ecran.
- La copie presse-papiers dans un vrai navigateur Windows (testee ici en Chromium headless).

---

## 2026-12-10 — Icones carrees de la Suite et couleurs de charte (3 sur 3)

**Objectif** : sur `beta`, brancher les cinq carres 256 px fournis par Steven sur les boutons de la Suite dans FabHome, exposer l'icone FabHome, rafraichir le cache des favicons, et reprendre les couleurs de charte sur les boutons FabTrack, l'en-tete PretGo et les pastilles de mise a jour. Aucun tag, aucun merge sur `main`. Versions inchangees.

- **Favicons** : les quatre apps declarent deja leur carre dans `<link rel="icon">` (`Fabtrack (clair).png`, `PretGo.png`, `img/favicon.png`, `icon-inventory.png`). FabHome declare `icon-256.png` dans ses cinq gabarits et sert `/apple-touch-icon.png`, `/apple-touch-icon-precomposed.png` et `/favicon.ico` avec ce fichier.
- **Cache** : la memoire des favicons passe de 3600 a **300 s** et se vide au demarrage ; l'en-tete HTTP de `/api/suite/apps/<id>/favicon` passe a `private, max-age=300`.
- **Pastilles** : fond plein de l'accent clair de l'app, texte de son accent fort. FabHome `#f9dd70`/`#a16207`, FabTrack `#99e38a`/`#3f6212`, FabBoard `#caade5`/`#6b21a8`, PretGo `#75c4ed`/`#0369a1`, FabInventory `#fea087`/`#9a3412`. Les accents de carte passent de `#4f9cf9`/`#3ecf8e`/`#a78bfa` a la charte.
- **FabTrack** : `.btn-primary` et `.btn-success` prennent `#99e38a` en fond et `#3f6212` en texte (**4,62:1**), survol et appui plus clairs ; `.btn-outline-success` prend l'encre en texte et en bordure.
- **PretGo** : onglet actif `#75c4ed` avec encre `#16232b` (**8,3:1**) ; Nouveau Pret `#0369a1` ; Retour vert doux `#d8f6cf` ; Alertes rouge doux `#ffd7d5` ; pastille d'alerte `#d92d20` (blanc **4,83:1**) ; Admin bleu doux.

**Verifie**
- Captures avant/apres 1440 : FabHome accueil, FabTrack Nouvelle saisie, PretGo en-tete ; plus FabTrack a 390. Dossier `artifacts/couleurs-icones-2026-12-10/` (non versionne).
- Les cinq icones sont servies en PNG 256x256 : FabHome 6192 o, PretGo 6663 o, FabTrack 4531 o, FabBoard 7609 o, FabInventory 8985 o. Les quatre cartes affichent un favicon de 256 px.
- Tests : FabHome **312 OK**, FabTrack **163 OK**, PretGo **422 OK** ; racine **792 OK** (5 ignores, 2 echecs de tags preexistants) ; contrat **25 OK** ; `ruff` et `py_compile` propres.

**Reste ouvert** : le contraste des pastilles FabInventory (**3,69:1**) et PretGo (**3,07:1**) est sous 4,5:1, avec les couleurs demandees.

---

## 2026-12-10 — Logos de connexion et largeur pleine page (1 et 2 sur 3)

**Objectif** : sur `beta`, mettre le logo combine sur les pages de connexion des cinq apps et faire occuper toute la largeur au contenu, comme FabInventory. Les boutons d'apps FabHome restent ouverts : les nouveaux fichiers carres 512 ne sont pas dans le depot. Aucun tag, aucun merge sur `main`. Versions inchangees.

- **Connexion** : les cinq pages `/admin/login` affichent le logo combine de l'app, hauteur **40 px** et **34 px sous 700 px**. FabHome `logo-home.png` (108,9x40 / 92,6x34), FabInventory `logo-inventory.png` (164,3x40 / 139,6x34), FabTrack `combo_track.png`, PretGo `combo_pretgo.png`, FabBoard `combo_fabboard.png`. Le repli « FL » est retire du gabarit partage ; les pages de reinitialisation PretGo passent aussi au combo. Anciens fichiers retires des pages de connexion (`icon-192.png`, `logo-fabboard.png`, `icon-inventory.png`).
- **Largeur** : contenu a **32 px** de marge laterale, **26 px sous 700 px**, sans plafond 1200. FabHome (accueil, edition, outils, raccourcis, installer), FabTrack (les neuf pages), PretGo (accueil, nouveau pret, tournee, reservations, historique), FabBoard (Parametres, Slides, Medias) et FabInventory (public, back-office, rapports, pages prof) suivent la meme regle. Les barres d'outils FabTrack Stock/Missions et PretGo Historique se replient sous 700 px pour supprimer un debordement horizontal.
- **TV** : `/` et `/ecran/2` gardent zero `nav`, zero `footer`, zero en-tete, a 1440 et 390 px. `dashboard.html` n'est pas touche.
- **Boutons FabHome, non faits** : le depot ne contient pas les cinq nouveaux fichiers carres 512 « fabicon ». Les `icon-512.png` presents sont les anciens favicons PWA. Aucun logo n'a ete invente ni remplace par un ancien.

**Verifie**
- Captures avant/apres 1440 et 390 px : FabTrack « Nouvelle saisie », FabHome accueil, FabHome connexion ; plus FabHome edition, FabTrack Stock/Missions et PretGo Historique a 390. Dossier `artifacts/coquille-largeur-2026-12-10/` (non versionne).
- Mesures : FabTrack 1200 -> 1440 px de contenu a 1440 ; FabHome 1200 -> 1440 ; FabBoard 1200 -> 1440 ; connexion FabHome 108,9x40 / 92,6x34 ; FabInventory 164,3x40 / 139,6x34. Aucun debordement a 390 apres les deux replis.
- Tests : FabHome **311 OK**, FabTrack **163 OK**, PretGo **422 OK**, FabBoard **258 OK**, FabInventory **50 modules OK** ; racine **789 OK** (5 ignores) ; contrat **25 OK** ; `ruff` et `py_compile` propres.

**Non verifie**
- Le serveur de Steven et les donnees reelles.
- Le back-office et `/rapports` FabInventory : la page redirige vers la connexion, elle n'a pas ete ouverte avec un compte.
- Le rendu tactile sur appareil physique.

**Prochaine action** : Steven pousse les cinq fichiers carres 512 (fabicon home, inventory, track, pretgo, board) sur `beta` ; reprendre le troisieme point et brancher les boutons FabHome.

## 2026-12-10 — FabBoard : la coquille commune, sans toucher a l'ecran TV

**Objectif** : amener FabBoard a la coquille des autres apps sur `beta`, sans changer une seule fonction de personnalisation du dashboard et sans appliquer la coquille a l'ecran TV. Aucun tag, aucun merge sur `main`. Version 3.20.0 inchangee.

- **En-tete** : encre `#292d30`, 64 px + filet de 5 px violet `#6b21a8`. Logo combo `img/combo_fabboard.png` : **119x40** a 1440 et 1280, **101,1x34** a 390. Le fichier mesure **238x80** (le message annoncait 249x74) ; l'image n'a pas ete modifiee. Le menu se replie sous 1400 px ; a 1280 et 390 le hamburger est a droite (bord droit 1256 px a 1280, 355 px a 390).
- **Compte** : une seule fois, a droite, apres l'horloge et le bouton de theme. Pastille d'initiales 30 px connecte, menu « Changer de profil » / « Se deconnecter ». Le selecteur a gauche et le lien « Deconnexion admin » sont retires.
- **Contenu** : 1200 px centres, marges 28 px ; Parametres et Medias prennent la classe `fb-contenu`. L'editeur de slides est aussi a 1200 px, avec ses trois colonnes ; sous 1200 px il repasse en une colonne et la page defile. Cartes blanches rayon 12, bordure `#e3e5ea`, pied 44 px a deux zones sans nom d'appli ni version. Transitions 140 ms.
- **Ecran TV** : `/` et `/ecran/2` ne recoivent ni en-tete, ni pied, ni classe `fb-page`. Mesure a 1440, 1280 et 390 : zero `nav`, zero `footer`, hauteur pleine.
- **Personnalisation** : la page Slides garde selection de slide, apercu, mode d'ajustement des colonnes/lignes, configuration des widgets, ordre, taille, modes et preferences. La modale « Modifier la Slide » s'ouvre avec ses 21 champs. Les 257 tests FabBoard couvrent les layouts, le planning, les widgets et les ecrans.
- **Connexion** : icone seule 34x34. Les pages Parametres/Slides/Medias sont reservees a l'admin : l'etat « Connexion » deconnecte n'est visible sur aucune d'elles, et la TV masque le selecteur quand personne n'est connecte. FabBoard n'a pas d'autre page de back-office.

**Verifie**
- Captures Playwright avant/apres 1440/1280/390 px : dashboard TV, editeur de slides avec mode d'ajustement, Parametres, Medias et connexion. Captures sombres : TV et connexion. Dossier `artifacts/coquille-fabboard-3.20.0/` (non versionne). Aucun debordement horizontal.
- Mesures : en-tete 69 px (64 + 5), contenu 1200, pied 45 px (44 + 1), bordure des cartes `rgb(227,229,234)`, transitions 140 ms, un seul compte et un seul « Se deconnecter ».
- FabBoard **257 tests OK** ; racine **789 OK** (5 ignores) ; contrat **25 OK** ; `ruff` et `py_compile` propres.

**Non verifie**
- Le serveur de Steven et les vraies donnees ; captures sur la base de demonstration.
- Le rendu du PNG sur l'ecran physique et sur un vrai ecran TV 1920x1080.
- Le theme sombre des pages de la coquille : FabBoard ne change aujourd'hui que la barre, pas le fond du corps. La capture sombre est donc la TV ou la connexion, pas Parametres.

**Prochaine action** : Steven ouvre la beta FabBoard et regarde Parametres, Slides et Medias a 1440, 1280 et 390 px, puis verifie que l'ecran TV n'a toujours ni barre ni pied.

## 2026-12-10 — PretGo : le logo combo de Steven dans l'en-tete

**Objectif** : brancher le logo combo pousse par Steven (`af79c19`) dans l'en-tete PretGo, sans toucher aux autres ecrans. Branche `beta` seulement, aucun tag, aucun merge sur `main`. Version 1.33.0 inchangee.

- **Fichier** : `PretGo/static/img/combo_pretgo.png`, 2495 octets. Mesure reelle **249x74** (le message annoncait 249x80) ; l'image n'a pas ete modifiee. Ratio conserve.
- **En-tete** : le gabarit pointe directement sur `img/combo_pretgo.png`. Le repli icone 32 px + mot « PretGo » et le context processor de detection sont retires. Le logo mesure **134,6x40 px** a 1440, 1400 et 1280 px, **114,4x34 px** a 390 px.
- **Barre** : a 1440 px le menu complet tient sans debordement. Entre 1400 et 1439 px, le logo plus large impose le hamburger ; il reste a droite (50x50, bord droit a 1366 px pour 1400 px de large). Sous 1400 px, le hamburger reste a droite (bord droit a 1246 px a 1280, 360 px a 390).
- **Autres ecrans** : la connexion garde l'icone seule 34x34, le back-office `/admin/*` aussi (34x34, pas de combo), et la fiche imprimable garde `PretGo.png` a 50x50. Aucun autre logo n'est change.
- **Tests** : deux ajouts dans `test_public_usage.py` : presence de `combo_pretgo.png` et de `class="pg-logo"`, absence du repli dans l'en-tete ; icone seule 34 px dans le back-office. PretGo **420 tests OK** ; racine **789 OK** (5 ignores) ; contrat **25 OK** ; `ruff` et `py_compile` propres.

**Verifie**
- Captures Playwright de l'en-tete a 1440, 1280 et 390 px, plus une capture sombre a 1440 px et le back-office. Dossier `artifacts/coquille-pretgo-1.33.0/apres/` (non versionne). Aucun debordement horizontal.

**Non verifie**
- Le serveur de Steven et les vraies donnees ; captures sur la base de demonstration.
- Le rendu du PNG a l'ecran physique (densite, nettete de la palette reduite) et l'impression papier.

**Prochaine action** : Steven ouvre la beta PretGo et regarde l'en-tete a 1440, 1280 et 390 px, en clair et en sombre, puis la connexion et le back-office.

## 2026-12-09 — PretGo : la coquille commune, boutons tactiles intacts

**Objectif** : amener PretGo a la coquille de FabHome, FabInventory et FabTrack sans retirer de fonction ni rapetisser les boutons. Branche `beta` seulement, aucun merge sur `main`, aucun tag. Version 1.33.0 inchangee.

- **En-tete** : encre `#292d30`, 64 px + filet de 5 px bleu PretGo `#0369a1`, marge 24 px. Les dix entrees restent (Accueil, Nouveau Pret, Reservations, Retour, Alertes, Tournee, Longue duree, Recherche, Historique, Etiquettes) et la barre se replie sous 1400 px ; aucun debordement a 1440, 1280 ou 390 px.
- **Compte** : une seule fois, a droite. Deconnecte, un bouton « Connexion » 44 px ; connecte, la pastille d'initiales 30 px du selecteur de profil, avec « Changer de profil » et « Se deconnecter ». Le profil dans le corps, le lien Admin deconnecte et le doublon « Deconnexion » du menu Admin sont retires ; les outils Admin restent.
- **Contenu** : 1200 px centres, marges 28 px, titres 26 px en 700. Cartes blanches (y compris les tuiles de chiffres), bordure 1 px `#e3e5ea`, rayon 12 px, sans ombre ; les bordures semantiques (`border-danger`, `border-start`) sont preservees. Boutons tactiles inchanges : 48 px, 56 px en grand, cartes d'action 130 px (100 px sous 768 px) ; seules les transitions passent a 140 ms. Pied de 44 px a deux zones, sans nom d'application ni version.
- **Connexion** : icone seule 34 px dans la barre, via `logo_url` (`icon-192.png`). Le back-office garde la meme coquille.
- **Mouvements** : `fabsuite-tokens.css` et `fabsuite-anim.css` charges ; `fs-anim-page`, `fs-anim-carte`, `fs-anim-bouton` poses une fois par element ; `prefers-reduced-motion` respecte.
- **Logo combo** : **absent du depot**. Le gabarit garde le repli `PretGo.png` 32 px + nom et detecte automatiquement `PretGo/static/img/combo_pretgo.png` (ou `static/combo_pretgo.png`). Des que Steven pose le fichier, il passe a 40 px (34 px sous 700 px) sans autre changement. Aucun logo n'a ete redessine.

**Verifie**
- Captures Playwright avant/apres 1440/1280/390 px de l'accueil, de la tournee du jour, de la fiche et de la connexion, plus trois captures sombres et le menu mobile. Dossier `artifacts/coquille-pretgo-1.33.0/` (non versionne). Aucun debordement horizontal.
- Mesures : en-tete 69 px (64 + 5), contenu 1200 px, pied 45 px (44 + 1), bouton 48 px, carte d'action 170 px, transitions 140 ms, connexion 34x34. Les pages `/admin/reglages` et `/admin/rentree` gardent leurs bordures rouges 2 px et 4 px.
- PretGo : **418 tests OK** ; racine **789 tests OK** (5 ignores) ; contrat **25 tests OK** ; `ruff` et `py_compile` propres.

**Non verifie**
- Le serveur de Steven et les vraies donnees : captures sur la base de demonstration.
- Le rendu du combo (fichier absent), le rendu sur l'ecran et le doigt de Steven.
- La fiche detaillee a 390 px comprime toujours la rangee objet, comme avant ce lot ; non corrige ici.

**Prochaine action** : Steven pose `PretGo/static/img/combo_pretgo.png` sur `beta`, puis ouvre l'accueil, la tournee et la fiche a 1440, 1280 et 390 px, en clair et en sombre.

## 2026-12-09 — FabTrack : la coquille commune

**Objectif** : amener FabTrack à la coquille de FabHome et FabInventory sans retirer de fonction. Branche `beta` seulement, aucun merge sur `main`, aucun tag. Version 2.24.0 inchangée.

- **En-tête** : encre `#292d30`, 64 px + filet de 5 px `#99e38a`, marge 24 px. Les neuf onglets restent (Saisie, Historique, Statistiques, Paramètres, Calculateur, État machines, Import / Export, Stock, Missions), plus le thème. La barre se replie sous 1400 px ; à 1200 et 1280 px le hamburger donne accès à tout, sans débordement.
- **Compte** : une seule fois, à droite de l'en-tête. Déconnecté, un bouton « Connexion » ; connecté, la pastille d'initiales 30 px du sélecteur de profil de la suite, avec « Changer de profil » et « Se déconnecter » dans son menu. Le doublon « Déconnexion admin » et le profil dans le corps sont retirés ; le sélecteur « Utilisateur actif » reste sous l'en-tête.
- **Contenu** : 1200 px centrés, marges 28 px, titres 26 px en 700 et phrase grise. Cartes blanches, bordure 1 px `#e3e5ea`, rayon 12 px (10 px pour les petites), sans ombre ; boutons, onglets et sélecteur à 44 px. Pied de 44 px à deux zones, sans nom d'application ni version.
- **Connexion et back-office** : icône seule de 34 px dans la barre de la carte. Le paramètre `logo_url` de `fabsuite_core/auth.py` est optionnel : les quatre autres apps gardent l'ancien logo « FL » de 44 px.
- **Mouvements** : `fabsuite-anim.css` est chargé et les classes `fs-anim-page`, `fs-anim-carte` et `fs-anim-bouton` sont posées une fois par élément. Durées mesurées à 140 ms ; `prefers-reduced-motion` coupe tout.
- **Logo combo** : le fichier de Steven (`combo_track.png`, 249x80, 2237 octets, commit `0238da2`) est branché directement dans le gabarit. Il mesure 40 px de haut (125x40) et 34 px sous 700 px (106x34). L'ancien repli icône 36 px + mot est retiré.

**Vérifié**
- Captures Playwright 1440 px avant/après sur les neuf pages, plus 1440 px sombre, 390 px et menu ouvert, la connexion, et l'en-tête seul avant/après à 1440, 1280 et 390 px. Dossier `artifacts/coquille-fabtrack-2.24.0/` (non versionné). Aucun débordement à 1440, 1400, 1280, 1200 et 390 px.
- FabTrack : **162 tests OK** (dont un test du logo combo dans l'en-tête) ; suite racine et contrat OK (6 ignorés) ; `ruff` et `py_compile` propres.
- Mesures : en-tête 69 px (64 + 5), contenu 1200 px, pied 45 px (44 + 1), pastille 30 px, cible de bouton 44 px. Logo combo 40 px (125x40) à 1440 et 1280, 34 px (106x34) à 390, image 249x80 non déformée ; connexion 34x34, icône seule. FabHome et FabInventory sont à 40 px.

**Non vérifié**
- Le serveur de Steven et les vraies données. Les captures utilisent la base de démonstration et le forfait Loritz.
- Le rendu sur l'écran physique de Steven (densité, netteté du PNG à 2x).

**Prochaine action** : Steven ouvre la bêta FabTrack et regarde l'en-tête à 1440, 1280 et 390 px, en clair et en sombre, puis la page de connexion.

## 2026-12-09 — Page d'essai des animations sur la beta

**Objectif** : publier une page temporaire `/animations` sur FabHome pour que Steven voie et choisisse les sept mouvements. Branche `beta` seulement, aucun merge sur `main`, aucun tag.

- **Page** : `FabHome/templates/animations.html` reprise de la maquette fournie. En-tête 64 px avec logo 40 px, contenu 1200 px, sept blocs, boutons de 44 px, cartes et raccourcis aux couleurs de la palette. Bascule clair/sombre pour l'essai. `noindex, nofollow` ; aucun lien depuis les vraies pages ; adresse directe `/animations`.
- **Mouvements partagés** : `fabsuite_core/static/fabsuite-anim.css` (copié dans les cinq apps). Classes `fs-anim-bouton`, `fs-anim-carte`, `fs-anim-menu`, `fs-anim-chevron`, `fs-anim-pastille`, `fs-anim-onde`, `fs-anim-notif`, `fs-anim-page` ; états `fs-ouvert` et `fs-joue` ; durées de 140 à 160 ms, onde unique de 900 ms ; `@media (prefers-reduced-motion: reduce)` coupe tout ; aucune boucle. Les couleurs et tailles restent dans `fabsuite-tokens.css`, qui gagne les jetons de mouvement.
- **Doc** : section 7 « Mouvements » de `docs/STYLE-FABSUITE.md` complétée avec les noms de classes et la règle « rien en boucle, tout se coupe ».
- **Tests** : page publique et `noindex`, sept blocs, classes présentes ; feuille commune sans `infinite` et avec `prefers-reduced-motion` ; contrat des cinq copies.
- **Après revue** : le bouton « Rejouer » du menu ne se ferme plus tout seul, les liens du menu fermé ne prennent plus le focus (`visibility`), Échap ferme et rend le focus au bouton. Les couleurs du thème sombre et les ombres passent en jetons (`--fs-*-dark`, `--fs-shadow-*`).

**Vérifié**
- Captures Playwright 1440 px, thème clair et thème sombre, et une capture pendant l'ouverture du menu. Dossier `artifacts/animations-1.41.0/` (non versionné).
- FabHome : **310 tests, 1 échec préexistant** (`/api/health` 501) ; suite racine et contrat OK ; `ruff` propre.

**Non vérifié**
- Le rendu sur le serveur de Steven et les vraies données. Les animations ne sont appliquées à aucune page réelle : c'est l'objet de la page d'essai.

**Prochaine action** : Steven ouvre `/animations` sur la bêta, regarde les sept mouvements en clair, en sombre et au clavier, puis choisit ceux à garder. Retirer la page ensuite.

## 2026-12-09 — Style commun : logo 40 px et accueil FabHome aligné sur la maquette

**Objectif** : écrire les règles de style communes, corriger la taille du logo partout et rapprocher FabHome de la planche validée. Branche `beta` seulement, aucun merge sur `main`, aucun tag. La version reste 1.41.0 (non publiée).

- **Règles durables** : `docs/STYLE-FABSUITE.md` (dix sections numérotées, valeurs exactes, français court). Jetons CSS partagés dans `fabsuite_core/static/fabsuite-tokens.css`, copiés dans les cinq apps ; une app les charge avec `url_for('fabsuite_profil.static', filename='fabsuite-tokens.css')`. Aucun rendu ne change tant qu'une app n'utilise pas les variables `--fs-*`.
- **Taille du logo, référence FabInventory** : logo combo **40 px** de haut, largeur automatique ; en-tête **64 px** dont filet d'accent de 5 px ; marge latérale 20 à 24 px ; **34 px** sous 700 px. FabHome passe de 30 px à 40 px (34 px sous 700 px) sur le lanceur, `/outils`, `/raccourcis` et le tableau de bord. FabInventory garde 40 px dans l'en-tête public, passe à **34 px** dans la barre de la page de connexion (classe `fi-entete--connexion`) et garde 34 px dans le back-office ; la carte centrale garde l'icône seule à 72 px. Attributs `width`/`height` de FabHome passés à 109x40.
- **Accueil FabHome** (`templates/launcher.html`, `static/css/launcher.css`) : contenu centré sur 1200 px, marges 26/32 px, titre 26 px en 700, phrase en `#565d6b`, pied 44 px à deux zones et filet de 1 px. Ordre de la barre : date, « Installer l'application », pastille de mise à jour, recherche, vérification, cloche, mode édition, « En ligne », compte, bascule de thème. Pastilles arrondies de 24 px : « En ligne » (point vert, fond vert doux), « À jour » (fond neutre doux) ou « Mise à jour disponible » (fond doux de l'app, texte de la couleur forte). La pastille de mise à jour est visible dans les deux états, et le libellé court « Mise à jour » prend le relais sous 1120 px.
- **Cartes et raccourcis** : plus de voile photo, plus d'ombre. Cartes d'apps blanches, bordure 1 px `#e3e5ea`, rayon 12 px, icône 40 px, nom, description, « Ouvrir » dans la couleur forte de l'app (bleu, vert olive, violet, brun). Raccourcis en plaques blanches, bordure 1 px, rayon 10 px, hauteur 56 px. Le bloc des outils reste collant au défilement. Ajout, ordre, catégories, mode édition et réglages restent en place ; les réglages photo/flou/voile sont conservés en base mais ne s'affichent plus sur la carte.
- **Tests adaptés** : pastille de mise à jour visible par défaut, état « À jour » sans mise à jour, pied 44 px et filet 1 px, logo 40 px et 34 px mobile, pilote DOM du bandeau. Nouveau test des tailles logo/en-tête.

**Vérifié**
- Captures Playwright 1440 px avant/après : accueil clair, thème sombre, mode édition, en-tête FabInventory et sa connexion ; plus 699 px et 1000 px. Dossier `artifacts/style-1.41.0/` (non versionné). Mesures : FabHome logo 108,9x40 px, en-tête 64 px, contenu 1200 px, pied 44 px, raccourcis 56 px, icône de carte 40 px, pastilles 24 px, pas de débordement à 1000 px (pastille « Mise à jour » 100,8 px). FabInventory : en-tête 40 px, connexion et back-office 34 px, icône centrale 72 px, mobile 34 px. Avant : FabHome 30 px, FabInventory 40 px.
- FabHome : **308 tests, 1 échec préexistant** (`/api/health` 501, reproduit sur HEAD) ; FabInventory `tests/run_all.py`, 50 modules OK ; suite racine et contrat OK ; `ruff` propre.
- **Après revue** : la barre se replie au lieu de déborder (0 débordement à 760 px et 390 px, « En ligne » reste visible), la pastille attend la vérification (« Vérification… ») et affiche « Indisponible » si elle échoue, et la pastille de carte dit « Mise à jour disponible ». Le CSS photo mort du lanceur est retiré et le pied du tableau de bord passe à 44 px et 1 px de filet.

**Non vérifié**
- Le rendu sur le serveur de Steven et les données réelles. La pastille « En ligne » des cartes affiche « Inconnu » tant qu'aucune app ne s'est annoncée : la capture utilise la base de démonstration. Le bloc collant n'a pas pu être mesuré au défilement, la page de démonstration étant plus courte que la fenêtre.
- Fabtrack (image 36 px + mot), PretGo (32 px + mot) et FabBoard (icône 32x32) gardent leurs logos actuels : ils passent à 40 px le jour où ces apps prennent la coquille, quand une image combo existera.

**Prochaine action** : Steven regarde la bêta FabHome (port 3101) et l'en-tête FabInventory, puis valide la taille 40 px et les deux pastilles avant de passer les trois autres apps en coquille.

## 2026-12-09 — Logos combo : FabHome et FabInventory prennent les dessins de Steven

**Objectif** : remplacer les logos provisoires par les images « combo » (icone + nom) fournies par Steven, sans les redessiner, sans les recadrer, sans changer les couleurs. Branche `beta` seulement, version FabHome inchangee (1.41.0).

- **FabHome** : `static/img/logo-home.png` (PNG 1383x508, copie tel quel depuis le lien fourni). Les en-tetes du lanceur, de `/outils`, de `/raccourcis` et du `/tableau-de-bord` affichent cette image, `alt="FabHome"`, hauteur de 30 px et largeur deduite du ratio (28 px sous 700 px). Le texte voisin (« Loritz'Labs », puis l'icone maison et le mot stylise du tableau de bord) est retire : le logo contient deja le nom, et la marque reste dans le pied de page. `width`/`height` de la balise valent 82x30 pour eviter tout saut de mise en page.
- **FabInventory** : `static/img/logo-inventory.png` remplace par le PNG 2086x508 fourni, meme nom de fichier, memes usages (en-tete public, page de connexion admin, back-office). Seule la source change : les hauteurs CSS restent 40 px dans l'en-tete et 34 px dans le back-office. Les attributs `width`/`height` des trois gabarits passent a 2086x508. `icon-inventory.png` et les favicons ne bougent pas.
- **Test** : `test_launcher.py` verifie que `/static/img/logo-home.png` repond 200 en `image/png`, que l'en-tete pointe dessus avec `alt="FabHome"` et qu'aucune marque texte ne l'accompagne plus.
- **Verifie** : captures 1440 px avant/apres des en-tetes FabHome (clair et sombre), de `/outils`, de `/raccourcis`, du tableau de bord, des en-tetes FabInventory et des pages de connexion, plus le mobile a 390 px. Logo rendu 82x30 (ratio 2,72 conserve), 76x28 sur mobile, 164x40 chez FabInventory ; barre encre dans les deux themes, aucun debordement. Dossier `artifacts/logos-1.41.0/` (non versionne).
- **Tests** : FabHome 306 tests dont 1 echec preexistant (`api/health` 501) ; FabInventory `tests/run_all.py`, 50 modules OK ; suite racine + contrat OK ; `ruff` propre.

**Releve, non corrige**
- La page de connexion FabHome (`fabsuite_core/auth.py`, copie vendoree dans les cinq apps) affiche encore un carre degrade « FL » : c'est un logo texte, hors en-tete. Le changer touche les cinq copies partagees, donc a decider pour la suite entiere.
- Fabtrack (image + mot repete), PretGo (`PretGo.png` en 32 px et carre « FL » sur les pages de mot de passe), FabBoard (icone 32x32 seule) gardent leurs logos actuels : hors FabHome et FabInventory, donc a traiter quand ces apps prendront la coquille.
- La tuile FabHome du lanceur garde son SVG bleu, contrairement aux tuiles PretGo, Fabtrack et FabBoard qui utilisent des illustrations.

**Prochaine action** : Steven regarde la beta FabHome (port 3101) et la beta FabInventory, en-tete en clair et en sombre, et l'en-tete de la page de connexion FabInventory.

## 2026-12-09 — Coquille commune : FabHome prend l'en-tete et le pied de la suite

**Objectif** : appliquer a FabHome la coquille commune validee sur FabInventory, sur `beta` seulement, sans reecrire les pages. Aucun merge sur `main`, aucun tag.

- **En-tete** (`templates/launcher.html`, `static/css/launcher.css`) : barre encre `#292d30` de 64 px avec un filet d'accent FabHome `#f9dd70` de 5 px, logo FabHome (`static/img/apps/fabhome.svg`) et « Loritz'Labs ». Elle porte la date, la recherche web (meme `search_provider` que le tableau de bord), « Installer l'application », le badge de mise a jour, le bouton de verification, la cloche, la bascule de theme, le mode edition et le compte.
- **Une seule regle de connexion** : bouton « Connexion » hors session ; pastille ronde (initiales ou avatar) avec le nom du compte en session, et « Changer de profil » / « Se deconnecter » dans son menu. Le selecteur de profil partage quitte le corps du lanceur ; il reste sur `/tableau-de-bord`, `/outils` et `/raccourcis`.
- **Pied** (`launcher.html`, `base.html`, `style.css`) : deux zones, la marque a gauche, la version et « Nouveautes » a droite, filet d'accent de 5 px. Le lien ouvre les notes de FabHome (`static/release-notes.json`), jamais celles d'une autre app. La liste des versions installees quitte le pied ; le badge de l'en-tete la resume.
- **Partiel `_nouveautes.html`** : la modale et son lecteur de notes sortent de `base.html` et servent les deux gabarits ; une seule requete `release-notes.json`. Le lanceur ne chargeait pas `bootstrap.bundle` : la modale ne pouvait pas s'ouvrir, c'est repare.
- **Preserve** : cartes d'apps (forme, voile photo, ombre, survol), raccourcis et categories, mode edition, tableau de bord (CPU/RAM/disque, meteo, recherche) et ses deux themes. Animations de 140 ms au plus.
- **Version** : **1.39.0 etait deja publiee et taguee** (`fabhome-v1.39.0`), puis `fabhome-v1.40.0` : la version de ce chantier est **1.41.0**, non publiee et sans tag. README et `release-notes.json` mis a jour.

**Verifie**
- Captures Playwright a 1440 px, avant et apres : accueil deconnecte, accueil connecte, mode edition des raccourcis, pied, theme sombre, modale Nouveautes, en-tete a 950 px. Dossier `artifacts/fabhome-1.41.0/` (non versionne). Avant : en-tete clair de 84 px, « L » en carre, compte en ligne « Admin · Deconnexion », selecteur de profil en double dans le corps, pied avec versions et « Verifier ». Apres : barre encre de 64 px, filet jaune, pastille de compte, un seul controle, pied a deux zones.
- Modale « Nouveautes » ouverte depuis le pied (`display: block`, 166 notes, 1.41.0 en tete) ; pas de debordement lateral de 390 a 1440 px ; recherche masquee sous 1121 px ; anneau de focus de 2 px sur les controles ; barre des outils toujours collante au defilement (top 0, apps visibles) ; theme sombre coherent.
- FabHome : **305 tests, 1 echec** — `/api/health` renvoie 501, **reproduit a l'identique sur l'arbre HEAD non modifie** (prexistant). Racine comme en CI avec le contrat : **OK, 6 ignores**. `ruff check .` propre ; `node --check` sur `launcher.js` et `app.js` OK. `release_notes_gen --check FabHome` OK.
- Passe de code review : la premiere version laissait la modale inutilisable sur le lanceur, un debordement lateral entre 861 et 1060 px, le JS de la modale duplique dans `base.html` et du CSS mort ; corrige, puis review sans blocage.

**Non verifie**
- Le rendu sur le serveur de Steven (aucun acces depuis cette session) et les donnees reelles : captures sur une copie de la base de developpement. Le tableau de bord (`/tableau-de-bord`) garde son propre en-tete (sante, meteo, recherche) : seul son pied passe a la coquille commune, l'en-tete est hors de cette passe. `/outils` et `/raccourcis` prennent la barre encre mais gardent leurs liens de retour et leur selecteur de profil dans le corps.

**Prochaine action** : Steven ouvre la beta FabHome (port 3101) et regarde l'accueil connecte et deconnecte, le mode edition, la modale « Nouveautes » et le pied.

## 2026-12-09 — Boutons de fiche plus visibles, pied de page sans repetition

**Objectif** : sur `beta` seulement, repondre aux deux retours de Steven apres son test de FabInventory 2.18.0 : boutons trop discrets sur `/master/<id>`, pied de page qui repete la marque et la version.

- **CSS (`static/css/style.css`)** : nouvelle famille « actions de fiche », limitee a `.page-header-actions`. Memes libelles, meme ordre, memes icones et memes couleurs de famille ; fond teinte a 10 % de la couleur du bouton, bordure pleine d'un ton plus fonce (`--fi-action-bord`), texte plus contraste, hauteur unique de 34 px, espacement de .45 rem. Survol (fond 18 %, bordure du ton du texte) et focus clavier (anneau de 2 px, `outline-offset: 2px`) visibles. « Supprimer » garde son rouge. Les boutons hors `.page-header-actions` et les modales ne changent pas.
- **Pied (`templates/base.html`)** : la ligne centrale dupliquee est supprimee. Gauche « FabLab Suite · L'INCUBATEUR Loritz'Labs », droite « v2.18.0 » et « Nouveautes ». Hauteur de 77 px inchangee (padding `1.8rem 0`), meme typographie et meme filet de 1 px. `.fi-pied-centre` retire du CSS ; le `!important` du padding generique de `footer` est retire, `.fi-pied` porte son propre padding.
- **Notes** : `README.md` et `static/release-notes.json` corriges pour la 2.18.0 non publiee (pied en deux zones, barre d'actions). Version, routes, GUI et `main` non touches.
- **Test** : `test_phase4_dashboard.test_05_pied_de_page_sans_repetition` : une marque, une version, un seul lien « Nouveautes », aucun `fi-pied-centre`.

**Verifie**
- Captures Playwright a 1440 px, avant et apres, de `/master/1`, du pied du dashboard, de la page de connexion et du back-office : `artifacts/beta-2.18.0/` (non versionne). Contrastes mesures de 5,11:1 a 12,72:1 ; tous les boutons de la barre a 34 px et au meme `y`, y compris « Nouvelle liste » face a « Pack minimal » sur `/roadmaps` ; survol et focus clavier verifies par styles calcules ; les 7 liens de la barre repondent 200, « Supprimer » poste toujours vers `/master/<id>/delete`, « Modifier » ouvre la modale `#editModal`.
- FabInventory : **50 modules OK**, dont le nouveau test. Suite racine comme en CI : **OK, 6 ignores**. `ruff check .` propre.
- Non verifie : le rendu sur `servlefchr` (aucun acces depuis cette session) et les donnees reelles (base de demonstration locale : 1 master, 51 absences). Aucun pied de page n'existe sur `/admin/login` ni dans le back-office : rien a harmoniser, rien n'a ete ajoute.
- Passe de code review : la premiere version ecrasait les couleurs de famille par la valeur neutre et laissait deux hauteurs dans la barre, avec une bordure plus pale qu'avant ; corrige, puis review sans blocage.

**Prochaine action** : Steven ouvre un master sur la beta et verifie la barre d'actions (survol, focus clavier) et le pied de page.

## 2026-12-09 — Canal beta : l'environnement stable est cherche hors du dossier de code

**Objectif** : corriger le refus « Bêta impossible : installation stable introuvable » sur `servlefchr`, ou le stable tourne (5 conteneurs sains) mais ses reglages sont dans `~/fabsuite-installer/fabsuite-ubuntu.env` et son code dans `~/fablab-suite`.

- **Cause** : `charger_stable` ne lisait `INSTALL_DIR` que dans `$STABLE_DIR/fabsuite-ubuntu.env`. Le fichier etant ailleurs, `beta_stable=absent` et le GUI s'arretait avant toute action.
- **`fabsuite_beta.sh`** : `charger_stable` retient le premier fichier existant parmi `FABSUITE_STABLE_ENV`, `$FABSUITE_STABLE_DIR/fabsuite-ubuntu.env`, `~/fablab-suite/fabsuite-ubuntu.env`, `~/fabsuite-installer/fabsuite-ubuntu.env` et `~/fabsuite-ubuntu.env`. Le dossier de code vient d'`INSTALL_DIR` seulement si ce dossier contient `docker-compose.yml` ; sinon du dossier fourni ou du defaut. Un fichier trouve hors du dossier de code ne peut donc pas detourner la decouverte du stable.
- **Preflight** : `beta_stable_env` annonce le chemin trouve (le chemin par defaut si aucun candidat) ; `beta_stable_code` et `beta_stable_env_fichier` disent lequel des deux manque ; `beta_stable=absent` seulement si l'un des deux manque.
- **Refus** (`fabsuite_beta.py`) : la cause nomme ce qui manque vraiment — dossier de code ou fichier de reglages — et l'action reste faisable depuis le GUI : « Repair env » quand seuls les reglages manquent, « Installer » quand le code stable manque. Aucune route, aucun bouton, aucune version ne change.
- **Docs** : `docs/CANAL_BETA.md` decrit l'ordre de recherche et la resolution des donnees.

**Verifie**
- `PYTHONPATH="$PWD/tests" python3 -m unittest tests/test_beta_channel.py` : **50 tests OK**, dont 14 nouveaux. HOME simule dans un dossier temporaire, commandes `docker`/`git`/`curl` factices : env dans le dossier stable, env dans `~/fabsuite-installer`, aucun env (refus qui nomme le chemin), `FABSUITE_STABLE_ENV` prioritaire et son repli si le fichier n'existe pas, `FABSUITE_STABLE_DIR`, `INSTALL_DIR` d'un fichier trouve ignore quand il ne contient pas `docker-compose.yml`, refus qui distingue dossier et reglages manquants, et `install` qui copie une donnee depuis `$STABLE_DIR/FabHome/data` vers la beta sans toucher la source.
- Simulation de la disposition de Steven (`~/fablab-suite` + `~/fabsuite-installer/fabsuite-ubuntu.env`) : preflight `beta_stable=ok`, `beta_stable_env=/tmp/sim/home/fabsuite-installer/fabsuite-ubuntu.env`.
- Tests racine comme en CI : **789 tests OK**, 6 ignores ; `ruff check .` propre ; `bash -n fabsuite_beta.sh` OK.

**Non verifie**
- Aucun acces SSH a `servlefchr` depuis cette session : le preflight et l'installation reels sur le serveur de Steven restent a confirmer. Docker absent ici ; le test `install` utilise des commandes factices.

**Prochaine action** : Steven relance le lanceur, clique « Installer la beta » et confirme que le preflight affiche `beta_stable_env=/home/steven/fabsuite-installer/fabsuite-ubuntu.env` avec `beta_stable=ok`.

## 2026-12-09 — Coquille commune : FabInventory prend l'en-tete et le pied de la suite

**Objectif** : appliquer la coquille commune a FabInventory, sur la branche `beta` uniquement, sans recoder les pages ni toucher `main`.

- **En-tete** : barre encre `#292d30` de 64 px avec les deux logos dessines par Steven — `img/icon-inventory.png` (160x160) et `img/logo-inventory.png` (657x160, icone + mot INVENTORY), PNG transparents, hauteur 40 px, aucun cadre ni fond. Liens en blanc casse, page courante en pastille pleine `#fea087` avec texte encre, trait d'accent de 5 px sous la barre. Aucun logo redessine en CSS ou en texte.
- **Navigation conservee** : Dashboard, Importer, Recherche, Comparer, Sante, Rapports parc a l'identique ; « Preparation des masters » et « Pack minimal » gardent leurs routes et leurs libelles, regroupes dans le menu deroulant **Masters**. Aucune route, aucun onglet, aucun champ supprime ou renomme.
- **Compte** : un seul controle d'acces, dans l'en-tete. Hors session, un seul bouton **Connexion** ; en session, « Admin » (ou « Technicien »), avatar rond `#fea087` avec les initiales en encre, nom affiche et **Deconnexion** dans le menu de l'avatar. Le selecteur de profil en doublon est retire du corps des pages publiques ; le back-office et la page de connexion gardent leur logique. Aucune bascule de theme ni aucun ecran TV dans FabInventory : rien n'a ete invente.
- **Pied de page** : « FabLab Suite · L'INCUBATEUR Loritz'Labs » a gauche, « FabInventory 2.18.0 · Nouveautes » a droite, ligne discrete centree reprise a l'identique.
- **Cartes et boutons** : suppression du `shadow-sm` trop marque au profit de l'ombre legere, cartes blanches a coins 10 px et bordure `#e2e8f0`, bouton principal `#e8590c`, secondaires en contour `#cbd5e1`. Les vignettes de statistiques gardent leur fond teinte et leur couleur de chiffre ; FabInventory n'a pas de vignette de la suite, donc aucun flou 3 px a appliquer.
- **Version** : FabInventory **2.17.0 → 2.18.0**, notes et changelog generes selon les regles du depot. Aucun tag, aucune release : la version reste sur `beta`.
- **Perimetre** : le back-office `/admin/*` reprend le nouveau logo, l'encre, le trait d'accent, l'avatar et la pastille du badge ; il garde sa barre laterale. La page de connexion recoit la meme barre et l'icone dans la carte. Le favicon et les icones PWA 192/512 sont regeneres depuis `icon-inventory.png`. Les pages d'impression autonomes n'ont pas de coquille, comme avant.

**Verifie**
- FabInventory : **50 modules OK** (`tests/run_all.py`). Racine comme en CI : **775 tests OK**, 5 ignores ; contrat FabSuite **25 OK** ; `ruff check` propre.
- Captures Playwright du 9 decembre : dashboard connecte (logo net, avatar et nom), dashboard deconnecte (un seul bouton Connexion), Rapports parc, page de connexion et back-office. Sur chaque page publique : **un seul `.fi-compte`**, **zero `[data-fs-profil]`**, logo transparent sans cadre. Captures : `artifacts/coquille2/` (non versionne).
- Non verifie visuellement : l'icone de l'onglet du navigateur elle-meme et une installation PWA reelle. Les icones 192/512 sont des agrandissements du PNG 160 px : le 512 peut paraitre doux, les originaux haute resolution de Steven restent la reference.

**Prochaine action** : Steven ouvre la beta, verifie l'en-tete et le pied sur dashboard, Importer et Rapports, puis valide avant tout merge sur `main`.

## 2026-12-09 — P60 : le canal beta, a cote du stable

**Objectif** : pouvoir installer et tester une version beta de la suite sans jamais toucher a l'installation stable de `main`.

- **Branche `beta`** creee depuis `main`. Sur `main`, uniquement le GUI et le mecanisme d'installation beta ; le bandeau « version beta » vit sur la branche `beta` (fichiers `fabsuite_core/sso_mode.py` et `templates/fabsuite_sso/bandeau.html`), donc aucun rendu d'application ne change sur `main`.
- **Deux boutons** dans la carte « Deploiement » du GUI : **Installer la beta** et **Revenir au stable**, avec confirmation. Le premier installe dans `$HOME/fablab-suite-beta` (bases copiees depuis le stable, ports +100, conteneurs `*-beta`, projets `fabsuite-beta-<app>`). Le second arrete la beta, garde ses donnees et relance le stable par son helper `restart`.
- `fabsuite_beta.py` : logique pure (ports +100, environnement beta sans SSO ni chemins du stable, refus lisibles, URLs). `fabsuite_beta.sh` : `preflight`, `prepare`, `install`, `stop`. Le GUI renvoie le script a chaque action : aucune copie distante ancienne.
- Cinq surcouches `<App>/docker-compose.beta.yml` : nom de conteneur beta et `FABSUITE_CHANNEL=beta`. Les ports restent ceux du compose stable, alimentes par l'environnement beta : aucune double publication.
- Refus avec cause et action : reseau/branche, dossier occupe, ports occupes, Docker absent, service qui ne demarre pas, environnement stable illisible.
- Separation reelle : la beta recoit un `FLASK_SECRET_KEY` neuf (un cookie du stable n'est pas lisible dans la beta), les tuiles `suite_apps` de FabHome sont reecrites vers les ports beta, et la copie des bases WAL passe par `.backup` sans recopier un `-wal` seul.
- GUI **2.13 → 2.14**, cache du lanceur **15 → 16** (deux fichiers beta ajoutes). Helper `fabsuite-ubuntu.sh` inchange (v32). Aucune des cinq applications ne change de version ; aucun tag de release GUI, aucun tag sur `beta`.

**Verifie**
- Racine : **775 tests OK**, 5 ignores, dont 36 nouveaux (`tests/test_beta_channel.py`) : ports +100, environnement beta sans chemin stable, refus, syntaxe `bash -n`, surcouches compose, boutons et confirmations, cache du lanceur. `ruff check .` propre, `py_compile` OK.
- Rendu du GUI verifie par capture Playwright de `web/index.html` (carte « Deploiement ») : les deux boutons sont visibles. Capture : `artifacts/p60/gui-beta.png` (non versionnee).

**Non verifie**
- Aucun acces SSH a `servlefchr` depuis cette session : l'installation beta reelle, la copie des bases et le retour au stable n'ont pas ete executes sur le serveur. Docker absent dans l'environnement de developpement.
- Le bandeau beta n'a pas ete vu dans un navigateur : il vit sur la branche `beta` et n'a pas ete lance.

**Prochaine action** : Steven relance le lanceur (cache 16), se connecte a `steven@servlefchr`, clique **Installer la beta**, ouvre `http://servlefchr:3101`, puis **Revenir au stable**.

## 2026-12-08 — P59 : les traces d'auteur, et l'inventaire de ce qui reste ouvert

**Objectif** : photographier toutes les écritures des cinq applications (routes, garde d'accès, trace d'auteur) sans rien changer, puis brancher le contrat de `docs/IDENTITY.md` §3 sur les traces d'auteur qui existent déjà, sans modifier une seule règle d'accès.

- **Inventaire** : 241 routes qui écrivent (Fabtrack 68, FabHome 48, PretGo 53, FabBoard 21, FabInventory 51). 20 sont ouvertes sans aucune session : la connexion locale (5), les gestes self-service de PretGo (8 : prêt, réservation, retours, impression Zebra, mot de passe oublié), le portail professeur de FabInventory (2), la comparaison publique FabInventory (1), trois préférences d'affichage de FabHome et le rendu des widgets TV de FabBoard. Aucune de ces routes n'a été ouverte ni fermée : c'est une photo.
- `fabsuite_core/identity.py` : nouvelle fonction `auteur_courant()` — `(identifiant, nom affiché)` de `current_identity()`, vide hors session — copiée à l'identique dans les cinq applications (contrat 25 OK).
- **FabInventory** : migration 17 non destructive ; `audit_log.identifiant` et `checklist_runs.created_by_identifiant` reçoivent le `sub` SSO (ou `admin` en local), le nom reste dans `username` / `created_by`. Les entrées antérieures gardent un identifiant vide, aucune réécriture. L'affichage du journal et de l'historique ne change pas.
- **PretGo** : `liste_rouge.ajoute_par_identifiant` reçoit l'identifiant de la session ; `ajoute_par` garde le nom affiché (au lieu du littéral `admin`). Les signalements antérieurs restent lisibles.
- **Fabtrack** : ses trois traces (consommation, étape de mission, mouvement de stock) désignent un préparateur du référentiel choisi dans l'interface, pas la session ; les convertir demanderait de changer le sens de la trace. Laissées en l'état, signalées pour P60.
- **FabHome / FabBoard** : aucune trace d'auteur dans le schéma ; rien à convertir.
- Versions : FabInventory **2.16.0 → 2.17.0**, PretGo **1.32.0 → 1.33.0** ; notes et changelogs générés. GUI, lanceur et bandeau SSO non touchés.

**Vérifié**
- FabInventory : **50 modules OK** (`tests/run_all.py`), dont 5 nouveaux tests (`tests/test_trace_auteur.py`) : session SSO → `identifiant = sub-123` et nom instantané, compte local → `admin`, entrée antérieure sans identifiant toujours affichée dans le journal, aucun auteur inventé sans session.
- PretGo : **418 tests OK**, dont 3 nouveaux (`tests/test_auteur_liste_rouge.py`) : signalement en SSO → `sub-123`, mise à jour du motif réactualise l'identifiant, ancien signalement `ajoute_par = 'admin'` toujours lisible.
- Fabtrack **161**, FabHome **305**, FabBoard **255** tests OK ; contrat FabSuite 25 OK ; racine **739 OK** (5 ignorés, hors contrôles de tag) ; `ruff` propre.

**Non vérifié**
- Aucune capture d'écran : l'interface ne change pas (le journal et l'historique affichent toujours le nom, jamais l'identifiant) et les colonnes ajoutées ne sont rendues nulle part. Pas de vrai fournisseur Keycloak.

**Prochaine action** : trancher pour P60 les décisions d'accès (les 20 écritures ouvertes) et le cas des traces de Fabtrack qui désignent un préparateur.

## 2026-12-08 — P58 : le parcours SSO de FabInventory

**Objectif** : fermer le dernier trou de la pièce 3 — FabInventory n'avait pas de route `/oidc/login`, donc son mode SSO ne masquait rien. Lui donner le même parcours que les quatre autres apps, branché sur le socle commun, sans réécrire la mécanique ni toucher aux rôles.

- `FabInventory/FabInventory/oidc_routes.py` (nouveau) : `/oidc/login` (PKCE S256, `state`, `nonce`, `next` réduit à un chemin interne) et `/oidc/callback` (échange, vérification de l'ID token, nonce, appartenance au groupe admin), tout par `fabsuite_core.oidc`. La session ouverte est **la même** que celle du compte local : `admin_logged_in`, `admin_role=admin`, `admin_username`, `auth_epoch` (sinon `_revoke_stale_admin_session` la viderait aussitôt), plus `oidc_sub` / `oidc_email` que `current_identity()` lit déjà.
- Masquage : `/admin/login` est maintenant redirigé en mode `sso` par le module partagé, sans condition propre à FabInventory. Le module partagé place désormais sa garde en tête des `before_request` (`_placer_en_tete`) : FabInventory l'enregistre en fin de fichier, après son contrôle CSRF, et un POST aurait été refusé au lieu d'être redirigé.
- Échec : `sso_mode.reponse_echec_sso()` (extrait dans le socle) rend la page de reprise, sans formulaire local et sans repasser par `/admin/login` : aucune boucle possible, y compris quand `/oidc/login` lui-même échoue.
- Déconnexion : en mode SSO, `/admin/logout` termine aussi la session du fournisseur ; en mode secours elle reste locale, sinon un fournisseur muet empêcherait de sortir.
- Rôles intacts : comptes locaux, rôle technicien et portail professeur (jeton) inchangés ; une identité hors du groupe admin est refusée.
- `docs/IDENTITY.md` §4 ne présente plus FabInventory comme une exception : les cinq apps masquent leur connexion locale.
- FabInventory 2.15.0 → **2.16.0** ; notes et changelog générés. Aucune des quatre autres apps modifiée, GUI et lanceur non touchés.

**Vérifié**
- 17 nouveaux tests OIDC (`tests/test_oidc_sso.py`) : SSO désactivé (404 et connexion locale intacte), redirection avec state/nonce/PKCE, `next` externe ignoré, déjà connecté, parcours complet avec session admin et `auth_epoch` valide, `current_identity()` en source `sso`, refus (state, nonce, échange, jeton, non-admin) toujours sans formulaire, déconnexion SSO vs secours, rôle technicien (403 sur `/admin/`), portail professeur public et jeton invalide.
- `tests/test_sso_mode.py` : le cas « pas de parcours OIDC » est remplacé par la redirection GET/POST et la page de reprise ; bandeau, secours, retour automatique, sonde en erreur et cache inchangés.
- FabInventory : **49 modules OK** (`tests/run_all.py`). Contrat FabSuite 25 OK (cinq copies identiques), tests `test_sso_mode` des quatre autres apps OK, `ruff` propre.
- Captures Chromium 1280 px dans `artifacts/p58/` : local (formulaire, aucun bandeau), SSO (redirection vers le fournisseur simulé, aucun formulaire), secours (bandeau + formulaire).

**Non vérifié**
- Un vrai fournisseur Keycloak (découverte, jetons, signature, groupes), une panne réelle en production et le délai perçu (cache 30 s). La session SSO des captures a été simulée par le fournisseur local, pas par un vrai login Keycloak.

**Prochaine action** : relier les écritures de FabInventory au compte (identifiant stable + nom affiché sur les gestes d'inventaire), comme pour le reste de la suite.

## 2026-12-08 — P57 : le mode SSO et le mode local de secours

**Objectif** : appliquer la décision de Steven — sans SSO rien ne change ; avec SSO la connexion interne disparaît, même en tapant l'adresse ; si le fournisseur ne répond pas, retour automatique au fonctionnement local avec un bandeau « mode secours ». Aucun bouton à cliquer.

- `fabsuite_core/sso_mode.py` (nouveau, copie identique dans les cinq apps) : trois états `local` / `sso` / `secours`. La sonde interroge `/.well-known/openid-configuration` avec 2 s de délai, garde le résultat 30 s et tourne dans un fil d'arrière-plan : `etat_actuel()` ne fait jamais d'appel réseau dans la requête et ne lève jamais. Cache vide ou sonde en erreur ⇒ `secours` (le choix qui ne bloque personne). `init_sso_mode(app)` enregistre un blueprint dont le `before_app_request` redirige `/admin/login` en GET **et** POST vers `/oidc/login`, avant la garde CSRF, et un processeur de contexte qui expose `fs_sso` aux gabarits.
- Bandeau : `fabsuite_core/templates/fabsuite_sso/bandeau.html`, inclus une seule fois dans le gabarit commun (et dans les pages autonomes du lanceur FabHome et les pages de connexion `fabsuite_auth` / `admin/login.html` de FabInventory) — aucune copie app par app ; il disparaît seul au contrôle suivant.
- Branchement : `init_sso_mode(app)` dans `register_blueprints()` des quatre apps OIDC, donc avant `init_admin_auth()`. FabInventory (pas de route `/oidc/login`) reçoit le module en fin de `app.py` avec un vérificateur `_admin_password_is_default` : le mode SSO y laisse la connexion locale ouverte plutôt que de renvoyer vers un 404 (limite documentée), bandeau et santé actifs.
- Pas de boucle de redirection : si `/oidc/login` renvoie un échec (`sso_error`), la page de connexion affiche une page de reprise « Réessayer » — jamais le formulaire local, jamais un aller-retour infini.
- Avertissement sans blocage : mode `sso` + mot de passe local d'usine ⇒ une ligne de journal par processus et `avertissement` / `mot_de_passe_admin_par_defaut` dans `/api/fabsuite/health` (`manifest.py`), `/api/fabsuite/status` et la page `/sante` de FabInventory. Aucune logique de mot de passe modifiée.
- `docs/IDENTITY.md` §4 réécrit : tableau des trois états, ce qu'ils changent et ne changent pas, retour en local = retirer la configuration OIDC ; §5 documente `sso_mode.py` et le bandeau.
- Versions : Fabtrack **2.24.0**, FabHome **1.40.0**, PretGo **1.32.0**, FabBoard **3.20.0**, FabInventory **2.15.0** ; notes et changelogs générés. GUI, lanceur et fonctionnalités non touchés.

**Vérifié**
- 9 tests par application OIDC (`tests/test_sso_mode.py`) : local (formulaire, pas de bandeau), SSO (`/admin/login` GET et POST → 302 `/oidc/login`, aucun formulaire), page de reprise après échec SSO sans formulaire, secours (bandeau + formulaire), retour automatique, sonde qui lève (jamais 500), cache (une seule sonde pour trois lectures), santé avec mot de passe d'usine. FabInventory : 8 tests équivalents, dont connexion locale conservée en mode SSO et avertissement sur `/sante`.
- Suites complètes : Fabtrack 161, FabHome 305, PretGo 415, FabBoard 255, FabInventory 48 modules — toutes OK. Contrat FabSuite 25 tests OK (cinq copies identiques). Racine : 744 tests, 5 ignorés, et les 10 contrôles de tag encore en attente (ils ne passent qu'après la pose des tags par `auto-release.yml`, qui tourne après le merge). `ruff` propre.
- Captures Chromium 1280 px dans `artifacts/p57/` : connexion locale sans bandeau, `/admin/login` → fournisseur simulé (aucun formulaire local), bandeau de secours avec formulaire local. Mesures dans `artifacts/p57/mesures.json`.

**Non vérifié**
- Un vrai fournisseur Keycloak (découverte, jetons, signature, groupes), une panne réelle en production et le délai de bascule perçu (cache de 30 s). Les captures ne portent que sur Fabtrack, même si les tests couvrent les cinq apps. Les contrôles de version liés aux tags ne passent qu'après la pose des tags par `auto-release.yml`.

**Prochaine action** : ajouter le parcours `/oidc/login` à FabInventory pour y activer le masquage, puis relier les écritures au compte.

## 2026-12-08 — P56 : le sélecteur de profil dans FabInventory, et la règle « qui a fait quoi »

**Objectif** : terminer la pièce 3 en branchant le composant dans la cinquième application, et écrire la règle d'attribution des traces d'auteur pour les pièces suivantes — sans toucher au code des quatre autres apps.

- Constat à l'ouverture : contrairement à ce que supposait la consigne, FabInventory n'embarquait **aucune** copie de `fabsuite_core` (ni module, ni gabarit, ni CSS/JS). La copie de Fabtrack a donc été déposée telle quelle dans `FabInventory/FabInventory/fabsuite_core/`, sans une ligne modifiée, et le contrat des copies identiques passe de quatre à **cinq**.
- `create_profile_blueprint()` enregistré dans `app.py` ; gabarit inclus en haut à gauche du contenu de `base.html`, avec `profil.css` et `profil.js` chargés par le blueprint. Aucune page publique ne demande de connexion, aucun `require_authenticated` rebranché, aucune route existante déplacée.
- Le composant cherche `fabsuite_admin.logout` ; FabInventory a sa propre route `/admin/logout`. Un petit plan d'alias expose `/fabsuite/deconnexion` qui redirige vers la route historique : « Se déconnecter » fonctionne sans dupliquer le traitement. La connexion continue de passer par `/admin/login` (repli documenté du composant).
- Pas de déplacement dans l'en-tête : le sélecteur reste en haut à gauche du contenu, comme dans les quatre autres apps ; le passage à droite avant le bouton de thème appartient à la refonte graphique commune.
- CodeQL : le bloc d'enregistrement est placé **en fin** de `app.py`. Les empreintes des alertes connues de ce fichier sont liées aux numéros de ligne ; inséré en tête, il décalait tout et faisait apparaître 20 fausses « nouvelles » alertes sur la PR. Les copies vendored de `fabsuite_core` sont par ailleurs ignorées par l'analyse sauf celle de Fabtrack, seule scannée (`.github/codeql/codeql-config.yml`), pour ne pas signaler cinq fois les mêmes octets.
- `docs/IDENTITY.md` : nouvelle sous-section « Qui a fait quoi » dans §3 — deux colonnes obligatoires (identifiant stable de `identity.current_identity().identifiant` + nom affiché en instantané), jamais un nom libre comme clé ni en comparaison ; les historiques existants à nom libre restent lisibles et seront rattachés progressivement. La même section fixe la règle Fabtrack : le choix manuel du préparateur disparaît quand le SSO est configuré, reste sinon. Aucun code applicatif pour cette règle dans cette pièce.
- FabInventory 2.13.2 → **2.14.0** ; notes et changelog générés. GUI, lanceur et les quatre autres applications non touchés.

**Vérifié**
- FabInventory : 47 modules, **325 tests OK**, dont 11 nouveaux (anonyme, pages publiques 200, connecté avec initiales, déconnexion par l'alias puis la route historique, changement de profil, avatar déposé prioritaire, sans avatar, FabDesk masqué puis visible avec un SSO complet, page de connexion hors gabarit sans sélecteur, CSS/JS servis).
- Contrat FabSuite : **25 tests OK**, cinq copies de `fabsuite_core` identiques (modules, gabarit, CSS, JS). `ruff check` propre, `changelog_gen --check` et `release_notes_gen --check` OK.
- Chromium (Playwright), vraie application, base neuve, 1280 px : non connecté (silhouette, « Se connecter ») et connecté (initiales « A », nom, menu complet), plus la page de connexion qui n'hérite pas du gabarit et n'affiche rien. Barre de navigation et document sans débordement à 1280 px. Captures dans `artifacts/p56/`, mesures dans `artifacts/p56/mesures.json`.

**Non vérifié**
- Le Chrome et le Firefox réels de Steven, un vrai écran de portable, un vrai fournisseur SSO, l'envoi d'avatar depuis l'interface. La session connectée des captures a été forgée avec le signataire de l'application (pas de saisie du mot de passe dans le navigateur).

**Prochaine action** : relier les écritures de chaque application au compte (identifiant stable + nom affiché), en commençant par le choix du préparateur dans Fabtrack quand le SSO sera configuré.

## 2026-12-08 — P55 : le sélecteur de profil dans FabHome, PretGo et FabBoard

**Objectif** : le même composant que P54, sans réécriture, dans les trois autres applications ; sur l'affichage public de FabBoard, rien qui ressemble à une invitation à se connecter.

- `create_profile_blueprint()` enregistré dans les trois applications ; gabarit inclus en haut à gauche du contenu, CSS et JS chargés de la même façon que dans Fabtrack. Les copies de `fabsuite_core` restent identiques octet pour octet (contrat en CI).
- FabHome : lanceur, réglages des outils, raccourcis et tableau de bord (le gabarit commun ne s'applique pas aux pages autonomes du lanceur, chacune reçoit les deux lignes de CSS/JS). PretGo : `base.html`, donc toutes les pages qui en héritent. FabBoard : à gauche de la barre sur Slides, Paramètres et Médias.
- Affichage public de FabBoard repéré dans `FabBoard/routes/pages.py` : `/` et `/ecran/<n>` rendent `dashboard.html`, le gabarit TV (navbar masquée). Le sélecteur y est conditionné par `fs_profil.authentifie` : invisible sans session, flottant au-dessus des slides (`position: fixed`, réglage dans `dashboard.css`) dès qu'un compte local est ouvert. Aucune plaque « Se connecter » sur un écran de couloir.
- Aucune page publique ne demande de connexion, aucun `require_authenticated` rebranché, `auth.py` inchangé. Les boutons existants et leur charte ne changent pas.
- Versions : FabHome 1.38.3 → **1.39.0**, PretGo 1.30.1 → **1.31.0**, FabBoard 3.18.2 → **3.19.0** ; notes + changelog générés, `docs/IDENTITY.md` mis à jour. GUI et lanceur non touchés.

**Vérifié**
- Tests racine (contrat des quatre copies inclus) et suites des trois applications ; `ruff check` propre.
- Chromium (Playwright), vraie application, base neuve, à 1280 px : non connecté et connecté avec compte local pour chaque application ; FabBoard en plus sur la TV sans session (aucun sélecteur) et avec session (pastille). Captures dans `artifacts/p55/`, mesures dans `artifacts/p55/mesures.json`.

**Non vérifié**
- Le Chrome et le Firefox réels de Steven, un vrai écran de portable, un vrai fournisseur SSO. Le menu n'a pas été testé au clavier au-delà d'Échap.

**Prochaine action** : brancher le sélecteur dans FabInventory, puis relier les écritures de chaque application au compte, application par application.

## 2026-12-08 — P54 : le sélecteur de profil, dans Fabtrack (pièce 3 du plan SSO)

**Objectif** : un composant commun qui montre qui agit, branché d'abord sur Fabtrack, sans toucher aux boutons existants ni exiger de connexion pour lire.

- `fabsuite_core/profile.py` + `templates/fabsuite_profil/selecteur.html`, `static/profil.css` et `static/profil.js`, copiés à l'identique dans les quatre applications. Le gabarit affiche en haut à gauche une pastille, le nom et un menu : « Se connecter » sans session ; le nom, « Changer de profil » et « Se déconnecter » avec une session.
- Avatar : aucune base, aucun envoi d'image. Une image déposée à la main dans `static/avatars/<identifiant>.png|jpg|jpeg|webp` prend le pas ; sinon la pastille affiche les initiales, dans une couleur stable dérivée de l'identifiant (SHA-256 → teinte HSL). Même personne = même couleur partout. L'identifiant est le `sub` SSO, sinon `admin`.
- « Se connecter avec FabDesk » n'apparaît que si `fabsuite_core.oidc` a une configuration complète (SSO désactivé aujourd'hui, donc invisible) ; aucun appel réseau n'est fait pour le savoir.
- Placement : en haut à gauche **du contenu**, pas dans la barre de navigation. Mesuré à 1280 px : la barre contient déjà 1538 px (débordement préexistant, 1280 px de large) ; y ajouter le sélecteur la portait à 1615 px, ce qui aggravait le débordement interdit. Hors de la barre, l'écart est nul (1538 px avec et sans sélecteur ; 1734 px connecté à cause du lien « Déconnexion admin » existant).
- Fabtrack : `create_profile_blueprint()` enregistré, gabarit inclus dans `base.html`, CSS et JS chargés par l'application. Aucune route publique protégée, aucun `require_authenticated` rebranché (rien n'était strictement équivalent), `auth.py` inchangé.
- Fabtrack 2.22.2 → **2.23.0**, notes de version et changelog générés ; contrat des copies étendu aux gabarits et fichiers statiques (le test tourne à chaque PR depuis P53).

**Vérifié**
- Fabtrack : 152 tests OK, dont 9 nouveaux (anonyme, pages publiques 200, connecté, avatar déposé, bouton FabDesk masqué puis visible avec un SSO complet, changement de profil, CSS/JS servis).
- Racine : 764 tests OK (5 ignorés), dont 19 nouveaux pour le composant et 25 pour le contrat des quatre copies ; `ruff check` propre.
- Chromium (Playwright) sur la vraie application Fabtrack, base neuve, à 1280 et 1440 px : non connecté, menu ouvert, connecté avec initiales, connecté avec avatar déposé. Captures dans `artifacts/p54/`, mesures dans `artifacts/p54/mesures.json`.

**Non vérifié**
- Le Chrome et le Firefox réels de Steven, un vrai fournisseur SSO, un vrai écran de portable. Le menu n'a pas été testé au clavier au-delà d'Échap.

**Prochaine action** : inclure le même gabarit dans FabHome, PretGo et FabBoard, puis prévoir l'envoi d'avatar depuis l'interface.

## 2026-12-08 — P53 : le socle d'identité, écrit et inerte (pièces 1 et 2 du plan SSO)

**Objectif** : fixer une seule définition de l'identité FabLab Suite et un module partagé qui la porte, sans modifier le comportement actuel d'une seule application.

- `docs/IDENTITY.md` : contrat lisible par un non-développeur. Il définit l'identité (nom affiché, initiales, avatar facultatif, source `local` / `sso` / `anonyme`), la notion « authentifié ou non », la règle **lecture libre / écriture authentifiée** et la passerelle de secours permanente (le formulaire local reste toujours accessible, aucun démarrage ne dépend du SSO).
- `fabsuite_core/identity.py`, copie identique dans les quatre applications (FabHome source de vérité) : `current_identity()`, `is_authenticated()`, `require_authenticated` (page non connectée → connexion, API → 401 JSON), `identity_from_session()` et `initiales()`. Il lit la session existante (`admin_logged_in`, `admin_username`, `oidc_sub`, `oidc_email`, `identity_avatar`) et n'importe ni Keycloak ni `fabsuite_core.oidc`.
- Aucune application ne l'importe : `auth.admin_required` et le formulaire de connexion sont inchangés, la clé de session historique est conservée. Aucun fichier `admin_auth.json` lu par le module (`auth.py` en reste propriétaire).
- Pas de rôle, pas d'échelle visiteur / staff / admin : la seule distinction exposée est authentifié ou non. Aucune version d'application, aucun bouton, aucune charte touchés ; `fabsuite_core/VERSION` reste 1.0.0.
- Tests : `tests/test_identity.py` (21 tests : anonyme, local, SSO, initiales, avatar facultatif, garde d'écriture API et page, absence d'import OIDC/Keycloak vérifiée par AST et par sous-processus, dégradation) et `tests/contract_fabsuite.py` (présence, identité octet pour octet et importabilité dans les quatre copies).

**Vérifié**
- Racine : 722 tests OK (5 ignorés), dont les 21 nouveaux ; `contract_fabsuite` : 22 OK ; FabHome : 291 OK ; `ruff check` propre ; les quatre copies de `identity.py` ont la même empreinte SHA-256 et s'importent hors requête en restant anonymes.

**Non vérifié**
- Aucune interface ne change : pas de capture ni de vérification visuelle, volontairement. Le sélecteur de profil (pièce 3) et le branchement du SSO n'existent pas encore.

**Prochaine action** : construire la pièce 3 (sélecteur de profil : avatar d'abord, initiales en repli) sur `current_identity()`, sans toucher aux boutons ni à la charte.

## 2026-12-08 — P52 : un clic ramène l'onglet de l'application

**Objectif** : Steven clique les tuiles de la suite depuis FabHome sous Chrome et
obtient plusieurs onglets pour la même application ; sous Firefox, l'onglet
existant est réutilisé. Un clic doit ramener l'onglet déjà ouvert.

- Cause mesurée : le partage reposait sur le seul nom de cible HTML
  (`target="fabsuite-<app>"`). Chromium ne retrouve un onglet nommé que dans
  certaines relations (page d'origine / même groupe d'onglets) ; une page
  FabHome ouverte autrement (second onglet, favori, session restaurée, fenêtre
  en mode application) ne le retrouve pas et crée un nouvel onglet à chaque
  clic. Firefox est plus permissif. Reproduit dans Chromium 159 avec FabHome et
  une fausse PretGo sur deux ports : 4 pages après un clic depuis un second
  onglet FabHome (`artifacts/p52/diagnostic.json`).
- `FabHome/static/js/suite-tabs.js`, commun à toutes les pages : référence
  `window.open` conservée par application, `focus()` au clic suivant, marqueur
  `localStorage` + `BroadcastChannel` pour qu'un second onglet FabHome ramène
  l'onglet détenu par le premier, ouverture après 350 ms si personne ne le
  détient, repli sur le lien `target` si l'ouverture est bloquée.
- Tuiles : `data-suite-tab="<app_id>"` sur le lanceur, le launchpad, le widget
  du tableau de bord et le bandeau PretGo. Aucun changement d'apparence, le
  `target` reste en place ; les raccourcis web ne portent pas l'attribut et
  gardent leur comportement. Ctrl/Cmd/Maj/Alt et clic milieu ne sont pas
  interceptés.
- Tests : pilote DOM Node (`tests/js/suite_tabs_check.js`) pour les deux clics,
  l'onglet fermé, les modificateurs, les raccourcis, la coordination entre
  onglets et l'ouverture bloquée ; tests serveur sur le rendu des pages et
  l'absence d'attribut sur les raccourcis.
- FabHome 1.38.3 et notes de version ; pas de tag manuel (règle du dépôt).

**Vérifié**
- Chromium 159 (Playwright) sur la vraie application FabHome : avant, 4 pages
  (2 FabHome + 2 PretGo) ; après, aucun onglet créé, `window.open` appelé une
  seule fois pour la tuile, contenu interne conservé. Captures composées :
  `artifacts/p52/p52-avant-deux-onglets.png`, `p52-apres-un-onglet.png`,
  `p52-focus.png`.

**Non vérifié**
- Le Chrome et le Firefox de Steven, et le cas des fenêtres ouvertes par
  `chrome --app=` : non reproductibles ici. Le premier plan n'est pas visible
  sur une capture d'onglet en mode headless ; la preuve est l'absence de
  nouvelle ouverture et l'appel à `focus()`.

## 2026-12-08 — P51 : tester une vraie restauration depuis le GUI (GUI 2.13)

**Besoin**
- La sauvegarde verifiait les snapshots sur piece (manifeste, empreintes de `snapshot.ok`, `integrity_check` SQLite), mais aucune restauration reelle n'avait jamais ete faite. Le CLI `suite_backup.py drill` existait (staging temporaire, controle des bases restaurees, staging supprime) mais restait invisible pour un utilisateur qui ne passe pas par la ligne de commande.

**Construit**
- Carte « Sauvegarde & restauration » : bouton **Tester la restauration** (meme charte, aucun bouton existant modifie). Confirmation explicite : la production n'est ni lue, ni remplacee, ni modifiee (staging temporaire supprime).
- Backend : `action_test_restore` lance `_drill_worker`, qui appelle le helper par le canal SSH habituel (`_exec_action_recente("drill")`, timeout 1800 s, annulation possible). Aucun nouveau canal, aucune ecriture en production.
- Pendant l'execution, le bouton affiche **Test en cours…** et revient a son libelle a la fin ; les autres actions restent verrouillees par le garde-fou existant.
- Resultat en clair : snapshot teste et date, applications/roles restaures, bases SQLite verifiees, duree, **Statut : OK** ; en echec, code de sortie et cause lisible (jamais d'exception brute). Sans snapshot valide : message « Aucun snapshot valide a tester — lance une sauvegarde d'abord », bouton **Sauvegarder** nomme et dossier des sauvegardes rappele.
- `suite_backup.py drill` expose desormais `[drill] volume: APP/role` et `[drill] bases: N verifiee(s)` ; `RestoreResult`/`DrillResult` portent `verified_databases`. Les codes de sortie existants sont inchanges (0 / 3 / 2).
- Helper **v31 -> v32** : `run_suite_drill` refuse un `suite_backup.py` qui ne fournit pas le detail (marqueur `DRILL_DETAIL_VERSION = 1`) par la signature `MISE A JOUR REQUISE`. Le GUI envoie alors helper + module et relance une seule fois (mecanisme P48 inchange, toujours couvert par test). Code de sortie du helper inchange (0 / 3 / 2).
- Veille P48 : `_ensure_remote_helper_ready` compare toujours les versions datees et remplace un helper plus ancien ; le module est remplace par l'upload force de `_exec_action_recente` sur la signature ci-dessus.
- GUI 2.12 -> **2.13**, cache du lanceur 14 -> **15**. Aucune des cinq applications touchee, format des notifications inchange, aucun tag de release GUI.

**Verifie**
- `tests/test_ssh_gui_backup.py` : parsing du drill (succes et echec), succes avec volumes/bases/duree, aucun snapshot (message et chemin), exit code 3 (cause et code), helper absent (`suite_backup.py introuvable`), helper ancien (upload automatique unique puis message actionnable), mode local refuse.
- Chaine reelle GUI -> helper -> `suite_backup.py` : le test d'integration fait un vrai backup, une vraie verification, un vrai `drill` par le bouton (snapshot nomme, volumes `FabHome/data` et `Fabtrack/uploads`, 1 base verifiee, statut OK), puis une vraie restauration.
- `tests/test_suite_backup.py` : `verified_databases`, lignes `[drill] volume:` et `[drill] bases:`.
- `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`, `ruff check .` verts ; modules `test_ssh_gui_backup` + `test_suite_backup` : 344 tests OK ; suite racine complete : 701 tests OK (5 ignores).

**Non verifie**
- Aucun serveur SSH reel ni snapshot du lycee ici : duree reelle du drill, comportement sur leurs volumes et la fenetre de confirmation restent a confirmer par Steven.

**Prochaine action** : Steven relance le lanceur (cache 15, GUI 2.13), se connecte en SSH, clique **Tester la restauration**, confirme, puis lit le resultat (snapshot, volumes, bases, duree, statut).

## 2026-12-08 — P50 : la modale d'alertes attend la configuration enregistree (GUI 2.12)

**Cause reproduite**
- Le bouton **Envoyer une alerte de test** de la carte « Canaux d'alerte » ouvrait la modale puis lancait le test apres un delai arbitraire de 150 ms (`setTimeout`), sans attendre `eel.notify_status()` : la lecture SSH de `fabsuite-ubuntu.env` (helper `notify-status`) peut prendre plusieurs secondes.
- Pendant ce temps la liste deroulante affichait encore sa valeur par defaut (« JSON générique »). Depuis P49 le test envoie la selection affichee : il partait donc en `generic` vers le webhook Discord, qui repond 400 « Cannot send an empty message ». L'ecran donnait l'impression que les parametres enregistres avaient saute, alors que le fichier etait correct.
- Le meme defaut touchait l'enregistrement : avec une lecture non aboutie, `saveHealthConfig` reecrivait `FABSUITE_NOTIFY_FORMAT=generic` et effacait prefixe et suffixe.

**Construit**
- `appendNotifySettings` desactive **Voir l'apercu** et **Envoyer une alerte de test** tant que la lecture n'a pas repondu, et affiche « Lecture de la configuration enregistree... » a la place de l'aide.
- `fillNotifySettings` publie un etat (`notifySettingsLoaded`) et reactive les deux boutons a la fin, succes ou echec.
- `currentNotifySelection` ne renvoie **aucune selection** si la lecture n'a pas reussi : le helper relit le fichier, seule verite. L'echec est ecrit dans la modale (« Configuration enregistree non lue (...) : l'apercu et le test utilisent la configuration du serveur »).
- `sendNotifyTest` et `showNotifyPreview` attendent la lecture (`waitNotifySettings`) au lieu du delai de 150 ms, supprime.
- `saveHealthConfig` refuse d'ecrire quand la lecture a echoue, avec un message qui dit quoi faire (au lieu d'ecraser format et prefixe).
- Les champs URL et e-mail restent vides (secrets non relus) mais leur texte indicatif dit « deja enregistre — laisser vide pour le garder ».
- GUI 2.11 → **2.12**, cache du lanceur 13 → **14**. Helper inchange (v31), aucune des cinq applications touchee, boutons et charte inchanges.

**Verifie**
- Nouveau pilote `tests/js/notify_modal_check.js` (DOM et Eel simules, aucun envoi) et `NotifyModalLoadTest` dans `tests/test_notify_alerts.py` : clic sur le test avant la lecture → **aucun** appel `notify_test`, bouton desactive ; apres lecture `format=discord` envoye, bouton actif, select « Discord », prefixe `[Atelier]` ; lecture en echec → selection `None` et aide explicite ; enregistrement sans lecture → aucun `health_save_env`, alerte « Configuration non lue ».
- `tests/test_launcher_cache_modules.py` : schema de cache 14. Suite racine (`unittest`, modules du workflow CI) au meme etat qu'avant la modification ; `node --check web/js/app.js`.
- Les 7 echecs et 4 erreurs restants sont **pre-existants dans cet environnement** (pas de ruff, pas de Docker, imports `test_auth_sessions`/`test_security_common`/`test_suite_admin`, tests helper `test_ssh_gui_backup`) : identiques sur un clone propre de `d19e91a` sans mes modifications.
- Aucun navigateur reel ni serveur SSH ici : l'attente reelle sur le lycee et le 204 Discord restent a confirmer.

**Non verifie**
- `ruff check .` n'a pas pu tourner (ruff absent de l'environnement de travail) ; les autres controles CI sont verts.

**Prochaine action** : Steven relance le lanceur (cache 14, GUI 2.12), ouvre « Configurer les notifications » et attend que les boutons reviennent actifs, puis clique « Envoyer une alerte de test ».

## 2026-12-08 — P49 : l'apercu et le test partent du format choisi (GUI 2.11)

**Cause reproduite**
- La modale enregistrait bien le format, mais **l'apercu ne lisait jamais la liste deroulante** : `showNotifyPreview` appelait `eel.notify_preview()` sans argument, et le helper `notify-preview` relisait `FABSUITE_NOTIFY_FORMAT` dans `fabsuite-ubuntu.env`. Un format Discord choisi mais pas encore enregistre (ou un enregistrement qui n'avait pas pris) affichait donc « Format : JSON générique » alors que la modale montrait Discord.
- Le test suivait le meme chemin : `notify-test` lisait le fichier, pas la selection. Avec un webhook Discord et un format generic, Discord repondait 400 « Cannot send an empty message » : aucune alerte ne partait.
- La phrase « L'apercu et le test utilisent la configuration enregistree » etait fausse et poussait a enregistrer avant de pouvoir verifier.

**Construit**
- Helper : `notify-preview` et `notify-test` acceptent `--format`, `--mention`, `--prefix`, `--suffix` (formes `--x=valeur` incluses), valides cote serveur avec les memes regles que `health_save_env` (format, mention, 200 caracteres, caracteres de controle refuses). Sans argument, le fichier est relu : comportement inchange pour la ligne de commande et les taches planifiees.
- Helper : `notify-test --webhook-stdin` lit l'URL sur l'entree standard, jamais en argument (elle resterait visible dans `ps`), et refuse une URL qui ne commence pas par `http(s)://`.
- L'apercu publie `source=selection|saved`, les valeurs affichees et les valeurs enregistrees (`saved_format`, ...). Le GUI compare et n'affiche « Apercu de la selection en cours — pas encore enregistree » que si elles different vraiment.
- L'apercu nomme le corps envoye : « Discord (champ « content ») », « Slack (champ « text ») », « JSON generique (service, statut, code, hote, message) ».
- `health_save_env` relit le fichier apres ecriture et renvoie les valeurs reellement presentes : le message de succes affiche « Format enregistre : Discord ». Une valeur qui n'a pas pris produit une erreur nommant la cle, le contenu reel et les droits a verifier.
- `HELPER_VERSION` → `2026-12-08-alerte-format-selectionne-v31` ; GUI 2.10 → 2.11 ; cache du lanceur 12 → 13. Aucune des cinq applications ne change de version. Aucune dependance ajoutee.

**Verifie**
- `tests/test_notify_alerts.py` : apercu avec `--format discord` alors que le fichier dit `generic` → en-tetes Discord/`source=selection` ; test reel → corps `{"content":...}` (pas le JSON generique) ; mention et prefixe selectionnes qui remplacent le fichier ; format invalide → code 2, aucun envoi ; URL par stdin ; URL invalide refusee ; selection identique au fichier non marquee « pas encore enregistree » ; backend : arguments envoyes, URL absente de la commande, refus avant tout appel SSH.
- `tests/test_health_center.py` : `saved` renvoye apres enregistrement, ecriture sans effet → erreur explicite au lieu d'un faux succes.
- `tests/test_helper_arguments.py` : le parseur reel accepte les deux formes des nouveaux arguments; `tests/test_suite_backup.py` : version v31.
- Suite racine complete, `ruff check .`, `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`.
- Capture Chromium reelle (Eel simule) : `artifacts/p49/p49-apercu-discord.png`.

**Non verifie**
- Aucun serveur SSH ni webhook Discord reel ici : l'envoi HTTP reel, la lecture du vrai `fabsuite-ubuntu.env` du lycee et le remplacement automatique du helper v30 par v31 restent a confirmer chez Steven.

**Prochaine action** : Steven relance le lanceur (cache 13), selectionne Discord, clique « Voir l'apercu » avant d'enregistrer, puis « Envoyer une alerte de test ».

## 2026-12-08 — P48 : la copie hors-site avertit, elle ne bloque plus (GUI 2.10)

**Cause reproduite**
- Le helper ne rend deja pas la copie hors-site bloquante dans `backup` : une cible absente ou en echec affiche `[copy] ATTENTION` et rend 0. Mais cette copie etait appelee **dans** la sauvegarde prealable a `update` : un disque hors-site lent pouvait faire depasser le delai de 900 s du GUI, et un helper plus ancien sur le serveur pouvait encore s'arreter dessus. Resultat cote GUI : etape `update` en code 2, alerte « Mise a jour arretee : sauvegarde non verifiee ».
- En plus, la carte Sante peignait l'absence de copie hors-site en **rouge `Bloque`** (« Bloque : N controle(s) a corriger avant de continuer »), alors qu'aucun bouton n'etait reellement bloque par ce controle. Steven lisait donc la copie hors-site comme un verrou de mise a jour.

**Construit**
- `run_update_prebackup` exporte `FABSUITE_BACKUP_SKIP_COPY=1` le temps du snapshot prealable : `update` ne copie plus jamais hors-site. Message explicite `[update] ATTENTION: copie hors-site non incluse dans la mise a jour (avertissement seulement, aucun blocage)`. Le snapshot local reste verifie et bloquant s'il est invalide ; `check-data-safety` reste bloquant.
- `run_suite_backup` respecte `FABSUITE_BACKUP_SKIP_COPY=1` (`[copy] Copie hors-site ignoree pour cette operation`) ; le timer et le bouton du GUI continuent de copier normalement.
- Carte Sante « Copie hors-site » : plus jamais `blocked`, au pire `attention` (orange). La cause et l'action disent explicitement que cet avertissement n'empeche ni la mise a jour ni l'installation, et seule la securite des donnees bloque. Trois boutons : « Récupérer la dernière sauvegarde », « Choisir un dossier… », « Désactiver la copie automatique » ; le resume global reste « aucun blocage ».
- GUI : avant chaque action, `_ensure_remote_helper_ready` compare la version du helper du serveur (`HELPER_VERSION` lu a distance) a celle livree. Un helper plus ancien est remplace automatiquement (helper + `suite_backup.py`) pour que ce correctif atteigne vraiment le serveur, sans clic « ↑ Upload fichiers » ; une version plus recente n'est jamais retrogradee, et un dossier distant en lecture seule produit un avertissement, pas un blocage.
- `HELPER_VERSION` → `2026-12-08-copie-hors-site-avertissement-v30` ; GUI 2.9 → 2.10 ; cache du lanceur 11 → 12. Aucune des cinq applications ne change de version. Aucune dependance ajoutee.

**Verifie**
- `tests/test_suite_backup.py` : update avec cible hors-site en echec → snapshot local valide, copie non tentee, `[update] ATTENTION`, update poursuit jusqu'au preflight (code 1, pas 2) ; `backup` avec copie en echec → code 0, snapshot `ok`, aucun marqueur `backup-failed`.
- `tests/test_health_center.py` : absence de copie et copie de 45 jours → `attention` (jamais `blocked`), resume « aucun blocage », trois boutons, phrase « n'empeche ni la mise a jour ni l'installation ».
- `tests/test_ssh_gui_backup.py` : helper distant ancien remplace automatiquement, helper a jour ou plus recent non reecrit, dossier en lecture seule non bloquant, comparaison date puis `vNN`, lecture de `helper_version` dans l'etat distant.
- Suite racine complete, `ruff check`, `node --check web/js/app.js`, `bash -n fabsuite-ubuntu.sh`.
- Capture Chromium reelle : `artifacts/p48/p48-carte-hors-site-orange.png`.

**Non verifie**
- Aucun PC Windows ni disque hors-site ici : la vraie tache planifiee, un disque USB debranche en pleine copie, et un serveur lent restent a confirmer chez Steven.

**Prochaine action** : Steven met a jour le GUI, ouvre « Sante de la suite » et verifie que la ligne « Copie hors-site » est orange, puis relance « Mettre a jour » sans devoir toucher a la copie.

## 2026-12-08 — P46 : alertes de sauvegarde verifiables et configurables (GUI 2.9)

- Webhook multi-format : `FABSUITE_NOTIFY_FORMAT=discord|slack|generic` (`content`, `text`, ou JSON historique), préfixe/suffixe libres (`FABSUITE_NOTIFY_PREFIX/SUFFIX`) et mention optionnelle `@everyone`/`@here` (`FABSUITE_NOTIFY_MENTION`, `none` par défaut, jamais de mention réelle dans un test).
- GUI : bouton **Envoyer une alerte de test** (vrai envoi, code HTTP et message lisible, fichier `notify-test.state` séparé qui n'arme pas l'anti-rebond), **Voir l'aperçu** (texte exact avec `@everyone` en clair), suggestion du format Discord dès qu'une URL `discord.com/api/webhooks` est reconnue, carte « Canaux d'alerte » honnête (dernier test en échec ou URL Discord en JSON générique → attention, jamais vert).
- GUI : modale **Régler les heures** (sauvegarde et vérification, HH:MM refusé s'il est invalide) qui écrit `FABSUITE_BACKUP_ON_CALENDAR`/`FABSUITE_VERIFY_ON_CALENDAR`, réinstalle le timer et affiche la prochaine exécution relue depuis systemd. `*-timer-status` remonte aussi `calendar=` et `randomized=` pour expliquer un horaire réel différent (délai aléatoire de 30 min ou calendrier déjà personnalisé).
- `HELPER_VERSION` → `2026-12-08-alertes-verifiables-v28` ; GUI 2.8 → 2.9 ; cache du lanceur 10 → 11. Aucune des cinq applications ne change de version. Aucune dépendance ajoutée.
- Tests : 20 nouveaux cas (`tests/test_notify_alerts.py`) — payload Discord/Slack/générique, test sans anti-rebond ni mention, cible absente, curl en échec, calendriers valide/invalide, prochaine exécution lisible, carte et parseurs GUI. Suite racine : 660 tests. `ruff check .` propre.
- Captures (Eel simulé, aucun webhook réel) : `artifacts/p46/p46-alertes-config.png`, `p46-alertes-etat.png`, `p46-heures.png`.

## 2026-12-08 — P44 : copie hors-site tirée par le poste de Steven (GUI 2.8)

**Contexte**
- Le serveur du lycée n'a aucune cible externe joignable en permanence. Le modèle validé est inverse : le poste Windows de Steven TIRE les sauvegardes par SFTP, le serveur ne pousse rien et n'est jamais modifié.

**Construit**
- `fabsuite_offsite.py` (nouveau, pur et testable hors ligne) : choix du dernier snapshot valide (manifeste `status=ok`, empreinte du manifeste dans `snapshot.ok`, archive et SHA-256 présents), contrôle de la copie (taille + SHA-256 du manifeste, du marqueur et de chaque archive), conservation locale à 7 copies, calcul du voyant 7/30 jours, fichiers d'état atomiques. Aucun nom de dossier de `invalides/` n'est un nom de snapshot : il n'est jamais choisi ni supprimé.
- GUI, carte « Copie hors-site (ce poste) » : dossier mémorisé entre deux lancements (sélecteur Windows, champ saisissable en repli), bouton « Récupérer la dernière sauvegarde », heure modifiable, « Activer la copie automatique », « Désactiver », état de la tâche. Les copies vont dans `<dossier choisi>/FabSuite-copies/<snapshot>` ; le transfert passe par un dossier `.partiel-<pid>` retiré en cas d'échec, puis renommage.
- Tâche planifiée Windows créée par `schtasks /Create /XML` (quotidienne, `StartWhenAvailable` pour rattraper l'heure manquée, `IgnoreNew`, limite 1 h, `pythonw.exe --pull-backup`). Le mot de passe SSH n'est jamais écrit en clair : il est chiffré par DPAPI, lié au compte Windows, et effacé à la désactivation. La connexion échouée (serveur éteint ou hors réseau) écrit un état lisible et sort en code 3, sans fenêtre ni traceback.
- Voyant local lu sans SSH : vert < 7 jours, jaune < 30 jours, rouge au-delà ou sans aucune copie. Il alimente aussi un contrôle distinct « Copie hors-site » dans la carte Santé, séparé de « Sauvegarde vérifiée » : le serveur peut sauvegarder sans qu'aucune copie n'existe hors de lui.
- Aucun marqueur serveur, aucun `rm` serveur, aucun déplacement : la seule suppression est celle des copies les plus anciennes dans `FabSuite-copies`, jamais la plus récente.

**Versions**
- GUI FabSuite 2.7 → 2.8 ; cache du lanceur 9 → 10 (nouveau module `fabsuite_offsite.py`). Aucune des cinq applications ne change de version. `HELPER_VERSION` inchangé : le helper n'est pas modifié.

**Vérifié**
- `tests/test_offsite_pull.py` : bornes 7 et 30 jours, choix du dernier valide (marqueur altéré ignoré, `invalides/` jamais choisi), copie SHA-256 refusée après altération, dossier absent / fichier / non inscriptible / disque plein, conservation à 7 avec copie protégée et fichiers tiers intacts, téléchargement complet avec faux SFTP (l'arborescence source du faux serveur reste identique, seconde passe sans re-téléchargement), noms d'archive `../evade.tgz` / `sous/` / lecteur Windows refusés, racine distante lue en texte POSIX (pas de conversion en antislash), échec SSH en code 3 sans traceback, état lu sans connexion (y compris un échec récent qui passe le voyant en jaune), arguments `schtasks` et XML (quotidien, rattrapage, `--pull-backup`).
- `tests/test_health_center.py` : contrôle « Copie hors-site » vert / jaune / rouge, bouton « Récupérer la dernière sauvegarde », et absence de contrôle quand l'état local n'est pas fourni.
- Racine : 632 tests OK (5 skips), `ruff check`, `node --check web/js/app.js` OK.

**Non vérifié**
- Aucun poste Windows ni serveur accessible ici : le vrai SFTP depuis Windows, la création réelle de la tâche planifiée, un disque USB ou un dossier OneDrive, et un serveur éteint au moment de l'exécution restent à confirmer chez Steven.

**Prochaine action** : Steven ouvre l'onglet Serveur SSH, clique sur « Connecter », choisit le dossier de copie, clique sur « Récupérer la dernière sauvegarde » (contrôle du nom, de la taille et de l'empreinte), puis règle l'heure et clique sur « Activer la copie automatique ».

---

## 2026-12-08 — P43 : mise de côté, arguments du helper dans les deux formes (GUI 2.7)

**Cause**
- Chez Steven, la confirmation de mise de côté échouait encore : `ERROR: unknown argument '--name=suite-2026-12-05-154848'`, code 1, aucun déplacement. L'inventaire (`--inventory`) fonctionnait.
- `_quarantine_worker` envoyait `--name=<nom>` en **un seul token**, alors que le parseur de `fabsuite-ubuntu.sh` attend `--name` puis la valeur (`$2`, `shift 2`). Le premier `--name=...` était avalé comme nom d'application (`LOG_APP`), le second tombait dans le `*)` final ; avec un seul nom, l'argument disparaissait même sans erreur.

**Construit**
- GUI : `--confirm`, puis `--name`, `<nom>` pour chaque snapshot. `helper_arguments()` construit la liste de tokens une seule fois, utilisée par `_helper_command` (quoting inclus) et par les tests croisés ; l'action composée `reset-password --confirm --generate` reste découpée correctement.
- Helper : le parseur ramène `--flag=valeur` à deux tokens pour les neuf flags à valeur (`--env-file`, `--snapshot`, `--dest`, `--source`, `--name`, `--target`, `--max-age-days`, `--notify-service`, `--notify-code`), avant le `case` ; les `shift 2` existants et les flags booléens ne changent pas.
- Argument refusé : `ArgumentHelperRefuse` (sous-classe de `HelperTropAncien`) affiche un message français qui nomme l'action, l'argument et le geste (« ↑ Upload fichiers », puis « Mettre à jour »), sans ligne `ERROR:`. La mise de côté et la vérification en bénéficient.
- Audit GUI → parseur : seul `quarantine` était fautif. Déjà corrects : `restore` (`--snapshot`, `--dest`, `--source`), `volumes` (`--snapshot`), `verify` (`--all`, `--manual`), `cleanup-safe` (`--confirm`), `notify-reset` (`--notify-service`), `quarantine --inventory`, `reset-password` (action + flags), `logs` + application. `docker compose logs --tail=300` et `docker exec` ne passent pas par ce parseur.

**Versions**
- GUI FabSuite 2.6 → 2.7 ; cache du lanceur 8 → 9 ; `HELPER_VERSION` → `2026-12-08-snapshots-invalides-v27`. Aucune des cinq applications ne change de version.

**Vérifié**
- `tests/test_helper_arguments.py` : la forme `=` à deux noms reproduit l'échec réel (code 1, aucun déplacement) avant correctif, puis déplace les deux snapshots ; un seul `--name=` ne disparaît plus ; les deux formes passent par le vrai parseur et le vrai dispatch `quarantine` (faux `suite_backup.py`) ; les 38 formes action/arguments du GUI sont acceptées ; le message d'argument refusé nomme action et argument.
- Racine : 605 tests OK (5 skips), `ruff check` et `bash -n fabsuite-ubuntu.sh` OK.

**Non vérifié**
- Aucun accès au serveur de Steven : le clic Tk réel, l'upload du helper v27 et le déplacement des trois snapshots sur son installation restent à confirmer chez lui.

**Prochaine action** : Steven relance le lanceur (`run_fabsuite_ssh.ps1`, cache 9), clique sur « Mettre de côté les snapshots invalides », confirme : les trois noms passent et se retrouvent dans `<racine>/invalides/`.

---

## 2026-12-08 — P42 : toutes les salles Pronote et classement par paquet

**Cause**
- L’écran d’ordre de passage ne proposait que les salles déjà croisées dans un emploi du temps : 57 chez Steven, alors que Pronote en configure 292. Les autres étaient inclissables.
- Le tri devinait bâtiment et étage dans le nom (`L115` → étage 1 salle 15), ce qui se trompe sur Forum, Multimédia, PSDS, G1/G2 et l’administration. 292 salles à classer une par une restait infaisable.

**Construit**
- `tournee_lib` schéma 3 : `RoomRule` reçoit `batiment`, `etage`, `numero` déclarés ; les versions 1 et 2 restent lues. Tri « Numéro simple » et « Étage puis numéro » lisent ces champs ; sans bâtiment déclaré, l’ancienne lecture du nom reste le repli exact. L’ordre manuel n’est jamais touché par un changement de mode.
- `pronote_tournee.read_pronote_rooms` lit la liste des salles en lecture seule (paramètres déjà chargés, puis page de ressources si besoin), sans écriture ni salle inventée ; `get_pronote_rooms` rend un message français si la liste manque. L’écran fusionne cette liste avec le catalogue déjà vu et marque discrètement « dans Pronote ».
- Écran : filtres bâtiment / étage / début de nom, cases à cocher, « Tout sélectionner ce qui est filtré », panneau « Classer plusieurs salles d’un coup » (zone, bâtiment, étage), confirmation explicite pour réaffecter une salle déjà classée, conflit signalé avant application. Colonnes Bâtiment / Étage / Numéro éditables par ligne ; l’ordre manuel est conservé.
- Migration : panneau de propositions (L → LOBEAU, V → VALLIN, G → GÉOMÈTRES, sans préfixe → cas particuliers), boutons « Appliquer ces propositions » et « Ignorer la proposition » ; aucune valeur n’est écrite sans clic. Zones, ordre manuel et cas particuliers sont conservés.
- Aucun endpoint Pronote de liste des salles n’est documenté : la lecture est tolérante (paramètres, puis `PageSalles` / `PageRessources` / `ListeRessources`) et échoue proprement.

**Versions**
- PretGo 1.28.3 → 1.29.0.

**Vérifié**
- `PretGo/tests/test_tournee_rooms.py` (16 tests) : liste complète / partielle / absente, repli page de ressources, tri L115/V302/G1/Forum/sans bâtiment, migration v2 sans perte, proposition non appliquée en silence, conflit de zone, ordre manuel conservé, actions groupées et refus sans confirmation.
- Suite PretGo complète : 367 tests OK. `ruff check` sur les fichiers touchés : OK.
- Chromium sur une démo locale à 292 salles factices : liste complète avec filtres et cases, 60 salles filtrées sélectionnées puis affectées (zone VALLIN, bâtiment LOBEAU, étage 2), migration appliquée à 292 salles avec L115 prérempli LOBEAU ; zéro erreur console. Captures : `artifacts/p42-liste.png`, `artifacts/p42-paquet-selection.png`, `artifacts/p42-paquet.png`, `artifacts/p42-paquet-lignes.png`, `artifacts/p42-migration-avant.png`, `artifacts/p42-migration.png`.

**Non vérifié**
- Aucun vrai Pronote en test : le nom exact de la page qui expose les 292 salles reste à confirmer chez Steven. Si Pronote ne la rend pas, l’écran l’indique et garde les salles déjà vues.

**Prochaine action** : Steven ouvre `/tournee/etablissement`, vérifie que le badge annonce bien 292 salles lues dans Pronote, applique ou ignore les bâtiments proposés, puis filtre (LOBEAU, étage 2) et affecte les paquets.

---

## 2026-12-08 — Retour FabHome : retrait de l'icône maison, vrai lien sur les raccourcis

**Cause**
- P39 avait compris « retour au lanceur » comme une icône maison dans chaque application : Steven ne la voulait pas et, chez lui, un clic ne faisait rien. Ce qu'il demandait était un bouton retour dans la page d'édition des raccourcis de FabHome.

**Construit**
- Icône maison retirée de Fabtrack, PretGo, FabBoard, FabInventory et du tableau de bord TV : lien de navigation, `fabsuite-home-link.js`, blocs CSS (dont `body.light-mode` de FabBoard et `.dashboard-home-link` de l'écran TV), `FABHOME_PORT` dans les quatre `app.py` et les cinq `docker-compose.yml`, include `_suite_window.html` et nom de fenêtre FabHome. Les boutons, fonds et couleurs existants ne changent pas ; le port FabHome reste réglé par sa propre variable d'environnement là où il servait déjà (GUI, tests de santé).
- `/raccourcis` reçoit un lien `<a class="lz-back lz-return" id="shortcutReturn" href="/">← Retour</a>` en tête de `<main>`, collant (`position: sticky; top: 0`), pastille discrète 13 px de la famille `.lz-back`, marges `clamp(20px, 5vw, 64px)` sur mobile.
- Le lien est un `<a>` simple : souris et clavier fonctionnent sans script. Un script de 40 lignes compare un snapshot `FormData` des formulaires de `.lz-main` et, si un champ a changé, demande confirmation avant de quitter ; refuser annule la navigation. Le « Retour au lanceur » de l'en-tête, qui mène au même endroit, reçoit la même garde ; « Annuler » reste une sortie volontaire.
- Les quatre `base.html`, les CSS et les `app.py` sont ramenés au texte exact d'avant P39 (y compris les `ms-auto` ajoutés aux togglers et les lignes fusionnées) ; `git diff --check` est propre.
- Tests : `FabHome/tests/test_launcher.py` (retour présent sur les deux états de la page, href accueil, libellé, garde-fou, style collant), `tests/test_suite_no_home_icon.py` (absence dans les quatre apps, dashboard TV, nom de fenêtre, ports compose). Assertions P39 retirées des quatre `test_pwa_manifest.py`, de `FabBoard/tests/test_ecrans_slides.py` et de `test_launcher.py` ; `tests/test_fabsuite_home_links.py` supprimé.

**Versions**
- FabHome 1.38.1 → 1.38.2 ; Fabtrack 2.22.1 → 2.22.2 ; PretGo 1.28.2 → 1.28.3 ; FabBoard 3.18.1 → 3.18.2 ; FabInventory 2.13.1 → 2.13.2.

**Vérifié**
- FabHome `tests.test_launcher` : 72 OK. Quatre `test_pwa_manifest` et `FabBoard/tests.test_ecrans_slides` : OK. `tests.test_suite_no_home_icon` : 4 OK.
- Chromium sur FabHome local : bouton visible (86 × 33 px, libellé « ← Retour », href `/`), encore à `y = 0` après 827 px de défilement ; clic sans modification → accueil ; champ modifié → dialogue « Des modifications ne sont pas enregistrées sur cette page. Quitter sans les enregistrer ? », annulation → reste sur `/raccourcis`, confirmation → accueil. Captures : `artifacts/p41-raccourcis-retour.png`, `artifacts/p41-raccourcis-retour-scrolle.png`, `artifacts/p41-pretgo-sans-icone.png`.
- PretGo local : zéro élément `.fabsuite-home-link` / `#fabsuiteHomeLink`, barre de navigation intacte.
- Garde vérifiée aussi sur le lien d'en-tête (dialogue, annulation → reste sur la page) et au clavier (focus + Entrée sur la pastille → dialogue).

**Non vérifié**
- Aucune capture du tableau de bord TV FabBoard ni des barres Fabtrack/FabInventory : retrait couvert par les tests et le grep, pas à l'écran.
- Rien n'a été déployé sur l'installation de Steven ; le clic réel et le dialogue restent à confirmer chez lui.

**Prochaine action** : Steven ouvre /raccourcis depuis le mode édition, clique « ← Retour » : sans changement il revient à l'accueil, avec un champ modifié il choisit de rester ou de quitter.

---

## 2026-12-08 — Mise de côté : le GUI met le helper distant à jour lui-même (GUI 2.6)

**Cause**
- Chez Steven, « Mettre de côté les snapshots invalides » affichait une boîte brute : « Inventaire impossible : ERROR: unknown argument '--inventory' ». Le GUI appelait `quarantine --inventory`, mais le `fabsuite-ubuntu.sh` du serveur datait d'avant cette commande ; seule la copie locale du lanceur avait été rafraîchie. Steven restait bloqué avec quatre snapshots invalides et le voyant jaune `verify-degrade`.

**Construit**
- Mise de côté et vérification passent par un même chemin : l'action est tentée, et si la sortie trahit une copie ancienne (`unknown argument`, `unrecognized arguments`, `invalid choice`, `unknown command`, `MISE A JOUR REQUISE`), le GUI envoie lui-même `fabsuite-ubuntu.sh` **et** `suite_backup.py` (`_upload_helper_script_only(force_module=True)`), puis relance l'action **une seule fois**. Aucun second clic n'est demandé.
- Si le serveur refuse encore, `HelperTropAncien` porte un message français qui nomme la cause et l'action faisable : « ↑ Upload fichiers », puis « Mettre à jour ». Rien n'est supprimé ni déplacé.
- La ligne technique (sortie du helper, exception SSH) va dans le journal du GUI, jamais dans la boîte de dialogue. L'onglet Nettoyage et la vérification ne montrent plus de `ERROR:` brut : la cause est reformulée, le motif court (« argument invalide ») reste lisible.
- L'inventaire de mise de côté affiche de nouveau nom, date, taille et raison courte, un par ligne : `#confirmBody` conserve ses retours à la ligne, comme `#alertBody`.
- Un verrou (`_helper_repair_lock`) sérialise la mise à jour et la relance, et l'aperçu refuse un second clic pendant la lecture : deux clics ne peuvent plus écrire `suite_backup.py` en parallèle d'un backup. La cause affichée est la ligne `ERROR`/`ECHEC` du helper, jamais la première ligne `ok`.
- Les messages d'échec des quatre actions dérivent d'un seul texte (`_message_echec_action`) ; « Cleanup Docker » n'affiche plus `[cleanup-safe] ERROR:` brut non plus.
- `tests/test_ssh_gui_backup.py` : helper ancien simulé → upload unique → relance qui réussit ; échec persistant → message français sans `ERROR:` ; vérification avec module ancien ; cause technique journalisée ; `force_module=True` envoie bien helper + module dans `INSTALL_DIR` ; cause lue sur la ligne d'erreur. `tests/test_ssh_gui_cleanup.py` : échec de lecture de l'inventaire en français.

**Versions**
- GUI FabSuite 2.5 → 2.6 ; cache du lanceur 7 → 8 (les fichiers du cache changent). Aucune des cinq applications ne change de version. Release GUI 2.6 : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabsuite-gui-v2.6

**Vérifié**
- Tests ciblés GUI/backup/nettoyage/lanceur : 197 OK (1 skip pwsh). Racine : 598 OK (5 skips). `ruff check`, `py_compile`, `node --check web/js/app.js` OK.
- Rendu Chromium sur le vrai HTML/CSS du GUI (Eel simulé) : boîte d'échec en français et inventaire des quatre snapshots (nom — date — taille — raison). Captures : `artifacts/p40-echec-dialogue.png`, `artifacts/p40-inventaire.png`.

**Non vérifié**
- Aucun accès au serveur de Steven : l'upload automatique et le déplacement réel n'ont pas été exécutés sur son installation. Le premier clic réel doit confirmer que le helper distant est bien remplacé et que `verify --all` redevient sain.
- Le rendu a été vérifié avec un inventaire simulé (sinon les quatre noms/tailles réels de Steven), pas sur son poste Windows.

**Prochaine action** : Steven relance le lanceur (cache 8), clique sur « Mettre de côté les snapshots invalides », confirme l'inventaire, puis relance « Vérifier les snapshots ». Si la boîte demande « ↑ Upload fichiers », il clique dessus puis relance l'action.

---

## 2026-12-08 — Nettoyage de l'installation : inventaire d'abord, suppression explicite (GUI 2.5)

**Cause**
- L'installation conserve un conteneur Docker legacy `fabstock` arrêté (code 128, projet `/home/steven/fabsuite`), un ancien dossier `fabsuite`, deux copies du helper et de `suite_backup.py` (INSTALL_DIR et SCRIPT_DIR), ainsi que d'éventuels vieux caches Windows et archives téléchargées. Aucun écran ne permettait de distinguer un reste d'un dossier de données.

**Construit**
- Onglet **Nettoyage** dans Serveur SSH : inventaire en lecture seule, puis suppression uniquement après case cochée et confirmation explicite. La page affiche nom, type, taille, dernière modification ou utilisation, la raison du signalement et l'action recommandée.
- Inventaire serveur : conteneur `fabstock` (projet, état, code de sortie, date d'arrêt, volumes montés), dossier legacy, INSTALL_DIR, SCRIPT_DIR, sauvegardes, copies du helper et du module, unités systemd contenant encore l'ancien chemin. Inventaire local : cache actif, anciens dossiers `ssh-gui-*`, archives FabLab Suite de Téléchargements.
- Le conteneur legacy arrêté est le seul élément serveur supprimable : `docker rm fabstock`, sans `-v`, après une seconde inspection. Aucun volume, aucun dossier de données, aucun fichier de sauvegarde n'est proposé. Les deux copies du helper et du module sont conservées : les timers utilisent la copie INSTALL_DIR, le GUI la copie SCRIPT_DIR, et les deux sont réellement utilisées.
- Un ancien chemin systemd est signalé sans suppression, avec renvoi vers la réinstallation des timers. L'ancien dossier `fabsuite` est seulement signalé : il peut contenir des données.
- Côté Windows, seuls les anciens caches `ssh-gui-*` de plus de 7 jours et les archives de plus de 30 jours sont supprimables. Suppression fichier par fichier puis dossiers vides, sans `rm -rf` ni `shutil.rmtree` ; tout lien symbolique, chemin hors racine ou type inconnu est refusé. Chaque action écrit `debut-suppression`, `supprime`, `deja-absent` ou `echec` dans `%LOCALAPPDATA%\FabSuite\nettoyage.log`.
- Un élément déjà absent est un succès journalisé, pas une erreur. Les refus répètent la cause et l'action faisable depuis la page.
- `suite_cleanup.py` est ajouté au cache du lanceur Windows ; schéma du cache 6 → 7. Aucune fonctionnalité de tournée, de sauvegarde, d'application métier ni de restauration n'est modifiée.

**Versions**
- GUI FabSuite 2.4 → 2.5 ; cache du lanceur 6 → 7. Aucune des cinq applications ne change de version. Release GUI 2.5 : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabsuite-gui-v2.5

**Vérifié**
- `tests.test_suite_cleanup` : 17 OK (classification legacy/sain/protégé, tailles, absences, refus volume/données/hors-racine/lien symbolique, journal, déjà absent).
- `tests.test_ssh_gui_cleanup` : 10 OK (inventaire, sélection protégée, conteneur revalidé, `docker rm` sans `-v`, journal, commande de lecture sans suppression).
- Racine : 578 tests OK (5 skips) ; `ruff check`, `py_compile`, `node --check web/js/app.js` et `git diff --check` OK.
- Chromium sur inventaire simulé : onglet Nettoyage, conteneur legacy coché, compteur « Supprimer la sélection (1) », volume et dossier legacy sans case, confirmation explicite. Captures : `artifacts/nettoyage-onglet.png` et `artifacts/nettoyage-confirmation.png`.

**Non vérifié**
- Aucun accès au vrai serveur : le conteneur, les tailles, les volumes, les unités systemd et les chemins réels n'ont pas été lus ici. Le premier clic sur « Analyser » sur le serveur doit confirmer l'inventaire ; aucune suppression réelle n'a été exécutée.
- Le rendu a été vérifié à 936 px de large avec un inventaire simulé, pas sur le poste Windows ni avec Docker réel.

**Prochaine action** : Steven ouvre Serveur SSH → Nettoyage, clique sur « Analyser », vérifie que le conteneur `fabstock` est bien arrêté et que ses volumes sont listés comme protégés, puis ne coche que le conteneur s'il veut le retirer. Il relit ensuite l'inventaire et consulte le journal.

---

## 2026-12-07 — Tournée PretGo : ordre de passage par zones (PretGo 1.28.0)

**Cause**
- La configuration d’établissement ne connaissait que des zones et des règles de salle larges (`L1*`), sans catalogue des salles réellement vues dans Pronote. Steven ne pouvait pas classer les salles LOBEAU, VALLIN, GÉOMÈTRES et ADMIN depuis l’application, ni régler un ordre manuel par zone.
- Les salles anciennes et les salles ajoutées à la main n’avaient aucun chemin de correction : une faute de frappe restait dans l’ordre et un import remplaçait toute la configuration.

**Construit**
- Page **Ordre de passage** (`/tournee/etablissement`, administrateurs), accessible depuis le résumé de `/tournee` : zones renommables et déplaçables par poignée ou flèches, suppression avec réaffectation des salles, ajout de zone, choix du mode d’ordre, salles classées par liste, aperçu avant enregistrement.
- Trois modes par zone : numéro simple, étage puis numéro, ordre manuel. Un ordre manuel n’est pris en compte que dans une zone réglée en manuel ; repasser en simple ou en étage l’ignore sans effacer les valeurs, et le retour en manuel les retrouve.
- Catalogue des salles lu dans les emplois du temps Pronote, stocké séparément (`tournee_salles_connues_json`) et conservé 30 jours. Les salles non vues depuis 30 jours sont repliées dans la page, restent visibles et marquées dans l’aperçu, et restent enregistrées.
- Détection initiale LOBEAU, VALLIN, GÉOMÈTRES et « Cas particuliers / ADMIN » ; ajout manuel d’une salle avec bouton de retrait pour les salles absentes de Pronote ; lieu de repli du personnel ; export/import v2.
- Configuration v2 avec lecture des fichiers v1 ; les règles larges `L1*` sont conservées. Tous les refus sont nommés avec une action : zone disparue, salle en double, ordre invalide, nom trop long, Pronote indisponible, salle déjà retirée.
- Deux revues indépendantes : la première a trouvé l’ordre manuel encore prioritaire en mode simple, l’absence des nouvelles zones dans les listes, l’aperçu divergent des salles anciennes et le nom de la zone par défaut figé ; la seconde a trouvé l’ordre de reconstruction des choix lors de « Refaire les propositions » et l’absence de retrait d’une salle. Tous ces chemins sont corrigés et couverts.

**Versions**
- PretGo 1.27.1 → 1.28.0. Release : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/pretgo-v1.28.0
- Aucune autre application ne change de version.

**Vérifié**
- PretGo : 346 tests OK ; ciblé Tournée/API : 108 tests OK. Racine : 551 tests OK (5 skips). `ruff check` et `git diff --check` OK.
- Tests ajoutés : migration v1→v2, ordre manuel ignoré en simple puis restauré, sauvegarde des zones/modes/ordres, zone disparue, suppression d’une zone avec réaffectation, salle manuelle retirée de l’ordre et du catalogue, bouton de retrait absent pour une salle vue dans Pronote.
- Chromium sur serveur de démonstration : capture pleine page de l’écran, ajout d’une zone immédiatement proposée dans les choix de salles, affectation d’une salle, aperçu, passage manuel→simple avec valeurs conservées, glisser-déposer d’une zone, salle ancienne marquée dans l’aperçu. Un enregistrement réel avait été validé plus tôt avec 3 zones, 13 salles et l’ordre manuel G2/G10/G1.

**Non vérifié**
- Aucun accès au vrai Pronote : les salles, dates et réponses sont simulées ; le prochain clic réel doit confirmer les noms exacts et le catalogue.
- Le glisser-déposer a été exercé par événements de glissement dans Chromium, pas à la souris sur le poste de Steven ; le retrait d’une salle est couvert par les tests de route, pas cliqué dans le navigateur.
- Captures en largeur intermédiaire (936 px), pas sur un écran de bureau large ni sur tablette tactile. Le bandeau « Nouveautés » a été fermé pour la capture.

**Prochaine action** : Steven ouvre `/tournee`, clique sur « Ordre de passage », vérifie les zones proposées et l’ordre de chaque zone, puis enregistre. Si une salle manque ou est mal nommée, il la corrige depuis la page sans toucher à Pronote.

---

## 2026-12-07 — GUI : sortir du cul-de-sac des snapshots invalides anciens (GUI 2.4)

**Cause**
- `report` et `verify --all` comptaient cinq debris historiques (`status=failed`, `snapshot.ok` absent, archives FabHome/Fabtrack/PretGo/FabBoard alterees) dans la sante actuelle. `verify-degrade` ne pouvait donc jamais etre retire par `clear-markers` (code 3 permanent), le voyant « Verification planifiee » restait jaune, et `report` affichait `ATTENTION` indefiniment.
- Apres son alerte, `_verify_worker_run` levait `RuntimeError` et `_run_async` imprimait `traceback.format_exc()` : Steven voyait une traceback Python brute au lieu d'une issue. Le bilan d'acquittement ne nommait pas la cause de la conservation.
- Le dernier bilan manuel n'etait pas distingue de celui du minuteur.

**Corrigé**
- `suite_backup.py quarantine --inventory|--confirm` : inventaire revalide (nom, date, raison courte, taille), puis `Path.rename` vers `<racine>/invalides/<nom>`. Aucun `rm`, aucun contenu supprime. Un snapshot valide, le dernier valide, un lien symbolique ou une destination existante sont refuses. La commande helper `quarantine` et l'action GUI « Mettre de cote les snapshots invalides » (confirmation + inventaire) passent par ce chemin.
- `report` ajoute `mis de cote: N`, `ecarte: <nom>` et une `cause:` explicite quand des invalides restent actifs ; `verify --all` ignore `invalides/` et redevient sain apres deplacement. Un invalide actif conserve toujours `ATTENTION` et propose l'action.
- `verify --all` retire `verify-degrade` sur code 0, le pose sur code 3 ; `--manual` ecrit `verify-manual.state` (`date`, `result`, `code`, `bilan`). `verify-timer-status` expose separement `manual_at/result/code/bilan`.
- `_run_async` n'affiche plus de traceback : `RuntimeError` donne seulement `ERROR: <message>` ; les exceptions inattendues vont dans `~/.fabsuite_ssh_gui_traceback.log`. L'alerte de verification degradee liste les snapshots et renvoie au bouton de mise de cote puis a « Verifier les snapshots ».
- L'acquittement partiel explique en tete pourquoi `verify-degrade` ou `backup-failed` reste, combien d'invalides sont actifs et quel bouton resout.
- Sante : bouton `quarantine`, detail des snapshots mis de cote sans effet sur la sante actuelle, memes boutons sur le timer de verification degrade.

**Versions**
- GUI FabSuite 2.3 -> 2.4 ; cache du lanceur 5 -> 6 ; `HELPER_VERSION` -> `2026-12-08-snapshots-invalides-v26`. Aucune des cinq applications ne change de version. Release GUI 2.4 : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabsuite-gui-v2.4

**Vérifié**
- Tests ajoutes : invalides tous mis de cote -> `verify --all` code 0 et `report` `statut: ok` ; refus d'un snapshot valide ; inventaire JSON et commande `--confirm` ; report listant les mis de cote ; aucun traceback pour un bilan non vert ; message d'acquittement nommant la cause et le bouton ; `verify --manual` retire le marqueur et date `verify-manual.state` ; parseur du voyant manuel et du compteur `mis de cote`.
- `ruff`, `bash -n fabsuite-ubuntu.sh`, `node --check web/js/app.js`, tests cibles GUI/backup/sante/panneau maintenance/lanceur, puis suite racine complete.

**Non vérifié**
- Aucun serveur Ubuntu reel : deplacement physique des cinq dossiers, verdict reel de `verify --all`, disparition reelle du marqueur et rendu du voyant ne sont pas constates ici.

**Prochaine action** : Steven relance le lanceur (cache 6), clique sur « Verifier les snapshots », puis sur « Mettre de cote les snapshots invalides » et confirme l'inventaire. Il relance ensuite « Verifier les snapshots » ; le marqueur doit disparaitre si le bilan est sain, sans acquittement manuel.

---

## 2026-12-07 — Annuaire PretGo : une classe Pronote illisible ne bloque plus le diff (PretGo 1.27.1)

**Cause**
- `PretGo/pronote_annuaire.py` lisait chaque classe avec `Class.students()`, qui construit des objets `Student` stricts. La classe 507 levait `ParsingError: Could not follow path` ; l'`except Exception` de la boucle transformait cet échec en `AnnuaireUnavailable(ANNUAIRE_FORBIDDEN_MESSAGE)` et interrompait toute la synchro. Steven a vu six fois le bandeau « Pronote n'a pas autorisé… » et le log `lecture des eleves refusee pour 507 : Could not follow path`.
- `Could not follow path` signale un champ JSON absent, pas un refus de droit. Le correctif `pronotepy_compat` ne couvrait que `estResponsable` ; un autre champ `Student` manquait.

**Corrigé**
- La lecture de l'annuaire passe par `fetch_roster()` de la tournée (`ListeRessources`, onglet 105, JSON brut), en mode `strict=True` : plus de `Class.students()` et plus d'instanciation de `Student` sur ce chemin.
- Le mode strict transforme en échec de classe une réponse sans `listeRessources`, un élément non élève (`G != 4`), un élève sans identifiant ou sans nom exploitable. Chaque échec est nommé, compté et journalisé avec `repr(exc)`, le chemin du champ (`ParsingError.path` ou `RosterReadError.champ`) et la traceback ; les autres classes continuent.
- Si aucune classe n'a pu être lue, le message distingue un vrai refus de droit (`annuaire_refuse`) d'une réponse Pronote inattendue (`annuaire_inattendu`) ou d'un mélange des deux ; le libellé « faites accorder ce droit » est réservé au refus explicite. Le message de connexion générique n'accuse plus les droits.
- Si une seule classe échoue, le diff est refusé : `build_diff()` lève `DiffIncompleteError` et la route n'affiche ni diff ni désactivation ; l'interface liste les classes concernées et renvoie vers « Recalculer le diff ».
- La compatibilité pronotepy complète désormais les champs `Student` manquants (`sexe`, `entree`, `neLe`, `listeProjets`, `nom`, `prenoms`) avec une valeur neutre ; les dates techniques sont remises à `None` après l'initialisation, sans inventer de date réelle. Même correctif dans `tools/pronote/pronotepy_compat.py` et dans l'import inline de PretGo.
- Documentation : `PretGo/README.md` et `tools/pronote/README.md` (cas 507, champ exact dans le journal, garde-fou du diff, mode strict).

**Versions**
- PretGo 1.27.0 → 1.27.1. Release : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/pretgo-v1.27.1

**Vérifié**
- PretGo : 336 tests OK. Racine : 547 tests OK (5 skips) après pose du tag ; `changelog_gen --check` et `release_notes_gen --check` à rejouer après la release.
- Tests ajoutés : classe en échec parmi plusieurs avec `ParsingError.path`, réponse sans `listeRessources`, élément `G != 4`, élève sans identifiant, élève sans `nom` mais avec `prenom`, toutes classes en échec (réponse inattendue), refus de droits explicite, diff refusé sur lecture partielle, route qui ne propose aucune désactivation, champ `Student` manquant et `neLe` absent.
- Deux revues indépendantes : la première a trouvé une lecture partielle silencieuse (réponse vide, élève sans `N`, nom partiel), la seconde le cas `G != 4` ; les trois chemins sont maintenant des échecs de classe et ont leurs tests.
- `git diff --check` OK ; aucune écriture Pronote (uniquement `ListeRessources` en lecture).

**Non vérifié**
- Aucun accès au vrai serveur Pronote ni à la classe 507 : le champ exact manquant sera visible dans la ligne « classe 507 illisible (repr=…, champ=…, droits=False) » au prochain clic. Le correctif générique couvre les champs connus, mais un champ inconnu plus profond doit encore être identifié par cette trace.
- Une réponse `listeRessources` vide reste indiscernable d'une classe réellement vide : elle est comptée comme lue. Le risque est documenté ; aucune déactivation n'est calculée si une autre classe échoue.
- L'interface n'a pas été cliquée dans un navigateur ; les tests de route couvrent le rendu et l'absence de diff, pas le rendu visuel.

**Prochaine action** : Steven ouvre PretGo → Annuaire et Pronote, clique sur « Recalculer le diff », puis transmet la ligne de journal de la classe 507 si elle existe encore. Si le diff s'affiche, il vérifie les ajouts/classes avant d'appliquer ; aucune désactivation ne doit être proposée pour une classe en échec.

---

## 2026-12-07 — Sauvegarde : snapshot SQLite dans le conteneur pour les bases WAL (GUI 2.3)

**Cause**
- Le service systemd tourne sous `steven`, alors que les bases et leurs fichiers `-wal`/`-shm` appartiennent à l'utilisateur `app` du conteneur. Une lecture hôte en `mode=ro` doit tout de même créer le `-shm` dans le dossier de la base : SQLite répond `attempt to write a readonly database` et le backup échoue.
- Le secours conteneur existant archivait tout le volume via `/tmp` ; il ne produisait pas un snapshot SQLite ciblé et laissait le cas WAL dépendre du bon vouloir du conteneur.

**Corrigé**
- Chaque base SQLite est d'abord copiée par l'API `backup` côté hôte. Si l'ouverture WAL échoue, un script `docker exec --user app` prend le snapshot dans le conteneur, sur un fichier temporaire du volume, vérifie `integrity_check`, puis le renvoie en streaming vers le staging hôte.
- Le fichier récupéré est remis en journal `DELETE` et ses compagnons `-wal`/`-shm` sont retirés : l'archive contient une base autonome, jamais un fichier WAL orphelin.
- Aucune copie brute ne peut valider un snapshot : `OperationalError` ne retombe jamais sur `shutil.copy2`; une copie brute éventuelle est marquée et force `status=failed`. Une erreur de conteneur est remontée avec la base, le conteneur, le dossier et l'action `Status`/`Redémarrer`.
- Le bilan `verify` reste la référence : chaque base du snapshot est relue et passée à `PRAGMA integrity_check`.
- La rotation ne repart qu'après un snapshot valide ; les snapshots invalides existants ne sont pas supprimés par une série d'échecs.
- « Logs » avec « Timer » : le GUI refuse le nom avant d'appeler le helper, liste les applications valides et renvoie vers « Journaux récents » → onglet « Timers ». Le helper sort en code 2 avec le même message, plus de traceback pour un nom inconnu.

**Versions**
- GUI FabSuite 2.2 → 2.3 ; cache du lanceur 4 → 5 ; `HELPER_VERSION` → `2026-12-07-backup-wal-conteneur-v25`. Aucune des cinq applications ne change de version. Release GUI 2.3 : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabsuite-gui-v2.3

**Vérifié**
- `test_suite_backup` : 145 OK ; `test_ssh_gui_backup` : 166 OK ; `test_launcher_cache_modules` : 9 OK (1 skip `pwsh`) ; racine : 547 OK (5 skips).
- Cas WAL : base 0600 illisible par l'hôte, snapshot conteneur, écriture récente `wal-recent` retrouvée dans l'archive restaurée, `verify` ok, aucun `-wal`/`-shm` dans l'archive. Même contrôle pour la voie archive complète conteneur (`wal-archive-conteneur`).
- Échec conteneur : aucun `snapshot.ok`, aucune archive, message avec base, conteneur, dossier et « aucune copie brute ».
- Rotation : après un snapshot valide, 2 anciens supprimés et 7 conservés malgré les snapshots invalides.
- Logs « Timer » : code 2, liste des applications valides, renvoi vers l'onglet « Timers », pas de traceback ; le GUI valide aussi la casse et propose « Status »/« Redémarrer » pour une erreur SQLite conteneur.

**Non vérifié**
- Aucun vrai serveur Ubuntu : `docker exec`, les uid réels des fichiers et le WAL sous une écriture concurrente restent à valider sur la machine de Steven.

**Prochaine action** : Steven relance le lanceur (cache 5), clique sur « 💾 Sauvegarder », puis transmet la ligne `[backup]` affichée. Le prochain échec éventuel doit être traité à partir de ce message, sans le deviner.

---

## 2026-12-07 — Sauvegarde GUI : réparer le helper sans commande manuelle (GUI 2.2)

**Cause**
- `_installer_local_files` n'envoyait pas `suite_backup.py` ; le bouton « ↑ Upload fichiers » ne pouvait donc pas réparer le module absent. Le lanceur PowerShell ne le téléchargeait pas non plus dans son cache.
- `_require_helper_files` exigeait le module uniquement dans `SCRIPT_DIR`, alors que le helper le résout d'abord dans `INSTALL_DIR` : le GUI refusait une sauvegarde que le timer savait déjà faire.
- Le diagnostic ne distinguait ni helper absent, ni helper non exécutable, ni module absent/illisible, ni dossier non inscriptible.

**Corrigé**
- Le paquet installateur contient `suite_backup.py` ; `run_fabsuite_ssh.ps1` le déclare dans `$requiredFiles` et passe le schéma de cache 3 → 4 pour forcer le téléchargement chez Steven.
- Chaque synchronisation du helper applique `chmod +x` puis vérifie le droit `x` ; `suite_backup.py` est envoyé s'il manque, ou réécrit s'il existe mais n'est pas lisible.
- `_ensure_remote_helper_ready` contrôle le helper exécutable et le module aux deux emplacements (`INSTALL_DIR`, puis `SCRIPT_DIR`), répare, puis refuse seulement si l'état reste bloqué.
- Le message nomme le fichier, le dossier et le droit manquant (`x`, `r` ou `w`), et propose une action réelle : « ↑ Upload fichiers », « Permissions » dans Dossiers pour un droit manquant, ou « Mettre à jour » pour réinstaller le monorepo.
- Un échec d'écriture SFTP (droit, disque plein) n'est plus présenté comme une coupure SSH.

**Versions**
- GUI FabSuite 2.1 → 2.2 ; cache du lanceur schéma 3 → 4. Aucune des cinq applications ne change de comportement : pas de nouvelle version d'application. Release GUI 2.2 : https://github.com/fablabloritz-coder/Fablab-Suite/releases/tag/fabsuite-gui-v2.2

**Vérifié**
- 539 tests racine OK (5 skips), dont 13 nouveaux tests de réparation : module absent renvoyé, helper non exécutable corrigé, module dans `INSTALL_DIR` seul accepté, helper sain non réécrit, upload qui refuse de dire « prêt » si le module reste absent, refus d'écriture SFTP non confondu avec une coupure, messages avec chemins et droits `x`/`r`/`w`.
- `test_ssh_gui_backup` : 163 OK, dont une sauvegarde réelle par le vrai helper avec le module uniquement dans `INSTALL_DIR`.
- Lanceur : 9 tests OK (1 skip `pwsh` absent), dont `suite_backup.py` obligatoire et schéma 4.
- Apps : FabHome 276, PretGo 327, Fabtrack 143, FabBoard 241, FabInventory 46 modules. `ruff`, `bash -n` et `git diff --check` OK.

**Non vérifié**
- Aucun serveur Ubuntu ni poste Windows réels : le `chmod`, le SFTP et les droits sont testés sur un système de fichiers local, pas via Paramiko contre la machine de Steven.
- Le prochain `[backup] ECHEC:` du job reste une cause séparée (snapshots invalides depuis le 29/11) ; il n'a pas été deviné ni corrigé ici.

**Prochaine action** : Steven ouvre le GUI, clique sur « ↑ Upload fichiers », relance la sauvegarde, puis transmet la ligne `[backup] ECHEC:` affichée pour traiter la cause du job.

---

## 2026-12-07 — Flou par défaut du lanceur FabHome à 3 px (FabHome 1.37.0)

**Livré**
- Les cartes d'outils du lanceur FabHome utilisent `models.SUITE_BLUR_DEFAULT` (3 px) quand aucun flou n'est enregistré, au lieu d'un 0 codé en dur. Fond photo, voile et teinte inchangés.
- Migration de schéma 2026120702 : les profils dont le flou n'a jamais été réglé (`NULL` ou `0`, l'ancien défaut) passent une seule fois à 3 px ; les valeurs 1 à 10 px sont conservées et la migration n'est pas rejouée, donc un 0 choisi ensuite reste un choix explicite.
- Le curseur et l'aperçu de /outils lisent la même valeur ; le repli CSS `3px` est supprimé et le lanceur historique reçoit la constante depuis le contexte.

**Versions**
- FabHome 1.36.0 → 1.37.0.

**Vérifié**
- 270 tests FabHome OK, dont défaut 3 px sur un profil neuf, valeur personnalisée préservée, migration idempotente et 0 explicite après migration conservé.
- Captures Playwright avant/après en clair et sombre : `artifacts/blur-2026-12-07/lanceur-{avant,apres}-{light,dark}.png`.

**Non vérifié**
- Aucune base de production de Steven : la migration est testée sur des bases reconstruites.
- Les valeurs intermédiaires 1 à 10 ne sont pas toutes testées une à une ; le chemin 4 est couvert et la condition SQL ne touche que `NULL`/`0`.

**Prochaine action** : après connexion SSH, mettre FabHome à jour puis vérifier sur /outils que le curseur affiche 3 px et qu'un réglage personnalisé reste intact.

---

## 2026-12-07 — Centre de contrôle : aucun blocage sans cause ni action (GUI FabSuite 2.1)

**Livré**
- Nouvelle carte « Santé de la suite » dans le GUI FabSuite : une ligne par contrôle, état `OK` / `Attention` / `Bloqué` / `Information`, avec la cause en clair, l'action exacte et un bouton qui l'exécute côté serveur.
- Cas couverts : sauvegarde invalide ou snapshot échoué (boutons « Relancer la sauvegarde » et « Mettre à jour sans sauvegarde vérifiée », dérogation explicite jamais par défaut), conteneur arrêté ou `unhealthy` (nommé, bouton « Relancer »), configuration OIDC ou sources FabHome manquantes (variable et fichier nommés, formulaire d'écriture dans `fabsuite-ubuntu.env`), droits Pronote insuffisants (droit et administrateur nommés, jamais un 403 muet), timers absents ou désactivés, aucun canal d'alerte (webhook/e-mail), icônes absentes signalées comme information.
- Les boutons réutilisent les garde-fous existants : confirmation avant dérogation, `docker restart`/`start` limité aux conteneurs FabSuite, timers installés par le helper, copie horodatée du fichier d'environnement avant écriture.
- Messages CLI `update` enrichis : `CAUSE`, `ACTION` (GUI puis équivalent CLI), dérogation nommée ; le marqueur `ERREUR BLOQUANTE` est conservé.
- `fabsuite_health.py` : construction pure du journal, testable sans serveur.
- Écriture de `fabsuite-ubuntu.env` par le GUI protégée par des quotes simples échappées (le helper `source` ce fichier) : une valeur hostile reste une valeur, testée en sourçant réellement le fichier.
- « Réenregistrer les sources » est une vraie action du helper (`register-apps`, mode strict) : FabHome injoignable ou POST en échec renvoie un code non nul, jamais un faux succès. FabHome n'est pas compté comme sa propre source (quatre applications attendues).
- Droits Pronote détectés sur les lignes réellement journalisées (`Annuaire Pronote : lecture des classes/élèves refusée`) sur 24 h, pas sur un 403 générique.

**Versions**
- GUI FabSuite 2.0 → 2.1. Aucune des cinq applications ne change de comportement : pas de nouvelle version d'application ni de release.

**Vérifié**
- 38 tests dédiés (`tests/test_health_center.py` + pilote `tests/js/health_check.js`) : chaque blocage vérifie la cause, l'action et le bouton ; l'état sain affiche `OK`. Le pilote JS consomme une sortie réelle de `build_health_report`.
- Captures Playwright des états OK, Attention et Bloqué.

**Non vérifié**
- Le GUI n'a qu'un thème clair : pas de capture sombre sans refonte visuelle, volontairement exclue.
- Aucun serveur réel de Steven : les états viennent de jeux de données représentatifs, pas de sa production.

**Prochaine action** : ouvrir « Santé de la suite » sur le serveur après connexion SSH et traiter les lignes bloquées affichées.

---

## 2026-12-07 — Ménage des notifications : CalDAV et Raise3D retirés

**Retiré**
- FabBoard : type de source `nextcloud_caldav`, récupération et parsing iCal dans `sync_worker.py`, widget `calendrier` (définition, template, CSS, JS), entrées de l'écran des sources, dépendance `caldav`, documentation. Le worker ne récupère plus aucun calendrier.
- FabHome : route `/api/calendar/events`, réglages `caldav_*`, widget `calendar`, JS/CSS/template et dépendances `caldav` + `icalendar`.
- Fabtrack : `raise3d.py`, route `/api/raise3d/status`, widget et capability `x-raise3d`, alertes réseau « Authentification échouée ». Les machines Raise3D restent dans l'inventaire.

**Migration des données**
- FabBoard `migrate_db()` : supprime la source `nextcloud_caldav` (« Calendrier Fablab »), son cache et ses événements, puis le widget `calendrier` et les paramètres associés. Le reste de `sources`, des widgets et des placements n'est pas touché ; migration idempotente, schéma `2026120701`.
- FabHome `init_db()` : supprime les clés `caldav_url`/`caldav_username`/`caldav_password` et les widgets `calendar` (y compris les placements `group_widgets`), sans toucher aux autres clés ni aux autres widgets ; schéma `2026120701`.
- Les alertes n'étant pas persistées (FabHome agrège en direct), la suppression des générateurs suffit : après redémarrage, les 3 alertes Raise3D et l'alerte CalDAV disparaissent, les prêts en retard et les missions restent.

**Enquête e-mail PretGo #97**
- `envoyer_rappels_alertes_email` sort avant toute journalisation si l'hôte ou l'expéditeur manque, et `server.login` est hors du `try` par message : une ligne `failed` prouve donc connexion et authentification réussies, et un refus au `send_message` (adresse destinataire ou règle du serveur du lycée).
- L'erreur est visible pour l'utilisateur : alerte du panneau (max 5 prêts, groupée par prêt) et `error_message` en info-bulle dans Admin → Historique des rappels. Elle ne boucle pas : le compteur de tentatives et le cooldown s'appliquent ; elle reste affichée tant que le journal contient une ligne `failed`.
- Aucun serveur de messagerie n'a été configuré.

**Versions**
- FabBoard 3.17.0, Fabtrack 2.21.0, FabHome 1.36.0 : `APP_VERSION`, notes de version et changelogs ; historique complet conservé.

**Vérifié**
- FabBoard 221 OK, Fabtrack 141 OK, FabHome 268 OK, racine 462 OK (hors contrôle de tags, normal avant tag), `ruff` et `compileall` OK.
- Captures avant/après : écran des sources FabBoard (3 → 2 sources) et panneau de notifications FabHome (7 → 3 alertes), mêmes largeurs.

**Non vérifié**
- Aucun accès à la base ni aux journaux du serveur de Steven : le message SMTP exact du prêt #97 reste à lire dans `rappels_email_log.error_message`.
- Le rendu des slides FabBoard sur la TV réelle n'a pas été revu après le retrait du widget calendrier.

**Prochaine action** : lire `error_message` du prêt #97 en production, puis décider d'une correction côté serveur de messagerie.

---

## 2026-12-07 — Sauvegarde : relire les fichiers app:app 0600 via le conteneur

**Cause**
- La régression vient de `b5cdf4d` (« unifier l'authentification », 29 nov.) : `fabsuite_core/auth.py` écrit `admin_auth.json` en `0600`. Le durcissement `d1023c8` n'est pas la cause ; il a seulement changé le propriétaire des fichiers de `root` à `app`, sans les rendre lisibles par l'opérateur.
- `suite_backup.py`, lancé par `administrateur`, ne pouvait donc plus archiver `admin_auth.json` et les fichiers créés par les conteneurs ; les quatre erreurs rendaient le snapshot invalide.

**Fonctionnel**
- Les sources du snapshot portent maintenant leur conteneur et le chemin monté (`fabhome:/app/data`, etc.). Si la lecture hôte est refusée (`PermissionError`), `suite_backup.py` relit la source via `docker exec --user app`, avec l'API SQLite backup pour le WAL, sans élargir les permissions de l'hôte.
- Le helper `fabsuite-ubuntu.sh` transmet cette information pour les neuf volumes ; `HELPER_VERSION` passe à `2026-12-07-backup-lecture-conteneur-v24`.
- Une mise à jour sans snapshot valide s'arrête désormais (code 2), même en non interactif. Dérogations explicites : confirmation interactive, `FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1` ou `FABSUITE_UPDATE_SKIP_BACKUP=1`.
- `report` affiche `sauvegardes cassees depuis: <date>` ou `aucune`. La date vient du premier snapshot invalide postérieur au dernier valide, ou d'un marqueur `backup-failed` plus récent que ce dernier valide ; dans ce cas le statut passe à `ATTENTION`. Un dossier d'icônes FabHome vide est annoncé en `INFO` comme normal, plus comme un avertissement ambigu.
- Les commandes Docker de contrôle et d'archive ont une limite de temps (60 s / 1 h) : un démon bloqué produit un snapshot invalide, pas un timer bloqué. Une base SQLite illisible déclenche aussi le secours ou une erreur claire, sans exception non rattrapée. Un conteneur arrêté est une panne, jamais une source absente.
- Tout échec de `run_suite_backup` (précheck, module absent, snapshot invalide) pose ou met à jour `backup-failed`; un succès le retire. `report` ne peut donc plus afficher `ok` après un échec sans manifeste.

**Vérifié**
- `tests/test_suite_backup.py` : 140 OK, dont 12 tests de permissions (fichiers 0000, base SQLite 0000 avec et sans conteneur, source fichier unique 0000, sous-dossier 0000, chemin hôte absent mais visible dans le conteneur, conteneur arrêté, secours conteneur simulé et ses arguments exacts `--user app -i`, échec explicite du secours, icônes vides ou chemin faux, délai Docker dépassé) et les cas d'update/report, dont un échec récent après un snapshot valide et un dossier sans snapshot.
- `tests/test_ssh_gui_backup.py` : 150 OK. `ruff` et `git diff --check` OK.
- `shellcheck` n'est pas installé dans cet environnement ; `bash -n fabsuite-ubuntu.sh` passe.

**Non vérifié**
- Pas de moteur Docker ici : le vrai `docker exec` vers les conteneurs, la lecture d'un `admin_auth.json` app:app sur le serveur et le snapshot complet des cinq applications n'ont pas été exécutés. Le test simule le conteneur et le cas 0000 côté hôte.

**Prochaine action** : sur le serveur, lancer `./fabsuite-ubuntu.sh backup`, puis `verify --snapshot` et `report` pour confirmer un `snapshot.ok` réel.

---

## 2026-12-07 — Docker : SSO FabDesk transmis par application

**Fonctionnel**
- Les composes racine et par application transmettent désormais les six `FABSUITE_OIDC_*` aux services FabHome, Fabtrack, PretGo et FabBoard. Les valeurs communes sont `FABSUITE_OIDC_ENABLED`, `FABSUITE_OIDC_ISSUER`, `FABSUITE_OIDC_CLIENT_SECRET` et `FABSUITE_OIDC_ADMIN_GROUP` ; chaque application fournit sa paire `FABHOME_OIDC_CLIENT_ID` / `FABHOME_OIDC_REDIRECT_URL`, idem `FABTRACK_*`, `PRETGO_*` et `FABBOARD_*`, transmise au conteneur sous les noms lus par le code. Vide ou `0` conserve la connexion locale. FabInventory n'est pas concerné.
- `.env.example`, les quatre `.env.example` d'application et `fabsuite-ubuntu.env.example` documentent les mêmes noms avec des exemples anonymisés ; aucune valeur réelle ni domaine interne.
- Aucune version d'application ni de suite n'est incrémentée : changement de plomberie compose uniquement, comme le durcissement des conteneurs `d1023c8` qui n'avait pas modifié `APP_VERSION`.

**Vérifié**
- Test étendu dans `tests/test_pretgo_token.py` : les quatre services du compose racine et les quatre composes d'application reçoivent les six clés, avec les bonnes surcharges et des défauts vides ; FabInventory n'en reçoit aucune. Les exemples `.env` sont aussi contrôlés.
- Rendu statique des composes (PyYAML + interpolation `${VAR:-}`) : sans variable, les six valeurs sont vides pour les huit services ; avec l'exemple anonymisé, chaque service reçoit son propre `CLIENT_ID` et sa propre `REDIRECT_URL`.
- Tests racine 450 OK, ruff OK.

**Non vérifié**
- Docker n'est pas installé dans cet environnement : `docker compose config` n'a pas pu être exécuté. Le rendu statique et le test de structure remplacent cette preuve, sans valider le moteur Compose lui-même.

**Prochaine action** : lancer `docker compose --env-file .env config` sur un poste avec Docker, puis vérifier qu'un compte du groupe admin ouvre bien la session FabHome.

---

## 2026-12-07 — Maintenance documentaire : notes FabHome, variables OIDC et pistes vérifiées

**Fonctionnel**
- Aucun changement de comportement. Documentation seule : notes de release FabHome 1.7.1 à 1.9.1 reconstituées, variables `FABSUITE_OIDC_*` documentées, et statuts des documents `PISTES_FABBOARD_PRETGO.md` et `CONTROL_CENTER_MVP.md` confrontés au code de `main`.

**Vérifié**
- Les huit notes reprennent le changelog FabHome de l'époque. Sept sont confirmées par leur commit ou leur merge de tag ; la 1.7.1 vient du seul changelog, son tag ayant été posé plus tard sur un commit de CI. `release_notes_gen --check` et `changelog_gen --check` sont verts, et les huit entrées pointent vers leur release.
- Les six variables OIDC lues par `fabsuite_core/oidc.py` sont documentées avec obligation, défaut et comportement en cas d'absence ; exemples anonymisés, aucun domaine interne ni secret.
- Chaque piste et chaque phase du Control Center a été relue sur `main` (`a6865fe`) avec une référence de code ; les pistes encore ouvertes restent listées.
- Tests racine et ruff verts.

**Non vérifié**
- Le tag `fabhome-v1.7.1` a été créé le 15 novembre 2026 sur un commit de CI, alors que la note est datée du 14 mai 2026 : la note 1.7.1 vient du changelog, pas du contenu du tag.
- Aucun test d'un parcours OIDC réel n'a été lancé ; cette session ne modifie que la documentation.

**Prochaine action** : ouvrir la PR de documentation, vérifier les liens et laisser les workflows existants confirmer l'absence de régression.

---

## 2026-12-07 — Lanceur FabHome : thème clair/sombre au choix

**Fonctionnel**
- FabHome 1.35.0 — le lanceur suivait un thème sombre enregistré par défaut (`settings.theme = 'dark'`), sans aucune lecture de `prefers-color-scheme`. Un bouton soleil/lune dans la barre haute bascule désormais clair ↔ sombre immédiatement, pour l'admin comme pour un utilisateur connecté, avec `aria-pressed` et libellé accessible. Le choix est enregistré par utilisateur et prend le pas sur le système ; sans choix, le thème suit le système. Une installation encore en sombre repasse une seule fois en Auto.

**Vérifié**
- Cause prouvée dans le code : `FabHome/models.py` initialisait `theme` à `dark` et `_theme()` dans `FabHome/routes/launcher.py` ne rendait clair que pour `light` ; le lanceur applique ce thème depuis `ef2db50` (1.25.0).
- Suite FabHome verte (261 tests), dont 9 tests dédiés : défaut auto, choix conservé après rechargement, aller-retour, non-admin autorisé, CSRF, migration unique, pages outils/raccourcis, admin, pilote DOM `aria-pressed`/icône. Racine verte à l'exception des deux contrôles de tag qui attendent `fabhome-v1.35.0` (exclus de la CI PR).
- Chromium réel, sans interception du POST : auto clair puis auto sombre, changement système à chaud, clic → sombre, rechargement → sombre, clic → clair, rechargement → clair, deux `PUT /api/theme` en 200. Échec simulé du PUT : retour au thème précédent, bouton réactivé, `aria-pressed` coherent.
- Captures Playwright 1440/390 en clair et sombre, avec et sans mise à jour, cloche ouverte et bascule avant/après ; bouton, bandeau, panneau et cartes relus.

**Non vérifié**
- Pas de test sur la base de production de Steven, ni de session admin réelle en capture 390 (le markup admin est couvert par un test Flask).

**Prochaine action** : sur le serveur, ouvrir le lanceur, cliquer le soleil/lune, recharger et vérifier que le choix tient ; puis tester la même bascule avec un compte non-admin.

---

## 2026-12-07 — Lanceur FabHome : mises à jour fiables et cloche utile

**Fonctionnel**
- FabHome 1.34.0 — le bandeau de mise à jour indique le nombre d'applications concernées et renvoie vers la page des releases, sans mélanger la version d'une app et le tag d'une autre. La clochette ouvre un panneau de notifications avec un état vide explicite et un compteur seulement quand il y a quelque chose à signaler. Un bouton « Vérifier » relit les manifestes puis force la comparaison GitHub sans attendre le cache de cinq minutes.

**Vérifié**
- Suite FabHome 252 tests verte, dont les nouveaux pilotes DOM (bandeau, cloche, vérification), le test de cache et le test CSRF réel (POST refusé en 403 sans jeton, accepté avec celui rendu par la page) ; contrat FabSuite et ruff verts.
- Causes confirmées : le bandeau prenait le tag de la première app et la version maximale d'une autre ; le faux positif venait des versions installées lues en base, jamais relues depuis le lanceur. Captures Playwright 1440/390 en clair et sombre pour zéro, une et deux mises à jour, plus la cloche ouverte vide.
- Interaction réelle dans Chromium, sans intercepter le POST : clic « Vérifier » = `POST /api/suite/apps/refresh` (200 après CSRF) puis `GET /api/suite/updates?refresh=1`, fin en « 1 app à mettre à jour » ; la cloche vide reçoit le focus et son panneau reste entièrement visible à 390 px.

**Non vérifié**
- Pas de test sur la base de production de Steven ; le cas « mise à jour par le GUI » a été reproduit avec des manifestes simulés, pas avec un vrai redémarrage de conteneurs.

**Prochaine action** : sur le serveur, après une mise à jour par le GUI, ouvrir le lanceur et cliquer « Vérifier » pour confirmer que le faux positif disparaît sans attendre cinq minutes.

---

## 2026-12-07 — Nuit de livraison (2/2) : sécurité, nettoyage et pages moins coûteuses

Série publiée de 00:32 à 02:06, une ligne par application et par version. Le détail de chaque
changement est dans la fenêtre « Nouveautés » de l'application.

**Fonctionnel**
- FabHome 1.33.1 — nettoyage : environ 560 lignes de style mortes retirées ; l'écran reste identique au pixel.
- FabHome 1.33.2 — sécurité : une erreur interne ne montre plus son détail technique au navigateur.
- FabHome 1.33.3 — performance : le lanceur lit une seule fois la liste des applications, et le tableau de bord les interroge en parallèle (1 204 ms → 305 ms mesurés avec cinq applications lentes).
- Fabtrack 2.20.1 — sécurité : une image envoyée est reconnue par son contenu, plus seulement par son extension.
- Fabtrack 2.20.2 — nettoyage : huit scripts de test manuels retirés, le dossier `tests/` fait foi.
- PretGo 1.26.1 — sécurité : images vérifiées par leur contenu ; une panne de mail ou d'imprimante ne détaille plus l'erreur.
- PretGo 1.26.2 — nettoyage : sept scripts de diagnostic à la racine retirés.
- PretGo 1.26.3 — performance : la page Personnes compte les catégories en une requête (21 → 11 requêtes) et lit ses réglages une seule fois.
- FabBoard 3.16.1 — sécurité : un GIF distant ne peut plus viser le réseau local, et la réponse est bornée en taille.
- FabBoard 3.16.2 — nettoyage : styles jamais appliqués retirés, affichage inchangé.
- FabInventory 2.12.1 — nettoyage : script `add_phase3_csv.py` (déjà appliqué) et classe de couleur inutilisée retirés.
- FabInventory 2.12.2 — performance : catalogue et professeurs comptent les demandes en une requête groupée (615 → 9 requêtes mesurées) ; la migration 16 ajoute les index de la table `demandes`.

**Vérifié**
- Suites vertes : FabHome 237, PretGo 253, Fabtrack 142, FabBoard 205, FabInventory 312, racine 443 ; contrat FabSuite et les neuf checks CI verts avant fusion.
- Mesures sur jeu de données contrôlé, de 200 à 50 000 lignes ; captures 1440 clair/sombre du lanceur et des pages touchées : aucun déplacement, seuls les textes de version diffèrent.

**Non vérifié**
- Aucun test de charge sur les données de production ; la migration 16 n'a tourné que sur une copie de test.

**Prochaine action** : vérifier sur le serveur que la migration 16 est passée et que les compteurs de `/admin/logiciels` restent justes.

---

## 2026-12-06 — Nuit de livraison (1/2) : FabHome refait son lanceur, les apps préparent FabDesk

Série publiée de 17:35 à 23:46, une ligne par application et par version. FabHome garde une entrée
détaillée par version plus bas dans ce journal ; celle-ci résume la série.

**Fonctionnel**
- FabHome 1.24.1 — correction du titre de la release 1.24.0, sans changement.
- FabHome 1.25.0 — réglages allégés : le menu ne garde que le thème et l'export/import, le lanceur suit le thème clair ou sombre, la bibliothèque d'icônes rejoint les raccourcis.
- FabHome 1.25.1 — boutons de la suite et connexion administrateur dans le lanceur.
- FabHome 1.26.0 — une couleur par raccourci.
- FabHome 1.27.0/1.27.1 — les tuiles d'outils redeviennent des cartes photo, avec un écran `/outils` pour la photo, le flou, le vignettage et le voile.
- FabHome 1.28.0 — cartes d'outils plein cadre et pastilles d'état réelles (« En ligne », « À jour »), aucune pastille pour une application injoignable.
- FabHome 1.28.1 — les réglages de fond s'appliquent vraiment.
- FabHome 1.29.0 — les cartes d'origine reviennent, avec un voile visible et un vignettage.
- FabHome 1.30.0 — la teinte choisie pour un raccourci arrive à l'écran.
- FabHome 1.31.0 — mode édition du lanceur pour l'administrateur, avec accès à `/outils` et `/raccourcis`.
- FabHome 1.32.0 — groupes de raccourcis sous les applications, avec la zone des quatre apps collante.
- FabHome 1.33.0 — le badge « Mise à jour » devient une pastille ambre visible, sans mouvement imposé.
- Fabtrack 2.19.1 — le socle de connexion FabDesk est embarqué, inactif par défaut.
- Fabtrack 2.20.0 — bouton « Se connecter avec FabDesk » optionnel, sinon connexion locale inchangée.
- PretGo 1.26.0 — même connexion FabDesk optionnelle.
- FabBoard 3.15.2 — socle FabDesk embarqué, inactif.
- FabBoard 3.16.0 — connexion FabDesk optionnelle.
- FabInventory 2.12.0 — réinitialisation du compte admin en ligne de commande et révocation des sessions déjà ouvertes.

**Vérifié**
- Chaque version a son tag et sa release GitHub, son entrée de notes et sa ligne de changelog ; les neuf checks CI ont accompagné les PR de la série.

**Non vérifié**
- La connexion FabDesk réelle : le bouton et le flux sont testés avec un fournisseur simulé, pas avec le Keycloak de production.

**Prochaine action** : brancher le vrai Keycloak FabDesk quand les clients par application seront prêts.

---

## 2026-12-06 — FabBoard : tests déterministes sur l'échéance du bandeau

**Fonctionnel**
- Aucun changement de comportement : une échéance du jour affiche toujours
  « Jusqu'à HH:MM », une échéance à un autre jour « Jusqu'au JJ/MM à HH:MM ».
- Les tests du bandeau fixent maintenant l'horloge au lieu d'utiliser
  `datetime.now()` ; ils couvrent le matin, le soir avec passage au lendemain
  et le passage de minuit.
- Les tests voisins de planning, de widgets Fabtrack et de widgets PretGo ne
  dépendent plus de la date réelle du runner : horloge ou date figées.

**Vérifié**
- FabBoard 197 tests, racine 443, ruff et `git diff --check`.
- Le cas « 23 h + 2 h » reproduit exactement l'ancien échec et attend désormais
  `Jusqu'au 07/12 à 01:16`.

**Non vérifié**
- Le fuseau du serveur réel : l'API travaille en datetime local naïf, sans
  conversion ; les tests figent cette horloge locale.

**Prochaine action** : merger la correction de tests, sans bump de version.

---

## 2026-12-06 — FabHome 1.33.0 : un signal de mise à jour qui se voit

**Fonctionnel**
- Le badge « Mise à jour » d'une carte d'outil devient une pastille ambre pleine
  avec flèche `↑`, texte sombre et libellé explicite. Il n'apparaît que sur une
  carte en ligne dont l'application annonce une version plus récente ; la
  pastille verte « À jour » reste discrète et une carte hors ligne n'affiche
  aucun badge. En fenêtre courte, quand les pastilles sont masquées pour tenir
  en 2 × 2, la carte à mettre à jour garde un liseré ambre.
- Le badge global de la barre haute reprend la même famille ambre, en pill
  contour, pour que les deux signaux se répondent sans se confondre.
- Un anneau lumineux lent de 2,8 s attire l'œil sur la carte à mettre à jour ;
  il est supprimé sous `prefers-reduced-motion: reduce`, sans clignotement ni
  mouvement obligatoire.

**Vérifié**
- Contrastes calculés : badge ambre 11,13:1, badge d'en-tête clair 8,15:1 et
  sombre 10,68:1.
- Tests FabHome 230 et racine 443 ; test du rendu des trois états (mise à jour,
  à jour, hors ligne) avec un pilote DOM Node.
- Captures Playwright clair/sombre, 1440 et 390, avec Fabtrack en mise à jour à
  côté de cartes à jour, et gros plans du badge.
- Fenêtre courte 390 × 320 : les pastilles sont masquées, la carte Fabtrack
  garde un liseré ambre et aucun élément ne déborde.

**Non vérifié**
- L'installation et le navigateur réels de Steven : les captures utilisent la
  base de test, Chromium et une réponse `/api/suite/updates` simulée pour
  montrer une mise à jour disponible. Les autres navigateurs ne sont pas
  testés.

---

## 2026-12-06 — FabHome 1.32.0 : des groupes de raccourcis sous les apps

**Fonctionnel**
- Le bloc « Mes raccourcis » devient un groupe parmi d'autres. `/raccourcis`
  gère la création, le renommage, l'ordre, la visibilité et la suppression des
  groupes, ainsi que le rattachement de chaque raccourci. Les tuiles gardent
  le rendu validé de 1.29.0 à 1.31.0.
- La migration crée `shortcut_groups` et rattache au groupe par défaut
  « Mes raccourcis » tous les raccourcis existants. Un groupe vide ou masqué
  n'apparaît pas sur `/`. Supprimer un groupe non par défaut réaffecte ses
  raccourcis au groupe par défaut, sans perte.
- La zone des quatre apps FabSuite est collante en haut : elle reste visible
  pendant le défilement des groupes, à 1440 comme à 390 px. Le rendu et les
  réglages de fond des cartes d'outils ne changent pas.
- L'export/import conserve les groupes, leur ordre, leur visibilité et le
  rattachement des raccourcis.

**Vérifié**
- Tests FabHome 227, racine 443, ruff, syntaxe JavaScript, `git diff --check`,
  changelog et notes à jour.
- Création réelle de trois groupes et de plusieurs raccourcis dans Chromium ;
  le groupe masqué et le groupe vide restent absents du lanceur.
- Captures Playwright clair/sombre, 1440 et 390, avec plusieurs groupes, et
  captures après défilement vers le bas montrant les quatre apps toujours
  visibles ; `/raccourcis` capturé avec la gestion des groupes.
- Fenêtre courte 390 × 320 : les apps passent en 2 × 2 compact, la zone reste
  collante et les quatre restent visibles ; aucun débordement horizontal.

**Non vérifié**
- La base et le navigateur de l'installation réelle de Steven : les captures
  utilisent la base de test et Chromium. Les autres navigateurs ne sont pas
  testés.

---

## 2026-12-06 — FabHome 1.31.0 : le lanceur passe en mode édition

**Fonctionnel**
- Un bouton « Mode édition » dans la barre haute, visible uniquement pour
  l'admin, bascule `/` sur `?edition=1`. À l'état actif il devient « Terminer
  l'édition » et un second clic revient au lanceur normal.
- Un bandeau « Mode édition » rappelle l'état et ouvre les écrans existants
  `/outils` (cartes et arrière-plans) et `/raccourcis`. Les cartes, les
  raccourcis et leurs liens restent inchangés et cliquables.
- Le mode est un état d'URL, sans session : un visiteur ne voit ni bouton ni
  bandeau, et le mode se perd en quittant `/`. Aucune nouvelle fonctionnalité
  de modification n'est ajoutée.
- Le bouton reprend les classes `.btn` de la suite : contour au repos, plein à
  l'état actif. Sur téléphone, le libellé reste visible, l'en-tête se replie
  sans débordement et un libellé court apparaît sous 360 px.

**Vérifié**
- Tests FabHome 220, racine 443, ruff, syntaxe JavaScript, `git diff --check`.
- Bascule réelle dans Chromium : `/` → `?edition=1` → `/?`, `aria-pressed`,
  bandeau et liens ; visiteur anonyme sans bouton ni bandeau, y compris avec
  `?edition=1`.
- Captures Playwright clair/sombre à 1440 et 390, mode normal et édition, plus
  gros plan du bouton et capture non-admin. Vérification 320 et 768 sans
  débordement ; la date est masquée sous 860 px pour éviter sa coupure.

**Non vérifié**
- La base et le navigateur de l'installation réelle de Steven ; les captures
  utilisent la base de test. Le mode ne persiste pas à travers `/outils` ou
  `/raccourcis`, ce qui est le choix d'état d'URL assumé.

---

## 2026-12-06 — FabHome 1.30.0 : la teinte des raccourcis arrive à l'écran

**Fonctionnel**
- La pastille des raccourcis colorés ne dépend plus de `color-mix()` : la route
  calcule une teinte `rgba()` et une icône sombre éclaircie à partir de chaque
  couleur, puis les transmet en variables CSS sur la tuile. Le rendu ne dépend
  donc plus du support navigateur de `color-mix()`.
- La teinte passe de 12 % à 20 % en clair et de 20 % à 32 % en sombre. La tuile
  reste blanche ou sombre, la pastille seule est teintée et l'icône garde sa
  couleur pleine en clair.
- `/raccourcis` applique les mêmes variables à son aperçu dès le choix de la
  couleur. Un raccourci sans couleur conserve le rendu précédent, sans pastille.

**Vérifié**
- Enregistrement réel depuis `/raccourcis` puis lecture SQLite de
  `shortcuts.color` ; HTML coloré avec `lz-sc-*` et pastille, HTML sans couleur
  sans style ni pastille.
- Tests FabHome 217, racine 443, ruff, syntaxe JavaScript, `git diff --check`.
- Captures Playwright en clair et sombre à 1440 et 390, avec Pronote bleu,
  GitHub orange et un raccourci sans couleur ; gros plan des pastilles et
  capture de `/raccourcis` avec la couleur bleue sélectionnée et l'aperçu.
- La teinte calculée est `rgba(47, 95, 224, 0.2)` en clair et
  `rgba(47, 95, 224, 0.32)` en sombre pour le bleu ; l'aperçu passe au cyan
  sans rechargement.

**Non vérifié**
- Le navigateur exact de l'installation de Steven ; le correctif supprime la
  dépendance à `color-mix()` et les captures utilisent la base de test.

---

## 2026-12-06 — FabHome 1.29.0 : les cartes d'origine et un voile visible

**Fonctionnel**
- Les quatre cartes reprennent le markup et le CSS de `fabhome-v1.24.1` : photo
  en bandeau, icône en haut à gauche, pastilles EN LIGNE / À JOUR, titre,
  description, version, Paramètres et Ouvrir, texte sous la photo sur le fond
  de carte. La disposition compacte historique est conservée sous 768 px.
- Le voile est un vrai calque de couleur `multiply` sur la photo. Son opacité
  suit le curseur de voile, avec un minimum de 25 % dès qu'il est non nul ; à
  zéro, aucun voile n'est dessiné. Le vignettage reste au-dessus.
- La couleur choisie dans /outils alimente le voile ; l'accent de l'app reste
  sur l'icône et Ouvrir. Les photos personnalisées restent plein cadre.
- `/outils` garde ses réglages, ses valeurs en base/appliquées et son aperçu,
  qui utilise désormais la carte d'origine.

**Vérifié**
- Tests FabHome 217, racine 443, ruff, syntaxe JavaScript, `git diff --check`.
- Captures Playwright en clair/sombre à 1440 et 390, voiles rouge et bleu sur
  photo réelle, comparaison avec les snapshots de `fabhome-v1.24.1`.
- `/outils` : aperçu de la carte d'origine, curseur de voile à 0 puis 10 %
  vérifié dans le navigateur (aucun voile, puis 25 % minimum).

**Non vérifié**
- Le rendu sur les photos et la base de production ; les captures utilisent la
  base de test et les visuels livrés.

---

## 2026-12-06 — FabHome 1.28.1 : les réglages de fond s'appliquent vraiment

**Fonctionnel**
- `create_suite_app()` conserve le flou, le vignettage et la couleur de fond lors
  d'une réinscription ; `update_suite_app_manifest()` ne peut plus écraser la
  couleur choisie, stockée dans `background_color`.
- La couleur de base teinte la photo et reste visible, avec le vignettage, sur
  une carte sans photo. Le flou est porté par un calque agrandi qui déborde de
  la carte, sans couture.
- Migration idempotente depuis `launchpad_blur` et `launchpad_vignette` vers les
  colonnes par application, et reprise de la couleur existante. Le voile déjà
  enregistré dans `background_opacity` est conservé.
- `/outils` affiche les valeurs en base et les valeurs appliquées ; l'aperçu et
  la carte de `/` partagent la macro `_tool_card.html`.

**Vérifié**
- Tests FabHome 216, racine 443 (hors contrôle de tag avant publication), ruff,
  syntaxe JavaScript de `launcher.js` et `tools.js`.
- Captures Playwright : cartes floues/teintées/vignettées en clair et sombre,
  carte sans photo avec couleur de base, `/outils` avec valeurs en base et
  appliquées.

**Non vérifié**
- Le rendu sur la base et les photos réelles de Steven ; les captures utilisent
  la base de test et les visuels livrés.

---

## 2026-12-06 — FabHome 1.28.0 : cartes d'outils plein cadre et états réels

**Fonctionnel**
- La photo des quatre cartes occupe toute la carte ; le texte repose sur le bas
  de l'image. Une vignette d'icône translucide est posée en haut à gauche, les
  pastilles d'état en haut à droite.
- « EN LIGNE » vient du statut `running` de la suite ; « À JOUR » n'apparaît
  qu'après `/api/suite/updates` et reste absent pour une app injoignable. Une
  app non vérifiée n'affiche aucune des deux pastilles.
- Le pied aligne la version, « Paramètres » sur FabBoard et « Ouvrir → » dans
  la couleur d'accent de chaque app. Grille 4/2/1 colonnes, ratio 3:2 sur
  ordinateur ; les réglages de `/outils` s'appliquent toujours à la photo.

**Vérifié**
- Tests FabHome 214, racine 443, ruff et syntaxe JavaScript de `launcher.js`.
- Smoke FabHome et régression visuelle du launchpad (0,00 / 0,72 / 0,05 % de
  pixels différents) verts.
- Captures Playwright : cartes clair/sombre en 1440 et 390, petit téléphone en
  360, app Fabtrack injoignable sans pastille, aperçu de `/outils`.

**Non vérifié**
- Les favicons réels des apps de production (les apps de test sont
  injoignables, la vignette retombe sur l'icône Bootstrap) et le rendu sur les
  données de production.

---

## 2026-12-06 — FabHome 1.27.0/1.27.1 : cartes photo des outils et réglages

**Fonctionnel**
- Les quatre tuiles d'outils redeviennent des cartes photo : image en couverture
  centrée, dégradé bas, titre, description, version et « Ouvrir → ». La grille
  4/2 colonnes, le bandeau et les raccourcis colorés de 1.26.0 ne changent pas.
- `/outils`, réservé à l'admin, règle par application la photo (bibliothèque,
  import ou URL), le flou 0-10, le vignettage 0-80, le voile 0-50 et la couleur
  de base, avec un aperçu de carte. Les onglets Widgets et Services restent
  fermés.
- `background_url`, `background_opacity` et `color` sont réutilisés tels quels ;
  `background_blur` et `background_vignette` arrivent en colonnes nullables avec
  migration douce. Une image introuvable laisse la tuile icône + titre.

**Vérifié**
- Tests FabHome 211, racine 443, smoke FabHome et régression visuelle FabHome
  (moins de 1 % de pixels différents).
- Captures Playwright : lanceur clair/sombre en 1440 et 390, photo absente,
  flou à 10 et écran `/outils` clair/sombre.

**Non vérifié**
- Le rendu sur l'installation réelle (photos et données de production) et le
  cas d'une URL d'image distante lente ou indisponible.

**Prochaine action**
- Steven ouvre `/outils`, ajuste les quatre cartes puis confirme le cadrage de
  PretGo sur son serveur.

---

## 2026-12-06 — FabHome 1.26.0 : une couleur par raccourci

**Fonctionnel**
- Colonne `color` nullable sur `shortcuts`, avec migration douce : les
  raccourcis existants restent sans couleur. Valeurs fermées : `bleu`, `vert`,
  `violet`, `orange`, `cyan` ou vide ; aucun hexadécimal libre.
- `/raccourcis` : rangée de pastilles rondes de 24 px (boutons radio avec
  intitulé lu par les lecteurs d'écran), anneau sur le choix, « Aucune
  couleur » et aperçu de tuile qui suit la couleur, le nom et l'icône.
- `/` : pastille carrée de 34 px teintée à 12 % en clair et 20 % en sombre,
  icône en couleur pleine (éclaircie en sombre), y compris pour une icône
  image. Sans couleur, la tuile garde exactement son rendu précédent. Les
  tuiles d'outils ne changent pas.

**Vérifications**
- FabHome : 202 tests OK (dont migration, export/import, validation, palette
  et icône image) ; racine : voir journal CI.
- Captures Playwright 1440×900 et 390×844, clair et sombre, avec raccourcis
  colorés et sans couleur, plus la palette et l'aperçu de `/raccourcis`.
- Notes et changelog 1.26.0 générés, `--check` des deux générateurs OK.

**Prochaine action**
Faire confirmer par Steven les teintes sur son serveur et l'ajout d'une
couleur à un raccourci existant.

## 2026-12-06 — FabHome 1.25.1 : boutons de la suite et connexion admin

**Fonctionnel**
- Feuille `static/css/suite-controls.css` partagée par le tableau de bord, le
  lanceur et `/raccourcis` : boutons en pilule (fond plein, rayon 10 px, texte
  13 px/500) et champs alignés, avec des tokens identiques en clair et en
  sombre. Les classes locales `.lz-btn` / `.lz-icon-btn` ne reviennent pas.
- Barre haute du lanceur : entrée discrète « Connexion » à droite de la cloche,
  remplacée une fois connecté par le nom de l'admin et « Déconnexion ». Le lien
  passe par `oidc_sso.login` quand le SSO est configuré, sinon par
  `fabsuite_admin.login` avec `next=/`.

**Vérifications**
- FabHome : 194 tests OK ; racine : voir journal CI ; captures Playwright
  1440×900 et 390×844 en clair et sombre, comparaison des boutons avec le
  tableau de bord et barre haute déconnectée/connectée.
- Notes et changelog 1.25.1 générés, `--check` des deux générateurs OK.

**Prochaine action**
Faire confirmer par Steven le rendu des boutons et la connexion depuis `/` sur
son serveur.

## 2026-12-06 — FabHome 1.25.0 : réglages allégés et lanceur clair/sombre

**Fonctionnel**
- Réglages du tableau de bord réduits à Apparence (thème Clair/Sombre) et
  Données (export/import JSON). Les onglets Widgets, Services et Icônes, le
  titre de la page, le mode d'accueil et l'intervalle de rafraîchissement
  disparaissent de l'interface ; les valeurs existantes restent en base, lues
  sans être modifiées.
- Bibliothèque d'icônes déplacée vers `/raccourcis` : icône du site, import,
  sélection et suppression, aperçu. Les raccourcis acceptent `bi-*`,
  `/uploads/icons/…` et une URL d'image, affichée en `<img>` sur le lanceur.
- Le lanceur `/` suit le thème enregistré (`data-bs-theme` + variables de
  `launcher.css`) : palette claire alignée sur la maquette, sombre équilibré.
  Les boutons restent ceux de la suite (Bootstrap `.btn`).

**Vérifications**
- FabHome : 190 tests OK ; racine : 443 tests OK ; smoke et régression
  visuelle e2e FabHome OK (références inchangées).
- Captures Playwright 1440×900 et 390×844 : dashboard en édition, Réglages
  (Apparence et Données), `/raccourcis` clair et sombre, lanceur clair/sombre.
- Notes et changelog 1.25.0 générés, `--check` des deux générateurs OK.

**Prochaine action**
Confirmer à la main le rendu du lanceur clair/sombre sur le serveur de Steven
et décider si les palettes masquées reviennent plus tard.

## 2026-12-06 — FabHome 1.24.0 : boutons de la suite et suivi des mises à jour

**Fonctionnel**
- Les boutons du lanceur et de `/raccourcis` reprennent ceux de la suite
  (Bootstrap `.btn`, mêmes classes que le tableau de bord) ; les styles de
  bouton locaux (`.lz-btn`, `.lz-icon-btn`, `.lz-link`) sont supprimés.
- Pastille « Mise à jour dispo · <version> » à gauche de la cloche, affichée
  seulement si une release est plus récente, masquée sinon. Elle lit
  `/api/suite/updates` (cache serveur existant), sans téléchargement.
- Pied de page : version de FabHome et des apps déjà annoncées (« — » pour les
  autres), heure de la dernière vérification des mises à jour. Une seule ligne
  compacte sur téléphone, avec noms abrégés.

**Vérifications**
- FabHome : 185 tests OK (3 nouveaux sur le pied de page et la pastille).
- Notes et changelog FabHome 1.24.0 ; `--check` des deux générateurs OK.
- Captures Playwright 1440×900 et 390×844 avec et sans pastille, écran des
  raccourcis ; rendu comparé à la maquette révision 3.

## 2026-12-06 — FabHome 1.23.0 : accueil lanceur

**Fonctionnel**
- `/` devient un lanceur : barre haute, accueil personnalisé, une seule alerte
  du jour, tuiles PretGo / Fabtrack / FabBoard / FabInventory et raccourcis,
  sur 1440 px comme sur 390 px.
- Bandeau « ce qui presse aujourd'hui » : lecture seule de
  `GET /api/fabsuite/tournee` avec jeton partagé, délai 1,5 s et cache 60 s.
  PretGo injoignable ou API non configurée : le bandeau disparaît, sans erreur.
- Raccourcis en base (table `shortcuts`, six valeurs de départ) et écran
  `/raccourcis` réservé à l'admin : ajout, renommage, URL, suppression, ordre.
- Le tableau de bord configurable (grille, widgets, profils) reste accessible
  sur `/tableau-de-bord` ; les redirections JS d'import et de profil y pointent.
- Compose racine et compose FabHome transmettent `PRETGO_URL`,
  `PRETGO_API_TOKEN` et les deux réglages `FABHOME_PRETGO_*`.

**Vérifications**
- FabHome : 182 tests OK (dont 20 nouveaux et le module lanceur complet).
- Racine hors release : 443 tests OK ; `ruff check FabHome` OK.
- Notes et changelog FabHome 1.23.0 ; `--check` des deux générateurs OK.
- Captures Playwright 1440×900 et 390×844 avec et sans bandeau, écran des
  raccourcis et accueil admin ; rendu comparé à la maquette.

**Prochaine action**
- Brancher le vrai Keycloak FabDesk (clients par app) et vérifier le bandeau
  contre un PretGo réel en production Docker.

---

## 2026-12-06 — PretGo 1.22.1 / FabBoard 3.15.1 : jeton partagé automatique

**Fonctionnel**
- `fabsuite-ubuntu.sh` génère `PRETGO_API_TOKEN` dans le `.env` serveur au
  premier `install`/`update` s'il est absent ou vide, puis le conserve.
- Le GUI local exécute `scripts/ensure_pretgo_token.py` avant `docker compose` ;
  le script est non bloquant et le compose racine transmet le même jeton à
  PretGo et FabBoard.
- Sans jeton, PretGo et FabBoard démarrent quand même : API inter-apps en 503,
  widgets PretGo indisponibles et avertissement explicite dans les journaux.
- Documentation de la génération automatique et de la rotation volontaire
  dans le README racine, INSTALL_UBUNTU.md et les README des deux apps.

**Vérifications**
- Racine (hors release) : 242 tests OK, 15 skips Windows (helpers POSIX).
- PretGo : 176 tests OK ; FabBoard : 175 tests OK ; contrat FabSuite : 16 OK.
- `bash -n`, `py_compile`, `changelog_gen --check` et `release_notes_gen --check` OK.
- Test manuel Git Bash du helper : génération puis conservation à l'identique.

**Prochaine action**
- Vérifier en production la rotation volontaire puis le redémarrage des deux
  conteneurs avec le même `.env`.

---

## 2026-12-05 — PretGo 1.17.0 : rappel de réservation J-1

**Fonctionnel**
- Une réservation confirmée dont le retrait est prévu demain reçoit un
  email la veille, avec un interrupteur et un template dédiés.
- L'envoi réutilise le SMTP, le rendu HTML, la signature et l'heure du
  scheduler existants, mais journalise dans `reservations_rappels_log` :
  un seul email par réservation, même si le scheduler repasse.
- Les réservations annulées, expirées, en demande, converties en prêt ou
  sans email valide sont ignorées. Les rappels de retard et leur compteur
  restent inchangés.
- Réglages Admin → « Rappel de réservation (J-1) » ; un échec SMTP est
  journalisé et n'est pas retenté (au plus un envoi par réservation).

**Vérifications**
- `cd PretGo && python -m unittest discover -s tests` : 130 tests OK,
  dont 11 nouveaux (`tests/test_rappel_reservation.py`).
- `python -m py_compile` et `ruff check` sur les fichiers modifiés : OK.
- Notes de version et changelog à jour.

**Prochaine action**
- FabBoard : widget « Prêts PretGo » conditionnel (piste 7).

---

## 2026-12-05 — FabBoard 3.14.0 : planning d'affichage par slide

**Fonctionnel**
- Chaque slide peut être limitée à certains jours et à une plage horaire,
  avec une priorité. Les plages qui passent minuit sont acceptées.
- Planning désactivé par défaut : une slide sans restriction continue à
  tourner normalement ; les slides planifiées hors plage sont sautées.
- Slide de repli obligatoire par écran dès qu'une slide est planifiée. Elle
  ne participe pas au cycle normal et n'apparaît que si aucune autre slide
  ne s'applique : l'écran ne reste jamais vide.
- Sélection côté serveur (`/api/display/slides`), donc le changement
  s'applique en fin de cycle sans rechargement de page.

**Vérifications**
- `cd FabBoard && python -m unittest discover -s tests` : 142 tests OK,
  dont 23 nouveaux (`tests/test_planning_slides.py`).
- `node --check` sur `slides.js`, `dashboard.js` et `parametres.js` : OK.
- `ruff check` sur les fichiers Python modifiés : OK ; notes et changelog à jour.

**Prochaine action**
- PretGo : rappel de réservation avant retrait (piste 6).

---

## 2026-12-05 — FabBoard 3.13.0 : bandeau d'état manuel

**Fonctionnel**
- Un bandeau fin et non bloquant affiche un message court au-dessus des
  slides, avec une échéance facultative. Il disparaît seul à l'échéance et
  le conteneur est décalé de sa hauteur : il ne recouvre jamais le contenu.
- Réglage dans Paramètres : activer, saisir le message (200 caractères) et
  fixer une date/heure de retrait. La pause et l'indisponibilité manuelle
  restent prioritaires et plein écran.
- L'échéance est évaluée côté serveur (`/api/display/status-banner`) et
  rafraîchie toutes les cinq secondes avec l'override : les deux écrans
  s'accordent même si leur horloge dérive.

**Vérifications**
- `cd FabBoard && python -m unittest discover -s tests` : 119 tests OK,
  dont 11 nouveaux (`tests/test_bandeau_etat.py`).
- `node --check` sur `dashboard.js` et `parametres.js` : OK.
- `release_notes_gen.py --check` et `changelog_gen.py --check` : OK.

**Prochaine action**
- Planning d'affichage par slide (piste 5), avec slide de repli obligatoire.

---

## 2026-12-05 — PretGo 1.16.0 : relance manuelle d'un rappel

**Fonctionnel**
- La page Rappel Mail ajoute « Relancer » sur chaque destinataire éligible :
  l'envoi part immédiatement, sans attendre le scheduler.
- La relance réutilise la même sélection (retard ou retour < 24 h) et les
  mêmes garde-fous : email valide, cooldown, plafond de tentatives et journal.
  Un envoi réussi est tracé dans le journal d'audit (`RAPPEL_MANUEL`).
- Les refus sont explicites : hors fenêtre, email absent, cooldown avec le
  temps restant, ou plafond atteint (ligne `blocked` journalisée).

**Vérifications**
- `cd PretGo && python -m unittest tests.test_relance_manuelle` : 4 tests OK.
- Suite PretGo complète : à rejouer après le chantier.
- `release_notes_gen.py --check` et `changelog_gen.py --check` : OK.

**Prochaine action**
- Bandeau d'état FabBoard (piste 4), étape 1 : message manuel avec échéance.

---

## 2026-12-05 — PretGo 1.15.0 : prolongation en un clic

**Fonctionnel**
- La fiche d'un prêt actif propose « Prolonger » : +1 jour, +7 jours, fin de
  journée ou date précise, sans repasser par le formulaire de modification.
- La nouvelle échéance part de l'échéance actuelle, ou de maintenant si le
  prêt est déjà en retard ; la marge de réservation (`reservation_buffer_hours`)
  et la fenêtre de verrouillage sont contrôlées, et un conflit est refusé avec
  la réservation qui bloque.
- Les prêts retournés et les prêts longue durée ne sont pas prolongeables ;
  `date_modification` est mise à jour.

**Vérifications**
- `cd PretGo && python -m unittest tests.test_prolongation_pret` : 10 tests OK.
- `tests.test_retours_retards` + `tests.test_conflits_pret` : 17 tests OK.
- `release_notes_gen.py --check` et `changelog_gen.py --check` : OK.

**Prochaine action**
- Implémenter la relance manuelle d'un rappel (piste 3), puis le bandeau
  d'état FabBoard (piste 4, étape message manuel).

---

## 2026-12-05 — FabBoard 3.12.1 : tests JS indépendants de l'encodage Windows

**Fonctionnel**
- Les pilotes Node des tests FabBoard (dépendances externes, missions,
  layouts) sont maintenant décodés explicitement en UTF-8. `text=True` seul
  utilisait la locale cp1252 sous Windows et corrompait les assertions
  accentuées.

**Vérifications**
- `cd FabBoard && python -m unittest discover -s tests` : 108 tests OK sous
  Windows (11 échecs avant le correctif).
- `ruff` sur les trois fichiers de test modifiés : OK.
- Version FabBoard 3.12.1, note de release et changelog README synchronisés.

**Prochaine action**
- Pousser la branche, ouvrir la PR et attendre les trois checks requis.

---

## 2026-12-05 — Récupération admin et révocation des sessions (versions 1.21/2.19/1.14/3.12/2.12)

**Fonctionnel**
- `session_version` additif dans `admin_auth.json` des quatre applications ;
  incrémenté au changement de mot de passe, le cookie est révoqué au prochain
  appel et l'événement `session_revoked` est journalisé.
- FabInventory : `app_meta.auth_epoch` joue le même rôle, y compris après un
  reset SQLite ; les routes `/admin` restent fail-closed.
- CLI local `suite_admin.py` (`auth status`, `auth reset`) : sauvegarde `0600`,
  écriture atomique, audit `auth_reset_cli`, mot de passe par `--generate` ou
  `--password-stdin`, `--dry-run`, `--json` et `--app all --yes`.
- Documentation `docs/RECUPERATION_ADMIN.md` et mise à jour de `SECURITY.md`.

**Vérifications**
- Tests ciblés : CLI + sessions racine, `test_admin_roles` FabInventory.
- Contrat `fabsuite_core` : les quatre copies sont identiques.
- Versions, notes et changelogs des cinq applications mis à jour avant PR.

**Prochaine action** : pousser la branche, ouvrir la PR, attendre les trois
checks requis puis merger sur `main`.

---

## 2026-12-05 — FabInventory 2.11.0 : historique filtrable, checklists groupées et clavier

**Fonctionnel**
- Historique staff : recherche par logiciel, usage, action, utilisateur ou date,
  pagination indépendante des checklists et des décisions, exports CSV et PDF
  filtrés et réservés au staff.
- Préférence du dernier usage de checklist stockée par compte staff (migration
  15) au lieu d'un choix partagé par master.
- Checklist : lignes regroupées par catégorie repliable, bouton tout
  déplier/replier, colonnes complètes à l'impression et aide clavier.
- Clavier : flèches/Début/Fin entre les cases, Alt+S pour enregistrer, et
  flèches horizontales sur les tableaux défilables.

**Vérifications**
- `python tests/run_all.py` sous Docker Python 3.11 : 44 modules OK.
- Parcours Playwright FabInventory : OK, avec recherche d'historique, exports,
  repli de catégorie, Alt+S et accès clavier aux tableaux.
- Tests racine : 220 tests OK (14 ignorés).
- Notes, changelog et contrôle de publication cohérents avant tag.
- Release `fabinventory-v2.11.0` publiée sur `ed454bc` ; lien de release
  synchronisé dans les notes par la PR automatique #138.

**Prochaine action**
- Aucune action bloquante ; choisir une idée restante pour la prochaine boucle.

---

## 2026-12-05 — FabInventory 2.10.0 : checklists enrichies, historique et icônes

**Fonctionnel**
- Filtres licence, catégorie et note étendus aux absences (file staff,
  checklist, PDF et CSV), avec les métadonnées du dernier scan et du flag.
- Export CSV de la checklist filtrée, aligné sur la page et le PDF.
- Dernier usage de checklist mémorisé côté serveur (migration 14), remplaçant
  le stockage local du navigateur.
- Enregistrement des checklists cochées et page d'historique staff réunissant
  checklists et décisions d'absence.
- Aperçu des icônes : navigation clavier ← → entre les logos de la page.

**Vérifications**
- `python tests/run_all.py` sous Docker Python 3.11 : 44 modules OK.
- `test_fabinventory` Playwright exécuté localement : OK, avec l'enregistrement
  de checklist et la page d'historique.
- Tests racine : 220 tests OK (14 ignorés).
- JavaScript et compilation Python vérifiés.

**Prochaine action**
- Aucune : `fabinventory-v2.10.0` publiée après merge de la PR #134.

---

## 2026-12-05 — FabInventory 2.9.0 : checklists filtrables et icônes agrandies

**Fonctionnel**
- Checklist d'un master : filtres licence, catégorie et note (le PDF reprend
  les filtres actifs), bouton « Tout décocher » et mémorisation du dernier
  usage par master dans le navigateur.
- Icônes : un clic sur le logo d'un logiciel, dans la fiche master ou le détail
  d'un scan, l'ouvre en grand dans une boîte de dialogue native.
- Parcours Playwright FabInventory : décision groupée d'une absence dans
  l'aperçu, enregistrement global dans la file, checklist « à installer »,
  tout décocher et réouverture du dernier usage.
- CI : job `Script PowerShell (pwsh)` qui exige PowerShell, analyse le script
  livré et exécute son self-test réel.

**Vérifications**
- `python tests/run_all.py` sous Docker Python 3.11 : 43 modules OK (le test
  PowerShell reste ignoré dans l'image, `pwsh` absent).
- `test_fabinventory` Playwright exécuté localement : OK (24 s).
- Self-test PowerShell réel sous Windows PowerShell 5.1 : 7 logiciels,
  2 icônes, HTML et CSV générés.
- Notes de version et changelog à jour ; tag absent avant publication.

**Prochaine action**
- Aucune : `fabinventory-v2.9.0` publiée après merge de la PR #132.

---

## 2026-12-05 — FabInventory 2.8.0 : absences groupées et checklists par usage

**Fonctionnel**
- Rapport HTML du script d'inventaire : l'icône de chaque logiciel détecté
  s'affiche à côté de son nom, à partir des PNG 32×32 déjà embarqués par la
  collecte (aucun appel réseau, aucune collecte supplémentaire).
- File des absences : une seule soumission globale ; chaque ligne cochée garde
  son propre statut et les choix non cochés restent intacts. L'aperçu d'un
  nouveau scan propose la même sélection groupée pour appliquer une décision
  aux lignes cochées.
- Checklist d'un master : sélecteur d'usage (logiciels importants, absences à
  installer, absences à vérifier), libellés clarifiés, PDF aligné sur le choix
  et lien « Préparer un master ».
- Correction CSRF : « Générer la préparation » porte désormais le jeton de
  sécurité du formulaire ; la page imprimable n'hérite pas de `base.html`.

**Vérifications**
- `python tests/run_all.py` sous Docker Python 3.11 : 43 modules OK (le test
  PowerShell réel reste ignoré, `pwsh` absent de l'image).
- `validate_templates.py` : templates compilés.
- Nouveaux tests : décisions groupées, jeton CSRF de la checklist, usages de
  la checklist (dont PDF des absences), icônes dans le rapport HTML.

**Prochaine action**
- Aucune : `fabinventory-v2.8.0` publiée après merge de la PR #130.

---

## 2026-12-05 — FabHome 1.18.0 : illustrations du launchpad plus contrastées

**Fonctionnel**
- Valeurs de base des illustrations des boutons d'applications figées : 3 px de
  flou, 30 % de voile coloré et 80 % de vignettage (`SUITE_BLUR_DEFAULT`,
  `SUITE_TINT_DEFAULT`, `SUITE_VIGNETTE_DEFAULT`), reprises dans les réglages
  par défaut des profils, le rendu du launchpad, les curseurs Apparence,
  l'envoi JS et les replis CSS.
- Migration de schéma 2026120501 : les profils encore sur les anciennes valeurs
  de base (2 px, 14 %, 45 %) sont alignés une fois ; toute valeur choisie par
  l'utilisateur est conservée et l'alignement ne se rejoue plus.
- La migration d'opacité 1.11.0 est désormais bornée à sa propre version pour
  ne pas rejouer lors des bumps de schéma ultérieurs.

**Vérifications**
- `python -m unittest discover -s FabHome/tests` sous Docker : 113 tests OK,
  dont le nouveau `test_existing_default_media_settings_are_realigned_once`.
- `node --check FabHome/static/js/app.js` OK.
- `release_notes_gen.py --check` et `changelog_gen.py --check` OK ; 1.18.0 en
  tête des notes et du changelog README.
- Le scénario visuel e2e fixe explicitement 5 px / 22 % / 55 % : les références
  versionnées restent valides, aucune régénération attendue.
- `release_publish.py --app ./FabHome --check` signale le lien de la note 1.18.0
  tant que le tag `fabhome-v1.18.0` n'existe pas : contrôle à rejouer après la
  création du tag.

**Prochaine action**
- Publier `fabhome-v1.18.0` (tag + release) une fois la PR mergée.

---

## 2026-12-05 — Tests e2e : régression visuelle du launchpad FabHome

**Fonctionnel**
- Nouveau scénario Playwright `tests/e2e/test_visual_regression.py` : parcours
  administrateur des réglages d'illustration (vignettage, flou, voile), aperçu
  live pendant le déplacement des curseurs, enregistrement, persistance après
  rechargement et réouverture des réglages.
- Trois captures de référence versionnées (desktop sombre, desktop clair,
  mobile 390 px) comparées par différence tolérante ; l'aide
  `tests/e2e/visual.py` porte la capture, le gel des animations et la mesure.
- `tests/e2e/server.py` sait démarrer FabHome avec quatre applications figées
  (`fabhome_visual`) : versions neutres et URLs muettes pour que les références
  ne dépendent ni des versions réelles ni du réseau.
- `Pillow` ajouté aux dépendances e2e. Aucun changement de comportement
  applicatif : versions des applications inchangées.

**Vérifications**
- Scénario visuel exécuté dans l'image Playwright 1.65.2 puis sur le runner :
  création des références, puis comparaison à 0,00 % de pixels différents et
  écart moyen 0,00.
- Premier passage CI instructif : le runner (Ubuntu 26.04) rend le texte
  différemment de l'image Playwright 24.04 (2,86 % de pixels, écart moyen
  2,27). Les références sont désormais produites sur le runner via
  `workflow_dispatch` +`update_snapshots` (artefact committé) et la
  comparaison applique un flou de rayon 2.
- Pillow passé de 11.3.0 à 13.0.0 : la revue des dépendances refusait la
  11.3.0 pour une vulnérabilité haute.
- Scénario FabHome existant (`test_smoke.SmokeTests.test_fabhome`) rejoué :
  succès, aucun impact du nouveau branchement de `server.py`.
- Captures inspectées : quatre tuiles, flou 5 px, voile 22 %, vignettage 55 %,
  thème clair et carte mobile 64 px sans bandeau illustré.

**Risques / non couverts**
- Le rendu dépend de l'image du runner : une bascule d'Ubuntu ou de Chromium
  demande de régénérer les références avec `update_snapshots` depuis le
  workflow e2e (commande locale équivalente dans `tests/e2e/README.md`).
- L'idée « flou et voile par application » reste non implémentée : aucun besoin
  exprimé, et l'opacité se règle déjà application par application.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, merger puis vérifier que le
  job Playwright reste vert sur `main`.

---

## 2026-12-05 — FabHome 1.17.0 : réglages du launchpad

**Fonctionnel**
- Réglages → Apparence expose le flou (0 à 10 px), le voile coloré (0 à 50 %)
  et le vignettage (0 à 80 %) des illustrations du launchpad.
- Le launchpad se met à jour pendant le déplacement des curseurs ; les valeurs
  sont bornées côté serveur et enregistrées par profil.
- Valeurs par défaut conservées : 2 px de flou, 14 % de voile, 45 % de
  vignettage ; les uploads personnalisés et le cadrage PretGo restent actifs.

**Vérifications**
- 112 tests FabHome sous Docker avec Node ; contrats CSS mobile et de
  surcharge des variables inclus.
- Contrôle réel dans FabHome, base temporaire et quatre applications : thème
  sombre, thème clair et mobile 390 px ; flou 5 px, voile 22 % et vignettage
  55 % effectivement appliqués (`blur(5px)`, opacité 0,22).
- Le contrôle réel a révélé que `.launchpad-app` réinitialisait le flou et le
  voile ; la surcharge a été retirée et un test de non-régression ajouté.
- `node --check FabHome/static/js/app.js` OK.

**Risques / non couverts**
- Les contrats CSS vérifient les règles, pas une comparaison d’images ; le
  rendu réel a été contrôlé manuellement sur les trois configurations.

**Prochaine action**
- Publier 1.17.0 après les trois checks requis et vérifier la release.

---

## 2026-12-05 — FabHome 1.16.1 : correction du launchpad mobile

**Fonctionnel**
- À 768 px et moins, la carte compacte masque `.launchpad-app-media` : la
  vignette 36 × 17 px résiduelle et la cellule supplémentaire dans la grille
  disparaissent.
- Les cartes illustrées conservent le voile, le flou et le cadrage au-delà de
  768 px ; les cartes compactes gardent leur icône, leur statut et « Ouvrir ».

**Vérifications**
- Contrôle visuel desktop sombre/clair, mobile 390 px et image personnalisée :
  avant correction, vignette mobile résiduelle ; après, carte compacte propre
  (média `display: none`, hauteur 64 px).
- 106 tests FabHome sous Docker avec Node.
- `changelog_gen --check`, `release_notes_gen --check`, `node --check` et
  `git diff --check` OK.

**Risques / non couverts**
- L'illustration est volontairement absente de la disposition compacte ;
  l'icône porte l'identité de l'application.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, merger et laisser
  l'auto-release publier `fabhome-v1.16.1`.

---

## 2026-12-05 — FabHome 1.16.0 : voile, flou et cadrage des illustrations

**Fonctionnel**
- Les illustrations du launchpad sont isolées dans une couche dédiée avec un
  voile transparent de la couleur du lien « Ouvrir » de chaque application et
  un flou léger (2 px, réglable via `--launchpad-app-blur`).
- Le vignettage reste au-dessus de l'image et les uploads personnalisés
  conservent leur affichage entier (`contain`).
- PretGo utilise un point d'accroche à 58 % pour garder l'échange de matériel
  et le clavier dans le bandeau.

**Vérifications**
- FabHome : 106 tests OK sous Docker avec Node.
- Vérification visuelle sur une maquette statique des quatre cartes : teinte
  assortie aux liens, flou, vignettage et cadrage PretGo.
- `node --check` et `git diff --check` OK.
- Test existant `test_compte_de_base_cree_avec_mot_de_passe_hache` corrigé :
  l'assertion `assertNotIn("1234", hash)` était aléatoire, un hash scrypt
  pouvant contenir cette suite ; remplacée par une vérification d'égalité et
  d'authentification.

**Risques / non couverts**
- Le rendu réel dans FabHome n'a pas été ouvert dans le navigateur ; la
  maquette utilise le CSS et les images de l'application.
- Le flou et la teinte sont volontairement réglables dans le CSS.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, merger et laisser
  l'auto-release publier `fabhome-v1.16.0`.

---

## 2026-12-04 — FabHome 1.15.0 : mise à jour FabHome dans le launchpad

**Fonctionnel**
- `/api/suite/updates` inclut désormais les releases `fabhome-v*` et une
  entrée FabHome basée sur `APP_VERSION`, même si FabHome n'a pas de carte
  dans le launchpad.
- Une mise à jour FabHome est comptée dans le libellé de la suite et sa
  release apparaît dans la liste des mises à jour disponibles, avec le même
  rendu que les autres applications (nom, version, extrait, lien). Aucun
  bouton ni illustration FabHome n'est ajouté au launchpad.
- Les tests couvrent l'entrée FabHome dans l'API, l'absence de carte et la
  ligne de release dans le rendu DOM.

**Vérifications**
- FabHome : 106 tests OK sous Docker avec Node, y compris les tests DOM.
- `changelog_gen --check` et `release_notes_gen --check` à 0.
- `release_publish --check` non exécutable dans le conteneur Docker (tags Git
  absents du montage) ; la CI `Version consistency` le couvre après le tag.

**Risques / non couverts**
- Le rendu de la ligne FabHome n'a pas été inspecté visuellement dans un
  navigateur ; les tests DOM vérifient le nom, la version, le lien et le texte.
- La vérification dépend de la disponibilité de l'API GitHub ; en cas d'échec,
  le statut reste « Vérification impossible », comportement existant.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, merger et laisser
  l'auto-release publier `fabhome-v1.15.0`.

---

## 2026-12-04 — FabHome 1.14.0 : launchpad en média object

**Fonctionnel**
- Les cartes du launchpad reprennent la maquette média object : l'illustration
  entière (ratio 1200×561) occupe le haut de la carte, le texte reposant sur un
  fond uni en dessous.
- L'icône et les badges « En ligne » / « À jour » restent en surimpression sur
  l'image, avec un fond translucide pour rester lisibles.
- Les réglages d'opacité et de vignette continuent de s'appliquer au média ;
  les illustrations personnalisées restent prises en charge.
- Le texte utilise toute la largeur de la carte et la description reste limitée
  à deux lignes.

**Vérifications**
- FabHome : tests du launchpad et du rendu média object verts.
- Contrôle des cartes avec illustration par défaut et upload personnalisé.

**Risques / non couverts**
- Aucun défaut connu à la livraison ; le rendu mobile n'était pas encore
  couvert par un test dédié.

**Prochaine action**
- Consigner les évolutions suivantes du launchpad et garder un contrôle visuel
  desktop/mobile.

---

## 2026-12-04 — FabHome 1.13.0 : illustrations définitives du launchpad

**Fonctionnel**
- Les quatre cartes du launchpad utilisent les visuels définitifs fournis
  (Fabtrack, PretGo, FabBoard, FabInventory : scènes d'atelier et interfaces),
  recompressés en WebP 1200×561 sous 100 Ko chacun.
- Les images vivent dans `FabHome/static/img/apps/` et sont livrées avec
  l'application : les fonds par défaut pointent vers elles à l'installation.
  Un upload personnalisé les remplace toujours, et « Retirer » rétablit le
  nouveau visuel.
- Les anciens SVG des quatre apps sont supprimés ; `fabhome.svg` et
  `default.svg` restent les secours.

**Vérifications**
- PR #113 mergée en `merge` (`26b1fb7`), trois checks requis verts.
- FabHome : 105 tests OK sous Linux (Docker, 9 skips node) ; racine : 220 tests
  OK (14 skips) ; le test du launchpad vérifie aussi l'existence des fichiers.
- `release_notes_gen --check`, `changelog_gen --check` et
  `release_publish --check` à 0 ; `APP_VERSION`, tête des notes et tag
  `fabhome-v1.13.0` alignés.
- Auto-release : tag posé et release publiée ; `Version consistency` verte.

**Risques / non couverts**
- Le rendu des cartes n'a pas été revu dans le navigateur après intégration :
  les images ont été inspectées et leur présence est testée, mais le cadrage
  réel dans la carte reste à contrôler visuellement.
- Aucun visuel FabHome dédié n'était fourni ; FabHome n'apparaît pas dans le
  launchpad et conserve son SVG de secours.

**Prochaine action**
- Contrôler les quatre cartes dans les deux thèmes et fournir un visuel
  FabHome si son SVG de secours doit aussi être remplacé.

---

## 2026-12-04 — FabHome 1.12.0 : illustrations plein cadre et auto-release

**Fonctionnel**
- L'illustration de fond du launchpad couvre toute la carte (`cover`, cadrage
  centre) au lieu d'un bandeau collé à droite ; la description est limitée à
  deux lignes (`32ch`) pour laisser le milieu au visuel.
- Un vignettage réglable assombrit les bords de l'image : 45 % par défaut,
  de 0 à 80 % dans Réglages → Apparence ; la valeur est bornée côté serveur.
- Les tests DOM FabHome décodent les sorties Node en UTF-8 sous Windows.

**Vérifications**
- PR #111 mergée en `merge` (`bc9117f`), trois checks requis verts.
- FabHome : 105 tests OK sous Linux (Docker, 9 skips) ; racine : 220 tests OK
  (14 skips) ; `test_release_versions` : 5 OK.
- `release_notes_gen --check`, `changelog_gen --check` et
  `release_publish --check` OK pour les cinq applications.
- Première validation de la chaîne auto-release : tag `fabhome-v1.12.0` posé
  et release publiée automatiquement ; `Version consistency` et
  `GitHub release` verts.

**Risques / non couverts**
- Le rendu a été contrôlé sur une mire 1200×560 dans le navigateur de la
  session ; le thème clair et un écran réel restent à vérifier visuellement.
- Le test FabHome local échoue sans `psutil` (`/api/health` → 501) ; la suite
  Docker et la CI sont vertes.

**Prochaine action**
- Remplacer les SVG d'illustration par les images définitives 1200×560 et
  ajuster `SUITE_DEFAULT_BACKGROUNDS`.

---

## 2026-12-04 — Portabilité des tests racine et PowerShell

**Fonctionnel**
- FabInventory détecte `powershell`/`powershell.exe` après `pwsh` : le test du
  parseur et de l'autotest tourne sous Windows PowerShell 5.1 sans variable
  `FABINVENTORY_PWSH`.
- `tests/run_root_tests_docker.py` copie le dépôt dans un conteneur Linux
  Python 3.11, crée un utilisateur non-root et lance la même sélection que la
  CI racine (hors `test_release_versions.py`).
- Le conteneur conserve le `PATH` hérité pour que les faux `docker` et
  `systemctl` injectés par les tests restent visibles dans le shell de login.

**Vérifications**
- Test PowerShell FabInventory ciblé OK sous Windows PowerShell 5.1 sans
  variable d'environnement.
- `python tests/run_root_tests_docker.py` : 346 tests OK, aucun ignoré.
- Avant la correction du `PATH`, le même conteneur root donnait 6 échecs et
  1 erreur ; le lanceur non-root les élimine.

**Risques / non couverts**
- Docker Desktop doit être démarré ; le lanceur ne remplace pas le runner
  Ubuntu de la CI, il fournit une exécution locale reproductible.
- Les helpers shell natifs restent inutilisables dans Git Bash/WSL sur ce
  poste ; la voie Docker est la solution documentée.

**Prochaine action**
- Pousser la branche de portabilité, attendre les trois checks requis et
  merger.

---

## 2026-12-04 — PretGo 1.13.3 : empreinte IP et purge des tentatives

**Fonctionnel**
- Les échecs de confirmation en liste rouge sont indexés par une empreinte
  HMAC-SHA256 de l'adresse IP : la table ne contient plus l'adresse brute.
- Les échecs expirés sont purgés pour toutes les IP même lorsque la limite de
  cinq tentatives est déjà atteinte ; un bon mot de passe efface toujours le
  compteur.
- Aucun changement d'interface ni de schéma : la colonne `ip` est réutilisée
  et documentée comme empreinte. Les lignes de l'ancienne version expirent au
  plus tard après la fenêtre de 60 s.

**Vérifications**
- PretGo : 104 tests OK, dont deux nouveaux (empreinte stockée, purge globale
  des échecs expirés).
- E2E liste rouge OK.
- `ruff check`, `py_compile`, `release_notes_gen --check`,
  `changelog_gen --check` et `release_publish --check` OK.

**Risques / non couverts**
- La clé HMAC est le secret Flask : une rotation du secret réinitialise les
  compteurs en cours (fenêtre de 60 s).
- Le hachage ne change pas la limite partagée par plusieurs postes derrière un
  même NAT.

**Prochaine action**
- Pousser la branche, attendre les trois checks requis, merger, puis laisser
  `auto-release` créer `pretgo-v1.13.3`.

---

## 2026-12-04 — PretGo 1.13.2 : limite liste rouge persistante

**Fonctionnel**
- Les échecs de confirmation d'un prêt en liste rouge sont enregistrés dans
  SQLite (`liste_rouge_tentatives`), par adresse IP, sur une fenêtre de 60 s.
- Un redémarrage de PretGo ne réinitialise plus le compteur : cinq échecs
  bloquent toujours le bon mot de passe pendant la minute.
- Les échecs expirés sont purgés à chaque contrôle et un mot de passe correct
  efface le compteur. Aucun changement d'interface.
- Schéma SQLite `2026120401` : la table est créée de façon idempotente sur une
  base existante.

**Vérifications**
- PretGo : 102 tests OK, dont trois nouveaux (persistance après réouverture,
  expiration des échecs, effacement après un bon mot de passe).
- E2E PretGo : parcours de fumée et scénario liste rouge OK.
- Migration Docker réelle : base `2026120301` sans la table, conteneur
  reconstruit, healthcheck `healthy`, schéma passé à `2026120401` et table
  créée ; HTTP 200 sur `/`.
- `ruff check`, `py_compile`, `release_notes_gen --check` et
  `changelog_gen --check` OK ; note 1.13.2 sans `url` avant le tag.

**Risques / non couverts**
- La fenêtre s'appuie sur l'heure système ; un changement d'heure brutal peut
  avancer ou retarder l'expiration.
- Le compteur est par adresse IP ; plusieurs postes derrière un même NAT
  partagent la limite de cinq échecs par minute.

**Prochaine action**
- Pousser la branche, attendre les trois checks requis, merger, puis laisser
  `auto-release` créer `pretgo-v1.13.2`.

---

## 2026-12-04 — Validation Docker des cinq images

**Fonctionnel**
- Aucun changement de code : validation de `docker compose build` puis
  `docker compose up -d` sur Docker Desktop (CLI 29.2.1, Compose v5.0.2).
- Les cinq conteneurs sont passés `healthy` ; les endpoints `/` et
  `/api/fabsuite/health` répondent 200, et les manifestes exposent les
  versions 1.11.1, 2.17.0, 1.13.1, 3.11.1 et 2.5.0.
- Les processus applicatifs tournent sous l'utilisateur `app` (UID 100) ;
  `init`, `no-new-privileges`, `pids_limit: 256` et les limites mémoire
  sont appliqués.

**Vérifications**
- `docker compose --env-file <temporaire> build` : cinq images construites.
- `docker compose up -d` : cinq conteneurs `healthy` ; FabHome 3001,
  Fabtrack 5555, PretGo 5000, FabBoard 5580, FabInventory 5590.
- `curl` des cinq manifestes : HTTP 200 et versions attendues.
- Aucune trace d'erreur dans les journaux ; `docker compose down --rmi local`
  a supprimé conteneurs, réseau et images de validation.
- `git status` propre.

**Risques / non couverts**
- Validation sur les données de développement montées par le compose ;
  aucun test de restauration de volume ni de montée en charge dans les
  conteneurs.
- Le fichier d'environnement de validation était temporaire et n'a pas été
  conservé ; un `.env` reste nécessaire pour `docker compose up`.

**Prochaine action**
- Aucune : les images sont validées ; conserver un `.env` local pour les
  prochains démarrages.

---

## 2026-12-04 — Tests e2e : exceptions JavaScript et aperçu du thème

**Fonctionnel**
- Le harnais Playwright retient chaque `pageerror` et fait échouer le scénario
  à la fin, même si le parcours visible a réussi : une exception JavaScript
  non capturée ne peut plus passer inaperçue (régression PretGo 1.13.1).
- Le parcours PretGo vérifie l'aperçu du thème dans `/admin/reglages` : les
  deux sélecteurs mettent à jour les codes hexadécimaux et le dégradé.
- README e2e : le contrôle `pageerror` et l'étape d'aperçu sont documentés.

**Vérifications**
- PretGo : 99 tests OK.
- E2E : PretGo, Fabtrack, FabBoard et liste rouge OK ; FabHome OK au second
  passage (premier clic instable sur la modale Bento, non reproduit).
- FabInventory : non exécuté localement, `fpdf` absent de l'environnement.
- Racine : non exécutée localement, les tests d'exploitation passent par
  WSL/bash, indisponible sur ce poste Windows ; la CI Linux les rejoue.
- `git diff --check` OK.

**Risques / non couverts**
- L'assertion `pageerror` peut révéler des erreurs JavaScript préexistantes
  dans les autres applications lors du premier passage CI.
- Docker Desktop était disponible sur le poste Windows : les cinq images ont
  été construites et validées (voir l'entrée « Validation Docker »).

**Prochaine action**
- Pousser la branche, attendre les trois checks requis, puis merger.

---

## 2026-12-03 — PretGo 1.13.1 : aperçu du thème sans erreur JavaScript

**Fonctionnel**
- La page `/admin/reglages` ne produit plus de `pageerror` au chargement : le bloc
  « Thème preview » ne référence plus les éléments supprimés
  (`theme_nom_application`, `#theme-preview-name`) et ne câble ses écouteurs
  qu'en présence des deux sélecteurs de couleur, de l'aperçu et des codes
  hexadécimaux.
- Aucun changement visible : le dégradé et les codes hex suivent toujours les
  deux couleurs choisies.

**Vérifications**
- Navigateur instrumenté sur `/admin/reglages` : 0 `pageerror` (contre 1 par
  chargement avant le correctif) ; aperçu mis à jour pour `#123456` / `#abcdef`.
- Racine : 346 tests OK (`test_release_versions.py` exclu, tags gérés en CI).
- PretGo : 99 tests OK.
- Playwright : scénarios `tests/e2e` OK.
- `release_notes_gen.py --check` et `changelog_gen.py --check` OK ; la note
  1.13.1 reste sans `url` tant que le tag n'existe pas.

**Risques / non couverts**
- Aucun test automatisé ne surveille les `pageerror` de la console : le contrôle
  a été fait manuellement avec Playwright.
- Docker absent : image non validée.

---

## 2026-12-03 — PretGo 1.13.0 : liste rouge des emprunteurs

**Fonctionnel**
- Page Administration → Liste rouge : ajout d'une personne avec motif obligatoire
  (500 caractères), remplacement du motif en réajoutant la personne, retrait
  manuel. Les fiches désactivées restent visibles et signalées comme inactives.
- Nouveau prêt : alerte rouge et champ de mot de passe administrateur requis
  uniquement pour une personne signalée. Le prêt reste possible et enregistre
  la confirmation ainsi qu'un instantané du motif.
- Le signalement est lié à `personnes.id`, jamais à la classe ni à l'année :
  changement de classe, absence et retour à la rentrée le conservent.
- Badge dans la liste des personnes et sur le détail d'un prêt confirmé ;
  `/api/personnes` expose seulement le booléen, jamais le motif.

**Vérifications**
- PretGo : 98 tests OK, dont 12 nouveaux tests liste rouge (motif obligatoire,
  mauvais mot de passe, bon mot de passe, prêt normal, retrait, API, cascade et
  synchronisation de rentrée).
- `py_compile` et `node --check` OK.
- À confirmer en CI : tests racine, tests FabInventory, cinq scénarios
  Playwright, cohérence des notes/changelog.

**Risques / non couverts**
- Docker absent : image non validée.
- Le contrôle du mot de passe est limité à 5 essais par minute et par adresse IP
  en mémoire du processus ; un redémarrage réinitialise le compteur.
- Aucun test visuel navigateur de la page admin ni du formulaire de prêt.

---

## 2026-12-03 — FabHome 1.11.1 : launchpad lisible dans les deux thèmes

**Fonctionnel**
- Opacité par défaut des illustrations portée de 15 % à 20 % ; migration
  unique des valeurs 15 % héritées de 1.11.0, les autres réglages sont
  conservés.
- Illustrations réduites à 60 % de la largeur, décalées à droite, voile
  renforcé : le nom et la description sont dégagés.
- Le résumé du launchpad ne compte plus que les cartes affichées : FabHome
  est exclu du dénominateur (3/4 au lieu de 4/5).
- Vignettes des réglages en `contain` : l'illustration entière est visible.

**Vérifications**
- FabHome : 102 tests OK (dont la migration d'opacité 15 % → 20 % et le
  compteur sans FabHome) ; `ruff check` et `node --check` OK.
- Contrôle visuel navigateur après redémarrage, thèmes sombre et clair :
  compteur 3/4, opacité 20 %, textes dégagés, vignettes entières.
- À confirmer en CI : `release_notes_gen.py --check`,
  `changelog_gen.py --check`, tests racine et cinq scénarios Playwright.

**Risques / non couverts**
- Contrôle visuel limité à Chromium desktop (1024 px) ; pas de test mobile
  ni d'autre navigateur.
- Les lignes de réglages restent à 127 px : la compacité de la modale est
  laissée à une itération ultérieure.
- Docker n'est pas disponible dans cet environnement : la validation de
  l'image n'est pas faite.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, puis merger et laisser
  `Auto release` poser `fabhome-v1.11.1`.

---

## 2026-12-03 — FabHome 1.11.0 : illustrations du launchpad

**Fonctionnel**
- Chaque carte du launchpad reçoit une illustration de fond propre à l'app
  (Fabtrack, PretGo, FabBoard, FabInventory), livrée en SVG avec FabHome. Le
  rôle de l'application se lit d'un coup d'œil ; le volet dégradé garde le
  texte lisible.
- L'opacité se règle par application dans Réglages → Apparence (0 à 50 %,
  défaut 15 %), avec aperçu immédiat sur la carte.
- Un administrateur peut remplacer le visuel par sa capture (PNG, JPEG ou
  WebP, 2 Mo max) : signature du fichier vérifiée, stockage dans
  `data/uploads/suite-bg/`, ancienne image supprimée. « Retirer » rétablit
  l'illustration par défaut.
- Migration idempotente de `suite_apps` (`background_url`,
  `background_opacity`) ; une réinscription d'app conserve l'illustration.

**Vérifications**
- FabHome : 101 tests OK (dont migration, upload admin, validation du format,
  bornage de l'opacité, repli sur le visuel par défaut).
- `ruff check FabHome` OK ; `git diff --check` OK.
- `release_notes_gen.py --check` et `changelog_gen.py --check` OK.
- Rendu visuel non contrôlé dans un navigateur (pas d'écran dans
  l'environnement de cette session) : à vérifier en thème sombre et clair.

**Risques / non couverts**
- L'opacité maximale de 50 % est un choix de lisibilité, pas une mesure de
  contraste automatisée.
- Les illustrations par défaut sont des SVG décoratifs : elles ne suivent pas
  les captures d'écran réelles des apps et devront être mises à jour si une
  interface change fortement.

**Prochaine action**
- Ouvrir la PR, attendre les trois checks requis, puis merger et laisser
  `Auto release` poser `fabhome-v1.11.0`.

---

## 2026-12-03 — Campagne de charge FabHome et Fabtrack

**Fonctionnel**
- FabHome : `get_groups(page_id)` ne lit plus toute la table `links` ; la
  jointure est limitée aux groupes de la page demandée. Sur 50 pages,
  5 000 groupes et 50 000 liens, l'accueil passe de **156,7 ms à 21,6 ms**
  (médiane in-process).
- Fabtrack : `/api/stats/timeline` lit les dépassements en flux au lieu de
  matérialiser toutes les lignes de la période. Les saisies qui ne peuvent
  pas dépasser un seuil sont écartées en SQL : types ayant un seuil
  historique, ou surface par défaut supérieure à 2 m². Sur 200 000
  consommations, la timeline passe de **1 551,9 ms à 768,0 ms**.
- Test FabHome : les liens d'une page ne fuient plus dans `get_groups(page_id)`.

**Vérifications**
- FabHome : 90 tests OK ; Fabtrack : suite complète OK.
- `git diff --check` OK.
- Mesures sur bases temporaires gonflées, CPython 3.15.2, client de test Flask.
- CI `main` verte sur `a7ac330` (tous les jobs, dont Playwright et FabInventory).

**Risques / non couverts**
- Mesures in-process, sans réseau ni waitress ; la campagne n'a pas été
  rejouée dans un conteneur (Docker absent de l'environnement).
- Le gain Fabtrack dépend de la part de saisies hors seuil : si chaque type
  a un seuil historique, le filtre SQL laisse passer toutes les lignes et
  seul le streaming réduit la mémoire.

**Prochaine action**
- Vérifier les trois checks requis de la PR de performance, puis merger.

---

## 2026-12-03 — Journal d'audit commun aux quatre applications

**Fonctionnel**
- `fabsuite_core/auth.py` écrit un journal JSONL `audit.log` dans le dossier de
  données, en `0600`, avec une rotation à 2 Mo (`audit.log.1`).
- Événements : connexion réussie / échouée / bloquée, déconnexion, changement
  de mot de passe réussi ou refusé, et toute écriture sous `/admin`
  (méthode, chemin, statut, IP, utilisateur connecté).
- Aucun mot de passe, jeton CSRF ou corps de formulaire n'est journalisé.
- Le module est copié à l'identique dans FabHome, Fabtrack, PretGo et FabBoard.
  FabInventory garde son journal d'audit SQLite existant.

**Vérifications**
- Nouveau test racine : parcours connexion échouée, connexion réussie,
  changement de mot de passe, écriture admin, déconnexion ; ordre des
  événements vérifié et secrets absents du fichier.
- Suites FabHome, Fabtrack, PretGo et FabBoard : à relancer.

**Prochaine action**
- Vérifier les sept points de sortie de la boucle et traiter les PR Dependabot.

---

## 2026-12-03 — Conteneurs : utilisateur app, healthchecks et limites

**Fonctionnel**
- FabHome et FabInventory ne tournent plus en root : image avec utilisateur `app`,
  `gosu`, entrypoint qui chown les volumes puis exécute le serveur sous `app`.
- PretGo et FabInventory disposent d'un `HEALTHCHECK` (les trois autres en avaient déjà un).
- `docker-compose.yml` : `init`, `no-new-privileges`, `pids_limit: 256` sur les cinq services.
- README : section « Durcissement des conteneurs » avec les limites assumées
  (`cap_drop` et `read_only` non activés).

**Vérifications**
- `sh -n` sur les deux nouveaux entrypoints.
- `docker-compose.yml` chargé par PyYAML : cinq services, chacun avec `init`,
  `security_opt` et `pids_limit`.
- Docker et Podman absents de l'environnement : aucune image n'a pu être construite
  ni démarrée. Le `HEALTHCHECK` et le passage à `app` restent à vérifier sur un hôte Docker.

**Prochaine action**
- Ajouter le journal d'audit des actions sensibles.

---

## 2026-12-03 — Qualité : lint certain et couverture mesurée

**Fonctionnel**
- Ruff analyse tout le dépôt dans le job racine avec les règles qui révèlent une
  erreur certaine : nom indéfini, import cassé, syntaxe. Le formatage existant
  n'est pas imposé.
- La couverture des modules racine est mesurée à chaque passage et bloquée sous
  60 % (`pyproject.toml`).
- `requirements-dev.txt` épingle ruff et coverage.
- Le lint a révélé un vrai défaut PretGo : `utils.py` utilisait `sqlite3.Row`
  sans importer `sqlite3`. La détection de la colonne `reminder_kind` échouait
  donc silencieusement et les rappels « retour sous 24h » étaient journalisés
  comme des retards. Import ajouté et test de non-régression sur le type
  journalisé.

**Vérifications**
- `ruff check .` : aucune erreur.
- Tests racine sous coverage : succès, 64 % de couverture (seuil 60 %).
- Suite PretGo complète : succès.

**Prochaine action**
- Durcir les conteneurs : utilisateur non root, healthcheck, limites.

---

## 2026-12-03 — Dépendances : Dependabot, CodeQL et revue des PR

**Fonctionnel**
- Dependabot suit les dépendances Python des cinq applications, de la racine
  et des tests e2e, ainsi que les images Docker et les GitHub Actions. Les
  correctifs et mineures sont groupés par application ; les majeures restent
  des PR distinctes.
- CodeQL analyse le Python et le JavaScript sur chaque PR, sur `main` et une
  fois par semaine.
- La revue des dépendances bloque une PR qui introduit ou met à jour une
  dépendance vulnérable de sévérité haute ou critique.

**Vérifications**
- Fichiers YAML relus et chargés sans erreur.
- Aucun test applicatif modifié : ces workflows ne changent pas le code.

**Risques / non couverts**
- CodeQL et Dependabot sont fournis par GitHub : leur première exécution réelle
  aura lieu après la fusion. Les alertes de sécurité restent à traiter dans
  l'onglet Security, elles ne bloquent pas une PR existante.

**Prochaine action**
- Ajouter le lint et la mesure de couverture au socle de qualité.

---

## 2026-12-03 — Socle HTTP commun : CSRF, en-têtes, robots et pages d'erreur

**Fonctionnel**
- Les quatre applications qui partagent `fabsuite_core` (FabHome, Fabtrack,
  PretGo, FabBoard) refusent désormais toute écriture portant un cookie de
  session sans jeton CSRF valide. Le jeton est injecté dans les formulaires et
  les appels `fetch`/jQuery de même origine ; les API inter-applications et les
  scripts sans cookie gardent leur accès.
- En-têtes communs sur toutes les réponses : `X-Content-Type-Options`,
  `X-Frame-Options`, `Referrer-Policy`, CSP `frame-ancestors` et
  `X-Robots-Tag: noindex, nofollow`. `/robots.txt` interdit l'indexation.
- FabInventory applique le même contrôle avec ses propres exemptions (API
  FabSuite, portail professeur, `/api/compare`), expose `robots.txt`, des pages
  404/500 dédiées et les mêmes en-têtes.
- Favicons ajoutés à FabHome et FabInventory ; Fabtrack réutilise son logo.
- PretGo perd sa copie locale du contrôle CSRF au profit du module partagé.

**Vérifications**
- `tests/test_security_common.py` : 10 tests (formulaire, en-tête, API, cookie
  absent, mode test, endpoint exempté, en-têtes, robots, origines parentes).
- `FabInventory/tests/test_csrf_protection.py` : 9 tests (connexion avec et
  sans jeton, page admin, changement de mot de passe, API JSON, en-têtes, 404,
  origines parentes).
- Suites complètes : racine 344 tests, PretGo 85, FabHome 89, Fabtrack 111,
  FabBoard 108, FabInventory 42 modules.
- Scripts CSRF extraits et validés par `node --check`.
- Les appels API directs des tests Playwright portent le jeton, et le job
  racine installe les dépendances Flask nécessaires au test partagé.

**Risques / non couverts**
- Le jeton des formulaires est injecté par JavaScript : sans JS, une écriture
  affiche la page « Formulaire expiré ». La connexion FabInventory et le
  changement de mot de passe portent en plus un jeton rendu côté serveur.
- Toute écriture exige un jeton, même sans cookie : seuls les endpoints
  techniques explicitement exemptés (API inter-applications, portail
  professeur, `/api/compare`) y échappent.
- `FRAME_ANCESTORS` permet d'autoriser un parent (widget FabBoard) ; vide, la
  CSP reste en même origine et `X-Frame-Options` reste posé.

**Prochaine action**
- Merger après les trois checks requis, puis ajouter Dependabot, CodeQL et le
  contrôle des dépendances.

---

## 2026-12-03 — PretGo : les données de référence supprimées ne reviennent plus

**Fonctionnel**
- `init_db()` ne sème les catégories matériel, les catégories de personnes et
  les lieux par défaut qu'à la création de leur table. Une catégorie
  supprimée par l'administrateur (par exemple « Livres ») reste absente après
  un redémarrage ou une mise à jour.
- Les bases existantes conservent leurs données ; seul le préfixe manquant
  des catégories matériel encore présentes est complété.

**Vérifications**
- `test_categories_persistantes` : 7 tests (base neuve, catégorie matériel
  supprimée, catégorie ajoutée, catégorie personne supprimée, lieu supprimé,
  base existante vidée, premier démarrage interrompu).
- Suite PretGo complète : 85 tests.
- Version PretGo 1.12.1 et note de release ; le tag `pretgo-v1.12.1` sera
  créé par `Auto release` après la fusion.

**Risques / non couverts**
- Le bouton de réinitialisation explicite des catégories (`routes/admin.py`)
  continue de restaurer les valeurs par défaut : c'est son rôle.

**Prochaine action**
- Vérifier la PR et merger si les trois checks requis sont verts.

---

## 2026-12-02 — FabInventory : PDF serveur des checklists d'importants

**Fonctionnel**
- Les checklists des importants sont téléchargeables en PDF généré côté
  serveur : `/master/<id>/export/importants/pdf` et
  `/rapports/export/importants/pdf`. Le PDF reprend les lignes, notes et
  licences de la checklist HTML, avec tableau A4, en-têtes répétés et
  numérotation des pages.
- Les boutons « Télécharger le PDF » complètent « Imprimer » sur les deux
  checklists ; l'impression navigateur reste disponible.
- `fpdf2==2.9.0` rejoint les dépendances de FabInventory. Les caractères hors
  Latin-1 sont remplacés dans le PDF (les accents français sont conservés).

**Vérifications**
- `test_checklist_pdf` : 5 tests (master, parc, master sans important, liens,
  accès staff et master inconnu).
- `test_read_privacy` étendu aux deux routes PDF.
- Suite FabInventory complète.

**Risques / non couverts**
- Les PDF utilisent les polices Helvetica intégrées : pas de rendu des
  caractères CJK ou cyrilliques, remplacés par `?`.
- Le contenu n'est pas compressé, pour rester vérifiable par les tests ; les
  checklists restent de petite taille.

**Prochaine action**
- Vérifier la PR et merger si les trois checks requis sont verts.

---

## 2026-12-02 — FabInventory : préparation générée depuis les importants

**Fonctionnel**
- La checklist des importants d'un master propose « Générer la préparation »
  (`POST /master/<id>/roadmap/from-importants`). Le master de préparation du
  même poste est créé s'il n'existe pas, puis complété avec les logiciels
  importants, leur note et leur licence (`is_licensed`, `license_type`).
- La génération est idempotente : `INSERT OR IGNORE` conserve les lignes et
  notes déjà présentes, y compris une checklist éditée à la main. L'action est
  journalisée.
- `_master_export_rows` expose désormais la licence pour les lignes scannées
  et manuelles, sans changer les colonnes CSV.

**Vérifications**
- `test_roadmap_from_importants` : 7 tests (création, idempotence, reprise
  d'une liste existante, master sans important, accès staff, master inconnu).
- Suite FabInventory complète.

**Risques / non couverts**
- La liste générée n'écrase pas les lignes existantes ; une licence modifiée
  depuis le master inventorié doit être reportée à la main.

**Prochaine action**
- Vérifier la PR et merger si les trois checks requis sont verts.

---

## 2026-12-02 — FabInventory : checklist des importants du parc

**Fonctionnel**
- Le rapport parc expose une checklist imprimable de tous les logiciels
  importants (`/rapports/export/importants/checklist`), à côté de l'export CSV.
  Une ligne par logiciel, avec versions, nombre de masters, licence et notes,
  et une case à cocher.
- La mise en page d'impression est partagée avec la checklist par master via
  `static/css/checklist_print.css`.

**Vérifications**
- `test_parc_reports`, `test_read_privacy` et compilation des templates.

**Risques / non couverts**
- Checklist imprimable uniquement : les cases ne sont pas persistées et le PDF
  reste produit par le navigateur.

**Prochaine action**
- Vérifier la PR et merger si les trois checks requis sont verts.

---

## 2026-12-02 — FabInventory : checklist imprimable des logiciels importants

**Fonctionnel**
- L'export des logiciels importants d'un master propose désormais une checklist
  imprimable (`/master/<id>/export/importants/checklist`) à côté du CSV. Elle
  reprend les mêmes lignes (scan + ajouts manuels, sans doublon) avec une case
  à cocher par logiciel et les colonnes version, éditeur, source, catégorie et
  note.
- La page est protégée par `@staff_required` et partage le helper de
  construction du CSV, pour éviter toute divergence entre les deux formats.

**Vérifications**
- Tests ciblés `test_master_export_importants` et `test_read_privacy`.
- Suite FabInventory complète.

**Risques / non couverts**
- La checklist est une page HTML à imprimer (PDF via le navigateur), pas un
  PDF généré côté serveur.
- Les cases cochées ne sont pas persistées : c'est un support d'impression,
  pas une checklist enregistrée.

**Prochaine action**
- Vérifier la PR et merger si les trois checks requis sont verts.

---

## 2026-12-02 — E2E : alias du catalogue à l'import

**Fonctionnel**
- Le parcours FabInventory ajoute un logiciel au catalogue avec la catégorie
  `plugin`, lui associe l'alias `Firefox E2E`, importe un scan HTML et vérifie
  via `/api/software` que l'alias impose `plugin` alors qu'un logiciel sans
  override reste `main`.
- README e2e et docstring du test décrivent la nouvelle étape.

**Vérifications**
- `test_fabinventory` ciblé en local avec Chromium sans root : OK.
- Suite complète Playwright en CI.

**Risques / non couverts**
- Le test dépend du libellé de la catégorie (`plugin`) et de l'API interne
  `/api/software` ; les deux sont déjà utilisés par les tests FabInventory.

**Prochaine action**
- Laisser la CI rejouer les cinq scénarios et merger si les trois checks sont
  verts.

---

## 2026-12-02 — Playwright local sans sudo

**Fonctionnel**
- `tests/e2e/install_chromium_libs.sh` résout les paquets Chromium avec un
  index apt local, télécharge les `.deb` et les extrait dans
  `${XDG_CACHE_HOME:-~/.cache}/fabsuite-playwright-libs`, sans root et sans
  modifier le système. Le chemin `LD_LIBRARY_PATH` est écrit sur stdout.
- `tests/e2e/run_smoke_local.sh` prépare ce préfixe puis lance les cinq
  scénarios ; le serveur Flask ne reçoit pas `LD_LIBRARY_PATH`.
- README e2e : alternative documentée à `playwright install-deps` (sudo),
  cache réutilisable, variables `FABSUITE_CHROMIUM_LIBS` et `PYTHON`.

**Vérifications**
- Installation réelle dans la VM, lancement Chromium/Playwright avec le
  préfixe, puis cinq scénarios e2e locaux.

**Risques / non couverts**
- Script limité à Ubuntu 22.04+ ; les autres distributions gardent
  `playwright install-deps`.

**Prochaine action**
- Utiliser `tests/e2e/run_smoke_local.sh` pour les prochaines vérifications
  navigateur locales.

---

## 2026-12-02 — Auto release : PR de liens auto-mergeable

**Fonctionnel**
- `auto-release` lit le secret optionnel `AUTO_RELEASE_TOKEN`. Quand il est
  présent, le checkout, la création de la PR et les commandes `gh` l'utilisent :
  la PR déclenche les workflows `pull_request` et `gh pr merge --auto --merge`
  arme sa fusion dès que les trois checks requis sont verts.
- Sans ce secret, le `GITHUB_TOKEN` reste utilisé : les trois workflows sont
  lancés en diagnostic, mais la PR doit toujours être relancée par un humain
  car `workflow_dispatch` ne satisfait pas la protection de `main`.
- Les notices et le README expliquent le jeton à créer (`Contents` et
  `Pull requests` en écriture) et le réglage `Allow auto-merge` requis.

**Vérifications**
- YAML du workflow parsé, `git diff --check`, tests racine.

**Risques / non couverts**
- Aucun secret `AUTO_RELEASE_TOKEN` n'est configuré dans ce dépôt : le chemin
  avec jeton dédié n'a pas pu être exécuté. Le repli `GITHUB_TOKEN` reste le
  comportement observé à la prochaine release.
- `Allow auto-merge` est désactivé sur le dépôt ; il doit être activé en même
  temps que le secret pour que la fusion soit automatique.

**Prochaine action**
- Configurer `AUTO_RELEASE_TOKEN` et `Allow auto-merge`, puis vérifier la
  prochaine PR de liens ; en attendant, la relancer manuellement.

---

## 2026-11-29 — Audit de cohérence et outillage projet

**Fonctionnel**
- `auto-release` lance désormais les trois checks requis sur sa branche de
  liens (`e2e.yml`, `tests.yml`, `fabinventory-tests.yml`) : une PR créée avec
  `GITHUB_TOKEN` ne déclenche pas les workflows `pull_request` et restait sinon
  bloquée.
- `auto-release` ajoute explicitement
  `FabInventory/FabInventory/static/release-notes.json` : le motif
  `*/static/release-notes.json` ne couvre pas le projet imbriqué.
- Documentation alignée sur les cinq applications : README racine (liste,
  structure, accès local, table des workflows, check requis),
  `docs/APPLICATIONS.md`, `INSTALL_UBUNTU.md`, README FabInventory.
- README des apps : bannière monorepo, table de suite avec FabInventory et
  liens vers les dossiers du dépôt canonique ; suppression des références à
  `fabsuite-spec`.
- Versions de référence corrigées dans `MEMORY.md` (FabBoard 3.9.1, PretGo
  1.11.4) et docstring FabHome sans numéro de version.

**Documentation / outillage**
- Ajout de `LICENSE` (MIT), `CONTRIBUTING.md`, `SECURITY.md`, `.editorconfig`
  et `.github/pull_request_template.md`.
- Quick start racine : génération explicite de `FLASK_SECRET_KEY`, nécessaire
  au service FabInventory ; commentaire `.env.example` corrigé.

**Vérifications**
- Baseline avant audit : racine exit 0, Fabtrack 105, FabBoard 102, PretGo 78,
  FabHome 32, FabInventory 35 modules / 228 tests, exit 0.
- YAML des workflows parsé ; `git diff --check` OK ; `py_compile` FabHome OK.

**Risques / non couverts**
- `Version consistency` reste rouge tant que la note
  « Unifier l'authentification et ajouter la suite e2e » est en attente sur les
  cinq apps : la résoudre exige une release, non publiée dans cet audit.
- Docker Compose non exécuté dans cette VM ; le quick start et les healthchecks
  n'ont pas été revalidés en conteneur.

**Prochaine action**
- Ouvrir la PR d'audit, attendre les trois checks requis, puis décider du lot de
  release qui résoudra la note en attente.

---

## 2026-11-29 — Suite : compte administrateur commun

**Fonctionnel**
- Nouveau module `fabsuite_core/auth.py`, copie identique dans FabHome,
  Fabtrack, PretGo et FabBoard : compte `admin` / `1234`, changement de mot de
  passe imposé à la première connexion, pages `/admin/login`,
  `/admin/logout` et `/admin/password`.
- Cookie et clé de signature propres à chaque application : le cookie
  `fabsuite_<app>_session` est signé par une sous-clé HMAC du secret partagé.
  Un cookie PretGo copié sous le nom FabInventory est rejeté, même avec un
  `FLASK_SECRET_KEY` commun.
- FabHome, Fabtrack et FabBoard protègent uniquement leurs écritures de
  configuration et leurs pages d'administration ; la saisie, la consultation
  et l'affichage TV restent libres.
- PretGo abandonne son stockage `parametres.admin_password` au profit du
  module commun, avec reprise du hash werkzeug existant. FabInventory garde
  ses comptes en base mais applique un contrôle de rôle fail-closed.
- Récupération documentée : suppression de `data/admin_auth.json`.

**Tests**
- `tests/test_auth_fabsuite.py` : compte de base, hachage, changement imposé,
  cookie isolé, 401 JSON, reprise d'un ancien hash.
- `SessionIsolationTests` (FabHome) et `tests/test_session_isolation.py`
  (FabInventory) : clés dérivées différentes, cookie PretGo rejoué → refusé,
  cookie FabInventory valide → accepté.
- Non-régression « usage sans connexion » : FabHome (`test_api`), Fabtrack,
  FabBoard et PretGo (`tests/test_public_usage.py`) vérifient que la saisie,
  le dashboard et les prêts restent publics, et que la configuration reste
  protégée.
- Authentification resserrée : module commun réduit à son contrat utile,
  ancienne authentification PretGo retirée (templates, réglages
  `admin_password` / `password_changed`, code de récupération et branches de
  sauvegarde/restauration associées).
- Tests FabHome/FabBoard/Fabtrack ajustés pour ouvrir une session admin sur
  les surfaces protégées ; FabInventory : rôle explicite dans les fixtures et
  test « session sans rôle = technicien ».
- Suite de fumée navigateur `tests/e2e/` (Playwright, 5 scénarios) : parcours
  anonyme, action admin refusée, connexion `admin` / `1234`, changement de mot
  de passe imposé et accès admin, avec base temporaire par app et captures
  dans `artifacts/e2e/` en cas d'échec. **5 tests OK, exit 0.**
- Suite e2e resserrée : specs réduites aux différences réelles, initialisations
  d'app redondantes retirées du lanceur, README complété avec l'installation
  des dépendances des cinq apps. Revalidation : **5 tests OK, exit 0**.
- Workflow `.github/workflows/e2e.yml` : cinq scénarios sur push `main` et pull
  request, Python 3.11, dépendances des apps, installation de Chromium avec
  `--with-deps`, export `e2e-captures-<n>` en cas d'échec.
- Parcours métier e2e : saisie Fabtrack via le formulaire, création d'un prêt
  PretGo via l'autocomplétion et le modal d'engagement, ajout d'un slide
  FabBoard sur l'écran 2. Données minimales dans la base temporaire et
  fermeture du modal « nouveautés » avant interaction. **5 tests OK, exit 0.**

**Déploiement**
- La clé de signature change : les sessions ouvertes sont invalidées une fois,
  chaque utilisateur se reconnecte (aucune donnée métier n'est touchée).

**Prochaine action**
- Ajouter si besoin des parcours métier équivalents à FabHome et FabInventory ;
  la CI Playwright couvre déjà les cinq apps sur push/PR.

---

## 2026-11-29 — FabInventory : /sante réservé au staff

**Fonctionnel**
- `@staff_required` sur `fleet_health` : `/sante` n'est plus accessible aux
  visiteurs anonymes ; admin et techniciens conservent l'accès.
- L'action « Créer une sauvegarde » reste conditionnée par `is_admin` dans
  `health.html` ; aucun changement de navigation.
- `/sante` ajouté à `_protected_paths()` dans `tests/test_read_privacy.py`.

**Tests**
- `tests.test_read_privacy` : 10 tests, exit 0 (anonyme 302 vers la connexion,
  admin/technicien 200).
- `python tests/run_all.py` : **34 modules, 223 tests, exit 0**.

**Commit**
- `7080f23` FabInventory : réserver /sante au staff.

**Prochaine action**
- Vérifier en recette navigateur qu'un technicien voit `/sante` et qu'un
  visiteur anonyme est renvoyé vers la connexion.

---

## 2026-11-29 — FabInventory : confidentialité A+B et routage des skills

**Fonctionnel**
- Fiche master anonyme : `masters.notes` est vidée côté route ; la note libre
  peut contenir un mot de passe ou un code d'accès.
- Portail professeur : `url_download` et `commentaires` ne sont plus sérialisés
  dans le JSON ; seules les colonnes utiles au portail sont lues.
- `AGENTS.md` : section « Skills FabLab Suite » avec le routage
  `fabsuite-context`, `fabsuite-tests`, `fabsuite-release`,
  `fabinventory-access-review` et `fabsuite-backup-ops`.

**Tests**
- `tests.test_read_privacy` : 10 tests, dont note générale absente en anonyme
  et présente admin/technicien, et absence de l'URL/commentaire dans le HTML
  du portail professeur.
- `python tests/run_all.py` : **34 modules, 223 tests, exit 0**.

**Commits**
- `01db2f0` FabInventory : masquer les notes générales et les URLs internes du
  portail prof.
- `c2c20dc` AGENTS : ajouter le routage des skills FabLab Suite.

**Prochaine action**
- Committer et pousser ces mises à jour documentaires sur `main`.

---

## 2026-11-28 — FabInventory : fermeture des lectures roadmap et pack minimal

**Fonctionnel**
- `@staff_required` sur `/master/new`, `/master/<id>/roadmap`, son impression
  et `/roadmap/minimal-pack` : notes et types de licence ne sont plus lisibles
  par un visiteur anonyme.
- `software_flags.license_type` est masqué sur `/master/<id>` hors session,
  comme la note de licence.
- La liste `/roadmaps` reste publique : elle ne contient que les noms des
  masters et leur progression, sans notes ni données de licence.

**Tests**
- `tests/test_read_privacy.py` : 8 tests, dont redirections anonymes et accès
  admin/technicien aux quatre pages, et contrôle du type de licence masqué.
- `python tests/run_all.py` : **34 modules, 221 tests, exit 0**.

**Prochaine action**
- Commiter et pousser ce correctif après validation.

---

## 2026-11-28 — FabInventory : confidentialité des lectures et limitation des connexions

**Fonctionnel**
- `/reseau`, `/rapports`, les deux exports de rapports, `/master/<id>/export`
  et `/snapshot/<id>` sont réservés aux comptes admin et technicien.
- La note de licence `software_flags.note` est masquée sur la fiche master
  publique ; le staff continue de la voir.
- `/master/<id>/evolution` conserve la comparaison logicielle pour les
  anonymes, mais masque la ligne « Numero serie » et toute la section réseau.
- `/api/compare` reste une comparaison strictement logicielle.
- Connexion limitée à 5 échecs par IP sur 15 minutes, avec `Retry-After` et
  prise en charge optionnelle de `X-Forwarded-For` derrière `TRUSTED_PROXIES`.

**Tests**
- Nouveaux modules `tests/test_read_privacy.py` et
  `tests/test_login_rate_limit.py` ; exports CSV et garde-fous adaptés.
- `python tests/run_all.py` : **34 modules, 219 tests, exit 0**.

**Reste ouvert**
- Audit lecture seule : `/master/<id>/roadmap`, son impression,
  `/roadmap/minimal-pack` et `/master/new` exposent encore notes et types de
  licence aux anonymes ; `/master/<id>` expose encore `license_type`.
- Le correctif proposé (staff-only pour les pages de préparation + masquage de
  `license_type`) attend validation.

**Prochaine action**
Valider et appliquer le correctif roadmap / pack minimal, puis relancer la suite.

---

## 2026-11-28 — FabInventory : en-têtes HTTP de confidentialité et anti-cadrage

**Fonctionnel**
- Hook `_add_security_headers` : `Referrer-Policy: same-origin` et
  `Content-Security-Policy: frame-ancestors 'none'` sur toutes les réponses.
- `X-Frame-Options: DENY` non retenu : redondant avec CSP pour les navigateurs
  visés par Bootstrap 5, et un seul mécanisme de cadrage à maintenir.

**Revue**
- Ordre vérifié : enregistrement `_compress_text_response`,
  `_add_security_headers`, CORS, log ; exécution inverse, donc en-têtes posés
  après CORS/log et avant compression. Réponse `/` gzip et erreur 403
  conservent les deux en-têtes.
- Test resserré sur `/` (200) et `/prof/token-inconnu` (403), avec
  `Accept-Encoding: gzip` ; les routes `/reseau` et `/admin/login` retirées du
  test pour ne pas coupler ce lot aux prochains travaux de lecture.

**Tests**
- `tests/test_security_xss.py` ciblé : 1 test, OK.
- `python tests/run_all.py` : **32 modules, 210 tests, exit 0**.

**Commit**
- En-têtes HTTP et test associé, avec mise à jour MEMORY / SESSION_LOG.

**Prochaine action**
Poursuivre la suite 9 sur la confidentialité des lectures.

---

## 2026-11-28 — FabInventory : compatibilité archive v1 avec manifest.uploads

**Constat**
- L'archive réelle 500 PC créée avant la suppression de `manifest.uploads`
  (28 825 213 octets, format 1, clé `uploads` présente) devait être vérifiée
  avec le nouveau chemin streaming.

**Vérification**
- Restauration via `/admin/backup/restore` : HTTP 200, 500 masters,
  10 000 snapshots. La clé `manifest.uploads` est ignorée sans erreur et les
  entrées `uploads/` restent extraites.

**Test**
- `test_archive_v1_avec_manifest_uploads_reste_compatible` : archive v1
  reconstituée avec `manifest.uploads` et `uploads/ancien-fichier.txt`,
  restauration HTTP 200 et fichier restauré.
- `python -m unittest tests.test_backup_restore -v` : **10 tests, OK**.
- `python tests/run_all.py` : **32 modules, 209 tests, exit 0**.

**Commits**
- Aucun : changements laissés non commités.

**Prochaine action**
Committer quand demandé, puis traiter la recette Windows ou la suite 9.

## 2026-11-28 — FabInventory : revue sauvegarde/restauration (mémoire et échecs partiels)

**Constat**
- La génération chargeait la base entière en mémoire avant de construire le
  ZIP ; la restauration chargeait l'archive, la base et les uploads. Un parc
  500 PC / 10 000 scans pèse 139 Mo de base.
- La liste `manifest.uploads` n'était jamais lue ; `format_version` n'était pas
  vérifié ; un échec de préparation des uploads pouvait laisser un staging.
- Le staging de restauration doit rester sur le même volume que `uploads/` :
  `os.rename` échoue entre `/tmp` et `/data` dans Docker.

**Changement**
- La base est copiée dans un fichier temporaire ; son SHA256 et son ajout au ZIP
  sont lus en flux. La restauration streame la base vers un fichier temporaire,
  extrait les uploads dans un staging adjacent à `uploads/`, puis supprime ZIP
  et base temporaires.
- `manifest.uploads` retiré ; `format_version` vérifié ; chemins d'archive avec
  NUL, `:`, chemin absolu, `.` ou `..` refusés.
- Un échec de remplacement des uploads nettoie le staging, conserve la base
  restaurée, exécute `init_db()` et l'audit, puis affiche la copie de secours.

**Tests**
- Nouveau test de chemin traversant et test d'échec partiel du remplacement des
  uploads (base restaurée, avertissement « disque plein »).
- `python -m unittest tests.test_backup_restore -v` : **9 tests, OK**.
- `python tests/run_all.py` : **32 modules, 208 tests, exit 0**.
- Parc 500 PC / 10 000 scans : sauvegarde 28,8 Mo, pic **66 Mo** ; restauration
  HTTP 200, 500 masters, 10 000 snapshots, pic **73 Mo**.

**Commits**
- Aucun : changements laissés non commités.

**Prochaine action**
Committer quand demandé, puis traiter la recette Windows ou la suite 9.

## 2026-11-28 — FabInventory : restauration au-delà de la limite de 32 Mo

**Constat**
- Parc 500 PC par défaut (500 masters, 10 000 scans, 400 000 lignes d'index) :
  base SQLite 139 Mo, archive ZIP **28 825 213 octets (27,5 Mio)**. Elle passe
  sous la limite globale de 32 Mio (33 554 432 octets), avec ~4,5 Mio de marge.
- La limite globale `MAX_CONTENT_LENGTH` refusait en 413 toute archive plus
  grosse, avant même d'atteindre la route de restauration.

**Changement**
- `BACKUP_MAX_UPLOAD_BYTES = 128 Mo` ; la route `POST /admin/backup/restore`
  relève `request.max_content_length` pour cette seule requête (Flask 3.1).
  La limite des imports de scans HTML reste à 32 Mo.
- La page **Admin → Sauvegarde** indique la limite de 128 Mo.

**Tests**
- Nouveau test `test_restauration_accepte_une_archive_plus_grosse_que_la_limite_globale` :
  archive ZIP stockée de 33 Mo, vérifie que `MAX_CONTENT_LENGTH` reste à 32 Mo,
  que la restauration répond 200 et que le fichier d'upload est restauré.
- `python -m unittest tests.test_backup_restore -v` : **7 tests, OK**.
- `python tests/run_all.py` : **32 modules, 206 tests, exit 0**.
- Restauration réelle de l'archive 500 PC par défaut : HTTP 200, 500 masters,
  10 000 snapshots.

**Commits**
- Aucun : changements laissés non commités.

**Prochaine action**
Committer quand demandé, puis traiter la recette Windows ou la suite 9.

## 2026-11-28 — FabInventory : sauvegarde et restauration complète

**Constat**
- La suite 14 du classement manquait : aucune archive autonome ne permettait de
  reprendre l'application sur un serveur neuf.
- Les scans sont en base SQLite, mais une reprise complète doit aussi couvrir le
  dossier des uploads et prouver l'intégrité de l'archive avant remplacement.

**Changement**
- `app.py` : constantes `BACKUP_*`, copie SQLite cohérente via
  `sqlite3.Connection.backup`, archive ZIP (`fabinventory.db`, `manifest.json`,
  `uploads/`), empreinte SHA256, compteurs, `PRAGMA integrity_check`, refus d'un
  schéma plus récent, chemins d'archive contrôlés et taille décompressée bornée.
- Routes admin `GET /admin/backup`, `GET /admin/backup/download` et
  `POST /admin/backup/restore` : confirmation obligatoire, copie
  `fabinventory-before-restore-*.db`, remplacement de la base via
  `source.backup(db)`, uploads préparés puis échangés avec conservation de
  l'ancien dossier, `init_db()` pour migrer une base antérieure, audit.
- `app_meta.last_backup_at` alimente une alerte sur `/sante` après 48 h ;
  `tools/backup.py` permet une sauvegarde hors ligne pour cron.
- Page `templates/admin/backup.html`, lien dans la sidebar admin, README et
  mémoire mis à jour.

**Tests**
- `python -m unittest tests.test_backup_restore -v` : 6 tests, OK (archive et
  SHA256, restauration de la base et des scans, archive corrompue refusée,
  schéma plus récent refusé, droits technicien, alerte santé).
- `python tests/run_all.py` : **32 modules, 205 tests, exit 0**.
- `tools/backup.py` exécuté sur une base temporaire : archive
  `fabinventory.db` + `manifest.json`, format `fabinventory-backup`.
- Non testé : recette Windows réelle et Docker (indisponibles).

**Commits**
- Aucun : changements laissés non commités.

**Prochaine action**
Committer quand demandé, puis traiter la recette Windows ou le chantier suivant
du classement.

## 2026-11-28 — FabInventory : licence absente non bloquante (test de non-régression)

**Constat**
- Le cycle de vie des licences est abandonné : `is_licensed` et `license_type`
  restent facultatifs et une information absente ne doit bloquer aucun parcours.
- Les tests existants couvraient séparément l'import/mise à jour sans licence
  (`test_import_identity`) et les rapports/CSV avec un type absent
  (`test_parc_reports`), mais aucun test ne verrouillait les quatre parcours
  ensemble.

**Vérification du code**
- `/upload` et `/master/<id>/update` ne lisent jamais `software_flags` ni
  `license_type` : la licence n'entre pas dans la décision d'importer ou de
  mettre à jour.
- `/api/flag` accepte un `license_type` vide et un `is_licensed` à 1 : marquer
  un logiciel sous licence sans préciser le type reste possible.
- `/rapports` compte un type vide comme information manquante ; l'export
  `licences.csv` écrit `information_manquante=oui` et un type vide, sans erreur.
- Aucun changement applicatif nécessaire : le comportement était déjà non
  bloquant.

**Changement**
- Nouveau module `tests/test_licence_optional.py` (2 tests) :
  - import d'un scan sans aucun drapeau de licence, puis mise à jour ciblée,
    avec vérification des snapshots et de l'absence de drapeau créé ;
  - `/rapports` et les deux exports CSV sans licence, puis avec
    `is_licensed=1` et `license_type` absent via `/api/flag` (badge « Sans
    information », `information_manquante=oui`, type vide).

**Tests**
- `python -m unittest tests.test_licence_optional -v` : 2 tests, OK.
- `python tests/run_all.py` : **31 modules, 199 tests, exit 0** (1 skip
  PowerShell attendu).

**Commits**
- Aucun : test et documentation laissés non commités.

**Prochaine action**
Committer le test et les docs quand demandé, puis reprendre le classement
(recette Windows, puis sauvegarde et restauration complète).

## 2026-11-28 — FabInventory : lisibilité Licence/Type licence et grilles d'ajout

**Constat**
- Deux colonnes d'édition étaient écrasées par le layout auto des tableaux :
  Licence tombait à ~50 px (« N » seul) et Type licence restait à 170 px, trop
  court pour « Numero serie / contrat » (149 px de texte + 44 px de
  padding/chevron Bootstrap).
- Dans le formulaire d'ajout roadmap, le select Type était en `col-md-2`
  (~148 px utiles) et Licence en `col-md-1` ; le `min-width` de Licence
  débordait de sa colonne (pack minimal inclus).
- La colonne Actions se comprimait à 120-138 px à 992/768 px : « Mettre a jour »
  passait sur 2-3 lignes.

**Changement**
- Tableaux master, roadmap et pack minimal : colonne Licence à 110 px, Type
  licence à 210 px ; selects en `min-width` 6 rem (Licence) et 13 rem (Type).
- Formulaires d'ajout roadmap et pack minimal : rééquilibrage responsive
  (`col-12` / `col-6` / `col-md-*` / `col-lg-*`, sommes de 12 par ligne, aucune
  largeur fixe sur les cellules) ; Licence en `col-6 col-md-4 col-lg-2`, Type en
  `col-12 col-md-6 col-lg-3` (roadmap) ou `col-6 col-md-4 col-lg-3` (pack
  minimal), bouton en pleine largeur sur mobile.
- Tableaux roadmap/minimal : `th Actions` passe de `width:200px` à
  `min-width:200px` pour empêcher la compression ; le select Type garde 13 rem.

**Vérification navigateur** (base de test : 2 masters, 2 logiciels, 2 lignes de
roadmap, 2 entrées de pack minimal, avec « Numero serie / contrat »)
- À 1366, 992 et 768 px : libellé du select Type 149 px pour 162 px disponibles,
  Licence 96 px, aucun débordement horizontal de page, aucune colonne de
  formulaire hors de sa ligne.
- Tableaux : pas de défilement à 1366 px ; défilement interne
  `.table-responsive` à 992/768 px (attendu).
- Actions : cellule 200 px et bouton « Mettre a jour » sur une ligne
  (110 × 29 px) aux trois largeurs.
- Captures : `artifacts/visual/{master,roadmap,minimal}-card-{1366,992,768}.png`
  (panneau « Nouveautés » fermé avant capture).

**Tests**
- `python tests/run_all.py` : **30 modules, 197 tests, exit 0** après chaque lot
  (venv recréé après réinitialisation du sandbox).

**Commits**
- `756837d` FabInventory : colonne Licence lisible (Non/Oui non tronques)
- `b8520a1` FabInventory : colonne Type licence lisible et grilles d'ajout
  reequilibrees
- En attente : `min-width:200px` sur la colonne Actions (roadmap, pack minimal).

**Pushed branches**
- `main` : `453fab2..756837d` puis `756837d..b8520a1` ; CI « Tests FabInventory »
  et « Tests racine » vertes sur `b8520a1`.

**Risques / limites**
- Les tableaux restent larges à 992/768 px : le défilement horizontal est
  interne, pas de débordement de page.
- À 992 px (lg), le bouton « Ajouter » du formulaire roadmap occupe seul la
  ligne suivante ; comportement de grille valide, identique à l'existant avant
  rééquilibrage.
- Vérification faite sur une base de test semée en SQL, pas sur le parc réel ;
  aucun test automatisé de rendu.

**Prochaine action**
Committer et pousser le `min-width` de la colonne Actions, puis reprendre la
suite 9 (confidentialité des lectures, en-têtes, limitation de débit).

## 2026-11-27 — FabInventory : bascule des bases existantes sur `admin` / `1234`

**Constat**
- Le seed ne rejoue jamais (`initial_seed` posé) : une base déjà en place gardait
  son ancien mot de passe et aucun changement n'était imposé après la mise à
  jour. Le compte par défaut ne concernait donc que les bases neuves.

**Changement**
- `_seed_initial_data` traite le cas « base existante sans drapeau » : le compte
  `admin` est basculé une seule fois sur `1234` (ou `ADMIN_PASSWORD` si définie)
  et `admin_password_is_default` passe à `1` (ou `0` avec la variable).
- `_admin_initial_credentials()` factorise le choix mot de passe + drapeau,
  partagé par le seed et la bascule.
- La bascule est idempotente : dès que le drapeau existe, un redémarrage ne
  touche plus au mot de passe (vérifié par test).
- README et tableau des variables précisent ce comportement de mise à jour.

**Risque assumé**
- Une installation existante perd son mot de passe admin au premier démarrage
  après mise à jour : elle repasse par `1234` (ou `ADMIN_PASSWORD`) et le
  changement obligatoire. C'est le comportement PretGo demandé.

**Tests**
- Nouveau test : base ancienne (drapeau absent) → `1234` accepté et changement
  imposé, ancien mot de passe refusé, second démarrage sans effet.
- Suite officielle : `python tests/run_all.py`, **30 modules, 197 tests OK**.

## 2026-11-27 — FabInventory : revue du compte admin par défaut

**Trou corrigé**
- Le passage du drapeau `admin_password_is_default` à `0` était fait par
  n'importe quel administrateur changeant *son* mot de passe : un second compte
  admin pouvait donc lever l'obligation sans toucher au compte `admin`, qui
  restait sur `1234`. Le drapeau n'est plus effacé que par le compte seedé
  (`session['admin_username'] == 'admin'`).

**Simplifications**
- Bandeau « mot de passe par défaut » du dashboard supprimé : il était
  inatteignable pour le compte concerné (la garde redirige vers Paramètres) et
  trompeur pour les autres administrateurs. La requête et le paramètre de
  template correspondants disparaissent ; le seul rappel utile est le message
  de Paramètres.
- Requête d'existence du seed paramétrée sur `DEFAULT_ADMIN_USERNAME` au lieu du
  littéral SQL `'admin'`.
- Le test devenue tautologique sur l'absence du bandeau est remplacé par le nom
  de son vrai sujet : mot de passe fourni par l'environnement.

**Garanties vérifiées**
- Changement de mot de passe : la session est libérée (`force_password_change`
  retiré, redirection vers le dashboard) et `1234` est refusé ensuite.
- Autres comptes : technicien non redirigé, second administrateur non redirigé
  et son changement de mot de passe laisse le drapeau à `1` ; `admin` / `1234`
  reste renvoyé vers Paramètres.
- La garde `before_request` n'exempte que Paramètres, Déconnexion et les
  fichiers statiques ; la connexion paramètre l'exemption par session, pas par
  compte.

**Tests**
- `test_security_xss.py` : 14 tests (dont le nouveau cas « autre admin »).
- Suite officielle : `python tests/run_all.py`, **30 modules, 196 tests OK**.

## 2026-11-27 — FabInventory : compte admin par défaut `admin` / `1234` (modèle PretGo)

**Constat**
- Le compte initial dépendait de `ADMIN_PASSWORD`, sinon d'un mot de passe
  aléatoire écrit dans un fichier : un opérateur ne pouvait pas se connecter
  sans retrouver ce fichier. PretGo, lui, crée `admin` / `1234` et impose le
  changement à la première connexion.

**Changement**
- Seed : sans `ADMIN_PASSWORD`, le compte est `admin` / `1234` et
  `app_meta.admin_password_is_default` vaut `1` ; avec la variable, elle est
  utilisée telle quelle et le drapeau vaut `0` (aucun changement imposé).
- Première connexion : `admin` / `1234` est redirigé vers Paramètres et reçoit
  `session['force_password_change']` ; un `before_request` renvoie toutes les
  autres pages vers Paramètres tant que le mot de passe n'est pas changé. Le
  changement libère la session et redirige vers le dashboard.
- Le forçage ne vise que l'identifiant `admin` : les autres comptes
  administrateurs et les techniciens ne sont pas concernés (le drapeau est
  global, le contrôle est nominatif).
- Suppression du fichier `admin-initial-password.txt` et de son écriture ;
  README, `.env.example` et variables documentées sont alignés.

**Tests**
- `test_security_xss.py` : le test de mot de passe aléatoire est remplacé par
  deux tests — parcours complet `admin` / `1234` → Paramètres → nouveau mot de
  passe → dashboard (et `1234` refusé ensuite), et non-forçage d'un technicien.
- Suite officielle : `python tests/run_all.py`, **30 modules, 195 tests OK**.

**Limite assumée**
- `1234` est public : tant qu'il n'est pas changé, l'écran Paramètres est
  atteignable par quiconque joint l'application. Sur une machine exposée,
  définir `ADMIN_PASSWORD` avant le premier démarrage.

## 2026-11-27 — FabInventory : documentation de la première connexion admin

**Constat**
- Le README expliquait `ADMIN_PASSWORD` en une ligne, sans dire où lire le
  fichier généré en Docker ni comment repartir d'un mot de passe admin perdu.
  Aucun écran ne permet cette réinitialisation (Paramètres exige l'ancien mot de
  passe, Comptes exclut les administrateurs).

**Changement**
- README FabInventory : nouvelle section « Première connexion administrateur »
  (tableau `ADMIN_PASSWORD` définie / absente, seed unique, changement via
  Paramètres), cas Docker (lecture de `/data/admin-initial-password.txt` par
  `exec` ou `run`, emplacement sur l'hôte pour chaque compose) et procédure de
  réinitialisation en base (sauvegarde, arrêt, `UPDATE password_hash` avec
  Werkzeug, redémarrage).
- Le paragraphe dupliqué de « Installation rapide (Docker) » est remplacé par un
  renvoi vers cette section.

**Vérifications**
- Commande de réinitialisation testée sur une base temporaire : hachage remplacé,
  ancien mot de passe refusé, nouveau accepté (`1 compte(s) mis a jour`).
- Pas de test Docker réel : `docker` n'est pas disponible dans cet environnement.

## 2026-11-27 — FabInventory : `ADMIN_PASSWORD` transmis par Docker

**Constat**
- Les `docker-compose.yml` ne transmettaient pas `ADMIN_PASSWORD` : en Docker,
  le seul moyen d'obtenir le mot de passe initial était donc le fichier
  `admin-initial-password.txt` généré aléatoirement.

**Changement**
- `ADMIN_PASSWORD` est transmis depuis le `.env` par les trois composes qui
  lancent FabInventory (racine, `FabInventory/`, `FabInventory/FabInventory/`),
  avec `${ADMIN_PASSWORD:-}` : vide ou absent conserve le mot de passe aléatoire.
- `.env.example` documente la variable ; README FabInventory (installation
  Docker et tableau des variables) et README racine (variables reconnues)
  précisent qu'elle n'est lue qu'au premier démarrage.

**Limite**
- Une fois le seed effectué (`app_meta.initial_seed`), changer la variable ne
  modifie plus le mot de passe : il se change dans Admin → Paramètres.

**Tests**
- Aucun changement de code applicatif : validation YAML des trois composes et
  vérification du rendu `${ADMIN_PASSWORD:-}` (vide → génération aléatoire déjà
  couverte par `test_security_xss.py`).

## 2026-11-27 — FabInventory : revue de la gestion des comptes (suite 8)

**Constat de revue**
- **Trou corrigé** : `_technicien_account` exigeait `role = 'technicien'`, alors que
  la connexion traite tout rôle autre que `admin` comme technicien. Un compte au
  rôle vide restait donc actif et connectable sans pouvoir être révoqué. Le filtre
  exclut maintenant `admin` (`COALESCE(role,'') <> 'admin'`), miroir exact de la
  connexion.
- Champs inutiles retirés : `created_at` sélectionné mais jamais affiché, `role`
  dans la requête de cible, `admin_user` passé au template sans usage.
- Longueur minimale du mot de passe factorisée (`MIN_PASSWORD_LENGTH = 6`),
  partagée par `/admin/settings` et les deux écritures de comptes (avant : 6
  répété trois fois).
- Doublon de nom : la requête `SELECT` préalable est remplacée par la capture de
  `sqlite3.IntegrityError` — une requête de moins et pas de course entre les deux.
- Confirmation de désactivation : message statique, plus de nom d'utilisateur
  interpolé dans un `onsubmit` (une apostrophe dans un nom cassait le script).

**Garanties vérifiées**
- Aucune action ne peut viser un administrateur : le filtre exclut `admin`, la
  page ne propose les actions que pour les autres rôles, et le test vérifie que
  `is_active` et le mot de passe restent intacts — et que rien n'est journalisé.
- Aucun mot de passe dans le journal : `_audit` ne reçoit que le nom de la cible
  et un résumé fixe ; le test cherche les deux mots de passe utilisés dans les
  résumés et n'en trouve aucun.

**Tests**
- `tests/test_admin_accounts.py` : 9 tests (fusion du refus de mot de passe trop
  court dans la réinitialisation, ajout du compte au rôle inconnu révocable).
- Suite officielle : `python tests/run_all.py`, **30 modules, 194 tests OK**.

## 2026-11-27 — FabInventory : gestion minimale des comptes (suite 8)

**Fonctionnel**
- Migration 8 : `admin_users.is_active` (défaut 1) ; un compte se désactive
  sans perdre son historique.
- Page `/admin/comptes` (administrateur seul) : création d'un technicien (rôle
  imposé), réinitialisation de son mot de passe (6 caractères minimum),
  désactivation et réactivation. Les comptes administrateurs ne sont pas
  modifiables ici : leur mot de passe passe par `/admin/settings`, ce qui évite
  l'auto-verrouillage.
- Connexion inchangée : un compte désactivé est refusé comme un mauvais mot de
  passe, sans révéler l'existence du compte.
- Chaque action est journalisée (`account_create`, `account_password`,
  `account_toggle`) avec le nom de la cible et un résumé sans mot de passe.

**Revue risque**
- La désactivation bloque les connexions suivantes ; une session déjà ouverte
  garde ses droits jusqu'à sa déconnexion. Une révocation immédiate demanderait
  une vérification en base à chaque requête, écartée pour cette brique.
- Rôle imposé à la création : aucune élévation de privilège depuis la page.
- Les routes sont sous `/admin` et donc couvertes par la matrice dynamique des
  rôles (403 pour un technicien, y compris les trois écritures).

**Tests**
- `tests/test_admin_accounts.py` (9 tests) : création puis connexion du
  technicien, refus des champs invalides et des doublons, réinitialisation du
  mot de passe, désactivation / réactivation, protection des comptes
  administrateurs, 403 pour un technicien, contenu de la page, journal sans mot
  de passe.
- `tests/test_schema_migrations.py` : colonne `is_active` et valeur 1 du compte
  initial.
- Suite officielle : `python tests/run_all.py`, **30 modules, 194 tests OK**.

**Prochaine action**
- Décider la suite 9 (confidentialité des lectures), puis la recette Windows de
  la suite 3.

## 2026-11-27 — FabInventory : revue du rôle technicien (suite 8)

**Simplification**
- `admin_required` et `staff_required` partagent une seule implémentation,
  `roles_required(*roles)` : un contrôle session + rôle, deux alias lisibles
  (`admin_required = roles_required(ROLE_ADMIN)`,
  `staff_required = roles_required(ROLE_ADMIN, ROLE_TECHNICIEN)`).
- Le rôle n'est plus interprété dans les templates : un context processor
  expose `is_admin` / `is_technicien` (faux hors session) et `base.html`,
  `base_admin.html` et `trash.html` lisent ces booléens au lieu de comparer
  `session['admin_role']` à une chaîne.
- À la connexion, seul le rôle exact `admin` ouvre les droits complets ; plus de
  normalisation casse/espaces, un rôle vide ou mal saisi retombe sur technicien.

**Vérification de la matrice**
- Inventaire des routes : toutes les écritures catalogue (`/admin/logiciels/*`,
  `/admin/wiki/*`, `/admin/reindex-software`), paramètres (`/admin/settings`,
  rétention de `/admin/journal`) et professeurs (`/admin/profs/*`) sont sous
  `/admin` et décorées ; les écritures hors `/admin` sont l'inventaire,
  `/api/compare` (lecture) et le portail professeur à jeton.
- Les tests n'énumèrent plus les routes à la main : ils parcourent
  `app.url_map` et exigent 403 sur toute page et toute écriture `/admin`, sauf
  corbeille, restauration, connexion et sortie. Une route admin ajoutée sans
  protection fait donc échouer la suite.

**Tests**
- `tests/test_admin_roles.py` : 14 tests, matrice dynamique (au moins 8 pages et
  10 écritures vérifiées) et PATCH `/api/admin/demandes/<id>` en 403 JSON.
- Suite officielle : `python tests/run_all.py`, **29 modules, 185 tests OK**.

**Prochaine action**
- Décider la suite 9 (confidentialité des lectures), puis la recette Windows de la
  suite 3.

## 2026-11-27 — FabInventory : corbeille restaurable pour le technicien (suite 8)

**Fonctionnel**
- Décorateur `staff_required` (tout compte connecté) pour les gestes d'inventaire
  rangés dans `/admin` : la page Corbeille et la restauration d'un master ou d'un
  scan supprimé sont ouvertes au technicien.
- La purge définitive (`/admin/trash/purge`) reste réservée à l'administrateur
  (`@admin_required`, 403 pour un technicien).
- La page Corbeille masque le bouton « Purger » au technicien et affiche
  « La purge définitive est réservée aux administrateurs ».
- La navigation admin s'adapte au rôle : un technicien ne voit que Inventaire
  (Corbeille) et Dashboard inventaire, avec le badge « Technicien » dans la
  barre supérieure ; les sections Catalogue, Administration et Outils restent
  réservées à l'administrateur.

**Revue risque**
- Le contrôle reste côté serveur : `staff_required` exige la session, la purge
  garde `admin_required`. Masquer un bouton ne sert que de confort d'interface.
- La restauration journalise toujours `trash_restore` sous le nom du technicien
  et refuse un conflit de nom (message, pas d'écrasement).
- Aucune autre route `/admin` ne change de rôle.

**Tests**
- `tests/test_admin_roles.py` : +4 tests (corbeille lisible par le technicien
  sans bouton de purge, restauration d'un master supprimé, purge refusée en 403,
  purge réussie pour l'administrateur), 14 au total.
- Suite officielle : `python tests/run_all.py`, **29 modules, 185 tests OK**.

**Prochaine action**
- Décider la suite 9 (confidentialité des lectures), puis la recette Windows de la
  suite 3.

## 2026-11-27 — FabInventory : rôle technicien et matrice de permissions (suite 8, seconde moitié)

**Fonctionnel**
- `admin_users.role` (migration 7, défaut `admin`) : `admin` garde tout,
  `technicien` ne garde que l'inventaire.
- Connexion : le rôle est chargé en session ; le technicien est redirigé vers le
  dashboard inventaire, l'administrateur vers `/admin/`. Un rôle vide ou inconnu
  retombe sur `technicien` (moindre privilège).
- `@admin_required` réserve tout l'espace `/admin` au rôle administrateur :
  catalogue (logiciels, guides, alias, réindexation), paramètres (mot de passe,
  rétention), professeurs, demandes et journal. Un technicien reçoit une page
  403 dédiée, ou un JSON 403 sous `/api/`.
- Écritures d'inventaire inchangées pour tout compte connecté : import,
  création / mise à jour / suppression de master, scans, roadmap, pack minimal,
  flags et absences. Chaque écriture reste attribuée à son auteur dans le
  journal d'audit.
- Barre de navigation publique : badge « Technicien » et déconnexion à la place
  du lien Admin.

**Revue risque**
- Le contrôle est côté serveur (décorateur et `before_request`), pas seulement
  masqué dans le template.
- Une session ouverte avant la migration n'a pas de rôle : elle est traitée comme
  administrateur pour ne pas verrouiller l'installation ; toute nouvelle
  connexion lit le rôle en base.
- Les lectures publiques de l'inventaire restent publiques (choix de la suite 9,
  inchangé ici).
- Création de comptes hors périmètre de cette brique : elle est documentée en
  README (insertion avec `generate_password_hash`), sans page de gestion.

**Tests**
- `tests/test_admin_roles.py` (10 tests) : redirection selon le rôle, rôle
  inconnu ramené à technicien, lectures et écritures inventaire du technicien
  (master, import, flag journalisé), 10 pages et 5 écritures `/admin` en 403,
  API admin en 403 JSON, accès complets de l'administrateur, session sans rôle,
  anonyme redirigé vers la connexion.
- `tests/test_schema_migrations.py` : colonne `role` et valeur `admin` du compte
  initial.
- Suite officielle : `python tests/run_all.py`, **29 modules, 181 tests OK**.

**Reste à faire**
- Gestion des comptes dans l'interface (création / désactivation d'un
  technicien) si le besoin se confirme ; suite 9 (politique de lecture).

**Prochaine action**
- Décider la suite 9 (lecture anonyme ou réservée), puis la recette Windows de la
  suite 3.

## 2026-11-27 — FabInventory : rapports parc, corrections de la revue (suite 6)

**Fonctionnel**
- Versions, licences et logiciels importants sont désormais regroupés par nom
  normalisé `software_name_norm` : « Mozilla Firefox » et « Firefox » forment
  une seule ligne, avec la variante la plus courte (« Firefox ») comme libellé.
- Une version absente n'est plus étiquetée « ancienne » ni « dernière
  observée » : elle porte le statut dédié « Sans version » et ne participe pas
  au calcul de la dernière version observée du logiciel.
- Les logiciels importants conservent toutes les versions installées sur un
  même master (deux versions côte à côte), en page comme dans l'export CSV
  (une ligne par version).

**Revue risque**
- Le regroupement s'appuie sur la clé normalisée déjà stockée et maintenue par
  `init_db`, avec recalcul à la volée si la colonne est vide.
- Le comptage des masters reste un `COUNT(DISTINCT master_id)` : une même
  machine qui déclare deux variantes du nom pour la même version ne compte
  qu'une fois.
- Les rapports restent en lecture seule, sans nouvelle requête par master.

**Simplification (revue fraîche)**
- Un seul champ de statut (`sans_version`, `last`, `old`) remplace les
  booléens dérivés `has_version` / `is_latest` et le helper
  `_parc_version_status` : le template et les tests lisent la même valeur.
- Licences : la liste `notes` (jamais lue) est supprimée. Masters importants :
  un seul dictionnaire par logiciel (plus de liste parallèle `masters_by_id`),
  versions dédupliquées au moment du tri.
- Libellé d'un groupe = variante la plus courte, donc stable quand le parc
  évolue ; l'ancienne règle « variante la plus fréquente » changeait de libellé
  à chaque nouveau poste.
- CSV : neutralisation limitée aux quatre préfixes demandés (`= + - @`) et aux
  cellules de données, les en-têtes étant des constantes ;
  `licensed_without_info` somme directement les booléens.

**Tests**
- `tests/test_parc_reports.py` : +4 tests (variantes de nom regroupées sur les
  trois rapports, version vide en « Sans version », deux versions sur un même
  poste avec deux lignes CSV, neutralisation des formules CSV), 9 au total.
- Points mineurs de la revue : indicateurs de licences exprimés en logiciels
  (« Logiciels sous licence », « Logiciels à licence incomplète ») avec le
  détail par master dans la colonne Information ; cellules CSV commençant par
  `=`, `+`, `-` ou `@` neutralisées par une apostrophe à l'export ; requête des
  licences partagée entre le rapport et l'export ; accents rétablis dans
  `parc_reports.html`.
- Suite officielle : `python tests/run_all.py`, **28 modules, 171 tests OK**.

**Prochaine action**
- Enchaîner sur le rôle `technicien` de la suite 8 (colonne `role`, décorateur
  de permission, matrice testée).

## 2026-11-27 — FabInventory : journal d'audit des écritures (suite 8, première moitié)

**Fonctionnel**
- Nouvelle table versionnée `audit_log` (migration 6) : horodatage,
  utilisateur, action, type et identifiant de cible, libellé, résumé et IP.
- Écritures journalisées : import d'inventaire (compteurs du rapport de
  fusion), création/renommage/suppression de master, nouveau scan, suppression
  de scan, restauration et purge de la corbeille, flag logiciel, ajout /
  modification / cochage / suppression de checklist, application du pack
  minimal et entrées du pack, décision d'absence, changement de mot de passe
  et rétention du journal.
- Les résumés ne recopient ni les notes de licence ni les mots de passe :
  seuls des faits (booléens, type de licence, compteurs, ancien → nouveau nom)
  sont conservés.
- Page admin `/admin/journal` : filtres utilisateur / action / période,
  pagination par 100, export CSV (UTF-8 BOM, séparateur `;`) et réglage de la
  rétention (365 jours par défaut, 0 = illimité, maximum 3 650 jours).

**Revue risque**
- Journalisation dans la transaction de l'écriture : un échec de commit
  n'invente pas d'entrée. La purge de rétention s'exécute avant l'insertion
  pour ne jamais supprimer l'entrée courante.
- Aucune donnée sensible recopiée (test dédié avec une note de licence
  contenant un mot de passe).
- Lecture et export réservés aux admins (`@admin_required`), comme la
  corbeille. Les lectures publiques restent inchangées (suite 9 à décider).

**Tests**
- `tests/test_audit_log.py` (8 tests) : import et flag sans fuite de note,
  suppression/restauration/purge, renommage et suppression de scan, checklist
  et décision d'absence, paramètres sans mot de passe, filtres + CSV,
  rétention (30 jours et illimitée), accès réservé et non-régression.
- Suite officielle : `python tests/run_all.py`, **28 modules, 167 tests OK**.

**Reste à faire (même suite)**
- Rôle `technicien` (écritures inventaire autorisées, catalogue/paramètres
  interdits) et rôle lecture, avec matrice de permissions testée.

**Prochaine action**
- Ajouter la colonne `role` à `admin_users` et le décorateur de permission,
  puis couvrir les parcours technicien/administrateur en tests.

## 2026-11-27 — FabInventory : rapports parc, versions, licences et logiciels importants (suite 6)

**Fonctionnel**
- Nouvelle page `/rapports` (« Rapports parc ») adossée au dernier scan de
  chaque master inventorié : aucun scan ancien ni master de préparation
  n'entre dans les comptes.
- **Versions** : couple logiciel × version × nombre de masters, tri naturel
  des versions ; une version est marquée « ancienne » quand une version plus
  récente du même logiciel existe dans le parc, « dernière observée » sinon.
- **Licences** : logiciels marqués sous licence, type déclaré, masters
  concernés, badge « Sans information » quand un master n'a pas de type.
- **Logiciels importants** : flags `important`, masters, versions du dernier
  scan, licence et notes.
- Exports CSV (UTF-8 BOM, séparateur `;`) : `/rapports/export/licences.csv`
  avec la colonne `information_manquante`, et
  `/rapports/export/importants.csv` (master, version, catégorie, note,
  licence).

**Performance**
- Sur le parc synthétique (500 masters, 10 000 snapshots, 400 000 lignes
  d'index), `/rapports` passe de 1 663 ms à **153 ms** : jointure sur la vue
  remplacée par `IN (SELECT id FROM latest_snapshots)`, et agrégat global de
  `_parc_important_rows` remplacé par un `GROUP BY sf.id`. Export importants :
  40 ms.

**Tests**
- `tests/test_parc_reports.py` (5 tests) : agrégation sur le seul dernier
  scan, exclusion des scans anciens et des masters de préparation, licences
  sans information, logiciels importants et exports CSV, non-régression de
  `/` et `/sante`.
- Suite officielle : `python tests/run_all.py`, **27 modules, 159 tests OK**.

**Prochaine action**
- Suite 8 de la feuille de route : journal d'audit et rôle technicien.

## 2026-11-27 — FabInventory : import d'identité fiable, aperçu et rapport de fusion (suite 4)

**Fonctionnel**
- L'import ne se fie plus au seul `pcName` : pour un master existant, la série
  du dernier scan est comparée au fichier. Une série connue et différente
  (`SN-A` → `SN-B`) bloque l'import direct, avec un message explicite et le
  renvoi vers « Mettre à jour » sur la fiche du master. Le fabricant et le
  domaine sont signalés mais ne bloquent pas (poste renommé, changement de
  domaine) ; une valeur absente d'un côté n'est jamais traitée comme un écart.
- `/upload` propose un aperçu avant écriture : plan par fichier (création,
  mise à jour, identique ignoré, refusé pour identité, illisible), master
  cible, nombre de logiciels, écarts d'identité et avertissements de scan. Le
  plan est conservé dans un fichier temporaire à jeton ; la confirmation
  recalcule le plan sur l'état courant, ce qui évite un import sur une base
  modifiée entre-temps.
- L'aperçu ne coche rien par défaut : un conflit d'identité reste refusé. La
  case « poste réimaginé » est la seule façon d'accepter l'écart et d'importer
  comme mise à jour du master existant.
- Après import (direct ou confirmé), le dashboard affiche un **rapport de
  fusion** : masters créés, mis à jour, identiques ignorés, refusés pour
  identité, illisibles, snapshots écrits, avec le détail des dix premiers
  fichiers. Les parcours existants restent inchangés (import direct toujours
  en un POST, redirection vers `/`). La résolution du statut (identité,
  doublon, création ou mise à jour) est unique et rejouée juste avant
  l'écriture, jamais dupliquée entre l'aperçu et l'exécution. La mise à jour ciblée
  `/master/<id>/update`, vers laquelle renvoie un conflit, affiche le même
  écart d'identité avant confirmation et le rappelle après enregistrement,
  sans bloquer un poste réimaginé volontairement accepté.

**Tests**
- `tests/test_import_identity.py` (11 tests) : même identité, série différente
  refusée sans écriture, fabricant/domaine signalés sans blocage, aperçu sans
  écriture, confirmation du plan, jeton consommé non rejouable, conflit
  accepté en « poste réimaginé », doublon identique compté dans le rapport,
  confirmation après import concurrent re-résolue en mise à jour, avertissement
  d'identité sur la mise à jour ciblée et absence d'avertissement sans écart.
- Suite officielle : `python tests/run_all.py`, **26 modules, 154 tests OK**.

**Prochaine action**
- Suite 6 de la feuille de route : rapports parc (versions, licences,
  logiciels importants).

## 2026-11-27 — FabInventory : CI sur PR, migrations versionnées et parc 500 PC (suite 7)

**Fonctionnel**
- `init_db()` ne porte plus un empilement de `ALTER TABLE` : le schéma est une
  liste ordonnée et idempotente (`_SCHEMA_MIGRATIONS`, `SCHEMA_VERSION = 5`)
  enregistrée dans la table `schema_version` (`version`, `name`, `applied_at`).
  Une base vide ou v2.1.4 rejoue les étapes manquantes ; une base à jour n'en
  rejoue aucune. Le SQL des étapes est repris tel quel, sans changement de
  comportement pour les parcours validés.
- `tools/parc_scale.py` génère un parc synthétique déterministe (500 masters,
  10 000 snapshots, 400 000 lignes d'index par défaut) et mesure `/`, `/sante`,
  `/search`, `/api/software` et `/admin/masters`. Le budget SQL est la clé de
  la table `PAGES` (7, 5, 8, 6 et 9 requêtes, soit le nombre mesuré + 2) : une
  page sans budget ne peut pas être mesurée sans échec, et une requête ajoutée
  par master fait échouer le contrôle. Le seuil de temps est de 4 000 ms par
  page (`FABINVENTORY_MAX_MS` pour une machine plus lente). Le jeu n'est jamais
  committé.
- Nouveau workflow `.github/workflows/fabinventory-tests.yml` : suites sur
  push/PR touchant l'application, compilation des modules et des 31 templates,
  puis génération du parc et mesure des budgets.

**Tests**
- `tests/test_schema_migrations.py` (5 tests) : ordre sans trou, base vide,
  absence de rejeu sur base à jour, migration d'une base v2.1.4 sans perte,
  reprise d'un fichier sans `schema_version`.
- `tests/test_parc_scale.py` (4 tests) : volume généré (500 masters), pages
  critiques en 200, budget SQL fixe, seuil de temps.
- Trois tests de migration existants partent maintenant explicitement d'une
  base sans `schema_version` (`support.simuler_base_ancienne`), pour continuer
  à vérifier la migration et non le rejeu d'une base à jour.
- Suite officielle : `python tests/run_all.py`, **25 modules, 143 tests OK**.
- Mesure de référence (VM de développement, meilleure de deux passes) : `/`
  5 requêtes / 52 ms, `/sante` 3 / 43 ms, `/search` 6 / 436 ms,
  `/api/software` 4 / 6 ms, `/admin/masters` 7 / 954 ms sur 500 masters et
  10 000 snapshots. Budgets et seuil ont été vérifiés en négatif : budget
  abaissé à 2 et seuil à 1 ms déclenchent bien un échec.

**Prochaine action**
- Suite 6 de la feuille de route : rapports parc (versions, licences,
  logiciels importants).

## 2026-11-27 — FabInventory : couverture logicielle par normalisation et alias (suite 5)

**Fonctionnel**
- `_normalize_software_name()` : casse, accents, ponctuation, préfixe
  d'éditeur et suffixe d'édition/version retirés ; la comparaison reste exacte
  sur la clé, jamais sur une sous-chaîne.
- `software_index.software_name_norm` (migration + index) et table
  `logiciel_aliases` avec ajout/suppression depuis `/admin/logiciels`.
- `_software_masters_count()` et `_coverage_for_logiciels()` utilisent la clé
  normalisée ou un alias ; les identifiants `KB…` restent comparés comme jetons
  exacts. Le dashboard admin, `/admin/masters`, le catalogue admin et le portail
  professeur partagent la même couverture, limitée aux masters `inventory`.
  `_coverage_for_masters()` réutilise les mêmes termes pour les fiches master.
- Migration : `software_name_norm` repris en une passe (`executemany`), table
  `logiciel_aliases` recréée sur les bases existantes.

**Tests**
- `tests/test_software_coverage.py` : 10 tests, dont Java/JavaScript,
  Office/OpenOffice, Visual Studio/VS Code, Python/Python Launcher, alias admin,
  agrégation sans double comptage, identifiants KB et cohérence des compteurs
  entre dashboard, masters, catalogue et portail.
- Suite officielle : `python tests/run_all.py`, **23 modules, 134 tests OK**.

**Prochaine action**
- Suite 6 de la feuille de route : rapports parc (versions, licences,
  logiciels importants).

## 2026-11-27 — FabInventory : version du script, badges et SHA256 (suite 3)

**Fonctionnel**
- `CURRENT_SCRIPT_VERSION = "3.1.0"` : source applicative unique, alignée sur
  `$script:ScriptVersion` et vérifiée par test.
- Badge « scan avec un script ancien » sur la fiche master et dans `/sante`
  (version absente ou antérieure ; comparaison tolérante à `3.1` et `v3.1.0`).
  `/sante` affiche le nombre de postes concernés et renvoie vers le script.
- Le dashboard affiche la version courante et le SHA256 du `.ps1` servi ; le
  test compare l'empreinte affichée à celle du fichier téléchargé.

**Tests**
- `tests/test_script_version.py` : 5 tests (alignement constante/script,
  comparaison de versions, badge master, avertissement `/sante`, SHA256).
- Suite officielle : `python tests/run_all.py`, **22 modules, 124 tests OK**.

**Prochaine action**
- Recette Windows réelle du script (WMI, AppX, dialogue WinForms), puis suite 4
  (import d'identité) dès qu'un scan réel est disponible.

## 2026-11-27 — FabInventory : durcissement de SECRET_KEY

**Sécurité**
- `_is_strong_secret_key()` refuse les clés de moins de 32 caractères, les
  valeurs connues (`secret`, `changeme`, `tests`…) et les clés trop peu
  variées (moins de 10 caractères distincts) ou contenant un motif historiquement
  faible (`change-me`, `fabinventory-secret`).
- Une valeur refusée est traitée comme absente : un avertissement est journalisé
  (sans la valeur) et la clé aléatoire persistée dans `app_meta` est utilisée.

**Tests**
- `test_security_xss.py` : 12 tests, dont le remplacement d'une clé trop
  courte, connue ou faible et l'acceptation d'une clé d'environnement saine.
- Suite officielle : `python tests/run_all.py`, **21 modules, 119 tests OK**.

**Prochaine action**
- Suite 3 de la feuille de route : recette Windows reelle du script
  PowerShell (WMI, AppX, dialogue WinForms).

## 2026-11-27 — FabInventory : purge de la corbeille

**Fonctionnel**
- Action `POST /admin/trash/purge` (reservee aux admins, confirmation dans
  l'interface) : supprime definitivement les archives deja restaurees et
  celles de plus de 90 jours (`TRASH_RETENTION_DAYS`).
- La page Corbeille affiche le nombre d'archives purgeables et ne propose le
  bouton que si necessaire ; les archives recentes non restaurees restent
  intactes.

**Tests**
- `tests/test_trash_restore.py` : 5 tests, dont la purge (restauree + ancienne
  supprimees, recente conservee, donnees restaurees intactes) et le refus
  anonyme de la purge.
- Suite officielle : `python tests/run_all.py`, **21 modules, 118 tests OK**.

**Prochaine action**
- Suite 3 de la feuille de route : recette Windows reelle du script
  PowerShell (WMI, AppX, dialogue WinForms).

## 2026-11-27 — FabInventory : corbeille restaurable pour les suppressions

**Fonctionnel**
- Toute suppression de master ou de scan archive d'abord la ligne et ses
  dependances (scans, flags, checklist, absences) dans `deleted_items`, puis
  efface comme avant. Un master archive conserve tout son historique.
- Page `/admin/trash` (reservee aux admins) et action de restauration :
  les lignes sont reinserees avec leurs identifiants d'origine et l'index de
  recherche est reconstruit depuis `software_json`.
- Restauration refusee proprement si un master porte deja le meme nom, ou si
  le master d'un scan n'existe plus ; l'archive reste alors disponible.

**Tests**
- Nouveau module `tests/test_trash_restore.py` : 4 tests (restauration
  complete d'un master avec flags/absences/index, restauration d'un scan,
  refus sur conflit de nom, acces admin obligatoire).
- Suite officielle : `python tests/run_all.py`, **21 modules, 117 tests OK**.

**Prochaine action**
- Suite 3 de la feuille de route : recette Windows reelle du script
  PowerShell (WMI, AppX, dialogue WinForms).

## 2026-11-27 — FabInventory : écritures protégées par session admin

**Sécurité**
- `before_request` unique : toute écriture (POST/PATCH/DELETE) exige une
  session admin ; les pages redirigent vers `/admin/login`, les API répondent
  401. Restent publics : le portail professeur (token dédié) et `/api/compare`
  (POST en lecture seule).
- Clé de session : `SECRET_KEY` saine si fournie, sinon clé aléatoire générée
  et persistée dans `app_meta` ; les valeurs historiques connues sont
  ignorées. Le compose exige `FLASK_SECRET_KEY`.
- Compte admin : plus de `admin/admin`. `ADMIN_PASSWORD` fixe le mot de passe
  initial ; sinon mot de passe aléatoire écrit une fois dans
  `admin-initial-password.txt` (0600), supprimé au changement.
- Confirmations : les noms de masters et de logiciels passent par `data-confirm`
  et `confirm(this.dataset.confirm)` au lieu d'être concaténés dans le JS.

**Tests**
- `test_security_xss.py` : 11 tests, dont le refus anonyme de 13 routes
  d'écriture et de 2 API (401), les exemptions prof/comparaison, la clé
  persistée, le mot de passe aléatoire et les confirmations échappées.
- Suite officielle : `python tests/run_all.py`, **20 modules, 113 tests OK**.

**Prochaine action**
- Suite 2 de la feuille de route : filet anti-suppression (corbeille ou
  confirmation renforcée) avant les suppressions définitives.

## 2026-11-27 — FabInventory : smoke test reproductible des parcours critiques

**Tests**
- Nouveau module `tests/test_smoke_audit.py` : 9 tests sur base temporaire,
  sans réseau, couvrant 35 routes de lecture/API, la connexion admin et sa
  protection, l'import avec doublon, la mise à jour avec aperçu et
  confirmation, les flags, la roadmap et le pack minimal, l'édition et les
  suppressions en cascade, la recherche/export/comparaison, le portail
  professeur et le CRUD admin.
- Suite officielle : `tests/run_all.py`, **20 modules, 107 tests OK**.

**Choix**
- Les parcours d'écriture du smoke test utilisent une session admin, comme un
  technicien ; le refus anonyme sera couvert par les tests de la protection
  des écritures, pas par ce filet de sécurité.
- Revue de dedoublonnage : les regles de detail restent dans leurs modules
  dedies (`test_inventory_script` pour le fichier invalide,
  `test_software_followups` pour les decisions d'absence,
  `test_regressions` pour la validation des entrees, `test_fleet_insights`
  pour le contenu sante/reseau) ; le smoke ne garde que la chaine des parcours
  et la reponse des routes.

**Limites**
- Aucun test Windows réel (WMI, AppX, registre, dialogue WinForms) ; l'autotest
  PowerShell sous Linux reste la seule vérification disponible.

**Prochaine action**
- Valider la politique d'accès des écritures publiques avant d'implémenter la
  protection et ses tests de refus anonyme.

## 2026-11-26 — FabInventory : audit de validation avant publication

**Périmètre vérifié**
- Suite officielle : `FABINVENTORY_PWSH=/tmp/pwsh/pwsh ../../.venv/bin/python tests/run_all.py`,
  **19 modules, 98 tests OK**.
- Compilation de `app.py` et des **30 templates** Jinja ; parseur PowerShell
  et autotest `inventaire_master.ps1` v3.1.0 (4 logiciels, CSV, avertissement
  de mode autotest) : OK.
- Smoke tests sur base temporaire : 52 routes/endpoints publics et admin,
  connexion admin, catalogue/versions/plugins, wiki, professeurs, demandes,
  paramètres, roadmap et pack minimal, upload et mise à jour avec décisions,
  résolution automatique d'absence, recherche/export CSV, comparaison, flags,
  API FabSuite et suppression en cascade.
- Interface cloud : fiche master, file des absences et cockpit `/sante`
  affichés correctement ; aucune erreur applicative dans la console (seul
  `favicon.ico` renvoie 404, sans impact fonctionnel).

**Conclusion**
- Aucune anomalie bloquante ou régression détectée. Les fonctions critiques
  du parcours inventaire sont validées sur une base de démonstration ; les
  erreurs de payload constatées pendant l'audit étaient des erreurs du script
  de test, pas de l'application.

**Limites**
- La collecte Windows réelle (WMI, AppX, registre, dossiers, services et
  dialogue WinForms) reste à valider sur un poste Windows ; l'autotest Linux
  ne couvre que le parseur et la génération du rapport.

**Publication**
- Commit et push de la branche `main` effectués après validation.

## 2026-11-26 — FabInventory : suivi des absences de logiciels

**Fonctionnalité**
- Migration `software_followups` : le snapshot reste la vérité observée, tandis
  que la table porte les décisions et la file ponctuelle d'un master.
- Toute absence détectée entre deux scans est créée en `pending` (À vérifier).
- L’écran de mise à jour permet de choisir `intentional` (Retiré volontairement)
  ou `to_install` (À installer), avec conservation des choix lors d’un aperçu.
- `/master/<id>/absences` liste les absences actives, permet de changer une
  décision et sert de liste ponctuelle à installer.
- Un scan ultérieur qui retrouve le logiciel résout automatiquement le suivi ;
  un nouveau scan sans le logiciel ne crée pas de doublon.

**Vérification**
- `cd FabInventory/FabInventory && FABINVENTORY_PWSH=/tmp/pwsh/pwsh ../../.venv/bin/python tests/run_all.py` :
  **19 modules, 98 tests OK**.
- Nouveaux tests : statut par défaut, choix à installer, retrait volontaire,
  conservation des choix, résolution automatique et migration de la table.
- Templates compilés et routes de mise à jour, de suivi et de master vérifiées
  avec une base temporaire.

**Limites**
- La détection reste fondée sur les scans : une absence peut être un faux
  positif si la collecte est partielle ; les warnings sont affichés.
- Aucun commit, tag ni push effectué.

**Prochaine action** : valider le parcours sur un poste Windows réel, puis
  décider si les suivis « à installer » doivent être exportés ou regroupés dans
  une vue parc.

## 2026-11-26 — FabInventory : provenance, évolution et santé du parc (Lots A/B)

**Fonctionnalité**
- Les snapshots stockent `warnings_json`, `script_version`, `scan_schema` et
  `generated_at` ; la migration est idempotente et les anciens rapports restent
  lisibles.
- La fiche scan affiche la provenance du script et les avertissements ; la fiche
  master signale une collecte partielle.
- `/master/<id>/evolution` compare deux scans du même poste : logiciels,
  système, disques (seuil 10 Go / 15 %), réseau, services et avertissements.
- `/sante` agrège le dernier scan de chaque master : ancienneté, disques bas,
  collectes partielles, doublons IP/MAC ; `/reseau` fournit le registre des
  dernières interfaces connues.

**Vérification**
- `cd FabInventory/FabInventory && FABINVENTORY_PWSH=/tmp/pwsh/pwsh ../../.venv/bin/python tests/run_all.py` :
  **18 modules, 92 tests OK**.
- Nouveaux tests : métadonnées, ancien rapport, évolution entre scans, seuils
  disque, doublons réseau et pages santé/registre.
- Migration vérifiée sur une base au schéma ancien ; `/sante`, `/reseau`,
  `/master/<id>` et `/master/<id>/evolution` répondent en 200 avec des données
  de démonstration.

**Limites**
- Les alertes ne sont pas du temps réel : elles reflètent le dernier scan.
- Les services ne sont collectés que s'ils sont `Running` + `Auto`.
- Validation Windows réelle (WMI/AppX/WinForms) toujours en attente.
- Aucun commit, tag ni push effectué.

**Prochaine action** : valider le script sur un poste Windows, puis décider du
  Lot C (collecte des états de services et baseline par salle/modèle).

## 2026-11-26 — FabInventory : revue de simplification du Lot 6

**Fonctionnalité**
- Script : suppression d'une liste de chemins de registre morte, appel CIM
  mutualisé, quota réel du scan des dossiers, comptage unique des catégories.
- JSON : une seule validation, déplacée avant les écritures pour ne pas laisser
  de HTML/CSV partiels en cas d'échec ; contrôle du schéma et du nombre de
  logiciels conservé.
- CSV : branche Windows PowerShell 5.1 conservée pour `-NoTypeInformation`,
  car PowerShell 7 le signale comme obsolète ; sortie PS 7 vérifiée sans
  avertissement.
- FabInventory : helper `_insert_snapshot` commun à l'upload et à la mise à
  jour d'un master ; suppression du calcul `scan_date_iso` dupliqué.

**Vérification**
- `cd FabInventory/FabInventory && FABINVENTORY_PWSH=/tmp/pwsh/pwsh ../../.venv/bin/python tests/run_all.py` :
  **17 modules, 89 tests OK**.
- Parseur PowerShell 7.7, autotest `-SelfTest`, CSV BOM/header et parcours
  `/master/<id>/update` vérifiés sous Linux.
- `PSUseCompatibleSyntax` PSScriptAnalyzer pour 5.1 et 7.0 : aucune erreur de
  syntaxe ; les avertissements restants sont des `Write-Host` et des `catch`
  volontairement best-effort.

**Limites**
- WMI, AppX et dialogue WinForms restent à valider sur un poste Windows réel.
- Aucun commit, tag ni push effectué.

**Prochaine action** : exécuter la checklist Windows sur un poste de test, en
  particulier WMI/AppX et le dialogue de sauvegarde.

## 2026-11-26 — FabInventory : script d'inventaire unifié (Lot 6)

**Fonctionnalité**
- `static/downloads/inventaire_master.ps1` devient le script unique : collecte
  système, disques, réseau, services automatiques et logiciels (registre,
  AppX, dossiers), puis produit un HTML autonome et un CSV.
- JSON `schema: 3` sérialisé par `ConvertTo-Json`, avec `system`, `disks`,
  `network`, `services`, `warnings` et `software`; les `<` sont échappés en
  `\u003c` pour ne jamais fermer le bloc `</script>`.
- Options `-OutputPath`, `-OutputDirectory`, `-NoGui`, `-SelfTest`,
  `-SkipAppx`, `-SkipFolderScan`, `-SkipServices`; les erreurs WMI/AppX/dossier
  sont non bloquantes et visibles dans le rapport.
- Rapport HTML autonome rendu depuis le JSON (recherche, filtres, notes,
  impression, comparaison), sans dépendance CDN.
- FabInventory lit en priorité le JSON enrichi, stocke `services_json` et
  conserve le repli labels/tableaux HTML pour les anciens rapports.
- Lanceur `.bat` durci : UTF-8, vérification de PowerShell, `-STA`, arguments
  transmis et code de sortie.

**Vérification**
- `cd FabInventory/FabInventory && FABINVENTORY_PWSH=/tmp/pwsh/pwsh ../../.venv/bin/python tests/run_all.py` :
  **17 modules, 88 tests OK**.
- Parseur PowerShell 7.7 et autotest `-SelfTest` exécutés sous Linux ; JSON
  relu, noms avec guillemets/`</script>` et accents vérifiés.
- Rapport autotest ouvert dans le navigateur cloud : rendu, disques, réseau,
  services, recherche et comparaison vérifiés ; aucune erreur applicative.

**Limites**
- La collecte réelle WMI/AppX et le dialogue de sauvegarde n'ont pas pu être
  exécutés sous Linux : validation manuelle Windows indispensable.
- `usb_v3/` reste l'ancien emplacement de distribution ; le script servi par
  l'application est la source de référence.

**Prochaine action** : exécuter le script sur un poste Windows (admin), vérifier
  AppX/WMI, le dialogue de sauvegarde et l'import du HTML dans FabInventory.

## 2026-11-26 — FabInventory : consolidation des lots 0 à 8

**Fonctionnalité**
- Dernier scan unique : `scan_date_iso`, vues `snapshot_keys` et
  `latest_snapshots`, remplacement des choix `created_at`/`scan_date` dans
  l'accueil, la fiche master, l'admin, la comparaison, l'export et la recherche.
- Identité : `pc_name_key` (casse/espaces), fusion des doublons existants,
  index unique par workflow, réimports identiques ignorés par empreinte.
- Catégories/couverture : la fiche master utilise la catégorie de l'index ;
  `/api/category-stats` et `_software_masters_count` ne comptent que le dernier
  scan.
- Intégrité : clés étrangères actives, seeds uniques via `app_meta`, WAL,
  auto-réparation d'un index partiel, `/healthz`.
- Sécurité : `admin_required` sur le reindex, validation des entrées API,
  cookies `SameSite=Lax`, alerte mot de passe admin par défaut, échappement
  des rendus JS et des noms de fichiers CSV.
- Finitions : guides Markdown rendus via marked + DOMPurify, disques/réseau
  importés depuis les tableaux HTML, catégorie dans la recherche, tri naturel
  des versions/dates, RAM décimale.
- Garde-fous : 8 nouveaux modules de tests, compilation de tous les templates,
  invariants de schéma, découverte automatique par `tests/run_all.py`.

**Vérification**
- `cd FabInventory/FabInventory && ../../.venv/bin/python tests/run_all.py` :
  **16 modules, 78 tests OK**.
- `git diff --check` et compilation Python à vérifier avant commit.

**Limites**
- Lot 6 non livré : le script PowerShell unique et le JSON enrichi exigent un
  test manuel Windows ; aucun `pwsh` n'est disponible ici.
- Les écritures inventaire publiques (upload, flags, roadmap) restent ouvertes :
  la politique d'accès doit être validée avant de les protéger.
- Aucun commit, tag ni push effectué.

**Prochaine action** : relire le diff, valider les pages dans un navigateur,
  puis committer le lot ; traiter le Lot 6 sur un poste Windows.

## 2026-11-26 — PretGo : retour avec état constaté

**Fonctionnalité**
- Au retour complet, un état par prêt (Disponible / En réparation / Hors
  service) et un motif facultatif (200 caractères) s'appliquent à tous les
  objets du prêt ; sans choix, le matériel redevient disponible comme avant.
- Retour partiel : même choix par objet dans la fiche du prêt, sans toucher
  aux autres objets ; le dernier objet rendu clôture le prêt.
- Retour en masse : inchangé, il ignore tout état fourni et remet disponible.
- Le motif est conservé pour « En réparation » et « Hors service », effacé
  quand le matériel redevient disponible ; `etat_modifie_at` est horodaté et
  l'encart « Dernier état constaté » apparaît dans l'historique du matériel.
- Vocabulaire unifié sur le trio déjà utilisé par Fabtrack : les anciens
  libellés `en_panne`/`reforme` sont convertis au démarrage en
  `en_reparation`/`hors_service` (migration idempotente).
- Un matériel en réparation ou hors service n'est plus proposé aux
  réservations (les listes et `_stock_capacities` excluent en_reparation,
  hors_service et les anciens libellés, tout en comptant toujours les
  matériels prêtés) ; le scan affiche l'état constaté.

**Vérification**
- `tests/test_retour_etat.py` : 12 tests — retour complet avec motif, défaut
  disponible, état invalide, retour partiel isolé, clôture au dernier objet,
  masse sans état, capacité de réservation, scan, listes et fiche, historique,
  migration des colonnes et conversion des anciens libellés.
- Suite PretGo : 75/75 OK.

**Version** : 1.11.4.

**Prochaine action** : valider, puis pousser sur `main` pour laisser Auto
  release créer `pretgo-v1.11.4` ; en cas d'erreur de saisie, rouvrir la fiche
  du matériel et le repasser disponible.

## 2026-11-26 — FabBoard : missions dépendantes d'un service masquables

**Fonctionnalité**
- Le widget « Missions Fabtrack » reçoit une option « Afficher les missions
  dépendantes d'un service », cochée par défaut. Décochée, elle retire des
  colonnes les missions rattachées à un service Fabtrack, celles du widget
  « Dépendances externes ».
- Intérêt : sur une installation à un seul écran, les deux widgets peuvent
  coexister sans doublon ; sans l'option, l'affichage reste identique.
- Détection commune avec les dépendances externes : `service_id`, puis
  `depend_service_externe`, puis `service_nom` (payloads anciens, service
  supprimé). Filtre appliqué avant le regroupement, donc compteurs justes.
- Option proposée dans le formulaire du widget canonique `fabtrack_missions`
  et dans son alias legacy `missions`.

**Vérification**
- Pilote Node `tests/js/missions_widget_check.js` + 10 tests Python : défaut
  (tout affiché), option active/inactive, valeurs `"0"`/`"false"`, service
  supprimé sans nom, colonne « Terminé », présence de l'option dans
  `slides.js` pour les deux codes.

**Version** : 3.9.1.

**Prochaine action** : pousser sur `main` pour laisser Auto release créer
  `fabboard-v3.9.1`, puis tester les deux widgets sur un écran unique.

## 2026-11-26 — PretGo : préparation de 1.11.3

**Notes**
- Purge des rappels réversible : les lignes de blocage retirées sont
  archivées dans `rappels_email_log_archive` avec leurs colonnes d'origine,
  la date d'archivage et le motif, pour une restauration SQL.
- L'archive est créée par `init_db()` et remplie par un `INSERT ... SELECT`
  avant le `DELETE` ; les tests vérifient les colonnes et la restauration
  complète. Notes couvrant 70f4c92 et c5e6674.

**Contrôles**
- `APP_VERSION = "1.11.3"` et tête des notes `1.11.3` ; README/changelog
  régénéré (25 versions).
- `release_notes_gen --check` OK (`pretgo-v1.11.2`),
  `changelog_gen --check` OK et `release_publish --check` OK.
- 63 tests PretGo OK (`python3 -m unittest discover -s tests`), plus 4 tests
  de métadonnées OK (version/notes, liens, semver, unicité). Le contrôle
  « dernier tag vs version » reste rouge avant le tag, attendu.

**Prochaine action** : lors de la publication, créer le tag
  `pretgo-v1.11.3` via Auto release, puis vérifier la release et le lien
  de notes. Aucun tag ni push effectué pour l'instant.

## 2026-11-26 — FabBoard : layouts variés et tailles personnalisables

**Fonctionnalite**
- Sept nouveaux gabarits : grand gauche + 3 droite, grand droite + 2
  gauche, grilles 4x1, 4x2 et 3x3, grand haut + 4 bas, barre gauche +
  grille 2x2. Les dix gabarits existants sont inchanges.
- Outil « Ajuster » dans l'apercu : des separateurs permettent de modifier
  a la souris la largeur des colonnes et la hauteur des lignes. Sauvegarde
  automatique par slide et bouton de reinitialisation.
- Stockage optionnel dans `slides.layout_config_json` (defaut `{}`). Sans
  reglage, les pistes restent egales et le ratio `layout_ratio` historique
  des layouts `large_top_*` continue de s'appliquer. La migration est
  idempotente et ne modifie aucun layout existant.

**Verification**
- 88 tests FabBoard OK, dont 8 tests dedies aux layouts (migration d'une
  base ancienne, normalisation API, configuration partielle, refus des
  valeurs invalides, reset au changement de gabarit, geometrie des nouveaux
  layouts) et 1 test JS permanent du ratio/des axes personnalises.
- Navigateur : 17 gabarits dans le selecteur ; glisser d'une colonne de
  0.5 a 0.6138 sauvegarde cote API ; reset a `{}` ; dashboard applique
  `0.6fr 0.2fr 0.2fr` et `0.7fr 0.3fr` sans erreur visible.

**Version** : 3.9.0 ; la 3.8.13 préparée juste avant reste une version
  intermediaire du meme lot, sans tag ni release.
- Revue : ajuster une colonne ne fige plus les hauteurs de lignes ; le ratio
  `layout_ratio` des gabarits `large_top_*` reste applique tant que les lignes
  ne sont pas ajustees.

**Prochaine action** : committer le lot et taguer `fabboard-v3.9.0` ;
  conserver les gabarits existants et tester les prochains ajouts avec une
  base migree, pas seulement une base neuve.

## 2026-11-26 — FabBoard : pas de tags retroactifs pour 3.8.3 a 3.8.11

**Decision**
- Ne pas creer les tags/releases 3.8.3 a 3.8.11 : ces versions sont des
  etapes internes du lot publie sous `fabboard-v3.8.12` le 2026-11-25.
- Regle : seules les versions effectivement publiees recoivent un tag et une
  release ; une entree sans tag reste dans l'historique sans lien `url`.
- 3.8.13, préparée après ce lot, reste elle aussi intermédiaire et sera
  livree avec 3.9.0.

**Verification**
- GitHub : tags/releases `fabboard-v3.8.1`, `v3.8.2` et `v3.8.12` ; aucune
  3.8.3 a 3.8.11. `origin/main` (f44f1b3) porte le lien de 3.8.12.
- Les entrees 3.8.3 a 3.8.11 de `release-notes.json` n'ont aucun `url`.
- Tag `fabboard-v3.8.12` recupere localement depuis le depot distant.

**Prochaine action** : conserver cette regle pour les prochains lots, sans
  taguer retroactivement les versions intermediaires.

## 2026-11-26 — FabBoard : timer lisible dans une cellule 3 colonnes

**Probleme**
- Grille `grid_3x2` (cellule de 1/3 de largeur) : en portrait et portrait
  inverse, le timer debordait de 1 a 2 px a 1440/1366/1280, et les libelles
  des unites etaient comprimes (`scrollWidth > clientWidth`).

**Correctif**
- `timer.html` : sous 300 px de largeur de widget, `.timer-display` passe en
  grille 2x2 sans separateurs, avec des unites sans `min-width` et un padding
  reduit. `container-type: inline-size` sur `.widget-timer` ; au-dela de
  300 px, le rendu sur une ligne reste inchange.

**Verification navigateur**
- 3x2 : 1920/1440/1366/1280 en portrait et portrait inverse, aucun
  debordement. Mode 2x2 actif a 253/239/223 px ; une ligne a 343 px.
- Regression 2x2 : 1280/1366/1440 portrait et 1920 paysage, aucun
  debordement, mode une ligne conserve.
- Meteo : aucun debordement dans les memes cellules.
- 79 tests FabBoard OK ; slide de test supprimee, ordre [2,3] et orientation
  portrait restaures.

**Prochaine action** : integrer ce correctif au lot 3.9.0 ; la 3.8.13 reste
  intermediaire et n'est pas taguée.

## 2026-11-26 — FabBoard : cache-busting de tous les assets locaux

**Perimetre**
- `style.css`, `utils.js`, `slides.css`, `parametres.js` et les copies locales
  de Bootstrap n'avaient aucun parametre de version ; seul `slides.js` avait
  ete corrige en 3.8.7.

**Correctif**
- Tous les CSS/JS locaux references par les templates portent
  `?v={{ app_version }}` : base, dashboard, slides, parametres et Bootstrap.
- Le test `test_assets_locaux_charges_avec_la_version` remplace le test limite
  a `slides.js`. Il parcourt `/`, `/ecran/2`, `/slides`, `/parametres` et
  `/medias`, verifie chaque balise `<script src>` et `<link rel="stylesheet">`
  servie par `/static`, puis rejoue le rendu avec `app_version=9.9.9-test`
  pour prouver que toutes les URL changent.

**Revue risque**
- [FAIBLE] Les assets Bootstrap sont desormais versionnes avec l'application :
  leur cache est invalide a chaque version, sans impact fonctionnel.
- [FAIBLE] Le test fige la liste des CSS/JS attendus : ajouter un asset impose
  de l'ajouter a `assets_attendus`, sinon le test echoue volontairement.
- Aucun changement de comportement applicatif ; seules les URL de cache
  changent.

**Tests / verification** : 79 tests FabBoard OK, `git diff --check` OK ;
  pages `/`, `/ecran/2`, `/slides`, `/parametres`, `/medias` en HTTP 200 avec
  tous les CSS/JS en `?v=3.8.12`. Version applicative d'alors (3.8.12), pas
  de commit, tag ni release.

**Prochaine action** : integrer ce correctif au lot 3.9.0 ; les notes 3.8.13
  restent dans l'historique comme etape intermediaire.

## 2026-11-25 — FabBoard : audit des versions 3.8.3 a 3.8.12

**Perimetre**
- Tout le travail non commite depuis `fabboard-v3.8.2` : `--lw` en portrait,
  missions terminees (statuts et date civile), lisibilite du widget
  dependances, defilement automatique et sa conservation au refresh, cache de
  `slides.js`, filtre de services, ecran de pause sans `container-type`.

**Revue risque**
- [MOYEN] `.github/workflows/tests.yml` etait modifie localement pour ne plus
  tourner qu'apres `Auto release` : les push et pull request n'etaient plus
  couverts, alors que le workflow commite (2026-11-22) les couvre en excluant
  `test_release_versions.py` du push. Fichier restaure a HEAD ; la suite racine
  hors tags repasse (304 tests).
- Aucun defaut applicatif trouve : geometrie, cache, filtre, missions
  terminees et defilement se comportent comme documente.

**Verification navigateur** (1920x1080 et 1440x810, portrait/paysage, ecran 2)
- Widgets : aucun debordement horizontal/vertical ; horloge 120/86,4 px,
  texte 76,8/60,48 px, dependances 18,24/14 px (planchers en portrait) ;
  `--lw` = 19,2/10,8 px.
- Pause texte : overlay fixed 1920x1080, centre, `container-type: normal`,
  padding 76,8/43,2 px, titre 129,6/97,2 px ; mode image : overlay block,
  image 100 % `object-fit: cover`, texte masque.
- Missions terminees : 16 missions avec l'option, « Historique 2025 » badge
  « Termine », date neutre 15 nov., aucun « En retard ».
- Filtre : `Imprimerie` -> 2 missions ; `Zorglub` -> message court ; config
  restauree (15 missions, groupes CMIL 5 / Rectorat 4).
- Defilement : 510/457 px, 0 -> 53 px, refresh a 53 -> 53, puis 0 -> 53 ;
  barre masquee. `slides.js?v=3.8.12` et option `inclure_terminees` presentes.

**Tests / verification** : 79 tests FabBoard OK, 23 widget, 304 racine hors
  tags, `smoke_test_apps.py --only FabBoard` OK, `node --check`, `py_compile`,
  `git diff --check`, `changelog_gen --check`, `release_notes_gen --check`.

**Limites** : meteo et timer absents de la slide de test (conversion CSS
  verifiee au code) ; mode video de la pause non joue faute de fichier video ;
  `utils.js` et le CSS de base restent sans cache-busting (risque latent, hors
  perimetre de 3.8.7) ; le 403 de `/static/manifest.json` ne concerne que le
  proxy de preview (200 en local). La CI GitHub n'est pas executable ici.

**Prochaine action** : ajouter `FabBoard/tests/js/` et
  `test_dependances_widget_js.py` au commit, puis taguer `fabboard-v3.8.12`.

## 2026-11-25 — FabBoard : defilement conserve a travers les refresh

**Probleme**
- `FabBoardStore.fetchAll()` dispatche `fabboard:refresh` a chaque cycle (30 s
  par defaut, 300 s sur cette instance). Le widget dependances reecrivait la
  liste puis appelait `demarrerDefilement()`, qui remettait `scrollTop = 0` et
  relancait le minuteur : la page 2 etait ramenee en page 1 a chaque refresh.

**Correctif**
- `render()` compare le HTML produit au precedent et ne touche au DOM que s'il
  change (`appliquerListe`) ; `refresh()` ne relance le minuteur que si le
  contenu a change ou si le minuteur s'etait arrete. Meme contenu = page
  courante et phase du minuteur conservees ; contenu different = page 1.

**Verification**
- Slide 1920x1080 paysage : page 2 a 52,8 px, refresh manuel -> 0 avant le
  correctif, 52,8 apres. Deux cycles reels de refresh (intervalle 10 s) et deux
  tours de defilement : 53 -> 53 -> 0 -> 53, toutes les pages atteintes.
- Pilote Node : 700/500 px, pages [0, 200] ; refresh a 200 -> 200 sans
  reecriture ni minuteur recree ; changement de contenu -> 0, une reecriture,
  minuteur relance.

**Tests** : 23 tests dependances OK, suite FabBoard OK.

**Prochaine action** : taguer `fabboard-v3.8.12` au push.

## 2026-11-25 — FabBoard : ecran de pause sans container-type

**Revue**
- `container-type: inline-size` sur `.override-overlay` n'a casse ni le
  `position: fixed`, ni le centrage flex, ni les modes image/video (geometrie
  identique), mais il ajoutait un containment layout/style/inline-size, un
  containing block pour d'eventuels descendants fixed et un contexte
  d'empilement, pour seulement fournir `cqw`.
- Le repli `vw` (double declaration) ne servait qu'aux navigateurs sans `cqw` ;
  or FabBoard repose deja sur les variables CSS : `var(--lw, 1vw)` couvre ce
  cas, et `--lw` vaut deja 1vh en portrait.

**Correctif**
- `.override-overlay` n'est plus un conteneur de requete. Le texte de pause
  utilise `calc(n * var(--lw, 1vw))` comme les widgets (padding 4, inner 90,
  titre 6, badge 1,6, message 2,4, reprise 2,1). Les 7 doubles declarations
  vw/cqw sont supprimees.

**Verification navigateur**
- Avant/apres identiques : portrait 1920x1080 (padding 43,2 px, titre 97,2 px,
  badge 25,92, message 38,88, reprise 34,02, inner 972 px), paysage (76,8 /
  129,6 / 26,4 / 48 / 40,8 / 1400), portrait inverse et 1440x810 portrait.
- Overlay : `position: fixed`, 1080x1920 locaux (1920x1080 a l'ecran), z-index
  1000, texte centre dans les deux axes. Modes image et video : 1920x1080,
  `object-fit: cover`, texte masque. Captures portrait et paysage.

**Tests / verification** : 77 tests FabBoard OK, `changelog_gen --check` et
`release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.11` au push.

## 2026-11-25 — FabBoard : filtre de services simplifie (widget dependances)

**Revue**
- Le filtre partiel fonctionnait, mais la normalisation etait dupliquee :
  `sansAccents` (services) a cote de `normaliser` (statuts, groupes), plus un
  remplacement `é/è` ad hoc dans `estTerminee`.
- Le message sans resultat listait jusqu'a 8 services connus : long sur une TV
  en portrait, pour une information deja portee par le panneau Slides
  (« saisie partielle acceptee »).

**Correctif**
- Un seul `normaliser` (NFD sans diacritiques, trim, minuscules) sert aux
  services, aux statuts et aux regroupements ; `sansAccents` et le remplacement
  `é/è` disparaissent. `serviceRetenu` reste une comparaison de sous-chaine
  normalisee.
- Le message sans resultat est de nouveau court : « Aucune mission en attente
  des services selectionnes ». `servicesConnus` est supprime.

**Tests**
- 6 scenarios de filtre ramenes a 3, avec une fixture de missions partagee :
  partiel + plusieurs services + accents oublies (une passe), noms complets
  (rendu identique), aucun resultat (etat vide).
- `services_vide` et son test sont supprimes : le filtre vide est deja exerce
  par les scenarios sans config `services` (missions terminees, retard).
- Suite FabBoard : 77 tests OK.

**Tests / verification** : 77 tests OK, `changelog_gen --check` et
`release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.10` au push.

## 2026-11-25 — FabBoard : echeances du widget dependances sans decalage de fuseau

**Defaut**
- `echeanceHtml` construisait la date avec
  `new Date(String(mission.date_echeance).slice(0, 10))` : « 2026-11-15 » etait
  lue a minuit UTC, soit le 14 novembre a 19 h a New York. Le badge affichait
  donc « 14 nov. » a l'ouest de Greenwich, et le decompte « En retard (Nj) »
  pouvait glisser d'un jour.

**Correctif**
- `dateLocale(valeur)` : une date `YYYY-MM-DD` est une date civile, construite
  avec `new Date(annee, mois - 1, jour)` dans le fuseau du navigateur. Les
  composantes sont verifiees (une date invalide reste invalide au lieu d'etre
  normalisee), et un format inattendu garde l'ancien repli `new Date(texte)`.
- `echeanceHtml` utilise cette date pour le badge et pour le calcul des jours.

**Tests**
- 2 scenarios a date fixe dans le pilote Node : `2026-11-15` terminee et
  `2099-11-15` active.
- 2 tests unittest rejouent le pilote avec `TZ=America/New_York` et exigent
  « 15 nov. » (et non « 14 nov. »). Verifie sur l'ancienne lecture UTC : les
  deux rendus donnent « 14 nov. », les tests echouent donc sans le correctif.
- Suite FabBoard : 80 tests OK.

**Tests / verification** : 80 tests OK, `changelog_gen --check` et
`release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.9` au push.

## 2026-11-25 — FabBoard : filtre de services partiel (widget dependances)

**Defaut**
- Le filtre `services` du widget « Dependances externes » comparait le nom
  exact : `servicesFiltre.indexOf(normaliser(mission.service_nom))`. Une saisie
  « Imprimerie » ne trouvait donc pas « Imprimerie municipale » et la liste
  restait vide, sans explication.

**Correctif**
- `serviceRetenu(nom)` : comparaison en sous-chaine sur le nom sans accents ni
  casse (`sansAccents` + `toLowerCase`). Un nom complet reste un sous-chaine de
  lui-meme, donc le comportement des noms complets ne change pas ; plusieurs
  saisies separees par des virgules se cumulent ; un filtre vide affiche tout.
- Quand le filtre ne correspond a rien, le message d'attente ajoute
  « — services disponibles : … » (max 8 noms, deduits des missions chargees).
- Libelle du champ dans `slides.js` : « … vide = tous ; saisie partielle
  acceptee ».

**Tests**
- 6 scenarios ajoutes au pilote Node : partiel, nom complet (rendu identique au
  partiel), multi partiel, accents oublies, filtre vide, filtre inconnu (les
  services connus sont listes). Suite du widget : 22 tests OK.

**Verification navigateur** (payload reel, source 1)
- `services: 'Imprimerie'` -> 2 missions, groupe « Imprimerie municipale » (0
  avant le correctif) ; `'Imprimerie municipale'` -> rendu identique.
- `'cmi, ville'` -> 6 missions (CMIL 5, Ville de Nancy 1).
- `'Zorglub'` -> message « Aucune mission en attente des services selectionnes
  — services disponibles : CMIL, Rectorat, Imprimerie municipale, CAF, Ville
  de Nancy ».

**Tests / verification** : 78 tests FabBoard OK (dont 22 sur le widget),
`changelog_gen --check` et `release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.8` au push.

## 2026-11-25 — FabBoard : reglage « missions terminees » invisible dans Slides

**Defaut**
- Le widget « Dependances externes » offert dans le panneau de configuration
  n'affichait pas le reglage « Inclure les missions terminees » (impossible de
  demander le masquage des missions finies, contrairement au widget
  « Missions »).
- Cause : `templates/slides.html` chargeait `slides.js` avec un numero de cache
  fige (`?v=20260308-no-tenor`), anterieur a l'ajout du reglage. Un navigateur
  ayant deja ouvert la page Slides gardait son ancien script, donc l'ancien
  panneau. `dashboard.html` utilisait deja `?v={{ app_version }}`.

**Correctif**
- `slides.html` : `?v={{ app_version }}`, comme le dashboard. Chaque version
  invalide le cache du script et des options du panneau.
- Aucun changement de comportement du widget : `inclure_terminees` etait deja
  lu (booleen, `1`, `"1"`), decoche par defaut, missions terminees masquees.

**Tests**
- `test_page_slides_charge_le_script_avec_la_version` : tous les scripts
  `js/*.js` de `/` et `/slides` portent `?v=<APP_VERSION>`.
- `test_panneau_dependances_propose_de_masquer_les_terminees` : le bloc
  `fabtrack_dependances` de `slides.js` contient la case `inclure_terminees`
  avec `default: false`.

**Verification navigateur**
- Panneau ouvert sur la slide « Ecran 1 — test » : case decochee ; cochee +
  sauvegarde -> le dashboard affiche « Historique 2025 » (16 missions) ;
  decochee + sauvegarde -> mission masquee (15 missions), config finale
  `{nombre_max: 6}` inchangee.

**Tests / verification** : 72 tests FabBoard OK, `changelog_gen --check` et
`release_notes_gen --check` OK, page `/slides` sert bien `slides.js?v=3.8.7`.

**Prochaine action** : taguer `fabboard-v3.8.7` au push.

## 2026-11-25 — FabBoard : defilement automatique du widget « dependances »

**Defaut**
- En cellule 2x2, la liste depassait la cellule et defilait en interne
  (`overflow-y: auto`), mais rien ne fait defiler une TV : les groupes situes
  sous la ligne de flottaison n'etaient jamais vus, et la derniere mission
  restait coupee en bas.

**Correctif**
- Defilement automatique par pages : `pagesDeDefilement(contenu, visible,
  bornes)` place chaque page sur le haut d'un element (groupe, mission, ligne
  « et N autres »), avance d'une page toutes les 10 s, puis revient en haut.
  Aucun minuteur ne demarre quand le contenu tient dans la cellule.
- Le calcul est refait a chaque tick : un changement de donnees ou de taille
  de cellule ne laisse pas de pages obsoletes ; le minuteur s'arrete si le
  widget est detache du DOM.
- `refresh()` redemarre le defilement (donc pas de minuteur en double) ; la
  barre de defilement est masquee (`scrollbar-width: none` + `::-webkit-scrollbar`).

**Tests**
- `pagesDeDefilement` exposee sur `window.FabBoardDependances` pour le pilote
  Node ; 8 tests ajoutes (contenu qui tient, hauteur visible nulle, sans borne,
  alignement sur les elements, bornes desordonnees, progression et bas
  atteint, cas reel 510/457 px). Suite du widget : 15 tests OK.

**Verification navigateur** (slide 2x2, paysage 1920x1080, 6 missions)
- Pages calculees [0, 53] avec un contenu de 510 px pour 457 px visibles ;
  `scrollTop` releve toutes les 2 s : 0 pendant 10 s, 53 pendant 10 s, puis
  retour vers 0. La 6e mission, coupee jusqu'ici, est entierement visible sur
  la page 2. `scrollbar-width` calcule a `none`.
- Une borne a moins de 20 % de la hauteur visible ne cree plus de page quasi
  identique (releve intermediaire a 25 px avant la regle).

**Tests / verification** : 70 tests FabBoard OK (dont 16 sur le widget),
`changelog_gen --check` et `release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.6` au push.

## 2026-11-25 — FabBoard : lisibilite du widget « dependances » sur TV

**Defaut**
- A l'echelle 1 (aucune classe `widget-scale-*`, donc `--ws = 1`) sur une TV
  1920x1080, le widget heritait de tailles en `rem` pensees pour un ecran de
  bureau : titre de mission 11,5 px (0,72rem), badge 8,8 px (0,55rem), etape
  9,6 px. Illisible a distance, il fallait passer l'echelle du widget a 1,5.

**Correctif**
- Les six tailles de texte du widget passent sur la largeur logique de l'ecran
  avec des bornes : `clamp(14px, calc(0.95 * var(--lw, 1vw) * var(--ws, 1)), 40px)`
  pour le titre, 0,78 pour l'etape, 0,68 pour les badges, 0,7 pour le titre de
  groupe et 0,72 pour la ligne « ... et N autres ».
- A 1920x1080 en echelle 1 : titre ~18,2 px, etape ~15 px, badges ~13,1 px.
  Les echelles 1,25 a 4 restent multiplicatives via `--ws`.

**Verification navigateur** (CSS/JS servis en 3.8.5)
- Vraie slide 2x2 (widget en position 3, `nombre_max: 6`), paysage 1920x1080,
  echelle 1 : titre 18,2 px, etape 15 px, badges 13,1 px, titre de groupe
  13,4 px, `scrollWidth == clientWidth` (aucun debordement horizontal).
- Echelles verifiees dans la slide : 1,5 x titre 27,4 px / badge 19,6 px ;
  2 x titre 36,5 px / badge 26,1 px. Le produit `--lw * --ws` est bien
  multiplicatif.
- 1440x810 : planchers appliques (titre 14 px, etape 12 px, badges 11 px),
  toujours aucun debordement horizontal.
- Contrepartie assumee : la liste defile (510 px de contenu pour 457 px
  disponibles) et la 6e mission configuree est partiellement visible.

**Tests / verification** : 61 tests FabBoard OK, `changelog_gen --check` et
`release_notes_gen --check` OK.

**Prochaine action** : taguer `fabboard-v3.8.5` au push.

## 2026-11-25 — FabBoard : missions terminees du widget « dependances »

**Defaut**
- Avec « Inclure les missions terminees », une mission terminee s'affichait
  « A faire » avec une echeance « En retard (10j) ». Reproduit dans le pilote :
  des que le statut n'est pas exactement `'termine'` (`'Termine'`, `'termine'`
  accentue, ou payload anterieur sans `statut` mais avec `completed_at`), le
  widget retombait sur « A faire » et calculait l'echeance comme une mission
  active.
- Meme avec le statut exact, l'echeance etait purement masquee au lieu d'etre
  affichee en neutre.

**Correctif**
- `estTerminee()` : statut normalise (casse, accents, `done`/`completed`) et
  repli sur `completed_at` quand le statut est absent ; utilise par le filtre,
  le badge et l'echeance.
- `echeanceHtml(mission, terminee)` : pour une mission terminee, date affichee
  en style `ech-ok`, sans « En retard » ni « Aujourd'hui ».
- `inclure_terminees` accepte `true`, `1` et `"1"` (configs editees a la main).

**Tests**
- Nouveau pilote `FabBoard/tests/js/dependances_widget_check.js` (DOM minimal
  + faux `FabBoardStore`, execute sous Node) et
  `FabBoard/tests/test_dependances_widget_js.py` : 7 tests (badge « Termine »,
  echeance neutre, absence d'echeance, option inactive, statut capitalise +
  option `"1"`, payload sans statut, non-regression mission active en retard).
- Verifie que ces tests echouent sur l'ancien template : `terminee_capitalisee`
  et `terminee_sans_statut` y donnaient « A faire » + « En retard ».

**Tests / verification** : 61 tests FabBoard OK, `node --check` du pilote OK.

**Prochaine action** : taguer `fabboard-v3.8.4` au push.

## 2026-11-25 — FabBoard : texte des widgets en portrait

**Defaut**
- Les tailles de texte des widgets (horloge, meteo, texte libre, timer) etaient
  en `vw`, donc sur la largeur PHYSIQUE du viewport. En portrait le body est
  tourne : la largeur locale vaut la hauteur physique (810 px sur un 1440x810),
  l'horloge sortait a 115,2 px dans une cellule de 386 px et debordait
  (438 px de contenu pour 384 px de place).

**Correctif**
- Variable `--lw` sur `.dashboard-tv` : `1vw` en paysage, `1vh` en portrait et
  portrait inverse (largeur logique du body tourne). Les widgets ecrivent
  `calc(n * var(--lw, 1vw))` : le paysage est inchange au pixel, le portrait
  suit la largeur reelle de l'ecran.
- 12 tailles dans les templates (horloge 4, meteo 6, texte libre 2) et 10 dans
  les regles `widget-scale-*` et timer de `dashboard.css`.

**Verification navigateur** (CSS/JS servis en 3.8.3)
- Paysage : horloge 115,2 px a 1440x810 et 120 px a 1920x1080, date 20 px,
  info 14 px, titre 76,8 px — valeurs identiques a l'avant-correctif, aucun
  debordement.
- Portrait et portrait inverse 1440x810 : horloge 64,8 px, titre 45,4 px,
  `scrollWidth == clientWidth` sur les deux widgets, plus de chiffres coupes.
- Portrait 1920x1080 : horloge 86,4 px, titre 60,5 px, aucun debordement.

**Tests / verification** : 54 tests FabBoard OK, `changelog_gen --check` et
`release_notes_gen --check` OK. Widgets meteo et timer non presents sur la
slide de test : conversion verifiee au code, pas au navigateur.

**Prochaine action** : taguer `fabboard-v3.8.3` au push.

## 2026-11-25 — FabBoard : ecran de pause en portrait

**Defaut**
- `.pause-override-*` dimensionnait titre, badge, message et padding en `vw`,
  c.-a-d. sur la largeur PHYSIQUE du viewport. En portrait le body est tourne :
  la largeur locale vaut la hauteur physique (810 px sur un ecran 1440x810) et le
  titre a 86,4 px se repliait dans une boite de 695 px (~13 caracteres par ligne).
  Mesure avant correctif : 86,4 px a 1440x810 ET a 1920x1080, 60 px a 1000x700.

**Correctif**
- `.override-overlay` devient un conteneur de requete (`container-type:
  inline-size`) et les tailles du texte de pause passent en `cqw`, la valeur `vw`
  restant en repli pour les navigateurs sans unites de conteneur.

**Verification navigateur** (CSS servi en 3.8.2, cache des assets casse par la version)
- Portrait 1440x810 : titre 48,6 px, une ligne, bloc 729x174 dans 810x1440, rien
  de coupe ; 1280x720 apres redimensionnement en cours de pause : 43,2 px ;
  1920x1080 : 64,8 px.
- Portrait inverse : memes mesures, matrice `matrix(0,-1,1,0,0,810.4)`.
- Echelle de texte 150 % + message long : titre 72,9 px sur deux lignes, bloc de
  316 px de haut, toujours dans l'ecran.
- Widget « page web » : iframe alignee sur sa cellule a 0,0-0,4 px dans les deux
  portraits, y compris apres redimensionnement (1440 -> 1920 -> 1000).
- Paysage 1920x1080 inchange (titre 86,4 px, `cqw` = `vw`).

**Reste ouvert**
- Les widgets eux-memes dimensionnent encore leur texte en `vw` : en portrait
  l'horloge et le titre de slide debordent de leur cellule (chiffres coupes).
  Piste : variable `--lw: 1vw` / `1vh` selon l'orientation, utilisee par les
  templates de widgets a la place des `vw` (paysage alors inchange).

**Tests / verification** : 54 tests FabBoard OK.

**Prochaine action** : passer les tailles de texte des widgets de `vw` a
`calc(n * var(--lw))` et rejouer le portrait.

## 2026-11-25 — FabBoard : revue du widget « dependances externes »

**Cas limites traites**
- Mission sans `service_nom` mais avec le marqueur (service supprime cote
  Fabtrack) : groupe « Service externe » en gris.
- Payload ancien sans marqueur ni `service_id` : repli sur `service_nom`.
- Plusieurs sources Fabtrack : le widget n'utilise QUE la source configuree ;
  une source inconnue donne l'etat vide au lieu d'afficher silencieusement les
  missions de la source par defaut.
- Config partielle (`{}`), `source_id` en chaine, `missions` absent ou non
  tableau : defauts appliques, etat vide au lieu d'une exception.
- Mission terminee : badge « Termine » (vert) et plus d'echeance « en retard ».

**Simplifications**
- `dependDeService` : branche `depend_service_externe === true` retiree
  (`Number(true) === 1` la couvrait deja).
- `refresh()` : resolution de la source en 4 lignes, sans repli inter-sources.
- Groupes : `missions: []` a la creation, suppression du `groupe.missions || []`.
- Statut de mission centralise dans `statutDeMission()`.

**Tests / verification** : 54 tests FabBoard OK, `node --check` sur le script
JS extrait du template. Rejoue sur la fausse source (source 1 = 19 missions,
source 2 = 3 missions) : 6 groupes, couleurs (CMIL/Rectorat/Imprimerie/CAF/
Ville de Nancy/Service externe), `nombre_max` 3 et 40, source inconnue -> etat
vide, config partielle -> 15 missions.

**Limites** : pas d'infra de test JS dans le projet (verification navigateur
uniquement) ; les constats precedents (filtre en correspondance exacte, en-tete
de groupe tronque) restent ouverts.

---

## 2026-11-25 — FabBoard : rendu du widget « dependances externes » sur fausse source

**Protocole** : fausse source FabTrack (`/tmp/fake_fabtrack.py`, port 5566)
servant `/missions/api/list`, summary, consommations et reference ; 16 missions
dont 13 affichables (2 sans service, 1 terminee), 4 services dont
« Imprimerie municipale » desactive cote FabTrack et « CAF » sans couleur.
Source 1 pointee dessus, cache `sources_cache` rempli par le vrai chemin
`_extract_fabtrack_payload`, slide 1×1 « Dependances — demo » sur l'ecran 1,
navigation Chromium 1920×1080, 9 configurations.

**Verifie**
- Regroupement par service dans l'ordre FabTrack ; bordure et pastille = couleur
  du service (CAF sans couleur -> repli gris #94a3b8).
- Filtres `CMIL` (5), `Imprimerie municipale` (2), `CMIL, CAF` (7, espaces
  toleres apres virgule).
- Etat vide : « Aucune mission en attente des services selectionnes » (et
  variante sans filtre), compteur masque.
- Limite globale `nombre_max` : 7 -> 7 missions affichees, « … et 6 autres
  missions » ; 12 -> « … et 1 autre mission » (grammaire singulier/pluriel OK).
- Echelle : 1 / 1.5 / 2 -> titres 11,5 / 17,3 / 23 px, badges 8,8 / 13,2 /
  17,6 px ; pas de debordement, la liste defile quand le contenu depasse.
- Cellule ~2×2 (946×500) : en-tete fixe, liste defilante (704 px de contenu
  pour 411 px visibles), aucune erreur JS.

**Defauts constates (non corriges)**
- Mission terminee affichee « A faire » + « En retard (10j) » quand
  `inclure_terminees` est actif : `missionHtml` ne distingue que `en_cours`.
- Texte par defaut petit pour une TV : 11,5 px de titre et 8,8 px de badge en
  1920×1080 ; l'echelle 1.5 ou 2 est necessaire.
- Filtre en correspondance EXACTE (insensible a la casse) : « Imprimerie »
  n'affiche rien alors que « Imprimerie municipale » fonctionne.
- Au-dela de la limite, les groupes suivants disparaissent et l'en-tete d'un
  groupe tronque garde son total (Rectorat 4 avec 2 missions visibles).

**Limites** : source simulee (pas de vrai FabTrack), Chromium seul, donnees de
demo laissees dans `FabBoard/data/fabboard.db` (ignore par git).

---

## 2026-11-25 — FabBoard C/D : revue fraiche, simplification, robustesse

**Simplifications (comportement inchange, tests identiques — 54 OK)**
- `slides.js` : normalisation de l'ecran centralisee dans `ecranDeSlide()` ; les six
  copies de `Number(slide.ecran) === 2 ? 2 : 1` disparaissent.
- `dashboard.js` : `ecranDe()` sert au filtre des slides et a `data-ecran` ;
  `|| 0` inutiles retires de `localOffset` (`offsetLeft/Top` sont toujours
  numeriques sur un element).
- `parametres.js` : boucle d'initialisation des orientations aplatie (`continue`
  au lieu d'un ternaire de repli).
- `api_slides.py` : `_parse_ecran` resserre a verdict identique (None/''/bool/
  `1.5` refuse, `2.0` et `'2'` acceptes, `3` refuse) ; la mise a jour reutilise le
  parseur pour normaliser l'ecran courant au lieu de dupliquer la validite.
- CSS : `overflow: hidden` retire du bloc portrait, deja porte par `.dashboard-tv`
  (dashboard.css n'est charge que par dashboard.html, donc `html{overflow:hidden}`
  reste sans effet ailleurs).

**Robustesse verifiee au navigateur** (JS/CSS frais, cache HTTP contourne)
- 5 viewports (1920×1080, 1440×810, 1024×600, 800×480, 600×900) × 3 orientations :
  conteneur a (0,0) et a la taille exacte du viewport, iframe « page web » alignee
  sur sa cellule (ecart <= 0,4 px), aucun widget en debordement, une seule iframe
  visible.
- Redimensionnement 1440×810 -> 1000×700 sans rechargement, en portrait :
  conteneur 1000×700, iframe toujours alignee.
- Cycle de slides en portrait : l'iframe persistante est masquee avec sa slide et
  replacee sur la cellule de la slide suivante (ecart <= 0,4 px), puis replacee au
  retour ; jamais deux iframes visibles.
- Editeur : badges « Écran 1/2 » corrects dans la liste, selecteur pre-rempli a 2
  pour la slide de l'ecran 2, page Parametres initialisee (3 orientations, URLs).

**Limites** : viewport simule, Chromium uniquement (non rejoue sous Safari/Firefox).

---

## 2026-11-25 — FabBoard : verification navigateur du double ecran et des orientations

**Contexte** : validation reelle demandee dans un navigateur sur `/` et
`/ecran/2` (paysage, portrait, portrait inverse, ecran de pause, widgets
« page web »). Viewport de test : 1440×810 (16:9).

**Defauts trouves et corriges**
- Mode portrait : `.dashboard-full` restait en `100vw × 100vh`. Sur un ecran
  1440×810, le contenu tourne ne faisait que 810 px de large : bande vide de
  630 px a gauche et bas du contenu coupe (jusqu'a y=1440). Corrige avec
  `.screen-portrait .dashboard-full { width:100%; height:100% }` — le body porte
  deja les dimensions echangees (100vh × 100vw). Meme correction pour le
  portrait inverse.
- Cache des assets : Flask sert `/static` avec `Cache-Control: max-age=3600`,
  donc un kiosque recharge apres mise a jour gardait l'ancien CSS (et l'ancien
  JS qui applique l'orientation). `dashboard.css` et `dashboard.js` sont
  maintenant appeles avec `?v={{ app_version }}`.

**Verifications (navigateur cloud)**
- Paysage : body et conteneur = 1440×810, aucun scroll, iframe « page web »
  alignee sur sa cellule (ecart <= 0,4 px).
- Portrait et portrait inverse : conteneur visuel = viewport entier, iframe dans
  sa cellule (ecart <= 0,4 px), pastilles de slide sur le bord logique bas,
  aucun debordement de widget (`scrollWidth/Height == clientWidth/Height`).
- Redimensionnement 1280×720 sans rechargement : iframes toujours alignees.
- `/ecran/2` en portrait pendant que `/` reste en paysage : contenus et
  orientations independants (widgets « ECRAN 1 » / « ECRAN 2 » distincts).
- Ecran de pause (indisponibilite manuelle) en portrait : overlay = 1440×810,
  texte tourne et centre, rien de coupe.

**Non couvert** : pause en mode image/video, ecran physique reel (viewport
simule), Safari/Firefox. Le 403 sur `/static/manifest.json` vient du proxy de
preview (200 en direct sur l'app), sans lien avec FabBoard.

**Prochaine action** : taguer `fabboard-v3.8.1` au push.

---

## 2026-11-25 — FabBoard : widget « dependances externes » (chantier B)

**Contexte** : le marqueur `missions.service_id` livre en Fabtrack 2.14.0
(chantier A) n'etait visible que dans Fabtrack. Le dashboard TV doit afficher
les missions qui attendent un autre service (CMIL, rectorat…) sans dupliquer la
logique de dependance.

**Widget (`FabBoard/templates/widgets/fabtrack_dependances.html`)**
- Code `fabtrack_dependances`, cree par `migrate_db` (idempotent, categorie
  `fabtrack`, icone 🔗) : il apparait donc dans le selecteur de widgets existant
  et se configure comme les autres.
- Regroupe les missions par service (nom + couleur), affiche titre, statut,
  echeance coloree (retard / aujourd'hui / proche) et derniere etape ; les
  missions terminees sont masquees par defaut.
- Config par widget : source Fabtrack, `services` (noms separes par des
  virgules, vide = tous), `nombre_max`, `inclure_terminees`, `afficher_etape`,
  echelle d'affichage TV.
- Donnees lues dans le store du dashboard (`missions` du sync worker, deja
  alimente par `/missions/api/list`), qui expose `depend_service_externe`,
  `service_nom` et `service_couleur` ; repli sur `service_id` si le marqueur
  manque. Tous les textes sont echappes, la couleur n'est reprise que si elle
  est un hex valide.
- Config injectee avec `tojson` : un `</script>` dans un nom de service est
  echappe (test dedie).

**`FabBoard/static/js/slides.js`** : definition de configuration
`fabtrack_dependances` (source, services, nombre max, terminees, etape, echelle).

**Tests** : `FabBoard/tests/test_dependances_widget.py` (7 tests : seed,
idempotence, presence dans `/api/widgets`, rendu HTML + config, rendu sans
config, echappement de la config, 404 widget inconnu). Suite FabBoard 54 tests
OK ; `node --check` de `slides.js` et du script du widget rendu.

**Risques acceptes** : filtrage cote navigateur (pas de test DOM) ; sources
Fabtrack injoignable = « aucune mission », comme les autres widgets ; la liste
des services n'est pas chargee depuis Fabtrack (saisie libre des noms, insensible
a la casse) ; un service desactive reste affiche tant que des missions y sont
rattachees ; les deux ecrans partagent les memes donnees de source.

**Prochaine action** : verifier le widget sur l'ecran 2 en conditions reelles,
puis taguer `fabboard-v3.8.0` au push.

---

## 2026-11-25 — FabBoard : double ecran et orientation par ecran

**Contexte** : FabBoard n'affichait qu'un seul diaporama. Besoin de deux
fenetres independantes sur la meme instance (deux ecrans physiques) et d'un
affichage portrait sans dependre de la rotation du systeme.

**Modele (`FabBoard/models.py`)**
- Colonne `slides.ecran INTEGER NOT NULL DEFAULT 1` (1 = principal, 2 =
  secondaire) ; migration idempotente dans `migrate_db`,
  `FABBOARD_SCHEMA_VERSION` -> `2026112501`. Les slides existantes restent sur
  l'ecran 1 et `/` reste l'ecran 1 : aucune reconfiguration.

**API et pages**
- `POST/PUT /api/slides` acceptent `ecran` ; seuls 1 et 2 sont acceptes (400
  sinon, y compris `true` ou `"abc"`). Un PUT sans `ecran` conserve la valeur.
- Route `/ecran/<n>` (404 hors 1/2) qui rend le meme dashboard avec
  `data-ecran`. Le dashboard filtre cote client les slides de son ecran, avec
  un message dedie quand l'ecran 2 est vide.
- L'ordre des slides reste global : chaque ecran suit cet ordre pour ses
  propres slides (documente dans le README).

**Interface**
- Selecteur « Ecran d'affichage » dans la modale de slide, badge ecran dans la
  liste et la configuration, aperçu plein ecran qui ouvre l'ecran de la slide.
- Carte « Ecrans » dans Parametres : URL de chaque ecran (`/`, `/ecran/2`) et
  orientation (`paysage`, `portrait`, `portrait_inverse`) stockee dans
  `ecran_1_orientation` / `ecran_2_orientation`.

**Orientation (`dashboard.css` / `dashboard.js`)**
- Rotation portee par le `<body>` (`rotate(90deg) translateY(-100%)` et
  `rotate(-90deg) translateX(-100%)`, largeur/hauteur echangees) pour que
  l'overlay pause et le calque des iframes tournent avec le contenu.
- `placeWebpageFrame` n'utilise plus `getBoundingClientRect()` (coordonnees
  visuelles, fausses sous rotation) mais la chaine `offsetParent`.

**Tests** : `FabBoard/tests/test_ecrans_slides.py` (10 tests : defaut 1,
migration d'une base sans colonne, creation/modification/refus d'ecran, pages
`/`, `/ecran/1`, `/ecran/2`, `/ecran/3` -> 404, selecteur de la modale, carte
Parametres, parametres d'orientation). Suite FabBoard 47 tests OK ;
`node --check` des trois scripts ; smoke FabBoard OK ; `changelog_gen` /
`release_notes_gen --check` OK.

**Revue de code (auto-revue)** : trois defauts corriges avant validation.
- `_parse_ecran` tronquait un flottant non entier (`1.5` -> ecran 1) : desormais
  refuse (400) ; `2.0` reste accepte.
- `saveSlide` renvoyait `ecran: 1` si le selecteur manquait (HTML en cache),
  deplacant une slide de l'ecran 2 en silence : il conserve desormais
  l'affectation courante.
- `saveParametres` reecrivait `ecran_*_orientation = paysage` quand les selects
  etaient absents du DOM : les valeurs chargees servent de repli.

**Risques acceptes** : filtre des slides cote navigateur (pas de test DOM) ;
rotation non verifiee visuellement dans un navigateur ; le changement
d'orientation demande un rechargement de l'ecran ; les deux ecrans partagent
l'overlay pause (parametres globaux) ; `init_db()` seul (sans `migrate_db()`)
estampille la nouvelle version sans ajouter la colonne sur une base ancienne
(meme limite preexistante pour `fond_type` / `layout_ratio` ; l'app appelle
 toujours les deux).

**Prochaine action** : ouvrir `/ecran/2` et regler l'orientation depuis
Parametres -> Ecrans sur l'installation reelle, puis taguer `fabboard-v3.7.0`.

---

## 2026-11-25 — Missions : catalogue de services externes et marqueur de dependance

**Contexte** : le futur widget FabBoard « missions dependant d'un autre service »
(CMIL, rectorat…) a besoin d'un marqueur fiable cote Fabtrack. Un simple booleen
ne dit pas de quel service il s'agit et peut contredire le service choisi.

**Modele (`Fabtrack/models.py`)**
- Table `mission_services` (nom unique, couleur, ordre, actif) et colonne
  `missions.service_id` (NULL = aucune dependance) ; migration idempotente
  `_ensure_mission_services_schema`, `FABTRACK_SCHEMA_VERSION` -> `2026112501`.
- Aucune colonne booleenne : `depend_service_externe` est calcule par les
  lectures SQL (`_timeline_select_sql`), donc kanban, historique, exports et
  fiche mission l'exposent sans requete supplementaire (budget SQL inchange).

**API (`Fabtrack/routes/api_missions.py`)**
- CRUD `/missions/api/services` : GET (`include_inactive`), POST, PUT (avec
  reactivation), DELETE = desactivation **sans detachement** des missions.
- `api_create` / `api_update` acceptent `service_id` ; un service inactif n'est
  accepte que s'il est deja celui de la mission, pour ne pas bloquer l'edition
  ni effacer un marqueur existant. Un PUT partiel (`{"statut": ...}`, cas du
  bouton d'avancement) conserve le service.

**Interface (`Fabtrack/templates/missions/index.html`)**
- Bouton *Services* + modale de gestion (couleur, desactivation, reactivation).
- Case « Depend d'un autre service » dans la fiche mission, select des services
  actifs, badge ambre sur les cartes kanban et dans l'historique.

**Revue de code (auto-revue)** : deux defauts corriges avant validation.
- `service_id: "abc"` effacait silencieusement le marqueur (200, flag 0) :
  `_parse_service_id` renvoie desormais 400 sur un identifiant fourni mais non
  numerique, sans toucher la mission.
- Renommer un service desactive le reactivait (`saveService` envoyait
  `actif: 1`) : l'ecran conserve l'etat courant, la reactivation reste sur le
  bouton dedie.
- Docstring de `_timeline_select_sql` corrigee (les exports ne rendent pas le
  service) et titre de note de version explicite.
- Mesure : +1 ms sur 2000 missions pour les deux sous-requetes du marqueur
  (6,4 -> 7,4 ms), un LEFT JOIN n'est pas necessaire.

**Tests** : `Fabtrack/tests/test_mission_services.py` (14) : marqueur derive,
PUT partiel, decochement, service inconnu/inactif/malforme refuse, conservation
apres desactivation, renommage sans reactivation, reactivation, unicite du nom,
rendu de la page, migration idempotente et migration d'une base anterieure a
2.14.0.

**Defaut trouve par le smoke test** : sur une base existante, l'index
`idx_missions_service` place dans le script d'init echouait (`no such column`)
avant que `_migrate_db` n'ajoute `service_id`. L'index est desormais cree par
`_ensure_mission_services_schema`, apres l'ALTER, et un test le couvre.

**Verifications** : `py_compile` OK ; `node --check` sur le script de la page
OK ; suite Fabtrack -> 102 tests OK ; `smoke_test_apps.py --only Fabtrack` OK
(accueil + manifeste) ; `changelog_gen.py --check` OK ;
`release_notes_gen.py --check` OK ; `git diff --check` OK.

**Suite racine** : 309 tests, 2 echecs attendus de `test_release_versions.py`
tant que le tag `fabtrack-v2.14.0` n'existe pas (il est cree par le workflow
`Auto release` au push). Verification faite avec un tag temporaire : 5/5 OK,
tag supprime ensuite. A noter : le workflow `tests.yml` ajoute au chantier
precedent lance la suite racine sur push, donc avant la creation du tag ; il
audra etre commite apres, ou exclure `test_release_versions.py`.

**Limite** : l'interface n'a pas ete ouverte dans un navigateur (pas de
navigateur dans cet environnement) ; seuls les contrats API et le rendu du
template sont couverts par les tests.

**Prochaine action** : valider ce chantier, puis widget FabBoard
`fabtrack_missions_externes` et bandeau des jours de rappel.

---

## 2026-11-22 — Rapport de sauvegardes et marqueur `backup-stale`

**Contexte** : l'age du dernier snapshot n'etait lisible que dans le GUI, et
rien ne signalait une sauvegarde trop ancienne aux automatisations : seuls
`backup-failed` et `verify-degrade` existaient, tous deux lies a un echec.

**Module (`suite_backup.py`)**
- `report --dest [--target] [--max-age-days]` : nombre de snapshots, valides et
  invalides, dernier valide et son age, volume, etat de la copie hors-site
  (`a jour`, `absente`, `different de la source`). Aucune ecriture.
- `stale --dest [--max-age-days]` : pose `<dest>/backup-stale` au-dela de
  `FABSUITE_BACKUP_MAX_AGE_DAYS` jours (defaut 7, meme seuil que la ligne
  « Dernier snapshot valide » du GUI) et le retire des qu'un snapshot frais
  existe. Un marqueur en lien symbolique est refuse. Code 4 si perime.
- Helper : actions `report` et `stale` (`run_suite_report`, `run_suite_stale`),
  garde `MISE A JOUR REQUISE` sur un module ancien, `HELPER_VERSION` ->
  `2026-11-22-suite-backup-v20`.

**Tests** : `ReportTest` (4) et `StaleMarkerTest` (6) ; README, `.env.example`
et cas 28 de la matrice d'acceptation completes.

**Verifications** : `py_compile` OK ; `bash -n` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 309 tests OK.

**Prochaine action** : committer ce chantier avec l'entree de journal.

---

## 2026-11-22 — Drill de restauration (`drill`)

**Contexte** : `verify` relit les archives mais n'extrait rien. Une sauvegarde
pouvait donc etre declaree saine sans qu'on ait jamais verifie qu'elle se
restaure reellement.

**Module (`suite_backup.py`)**
- `drill [--snapshot] [--dest] [--workdir]` : restauration reelle du dernier
  snapshot valide (ou du snapshot demande) dans un staging temporaire, avec
  les controles de `restaurer_snapshot` (sha256, chemins, integrite SQLite),
  puis suppression du staging meme en cas d'echec.
- Sortie : `0` essai reussi (`[drill] statut: ok`), `3` snapshot degrade ou
  extraction refusee, `2` aucun snapshot valide.
- Helper : action `drill` (`run_suite_drill`), `--dest` y designe le dossier
  parent du staging d'essai, jamais un dossier de donnees.

**Tests** : `DrillTest` (5) : restauration puis staging absent, snapshot
altere refuse sans staging residuel, choix du dernier snapshot valide en CLI,
absence de snapshot, code 3 sur snapshot degrade.

**Verifications** : `py_compile` OK ; `bash -n` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 309 tests OK.

**Prochaine action** : committer ce chantier avec l'entree de journal.

---

## 2026-11-22 — Copie hors-site (`copy` / `copy-offsite`)

**Contexte** : tous les snapshots vivaient sur le meme disque que la suite. Un
sinistre du serveur emportait la sauvegarde avec les donnees.

**Module (`suite_backup.py`)**
- `copier_snapshot(snapshot, root)` : verifie la source (`verifier_snapshot`)
  avant toute ecriture, recopie fichier par fichier dans un dossier temporaire,
  revalide la copie, puis la renomme au nom du snapshot. Une copie
  interrompue ne laisse donc jamais de faux snapshot.
- Refus explicites : cible en lien symbolique, cible egale au dossier source ou
  situee dans le snapshot, copie existante differente (jamais ecrasee).
- Cible deja a jour : `up_to_date`, aucune recopie. Rotation appliquee sur la
  cible avec `FABSUITE_BACKUP_RETENTION_COUNT` / `_DAYS`, sans jamais supprimer
  la copie ecrite ni la derniere copie valide.
- CLI `copy --dest --target [--snapshot]` : `0` ok ou deja a jour, `3` source
  degradee, `2` argument ou snapshot valide absent.

**Helper (`fabsuite-ubuntu.sh`)**
- Action `copy-offsite` (cible `--dest` ou `FABSUITE_BACKUP_COPY_DIR`).
- `backup` copie automatiquement apres un snapshot valide quand
  `FABSUITE_BACKUP_COPY_DIR` est configure ; un echec de copie est signale par
  `[copy] ATTENTION` sans invalider le snapshot local (code 0 conserve).

**Tests** : `CopyOffsiteTest` (9) et un test d'integration du vrai helper qui
enchaine `backup` puis copie dans une cible separee.

**Verifications** : `py_compile` OK ; `bash -n` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 309 tests OK.

**Prochaine action** : committer ce chantier avec l'entree de journal.

---

## 2026-11-22 — CI : tests racine sur chaque push et pull request

**Contexte** : les suites de la racine (`suite_backup`, GUI SSH, contrats,
notes de version) n'etaient lancees que par `Version consistency`, declenche
apres `Auto release`. Une regression pouvait donc atteindre `main` sans
controle, et aucune PR n'etait couverte.

**CI (`.github/workflows/tests.yml`)**
- Workflow `Tests racine` sur `push` vers `main`, `pull_request` et
  `workflow_dispatch`, `concurrency` par ref, permissions `contents: read`.
- `fetch-depth: 0` : `tests/test_release_versions.py` compare les manifestes au
  dernier tag, un clone superficiel les omettrait.
- `py_compile` des modules racine, puis `python3 -m unittest discover -s tests
  -v` ; aucune dependance a installer (les suites applicatives restent dans
  leurs jobs Flask).

**Verifications** : les commandes du workflow sont celles deja executees
localement (`py_compile` OK, `discover -s tests` -> 309 tests OK) ;
`git diff --check` OK. Execution GitHub non verifiable depuis cet
environnement.

**Prochaine action** : committer ce chantier avec l'entree de journal.

---

## 2026-11-22 — Coupure du canal pendant une restauration reelle

**Contexte** : symetrique du backup. La coupure pendant `action_restore`
n'etait couverte qu'avec `_exec_remote_capture` mocke, jamais avec un vrai
restore interrompu au milieu de la capture.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `_CanalCoupure` / `_ClientCoupure` prennent un `declencheur` (la commande
  qui provoque la coupure) : le meme faux canal sert au backup et au restore.
- `test_coupure_pendant_la_restauration_affiche_connexion_perdue` : backup
  sain, puis transport coupe au lancement de `restore` ; attend une seule
  alerte « Connexion perdue » contenant `[restore]`, « la restauration » et
  « canal a ete ferme », le client remis a `None`, puis verifie que le helper
  a continue jusqu'a une base restauree dans le staging (code 0).

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 282 tests OK.

**Prochaine action** : committer ce test avec l'entree de journal.

---

## 2026-11-22 — Coupure du canal pendant un backup reel

**Contexte** : les alertes de coupure pendant un backup n'etaient couvertes
qu'avec `_exec_remote_capture` mocke, jamais avec un vrai helper interrompu
au milieu de la capture.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `_CanalCoupure` / `_ClientCoupure` : le canal lance le vrai
  `./fabsuite-ubuntu.sh backup` en tache de fond, puis coupe le transport
  avant que le GUI ne lise la sortie.
- `test_coupure_pendant_le_backup_affiche_connexion_perdue` : attend une
  seule alerte « Connexion perdue » contenant `[backup]`, « la sauvegarde »
  et « canal a ete ferme », le client remis a `None` (en-tete « Non
  connecte »), puis verifie que le helper a continue jusqu'a un snapshot
  valide (code 0, `snapshot.ok`).

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 281 tests OK.

**Prochaine action** : committer ce test avec l'entree de journal.

---

## 2026-11-22 — Restauration d'une selection de volumes, de bout en bout

**Contexte** : `action_restore(sources=...)` n'etait verifie qu'avec une sortie
de helper simulee. Rien ne prouvait que le helper reel n'extrait que les
volumes demandes et ignore les autres.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `test_restore_selectionne_un_seul_volume` : un volume `FabHome/icons` reel
  est cree avant le backup (sans selection il serait extrait), puis
  `action_restore(..., sources=["FabHome|data"])` vers un staging vide.
- Attend l'alerte « Restauration terminee » mentionnant `FabHome|data`, la base
  FabHome restauree, l'absence de `Fabtrack/` et de `FabHome/icons`, et les
  lignes du helper `ignore (volume non demande)` pour ces deux volumes.

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 280 tests OK.

**Prochaine action** : committer ce test avec l'entree de journal.

---

## 2026-11-22 — Restauration refusee sur snapshot corrompu

**Contexte** : le refus de restauration n'etait couvert qu'avec des sorties de
helper simulees. Rien ne garantissait qu'un snapshot altere apres un backup
reel soit refuse avant toute ecriture dans le staging.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `test_restore_refuse_un_snapshot_corrompu_sans_rien_extraire` : backup reel
  via `action_backup`, corruption de `FabHome-data.tgz` (sha256 different du
  manifeste), puis `action_restore` vers un staging vide.
- Attend exactement l'alerte « Restauration refusee » contenant
  `[restore] ERROR:`, `archive alteree` et `FabHome-data.tgz`, interdit
  « Restauration terminee », et verifie que le staging est absent ou vide
  (aucun fichier extrait).

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 279 tests OK.

**Prochaine action** : committer ce test avec l'entree de journal.

---

## 2026-11-22 — Verification d'un snapshot degrade, de bout en bout

**Contexte** : le test precedent couvrait un snapshot sain. Le cas degrade
(code 3) n'etait verifie qu'avec une sortie de helper simulee, donc un
changement de format de `verify --all` pouvait faire glisser le GUI vers
« Verification impossible » sans qu'aucun test ne le voie.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `test_verify_signale_un_snapshot_degrade_avec_son_detail` : backup reel via
  `action_backup`, corruption de `FabHome-data.tgz` (sha256 different du
  manifeste), puis `action_verify_snapshots` sur le vrai helper.
- Attend exactement l'alerte « Snapshots degrades » contenant le nom du
  snapshot, `archive alteree`, `FabHome-data.tgz` et `0 ok, 1 invalide`, et
  interdit « Verification impossible ».

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 278 tests OK.

**Prochaine action** : committer ce test avec l'entree de journal.

---

## 2026-11-22 — Test d'integration GUI -> vrai helper de sauvegarde

**Contexte** : le maillon entre `action_backup` / `action_restore` et le vrai
helper n'etait couvert que par des mocks (`_exec_remote_capture` remplace ou
sortie du helper simulee). Une regression dans la commande construite ou dans
le parsing de la sortie restait invisible.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiHelperIntegrationTest`)**
- `_CanalLocal` / `_ClientLocal` / `_TransportLocal` : faux canal SSH qui
  execute chaque commande en local (`bash -c`), avec un `put` SFTP local.
- `_CanalLocal` est partage par `exec_command` (lectures simples) et
  `open_session` (capture), donc l'upload du helper, `_require_helper_files`,
  `backup`, `verify --all` et `restore` passent par la meme chaine reelle.
- `test_backup_verify_restore_traversent_le_vrai_helper` : monte une
  installation temporaire (`fabsuite-ubuntu.sh`, `suite_backup.py`, env file,
  docker factice), puis deroule les boutons du GUI : snapshot valide
  (`snapshot.ok`, manifeste `ok`), `list_snapshots` qui relit la sortie du
  helper, `verify --all` sain, restauration dans un staging vide avec base
  SQLite et upload restitues a l'identique, et commandes helper verifiees.
- Revue : variables `FABSUITE_*` de la machine retirees de l'environnement du
  faux serveur (aucun detournement de dossier ou de verrou), `HOME` cree,
  `skipTest` si `bash` manque, et listes d'alertes comparees exactement
  (« Sauvegarde terminee », « Snapshots valides », « Restauration terminee »)
  pour qu'une alerte parasite fasse echouer le test.

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 277 tests OK (~30 s).

**Limite** : le transport SSH et les droits reels restent hors de portee
(cas 8 et 11 de la matrice). Le test prouve le cablage des commandes, le
parsing des sorties et l'effet reel du helper, pas une connexion distante.

**Prochaine action** : derouler les cas 8 et 11 de
`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md` sur un serveur Ubuntu reel.

---

## 2026-11-21 — Lecteurs d'etat hors connexion

**Contexte** : dernier point cosmetique de l'inventaire. Hors connexion, les
six lecteurs renvoyaient « Impossible de lire ... : Non connecte : clique sur
Connecter ».

**Modifie (`fabsuite_ssh_gui.py`)**
- `list_snapshots`, `list_volumes`, `verify_timer_status`,
  `backup_timer_status`, `notify_status`, `remote_disk_space` : branche
  `except NonConnecte` -> `{"error": "Non connecte : clique sur Connecter"}`,
  avant les branches « Connexion perdue » et generique.

**Tests (`tests/test_ssh_gui_backup.py`, `CoupureReseauCaptureTest`)**
- `test_lecteurs_d_etat_hors_connexion_affichent_non_connecte` : les six
  lecteurs, client `None`, egalite exacte du libelle (interdit « Impossible de
  lire » et « Connexion perdue »).

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 276 tests OK (~15 s).

**Prochaine action** : verifier la matrice 8 et 11-23 sur serveur reel.

---

## 2026-11-21 — Alerte « Non connecte » pour les actions sans session

**Contexte** : dernier point de l'inventaire. Sans session, `_require_connection`
levait un `RuntimeError` generique : les workers affichaient « Sauvegarde
impossible : ... Non connecte » et les actions `_run_async` (journaux,
fichiers, cleanup...) restaient muettes.

**Modifie (`fabsuite_ssh_gui.py`)**
- Nouvelle exception `NonConnecte(RuntimeError)` : precondition, distincte de
  `ConnexionSSHPerdue` (rien n'est perdu, il suffit de se connecter).
- `_require_connection` la leve quand `client is None`; message inchange
  (« Non connecte : clique sur Connecter »).
- `_run_async` : branche dediee -> alerte « Non connecte » (« Aucune session
  SSH active. Clique sur Connecter, puis relance « <action> » »).
- `_backup_worker_run`, `_verify_worker_run`, `_clear_markers_worker`,
  `_restore_worker`, `_timer_worker` et `_require_helper_files` relancent le
  type tel quel : plus de « ... impossible » ni « Helper indisponible », une
  seule alerte (celle de `_run_async`).
- Aucune alerte « Connexion perdue » pour ce cas : la session n'a jamais existe.

**Tests (`tests/test_ssh_gui_backup.py`, `NonConnecteTest`)**
- `_run_async` sans session : une seule alerte « Non connecte » avec le
  libelle de l'action ; `_action_running` retombe.
- Backup et timer sans session : `NonConnecte` propage, aucune alerte
  generique. `_require_helper_files` relance le type.

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 275 tests OK (~15 s).

**Prochaine action** : verifier la matrice 8 et 11-23 sur serveur reel.

---

## 2026-11-21 — Connexion initiale et erreurs `SSHException`

**Contexte** : inventaire des appels SSH restants. Deux trous : un echec de
`client.connect()` ne produisait qu'une trace terminal (aucune alerte), et
paramiko signale souvent une session morte par `ssh_exception.SSHException`,
que seuls `OSError`/`EOFError` etaient convertis.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_erreurs_transport()` : `OSError`, `EOFError` + `paramiko.ssh_exception.
  SSHException` quand il existe (`getattr` defensif : module absent ou stub de
  test).
- `_exec_remote_simple` et `_exec_remote_capture` : toutes les branches de
  transport passent par ce tuple ; `open_session()` est desormais dans un
  `try` (session refusee entre `is_active` et l'ouverture).
- `_code_sortie_si_termine()` : regroupe `exit_status_ready`/`recv_ready`/
  `recv_stderr_ready`/`recv_exit_status` et convertit une `SSHException` en
  `ConnexionSSHPerdue` (session repassee a « Non connecte »).
- `_connect_worker` : `client.connect()` sous `try`, client ferme puis
  `_alerter_connexion_impossible()` — alerte « Connexion SSH impossible »
  (distincte de « perdue ») avec cause traduite : authentification refusee,
  cle d'hote inattendue, delai depasse, nom d'hote introuvable.
- Uploads SFTP : `_open_sftp`, `_upload_installer_files` et
  `_upload_helper_script_only` passent aussi par `_erreurs_transport()` ;
  `_close_sftp` reste best-effort pour ne pas masquer l'erreur d'origine.

**Tests (`tests/test_ssh_gui_backup.py`)**
- `GuiSshSessionTest` : connexion initiale en timeout (alerte unique, client
  ferme, cause « Delai depasse ») et authentification refusee (cause dediee).
- `CoupureReseauCaptureTest` : `SSHException` pendant `recv`, a
  `open_session`, sur `exec_command` simple et sur `recv_exit_status` ->
  `ConnexionSSHPerdue`, canal ferme, client libere. Faux module paramiko pour
  rester independant de l'installation reelle.
- SFTP : `SSHException` a `open_sftp`, sur le `put` du helper et sur celui de
  `_upload_installer_files` -> `ConnexionSSHPerdue`, session SFTP fermee,
  client libere.

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 271 tests OK (~14 s).

**Doc (`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md`)** : cas 22 (coupure
pendant un upload SFTP) et 23 (echec de connexion initiale, alerte
« Connexion SSH impossible ») ajoutes, meme format que 14-21.

**Prochaine action** : derouler les cas 8 et 11-23 de la matrice sur un
serveur reel.

---

## 2026-11-21 — Coupure pendant le reset de l'anti-rebond notifications

**Contexte** : `_reset_notify_rebond` (appele apres un backup ou un verify
valide) ne journalisait qu'un « reinitialisation impossible » sur coupure.

**Modifie (`fabsuite_ssh_gui.py`)**
- Branche `except ConnexionSSHPerdue` : alerte « Connexion perdue » (« la
  reinitialisation de l'anti-rebond des notifications (<service>) », journal
  `[notify]`, texte « l'action a ete interrompue ») puis `return False`.
  Le backup/verify deja valide n'echoue pas ; la session est deja repassee a
  « Non connecte » par `_connexion_perdue`.
- Journal : « reinitialisation interrompue (<service>): <cause> » au lieu de
  « impossible » ; la branche generique reste inchangee pour les autres echecs.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiBackupRestoreTest`)**
- `test_coupure_pendant_la_reinitialisation_garde_l_alerte_sans_echouer_le_backup` :
  `_backup_worker()` ne leve pas, alertes « Connexion perdue » puis
  « Sauvegarde terminee », message et log attendus, `_reset_notify_rebond`
  renvoie `False` avec une seule alerte.
- `test_reinitialisation_en_echec_ne_fait_pas_echouer_le_backup` (RuntimeError
  generique) conserve son comportement.

**Revue fraiche** : libelle d'alerte sur une ligne, log sur une ligne,
commentaire et docstring resserres ; assertion de titre redondante retiree du
test (la liste d'alertes la couvre deja), retour `False` et unicite de
l'alerte regroupes en une assertion. Branche generique et best-effort
inchanges : `test_reinitialisation_en_echec_ne_fait_pas_echouer_le_backup`
passe toujours.

**Doc (`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md`)** : cas 21 ajoute
(coupure pendant `notify-reset` apres un backup valide : alerte « Connexion
perdue » puis « Sauvegarde terminee »).

**Prochaine action** : derouler les cas 8 et 11-21 sur un serveur reel.

---

## 2026-11-21 — Coupure reseau sur les autres cartes du GUI

**Contexte** : la detection « Connexion perdue » ne couvrait que la carte
Sauvegarde/restauration, les lecteurs d'etat et `_run_operation_via_core`.
Les timers, les journaux, cleanup, prepare-host, repair-env, pre-check et la
carte fichiers enveloppaient encore la coupure dans un message generique
(« Mise en service impossible ») ou ne la journalisaient que dans le terminal.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_run_async` : branche `except ConnexionSSHPerdue` -> `_alerter_connexion_perdue`
  avec le libelle de l'action, texte « l'action a ete interrompue » (aucun
  helper a promettre) et journal du terminal. Filet pour toutes les actions
  qui n'ont pas d'alerte dediee.
- `_timer_worker` : branche dediee -> alerte « Connexion perdue » avec le tag
  `[verify-timer]` / `[backup-timer]`, puis `RuntimeError`
  « ... du timer de ... interrompue ». Plus de « Mise en service impossible »,
  et plus de rafraichissement d'etat inutile sur session morte.
- `_fix_permissions_dir_worker` / `_delete_dir_worker` : une coupure pendant le
  rafraichissement de la liste remonte au lieu d'etre avalee par
  « correction OK mais rafraichissement impossible ».
- `_alerter_connexion_perdue(..., helper=True)` : le texte ne promet un helper
  que pour les actions qui en lancent un.

**Tests (`tests/test_ssh_gui_backup.py`, `CoupureReseauCaptureTest`)**
- `test_worker_timer_signale_la_coupure` : tag `[backup-timer]`, message
  dedie, aucun rafraichissement.
- `test_action_logs_signale_la_coupure` : carte journaux via `_run_async`,
  une seule alerte, libelle « Logs all ».
- `test_scan_dirs_signale_la_coupure` : carte fichiers.
- `test_install_worker_signale_la_coupure` : carte deploiement, alerte unique.
- `test_rafraichissement_apres_dossier_propage_la_coupure` : correction et
  suppression.

**Doc (`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md`)** : cas 14 a 20
ajoutes (timers, journaux, cleanup, prepare-host, repair-env, pre-check
donnees, carte fichiers), meme format que 8 et 11-13.

**Verifications** : `py_compile` OK ; `git diff --check` OK ;
`python3 -m unittest discover -s tests` -> 261 tests OK (~14 s).

**Prochaine action** : derouler les cas 8 et 11-13 de
`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md` sur un serveur reel.

---

## 2026-11-21 — Matrice d'acceptation etendue aux coupures reseau

**Contexte** : la revue avait identifie une limite : la VM ne peut pas couper
un vrai lien SSH, donc les libelles « Connexion perdue » restaient non
verifies sur serveur reel.

**Modifie (`docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md`)**
- Cas 8 (coupure pendant un backup) aligne sur le comportement livre :
  alerte « Connexion perdue », en-tete « Non connecte », « sauvegarde
  interrompue » (au lieu de « Sauvegarde impossible »).
- Nouveaux cas 11 a 13 : coupure pendant restore/verify/clear-markers (tags
  `[restore]`, `[verify]`, `[markers]`), coupure sur les six lecteurs d'etat
  (« Connexion perdue : <cause> », jamais « Impossible de lire... »), coupure
  sur une operation deploy_core (« de l'operation <nom> », pas « Workflow
  interrompu »).
- Check-list « Apres chaque cas » : en-tete « Non connecte » et une seule
  alerte (pas de doublon apres le worker).

**Tests** : aucun changement de code ni de test ; `python3 -m unittest
  discover -s tests` -> 256 tests OK.

**Prochaine action** : derouler la matrice sur un serveur Ubuntu reel, en
commencant par `sudo ifdown <iface>` pendant un backup.

---

## 2026-11-21 — Revue fraiche du chantier « coupure reseau »

**Contexte** : relecture de l'ensemble des changements non commites (session
« Non connecte », `_exec_remote_simple`, upload helper, workers verify/clear-
markers, lecteurs d'etat, `_run_operation_via_core`) : simplifier, retirer
l'inutile, verifier la coherence des messages.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_erreur_connexion_perdue` supprimee : `ConnexionSSHPerdue` porte desormais
  elle-meme le message et expose `detail` (cause courte). Un seul point de
  construction du message pour toute la chaine.
- Lecteurs d'etat : `Connexion perdue : <detail>` au lieu de
  `Connexion perdue : connexion SSH perdue pendant la commande (...)`, qui
  repétait la formule.
- `_require_connection` leve `ConnexionSSHPerdue` (message inchange
  `Session SSH perdue : clique sur Connecter`) : une session deja morte
  declenche l'alerte et le libelle dedies des workers et des lecteurs, au lieu
  d'un « Verification impossible » / « Impossible de lire… ».
- `_exec_remote_simple` : `except (socket.timeout, TimeoutError)` comme la
  capture (symetrie, ordre avant `OSError` documente aux deux endroits).
- `_run_operation_via_core` : libelle d'operation calcule une fois.

**Tests (`tests/test_ssh_gui_backup.py`)**
- `test_lecteurs_d_etat_gardent_le_libelle_connexion_perdue` : egalite exacte
  du message (interdit aussi la duplication) au lieu d'un simple prefixe.
- Nouveau `test_lecteurs_d_etat_session_deja_perdue_gardent_le_libelle` :
  coupure vue par `_require_connection` (client libere, libelle dedie).
- `test_session_inactive_repasse_non_connecte` attend le type dedie et son
  `detail` ; `test_socket_en_erreur_pendant_la_capture...` verifie `detail`.
- `test_operation_via_core_signale_la_coupure` verifie aussi la cause dans
  l'erreur remontee.

**Limites** : coupures simulees, toujours pas de serveur SSH reel ni de
navigateur dans la VM.

**Prochaine action** : verifier sur serveur reel le libelle « Connexion
perdue » dans les etats timer/notifications apres un `ifdown`.

---

## 2026-11-21 — Coupure reseau sur les lecteurs d'etat et `_run_operation_via_core`

**Contexte** : les lecteurs d'etat (`list_snapshots`, `list_volumes`,
`verify_timer_status`, `backup_timer_status`, `notify_status`,
`remote_disk_space`) et `_run_operation_via_core` transformaient une coupure
deja detectee en message generique (« Impossible de lire… », « Workflow
interrompu »).

**Modifie (`fabsuite_ssh_gui.py`)**
- Chaque lecteur a une branche `except ConnexionSSHPerdue` avant la branche
  generique : `{"error": "Connexion perdue : <detail>"}`, affiche tel quel
  dans le modal ou le libelle d'etat.
- `_run_operation_via_core` : corps dans un `try`, branche
  `except ConnexionSSHPerdue` -> `_alerter_connexion_perdue("l'operation X",
  "de l'operation X")` puis `RuntimeError("operation interrompue: …")`.
- `_alerter_connexion_perdue` prend desormais une formule complete
  (« la sauvegarde », « l'operation install ») au lieu d'un mot apres
  « pendant la » ; les quatre appelants existants sont mis a jour, texte
  inchange pour eux.

**Tests (`tests/test_ssh_gui_backup.py`, `CoupureReseauCaptureTest`)**
- `test_lecteurs_d_etat_gardent_le_libelle_connexion_perdue` : les six
  lecteurs renvoient « Connexion perdue : … » sans « Impossible de ».
- `test_operation_via_core_signale_la_coupure` : une seule alerte
  « Connexion perdue », tag « l'operation update », erreur explicite.

**Limites** : coupures simulees, pas de serveur SSH reel dans la VM.

**Prochaine action** : verifier sur un serveur reel le rendu du libelle
« Connexion perdue » dans les etats timer/notifications apres un `ifdown`.

---


**Contexte** : `_verify_worker_run` et `_clear_markers_worker` attrapaient
encore `Exception` en premier et affichaient « Verification impossible » /
« Acquittement impossible » meme quand la coupure etait deja detectee par
`_exec_remote_capture`.

**Modifie (`fabsuite_ssh_gui.py`)**
- Branche `except ConnexionSSHPerdue` ajoutee avant la branche generique dans
  les deux workers : `_alerter_connexion_perdue("verification", "[verify]")`
  et `("acquittement", "[markers]")`, puis `RuntimeError` explicite
  (« verification/acquittement interrompu »).
- Les autres echecs (timeout, code non nul, annulation) gardent leur alerte
  actuelle : la branche generique est inchangee.

**Tests (`tests/test_ssh_gui_backup.py`, `CoupureReseauCaptureTest`)**
- `test_worker_verify_signale_la_coupure` et
  `test_worker_clear_markers_signale_la_coupure` : chaine complete avec
  transport coupe, une seule alerte « Connexion perdue », tag de journal
  attendu, canal ferme et client libere.
- `test_clear_markers_signale_l_erreur_ssh` (RuntimeError generique) conserve
  son alerte « Acquittement impossible ».

**Limites** : coupures simulees, pas de serveur SSH reel dans la VM.

**Prochaine action** : meme garde pour `_run_operation_via_core` et les
lecteurs d'etat (timer, notifications, snapshots), qui renvoient encore un
message generique.

---


**Contexte** : `_ensure_remote_helper_ready` laissait remonter les `OSError`
bruts de `open_sftp()`/`sftp.put()` ; le worker les enveloppait dans un
« sauvegarde/restauration impossible » generique et l'en-tete restait sur
« Connecte ».

**Modifie (`fabsuite_ssh_gui.py`)**
- `_open_sftp()` : ouverture SFTP avec conversion `OSError`/`EOFError` en
  `ConnexionSSHPerdue` via `_connexion_perdue` (client ferme, en-tete
  « Non connecte »).
- `_upload_installer_files` et `_upload_helper_script_only` : un `put` en
  echec est converti de la meme facon.
- `_close_sftp()` : la fermeture ne masque plus l'erreur d'origine (sur une
  connexion morte, `close()` leve a son tour).

**Tests (`tests/test_ssh_gui_backup.py`, `GuiSshSessionTest`)**
- coupure a l'ouverture SFTP et coupure pendant le `put` : les deux gardent
  `ConnexionSSHPerdue`, le statut « Non connecte » et liberent le client ;
  la session SFTP est fermee apres l'echec d'upload.

**Limites** : pas de serveur SSH reel dans la VM, coupures simulees.

**Prochaine action** : meme traitement pour les alertes des workers
`_verify_worker_run` / `_clear_markers_worker`, qui enveloppent encore une
coupure dans « Verification impossible » / « Acquittement impossible ».

---


**Contexte** : la detection ajoutee a `_exec_remote_capture` manquait sur
`_exec_remote_simple` (lecture de `$HOME`, scan, verification du helper) : un
transport tombe entre `_require_connection` et la commande remontait un errno
brut et laissait l'en-tete sur « Connecte ».

**Modifie (`fabsuite_ssh_gui.py`)**
- `_exec_remote_simple` : controle du transport avant la commande, conversion
  des `OSError`/`EOFError` de `exec_command` et des lectures en
  `ConnexionSSHPerdue` via `_connexion_perdue` (session repassee a « Non
  connecte »). Le `socket.timeout` garde son message « Remote command
  timeout (simple). » et le canal reste ferme dans le `finally`.
- `_require_helper_files` relaie `ConnexionSSHPerdue` sans l'envelopper : une
  coupure pendant la verification du helper garde l'alerte dediee.

**Tests (`tests/test_ssh_gui_backup.py`, `GuiSshSessionTest`)**
- transport inactif avant la commande, socket coupe pendant la lecture (canal
  ferme verifie) et `exec_command` en echec : chacun verifie le statut
  « Non connecte » et la liberation du client.

**Limites** : toujours pas de serveur SSH reel ni de navigateur dans la VM.

**Prochaine action** : revoir la revue de risque sur `_ensure_remote_helper_ready`,
qui enveloppe encore certaines erreurs SSH dans un message generique.

---


**Contexte** : apres une coupure detectee pendant une capture, le client
restait en place et l'en-tete affichait « Connecte » jusqu'a l'action
suivante (`_require_connection` corrigeait alors l'etat).

**Modifie (`fabsuite_ssh_gui.py`)**
- `_connexion_perdue(detail)` : appele aux trois detections de coupure de
  `_exec_remote_capture`, il ferme le client via `disconnect_ssh(silent=True)`
  (en-tete « Non connecte », listes et etat des boutons remis a zero) puis
  rend l'erreur `ConnexionSSHPerdue`. `silent=True` evite le refus « action en
  cours » : le worker n'est pas interrompu et garde son alerte dediee.
  L'appel est best-effort : une erreur d'interface n'empeche pas la levee.

**Tests (`tests/test_ssh_gui_backup.py`)**
- `test_coupure_pendant_la_capture_repasse_la_session_a_non_connecte` :
  statut « Non connecte », client libere, canal ferme. Le test worker backup
  verifie en plus que le client est bien libere apres l'alerte.

**Limites** : toujours pas de serveur SSH reel ni de navigateur dans la VM.

**Prochaine action** : couvrir de la meme facon `_exec_remote_simple` si une
coupure y devient un cas d'usage observable.

---


**Contexte** : revue fraiche du chantier precedent. Deux trous restaient :
une coupure entre `_require_connection` et l'ouverture du canal remontait
« SSH transport is not active » (alerte generique), et un `exec_command` en
echec remontait l'errno brut. L'alerte des workers dependait aussi d'un test
de sous-chaine sur le message.

**Modifie (`fabsuite_ssh_gui.py`)**
- `ConnexionSSHPerdue` (sous-classe de `RuntimeError`) + `_erreur_connexion_perdue` :
  un seul message, « connexion SSH perdue pendant la commande (...) », pour le
  transport inactif avant capture, pendant la boucle et pour les `OSError`/
  `EOFError` des `recv` et de `exec_command`.
- `_backup_worker_run` et `_restore_worker` attrapent le type et non plus le
  texte ; l'alerte est factorisee dans `_alerter_connexion_perdue(action, journal)`.
- Canal : la fermeture reste unique (`finally`), desormais atteinte aussi quand
  `exec_command` echoue.

**Tests (`tests/test_ssh_gui_backup.py`)**
- `test_transport_inactif_avant_la_capture_leve_sans_ouvrir_de_canal` et
  `test_echec_d_ouverture_de_session_signale_la_coupure` (canal ferme verifie).
  Les quatre cas existants sont inchanges.

**Limites** : toujours pas de serveur SSH reel ni de navigateur dans la VM.

**Prochaine action** : couvrir de la meme facon `_exec_remote_simple` si une
coupure y devient un cas d'usage observable.

---


**Contexte** : le timeout de capture etait le seul filet en cas de coupure.
Un transport devenu inactif faisait tourner la boucle jusqu'a 180 s (900 s
pour `verify`) avant l'alerte, et un socket en erreur remontait un errno brut.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_exec_remote_capture` verifie `transport.is_active()` a chaque tour : une
  coupure est signalee immediatement (`connexion SSH perdue ... transport
  inactif`) au lieu d'attendre le timeout. Les erreurs `OSError`/`EOFError`
  des `recv` deviennent le meme message actionnable. Le canal reste ferme
  dans le `finally` existant.
- `_backup_worker_run` et `_restore_worker` affichent une alerte dediee
  « Connexion perdue » (canal ferme cote GUI, helper possiblement toujours
  actif, journal `[backup]`/`[restore]` a verifier) au lieu du message
  generique « Impossible de lancer ».

**Tests (`tests/test_ssh_gui_backup.py`)**
- `CoupureReseauCaptureTest` : `recv` en erreur en pleine capture, transport
  devenu inactif (timeout large pour prouver la detection immediate), et
  chaine complete transport -> capture -> alerte pour backup et restore.
  Chaque cas verifie que le canal est ferme.

**Limites**
- Apres la coupure, le helper lance peut continuer sur le serveur : le GUI ne
  peut pas le tuer, d'ou le conseil de relire `[backup]`/`[restore]`.

**Prochaine action** : couvrir de la meme facon `_exec_remote_simple` si une
coupure y devient un cas d'usage observable.

---

## 2026-11-21 — Verrou commun et espace libre distant

**Contexte** : deux ameliorations restaient listees apres la fiabilisation :
une restauration pouvait lire un snapshot pendant qu'une sauvegarde l'ecrivait,
et le modal ne montrait pas la place disponible sur le staging distant.

**Modifie (`suite_backup.py`)**
- `_verrou_commun_path` + `_sous_verrous` : sauvegardes et restaurations
  partagent un verrou (`FABSUITE_COMMON_LOCK_FILE`, sinon
  `$TMPDIR/.fabsuite-commun-<uid>.lock`) en plus du verrou propre a chaque
  operation. `FABSUITE_LOCK_FILE` reste prioritaire et sert de verrou unique
  (le verrou specifique est alors omis pour eviter un auto-blocage).
- `restaurer_snapshot` prend ce verrou commun avant la lecture du manifeste
  et le garde jusqu'a la fin de l'extraction (`_restaurer_snapshot` en est le
  corps) : la rotation d'une sauvegarde ne peut plus supprimer le snapshot
  entre la verification des archives et leur extraction.

**Modifie (`fabsuite_ssh_gui.py`, `web/index.html`, `web/js/app.js`)**
- `remote_disk_space` : `df -Pk` sur le chemin saisi, remontee au premier
  parent existant, chemin absolu sans `..`, sortie parse (libre, total,
  montage). Expose a Eel sous le meme nom.
- Le modal de restauration affiche l'espace libre et compare le total
  decompresse du snapshot ; insuffisance en `text-danger`. La saisie est
  anti-rebondie (350 ms) pour ne pas lancer un `df` par touche.

**Tests**
- Verrou commun : refus backup et restore tant qu'il est tenu, priorite de
  `FABSUITE_LOCK_FILE` sans auto-blocage, surcharge du chemin.
- Verification sous verrou : une sonde reprend le verrou commun depuis un
  second descripteur pendant `_erreurs_snapshot` ; `flock` doit echouer, et
  la restauration aboutit.
- Espace disque : parsing `df -Pk`, chemin avec espaces quote, remontee au
  parent, chemins relatifs/`..`/retour ligne refuses sans appel, mode Local,
  sortie illisible et echec SSH.
- Pilote JS : le chemin saisi declenche `remote_disk_space` et le modal
  affiche "Espace libre : 5.0 Go (/)" avec le total decompresse.

**Limites**
- `df -Pk` mesure le systeme de fichiers du parent existant le plus proche :
  un montage cree apres la saisie n'est pas detecte avant l'extraction.
- Champ destination vide : l'estimation porte sur le HOME distant, pas sur un
  `FABSUITE_RESTORE_DIR` surcharge cote serveur ; saisir le staging reel
  donne la mesure exacte.
- Le verrou commun reste local au serveur (fichier temporaire) ; il ne
  synchronise pas deux hotes distincts.

**Prochaine action** : executer la matrice d'acceptation sur un serveur reel.

---

## 2026-11-21 — Fiabilisation Sauvegarde & restauration

**Contexte** : apres les tests d'integration du format des erreurs, il restait
le risque de concurrence timer/GUI, des destinations de restauration non
controlees, l'absence de controle des bases apres extraction et l'absence de
visibilite sur l'age du dernier snapshot.

**Modifie (`suite_backup.py`)**
- `verrou_operations` (fcntl/flock) : une sauvegarde ou une restauration
  concurrente est refusee explicitement ; verrou apres le preflight pour
  conserver le message de destination non inscriptible.
- Apres extraction, `_verifier_sqlite_restauree` recontrole l'integrite des
  bases `*.db`/`*.sqlite*` ecrites, en plus du controle des archives.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_valider_destination_restauration` : chemins absolus uniquement, refus de
  `/`, de `..` et du HOME avant lancement du helper.
- `backup_freshness` expose l'age du dernier snapshot valide ; le front
  l'affiche et alerte au-dela de 7 jours ou si aucun snapshot n'existe.
- `cancel_current_action` ferme le canal de capture en cours (le helper peut
  continuer cote serveur) ; alerte dediee « Sauvegarde/Restauration
  interrompue ». L'apercu de restauration affiche le total decompresse.

**Tests**
- Verrou : refus module snapshot/restauration et integration helper (verrou
  deja tenu) ; seuil d'espace inclusif ; destination avec espaces/Unicode.
- Capture SSH reelle (faux canal) : sortie, timeout, annulation et fermeture
  du canal ; `_helper_command` conserve espaces/quotes/mot de passe sudo.
- GUI : garde-fous destination, fraicheur, annulation et alertes dediees.

**Docs**
- `docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md` (matrice serveur reel).
- `docs/RESTAURATION_RUNBOOK.md` (staging, bascule, retour arriere).

**Limites**
- L'annulation ferme le canal GUI ; le helper lance peut continuer sur le
  serveur. Toujours verifier `[backup]`/`[restore]` avant de relancer.

**Prochaine action** : executer la matrice d'acceptation sur un serveur reel.

---

## 2026-11-21 — Test d'integration du format `[restore] ERROR:`

**Contexte** : le pendant restauration manquait : le format `[restore] ERROR:`
etait seulement simule dans les tests GUI.

**Ajoute (`tests/test_ssh_gui_backup.py`)**
- `HelperRestorePreflightIntegrationTest` cree un snapshot valide avec le vrai
module, puis execute le vrai `fabsuite-ubuntu.sh restore` (sudo simule sans
elevation) vers une destination existante en `0555`.
- Assertions : code 2, une seule ligne
`[restore] ERROR: destination non inscriptible: … (Permission denied)`,
`[restore] ECHEC: restauration refusee ou incomplete (1 erreur(s))`,
destination restee vide.
- La sortie reelle alimente `_restore_worker` : l'alerte « Restauration
refusee » reprend cette ligne et pas le repli generique.
- Test ignore sous root, comme le pendant backup.

**Verifications**
- Test cible puis suite complete ; `git diff --check`.

**Limites**
- Pas de transport SSH reel ; seuls le format du helper et son passage dans
l'alerte sont couverts.

**Prochaine action** : garder les deux tests synchronises si le format
`[backup]`/`[restore]` change.

---

## 2026-11-21 — Test d'integration du format `[backup] ECHEC:`

**Contexte** : les tests GUI simulaient la sortie du helper ; il manquait une
preuve que la ligne reellement emise lors d'un refus de preflight est bien
celle reprise dans l'alerte.

**Ajoute (`tests/test_ssh_gui_backup.py`)**
- `HelperBackupPreflightIntegrationTest` execute le vrai
`fabsuite-ubuntu.sh backup` (module `suite_backup.py` reel) avec un `sudo`
simule sans elevation et une destination existante en `0555`.
- Le test asserte le code 2, l'unicite de la ligne
`[backup] ECHEC: destination non inscriptible: … (Permission denied)`, l'absence
de dossier `suite-*`, puis injecte la sortie reelle dans `_backup_worker_run` :
l'alerte « Sauvegarde invalide » contient cette ligne et pas le repli generique.
- Test ignore sous root (le bit d'ecriture POSIX y est sans effet).

**Verifications**
- `python3 -m unittest tests.test_ssh_gui_backup` puis suite complete.
- `git diff --check`.

**Limites**
- Toujours pas de serveur SSH reel : le test couvre le format du helper et son
passage dans l'alerte, pas le transport.

**Prochaine action** : relancer la suite complete apres toute modification du
format `[backup]`/`[restore]`.

---

## 2026-11-21 — Alerte de preflight avec la ligne du helper

**Contexte** : un refus de preflight (destination non inscriptible, espace
insuffisant) n'affichait que « code 2 » ; la raison precise restait dans le
journal.

**Modifie (`fabsuite_ssh_gui.py`)**
- `_run_helper_action_capture` retourne `(code, sortie)` et porte le choix du
timeout ; `_run_helper_action` en devient un wrapper (meme comportement).
- `_helper_error_detail` reprend la premiere ligne `[backup] ECHEC:` ou
`[restore] ERROR:` ; les workers backup/restore l'affichent dans leur alerte,
avec le message generique en repli si la ligne manque.

**Revue**
- Delais du helper regroupes dans `HELPER_TIMEOUTS` (plus de cascade de `if`).
- `_exec_helper_action_capture` (actions de timer) delegue a
`_run_helper_action_capture` au lieu de dupliquer ensure/capture.
- `_run_helper_action` reste un wrapper pour les actions sans sortie a
exploiter (logs, prepare-host, cleanup...).

**Verifications**
- Tests GUI : sortie simulee avec `[backup] ECHEC: espace disque insuffisant`
et `[restore] ERROR: destination non inscriptible`, alertes assertees ; repli
sans ligne explicite verifie (`code 2` et renvoi au journal) pour backup et
restore ; stubs des workers migres vers `_run_helper_action_capture`.
- Suite complete relancee -> OK ; `git diff --check` OK.

**Limites**
- Aucune execution SSH reelle : la forme exacte des lignes du helper reste a
confirmer sur un serveur.

**Prochaine action** : provoquer un refus de preflight sur un serveur et
verifier l'alerte.

---

## 2026-11-21 — Preflight sauvegarde/restauration

**Contexte** : une destination non inscriptible ou un disque plein n'etaient
signales qu'apres le debut du snapshot, et un helper incomplet produisait une
erreur SSH peu explicite.

**Modifie**
- `suite_backup.py` : `verifier_destination_inscriptible` (fichier sonde) et
`verifier_espace_disque` (taille des sources + 10 %, minimum 64 Mo) appeles par
`creer_snapshot` ; `restaurer_snapshot` les applique aux tailles decompressees
du manifeste, avant extraction.
- `fabsuite_ssh_gui.py` : `_require_helper_files` verifie que
`fabsuite-ubuntu.sh` est executable et `suite_backup.py` present avant un
backup/restore.

**Verifications**
- `tests/test_suite_backup.py` : classe `PreflightTest` (destination non
inscriptible, disque trop plein, espace suffisant, restauration refusee pour
les deux cas), `mkstemp` et `disk_usage` simules.
- `tests/test_ssh_gui_backup.py` : helper incomplet refuse pour backup et
restore, helper complet laisse passer.
- `python3 -m unittest discover -s tests` -> suite complete OK ; `git diff
--check` OK.

**Limites**
- Aucune cible SSH ni navigateur dans la VM : les chemins reels (droits,
disque, helper distant) restent a confirmer sur un serveur.

**Prochaine action** : tester un backup sur un serveur avec une destination en
lecture seule, puis un disque presque plein.

---

## 2026-11-21 — Duree de l'action en cours

**Contexte** : la barre d'etat nommait l'action mais pas sa duree, utile pour un
backup long.

**Modifie (`web/js/app.js`)**
- `actionStartedAt` et un `setInterval` d'une seconde ; `renderActionState`
affiche « Action en cours : <libelle> (<duree>) » via `formatElapsed` (« 0 s »,
« 2 min 05 s »).
- Le timer est arrete et la ligne videe a la fin (`set_action_running("")`).

**Revue**
- Un seul intervalle possible : `set_action_running` arrete toujours l'ancien
timer avant d'en demarrer un, y compris quand le libelle change (duree repartie
de zero, sans intervalle oublie).

**Verifications**
- Pilote JS : horloge simulee, scenario `duree_action_en_cours` (0 s au depart,
1 min 05 s apres 65 s, nouveau libelle a 0 s puis 5 s, arret a la fin) et
compteurs demarrages/arrets egaux (2/2) pour prouver qu'aucun timer ne fuit ;
`action_en_cours` mis a jour.
- `python3 -m unittest discover -s tests` -> 194 tests OK ; `node --check` sur
les deux fichiers JS ; `git diff --check` -> OK.

**Limites**
- Aucun navigateur dans la VM : la duree est verifiee sur une horloge simulee,
pas sur le rendu reel.

**Prochaine action** : lancer un backup et verifier que la duree avance dans
l'en-tete.

---

## 2026-11-21 — L'avertissement de fermeture nomme l'action

**Contexte** : le message `beforeunload` restait generique (« sauvegarde,
restauration ou verification ») alors que le libelle de l'action est deja connu
du front.

**Modifie (`web/js/app.js`)**
- `actionLabel` remplace le booleen derive ; la barre d'etat et le message de
fermeture utilisent le libelle : « Une action est en cours (Sauvegarde suite).
Fermer maintenant l'interromprait. »
- Revue : suppression du `const message` et du `return message` redondants ;
seul `e.returnValue` declenche l'avertissement. `label || ""` conserve comme
normalisation a la frontiere JS.

**Verifications**
- Pilote JS : le scenario `fermeture` verifie le libelle dans le message ;
`action_en_cours` est inchange.
- `python3 -m unittest discover -s tests` -> 193 tests OK ; `node --check` ;
`git diff --check` -> OK.

**Limites**
- Aucun navigateur dans la VM : le message est verifie via le handler simule.

**Prochaine action** : fermer la fenetre pendant un backup doit nommer
« Sauvegarde suite ».

---

## 2026-11-21 — Libelle de l'action en cours dans la barre d'etat

**Contexte** : pendant le verrouillage des actions, le GUI ne disait pas quelle
action tournait.

**Modifie**
- `web/index.html` : `#actionState` dans la barre d'etat (en-tete).
- `web/js/app.js` : `set_action_running(label)` (libelle vide = aucune action)
affiche « Action en cours : <libelle> » et vide la ligne a la fin.
- `fabsuite_ssh_gui.py` : `_set_action_running(label="")` transmet le libelle
du worker depuis `_run_async`, remis a vide dans son `finally`.
- Revue : le booleen `running` redondant a ete retire de la signature ; le
libelle non vide porte a la fois l'etat et le texte.

**Verifications**
- Pilote JS : scenario `action_en_cours_affichee` (« Action en cours :
Sauvegarde suite » pendant, vide apres).
- `GuiSshSessionTest` : `_run_async` envoie le libelle puis "".
- `python3 -m unittest discover -s tests` -> 193 tests OK ; `node --check` sur
les deux fichiers JS ; `git diff --check` -> OK.

**Limites**
- Aucun navigateur dans la VM : le rendu de la barre n'a pas ete vu.

**Prochaine action** : lancer un backup et verifier le libelle dans l'en-tete.

---

## 2026-11-21 — Revue des gardes : fermeture de fenetre

**Contexte** : revue des chemins qui pourraient liberer le verrou ou couper le
worker (fermeture de fenetre, bascule Local/SSH, appels internes, double clic).

**Chemins examines**
- Fermeture de fenetre / rechargement : **contournement reel** — `on_close`
appelle `disconnect_ssh(silent=True)` puis `sys.exit(0)` et tue le worker.
Impossible a empecher cote backend, d'ou un avertissement navigateur.
- Bascule Local/SSH : ne touche pas `_action_running` ;
`refresh_actions_state` laisse les boutons desactives tant que
`_actions_locked` est vrai.
- Appels internes `silent=True` (session perdue, `_connect_worker`, fermeture) :
necessaires ; une reconnexion demandee par l'operateur est deja refusee.
- Double clic : le dialogue de restauration est garde cote front, et `_run_async`
refuse le second worker cote backend.

**Corrige**
- `web/js/app.js` : expose `set_action_running`, plus `beforeunload` qui demande
confirmation pendant une action (et laisse fermer sinon).
- `fabsuite_ssh_gui.py` : `_run_async` pousse l'etat du worker au front via
`_set_action_running`, remis a False dans son `finally`.
- `README.md` : la carte Sauvegarde precise que fermer la fenetre ou recharger
la page pendant une action demande confirmation, car cela interromprait le
worker.

**Verifications**
- Pilote JS : scenario `fermeture_pendant_une_action` (confirmation demandee
pendant l'action, aucune hors action).
- `GuiSshSessionTest` : `_run_async` signale True puis False au front.
- `python3 -m unittest discover -s tests` -> 192 tests OK ; `node --check` sur
les deux fichiers JS ; `git diff --check` -> OK.

**Limites**
- `beforeunload` ne peut pas empecher une fermeture confirmee par l'operateur :
il avertit seulement.
- Aucun navigateur dans la VM : le handler est teste sur un `window` simule.

**Prochaine action** : fermer la fenetre pendant un backup reel doit afficher
la confirmation du navigateur.

---

## 2026-11-21 — Aide de Debloquer et doc de la carte

**Contexte** : le comportement du bouton « Debloquer » (interface liberee,
action en cours preservee) n'etait explique ni dans l'aide du bouton ni dans la
documentation de la carte Sauvegarde.

**Modifie**
- `web/index.html` : `data-help` du bouton ⚡ Debloquer — il n'interrompt pas
l'action ; Connecter, Deconnecter et le lancement d'une seconde action restent
bloques jusqu'a la fin du worker.
- `README.md` (carte Sauvegarde & restauration) : nouveau point « Pendant une
action » rappelant le verrouillage des boutons, le refus de Connecter et
Deconnecter, et le role de Debloquer.

**Verifications**
- `python3 -m unittest discover -s tests` -> 190 tests OK ; `git diff --check`
-> OK.
- Aide et README verifies par lecture : aucun navigateur dans la VM.

**Prochaine action** : survoler le bouton Debloquer dans le GUI pour verifier
le texte de l'aide.

---

## 2026-11-21 — Pas de seconde action en parallele

**Contexte** : apres « Debloquer » pendant un backup, les boutons d'action
redevenaient actifs et un second backup ou une verification pouvait demarrer
en parallele du worker en cours.

**Corrige (`fabsuite_ssh_gui.py`)**
- `_run_async` refuse de demarrer un worker quand `_action_running` est vrai :
alerte « Action en cours », ligne de journal, et l'interface est reverrouillee.
- A la fin du worker, `_run_async` libere les deux verrous : un nouveau
lancement redevient possible.

**Verifications**
- `GuiSshSessionTest` : aucun `Thread` cree pendant une action (lancement
refuse, alerte, interface reverrouillee), puis un worker demarre normalement
apres la fin.
- `python3 -m unittest discover -s tests` -> 190 tests OK ; `git diff --check`
-> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : le refus est verifie en simulant
`threading.Thread`.
- Les lectures d'etat (timers, notifications, listes de snapshots) restent
autorisees pendant une action : ce ne sont pas des workers.

**Prochaine action** : apres Debloquer pendant un backup reel, cliquer
Sauvegarder doit afficher « Action en cours » sans lancer de second worker.

---

## 2026-11-21 — Debloquer ne coupe plus une action

**Contexte** : le bouton « Debloquer » remettait `_actions_locked` a False
pendant un backup, ce qui reautorisait Connecter et Deconnecter et permettait
de couper le worker en pleine operation.

**Corrige (`fabsuite_ssh_gui.py`)**
- Nouvel indicateur `_action_running`, pose par `_run_async` et libere uniquement
dans son `finally` ; les gardes de `connect_ssh` et `disconnect_ssh` l'utilisent
au lieu de `_actions_locked`.
- `manual_unlock_ui()` devient une methode testable : elle libere l'interface
mais avertit clairement quand une action tourne — Connecter et Deconnecter
restent bloques jusqu'a la fin.

**Verifications**
- `GuiSshSessionTest` : le deblocage manuel ne permet ni deconnecter ni
reconnecter pendant l'action (client intact, aucun worker lance), et tout
redevient possible apres la fin.
- `python3 -m unittest discover -s tests` -> 189 tests OK ; `git diff --check`
-> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : l'etat du worker est simule.
- « Debloquer » libere toujours les autres boutons d'action : c'est son role
d'issue de secours pour une interface figee.

**Prochaine action** : cliquer Debloquer pendant un backup reel doit afficher
l'avertissement sans couper la sauvegarde.

---

## 2026-11-21 — Reconnexion refusee pendant une action

**Contexte** : apres la garde du bouton Deconnecter, « Connecter » restait
actif ; `_connect_worker` commence par `disconnect_ssh(silent=True)`, donc
cliquer Connecter pendant un backup ou une restauration coupait encore le
worker.

**Corrige (`fabsuite_ssh_gui.py`)**
- `connect_ssh()` refuse une reconnexion demandee par l'operateur tant que
`_actions_locked` est vrai : alerte « Action en cours », ligne de journal,
aucune fermeture de session. Une fois l'action finie, Connecter repart
normalement.

**Verifications**
- `GuiSshSessionTest` : reconnexion refusee pendant une action (aucun worker
lance, alerte) puis acceptee apres deverrouillage.
- `python3 -m unittest discover -s tests` -> 188 tests OK ; `git diff --check`
-> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : la garde est testee avec `_run_async`
simule.

**Prochaine action** : cliquer Connecter pendant un backup reel doit afficher
« Action en cours » sans interrompre la sauvegarde.

---

## 2026-11-21 — Deconnexion refusee pendant une action

**Contexte** : les boutons d'action sont verrouilles pendant un backup ou une
restauration, mais « Deconnecter » restait actif et coupait le worker en pleine
operation.

**Corrige (`fabsuite_ssh_gui.py`)**
- `disconnect_ssh()` refuse une deconnexion demandee par l'operateur tant que
`_actions_locked` est vrai : alerte « Action en cours », ligne de journal, et la
session reste ouverte.
- Les appels internes (`silent=True` : session perdue, reconnexion, fermeture
de la fenetre) restent autorises, sinon une session morte ne pourrait plus etre
nettoyee.

**Verifications**
- `GuiSshSessionTest` : deconnexion refusee pendant une action (client non
ferme, alerte) puis autorisee apres deverrouillage ; deconnexion silencieuse
toujours permise.
- `python3 -m unittest discover -s tests` -> 187 tests OK ; `git diff --check`
-> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : la garde est testee avec un faux client.
- Le bouton « Connecter » coupe la session via `disconnect_ssh(silent=True)` ;
il reste non garde (prochain chantier possible).

**Prochaine action** : cliquer Deconnecter pendant un backup reel doit afficher
« Action en cours » sans couper la sauvegarde.

---

## 2026-11-21 — Revue de la carte Sauvegarde : erreurs bloquantes

**Contexte** : revue de toute la section « Sauvegarde & restauration » apres
les deconnexions et le dialogue bloquant, pour supprimer les chemins qui
peuvent coincer le GUI.

**Corrige (`web/js/app.js`)**
- Dialogue de restauration : instance Bootstrap unique via `getModal` au lieu
de `new bootstrap.Modal(...)` — une instance par ouverture pouvait laisser un
fond bloquant.
- Le bouton Restaurer utilise un `onclick` unique (`restoreDialogSubmit`) :
chaque ouverture remplace l'ecouteur precedent, donc une annulation puis une
reouverture ne peut pas lancer deux restaurations (et aucun ecouteur
`hidden.bs.modal` n'est necessaire).
- Garde `restoreDialogOpening` : deux clics rapides pendant `list_snapshots`
n'ouvrent qu'un dialogue et ne lisent les snapshots qu'une fois.
- `dispatchAction(...).catch(...)` : une exception du front affiche « Erreur »
au lieu de laisser le clic sans effet.

**Corrige (`fabsuite_ssh_gui.py`)**
- `_backup_worker_run` et `_restore_worker` : une exception de transport
(`_run_helper_action` : session perdue, timeout, helper absent) affiche
« Sauvegarde impossible » / « Restauration impossible » avec la cause, au lieu
d'une simple trace dans le terminal.

**Verifications**
- `GuiBackupActionsTest` : alertes d'erreur SSH pour backup et restauration.
- Pilote JS : scenario `dialogue_restauration_une_seule_fois` (2 ouvertures
-> 2 lectures de snapshots ; annulation + reouverture + clic -> 1 seule
restauration, dialogue ferme).
- `python3 -m unittest discover -s tests` -> 185 tests OK ; `node --check` sur
les deux fichiers JS ; `git diff --check` -> OK.

**Limites**
- Aucune cible SSH ni navigateur dans la VM : dialogues pilotes par un DOM
Node simule, pas par Bootstrap reel.
- Un backup ou une restauration en cours verrouille les boutons d'action
(volontaire) ; le bouton Deconnecter reste accessible.

**Prochaine action** : rejouer sur le vrai serveur un backup, une verification,
une annulation de restauration puis une restauration complete, sans
reconnexion manuelle.

---

## 2026-11-21 — GUI SSH : verifier sans snapshot

**Contexte** : « Verifier les snapshots » sortait le code 2 quand aucun snapshot
n'existait et affichait « Verification impossible », alors qu'il suffit de
lancer une sauvegarde.

**Corrige (`fabsuite_ssh_gui.py`)**
- Nouveau `_verify_a_aucun_snapshot(sortie)` : repere la ligne
  `[verify] ECHEC: aucun snapshot dans ...` renvoyee par le module.
- Dans ce cas, l'alerte devient « Aucun snapshot » avec
  « Aucun snapshot a verifier : lance d'abord une sauvegarde, puis relance la
  verification. » (le code 2 reste inchange cote module).
- Les autres causes du code 2 (arguments, module ancien, erreur SSH) gardent
  leur message « Verification impossible ».

**Verifications**
- `GuiBackupActionsTest` : nouveau test du message « Aucun snapshot » ; le test
  « verification impossible » utilise desormais une erreur d'arguments.
- README : comportement du bouton precise.
- `python3 -m unittest discover -s tests` -> 182 tests OK ; `git diff --check` -> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : detection testee sur des sorties simulees.

**Prochaine action** : relancer une verification reelle sur un serveur sans
snapshot, puis sur un serveur avec snapshot, et fermer le chantier.

---

## 2026-11-21 — GUI SSH : session epuisee et dialogue bloquant

**Contexte** : chaque action de la carte Sauvegarde & restauration obligeait a
se reconnecter au serveur, et un backup pouvait laisser le GUI bloque par un
fond de modale sans dialogue visible.

**Corrige (`fabsuite_ssh_gui.py`)**
- `_exec_remote_simple` et `_exec_remote_capture` ferment desormais leur canal
  SSH. Paramiko conserve chaque canal ouvert dans le transport tant qu'il n'est
  pas ferme : le quota de sessions du serveur (MaxSessions) s'epuisait apres
  quelques actions, jusqu'a couper la session.
- Keepalive de 30 s active a la connexion : un backup ou une verification
  longue ne reste plus silencieuse assez longtemps pour etre coupee.
- `_require_connection` detecte un transport inactif, repasse l'en-tete a
  « Non connecte » et demande une reconnexion, au lieu de garder « Connecte »
  et d'echouer action apres action.

**Corrige (`web/js/app.js`)**
- Une seule instance Bootstrap par modale (`getOrCreateInstance`) : deux
  instances sur le meme element laissaient un backdrop apres fermeture.
- `show_alert` ferme toute autre modale encore affichee ; `confirmDialog` et
  `promptDialog` ne repondent qu'apres l'evenement `hidden.bs.modal`. Une
  alerte de fin d'action ne peut donc plus s'ouvrir par-dessus la confirmation
  et bloquer les clics.

**Verifications**
- `GuiSshSessionTest` (6 tests) : canal ferme en fin de commande et en timeout,
  session inactive remise a « Non connecte », keepalive a la connexion.
- Pilote JS : scenario `dialogue_alerte_apres_confirmation` (confirmation
  fermee avant sa reponse, alerte seule ouverte).
- `python3 -m unittest discover -s tests` -> 181 tests OK ; `node --check` sur
  les deux fichiers JS ; `git diff --check` -> OK.

**Limites**
- Aucune cible SSH reelle dans la VM : la fermeture des canaux et le keepalive
  sont testes avec des objets simules, pas contre un vrai sshd.
- La cause exacte de la coupure observee (quota de sessions ou timeout) n'a pas
  pu etre confirmee sur le serveur ; les deux hypotheses sont traitees.

**First next action for next session**
Rejouer sur le serveur reel plusieurs actions consecutives (Sauvegarder,
Verifier, Etat) sans se reconnecter, et confirmer que le dialogue de fin de
backup se ferme normalement.

## 2026-11-20 — Timer desactive au demarrage mais relance a la main

**Contexte** : un timer `enabled=disabled` etait toujours presente comme
« timer desactive », meme si `systemctl start` l'avait relance : sa prochaine
execution etait masquee alors qu'elle existe.

**Rendu (`web/js/app.js`)**
- Separation explicite entre `timerDesactiveAuDemarrage` (`enabled=disabled`) et
  `timerActif` (`active`), au lieu de deduire l'etat d'un seul champ.
- Timer desactive et inactif : « timer désactivé », sans prochaine execution.
- Timer desactive mais actif : « timer actif (désactivé au démarrage) », avec la
  prochaine execution ; le bouton reste **Réactiver** pour l'activation au boot.
- Classe `text-warning` dans les deux cas (danger si marqueur), helper inchange.

**Tests**
- Second rendu du helper reel avec `active=active`, `enabled=disabled` et une
  prochaine execution ; verifie les deux textes exacts, la presence de la
  prochaine execution, l'absence de « timer désactivé » et le bouton Réactiver.

**Verifications**
- `node --check` sur `app.js`, `python3 -m unittest discover -s tests` →
  **174 tests OK** ; `git diff --check` OK.

**Risques / non couverts**
- Pas de controle visuel navigateur ; rendu verifie par le DOM simule.

## 2026-11-20 — Etat « timer desactive » et bouton Reactiver

**Contexte** : apres `disable-*-timer`, la carte affichait encore « timer
inactive — prochaine execution : inconnue » et le bouton restait « Installer
timer ». L'etat resultant etait indistinguable d'un timer simplement arrete.

**Rendu (`web/js/app.js`)**
- `enabled=disabled` (sortie du helper, via `systemctl is-enabled`) definit
  l'etat desactive ; aucune deduction depuis `active` et aucune modification du
  helper.
- Les deux lignes affichent « timer désactivé » et omettent la prochaine
  execution (vide dans ce cas). Classe `text-warning` sans marqueur,
  `text-danger` si un marqueur existe.
- Le bouton d'installation de chaque ligne devient **Réactiver** tant que le
  timer est desactive, puis reprend son libelle « Installer timer ... » des
  qu'il est actif, absent, en erreur, en mode Local ou deconnecte. L'action
  reste `install-*-timer` : c'est elle qui reactive, sans nouvelle logique.
- Alerte de succes et textes de confirmation alignes sur le bouton Réactiver.

**Tests**
- Le pilote mesure desormais les libelles des deux boutons d'installation ; le
  texte vit dans un `span` interne pour conserver l'icone du bouton.
- `TimersDesactivesRendTest` : unites installees puis faux `systemctl` en
  `inactive`/`disabled` sans prochaine execution ; verifie les deux textes
  exacts, l'absence de « prochaine exécution », `text-warning` et « Réactiver ».
- Les scenarios actifs verifient que les boutons gardent « Installer timer ... »
  et que la deconnexion ou le mode Local les y remet ; le test HTML verifie que
  chaque `span` de libelle reste dans son bouton d'installation.

**Verifications**
- `node --check` sur `app.js` et le pilote, `py_compile` du GUI ;
  `python3 -m unittest discover -s tests` → **173 tests OK**.

**Risques / non couverts**
- Pas de navigateur dans la VM : rendu verifie par le DOM simule du pilote, pas
  visuellement. Le helper et son comportement sont inchanges.

## 2026-11-20 — Desactiver les timers depuis le GUI

**Contexte** : le GUI savait installer les timers, mais pour les arrêter il
fallait revenir à un terminal et lancer `systemctl disable --now`. La carte
n'offrait aucune action de désactivation.

**Helper (v19)**
- Actions `disable-verify-timer` / `disable-backup-timer`, branchées sur un
  `run_disable_timer` commun : `systemctl disable --now`, unités conservées
  pour une réactivation par `install-*-timer`.
- Même validation `FABSUITE_SYSTEMD_UNIT_DIR` (absolu obligatoire, code 2).
  Timer absent : code 0 avec « aucune execution planifiee », sans appel
  `systemctl` ; échec `systemctl` : code 1 et ligne `ERROR` sur stderr.
- `HELPER_VERSION` → `2026-11-20-suite-backup-v19` ; README et INSTALL_UBUNTU.

**GUI**
- Deux boutons **Désactiver timer vérification** / **Désactiver timer
  sauvegarde**, avec `data-confirm` (l'action n'est lancée qu'après validation)
  et `ssh-btn` (désactivés en mode Local).
- `_timer_worker(service, action)` est maintenant commun à l'installation et à
  la désactivation : même capture `(code, sortie)`, même reprise de la ligne
  `ERROR`, même conseil sudo ciblé, même relecture de la ligne d'état après une
  réponse du helper. `_start_timer_action` supprime la duplication des actions
  Eel ; les quatre actions sont exposées.
- Alerte de succès : « Timer desactive », avec rappel que le bouton Installer
  timer le réactive.

**Tests**
- `HelperDisableTimerTest` : désactivation des deux unités (journal
  `disable --now`), timer absent idempotent sans `systemctl`, refus d'un dossier
  d'unités relatif (code 2), échec `systemctl` (code 1 + `ERROR`).
- `GuiTimerActionsTest` : succès de désactivation verify/backup avec
  rafraîchissement, échec `Desactivation impossible` avec le détail du helper,
  programmation des quatre actions, refus en mode Local, présence des boutons
  et exposition Eel.

**Vérifications**
- `bash -n fabsuite-ubuntu.sh`, `py_compile` du GUI OK ;
  `python3 -m unittest discover -s tests` → **169 tests OK**.

**Risques / non couverts**
- Pas d'exécution systemd/SSH réelle ni de contrôle visuel du GUI dans cette
  VM ; `systemctl disable` n'est vérifié qu'avec le faux systemctl des tests.

## 2026-11-20 — Installer les timers depuis le GUI

**Contexte** : la carte « Sauvegarde & restauration » affichait « Timer non
installé : lance './fabsuite-ubuntu.sh install-verify-timer' » sans offre
equivalente dans le GUI. Un débutant devait ouvrir un terminal SSH et retenir
le nom de l'action pour un montage de base.

**GUI**
- Deux boutons dans la carte, à côté de chaque ligne d'état : **Installer timer
  vérification** (`action_install_verify_timer`) et **Installer timer
  sauvegarde** (`action_install_backup_timer`), marqués `ssh-btn` (désactivés
  en mode Local).
- `FabSuiteBackend._install_timer_worker(service)` s'appuie sur
  `_exec_helper_action_capture` (nouveau) pour garder le code **et** la sortie
  du helper : le helper est synchronisé et le mot de passe sudo du GUI reste
  utilisé.
- Erreurs : la dernière ligne `ERROR` du helper est affichée dans l'alerte
  « Installation impossible ». Un échec sudo renvoie vers le mot de passe de la
  section Avance ; les autres causes (dossier d'unités invalide, `systemctl`
  absent) renvoient vers le journal. Une exception de lancement (SSH, URL
  monorepo) alerte aussi et ne déclenche pas de relecture d'état inutile ; la
  ligne n'est relue qu'après une vraie réponse du helper (succès ou code non
  nul).
- Table `_TIMERS` + `_start_timer_install` : une seule implémentation pour les
  deux boutons, plus de branches verify/backup dupliquées.
- README précisé (plus besoin de retenir `install-*-timer`).

**Tests**
- `GuiInstallTimerTest` (`tests/test_ssh_gui_backup.py`, 8 tests) : actions et
  rafraîchissement de la bonne ligne ; détail `ERROR` exact et conseil journal ;
  conseil mot de passe sudo quand le helper le demande ; exception de lancement
  alertée sans rafraîchissement ; `_exec_helper_action_capture` transmet la
  commande et le timeout ; programmation SSH, refus en mode Local ; présence des
  deux `data-action` et exposition Eel.

**Vérifications**
- `python3 -m py_compile fabsuite_ssh_gui.py` OK ;
  `python3 -m unittest discover -s tests` → **163 tests OK**.

**Risques / non couverts**
- Pas de test d'installation réelle sous systemd ni de session SSH réelle dans
  cette VM ; le bouton exige le mot de passe sudo du GUI (ou un sudo sans mot
  de passe) et le signale en cas d'échec.

## 2026-11-20 — Les timers lisent le même env que le GUI

**Contexte** : les unités systemd démarraient dans `INSTALL_DIR` et exécutaient
`./fabsuite-ubuntu.sh` sans `--env-file`. Le helper y créait alors un
`fabsuite-ubuntu.env` par défaut : une notification configurée une seule fois
dans le fichier du GUI (`~/fabsuite-installer/fabsuite-ubuntu.env`) n'était
jamais utilisée par les exécutions planifiées, alors que `notify-status`
affichait bien la cible.

**Helper (v18)**
- `install-verify-timer` / `install-backup-timer` résolvent le fichier en
  absolu (`readlink -f`, repli sur la valeur reçue) et l'inscrivent dans toutes
  les commandes de l'unité : `ExecStart`, `notify-reset` après succès,
  `notify-failure` en cas d'échec (`--env-file "…"`).
- Une ligne `env file: …` est journalisée à l'installation.
- Les commandes invoquent `bash ./fabsuite-ubuntu.sh` : le helper cloné est en
  mode `100644`, donc `./fabsuite-ubuntu.sh` échouait en « Permission denied »
  et le timer ne pouvait lire aucun env. Le test l'a révélé.
- `HELPER_VERSION` → `2026-11-20-suite-backup-v18` ; README précisé.

**Tests**
- `HelperVerifyTimerTest` : chaque service contient exactement trois fois
  `--env-file "<env résolu>"` (ExecStart + notify-reset + notify-failure).
- `HelperTimersEnvFileTest` : installe chaque timer réel, extrait la commande
  `ExecStopPost` de l'unité et l'exécute dans `INSTALL_DIR` qui contient un env
  différent (dossier piège, aucune cible). Pour `verify` et `backup` :
  - `ExecStart` exécuté réellement dans `INSTALL_DIR` : verify affiche
    `aucun snapshot dans <dossier de l'env GUI>` et backup
    `[backup] destination: <dossier de l'env GUI>`, jamais le dossier piège
    (faux Docker pour laisser passer le pré-check data-safety) ;
  - succès (`EXIT_STATUS=0`) : seul l'état d'anti-rebond du dossier de l'env
    GUI est supprimé (et, pour backup, le marqueur `backup-failed`) ;
  - échec (`EXIT_STATUS=2`) : la cible configurée dans l'env GUI est tentée
    (pas de « aucune cible configuree ») et, pour backup, le marqueur est écrit
    dans le dossier de l'env GUI, pas dans le dossier piège.

**Vérifications**
- `bash -n fabsuite-ubuntu.sh` OK ; `python3 -m unittest discover -s tests` →
  **155 tests OK**.

**Risques / non couverts**
- Exécution réelle sous systemd non testée dans cette VM : les unités déjà
  installées doivent être réinstallées (`install-verify-timer`,
  `install-backup-timer`) pour recevoir `--env-file` et l'appel via `bash`.

## 2026-11-20 — Refus explicite d'un dossier d'unités systemd non absolu

**Contexte** : `FABSUITE_SYSTEMD_UNIT_DIR=relatif` était accepté ; l'installation
écrivait les unités sous le cwd du helper (voire échouait sans message utile) et
la lecture d'état répondait `installed=0`, donc la carte affichait « timer non
installé » pour une simple faute de configuration.

**Helper (v17, même version)**
- `systemd_unit_dir()` refuse toute valeur qui ne commence pas par `/` :
  `[systemd] ERROR: FABSUITE_SYSTEMD_UNIT_DIR doit etre un chemin absolu (recu: …).`
  sur stderr, code de retour 2.
- `print_systemd_timer_status` propage ce code (au lieu de « non installé ») ;
  `run_verify_timer_status` / `run_backup_timer_status` distinguent 1 (non
  installé → code 0, comportement inchangé) de 2 (configuration invalide → 2),
  donc le GUI affiche l'erreur au lieu d'un faux « timer non installé ».
- `install-verify-timer` / `install-backup-timer` échouent avant toute copie.
- Documenté dans `fabsuite-ubuntu.env.example` et le README.

**Piège rencontré** : `set -euo pipefail` est actif, donc l'appel nu à
`print_systemd_timer_status` (qui renvoie 1 quand le timer manque) tuait le
script en code 1. Forme retenue : `local statut=0` puis
`print_systemd_timer_status … || statut=$?`. Le test
`HelperTimerUnitDirTest.test_installe_et_lit_le_dossier_d_unites_surcharge`
vérifie désormais le code 0 du cas par défaut et l'aurait attrapé.

**Test ajouté** : `HelperTimerUnitDirTest.test_refuse_un_dossier_d_unites_non_absolu`
- installation avec `FABSUITE_SYSTEMD_UNIT_DIR=systemd` → code 2, message exact,
  et le dossier piège `systemd/` créé sous le cwd reste vide ;
- `verify-timer-status` / `backup-timer-status` → code 2, message, et aucune
  ligne `installed=` (pas de faux « non installé »).

**Vérifications**
- `bash -n fabsuite-ubuntu.sh` OK ; `python3 -m unittest discover -s tests` →
  **151 tests OK**.
- Non-vacuité : avec le contrôle neutralisé, l'installation sort en code 0 et
  écrit `fabsuite-verify.service`/`.timer` dans `./relatif`, et la lecture
  répond `installed=1` — exactement le défaut signalé.

## 2026-11-20 — Dossier d'unités systemd réglable, branche « timer installé » testée

**Contexte** : `print_systemd_timer_status` testait le chemin absolu
`/etc/systemd/system/<unit>.timer`. Sans root, la branche `installed=1` (active,
prochaine exécution, dernier résultat, marqueurs) n'était donc validée que sur
payload simulé.

**Helper (v17)**
- `systemd_unit_dir()` : `FABSUITE_SYSTEMD_UNIT_DIR`, défaut `/etc/systemd/system`
  (barre finale retirée).
- Utilisé par `print_systemd_timer_status` (existence de l'unité) et par
  `install-verify-timer` / `install-backup-timer` (cibles `install`, plus une
  ligne `dossier unites: ...` dans le journal).
- `HELPER_VERSION` → `2026-11-20-suite-backup-v17` ; documenté dans
  `fabsuite-ubuntu.env.example` et le README (section timers).

**Défaut révélé et corrigé** : le marqueur d'échec de la sauvegarde affichait
`marker_at` brut (`2026-11-20 12:17:48.874232943 +0100`). Il passe par
`formatAlertDate`, comme la date d'alerte des notifications.

**Tests**
- `HelperTimerUnitDirTest` (`tests/test_suite_backup.py`) : installation dans un
dossier surchargé puis `verify-timer-status`/`backup-timer-status` →
`installed=1`, `active`, `next`, `result`, `result_code`, `marker`,
`marker_at`, `marker_content` ; et sans la variable, `installed=0` (défaut
`/etc/systemd/system` inchangé).
- `TimersInstallesRendTest` (`tests/test_backup_states_js.py`) : mêmes actions
réelles, parseurs du GUI, rendu `app.js`, égalité exacte des deux textes et
classe `text-danger` (marqueurs présents).
- Harnais partagé `_HarnaisHelper` / `_rendre` dans ce module, plus
`_faux_sudo` / `_faux_systemctl` mutualisés dans `tests/test_suite_backup.py`.

**Vérifications**
- `bash -n fabsuite-ubuntu.sh`, `node --check app.js` et pilote, `py_compile` → OK.
- `python3 -m unittest discover -s tests` → **150 tests OK** (14 ciblés).
- Non-vacuité : avec `marker_at` brut, la ligne de sauvegarde affiche
  `(2026-11-20 12:17:48.874232943 +0100)` et l'égalité échoue ; sans les payloads
  de timer, le résumé simulé réapparaît (`text-muted`).

## 2026-11-20 — Les trois lignes de la carte rendues depuis le helper réel

**Contexte** : seule la ligne « Notifications d'échec » était rendue depuis une
vraie sortie ; les deux lignes de timer ne voyaient qu'un payload simulé.

**Ajouté**
- `tests/js/backup_states_check.js` : le 3ᵉ argument est désormais une map
  `{"<action>": payload}` (les actions absentes retombent sur la réponse
  simulée) ; mesures enrichies de `classes` (classe CSS de chaque ligne) ;
  scénarios `verify_reel` et `backup_reel` à côté de `notify_reel`.
- `tests/test_suite_backup.py` : `_gui_backend()` partagé par
  `_parse_notify_status_gui` et le nouveau `_parse_timer_status_gui`.
- `tests/test_backup_states_js.py` : la classe devient `EtatsReelsRendTest`.
  Un seul HOME temporaire exécute `notify-failure` puis `notify-status`,
  `verify-timer-status` et `backup-timer-status` ; les trois sorties passent par
  les parseurs du GUI, sont injectées ensemble dans `app.js`, et les textes
  affichés sont comparés au `hint`/date réellement produits.

**Limite assumée** : sans root, `/etc/systemd/system/<unit>.timer` ne peut pas
exister ; `print_systemd_timer_status` sort donc sa branche
`installed=0` + `hint`. C'est bien la ligne affichée sur un hôte sans timer
(classe `text-warning`), mais le résumé « timer installé » (active, prochaine
exécution, marqueur) reste couvert seulement par le payload simulé du pilote et
par `tests/test_ssh_gui_backup.py`.

**Vérifications**
- `node --check` sur `app.js` et le pilote → OK.
- `python3 -m unittest tests.test_backup_states_js` → 11 tests OK.
- `python3 -m unittest discover -s tests` → **147 tests OK**.
- Non-vacuité : sans les payloads de timer, le pilote rend le résumé simulé
  (« timer active (waiting) — prochaine exécution : demain … », classe
  `text-muted`) au lieu du `hint` réel (`install-verify-timer` /
  `install-backup-timer`, `text-warning`) ; les égalités échouent.

## 2026-11-20 — Rendu de la carte Sauvegarde depuis une vraie sortie du helper

**Contexte** : le pilote JS ne rendait les trois états qu'à partir d'une
réponse simulée ; rien ne garantissait que le rendu accepte les données réelles
du helper.

**Ajouté**
- `tests/js/backup_states_check.js` accepte un 3e argument : un payload
  `notify_status` réel, injecté à la place de la réponse simulée. Nouveau
  scénario `notify_reel` (1 lecture), exécuté connexion ouverte.
- `tests/test_backup_states_js.py` : classe `NotifyReelRendTest` qui arme
  l'anti-rebond avec un vrai `notify-failure` (HOME temporaire, `curl` factice),
  lit un vrai `notify-status`, le fait parser par le parseur du GUI, écrit le
  payload JSON et exige le **texte exact** de la ligne « Notifications d'échec »
  dans `app.js`.

**Défaut révélé et corrigé** : l'état d'alerte vient de `stat -c %y`
(`2026-11-20 11:42:23.682557826 +0100`), pas d'un ISO `date -Is`.
`formatAlertDate` ne reconnaissait que le `T`, donc la carte affichait la date
brute avec nanosecondes et décalage. La regex accepte maintenant `T` ou espace
et ne garde que `AAAA-MM-JJ hh:mm:ss`.

**Vérifications**
- `node --check` sur `app.js` et le pilote → OK.
- `python3 -m unittest tests.test_backup_states_js` → 10 tests OK.
- `python3 -m unittest discover -s tests` → **146 tests OK**.
- Non-vacuité : avec l'ancienne regex (T seul), le rendu réel redevient
  `2026-11-20 11:42:23.682557826 +0100` et l'égalité exacte échoue ; sans
  payload injecté, la date simulée ne correspond pas à celle du helper.

## 2026-11-20 — Test permanent du contrat helper `notify-status` → GUI

**Contexte** : la chaîne « vraie sortie du helper → `_parse_notify_status` »
n'avait été validée qu'à la main. Les tests existants couvraient le helper (CLI)
et le parseur (sorties simulées) séparément.

**Ajouté** (`tests/test_suite_backup.py`)
- `_parse_notify_status_gui(sortie)` : importe `fabsuite_ssh_gui` sous stubs
  Eel/paramiko (`mock.patch.dict(sys.modules, …)`) et appelle le parseur réel.
- `test_notify_status_est_parsable_par_le_gui` : lance le vrai
  `./fabsuite-ubuntu.sh notify-status` via le harnais existant (HOME temporaire,
  faux `curl`, `--env-file`), puis vérifie :
  - clés de premier niveau `backup_dir`, `webhook`, `email`, `backup`, `verify` ;
  - `webhook` vrai quand `FABSUITE_NOTIFY_WEBHOOK_URL` est configurée,
    `email` faux sans `FABSUITE_NOTIFY_EMAIL` ;
  - par service, `state`/`present`/`symlink`/`alert_at`, chemins
    `notify-<service>.state` sous `FABSUITE_BACKUP_DIR`, `present` faux et date
    vide sans alerte ;
  - après un `notify-failure` réel, anti-rebond armé : `backup.present` vrai,
    `alert_at` au format `AAAA-MM-JJ hh:mm:ss` (mtime `stat`), `verify` intact ;
  - après un `notify-reset` réel : l'état relu par le GUI est **égal à l'état
    initial** (dict complet : `present`, `alert_at`, chemins `state`,
    `symlink`, destinations), donc le retour à vide est lu par le GUI et pas
    seulement l'armement. Une seule assertion remplace les trois vérifications
    partielles, et elle est strictement plus large ; `verify` n'est pas
    recontrolé à part puisqu'il n'a jamais été armé (contrôle vide) ;
  - état `notify-backup.state` remplacé par un **lien symbolique** puis relu :
    le GUI doit voir `present` faux **et** `symlink` vrai, `alert_at` vide, et
    le helper ne doit pas suivre le lien (cible intacte). L'état attendu est
    l'état initial avec `symlink: True`, donc tout autre écart reste détecté.

**Vérifications** : test ciblé OK ; `python3 -m unittest discover -s tests` →
**145 tests OK**. Non-vacuité du cas lien : en forçant `symlink` à faux dans le
parseur, le test échoue bien sur ce seul champ.

## 2026-11-20 — Revue du pilote après l'ajout des boutons

**Retiré**
- Champ `id` des boutons simulés (jamais lu) et commentaire dupliqué au-dessus
  de `bascule_local` (deux explications pour la même bascule).
- Préfixe `context.` répété dans les scénarios : les cinq fonctions d'`app.js`
  sont déstructurées une fois, après le chargement du module.
- `assertNotIn("inconnu", …)` dans `assertLuDepuisLeServeur` : le test de
  préfixe `Titre — ` suffit, les deux libellés inconnus commençant par
  `Titre : `. Commentaire ajouté pour garder l'intention lisible.
- Docstrings mises à jour (sortie avec `boutons`, règles « inconnu » **et**
  boutons inactifs).

**Conservé volontairement** : les six scénarios, y compris les doublons
apparents (`bascule_local` vs `python_tardif_en_local`, `deconnexion` vs
`python_tardif_apres_deconnexion`). Les fusionner masquerait une régression où
seul le déclencheur direct est cassé (le rafraîchissement tardif réécrivant
l'état inconnu ferait passer un test fusionné).

**Vérifications**
- `node --check` OK ; 9 tests OK ; 144 tests OK.
- Non-vacuité des deux règles : sans la garde `backupStateAvailable`, les 4
  scénarios hors connexion cassent ; avec `btn.disabled = false`, ce sont
  `bascule_local` et `deconnexion` qui cassent. Copies jetables supprimées.

## 2026-11-20 — Test permanent étendu aux boutons `ssh-btn`

**Ajouté**
- Le pilote rend 7 boutons `.ssh-btn` (même nombre que la carte dans
  `web/index.html`) au lieu d'une liste vide, et chaque scénario mesure leur
  `disabled` en plus des textes et du nombre d'appels backend.
- Le pilote modélise désormais la séquence réelle du backend : à la connexion
  `set_connection_status` puis `set_actions_enabled(true)` (`_run_async` →
  `_refresh_actions_state`) ; à la déconnexion l'inverse
  (`disconnect_ssh`) ; à chaque bascule de `run_mode`, `set_actions_enabled`
  est rappelé — y compris en Local, où il renvoie `true` sans réactiver les
  boutons.
- 3 tests : boutons désactivés en Local, désactivés hors connexion, réactivés
  une fois connecté (et à nouveau au retour sur l'onglet SSH).

**Point relevé par le pilote** : revenir sur l'onglet SSH sans que le backend
recalcule les actions laisse les boutons inactifs ; c'est `set_state("run_mode")`
→ `_refresh_actions_state` qui les réactive. Le scénario `retour_onglet_ssh`
modélise cet appel (aucun appel backend supplémentaire, toujours 3 lectures).

**Vérifications**
- `node --check tests/js/backup_states_check.js` → OK.
- `python3 -m unittest tests.test_backup_states_js -v` → 9 tests OK (6 existants
  inchangés).
- `python3 -m unittest discover -s tests` → 144 tests OK.
- Non-vacuité boutons : avec `btn.disabled = false;` à la place de
  `isLocal || !actionsEnabled` sur une copie jetable, `bascule_local` et
  `deconnexion` rapportent des boutons actifs → tests en échec. Copie
  supprimée.

## 2026-11-20 — Revue du test permanent (stubs et scénarios allégés)

**Retiré du pilote** : stub `window` (aucun `window.` dans `app.js`),
`createElement`/`querySelector`/`body`/`addEventListener` d'élément, champs
`value`/`style`/`innerHTML`/`classList`/`focus`/`setAttribute` jamais lus (le
code testé n'écrit que `textContent` et `className` sur ces lignes), globals
`JSON`/`Object`/`Array`/`Math`/`Date`/… redondants avec ceux du contexte `vm`,
et le hack `__setMode` : `currentMode` est maintenant modifié par un
`vm.runInContext` sur le vrai module. Réponse serveur simulée réduite aux
champs réellement affichés.

**Scénarios** : `reconnexion` supprimé (il ne servait qu'à préparer la bascule
Local) ; la bascule Local se fait désormais juste après la connexion, donc avec
`sshConnected` à vrai — le cas exact du bug. 6 scénarios restants.

**Assertions renforcées** : `assertInconnu` compare le texte **exact** des trois
lignes (plus de sous-ensemble d'identifiants, plus de `assertIn`),
`assertLuDepuisLeServeur` exige 3 appels et un texte commençant par
« <titre> — » sans « inconnu ».

**Vérifications** : `node --check` OK ; 6 tests OK ; 141 tests OK ; sur une
copie jetable sans la garde `backupStateAvailable`, les 4 scénarios hors
connexion rapportent 3/1/3/1 appels et ne sont plus conformes — les assertions
mordent toujours.

## 2026-11-20 — Test permanent des états « inconnu » de la carte Sauvegarde

**Contexte** : la règle « inconnu hors SSH connecté » n'était couverte que par un
harnais Node jetable dans `/tmp`, donc rien ne la protégeait dans le dépôt.

**Ajouté**
- `tests/js/backup_states_check.js` : pilote Node permanent qui exécute
  `web/js/app.js` dans un contexte `vm` isolé (DOM et `eel` simulés, appels
  backend comptés) et rend ses mesures en JSON. Aucun accès réseau, aucun Eel
  réel, aucun `package.json` ajouté au dépôt.
- `tests/test_backup_states_js.py` : 6 tests unittest qui portent les assertions
  (donc visibles dans `python3 -m unittest discover -s tests`). Si `node` est
  absent, la classe est `skip`, pas en échec.

**Cas couverts**
1. connexion → 3 lectures, données serveur affichées ;
2. déconnexion → 3 lignes « inconnu (serveur SSH non connecté) », 0 appel ;
3. bascule d'onglet Local → « inconnu (mode Local, cible serveur SSH requise) »,
   0 appel ;
4. rafraîchissement Python tardif en Local (fin de backup/verify après bascule)
   → reste « inconnu », 0 appel ;
5. retour sur l'onglet SSH connecté → 3 lectures, données réelles ;
6. rafraîchissement Python après perte de connexion → « inconnu », 0 appel
   (et non une ligne d'erreur du helper).

**Vérifications**
- `node --check tests/js/backup_states_check.js` → OK.
- `python3 -m unittest tests.test_backup_states_js -v` → 6 tests OK.
- `python3 -m unittest discover -s tests` → 141 tests OK (135 + 6).
- Contrôle de non-vacuité : sur une copie jetable de `app.js` sans la garde
  `if (!backupStateAvailable(el)) return;`, le pilote rapporte des appels
  backend dans les scénarios hors connexion, donc les tests échouent bien.

**First next action for next session**
Rejouer le contrôle navigateur 1200×900 sur Windows/Edge avec une vraie cible
SSH ; le comportement JS est désormais couvert automatiquement.

## 2026-11-20 — Revue : un seul point de décision pour les états Sauvegarde

**Contexte** : après la remise à « inconnu » hors SSH connecté, trois branches
`currentMode === "local"` subsistaient dans `refreshVerifyTimerState`,
`refreshBackupTimerState` et `refreshNotificationState`.

**Constat de revue — branches atteignables** : ces trois fonctions sont aussi
appelées depuis Python (`_request_front_refresh` en fin de backup, de verify et
d'acquittement, plus le bouton dédié). Un worker peut donc terminer alors que
l'utilisateur a basculé sur l'onglet Local : sans garde, la ligne du panneau
Local serait écrasée par des données serveur, ou par une erreur du helper si la
connexion est tombée. Les branches ne sont donc pas du code mort.

**Simplifié**
- `setBackupStateUnknown()` et la décision de `refreshBackupCardStates()` sont
  fusionnés en `backupStateAvailable(el)` : un seul endroit teste
  `currentMode`/`sshConnected` et écrit le libellé « état inconnu ».
- Chaque lecture commence par `if (!backupStateAvailable(el)) return;` — même
  règle pour les déclencheurs Python et pour les bascules d'onglet ou de
  connexion ; `refreshBackupCardStates()` se contente d'appeler les trois
  lectures.
- Effet de bord voulu : un rafraîchissement demandé par Python après une perte
  de connexion affiche « état inconnu » au lieu d'une ligne d'erreur du helper.

**Vérifications**
- `node --check web/js/app.js` → OK.
- `python3 -m unittest discover -s tests` → 135 tests OK.
- Harnais Node (DOM/eel simulés) : connexion → 3 appels et données ;
  déconnexion → inconnu, 0 appel ; bascule Local → inconnu, 0 appel ; appel
  Python direct en Local → inconnu, 0 appel ; retour onglet SSH connecté →
  3 appels et données réelles ; déconnexion puis appel Python direct → inconnu,
  0 appel.

**First next action for next session**
Rejouer le contrôle navigateur 1200×900 sur Windows/Edge avec une vraie cible
SSH, en vérifiant que les trois lignes passent bien à « état inconnu » à la
déconnexion puis se rechargent à la reconnexion.

## 2026-11-20 — Carte Sauvegarde : états remis à inconnu en Local / déconnecté

**Contexte** : en repassant en mode Local ou en coupant la connexion SSH, les
lignes `verifyTimerState`, `backupTimerState` et `notifyState` gardaient le
dernier texte affiché (données du serveur, ou l'ancien message « disponible en
mode Serveur SSH » selon le dernier rafraîchissement).

**Corrigé**
- `web/js/app.js` : `refreshBackupCardStates()` décide des trois lignes à partir
de `currentMode` et d'un drapeau `sshConnected` (alimenté par
`set_connection_status`) ; hors SSH connecté, `setBackupStateUnknown()` écrit
« état inconnu (mode Local, cible serveur SSH requise) » ou « état inconnu
(serveur SSH non connecté) ».
- Déclencheurs : `set_connection_status(..., false)` (déconnexion) et l'onglet
`shown.bs.tab` (bascule Local / SSH).
- Coût backend inchangé : la remise à inconnu ne fait aucun appel ; la
connexion garde ses 3 lectures, et un retour sur l'onglet SSH quand la
connexion est toujours ouverte les rejoue (3 appels) pour réafficher les
données réelles.
- Les branches « mode Local » de `refreshVerifyTimerState`,
`refreshBackupTimerState` et `refreshNotificationState` utilisent le même
libellé inconnu : un seul message, plus de « disponible en mode Serveur SSH ».

**Vérifications**
- `node --check web/js/app.js` → OK.
- `python3 -m unittest discover -s tests` → 135 tests OK.
- Harnais Node (DOM/eel stubs, aucun fichier du dépôt) : connecté → 3 appels et
données serveur ; déconnexion → états inconnus, 0 appel ; bascule Local →
états inconnus, 0 appel ; retour onglet SSH connecté → 3 appels et données
réelles.

**Limites**
- Pas de contrôle visuel dans un navigateur pour ce changement (harnais DOM
seul) : le rendu des nouvelles lignes courtes reste à confirmer sur le poste
Windows/Edge avec une vraie cible SSH.

**First next action for next session**
Rejouer le contrôle navigateur 1200×900 sur Windows/Edge avec une vraie cible
SSH, en vérifiant que les trois lignes passent bien à « état inconnu » à la
déconnexion puis se rechargent à la reconnexion.

## 2026-11-20 — Contrôle navigateur à la taille Eel réelle (1200×900)

**Contexte** : app Eel réelle servie sur le port de prévisualisation
(`mode=None`, backend Python chargé), page mesurée à 1200×900 puis 1180×790
(viewport utile d'une fenêtre Eel 1200×900), en mode Local puis SSH
déconnecté/connecté. Le websocket `/eel` n'étant toujours pas proxifié, la
connexion SSH et les réponses du helper sont simulées dans la page.

**Constaté (conforme)**
- Retour à la ligne des trois états : 2 lignes chacun avec les textes les plus
  longs (marqueurs `backup-failed` et `verify-degrade`, deux alertes déjà
  envoyées), sans troncature ni débordement horizontal (marge ≥ 12 px,
  `scrollWidth == clientWidth`).
- Boutons : les 7 boutons `ssh-btn` de la carte sont désactivés en mode Local
  et en SSH déconnecté, puis réactivés après connexion ; les 7 boutons du mode
  Local restent actifs en mode Local.

**Corrigé**
1. Les trois états n'étaient pas alignés : « Sauvegarde planifiée » démarrait
   130 px plus à droite que les deux autres, parce que « Acquitter les
   alertes » partageait sa ligne ; ses lignes de continuation ne s'alignaient
   donc pas avec celles des autres états. Le bouton d'acquittement rejoint la
   rangée d'actions du haut, et les trois boutons d'état ont une largeur fixe
   (180 px) : les trois textes commencent désormais à la même abscisse
   (209 px) et se replient de la même façon.

**Limites**
- Pas de cible SSH réelle : la bascule déconnecté/connecté est simulée par
  `set_connection_status` / `set_actions_enabled`, comme le fait le backend.
- Rendu des emoji d'état non vérifiable dans la VM Linux (police Emoji
  absente), à contrôler sur le poste Windows/Edge.

**Vérifications**
- `python3 -m unittest discover -s tests` → 135 tests OK.
- Aucune erreur JavaScript, pas de débordement de page à 1200×900 ni à
  1180×790.
- Captures : `artifacts/backup-card-1200-avant.png` et
  `artifacts/backup-card-1200-apres.png`.

**Commits**
- `007e9c6` GUI: aligner les trois etats de la carte Sauvegarde

**First next action for next session**
Rejouer ce contrôle sur un poste Windows avec Edge et une vraie cible SSH, pour
valider la connexion réelle et le rendu des emoji d'état.

## 2026-11-20 — Contrôle navigateur de la carte Sauvegarde & restauration

**Contexte** : essai réel de l'UI Eel servie sur le port de prévisualisation
(websocket `/eel` non proxifié → 502, réponses backend simulées dans la page
pour juger le rendu/l'état).

**Constaté (rendu correct)**
- Les 7 boutons de la carte sont présents et les trois états s'affichent dans
  toutes les variantes : timer actif/inactif, marqueur échec (rouge), marqueur
  dégradé (rouge), webhook/mail configuré ou absent (orange + consigne), état en
  lien symbolique, erreur backend (rouge), mode Local, aucun débordement
  horizontal (carte 701 px pour fenêtre 736 px).

**Corrigé**
1. Boutons SSH inertes : `refreshModeUI()` ne faisait que désactiver et ne
   réactivait jamais, donc après un passage par le mode Local tous les boutons
   `ssh-btn` restaient désactivés (y compris le bouton « État notifications »).
   Le résultat est désormais recalculé à chaque bascule et intègre l'état de
   connexion (`actionsEnabled`, alimenté par `set_actions_enabled`).
2. Initialisation bloquante : `DOMContentLoaded` attendait `eel.get_state()`
   avant d'attacher les écouteurs ; si le backend ne répond pas, plus aucun
   bouton ne réagit. Le chargement de l'état passe par `applyBackendState`
   (`then/catch`) et les écouteurs sont attachés immédiatement.
3. Date d'alerte brute (`2026-11-21T02:05:12+01:00`) → `formatAlertDate`
   l'affiche comme les dates systemd (`2026-11-21 02:05:12`).

**Vérifications** : clics réels sur « État vérification », « État sauvegarde »
« État notifications » avec réponses simulées → libellés corrects ; bascules
Local → SSH avec connexion active → boutons réactivés ; 135 tests OK ;
`node --check`.

**Limites** : pas de connexion SSH réelle dans la VM cloud (badge « Non
connecté »), donc l'aller-retour helper n'est pas exercé par le navigateur ;
rendu seulement à 736 px de large.

---

## 2026-11-19 — Tests des transports mail/sendmail en PATH isolé

**Objectif** : couvrir les deux branches de `notify_send_email` qui restaient
non testées (repli `sendmail`, aucun transport) sans dépendre des binaires du
serveur.

**Implementation**
- Les tests extraient la source exacte de `notify_send_email` du helper et
  l'exécutent dans un `bash -c` dont le `PATH` ne contient **que** les faux
  transports à créer : ni `mail` ni `sendmail` système ne peuvent être vus, quel
  que soit l'hôte. Les faux transports sont en bash pur (shebang absolu,
  `read`/`printf` builtins) pour ne rien résoudre via `PATH`.
- L'extraction échoue explicitement si la fonction disparaît ou change de forme
  (pas de test silencieusement vide).

**Verifications**
- Nouveaux tests : repli `sendmail` (destinataire, `Subject:`/`To:`, corps,
  `email envoye`, code 0) ; aucun transport (`ni mail ni sendmail disponible`,
  code 1, aucun envoi) ; `mail` prioritaire quand les deux existent (arguments
  `-s`, corps brut) ; faux `sendmail` en échec (code 7) → `ERROR email: envoi
  impossible`, code 1, corps bien transmis.
- Tests CLI `notify-failure` de bout en bout avec le même PATH isolé (faux
  transport(s) + symlinks explicites vers `grep`, `sed`, `dirname`, `mkdir`,
  `hostname`, `date`, `rm`, `mv`) :
  - `sendmail` en échec (code 7) : `ERROR email: envoi impossible`, code unité 0,
    `anti-rebond non arme`, aucun `notify-backup.state` ;
  - `sendmail` en succès : `email envoye`, `anti-rebond arme`, état
    `ECHEC … service=backup code=1`, corps envoyé ;
  - aucun transport : `ni mail ni sendmail disponible`, aucun envoi, aucun état.
- Chaque test e2e vérifie d'abord `command -v mail/sendmail` dans ce PATH : seul
  le faux transport attendu est visible, preuve qu'aucun binaire système ne
  fuit dans le chemin complet.
- Factorisation : un seul générateur `_ecrire_faux_transport` (bash pur,
  journal `$FAKE_SEND_LOG`) sert désormais `_preparer` (mail) et les tests
  isolés ; `_lire_envoi` est l'unique décodage du journal. Mêmes assertions.
- Revue de la factorisation : le journal tient un envoi par ligne (retours à la
  ligne du corps échappés, `_lire_envoi` les restaure et prend le dernier
  envoi) ; retour inutilisé du générateur retiré ; `sendmail.log` renommé
  `envois.log` ; l'assertion d'échec `sendmail` passe par `_lire_envoi`
  (transport/arguments/corps) au lieu d'une sous-chaîne. Vérifié sur deux
  envois consécutifs : 2 lignes, dernier envoi relu correctement.
- Suite complète 135 tests OK, `bash -n`, `py_compile`, `node --check`.

**Risques / non couverts**
- Le test exécute la fonction hors du dispatch complet : l'intégration
  `notify-failure` reste couverte par les tests CLI existants (mail en succès et
  en échec).
- Rendu navigateur non vérifié ; unités systemd non exécutées.

**Prochaine action** : vérifier visuellement la carte Sauvegarde &
restauration dans le navigateur.

---

## 2026-11-19 — Revue finale de la chaîne de notifications

**Objectif** : dernier passage sur l'anti-rebond et ses consommateurs, retirer
ce qui ne sert plus et couvrir les cas encore muets.

**Implementation**
- Suppression de `notify_state_info` : après le retrait de son second appelant,
  il ne restait qu'un usage et son encodage `present|date` (puis `${info%%|*}`)
  était plus opaque que la lecture directe. `notify-status` lit désormais l'état
  dans sa boucle (lien symbolique / fichier / absent).
- README : ponctuation homogène de la liste anti-rebond.

**Verifications**
- Nouveau test : `notify-status` sans `FABSUITE_BACKUP_DIR` utilise bien
  `$HOME/backup-fabsuite` pour le dossier et les deux chemins d'état.
- Test « aucune cible » étendu : `notify-status` renvoie
  `webhook=absent`/`email=absent` (source du signalement orange du GUI).
- Suite complète 128 tests OK, `bash -n`, `py_compile`, `node --check` ; plus
  aucune référence à `notify_state_info`.

**Risques / non couverts**
- Inchangés : branches `sendmail` et « ni mail ni sendmail » non testées, rendu
  navigateur non vérifié, unités systemd non exécutées.

**Prochaine action** : vérifier visuellement la carte Sauvegarde &
restauration dans le navigateur.

---

## 2026-11-19 — Contrôle complet de la chaîne de notifications

**Objectif** : vérifier de bout en bout `notify-status`, l'anti-rebond, le reset
après backup/verify et l'affichage GUI, puis nettoyer ce qui reste inutile.

**Implementation**
- Suppression de la ligne `notify_state=` des `verify-timer-status` et
  `backup-timer-status` et de la fonction `print_notify_rebond_state` :
  information devenue redondante avec `notify-status`, et code jamais exercé
  par les tests (les statuts sortent avant si `/etc/systemd/system/*.timer`
  n'existe pas, ce qui est toujours le cas hors serveur). README aligné.
- `notify-status` indique maintenant les destinations avec des `if` explicites
  (plus de `[[ ]] && var=`, sans effet de bord possible sous `set -e`).
- README : tournure corrigée sur l'absence de cible configurée.

**Verifications**
- Scénario manuel réel dans un répertoire temporaire (faux `curl` journalisé) :
  `notify-status` sans état → `notify-failure` (envoi + état armé) → second
  échec (anti-rebond, aucun envoi) → `notify-status` avec date → `notify-reset`
  → nouvel échec renvoyé ; deux POST au total, état final horodaté, service
  invalide refusé avec code 2.
- Suite complète 127 tests OK, `bash -n`, `py_compile` de tous les scripts,
  `node --check`, `smoke_test_apps.py --list`.

**Risques / non couverts**
- Les branches `sendmail` et « ni mail ni sendmail » restent non testées.
- Le rendu navigateur n'est toujours pas vérifié (aucun test DOM) ; les unités
  systemd ne sont pas exécutées réellement.

**Prochaine action** : vérifier visuellement la carte Sauvegarde &
restauration (États vérification/sauvegarde/notifications) dans le navigateur.

---

## 2026-11-19 — Revue de la chaîne de notifications d'échec

**Objectif** : relire `notify-status`, l'anti-rebond, le reset après
backup/verify et l'affichage GUI, sans changer de comportement, en factorisant
les répétitions et en couvrant les chemins d'échec encore muets.

**Implementation (sans changement fonctionnel)**
- Helper :
  - `notify_state_info` lit une seule fois l'état (`present|date` ou
    `lien symbolique|`) ; utilisé par `notify-status` et par la ligne
    `notify_state=` des `*-timer-status` (avant : logique dupliquée) ;
  - `notify_validate_service` remplace les deux validations identiques de
    `notify-failure` et `notify-reset` ;
  - `notify_send_email` regroupe le choix `mail`/`sendmail` et les messages
    d'erreur (auparavant deux blocs quasi identiques) ;
  - compteur `echec` supprimé : sans envoi réussi tous les canaux ont échoué,
    donc le `else` du bloc d'armement suffit.
- GUI : `_parse_key_values` partagé par `_parse_timer_status` et
  `_parse_notify_status` ; `_request_front_refresh` partagé par les trois
  demandes de rafraîchissement (timers + notifications) ; détail d'erreur de
  `_reset_notify_rebond` extrait avec `next(...)`.

**Verifications**
- Suite complète inchangée et verte après factorisation (aucun test modifié
  pour faire passer le refactor).
- Nouveaux tests de chemins d'échec : transport mail en échec (message
  `ERROR email: envoi impossible`, anti-rebond non armé, aucune tentative
  perdue), `notify-status` sur un état en lien symbolique (présence signalée,
  aucune date), `notify-reset --notify-service autre` (code 2).
- `bash -n`, `py_compile`, `node --check`.

**Risques / non couverts**
- Les branches `sendmail` (repli quand `mail` est absent) et « ni mail ni
  sendmail » restent non testées : les rendre déterministes demanderait de
  masquer des binaires système du PATH.
- Rendu HTML/JS toujours non vérifié dans un navigateur.

**Prochaine action** : vérifier visuellement la carte Sauvegarde & restauration
(États vérification/sauvegarde/notifications) dans le navigateur.

---

## 2026-11-19 — GUI SSH : réinitialiser l'anti-rebond après un succès

**Objectif** : après un backup ou un `verify --all` réussi depuis le GUI, la
prochaine panne doit de nouveau être notifiée (l'anti-rebond ne doit pas rester
armé indéfiniment).

**Implementation**
- GUI backend : `_reset_notify_rebond(service)` appelle l'action existante
  `notify-reset --notify-service backup|verify` via `_helper_command`, sans
  réimplémenter la suppression du fichier d'état. Best-effort : une erreur SSH
  ou un code non nul est journalisé (`[notify] reinitialisation ...`) et ne
  remet jamais en cause le succès du backup/verify.
- Appelé uniquement sur le chemin de succès : `_backup_worker_run` (code 0) et
  `_verify_worker_run` (code 0). Un échec ou un code 3 ne réinitialise rien.
- Docs : README (bullet GUI et section notifications).

**Verifications**
- Tests GUI : reset `backup` après un backup réussi, aucun reset en échec,
  reset `verify` après un verify sain, aucun reset sur code 3, échec du reset
  qui n'échoue pas le backup, refus (lien symbolique) journalisé.
- `py_compile`, `node --check`, suite `tests/`.

**Risques / non couverts**
- Un budget de 60 s est ajouté à l'action (appel `notify-reset` après le
  snapshot/verify) ; l'impact est négligeable mais l'action n'est plus
  strictement en un seul aller-retour SSH.
- Rendu HTML/JS toujours non vérifié dans un navigateur.

**Prochaine action** : vérifier visuellement la carte Sauvegarde & restauration
(États vérification/sauvegarde/notifications) dans le navigateur.

---

## 2026-11-19 — GUI SSH : rafraîchir l'état des notifications

**Objectif** : ne pas laisser la ligne « État notifications » périmée après une
action lancée depuis le GUI.

**Implementation**
- GUI backend : `_request_notify_state_refresh()` (même motif que les
  rafraîchissements de timers, erreurs ignorées) appelle
  `eel.refreshNotificationState` s'il est exposé.
- Appelé dans le `finally` de `_backup_worker` et `_verify_worker` (succès comme
  échec) et après l'acquittement, à côté des rafraîchissements verify/backup.
- Docs : README (bullet État notifications).

**Verifications**
- Tests GUI : rafraîchissement des notifications après backup (succès et
  échec), après verify, et ordre `verify, backup, notify` après acquittement ;
  une erreur du front n'échoue pas l'action.
- `py_compile`, `node --check`, suite `tests/`.

**Risques / non couverts**
- Rendu HTML/JS toujours non vérifié dans un navigateur ; les tests couvrent le
  backend uniquement.

**Prochaine action** : vérifier visuellement la carte Sauvegarde & restauration
(États vérification/sauvegarde/notifications) dans le navigateur.

---

## 2026-11-19 — GUI SSH : état des notifications d'échec

**Objectif** : voir dans le GUI les destinations de notification et l'anti-rebond
sans se connecter en SSH ni dupliquer la logique du helper.

**Implementation**
- Helper : nouvelle action en lecture seule `notify-status` qui imprime
  `[notify-status] webhook=configured|absent`, `email=...`, puis pour `backup`
  et `verify` `_state=` (chemin resolu par `notify_state_file`), `_state_present=`
  (`0`, `1` ou `lien symbolique`) et `_alert_at=` (mtime via `stat -c %y`).
  `HELPER_VERSION` → v16.
- GUI backend : `notify_status()` execute `notify-status` via
  `_helper_command`/`_exec_remote_capture` et `_parse_notify_status()` lit le
  bloc ; un helper trop ancien (aucune ligne `backup_dir`) renvoie une erreur
  invitant a relancer Upload fichiers puis update, et non un etat vide.
- GUI front : bouton **État notifications** (carte Sauvegarde & restauration) +
  ligne `notifyState`, relue a la connexion ; orange si aucune cible configuree,
  date de la derniere alerte par service, mention d'un eventuel lien symbolique.
- Docs : README (utilisation du GUI, section notifications), INSTALL_UBUNTU.

**Verifications**
- Tests helper : `notify-status` sans etat (deux cibles configurees, presence 0),
  puis apres `notify-failure` sur `verify` (presence 1 + date non vide pour
  `verify` seulement), puis apres `notify-reset` (presence 0).
- Tests GUI : parsing destinations + etats + date, helper trop ancien -> erreur,
  erreur SSH remontee, etat en lien symbolique signale.
- `bash -n`, `py_compile`, `node --check`, suite `tests/`.

**Risques / non couverts**
- Rendu HTML/JS non verifie dans un navigateur (aucun test DOM) ; la ligne
  d'etat depend du helper v16 (sinon message d'update).
- `notify-status` affiche la configuration lue dans l'env du serveur ; il
  n'envoie rien et ne teste pas la joignabilite du webhook.

**Prochaine action** : rafraichir `notifyState` apres un acquittement, un backup
ou une verification lances depuis le GUI.

---

## 2026-11-19 — Suite : anti-rebond des notifications d'échec

**Objectif** : ne plus recevoir une alerte à chaque exécution planifiée en
échec, tout en étant de nouveau notifié après un succès suivi d'une panne.

**Implementation**
- Helper : avant envoi, `notify-failure` lit
  `$FABSUITE_BACKUP_DIR/notify-<service>.state`. Présent : aucun envoi, ligne
  `[notify] anti-rebond` ; absent : envoi puis écriture de l'état (écriture
  atomique via `.tmp` + `mv`). Un état qui est un lien symbolique est refusé
  (code 2) pour ne jamais écrire hors du dossier.
- L'état n'est armé que si au moins un canal a réussi : un webhook injoignable
  est retenté à l'exécution suivante (aucune alerte perdue).
- Nouvelle action `notify-reset --notify-service backup|verify` qui supprime
  l'état ; les `ExecStopPost` des deux unités l'appellent sur code 0, à côté de
  la suppression du marqueur. `HELPER_VERSION` → v15.
- `verify-timer-status` / `backup-timer-status` affichent `notify_state=` avec
  l'horodatage de la dernière alerte.
- Docs : README (anti-rebond, test manuel, cron), INSTALL_UBUNTU,
  `fabsuite-ubuntu.env.example`.

**Verifications**
- Tests helper : deux échecs consécutifs → un seul envoi et état écrit ; états
  indépendants par service ; `notify-reset` puis nouvel échec → renvoi ; reset
  sans état → `deja inactif` ; échec d'envoi → pas d'état et nouvelle tentative ;
  état en lien symbolique → code 2 sans envoi.
- Tests d'unités : les deux services appellent `notify-reset` sur succès.
- `bash -n`, suite `tests/`.

**Risques / non couverts**
- L'anti-rebond est par série d'échecs sans limite de durée : une panne qui
  dure des semaines ne rappelle pas l'opérateur (relancer `notify-reset` ou
  consulter `*-timer-status` pour un rappel manuel).
- Pas de test contre un vrai webhook, ni de vrai envoi mail, ni exécution réelle
  des unités systemd.

**Prochaine action** : afficher un état de configuration des notifications
(destinations actives, dernière alerte) dans le GUI SSH.

---

## 2026-11-19 — Suite : notification externe des échecs planifiés

**Objectif** : prévenir l'opérateur par mail ou webhook quand un backup ou une
vérification planifiés échouent, sans dépendre du GUI.

**Implementation**
- Helper : action `notify-failure --notify-service backup|verify --notify-code N`
  qui lit `FABSUITE_NOTIFY_WEBHOOK_URL` (POST JSON via curl) et/ou
  `FABSUITE_NOTIFY_EMAIL` (mail, sinon sendmail). Sans cible, une ligne
  `[notify]` seulement ; un échec d'envoi est journalisé mais ne change jamais
  le code de sortie. `HELPER_VERSION` → v14.
- `ExecStopPost` des services `fabsuite-backup` et `fabsuite-verify` appelle
  `notify-failure` sur tout code non nul (verify : 2 et 3), après avoir posé ou
  laissé le marqueur.
- Config : variables commentées dans `fabsuite-ubuntu.env.example`.
- Docs : README (nouvelle section « Notifications d'échec »), INSTALL_UBUNTU.

**Verifications**
- Tests helper : POST JSON (URL, service, code, content-type), email via `mail`
  (sujet, destinataire, corps), absence de configuration (aucun envoi), échec
  curl (code 0 conservé, erreur journalisée).
- Tests d'installation des timers : les deux unités contiennent l'appel
  `notify-failure` correspondant.
- `bash -n`, suite `tests/`.

**Risques / non couverts**
- Aucun anti-rebond : chaque exécution en échec envoie une notification
  (quotidienne par défaut).
- Le JSON est construit par concaténation (service/code validés numériquement,
  message interne) ; pas de test contre un vrai webhook ni de vrai envoi mail.

**Prochaine action** : ajouter un anti-rebond (une notification par échec
consécutif) et un état de configuration dans le GUI.

---

## 2026-11-19 — Suite : acquittement conditionné des marqueurs

**Objectif** : ne plus pouvoir effacer un marqueur sans preuve que la situation
est revenue à la normale.

**Implementation**
- Helper `clear-markers` : avant suppression, exécute `verify --all` sur le
  dossier de snapshots pour `verify-degrade` (seul un code 0 autorise
  l'effacement) et vérifie qu'un snapshot valide est plus récent que
  `backup-failed` (comparaison du manifeste avec la date du marqueur). Sinon
  le marqueur est conservé avec `[markers] conserve=… (raison)` et le code 2.
- Les liens symboliques restent refusés (code 2) ; les marqueurs absents sont
  simplement listés. `HELPER_VERSION` → v13.
- GUI : l'acquittement affiche « Acquittement refuse » avec les marqueurs
  conservés/refusés et la raison ; le texte invite à relancer `verify --all`
  et/ou un backup.
- Docs : README (carte SSH, timers snapshots/verify), INSTALL_UBUNTU.

**Verifications**
- Tests d'intégration helper : succès après verify sain + snapshot récent
  (deux marqueurs supprimés), conservation sans verify sain ni backup récent
  (code 2), refus d'un lien symbolique (code 2).
- Tests backend : succès, refus conditionnel (messages et raisons), lien
  symbolique, erreur SSH, rafraîchissement des états.
- `bash -n`, `node --check`, suite `tests/`.

**Risques / non couverts**
- La vérification de fraîcheur s'appuie sur la date du manifeste du dernier
  snapshot valide ; un snapshot restauré/copié avec une date ancienne ne
  compte pas comme « récent ».
- L'acquittement peut être long (verify --all) : le GUI attend jusqu'à 300 s
  puis affiche une erreur explicite.

**Prochaine action** : exposer la raison de conservation dans la ligne d'état
(avant même de cliquer) et permettre de relancer un backup depuis l'alerte.

---

## 2026-11-19 — Suite : acquittement des marqueurs d'échec

**Objectif** : pouvoir retirer `backup-failed` et `verify-degrade` depuis le
GUI après contrôle, sans script manuel.

**Implementation**
- Helper : action `clear-markers` qui supprime les deux marqueurs du dossier
  `FABSUITE_BACKUP_DIR` en refusant les liens symboliques et en détaillant
  `supprime=` / `absent=` / `refuse=` ; `HELPER_VERSION` → v12.
- GUI : bouton **Acquitter les alertes** avec `data-confirm`, action
  `action_clear_markers` → `_clear_markers_worker` (helper via capture, alertes
  « Alertes acquittees », « Aucun marqueur », « Acquittement refuse », erreur
  SSH) et rafraîchissement des deux lignes d'état.
- Aucune logique de suppression dans le GUI : chemins et sécurité restent dans
  le helper.
- Docs : README (carte SSH, sections timers), INSTALL_UBUNTU.

**Verifications**
- Test d'intégration helper : marqueur ordinaire supprimé, lien symbolique
  refusé et conservé.
- Tests backend : acquittement + rafraîchissement des deux états, aucun
  marqueur, refus de lien, erreur SSH.
- `bash -n`, `node --check`, suite `tests/`.

**Risques / non couverts**
- L'acquittement ne relance pas de vérification/backup : le texte le rappelle
  mais rien ne l'impose ; rendu de la confirmation non vu dans un navigateur.

**Prochaine action** : exiger un `verify --all` sain (ou un backup récent)
comme précondition à l'acquittement.

---

## 2026-11-19 — Suite : signal persistant d'un backup planifié en échec

**Objectif** : un backup planifié échoué ne doit pas se limiter à une unité
systemd en échec ; l'opérateur doit le voir dans le GUI et sur disque.

**Implementation**
- `install-backup-timer` : `ExecStopPost` supprime
  `$FABSUITE_BACKUP_DIR/backup-failed` sur code 0 et, sinon, écrit le marqueur
  (`ECHEC <date> code <n> - journalctl -u fabsuite-backup`) tout en journalisant
  un avertissement ; le chemin est affiché à l'installation.
- `backup-timer-status` expose `marker`, `marker_at` et `marker_content` en
  réutilisant le même format que `verify-degrade`.
- GUI : la ligne **État sauvegarde** affiche `MARQUEUR ÉCHEC : <chemin> (date)`
  en rouge quand il est présent, sinon « marqueur échec : absent ».
- Docs : README (section snapshots planifiés), INSTALL_UBUNTU.

**Verifications**
- Test d'intégration timer : `EXIT_STATUS`, `backup-failed`, renvoi
  `journalctl -u fabsuite-backup` dans l'unité, ligne « signal echec » à
  l'installation.
- Test backend : statut avec marqueur d'échec (chemin + date + code 1).
- `bash -n`, `node --check`, suite `tests/`.

**Risques / non couverts**
- Exécution réelle sous systemd non testée dans cette VM ; le marqueur n'est pas
  purgé manuellement depuis le GUI (un backup réussi le supprime).

**Prochaine action** : proposer la suppression du marqueur depuis le GUI et une
notification externe (mail/webhook) en cas d'échec.

---

## 2026-11-19 — Suite : snapshots périodiques (timer systemd)

**Objectif** : produire des snapshots réguliers sans action manuelle, en
réutilisant la vérification et la rotation existantes, et voir l'état dans le
GUI SSH.

**Implementation**
- Helper : `install-backup-timer` installe `fabsuite-backup.service`/
  `.timer` sous l'utilisateur opérateur, `daemon-reload`, `enable --now`.
  L'unité exécute `NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh backup` (pré-check
  data-safety, snapshot vérifié, rotation) ; défaut `OnCalendar=*-*-* 03:30:00`,
  `Persistent=true`, personnalisable via `FABSUITE_BACKUP_ON_CALENDAR`.
- Helper : `backup-timer-status` réutilise `print_systemd_timer_status`
  (extrait de `verify-timer-status`) pour exposer installation, prochaine
  exécution, dernier résultat et code.
- `HELPER_VERSION` passe à `2026-11-19-suite-backup-v11`.
- GUI : bouton **État sauvegarde** et ligne d'état ; `backup_timer_status()`
  parse `[backup-timer]`, rafraîchi à la connexion SSH et à la fin d'un backup
  lancé depuis le GUI (`_backup_worker` enveloppé, comme pour verify).
- `_parse_verify_timer_status` devient `_parse_timer_status(sortie, préfixe)`.
- Docs : README (section dédiée), INSTALL_UBUNTU, env example.

**Verifications**
- Test d'intégration helper : unités backup générées (`backup`, `User`,
  `WorkingDirectory`, `OnCalendar` 03:30, `Persistent`) et `enable --now`.
- Tests backend : parsing de l'état, timer non installé (hint), erreur SSH,
  rafraîchissement après backup ; assertions de câblage.
- `bash -n`, `node --check`, suite `tests/`.

**Risques / non couverts**
- Exécution réelle systemd non testée dans cette VM ; pas de marqueur dédié aux
  backups échoués (seul l'état de l'unité et le journal le signalent).

**Prochaine action** : alerter sur un backup échoué (marqueur/notification) et
proposer un bouton d'installation des timers dans le GUI.

---

## 2026-11-19 — Suite : rafraîchissement automatique de l'état du timer

**Objectif** : ne plus dépendre du bouton « État vérification » pour voir
l'état de la vérification planifiée.

**Implementation**
- JS : `set_connection_status(..., true)` appelle `refreshVerifyTimerState()` à
  chaque connexion SSH réussie ; la fonction est exposée à Python via
  `eel.expose(refreshVerifyTimerState)`.
- Backend : `_verify_worker` enveloppe `_verify_worker_run` dans un `try/finally`
  et demande le rafraîchissement (`_request_verify_state_refresh`) en fin de
  vérification, succès comme échec ; une erreur de rafraîchissement est ignorée
  pour ne pas masquer le résultat de `verify`.
- Le bouton manuel reste disponible.

**Verifications**
- Tests backend : rafraîchissement demandé après succès et après échec de
  vérification ; `node --check`, `py_compile`, suite `tests/`.

**Risques / non couverts**
- Le rafraîchissement JS n'est pas testé en navigateur ; pas de rafraîchissement
  périodique (uniquement connexion + fin de verify + bouton).

---

## 2026-11-19 — Suite : état du timer dans le GUI SSH

**Objectif** : voir depuis le GUI la prochaine vérification planifiée, le
résultat de la dernière et la présence du marqueur `verify-degrade`.

**Implementation**
- Helper : action `verify-timer-status` (lecture seule) émettant
  `[verify-timer] clé=valeur` : installation, `active`/`enabled`, prochaine
  exécution, dernier déclenchement, `Result`/`ExecMainStatus`/horodatage du
  service et marqueur avec date et contenu. Timer absent → `installed=0` et
  `hint` invitant à lancer `install-verify-timer` (code 0).
- `HELPER_VERSION` passe à `2026-11-19-suite-backup-v10`.
- GUI : bouton **État vérification** et ligne d'état dans la carte Sauvegarde &
  restauration ; `verify_timer_status()` parse les lignes du helper, le JS
  affiche timer, prochaine exécution, dernier résultat et marqueur (rouge si
  présent, orange si timer non installé). Erreur SSH → message explicite.
- Doc : README (carte SSH).

**Verifications**
- Tests backend : état complet avec marqueur (prochaine exécution, code 3),
  marqueur absent avec dernier succès, timer non installé (hint), erreur SSH.
- Assertions de câblage des deux actions helper ; `bash -n`, `node --check`,
  suite `tests/`.

**Risques / non couverts**
- L'état n'est pas rafraîchi automatiquement à la connexion (bouton dédié) ;
  le rendu n'a pas été vu dans un navigateur.

**Prochaine action** : rafraîchir l'état après connexion et après une
vérification lancée depuis le GUI.

---

## 2026-11-19 — Suite : distinguer dégradation et vérification impossible

**Objectif** : le timer ne doit pas poser `verify-degrade` quand aucun snapshot
n'existe ou que le module installé est ancien (code 2), seulement lorsqu'un
snapshot réel est dégradé.

**Implementation**
- Module : nouveau code de sortie `EXIT_SNAPSHOT_DEGRADE = 3` pour `verify`
  (snapshot existant invalide, seul ou via `--all`) ; `2` reste réservé à
  « vérification impossible » (arguments, dossier sans snapshot). Docstring et
  README mis à jour.
- Helper : `ExecStopPost` du timer ne pose `verify-degrade` que sur code `3` ;
  code `0` efface un marqueur existant ; tout autre code écrit une ligne
  « Verification impossible » dans le journal sans toucher au marqueur.
- GUI : `_verify_worker` traite `3` comme dégradation ; un autre code non nul
  affiche « Verification impossible » avec les lignes `ECHEC`/`ERROR` et
  précise qu'aucun marqueur n'est posé.
- Cron documenté : marqueur uniquement si `code == 3`, effacement si `code == 0`.

**Verifications**
- Tests module : `--all` dégradé attend `3`, dossier sans snapshot attend `2`.
- Tests GUI : dégradé avec code `3`, vérification impossible code `2` (aucun
  marqueur annoncé), module ancien inchangé.
- Test d'intégration timer : la condition `"$EXIT_STATUS" = "3"` est présente,
  la branche `= "2"` ne l'est plus, message « Verification impossible (code
  $EXIT_STATUS) » présent.
- `bash -n`, suite `tests/`.

**Risques / non couverts**
- L'exécution réelle sous systemd n'est pas testée dans cette VM.

---

## 2026-11-19 — Suite : vérification planifiée des snapshots (timer systemd)

**Objectif** : détecter automatiquement un snapshot dégradé, sans attendre un
`verify` manuel.

**Implementation**
- Action helper `install-verify-timer` : installe
  `/etc/systemd/system/fabsuite-verify.service` et `.timer` (via
  `run_privileged`), `daemon-reload`, puis `enable --now`.
- Le service tourne avec `User=${SUDO_USER:-id -un}` (HOME et snapshots de
  l'opérateur, pas de root), `WorkingDirectory=$INSTALL_DIR`, et exécute
  `NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh verify --all`.
- Signal dégradé : code 2 → unité en échec (`systemctl --failed`) et
  `ExecStopPost` crée `$FABSUITE_BACKUP_DIR/verify-degrade` avec horodatage et
  renvoi vers `journalctl -u fabsuite-verify.service` ; le marqueur est supprimé
  à la prochaine vérification saine.
- Calendrier configurable : `FABSUITE_VERIFY_ON_CALENDAR` (défaut `daily`),
  timer `Persistent=true`, nom de service/timer fixe.
- `HELPER_VERSION` passe à `2026-11-19-suite-backup-v9` ; doc README (dont
  équivalent cron), INSTALL_UBUNTU, env example.

**Verifications**
- Test d'intégration helper avec `sudo`/`systemctl` simulés et `OnCalendar`
  personnalisé : unités générées, `User`, `verify --all`, marqueur, `EXIT_STATUS`,
  `daemon-reload` et `enable --now`.
- Assertions de câblage (`install-verify-timer`, `run_install_verify_timer`).
- `bash -n`, suite `tests/`.

**Risques / non couverts**
- Le timer n'est pas exposé dans le GUI (installation via helper uniquement) et
  l'exécution réelle sous systemd n'a pas été testée dans cette VM.
- `FABSUITE_BACKUP_DIR` doit être défini dans `fabsuite-ubuntu.env` si le dossier
  n'est pas `$HOME/backup-fabsuite`, pour que service et installateur visent le
  même chemin.

**Prochaine action** : afficher l'état du timer et du marqueur dans le GUI SSH,
puis proposer une date de snapshot maximale (fraîcheur).

---

## 2026-11-19 — Suite : bouton « Vérifier les snapshots » dans le GUI SSH

**Objectif** : lancer `verify --all` depuis l'onglet SSH et voir immédiatement
les snapshots dégradés, sans passer par le terminal.

**Implementation**
- Carte « Sauvegarde & restauration » : bouton **Vérifier les snapshots**
  (`action_verify_snapshots`), disponible en mode Serveur SSH uniquement.
- Backend : `_verify_worker` exécute `./fabsuite-ubuntu.sh verify --all` via
  `_exec_remote_capture` (nouveau : journalise la sortie et retourne code +
  texte, sans lever sur code non nul). `_exec_remote_logged` délègue désormais à
  ce helper, sans duplication.
- `_parse_verify_output` extrait le bilan et les snapshots `INVALIDE` avec
  leur(s) erreur(s) ; alerte « Snapshots valides », « Snapshots degrades » ou
  « Mise a jour requise » si le marqueur du helper est présent.
- Doc : README (carte SSH).

**Verifications**
- 4 tests backend : bilan valide, snapshots dégradés (nom + erreur + bilan),
  module ancien (invite `update`, sans marqueur technique), erreur SSH.
- Suite `tests/` et `py_compile`.

**Risques / non couverts**
- Le rendu du bouton et le défilement de l'alerte n'ont pas été vus dans un
  navigateur.

**Prochaine action** : planifier `verify --all` périodiquement (timer) et
proposer un bouton « Vérifier ce snapshot » dans le modal de restauration.

---

## 2026-11-19 — Suite : vérification des snapshots (`verify`)

**Objectif** : détecter un snapshot dégradé (archive altérée, base corrompue,
manifeste modifié) sans attendre un restore.

**Implementation**
- `suite_backup.py verify --snapshot <dossier>` : relit manifeste et marqueur via
  `_erreurs_snapshot`, recalcule le sha256, contrôle les membres avec
  `_verifier_membres` puis relit chaque archive (`_verifier_archive`, intégrité
  SQLite incluse). Aucune écriture, aucun code de vérification dupliqué.
- `verify --dest <racine> --all` : contrôle tous les snapshots datés du dossier,
  affiche `ok`/`INVALIDE` par snapshot, un bilan, et sort en 2 si l'un échoue.
- `--all` ajouté au parseur ; `--dest` reste exigé pour `snapshot`/`list`/`restore`.
- Helper : action `verify [--snapshot …] [--all] [--dest …]`, défaut
  `FABSUITE_BACKUP_DIR`, garde-fou « MISE A JOUR REQUISE » si le module installé
  n'a pas `verifier_snapshot` ; `HELPER_VERSION` passe à
  `2026-11-19-suite-backup-v8`.
- Docs : README, INSTALL_UBUNTU.

**Verifications**
- 5 tests module : snapshot sain, archive altérée, manifeste altéré, base
  corrompue avec sha256 valide, `--all` avec un snapshot sur deux invalide.
- Tests helper : `verify` valide de bout en bout et garde-fou module ancien.
- `bash -n`, `py_compile`, suite `tests/`.

**Risques / non couverts**
- `verify --all` ne parcourt que les dossiers au nom `suite-…` ; un snapshot
  renommé se vérifie avec `--snapshot` explicite.
- Pas encore de planification automatique ni de bouton GUI pour lancer `verify`.

**Prochaine action** : exposer « Vérifier » dans le GUI SSH et planifier un
`verify --all` périodique.

---

## 2026-11-19 — Suite : module ancien et listing des volumes

**Objectif** : face à un `suite_backup.py` installé avant `volumes`, remplacer
l'erreur argparse du helper par une invite claire à lancer `update`.

**Implementation**
- Helper : `volumes` vérifie la présence de `def lister_volumes` dans le module
  installé et émet `[volumes] MISE A JOUR REQUISE: … ./fabsuite-ubuntu.sh update`
  (code 2) au lieu de laisser argparse échouer. Même garde-fou pour `snapshots`
  (`def lister_snapshots`, commande `list`).
- GUI : `list_volumes` et `list_snapshots` reconnaissent ce marqueur et
  renvoient un message dédié (« ancien suite_backup.py … lance update … puis
  rouvre le modal »), sans revalider le manifeste côté interface.
- Le message tient en une phrase (le hint est un `<p>` sans `pre-line`) et le
  hint accepte désormais les retours à la ligne (`white-space: pre-line`) pour
  les erreurs multi-lignes du helper ; test : pas de `\n` dans le message.
- Doc : README (comportement du modal sur serveur non à jour).

**Verifications**
- Test backend GUI : marqueur → message actionnable, sans texte technique.
- Test helper paramétré : module factice sans `list`/`volumes` → code 2 et
  invitation `update` pour `volumes` et `snapshots`.
- Suite `tests/` et `bash -n`.

**Risques / non couverts**
- La détection porte sur la définition `lister_volumes` : un module modifié à la
  main sans cette fonction mais avec la commande serait signalé à tort (cas
  hors workflow standard).

**Prochaine action** : si utile, appliquer la même invite aux autres actions
récentes (`snapshots`) pour un serveur très ancien.

---

## 2026-11-19 — Suite : volumes du snapshot dans le modal de restauration

**Objectif** : choisir dans le GUI SSH les volumes à restaurer, sans que
l'interface ne reimplemente les controles du module.

**Implementation**
- Module : commande `volumes --snapshot <dossier>` → `App/role|taille`, avec
  `lister_volumes` qui reutilise `_erreurs_snapshot` (format, statut, marqueur,
  empreinte du manifeste), desormais partage avec `restaurer_snapshot`.
- Helper : action `volumes --snapshot` delegant a `suite_backup.py volumes` ;
  `HELPER_VERSION` passe à `2026-11-19-suite-backup-v7`.
- GUI : `list_volumes(snapshot)` (backend), modal avec liste multi-selection
  rechargee au changement de snapshot, hint « aucune sélection = tous les
  volumes » ; `action_restore(snapshot, destination, sources)` transmet chaque
  volume via `--source` et rappelle la selection dans l'alerte de fin.
- `--dest` du CLI module devient optionnel pour laisser `volumes` sans
  destination ; `snapshot`, `list` et `restore` l'exigent toujours.

**Verifications**
- Tests backend GUI : parsing `volumes`, erreur SSH, transmission des
  `--source` (nettoyage des vides) et de la sélection par `action_restore`.
- Test module : `lister_volumes` + CLI `volumes`, snapshot invalide refusé.
- `bash -n`, `py_compile`, `node --check`, suite `tests/`.

**Risques / non couverts**
- La liste des volumes vient du manifeste ; une archive alteree n'est detectee
  qu'au `restore`, qui revalide sha256 et membres.

**Prochaine action** : verifier le rendu du modal dans un navigateur (non fait
ici) et, si utile, proposer une copie assistee du staging vers les donnees.

---

## 2026-11-19 — Suite : restauration ciblée par application ou volume

**Objectif** : restaurer un seul volume (`Fabtrack/data`, `FabHome/icons`…) sans
extraire tout le snapshot, pour remettre une base sans écraser les uploads.

**Implementation**
- `suite_backup.restaurer_snapshot(..., selection=[...])` : `--source APP|ROLE`
  répétable (`APP/ROLE` accepté), vérifié contre le manifeste ; une sélection
  absente du snapshot refuse la restauration.
- Contrôles inchangés : manifeste + `snapshot.ok` (sha256), destination vide non
  symlink, `sha256` et membres de chaque archive retenue ; les volumes non
  demandés sont listés (`skipped`) et ignorés.
- CLI `restore --source ...` ; helper `restore ... --source ...` transmet
  l'option (le `--source APP|ROLE|CHEMIN` du snapshot garde son sens).
- `HELPER_VERSION` passe à `2026-11-19-suite-backup-v6`.

**Verifications**
- 3 tests module : sélection d'un volume (seul volume extrait, l'autre en
  `skipped`), sélection absente refusée sans écriture, CLI ciblée.
- Test d'intégration helper complété : `--source FabHome|data` n'extrait que la
  base, `FabHome/icons` reste hors du staging.
- `python3 -m unittest discover -s tests -p 'test_suite_backup.py'` et suite
  racine ; `bash -n fabsuite-ubuntu.sh`.

**Risques / non couverts**
- L'intégrité SQLite n'est pas rejouée à la restauration (déjà vérifiée au
  snapshot) ; la copie vers les chemins de données reste manuelle.

**Prochaine action** : exposer la sélection de volumes dans le GUI SSH.

---

## 2026-11-19 — Suite : backup et restore dans le GUI SSH

**Objectif** : lancer un snapshot et restaurer un snapshot choisi depuis le GUI,
sans reimplementer la logique dans l'interface.

**Implementation**
- Carte « Sauvegarde & restauration » dans l'onglet SSH : bouton **Sauvegarder**
  (confirmation, appel `./fabsuite-ubuntu.sh backup`) et bouton **Restaurer un
  snapshot** (liste des snapshots valides, choix, destination optionnelle).
- Backend GUI : `action_backup`, `action_restore(snapshot, destination)`,
  `list_snapshots()` ; `_helper_command`/`_run_helper_action` acceptent des
  arguments supplementaires (`--snapshot`, `--dest`) et un timeout de 900 s pour
  backup/restore.
- Nouvelle action helper `snapshots` : liste `chemin|ok|date` via
  `suite_backup.py list`, qui reutilise `_snapshots`, `_snapshot_valide` et
  `_date_snapshot` (aucune logique de sauvegarde dupliquee).
- Le GUI filtre les snapshots invalides, affiche des alertes dediees en cas de
  succes/echec et rappelle que la copie vers les donnees reste manuelle.
- Staging par defaut : destination vide dans le GUI -> le helper applique
  `FABSUITE_RESTORE_DIR` / `~/restore-fabsuite/<snapshot>`.
- `HELPER_VERSION` passe a `2026-11-19-suite-backup-v5`.

**Verifications**
- 8 tests backend GUI (`tests/test_ssh_gui_backup.py`) : commande helper
  backup/restore, filtrage des snapshots invalides, erreur SSH, messages de
  succes/echec, transmission du staging, refus d'un snapshot vide.
- Test module `list` (statuts + sortie CLI) ; 27 tests `tests/test_suite_backup.py`.
- Suite racine : 56 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu), exit 0.
- `node --check web/js/app.js` et `bash -n fabsuite-ubuntu.sh` : OK.

**Risques / non couverts**
- Pas de test d'integration GUI/Eel reel (necessite un navigateur) ; seuls les
  appels backend et le cablage HTML/JS sont verifies.
- La liste des snapshots depend de la version du module presente dans
  `INSTALL_DIR` (un `update` est necessaire sur un serveur ancien).
- Toujours pas de copie automatique du staging vers les chemins de donnees.

---

## 2026-11-19 — Suite : restauration d'un snapshot renomme

**Objectif** : ne plus refuser un snapshot intact dont le dossier a ete
renomme ou copie.

**Implementation**
- Suppression du controle comparant `manifest["snapshot"]` au nom du dossier :
  ce nom n'est pas authentifie. Restent verifies le manifeste, le marqueur
  `snapshot.ok`, son `manifest_sha256` et le `sha256` de chaque archive, ainsi
  que les chemins/classes de membres.
- Test : snapshot valide copie dans `sauvegarde-renommee/`, restauration
  complete acceptee (SQLite + uploads).

**Verifications**
- 26 tests du module (nouveau test de copie/renommage) : OK.
- Suite racine : 47 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu), exit 0.

---

## 2026-11-19 — Suite : restauration verifiee d'un snapshot

**Objectif** : restaurer un snapshot sans jamais ecrire de donnees non
verifiees, et sans permettre a une archive piegee de sortir de la destination.

**Implementation**
- `restaurer_snapshot()` dans `suite_backup.py` + commande
  `restore --snapshot <dossier> --dest <dossier vide>`.
- Verification avant toute extraction : format, `status=ok`, nom coherent avec
  le manifeste, presence de `snapshot.ok`, `manifest_sha256` identique au
  manifeste, `sha256` de chaque archive, lisibilite gzip/tar des membres.
- Refus : snapshot invalide, archive alteree, membre absolu, `..`, backslash,
  hors `App/role`, membre non fichier/dossier (liens, devices), destination
  non vide, fichier ou lien symbolique.
- Extraction manuelle member par member, avec confinement
  `Path.resolve().relative_to(destination)` re-verifie ; rien n'est cree avant
  la fin des verifications.
- Helper : action `restore --snapshot <dossier> [--dest <dossier>]`, staging
  par defaut `$FABSUITE_RESTORE_DIR` ou `$HOME/restore-fabsuite/<snapshot>` ;
  resolution du module factorisee dans `resolve_suite_backup_module()` ;
  `HELPER_VERSION` passe a `2026-11-19-suite-backup-v4`.
- Docs : README, INSTALL_UBUNTU, `FABSUITE_RESTORE_DIR` dans l'env example.

**Verifications**
- 25 tests du module, dont 9 pour la restauration : restauration valide
  (SQLite + uploads relus), CLI module, action helper reelle, snapshot invalide,
  manifeste altere, archive alteree, traversal + lien symbolique dans
  l'archive, destination symlink, destination non vide.
- `bash -n fabsuite-ubuntu.sh` OK.
- Suite racine : 46 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu : contrat
  FabInventory absent), exit 0.

**Risques / non couverts**
- Restauration en staging uniquement : la copie vers les chemins de donnees en
  place reste manuelle et volontairement non automatisee.
- Pas de selection d'une app/role : toutes les archives valides du snapshot
  sont extraites.
- Une erreur d'ecriture pendant l'extraction peut laisser une destination
  partielle, a supprimer avant de reessayer.
- L'integrite SQLite n'est pas revalidee a la restauration : elle l'a ete a la
  creation et les archives sont couvertes par leur sha256.

**Prochaine action** : exposer backup/restore dans le GUI, puis proposer une
restauration ciblee par application.

---

## 2026-11-19 — Suite : rotation des snapshots

**Objectif** : eviter l'accumulation des snapshots sans risque de perdre la
derniere sauvegarde saine.

**Implementation**
- `rotation_snapshots()` dans `suite_backup.py`, appelee par le CLI apres un
  snapshot **valide** uniquement (une serie d'echecs n'efface pas l'historique).
- Retention configurable : `FABSUITE_BACKUP_RETENTION_COUNT` (defaut 7) ou
  `FABSUITE_BACKUP_RETENTION_DAYS` (> 0, prioritaire) ; `0` desactive.
  Options CLI equivalents : `--retention-count`, `--retention-days`.
- Sont toujours conserves : le snapshot qui vient d'etre cree et le dernier
  snapshot valide (manifeste `status=ok` + `snapshot.ok`), meme hors quota.
- Seuls les dossiers directs nommes `suite-<horodatage>[-label]` avec manifeste
  sont candidats ; les liens symboliques sont ignores.
- Sortie : `[backup] rotation (snapshots 7): N supprime(s), M conserve(s)` ;
  une erreur de suppression est un avertissement, jamais un echec du snapshot.
- `HELPER_VERSION` passe a `2026-11-19-suite-backup-v3`.

**Verifications**
- 3 nouveaux tests : retention par nombre (quota 1, dernier valide epargne),
  retention par jours (dernier valide de 40 jours epargne), application via le
  CLI avec `FABSUITE_BACKUP_RETENTION_COUNT=1`.
- Suite racine : 37 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu : contrat
  FabInventory absent), exit 0.

**Risques / non couverts**
- Une suppression partielle (permission, disque) laisse le dossier en place et
  produit un avertissement ; pas de reprise automatique.
- La restauration reste manuelle.

**Prochaine action** : ajouter `restore` (extraction verifiee, garde-fou de
chemin) puis exposer backup/restore dans le GUI.

---

## 2026-11-19 — Suite : snapshot automatique avant update

**Objectif** : garantir qu'une mise a jour du helper ne demarre pas sans
sauvegarde verifiee, tout en laissant une porte de sortie explicite si le
snapshot est invalide.

**Implementation**
- `run_update()` appelle `run_update_prebackup()` avant `bootstrap_repo` :
  le snapshot est pris avant tout `git fetch/reset` et tout rebuild.
- Snapshot valide : message clair puis poursuite.
- Snapshot invalide : bloc d'avertissement rappelant que les donnees ne sont
  pas sauvegardees, puis
  - terminal interactif : confirmation `y/N` (defaut : annulation) ;
  - mode non interactif (GUI/automatisation) : poursuite automatique avec
    avertissement (une mise a jour urgente ne reste pas bloquee) ;
  - `FABSUITE_UPDATE_REQUIRE_VERIFIED_BACKUP=1` : update annule (exit 2) ;
  - `FABSUITE_UPDATE_SKIP_BACKUP=1` : snapshot non pris du tout.
- Sans checkout git dans `INSTALL_DIR`, le snapshot est ignore avec un message
  (premier deploiement, rien a proteger).
- `HELPER_VERSION` passe a `2026-11-19-suite-backup-v2`.

**Verifications**
- 13 tests `tests/test_suite_backup.py`, dont 5 sur l'update : snapshot cree
  avant preflight, poursuite non interactive sur snapshot invalide, annulation
  en mode strict, desactivation explicite, absence de checkout git.
- `bash -n fabsuite-ubuntu.sh` OK.
- Suite racine : 34 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu : contrat
  FabInventory absent), exit 0.

**Risques / non couverts**
- Le chemin interactif `y/N` n'est pas automatise (necessite un terminal) ; il
  est couvert par le code, pas par un test.
- La premiere mise a jour apres deploiement de ce helper utilise encore
  l'ancien monorepo installe, qui ne contient pas `suite_backup.py` : le
  snapshot echoue alors avec un message clair, et l'update continue en mode
  non interactif (prochaine mise a jour protegee).
- Les snapshots ne sont toujours pas rotates et la restauration reste manuelle.

**Prochaine action** : ajouter `restore` et la rotation des snapshots, puis
les exposer dans le GUI.

---

## 2026-11-19 — Suite : snapshot de sauvegarde verifie

**Objectif** : disposer d'une sauvegarde unifiee et fiable des cinq
applications avant toute mise a jour, sans dependre des exports propres a
PretGo et Fabtrack.

**Implementation**
- `./fabsuite-ubuntu.sh backup` : execute d'abord `check-data-safety` (un
  risque de chemin annule le snapshot), resout les volumes avec la meme
  fonction que ce pre-check, puis appelle `suite_backup.py` du monorepo.
- `suite_backup.py` cree un dossier horodate
  (`$HOME/backup-fabsuite/suite-AAAA-MM-JJ-HHMMSS`, surchargeable par
  `FABSUITE_BACKUP_DIR`) avec une archive `tar.gz` par application et par
  volume : FabHome (data, icons), Fabtrack (data, uploads), PretGo (data,
  uploads), FabBoard (data, uploads), FabInventory (data, uploads inclus).
- Verification avant validation : chaque archive est relue entierement, et
  chaque base SQLite qu'elle contient est extraite puis passee a
  `PRAGMA integrity_check`. `manifest.json` (sources, tailles, SHA-256,
  integrite, avertissements) est ecrit dans tous les cas ; `snapshot.ok`
  n'apparait que si tout est sain. Une source absente est un avertissement,
  un snapshot sans aucune donnee est refuse.
- `HELPER_VERSION` passe a `2026-11-19-suite-backup-v1`.

**Verifications**
- 8 tests `tests/test_suite_backup.py` : archive/restauration d'une base et
  d'un upload, base corrompue qui invalide le snapshot (pas de marqueur),
  source absente, snapshot sans donnee, refus d'ecrasement, CLI, et
  execution reelle du helper avec un faux Docker (pre-check, chemins,
  archives, marqueur).
- `bash -n fabsuite-ubuntu.sh` OK.
- Suite racine : 29 tests OK.
- Campagne `suite_tests.py --offline` : 9/9 PASS (1 SKIP attendu : contrat
  FabInventory absent), exit 0.

**Risques / non couverts**
- Snapshot pris a chaud, applicatifs demarres : une ecriture pendant
  l'archivage peut produire une base incoherente ; l'integrite le detecte et
  invalide le snapshot, mais il faut alors arreter la suite et relancer.
- Pas encore d'action de restauration ni d'entree dans le GUI : le snapshot
  se restaure en extrayant les archives.
- Aucune rotation automatique des snapshots (ils s'accumulent dans
  `~/backup-fabsuite`).

**Prochaine action** : ajouter `restore` (extraction verifiee + garde-fou de
chemin) et la rotation des snapshots, puis exposer les deux actions dans le
GUI.

---

## 2026-11-19 — PretGo : purge des lignes `blocked` reversible

**Objectif** : rendre annulable la purge des lignes `blocked` redondantes de
l'historique des rappels.

**Implementation**
- Nouvelle table `rappels_email_log_archive` (`COLONNES_JOURNAL_RAPPELS`
  plus `archive_id`, `archived_at`, `archive_reason`), creee par `init_db()`
  a partir de `SQL_CREATION_TABLE_ARCHIVE_RAPPELS` : un seul DDL, partage
  avec les tests, sans creation dynamique ni duplication de schema.
- `database.purger_lignes_blocked_inutiles(conn)` archive en un seul
  `INSERT ... SELECT` les lignes a supprimer avant leur `DELETE`.
  Restaurer une ligne = la reinserer dans `rappels_email_log` depuis
  l'archive.
- Le message de reprise au demarrage indique l'archivage et le nom de la
  table.

**Verifications**
- `test_la_purge_archive_les_lignes_supprimees` : seules les lignes
  supprimees sont archivees, colonne par colonne (dont `error_message` et
  `depassement_heures` non par defaut), puis restauration a l'identique de
  tout l'historique.
- `test_init_db_cree_la_table_d_archive` : la table et ses colonnes existent
  apres un `init_db()` reel sur une base temporaire.
- Suite PretGo : 63 tests OK ; campagne `suite_tests.py --app pretgo
  --offline` 2/2 PASS.

**Risques / non couverts**
- L'archive n'est jamais purgee automatiquement : elle grandit avec les
  purges successives (volumes attendus faibles).
- Aucune commande de restauration en interface : la reprise se fait en SQL
  depuis l'archive.

**Prochaine action** : exposer une restauration depuis l'archive dans
l'admin si le besoin se presente.

---

## 2026-11-18 — PretGo 1.11.2 : reprise douce de l'historique des rappels

**Objectif** : alleger l'historique en supprimant les lignes `blocked`
historiques devenues inutiles, sans toucher aux tentatives reelles.

**Implementation**
- `database.purger_lignes_blocked_inutiles(conn)` : conserve la premiere
  ligne `blocked` de chaque episode (entre deux tentatives reelles) et
  supprime les suivantes. Les lignes `sent` et `failed` ne sont jamais
  touchees, la numerotation des tentatives reste donc identique.
- Appelee dans `init_db()` (reprise au demarrage), idempotente, avec un
  message si des lignes sont supprimees.

**Verifications**
- Nouveau test `test_la_reprise_supprime_les_blocked_redondants`
  (episodes multiples, compteur et numeros intacts, idempotence).
- Suite PretGo : 61 tests OK.
- Smoke test sur une base temporaire : 3 lignes redondantes supprimees,
  les lignes `sent` conservees.

**Risques / non couverts**
- La purge ne conserve qu'une ligne par episode : les horodatages des
  relances bloquees successives d'un meme episode sont perdus (choix
  assume, ils n'apportaient aucune information utile).
- Aucune restauration automatique : la suppression n'est pas journalisee
  au-dela du compteur affiche au demarrage.

---

## 2026-11-18 — PretGo 1.11.1 : historique des rappels plus lisible

**Objectif** : verifier dans le navigateur l'historique des rappels avec un
melange de lignes envoyees, echouees et bloquees, puis corriger la lecture.

**Verification navigateur** (base de demonstration isolee, plafond 12)
- 8 tentatives reelles (6 envoyees, 2 en echec) affichent 1/12 a 8/12.
- Les 2 lignes bloquees affichent `—`.
- Cartes coherentes : 6 envoyes, 2 erreurs, 8 tentatives.

**Ajustements**
- Date et en-tete « Pret ID » sur une seule ligne (`text-nowrap`).
- Colonne « Tentative » centree et sans retour a la ligne.
- `—` des lignes bloquees accompagne d'une infobulle expliquant qu'il ne
  s'agit pas d'une tentative d'envoi.

**Verifications**
- 60 tests PretGo OK, anciens scripts rappels OK. Gates OK.

**Risques / non couverts**
- Verification faite sur une copie de demonstration (donnees controlees),
  pas sur la base de production.

---

## 2026-11-17 — PretGo 1.11.0 : compteur de rappels fiable

**Objectif** : corriger le « 13/12 » des rappels email, qui melangeait la
prochaine tentative et les tentatives deja faites, et dont les lignes de
blocage faussaient le quota.

**Completed**
- `compter_tentatives_pret` ne compte que les tentatives reelles
  (`sent` + `failed`), jamais les lignes `blocked` ; les statistiques
  « Tentatives » suivent la meme regle.
- L'affichage et le mail utilisent « tentative / limite configuree » :
  premier envoi `1/12`, douzieme `12/12`, plus de `13/12` ni de `1/0`.
- Une seule ligne `blocked` par episode de blocage (pas une par passage du
  scheduler) : relever le plafond debloque vraiment le pret.
- Historique : `numero_tentative_pret` donne le rang de chaque tentative au
  moment de l'envoi ; les lignes bloquees affichent `—`.
- L'apercu d'email utilise le plafond configure au lieu de `3` en dur.
- Tests `tests/test_compteur_rappels.py` (5) : compteur hors blocked,
  plafond affiche, une seule ligne blocked + deblocage apres relevement,
  contenu du mail `3/12`, numerotation de l'historique.

**Verifications**
- 60 tests PretGo OK, anciens scripts `test_email_rappels.py` (18/18) et
  `test_email_historique.py` OK. Gates OK.

**Risques / non couverts**
- Les lignes `blocked` deja presentes en production ne sont pas migrees :
  elles ne comptent plus dans le quota (donc sans effet), mais restent
  visibles dans l'historique avec `—`.

---

## 2026-11-17 — Fabtrack 2.13.1 : lisibilite des depassements

**Objectif** : verifier dans le navigateur la timeline et la carte des
depassements sur une periode avec alerte, puis corriger ce qui gene la
lecture.

**Verifications navigateur** (jeu de 3 saisies, seuil 500 g, mois puis
semaines)
- Timeline : encadrement rouge present sur les periodes en alerte,
  infobulle « Depassements : 2 », texte sous le graphique.
- Carte : seuils en vigueur (« Impression 3D 500 g ») et les deux lignes
  au-dessus du seuil (1200 g et 900 g, ecarts +700 et +400).
- CSV : bouton et route verifies.

**Ajustements**
- Infobulle : titre de periode en clair (« nov. 2026 », « Semaine du
  16/11/2026 ») au lieu de la cle brute `2026-11`.
- Legende : `generateLabels` garde la couleur de la categorie ; le contour
  rouge ne laisse plus croire que toute la serie est en alerte.
- Carte : dates au format francais (`17/11/2026 10:15`) et accords au
  pluriel corrects (1 periode / 2 periodes, 1 depassement / 2 depassements).
- Test : le HTML doit contenir le titre d'infobulle, `generateLabels` et
  `formatDateHeure`.

**Verifications**
- 88 tests Fabtrack OK, campagne offline 9/9 (1 SKIP), `node --check` sur le
  script de la page OK. Gates OK.

**Risques / non couverts**
- La carte « Repartition par preparateur » reste vide quand les saisies
  n'ont pas de `preparateur_id` (constat visuel, hors perimetre de cette
  session) : a traiter comme suite.
- Le tableau masque referent/classe sous 992 px (comportement responsive
  voulu).

---

## 2026-11-17 — Fabtrack 2.13.0 : depassements sur la timeline, export et dettes

**Objectif** : rendre l'historique des seuils vraiment diagnosticable dans
les statistiques, et solder trois petites dettes de l'ecran.

**Completed**
- Semaines ISO : le regroupement `week` est identifie par le lundi de la
  semaine (`strftime('%Y-%m-%d', ..., 'weekday 0', '-6 days')`) et le front
  affiche « Semaine du JJ/MM » ; plus de numero `%W` faux au 1er janvier.
- Timeline : les periodes contenant un depassement sont encadrees en rouge,
  avec une infobulle et un texte sous le graphique ; le pas de regroupement
  reste adaptatif.
- Carte « Depassements de seuil » : seuils en vigueur sur la periode, liste
  des saisies au-dessus du seuil de leur epoque (date, type, projet,
  valeur, seuil, ecart, referent, classe) et bouton d'export CSV.
- API : `_depassements_periode` partage par `/api/stats/timeline` (champs
  `depassements`, `depassements_rows`, `seuils_periode`),
  `/api/stats/depassements` (filtres `date_debut`/`date_fin` en plus du mode
  `jours`) et `/api/export/depassements.csv`.
- Message explicite « Aucune saisie entre le ... et le ... » quand la
  periode ne contient aucune donnee, au lieu de cartes a zero.
- Test DOM leger (`tests/test_statistiques_ui.py`, Node sans dependance) :
  execute le vrai gestionnaire `appliquerPeriodeSeuil` sur un DOM minimal
  et verifie dates, bascule « Periode personnalisee » et pas de
  regroupement, y compris les bornes ouvertes.
- Tests : semaines ISO autour du 1er janvier, agregation et detail des
  depassements, seuils en vigueur, periode vide, API et CSV.

**Verifications**
- 88 tests Fabtrack OK (dont 5 nouveaux). Page `/statistiques` et endpoints
  verifies en direct (200, timeline enrichie, CSV avec en-tete). Gates OK.

**Risques / non couverts**
- Le rendu visuel de la timeline (encadrements rouges) n'a pas ete inspecte
  dans un navigateur : les donnees et le cablage sont testes.
- Le CSV d'export reprend les filtres de la page (dates, referent, classe,
  mot-cle), mais pas de filtre par categorie.

---

## 2026-11-17 — Fabtrack 2.12.0 : pas de regroupement adapte a la periode

**Objectif** : une periode courte appliquee depuis l'historique des seuils
restait lissee au mois dans la timeline.

**Completed**
- `_pas_regroupement` calcule le pas avec la duree : jour jusqu'a 31 jours,
  semaine jusqu'a 120 jours, mois au-dela. Une periode ouverte (premier
  seuil sans date ou periode en cours) reste au mois.
- Chaque periode expose `group_by`, rendu en `data-group-by` ; le clic
  l'applique au selecteur « Regrouper par » avant de recharger.
- Test `test_le_pas_de_regroupement_suit_la_duree_de_la_periode` : quatre
  periodes (ouverte, 20 jours, 114 jours, ouverte) doivent donner
  month/day/week/month, et les trois pas doivent apparaitre dans le HTML.

**Verifications**
- 21 tests du module seuils OK, 83 tests Fabtrack OK, campagne offline 9/9
  (1 SKIP). Page `/statistiques` verifiee en direct (200, `data-group-by`
  rendu). Gates OK.

**Risques / non couverts**
- Le clic n'est pas execute dans un navigateur ; le test verifie la regle
  cote serveur et le cablage HTML.

---

## 2026-11-17 — Fabtrack 2.11.1 : filtre d'annee scolaire synchronise

**Objectif** : apres un clic sur une periode de l'historique, le selecteur
d'annee scolaire restait sur l'ancienne valeur alors que les dates avaient
change.

**Completed**
- `appliquerPeriodeSeuil` appelle `syncSchoolYearSelection('custom')` apres
  avoir rempli les dates : le selecteur affiche « Periode personnalisee » et
  le texte d'aide decrit la nouvelle periode.
- Les raccourcis de periode (7j, 30j, semestre, annee, annee scolaire, tout)
  perdent leur etat actif, puisqu'aucun ne correspond plus aux dates.
- Test complete : le gestionnaire est extrait du HTML rendu et doit contenir
  la bascule `custom` et le retrait de la classe active, apres l'affectation
  des dates.

**Verifications**
- 20 tests du module seuils OK, 82 tests Fabtrack OK, campagne offline 9/9
  (1 SKIP). Gates OK.

**Risques / non couverts**
- Le DOM n'est pas execute : la synchronisation est verifiee par le code du
  gestionnaire, pas par un clic reel dans un navigateur.

---

## 2026-11-16 — Fabtrack 2.11.0 : periodes de seuil cliquables

**Objectif** : depuis l'historique des seuils, voir directement les saisies
qui ont produit les alertes d'une configuration donnee.

**Completed**
- `get_historique_seuils_affiche` expose les bornes ISO de chaque periode
  (`date_debut`, `date_fin`) en plus du libelle ; une periode ouverte n'a pas
  de borne.
- Chaque ligne de l'historique est cliquable (souris, Entree ou Espace) et
  applique ses dates aux champs de periode de la page, puis recharge les
  statistiques et le tableau des plus grosses saisies.
- Une periode en cours va jusqu'au jour meme ; un premier seuil sans date
  laisse le debut vide (tout l'historique).
- Test `test_les_periodes_de_l_historique_sont_cliquables` : presence du
  gestionnaire et des bornes ISO dans le HTML, puis verification que les
  dates de chaque periode isolent les bonnes saisies (septembre 1200 g
  signale, octobre desactive non signale, novembre 200 g signale).

**Verifications**
- 82 tests Fabtrack OK. Page `/statistiques` verifiee en direct : bornes ISO
  presentes et gestionnaire rendu. Gates OK.

**Risques / non couverts**
- Le clic n'est pas execute dans un navigateur (pas de test DOM) : le test
  verifie le cablage HTML et les donnees renvoyees pour les memes dates.

---

## 2026-11-16 — Fabtrack 2.10.0 : historique des seuils dans Statistiques

**Objectif** : afficher dans l'interface l'historique complet des seuils deja
stocke et expose par l'API, au lieu de le laisser inaccessible.

**Completed**
- `models.get_historique_seuils_affiche` : periodes par categorie (valeur,
  date de debut, veille du changement suivant, periode de desactivation,
  entree en cours). Un premier seuil sans date s'affiche « depuis toujours ».
- `GET /api/stats/seuils` expose `historique` (valeurs et dates brutes) en
  plus du seuil courant.
- Statistiques : nouvelle carte « Historique des seuils », accordeon par
  categorie avec periode / valeur / badge « desactive » / badge « actuel ».
- Apres un enregistrement de seuils, la carte d'historique est rechargee
  sans perdre les filtres de la page.
- Test `test_l_historique_des_seuils_est_affiche` : verifie le payload API
  (500 → desactive → 100) et le rendu HTML (3 changements, "Jusqu'au
  30/09/2026", "Du 01/10/2026 au 31/10/2026", "Depuis le 01/11/2026",
  "desactive", valeurs 500 g et 100 g, badge actuel).

**Verifications**
- 81 tests Fabtrack OK. Page `/statistiques` verifiee en direct avec un seuil
  (carte historique rendue, seuil remis a zero ensuite). Gates OK.

**Risques / non couverts**
- Rendu visuel de l'accordeon non inspecte (structure HTML seulement) ;
  l'ouverture/fermeture repose sur le data-api Bootstrap deja utilise ailleurs.

---

## 2026-11-16 — Fabtrack 2.9.4 : reactivation de seuil datee

**Objectif** : desactiver puis reactiver un seuil le traitait comme un premier
seuil, qui couvrait alors tout l'historique.

**Decision** : une reactivation est un changement comme un autre. Elle est
datee et ne s'applique qu'aux saisies posterieures ; la desactivation est
datee elle aussi (entree a 0), pour que les saisies anterieures gardent
l'ancien seuil et que la periode desactivee ne soit plus signalee.

**Completed**
- `_desactiver_seuil` : la desactivation ajoute une entree `{valeur: 0,
  depuis: jour}` au lieu d'effacer l'historique.
- `get_seuils_alerte` ignore une derniere entree a 0 (categorie sans seuil
  courant) ; l'API expose `desactive` et l'ecran affiche « desactive le ... ».
- Audit CLI : les entrees a 0 sont conservees et affichees « desactive ».
- Test `test_desactiver_puis_reactiver_reste_date` : seuil 500 g, desactive
  le 01/10, reactive a 100 g le 01/11 ; septembre garde 500 g (1200 signale,
  300 non), une saisie du 15/10 n'est pas signalee, le 05/11 suit 100 g.
- Les categories absentes d'un PUT restent retirees (les clients envoient
  toutes les categories, y compris desactivees).

**Verifications**
- 79 tests Fabtrack OK. Gates notes/changelog OK. Campagne offline 9/9.
- Completude (meme version) : `test_saisie_pendant_desactivation_sans_alerte_ni_notification`
  verifie qu'une saisie datee pendant la periode desactivee (900 g, seuil 500 g
  desactive le jour meme) passe sans 409 `alertes`, ne cree pas de notification
  `seuil-depasse-*` et ressort non signalee dans le tableau des statistiques.
- Isolation (meme version) : `setUp` vide consommations, types, preparateurs et
  seuils puis rejoue les donnees de reference. Les 18 tests de
  `test_seuils_alerte.py` passent seuls, dans l'ordre normal et dans l'ordre
  inverse, sans affaiblir les assertions ; les nettoyages manuels des tests
  ont ete retires.

**Risques / non couverts**
- L'ecran affiche l'etat « desactive le ... » mais l'historique complet n'est
  pas consultable dans l'interface (seulement via `get_seuils_alerte_historique`
  et l'audit).

---

## 2026-11-16 — Fabtrack 2.9.3 : seuil 2.9.0 conserve apres modification

**Objectif** : un seuil herite de 2.9.0 (une entree datee) qui etait modifie
passait a deux entrees ; les saisies anterieures a la premiere date perdaient
alors tout seuil.

**Completed**
- `set_seuils_alerte` : avant d'ajouter un changement date, une entree unique
  datee est normalisee en premier seuil (`depuis: ''`). Les saisies
  anterieures gardent donc l'ancien seuil, et le nouveau s'applique a partir
  du jour de la modification.
- Test `test_un_seuil_2_9_0_reste_historique_apres_modification` : seuil 3D
  de 500 g daté du 16/11, modifie a 100 g le jour meme ; les saisies de
  septembre restent comparees a 500 g (1200 g signale, 300 g non) et
  l'historique stocke commence par `depuis: ''`.

**Verifications**
- 78 tests Fabtrack OK. Gates notes/changelog OK. Campagne offline 9/9.

---

## 2026-11-16 — Fabtrack 2.9.2 : seuils 2.9.0 rattaches a l'historique

**Objectif** : les seuils enregistres en 2.9.0 portent une date ; leurs
anciennes saisies restaient invisibles malgre le correctif 2.9.1.

**Completed**
- `seuil_depuis_historique` (models) et `_seuil_effectif` (audit CLI) : un
  historique reduit a une seule entree est traite comme un premier seuil et
  s'applique a tout l'historique, meme si cette entree porte une date.
- Des qu'une deuxieme entree existe, les dates reprennent leur role : la
  modification ne requalifie pas les saisies anterieures.
- Tests : `test_un_seuil_unique_date_couvre_l_historique` (API, seuil 2.9.0
  date du 16/11 qui signale une saisie de septembre) et son equivalent pour
  l'audit CLI.

**Verifications**
- 77 tests Fabtrack OK. Gates notes/changelog OK. Campagne offline 9/9.

---

## 2026-11-16 — Fabtrack 2.9.1 : premier seuil applique a l'historique

**Objectif** : un seuil defini pour la premiere fois ne signalait pas les
saisies deja enregistrees, qui restaient invisibles.

**Completed**
- `set_seuils_alerte` : le premier seuil d'une categorie est enregistre sans
  date (`depuis: ''`) et s'applique donc a tout l'historique existant ; les
  changements suivants restent dates et ne requalifient pas le passe.
- Ecran Statistiques : la mention sous un seuil sans date devient « applique a
  tout l'historique ».
- Test `test_un_premier_seuil_couvre_l_historique_existant` : premier seuil
  500 g → la saisie de 1200 g de septembre est signalee, celle de 300 g non ;
  changement date a 100 g → 300 g n'est pas requalifie, mais une saisie du jour
  de 200 g l'est. Deux tests de seuils dates creent desormais un seuil de
  reference avant le changement date.

**Verifications**
- 75 tests Fabtrack OK. Gates notes/changelog OK. Campagne offline 9/9.

**Risques / non couverts**
- Reactiver un seuil apres l'avoir desactive le traite comme un premier seuil
  (il couvre alors l'historique) ; comportement coherent avec la demande mais
  non dote d'un test dedie.

---

## 2026-11-16 — Fabtrack 2.9.0 + FabBoard 3.6.0 : seuils dates et corrections guidees

**Objectif** : mettre en oeuvre, dans l'ordre recommande, les suites du suivi des
surfaces et des seuils : garde-fou a la saisie, correction assistee, audit
aligne sur les seuils, notification + widget TV, puis seuils dates.

**Completed**
- **Garde-fou a la saisie** : `_alertes_saisie` detecte une surface incoherente
  avec les dimensions (cm2/mm2) et un depassement de seuil, avant toute
  ecriture sur `POST /api/consommations` et `/batch`. Reponse 409
  `code: alertes` ; la saisie est rejouee avec `confirmer_alertes` apres
  confirmation, combinable avec la confirmation de doublon.
- **Correction assistee** : `PUT /api/consommations/<id>/surface`, bouton
  « Corriger » dans le tableau des plus grosses saisies (proposition = surface
  deduite des dimensions) et modale de confirmation.
- **Audit** : `audit_surface.py` lit les seuils par categorie et leur date,
  signale les depassements toutes unites et liste les corrections ;
  `--corriger --appliquer` ecrit les surfaces apres copie `.bak-<horodatage>`.
- **Seuils dates** : historique `[{valeur, depuis}]` dans `parametres`,
  `seuil_a_la_date` applique le seuil de l'epoque de chaque saisie ; `depuis`
  expose dans l'API et sous chaque champ de l'ecran Statistiques.
- **Suivi** : notification FabSuite `seuil-depasse-<id>` (3 plus forts
  depassements des 7 jours), `GET /api/stats/depassements`, et widget FabBoard
  `fabtrack_depassements` (modele, migration, sync worker, template).

**Verifications**
- 74 tests Fabtrack OK (11 nouveaux : garde-fou, correction, seuils dates,
  audit et sauvegarde, notification). 37 tests FabBoard OK.
- Page `/statistiques` en 200 avec la modale ; `GET /api/stats/seuils` (5
  categories), `GET /api/stats/depassements`, `GET /api/stats/surfaces` verifies
  sur l'instance locale. Gates notes/changelog OK.

**Risques / non couverts**
- Rendu navigateur non inspecte : la confirmation de saisie et la modale de
  correction ne sont pas verifiees visuellement.
- Widget FabBoard non rendu dans un dashboard reel (necessite Fabtrack en
  marche et une source synchronisee) ; presence et contrat couverts par les
  tests FabBoard.

**Prochaine action** : deployer, regler les seuils par categorie, puis utiliser
« Corriger » sur les saisies signalees ; `audit_surface.py --corriger` permet
un traitement en masse avec sauvegarde.

---

## 2026-11-16 — Fabtrack 2.8.0 : seuils d'alerte par categorie

**Objectif** : saisir un seuil propre a chaque categorie d'activite et mettre en
evidence les saisies qui le depassent.

**Completed**
- `models.get_seuils_alerte` / `set_seuils_alerte` : seuils stockes en JSON dans
  la table `parametres` (aucune migration de schema). Une valeur vide ou nulle
  desactive le seuil de la categorie.
- `GET /api/stats/seuils` liste les categories actives avec leur unite (g, m2,
  feuilles) et leur seuil ; `PUT` enregistre `{"seuils": {"<type_id>": valeur}}`.
- `/api/stats/surfaces` accepte `type_id` : quantite calculee dans l'unite de la
  categorie, tri par valeur ou par date, champs `seuil` / `depasse` par ligne et
  comptage des lignes signalees sur toute la periode (une ligne signalee n'est
  comptee qu'une fois).
- Statistiques : bloc « Seuils d'alerte par categorie » (un champ par categorie
  + Enregistrer), selecteur de categorie dans le tableau, quantite affichee dans
  la bonne unite et badge « > seuil » quand elle depasse.
- `surface_checks` : helpers `valeur_saisie`, `depasse_seuil` et table
  `COLONNES_QUANTITE` pour les trois unites.
- Huit tests (`tests/test_seuils_alerte.py`) : listing, enregistrement,
  valeurs invalides, depassements 3D / papier / decoupe, refus d'une categorie
  sans unite (400) et d'une categorie inconnue (404).

**Verifications**
- Suite Fabtrack complete : 64 tests OK. Campagne offline 9/9.
- Page `/statistiques` rendue en 200 avec les deux blocs ; `GET` et `PUT`
  `/api/stats/seuils` verifies sur l'instance locale (seuils remis a vide apres).
- `release_notes_gen --check` et `changelog_gen --check` : OK.

**Risques / non couverts**
- Rendu navigateur non inspecte (pas de capture) : structure HTML et API
  verifiees seulement.
- `audit_surface.py` conserve son seuil global `--seuil` ; les seuils par
  categorie sont ceux de l'ecran Statistiques.

**Prochaine action** : deployer, definir les seuils par categorie, puis
traiter les saisies signalees sur la page Statistiques.

---

## 2026-11-16 — Fabtrack 2.7.5 : plus grosses surfaces visibles dans Statistiques

**Objectif** : rendre consultables dans l'ecran Statistiques les tris de
l'audit des surfaces (plus grosses saisies, incoherences), sans passer par la
ligne de commande.

**Completed**
- `GET /api/stats/surfaces` : plus grosses surfaces de la periode (meme filtres
  que les stats : dates, referent, classe, mot-cle), tri `desc` par defaut ou
  `asc`, `limit` borne a 500. Le comptage des alertes porte sur toute la
  periode, pas seulement sur les lignes affichees.
- `Fabtrack/surface_checks.py` : seuils et diagnostic partages (ecart d'unite
  x10/x100/x1 000/x10 000/x1 000 000, depassement du seuil de 2 m2, surface
  sans dimensions). `audit_surface.py` et l'API utilisent la meme fonction,
  donc les deux signalent exactement les memes lignes.
- Statistiques : nouveau tableau « Plus grosses saisies de la periode »,
  triable par surface ou par date (clic sur l'en-tete), badge de controle par
  ligne et compteur « X saisie(s), Y signalee(s) ».

**Verifications**
- 9 nouveaux tests `tests/test_stats_surfaces.py` (diagnostic + API) : OK.
- Suite Fabtrack complete : OK. Page `/statistiques` rendue en 200 avec le
  tableau, API repond en JSON. Audit CLI inchange sur la base piegee.
- `release_notes_gen --check` et `changelog_gen --check` : OK.

**Prochaine action** : deployer, puis lancer l'audit sur la base de production
pour corriger les saisies signalees.

---

## 2026-11-16 — Fabtrack 2.7.4 : audit des surfaces de decoupe

**Objectif** : expliquer un total de surface de decoupe de 6 700 m2, dont 6 500 m2
sur l'annee scolaire en cours, juge incoherent avec l'activite reelle.

**Ce que l'investigation a etabli**
- Le calcul est juste et verifie de bout en bout (client de test Flask) :
  300 x 200 mm donne 0,06 m2 ; 3 occurrences 0,18 m2 ; 5 occurrences 0,30 m2 ;
  une surface manuelle de 0,5 m2 reste 0,5 m2. Le multiplicateur d'occurrences
  n'est applique qu'une fois.
- Les bornes d'annee scolaire sont justes : `annee_scolaire_debut/fin` sinon
  1er septembre -> 31 aout, decalage d'un an par annee precedente, borne haute
  `fin + 23:59:59`. Sur le jeu de controle : 1,04 m2 sur l'annee en cours,
  0,06 m2 sur l'annee precedente, 1,10 m2 au total.
- L'ecart vient donc des valeurs stockees, pas de l'agregation. Signature la
  plus probable : une surface saisie a la main en cm2 ou mm2 (0,06 m2 tape
  `600` ou `60000`), ou des dimensions saisies avec la mauvaise unite (mm vs cm,
  facteur 100).
- Bug reel corrige : dans l'historique, corriger une longueur ou une largeur ne
  recalculait pas la surface ; l'ancienne valeur restait enregistree.

**Completed**
- `Fabtrack/audit_surface.py` : audit en lecture seule (totaux par annee scolaire
  et par mois, surface par type, 15 plus grosses saisies, valeurs suspectes :
  au-dela du seuil, ecart x10/x100/x1 000/x10 000 avec les dimensions, surface
  sans dimensions). Options `--db`, `--json`, `--seuil`.
- `Fabtrack/tests/test_stats_annee_scolaire.py` : trois tests permanents sur les
  bornes de l'annee, le total par annee et le multiplicateur d'occurrences.
- `Fabtrack/templates/historique.html` : la surface se recalcule des que
  longueur ou largeur change dans la fenetre d'edition.
- Fabtrack 2.7.4, notes de version et changelog mis a jour.

**Verifications**
- Nouveaux tests : 3/3 OK. Suite Fabtrack complete : OK.
- Tests racine : 21 OK. `release_notes_gen --check` et `changelog_gen --check` : OK.
- Audit execute sur une base synthetique : 600 m2 et 60 000 m2 signales pour une
  piece de 0,06 m2 (facteurs x10 000 et x1 000 000), plus la saisie manuelle.

**Prochaine action** : lancer `python audit_surface.py` sur la base de production
(`docker compose exec fabtrack python audit_surface.py`) et corriger les saisies
listees ; envisager un avertissement a la saisie quand la surface manuelle
s'ecarte fortement des dimensions.

---

## 2026-11-15 — Check-up production de la suite avant deploiement

**Objectif** : passer en revue les cinq applications avant une mise en
production reelle, et corriger ce qui peut provoquer des erreurs ou des lenteurs
cote utilisateur.

**Completed**
- Fabtrack 2.7.3 : les statuts Raise3D sont interroges **en parallele** puis
  memorises 30 s (`raise3d.get_all_status(max_age=...)`). Le widget et les
  notifications plafonnent chaque appel a 2 s. Une imprimante hors ligne ne
  bloque plus la page ni la collecte des notifications FabHome.
- FabInventory 2.1.4 : le manifeste FabSuite expose le champ `status` exige par
  le contrat commun (`status=ok` deja fourni par `/api/fabsuite/health`).
- `suite_tests.py` : la campagne ne s'arrete plus au demarrage. L'interpreteur
  par defaut devient le Python courant (l'ancien chemin `FabStock/.venv/Scripts/
  python.exe` n'existe plus, ni sous Linux), avec repli automatique si
  un venv configure est absent.
- Couverture completee : FabBoard, FabHome et PretGo ont enfin leur couche 1
  (`unit_tests_dir`) et leur contrat offline (chemin corrige pour FabBoard),
  FabInventory entre dans la campagne (tests via `tests/run_all.py`, pages,
  manifeste). Les pages/API Fabtrack et PretGo du registre pointaient sur des
  routes inexistantes et produisaient sept faux echecs.
- Quatre tests permanents (`Fabtrack/tests/test_raise3d_status.py`) :
  parallelisme, cache, `max_age=0`, etancheite du cache aux modifications de
  l'appelant.

**Mesures** (instance locale, imprimantes injoignables = pire cas)

| Appel | Avant | Apres |
|---|---|---|
| `widget/raise3d-status` (premier appel) | > 6 s (timeout client) | 2,1 s |
| `widget/raise3d-status` (appel suivant) | > 6 s | 1 ms |
| `api/fabsuite/notifications` (cache chaud) | > 6 s | 3 ms |
| Campagne `suite_tests.py --online` | 12,5 s, 7 echecs | 2,3 s, 56/56 |

**Verifications executees**
- `python suite_tests.py --offline` : 9/9 (5 apps, contrat offline 4/4).
- `python suite_tests.py --online` : 56/56, 0 echec.
- `python smoke_test_apps.py` : 5 applications demarrees et verifiees.
- `python -m unittest discover -s tests` : 21 tests ; 4 echecs attendus et
  temporaires sur `tests/test_release_versions.py`, qui exige un tag par version
  (les tags `fabtrack-v2.7.3` / `fabinventory-v2.1.4` sont crees par le workflow
  de release apres le push).
- `release_notes_gen --check` et `changelog_gen --check` : OK sur Fabtrack et
  FabInventory.

**Risques ouverts / non couverts**
- Aucune verification navigateur dans ce tour : les ecrans sont valides par les
  tests et la campagne HTTP seulement.
- FabInventory n'a pas de `tests/contract_fabsuite.py` : sa couche 2 est ignoree
  (sa couche 1 et la couche reseau sont couvertes).
- Les adresses des imprimantes Raise3D restent en dur dans `raise3d.py` ; le
  premier chargement apres le cache coute jusqu'a 2 s par imprimante hors ligne.

**Prochaine action** : deployer puis remonter les incidents ; surveiller en
priorite les logs Fabtrack (`raise3d`, widgets) et FabHome (timeouts FabSuite)
pendant la premiere semaine d'exploitation.

---

## 2026-11-15 — PretGo 1.10.10 : badge d'alertes borne et chevauchements indexes

**Objectif** : le badge d'alertes, present sur toutes les pages, ne doit plus
dependre du volume de reservations.

**Completed**
- Badge plafonne a 99, affichage « 99+ » au-dela (`utils._ALERTES_BADGE_MAX`,
  `nb_alertes_plafonne`, templates `base.html` et `index.html`).
- Calcul borne : `get_reservation_risks(conn, limit=...)` ne materialise plus les
  couples (pret x reservation) — le curseur est parcouru sans `fetchall`, donc
  SQLite ne fournit que les lignes consommees avant la limite.
- Chevauchement des reservations : `_index_chevauchement` (debuts/fins tries +
  sommes cumulees) remplace la double boucle, N carres de comparaisons de dates
  deviennent N log N. Semantique stricte conservee (`O.debut < R.fin and
  O.fin > R.debut`, exclusion de soi, duree nulle geree).
- Quatre tests permanents (`PretGo/tests/test_alertes_volume.py`) : egalite
  index / calcul naif sur 60 intervalles aleatoires, plafond du badge, « 99+ »
  reellement rendu, cout du badge sous 1 s sur 600 reservations.
- Equivalence verifiee avant livraison : 84 alertes avant / 84 apres, 0 ecart de
  message ; 30 cas de conflits de creation identiques.
- Commit `fbd1d02`, tag `pretgo-v1.10.10`, release publiee, CI `Version
  consistency` run #61 (7 jobs) verte.

**Mesures** (page d'accueil, base de test)

| Reservations actives | Badge avant | Badge apres | Comptage complet avant | apres |
|---|---|---|---|---|
| 40 | 9,3 ms | 5,4 ms | 52,5 ms | 52,5 ms |
| 400 | 90 ms | 74 ms | 2 441 ms | 550 ms |
| 800 | 8 897 ms | 73 ms | 8 584 ms | 1 102 ms |
| 2 000 | — | 182 ms | — | 2 894 ms |

**Not completed**
- Le badge reste lineaire a environ 0,09 ms par reservation active : borner le
  cout a une constante exigerait de sortir le comptage du parcours complet des
  reservations (chantier distinct, avec risque de divergence).
- Verification navigateur des ecrans de creation faite a la main dans cette
  session, non encore automatisee.

**Commits**
- `fbd1d02` PretGo: borner le badge d'alertes et indexer les chevauchements

**Pushed branches**
- `main` (fast-forward `1a3d15b..fbd1d02`)

**Open risks**
- Le garde-fou double pret repose sur `inventaire.etat` : une ecriture directe en
  base qui ne pose pas `etat='prete'` permet deux prets ouverts sur le meme
  materiel. Constat fait sur un jeu de test seme en SQL, pas sur le parcours
  applicatif.
- Un pret court (1 h) reste refuse quand l'unique exemplaire est reserve dans la
  fenetre de verrouillage : comportement voulu du mode hybride, mais l'intention
  metier merite d'etre confirmee.
- Le plafond change ce que voit l'utilisateur au-dela de 99 alertes (« 99+ »).

**First next action for next session**
Arbitrer le refus d'un pret court face a une reservation imminente, et figer la
decision par un test.

## Handoff Note

Contexte utile au premier message suivant : la serie de performance PretGo
(1.10.5 -> 1.10.10) est terminee et livree ; les garde-fous SQL et version sont
en place dans les cinq applications ; la prochaine piste de gain est FabHome et
Fabtrack, jamais passes au crible de la campagne de charge.

## Passe d'entretien — pied de page, erreurs d'API, DNS rebinding

**Ce qui a change**
- FabHome : le pied de page ne force plus sa ligne d'etat sur une seule ligne ;
  avec un message de mise a jour, la page depassait la fenetre entre 701 et
  ~1000 px (mesure : 901 px de large a 844, 947 a 932). 390/360/320 restent
  identiques, 1440 aussi.
- FabHome : `/api/suite/apps/refresh`, l'enregistrement d'app et le test d'URL
  renvoient un message francais constant ; la trace technique reste dans le
  journal. Les erreurs 400/405 des API sont en JSON.
- FabHome : palette des raccourcis dans `models.SHORTCUT_PALETTE` uniquement ;
  `routes/launcher.py` en derive libelles et hex, un test garde le miroir CSS
  et interdit les hex dans `launcher.js`.
- FabBoard : le resolveur de GIF epingle l'adresse DNS validee pour la
  connexion (Host/SNI/certificat d'origine). CGNAT, site-local IPv6 et
  metadonnees Alibaba/Oracle sont refuses.
- README racine : plafond reel du generateur de notes (30 par defaut,
  `--max-entries 0` pour l'historique complet).

**Tests**
- FabHome 266 OK, FabBoard 212 OK, ruff OK.
- Racine 448 tests, seuls les 4 controles de tag de version echouent avant le
  tag (comportement attendu).

**Versions**
- FabHome 1.35.1, FabBoard 3.16.3 ; notes et changelogs regeneres en
  `--max-entries 0` (40 et 36 entrees, aucun historique perdu).

**Reste ouvert**
- La troncature signalee a 390/360/320 n'a pas ete reproduite : a ces largeurs
  le pied de page tient deja. Le defaut reproduit est celui du telephone en
  paysage / tablette (701–1000 px), corrige et capture a 844, 861 et 932.

## Passe « Menu de la semaine » — audit, finition, preuve

**Existant audité**
- `PretGo/menus_service.py` : semaine courante, clé = lundi ISO, cache 7 jours,
  erreurs 30 s. `GET /api/fabsuite/menus` protégé par jeton, sans paramètre de
  semaine. `FabBoard/routes/api_pretgo.py` filtre les jours hors semaine et
  rejette une autre semaine. Le widget et son pilote Node existaient déjà.

**Corrigé**
- Droit Pronote manquant : message français actionnable, `config_url` vers les
  réglages PretGo, message Pronote brut uniquement dans le journal. Le message
  qualifie aussi le cas « droit déjà accordé, vérifier la connexion ».
- Cache FabBoard des menus indexé par lundi : au passage de semaine, la
  nouvelle semaine est redemandée au lieu de servir l'ancienne ou d'afficher
  « indisponible » jusqu'au prochain rafraîchissement.
- Cache PretGo documenté comme mémoire de processus, perdu au redémarrage.
- Widget : texte lié à la largeur réelle (container query), semaine plus
  lisible, icônes d'état Bootstrap Icons pour les deux widgets PretGo,
  messages vide/erreur limités à 70 caractères de large.

**Ajouté**
- Tests lundi 00:00 / dimanche soir, passage de semaine, cache perdu au
  redémarrage, cache FabBoard par semaine, aucune requête automatique pour la
  semaine suivante, cinq jours rendus sans la semaine suivante.
- `docs/MENUS_SOURCES_PRETGO.md` : où brancher CSV, saisie manuelle ou autre
  ENT, fichiers à changer et à ne pas changer, commande de vérification réelle.

**Vérifié**
- PretGo 256 OK, FabBoard 217 OK, racine 443 OK (hors tags), ruff OK.
- Captures 1920 plein écran 1×, demi-largeur, 1366, duo Menus/Tournée, vide et
  droit refusé relues ; `document == viewport` partout.

**Non vérifié**
- Le compte Pronote réel de Steven : aucun identifiant disponible ici. La
  commande `curl` est dans la note de découplage.
- Lisibilité à 3 mètres et police emoji sur la TV réelle.
- À l'échelle 2×, une semaine très fournie dépasse la hauteur de colonne et
  défile : non atteignable sans pointeur sur une TV.

## Passe « Synchro annuaire Pronote » (P21)

**Construit**
- Migration additive `personnes` : `pronote_id`, nom/prénom normalisés,
  `date_naissance`, index unique partiel ; `annuaire_sync_log`.
- `annuaire_sync.py` : diff proposé (ajout, classe, rattachement,
  réactivation, désactivation, blocage, conflit), rapprochement par id puis
  nom normalisé + date, homonymes jamais fusionnés, garde-fou de volume.
- `pronote_annuaire.py` : lecture des classes/élèves via pronotepy, messages
  actionnables pour configuration invalide, refus de droit ou liste vide.
- Écran `/annuaire/synchronisation` : compteurs, sélection ligne à ligne,
  bouton désactivé sans sélection, confirmation de volume, journal lisible.
- Import CSV : aperçu local des 8 premières lignes ; le mode synchroniser
  protège aussi les réservations à venir.
- `docs/ANNUAIRE_SYNC_PRETGO.md` : droits, autre source, tutoriel, limites.

**Vérifié**
- PretGo : 284 tests OK (dont 28 sur la synchro), racine 443 OK, ruff OK.
- Captures relues : 1440 aperçu/sélection/journal, 1024, erreur de droit.
- Migration rejouée deux fois, données existantes conservées.

**Non vérifié**
- Compte Pronote réel avec droits élèves : aucun identifiant ici.
- Les libellés exacts des droits varient selon la version Pronote.
- Le CSV affiche le fichier, pas un diff nominatif.

## Passe « Menu de la semaine lisible à 3 m » (P27b)

**Construit**
- Réglage `service` du widget : midi seul par défaut, soir seul ou midi et
  soir ; les données PretGo ne changent pas.
- Mode compact `mode_compact` actif par défaut : une ligne (catégorie de plat
  d'un service) n'est masquée que si son texte — nom, allergènes, labels —
  est identique pour chacun des jours affichés. Un seul jour différent
  (menu de Noël) la garde visible partout ; si tout masquer viderait la
  semaine, le menu reste affiché. Comparaison sans liste de libellés,
  insensible à la casse, aux accents et au pluriel.
- Emojis de plats par mots-clés français (~40 entrées, ordre = premier mot
  du nom), aucune icône si rien ne correspond.
- Tailles TV : ~32 px pour le nom des plats plein écran 1920 (15 px avant),
  titres de jours agrandis ; ajustement automatique `--pm-fit` qui réduit le
  texte pour qu'aucune colonne ne déborde, rejoué sur redimensionnement
  (ResizeObserver + resize), et défilement de secours dans une cellule plus
  petite que le menu.
- États dégradés conservés : jour sans menu publié, cache, indisponible.

**Vérifié**
- FabBoard : 233 tests OK, dont compact/menu de Noël/semaine spéciale,
  service midi par défaut, soir seul, emojis accentués et au pluriel, absence
  d'emoji sans mot-clé.
- Captures 1920×1080 avant/après en 1× et 2× (semaine ordinaire, semaine de
  Noël, jour sans menu) : après, 0 colonne qui déborde ; à 2× le texte reste
  plus grand qu'en 1× (38 à 51 px selon la semaine). Avant : 15 px en 1×,
  et 5 colonnes défilent à 2× pour la semaine ordinaire.
- Revue indépendante : compactage vérifié avec entrée de Noël, catégorie
  absente et allergène modifié ; XSS et états dégradés sans régression.
- ruff OK, changelog et notes à jour.

**Non vérifié**
- Lisibilité réelle à 3 m : seule une lecture en salle sur la TV le dira.
- Rendu des emojis couleur sur la TV de Steven : le bac de capture n'avait
  aucune police emoji, la capture a donc utilisé Noto Color Emoji uniquement
  pour l'image.
- Données Pronote réelles : captures sur payloads représentatifs.
- Petite cellule + échelle 2× : le texte atteint son plancher de lisibilité
  et la colonne défile ; non mesuré sur la TV réelle.

## Passe « Tournée PretGo : journée, alternatives et adultes » (P28)

**Construit**
- La tournée couvre par défaut **08:00–18:00** ; `debut`/`fin` restent une
  option avancée de la page, et le service/API partagent le même défaut. Les
  cours déjà terminés ne sont plus affichés : la page montre ce qui reste à
  faire, pas l'historique du matin.
- **Pause méridienne** : salle indiquée par l'emploi du temps si elle est dans
  le lycée, sinon prochain cours en salle. **EPS** : uniquement le prochain
  cours en salle, jamais le gymnase. Chaque alternative est une **déduction**
  affichée comme telle ; sans lieu raisonnable, « Pas de lieu connu pour ce
  créneau ».
- **Salle des professeurs** : l'emploi du temps adulte (ressource Pronote
  `G=3`) est lu pour un professeur ; la salle des professeurs est proposée en
  priorité, y compris pendant une heure libre, avec un badge explicite. Un
  professeur sans identifiant ou sans emploi du temps n'est **jamais** envoyé
  au lieu de repli du personnel.
- **Personnel sans salle** : lieu de repli configurable dans la page
  (`tournee_lieu_repli`), sinon « Sans salle — aucun lieu de repli
  configuré ». La direction, la vie scolaire et les agents ne sont pas
  traités comme des professeurs.

**Vérifié**
- PretGo : 308 tests OK, dont 18 tests dédiés (plage 8h–18h, cours terminé
  masqué, pause avec/sans alternative, gymnase refusé, EPS, salle des
  professeurs, professeur sans identifiant, ordre chronologique, personnel
  avec/sans repli, distinction professeur/personnel, impression).
- Racine : 500 tests OK (hors tags de version avant tag), ruff OK,
  `changelog_gen --check` et `release_notes_gen --check` OK.
- Revue indépendante : trois défauts corrigés (pause en gymnase, professeur
  sans identifiant envoyé au repli, déduction triée avant un cours en cours).
- Captures 1280 et 390 avant/après sur un cas représentatif à 12h30
  (`artifacts/tournee-2026-12-07/`) : avant, 1 arrêt et des cartes pause/EPS/
  personnel sans lieu ; après, 09 arrêts sur la plage 08:00–18:00, pause/EPS
  avec « prochain lieu connu — B2 à 13:30 », salle des professeurs déduite à
  12:30 et lieu de repli « Vie scolaire ».

**Non vérifié**
- L'emploi du temps adulte `G=3` n'a pas été exercé contre le Pronote réel de
  Steven : si le compte vie scolaire le refuse, la fiche professeur affichera
  honnêtement « Sans salle — emploi du temps du professeur indisponible ».
- Les libellés réels de salles (gymnase, salle des professeurs, cantine) et
  les données Pronote réelles : captures sur payloads représentatifs.
- Le déplacement réel dans l'établissement et la pertinence du lieu de repli
  choisi par Steven.

## Passe « Lanceur Windows : module racine du cache » (P29)

**Construit**
- `fabsuite_health.py` est ajoute aux fichiers **obligatoires** du cache de
  `run_fabsuite_ssh.ps1`. Le GUI l'importe depuis la piece du centre de
  controle (PR #213) : sans lui, le lanceur telechargeait un cache incomplet et
  mourait sur `ModuleNotFoundError: No module named 'fabsuite_health'` avant
  d'ouvrir la fenetre.
- `$cacheSchemaVersion` passe de 2 a 3. Le manifeste compare toujours
  `file_count` aux deux listes (17 avant, 18 apres) : un cache v2 est donc
  retelecharge meme sans `-Update`. Un fichier liste mais absent du disque force
  aussi le rafraichissement (antivirus, suppression manuelle).
- Le garde-fou `$requiresCore` est etendu, pas double : a chaque lancement, le
  script verifie que tous les fichiers obligatoires sont dans le cache et
  s'arrete sur un message lisible (« Le GUI necessite fabsuite_health.py,
  absent(s) du cache (...) ») au lieu du traceback Python. Un echec de
  telechargement d'un fichier obligatoire donne le meme type de message. La
  presence est lue sur le disque (helper unique `Get-MissingCacheFiles`), donc
  un 404 transitoire sur un fichier optionnel ne bloque plus le lancement tant
  que la copie en cache est la.
- `tests/test_launcher_cache_modules.py` (8 tests) : extraction AST des imports
  de premier niveau de `fabsuite_ssh_gui.py`, exclusion de la stdlib et des
  modules installes par `_ensure_package`, puis controle que chaque module
  racine figure dans `$requiredFiles` / `$optionalFiles` lus dans le script.
  Le test verifie aussi le schema 3, le compte de fichiers du manifeste, la
  presence des fichiers obligatoires dans le depot et le parse PowerShell.

**Verifie**
- `pwsh 7.7` (Linux) : le script se parse sans erreur ; execution reelle avec
  `LOCALAPPDATA` simule et un stub de lancement Python :
  cache vide -> 18 fichiers telecharges dont `fabsuite_health.py` ;
  cache v2 (schema 2, 17 fichiers, module supprime) -> retelecharge et repare ;
  cache a jour -> « Cache deja pret », aucun telechargement.
- Injection 1 (module obligatoire non telecharge) et injection 2 (fichier
  absent de GitHub, 404) : message lisible, pas de traceback.
- GUI lance depuis le cache reconstruit (Python, eel/paramiko installes) :
  serveur Eel demarre et `index.html` servi en HTTP 200 (40 Ko, « FabSuite »).
- Racine : 508 tests OK (500 + 8), ruff OK, `git diff --check` OK.

**Non verifie**
- Fenetre Windows reelle : l'environnement de build n'a pas de bureau Windows.
  Le lanceur a ete execute sous PowerShell 7 Linux, et le GUI a demarre en
  serveur sans fenetre visible ; l'ouverture de la fenetre Edge/Chrome reste a
  confirmer sur le poste de Steven.
- Le couple Windows `py -3` / `python` (resolveur du lanceur) n'a pas ete
  exerce sur Windows : un stub a servi a la place.

## Passe « Tournée PretGo : retour à l'heure de départ » (P30)

**Construit**
- La tournée se prépare à une **heure de départ** : défaut à l'heure courante
  (minute près, fuseau de l'établissement), modifiable pour préparer 10h à 9h.
  En mode instantané, une seule salle par personne : `_schedule_entry` ne garde
  que le cours en cours et `_teacher_entries` fait de même, y compris en
  co-enseignement. Le tri par salle redevient un parcours à pied.
- **Durée indicative** 30/45/60 min (45 par défaut) : `normalize_tournee_minutes`
  borne la valeur, la durée ne crée aucun arrêt. Elle alimente deux
  signalements par entrée : `room_change` (« change de salle à HH:MM → salle »)
  et `ends_before_tour` (« cours terminé à HH:MM »). Gymnase et salles
  extérieures ne sont jamais proposés, aucune salle n'est inventée.
- **Bandeau pause** : actif si l'heure tombe pendant la pause ou si la majorité
  des élèves est en « Déduction ». Le dénominateur ne compte que les élèves
  (un personnel sans cours ne masque plus la pause), le bandeau affiche le
  nombre et propose « Reprendre à HH:MM ». Plus de tournée vide sans explication.
- **Journée complète** réservée à `tournee_impression.html`, libellé écran
  « Planning du jour (imprimable) » ; `day_start`/`day_end` restent acceptés
  pour l'impression et les appelants. L'impression force 8h–18h et reprend
  l'heure de départ de la page pour ne pas filtrer les cours avec l'heure
  courante. Le libellé de la feuille distingue « Journée complète » d'une
  plage explicite.
- **Contrat** : les quatre copies de `fabsuite_core/pretgo_client.py` valident
  `mode`, `tournee_minutes` et un `pause_notice` toujours présent (mêmes clés
  `active/count/total/at/resume_at`) ; `get_tournee` transmet `duree`,
  `debut` et `fin`. API et service en instantané par défaut, CLI (`--duree`,
  `--debut/--fin`) gardant la plage explicite.
- Acquis P28 conservés : salle des professeurs prioritaire (G=3), lieu de repli,
  distinction prof/personnel, pause/EPS, cours terminés masqués, lecture seule
  Pronote. Boutons et charte inchangés.

**Vérifié**
- PretGo : 325 tests OK (dont `test_tournee_instant.py` : unicité par élève,
  changement de salle, fin de cours, bandeau actif/inactif, personnel exclu du
  dénominateur, co-enseignement, plage, sérialisation).
- Racine : 508 tests OK. Contrat FabSuite : 20 tests OK. FabBoard (client,
  widgets, JS) et CLI `tools/pronote/test_tournee.py` (63 tests) OK.
- Revue indépendante : trois défauts corrigés — dénominateur du bandeau pause,
  professeur dupliqué en co-enseignement, lien d'impression perdant l'heure ;
  plus la restauration des 13 notes de version tronquées par le générateur
  (44 entrées au lieu de 30).
- Captures Playwright 1280 et 390 avant/après (`artifacts/tournee-2026-12-07-p30/`) :
  avant, la page 8h–18h montre DUPONT deux fois ; après, 4 arrêts, une seule
  salle par personne, badges « Change de salle » et « Cours terminé », salle des
  professeurs déduite et lieu de repli « Vie scolaire ». Bandeau pause à 12h30 :
  « 2 élèves sur 4 — Reprendre à 13:00 » avec bouton.

**Non vérifié**
- Le Pronote réel de Steven (salles, pause, emploi du temps adulte G=3) : les
  captures et tests utilisent des payloads représentatifs.
- Le déplacement réel dans l'établissement et la pertinence des signalements de
  durée sur un vrai emploi du temps.
- La fenêtre Windows : rien de spécifique à P30 n'y a été exercé.

## Passe « Lanceur Windows : resolveur Python sans tableau » (P31)

**Construit**
- `Resolve-PythonCommand` renvoie toujours une chaine (`"py"` ou `"python"`)
  au lieu d'un tableau. Quand seul `python` existait, `@("python")` etait
  deroule en chaine par PowerShell et `$pythonCmd[0]` valait `p` : le GUI ne
  demarrait pas. Le lanceur construit maintenant `$pythonArgs` (`-3` pour le
  lanceur `py`) et appelle `& $pythonCmd @pythonArgs $guiToRun`.
- Si aucun des deux n'existe, le message « Python introuvable. Installe
  Python 3 puis relance. » s'affiche seul en rouge et le script sort en 1,
  sans trace d'erreur PowerShell ni traceback.
- Aucun autre changement : cache, liste de fichiers, schema 3 et lancement du
  GUI inchanges.

**Verifie**
- `tests/test_launcher_python_command.py` (4 tests) execute le vrai script
  sous pwsh avec un PATH simule : `py` absent + `python` present -> `python`
  recoit le chemin du GUI ; `py` present -> `py` recoit `-3` puis le GUI ;
  `py` et `python` presents -> `py` reste prioritaire ; aucun des deux ->
  message `[ERREUR]` seul, stderr vide, code 1, aucun appel, sans decoration
  PowerShell. Sur l'ancien code, le cas `python` seul echoue bien avec
  `The term 'p' is not recognized`.
- Racine : 512 tests OK (508 + 4), `ruff check .` OK, `git diff --check` OK.
  Le parse PowerShell existant reste vert sous pwsh 7.4.6 Linux.

**Non verifie**
- Windows : l'environnement de build n'a pas de poste Windows. La semantique
  des tableaux PowerShell est la meme sous pwsh Linux, mais l'ouverture de la
  fenetre Edge/Chrome et le vrai couple `py -3` / `python` restent a confirmer
  sur le poste de Steven.

## Passe « Mode application : fenêtres nommées et PWA » (P32)

**Construit**
- FabHome ouvre chaque app de la suite dans une fenêtre nommée et stable
  (`fabsuite-pretgo`, `fabsuite-fabtrack`, `fabsuite-fabboard`,
  `fabsuite-fabinventory`) : un second clic réutilise l'onglet existant. Les
  liens d'apps ne portent plus `rel="noopener"`   (Chromium crée sinon un
  nouvel onglet malgré le `target` nommé). Ce compromis ne concerne que les
  URL d'apps administrées ; tous les liens externes gardent `noopener`.
  Les raccourcis personnalisés du lanceur qui pointent vers une app utilisent
  la même cible ; les autres restent en `_blank`.
- Les cinq apps servent `static/manifest.webmanifest` (`display: standalone`,
  jamais `fullscreen`), avec `id`, nom, nom court, `start_url`, `scope`,
  couleurs et icônes 192/512 dérivées des logos existants. FabBoard abandonne
  son ancien `manifest.json` au profit du même nom de fichier.
- Chaque `base.html` lie le manifeste et déclare `theme-color` ; les apps
  ajoutent le type MIME `application/manifest+json` pour `.webmanifest`.
- FabHome ajoute un bouton « Installer l'application » dans l'en-tête du
  lanceur et une page `/installer` : installation directe si
  `beforeinstallprompt` est émis, sinon explication du contexte sécurisé et
  commandes de repli `msedge --app=<url>` / `chrome --app=<url>` pour les
  cinq apps. Aucun service worker n'est ajouté.

**Vérifié**
- Cinq suites vertes : FabHome 276 tests, PretGo 327, Fabtrack 143,
  FabBoard 241, FabInventory 46 modules ; racine 525 tests (après pose des
  tags) ; `ruff check .` et `git diff --check` OK.
- Tests PWA dédiés : manifeste 200 avec `application/manifest+json`, champs
  attendus, `display=standalone`, absence de `fullscreen`, icônes 192/512 aux
  dimensions réelles, liens manifeste/theme-color dans les cinq gabarits,
  noms de fenêtre FabHome, page d'installation et repli.
- Playwright (Chromium local, `http://127.0.0.1:5099`) : deux clics sur la
  carte PretGo laissent exactement deux pages (FabHome + PretGo), donc la
  fenêtre nommée est réutilisée. Les quatre apps répondent avec un manifeste
  lié, `standalone` et les icônes 192/512 ; FabBoard garde son rendu kiosque.
  Captures 1280 et 390 px de FabHome avant/après et de `/installer`.
  Comparaison pixel des quatre cartes : 0 pixel différent sur 330 400 px
  (1280) et sur la zone équivalente en 390, la charte est inchangée.
  Le bouton d'installation directe reste masqué en `http://` (attendu) ; le
  lien vers `/installer` et les instructions de repli sont visibles.

**Non vérifié**
- L'installation réelle depuis Edge/Chrome et l'événement
  `beforeinstallprompt` en HTTPS ou sur `localhost` : le navigateur de test
  est piloté en `http://` sur une IP, contexte non sécurisé.
- Windows : les commandes `msedge --app=` et `chrome --app=`, la création du
  raccourci Bureau et l'ouverture réelle de la fenêtre sans onglets.
- Le comportement du kiosque TV FabBoard sur un vrai écran : seule la
  non-régression de son rendu et de ses tests est constatée.

## Passe « Retour discret au lanceur FabHome » (P39)

**Construit**
- Les quatre applications affichent une icône maison discrète juste après
  leur nom, dans la barre de navigation existante. Elle porte un libellé
  français (`title` et `aria-label`) et ouvre `fabsuite-fabhome`.
- FabHome se nomme `fabsuite-fabhome`. Chaque application reçoit l'adresse
  de FabHome depuis le serveur (`FABHOME_PORT`, 3000 ou 3001 sous Docker
  Compose), dans une variable globale ; le script ne relit jamais une URL
  depuis le DOM.
- Le dashboard TV FabBoard, qui n'a volontairement pas de barre de navigation,
  reçoit le même retour en bouton flottant très discret en bas à gauche,
  sous l'overlay prioritaire.
- Le clic est intercepté en JavaScript vanilla : il réutilise la fenêtre
  existante ou en ouvre une nouvelle, sans naviguer dans la page courante.
  Le formulaire et l'URL de l'application restent donc intacts.
- Aucune modification du lancement des applications ni du mode application.

**Vérifié**
- Racine : 584 tests OK (5 ignorés), `git diff --check` OK, syntaxe Node des
  quatre scripts OK. FabHome 70 tests, PWA Fabtrack 3, PretGo 3, FabBoard 4,
  FabInventory 3.
- Navigateur cloud, largeurs 1280 et 900 px, avant/après sur Fabtrack et
  PretGo : icône visible, menus mobiles intacts, aucune régression des liens.
  Le débordement mesuré reste identique : Fabtrack 1532 px, PretGo 1575 px.
- Comportement réel avec le script livré : quand l'application a été
  ouverte depuis FabHome, le clic revient à cette fenêtre par `window.opener`
  sans créer d'onglet et conserve l'URL et un brouillon de formulaire. Le
  lancement est mémorisé dans l'onglet (`sessionStorage`), donc le retour
  survit aux navigations et au rechargement, y compris avec l'en-tête
  `Referrer-Policy: same-origin` de FabInventory. Sans fenêtre liée, il ouvre
  une fenêtre nommée `fabsuite-fabhome`. Icône blanche vérifiée sur PretGo, rendu
  vérifié sur FabInventory et bouton flottant vérifié sur le dashboard
  FabBoard.

**Non vérifié**
- L'ouverture réelle en fenêtre `--app=` sans barre d'adresse sous Windows :
  le navigateur cloud ouvre un onglet ou une fenêtre normale.
- Les pages FabBoard derrière la connexion administrateur n'ont pas été
  parcourues visuellement ; leur gabarit et leurs tests couvrent le lien.
- Une application ouverte indépendamment de FabHome ne peut pas retrouver
  une fenêtre d'une autre origine par son seul nom : le repli ouvre alors
  FabHome dans une nouvelle fenêtre.
- Le navigateur cloud garde l'onglet de l'application actif après le clic ;
  le passage de la fenêtre FabHome au premier plan n'a donc pas pu être
  observé dans les onglets. La navigation de la fenêtre FabHome, elle, est
  vérifiée.
- Le script traite tout opener comme FabHome ; une application ouverte
  depuis un site externe mémorise aussi ce lancement. Ce cas marginal n'est
  pas couvert par l'interface.

## 2026-12-08 — Après P39 : deux checks post-merge

**Corrigé**
- FabBoard : le test des assets versionnés attend aussi
  `js/fabsuite-home-link.js`, ajouté par P39. Aucun changement d'interface.
- PretGo 1.28.2 : les salles lues dans Pronote sont datées du jour de la
  tournée demandé (`merge_room_catalog(..., today=day)`), pas du jour réel.
  Le badge « vue aujourd'hui » reste donc juste quand on consulte une autre
  date ; le test existant, qui utilise une date fixe, ne dépend plus du jour
  d'exécution.

**Vérifié**
- FabBoard 242 tests OK, PretGo 347 tests OK, racine 584 OK (5 ignorés),
  `ruff`, `git diff --check`, changelogs et notes à jour.
- Les releases P39 restent `fabhome-v1.38.1`, `fabtrack-v2.22.1`,
  `pretgo-v1.28.1`, `fabboard-v3.18.1` et `fabinventory-v2.13.1` ; ce correctif
  PretGo ouvre 1.28.2.

## 2026-12-08 — P45 : tournée imprimable lisible sur papier

**Fait**
- Nouveau module pur `PretGo/tournee_impression.py` : sections par zone
  (LOBEAU, VALLIN, GÉOMÈTRES, multimédia, cas particuliers / administration),
  heures à l'intérieur, et pagination A4 calculée en millimètres. Les zones
  suivent leur première visite ; un arrêt sans heure reste en fin de zone.
- Gabarit `tournee_impression.html` refait : en-tête du document (date,
  établissement, salles, arrêts, élèves, ordre de visite, heure d'impression),
  colonnes Fait / Heure / Salle / Professeur / Classe / Élève / Matériel,
  en-têtes repris à chaque page, « Tournée (suite) » sur les pages suivantes,
  pied de page « page X / N ». Une ligne à cocher par élève et par arrêt.
- Feuille de style réécrite : A4 portrait, marges 12 mm, noir sur blanc sans
  aplat, largeurs de colonnes fixes, césure limitée aux salles et au matériel,
  lignes insécables, aucune zone coupée sans titre « (suite) ».
- Route `/tournee/imprimer` : passe la disposition à la feuille sans toucher à
  l'écran de configuration ni à l'ordre de visite.
- PretGo 1.30.0 et notes de version ; 25 tests dédiés (aucune perte entre
  l'écran et le papier, découpage, continuation, capacités de page,
  échappement HTML, noms longs) dont une reconstruction en millimètres de
  chaque page à partir du CSS (marge entre sections comprise).

**Revue indépendante — corrigé après la revue**
- La marge basse de `.zone` (4 mm) n'était pas comptée par la pagination :
  une page à plusieurs zones pouvait produire deux feuilles pour une seule
  page numérotée. Elle est désormais comptée et couverte par un test qui
  relit la marge réelle dans la feuille de style.
- Une zone qui tient sur une page de suite entière y commence maintenant au
  lieu d'être coupée en fin de page précédente.
- Un arrêt sans élève garde une ligne « Aucun élève dans cet arrêt » pour
  rester visible et cochable.
- Deux zones de même nom ne sont plus fusionnées (clé = identifiant).
- L'ordre affiché précise « · regroupé par zone » pour ne pas laisser croire
  que les lignes suivent l'ordre de passage à la lettre.
- Tests ajoutés : hauteur réelle de chaque page ≤ 273 mm, marge entre
  sections comptée, cinq zones sur une page, arrêt sans élève, zones
  homonymes.

**Vérifié**
- Rendu Chromium réel avec 106 salles, 183 élèves, noms longs, Forum,
  Multimédia, PSDS, administration et arrêts sans heure : 10 pages A4,
  aucun débordement de cellule, aucune troncature, PDF à 10 pages sans page
  blanche, en-têtes et numérotation contrôlés sur les captures.
- Document de contrôle à cinq zones courtes : 3 pages modélisées, 3 pages
  PDF, deux zones par page, marge visible entre les sections.
- PretGo 386 tests OK, racine 640 OK (5 ignorés), `ruff` propre, notes de
  version à jour.

**Non vérifié**
- Une vraie imprimante et un vrai papier ; la tournée réelle du jour.
- Le comportement des césures et des polices propres au pilote d'impression
  de Steven (Arial disponible, marges non rognées).

## 2026-12-08 — P47 : les professeurs sans salle restent dans la tournée

**Objectif** : deux professeurs sans salle, dont `DORN Daniel` en doublon avec
`#DORN` sans EDT, n'apparaissaient pas sur la feuille et pouvaient produire
deux lignes contradictoires. Ils doivent rester visibles avec la raison, sans
inventer de salle.

- `tournee_lib` : `Report.sans_salle` et clé `sans_salle` sérialisée ; chaque
  fiche sans salle porte `sans_salle`, `sans_salle_raison` (pas d'emploi du
  temps, EDT indisponible, aucun cours ni salle des professeurs connu) et
  éventuellement `duplicate_note`.
- Fusion des doublons d'identifiant avant la création des arrêts : même
  personnel Pronote (`matched_name`) ou même nom ; matériels repris, fiche la
  plus lisible gardée, mention « Doublon d'identifiant … fusionné ». Un nom
  seul (`#DORN`) n'est rapproché que s'il ne correspond qu'à une personne.
  Deux cours réellement différents d'un même professeur restent deux arrêts.
- Une leçon dont la salle manque dans Pronote est libellée « Salle inconnue »
  avec la raison, au lieu du code interne `inconnue`.
- `/tournee` : carte « Sans salle — à localiser » avec badge « Salle inconnue »,
  raison, doublon et matériel ; la carte Personnel ne garde que les personnes
  avec un lieu connu.
- Feuille imprimable : section finale « Sans salle — à localiser » (Personne,
  Classe / fonction, Matériel, Motif), comptée à part des arrêts et des élèves ;
  pagination et échappement HTML conservés.
- Tests : 10 ajoutés (professeur sans salle, sans EDT, doublon `#DORN`, même
  cours en double, salle absente, section papier et échappement). PretGo 402
  tests OK, racine 663 OK (5 ignorés), `ruff` propre.
- PretGo 1.30.1 et notes de version.

**Vérifié**
- Captures Chromium réelles de `/tournee` et `/tournee/imprimer` avec deux
  personnes sans salle : `artifacts/p47/p47-tournee-sans-salle.png` et
  `p47-feuille-sans-salle.png` (section papier complète, motif lisible).

**Non vérifié**
- Une vraie imprimante et un vrai papier ; la tournée réelle de l'après-midi.

## 2026-12-15 — Accès admin réglable par cases : socle commun et FabTrack

**Fait**
- `fabsuite_core/access_policy.py` : catalogue unique des actions des cinq
  applications (identifiant, libellé lisible, app, niveau par défaut libre /
  coché / verrouillé, selon le document de Steven), stockage JSON partagé
  (`access_policy.json` dans le dossier de l'agent, surchargeable par
  `FABSUITE_ACCESS_POLICY_FILE`), lecture tolérante aux fichiers absents ou
  corrompus, écriture atomique et API refusant de désactiver une action
  toujours protégée (`400`, code `action_locked`).
- Confirmation ponctuelle : `confirmer_mot_de_passe_admin` vérifie le mot de
  passe sans toucher à la session ni au verrou des réglages ; jeton court
  signé lié à l'action ; garde commune sur les routes d'écriture. Les copies
  de `fabsuite_core` restent identiques dans les cinq applications.
- Page commune `/acces-admin` : un onglet par app (plus « Toute la Suite »),
  trois sections, cases, cadenas et cases verrouillées non décochables,
  bouton « Revenir aux défauts » ; accessible depuis les Paramètres FabTrack
  et depuis `/outils` de FabHome. Fenêtre de confirmation commune
  (`acces.js` / `acces.css`) avec action nommée et mention que la session du
  poste reste ouverte ; les formulaires HTML natifs (ajout d'article ou de
  fournisseur, mouvement de stock) passent par fetch pour ouvrir la fenêtre
  sans quitter la page ni perdre la saisie ; deux demandes simultanées sont
  présentées l'une après l'autre.
- FabTrack entièrement branché : les 66 routes d'écriture sont associées à une
  action ; les actions libres restent libres, les actions proposées demandent
  le mot de passe, les actions verrouillées le demandent toujours. Les tests
  métier existants fournissent un jeton signé lorsqu'ils simulent une
  confirmation déjà accordée.
- Tests dédiés `Fabtrack/tests/test_access_policy.py` (catalogue, fichier
  partagé, verrouillé indécochable, action cochée refusée sans mot de passe
  puis acceptée, session conservée, page et réinitialisation, branchement de
  toutes les écritures FabTrack) et scénario Playwright
  `tests/e2e/test_acces_admin.py` avec captures dans
  `docs/captures/acces-admin/`.

**Limites de cette passe**
- Seule l'application FabTrack applique la garde sur ses routes d'écriture.
  La page de réglages et le catalogue couvrent déjà PretGo, FabInventory,
  FabBoard, FabHome et la Suite ; leurs routes seront branchées ensuite.
- Point ambigu du document « Exporter les données depuis un écran (CSV, PDF) » :
  classé « coché » par prudence, pas encore branché sur les exports GET.

**Vérifié**
- FabTrack : 225 tests OK (4 ignorés) sur 230 ; `test_page_500` dépend de
  `chmod 000`, non simulable sous Windows. Contrat `fabsuite_core` et tests de
  session racine OK ; `ruff` et `git diff --check` propres.
- Scénario Playwright `test_acces_admin` OK sans en-tête CSRF injecté : réglages,
  bascule de case, demande de mot de passe (mauvais puis bon), session
  conservée, formulaire natif d'ajout d'article ; captures dans
  `docs/captures/acces-admin/`.
- `release_notes_gen.py --check` à jour pour FabHome et FabTrack.

**Non vérifié**
- Le déploiement Docker réel avec écriture dans `/suite-admin/run/` ; le
  fichier partagé sera créé au premier changement de case.
- Les quatre autres applications n'ont pas encore de garde branchée.

## 2026-12-16 — Fiabilisation du stock FabTrack, identification unique et icônes

**Fait**
- `Fabtrack/stock_logic.py` : référentiel d'unités harmonisé avec les
  consommations (`g`, `m²`, `feuilles`, `pièces`), statuts centralisés
  (`Déficit`, `Vide`, `Faible`, `OK`) avec la règle `quantité <= seuil` et
  alerte systématique à 0 ou moins, conversions explicites planches/bobines,
  estimations en planches/bobines.
- Stock négatif accepté et conservé négatif, affiché en « Déficit » (badge,
  filtre, tableau de bord, widget « Stock faible », notifications).
- Un seul article actif par matériau : contrôle à la création/édition (409),
  index unique partiel et migration au démarrage qui fusionne les doublons
  existants sans perte (somme des quantités/seuils, mouvements déplacés,
  doublon archivé avec note) et archive les articles d'unité incompatible.
- Saisie d'article/mouvement en quantité de l'unité OU en surface
  `(L × l) × nombre de planches` (m²) ou en bobines (g), avec aperçu exact ;
  formulaire d'édition sans conversion cachée des seuils ni du prix, unité
  verrouillée et changement d'unité/matériau refusé dès qu'il y a du stock.
- Déductions de stock strictes et non silencieuses : surface calculée depuis
  les dimensions injectée pour la déduction, avertissements visibles dans la
  saisie, l'historique (modification/suppression), les statistiques
  (correction de surface) et la suppression récente ; erreurs journalisées et
  remontées, dates en heure locale, auteur enregistré.
- Validations des saisies et erreurs JSON sur `/stock/api/...` (404/500),
  fournisseur en PUT partiel avec nom vide refusé et id inexistant en 404,
  unités des matériaux limitées au référentiel, catégories désactivées et
  articles sans catégorie visibles au tableau de bord, en-têtes de colonnes
  lisibles.
- Double identification : la connexion locale, la session partagée et OIDC
  posent l'horodatage de déverrouillage ; une seule identification ouvre les
  Paramètres (verrou de 30 minutes conservé) dans les cinq applications.
- Icônes en double : chemin canonique unique `/api/image-library/base-pack/`,
  migration qui réécrit les références et désactive les anciennes entrées
  `/static/img/...`, y compris sur une nouvelle installation Loritz.
- Versions : FabTrack 2.29.0, FabBoard 3.24.3, PretGo 1.38.3, FabHome 1.45.3,
  FabInventory 2.23.3, avec notes et changelogs.

**Vérifié**
- FabTrack : 248 tests, 1 échec connu sous Windows (`test_page_500`, `chmod 000`
  non bloquant), 4 ignorés ; racine auth/session/versions/contrat OK ; OIDC des
  cinq apps OK ; `ruff` et `git diff --check` propres.
- Captures Playwright avant/après sur base temporaire : identification unique
  (`/parametres` en 200 sans second écran), bibliothèque d'images 46 → 23
  entrées sans doublon, tableau de bord avec Déficit/Vide/Faible et catégories
  désactivée/sans catégorie, formulaire d'édition en m² sans conversion
  (12,5 m² / seuil 5 conservés). Captures dans `docs/captures/stock-fiab/`.

**Non vérifié**
- Le test `test_page_500` sous Windows (chmod non bloquant) ; la validation
  visuelle sur le serveur bêta `servlefchr` après fusion.
- Les parcours de suppression/modification avec avertissement stock n'ont pas
  été cliqués dans le navigateur (vérifiés par tests API et lecture du code).

## 2026-12-16 — Déverrouillage admin unifié et checklist FabInventory

**Fait**
- `fabsuite_core/access_policy.py` et `fabsuite_core/auth.py` (cinq copies identiques) :
  la garde des actions protégées, les exports CSV/PDF et le préflight
  `/acces-admin/api/verifier` reconnaissent `admin_unlocked_at` posé par la
  connexion locale, OIDC, la session partagée ou une confirmation réussie,
  pendant `FABSUITE_ADMIN_UNLOCK_MINUTES` (30 min par défaut, `0` désactive le
  verrou). Une confirmation réussie pose ce déverrouillage ; les réponses de
  fond (GET de poll/fetch) ne renvoient plus le cookie de session et ne peuvent
  plus écraser un déverrouillage concurrent ; l'inactivité n'est rafraîchie
  que par paliers sur les actions réelles.
- FabInventory : `_admin_du_changement` accepte les sessions OIDC ; la page
  `master/<id>/export/importants/checklist` (PDF, CSV, enregistrement) accepte
  la confirmation admin comme les autres actions.
- Agent des mots de passe bêta : `container_name` surchargeable
  (`FABSUITE_ADMIN_AGENT_CONTAINER_NAME`, `fabsuite-admin-agent-beta` pour la
  bêta) pour ne plus entrer en conflit avec le conteneur du stable. Les cinq
  hashes admin de la bêta ont été resynchronisés sur ceux du stable (sauvegardes
  `*.bak-20261216-sync-admin`).
- PR #404 fusionnée dans `beta` (commit 7117310), puis bêta redéployée sur
  `servlefchr`.

**Vérifié**
- FabInventory `tests/run_all.py` : 55 modules OK ; racine auth/session 62 OK,
  contrat FabSuite 25 OK, tests agent/bêta ciblés OK ; FabHome 26 OK, FabBoard
  5 OK, PretGo 12 OK, Fabtrack 28 OK.
- Playwright `tests/e2e/test_acces_admin.py` : 6 scénarios OK (dont navigation
  `/admin` → dashboard puis export sans nouvelle demande) ; smoke FabInventory
  OK ; captures `docs/captures/acces-admin` mises à jour.
- Navigateur local FabInventory : PDF/CSV checklist téléchargés sans modale
  après connexion ; après expiration simulée, modale, mauvais mot de passe
  refusé, bon mot de passe accepté puis CSV et PDF suivants sans nouvelle
  demande après navigation.
- Bêta `servlefchr` : FabInventory 2.23.4, `fabsuite-admin-agent-beta` healthy,
  page `/master/11/export/importants/checklist` en 200, PDF et CSV en 200 avec
  déverrouillage valide, préflight `requires_password=false`, puis `true` et
  PDF en 403 après expiration simulée ; les cinq hashes admin bêta sont
  identiques à ceux du stable.

**Non vérifié**
- La saisie du vrai mot de passe administrateur sur la bêta (mot de passe non
  connu côté agent) : les hashes sont identiques au stable, la confirmation
  réelle reste à faire par Steven. La bêta contient les masters 7, 11 et 13
  (pas de master 5) ; la page testée est celle du master 11.
