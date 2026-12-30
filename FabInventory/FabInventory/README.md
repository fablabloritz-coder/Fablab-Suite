# FabInventory

Gestionnaire d'inventaire de masters FOG — Application web pour centraliser, consulter et comparer les inventaires logiciels de vos PC masters.

Compatible [Fablab-Suite](https://github.com/fablabloritz-coder/Fablab-Suite) (Flask + SQLite + Bootstrap 5 + Docker).

## Fonctionnalités

- **Script de collecte téléchargeable** : depuis l'accueil, téléchargez un script PowerShell prêt à l'emploi (Windows PowerShell 5.1 et PowerShell 7+)
- **Export dual automatique** : le script génère un **.html** (import FabInventory) et un **.csv** (exploitation bureautique)
- **JSON enrichi schema 3** : système, disques, réseau, services automatiques et logiciels sont sérialisés par `ConvertTo-Json`, avec repli HTML pour les anciens rapports
- **Icônes des applications** : le script joint l'icône déclarée par Windows (registre, manifeste AppX ou exécutable du dossier) en PNG 32×32 ; les fiches master et le détail d'un scan l'affichent à côté du nom, avec un repli générique. Un clic sur l'icône l'ouvre en grand dans une boîte de dialogue, et les flèches ← → parcourent les icônes de la page.
- **Fenêtre de sauvegarde** : l'utilisateur choisit le dossier + le nom du fichier via une fenêtre Windows ; `-OutputPath`, `-OutputDirectory` et `-NoGui` permettent l'automatisation
- **Import HTML** : uploadez les fichiers générés par le script d'inventaire
- **Import sécurisé par identité** : avant toute écriture, la série, le fabricant et le domaine du fichier sont comparés au dernier scan du master. Une série connue et différente est refusée par défaut (message clair et renvoi vers la mise à jour ciblée) ; l'aperçu permet de confirmer explicitement un « poste réimaginé ».
- **Aperçu et rapport de fusion** : `/upload` peut analyser les fichiers sans rien écrire (masters créés, mis à jour, doublons, conflits, fichiers illisibles), puis affiche après import le rapport de fusion avec le détail de chaque fichier.
- **Dashboard** : vue d'ensemble de tous les masters avec statistiques
- **Détail par master** : liste complète des logiciels avec tri, recherche, filtrage
- **Cases à cocher** : marquez les logiciels importants (sauvegardé en base)
- **Export des importants** : chaque fiche master exporte en CSV la liste complète ou uniquement les logiciels marqués importants (`/master/<id>/export/importants.csv`) et propose la même liste en checklist imprimable avec cases à cocher (`/master/<id>/export/importants/checklist`). La checklist choisit son usage — logiciels importants, absences à installer ou absences à vérifier (`?usage=to_install`, `?usage=pending`) — et filtre les importants comme les absences par licence, catégorie ou présence d'une note. « Tout décocher » vide les cases, le dernier usage est mémorisé côté serveur pour chaque compte staff, et « Enregistrer la checklist » conserve les cases cochées dans l'historique (`/master/<id>/historique`). Le PDF généré côté serveur (`/master/<id>/export/importants/pdf`) et le CSV (`/master/<id>/export/importants/checklist.csv`) reprennent les mêmes choix, sans passer par l'impression du navigateur ; migration 15 idempotente.
- **Historique exploitable** : la page `/master/<id>/historique` recherche les checklists et décisions par logiciel, usage, action, utilisateur ou date, pagine chaque section, et s'exporte en CSV ou PDF avec le filtre courant. La checklist regroupe ses lignes par catégorie repliable, se parcourt au clavier (flèches, Début/Fin, `Alt+S` pour enregistrer) et affiche une aide clavier ; les tableaux défilables acceptent aussi les flèches horizontales.
- **Préparation depuis l'inventaire** : « Préparer un master » sélectionne des logiciels du dernier scan ou ajoutés à la main, applique des listes enregistrées et permet d'enregistrer une checklist sous un nom réutilisable. Depuis la checklist des importants d'un master, « Générer la préparation » crée ou complète la liste du même poste avec ces logiciels, leurs notes et leur licence, sans doublon (`POST /master/<id>/roadmap/from-importants`). La checklist rappelle son usage et renvoie vers « Préparer un master ».
- **Catalogue des logiciels découverts** : chaque import alimente une base dédupliquée par nom normalisé (dernière version, éditeur, catégorie, icône et dates de détection). La création d'une liste de préparation et l'ajout à une checklist peuvent piocher dans ce catalogue, y compris les logiciels absents des derniers scans ; migration 13 idempotente.
- **Notes** : ajoutez des notes par logiciel (licence, salle, remarques)
- **Couverture logicielle fiable** : les noms sont normalisés (casse, accents, préfixes d'éditeur, suffixes d'édition/version) et complétés par des alias gérés dans le catalogue. « Java » ne compte plus « JavaScript », « Office » ne compte plus « OpenOffice », « Visual Studio » ne compte plus « Visual Studio Code ».
- **Pas de doublon de logiciel** : l'ajout manuel sur un master compare le nom normalisé au dernier scan et aux ajouts manuels existants — « Firefox » ne double plus « Mozilla Firefox », « Blender » met à jour « Blender 4.2 » — et la fiche comme l'export CSV n'affichent chaque logiciel qu'une fois. Dans le catalogue, un logiciel ne peut plus prendre le nom ou l'alias d'un autre logiciel, et un alias ne peut plus être partagé par deux fiches. Pour les bases déjà touchées, l'outil manuel et idempotent `tools/nettoyer_doublons_logiciels.py` fusionne les fiches ou ajouts manuels en double, y compris les ajouts manuels qui recoupent le dernier scan : simulation en lecture seule par défaut, écriture uniquement avec `--apply` (sauvegarder la base avant).
- **Catégorie d'inventaire pilotée par le catalogue** : chaque logiciel du catalogue (ou un de ses alias) peut imposer sa catégorie à l'import — application principale, mise à jour, plugin, add-on ou composant — au lieu de dépendre des seuls mots-clés du nom collecté. Migration 11 idempotente.
- **Migrations de schéma versionnées** : chaque migration idempotente est listée dans l'ordre et enregistrée dans `schema_version`. Une base vide comme une base antérieure (v2.1.4) est reprise au démarrage suivant, sans perte.
- **Rapports parc** : versions par logiciel (avec repérage des versions anciennes), licences déclarées et logiciels importants, calculés sur le dernier scan de chaque master inventorié. Les variantes d'un même nom sont regroupées par clé normalisée, une version absente reste « sans version » et toutes les versions installées sur un poste sont conservées.
- **Exports des rapports** : licences (avec l'information manquante) et logiciels importants (master, version, catégorie, note, licence, une ligne par version installée) en CSV. La liste des importants est aussi disponible en checklist imprimable pour tout le parc (`/rapports/export/importants/checklist`) et par master, avec un PDF serveur pour chaque checklist (`/rapports/export/importants/pdf`).
- **Sauvegarde et restauration complète** : archive ZIP autonome (base SQLite cohérente, uploads, manifeste et SHA256) téléchargeable depuis **Admin → Sauvegarde**, restauration guidée (archive acceptée jusqu'à 128 Mo) avec vérification d'intégrité et refus d'un schéma plus récent, copie `fabinventory-before-restore-*.db` avant remplacement, alerte sur `/sante` après 48 h et outil `tools/backup.py` pour une tâche planifiée. Les imports de scans HTML restent limités à 32 Mo.
- **Journal d'audit** : chaque écriture (import, nouveau scan, suppression et restauration, flag logiciel, checklist, décision d'absence, paramètres) est journalisée avec son auteur, sa cible, son IP et un résumé. Page admin `/admin/journal` filtrable par utilisateur, action et période, export CSV et rétention configurable (365 jours par défaut, 0 = illimité).
- **Un seul rôle administrateur, outil interne** : `admin_users.role` ne connaît plus que `admin`. FabInventory est réservé aux administrateurs de la suite : toutes les pages et API demandent une session administrateur (compte admin local partagé de la suite ou compte Keycloak, sans fiche Annuaire requise). Seuls `/admin/login`, le parcours OIDC de connexion, le manifeste FabSuite `/api/fabsuite/manifest` (nom, version et icône, sans compteur d'inventaire) et les fichiers statiques restent accessibles sans session ; une page sans session renvoie vers `/admin/login` et une autre API répond `401`. La migration 18 convertit les anciens comptes techniciens en administrateurs, et chaque écriture reste attribuée à son auteur dans le journal d'audit.
- **Comptes harmonisés** : page `/admin/comptes` réservée aux administrateurs — un seul compte local, le compte admin partagé de la suite (protégé contre la désactivation et la réinitialisation depuis cette page) ; Keycloak reste la connexion des personnes. Aucun autre compte local n'est créé ; un compte historique hors compte partagé reste listé et gérable. Les actions sont journalisées, sans jamais recopier de mot de passe.
- **Historique** : chaque scan est conservé, avec provenance du script et avertissements de collecte
- **Évolution d'un master** : comparez deux scans du même poste (logiciels, système, disques, réseau, services)
- **Santé du parc** : repérez les scans anciens, disques bas, collectes partielles et doublons réseau
- **Registre réseau** : retrouvez la dernière IP/MAC connue de chaque interface
- **Comparaison** : comparez deux masters côte à côte (commun / unique A / unique B)
- **Renommage master** : le bouton Modifier permet de changer le nom du master, son label et ses notes
- **Mise à jour avec confirmation** : upload d'un nouveau fichier pour un master avec comparatif avant/après puis validation explicite
- **Suivi des absences** : chaque logiciel absent est « à vérifier » par défaut ; choisissez « Retiré volontairement » ou « À installer ». Les lignes se cochent et s'enregistrent globalement, et l'aperçu d'un nouveau scan applique une décision à toute une sélection. Le staff filtre la file par licence, catégorie ou note (métadonnées du dernier scan et du flag) ; les décisions et checklists enregistrées restent consultables dans l'historique. La liste ponctuelle est propre au master et se ferme automatiquement quand le logiciel réapparaît.
- **API FabSuite** : `/api/fabsuite/manifest` est public pour la découverte FabHome (nom, version, icône ; les compteurs `meta` restent réservés à la session administrateur) ; `/api/fabsuite/health`, `/api/fabsuite/status` et les autres endpoints restent réservés à une session administrateur (401 sans session)

## Comptes et rôles

`admin_users.role` (migration 7) ne connaît qu'un rôle :

| Rôle | Accès |
|---|---|
| `admin` | Tout : inventaire, catalogue, paramètres, demandes historiques, journal d'audit. |

Un visiteur sans session n'accède à aucune page ni API : les pages le renvoient
vers `/admin/login`, les API répondent `401`. Une session sans rôle `admin` et
un compte au rôle vide ou inconnu sont refusés (`403`). La migration 18
convertit une fois les anciens comptes techniciens en administrateurs : ils
gardent leur mot de passe et leur état actif.

La gestion des professeurs a été retirée : les écrans et routes `/admin/profs*`,
le portail `/prof/<token>` et les API `/api/prof/*` n'existent plus. Les tables
`prof_tokens` et `demandes.prof_token_id` sont conservées sans suppression pour
l'historique et les exports ; les informations professeur y sont en lecture
seule et l'Annuaire de FabHome fait foi pour les personnes.

### Choix des comptes FabInventory

L'Annuaire de FabHome fait foi pour les personnes ; FabInventory ne demande
jamais de fiche Annuaire pour ouvrir une session.

- **Le compte admin local est le compte admin partagé de la suite**
  (`suite_admin_username`, `admin` par défaut). Il est reconnu administrateur
  sans fiche Annuaire et son mot de passe est le même que celui des quatre
  autres applications. Il se change dans **Paramètres** ; il ne se réinitialise
  ni ne se désactive depuis **Admin → Comptes**, y compris depuis une session
  Keycloak.
- **Keycloak reste la connexion** pour les personnes : tout compte du realm
  ouvre une session administrateur, sans fiche Annuaire ni groupe requis. La
  session OIDC ne crée pas de ligne dans `admin_users`.
- **Les deux servent seulement à entrer dans le logiciel et à accéder à ses
  fonctions** : ils ne portent ni profil, ni identité de personne, ni droits
  métier. Aucun doublon de compte admin local n'est créé (`/admin/comptes/add`
  refuse la création). La table `admin_users` est conservée et le compte
  existant n'est pas modifié ; un éventuel compte local historique hors compte
  partagé reste listé, avec réinitialisation et désactivation possibles, pour
  ne rien casser.

La page **Admin → Comptes** (`/admin/comptes`) explique ce choix et liste les
comptes existants. Le compte partagé et le compte connecté ne sont pas
modifiables depuis cette page, ce qui évite qu'un administrateur se retire
l'accès. Une désactivation bloque les connexions suivantes ; une session déjà
ouverte reste valide jusqu'à sa déconnexion.

## Connexion unique FabDesk (OIDC)

FabInventory partage le socle OIDC commun (`fabsuite_core/oidc_routes.py`) :
`/oidc/login` (PKCE S256, `state`, `nonce`), `/oidc/callback`, session,
déconnexion vers le fournisseur, bandeau « Mode secours » et connexion locale
de secours quand Keycloak ne répond pas. Depuis la décision du 24 décembre 2026,
toute la suite passe par Keycloak, même à la première connexion. En mode SSO,
`/admin/login` n'affiche que le bouton « Se connecter avec FabDesk (Keycloak) »
et le lien discret « Keycloak indisponible ? » ; le formulaire local n'est pas
proposé et un POST local sans secours est redirigé vers `/oidc/login`. En mode
secours, le formulaire local revient automatiquement avec le bandeau. Sans
configuration OIDC complète (mode local), la page affiche le badge « Keycloak
non configuré » et l'explication ; les routes `/oidc/*` répondent 404.

Les routes historiques `/admin/login` et `/admin/logout` sont conservées. La
session OIDC reçoit `auth_epoch` et `last_activity` comme la connexion locale ;
l'audit `login_sso` est écrit avec le nom affiché et le `sub`, et les traces
d'écriture (`created_by` / `created_by_identifiant`, journal d'audit) lisent
l'auteur depuis la session OIDC.

En Docker, le service reçoit `FABINVENTORY_OIDC_CLIENT_ID`,
`FABINVENTORY_OIDC_CLIENT_SECRET` et `FABINVENTORY_OIDC_REDIRECT_URL` via les
variables `FABSUITE_OIDC_*` du compose (repli commun
`FABSUITE_OIDC_CLIENT_SECRET` pour les anciennes installations). Le bouton
« Brancher les applications » du lanceur règle ces valeurs côté serveur, sans
afficher ni journaliser le secret.

Le service reçoit aussi `FABHOME_URL` et `PRETGO_API_TOKEN` (mêmes variables que
les autres applications) pour lire l'Annuaire FabHome en lecture seule et
afficher le nom courant des demandes historiques (FI-1). Sans ces variables ou
si FabHome ne répond pas, le nom figé reste affiché.

## Connexion et compte de secours local

La connexion normale passe par **Keycloak**. L'application ne crée plus aucun
compte au démarrage : plus de seed `admin` / `1234`, plus de drapeau
`admin_password_is_default`, et `ADMIN_PASSWORD` n'est plus lu. Une base
existante garde ses comptes et son historique.

- **Keycloak configuré et joignable** : seul le bouton Keycloak est proposé sur
  `/admin/login`. Le lien discret « Keycloak indisponible ? » ouvre le
  formulaire local si besoin.
- **Keycloak injoignable** : formulaire local automatique avec bandeau et badge
  « Mode secours ».
- **Keycloak non configuré** : badge « Keycloak non configuré » et explication ;
  le formulaire local n'est proposé que si un compte administrateur actif existe.

**Compte de secours local** : il se règle dans le lanceur ou avec le CLI local :

```bash
python3 suite_admin.py auth reset --app fabinventory --generate --yes
# ou mot de passe choisi sur l'entrée standard (jamais en argument)
printf '%s\n' "$NOUVEAU_MOT_DE_PASSE" | \
  python3 suite_admin.py auth reset --app fabinventory --password-stdin --yes
```

Sur une base existante dont le mot de passe hash vérifie encore `1234` (ancien
compte historique), la connexion locale force le changement vers **Paramètres**
(6 caractères minimum) : le hachage réel est contrôlé à chaque connexion, sans
drapeau. Une fois changé, la session continue avec le nouveau mot de passe. Le
nouveau mot de passe doit être différent de `1234`.

### Si le mot de passe local est perdu

Il n'existe pas d'écran « mot de passe oublié » : la page Paramètres exige
l'ancien mot de passe et la page Comptes exclut volontairement les
administrateurs. Utilisez `suite_admin.py auth reset` ci-dessus (sauvegarde et
révocation des sessions incluses). En dernier recours, en base SQLite, après
arrêt et sauvegarde de l'application, remplacez le hash par un mot de passe
choisi avec Werkzeug ; ne remettez pas `1234` comme mot de passe local.

## Installation rapide (Docker)

```bash
git clone <repo-url> FabInventory
cd FabInventory
docker compose up -d --build
```

Accès : `http://IP-DU-SERVEUR:5590`. Le compte `admin` et son mot de passe
initial sont décrits dans [Première connexion administrateur](#première-connexion-administrateur).

## Installation manuelle (dev)

```bash
pip install -r requirements.txt
mkdir -p /data
python app.py
```

## Utilisation

1. Ouvrez FabInventory dans un navigateur
2. Depuis l'accueil, cliquez sur **Télécharger le script master**
3. Exécutez le script PowerShell sur le poste master
4. Choisissez l'emplacement et le nom via la fenêtre d'enregistrement
5. Récupérez les deux fichiers générés : `.html` et `.csv`
6. Dans FabInventory, cliquez sur **Importer** puis sélectionnez le `.html`
7. Pour une mise à jour ciblée d'un master existant, ouvrez sa fiche puis cliquez sur **Mettre à jour**
8. Vérifiez le comparatif, décidez du sort des logiciels absents (à vérifier, retiré volontairement ou à installer), puis confirmez
9. Retrouvez la file ponctuelle d'un master via **Absences** ; elle se met à jour automatiquement quand un logiciel réapparaît

## Script d'inventaire (Lot 6)

Le script servi par `/download/master-script` est la source unique :
`static/downloads/inventaire_master.ps1`. Il collecte le registre machine et
utilisateur, les applications AppX, les dossiers Program Files, les disques,
le réseau, les services automatiques et les informations système. Il joint
aussi l'icône des applications quand Windows en expose une.

La version courante (`3.3.0`) et l'empreinte SHA256 du script sont affichées
sur le dashboard. Un scan produit par une version antérieure (ou sans version)
porte le badge « scan avec un script ancien » sur la fiche master et sur
`/sante`.

```powershell
# Mode interactif : fenêtre de sauvegarde
.\inventaire_master.ps1

# Mode silencieux, pour un déploiement ou une tâche planifiée
.\inventaire_master.ps1 -NoGui -OutputDirectory C:\Inventaires

# Vérification du script sans interroger Windows
.\inventaire_master.ps1 -SelfTest -OutputPath C:\Temp\selftest.html
```

Le rapport HTML est autonome (aucun CDN) et contient un bloc
`<script id="inventoryData" type="application/json">` de la forme :

```json
{"schema":3,"pcName":"PC-01","date":"26/11/2026 21:00","system":{},"disks":[],"network":[],"services":[],"software":[{"n":"...","v":"...","e":"...","d":"...","s":0,"src":"..."}]}
```

Les erreurs de collecte (WMI indisponible, AppX refusé, dossier inaccessible)
sont consignées dans `warnings` et visibles dans le rapport ; elles
n'interrompent pas le reste de l'inventaire. Un journal est écrit dans le
dossier temporaire en cas d'échec fatal.

## Architecture

```
FabInventory/
├── app.py                  # Application Flask
├── templates/              # Templates HTML (Jinja2)
│   ├── base.html           # Layout commun
│   ├── 403.html            # Accès refusé (session administrateur requise)
│   ├── index.html          # Dashboard
│   ├── upload.html         # Page d'import
│   ├── upload_preview.html # Aperçu du plan d'import avant écriture
│   ├── master.html         # Détail d'un master
│   ├── master_update.html  # Mise à jour master avec comparaison + décisions
│   ├── master_followups.html # File ponctuelle des absences d'un master
│   ├── snapshot.html       # Détail d'un scan
│   ├── master_evolution.html # Évolution entre deux scans d'un master
│   ├── health.html         # Santé du parc
│   ├── parc_reports.html   # Rapports parc (versions, licences, importants)
│   ├── admin/audit.html    # Journal d'audit (filtres, export, rétention)
│   ├── admin/accounts.html # Comptes administrateurs (création, mot de passe, désactivation)
│   ├── network_registry.html # Registre IP/MAC
│   └── compare.html        # Comparaison
├── static/css/style.css    # Styles
├── static/downloads/
│   ├── inventaire_master.ps1     # Script telechargeable (HTML + CSV + JSON)
│   └── lancer_inventaire_master.bat
├── tests/                       # Suite de non-regression (run_all.py)
├── tools/parc_scale.py          # Parc synthetique (500 PC) et mesure des pages
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

## Tests et mesures

```bash
python3 tests/run_all.py        # 52 modules, un processus par module
python3 tools/parc_scale.py --db /tmp/parc-500.db --force --benchmark
```

La seconde commande génère un parc synthétique (500 masters, 10 000 snapshots,
400 000 lignes d'index logiciel) puis mesure `/`, `/sante`, `/search`,
`/api/software` et `/admin/masters` : un budget SQL fixe par page et un seuil de
temps de réponse. Un budget constant prouve qu'aucune requête n'est faite par
master ou par snapshot (N+1). Le jeu n'est jamais committé : il est généré à la
demande.

La CI `.github/workflows/fabinventory-tests.yml` rejoue les suites et cette
mesure sur chaque PR, avant fusion. Le check `unittest FabInventory` est requis
sur `main`. Un job séparé exécute le script PowerShell livré sous `pwsh`
(analyse syntaxique et self-test réel) ; l'absence de PowerShell y échoue au
lieu d'être ignorée.

## Stack technique

- Backend : Flask + SQLite
- Frontend : Bootstrap 5 + JavaScript vanilla
- Déploiement : Docker / Docker Compose
- Compatible : Fablab-Suite (`/api/fabsuite/manifest` public pour la découverte FabHome ; `/api/fabsuite/health`, `/api/fabsuite/status` et les autres API avec session administrateur)

## Variables d'environnement

| Variable | Défaut | Description |
|----------|--------|-------------|
| `PORT` | `5590` | Port de l'application |
| `DB_PATH` | `/data/fabinventory.db` | Chemin de la base SQLite |
| `UPLOAD_FOLDER` | `/data/uploads` | Dossier d'upload |
| `SECRET_KEY` | générée | Clé de session Flask. Une valeur absente, de moins de 32 caractères, trop peu variée ou connue (`change-me`, `secret`, `tests`…) est ignorée : une clé aléatoire est générée et conservée dans la base. Recommandé : `python -c "import secrets; print(secrets.token_hex(32))"`. |
| `TRUSTED_PROXIES` | vide | Liste d'IP/CIDR de reverse proxies de confiance, séparés par des virgules. Vide : `X-Forwarded-For` est ignoré et la limitation utilise l'adresse du pair TCP. Derrière un proxy, renseigner son adresse pour limiter par client et non par proxy. |
| `FABSUITE_SESSION_IDLE_MINUTES` | `1440` | Minutes d'inactivité avant fermeture de la session, lues à chaque requête. `0` désactive l'expiration. Le cookie est persistant. Les fichiers statiques ne comptent pas comme une activité. |

### Limitation des tentatives de connexion

Au cinquième échec depuis la même adresse IP en 15 minutes, la réponse est
`429` avec `Retry-After` et les tentatives suivantes sont bloquées pendant
15 minutes. Un succès remet le compteur à zéro.

Une seule connexion administrateur ouvre toutes les pages `/admin`, y compris
`/admin/settings`. Les actions admin protégées et les exports CSV/PDF
reconnaissent le déverrouillage posé par la connexion, OIDC, la session
partagée ou une confirmation réussie, pendant `FABSUITE_ADMIN_UNLOCK_MINUTES`
(30 minutes par défaut, `0` désactive le verrou) : aucune nouvelle demande à
chaque navigation ni à chaque requête de fond pendant ce délai. Le préflight
`/acces-admin/api/verifier` applique la même règle.

Par défaut, l'adresse utilisée est celle du pair TCP et `X-Forwarded-For` est
ignoré. Derrière un reverse proxy, renseigner `TRUSTED_PROXIES` avec l'IP ou le
CIDR du proxy (par exemple `TRUSTED_PROXIES=172.18.0.2/32`) : l'en-tête n'est lu
que si le pair appartient à cette liste, et la première adresse non fiable en
partant de la droite devient la clé. Ne pas mettre tout le LAN dans cette
liste, sinon un client peut usurper son adresse.

---

## 📜 Changelog

<!-- changelog:start -->

### v2.27.6 — 2026-12-30

#### Changer de profil : fermer la session FabDesk

- Changer de profil ferme la session FabDesk (Keycloak) avant de revenir à l'écran de connexion avec prompt=login : on peut passer d'un compte à l'autre sans que le même compte soit reconnecté en silence.

---

### v2.27.5 — 2026-12-30

#### Limites des API et tests de non-régression

- API logiciels : limit et offset non entiers refusés proprement
- Comparaison de snapshots : un snapshot illisible renvoie une erreur JSON propre
- Client FabSuite partagé : santé et notifications tolèrent les réponses JSON non-objet
- Tests de non-régression sur les limites des API et le socle commun

---

### v2.27.4 — 2026-12-30

#### Doublons de logiciels corrigés

- L'ajout manuel sur un master ne crée plus de doublon quand le dernier scan contient déjà le même logiciel sous une autre forme (préfixe d'éditeur, version, édition, ponctuation) : le message « figure déjà dans le dernier scan » s'affiche. Un nom déjà ajouté à la main met à jour l'entrée existante, et la fiche comme l'export CSV n'affichent chaque logiciel qu'une fois, y compris pour les doublons déjà en base.
- Dans le catalogue, un logiciel ne peut plus reprendre le nom ou l'alias d'un autre logiciel, et un alias ne peut plus être partagé par deux fiches. Pour les bases déjà touchées, l'outil manuel et idempotent tools/nettoyer_doublons_logiciels.py fusionne les fiches ou ajouts manuels en double : simulation par défaut, écriture uniquement avec --apply, après sauvegarde.

---

### v2.27.3 — 2026-12-27

#### Corrections après la campagne de tests réels

- Les doublons de logiciels sans tenir compte de la casse, les curseurs de recherche abîmés, les fichiers de plus de 32 Mo et une coupure pendant la comparaison sont traités proprement.

---

### v2.27.2 — 2026-12-27

#### Adresse FabHome déduite du domaine

- L'adresse de FabHome utilisée pour vérifier les droits est désormais déduite du domaine du canal (FABSUITE_DOMAINE) si elle n'est pas renseignée. FabTrack ne s'appelle plus lui-même par erreur et un message clair est journalisé si l'adresse reste introuvable.

---

### v2.27.1 — 2026-12-27

#### Droits d'administration pilotés par l'Annuaire

- Les droits d'administration viennent du profil de la personne dans l'Annuaire FabHome : un compte Keycloak sans droit ne voit plus ni n'utilise les commandes réservées aux administrateurs, avec un message clair en cas de refus.
- Les pages et actions de chaque application sont masquées ou refusées sans le droit correspondant ; la lecture reste possible et les données sensibles de FabInventory sont masquées (notes, licence, URL d'installation, réseau, numéro de série).

---

### v2.27.0 — 2026-12-27

#### Favicon public et ouverture SSO directe

- Routes publiques /favicon.ico, /apple-touch-icon.png et /apple-touch-icon-precomposed.png servant l'icône d'identité icon-inventory.png ; la page de connexion déclare son lien favicon.
- Une page anonyme part directement vers Keycloak (/oidc/login?next=...) quand le SSO est actif : le bouton Ouvrir de FabHome ne passe plus par la page de connexion intermédiaire. Le mode secours local et les API (401) restent inchangés.

---

### v2.26.0 — 2026-12-27

#### Erreurs des applications envoyées à GlitchTip

- Les cinq applications envoient leurs erreurs non gérées à GlitchTip avec leur DSN propre, lue dans GLITCHTIP_DSN_<APP> : DSN absente ou invalide sans envoi ni bruit, formulaires, cookies, jetons et mots de passe jamais transmis, envoi asynchrone qui ne bloque pas l'application.

---

### v2.25.1 — 2026-12-26

#### Manifeste FabSuite lisible par FabHome

- Le manifeste /api/fabsuite/manifest est désormais lisible sans session administrateur pour la découverte FabHome (nom, version, icône, statut) : la carte FabInventory reste En ligne et compare sa version aux releases. Les compteurs d'inventaire (meta) restent réservés à la session administrateur ; les autres API restent protégées (401 sans session).

---

### v2.25.0 — 2026-12-20

#### Déconnexion Keycloak : retour automatique dans l'application

- FabInventory : la déconnexion SSO envoie id_token_hint et post_logout_redirect_uri vers Keycloak et revient automatiquement dans l'application (page d'accueil), en sortie classique comme en sortie JSON. Le mode secours local reste inchangé.
- Keycloak : realm fabsuite en français par défaut et URL de retour après déconnexion déclarées sur les cinq clients par fabsuite_keycloak.py, conservées par Réparer et la réinstallation.

---

### v2.24.0 — 2026-12-20

#### Connexion FabDesk (OIDC) commune, audit et traces d'auteur

- FabInventory passe sur le socle OIDC commun : /oidc/login avec PKCE S256, state et nonce, /oidc/callback, session, déconnexion vers le fournisseur et bandeau « Mode secours » ; ses routes historiques /admin/login et /admin/logout sont conservées
- La session OIDC reçoit auth_epoch et last_activity, journalise l'audit login_sso et alimente les traces existantes (created_by / created_by_identifiant, journal d'audit) avec le nom affiché et le sub ; tout compte valide du realm ouvre la session, sans groupe ni rôle dans Keycloak
- Variables FABINVENTORY_OIDC_CLIENT_ID, FABINVENTORY_OIDC_CLIENT_SECRET et FABINVENTORY_OIDC_REDIRECT_URL (repli commun FABSUITE_OIDC_CLIENT_SECRET), compose et contrôle de santé à jour ; le bouton « Brancher les applications » gère les cinq applications en local et FabHome seul en mode Keycloak externe
- Dépendance requests ajoutée à l'image FabInventory pour l'échange de code OIDC et la vérification des jetons (elle manquait alors que le socle commun l'utilise déjà dans les autres applications)

---

### v2.23.5 — 2026-12-17

#### Socle d'accès fiabilisé et horodatage du mot de passe admin

- Socle partagé fabsuite_core : un brouillon restauré puis validé après connexion admin ne renvoie plus de faux refus CSRF ; le déverrouillage admin de 30 minutes est porté par le cookie commun signé et le navigateur rejoue les requêtes en attente sans rouvrir le dialogue.
- Migration 19 : horodatage auth_epoch_changed_at du dernier changement de mot de passe admin (écrit par la réinitialisation et suite_admin) ; un cookie commun émis avant le changement est refusé, un cookie émis après est accepté sur les cinq applications.

---

### v2.23.4 — 2026-12-16

#### Socle partagé : drapeau Pronote désactivé par défaut

- Nouveau module fabsuite_core/pronote.py partagé (FABSUITE_PRONOTE_ENABLED=0 par défaut) et libellé des réglages sans mention Pronote.
- Aucun changement fonctionnel pour les écrans FabInventory ; copies fabsuite_core alignées.

---

### v2.23.3 — 2026-12-16

#### Identification admin unique

- Connexion admin : les réglages s'ouvrent directement après l'identification, sans second écran de mot de passe (verrou de 30 minutes conservé) ; la connexion OIDC et la session partagée suivent la même règle.

---

### v2.23.2 — 2026-12-16

#### Exports CSV/PDF sous confirmation admin

- Exports CSV/PDF FabInventory branchés : journal d'audit, rapports licences/importants/PDF, exports de master, importants PDF/CSV, historique CSV/PDF et recherche ?export=csv demandent la confirmation admin (mot de passe ponctuel, jeton court lié à l'action) quand l'action est cochée ou verrouillée.
- La checklist imprimable du parc charge le socle d'accès pour que le lien « Télécharger le PDF » ouvre la fenêtre de confirmation.
- En niveau libre, le téléchargement reste direct ; sans jeton, un GET direct sur une route d'export est refusé en 403, pour un administrateur connecté comme pour un visiteur anonyme.

---

### v2.23.1 — 2026-12-16

#### Quitter le poste sans redirection

- « Quitter le poste » ferme toujours la session côté serveur, mais la page en cours reste affichée : un bandeau confirme « Le poste est verrouillé. La session est fermée. » avec un bouton Connexion qui ramène sur la même page après reconnexion.
- L'en-tête remplace le menu compte admin et « Quitter le poste » par le bouton Connexion sans quitter la page ; les actions d'administration redemandent la connexion.
- Les écritures protégées redemandent la connexion comme avant, y compris depuis la page laissée ouverte ; le jeton CSRF de la page est conservé sans marqueur d'administration.

---

### v2.23.0 — 2026-12-16

#### Accès admin réglable par action

- Page /acces-admin : onglet de l'application, actions classées libre, proposée (coché) ou toujours protégée ; les actions toujours protégées sont verrouillées avec cadenas et refusées côté serveur si on tente de les désactiver.
- Chaque écriture protégée demande le mot de passe admin une seule fois, sans quitter la page ni perdre la saisie ; la session du poste reste ouverte.
- Les exports CSV/PDF restent classés « coché » et ne demandent pas encore de mot de passe.

---

### v2.22.2 — 2026-12-15

#### Le poste reste connecté toute la journée

- La session de poste tient 24 h d'inactivité et son cookie est persistant : fermer puis rouvrir le navigateur ne déconnecte plus.
- Le menu du compte propose « Quitter le poste », avec une confirmation sobre ; la session est coupée, retour à la connexion et brouillons locaux de saisie effacés.
- Le verrou des réglages de 30 minutes reste limité aux réglages ; les fiches et les écritures courantes de l'inventaire ne sont jamais bloquées.
- Les écritures restent protégées par la session admin ; si elle tombe, le brouillon de saisie déjà en place est conservé.

---

### v2.22.1 — 2026-12-15

#### Brouillon de saisie fiabilisé

- Le brouillon de saisie commun garde les champs ajoutés après le chargement et les champs cachés autorisés, puis les restaure après reconnexion.
- Le marqueur d'effacement ne s'applique qu'à la page d'origine de l'écriture, jamais à la page de destination ni à la connexion.

---

### v2.22.0 — 2026-12-14

#### En-tête collant et filet d'accent en bas

- Le filet plein de 5 px reste en bas de l'en-tête, dans l'accent FabInventory des jetons partagés #fea087.
- L'en-tête devient collant : la barre reste en haut de la fenêtre pendant le défilement, avec son fond encre opaque, et ses menus passent au-dessus du contenu.

---

### v2.21.0 — 2026-12-13

#### Une seule connexion pour les cinq applications

- Le cookie admin commun de la suite ouvre aussi FabInventory ; la connexion avec le compte admin FabInventory ouvre les quatre autres applications.
- La déconnexion et la réinitialisation du compte admin ferment les cinq sessions.
- Un autre compte administrateur FabInventory reste local à FabInventory.

---

### v2.20.0 — 2026-12-13

#### Un seul rôle : administrateur

- Le rôle technicien disparaît : les routes d'inventaire, les rapports et les exports demandent une connexion administrateur.
- La migration 18 convertit les comptes techniciens existants en administrateurs ; un rôle vide ou inconnu est refusé.
- La page Comptes crée des administrateurs et ne permet jamais d'agir sur le compte connecté.

---

### v2.19.4 — 2026-12-13

#### Postes de comptoir : module partage

- La copie partagee `fabsuite_core/poste.py` suit Fabtrack et PretGo : postes de comptoir, cookies signes et traces. Aucun ecran, aucune route et aucune donnee ne changent dans cette application.

---

### v2.19.3 — 2026-12-12

#### Données indisponibles avec retour sur place

- Quand une réponse de l'application est illisible ou absente, un message global « Données indisponibles » s'affiche en français.
- Le bouton « Réessayer » relance le chargement sans recharger la page ; le message disparaît dès que les données reviennent.

---

### v2.19.2 — 2026-12-11

#### Résolution d'adresses partagée

- L'application embarque le module de résolution d'adresses partagé (`fabsuite_core/adresses.py`) : la résolution suit `FABSUITE_DOMAINE` comme dans les quatre autres applications, sinon l'adresse locale reste utilisée.
- Aucun écran, aucune couleur et aucune fonctionnalité ne changent.

---

### v2.19.1 — 2026-12-10

#### Mode debug coupé et limite de connexion unique

- Le mode debug Flask reste coupé sans `FLASK_DEBUG=1` : l'application démarre sans la console Werkzeug, même hors Docker.
- FabInventory lit `FLASK_DEBUG` comme les autres applications ; `DEBUG=1` seul n'ouvre plus la console.
- La limitation de connexion reste à 5 échecs par IP sur 15 minutes, mais ses valeurs viennent désormais de `fabsuite_core.auth` : aucun chiffre recopié.
- Les fenêtres de formulaire s'ouvrent de nouveau au-dessus de leur voile : l'animation de page ne bloque plus leurs boutons.

---

### v2.19.0 — 2026-12-10

#### P62 — la même session que les quatre autres applications

- Expiration d'inactivité identique aux quatre autres applications : 120 minutes par défaut, FABSUITE_SESSION_IDLE_MINUTES lue à chaque requête, 0 désactive. La date d'expiration se reporte à chaque action ; les fichiers statiques ne la ravivent pas.
- Verrou court des seuls paramètres : entrer dans /admin/settings redemande le mot de passe, puis expire après 30 minutes (FABSUITE_ADMIN_UNLOCK_MINUTES, 0 désactive). Les pages courantes, les lectures d'API et les écritures d'inventaire ne demandent rien ; un technicien reçoit toujours 403, sans écran de déverrouillage.
- La règle vient de fabsuite_core.auth.init_session_policy, la même copie que les quatre autres applications : FabInventory ne garde que son compte en base, pas une politique à part.
- Le script de conservation de la saisie est désormais celui du socle commun, sans copie locale. Après une écriture pleine page réussie, le brouillon de la page est effacé ; il disparaît aussi à la déconnexion et au plus tard après 2 h.
- Connexion locale et SSO posent les mêmes marqueurs de session. La déconnexion revient avec deconnexion=1 pour vider les brouillons du poste.

---

### v2.18.0 — 2026-12-09

#### P61 — la coquille commune dans FabInventory

- En-tête commun FabLab Suite avec les logos dessinés par Steven : l'icône carrée et le mot INVENTORY (PNG transparents, hauteur 40 px), barre encre #292d30, trait d'accent de 5 px. Aucun logo redessiné en CSS ou en texte.
- Un seul contrôle d'accès, dans l'en-tête : bouton « Connexion » hors session, avatar rond avec les initiales et le nom en session. Le sélecteur en doublon est retiré du corps des pages ; le back-office et la page de connexion gardent leur logique d'administration.
- Navigation inchangée : mêmes routes et mêmes libellés. « Preparation des masters » et « Pack minimal » restent accessibles, regroupés dans le menu déroulant « Masters ».
- Même logo sur la page de connexion et le back-office, et l'icône remplace le favicon. Pied de page en deux zones utiles : la marque à gauche, la version et le lien « Nouveautés » à droite. La ligne centrale dupliquée est retirée ; hauteur, typographie et filet supérieur ne changent pas.
- Coquille seulement : cartes blanches à coins 10 px, bordure #e2e8f0 et ombre légère, boutons principaux en #e8590c, secondaires en contour #cbd5e1. Aucun texte, aucune donnée et aucun comportement de page modifié.
- Barre d'actions d'une fiche (master, scan, liste de préparation) : mêmes libellés, mêmes icônes, mêmes couleurs de famille et même ordre, avec un fond teinté à 10 %, une bordure plus marquée, un texte plus contrasté et une hauteur de 34 px. L'état de survol et le focus au clavier sont visibles ; « Supprimer » garde son rouge. Les autres familles de boutons du site ne changent pas.

---

### v2.17.0 — 2026-12-08

#### P59 — chaque trace d'auteur porte son identifiant

- Journal d'audit : chaque entrée enregistre l'identifiant stable de la session (`sub` en SSO, `admin` pour le compte local) à côté du nom affiché conservé en instantané. Les entrées antérieures gardent leur nom et un identifiant vide : rien n'est réécrit.
- Historique des checklists : même contrat pour l'auteur d'un passage coché (nom affiché + identifiant stable).
- Migration 17 non destructive : deux colonnes ajoutées si absentes ; aucune règle d'accès ni rôle modifié.

---

### v2.16.0 — 2026-12-08

#### P58 — le parcours SSO de FabInventory

- Parcours OIDC de FabInventory : `/oidc/login` (PKCE S256, `state` et `nonce` en session, `next` limité à un chemin interne) et `/oidc/callback` (échange du code, vérification de l'ID token, session ouverte avec les clés historiques `admin_logged_in`, `admin_role`, `auth_epoch`). Tout le protocole vient de `fabsuite_core.oidc`, comme dans les quatre autres applications.
- En mode `sso`, `/admin/login` en GET et POST redirige vers `/oidc/login` : le masquage s'applique à FabInventory par le même module partagé, sans condition propre à l'application. La page d'échec ne rend jamais le formulaire local et ne renvoie jamais vers `/admin/login` en boucle.
- Bandeau « mode secours » désormais visible aussi sur les pages autonomes de FabInventory (page de connexion et gabarit commun), avec le même composant que les autres applications.
- Déconnexion : en mode SSO elle termine aussi la session du fournisseur ; en mode secours elle reste locale, pour ne pas bloquer la sortie quand le fournisseur est muet.
- Rôles inchangés : comptes locaux, rôle technicien et portail professeur (jeton) gardent leur comportement. Une identité SSO doit être membre du groupe admin pour ouvrir la session, comme ailleurs.
- Tests : 17 nouveaux tests OIDC (parcours complet, state/nonce/PKCE, refus sans formulaire, déconnexion, technicien, jeton prof), masquage GET/POST et page de reprise ; 49 modules FabInventory OK, contrat des cinq copies identique.

---

### v2.15.0 — 2026-12-08

#### P57 — mode SSO, mode local et mode secours

- Trois états de connexion — `local`, `sso`, `secours` — exposés par `fabsuite_core/sso_mode.py`, module identique dans les cinq applications. Sans configuration OIDC, rien ne change : formulaire local, comme aujourd'hui.
- FabInventory n'a pas encore de route `/oidc/login` : le mode `sso` y laisse la connexion locale ouverte plutôt que de renvoyer vers un 404 qui fermerait l'administration (limite connue, documentée). Les autres pages ne changent pas.
- Fournisseur injoignable : retour automatique au formulaire local avec le bandeau « mode secours » en haut du gabarit commun ; il disparaît seul au retour du fournisseur. Sonde de 2 s lancée en arrière-plan, résultat gardé 30 s, jamais d'erreur 500.
- Mode `sso` avec mot de passe admin encore celui d'usine : avertissement dans le journal et dans `/api/fabsuite/status`, sans blocage ni changement de mot de passe — la porte de secours doit rester utilisable.
- Page `/sante` : état de connexion lisible (`local`/`sso`/`secours`) et avertissement de mot de passe d'usine en clair.
- Tests : trois états, bandeau présent puis absent, sonde en erreur, cache sans attente réelle, contrat des cinq copies. `docs/IDENTITY.md` décrit les états et le retour en local (retirer la configuration OIDC).

---

### v2.14.0 — 2026-12-08

#### Le sélecteur de profil arrive dans FabInventory

- Le sélecteur de profil FabLab Suite est branché en haut à gauche du contenu, comme dans les quatre autres applications : pastille, nom affiché, « Se connecter » sans session, puis « Changer de profil » et « Se déconnecter ».
- Le socle commun fabsuite_core est désormais embarqué dans FabInventory, en copie identique aux autres applications : gabarit, CSS et JS du sélecteur compris.
- Aucune page publique ne demande de connexion et aucune route existante ne change : les écritures restent protégées comme avant.
- La déconnexion du sélecteur passe par la route historique /admin/logout ; la connexion mène toujours au formulaire local /admin/login.

---

### v2.13.2 — 2026-12-08

#### Retrait de l'icône maison de la navigation

- L'icône maison ajoutée par erreur dans la barre de navigation est retirée, avec son script, son style et le réglage du port FabHome.

---

### v2.13.1 — 2026-12-08

#### Retour discret au lanceur FabHome

- Une icône maison discrète, juste après le nom de l'application, ramène au lanceur FabHome sans quitter la page en cours.
- Quand FabHome a ouvert l'application dans une fenêtre liée, le bouton ramène à cette fenêtre ; sinon FabHome s'ouvre dans une nouvelle fenêtre, sans perdre un formulaire non enregistré.

---

### v2.13.0 — 2026-12-07

#### Mode application : manifeste PWA

- Mode application : manifeste PWA standalone avec nom, nom court, start_url, scope et couleurs de la charte.
- Icônes 192×192 et 512×512 dérivées du logo existant, liées dans le <head> avec theme-color.
- Aucun changement de routes, de données ni de comportement métier.

---

### v2.12.2 — 2026-12-07

#### Performance : catalogue et demandes

- Les pages Catalogue logiciels et Professeurs comptent les demandes en une requête groupée au lieu d'une requête par ligne.
- Index sur les colonnes filtrées de la table demandes (logiciel, professeur, statut) : migration 16, appliquée automatiquement au démarrage.
- Tests ajoutés : exactitude des compteurs affichés et coût SQL constant des deux pages.

---

### v2.12.1 — 2026-12-07

#### Nettoyage : utilitaire et style morts

- Retrait du script add_phase3_csv.py, patch ponctuel déjà appliqué et jamais référencé.
- Retrait de la classe .bg-purple, sans usage dans les templates ni le JavaScript.

---

### v2.12.0 — 2026-12-05

#### Récupération admin et révocation des sessions

- Le CLI local suite_admin.py réinitialise admin dans fabinventory.db avec sauvegarde SQLite et audit auth_reset_cli.
- auth_epoch révoque les sessions ouvertes après un reset ou un changement de mot de passe.
- La réinitialisation met à jour admin_password_is_default et impose le changement par défaut.

---

### v2.11.1 — 2026-12-05

#### Sauvegarde vérifiée avec le WAL

- Test de non-régression : la sauvegarde FabInventory inclut les lignes encore présentes dans le journal WAL de la base.

---

### v2.11.0 — 2026-12-05

#### Historique filtrable, checklists groupées et clavier

- Historique : recherche par logiciel, usage, action, utilisateur ou date, pagination indépendante des checklists et des décisions, exports CSV et PDF filtrés.
- Le dernier usage de checklist est désormais mémorisé par compte staff, et non plus partagé par master entre tous les navigateurs.
- Checklist : regroupement repliable par catégorie, bouton tout déplier/replier, et colonnes toujours complètes à l'impression.
- Aide clavier : flèches et Début/Fin entre les cases, Alt+S pour enregistrer, et flèches gauche/droite sur les tableaux défilables.
- Les exports de l'historique sont protégés comme le reste des lectures staff et testés avec les rôles admin et technicien.

---

### v2.10.0 — 2026-12-05

#### Checklists enrichies, historique et navigation des icônes

- Checklist d'un master : filtres licence, catégorie et note étendus aux absences, avec PDF et CSV alignés sur la sélection.
- Export CSV de la checklist filtrée, avec les mêmes lignes que la page et le PDF.
- Dernier usage de checklist mémorisé côté serveur : tous les navigateurs du staff retrouvent le même choix par master.
- Enregistrement des checklists cochées et page d'historique staff réunissant les checklists et les décisions d'absence.
- Aperçu des icônes : navigation clavier précédent/suivant entre les logos de la page.

---

### v2.9.0 — 2026-12-05

#### Checklists filtrables et icônes agrandies

- Checklist d'un master : filtres licence, catégorie et note, bouton « Tout décocher » et dernier usage mémorisé par poste ; le PDF reprend les filtres actifs.
- Icônes : un clic sur le logo d'un logiciel, dans la fiche master ou le détail d'un scan, l'ouvre en grand.
- Tests navigateur FabInventory : décision groupée d'une absence, enregistrement global, checklist d'installation, tout décocher et usage mémorisé.
- CI : un job pwsh analyse le script PowerShell livré et exécute son self-test réel ; sans PowerShell, le job échoue au lieu d'ignorer le test.
- Documentation : commandes et jobs de test FabInventory mis à jour.

---

### v2.8.0 — 2026-12-05

#### Absences groupées et checklists par usage

- Rapport HTML du script d'inventaire : l'icône de chaque logiciel détecté est affichée à côté de son nom.
- Absences : sélection par cases à cocher et enregistrement global des décisions, dans l'aperçu d'un nouveau scan comme dans la file des absences ; une décision peut s'appliquer à toute la sélection.
- Correction : enregistrer la décision d'une absence ne perd plus les choix non enregistrés des autres lignes.
- Checklist d'un master : choix de l'usage (logiciels importants, absences à installer, absences à vérifier), libellés clarifiés, PDF aligné et lien vers « Préparer un master ».
- Correction : « Générer la préparation » depuis la checklist ne renvoie plus « Formulaire expiré » ; le formulaire porte son jeton de sécurité.

---

### v2.7.0 — 2026-12-04

#### Catalogue des logiciels decouverts

- Catalogue : chaque import ajoute les logiciels decouverts a une table dediee software_catalog, une ligne par nom normalise, avec la derniere version, l'editeur, la categorie et les dates de premiere et de derniere detection.
- Preparation : la creation d'une liste de preparation peut piocher dans tout le catalogue, y compris les logiciels absents des derniers scans ; les icones et le nombre de masters actuels sont affiches.
- Checklist : le champ d'ajout d'un logiciel propose les entrees du catalogue ; migration 13 idempotente, reprise de l'historique et catalogue distinct du portail de demandes.

---

### v2.6.0 — 2026-12-04

#### Icones des applications dans l'inventaire

- Collecte : le script PowerShell 3.3.0 lit l'icone declaree par Windows (DisplayIcon du registre, logo du manifeste AppX ou executable du dossier) et l'embarque en PNG 32x32 dans le JSON, avec cache et repli silencieux quand aucune icone n'est disponible.
- Stockage : les icones sont conservees une seule fois par nom normalise dans la table software_icons (migration 12), au lieu d'etre dupliquees dans chaque snapshot ; les scans et les anciens rapports restent compatibles avec le schema 3.
- Affichage : les fiches master et le detail d'un scan montrent l'icone a cote du nom, avec une icone generique quand le scan n'en fournit pas.

---

### v2.5.0 — 2026-12-02

#### Categorie d'inventaire pilotee par le catalogue

- Catalogue : chaque logiciel peut recevoir une categorie d'inventaire (application principale, mise a jour, plugin, add-on, composant) depuis son ajout ou sa modification ; les alias du catalogue suivent la meme categorie.
- Import : la categorie du catalogue prime sur celle du script et sur les mots-cles ; sans entree, l'heuristique existante reste inchangee, et les fiches master deja scannees sont renormalisees.
- Migration 11 idempotente ; le selecteur est aussi disponible dans l'administration du catalogue.

---

### v2.4.0 — 2026-12-02

#### Plugins, export des importants et listes de preparation

- Classification : les plugins et add-ons ont leur propre categorie, avec filtres et badges sur la fiche master et l'accueil ; le script PowerShell 3.2.0 applique les memes bornes de mots que l'import.
- Export cible : chaque fiche master telecharge en CSV uniquement les logiciels marques importants, ajouts manuels compris.
- Preparation : les logiciels deja analyses se selectionnent par cases a cocher, et des listes nommees s'enregistrent puis se reappliquent depuis la fiche master ou la checklist ; migration 10 idempotente.

---

### v2.3.0 — 2026-12-02

#### Logiciels ajoutés à la main sur un master

- Ajout manuel : sur la fiche d'un master, declarez un logiciel absent du scan ou dont le nom collecte n'est pas assez explicite (par exemple Autodesk Revit 2026), avec version, editeur, categorie et note.
- Les logiciels ajoutes a la main apparaissent dans le tableau du master avec la source « Manuel », se marquent importants et figurent dans l'export CSV.
- Suppression possible depuis la fiche ; les entrees suivent la corbeille et la restauration du master. Migration 9 idempotente, sans reprise des scans existants.

---

### v2.2.0 — 2026-11-30

#### Authentification unifiée et suite e2e

- Authentification alignée sur le reste de la suite : mêmes règles de session et de mot de passe, écrans de connexion cohérents.
- Suite e2e : des parcours Playwright d'authentification et métier tournent désormais dans la CI à chaque push.

---

### v2.1.4 — 2026-11-15

#### Manifeste conforme au contrat FabSuite

- Le manifeste FabSuite de FabInventory expose desormais le champ status attendu par le contrat commun aux cinq applications

---

### v2.1.3 — 2026-11-15

#### Cache, compression et serveur waitress

- Le navigateur garde desormais les fichiers CSS, JavaScript et images une heure (Cache-Control public, max-age=3600), ce qui supprime une revalidation a chaque page ; les pages HTML et les reponses JSON sont compressees en gzip quand le navigateur l'accepte (Vary: Accept-Encoding). FabInventory passe de gunicorn a waitress, le serveur de production deja utilise par les autres applications.

---

### v2.1.2 — 2026-11-15

#### Attente de verrou SQLite

- Attente de verrou : chaque application attend jusqu'a 5 secondes qu'une ecriture concurrente libere la base SQLite, au lieu d'echouer immediatement sur un "database is locked".

---

### v2.1.1 — 2026-11-15

#### Export CSV de la recherche corrige

- L'export CSV de la recherche globale fonctionne de nouveau : la requete ne selectionnait pas la categorie et l'export echouait en erreur.
- La colonne software_category est bien presente dans le fichier exporte.
- Les scripts de test historiques sont regroupes dans tests/ et executes par la CI.

---

### v2.1.0 — 2026-05-19

#### Admin unifié et couverture du catalogue

- Dashboard admin enrichi : 8 indicateurs (4 côté demandes, 4 côté inventaire) et alerte sur les scans de plus de 30 jours.
- Nouvelle page /admin/masters avec barre de progression de la couverture du catalogue.
- Badge « X/Y masters » sur chaque logiciel du catalogue pour voir où il est déjà installé.
- Champ « Déjà présent » dans la fenêtre de demande, avec la couverture inventaire.
- Portail professeur : badge « Déjà sur X poste(s) » et bouton désactivé si une demande est déjà en cours.
- Barre latérale admin : section Inventaire avec le lien Masters, et liens Outils restaurés.

---

### v2.0.0 — 2026-05-19

#### Portail demandes logiciels - refonte majeure

- Portail professeurs : accès via token UUID unique (sans mot de passe), catalogue logiciels, soumission de demandes.
- Espace admin sécurisé : login/password, dashboard agrégé, gestion des demandes (statuts : Demande -> Validé -> En cours -> Installé -> Refusé).
- Catalogue logiciels : CRUD complet (nom, catégorie, description, pack de base, actif/inactif).
- Versions par logiciel : numéro, type de licence, gratuit pour l'éducation, URL de téléchargement.
- Plugins/options par logiciel : sélectionnables par le professeur lors de la demande.
- Guides / Wiki : éditeur Markdown par logiciel (guide principal, comptes/licences, dépannage JSON).
- Gestion des professeurs : création, révocation, régénération de token, lien copiable.
- Export des demandes d'installation (page imprimable) pour préparer les installations masters.
- Anti-doublon : pas de deuxième demande en cours pour le même logiciel.
- Données de départ : compte admin par défaut et pack de base (VLC, 7-Zip, SumatraPDF).
- Migrations SQLite idempotentes : 8 nouvelles tables sans rupture de la base existante.
- Navigation : lien Admin ajouté dans la barre de navigation de l'inventaire.

---

<!-- changelog:end -->
