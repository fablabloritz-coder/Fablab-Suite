# FabLab Suite

Suite d'applications Flask/SQLite pour piloter un FabLab avec un déploiement Docker simple.

## Vous découvrez FabLab Suite ?

Suivez ces quatre étapes, dans cet ordre. Vous n'avez pas besoin de connaître Linux.

1. **Préparez une machine Ubuntu.** Il faut un écran, un clavier et un câble réseau. Ubuntu se télécharge sur [ubuntu.com/download/desktop](https://ubuntu.com/download/desktop).
2. **Sur votre poste Windows, ouvrez PowerShell.** Cliquez sur Démarrer, tapez `PowerShell`, puis ouvrez « Windows PowerShell ». Si Python n'est pas installé, installez Python 3 depuis [python.org/downloads](https://www.python.org/downloads/) et cochez « Add Python to PATH ».
3. **Collez cette commande unique dans PowerShell, puis appuyez sur Entrée.**

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1')))"
   ```

4. **Suivez la fenêtre qui s'ouvre.** Choisissez « Je n'en ai pas encore » si le serveur n'est pas prêt, puis laissez le guide vous accompagner. Au premier écran de connexion, utilisez le nom d'utilisateur et le mot de passe Ubuntu créés à l'étape 1. Le centre de contrôle installe la suite, pose une clé SSH et propose un raccourci sur le bureau.

Cette commande installe le canal stable (`main`). Pour tester le canal bêta (`beta`) sans toucher au stable, voir « Choisir le canal » dans la section Installation recommandée.

Le guide détaillé, avec les commandes de secours, est dans [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md). Le parcours d'un débutant, les gênes trouvées et les corrections sont dans [docs/utilisateur-naif.md](docs/utilisateur-naif.md).

## Les cinq applications

| Application | En une phrase | Port local | Version |
|---|---|---|---|
| FabHome | Le hub : lanceur des outils de la suite, état des applications et tableau de bord | 3001 via Docker, 3000 en direct | 1.53.0 |
| Fabtrack | Suivi des machines, des consommations, du stock et des missions de l'atelier | 5555 | 2.33.0 |
| PretGo | Prêts et retours du matériel, réservations et retards | 5000 | 1.40.0 |
| FabBoard | L'écran TV de l'atelier : widgets Fabtrack/PretGo, slides et bandeaux | 5580 | 3.43.0 |
| FabInventory | L'inventaire informatique des masters : logiciels, licences, absences | 5590 | 2.25.0 |

Ces versions sont celles du code (`APP_VERSION`) dans ce dépôt, au 20/12/2026. Les tags et
les releases suivent la publication sur `main`.
Démarrage local de toute la suite : `docker compose up -d --build` (voir « Démarrage rapide local »).
Installation sur serveur : la commande PowerShell ci-dessous, qui ouvre le GUI d'installation.

Outils d'installation : `fabsuite-ubuntu.sh` et `fabsuite_ssh_gui.py`.

### PretGo : tournée du jour et annuaire Pronote

> **Intégration Pronote désactivée par défaut.** Depuis le 16/12/2026, aucun appel
> vers Pronote n'est émis et les pages, menus, widgets, réglages, import et
> raccourci Pronote sont masqués (PretGo, FabBoard, FabHome, centre de contrôle).
> Le code, les routes, les tables et les données restent en place. Pour réactiver
> sans ressaisir la configuration : `FABSUITE_PRONOTE_ENABLED=1` dans le fichier
> d'environnement de la suite (`fabsuite-ubuntu.env` en stable, `.env` du dossier
> bêta pour `servlefchr`), puis redémarrer la suite. Remettre `0` pour recouper.
> Dans FabBoard, le widget « Menu de la semaine » reste masqué tant que
> `FABSUITE_MENU_SEMAINE_ENABLED=1` n'est pas aussi défini (Pronote clos le
> 16/12/2026 ; code et données conservés).

- PretGo expose la **tournée du jour** (`GET /api/fabsuite/tournee`) et les
  **menus de la semaine** (`GET /api/fabsuite/menus`). Ces lectures sont
  protégées par `PRETGO_API_TOKEN`, le même jeton que le reste des échanges
  inter-applications. FabBoard les affiche en lecture seule avec les widgets
  `pretgo_tournee` et `pretgo_menus`.
- L'**annuaire** reste local : la table `personnes` de PretGo est la source de
  vérité. La page `/annuaire/synchronisation` compare Pronote et PretGo et
  propose un diff (ajout d'un élève, changement de classe, désactivation d'un
  élève absent, réactivation, rattachement d'un identifiant). Rien n'est
  appliqué sans cases cochées ni bouton « Appliquer la sélection » ; aucune
  synchro automatique n'existe.
- La synchro demande un compte Pronote qui voie les classes et les élèves de
  chaque classe. Sans ce droit, PretGo affiche un refus explicite au lieu d'un
  diff vide. Détail : `docs/ANNUAIRE_SYNC_PRETGO.md`.

## Objectif

Installer rapidement une suite complète, préconfigurée pour que les applications communiquent entre elles, sans dépendre de configurations locales personnelles.

## Architecture

- Backend : Flask + SQLite
- Frontend : Bootstrap 5 + JavaScript vanilla
- Déploiement : Docker Compose
- Inter-apps : endpoints FabSuite (`/api/fabsuite/*`)

Structure principale :

- `FabHome/`
- `Fabtrack/`
- `PretGo/`
- `FabBoard/`
- `FabInventory/FabInventory/` (projet imbriqué)
- `docker-compose.yml` (lancement global local)
- `.env.example` (variables de base)
- `fabsuite-ubuntu.sh` (installation et maintenance serveur)
- `fabsuite-ubuntu.env.example` (config serveur)
- `fabsuite_ssh_gui.py` (assistant SSH graphique — interface Eel/Bootstrap)
- `web/` (interface HTML/CSS/JS du GUI)
- `LICENSE` (MIT), `CONTRIBUTING.md`, `SECURITY.md`
- `INSTALL_UBUNTU.md` (guide serveur pas à pas)
- `MEMORY.md` (contexte de reprise pour une nouvelle session)
- `docs/SESSION_LOG.md` (journal des chantiers livrés, le plus récent en premier)
- `docs/APPLICATIONS.md` (détail métier par application, compte admin et contrat `fabsuite_core`)
- `docs/IDENTITY.md` (contrat d'identité : lecture libre, écriture authentifiée, secours local)
- `docs/FABINVENTORY_FONCTIONNEMENT.md` (fonctionnement de l'inventaire IT)
- `docs/ACCEPTATION_SAUVEGARDE_RESTAURATION.md` (matrice de validation serveur)
- `docs/RESTAURATION_RUNBOOK.md` (reprise, staging et retour arrière)
- `docs/RECUPERATION_ADMIN.md` (reset local et révocation des sessions admin)
- `docs/MODES-INSTALLATION.md` (deux axes — identification et exposition —, six combinaisons, quatre profils, ce qui reste à faire)
- `docs/ACCES_TLS.md` (accès HTTPS optionnel : trois niveaux, certificat local, Docker snap)
- `docs/CANAL_BETA.md` (canal bêta : ports, installation et retour au stable)
- `docs/ANNUAIRE_SYNC_PRETGO.md` (synchro de l'annuaire Pronote : diff, droits, limites)
- `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md` (règles de tri, de rapprochement et de classification de l'Annuaire, datées et tenues à jour)
- `docs/MENUS_SOURCES_PRETGO.md` (brancher une autre source que Pronote pour les menus)
- `docs/STYLE-FABSUITE.md` (charte et composants communs)
- `deploy_core/` (scaffold moteur de workflow unifié)

## Centre de contrôle (GUI FabSuite)

La carte **Santé de la suite** du GUI (`fabsuite_ssh_gui.py`, mode Serveur SSH)
relit chaque contrôle et affiche, pour chacun, une cause en clair et l'action
exacte, avec un bouton qui l'exécute côté serveur : relancer un conteneur
arrêté, relancer la sauvegarde, installer un timer, configurer les alertes
webhook/e-mail, renseigner le SSO ou rouvrir FabHome. Une sauvegarde non
vérifiée arrête la mise à jour ; la dérogation « Mettre à jour sans sauvegarde
vérifiée » demande une confirmation explicite et n'est jamais choisie par
défaut. Une source absente est nommée ; « Réenregistrer les sources » les
redéclare auprès de FabHome sans réinstallation (FabHome n'est pas compté
comme sa propre source). Aucune action ne demande de ligne de commande.

La vue **Nettoyage** lit d'abord l'inventaire des restes : conteneur Docker legacy `fabstock`, ancien dossier `fabsuite`, copies du helper et de `suite_backup.py`, unités systemd, caches Windows et anciennes archives. Seul le conteneur legacy arrêté peut être retiré (`docker rm`, sans ses volumes) ; les volumes, dossiers de données et éléments douteux sont seulement signalés. Les anciens caches et archives Windows ne sont supprimés qu'après case cochée et confirmation, fichier par fichier et avec un journal.

## Comment installer

![Deux axes : comment on s'identifie, comment on expose](docs/IMAGES/installation-modes.png)

Installer la suite pose deux questions séparées, pas trois installations :

- **Comment on s'identifie** : un compte administrateur local par application,
  ou le SSO (Keycloak ou autre fournisseur OIDC).
- **Comment on expose** : HTTP sur le réseau local, HTTPS local avec un
  certificat maison, ou HTTPS avec un nom de domaine et un certificat public.

Cela donne six combinaisons. Quatre profils couvrent les besoins réels : local
simple, local + SSO, domaine avec compte administrateur, domaine + SSO.

Les commandes d'installation ne dépendent pas de ce choix :
`./fabsuite-ubuntu.sh install` installe la suite, puis l'identification et
l'exposition se règlent à la main. Le détail profil par profil, et la liste de
ce qui n'existe pas encore (l'assistant tout-en-un à deux questions), sont dans
**[docs/MODES-INSTALLATION.md](docs/MODES-INSTALLATION.md)**. La méthode
d'installation elle-même ne change pas : voir la section suivante.

## Installation recommandée (méthode unique)

### Choisir le canal : stable (`main`) ou bêta (`beta`)

Le canal se choisit dans la commande du lanceur, pas après l'installation.
La commande stable télécharge `run_fabsuite_ssh.ps1` depuis `main` et installe
le canal stable. Pour tester le canal bêta, prenez le même script dans la
branche `beta` et ajoutez `-Branch beta` : le lanceur charge l'interface du
canal bêta et prépare le workspace bêta. Un essai bêta ne modifie pas la
stable : la bêta vit dans `~/fablab-suite-beta`, avec des ports +100 et des
données séparées (détail : [docs/CANAL_BETA.md](docs/CANAL_BETA.md)).

| Canal | Source | Commande PowerShell |
|---|---|---|
| Stable (recommandé pour un usage réel) | `main` | voir ci-dessous, sans `-Branch` |
| Bêta (essai avant livraison) | `beta` | `.../beta/run_fabsuite_ssh.ps1` avec `-Branch beta` |

#### Canal stable (`main`)

Lancer le GUI depuis Windows (PowerShell) — utilise le cache local, télécharge si absent :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1')))"
```

Forcer la mise à jour vers la dernière version (ajouter `-Update`) :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1'))) -Update"
```

#### Canal bêta (`beta`)

Lancer le GUI du canal bêta depuis Windows (PowerShell) :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/beta/run_fabsuite_ssh.ps1'))) -Branch beta"
```

Forcer la mise à jour (ajouter `-Update`) :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/beta/run_fabsuite_ssh.ps1'))) -Branch beta -Update"
```

Cette commande :
- Télécharge le GUI et ses fichiers dans `%LOCALAPPDATA%\FabSuite\ssh-gui`
- Réutilise le cache si déjà présent (évite le téléchargement à chaque lancement)
- Prépare automatiquement un workspace monorepo pour le mode local (`%LOCALAPPDATA%\FabSuite\workspace`) si absent
- `-Update` force le re-téléchargement depuis GitHub (nouvelle version)
- Lance l'interface graphique (Edge/Chrome en mode app)
- Ferme automatiquement le terminal quand le GUI est fermé

## Utilisation du GUI

Le GUI s'ouvre dans Edge ou Chrome en mode application (sans barre de navigation).

### Mode Local

Gestion Docker Compose depuis votre poste Windows :

- Aucun serveur SSH requis : les actions locales sont utilisables meme sans connexion distante.
- Prerequis : Docker Desktop doit etre installe et demarre (moteur Docker actif).
- Sur Installer/Mettre a jour, la GUI verifie Docker et supprime automatiquement les conteneurs conflictuels (`fabhome`, `fabtrack`, `pretgo`, `fabboard`) avant relance.

1. **Audit** — vérifie l'état des services locaux
2. **Installer** — `docker compose up -d --build`
3. **Mettre à jour** — `git pull --ff-only` puis rebuild (`docker compose up -d --build`) ; le jeton PretGo/FabBoard manquant est généré automatiquement
4. **Relancer la suite** — relance rapide sans pull Git ni rebuild (`docker compose restart`)
5. **Status** — état en cours de chaque conteneur
6. **Logs** — logs de toutes les apps ou d'une app spécifique

### Durcissement des conteneurs

- Les cinq images créent un utilisateur système `app` et démarrent le serveur avec `gosu` :
  le processus applicatif n'est jamais root, seuls le `chown` des volumes et le passage à
  `app` s'exécutent en root au démarrage.
- Chaque image embarque un `HEALTHCHECK` sur sa page d'accueil ou son endpoint de santé.
- `docker-compose.yml` ajoute `init`, `no-new-privileges`, une limite de 256 processus et
  les limites mémoire déjà présentes. Les journaux restent plafonnés par le pilote `json-file`.
- Limites assumées : `cap_drop: ALL` n'est pas activé car l'entrypoint a besoin de `chown`
  et de `setuid` pour gosu ; `read_only` n'est pas activé car les applications écrivent
  dans leurs volumes et leur répertoire temporaire.

### Serveur SSH

Déploiement et maintenance d'un serveur Ubuntu distant :

**Connexion** : saisir `user@host`, mot de passe (ou clé SSH via Options avancées)

**① Préparation**
1. Upload fichiers — envoie les scripts d'installation sur le serveur
2. Audit serveur — diagnostique Docker, projets, inter-apps
3. Cleanup Docker — snapshot vérifié puis suppression des seuls conteneurs FabSuite nommés
4. Préparer hôte — installe Docker + Compose + Git sur Ubuntu

**② Déploiement**
1. Repair env — corrige/crée `fabsuite-ubuntu.env`
2. Data safety — vérifie les risques avant migration
3. Installer — déploiement complet de la suite
4. Mettre à jour — sync GitHub + rebuild des apps

**③ Monitoring**
- Relancer la suite (sans pull/rebuild), Status, Logs (toutes apps ou app spécifique)

**Sauvegarde & restauration**
- **Sauvegarder** : lance `backup` via le helper (snapshot vérifié, rotation incluse).
  Un verrou serveur refuse une seconde sauvegarde simultanée (timer + GUI) ;
  le bouton **Annuler** ferme le canal de capture, le helper pouvant continuer.
  La ligne « Dernier snapshot valide » affiche l'âge du dernier snapshot et
  passe en rouge au-delà de 7 jours ou en l'absence de snapshot.
- **Restaurer** : choisit un snapshot valide, affiche la date, les volumes et
  la taille décompressée totale, puis refuse une destination non absolue,
  la racine, `..` ou le HOME. La restauration écrit dans un staging vide et
  recontrole l'intégrité SQLite après extraction. Voir
  `docs/RESTAURATION_RUNBOOK.md` pour la bascule et le retour arrière.
- **Vérifier les snapshots** : lance `verify --all` sur le serveur, affiche le
  bilan et la liste des snapshots dégradés (archive altérée, base corrompue,
  manifeste modifié), avec le détail des erreurs dans le journal `[verify]`.
  Sans aucun snapshot, il affiche « Aucun snapshot » et invite à lancer
  d'abord une sauvegarde (code 2, sans marqueur de dégradation).
- **Tester la restauration** : lance `drill` sur le dernier snapshot valide
  après confirmation. Le serveur restaure réellement le snapshot dans un
  staging temporaire, contrôle chaque base SQLite restaurée, puis supprime le
  staging : les données en service ne sont ni lues, ni remplacées, ni
  modifiées. Le bouton affiche **Test en cours…** pendant l'exécution (les
  autres actions restent verrouillées), puis le résultat en clair : snapshot
  testé et sa date, applications/rôles restaurés, bases vérifiées, durée, et
  **Statut : OK** ou **ÉCHEC** avec la cause lisible. Sans snapshot valide, le
  message invite à lancer d'abord **Sauvegarder** et rappelle le dossier des
  sauvegardes.
- **Mettre de côté les snapshots invalides** : affiche d'abord l'inventaire
  (nom, date, raison courte, taille), puis déplace les snapshots invalides
  dans `<racine>/invalides/<nom>` après confirmation. Aucun fichier n'est
  supprimé et un snapshot valide est toujours refusé. `verify --all` et
  `report` ignorent ce sous-dossier : si les seuls invalides sont mis de côté,
  la vérification redevient saine et le marqueur `verify-degrade` tombe au
  prochain `verify --all` réussi (y compris « Vérifier maintenant »).
- **Timers vérification / sauvegarde** : **État vérification** / **État
  sauvegarde** relisent la prochaine exécution, le dernier résultat et le
  marqueur. **Installer timer vérification** / **Installer timer sauvegarde**
  installent ou actualisent l'unité et l'activent (sudo requis) ;
  **Désactiver timer vérification** / **Désactiver timer sauvegarde** demandent
  confirmation puis exécutent `disable-*-timer` (unités conservées). Un échec
  sudo ou `systemctl` est affiché avec le détail du helper. L'état désactivé
  affiche « timer désactivé » et le bouton devient **Réactiver** ; un timer
  relancé à la main affiche « timer actif (désactivé au démarrage) ». Voir
  « Timers planifiés » pour le détail des états.
- **État notifications** : lit `notify-status` du helper et affiche les
  destinations configurées (`webhook configuré/absent`, `mail configuré/absent`),
  puis, pour `backup` et `verify`, si le fichier `notify-<service>.state` existe
  avec la date de la dernière alerte envoyée (anti-rebond). L'absence de cible
  configurée est signalée en orange ; l'état est relu à la connexion et après
  un backup, un verify ou un acquittement lancés depuis le GUI, pour ne pas
  afficher un anti-rebond périmé. Un backup réussi appelle `notify-reset
  --notify-service backup`, un `verify --all` sain appelle `notify-reset
  --notify-service verify` : la prochaine panne planifiée est donc de nouveau
  notifiée, sans dupliquer la logique du helper.
- **Acquitter les alertes** : après confirmation, supprime les marqueurs via
  le helper, mais seulement si les conditions sont réunies : `verify-degrade`
  exige un `verify --all` sain, `backup-failed` exige un snapshot valide plus
  récent que l'échec. Fichiers ordinaires uniquement (liens symboliques
  refusés), puis rafraîchissement des deux lignes d'état. Si un marqueur
  reste, le message principal nomme la cause (vérification non saine et
  nombre d'invalides, ou aucun backup depuis l'échec) et le bouton qui la
  résout (`Mettre de côté les snapshots invalides` + `Vérifier les snapshots`,
  ou `Sauvegarder`).
- **Restaurer un snapshot** : liste les snapshots valides du serveur, puis lance
  `restore` sur celui choisi. Le modal liste aussi les volumes du snapshot
  (`Fabtrack/data`, `FabHome/icons`…) : sans sélection, tout est restauré ;
  sinon seuls les volumes choisis sont transmis au helper via `--source`.
  Sans destination saisie, le helper utilise son staging par défaut
  (`FABSUITE_RESTORE_DIR` ou `~/restore-fabsuite/<snapshot>`). Une destination
  explicite doit être un dossier vide ; rien n'est écrasé en place.
  Si le serveur a un ancien `suite_backup.py` sans les commandes `list` ou
  `volumes`, le modal l'indique clairement et invite à lancer `update` avant de
  réessayer.
- **Pendant une action** (sauvegarde, restauration, vérification) : les boutons
  d'action sont verrouillés, et **Connecter** / **Déconnecter** sont refusés
  avec « Action en cours » pour ne jamais couper le worker. **⚡ Débloquer**
  (barre du terminal) libère l'interface si elle semble figée, mais
  n'interrompt jamais l'action : Connecter, Déconnecter et le lancement d'une
  seconde action restent bloqués jusqu'à la fin du worker. Fermer la fenêtre
  ou recharger la page pendant l'action demande confirmation, car cela
  interromprait le worker.

**Compte admin PretGo — maintenance serveur**
- La carte **Maintenance serveur — compte admin PretGo**, placée entre
  **Sauvegarde & restauration** et **Maintenance dossiers**, propose
  **Réinitialiser le mot de passe admin PretGo**. Elle exécute en SSH la même
  commande que le CLI de secours (`reset-password`), sans dupliquer la logique
  du helper.
- La confirmation n'est pas un simple clic : il faut saisir exactement
  `PretGo`. Le mode **générer un mot de passe temporaire** est proposé par
  défaut ; le mode **saisir un nouveau mot de passe** exige 6 caractères et une
  confirmation identique.
- Le mot de passe saisi est transmis par l'entrée standard SSH
  (`--password-stdin`), jamais dans la commande, l'URL ou l'historique. La
  sortie du helper est capturée sans être recopiée dans le terminal ni dans les
  journaux du GUI.
- Un mot de passe temporaire est affiché **une seule fois** dans la fenêtre de
  résultat, avec un bouton **Copier** et un avertissement. La fenêtre ne peut
  pas être fermée par un clic extérieur ; à sa fermeture, la valeur est effacée
  du DOM et n'est jamais réaffichée après un rechargement.
- Le résultat indique le succès ou l'échec, la version du compte et la
  sauvegarde `admin_auth.json.bak-*` créée. Si PretGo n'est pas installé ou si
  `admin_auth.json` est absent, rien n'est modifié et le message invite à
  restaurer une sauvegarde.
- L'action est refusée en mode Local, sans session SSH active, ou sans la
  confirmation `PretGo`. La réinitialisation révoque les sessions admin déjà
  ouvertes : reconnectez-vous avec le nouveau mot de passe.
- **Repli** : si le GUI lui-même est inaccessible, la commande SSH de secours
  reste la solution de dernier recours (voir « Mot de passe administrateur
  oublié » ci-dessous).

**Maintenance dossiers** : scan, inspection, correction permissions, archivage, suppression

## Méthodes alternatives (avancées)

### Démarrage rapide local (dev)

```bash
cp .env.example .env
# FabInventory refuse de démarrer sans clé non vide : écrite dans .env (créée une fois).
python3 scripts/ensure_secret_key.py .env
# Jeton partagé PretGo/FabBoard : généré une seule fois, jamais à saisir.
python3 scripts/ensure_pretgo_token.py .env
docker compose up -d --build
```

Sous Windows, remplacez `python3` par `python` (ou `py -3`) : l'alias
`python3` n'est pas toujours installé.

Le script `scripts/ensure_secret_key.py` écrit `FLASK_SECRET_KEY` dans `.env`
s'il est absent ou vide, puis conserve la valeur existante. Le compose, le
lanceur et le GUI local lisent ainsi la clé sans dépendre d'une variable
exportée dans le shell courant. Le script `scripts/ensure_pretgo_token.py` crée
de la même façon le jeton `PRETGO_API_TOKEN`, commun à PretGo et FabBoard, s'il
est absent ou vide dans `.env` ; une valeur modifiée volontairement est
respectée au redémarrage suivant et n'est jamais régénérée.

Pour tester la branche `beta` en local, clonez cette branche (`git clone --branch beta <dépôt>`) avant ces étapes. Le compose racine garde les ports locaux ci-dessous ; l'installation serveur bêta utilise les ports +100 (voir `docs/CANAL_BETA.md`).

Accès local :
- FabHome : `http://localhost:3001`
- Fabtrack : `http://localhost:5555`
- PretGo : `http://localhost:5000`
- FabBoard : `http://localhost:5580`
- FabInventory : `http://localhost:5590`

### Démarrage direct en Python (sans Docker)

Ce chemin sert au développement ou au diagnostic, sans Docker. Créez un environnement virtuel et installez les dépendances des cinq applications (voir « Smoke test des cinq applications » ci-dessous) :

```bash
python3 -m venv .venv
.venv/bin/pip install -r Fabtrack/requirements.txt -r FabBoard/requirements.txt \
  -r PretGo/requirements.txt -r FabHome/requirements.txt -r FabInventory/FabInventory/requirements.txt
```

Activez l'environnement (`.venv/bin/activate` sous Linux/macOS, `.venv\Scripts\activate` sous Windows), puis lancez chaque application dans son propre terminal. Les applications ne lisent pas `.env` automatiquement : chargez-le dans le shell avant de lancer les commandes (`set -a; . ./.env; set +a` sous Linux/macOS ; sous PowerShell, définissez les variables avec `$env:FLASK_SECRET_KEY = "..."`).

| Application | Commande depuis la racine | Port local | Variables utiles | Données locales |
|---|---|---|---|---|
| FabHome | `cd FabHome && python app.py` | 3000 (`PORT`, `FABHOME_APP_PORT` prioritaire) | `FABHOME_DATA`, `FABHOME_DB`, `FABHOME_SECRET` (sinon clé persistée dans `secret_key.txt`) | `FabHome/data/` |
| Fabtrack | `cd Fabtrack && python app.py` | 5555 fixe | `FLASK_SECRET_KEY`, `FABHOME_URL`, `PRETGO_API_TOKEN` | `Fabtrack/data/` et `Fabtrack/static/uploads/` |
| PretGo | `cd PretGo && python app.py` | 5000 fixe | `FLASK_SECRET_KEY`, `FABHOME_URL`, `PRETGO_API_TOKEN` | `PretGo/data/` et `PretGo/static/uploads/materiel/` |
| FabBoard | `cd FabBoard && python app.py` | 5580 (`FABBOARD_PORT` ; `PORT` ignoré) | `FABTRACK_URL`, `PRETGO_URL`, `PRETGO_API_TOKEN` | `FabBoard/data/` |
| FabInventory | `cd FabInventory/FabInventory && DB_PATH=./data/fabinventory.db UPLOAD_FOLDER=./data/uploads SECRET_KEY="$FLASK_SECRET_KEY" PORT=5590 python app.py` | 5590 (`PORT`) | `SECRET_KEY` (forte, 32 caractères minimum), `ADMIN_PASSWORD` optionnel | chemins fixés par `DB_PATH` et `UPLOAD_FOLDER` |

Précisions :
- `DB_PATH` et `UPLOAD_FOLDER` ne sont lues que par FabInventory. Sans elles, FabInventory vise `/data/fabinventory.db` et `/data/uploads`, chemins du conteneur, et échoue en local.
- FabInventory lit `SECRET_KEY` (pas `FLASK_SECRET_KEY` directement) : en local, recopiez la valeur de `.env`, par exemple `export SECRET_KEY="$FLASK_SECRET_KEY"` sous Linux/macOS, ou définissez `$env:SECRET_KEY` sous PowerShell.
- Fabtrack et PretGo gardent leurs ports fixes 5555 et 5000 ; les variables `FABTRACK_PORT` et `PRETGO_PORT` de `.env` ne servent qu'à Docker Compose. FabHome écoute sur 3000 en direct et sur 3001 via Docker.
- Pour que les applications se joignent en direct, remplacez les adresses de service Docker de `.env` par les adresses locales : `FABHOME_URL=http://127.0.0.1:3000`, `FABTRACK_URL=http://127.0.0.1:5555`, `PRETGO_URL=http://127.0.0.1:5000`.
- Les données de Fabtrack, PretGo et FabBoard restent dans leur dossier `data/` local ; aucun `DB_PATH` n'est lu par ces trois applications.

### Installation serveur Ubuntu manuelle

Guide complet : `INSTALL_UBUNTU.md`

```bash
scp fabsuite-ubuntu.sh fabsuite-ubuntu.env.example INSTALL_UBUNTU.md user@SERVER_IP:~/fabsuite-installer/
ssh user@SERVER_IP
cd ~/fabsuite-installer
chmod +x fabsuite-ubuntu.sh
./fabsuite-ubuntu.sh prepare-host
cp fabsuite-ubuntu.env.example fabsuite-ubuntu.env
nano fabsuite-ubuntu.env
# PRETGO_API_TOKEN est généré automatiquement au premier install/update
# s'il est absent ou vide. Laisser la ligne vide dans le fichier d'exemple.
./fabsuite-ubuntu.sh install
```

### Lancement manuel du GUI depuis un clone local

```bash
pip install eel paramiko
python fabsuite_ssh_gui.py
```

### Flux de branches : `beta` avant `main`

`main` est la version stable. `beta` est la branche d'integration ou l'on
teste avant de livrer.

```
chantier -> PR vers beta -> la beta installe beta -> Steven valide
         -> PR beta -> main -> tag et release sur main
```

- Une PR de travail vise `beta`, jamais `main`.
- Le canal beta installe la branche `beta` (ports +100, donnees separees).
- Apres validation, `beta` remonte dans `main` par une PR `beta -> main`.
- Les versions, tags et releases se posent uniquement sur `main`.
- **Avant un chantier**, remettre `beta` sur le `main` a jour (avance rapide).
  Une beta en retard ou divergente est refusee : le GUI donne la cause et
  l'action « mettre beta a jour », sans rien installer.

| | Stable (`main`) | Beta (`beta`) |
|---|---|---|
| Dossier | `$HOME/fablab-suite` | `$HOME/fablab-suite-beta` |
| Installation | `./fabsuite-ubuntu.sh install` (dossier stable) | `./fabsuite_beta.sh install` (dossier beta) ou bouton GUI |
| Mise a jour | `./fabsuite-ubuntu.sh update` (dossier stable) | `./fabsuite_beta.sh prepare` puis `install`, ou bouton GUI |
| Sauvegarde | `./fabsuite-ubuntu.sh backup` | `./fabsuite_beta.sh backup` |

Les deux canaux cohabitent sur la meme machine : conteneurs `fabhome` d'un
cote, `fabhome-beta` de l'autre. `fabsuite-ubuntu.sh` refuse un environnement
beta, et `fabsuite_beta.sh` refuse un environnement stable : aucun des deux ne
deploie avec les reglages de l'autre canal.

Les deux canaux occupent des plages de sous-réseaux différents dans
`10.83.0.0/16` ; le tableau est dans `docs/CANAL_BETA.md`.

Detail, tableau des ports et procedures de test : `docs/CANAL_BETA.md`.

### Interface du GUI — v2.68 (2026-12-21)

Le mode simple commence par le choix de la version, STABLE ou BÊTA (cartes
installée/active, version des cinq apps, commit et date). Le choix par défaut
est la version active et un rappel permanent indique la cible des réglages.
Chaque version garde son propre environnement : la stable écrit dans
`~/fabsuite-installer/fabsuite-ubuntu.env`, la bêta dans
`~/fablab-suite-beta/.env`. Le domaine se saisit directement dans le mode
simple (prérempli, validé, aperçu des cinq adresses ; `beta.mawheart.fr`
donnera `fabhome.beta.mawheart.fr`, etc.), et le bouton unique applique les
réglages à la version choisie uniquement. Le branchement Keycloak de la bêta
appelle `fabsuite_keycloak.py --base ~/fablab-suite/keycloak --env-file
~/fablab-suite-beta/.env app-env` : les secrets vont dans le `.env` bêta et
les URL bêta s'ajoutent aux clients sans retirer celles de la stable.

Nouvelle bascule non destructive stable ↔ bêta (`fabsuite_bascule.py`) :
sauvegardes automatiques des deux versions, arrêt, copie SQLite (`.backup`,
WAL géré) et des uploads/icônes dans les deux sens, réécriture des tuiles
FabHome, démarrage de la cible puis contrôles (5 apps, manifeste, intégrité,
compteurs de tables, marqueur `~/fabsuite-active-channel`). Un numéro de schéma
plus récent n'est pas un refus : si la source est plus récente que le code
cible, la structure copiée est comparée à celle que la cible savait lire et
écrire (tables/colonnes connues, types, colonnes obligatoires) ; une colonne
ou une table en plus est ignorée. Seule une vraie incompatibilité (colonne
renommée ou supprimée, type changé, champ obligatoire ajouté sans défaut,
table découpée) déclenche le rollback automatique avec un message nommant
l'app et la raison : arrêt cible, restauration de ses données d'avant,
relance de la source. DNS et NPM restent manuels. Pour un premier essai en
local, le mode simple garde le champ domaine et l'aperçu `beta.mawheart.fr` /
`*.beta.mawheart.fr` quand « Nom de domaine » est choisi, mais le parcours
« local » ou « local (ce serveur seulement) », avec SSO ou compte local,
n'exige aucun DNS ni NPM et efface tout ancien domaine de l'environnement de
la version choisie. Le mode avancé simplifié
retire les boutons d'installation/retour bêta et la saisie domaine/SSO de la
modale (résumé en lecture + lien vers le mode simple), en gardant les boutons
de réparation. Schéma du cache lanceur 63 → 64 (`fabsuite_bascule.py`),
helper inchangé (v50), applications inchangées.

### Interface du GUI — v2.67 (2026-12-21)

Keycloak s'annonce sur son URL publique dès qu'un domaine est réglé dans le
lanceur : le compose transmet `KC_HOSTNAME=https://keycloak.<domaine>`,
`KC_HOSTNAME_ADMIN=http://<hôte_local>:<port>` et `KC_PROXY_HEADERS=xforwarded`.
La découverte OIDC et les jetons annoncent l'URL HTTPS publique ; la console
reste accessible en local. Le champ d'émetteur est prérempli avec l'émetteur
public, la note de la carte affiche l'adresse publique et la console locale, et
« Réparer » détecte un ancien compose ou conteneur. Les URL de retour publiques
`https://<app>.<domaine>/oidc/callback` et les origines publiques de
déconnexion sont ajoutées aux cinq clients sans retirer les URL locales. Le
schéma du cache reste 63, le helper reste v50. Aucune des cinq applications ne
change.

### Interface du GUI — v2.66 (2026-12-21)

La refonte validée de la PR #462 (`docs/REFONTE_GUI_SSO.md`) est en place dans
le vrai lanceur. Le mode avancé garde sept vues, dans l'ordre **Santé,
Installation, Connexion, Sauvegardes, Alertes, Entretien, Journal** : Santé
redevient une vue de synthèse et renvoie vers la vue dédiée au lieu de
dupliquer ses boutons ; le canal bêta est fusionné dans Installation (onglet
**Bêta**) avec un seul bouton « Installer ou mettre à jour la bêta », dont
l'aide cite la branche `beta` ; les cartes Phase 1/2 sont remplacées par la
frise d'installation. Une seule action par chose : Domaine public dans
Installation, acquittement des alertes dans Alertes, sauvegarde et restauration
de la connexion dans Sauvegardes, comptes et postes dans Connexion, entretien,
espace et dossiers dans Entretien, terminal complet dans Journal. Les 36
actions de la matrice sont conservées.

En mode simple, trois étapes sans jargon : « Un compte pour tout le monde
(recommandé) » est coché par défaut et le choix n'est plus grisé. Le
récapitulatif affiche trois lignes (Service de connexion, Applications
branchées, Premier compte). Le bouton unique (« Installer et préparer la
connexion », ou « Mettre à jour et préparer la connexion » / « Préparer la
connexion ») enchaîne l'installation ou la mise à jour de la suite si besoin,
l'installation et le démarrage de Keycloak, le branchement des cinq
applications, puis la création du premier compte ou la réutilisation du compte
admin partagé ; le mot de passe créé n'est affiché qu'une fois et jamais
journalisé. En cas d'échec, un message en français simple dit ce qui a bloqué
et quoi faire, et le compte admin local reste disponible comme issue de
secours. Le backend expose `simple_plan()` enrichi (`keycloak_ready`,
`apps_connected`, `first_account_ready`) et `_simple_preparer_connexion()`.

L'interface passe en v2.66 (21/12/2026) ; le schéma du cache reste 63, le
helper reste v50. Aucune des cinq applications ne change. Les contrôles
`unittest (racine)` du commit `c206601` sont corrigés côté tests (schéma 63,
branche `beta` du lanceur, stubs Docker et contrôle de démarrage) et un test
dédié `tests/test_refonte_gui_sso.py` couvre les sept vues et la matrice des
actions.

### Interface du GUI — v2.62 (2026-12-20)

La carte Keycloak distingue clairement les deux comptes. « Console
d'administration Keycloak : kcadmin » avec l'adresse de la console d'un côté,
« Compte partagé des applications : admin » de l'autre. Le mot de passe de la
console (`kcadmin`, realm `master`), conservé dans `keycloak/config.json` sur le
serveur, s'affiche et se copie depuis la carte, sans terminal et sans jamais
passer par le journal. Le bouton « Réinitialiser le mot de passe de la console »
en génère un nouveau via l'API Admin et l'affiche une seule fois, sans changer
le realm `fabsuite`, les cinq clients ni le compte partagé `admin`. Le helper
passe en v46 avec les actions `keycloak-console-password` et
`keycloak-console-reset-password`. Sur `servlefchr`, la connexion au realm
`master` avec `kcadmin` et `console_admin.password` a été confirmée en lecture
seule ; `admin` y est refusé, comme attendu. L'interface passe en v2.62
(20/12/2026) ; le schéma du cache reste 62. Aucune des cinq applications ne
change.

### Interface du GUI — v2.61 (2026-12-20)

La console Keycloak s'ouvre désormais sur l'adresse locale affichée par la carte
(`http://<hôte>:<port>`), avec ou sans domaine réglé. Keycloak ne reçoit plus
de `KC_HOSTNAME` global quand `FABSUITE_DOMAINE` est réglé : la console et la
connexion admin restent sur l'adresse demandée, sans dépendre d'un DNS ou d'un
reverse proxy public. Le realm `fabsuite` reçoit son `frontendUrl` public
(`https://keycloak.<domaine>`) par l'API Admin : l'émetteur OIDC et les URL de
retour HTTPS restent les mêmes pour les applications qui seront branchées plus
tard. La carte explique clairement le cas « domaine réglé » et le bouton
« Réparer » réapplique la configuration (compose et realm) sur une installation
existante. L'interface passe en v2.61 (20/12/2026) ; le schéma du cache reste
62. Aucune des cinq applications ne change.

### Interface du GUI — v2.60 (2026-12-20)

Le raccourci Bureau ne s'arrête plus sur une erreur de lecture au démarrage.
Le script `run_fabsuite_ssh.ps1` était enregistré avec un BOM UTF-8 sur `beta`
alors que le lanceur du raccourci lit le script brut puis le transmet à
`[scriptblock]::Create` : le BOM cassait le bloc `param`, PowerShell affichait
une erreur rouge et la fenêtre se fermait avant d'avoir pu la lire. Le BOM est
retiré et le script reste en ASCII pur (le libellé `bêta` est construit par
code), comme sur `main`. Les erreurs du lanceur passent désormais par un
gestionnaire commun : message `[ERREUR] ...` en rouge, puis attente « Appuie
sur Entrée pour fermer » dans la fenêtre du raccourci ; les sorties redirigées
(tests, automatisation) ne sont jamais bloquées. Un code retour non nul de
Python au lancement du GUI passe aussi par ce message lisible. Le téléchargement du fichier
placé dans un sous-dossier du cache (`keycloak/docker-compose.keycloak.yml`) est
couvert par un test sous PowerShell réel, ainsi que l'appel exact du raccourci
via `[scriptblock]::Create` et le message clair si ce fichier est absent.
L'interface passe en v2.60 (20/12/2026) ; le schéma du cache reste 62. Aucune
des cinq applications ne change.

### Interface du GUI — v2.59 (2026-12-20)

Keycloak s'installe désormais depuis son propre fichier compose,
`keycloak/docker-compose.keycloak.yml`, livré dans le cache du lanceur (schéma
62) et copié sur le serveur par le GUI avec `fabsuite_keycloak.py`. Le module
Keycloak n'utilise plus le `docker-compose.yml` de la suite : la carte
« Connexion (Keycloak) » fonctionne donc sur un serveur stable comme sur un
serveur bêta, même quand le compose de la suite ne contient pas encore les
services `keycloak` et `keycloak-db`. Avant chaque démarrage, le module vérifie
que son compose déclare bien ces deux services ; s'il manque ou s'il est
incomplet, il le repose lui-même et l'explique dans le message du GUI. Une
erreur Docker de type « no such service » est traduite en phrase claire. Le
réseau `fabsuite`, les volumes nommés `keycloak_db` et `keycloak_data` et les
noms `fabsuite-keycloak-db` et `fabsuite-keycloak` restent compatibles avec une
installation bêta existante. Le projet compose dédié `fabsuite-keycloak` et
l'absence de `--remove-orphans` garantissent que les conteneurs des cinq
applications ne sont jamais visés. D'anciens conteneurs Keycloak d'un autre
projet sont repris : le module lit leurs volumes réels (par exemple
`fablab-suite-beta_keycloak_db`), les inscrit dans `keycloak/.env` et recrée
les conteneurs sur ces volumes sans toucher aux données. Le helper préfère le module
envoyé par le GUI dans son dossier. L'installation reste complète depuis le
GUI, avec le mot de passe `admin` affiché une seule fois ; état, réparation,
sauvegarde, restauration, mise à jour et bascule vers un Keycloak existant
continuent de marcher. Les cinq applications ne changent pas.

### Interface du GUI — v2.58 (2026-12-20)

Le raccourci du Bureau suit le canal installé sur le serveur : la bêta quand
elle est installée, le stable sinon. Le GUI lit le `.lnk`, compare son canal et
son dossier au canal attendu et signale tout écart (ancien script local, autre
dossier, branche `main` alors que la bêta est installée) avec le bouton
« Réparer le raccourci ». La création écrit l'URL
`.../beta/run_fabsuite_ssh.ps1` avec `-Branch beta` pour la bêta et
`.../main/run_fabsuite_ssh.ps1` pour le stable.

`run_fabsuite_ssh.ps1` garde dans le manifeste du cache le canal, la version et
l'empreinte SHA-256 de `web/index.html` (schéma 61). À chaque lancement du
raccourci (`-Update`), il compare version et empreinte au bon canal et
rafraîchit le cache seulement si elles diffèrent ; un même numéro sur `main` et
`beta` ne masque plus l'autre canal. L'interface affichée porte le canal
(`Interface 2.58 utilisée · bêta`) et le lanceur transmet
`FABSUITE_LAUNCH_CHANNEL`.

Au démarrage, le GUI vérifie le raccourci du Bureau, le cache local et le helper
du serveur par rapport au canal installé. En mode simple comme en mode avancé,
un bandeau dit ce qui ne correspond pas et propose « Réparer le raccourci »,
« Réparer le cache » ou « Mettre à jour le helper », sans terminal. Sans serveur
ni réseau, la vérification reste locale et le GUI démarre normalement.

### Interface du GUI — v2.24 (2026-12-11)

« Installer la bêta » fixe lui-même le sous-réseau du canal bêta quand il
lance `docker compose` : 10.83.21.0/24 à 10.83.25.0/24. Une branche bêta
ancienne, sans section `networks` dans ses surcouches, ne peut donc plus
reprendre la plage du stable. FabHome démarre au lieu d'échouer sur « Pool
overlaps ». Le fragment de compose est écrit hors du dossier bêta : aucune mise
à jour n'est bloquée.

### Interface du GUI — v2.23 (2026-12-11)

La fenetre de configuration du centre de controle pose les deux questions de
l'installation, sur deux lignes separees. **Connexion** est une liste
deroulante : « Compte local » ou « SSO (OIDC) » ; la connexion reste lue dans
`FABSUITE_OIDC_ENABLED`, sans nouvelle cle. **Exposition** est une bande de
trois boutons, un seul actif : « Reseau local (HTTP) », « HTTPS local
(certificat maison) » et « Nom de domaine ».

Le mode choisi decide des champs visibles : les champs OIDC n'apparaissent
qu'avec le SSO, le champ « Domaine public des applications » et l'apercu des
cinq adresses qu'avec « Nom de domaine ». Masquer ne supprime rien : les
valeurs saisies restent dans la fenetre et reviennent intactes au retour sur
l'autre mode. Le bouton **Domaine public** de l'onglet Sante ouvre la meme
fenetre sur le mode « Nom de domaine », curseur dans le champ.

Le mode est enregistre dans `FABSUITE_EXPOSITION` (`local`, `https-local`,
`domaine`) et n'est ecrit que si l'operateur clique un mode. Une installation
qui n'a pas la cle reste lisible : domaine renseigne = mode domaine, sinon
local.

Le cache du lanceur passe en schema 25 : le GUI change est rettelecharge par
`run_fabsuite_ssh.ps1 -Update`.

### Interface du GUI — v2.22 (2026-12-11)

Le journal du GUI ne parle plus a `/var/run/docker.sock`. Chaque lecture
Docker distante (conteneurs, occupation, journaux, relance, nettoyage) vise le
moteur qui sert la suite : `DOCKER_HOST` est ecrit une fois dans
`fabsuite-ubuntu.env` par le helper, et les commandes du GUI l'exportent avant
l'appel. Quand tout va bien, une commande n'ecrit rien.

L'onglet Sante gagne un bouton **Domaine public**, a cote de **Verifier** : il
ouvre la fenetre de configuration sur le champ « Domaine public des
applications » et place le curseur dedans.

### Interface du GUI — v2.21 (2026-12-11)

Le GUI tient dans une seule fenetre : un menu lateral fixe de 248 px (etat du
serveur puis sept vues — Sante, Installation, Sauvegardes, Alertes, Nettoyage,
Canal beta, Journal) et une barre haute de 56 px avec le titre de la vue et la
pastille d'etat globale. Le contenu ne defile que dans la vue courante. Sous
900 px, le menu se replie en bouton hamburger. Chaque bloc existant garde son
comportement ; seule sa place change.

Dans l'onglet Installation, une frise numerote la procedure du serveur :
envoi des fichiers, audit, nettoyage Docker, preparation de l'hote,
reparation de l'environnement, securite des donnees, puis installation ou
mise a jour. Chaque etape lance la meme action que le bouton d'origine,
affiche une phrase courte et une infobulle ouverte au survol et au clavier.
La preparation est commune au stable et a la beta. L'installation et la mise
a jour portent sur le stable ; pour la beta, garder la preparation puis
utiliser les boutons de la vue Canal beta.

L'aperçu du champ « Domaine public des applications » montre les cinq adresses
publiques, `fabhome` en tête.

Le cache du lanceur passe en schema 23 : les fichiers beta et le GUI changes
sont rettelecharges par `run_fabsuite_ssh.ps1 -Update`.

## Notes de version (popup « Nouveautés »)

Chaque application affiche une popup des dernières évolutions, pilotée par `static/release-notes.json`
(FabHome, Fabtrack, PretGo, FabBoard, FabInventory). Le fichier contient un tableau `history`, version la
plus récente en tête :

```json
{
  "history": [
    {
      "version": "2.7.0",
      "date": "2026-11-14",
      "title": "Garde-fou contre les doubles saisies",
      "notes": ["Une saisie identique a moins de deux minutes est signalee."]
    }
  ],
  "_source": "manuel"
}
```

La popup s'affiche une fois par signature d'historique (clé `localStorage` propre à chaque application,
par exemple `fabtrack:last_seen_release`) et reste consultable via le lien « Nouveautés » du pied de page.
Une entrée peut porter une clé `url` vers sa release GitHub (`releases/tag/<app>-vX.Y.Z`) ; la popup
n'affiche « Voir la release » que si ce champ existe. Le générateur le renseigne pour la version
publiée et pour celles qui ont un tag local, et `--sync-release-links` resynchronise un historique
existant, de sorte qu'aucune version sans tag ne produise de lien mort.
Les notes sont injectées en HTML : le gras `<strong>` est utilisé dans PretGo. Le générateur conserve
30 entrées par défaut (`--max-entries 30`). Pour garder tout l'historique, passer `--max-entries 0`
(c'est ce que fait la synchronisation des liens dans `auto-release.yml`) : sans cette option, une
régénération après la 30e version efface les notes les plus anciennes.

### Convention de tags

Les tags sont **préfixés par l'application**, car le dépôt héberge plusieurs logiciels qui numérotent
leurs versions indépendamment (`v1.7.1` de FabHome et `v1.10.1` de PretGo ne doivent pas se confondre) :

| Application | Préfixe | Exemple |
|---|---|---|
| Fabtrack | `fabtrack-v` | `fabtrack-v2.7.0` |
| FabBoard | `fabboard-v` | `fabboard-v3.5.2` |
| PretGo | `pretgo-v` | `pretgo-v1.10.1` |
| FabHome | `fabhome-v` | `fabhome-v1.7.1` |
| FabInventory | `fabinventory-v` | `fabinventory-v2.1.0` |

Les tags sont annotés et posés sur le commit de la release. Le générateur s'en sert pour savoir depuis
quel point lire l'historique.

### Versions intermédiaires et tags rétroactifs

Seules les versions effectivement publiées reçoivent un tag `<app>-vX.Y.Z` et une release GitHub. Les
versions intermédiaires d'un même lot restent dans `history` pour la traçabilité, mais ne sont pas
taguées après coup : le tag est posé sur la version courante (`APP_VERSION`), qui regroupe leurs
évolutions. Exemple : FabBoard 3.8.3 à 3.8.11, livrées ensemble sous `fabboard-v3.8.12` ; aucune de
ces versions intermédiaires n'a de tag ni de release. Une entrée sans tag ne porte pas de clé `url`,
et la popup n'affiche donc pas de lien de release.

Cette règle vaut pour Fabtrack, FabBoard, PretGo, FabHome et FabInventory.

### Publier une version

1. Mettre à jour la constante `APP_VERSION` de l'application (manifest FabSuite, bannière de démarrage
   et pieds de page en dérivent ; `tests/test_release_versions.py` compare cette valeur aux notes).
2. Générer l'entrée de notes (toujours en `--dry-run` d'abord) :

```bash
python release_notes_gen.py --app ./Fabtrack --version 2.7.0 --title "Garde-fou contre les doubles saisies" --dry-run
python release_notes_gen.py --app ./Fabtrack --version 2.7.0 --title "Garde-fou contre les doubles saisies"
```

Le générateur renseigne aussi la clé `url` de l'entrée (lien vers la release GitHub) ; pour un
historique déjà écrit, `python release_notes_gen.py --app ./Fabtrack --sync-release-links` la
recalcule à partir des tags locaux, sans toucher aux notes.

Chaque README d'application possède une section changelog encadrée par `<!-- changelog:start -->` et
`<!-- changelog:end -->`. `python3 changelog_gen.py --app ./<app>` la synchronise avec les notes : les
blocs déjà écrits sont conservés, les versions présentes dans les notes mais absentes du README sont
ajoutées automatiquement. Après une correction des notes, `--refresh` réécrit les blocs générés ; ceux
rédigés à la main et marqués `<!-- manuel -->` restent intacts.

Sans `--since`, le générateur repart du dernier tag `<app>-v*` et ne garde que les commits touchant le
dossier de l'application. S'il n'existe aucun tag, il lit les 50 derniers commits et écarte les notes
déjà publiées. Une entrée de même numéro de version est remplacée, les autres sont conservées.
`--override "Note A" "Note B"` permet d'écrire les notes à la main.

3. Poser le tag et publier :

```bash
python3 release_publish.py --app ./Fabtrack --check   # version, tête des notes et liens
python3 release_publish.py --app ./Fabtrack           # pose le tag fabtrack-vX.Y.Z
python3 release_publish.py --app ./Fabtrack --push    # pousse la branche et le tag
```

Le push des tags peut aussi être laissé à GitHub : `.github/workflows/auto-release.yml` crée à
chaque push sur `main` les tags et releases manquants, avec le `GITHUB_TOKEN` du workflow (aucun
secret obligatoire). Une application dont les notes sont en attente est ignorée, et les liens `url`
des notes sont complétés automatiquement après publication dans une PR.

Pour que cette PR se fusionne sans intervention, créer un jeton d'accès personnel (fine-grained :
`Contents` et `Pull requests` en écriture, `Metadata` en lecture) et l'enregistrer dans le secret de
dépôt `AUTO_RELEASE_TOKEN` (Settings > Secrets and variables > Actions). Auto release l'utilise
alors pour le checkout et la PR : les workflows `pull_request` se déclenchent et
`gh pr merge --auto --merge` arme la fusion dès que les trois checks requis sont verts. Le réglage `Allow auto-merge`
(Settings > General) doit être activé. Sans ce secret, le `GITHUB_TOKEN` reste utilisé et la PR
doit être relancée par un humain : les checks lancés par `workflow_dispatch` ne satisfont pas la
protection de `main`.

`release_publish.py` refuse un tag déjà posé sur une version qui a encore des notes en attente :
incrémenter `APP_VERSION` plutôt que déplacer un tag. Le mode
`--tag <app>-vX.Y.Z --output release-body.md` produit le corps Markdown de la GitHub Release
(utilisé par le workflow de publication).

Le push du tag publie automatiquement une GitHub Release titrée d'après l'entrée de notes
correspondante (`.github/workflows/github-release.yml`, corps préparé par `release_publish.py`) :
un tag sans entrée de notes fait échouer ce workflow plutôt que de créer une release vide.

4. Contrôler la cohérence version / notes et qu'il ne reste rien en attente :

```bash
python3 -m unittest discover -s tests          # manifeste == tête des notes == dernier tag
for app in Fabtrack FabBoard PretGo FabHome FabInventory/FabInventory; do
  python3 changelog_gen.py --app "./$app" --check      # changelog README complet
done
for app in Fabtrack FabBoard PretGo FabHome FabInventory/FabInventory; do
  python release_notes_gen.py --app "./$app" --check   # code 1 s'il reste une note à publier
done
```

Ces contrôles sont rejoués à chaque push par `.github/workflows/version-consistency.yml` (checkout
complet, sinon les tags seraient absents).

## Compte administrateur et connexion (Keycloak d'abord)

Depuis la décision de Steven du 24 décembre 2026, **toute la FabLab Suite passe par
Keycloak, même à la première connexion**. Le compte local de chaque application n'est
plus qu'un **secours** : il n'est plus créé avec `1234` et ne s'affiche plus en premier.

- **Écran de connexion** (`/admin/login`) :
  - **Keycloak configuré et joignable** : seul le bouton « Se connecter avec FabDesk
    (Keycloak) » est proposé. Le formulaire local n'est pas affiché ; un lien discret
    « Keycloak indisponible ? » (`?secours=1`) permet de l'ouvrir volontairement, et un
    POST local sans ce lien est redirigé vers `/oidc/login`.
  - **Keycloak injoignable** (mode secours) : le formulaire local revient
    automatiquement, avec un bandeau et un badge « Mode secours » qui expliquent la panne.
  - **Keycloak non configuré** (mode local) : badge « Keycloak non configuré » et
    explication claire ; le formulaire de secours local reste utilisable si un compte
    de secours est réglé, sinon la page indique comment le régler (lanceur ou
    `suite_admin.py`).
- **Mot de passe de secours local** : il est celui réglé dans le lanceur (carte compte
  de secours) ou avec `suite_admin.py`, jamais `1234` par défaut. Une base existante
  n'est pas cassée : ses comptes et son historique sont gardés ; un ancien compte dont
  l'empreinte vérifie encore `1234` doit changer son mot de passe à la connexion locale.
  Le drapeau « mot de passe par défaut » n'est plus écrit ni utilisé.
- **`1234` dans Keycloak uniquement** : le compte partagé `admin` du realm `fabsuite`
  démarre avec `1234` **et l'action exigée « Mettre à jour le mot de passe »** quand
  aucun mot de passe n'est fourni. Si `ADMIN_PASSWORD` ou le champ « Mot de passe initial
  du compte partagé admin » du lanceur est renseigné, c'est lui qui sert, sans changement
  imposé à la première connexion ; s'il vaut `1234`, il reste temporaire avec changement
  imposé. Le mot de passe n'est affiché qu'une fois et le compte
  partagé n'est jamais écrit sur le disque. La console d'administration reste le compte
  `kcadmin`, dont le lanceur affiche et réinitialise le mot de passe.
- L'administration sert à **configurer** l'application : paramètres, comptes, catalogue, sauvegardes. Elle **ne bloque pas l'usage courant** : les écrans de saisie, de consultation et l'affichage TV restent accessibles sans connexion.
- Chaque application a son **propre cookie** (`fabsuite_<app>_session`) et sa **propre clé de signature**, dérivée de `FLASK_SECRET_KEY` et du nom de l'application. Un cookie PretGo copié sous le nom FabInventory est rejeté, même quand les applications partagent le même secret.
- Les écrans d'administration vivent sous `/admin` ; la connexion est sur `/admin/login`, la déconnexion sur `/admin/logout`.
- Le module commun est `fabsuite_core/auth.py`, copié à l'identique dans les cinq applications. FabInventory garde ses comptes en base avec un rôle unique `admin` (migration 18 : les anciens comptes techniciens deviennent administrateurs) et applique le même contrat : rôle fail-closed, pas de compte seedé avec `1234`, secours local réglé par le lanceur ou `suite_admin.py`.

### Mot de passe administrateur oublié

Depuis le GUI SSH, utilisez la carte **Maintenance serveur — compte admin
PretGo** (entre **Sauvegarde & restauration** et **Maintenance dossiers**).
Elle demande la confirmation `PretGo`, propose un mot de passe saisi ou généré,
et affiche le temporaire une seule fois. Les sessions admin existantes sont
révoquées.

Si le GUI est inaccessible, la commande SSH de secours reste disponible :

Le CLI local remplace le mot de passe sans supprimer le fichier d'authentification, avec sauvegarde, audit sans secret et révocation des sessions :

```bash
python3 suite_admin.py auth reset --app pretgo --generate --yes
```

En Docker, ciblez le volume de données avec `--data-dir` : `Fabtrack/docker-data/data`, `PretGo/docker-data/data`, `FabBoard/docker-data/data` (ou les chemins `*_DATA_PATH` du `.env`). FabHome utilise `FabHome/data` en local et en Docker.

Sur un serveur Ubuntu, PretGo expose la même opération sans Docker :

```bash
cd ~/fablab-suite
./fabsuite-ubuntu.sh reset-password --confirm
./fabsuite-ubuntu.sh reset-password --confirm --generate
```

La voie par email est un complément : le lien **Mot de passe oublié** de PretGo n'apparaît que si le SMTP et l'adresse de référence sont configurés ; un jeton est valable 15 minutes et à usage unique. Si le SMTP manque ou tombe, la commande `reset-password` reste disponible. La procédure détaillée est dans [`docs/RECUPERATION_ADMIN.md`](docs/RECUPERATION_ADMIN.md).

FabInventory garde ses comptes dans sa base SQLite : la commande de réinitialisation est documentée dans `FabInventory/FabInventory/README.md`.

### Journal d'audit

FabHome, Fabtrack, PretGo et FabBoard écrivent un journal JSONL dans
`<data_dir>/audit.log` (droits `0600`, rotation à 2 Mo avec un seul fichier
`audit.log.1`). Chaque ligne contient l'horodatage UTC, l'application,
l'événement, l'IP, la méthode et le chemin ; l'utilisateur est ajouté quand il
est connecté.

Événements enregistrés : `login_success`, `login_failure`, `login_blocked`,
`logout`, `password_change`, `password_change_failure` et `admin_write`
(méthode, chemin et statut HTTP pour toute écriture sous `/admin`). Aucun mot
de passe, jeton CSRF ni corps de formulaire n'est écrit.

FabInventory possède déjà son propre journal d'audit en base SQLite, visible
dans son administration ; il conserve ce mécanisme.

## Postes de comptoir

Un poste de comptoir est un ordinateur partagé (comptoir des prêts, poste
atelier). Déclaré une fois depuis le centre de contrôle, il ouvre Fabtrack et
PretGo sans mot de passe : la personne qui agit se déclare sur le poste.

- **Carte « Postes de comptoir »** du centre de contrôle, en mode avancé
  seulement : lister, enregistrer (« Comptoir prêts »), révoquer. Elle donne un
  lien d'activation par application (Fabtrack `:5555`, PretGo `:5000`) et dit
  clairement que la personne déclarée n'est pas prouvée.
- **Révocation immédiate** : le poste perd l'accès à la requête suivante, sans
  redémarrage.
- **Le poste n'est pas un compte** : il ne crée pas de session administrateur.
  Le panneau admin, les suppressions et les réglages demandent toujours une
  connexion ; `FABSUITE_SESSION_IDLE_MINUTES` (1440 min) ne concerne que ces
  comptes.
- **Registre** : `comptoir/postes.json`, écrit par `comptoir_admin.py`, monté en
  lecture seule dans Fabtrack et PretGo (`FABSUITE_COMPTOIR_PATH`, défaut
  `./comptoir`). Il est inclus dans les sauvegardes.
- **Droits** : `comptoir_admin.py` écrit le registre en `0600` dans un dossier
  `0700` : il contient les secrets des postes. Les conteneurs Fabtrack et
  PretGo tournent sous l'utilisateur `app`, qui n'est pas celui qui écrit ;
  leur point d'entrée (root) dépose donc une copie privée en mémoire (`0700`,
  fichier `0600`), rafraîchie en une seconde quand le registre change. Le
  fichier du serveur reste lisible par le seul opérateur, et la révocation
  reste la parade.

Le contrat complet (cookies, portée, limites) est dans
[`docs/IDENTITY.md`](docs/IDENTITY.md) §6.

## Tests et intégration continue

### Tests unitaires

```bash
python3 -m unittest discover -s tests                     # racine : versions, notes, outils de release
python3 -m unittest discover -s tests -p 'contract_*.py'  # contrat FabSuite (copies de fabsuite_core)
```

Sur Windows, utiliser `python` (ou le lanceur `py -3`) : le raccourci `python3` du Microsoft
Store n'exécute rien. Les modules qui pilotent `fabsuite-ubuntu.sh` (helpers de sauvegarde,
timers) sont sautés avec un message explicite, car ces scripts attendent des chemins POSIX et
`python3` ; `python tests/run_root_tests_docker.py` copie le dépôt dans un conteneur Python 3.11
non-root et lance la même sélection (Docker Desktop requis).

`tests/test_requirements_consistency.py` compare les versions exactes partagées par les cinq
applications, y compris celles héritées d'un fichier de contraintes : le job Playwright installe
tous les `requirements.txt` dans un même environnement, où deux pins divergents sont refusés par pip.

Chaque application a sa propre suite, qui exige Flask et son `requirements.txt` — les cinq sont
lancées en CI :

```bash
cd Fabtrack && python3 -m unittest discover -s tests     # idem FabBoard/, PretGo/, FabHome/
cd FabInventory/FabInventory && python3 tests/run_all.py # un processus par module de test
```

FabInventory passe par `tests/run_all.py` parce que `app.py` fige son chemin de base à l'import :
lancer chaque module dans son propre processus garantit à chacun sa base temporaire isolée.

### Lint et couverture

Le job `unittest (racine)` installe `requirements-dev.txt`, lance ruff sur tout le dépôt puis
mesure la couverture des modules racine. Seules les erreurs certaines sont bloquantes
(`E9`, `F63`, `F7`, `F82`) : le formatage existant n'est pas imposé.

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check .
modules=$(cd tests && ls test_*.py | grep -vx 'test_release_versions.py' | sed 's/\.py$//' | sort)
PYTHONPATH="$PWD/tests" .venv/bin/coverage run -m unittest $modules
.venv/bin/coverage report
```

Le seuil de couverture (60 %) et les modules mesurés sont définis dans `pyproject.toml`.

### Chasseur de bugs

`tools/bug_hunter/` rejoue des gestes du lycée puis un singe sur les applications,
et écrit un rapport Markdown trié en bloquant / gênant / cosmétique. Chaque
application tourne sur une copie locale, avec une base neuve effacée à la fin ;
aucun email n'est envoyé et aucun bug n'est corrigé.

```bash
.venv/bin/python tools/bug_hunter/hunter.py
```

Voir `tools/bug_hunter/README.md` pour les options et `tools/bug_hunter/rapport-*.md`
pour le dernier passage.

### Smoke test des cinq applications

`smoke_test_apps.py` démarre chaque application, vérifie sa page d'accueil et son manifeste
`/api/fabsuite/manifest`, puis l'arrête. Le script n'utilise que la bibliothèque standard, mais
l'interpréteur qui lance les applications doit avoir leurs dépendances installées :

```bash
python3 -m venv .venv
.venv/bin/pip install -r Fabtrack/requirements.txt -r FabBoard/requirements.txt \
  -r PretGo/requirements.txt -r FabHome/requirements.txt -r FabInventory/FabInventory/requirements.txt
.venv/bin/python smoke_test_apps.py
```

```
Smoke test FabLab Suite — interpreteur : .venv/bin/python
  Fabtrack (port 5555) … OK en 0.5s — / 200, /api/fabsuite/manifest 200
  ...
5 application(s) demarree(s) et verifiee(s) avec succes.
```

Options : `--list` (applications et ports), `--only Fabtrack` (répétable), `--timeout 45`,
`--verbose`, `--python .venv/bin/python`. Code retour 0 si les cinq répondent, 1 sinon, 2 si
l'application demandée n'existe pas. Un port déjà occupé ou une application qui ne répond pas
est signalé avec les dernières lignes de son journal.

Réglages par application, utiles pour lancer une application seule :

| Application | Port du smoke test | Variable à connaître |
|---|---|---|
| Fabtrack | 5555 | port fixé dans `app.py` |
| FabBoard | 5560 | `FABBOARD_PORT` (défaut 5580, `PORT` est ignoré) |
| PretGo | 5000 | port fixé dans `app.py` |
| FabHome | 3000 | `PORT` ou `FABHOME_APP_PORT` |
| FabInventory | 5590 | `PORT` ; `DB_PATH` et `UPLOAD_FOLDER` visent `/data` par défaut (chemin de conteneur) et sont redirigés vers un dossier temporaire pendant le test |

### Tests de fumée navigateur (Playwright)

Cinq scénarios, un par application : parcours anonyme, refus d'une action admin, connexion
par le secours local (sans Keycloak, badge « Keycloak non configuré »), changement volontaire
du mot de passe et accès à l'administration. Fabtrack,
PretGo et FabBoard enchaînent aussi un parcours métier : saisie d'une consommation, création
d'un prêt et ajout d'une slide sur l'écran 2. Un scénario supplémentaire est dédié à la page
Administration → Liste rouge de PretGo : ajout et remplacement de motif, alerte au prêt avec
confirmation par mot de passe administrateur, trace sur la fiche et retrait du signalement.
Chaque app démarre sur un port libre avec une base temporaire ; aucune donnée réelle n'est utilisée.
Les dépendances des cinq applications doivent être installées dans le même environnement
(voir la commande d'installation détaillée dans `tests/e2e/README.md`).

```bash
.venv/bin/pip install -r tests/e2e/requirements.txt
.venv/bin/playwright install chromium
.venv/bin/python tests/e2e/run_smoke.py
```

Les captures, le HTML et les journaux d'échec vont dans `artifacts/e2e/`. Détails et
prérequis Linux : `tests/e2e/README.md`.

Le workflow [`.github/workflows/e2e.yml`](.github/workflows/e2e.yml) rejoue ces scénarios
sur chaque push sur `main` et chaque pull request. En cas d'échec, les captures sont
publiées dans l'artefact `e2e-captures-<n>` (conservation 7 jours).

### Workflows GitHub Actions

| Workflow | Déclencheur | Rôle |
|---|---|---|
| `tests.yml` | push sur `main`, pull request, manuel | Tests racine et garde-fou des notes de version en attente dès la PR, check requis `unittest (racine)` |
| `fabinventory-tests.yml` | push sur `main` (FabInventory), pull request, manuel | Suites FabInventory, compilation des templates et parc 500 PC ; check requis `unittest FabInventory` |
| `e2e.yml` | push sur `main`, pull request, manuel | Cinq scénarios Playwright (anonyme, action admin refusée, connexion, changement imposé, admin), parcours métier Fabtrack / PretGo / FabBoard et scénario dédié à la liste rouge PretGo ; check requis `Cinq scénarios Playwright` |
| `version-consistency.yml` | fin de `Auto release`, manuel | Job « Versions et tags » (tests racine, changelogs, notes en attente, contrat FabSuite), matriciel « Tests Fabtrack / FabBoard / PretGo / FabHome / FabInventory », puis « Demarrage des cinq applications » qui installe les dépendances et exécute `smoke_test_apps.py` une fois les tests unitaires verts |
| `auto-release.yml` | push sur `main` | Crée les tags `<app>-vX.Y.Z` et les releases manquantes avec le `GITHUB_TOKEN`, puis propose les liens `url` des notes dans une branche et une PR ; avec `AUTO_RELEASE_TOKEN`, les workflows `pull_request` se déclenchent et la PR s'auto-merge, sinon les trois checks sont lancés en diagnostic |
| `github-release.yml` | push d'un tag `*-v*` | Publie la release dont le corps vient de `release_publish.py --tag … --output …` |
| `dependency-audit.yml` | lundi 6h UTC (`schedule`) et manuel | `pip-audit` sur les cinq `requirements.txt` avec `constraints.txt` ; aucun déclencheur `pull_request`, donc une PR n'est jamais bloquée par une faille tierce |

Les workflows sont **enchaînés** : `auto-release` crée les tags, puis `version-consistency`
contrôle que chaque version publiée a bien le sien. Le contrôle n'est donc plus lancé sur le push
lui-même — c'est ce qui provoquait des rouges sur une release publiée quelques secondes après le
début du contrôle, et obligeait à repousser un commit vide pour relancer la CI.

La protection de `main` exige une PR, `unittest (racine)`, `unittest FabInventory` et
`Cinq scénarios Playwright`, avec `strict: true`. Une PR créée par le `GITHUB_TOKEN` ne déclenche
pas les workflows `pull_request` : `auto-release` lance explicitement ces trois workflows sur la
branche des liens de release, mais ils ne comptent pas pour la protection. Avec le secret
`AUTO_RELEASE_TOKEN`, la PR est créée avec un jeton utilisateur, les workflows `pull_request`
s'exécutent normalement et auto-merge fusionne la PR une fois les checks verts.

`github-release` couvre le cas d'un tag poussé à la main, `auto-release` celui d'un push sans tag.
Une application dont les notes sont en attente est ignorée par `auto-release` ; si elle n'a encore
aucun tag, la publication initiale est autorisée (`release_publish.py` revalide version, tête des
notes et liens avant de poser le tag).

## Dépannage : ports et variables d'environnement

Chaque application choisit son port différemment : c'est la première cause de « ça ne répond pas » en
local. Tableau des réglages réellement lus par le code (hors Docker) :

| Application | Port local | Variables reconnues | Particularité |
|---|---|---|---|
| Fabtrack | 5555 | `FLASK_DEBUG` | Port fixé dans `app.py`, non configurable ; `FLASK_SECRET_KEY` et `TZ` viennent de `docker-compose.yml` |
| FabBoard | 5580 | `FABBOARD_PORT`, `FABTRACK_URL`, `FABBOARD_FABTRACK_CACHE_TTL`, `FLASK_DEBUG` | `PORT` est **ignoré** : sans `FABBOARD_PORT`, l'app écoute sur 5580 |
| PretGo | 5000 | — | Port fixé dans `app.py` (aucune variable de port) |
| FabHome | 3000 | `PORT`, `FABHOME_APP_PORT` (prioritaire), `FABHOME_DB`, `FABHOME_DATA`, `FLASK_DEBUG` | Base `data/fabhome.db` et dossier `data/` par défaut, déplaçables par `FABHOME_DB`/`FABHOME_DATA` |
| FabInventory | 5590 | `PORT`, `DB_PATH`, `UPLOAD_FOLDER`, `SECRET_KEY`, `FLASK_DEBUG`, `PERF_LOG` | `DB_PATH` et `UPLOAD_FOLDER` visent `/data` par défaut, chemin de conteneur ; le compte de secours local se règle avec le lanceur ou `suite_admin.py` (plus de seed `admin` / `1234`) |

`FLASK_DEBUG` n'active le mode debug que s'il vaut exactement `1`, dans les cinq applications. Sans variable, ou avec `true`, `yes` ou `0`, la console Werkzeug reste coupée.

Les cinq applications lisent aussi `FRAME_ANCESTORS` (origines séparées par des espaces ou des
virgules) pour autoriser un parent à les afficher dans une iframe, par exemple
`FRAME_ANCESTORS=http://127.0.0.1:5580` pour le widget « page web » de FabBoard. Vide : même origine
uniquement (FabInventory reste en `frame-ancestors 'none'` par défaut).

Un poste se connecte une fois pour la journée et reste connecté jusqu'à **« Quitter le poste »**.
La session expire après **1440 minutes (24 h) sans activité** par défaut, et son cookie est
persistant : fermer puis rouvrir le navigateur ne déconnecte pas. `FABSUITE_SESSION_IDLE_MINUTES`
règle la durée (lue à chaque requête, `0` pour désactiver).
À l'expiration, la connexion revient avec le message « Session expirée après inactivité.
Reconnectez-vous. » et un `next` interne seulement ; les fichiers statiques ne comptent pas comme
une activité.

En **administration locale** (sans SSO), les cinq applications partagent un cookie admin signé,
activé par `FABSUITE_SESSION_SECRET` (généré par `fabsuite-ubuntu.sh`, secret propre à la bêta) :
une connexion ouvre les cinq, une déconnexion les ferme toutes, et la carte « Compte admin »
révoque les sessions partout. Le cookie dure au plus `FABSUITE_SHARED_SESSION_HOURS` (24 h, `0`
pour désactiver) et expire après 24 h d'inactivité. Au niveau 3 (un nom par application),
`FABSUITE_SHARED_SESSION_DOMAIN` (déduit de `FABSUITE_DOMAINE`) couvre les cinq noms. Sans la
variable, chaque application garde son cookie. Voir `SECURITY.md`, « Session admin partagée ».

Les **réglages d'administration** ont leur propre verrou : y entrer redemande le mot de passe, et
ce déverrouillage expire après **30 minutes** (`FABSUITE_ADMIN_UNLOCK_MINUTES`, `0` pour
désactiver). Les pages courantes ne demandent rien. Chemins verrouillés par application :

| Application | Zone des réglages |
|---|---|
| FabHome | page `/admin` ; écritures : `/api/settings`, `/api/config/`, `/api/groups`, `/api/links`, `/api/pages`, `/api/grid-widgets`, `/api/widgets`, `/api/upload/`, `/api/icons` |
| Fabtrack | pages `/parametres`, `/setup`, `/export` ; écritures : `/api/settings/`, `/api/admin/`, `/api/backup/` |
| PretGo | `/admin/reglages`, `/admin/champs-personnalises`, sauvegarde, restauration, remise à zéro, démonstration |
| FabBoard | page `/parametres` ; écritures de `/api/parametres` |
| FabInventory | page `/admin/settings` (ouverte après connexion) ; actions admin protégées et exports CSV/PDF (même règle de déverrouillage, compte propre) |

Les lectures d'API qui alimentent un écran normal restent ouvertes (par exemple `/api/parametres`
lue par le dashboard FabBoard) ; seules leurs écritures demandent le déverrouillage.
Dans les cinq applications, la confirmation du mot de passe administrateur demandée avant une
action protégée (écriture, API JSON, export CSV/PDF, préflight `/acces-admin/api/verifier`)
renouvelle ce même déverrouillage : elle n'est pas redemandée avant `FABSUITE_ADMIN_UNLOCK_MINUTES`
(30 minutes par défaut, `0` désactive le verrou), y compris après une navigation ou une requête de
fond. Une session ouverte avant la mise à jour garde l'accès aux réglages jusqu'à sa prochaine
connexion : personne n'est bloqué au déploiement.

**Saisie jamais perdue** : les formulaires des cinq applications gardent leurs valeurs dans le
stockage de l'onglet. Si la session expire pendant la saisie, le retour sur la page après
reconnexion restaure les champs et rouvre la fenêtre concernée (« Saisie restaurée après
reconnexion. »). Le brouillon est effacé après une écriture réussie (aucun doublon), y compris
pour un formulaire pleine page qui revient par une redirection, à la sortie « Quitter le poste »
et au plus tard après deux heures ; les mots de passe ne sont jamais conservés. Les écritures
restent refusées sans session.

### Mémoire des conteneurs

Les fichiers Compose fixent une limite mémoire **par application**. Le plafond
uniforme de 512 Mo était trop bas : sur `servlefchr`, `pretgo` occupait 497,6 Mo
sur 512 (97 %) et le noyau l'a tué (code 137) le 10/12. Quatre processus
`waitress-serve` ont été tués en 8 jours.

| Application | Limite | Calcul |
|---|---|---|
| FabHome | 640 Mo | 43 Mo mesurés au repos, 73 Mo au pic local |
| Fabtrack | 768 Mo | service `waitress-serve` touché, non identifié un par un ; mesure locale 44-46 Mo |
| PretGo | 768 Mo | 497,6 Mo mesurés sur `servlefchr` + 54 % de marge |
| FabBoard | 768 Mo | service `waitress-serve` touché, non identifié un par un ; mesure locale 46 Mo |
| FabInventory | 768 Mo | service `waitress-serve` touché, non identifié un par un ; mesure locale 63-65 Mo (93 Mo au pic) |

Les quatre processus tués sont des `waitress-serve` : seuls quatre des cinq
services utilisent ce point d'entrée, mais le journal consulté ne dit pas
lesquels. FabHome ne peut donc pas être déclarée indemne ; elle garde une limite
plus basse parce que sa mesure locale est la plus basse.

Les mesures locales viennent de `waitress` à 4 fils, au repos puis sous 40
requêtes `GET /`, RSS lu dans `/proc/<pid>/status` (`VmRSS`, `VmHWM`). Elles
servent de plancher : la mesure serveur de PretGo est dix fois plus haute, parce
que la limite du conteneur compte aussi le cache de fichiers de la base et des
modèles.

`/tmp` est un `tmpfs` limité à **128 Mo**, qui compte dans cette limite : un
export temporaire ne peut plus faire grossir le conteneur sans borne.

Chaque limite est réglable sans éditer les fichiers Compose :

```bash
FABHOME_MEM_LIMIT=640m
FABTRACK_MEM_LIMIT=768m
PRETGO_MEM_LIMIT=768m
FABBOARD_MEM_LIMIT=768m
FABINVENTORY_MEM_LIMIT=768m
```

Les autres limites ne peuvent pas produire le code 137 : `cpus: 1.0` ralentit
un conteneur sans le tuer, et `pids_limit: 256` reste très au-dessus des 5 ou 6
fils d'un serveur `waitress` à 4 fils. Le noyau ne tue que sur la mémoire. Quand
un conteneur sort avec le code 137 ou redémarre en boucle, le centre de
contrôle l'écrit en français et nomme la variable à augmenter.

Les Compose déposent aussi toutes les capacités (`cap_drop: [ALL]`) puis rendent
au point d'entrée les quatre capacités minimales dont il a besoin (`CHOWN`,
`DAC_OVERRIDE`, `SETGID`, `SETUID` pour le `chown` des volumes et `gosu`).
L'image est montée en lecture seule ; seuls les volumes de données (`data`,
`uploads`, `/data`) s'écrivent et `/tmp` est un `tmpfs`.
`PretGo/docker-compose.dev.yml` reste sans ces limites : c'est un sur-couche de
développement qui monte le code source.

En Docker, ce sont les ports **hôtes** de `docker-compose.yml` qui changent (variables du `.env`) :

| Service | Hôte → conteneur | Variable du `.env` |
|---|---|---|
| fabhome | 3001 → 3000 | `FABHOME_PORT` |
| fabtrack | 5555 → 5555 | `FABTRACK_PORT` |
| pretgo | 5000 → 5000 | `PRETGO_PORT` |
| fabboard | 5580 → 5580 | `FABBOARD_PORT` |
| fabinventory | 5590 → 5590 | `FABINVENTORY_PORT` |

### Adresses publiques et domaine

Une seule variable règle l'adresse publique des cinq applications :

| Variable | Rôle | Défaut | Si absente |
|---|---|---|---|
| `FABSUITE_DOMAINE` | Nom de domaine public, par exemple `mawheart.fr` | Vide | Les adresses locales `IP:port` restent utilisées |
| `FABSUITE_EXPOSITION` | Mode d'exposition choisi dans le centre de contrôle : `local`, `https-local` ou `domaine` | Déduit de `FABSUITE_DOMAINE` | Le mode est déduit (domaine renseigné = `domaine`, sinon `local`), rien n'est écrit |

Renseignée, chaque application déduit son adresse : `https://fabhome.<domaine>`
pour FabHome, puis `https://fabtrack.<domaine>`, `https://pretgo.<domaine>`,
`https://fabboard.<domaine>` et `https://fabinventory.<domaine>`. Le lanceur
FabHome affiche ces liens, et l'URL de retour SSO est déduite quand
`*_OIDC_REDIRECT_URL` est vide. Le centre de contrôle du GUI SSH montre les cinq
adresses résolues (ligne « Adresses des applications »).

Avec un domaine, les liens publics suivent le domaine. Sans domaine,
`FABHOME_REGISTER_HOST` et les adresses `IP:port` continuent de faire comme
avant. Seule l'URL de retour SSO écrite à la main (`*_OIDC_REDIRECT_URL`)
garde la priorité : c'est un contrat avec le fournisseur d'identité. L'URL
stockée dans `suite_apps.url` reste l'adresse interne que FabHome interroge ;
elle est écrite par le helper d'installation, jamais saisie à la main.
Changer d'exposition demande une ligne et un redémarrage, sans réinstallation.
Détail :
[`docs/MODES-INSTALLATION.md`](docs/MODES-INSTALLATION.md) §2.

### Authentification unique FabDesk (OIDC, optionnel)

Six variables sont lues par `fabsuite_core/oidc.py`, copie partagée par les cinq applications.
Les cinq applications partagent les routes OIDC communes `fabsuite_core/oidc_routes.py`,
copiées à l'identique dans les cinq applications et vérifiées par le test de contrat.
Chaque `routes/oidc.py` ou `oidc_routes.py` n'est qu'une enveloppe ; FabInventory garde ses
routes historiques `/admin/login` et `/admin/logout`, déclarées au socle commun.
**Sans configuration complète, le SSO
reste inactif** : aucun bouton sur la page de connexion, routes `/oidc/*` en 404, connexion
locale et déconnexion inchangées.

| Variable | Rôle | Obligatoire | Défaut | Si absente ou invalide |
|---|---|---|---|---|
| `FABSUITE_OIDC_ENABLED` | Active le SSO ; valeurs `1`, `true`, `yes` ou `on`, sans tenir compte de la casse | Non | Vide, donc désactivé | Toute autre valeur laisse le SSO inactif |
| `FABSUITE_OIDC_ISSUER` | URL de l'émetteur OIDC, lue via `.well-known/openid-configuration` | Oui, si le SSO est activé | Vide | Configuration ignorée, avertissement dans le journal, SSO inactif |
| `FABSUITE_OIDC_CLIENT_ID` | Identifiant du client OIDC de l'application | Oui, si le SSO est activé | Vide | Configuration ignorée, avertissement dans le journal, SSO inactif |
| `FABSUITE_OIDC_CLIENT_SECRET` | Secret d'un client confidentiel ; vide pour un client public en PKCE seul | Non | Vide | Aucun secret n'est envoyé : le flux PKCE reste utilisé |
| `FABSUITE_OIDC_REDIRECT_URL` | URL de retour exacte, identique à celle enregistrée chez le fournisseur ; doit commencer par `http://` ou `https://`. Vide, elle est déduite de `FABSUITE_DOMAINE` (`https://<nom>.<domaine>/oidc/callback`) | Oui, si le SSO est activé et sans domaine | Vide | Configuration ignorée, avertissement dans le journal, SSO inactif |
| `FABSUITE_OIDC_ADMIN_GROUP` | Groupe dont l'appartenance ouvrirait la session pour les apps qui l'exigent. Les cinq applications n'en exigent aucun et acceptent tout compte du realm : laisser vide | Non | Vide | Le compte est authentifié puis accepté (aucun groupe n'est exigé par les cinq applications) |

Exemple pour un lancement direct (sans Docker), avec un client par application :

```dotenv
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=https://auth.example.org/realms/fablab
FABSUITE_OIDC_CLIENT_ID=fabhome
FABSUITE_OIDC_CLIENT_SECRET=change-me
FABSUITE_OIDC_REDIRECT_URL=https://fabhome.example.org/oidc/callback
FABSUITE_OIDC_ADMIN_GROUP=
```

Ces variables sont lues dans l'environnement du processus, au démarrage. Sans Docker, un
fichier `.env` n'est pas chargé automatiquement : exportez les variables dans le shell qui
lance l'application (`set -a; . ./.env; set +a`).

En Docker, `FABSUITE_OIDC_ENABLED`, `FABSUITE_OIDC_ISSUER` et
`FABSUITE_OIDC_ADMIN_GROUP` se règlent une fois dans le `.env`. L'identifiant, le secret et
l'URL de retour se règlent **par application** : `FABHOME_OIDC_CLIENT_ID` /
`FABHOME_OIDC_CLIENT_SECRET` / `FABHOME_OIDC_REDIRECT_URL`, puis de même pour `FABTRACK_*`,
`PRETGO_*`, `FABBOARD_*` et `FABINVENTORY_*`. `FABSUITE_OIDC_CLIENT_SECRET` reste un repli
pour les anciennes installations. Le compose racine et les composes par application transmettent ces valeurs au
conteneur sous les noms `FABSUITE_OIDC_CLIENT_ID`, `FABSUITE_OIDC_CLIENT_SECRET` et
`FABSUITE_OIDC_REDIRECT_URL` lus par le code. Le fichier doit être fourni au compose :

```bash
cp .env.example .env
# renseigner les valeurs communes et la paire de chaque application
docker compose --env-file .env up -d --build
```

Le modèle complet des noms Docker est dans `.env.example`. Pour une application seule, utiliser son compose et son `.env` :
`cd FabHome && cp .env.example .env && docker compose --env-file .env up -d --build`.
Laisser `FABSUITE_OIDC_ENABLED` vide ou à `0` conserve la connexion locale, et chaque
application peut rester sans identifiant tant que le SSO n'est pas activé. Chaque `client_id`
et chaque URL de retour doivent être déclarés à l'identique chez le fournisseur. Le secret
reste dans l'environnement, jamais dans le dépôt ni dans la base.

### Symptômes courants

**`port 55xx deja utilise` (smoke test) ou `Address already in use`** — une instance tourne encore.
Identifiez-la puis arrêtez ce PID précis :

```bash
ss -ltnp | grep 5555        # Linux : donne le PID à l'écoute
netstat -ano | findstr :5555  # Windows : dernière colonne = PID, puis taskkill /PID <pid>
```

**L'application démarre mais la page ne répond pas sur le port attendu** — vérifiez la variable :
FabBoard répond sur 5580 (et non 5000/5560) sans `FABBOARD_PORT` ; FabHome répond sur 3000 en local
mais sur **3001** via Docker, puisque le compose mappe 3001 → 3000.

**`PermissionError: [Errno 13] Permission denied: '/data'` (FabInventory)** — l'application attend les
chemins du conteneur. En local, pointez-les vers un dossier inscriptible :

```bash
DB_PATH=./data/fabinventory.db UPLOAD_FOLDER=./data/uploads python3 app.py
```

**`ModuleNotFoundError: No module named 'flask' / 'apscheduler' / 'psutil'`** — l'interpréteur utilisé
n'a pas les dépendances de l'application : créez un venv et installez le `requirements.txt` concerné
(voir « Smoke test des cinq applications »). C'est le cas typique de PretGo, qui a besoin
`d'apscheduler` en plus de Flask.

**Fabtrack affiche une redirection au lieu de l'accueil** — sur une base vide, `/` renvoie `302` vers
`/setup` : c'est l'assistant de première installation, pas une panne. Le smoke test accepte ce code.

**Un serveur reste actif après un `Ctrl+C` ou un script interrompu** — le processus enfant a survécu au
shell. Arrêtez-le par PID (jamais par motif de nom, qui peut viser d'autres processus) :

```bash
kill <pid>          # puis kill -9 <pid> si nécessaire
```

**Une variable modifiée n'a aucun effet** — elles sont lues au démarrage : redémarrez l'application
(et non seulement le navigateur). Sous Docker, `docker compose up -d` recrée le conteneur ;
`docker compose restart` conserve l'environnement d'origine.

## Maintenance serveur

```bash
./fabsuite-ubuntu.sh audit
./fabsuite-ubuntu.sh status
./fabsuite-ubuntu.sh update
./fabsuite-ubuntu.sh logs
./fabsuite-ubuntu.sh logs Fabtrack
```

### Créer un snapshot

`./fabsuite-ubuntu.sh backup` crée un snapshot horodaté des bases SQLite, des
uploads et de la configuration des cinq applications, dans
`$HOME/backup-fabsuite/suite-AAAA-MM-JJ-HHMMSS` (surchargeable avec
`FABSUITE_BACKUP_DIR`).

- Le pré-check `check-data-safety` est exécuté d'abord : un risque de chemin de
données annule le snapshot.
- Chaque volume devient une archive `tar.gz` par application (`Fabtrack-data.tgz`,
`Fabtrack-uploads.tgz`, etc.).
- Chaque base SQLite réellement présente dans les archives est relue et passe
`PRAGMA integrity_check` ; le marqueur `snapshot.ok` n'est écrit qu'après ces
vérifications, et `manifest.json` détaille sources, tailles, empreintes SHA-256
et résultat d'intégrité.
- Un volume absent est un simple avertissement (application non installée) ; un
snapshot sans aucune donnée est refusé. Un dossier d'icônes FabHome vide est
signalé comme normal (`INFO: aucune icone personnalisee`), pas comme une panne.
- Sur le serveur, les fichiers créés par les conteneurs appartiennent à `app` et
sont souvent en `0600` : si l'opérateur ne peut pas les lire, la sauvegarde
relit la source via `docker exec --user app`, sans élargir les permissions de
l'hôte. Si le conteneur est arrêté ou la lecture échoue, le snapshot échoue avec
un message explicite au lieu de produire une archive vide.

Avant d'écrire la moindre archive, un préflight vérifie que la destination est
inscriptible (fichier sonde créé puis supprimé) et que le disque a assez de
place : taille des sources + marge de 10 %, au moins 64 Mo. Un refus affiche
les volumes libres et nécessaires, code de sortie 2, sans créer de snapshot.

Sauvegardes et restaurations sont sérialisées par un verrou commun
(`$TMPDIR/.fabsuite-commun-<uid>.lock`, surchargeable avec
`FABSUITE_COMMON_LOCK_FILE`) en plus du verrou propre à chaque opération :
une restauration ne peut pas lire un snapshot pendant qu'une sauvegarde
l'écrit. `restore` prend ce verrou avant de vérifier le snapshot et le garde
jusqu'à la fin de l'extraction : la rotation ne peut pas supprimer le dossier
entre la vérification des archives et leur extraction. `FABSUITE_LOCK_FILE`
force un fichier unique qui sert alors de verrou commun.

Après un snapshot valide, la rotation s'applique : `FABSUITE_BACKUP_RETENTION_COUNT`
(défaut 7) garde les N snapshots les plus récents, ou
`FABSUITE_BACKUP_RETENTION_DAYS` (> 0) supprime ceux plus vieux que N jours —
le mode jours est prioritaire quand il est activé. Le snapshot qui vient d'être
créé et le dernier snapshot valide ne sont jamais supprimés, même hors quota.
Une valeur `0` désactive la rotation. Un snapshot invalide ne déclenche jamais
de rotation, pour qu'une série d'échecs n'efface pas l'historique sain.

### Vérifier un snapshot

```bash
# relire un snapshot (manifeste, marqueur, sha256, archives, intégrité SQLite)
./fabsuite-ubuntu.sh verify --snapshot ~/backup-fabsuite/suite-2026-11-19-120000
# contrôler tous les snapshots du dossier (exit 3 si l'un est invalide)
./fabsuite-ubuntu.sh verify --all
./fabsuite-ubuntu.sh verify --all --dest /srv/sauvegardes
# vérification lancée à la main : date aussi verify-manual.state pour le GUI
./fabsuite-ubuntu.sh verify --all --manual
# inventaire lecture seule, puis déplacement des invalides (jamais de rm)
./fabsuite-ubuntu.sh quarantine --inventory
./fabsuite-ubuntu.sh quarantine --confirm
```

`verify` ne modifie rien : il recalcule les empreintes, relit chaque archive et
repasse `PRAGMA integrity_check` sur chaque base. Utile en tâche planifiée pour
détecter un snapshot dégradé avant d'en avoir besoin ; un nom de dossier copié
ou renommé se vérifie via `--snapshot` explicite.

Codes de sortie : `0` snapshots sains, `3` au moins un snapshot dégradé,
`2` vérification impossible (arguments, dossier sans snapshot, module ancien).
Cette distinction permet aux automatisations de ne signaler que les vraies
dégradations.

Les débris historiques se mettent de côté sans suppression :
`quarantine --inventory` liste les invalides revalidés (nom, date, raison,
taille) et `quarantine --confirm` les déplace dans `<racine>/invalides/`.
`verify --all`, `report` et la rotation ne regardent que les dossiers directs
de la racine ; les snapshots déplacés ne dégradent donc plus le statut. Un
snapshot valide, le dernier valide, un lien symbolique ou une destination
déjà présente sont refusés.

Depuis le GUI, la mise de côté et la vérification se réparent d'elles-mêmes :
si le `fabsuite-ubuntu.sh` du serveur est plus ancien que la fenêtre (réponse
`unknown argument` ou `MISE A JOUR REQUISE`), le GUI envoie la version
courante du helper et de `suite_backup.py`, puis relance l'action une seule
fois. Si la copie distante reste ancienne, la boîte de dialogue indique
« ↑ Upload fichiers » puis « Mettre à jour » ; la ligne technique reste dans
le journal, jamais dans la fenêtre. Un helper serveur plus ancien que celui du
GUI (comparaison de `HELPER_VERSION`) est aussi remplacé automatiquement avant
la première action ; une version plus récente n'est jamais rétrogradée.

### Copier les sauvegardes hors-site

```bash
# copie le dernier snapshot valide vers un disque externe ou un NAS monté
./fabsuite-ubuntu.sh copy-offsite --dest /media/sauvegardes
./fabsuite-ubuntu.sh copy-offsite --snapshot ~/backup-fabsuite/suite-2026-11-22-033000 --dest /media/sauvegardes
```

- La source est vérifiée avant toute écriture : un snapshot dégradé n'est
  jamais propagé (code 3, rien n'est copié).
- Chaque fichier est recopié puis revalidé dans un dossier temporaire qui ne
  prend le nom du snapshot qu'après vérification : une copie interrompue ne
  laisse pas de faux snapshot sur la cible.
- Une copie déjà présente et identique est signalée `deja a jour` sans être
  refaite ; une copie différente n'est jamais écrasée (message explicite).
- La rotation de la cible suit `FABSUITE_BACKUP_RETENTION_COUNT` /
  `FABSUITE_BACKUP_RETENTION_DAYS` ; la copie qui vient d'être écrite et la
  dernière copie valide sont toujours conservées.
- `FABSUITE_BACKUP_COPY_DIR=/media/sauvegardes` lance la copie automatiquement
  après chaque `backup` réussi. Un échec de la copie (disque absent, plein)
  n'invalide pas le snapshot local : il est signalé par `[copy] ATTENTION` et
  le code de sortie de `backup` reste 0.
- Le poste Windows peut aussi **tirer** la copie : dans la carte « Copie hors-site »
  du GUI, le poste lit en SFTP le dernier snapshot valide et le recopie dans le
  dossier local choisi, à l'heure réglée (tâche planifiée du poste). Le serveur
  n'écrit rien et l'état du voyant reste sur le poste ; un snapshot invalide
  n'est jamais tiré.
- La copie hors-site ne fait **jamais** partie de `update` : le snapshot pris
  avant une mise à jour ne copie pas hors-site (`FABSUITE_BACKUP_SKIP_COPY=1`
  en interne) et affiche seulement `[update] ATTENTION: copie hors-site non
  incluse dans la mise à jour (avertissement seulement, aucun blocage)`. Un
  disque hors-site absent, lent ou en échec ne retarde donc ni ne bloque la
  mise à jour ; la copie reste assurée par le timer de sauvegarde ou le bouton
  du GUI. Seul le précheck de sécurité des données bloque un `update`.

### Répéter une restauration (drill)

```bash
./fabsuite-ubuntu.sh drill                     # dernier snapshot valide
./fabsuite-ubuntu.sh drill --snapshot ~/backup-fabsuite/suite-2026-11-22-033000 --dest /srv/tmp
```

`drill` restaure le snapshot dans un staging temporaire, contrôle l'intégrité
SQLite des fichiers extraits, puis supprime le staging : c'est la répétition
réelle d'une reprise, sans toucher aux données en service. Le dossier d'essai
n'est jamais conservé, même en cas d'échec. Sortie : `0` restauration d'essai
réussie, `3` snapshot dégradé ou extraction refusée, `2` aucun snapshot valide.
À planifier (une fois par mois par exemple) pour vérifier que les sauvegardes
restent réellement restaurables. Le même test est disponible depuis le GUI :
carte « Sauvegarde & restauration » → **Tester la restauration** (dernier
snapshot valide, confirmation, résultat en clair avec les volumes restaurés et
les bases contrôlées).

### Rapport et sauvegarde périmée

```bash
./fabsuite-ubuntu.sh report --target /media/sauvegardes
./fabsuite-ubuntu.sh stale --max-age-days 7
```

`report` résume la racine sans rien modifier : nombre de snapshots valides et
invalides, dernier snapshot valide et son âge, date depuis laquelle les
sauvegardes sont cassées (`sauvegardes cassees depuis: aucune` si tout est
sain, `aucun snapshot valide` si la racine est vide), volume total et état de
la copie hors-site (`a jour`, `absente`, `different de la source`). Un
marqueur `backup-failed` plus récent que le dernier snapshot valide force la
date et le statut `ATTENTION`, même si un snapshot valide plus ancien existe.
Tout échec de `./fabsuite-ubuntu.sh backup` (y compris un précheck ou un
snapshot invalide sans manifeste) pose ce marqueur ; un succès le retire.

`stale` pose le marqueur `~/backup-fabsuite/backup-stale` quand le dernier
snapshot valide dépasse `FABSUITE_BACKUP_MAX_AGE_DAYS` jours (défaut 7, même
seuil que la ligne « Dernier snapshot valide » du GUI) et le retire dès qu'un
snapshot frais existe. Codes de sortie : `0` frais, `4` périmé, `2` contrôle
impossible. Le marqueur n'est pas traité par `clear-markers` (qui ne gère que
`backup-failed` et `verify-degrade`) : acquitter une alerte n'est pas une
preuve de sauvegarde récente.

### Timers planifiés (sauvegarde et vérification)

Deux timers systemd indépendants planifient les opérations récurrentes :

```bash
./fabsuite-ubuntu.sh install-backup-timer
./fabsuite-ubuntu.sh install-verify-timer
```

Le helper installe `fabsuite-backup.service`/`fabsuite-backup.timer` et
`fabsuite-verify.service`/`fabsuite-verify.timer`, puis les active. Les services
tournent sous l'utilisateur opérateur (pas root) et réutilisent `backup` et
`verify --all` avec leurs contrôles et marqueurs habituels. `Persistent=true`
rattrape un démarrage manqué.

| Timer | Fonction | Horaire par défaut | Variable |
| --- | --- | --- | --- |
| `fabsuite-backup.timer` | snapshot vérifié + rotation | tous les jours à 03:30 | `FABSUITE_BACKUP_ON_CALENDAR` |
| `fabsuite-verify.timer` | `verify --all` | tous les jours | `FABSUITE_VERIFY_ON_CALENDAR` |

Les horaires se personnalisent dans `fabsuite-ubuntu.env` :

```bash
FABSUITE_BACKUP_ON_CALENDAR="*-*-* 03:30:00"   # syntaxe systemd OnCalendar
FABSUITE_VERIFY_ON_CALENDAR="*-*-* 04:30:00"
```

**Réglage depuis le GUI** : la carte « Sauvegarde & restauration » et le centre
de contrôle ouvrent **Régler les heures**. On y choisit l'heure (HH:MM, heure du
serveur) de la sauvegarde et de la vérification ; le GUI écrit
`FABSUITE_BACKUP_ON_CALENDAR="*-*-* HH:MM:00"` (ou
`FABSUITE_VERIFY_ON_CALENDAR`) puis réinstalle et réactive le timer
correspondant. La confirmation affiche la prochaine exécution **relue depuis
systemd**, et une heure invalide est refusée avant toute écriture.

Les unités ajoutent `RandomizedDelaySec=30min` : l'exécution réelle tombe entre
l'heure réglée et 30 minutes plus tard (03:30 → entre 03:30 et 04:00). C'est
normal et affiché dans le centre de contrôle (`calendar=` et `randomized=` sont
lus dans l'unité installée). Une « prochaine exécution » très différente de
l'heure réglée (par exemple 08:50 pour un calendrier à 03:30) signifie qu'une
**autre valeur est réellement installée** : `calendar=` montre le calendrier de
l'unité, et le GUI l'affiche en clair (« tous les jours à HH:MM ») au lieu de
laisser croire à un décalage.

Le dossier des unités est `/etc/systemd/system` par défaut.
`FABSUITE_SYSTEMD_UNIT_DIR` le remplace pour l'installation, la lecture d'état
et la désactivation ; la valeur doit être un **chemin absolu** (un chemin
relatif est refusé, code 2).

**Suivre l'état**

```bash
systemctl list-timers fabsuite-backup.timer fabsuite-verify.timer
journalctl -u fabsuite-backup.service -n 100
journalctl -u fabsuite-verify.service -n 100
cat ~/backup-fabsuite/backup-failed    # dernier échec backup, si présent
cat ~/backup-fabsuite/verify-degrade   # dernier snapshot dégradé, si présent
```

Les boutons **État vérification** / **État sauvegarde** du GUI relisent ces
informations à la connexion et après une action. La ligne et le bouton
d'installation suivent l'état systemd :

| Ligne affichée | Condition | Bouton d'installation | Prochaine exécution |
| --- | --- | --- | --- |
| `timer active` | installé, actif, activé au démarrage | Installer timer | affichée |
| `timer inactive` | installé, arrêté, activé au démarrage | Installer timer | affichée (ou inconnue) |
| `timer désactivé` | installé, arrêté, désactivé au démarrage | **Réactiver** | masquée |
| `timer actif (désactivé au démarrage)` | relancé à la main après désactivation | **Réactiver** | affichée |
| `Timer non installe : ...` | unité absente | Installer timer | — |

Un marqueur (`backup-failed`, `verify-degrade`) passe la ligne en rouge, quel
que soit l'état du timer.

**Désactiver / réactiver**

```bash
./fabsuite-ubuntu.sh disable-backup-timer
./fabsuite-ubuntu.sh disable-verify-timer
sudo systemctl disable --now fabsuite-backup.timer   # équivalent direct
```

`disable-*-timer` exécute `systemctl disable --now` sans supprimer les unités.
L'action est idempotente : si le timer n'est pas installé, elle signale qu'aucune
exécution n'est planifiée, sans erreur. La réactivation passe par
`install-*-timer` ou le bouton **Réactiver** : l'unité est remise à jour puis
activée.

**Échecs et marqueurs**

- `fabsuite-backup.service` échoue → `systemctl --failed` ;
  `~/backup-fabsuite/backup-failed` contient l'horodatage, le code de sortie et
  le renvoi au journal, et il est supprimé au prochain backup réussi. Détail :
  `journalctl -u fabsuite-backup.service -n 100`.
- `fabsuite-verify.service` échoue avec le code 3 → `verify-degrade` est créé ;
  il est supprimé à la prochaine vérification saine. Le code 2 (vérification
  impossible : aucun snapshot, module ancien, argument invalide) ne pose pas de
  marqueur et laisse une ligne explicite ; un marqueur existant n'est pas effacé
  par une erreur passagère. Détail :
  `journalctl -u fabsuite-verify.service -n 100`.
- **Acquitter les alertes** (GUI) ou `./fabsuite-ubuntu.sh clear-markers`
  supprime `verify-degrade` seulement si un `verify --all` sain vient de réussir,
  et `backup-failed` seulement si un snapshot valide est postérieur à l'échec.
  Sinon les marqueurs sont conservés avec la raison.

Pour vérifier tout de suite sans attendre le timer :

```bash
sudo systemctl start fabsuite-verify.service
sudo systemctl start fabsuite-backup.service
```

### Notifications d'échec (mail ou webhook)

En plus des marqueurs, chaque exécution planifiée en échec (code non nul) peut
envoyer une notification externe. Configurer dans `fabsuite-ubuntu.env` :

```bash
# Webhook (curl requis, timeout 10 s). Format du corps :
FABSUITE_NOTIFY_WEBHOOK_URL=https://discord.com/api/webhooks/...
FABSUITE_NOTIFY_FORMAT=discord     # discord | slack | generic
FABSUITE_NOTIFY_PREFIX="[Atelier]" # facultatif, une ligne, 200 caracteres
FABSUITE_NOTIFY_SUFFIX="Appeler Steven."
FABSUITE_NOTIFY_MENTION=none       # none (defaut) | everyone | here
# Email : necessite la commande mail ou sendmail sur l'hote
FABSUITE_NOTIFY_EMAIL=admin@exemple.invalid
```

Les deux cibles sont indépendantes et facultatives ; sans configuration,
aucune tentative n'est faite (simple ligne `[notify]` dans le journal).

- `FABSUITE_NOTIFY_FORMAT=discord` : `{"content":"..."}` — Discord refuse le
  JSON générique avec une erreur 400 « Cannot send an empty message », le GUI
  propose donc Discord dès qu'il reconnaît une URL `discord.com/api/webhooks`
  et signale le cas « URL Discord + format générique » dans la carte
  **Canaux d'alerte**.
- `FABSUITE_NOTIFY_FORMAT=slack` : `{"text":"..."}`.
- `FABSUITE_NOTIFY_FORMAT=generic` (défaut, rétrocompatible) :
  `{"service":"backup|verify","status":"failed","code":N,"host":"...","message":"..."}`.
- Préfixe et suffixe libres entourent le message automatique (service, code,
  hôte et renvoi `journalctl` restent lisibles).
- `FABSUITE_NOTIFY_MENTION=everyone|here` ajoute `@everyone`/`@here` au message
  de panne (Discord/Slack, et champ `message` en générique). Jamais actif par
  défaut : une mention notifie tout le monde à l'heure de la panne.
- Email : sujet `[FabLab Suite] <service> en echec (code N) - <hote>`, corps
  avec le renvoi vers `journalctl -u fabsuite-<service>.service`.
- `verify` notifie aussi le code 2 (vérification impossible), pas seulement le
  code 3 (snapshot dégradé).
- Un échec d'envoi (webhook injoignable, `mail` absent) n'échoue jamais
  l'unité : l'erreur est seulement journalisée (`[notify] ERROR`).

**Anti-rebond** : une alerte n'est envoyée qu'une fois par série d'échecs
consécutifs. Après le premier envoi réussi, l'état est écrit dans
`~/backup-fabsuite/notify-backup.state` (ou `notify-verify.state`) ; les
exécutions suivantes en échec ne renvoient rien et journalisent seulement
`[notify] anti-rebond: alerte deja envoyee`. Une exécution réussie supprime cet
état, donc une nouvelle panne après un succès est de nouveau notifiée.

- l'état est propre à chaque service : un échec de `verify` n'est pas masqué par
  une alerte `backup` déjà envoyée ;
- un backup réussi (même lancé à la main depuis le GUI) ou un `verify --all`
  sain réinitialise l'anti-rebond du service correspondant via `notify-reset` ;
- un envoi totalement échoué (webhook injoignable, `mail` absent) n'arme pas
  l'anti-rebond : la tentative est refaite à l'exécution suivante ;
- `notify-status` donne les destinations configurées, le format, la mention,
  le préfixe/suffixe, le dernier test et l'état détaillé des deux services
  (présence du fichier, horodatage de la dernière alerte, lien symbolique),
  tel quel consommé par le bouton **État notifications** du GUI SSH.

**Tester et voir le message avant de s'y fier** (GUI : boutons **Voir
l'aperçu** et **Envoyer une alerte de test** dans la configuration des
notifications) :

```bash
./fabsuite-ubuntu.sh notify-preview   # texte exact, @everyone affiché en clair
./fabsuite-ubuntu.sh notify-test      # vrai envoi par webhook et/ou e-mail

# Mêmes options sur les deux commandes : la sélection affichée prime sur le
# fichier, sans l'écrire. Sans option, le fichier est relu.
./fabsuite-ubuntu.sh notify-preview --format discord --mention none \
    --prefix "[Atelier]" --suffix "Appeler Steven."
./fabsuite-ubuntu.sh notify-test --format discord
```

- la fenêtre lit d'abord la configuration **enregistrée** (aller-retour SSH) :
  « Voir l'aperçu » et « Envoyer une alerte de test » restent inactifs le
  temps de cette lecture, puis partent avec le format enregistré. Si la
  lecture échoue, le test repart sans sélection (le helper relit le
  fichier) et la fenêtre dit pourquoi ; enregistrer est refusé tant que la
  lecture n'a pas réussi, pour ne pas remplacer « Discord » par « JSON
  générique » ;
- l'aperçu et le test partent des **valeurs affichées** dans la fenêtre
  (format, mention, préfixe, suffixe, URL), même avant enregistrement ;
  l'aperçu écrit « Aperçu de la sélection en cours — pas encore enregistrée »
  uniquement quand elles diffèrent du fichier, et nomme le corps envoyé
  (« Discord (champ content) », « Slack (champ text) », JSON générique) ;
- l'URL du webhook n'est jamais passée en argument : `notify-test` la lit sur
  l'entrée standard (`--webhook-stdin`), donc elle n'apparaît pas dans `ps` ;
- après enregistrement, le GUI relit le fichier et affiche la valeur qui a
  réellement pris (« Format enregistré : Discord ») ; si elle n'a pas pris, il
  nomme la clé, le contenu réel et les droits à vérifier au lieu d'annoncer un
  succès ;
- le test affiche `ok=1`, le code HTTP et un message lisible ; sans cible il
  répond `Aucune cible configuree` au lieu d'échouer silencieusement ;
- il écrit `~/backup-fabsuite/notify-test.state` (jamais
  `notify-<service>.state`) : il **n'arme pas l'anti-rebond** des vraies alertes ;
- il n'envoie **jamais** de mention réelle, même si `FABSUITE_NOTIFY_MENTION`
  est réglé (le texte affiche `＠everyone` et le précise) ;
- un test en échec laisse le canal en **orange/rouge** dans la carte
  **Canaux d'alerte** (dernier test : HTTP/erreur), il n'est jamais vert.

```bash
./fabsuite-ubuntu.sh notify-reset --notify-service backup   # reautoriser une alerte
rm -f ~/backup-fabsuite/notify-backup.state                 # équivalent manuel
```

La configuration est lue à chaque exécution. Les unités installées passent
explicitement `--env-file` avec le `fabsuite-ubuntu.env` utilisé lors de
`install-backup-timer` / `install-verify-timer` : les exécutions planifiées
lisent donc le même fichier que le GUI, et une notification configurée une
seule fois est réellement utilisée. Si le fichier est déplacé, relancer les deux
`install-*-timer`.

Si les unités ont été installées avant cette version, relancer
`install-backup-timer` et `install-verify-timer` pour ajouter l'appel
`notify-failure` **et** l'appel `notify-reset` après un succès. Test manuel (le
second appel immédiat est filtré par l'anti-rebond) :

```bash
./fabsuite-ubuntu.sh notify-failure --notify-service backup --notify-code 1
./fabsuite-ubuntu.sh notify-failure --notify-service backup --notify-code 1  # anti-rebond
./fabsuite-ubuntu.sh notify-reset --notify-service backup
./fabsuite-ubuntu.sh notify-failure --notify-service backup --notify-code 1  # renvoye
journalctl -u fabsuite-backup.service -n 50 | grep notify
```

Sans systemd, l'équivalent cron (à adapter au chemin d'installation) :

```cron
17 4 * * * cd /srv/fablab-suite && NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh verify --all >> "$HOME/backup-fabsuite/verify.log" 2>&1; code=$?; if [ "$code" -eq 3 ]; then echo "DEGRADE $(date -Is)" > "$HOME/backup-fabsuite/verify-degrade"; NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh notify-failure --notify-service verify --notify-code "$code"; elif [ "$code" -eq 0 ]; then rm -f "$HOME/backup-fabsuite/verify-degrade"; NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh notify-reset --notify-service verify; elif [ "$code" -ne 1 ]; then NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh notify-failure --notify-service verify --notify-code "$code"; fi
```

### Restaurer un snapshot

```bash
./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-2026-11-19-120000
# ou vers un dossier de staging explicite (doit être vide) :
./fabsuite-ubuntu.sh restore --snapshot <dossier> --dest /srv/restauration
# ne restaurer que certains volumes (option répétable) :
./fabsuite-ubuntu.sh restore --snapshot <dossier> --dest /srv/restauration \
  --source Fabtrack/data --source Fabtrack/uploads
```

Avant la moindre écriture, la commande vérifie le manifeste, son empreinte
`manifest_sha256` stockée dans `snapshot.ok`, le `sha256` de chaque archive et
la lisibilité de leur contenu. Elle refuse un snapshot invalide, une archive
altérée et tout membre absolu, contenant `..`, hors `App/role` ou de type lien.
La destination doit être vide et n'être ni un fichier ni un lien symbolique.
Un préflight vérifie ensuite qu'elle est inscriptible et que le disque peut
accueillir les volumes décompressés (somme des tailles du manifeste + marge),
avant toute extraction. Dans le GUI SSH, le modal de restauration lit l'espace
libre distant (`df -Pk`, sans privilège) et compare le total décompressé des
volumes du snapshot au chemin saisi, avant de lancer le helper.

Par défaut, tous les volumes du snapshot sont restaurés. `--source APP|ROLE`
(répétable ; `APP/ROLE` accepté aussi) restreint l'extraction aux volumes
demandés : les contrôles du snapshot (manifeste, `snapshot.ok`, destination)
restent identiques et chaque archive retenue est vérifiée comme en restauration
complète. Les volumes non demandés sont listés puis ignorés ; une sélection
absente du manifeste refuse la restauration au lieu de produire un dossier
incomplet sans le dire.

Par défaut, l'extraction se fait dans un staging
`$HOME/restore-fabsuite/<snapshot>` (ou `FABSUITE_RESTORE_DIR`) avec
l'arborescence `App/role/…` : arrêter la suite, vérifier les fichiers, puis les
recopier vers les chemins de données avant de redémarrer. Aucune donnée en
place n'est écrasée par cette commande.

`./fabsuite-ubuntu.sh update` prend automatiquement ce snapshot vérifié avant
tout `git fetch/reset` et tout rebuild. La copie hors-site est exclue de ce
snapshot (simple avertissement, voir « Copier les sauvegardes hors-site ») :
seul un snapshot local invalide arrête la mise à jour. **Si le snapshot est
invalide, l'update s'arrête (code 2)**, y compris en mode non interactif :

- en terminal interactif, l'opérateur peut confirmer explicitement la poursuite
  (`y`) ;
- `FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1` autorise explicitement la
  poursuite sans snapshot valide (dérogation nommée, jamais implicite) ;
- `FABSUITE_UPDATE_REQUIRE_VERIFIED_BACKUP=1` force le refus, même si une
  dérogation interactive est possible ;
- `FABSUITE_UPDATE_SKIP_BACKUP=1` désactive volontairement le snapshot
  automatique.

Pour installer un correctif de sauvegarde alors que le snapshot est déjà cassé,
l'update doit être autorisé une fois explicitement :
`FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1 ./fabsuite-ubuntu.sh update`.

Le rapport `./fabsuite-ubuntu.sh report` indique `sauvegardes cassees depuis:`
la date du premier snapshot invalide postérieur au dernier snapshot valide, ou
celle du marqueur `backup-failed` s'il est plus récent, ou `aucune` si la
sauvegarde est saine, ou `aucun snapshot valide` si aucun snapshot n'existe.

## Confidentialité et publication

Le repo est préparé pour une publication propre :
- valeurs serveur spécifiques retirées du code d'installation
- variables sensibles externalisées (`.env`, `fabsuite-ubuntu.env`)
- fichiers locaux/outils de debug exclus via `.gitignore`

## Contribution, sécurité et licence

- Guide de contribution et commandes de test : `CONTRIBUTING.md`
- Signalement privé d'une vulnérabilité : `SECURITY.md`
- Licence MIT : voir `LICENSE`

## Keycloak du lanceur

Le centre de contrôle installe et entretient son propre Keycloak (aucun service extérieur) : conteneurs `keycloak` et `keycloak-db` (PostgreSQL) sur le réseau `fabsuite`, son propre fichier compose `keycloak/docker-compose.keycloak.yml` (copié par le GUI avec le module et reposé par le module s'il manque ou ne déclare pas `keycloak` et `keycloak-db`), profil Compose `keycloak`, volumes `keycloak_db` et `keycloak_data` par défaut (noms des volumes existants repris dans `keycloak/.env` pour une installation bêta antérieure), conservés aux mises à jour. La carte « Connexion (Keycloak) » du mode avancé pilote l'état (arrêté, en démarrage, prêt, erreur), l'installation et la réinstallation, le démarrage et l'arrêt, la réparation, le changement du mot de passe du compte partagé (affiché une seule fois), la sauvegarde et la restauration (base et realm), la mise à jour, le journal récent, la bascule vers un Keycloak existant et le branchement des cinq applications (champ d'émetteur OIDC, bouton « Brancher les applications », FabHome seul en mode Keycloak externe). Le realm `fabsuite` porte un client par application (`fabhome`, `fabtrack`, `pretgo`, `fabboard`, `fabinventory`), avec secrets conservés et URL de retour HTTP locales ou HTTPS si `FABSUITE_DOMAINE` est réglé. Keycloak gère seulement les comptes et mots de passe : les profils restent dans FabHome, les personnes extérieures dans l'Annuaire. **Les cinq applications sont branchées** sur le socle OIDC commun : FabHome (1.53.0), FabTrack (2.33.0), PretGo (1.40.0), FabBoard (3.43.0) et FabInventory (2.25.0). Tout compte du realm ouvre la session ; pour FabHome, la fiche et le profil de l'Annuaire ne sont lus en lecture seule que si la personne est explicitement rattachée à son compte Keycloak (`sub`), un compte sans personne rattachée n'ayant ni profil ni droit ; les étapes de mission et les prêts gardent le nom lisible du compte, FabInventory attribue son audit et ses checklists depuis la session (`sub` et nom affiché), et le compte local de secours ne reprend la main que si Keycloak ne répond pas. Émetteur réglable depuis le GUI : essai local (`http://<hôte>:8080/realms/fabsuite`) puis bascule publique (`https://keycloak.<domaine>/realms/fabsuite`) sans retoucher le code, avec `frontendUrl` du realm et URL de retour ajustés par le module. FabHome affiche un bouton « Console Keycloak » aux seuls admins, avec l'adresse de la console déduite de l'issuer actif ; la déconnexion envoie `id_token_hint` et `post_logout_redirect_uri` pour revenir dans l'application ; le realm `fabsuite` est réglé en français par défaut et les URL de déconnexion sont déclarées sur les cinq clients (conservées par Réparer). Commandes de secours : `./fabsuite-ubuntu.sh keycloak-status|keycloak-install|keycloak-start|keycloak-stop|keycloak-repair|keycloak-reset-password|keycloak-backup|keycloak-restore|keycloak-update|keycloak-logs|keycloak-external|keycloak-app-env --issuer URL`. Documentation : `docs/KEYCLOAK.md`.

