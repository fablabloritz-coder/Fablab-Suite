# Installation neuve de la FabLab Suite

Ce guide décrit comment installer la FabLab Suite sur une machine neuve, puis comment ouvrir une première session. Il couvre la méthode recommandée (serveur Ubuntu piloté par le centre de contrôle), le démarrage local avec Docker et le démarrage direct en Python.

Pour une installation sur serveur Ubuntu avec toutes les commandes de secours, voir aussi [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md).

## 1. Prérequis

- **Méthode recommandée** : un serveur Ubuntu avec un compte utilisateur et une connexion réseau ; un poste Windows avec PowerShell et Python 3 pour lancer le centre de contrôle.
- **Docker local** : Docker Desktop actif sous Windows, ou Docker avec le plugin Compose sous Linux, et Python 3.10 ou plus.
- **Python direct** : Python 3.10 ou plus (3.12 recommandé) et `venv`.
- **Accès par nom de domaine** : un DNS, un reverse proxy et un certificat public (voir [`docs/ACCES_TLS.md`](docs/ACCES_TLS.md)).

Les applications utilisent par défaut les ports 3001 (FabHome en Docker), 5555 (FabTrack), 5000 (PretGo), 5580 (FabBoard), 5590 (FabInventory) et 8080 pour la console locale de Keycloak. Le canal bêta d'essai utilise les mêmes ports augmentés de 100.

## 2. Méthode recommandée : serveur Ubuntu et centre de contrôle

### Préparer le serveur

Le serveur Ubuntu doit être allumé, relié au réseau et accessible avec son compte utilisateur. Le centre de contrôle peut vous guider pour installer une clé SSH et poser un raccourci sur le bureau ; il installe aussi les prérequis Docker si nécessaire.

### Lancer le centre de contrôle depuis Windows

Ouvrez PowerShell et collez cette commande :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/main/run_fabsuite_ssh.ps1')))"
```

Le lanceur est téléchargé dans `%LOCALAPPDATA%\FabSuite\ssh-gui`, réutilise son cache aux lancements suivants et ouvre le centre de contrôle dans Edge ou Chrome en mode application. Ajoutez `-Update` à la fin de la commande pour forcer son téléchargement.

### Suivre les écrans

1. **Choisir le serveur** ou le mode local. Le choix **stable** installe la branche `main` ; le choix **bêta** prépare un espace séparé avec des ports augmentés de 100, sans toucher à une installation stable.
2. **Installer** : le centre de contrôle copie la suite sur le serveur, crée les secrets, construit et démarre les cinq applications, puis les enregistre dans FabHome.
3. **Choisir la connexion** : le mode simple propose « Un compte pour tout le monde (recommandé) », qui installe et branche Keycloak pour les cinq applications. Le compte admin local de chaque application reste le secours si Keycloak ne répond pas.
4. **Régler le domaine** si les applications doivent être accessibles par un nom public ; sinon elles restent accessibles sur le réseau local.
5. **Noter le premier compte** : si aucun mot de passe n'est fourni, le compte partagé `admin` du realm Keycloak démarre avec un mot de passe temporaire et demande son changement à la première connexion. Le mot de passe n'est affiché qu'une fois.

Le guide manuel équivalent, sans interface graphique, est décrit dans [INSTALL_UBUNTU.md](INSTALL_UBUNTU.md).

## 3. Démarrage rapide local avec Docker

Depuis un clone du dépôt :

```bash
cp .env.example .env
python scripts/ensure_secret_key.py .env
python scripts/ensure_pretgo_token.py .env
docker compose up -d --build
```

Sous Linux, remplacez `python` par `python3` si besoin. Les deux scripts écrivent `FLASK_SECRET_KEY` et `PRETGO_API_TOKEN` dans `.env` s'ils manquent ; une valeur déjà présente est conservée et rien n'est affiché.

Le démarrage crée les conteneurs des cinq applications et l'agent de mot de passe `suite-admin`. Keycloak se lance séparément avec le profil dédié (`keycloak/docker-compose.keycloak.yml`) ; le centre de contrôle s'en charge, ou vous pouvez utiliser les commandes du helper décrites dans [`docs/KEYCLOAK.md`](docs/KEYCLOAK.md).

Accès local :

- FabHome : `http://localhost:3001`
- FabTrack : `http://localhost:5555`
- PretGo : `http://localhost:5000`
- FabBoard : `http://localhost:5580`
- FabInventory : `http://localhost:5590`

Pour tester le canal bêta en local, clonez la branche `beta` avant ces étapes : `git clone --branch beta <dépôt>`. Les ports restent ceux du compose racine ; l'installation serveur bêta utilise les ports +100 (voir [`docs/CANAL_BETA.md`](docs/CANAL_BETA.md)).

## 4. Démarrage direct en Python

Ce chemin sert au développement ou au diagnostic, sans Docker.

```bash
python3 -m venv .venv
.venv/bin/pip install -r FabTrack/requirements.txt -r FabBoard/requirements.txt \
  -r PretGo/requirements.txt -r FabHome/requirements.txt \
  -r FabInventory/FabInventory/requirements.txt
```

Activez l'environnement (`.venv/bin/activate` sous Linux/macOS, `.venv\Scripts\activate` sous Windows). Les applications ne lisent pas `.env` automatiquement : chargez les variables dans le shell avant de les lancer (`set -a; . ./.env; set +a` sous Linux/macOS, ou `$env:FLASK_SECRET_KEY = "..."` sous PowerShell).

| Application | Commande depuis la racine | Port local | Variables utiles | Données locales |
|---|---|---|---|---|
| FabHome | `cd FabHome && python app.py` | 3000 (`PORT`, `FABHOME_APP_PORT` prioritaire) | `FABHOME_DATA`, `FABHOME_DB`, `FABHOME_SECRET` (sinon clé dans `secret_key.txt`) | `FabHome/data/` |
| FabTrack | `cd FabTrack && python app.py` | 5555 fixe | `FLASK_SECRET_KEY`, `FABHOME_URL`, `PRETGO_API_TOKEN` | `FabTrack/data/` et `FabTrack/static/uploads/` |
| PretGo | `cd PretGo && python app.py` | 5000 fixe | `FLASK_SECRET_KEY`, `FABHOME_URL`, `PRETGO_API_TOKEN` | `PretGo/data/` et `PretGo/static/uploads/materiel/` |
| FabBoard | `cd FabBoard && python app.py` | 5580 (`FABBOARD_PORT` ; `PORT` ignoré) | `FABTRACK_URL`, `PRETGO_URL`, `PRETGO_API_TOKEN` | `FabBoard/data/` |
| FabInventory | `cd FabInventory/FabInventory && DB_PATH=./data/fabinventory.db UPLOAD_FOLDER=./data/uploads SECRET_KEY="$FLASK_SECRET_KEY" PORT=5590 python app.py` | 5590 (`PORT`) | `SECRET_KEY` (32 caractères minimum), `ADMIN_PASSWORD` optionnel | chemins fixés par `DB_PATH` et `UPLOAD_FOLDER` |

Précisions :

- `DB_PATH` et `UPLOAD_FOLDER` ne sont lues que par FabInventory. Sans elles, FabInventory vise `/data/fabinventory.db` et `/data/uploads`, chemins du conteneur, et échoue en local.
- FabInventory lit `SECRET_KEY`, pas `FLASK_SECRET_KEY` : recopiez la valeur de `.env` (`export SECRET_KEY="$FLASK_SECRET_KEY"` sous Linux/macOS, `$env:SECRET_KEY` sous PowerShell).
- FabTrack et PretGo gardent leurs ports fixes 5555 et 5000 en direct. FabHome écoute sur 3000 en direct et 3001 via Docker.
- Pour que les applications se joignent en direct : `FABHOME_URL=http://127.0.0.1:3000`, `FABTRACK_URL=http://127.0.0.1:5555`, `PRETGO_URL=http://127.0.0.1:5000`.
- Les données de FabTrack, PretGo et FabBoard restent dans leur dossier `data/` local ; aucun `DB_PATH` n'est lu par ces trois applications.

## 5. Première connexion

Chaque application a sa page de connexion sur `/admin/login`. Avec Keycloak configuré et joignable, seul le bouton « Se connecter avec FabDesk (Keycloak) » est proposé, même à la première connexion.

- **Keycloak configuré, joignable** : cliquez sur le bouton Keycloak et connectez-vous avec votre compte du realm `fabsuite`. Le compte partagé `admin` sert aux applications ; son mot de passe temporaire doit être changé à la première connexion s'il n'a pas été fourni à l'installation. La console d'administration Keycloak utilise le compte `kcadmin`, distinct.
- **Keycloak non configuré** : la page affiche « Keycloak non configuré » et le formulaire de secours si un compte local a été réglé. Pour le régler, utilisez la carte « Compte de secours » du centre de contrôle ou `suite_admin.py`.
- **Keycloak injoignable** : le formulaire local revient automatiquement avec le bandeau « Mode secours ». Le mode normal revient dès que Keycloak répond.

L'administration sert à configurer les applications (paramètres, comptes, catalogue, sauvegardes). Elle ne bloque pas l'usage courant : la saisie, la consultation et l'affichage TV restent accessibles sans connexion, sauf FabInventory, outil interne.

Si vous êtes perdu : [`docs/IDENTITY.md`](docs/IDENTITY.md), [`docs/KEYCLOAK.md`](docs/KEYCLOAK.md) et [`docs/RECUPERATION_ADMIN.md`](docs/RECUPERATION_ADMIN.md).

## 6. Vérifier que tout fonctionne

- Ouvrez `http://<serveur>:3001` pour FabHome : les tuiles des quatre applications doivent afficher leur version.
- Vérifiez chaque application sur son port : FabTrack `:5555`, PretGo `:5000`, FabBoard `:5580`, FabInventory `:5590`.
- Sur FabHome, l'écran **Annuaire** liste les personnes ; la page **Profil** ou le sélecteur de compte permet de vérifier le rattachement d'un compte Keycloak à une fiche.
- Depuis le centre de contrôle, la carte **Santé de la suite** signale les conteneurs arrêtés, sauvegardes manquantes ou sources non enregistrées, avec l'action à lancer.

## 7. Sauvegardes

Créez un premier snapshot après l'installation :

```bash
./fabsuite-ubuntu.sh backup
./fabsuite-ubuntu.sh verify --all
```

Les snapshots sont écrits dans `$HOME/backup-fabsuite/suite-AAAA-MM-JJ-HHMMSS` (surchargeable avec `FABSUITE_BACKUP_DIR`). Ils contiennent les bases SQLite, les fichiers déposés, la configuration des cinq applications et, si Keycloak est installé, la base PostgreSQL et le realm. La restauration et la reprise sont décrites dans [`docs/RESTAURATION_RUNBOOK.md`](docs/RESTAURATION_RUNBOOK.md).

## 8. Dépannage rapide

- **`FLASK_SECRET_KEY is missing`** : relancez `python scripts/ensure_secret_key.py .env`, puis `docker compose up -d --build`.
- **FabInventory ne démarre pas en direct** : vérifiez que `DB_PATH`, `UPLOAD_FOLDER` et `SECRET_KEY` sont définis (voir le tableau ci-dessus).
- **Une application affiche « Keycloak non configuré »** : dans le centre de contrôle, ouvrez la carte **Connexion (Keycloak)**, installez ou réparez Keycloak, puis cliquez sur **Brancher les applications** et redémarrez la suite.
- **Keycloak ne répond pas** : la connexion locale de secours reste disponible ; le mode normal revient automatiquement au rétablissement du service.
- **Connexion refusée après Keycloak** : vérifiez que le compte existe dans le realm `fabsuite` et que l'URL de retour de l'application est déclarée (bouton **Réparer** ou **Brancher les applications**).
- **Mot de passe de secours oublié** : [`docs/RECUPERATION_ADMIN.md`](docs/RECUPERATION_ADMIN.md) ou carte **Compte de secours** du centre de contrôle.

Autres guides : [`docs/MODES-INSTALLATION.md`](docs/MODES-INSTALLATION.md), [`docs/APPLICATIONS.md`](docs/APPLICATIONS.md) et [`docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md`](docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md).
