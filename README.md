# FabLab Suite

FabLab Suite réunit dans un seul dépôt les applications qui font fonctionner un FabLab au quotidien : accueil et annuaire des personnes, suivi des machines et du stock, prêts de matériel, écrans d'information et inventaire informatique. Les cinq applications partagent la même connexion, le même lanceur et les mêmes sauvegardes.

La suite est prévue pour un serveur Ubuntu ou pour un poste avec Docker. Elle se pilote depuis un centre de contrôle graphique sur Windows, sans ligne de commande.

## Vous découvrez FabLab Suite ?

Suivez ces quatre étapes, dans cet ordre. Vous n'avez pas besoin de connaître Linux.

1. **Préparez une machine Ubuntu.** Il faut un écran, un clavier et un câble réseau. Ubuntu se télécharge sur [ubuntu.com/download/desktop](https://ubuntu.com/download/desktop).
2. **Sur votre poste Windows, ouvrez PowerShell.** Cliquez sur Démarrer, tapez `PowerShell`, puis ouvrez « Windows PowerShell ». Si Python n'est pas installé, installez Python 3 depuis [python.org/downloads](https://www.python.org/downloads/) et cochez « Add Python to PATH ».
3. **Collez cette commande unique dans PowerShell, puis appuyez sur Entrée.**

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1')))"
   ```

4. **Suivez la fenêtre qui s'ouvre.** Choisissez « Je n'en ai pas encore » si le serveur n'est pas prêt, puis laissez le guide vous accompagner. Au premier écran de connexion, utilisez le nom d'utilisateur et le mot de passe Ubuntu créés à l'étape 1. Le centre de contrôle installe la suite, pose une clé SSH et propose un raccourci sur le bureau.

Cette commande installe le canal stable (`main`). Pour tester le canal bêta (`beta`) sans toucher au stable, voir « Choisir le canal » dans la section Installation.

Le guide détaillé, avec les commandes de secours, est dans [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md). Le parcours d'un débutant, les gênes trouvées et les corrections sont dans [docs/utilisateur-naif.md](docs/utilisateur-naif.md).

## Les cinq applications

| Application | En une phrase | Version | Port local |
|---|---|---|---|
| **FabHome** | Le hub et le lanceur : accueil, Annuaire des personnes, profils de droits, raccourcis, ambiances et état des applications | 1.58.1 | 3001 (Docker) · 3000 en direct |
| **FabTrack** | Le suivi de l'atelier : machines, consommations, stock, missions et référents | 2.34.5 | 5555 |
| **PretGo** | Les prêts et retours de matériel, les réservations, les retards et la tournée du jour | 1.43.1 | 5000 |
| **FabBoard** | Les écrans TV de l'atelier : slides, widgets, horloge, bandeaux et informations en temps réel | 3.45.1 | 5580 |
| **FabInventory** | Le catalogue informatique : logiciels, licences, versions, absences et rapports | 2.27.5 | 5590 |

Ces versions sont celles du code de la version stable, en décembre 2026.

### FabHome et son Annuaire

FabHome est la porte d'entrée de la suite. Sa page d'accueil rassemble les tuiles des quatre autres applications, l'état de chacune, les raccourcis utiles et les informations du jour. Elle propose aussi des **ambiances** d'affichage pour personnaliser le lanceur.

L'**Annuaire** de FabHome est la référence des humains de la suite : personnes internes et extérieures, fiches, catégories, comptes associés et **profils de droits** à cases à cocher. Les autres applications proposent leurs listes de personnes à partir de l'Annuaire : on ne saisit plus un nom à la main quand une fiche existe. Les règles de tri et de rapprochement sont décrites dans [`docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md`](docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md).

![FabHome — accueil et lanceur de la suite](docs/captures/version-stable/fabhome.png)

### FabTrack et son stock

FabTrack enregistre les activités de l'atelier : saisie d'une action ou d'un projet, consommations de machines, stock de matériaux, missions et suivi des référents. La saisie publique reste accessible sans compte ; les écritures et les réglages demandent une connexion.

![FabTrack — nouvelle saisie](docs/captures/version-stable/fabtrack.png)

### PretGo et ses prêts

PretGo gère le prêt de matériel : création d'un prêt, retour, prolongation, retards et historique. La page d'accueil affiche le tableau de bord et la tournée du jour. Les personnes proposées viennent de l'Annuaire de FabHome.

![PretGo — tableau de bord](docs/captures/version-stable/pretgo.png)

### FabBoard et ses écrans

FabBoard alimente les écrans TV de l'atelier. On y compose des slides avec des widgets : horloge, missions, activités récentes, état des imprimantes, compteurs, météo, texte, image ou page web. L'affichage TV est public en lecture seule ; la préparation des slides se fait dans l'administration. Les widgets liés à Pronote restent masqués par défaut ; ils ne s'affichent que si `FABSUITE_PRONOTE_ENABLED=1` et `FABSUITE_MENU_SEMAINE_ENABLED=1`.

![FabBoard — écran TV de l'atelier](docs/captures/version-stable/fabboard.png)

### FabInventory et son catalogue

FabInventory tient le catalogue du parc informatique : logiciels, versions, licences, absences, comparaison de scans et exports. C'est un outil interne : toutes ses pages demandent une connexion.

![FabInventory — connexion](docs/captures/version-stable/fabinventory.png)

## Le lanceur et le centre de contrôle

Le lanceur est l'application graphique qui accompagne la suite sur Windows (`run_fabsuite_ssh.ps1` puis le centre de contrôle). Il sait tout faire sans terminal :

- **installer** la suite sur un serveur Ubuntu ou dans un dossier local avec Docker ;
- **mettre à jour** vers la dernière version stable ou passer au canal bêta d'essai ;
- **choisir le domaine public** des applications et l'exposition réseau (local, HTTP, HTTPS ou nom de domaine) ;
- **installer et brancher Keycloak**, gérer son compte partagé, sa console et sa sauvegarde ;
- **gérer les sauvegardes** : création, vérification, restauration et alertes en cas d'échec ;
- **régler le compte de secours local** de chaque application ;
- afficher la **santé de la suite** (conteneurs, sauvegardes, timers, sources) et proposer une action en clair pour chaque anomalie ;
- ouvrir la **configuration avancée** : connexion, accès sécurisé, nettoyage des anciens restes et journal récent.

Le centre de contrôle s'appuie sur `fabsuite-ubuntu.sh` pour les actions serveur et sur `suite_admin.py` pour le compte de secours local.

**L'interface du lanceur n'est plus gardée en cache local.** À chaque lancement, `run_fabsuite_ssh.ps1` télécharge l'interface et ses modules du canal installé (`main` stable ou `beta`) depuis GitHub, vérifie sa version et l'empreinte de `web/index.html`, puis la lance depuis un dossier temporaire unique supprimé à la fermeture. Aucune ancienne copie ne peut donc s'afficher à la place de la dernière version du canal ; les anciens dossiers `FabSuite\ssh-gui` et `FabSuite\workspace` sont supprimés au premier lancement réussi. Sans réseau, le lanceur utilise uniquement le **secours hors ligne** `%LOCALAPPDATA%\FabSuite\secours-hors-ligne` (remplacé à chaque lancement en ligne vérifié) et affiche clairement « Pas de réseau : interface locale X utilisée (non vérifiée) » ; ce secours n'est jamais lu quand GitHub répond. `-Update` reste accepté, mais n'est plus nécessaire pour avoir la dernière interface.

**Écran de chargement du lanceur.** Pendant le démarrage, au clic sur « Se reconnecter » et à l'ouverture d'une application, le lanceur affiche un écran de chargement avec une ligne par étape : « Connexion au serveur… », « Vérification de la version… », « Vérifications de la suite… », « Ouverture de l'app… ». Une étape passée porte une coche ✅, l'étape en cours un anneau discret, les autres un cercle vide. Une vérification de la version lente ou en échec devient un avertissement ⚠️ (« Version non vérifiée. Le lanceur continue. ») : elle ne bloque jamais l'ouverture. Cette étape lit le canal et le helper du lanceur (`launcher_channel_status`) ; la version GitHub de l'interface elle-même est vérifiée par `run_fabsuite_ssh.ps1` avant l'ouverture de la fenêtre. L'écran respecte `prefers-reduced-motion` (symbole fixe ⏳ à la place de l'anneau) et reprend la couleur et le symbole de l'application ouverte. Détail et captures : [`docs/captures/2026-12-29-chargement-lanceur/README.md`](docs/captures/2026-12-29-chargement-lanceur/README.md).

**Postes kiosque : page de secours locale.** L'écran mural FabBoard (`FabBoard/ecran_kiosque.bat`) et le comptoir PretGo (`PretGo/comptoir_kiosque.bat`) affichent une page de secours locale aux couleurs de leur application quand le serveur ne répond pas, au lieu d'une page d'erreur ou d'une page blanche : « Serveur injoignable. Nouvel essai… ». Le poste réessaie tout seul et revient dans l'application dès que le serveur répond, sans touche à presser ; il est relancé s'il tombe. La page est servie par le poste sur `127.0.0.1` uniquement, sans rien changer à Keycloak, aux règles d'accès ni aux données. Détail : [`docs/POSTE-SECOURS.md`](docs/POSTE-SECOURS.md).

## Connexion : Keycloak d'abord, secours local

Toute la suite passe par **Keycloak**, le service de connexion installé et entretenu par le lanceur (realm `fabsuite`, un client par application). Chaque personne a son compte ; le premier écran de connexion propose « Se connecter avec FabDesk (Keycloak) », même à la première connexion.

- **Keycloak configuré et joignable** : seul le bouton Keycloak est proposé. Un lien discret « Keycloak indisponible ? » permet d'ouvrir le formulaire local en cas de besoin.
- **Keycloak injoignable** : le formulaire de secours revient automatiquement avec un bandeau « Mode secours » ; le service normal revient dès que Keycloak répond.
- **Keycloak non configuré** : la page l'indique clairement et propose le compte de secours s'il a été réglé dans le lanceur (ou avec `suite_admin.py`).

Le compte partagé `admin` du realm démarre avec un mot de passe temporaire à changer à la première connexion si aucun autre mot de passe n'a été fourni lors de l'installation. Le compte de la console d'administration Keycloak est `kcadmin`, distinct du compte des applications.

Keycloak gère les comptes et les mots de passe ; il ne définit aucun droit. Les profils de droits restent dans l'Annuaire de FabHome, et les fiches des personnes y sont rattachées explicitement à leur compte Keycloak.

![Connexion avec Keycloak](docs/captures/version-stable/connexion-keycloak.png)

Si Keycloak ne répond pas, le mode secours prend le relais :

![Connexion en mode secours local](docs/captures/version-stable/connexion-secours.png)

Détail complet : [`docs/IDENTITY.md`](docs/IDENTITY.md) et [`docs/KEYCLOAK.md`](docs/KEYCLOAK.md). Pour réinitialiser le compte de secours local : [`docs/RECUPERATION_ADMIN.md`](docs/RECUPERATION_ADMIN.md).

## Installation

Le guide pas à pas pour une installation neuve est dans **[INSTALLATION-NEUVE.md](INSTALLATION-NEUVE.md)**. Le guide serveur Ubuntu détaillé est dans [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md).

### Prérequis

- Pour la méthode recommandée : une machine **Ubuntu** avec un compte utilisateur, un écran ou un accès SSH, et une connexion réseau ; un poste **Windows** avec PowerShell et Python 3 pour lancer le centre de contrôle.
- Pour Docker local : **Docker Desktop** (Windows) ou Docker avec le plugin Compose, et Python 3.10 ou plus pour les scripts de préparation.
- Pour le démarrage direct en Python : **Python 3.10 ou plus** (3.12 recommandé) et un environnement virtuel.
- Pour un accès par nom de domaine : un DNS, un reverse proxy et un certificat (voir [`docs/ACCES_TLS.md`](docs/ACCES_TLS.md)).

### Méthode recommandée : serveur Ubuntu et centre de contrôle

Sur le poste Windows, ouvrez PowerShell et collez cette commande unique. Elle télécharge le lanceur stable, qui récupère l'interface du canal installé dans un dossier temporaire et ouvre la fenêtre du centre de contrôle.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1')))"
```

L'interface est retéléchargée à chaque lancement : `-Update` reste accepté pour compatibilité mais n'est plus nécessaire. Suivez ensuite les écrans : le centre de contrôle installe la suite, crée les secrets, démarre les cinq applications, installe Keycloak si vous choisissez la connexion par Keycloak et propose le raccourci sur le bureau.

Pour une installation manuelle sur le serveur :

```bash
scp fabsuite-ubuntu.sh fabsuite-ubuntu.env.example INSTALL_UBUNTU.md user@SERVEUR:~/fabsuite-installer/
ssh user@SERVEUR
cd ~/fabsuite-installer
chmod +x fabsuite-ubuntu.sh
./fabsuite-ubuntu.sh prepare-host
cp fabsuite-ubuntu.env.example fabsuite-ubuntu.env
nano fabsuite-ubuntu.env
./fabsuite-ubuntu.sh install
```

### Démarrage rapide local avec Docker

Depuis la racine du dépôt, en local (Docker Desktop actif sous Windows) :

```bash
cp .env.example .env
python scripts/ensure_secret_key.py .env
python scripts/ensure_pretgo_token.py .env
docker compose up -d --build
```

Sous Linux, remplacez `python` par `python3` si besoin. Les deux scripts écrivent une clé et un jeton dans `.env` s'ils manquent, sans jamais afficher les secrets, et conservent une valeur déjà présente.

Accès local :

- FabHome : `http://localhost:3001`
- FabTrack : `http://localhost:5555`
- PretGo : `http://localhost:5000`
- FabBoard : `http://localhost:5580`
- FabInventory : `http://localhost:5590`

### Mémoire des conteneurs

Les fichiers Compose fixent une limite mémoire **par application**. Le plafond uniforme de 512 Mo était trop bas : sur le serveur de référence, PretGo occupait 497,6 Mo sur 512 (97 %) et le noyau l'a arrêté (code 137).

| Application | Limite | Calcul |
|---|---|---|
| FabHome | 640 Mo | 43 Mo mesurés au repos, 73 Mo au pic local |
| FabTrack | 768 Mo | service `waitress-serve` ; mesure locale 44-46 Mo |
| PretGo | 768 Mo | 497,6 Mo mesurés sur le serveur de référence + 54 % de marge |
| FabBoard | 768 Mo | service `waitress-serve` ; mesure locale 46 Mo |
| FabInventory | 768 Mo | service `waitress-serve` ; mesure locale 63-65 Mo (93 Mo au pic) |

`/tmp` est un `tmpfs` limité à **128 Mo**, qui compte dans cette limite : un export temporaire ne peut pas faire grossir le conteneur sans borne.

Chaque limite est réglable sans éditer les fichiers Compose :

```bash
FABHOME_MEM_LIMIT=640m
FABTRACK_MEM_LIMIT=768m
PRETGO_MEM_LIMIT=768m
FABBOARD_MEM_LIMIT=768m
FABINVENTORY_MEM_LIMIT=768m
```

Les autres limites ne peuvent pas produire le code 137 : `cpus: 1.0` ralentit un conteneur sans le tuer, et `pids_limit: 256` reste très au-dessus des 5 ou 6 fils d'un serveur `waitress` à 4 fils. Quand un conteneur sort avec le code 137 ou redémarre en boucle, le centre de contrôle l'écrit en français et nomme la variable à augmenter.

Keycloak se lance avec le profil Compose dédié (`keycloak/docker-compose.keycloak.yml`) ; le centre de contrôle s'en occupe automatiquement. Sans Keycloak, les applications restent utilisables avec le compte de secours local indiqué sur la page de connexion.

### Démarrage direct en Python (sans Docker)

```bash
python3 -m venv .venv
.venv/bin/pip install -r FabTrack/requirements.txt -r FabBoard/requirements.txt \
  -r PretGo/requirements.txt -r FabHome/requirements.txt \
  -r FabInventory/FabInventory/requirements.txt
```

Activez l'environnement (`.venv/bin/activate` sous Linux/macOS, `.venv\Scripts\activate` sous Windows), chargez les variables utiles, puis lancez chaque application dans son propre terminal. Le tableau des commandes, des ports et des variables se trouve dans [INSTALLATION-NEUVE.md](INSTALLATION-NEUVE.md#4-démarrage-direct-en-python).

### Choisir le canal : stable ou bêta

Par défaut, la commande installe le **canal stable** (`main`), recommandé pour un usage réel. Le **canal bêta** (`beta`) sert à essayer une version avant son passage en stable : il vit dans un dossier séparé (`~/fablab-suite-beta`), avec des ports augmentés de 100 et des données propres, sans toucher à l'installation stable.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/beta/run_fabsuite_ssh.ps1'))) -Branch beta"
```

Le canal bêta télécharge l'interface de la branche `beta` à chaque lancement, sans cache local ; le secours hors ligne suit lui aussi le canal installé (`main` ou `beta`). En manuel sur le serveur, la stable s'installe avec `./fabsuite-ubuntu.sh install` et se met à jour avec `./fabsuite-ubuntu.sh update` ; la bêta se prépare puis s'installe avec `./fabsuite_beta.sh prepare` et `./fabsuite_beta.sh install`. Les deux canaux cohabitent dans deux dossiers et deux plages de ports séparés. Détail : [`docs/CANAL_BETA.md`](docs/CANAL_BETA.md).

## Ports par défaut

| Application | Stable | Bêta d'essai |
|---|---|---|
| FabHome | 3001 (Docker) · 3000 en direct | 3101 |
| FabTrack | 5555 | 5655 |
| PretGo | 5000 | 5100 |
| FabBoard | 5580 | 5680 |
| FabInventory | 5590 | 5690 |
| Keycloak (console locale) | 8080 | 8080 |

Les ports bêta reprennent les ports stables augmentés de 100. Le reverse proxy public utilise 80 et 443 si vous exposez les applications par un nom de domaine.

## Outils de diagnostic

Les cinq outils de diagnostic sont optionnels et leurs Compose sont versionnés dans [`outils/`](outils/README.md) (générés depuis `scripts/modeles/outils/`) : aucune clé ni aucun mot de passe n'est écrit dans le dépôt, les secrets restent dans un `.env` créé localement à l'installation en `600`. Tous plafonnent leurs journaux Docker.

| Outil | Port | Rôle | Sauvegarde |
|---|---|---|---|
| GlitchTip | 5800 | Reçoit les erreurs non gérées des cinq applications | Oui : PostgreSQL dans le snapshot et bouton « Sauvegarder » (7 derniers dumps `.sql`) |
| Dozzle | 5801 | Consulter les journaux Docker sans terminal | Non : configuration locale |
| Beszel | 5802 | Métriques système et conteneurs | Oui : volumes `beszel_data` et `beszel_agent_data` |
| Healthchecks | 5803 | Surveille la sauvegarde, le reboot hebdomadaire et l'espace disque | Oui : base SQLite `data/hc.sqlite` |
| Diun | — | Surveille les nouvelles images Docker | Non : historique des images |

Le tableau d'état, les sondes et les procédures de réparation sont dans [`docs/AUDIT-ETAT-INSTALLATION.md`](docs/AUDIT-ETAT-INSTALLATION.md).

## Sauvegardes

Les sauvegardes se font depuis le centre de contrôle ou avec le helper serveur :

```bash
./fabsuite-ubuntu.sh backup
./fabsuite-ubuntu.sh verify --all
```

Un snapshot est créé dans `$HOME/backup-fabsuite/suite-AAAA-MM-JJ-HHMMSS` (dossier réglable avec `FABSUITE_BACKUP_DIR`). Il contient les bases SQLite, les fichiers déposés et la configuration des cinq applications, ainsi que la base et le realm Keycloak lorsqu'il est installé, et les données des outils de diagnostic présents : dump PostgreSQL de GlitchTip, base SQLite de Healthchecks, volumes `beszel_data` et `beszel_agent_data` de Beszel. Un outil absent est ignoré ; si un outil présent ne peut pas être sauvegardé, le snapshot est annulé avec un message explicite. Chaque base est contrôlée avant la validation du snapshot, un manifeste donne les tailles et les empreintes, et la rotation garde par défaut les sept derniers snapshots. Le bouton « Sauvegarder » de GlitchTip garde les sept derniers dumps `.sql` (`FABSUITE_OUTILS_BACKUP_RETENTION_COUNT` pour régler ce nombre). La restauration et la reprise après sinistre sont décrites dans [`docs/RESTAURATION_RUNBOOK.md`](docs/RESTAURATION_RUNBOOK.md).

## Notes de version — version stable

Cette version stable rassemble les grands changements livrés depuis la version stable précédente.

- **Un Annuaire unique pour les personnes.** FabHome tient désormais la liste de référence des personnes de la suite, avec leurs catégories, leurs comptes et des profils de droits à cases à cocher. Les fiches servent de source pour les autres applications.
- **Keycloak dès la première connexion.** Toute la suite passe par le service de connexion Keycloak, y compris au premier démarrage. Le compte local de chaque application devient un simple secours, disponible si Keycloak ne répond pas, et n'est plus un compte par défaut.
- **Les personnes de l'Annuaire dans chaque application.** FabTrack et PretGo proposent les personnes issues de l'Annuaire au lieu de noms saisis à la main. Les comptes Keycloak peuvent être rattachés à une fiche pour retrouver automatiquement les bons droits et le bon profil.
- **Rapprochement Annuaire ↔ PretGo et Annuaire ↔ FabTrack.** Des outils de correspondance proposent les liens entre les comptes des applications et les fiches de l'Annuaire, avec des règles de tri claires : un doute reste une proposition à confirmer par un humain, jamais un rattachement silencieux.
- **Ambiances de FabHome.** Le lanceur propose plusieurs ambiances d'affichage pour adapter son apparence à l'atelier ou à l'écran utilisé.
- **Un lanceur et un centre de contrôle complets.** Le centre de contrôle gère le canal stable ou bêta, le domaine public, l'installation et le branchement de Keycloak, les sauvegardes vérifiées, le compte de secours local et la santé de la suite, sans ligne de commande.
- **Une installation neuve simplifiée.** Les secrets sont créés automatiquement dans le fichier d'environnement, le démarrage direct en Python est documenté, le choix du canal est proposé dès le lanceur et la première installation se fait en suivant un guide unique.
- **Bascule vers la stable fiabilisée.** Le retour de la bêta vers la stable vérifie correctement FabInventory et ne s'annule plus à tort. Le déroulé complet pour le serveur du lycée (sauvegardes, mise à jour, bascule, Keycloak, contrôles et retour arrière) est dans [`docs/DEPLOIEMENT-STABLE-LYCEE.md`](docs/DEPLOIEMENT-STABLE-LYCEE.md).
- **Sauvegarde des comptes Keycloak complète.** L'export du realm écrit maintenant `realm-export.json` à côté de `base.sql` avec Keycloak 26 ; le bouton « Sauvegarder les comptes » et les snapshots protègent le realm, les clients et les comptes.
- **Erreurs des applications vers GlitchTip.** Les cinq applications envoient leurs erreurs non gérées à GlitchTip, projet par projet, avec un filtre durci pour ne pas transmettre les noms, mots de passe ou secrets ; la DSN reste dans la configuration du serveur, jamais dans le code.
- **Plafond et rotation des journaux Docker.** Chaque conteneur plafonne ses journaux (`json-file`, 3 fichiers de 10 ou 20 Mo) pour éviter de saturer le disque.
- **Sauvegardes étendues aux outils de diagnostic.** Les snapshots protègent aussi GlitchTip (PostgreSQL), Healthchecks (SQLite) et Beszel ; le bouton de sauvegarde GlitchTip garde les sept derniers dumps et les Compose des cinq outils sont versionnés dans le dépôt pour pouvoir les rejouer.

## Documentation

- [INSTALLATION-NEUVE.md](INSTALLATION-NEUVE.md) — installer la suite de zéro, étape par étape
- [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md) — préparation d'un serveur Ubuntu
- [`docs/APPLICATIONS.md`](docs/APPLICATIONS.md) — rôle et périmètre de chaque application
- [`docs/IDENTITY.md`](docs/IDENTITY.md) — identité, lecture libre, écriture authentifiée et secours local
- [`docs/KEYCLOAK.md`](docs/KEYCLOAK.md) — Keycloak du lanceur, realm, comptes et branchement des applications
- [`docs/MODES-INSTALLATION.md`](docs/MODES-INSTALLATION.md) — identification et exposition : les combinaisons possibles
- [`docs/RECUPERATION_ADMIN.md`](docs/RECUPERATION_ADMIN.md) — réinitialiser le compte de secours et révoquer les sessions
- [`docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md`](docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md) — règles de tri et de rapprochement de l'Annuaire
- [`docs/ANNUAIRE-CHAMPS-LIES.md`](docs/ANNUAIRE-CHAMPS-LIES.md) — champs liés entre l'Annuaire, PretGo et FabTrack
- [`docs/ANNUAIRE_SYNC_PRETGO.md`](docs/ANNUAIRE_SYNC_PRETGO.md) — synchronisation de l'annuaire PretGo
- [`docs/FABINVENTORY_FONCTIONNEMENT.md`](docs/FABINVENTORY_FONCTIONNEMENT.md) — fonctionnement de l'inventaire informatique
- [`docs/RESTAURATION_RUNBOOK.md`](docs/RESTAURATION_RUNBOOK.md) — sauvegarde, restauration et reprise
- [`docs/AUDIT-ETAT-INSTALLATION.md`](docs/AUDIT-ETAT-INSTALLATION.md) — état d'installation, outils de diagnostic, sondes et réparations
- [`outils/README.md`](outils/README.md) — gabarits Compose des outils de diagnostic et rejeu d'installation
- [`docs/DEPLOIEMENT-STABLE-LYCEE.md`](docs/DEPLOIEMENT-STABLE-LYCEE.md) — déployer la nouvelle stable au lycée avec les données de la bêta
- [`docs/ACCES_TLS.md`](docs/ACCES_TLS.md) — accès HTTPS et certificats
- [`docs/CANAL_BETA.md`](docs/CANAL_BETA.md) — canal bêta d'essai, ports et retour au stable
- [`docs/STYLE-FABSUITE.md`](docs/STYLE-FABSUITE.md) — charte graphique et composants communs
- [`docs/captures/version-stable/README.md`](docs/captures/version-stable/README.md) — captures de la version stable et leur reproduction
- [`docs/POSTE-SECOURS.md`](docs/POSTE-SECOURS.md) — page de secours locale des postes kiosque FabBoard et PretGo
- [`docs/captures/2026-12-29-poste-secours/README.md`](docs/captures/2026-12-29-poste-secours/README.md) — captures avant/après et retour automatique de la page de secours
- [`docs/captures/2026-12-29-chargement-lanceur/README.md`](docs/captures/2026-12-29-chargement-lanceur/README.md) — captures avant/après de l'écran de chargement du lanceur
- [`docs/captures/2026-12-30-rafraichissement-cartes-fabhome/README.md`](docs/captures/2026-12-30-rafraichissement-cartes-fabhome/README.md) — captures avant/après du rafraîchissement automatique des cartes du lanceur FabHome

## Contribuer et signaler un problème

Pour proposer une amélioration ou corriger un défaut, lisez [`CONTRIBUTING.md`](CONTRIBUTING.md) et ouvrez une **issue** sur [github.com/fablabloritz-coder/Fablab-Suite/issues](https://github.com/fablabloritz-coder/Fablab-Suite/issues) en décrivant le problème et la version concernée. Pour une faille de sécurité, n'ouvrez pas d'issue publique : suivez [`SECURITY.md`](SECURITY.md) (signalement privé GitHub).

## Licence

Projet distribué sous licence **MIT**. Voir [LICENSE](LICENSE).
