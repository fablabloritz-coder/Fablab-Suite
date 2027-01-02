# FabBoard

<img width="520" height="520" alt="logo fabboard" src="https://github.com/user-attachments/assets/b806fd6c-6712-4771-accc-bd4646e1ea89" />


**Dashboard TV temps réel pour Fablab** — Affiche statistiques, météo et état des machines sur un écran dédié via un système de slides configurables.

> **Monorepo** : FabBoard est développé et publié dans [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite). Le dépôt racine fournit le déploiement Docker unifié, la CI, les tests de contrat et les notes de version des cinq applications.

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-green?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-local-lightgrey?logo=sqlite&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-purple?logo=bootstrap&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-blue?logo=docker&logoColor=white)

---

## 📋 Présentation

FabBoard transforme n'importe quel écran TV en tableau de bord interactif pour votre Fablab. Il agrège les données de **Fabtrack** (consommations machines), de la **météo** (Open-Meteo) et de **PretGo**, et affiche le tout dans un diaporama plein écran entièrement configurable.

### Fait partie de la FabLab Suite

| Application | Description | Port |
|---|---|---|
| **[FabHome](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabHome)** | Hub central — portail et dashboard | 3001 |
| **[PretGo](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/PretGo)** | Gestion de prêts de matériel | 5000 |
| **[Fabtrack](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/Fabtrack)** | Suivi des consommations machines | 5555 |
| **FabBoard** | Dashboard TV temps réel | 5580 |
| **[FabInventory](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabInventory/FabInventory)** | Inventaire IT des masters | 5590 |

Les applications restent **indépendantes** — chacune peut tourner seule avec son propre Docker. FabBoard se connecte en lecture seule à l'API de Fabtrack et, pour les widgets Pronote, à l'API de PretGo. Le dépôt canonique et le déploiement unifié sont dans le monorepo [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite).

---

## ✨ Fonctionnalités

### Système de slides
- Éditeur visuel de slides avec 18 gabarits (grilles jusqu'à 4×2 ou 3×3, blocs asymétriques, barre latérale et gabarit « Mural » : grand panneau Missions à gauche, Heure, Météo et Dépendances externes à droite ; bouton « Mural » dans l'éditeur pour l'ajouter en un clic, slide par défaut des nouvelles installations)
- Largeur des colonnes et hauteur des lignes ajustables à la souris dans l'aperçu, par slide, avec réinitialisation en un clic
- Widgets assignables par glisser-déposer
- Durée d'affichage individuelle par slide (5s à 5min)
- Fond personnalisable par slide (couleur ou image)
- Diaporama plein écran optimisé TV (1920×1080)
- **Double écran** : chaque slide est affectée à l'écran 1 (`/`) ou à l'écran 2 (`/ecran/2`) ; chaque fenêtre garde son propre cycle de slides et ses propres widgets. L'ordre des slides reste global et les slides existantes restent sur l'écran 1.

### Widgets disponibles

| Widget | Description |
|---|---|
| **Horloge** | Heure, date, semaine |
| **Compteurs Fabtrack** | Total interventions, filament 3D (kg), surface découpe (m²), feuilles imprimées — couleurs distinctes par métrique |
| **Statistiques Fabtrack** | Répartition par type d'activité avec barres colorées |
| **Activités récentes** | Dernières consommations Fabtrack avec couleur par type d'activité |
| **Dépendances externes** | Missions Fabtrack qui dépendent d'un autre service (CMIL, rectorat…), regroupées par service avec échéance et dernière étape ; liste de services filtrable par widget |
| **Tournée du jour** | Tournée Pronote du jour exposée par PretGo : arrêts, horaires, salles, élèves, compteur et bandeau de sélection partielle (masqué par défaut) |
| **Menu de la semaine** | Menus de la semaine en cours exposés par PretGo : midi et soir, jour courant, allergènes et labels qualité (masqué par défaut) |
| **Météo** | Température, icône, description, humidité, vent (Open-Meteo, sans clé API) |
| **Image** | Affichage d'image uploadée (contain/cover/fill) |
| **Texte libre** | Texte HTML personnalisé |

### Personnalisation TV
- **Deux skins sélectionnables** dans *Paramètres → Skin du tableau de bord* : **Pundus** (papier ochre, cartes crème, contours encre épais à coins imparfaits, en-têtes en ruban crème, badges colorés à pastille, gros titres manuscrits, grain de papier et mascotte en filigrane discret) et **Classique** (rendu stable de la refonte 3.49–3.50, `static/css/refonte.css`). Le skin Pundus ajoute `static/css/fabboard-tokens.css` (variables) puis `static/css/pundus.css` (composants), préfixé par `[data-fb-skin="pundus"]` : le skin Classique reste intact.
- **Variables CSS à trois niveaux** : niveau global/thème (rampes clair et sombre, espacements, tailles de police, traits, rayons, ombres, durées, empilement, grain, mascotte), niveau skin (rôles papier, ruban, badge, ombre, page) et niveau widget (taille `tuile` / `large` / `plein` / `murale`, thème clair ou sombre du widget, accent de catégorie par `data-fond` ou par type de widget). `pundus.css` ne contient aucune couleur ni mesure de composant en dur.
- **Thèmes clair et sombre complets** construits sur les mêmes variables, pour la page et pour chaque widget ; contrastes texte/fond et texte/panneau vérifiés ≥ 4,5:1 sur les dix catégories dans les deux thèmes.
- **Polices embarquées** : Luckiest Guy, Inter Tight et Inter, fichiers woff2 locaux dans `static/fonts/` avec leurs licences — aucun appel à Google Fonts. **Thème clair ou sombre par widget** (clair par défaut pour tout nouveau widget, sombre réglable widget par widget).
- **Échelle par widget** (0,50 à 4, pas de 0,05) — adapte la taille des textes et des composants de la carte, quelle que soit la taille de la tuile.
- **Couleur de fond par widget** : Neutre (papier) ou l'un des dix accents — production (bleu #43b6e6), planning (ambre #f7c64a), parc (menthe #2cb98a), accueil (sarcelle #35c2b0), rouge (#ee5b57), rose (#ef86b0), violet (#a98bf2), orange (#f29a52), brun (#bf8a63), ardoise (#8ea2b8). Sur un fond accent, texte, icônes et filets passent à l'encre foncée dans un voile clair 35 % ; contrastes vérifiés ≥ 4,5:1 (WCAG AA).
- **Réglages communs à tous les widgets** dans un ordre fixe : Intitulé, Couleur de fond, Affichage (Clair/Sombre), Échelle, Source de données (si le widget lit une appli), Rafraîchissement en secondes (0 = celui de la page).
- **Missions** : bandeau des missions chaudes (1 à 3) et tableau du reste, panneau de détail en rotation (8 s par mission, compteur « DÉTAIL · MISSION n SUR x »), rotation non réinitialisée si la liste n'a pas changé, détail masqué si la tuile est trop étroite. Le réglage propre « Fond du widget » de l'Horloge et du Timer est retiré (leurs images de fond sont conservées).
- **Mode sombre ou clair** global, optimisé pour écran TV
- **Orientation par écran** : paysage, portrait (rotation 90°) ou portrait inversé (-90°), réglable dans *Paramètres → Écrans*. La rotation est faite par FabBoard, l'écran reste en paysage côté système ; elle s'applique aussi à l'écran de pause et aux widgets « page web ». Le changement prend effet au rechargement de l'écran.
- Les emplacements non assignés sont automatiquement transparents

### Sources de données
- **Fabtrack** : connexion automatique via API REST, synchronisation configurable
- **PretGo** : tournée du jour et menus de la semaine en lecture seule, via le jeton partagé `PRETGO_API_TOKEN`
- **Open-Meteo** : météo gratuite par ville (pas de clé API requise)
- **Repetier Server / PrusaLink** : état des imprimantes 3D (prévu)
- Auto-refresh configurable (10s à 5min) + bouton de re-synchronisation forcée
- Statut de connexion visible avec badge OK/Erreur/Jamais testé

---

## 🚀 Déploiement

### Option A — Docker (recommandé)

#### Déploiement individuel (FabBoard seul)

**Prérequis :** [Docker Desktop](https://docs.docker.com/get-docker/) (Windows/macOS) ou Docker Engine (Linux).

```bash
git clone https://github.com/fablabloritz-coder/FabBoard.git
cd FabBoard
cp .env.example .env        # ajustez FABBOARD_PORT si besoin
docker compose up -d --build
```

- Application : `http://localhost:5580` (ou le port configuré dans `.env`)
- Données persistées : `./docker-data/data` (SQLite)

#### Déploiement complet (toute la FabLab Suite)

Un `docker-compose.yml` unifié est disponible à la racine du dépôt parent. Il orchestre FabHome, Fabtrack, PretGo et FabBoard en une seule commande :

```bash
# Cloner tous les dépôts dans un même dossier
mkdir ~/fablab && cd ~/fablab
git clone https://github.com/fablabloritz-coder/FabHome.git
git clone https://github.com/fablabloritz-coder/PretGo.git
git clone https://github.com/fablabloritz-coder/Fabtrack.git
git clone https://github.com/fablabloritz-coder/FabBoard.git

# Copier et configurer les variables
cp .env.example .env   # ajustez les ports si besoin

# Lancer toute la suite (ou une app : docker compose up -d --build fabboard)
docker compose up -d --build
```

> **Note Linux** : si vous avez une erreur de permissions Docker, ajoutez votre utilisateur au groupe : `sudo usermod -aG docker $USER && newgrp docker`

#### Accès aux applications

| Application | URL |
|---|---|
| FabHome | `http://IP_SERVEUR:3001` |
| PretGo | `http://IP_SERVEUR:5000` |
| Fabtrack | `http://IP_SERVEUR:5555` |
| FabBoard | `http://IP_SERVEUR:5580` |

Pour trouver l'IP du serveur : `hostname -I | awk '{print $1}'`

#### Interconnexion FabBoard ↔ Fabtrack

- En déploiement **unifié** (suite complète) : FabBoard utilise `http://host.docker.internal:5555` automatiquement.
- En déploiement **individuel** : dans FabBoard → Paramètres → Sources, ajoutez une source Fabtrack avec `http://IP_SERVEUR:5555`.

#### Variables d'environnement

| Variable | Description | Défaut |
|---|---|---|
| `FLASK_SECRET_KEY` | Clé secrète Flask (recommandé en production) | Générée automatiquement |
| `TZ` | Fuseau horaire | `Europe/Paris` |
| `FABTRACK_URL` | URL de Fabtrack pour le bootstrap automatique | `http://host.docker.internal:5555` |
| `FABSUITE_PRONOTE_ENABLED` | Active l'intégration Pronote et le widget Tournée (`0` par défaut ; mettre `1` puis redémarrer pour réactiver) | `0` |
| `FABSUITE_MENU_SEMAINE_ENABLED` | Réaffiche en plus le widget Menu de la semaine, avec `FABSUITE_PRONOTE_ENABLED=1` (`0` par défaut ; Pronote clos le 16/12/2026) | `0` |
| `PRETGO_URL` | URL de l'API PretGo (tournée et menus) | `http://localhost:5000` en local, `http://host.docker.internal:5000` en Docker isolé, `http://pretgo:5000` en compose racine |
| `PRETGO_API_TOKEN` | Jeton partagé des API inter-apps PretGo ; généré automatiquement dans le `.env` racine en déploiement suite (vide = widgets indisponibles) | vide / généré |
| `FABBOARD_PRETGO_CACHE_TTL` | Durée du cache serveur des réponses PretGo, en secondes (`0` = désactivé) | `60` |
| `FABBOARD_PRETGO_STALE_TTL` | Durée maximale de conservation de la dernière donnée connue, en secondes | `86400` |
| `FABBOARD_PRETGO_TIMEOUT` | Délai maximal d'un appel PretGo, en secondes | `3` |

En déploiement suite, **aucune saisie manuelle n'est nécessaire** :
`fabsuite-ubuntu.sh` (installation/mise à jour) ou
`scripts/ensure_pretgo_token.py` (compose local) génère le jeton une seule fois
dans le `.env` racine partagé avec PretGo. Laissez la ligne vide dans les
fichiers d'exemple et ne le fabriquez pas à la main. Une valeur existante n'est
**jamais** remplacée ; pour une rotation volontaire, modifiez-la puis redémarrez
PretGo et FabBoard avec le même `.env` (la valeur est respectée au prochain
`install`/`update`).

Sans jeton, FabBoard démarre normalement, écrit un avertissement dans le
journal et affiche les widgets Tournée du jour / Menu de la semaine en état
indisponible ; les autres widgets et le dashboard continuent de fonctionner.

#### Connexion unique FabDesk (OIDC)

FabBoard partage le socle OIDC commun (`fabsuite_core/oidc_routes.py`) :
`/oidc/login` (PKCE S256, `state`, `nonce`), `/oidc/callback`, session,
déconnexion vers le fournisseur, bandeau « Mode secours » et connexion locale
de secours quand Keycloak ne répond pas. Sans configuration OIDC complète, le
mode local reste inchangé et les routes `/oidc/*` répondent 404.

En Docker, le service reçoit `FABSUITE_OIDC_ENABLED`, `FABSUITE_OIDC_ISSUER`,
`FABSUITE_OIDC_CLIENT_ID` (depuis `FABBOARD_OIDC_CLIENT_ID`),
`FABSUITE_OIDC_CLIENT_SECRET` (depuis `FABBOARD_OIDC_CLIENT_SECRET`, avec repli
sur `FABSUITE_OIDC_CLIENT_SECRET`) et `FABSUITE_OIDC_REDIRECT_URL` (depuis
`FABBOARD_OIDC_REDIRECT_URL`). Le bouton « Brancher les applications » du
lanceur règle ces valeurs côté serveur, sans afficher ni journaliser le secret.
FabBoard n'a aucune colonne d'auteur ou de « modifié par » : aucune n'est
inventée.

#### Mise a jour / arret / relance (procedures precises)

##### A. FabBoard seul (docker-compose individuel)

Mise a jour :

```bash
cd /chemin/vers/FabBoard
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Arret :

```bash
cd /chemin/vers/FabBoard
docker compose stop
```

Relance sans rebuild :

```bash
cd /chemin/vers/FabBoard
docker compose start
```

Redemarrage complet :

```bash
cd /chemin/vers/FabBoard
docker compose restart
```

##### B. Suite complete (PretGo + Fabtrack + FabBoard)

Mise a jour des 3 applications :

```bash
cd ~/fablab
git -C PretGo pull --ff-only origin main
git -C Fabtrack pull --ff-only origin main
git -C FabBoard pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Arret des 3 applications :

```bash
cd ~/fablab
docker compose stop
```

Relance des 3 applications :

```bash
cd ~/fablab
docker compose start
```

Redemarrage des 3 applications :

```bash
cd ~/fablab
docker compose restart
```

Diagnostic rapide :

```bash
cd ~/fablab
docker compose ps
docker logs --tail=120 fabboard
docker logs --tail=120 fabtrack
docker logs --tail=120 pretgo
```

En cas de conflit `container name ... already in use` :

```bash
docker stop fabboard 2>/dev/null || true
docker rm fabboard
cd /chemin/vers/FabBoard
docker compose up -d --build
```

Depannage : applications inaccessibles depuis le navigateur

1. Verifier l'etat des conteneurs :

```bash
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" | egrep "fabboard|fabtrack|pretgo"
```

2. En cas de conflit de nom, nettoyer puis relancer :

```bash
docker stop fabboard fabtrack pretgo 2>/dev/null || true
docker rm fabboard fabtrack pretgo 2>/dev/null || true
```

3. Choisir un seul mode de deploiement :

```bash
# Mode stack unique
cd ~/fablab
docker compose up -d --build

# Ou mode applications separees
cd /chemin/vers/Fabtrack && docker compose up -d --build
cd /chemin/vers/FabBoard && docker compose up -d --build
```

4. Verifier les logs et la reponse locale serveur :

```bash
docker logs --tail=120 fabtrack
docker logs --tail=120 fabboard
curl -I http://127.0.0.1:5555
curl -I http://127.0.0.1:5580
```

5. Si local OK mais acces distant KO, verifier le firewall :

```bash
sudo ufw allow 5555/tcp
sudo ufw allow 5580/tcp
sudo ufw status
```

#### Sauvegarde

Les données sont dans des volumes Docker nommés. Pour sauvegarder :

```bash
# Localiser les volumes
docker volume inspect fablab_fabboard-data

# Ou utiliser les fonctions de sauvegarde intégrées de chaque application
```

Chaque application propose aussi un export/import de sa base de données via son interface web.

---

### Option B — Windows (alternative, sans Docker)

> Pour les environnements sans Docker. Python 3.10+ requis.

```bash
# Double-cliquez sur start.bat
# — libère le port 5580 si occupé
# — installe l'environnement virtuel si nécessaire
# — lance le serveur et ouvre le navigateur
```

Ou manuellement :

```bash
git clone https://github.com/fablabloritz-coder/FabBoard.git
cd FabBoard
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate   # macOS/Linux
pip install -r requirements.txt
python start.py
```

L'application est accessible sur **http://localhost:5580**.

#### 📺 Écran mural kiosque et page de secours locale

Pour l'écran mural sans clavier, `ecran_kiosque.bat` ouvre FabBoard en mode
kiosque et affiche une page de secours locale aux couleurs de FabBoard
(violet, 📺) si le serveur ne répond pas. Le poste réessaie tout seul et
revient dans FabBoard dès que le serveur répond, sans touche à presser ; le
`.bat` relance le poste s'il tombe. Ajustez l'adresse du serveur en tête du
fichier (`URL_SERVEUR`) ou passez-la en argument (écran 2 :
`http://servlefchr:5580/ecran/2/`). Détail :
[`docs/POSTE-SECOURS.md`](../docs/POSTE-SECOURS.md).

---

## 📁 Structure du projet

```
FabBoard/
├── app.py                  # Application Flask + API REST
├── models.py               # Schéma SQLite, migrations, seed
├── sync_worker.py          # Worker de synchronisation des sources externes
├── start.py                # Script de démarrage (dev)
├── start.bat               # Lancement Windows (kill port + venv + serveur)
├── Dockerfile              # Image Docker (Python 3.11-slim + Waitress)
├── docker-compose.yml      # Docker Compose individuel
├── requirements.txt        # Dépendances Python
├── data/                   # Base SQLite (générée automatiquement)
├── static/
│   ├── css/
│   │   ├── style.css       # Styles configuration/paramètres
│   │   ├── dashboard.css   # Styles TV (widgets, échelle, polices, urgence)
│   │   └── slides.css      # Styles éditeur de slides
│   ├── js/
│   │   ├── dashboard.js    # FabBoardStore + cycle slides + rendu widgets
│   │   ├── parametres.js   # Gestion sources + paramètres
│   │   ├── slides.js       # Éditeur de slides CRUD
│   │   └── utils.js        # Utilitaires partagés
│   ├── img/                # Images statiques
│   └── manifest.webmanifest # PWA manifest
└── templates/
    ├── base.html            # Layout principal
    ├── dashboard.html       # Page TV plein écran
    ├── parametres.html      # Configuration sources + réglages
    ├── slides.html          # Éditeur de slides
    ├── test_api.html        # Page de debug API
    └── widgets/             # Templates individuels des widgets
        ├── horloge.html
        ├── compteurs.html
        ├── fabtrack_stats.html
        ├── activites.html
        ├── meteo.html
        └── image.html
```

---

## 🏗️ Architecture technique

### Stack

| Composant | Technologie |
|---|---|
| Backend | Flask 3.1 (Python) + Waitress (WSGI production) |
| Base de données | SQLite 3 (WAL mode) |
| Frontend | Bootstrap 5.3 + Bootstrap Icons + Vanilla JS ES6 |
| Synchronisation | Thread daemon (sync_worker) polling toutes les 10s |
| Météo | Open-Meteo API (gratuit, sans clé) |
| Conteneurisation | Docker + Docker Compose |

### Flux de données

```
Sources externes                  FabBoard
┌─────────────┐     sync_worker    ┌──────────────────┐
│  Fabtrack   │────────────────────│  sources_cache    │
│  API REST   │   (poll 10s)       │  (SQLite)         │
├─────────────┤                    ├──────────────────┤
│  Open-Meteo │────────────────────│  /api/dashboard/  │──→ FabBoardStore (JS)
│  API        │   (direct fetch)   │      data         │        │
└─────────────┘                    │  /api/meteo       │        ▼
                                   └──────────────────┘    fabboard:refresh
                                                               (CustomEvent)
                                                               │
                                                               ▼
                                                        Widgets HTML
                                                        (re-render)
```

### Sync Worker

Le `sync_worker.py` tourne en tâche de fond (daemon thread) et :
1. Toutes les 10s, vérifie chaque source active
2. Si `derniere_sync + sync_interval_sec < maintenant` → fetch les données
3. Cache le résultat dans `sources_cache` (SQLite)
4. L'API sert les données depuis le cache (avec fallback direct si cache vide)

---

## 🔐 Accès : affichage public, réglages admin

- **Affichage TV public, sans compte, en lecture seule.** `/`, `/ecran/<n>`, les
  fichiers statiques et les lectures d'affichage (configuration minimale,
  slides publiées, thème, bandeau d'état, données du dashboard et des widgets,
  météo, rendu des widgets, proxies FabTrack/PretGo) restent accessibles à un
  visiteur anonyme. Le rafraîchissement automatique continue de fonctionner.
- **Réglages réservés au compte admin de la suite.** Les pages `/slides`,
  `/parametres`, `/medias`, `/test-api` et toutes les API de configuration
  (slides, widgets, layouts, réglages, rotation, couleurs, médias, sources,
  cache, statut worker, menu de la semaine via la politique d'accès) exigent
  une session admin avec le rôle `admin` : compte local admin, session
  partagée d'un admin local ou compte Keycloak admin. Sans session, une page
  renvoie vers `/admin/login` et une API répond `401` en JSON ; une session
  sans rôle admin reçoit `403` (page française « Accès refusé » ou JSON).
- **Configuration d'affichage minimale.** Le dashboard public lit
  `/api/display/config`, limité à `refresh_interval`, `police_dashboard`,
  `font_family`, `ecran_1_orientation`, `ecran_2_orientation`,
  `animations_reduites` et `transition_slides`. `/api/parametres` n'est plus
  lisible sans compte.
- **Pas de donnée sensible dans l'affichage public.** `/api/widget-data/<id>`
  n'expose plus le nom de la source ; les erreurs FabTrack sont génériques.
  Les URL de sources et identifiants restent réservés aux administrateurs.

## 🔌 API REST

### Dashboard

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/api/display/config` | Configuration minimale d'affichage (public) |
| `GET` | `/api/display/slides?ecran=<n>` | Slides publiées pour l'écran (public) |
| `GET` | `/api/dashboard/data` | Données agrégées (stats, activités, machines) |
| `GET` | `/api/widget-data/<source_id>` | Données d'une source spécifique (sans nom ni identifiants) |
| `GET` | `/api/meteo?ville=Nancy,FR` | Météo par ville |

### Slides & Widgets

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/api/slides` | Liste des slides avec widgets (admin) |
| `POST` | `/api/slides` | Créer une slide |
| `PUT` | `/api/slides/<id>` | Modifier une slide |
| `DELETE` | `/api/slides/<id>` | Supprimer une slide |
| `POST` | `/api/slides/reorder` | Réordonner les slides |

### PretGo

| Méthode | Endpoint | Description |
|---|---|---|
| — | La route `/api/pretgo/tournee` et le widget « Tournée du jour » sont retirés (3.49.0) |
| `GET` | `/api/pretgo/menus` | Proxy des menus de la semaine en cours uniquement |

### Sources de données

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/api/sources` | Liste des sources configurées (admin) |
| `POST` | `/api/sources` | Ajouter une source |
| `PUT` | `/api/sources/<id>` | Modifier une source |
| `DELETE` | `/api/sources/<id>` | Supprimer une source |
| `POST` | `/api/sources/<id>/test` | Tester la connexion |
| `POST` | `/api/sources/<id>/resync` | Forcer une re-synchronisation |

### Paramètres

| Méthode | Endpoint | Description |
|---|---|---|
| `GET` | `/api/parametres` | Lire tous les paramètres (admin) |
| `PUT` | `/api/parametres/<cle>` | Modifier un paramètre (admin) |

---

## ⚙️ Configuration

### Paramètres de l'interface (Paramètres → Général)

| Paramètre | Description | Défaut |
|---|---|---|
| Intervalle de rafraîchissement | Fréquence de mise à jour des données | 30s |
| Nom du Fablab | Affiché dans l'interface | Fablab |
| Skin du tableau de bord | Un seul skin (refonte 3.49.0, `refonte.css`) — plus de variante Pundus/Classique | — |
| Mode (thème du tableau de bord) | Sombre ou clair — global à tous les écrans | Sombre |
| Thème d'un widget | Clair (défaut) ou sombre, réglable widget par widget | Clair |

### Configuration des sources (Paramètres → Sources)

Ajoutez vos sources via l'interface :

1. **Fabtrack** : URL de l'API (ex : `http://fabtrack:5555`)
2. **Open-Meteo** : configuré directement dans le widget (ville)

Chaque source affiche son statut (OK / Erreur / Jamais testé) avec auto-refresh toutes les 30s.

### Widgets PretGo et indisponibilité

Les widgets « Tournée du jour » et « Menu de la semaine » sont **masqués par
défaut** (`FABSUITE_PRONOTE_ENABLED=0`) : ils n'apparaissent plus dans la liste
des widgets, ne sont plus rendus dans les slides et les proxies `/api/pretgo/*`
répondent `503` sans appel à PretGo ni à Pronote. Les associations existantes
restent en base et reviennent en réactivant l'intégration avec
`FABSUITE_PRONOTE_ENABLED=1` puis redémarrage.

Le **Menu de la semaine** dépendait des menus Pronote, clos le 16/12/2026 :
il reste mis de côté même si l'intégration Pronote est réactivée pour d'autres
usages. Il faut aussi `FABSUITE_MENU_SEMAINE_ENABLED=1` pour le réafficher ;
sans ce drapeau, le widget n'est pas rendu, `/api/pretgo/menus` répond `503`
sans appel à PretGo et aucun rafraîchissement de menu ne tourne. Code et
données sont conservés.

Quand un widget est masqué (Menu de la semaine, Tournée du jour, etc.), les
widgets visibles de la slide remontent dans l'ordre de lecture du gabarit :
la case libérée n'est plus dessinée (pas de trou entre deux widgets ni de
panneau vide), en Pundus comme en Classique.

FabBoard ne se connecte **jamais à Pronote** et ne stocke aucun identifiant Pronote. Les deux widgets lisent les endpoints de PretGo via un proxy FabBoard :

- `GET /api/pretgo/menus` : proxy du `GET /api/fabsuite/menus` de PretGo (la Tournée du jour est retirée en 3.49.0) ;
- `GET /api/pretgo/menus` : proxy du `GET /api/fabsuite/menus`, borné à la semaine en cours.

Le jeton est envoyé uniquement côté serveur, dans `Authorization: Bearer`. Il n'apparaît ni dans le HTML, ni dans les réponses des widgets, ni dans les journaux. Le navigateur appelle toujours FabBoard en même origine : `PRETGO_URL` n'a pas besoin d'être joignable depuis le poste TV. En l'absence de variable d'environnement, la clé `pretgo_url` de la table `parametres` sert de repli pour l'URL ; le jeton reste exclusivement en variable d'environnement (ou configuration serveur). `/api/parametres` est réservé aux administrateurs et `/api/display/config`, public, ne renvoie que les réglages d'affichage.

| Widget | Options |
|---|---|
| **Menu de la semaine** (`pretgo_menus`) | `service` (midi/soir), `mode_compact`, `afficher_weekend`, `afficher_allergenes`, `afficher_labels`, échelle TV |
| **Menu de la semaine** (`pretgo_menus`) | `afficher_weekend` (non), `afficher_allergenes` (oui), `afficher_labels` (oui), `intervalle_rafraichissement` (300 s, min 30), échelle TV |

Quand `afficher_weekend` est désactivé, le jour courant reste affiché s'il tombe un samedi ou un dimanche, pour conserver la mise en avant.

Le texte du menu suit la **largeur réelle du widget** : plein écran sur un 1920, il s'agrandit ; placé en demi-largeur, il reste compact pour ne pas déborder. Une semaine de cinq jours très fournie tient à l'échelle 1× ; à 2×, la colonne du jour défile intérieurement, et une TV sans pointeur ne permet pas d'atteindre la fin. Vérifié en captures à 1920×1080, en demi-largeur et à 1366×768 ; les états vide et droit refusé ont aussi été relus.

Le proxy garde un cache mémoire de 60 secondes par défaut, indexé par lundi pour les menus : plusieurs widgets et plusieurs écrans ne déclenchent qu'un seul appel PretGo par intervalle, et au passage de semaine la nouvelle semaine est redemandée au lieu de servir l'ancienne. En cas d'erreur réseau, de jeton refusé ou de Pronote indisponible, le widget continue d'afficher la dernière donnée connue avec son âge et un bandeau sobre. Sans donnée en cache, il affiche « Tournée indisponible » ou « Menus indisponibles » sans page vide ni plantage du slide. Une réponse de menus portant sur une autre semaine est rejetée, jamais affichée.

---

## 🔒 Sécurité

| Mesure | Détail |
|---|---|
| **XSS** | Échappement systématique via `textContent` côté JS + `escapeHtml()` |
| **SQL Injection** | Requêtes paramétrées exclusivement |
| **Réseau** | Conçu pour réseau privé Fablab (pas d'authentification) |
| **CORS** | Pas activé (même origine) |
| **Validation** | Inputs utilisateur validés côté serveur |
| **Secret key** | Configurable via `FLASK_SECRET_KEY`, générée automatiquement sinon |

---

## 📝 Licence

Ce projet est développé pour le Fablab Loritz.

MIT — © 2025-2026

## 🎨 Interface TV

Layout optimisé 1920×1080 en grille 3×2 :

```
┌─────────────┬─────────────────────┬──────────────────┐
│  COMPTEURS  │  PROCHAINES TÂCHES  │  MÉTÉO           │
├─────────────┼─────────────────────┼──────────────────┤
│  FABTRACK   │  IMPRIMANTES 3D     │  DERNIÈRES CONSO │
└─────────────┴─────────────────────┴──────────────────┘
```

Navigation :
- `/` — Dashboard TV (plein écran)
- `/activites` — Gestion des activités
- `/parametres` — Configuration sources & affichage

---

## 📝 Roadmap

### Phase 1 (en cours)
- [x] Structure projet & Docker
- [x] Base de données SQLite
- [x] API CRUD activités
- [x] Dashboard TV basique
- [x] Calcul auto urgence

### Phase 2
- [ ] Intégration Fabtrack (stats, état machines)
- [ ] Affichage cartes Fabtrack sur dashboard

### Phase 3
- [ ] Intégration Repetier Server

### Phase 4
- [ ] Intégration Repetier Server
- [ ] Cartes imprimantes 3D avec progression

### Phase 5
- [ ] PWA mobile (manifest, service worker)
- [ ] Vue mobile responsive

### Phase 6
- [ ] Support PrusaLink API
- [ ] Notifications push (optionnel)

---

## Authentification unique FabDesk (OIDC, optionnel)

FabBoard reprend le branchement OIDC déjà en service sur FabHome. **Sans variable
`FABSUITE_OIDC_*`, rien ne change** : la connexion locale `admin` reste la seule
et la page de connexion est identique.

Quand le SSO est configuré, un bouton **« Se connecter avec FabDesk »** apparaît
sous le formulaire local. Seuls les comptes dont le jeton contient le groupe
admin défini ouvrent la session d'administration ; les autres sont refusés avec
un message clair. La connexion locale reste disponible, et la déconnexion
renvoie d'abord vers FabDesk pour fermer sa session.

| Variable | Rôle |
|---|---|
| `FABSUITE_OIDC_ENABLED` | `1`, `true`, `yes` ou `on` pour activer le SSO |
| `FABSUITE_OIDC_ISSUER` | URL de l'émetteur OIDC (découverte automatique) |
| `FABSUITE_OIDC_CLIENT_ID` | Identifiant du client Keycloak de l'application |
| `FABSUITE_OIDC_CLIENT_SECRET` | Secret du client confidentiel ; vide pour un client public (PKCE seul) |
| `FABSUITE_OIDC_REDIRECT_URL` | URL de retour, identique à celle enregistrée chez le fournisseur |
| `FABSUITE_OIDC_ADMIN_GROUP` | Groupe dont l'appartenance donne l'administration |

Exemple pour un lancement direct (sans Docker) :

```dotenv
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=https://auth.example.org/realms/fablab
FABSUITE_OIDC_CLIENT_ID=fabboard
FABSUITE_OIDC_CLIENT_SECRET=change-me
FABSUITE_OIDC_REDIRECT_URL=https://fabboard.example.org/oidc/callback
FABSUITE_OIDC_ADMIN_GROUP=fablab-admins
```

Le domaine de FabDesk peut changer : seules `FABSUITE_OIDC_ISSUER` et les URIs
de redirection déclarées côté Keycloak sont alors à reprendre. Les points de
terminaison (autorisation, jeton, JWKS, déconnexion) sont lus dans
`.well-known/openid-configuration`.

Côté client Keycloak : flux *authorization_code* avec PKCE `S256`, URI de
redirection exacte ci-dessus (et URI de retour après déconnexion si elle est
utilisée), puis un *mapper* de groupes qui expose la revendication `groups`
dans l'ID token. Le groupe admin doit figurer dans cette revendication.

En Docker, le compose FabBoard transmet les six variables au service depuis le `.env` :
chaque application a son propre `FABBOARD_OIDC_CLIENT_ID` et sa propre
`FABBOARD_OIDC_REDIRECT_URL`, les quatre autres valeurs sont communes. Le secret OIDC
se place uniquement dans l'environnement du service, jamais dans le dépôt ni dans la base.

## 📜 Changelog

> **Politique de publication** — seules les versions effectivement publiées
> (`fabboard-vX.Y.Z`) reçoivent un tag et une release GitHub. Les versions
> intermédiaires d'un lot restent dans l'historique sans lien et ne sont pas
> taguées rétroactivement : les versions 3.8.3 à 3.8.11 sont regroupées dans
> la release 3.8.12, et la 3.8.13 sera livrée avec la release 3.9.0.

<!-- changelog:start -->

### v3.51.3 — 2027-01-02

#### Pundus 3.51.3 : skin reconstruit et piloté par variables

- Skin Pundus reconstruit dans pundus.css en composants et jetons de structure (carte, en-tête, horloge, timer, héros, lignes, proportions du volet détail, cases du compte à rebours) : plus de bloc de surcharges ni de contournements content:none, padding:0, [hidden] forcé ou pseudo-élément de libellé. Un seul jeu de variables par thème clair/sombre, aucune couleur ni taille en dur dans les composants.
- Gabarits conditionnels fb_skin rendus par le serveur : en Pundus, la carte n'émet ni badge ni pied, l'horloge porte le titre réel « Heure actuelle » et omet son ancien sous-titre, le timer n'émet que trois cases sans séparateurs ni secondes ni date cible, Missions omet le bandeau de compteurs et rend le héros Pundus ; le skin Classique garde sa structure intacte.
- Palette de la référence posée en jetons --fb-ref-* (bleu nuit #0d1a2b, ochre #f0b54a, lavande #b59ee7, terracotta #b97a5d, crème #f6e7c3 et #fbf1d8, encre #1b1712, accent #e0664f) ; double filet sombre + filet intérieur clair, coins très arrondis, mascotte et grain pilotés par opacités. Ces teintes restent des estimations visuelles : le PNG fabboard PUNDUS.png absent du workspace n'a pas permis le prélèvement au pixel.
- Horloge : date rétablie sous le titre, heure noire en gros chiffres ; timer : trois cases crème y compris expiré (« -- ») ; carte « Missions (services) » compactée pour tenir entière à 1366×768 sans coupure ni défilement.
- Vérification sur le vrai fabboard.mawheart.fr (avant = stable 3.51.1, après = actifs et gabarits locaux) en clair et sombre à 1920×1080 et 1366×768 : 8 missions entières dans le grand panneau, services entiers à 1366 (dernière ligne coupée = 0), captures et mesures dans docs/captures/2027-01-02-fabboard-pundus-calque ; tests du skin et des widgets à jour.

---

### v3.51.2 — 2027-01-02

#### Pundus 3.51.2 : rubans courts sans texte coupé, missions entières et textes secondaires lisibles

- Ruban écorné : deux nouveaux jetons --fb-ribbon-notch-size (20 px) et --fb-ribbon-pad-right (30 px) réservent à droite de quoi couvrir toute la portée du losange plus une marge ; les trois définitions d'en-tête (base, requêtes conteneur 420 px et 220 px) passent par ce jeton, le titre se dimensionne sur son texte et s'ellipse au besoin sans jamais passer sous le coin écorné, même sur une tuile de 130 px.
- Missions : densité adaptative plutôt que défilement. Toutes les cartes larges (avec ou sans volet détail) utilisent les cartes denses ; dès que la carte passe sous la hauteur où huit lignes normales tiennent (requête conteneur max-height 1040 px : 1366×768, 1920×900, etc.), la section chaude vide et le grand chiffre décoratif s'effacent et chaque mission passe en deux lignes compactes (titre entier puis pastilles) ; une carte large sans volet détail garde description et pastilles avec un rembourrage vertical réduit pour que les huit missions tiennent aussi en entier à 1920×1080.
- Textes secondaires renforcés : encres atténuées plus sombres en clair (minimum 5,14:1), plus claires sur les cartes sombres (minimum 5,16:1) et encres internes des panneaux ambrés nettement assombries (minimum 9,17:1) ; les dix catégories gardent un contraste ≥ 4,5:1, les seuils sont contrôlés par les tests.
- Test anti-rechute du ruban : vérifie la géométrie (réserve droite ≥ portée du losange + bordure + marge), l'usage du jeton dans tous les blocs d'en-tête et l'absence de surcharge en dur ; test de densité Missions (requête max-height 1040 px, sélecteurs non étroits, hero et section chaude vide masqués) et seuils de contraste renforcés.
- Vérification sur le vrai fabboard.mawheart.fr (avant = stable 3.51.1, après = actifs locaux) en mural sombre/clair, petite tuile sombre/clair et à 1366×768 ; captures et mesures dans docs/captures/2027-01-02-fabboard-pundus-3-51-2 ; skin Classique inchangé.

---

### v3.51.1 — 2027-01-02

#### Pundus 3.51.1 : rendu réel du mur corrigé

- Thème sombre retravaillé sur le vrai tableau : cartes brun ochre chaud, papier ambré clair et encres sombres dédiées dans les panneaux intérieurs, contrastes ≥ 4,5:1 conservés ; les panneaux ne reprennent plus l'encre crème du fond.
- Contours noirs épais sur les vraies cartes via le rôle --fb-p-outline (et non plus l'encre de texte) ; le bandeau de mission chaude est enfin stylé (coquille .missions-chaud-banniere → .mission-chaud-banniere).
- Grain de papier et mascotte réellement visibles : opacités 0,85/0,75 en multiply et 0,16/0,20, mascotte remise derrière les panneaux et SVG réparé (commentaire XML invalide contenant « -- », qui empêchait tout rendu).
- Missions denses sur le tableau réel : lignes en cartes compactes (titre, catégorie, état, retard), tirets gris .missions-vide masqués, descriptions redondantes retirées de la liste large (la note reste dans le détail), huit missions visibles sans trou.
- En-têtes en ruban court (largeur au contenu), coin haut droit écorné et petite ombre ; titres de missions manuscrits avec Kalam Bold embarquée (woff2 + licence OFL), casse naturelle pour les missions chaudes et le détail, en-têtes et chiffres gardant Luckiest Guy.
- Vérification sur le vrai fabboard.mawheart.fr avec les données réelles (avant = stable 3.51.0, après = actifs locaux) en mural et petite tuile 4×2, clair et sombre : captures et mesures dans docs/captures/2027-01-02-fabboard-pundus-reel ; skin Classique inchangé.

---

### v3.51.0 — 2027-01-02

#### Skin Pundus et variables à trois niveaux

- Refonte visuelle Pundus : papiers jaune ochre, cartes crème, contours noirs épais à coins arrondis imparfaits, en-têtes en ruban crème, badges colorés à pastille, gros titres manuscrits, grain de papier et mascotte en filigrane discret ; le skin Classique reste sélectionnable dans Paramètres et conserve exactement le rendu de la refonte 3.49–3.50.
- Variables CSS à trois niveaux : thème global (rampes clair/sombre, espacements, tailles, traits, rayons, ombres, typographie, durées, empilement, grain, mascotte), skin Pundus (rôles papier/ruban/badge/ombre) et widget (taille tuile/large/plein/murale, thème clair/sombre et accent de catégorie par data-fond ou par widget) ; la feuille de composants Pundus ne contient aucune couleur ni mesure de composant en dur.
- Deux thèmes complets construits sur les mêmes variables, contrastes texte/fond et texte/panneau vérifiés ≥ 4,5:1 sur les dix catégories dans les deux thèmes ; les dix accents de fond existants restent disponibles et pilotent le fond du widget.
- Toutes les tailles tiennent : petite tuile, large, grand et murale (slide Mural Pundus) ; dégradation propre par requêtes de conteneur (badge et pied masqués, titre et chiffres bornés, hero et filtres Missions repliés) sans débordement mesuré.
- Reprise complète conservée : 18 widgets, groupes de missions Aujourd'hui / Cette semaine / Plus tard, rotation automatique du détail 8 s et défilement, accent de catégorie, polices embarquées Luckiest Guy / Inter Tight / Inter, réglages FabBoard et API /api/theme (champ skin, alias refonte→pundus) ; le skin Pundus est posé dès le HTML serveur pour éviter tout flash Classique au démarrage.
- Vérification : captures Playwright avant/après en mural et petite grille, thèmes clair et sombre, dans docs/captures/2027-01-02-fabboard-pundus-variables ; mesures de débordement nulles, aucune erreur console.

---

### v3.50.0 — 2027-01-01

#### Âme de la stable, palettes dérivées et Missions sans Service

- Missions en pleine page : la colonne et le libellé « Service » sont retirés du tableau, des missions chaudes et du volet détails ; il reste titre, note, état et échéance, avec l'étape et l'auteur dans le volet détails.
- Missions en petite taille : le bandeau À faire / En cours / En retard passe sous l'en-tête et se replie sur plusieurs lignes sans jamais dépasser la carte ; en tuile très petite, le filtre par service est masqué et la mission chaude tient entière.
- Style : la structure de la bêta est conservée et l'âme de la stable revient par couches contrôlées — Luckiest Guy embarquée pour les titres et grands chiffres, Inter pour le texte courant, bordure épaisse à coins irréguliers, grain de papier, en-têtes colorés à picto sombre, panneaux intérieurs plus clairs et badges pâles à point.
- Couleurs : chaque couleur de fond personnalisable dérive sa palette complète (fond, panneaux, bordures, textes, en-tête, accent) par la roue des couleurs, en clair comme en sombre ; les états gardent leurs couleurs fixes bleu à faire, orange en cours, rouge en retard avec leur symbole.
- Vérification : captures Playwright avant/après des 18 widgets dans les tailles du mur, en clair et en sombre, dans docs/captures/2026-01-01-fabboard-style-betha ; aucune carte ni zone de compteurs ne dépasse.

---

### v3.49.5 — 2027-01-01

#### Deuxième passe : échelle complète et titre de la Page web

- Échelle d'affichage : les tailles encore fixes pendant la première passe suivent maintenant le réglage, bornées par la carte — date et info de l'Horloge, séparateur, date cible et message de fin du Timer, icône et description de la Météo, résumé des Missions, titres, sous-titre, métadonnées et « +N » des Dépendances, type et métadonnées des Dépassements, texte de progression des Imprimantes et petits textes des états vides.
- Page web : le réglage « Intitulé » est rétabli ; seuls les champs de carte sans effet (fond, affichage, échelle) restent retirés, et le rafraîchissement propre reste disponible.
- Gabarits par défaut : la clé supprimée « groupement » est retirée des configurations Mural (nouvelle installation et bouton Mural) ; les anciennes slides qui la contiennent s'affichent toujours sans erreur.
- Contrôle de non-régression 3.49.4 : Compteurs 0/1/2/3 cases, Missions grand et petit format, Dépendances avec et sans étape, Horloge/Timer avec et sans image, Météo ville/source/aucune, Page web, thème sombre et page de réglages vérifiés ; aucun autre écart trouvé.

---

### v3.49.4 — 2027-01-01

#### Cohérence des réglages et de l'affichage des 18 widgets

- Audit des 18 widgets : suppression des réglages sans effet (Période des compteurs, groupement des missions) et des champs de carte du widget Page web, qui n'a pas de carte ; son titre et son rafraîchissement propre restent disponibles.
- Échelle d'affichage : les règles en pixels fixes de la refonte l'emportaient sur le calcul d'échelle ; titres, textes, tableaux, chiffres, timer, texte libre et missions suivent désormais l'échelle choisie, bornés par la taille de la carte.
- Horloge et Timer : l'image de fond couvre la carte entière derrière le contenu au lieu de s'insérer comme une image dans le corps.
- Météo : la ville saisie dans le widget passe avant la source de données. Dépendances : « Afficher la dernière étape » agit aussi en mode groupé par service.
- Rafraîchissement : toute valeur positive est honorée (5 s minimum au lieu d'ignorer 1 à 4 s) ; Page web recharge son iframe au lieu de réinjecter le gabarit.
- Compteurs : tous les compteurs décochés affichent un message clair au lieu d'un repli « À faire ». Titres par défaut et nombre maximal de consommations (10) alignés entre réglages et rendu ; rotation du détail et défilement automatique des missions indiqués comme réservés au grand format.

---

### v3.49.3 — 2027-01-01

#### Missions : retour du volet détails, rotation et défilement automatique

- Le widget Missions retrouve son volet détails dans le skin unique de la refonte : mission mise en avant (titre, pastilles, service), note/commentaire, dernière étape, auteur, date et barre de progression. Il s'affiche à droite de la liste quand le widget fait au moins 900 × 520 px ; en plus petit format la liste reste seule comme avant.
- La rotation du détail (une mission toutes les 8 s, réglable dans les options du widget) et le défilement vertical automatique de la liste (option « Défilement vertical automatique ») sont rétablis ; ils reprennent là où ils s'étaient arrêtés après un rafraîchissement, et se mettent en pause si le mouvement est réduit.
- Dans la vue à deux panneaux, le tableau garde Service, Mission, État et Retard ; la catégorie et la dernière étape restent lisibles dans le volet détails. Aucun changement du dashboard public ni des droits d'accès.

---

### v3.49.2 — 2027-01-01

#### Connexion : retour à la page demandée (paramètres et liens profonds)

- Après une connexion depuis FabHome vers les paramètres FabBoard, on arrive sur la page des paramètres demandée et non plus sur le tableau de bord. La page et ses paramètres d'URL sont conservés jusqu'à la connexion, en mode Keycloak comme en compte local de secours, pour les paramètres et tous les liens profonds de FabBoard (/slides, /medias, /test-api). Les règles d'accès existantes ne changent pas : dashboard public sans compte, droits des profils admin, compte local de secours et parcours Keycloak.

---

### v3.49.1 — 2027-01-01

#### Correctifs d'affichage après la refonte des widgets

- L'ancien réglage « accent de catégorie » n'est plus transformé en couleur de fond : seul le réglage « Couleur de fond » s'applique, par défaut Neutre (papier).
- Grand widget Missions FabTrack : la branche murale Pundus orpheline est retirée ; le grand format utilise la disposition standard de la charte (en-tête, missions chaudes, reste en tableau).
- Horloge et Météo : le pied des cartes n'est plus écrasé par le pied de page de 44 px des pages (collision de classe .fb-pied) ; le corps (heure, température, vent) reste visible.
- Lignes de grille : hauteur minimale de 110 px pour les rangées enregistrées très basses ; échelle des widgets bornée par la taille de la carte.
- Fond accent : pastilles de sens claires à encre foncée (plus de pastilles noires) ; anciens styles dashboard.css !important et animations Météo neutralisés.

---

### v3.49.0 — 2026-12-31

#### Refonte des widgets — un seul skin

- Refonte complète des 18 widgets FabBoard sur un seul skin : nouveau squelette de carte (en-tête 40 px, titre 20 px en majuscules, filet, pied 12 px), charte papier/encre et suppression des variantes Pundus/Classique et Verre halo.
- Thème clair (défaut) ou sombre par widget, couleur de fond par widget parmi dix accents (Neutre reste le papier) avec encre foncée et voile clair 35 % ; contrastes 4,5:1 vérifiés sur les deux thèmes et les dix accents.
- Polices Inter Tight et Inter embarquées (woff2 + licences OFL, static/fonts), plus aucun appel Google Fonts.
- Bloc de réglages commun à tous les widgets dans un ordre fixe : Intitulé, Couleur de fond, Affichage, Échelle, Source de données (si appli), Rafraîchissement en secondes (0 = page). Réglage « Fond du widget » de l'Horloge et du Timer retiré, images de fond conservées.
- Widget Tournée du jour retiré (template, route /api/pretgo/tournee, enrichissement annuaire, registre) avec migration de suppression ; une slide qui en contient s'affiche sans erreur. Anciens codes fabtrack, graph_conso, machines et missions remappés.
- Captures avant/après 1920×1080 (clair, sombre, accents, slide avec widget retiré) dans docs/captures/2026-12-31-fabboard-refonte-widgets, note de vérification et limites jointes.

---

### v3.48.1 — 2026-12-31

#### Missions : rotation du détail conservée au rafraîchissement

- Widget Missions (gabarit mural Pundus à deux panneaux) : la mission mise en avant, son rang et l'échéance du passage suivant sont conservés par widget ; un rafraîchissement des données, de la slide ou de la page reprend la rotation là où elle s'était arrêtée au lieu de revenir à la première mission, et le tour va au bout même si le rafraîchissement est plus court qu'un cycle complet.
- Si une mission disparaît ou si l'ordre change, la rotation reprend proprement au rang courant (sans saut, sans blocage et sans recul avant la fin du tour) ; les missions chaudes en tête et les trois groupes Aujourd'hui / Cette semaine / Plus tard gardent le même tri et le même design.
- Style Classique et missions chaudes : la page de défilement, la bannière active et l'échéance du passage suivant sont mémorisées de la même façon, et une page enregistrée hors limites est bornée à la dernière page au lieu de revenir à la première.
- Garde-fous ajoutés (tests Node de la rotation et du défilement automatique) ; aucun changement de rendu, donc aucune capture avant/après nécessaire.

---

### v3.48.0 — 2026-12-31

#### Reprise des widgets Pundus hors maquette murale

- Widget Timer Pundus : en-tête aligné sur les autres panneaux (Luckiest Guy, sablier en tache d'encre, trait de feutre), chiffres, libellés et date proportionnés au cadre par requêtes de conteneur (petite tuile, tuile large, plein écran) et cellules en --p-tile/--p-ink ; le panneau suit la palette d'accent --p-panel sous data-tone (dix teintes, clair et sombre) et garde le jaune Pundus d'origine sans accent.
- Widget Horloge Pundus : le cadran analogique .anim-horloge-dial est retiré partout (plus seulement dans le gabarit mural) ; la présentation numérique de la maquette et l'animation sobre de bascule des minutes sont conservées.
- Missions Pundus en mode repli : le widget porte un fond de panneau opaque (--p-panel + grain) et toutes les surfaces internes (bandeau, cartes, lignes, pastilles) redeviennent solides en --p-tile/--p-ink avec contraste >= 4,5 sur les dix accents en clair et sombre ; aucune discontinuité au passage deux panneaux vers repli.
- Style Classique inchangé (captures avant/après identiques) ; captures Playwright 1920×1080 et note de vérification dans docs/captures/2026-12-31-fabboard-pundus-widgets-reprise.

---

### v3.47.2 — 2026-12-31

#### Accent de catégorie sur le fond des widgets Pundus

- Accent de catégorie sur le fond de tous les widgets Pundus : le panneau, le cadre, les encadrés internes, les pastilles et le tableau prennent la palette choisie (dix teintes, contraste encre/fond >= 4,5 en thème clair et sombre), y compris dans le gabarit mural (Missions, Horloge, Météo, Dépendances externes) ; sans accent, chaque widget garde sa couleur Pundus d'origine et « Aucun » conserve la teinte neutre.
- Dépendances externes, barres des stats et des imprimantes, jour en cours PretGo et Missions murale : les couleurs figées passent par des jetons qui suivent l'accent, avec les mêmes valeurs par défaut sans accent.
- Style Classique inchangé (captures avant/après identiques octet pour octet) ; captures Playwright 1920×1080 et note de vérification dans docs/captures/2026-12-31-fabboard-pundus-accent-fond-widgets.

---

### v3.47.1 — 2026-12-31

#### Rendu final de l'horloge et de la météo murales Pundus

- Horloge du tableau de bord mural Pundus : heure agrandie pour occuper la largeur utile de la carte (forme la plus longue HH:MM:SS comprise, forme 12 h adaptée), grand soleil en filigrane supprimé, tailles et espacements de la maquette (icône 46 px, libellé 20 px, date 18,5 px, pied 12 px).
- Météo du tableau de bord mural Pundus : température agrandie et proportionnée à la largeur de la carte (98 px pour 440 px sur la maquette), blocs « Couvert » (25 px) et « NANCY, FRANCE » (13,5 px) collés à droite et alignés en bas, icône 45 px et titre « MÉTÉO » 21 px ; fond bleu de la maquette (#43b6e7) conservé en mode de page clair pour que le nuage (#2a9bc9, opacité 0,8, 232×156 px, -26 px à droite, -28 px en bas) reste visible, thème sombre conservé.
- Cas chargés et thèmes : heure HH:MM:SS, température négative « -12°C », description longue et date la plus longue sans débordement ni chevauchement ; captures Playwright 1920×1080 dans docs/captures/2026-12-31-fabboard-mural-pundus-horloge-meteo ; skin Classique et autres slides Pundus inchangés.

---

### v3.47.0 — 2026-12-31

#### Retouches du tableau de bord mural Pundus

- Widget Missions du tableau de bord mural : suppression de l'onglet qui dépassait de la carte ; icône et titre intégrés dans le flux de la carte, titre sur une ou plusieurs lignes sans chevauchement ni débordement.
- Intitulé du widget Missions personnalisable dans l'éditeur de slides (défaut « Missions », vide = « Missions »), conservé dans la configuration du widget sans migration. Le titre est échappé au rendu.
- Horloge et Météo fidèles à la maquette validée : icône dans un carré sombre arrondi, « HEURE ACTUELLE », date, très grande heure, pied « LORITZ'LAB » / « NANCY » et filigrane ; carte bleue, icône en trait, « MÉTÉO », très grand « 7°C », « Couvert / NANCY, FRANCE » et nuage en fond.
- Charte commune aux quatre widgets du tableau de bord mural (cartes papier grainées, bord franc, liseré intérieur, coins dessinés, ombre, espacements et polices de la maquette), accent personnalisable conservé et choix « Affichage : Clair / Sombre » par widget ; un widget choisi « Sombre » reste sombre même en mode de page clair.
- Classique et autres slides Pundus inchangés : la charte murale est limitée à la slide Mural Pundus du skin Pundus ; captures avant/après 1920×1080 et note de vérification dans docs/captures/2026-12-31-fabboard-mural-pundus-retouches.

---

### v3.46.0 — 2026-12-30

#### Tableau de bord mural Pundus

- Gabarit « Mural Pundus » : nouveau gabarit de slide (grand panneau Missions à gauche ; Heure, Météo et Dépendances externes à droite) avec décor de feuilles vertes sur fond sombre grainé, réservé à ce gabarit et au skin Pundus. Slide par défaut « Tableau de bord mural » pour les nouvelles installations ; les installations existantes l'ajoutent en un clic avec le bouton « Mural Pundus » de l'éditeur de slides, sans aucune migration des slides existantes.
- Widget Missions en grand panneau Pundus : missions sans dépendance externe uniquement, compteur géant (missions à faire, en cours, en retard), classement par échéance (Aujourd'hui, Cette semaine, Plus tard — sans échéance en fin de « Plus tard ») ou en « Missions chaudes » puis « Le reste des missions », ligne de la mission affichée surlignée, détail en rotation automatique toutes les 9 s (titre, badges, note, dernière étape, auteur, date), défilement vertical automatique à 30 px/s avec pause de 2 s en haut et en bas, fondu aux bords, boucle, désactivé si le contenu tient à l'écran.
- Options du widget Missions : rotation du détail (activée par défaut, 9 s), défilement automatique (activé par défaut), groupement par échéance ou missions chaudes ; l'épinglage reste piloté par les données (icônes d'épingle visibles). Animations réduites : le défilement et la rotation sont figés et la ligne « +N autres missions » réapparaît.
- Widget Dépendances externes en style Pundus : uniquement les missions externes, groupées par service avec compteurs de services et par service, une ligne par service puis bloc « +N » avec le titre de la mission suivante quand la hauteur manque ; badge « En avant » automatique sur le service qui a une mission en retard, à défaut le plus chargé.
- Classique et autres skins inchangés : le rendu mural ne s'applique qu'au gabarit Mural Pundus en Pundus ; les autres gabarits, le skin Classique et les pages existantes gardent leur rendu.

---

### v3.45.3 — 2026-12-30

#### Missions Pundus : agencement en deux panneaux

- Widget Missions Pundus : deux panneaux (compteurs, missions chaudes, reste et détail en rotation toutes les 9 s), repli lisible sans détail dans les cadres étroits et coupe des lignes sans réduire le texte.
- Curseur d'échelle de nouveau effectif sur l'intérieur du widget ; papier beige Pundus conservé, accent en bandeau et liserés, rouge Pundus disponible comme accent de catégorie.

---

### v3.45.2 — 2026-12-30

#### Changer de profil : fermer la session FabDesk

- Changer de profil ferme la session FabDesk (Keycloak) avant de revenir à l'écran de connexion avec prompt=login : on peut passer d'un compte à l'autre sans que le même compte soit reconnecté en silence.

---

### v3.45.1 — 2026-12-30

#### Robustesse du socle et tests de non-régression

- Client FabSuite partagé : santé et notifications tolèrent les réponses JSON non-objet
- Tests de non-régression sur les uploads de médias : fichier vide, extension refusée, anonyme, chemin traversant

---

### v3.45.0 — 2026-12-29

#### Écran mural : page de secours locale

- L'écran mural FabBoard lancé en kiosque (ecran_kiosque.bat) affiche une page de secours locale aux couleurs de FabBoard (violet, 📺) quand le serveur ne répond pas : « Serveur injoignable. Nouvel essai… », nouvel essai régulier et retour automatique dans FabBoard dès que le serveur répond, sans touche à presser ; le poste est relancé s'il tombe.
- Aucune modification de l'authentification, de Keycloak, des règles d'accès ni des données : la page est servie par le poste sur 127.0.0.1 uniquement, avec un profil navigateur dédié.

---

### v3.44.3 — 2026-12-27

#### Corrections après la campagne de tests réels

- Le test d'une source injoignable, un fichier vide et une coupure réseau affichent désormais un message clair.

---

### v3.44.2 — 2026-12-27

#### Adresse FabHome déduite du domaine

- L'adresse de FabHome utilisée pour vérifier les droits est désormais déduite du domaine du canal (FABSUITE_DOMAINE) si elle n'est pas renseignée. FabTrack ne s'appelle plus lui-même par erreur et un message clair est journalisé si l'adresse reste introuvable.

---

### v3.44.1 — 2026-12-27

#### Droits d'administration pilotés par l'Annuaire

- Les droits d'administration viennent du profil de la personne dans l'Annuaire FabHome : un compte Keycloak sans droit ne voit plus ni n'utilise les commandes réservées aux administrateurs, avec un message clair en cas de refus.
- Les pages et actions de chaque application sont masquées ou refusées sans le droit correspondant ; la lecture reste possible et les données sensibles de FabInventory sont masquées (notes, licence, URL d'installation, réseau, numéro de série).

---

### v3.44.0 — 2026-12-27

#### Erreurs des applications envoyées à GlitchTip

- Les cinq applications envoient leurs erreurs non gérées à GlitchTip avec leur DSN propre, lue dans GLITCHTIP_DSN_<APP> : DSN absente ou invalide sans envoi ni bruit, formulaires, cookies, jetons et mots de passe jamais transmis, envoi asynchrone qui ne bloque pas l'application.

---

### v3.43.0 — 2026-12-20

#### Déconnexion Keycloak : retour automatique dans l'application

- FabBoard : la déconnexion SSO envoie id_token_hint et post_logout_redirect_uri vers Keycloak et revient automatiquement dans l'application (page d'accueil), en sortie classique comme en sortie JSON. Le mode secours local reste inchangé.
- Keycloak : realm fabsuite en français par défaut et URL de retour après déconnexion déclarées sur les cinq clients par fabsuite_keycloak.py, conservées par Réparer et la réinstallation.

---

### v3.42.0 — 2026-12-20

#### Connexion FabDesk (OIDC) commune et mode secours

- FabBoard passe sur le socle OIDC commun : /oidc/login avec PKCE S256, state et nonce, /oidc/callback, session, déconnexion vers le fournisseur et bandeau « Mode secours » avec connexion locale de secours quand Keycloak ne répond pas
- Tout compte valide du realm fabsuite ouvre la session, sans groupe ni rôle dans Keycloak ; aucun droit ni colonne d'auteur n'est inventé pour FabBoard
- Variables FABBOARD_OIDC_CLIENT_ID, FABBOARD_OIDC_CLIENT_SECRET et FABBOARD_OIDC_REDIRECT_URL (repli commun FABSUITE_OIDC_CLIENT_SECRET), compose et contrôle de santé à jour ; le bouton « Brancher les applications » gère les cinq applications en local et FabHome seul en mode Keycloak externe

---

### v3.41.0 — 2026-12-20

#### Missions : tampon retiré, logo proportionnel, détails visibles dans tous les filtres

- Tampon « NOUVEAU » : supprimé complètement (HTML, CSS, JS, tests). Aucune trace dans le DOM, les styles ou les scripts, en Pundus comme en Classique.
- Logo Missions : le rond sombre et le picto (drapeau) grandissent ensemble avec le slider de 0,50 à 3,00, en tuile étroite, en tuile large et en plein écran, en clair et en sombre ; le picto occupe 70 % du rond.
- Widget Missions : les détails d'une mission (commentaire/description, note de la dernière étape, auteur) s'affichent dans tous les filtres (Toutes, service externe, sans service externe, filtre par service, missions en retard) et en tuile étroite ; les missions épinglées restent visibles dans chaque filtre.
- Style Classique identique au pixel ; captures Playwright avant/après, mesures et tests dans artifacts/fabboard-beta-341/.

---

### v3.40.0 — 2026-12-19

#### Tampon NOUVEAU dans l'en-tête Missions, grille chaude centrée et picto météo agrandi

- Missions : le tampon « NOUVEAU » quitte les cartes chaudes et se pose discrètement à droite du titre dans l'en-tête du widget ; il ne pousse plus le haut des cartes et ne chevauche jamais titre, description, étape ni pastille, en tuile étroite ou large, en plein écran, en clair et en sombre, avec un titre long, de 0,50 à 3,00.
- Missions chaudes : dans une tuile étroite, deux missions chaudes occupent désormais deux colonnes (et trois missions trois colonnes) au lieu de laisser un tiers vide à droite ; la grille est centrée quand elle ne remplit pas la largeur, en tuile comme en plein écran.
- Météo : le picto est agrandi face à la température (46 à 96 px selon la hauteur de la tuile, multipliés par l'échelle) et reste centré verticalement sur le titre « Météo » ; vérifié en tuile étroite et en grande tuile, échelles 0,50 / 1,00 / 3,00, thèmes clair et sombre.
- La marge d'en-tête du grand widget Missions reste inchangée (13/16/10) ; le style Classique est identique au pixel ; captures avant/après et mesures dans artifacts/fabboard-beta-340/.

---

### v3.39.0 — 2026-12-19

#### Picto météo harmonisé et marge d'en-tête Missions identique partout

- Météo : le picto suit maintenant le slider de taille sur toute la plage (0,50 à 4,00) comme les autres widgets ; son glyphe occupe 72 % de la tuile d'icône (au lieu de 54 %), son centre vertical est aligné sur le titre « Météo » et l'écart icône-titre reste cohérent (10 px × l'échelle).
- Missions : la marge interne de l'en-tête est la même pour tous les widgets Missions, quelle que soit la tuile (large, étroite, grand widget ou plein écran) : padding 13 px 16 px 10 px et écart icône-titre 10 px, alignés sur les autres en-têtes. Le titre « Missions » ne touche plus le bord supérieur dans la tuile étroite.
- Vérifié avec la slide réelle de la bêta 5680 (missions grand + missions étroit, météo) rejouée en local sur la 3.38.0 puis après correction, thèmes clair et sombre, échelles 0,50 / 1,00 / 2,00 / 2,25 / 3,00 ; style Classique non touché.

---

### v3.38.0 — 2026-12-19

#### Tampon NOUVEAU des Missions sans chevauchement et slider actif sur tout l'intérieur

- Missions : le tampon « NOUVEAU » de la mission chaude quitte la superposition et entre dans le flux de l'en-tête, après le badge de retard ; l'en-tête passe à la ligne si besoin et une marge compense sa rotation. Il ne recouvre plus jamais le titre, la description, les pastilles ni la ligne d'étape, en tuile large ou serrée, en plein écran, en clair et en sombre, y compris avec un titre long ; sa taille et sa police suivent le slider.
- Slider de taille : la borne qui bloquait l'échelle des Missions (plafond 1,00) et les plafonds/plancher par widget (horloge 1,20, compteurs 1,20, timer 1,10, répartition 1,40, imprimantes 1,10, météo 1,40, activités 1,25, plancher 0,80) sont retirés ; tout l'intérieur des Missions (titre, pastilles, description, tampon, lignes d'infos, en-tête et tableau) et des autres widgets suit désormais le slider de 0,50 à 4,00 en tuile et en plein écran. Seuls les décors animés (cadran, sablier, rayons, gouttes, buse) restent bornés à 1,50.
- Tailles fixes restantes adaptées à l'échelle : avatars, points de service, pastilles de filtre, icône d'en-tête et icônes des pastilles des Missions suivent le slider ; en cas de contenu plus grand que la carte, l'alignement se fait par le haut (justify-content: safe center) pour garder le tampon lisible.
- Disposition validée et style Classique inchangés ; captures Playwright avant/après, mesures et mini-audit des autres widgets dans artifacts/fabboard-missions-echelle/.

---

### v3.37.0 — 2026-12-19

#### La buse et le trait de filament ne mordent plus le texte

- Imprimantes 3D : la buse et le trait de filament ont une zone réservée dans le coin haut droit de la tuile, au-dessus de la ligne du nom ; la boîte coupe tout débordement (overflow: hidden) et le trait est borné à cette zone.
- Une bande est réservée dans la tuile d'une imprimante active : le nom et le badge restent sous la buse quelle que soit la hauteur de la tuile. Le nom, le badge d'état, la barre et le pourcentage passent au-dessus de la buse (z-index), et un nom trop long est tronqué avec une ellipse (nom complet en infobulle) au lieu de déborder de la tuile ; en pause, la buse s'arrête aussi.
- Vérifié sans chevauchement avec un nom court et un nom long (« Prusa MINI+ », « Prusa MK4S avec enceinte »), aux tailles 0,50 / 1,00 / 3,00, en tuile et en plein écran, thème clair et sombre, buse animée ou à l'arrêt (animations réduites).
- Les hachures variante A et le remplissage de la barre restent inchangés ; le style Classique reste identique au pixel.

---

### v3.36.0 — 2026-12-19

#### Hachures animées sur la barre de progression des imprimantes

- Imprimantes 3D : hachures diagonales fines (45°) qui défilent en continu dans le remplissage de la barre de progression (variante A retenue par Steven, boucle lente de 2,8 s sans saut), en style Pundus seulement, sombre et clair ; seul transform est animé, léger pour le SoC d'une TV.
- Correctif du remplissage : le remplissage de la barre devient un bloc (display: block, position: relative, overflow: hidden) ; la largeur en pourcentage s'applique enfin et la barre se remplit vraiment, en tuile comme aux tailles 0,50 / 1,00 / 3,00.
- Imprimante active : l'état « En cours » est posé en classe JS sur la carte (pas de sélecteur :has, absent de certains navigateurs de TV) ; les hachures ne défilent que sur une imprimante en cours, et restent visibles et figées en pause ou à l'arrêt.
- Animations réduites (réglage ou prefers-reduced-motion) : hachures figées, barre et pourcentage lisibles. Le style Classique reste identique au pixel.

---

### v3.35.0 — 2026-12-19

#### Animations Pundus v2.1 sur les widgets FabBoard

- Animations Pundus validées par Steven portées sur les vrais widgets : cadran d'horloge et bascule de la minute, sablier et pulsation du timer, chiffres des compteurs, barres de répartition, cachet et point de retard des Missions, buse qui dépose le filament sur chaque imprimante en cours (remplace la vapeur), soleil qui tourne, nuage qui dérive et gouttes sous la pluie, arrivée de ligne et trait des activités, arrivée des tuiles et des cadres.
- Météo : marges dynamiques (icône et animation dégagées du coin haut gauche, textes dégagés du bas) et trois états Ensoleillé, Nuageux, Pluie alimentés par les vraies données du tableau ; l'icône et l'animation suivent l'état.
- Missions : en-tête à marges dynamiques et fond translucide une ligne sur deux dans « Le reste des missions », en tuile et en plein écran, sombre et clair, avec l'accent de catégorie.
- Slider de taille des widgets (0,50 à 3,00) : plancher 0,80 et plafonds par widget (horloge 1,20, compteurs 1,20, timer 1,10, répartition 1,40, Missions 1,00, imprimantes 1,10, météo 1,40, activités 1,25, plein écran Missions 1,00) ; lecture condensée de Missions sous 0,65 avec la colonne « Dernière étape » masquée ; plus de texte coupé ni hors cadre sur toute la plage, en tuile et en plein écran.
- Transitions de diapositives réglables dans Paramètres : fondu enchaîné par défaut (comme la maquette), glissement, papier tourné ou aucune ; le style Classique garde son fondu d'origine.
- Nouveau réglage « Animations réduites » dans Paramètres, en plus de la préférence système prefers-reduced-motion : aucune animation en cours, états finaux lisibles (cachet, sablier, cadran, buse) ; animations en transform et opacité pour ménager le SoC d'une TV ; style Classique identique au pixel.

---

### v3.34.0 — 2026-12-19

#### Accents Missions élargis et Menu de la semaine mis de côté

- Accents de catégorie : le rouge de la maquette Pundus revient, suivi de Rose, Violet, Orange, Brun et Ardoise après Production, Planning, Parc et Accueil ; la liste de la modale reste ordonnée (Automatique, les dix teintes, Aucun en fin).
- Les accents colorent le widget Missions en Pundus (panneau, cartes chaudes, pastilles, tableau) et en Classique (liseré, halo, pastilles et icônes), en sombre et en clair ; contrastes vérifiés dans le navigateur (encre/panneau et encre/tuile >= 4,5 en Pundus, accent/carte >= 6 en Classique).
- Menu de la semaine : Pronote étant clos depuis le 16/12/2026, le widget est mis de côté même si l'intégration Pronote est réactivée pour d'autres usages (FABSUITE_MENU_SEMAINE_ENABLED=0 par défaut) ; code et données conservés, /api/pretgo/menus en 503 sans appel à PretGo, aucun rafraîchissement de menu.
- Tableau TV : quand un widget est masqué, les widgets visibles remontent dans l'ordre de lecture du gabarit ; la case libérée n'est plus dessinée (ni trou entre deux widgets ni panneau vide), en Pundus comme en Classique.

---

### v3.33.0 — 2026-12-19

#### Missions Pundus : missions chaudes au-dessus et reste en dessous

- Missions en style Pundus : la tuile de grille reprend la disposition stable du widget — les missions chaudes en haut (1 à 3 selon la charge, toutes visibles) et le tableau « Le reste des missions » en dessous — avec cadres au trait de feutre, polices, pictos et grain Pundus ; le plein écran garde sa grille de trois missions chaudes et son tableau.
- L'accent de catégorie choisi colore tout le panneau Missions (fond, cadre, cartes chaudes, pastilles, tableau) en sombre et en clair ; Aucun laisse le panneau neutre.
- La tuile tient sans débordement ni texte tronqué aux tailles de grille 803×422, 515×281 et 371×422 ; en tuile étroite, les trois cartes chaudes partagent une ligne et le reste s'affiche en lignes compactes ; le Classique reste identique au pixel.
- La rotation des missions chaudes reste active sur slide fixe (bannière suivante après ~9 s), vérifiée aussi en Classique.

---

### v3.32.0 — 2026-12-19

#### Missions Pundus à l'accent de catégorie et rotation sur slide fixe

- Missions Pundus : le panneau, le cadre, les pastilles et la bannière chaude suivent l'accent de catégorie choisi dans la modale, en sombre et en clair, avec les palettes Production (bleu), Planning (ambre), Parc (menthe) et Accueil (sarcelle) ; Aucun laisse le panneau neutre. Automatique reprend Planning comme en Classique ; les autres panneaux Pundus gardent leur couleur.
- Missions : la rotation des missions chaudes continue même sur une slide fixe, pour afficher toutes les missions chaudes au lieu de rester bloquée sur la première ; le défilement des listes reste en pause sur slide fixe.
- Tests de contraste (encre/fond >= 4,5) pour chaque accent en sombre et en clair, Classique inchangé.

---

### v3.31.0 — 2026-12-18

#### Widgets FabBoard : direction Verre & halo

- Direction Verre & halo : cartes en verre, halos ambiants derrière les groupes, chip d'icône plein, liseré et halo derrière la valeur clé ; la couleur ne remplit jamais la carte.
- Chiffres héros figés : 1 284 en 124 px (Compteurs), total en 114 px (Répartition) en grande carte, avec repli adaptatif en carte étroite pour garder la liste entière ; 4 imprimantes et 8 missions à faire en 118–136 px ; thème clair et sombre par widget, fond de page lié au thème de l'application.
- Missions plein écran : héros à gauche, trois missions chaudes à droite, tableau avec colonne Service (liseré, pastille et point couleur) ; en carte 2×2, héros et mission chaude unique.
- Réglage « Accent de catégorie » dans la modale (Automatique, Aucun, Production, Planning, Parc, Accueil) ; mapping par défaut Compteurs/Répartition = Production, Imprimantes = Parc, Missions = Planning, accent neutre pour les autres widgets.
- Repli sans flou quand backdrop-filter est absent ou avec prefers-reduced-transparency (cartes opaques, contrastes vérifiés) ; échelle 0,50×–4×, rotation des bannières, filtre de dépendances, CSRF et PrêtGo masqué conservés.

---

### v3.30.0 — 2026-12-18

#### Jeton CSRF autonome sur une page restée ouverte

- Écran TV et widgets : après un 403 « Jeton CSRF manquant ou invalide » (session expirée pendant que la page reste ouverte), la page demande un jeton frais à GET /admin/csrf-token, met à jour son jeton et rejoue la requête une seule fois, sans rechargement ni clavier ; les widgets rendus en parallèle partagent une seule demande.
- Slides, paramètres et médias : même reprise pour les écritures ; avec un jeton frais, une session administrateur expirée redemande la connexion (401) au lieu d'un faux refus CSRF.
- Connexion, mot de passe et déverrouillage : le formulaire demande un jeton frais avant l'envoi, sans recharger la page ; si la demande échoue, l'envoi garde le comportement précédent. Le contrôle CSRF reste actif côté serveur.
- Socle partagé fabsuite_core/auth.py (cinq copies alignées), tests serveur et navigateur (Node) et vérification sur serveur réel.

---

### v3.29.0 — 2026-12-17

#### Widgets FabBoard : échelle d'affichage fine des widgets

- Échelle TV : le réglage « Échelle d'affichage (TV) » devient un curseur de 0,50× à 4× par pas de 0,05× avec boutons − / + et valeur en clair (« 1,10× »), pour choisir par exemple 1,05 / 1,10 / 1,15 / 1,20 entre 1× et 1,25×.
- Rendu TV : la valeur fine est appliquée par la variable --ws en style inline, avec la classe widget-scale-* et le sélecteur existant conservés ; défaut 1× et anciennes valeurs 1, 1.25, 1.5, 2, 2.5, 3, 4 inchangés, tailles en cqw et thèmes clair/sombre préservés.
- Éditeur /slides : l'aperçu reflète l'échelle avec un badge ; la valeur est validée côté client et serveur (0,5 à 4, nombre fini, valeur invalide retombée sur 1).
- Tests de régression et captures Playwright avant/après à 1×, 1,10× et 1,25× dans tools/bug_hunter/captures/2026-12-17-echelle-fine-widgets/.

---

### v3.28.1 — 2026-12-17

#### Widgets FabBoard : mission de service épinglée dans le filtre Missions

- Missions : correction de la rotation des bandeaux chauds en mode « Uniquement avec service externe » — la rotation est faite par groupe de service ; une mission de service épinglée reste visible dans son groupe au lieu de disparaître quand un autre service tourne.
- Détection de service renforcée (service_id, depend_service_externe, service_nom, service imbriqué) sans changer les filtres ni les réglages existants.
- Tests de régression et captures Playwright avant/après dans tools/bug_hunter/captures/2026-12-17-missions-filtre-service/.

---

### v3.28.0 — 2026-12-17

#### Widgets FabBoard : Horloge, Timer, Missions et défilement TV

- Horloge : date sobre « jeudi 17 décembre » en minuscules sans année, option date masquée sans trou, heure serveur unique getServerNow() dès le premier affichage, 12 h avec AM/PM discret.
- Timer : affichage compact automatique débrayable (jours + heures au-delà de 24 h, heures + minutes entre 1 h et 24 h, minutes + secondes sous 1 h), chiffres agrandis, échéance « Terminé depuis … » ou message personnalisé au lieu des zéros.
- Missions : bannière chaude unique colorée par service avec « En retard X j » et auteur, rotation des missions chaudes (nombre 1 à 3 conservé), filtre par service en pastilles défilantes, filtre externe et thème clair/sombre conservés.
- Listes TV : défilement doux par pages toutes les 9 s avec pause sur slide fixe pour Activités, Consommations, Stats, Imprimantes, Missions, Dépendances et Menus PrêtGo ; page conservée au rafraîchissement, zones débordantes vérifiées.
- PrêtGo reste masqué par défaut ; tests et captures Playwright avant/après.

---

### v3.27.0 — 2026-12-17

#### Widgets FabBoard : thème clair/sombre, correctifs de l'audit et données dépassements

- Thème Clair/Sombre pour tous les widgets FabBoard (réglage Affichage, Sombre par défaut) : fonds, textes, tableaux, jauges, puces et états lisibles dans les deux thèmes, y compris PrêtGo.
- Dépassements de seuil : données exposées dans /api/dashboard/data et configuration complète (source_id, max_items, thème) ; lignes type/date/projet repliées ; rouage fonctionnel.
- Missions en tuile étroite : cartes chaudes pleine largeur sur une colonne et tableau en liste à deux lignes sans troncature ni débordement ; dépendances, texte libre, compteurs, machines et imprimantes adaptés aux petites tuiles.
- Météo (°F, source_id, casse de phrase, icône brouillard), imprimantes (normalisation Repetier/PrusaLink, afficher_inactives, choix PrusaLink), page web replacée sous le bandeau, Timer nettoyé et validé, états image/GIF cassés et accents corrigés.
- Sources : plus de repli sur une autre source avec source_id (états « Source indisponible » / « Fabtrack non connecté ») ; menus PrêtGo repliés ; filtre_urgence retiré ; widgets PrêtGo toujours masqués par défaut.

---

### v3.26.0 — 2026-12-17

#### Widget Missions : avatar, retour à la ligne, filtre externe ; Horloge et Timer adaptatifs

- Widget Missions : colonne Dernière étape avec photo ronde du préparateur (repli initiales + couleur si image absente), nom complet retiré (infobulle), retour à la ligne automatique dans le tableau et carte chaude limitée à 3 lignes.
- Widget Missions : réglage « Missions avec service externe » (Toutes / Uniquement avec service externe / Masquer celles avec service externe) ; en mode unique, missions groupées par service dans l'ordre FabTrack avec pastille de service, missions chaudes et tableau conservés.
- Widgets Horloge et Timer adaptatifs (requêtes de conteneur) : heure, date et compte à rebours lisibles sans débordement à la taille minimale x1 comme dans les grandes tuiles ; Timer en grille 2 × 2 dans les tuiles étroites.
- FabBoard transmet l'URL de la source FabTrack au widget pour résoudre les chemins des photos de préparateurs.

---

### v3.25.0 — 2026-12-17

#### Widget Missions en disposition G et thème Clair/Sombre

- Widget Missions : bandeau adaptatif de 1 à 3 missions chaudes (Épinglées + Mix : retard ou échéance à 7 jours, échéance à 30 jours, Urgente, Haute ; égalités départagées par retard, urgence puis ordre de la liste) et tableau compact Mission, Catégorie, État, Dernière étape, Retard, sans doublon, missions terminées exclues.
- Réglage d'affichage Clair/Sombre par widget Missions (Sombre par défaut, thème actuel conservé) ; jetons CSS communs dans static/css/widgets-theme.css, appliqués au seul widget Missions. Guideline : docs/STYLE-FABSUITE.md §11.
- Slides : le déverrouillage admin de 30 minutes n'est plus redemandé à chaque ajout, modification, réordonnancement ou suppression ; les requêtes en attente après une confirmation rejouent sans nouveau dialogue.
- Socle partagé : plus de faux refus CSRF après connexion admin sur un brouillon restauré ; copies alignées.

---

### v3.24.4 — 2026-12-16

#### Widgets Pronote masqués par défaut

- Widgets Tournée du jour et Menu de la semaine retirés de la liste et des slides quand l'intégration est coupée ; données existantes conservées.
- Proxys /api/pretgo/* en 503 sans appel à PretGo ni Pronote ; avertissement de jeton supprimé.
- Réactivation par FABSUITE_PRONOTE_ENABLED=1 puis redémarrage.

---

### v3.24.3 — 2026-12-16

#### Identification admin unique

- Connexion admin : les réglages s'ouvrent directement après l'identification, sans second écran de mot de passe (verrou de 30 minutes conservé) ; la connexion OIDC et la session partagée suivent la même règle.

---

### v3.24.2 — 2026-12-16

#### Socle d'accès : exports CSV/PDF sous confirmation admin

- Le socle d'accès admin gère désormais les téléchargements GET d'export CSV/PDF : en niveau libre le fichier part directement ; en niveau coché ou verrouillé, une fenêtre demande le mot de passe admin, nomme l'action et rappelle que la session du poste reste ouverte, puis le téléchargement est rejoué avec un jeton court signé lié à l'action.
- Sans jeton, un GET direct sur une route d'export est refusé en 403, pour un administrateur connecté comme pour un visiteur anonyme.
- FabBoard n'a pas d'export CSV/PDF à ce jour.

---

### v3.24.1 — 2026-12-16

#### Quitter le poste sans redirection

- « Quitter le poste » ferme toujours la session côté serveur, mais la page en cours reste affichée : un bandeau confirme « Le poste est verrouillé. La session est fermée. » avec un bouton Connexion qui ramène sur la même page après reconnexion.
- Le menu compte repasse en non connecté sans recharger la page ; les pages d'administration restent affichées et leurs actions redemandent la connexion.
- Les écritures protégées redemandent la connexion comme avant, y compris depuis la page laissée ouverte ; le jeton CSRF de la page est conservé sans marqueur d'administration.

---

### v3.24.0 — 2026-12-16

#### Accès admin réglable par action

- Page /acces-admin : onglet de l'application, actions classées libre, proposée (coché) ou toujours protégée ; les actions toujours protégées sont verrouillées avec cadenas et refusées côté serveur si on tente de les désactiver.
- Chaque écriture protégée demande le mot de passe admin une seule fois, sans quitter la page ni perdre la saisie ; la session du poste reste ouverte.
- Les exports CSV/PDF restent classés « coché » et ne demandent pas encore de mot de passe.

---

### v3.23.2 — 2026-12-15

#### Le poste reste connecté toute la journée

- La session de poste tient 24 h d'inactivité et son cookie est persistant : fermer puis rouvrir le navigateur ne déconnecte plus.
- Le menu du compte propose « Quitter le poste », avec une confirmation sobre ; la session est coupée, retour à la connexion et brouillons locaux de saisie effacés.
- Le verrou des réglages de 30 minutes reste limité aux paramètres ; l'écran et ses widgets ne demandent jamais le mot de passe.
- Les écritures restent protégées par la session admin ; si elle tombe, le brouillon de saisie déjà en place est conservé.

---

### v3.23.1 — 2026-12-15

#### Brouillon de saisie fiabilisé

- Le brouillon de saisie commun garde aussi les champs cachés autorisés et les champs ajoutés après le chargement, puis les restaure après reconnexion.
- Une écriture pleine page réussie efface le brouillon de sa page d'origine sans bloquer le brouillon d'une autre page.

---

### v3.23.0 — 2026-12-14

#### En-tête collant et filet d'accent en bas

- Le filet plein de 5 px prend l'accent FabBoard des jetons partagés #caade5 ; il reste en bas de l'en-tête et défile avec lui.
- L'en-tête est déclaré collant dans le CSS de l'application : la barre reste en haut de la fenêtre, au-dessus du contenu, et ses menus restent au-dessus des cartes.

---

### v3.22.0 — 2026-12-13

#### Une seule connexion pour les cinq applications

- Se connecter à l'administration de FabBoard ouvre aussi FabHome, Fabtrack, PretGo et FabInventory, sans ressaisir le mot de passe.
- La déconnexion ferme les cinq applications ; une réinitialisation du compte admin révoque les sessions partout.
- Sans FABSUITE_SESSION_SECRET, chaque application garde son cookie comme avant.

---

### v3.21.0 — 2026-12-13

#### Écritures réservées à l'administrateur

- Créer, modifier, réordonner ou supprimer une slide, envoyer un média, changer un réglage ou une source demande désormais une connexion administrateur.
- L'écran TV, la lecture des slides, la liste des médias et le rendu des widgets restent publics : un visiteur n'écrit plus rien.

---

### v3.20.7 — 2026-12-13

#### Postes de comptoir : module partage

- La copie partagee `fabsuite_core/poste.py` suit Fabtrack et PretGo : postes de comptoir, cookies signes et traces. Aucun ecran, aucune route et aucune donnee ne changent dans cette application.

---

### v3.20.6 — 2026-12-12

#### Données indisponibles avec retour sur place

- Quand une réponse de l'application est illisible ou absente, un message global « Données indisponibles » s'affiche en français.
- Le bouton « Réessayer » relance le chargement sans recharger la page ; le message disparaît dès que les données reviennent.

---

### v3.20.5 — 2026-12-12

#### Page 500 avec message

- La page 500 affiche un message au lieu d'une coquille vide

---

### v3.20.4 — 2026-12-12

#### Numérotation des slides sans trou

- La liste des slides numérote de 1 à N sans trou après une suppression ; le numéro vient de la position affichée, plus du champ ordre stocké.
- La suppression recale le champ ordre de 1 à N : l'API des slides et l'écran TV ne renvoient plus de suite 1, 3, 4.

---

### v3.20.3 — 2026-12-11

#### Résolution d'adresses partagée

- La résolution d'adresses suit `FABSUITE_DOMAINE` : `https://<nom>.<domaine>` quand le domaine est renseigné, adresse locale sinon. Le module `fabsuite_core/adresses.py` est le même dans les cinq applications.
- Aucun écran, aucune couleur et aucune fonctionnalité ne changent.

---

### v3.20.2 — 2026-12-10

#### Médias et Slides vérifiés sur une base vide

- Les pages Médias et Slides sont maintenant testées sur une base vide : elles s'affichent sans erreur et leurs boutons répondent.
- Le pied de l'aperçu des slides ne garde plus le nom et la durée de la slide supprimée.
- La page Médias et la page Slides restent protégées par la connexion administrateur.

---

### v3.20.1 — 2026-12-10

#### Mode debug coupé et limite de connexion unique

- Le mode debug Flask reste coupé sans `FLASK_DEBUG=1` : l'application démarre sans la console Werkzeug, même hors Docker.
- La limitation de connexion passe à 5 échecs par IP sur 15 minutes, comme FabInventory, au lieu d'une minute.
- Les fenêtres de formulaire s'ouvrent de nouveau au-dessus de leur voile : l'animation de page ne bloque plus leurs boutons.

---

### v3.20.0 — 2026-12-08

#### P57 — mode SSO, mode local et mode secours

- Trois états de connexion — `local`, `sso`, `secours` — exposés par `fabsuite_core/sso_mode.py`, module identique dans les cinq applications. Sans configuration OIDC, rien ne change : formulaire local, comme aujourd'hui.
- En mode `sso` (fournisseur joignable), `/admin/login` en GET comme en POST redirige vers `/oidc/login` : plus aucun formulaire local, même en tapant l'adresse à la main. Aucune autre page d'administration ne change.
- Fournisseur injoignable : retour automatique au formulaire local avec le bandeau « mode secours » en haut du gabarit commun ; il disparaît seul au retour du fournisseur. Sonde de 2 s lancée en arrière-plan, résultat gardé 30 s, jamais d'erreur 500.
- Mode `sso` avec mot de passe admin encore celui d'usine : avertissement dans le journal et dans `/api/fabsuite/health`, sans blocage ni changement de mot de passe — la porte de secours doit rester utilisable.
- Tests : trois états, redirection GET et POST, bandeau présent puis absent, sonde en erreur, cache sans attente réelle, contrat des cinq copies. `docs/IDENTITY.md` décrit les états et le retour en local (retirer la configuration OIDC).

---

### v3.19.0 — 2026-12-08

#### Le sélecteur de profil sur FabBoard

- Sur un écran TV sans compte ouvert, rien ne change : aucune plaque de connexion n'apparaît sur l'affichage public.
- Dès qu'un compte local est ouvert, une pastille discrète se pose en haut à gauche de la TV ; sur les pages Slides, Paramètres et Médias, elle prend place à gauche de la barre.
- Le menu montre les initiales, le nom, « Changer de profil » et « Se déconnecter » ; un avatar déposé à la main dans static/avatars/ remplace les initiales.
- Les slides, les widgets et les réglages ne changent pas : le sélecteur flotte au-dessus sans déplacer la mise en page.

---

### v3.18.2 — 2026-12-08

#### Retrait de l'icône maison et du bouton flottant

- L'icône maison ajoutée par erreur dans la barre de navigation est retirée, avec son script, son style et le réglage du port FabHome.
- Le bouton flottant du tableau de bord TV est retiré : l'écran garde ses widgets et ses couleurs.

---

### v3.18.1 — 2026-12-08

#### Retour discret au lanceur FabHome

- Une icône maison discrète, juste après le nom de l'application, ramène au lanceur FabHome sans quitter la page en cours.
- Quand FabHome a ouvert l'application dans une fenêtre liée, le bouton ramène à cette fenêtre ; sinon FabHome s'ouvre dans une nouvelle fenêtre, sans perdre un formulaire non enregistré.
- Sur le dashboard TV, qui n'a pas de barre de navigation, le retour est un petit bouton flottant en bas à gauche, sous l'overlay prioritaire.

---

### v3.18.0 — 2026-12-07

#### Mode application : manifeste PWA

- Mode application : manifeste PWA standalone avec nom, nom court, start_url, scope et couleurs de la charte.
- Icônes 192×192 et 512×512 dérivées du logo existant, liées dans le <head> avec theme-color.
- Le widget TV et le kiosque plein écran ne changent pas ; seules les icônes et le manifeste sont ajoutés.

---

### v3.17.2 — 2026-12-07

#### Client PretGo : tournée à l'heure de départ

- Client PretGo partagé : lit le mode instantané et la durée, et affiche le bandeau pause des tournées ; aucun changement d'usage.

---

### v3.17.1 — 2026-12-07

#### Menu de la semaine lisible à 3 m

- Le widget Menu de la semaine affiche par défaut le midi seul ; le réglage du widget permet soir seul ou midi et soir, sans modifier les données PretGo.
- Mode compact actif par défaut : une ligne n'est masquée que si son texte (plat, allergènes, labels) est identique pour chacun des jours affichés. Un seul jour différent — menu de Noël — la garde visible partout ; si toutes les lignes seraient masquées, le menu reste affiché.
- Emojis de plats par mots-clés français, insensibles à la casse, aux accents et au pluriel : une trentaine d'entrées, et aucune icône quand aucun mot ne correspond.
- Texte des plats porté à environ 32 px plein écran 1920 (15 px auparavant) et ajustement automatique de la hauteur, rejoué quand la place change (bandeau d'état, rotation, redimensionnement) : à l'échelle 2× en plein écran, aucune colonne ne déborde ; dans une cellule plus petite que le menu, la colonne défile au lieu d'être rognée.

---

### v3.17.0 — 2026-12-07

#### Retrait définitif de CalDAV

- Le type de source Nextcloud CalDAV et le widget calendrier sont retirés ; la source « Calendrier Fablab » et son cache sont supprimés au démarrage, sans toucher aux autres sources ni aux autres widgets.
- Le worker ne récupère plus ni iCal ni événements de calendrier ; la dépendance caldav, les écrans et la documentation associée disparaissent.

---

### v3.16.4 — 2026-12-07

#### Menu de la semaine : lisibilité TV et états propres

- Menu de la semaine : le cache est indexé par lundi ; au passage de semaine, FabBoard redemande la nouvelle semaine au lieu de servir l'ancienne ou d'afficher une erreur
- Le texte suit la largeur réelle du widget (plus grand plein écran 1920, compact en demi-largeur) ; à l'échelle 2×, la colonne du jour défile
- Les états vide et refus de droit des deux widgets PretGo utilisent Bootstrap Icons et ont été relus à 1920×1080, sans débordement de page

---

### v3.16.3 — 2026-12-07

#### Entretien : résolveur de GIF protégé contre le DNS rebinding

- Le résolveur de GIF épingle l'adresse DNS validée pour la connexion réelle et refuse aussi le CGNAT, le site-local IPv6 et les métadonnées cloud (Alibaba, Oracle) : un domaine public qui résout vers le loopback, le LAN ou ces adresses ne peut plus les joindre (DNS rebinding)

---

### v3.16.2 — 2026-12-07

#### Nettoyage : styles morts

- Retrait de règles CSS jamais appliquées : anciennes classes de police, états du widget GIF, animation d'apparition et surcharge d'affichage.
- Aucun changement d'affichage : aucun template ni script ne générait ces classes.

---

### v3.16.1 — 2026-12-07

#### Sécurité : résolution de GIF bornée

- Le résolveur de GIF refuse les adresses internes (loopback, réseau local, métadonnées cloud) et les redirections vers celles-ci.
- Chaque saut de redirection est validé et la réponse distante est bornée en taille.

---

### v3.16.0 — 2026-12-06

#### Connexion FabDesk (OIDC) optionnelle

- FabBoard peut ouvrir la session d'administration depuis le Keycloak FabDesk : bouton « Se connecter avec FabDesk », PKCE S256, state et nonce en session, vérification RS256 du jeton et contrôle du groupe admin.
- Le SSO reste inactif par défaut ; sans FABSUITE_OIDC_*, la connexion locale, la page et la déconnexion sont inchangées. La déconnexion SSO ferme aussi la session du fournisseur.

---

### v3.15.2 — 2026-12-06

#### Socle OIDC partagé (inactif)

- Le socle partagé embarque un module OIDC inerte par défaut : configuration, PKCE S256, échange de code et vérification RS256 des ID tokens.
- Aucune route, session ni page de connexion ne change ; OIDC reste désactivé sans FABSUITE_OIDC_ENABLED.

---

### v3.15.1 — 2026-12-06

#### Jeton PretGo automatique et widgets indisponibles sans jeton

- Le jeton partagé PRETGO_API_TOKEN est désormais généré automatiquement une seule fois dans le .env racine, à l'installation et à la mise à jour, par fabsuite-ubuntu.sh ou scripts/ensure_pretgo_token.py. Une valeur existante ou modifiée volontairement n'est jamais remplacée.
- Sans jeton, FabBoard démarre quand même : les widgets Tournée du jour et Menu de la semaine restent en état indisponible, les autres widgets continuent de fonctionner et un avertissement explicite est écrit dans le journal.
- Documentation du jeton dans README.md, INSTALL_UBUNTU.md et FabBoard/README.md (génération automatique, rotation volontaire, transmission par le compose racine) et tests de génération, de non-régénération et de démarrage sans jeton.

---

### v3.15.0 — 2026-12-06

#### Widgets Tournée et Menus PretGo

- Deux nouveaux widgets, « Tournée du jour » et « Menu de la semaine », lisent en lecture seule la tournée Pronote et les menus de la semaine en cours exposés par PretGo. La tournée affiche les arrêts, salles, élèves, le compteur, un bandeau de sélection partielle et l'horodatage ; les menus affichent midi et soir, le jour courant, les allergènes et les labels qualité.
- Le client PretGo commun est ajouté aux quatre copies vendored de fabsuite_core. Il utilise le jeton PRETGO_API_TOKEN, un délai court, une seule tentative et distingue explicitement donnée fraîche, donnée en cache et indisponible. FabBoard ne se connecte jamais à Pronote et ne stocke aucun identifiant Pronote.
- Le proxy FabBoard garde un cache mémoire de 60 secondes par défaut et conserve la dernière donnée connue jusqu'à 24 h : les widgets affichent son âge au lieu d'une page vide. Une réponse de menus hors semaine courante est rejetée. PRETGO_URL et PRETGO_API_TOKEN sont configurables dans le compose et les .env.example, avec les défauts localhost, host.docker.internal et service pretgo selon le déploiement.
- Tests : widgets serveur et rendu JavaScript avec données injectées, sélection partielle, semaine courante seulement, repli sur cache, PretGo indisponible, jeton refusé, contrat des quatre copies fabsuite_core et non-régression FabBoard.

---

### v3.14.0 — 2026-12-05

#### Planning d'affichage par slide

- Chaque slide peut être limitée à certains jours et à une plage horaire, avec une priorité. Les plages qui passent minuit (22:00 → 06:00) sont acceptées et la priorité la plus haute passe d'abord.
- Le planning est désactivé par défaut : une slide sans restriction continue à tourner normalement, les autres sont sautées hors de leur plage. Le changement s'applique en fin de cycle, sans rechargement de page.
- Dès qu'une slide d'un écran est planifiée, une slide de repli active de ce même écran doit être choisie dans Paramètres → Écrans. Elle est affichée seule si aucune autre slide ne s'applique : l'écran ne reste jamais vide.

---

### v3.13.0 — 2026-12-05

#### Bandeau d'état manuel sur l'écran TV

- Un bandeau fin et non bloquant affiche un message court au-dessus des slides, avec une échéance facultative ; il disparaît automatiquement à l'échéance et ne recouvre jamais le contenu, les slides étant décalées de sa hauteur.
- Réglage dans Paramètres : activer le bandeau, saisir le message (200 caractères) et fixer ou non une date et une heure de retrait. La pause et l'indisponibilité manuelle restent prioritaires et plein écran.
- L'échéance est évaluée côté serveur toutes les cinq secondes : les deux écrans s'accordent même si leur horloge dérive.

---

### v3.12.1 — 2026-12-05

#### Tests JavaScript portables sous Windows

- Les trois tests JavaScript de FabBoard décodent désormais les sorties Node en UTF-8, ce qui les rend indépendants de la locale Windows (cp1252).
- Les onze échecs locaux sous Windows sont corrigés ; le rendu et les fonctionnalités de l'application restent inchangés.

---

### v3.12.0 — 2026-12-05

#### Récupération admin et révocation des sessions

- Le CLI local suite_admin.py réinitialise le compte admin de FabBoard avec sauvegarde, écriture atomique et audit auth_reset_cli, sans route HTTP.
- session_version révoque les sessions ouvertes après un reset ou un changement de mot de passe.
- Le mot de passe est accepté par génération ou entrée standard, jamais en argument.

---

### v3.11.2 — 2026-12-05

#### Sauvegardes SQLite cohérentes

- Le socle partagé FabBoard embarque une copie SQLite cohérente qui inclut le journal WAL, sans archiver les fichiers -wal/-shm à la place de la base.

---

### v3.11.1 — 2026-12-02

#### Correction de l'affichage des auteurs

- Les noms d'auteur contenant des guillemets n'altèrent plus les infobulles des pastilles dans les widgets « Missions Fabtrack » et « Dépendances externes ».
- Le rendu existant et les payloads sans auteur restent inchangés.

---

### v3.11.0 — 2026-12-02

#### Auteur des étapes dans les widgets missions

- Widgets « Missions Fabtrack » et « Dépendances externes » : la dernière étape affiche désormais son auteur, avec une pastille d'initiales, un anneau de couleur et le nom complet.
- Les payloads Fabtrack antérieurs, sans auteur, gardent exactement l'affichage actuel.

---

### v3.10.0 — 2026-11-30

#### Authentification unifiée et suite e2e

- Authentification unifiée : les applications de la suite partagent la même implémentation de session et les mêmes écrans de connexion, l'ancien système de connexion PretGo étant retiré.
- Suite e2e : des parcours Playwright d'authentification et métier tournent désormais dans la CI à chaque push.

---

### v3.9.1 — 2026-11-26

#### Missions : masquer celles qui dépendent d'un service

- Widget « Missions Fabtrack » : une nouvelle option « Afficher les missions dépendantes d'un service », cochée par défaut, permet de masquer les missions rattachées à un service Fabtrack — celles que présente aussi le widget « Dépendances externes ».
- Sur une installation à un seul écran, les deux widgets peuvent désormais coexister sans doublon : les dépendances restent dans leur widget dédié, ou dans la liste des missions si l'option est laissée active.
- La détection reprend celle des dépendances externes (service_id, puis depend_service_externe, puis service_nom) : les configurations existantes, sans la clé, et les payloads anciens gardent exactement l'affichage actuel. Le filtre s'applique aussi à la colonne « Terminé » et aux compteurs.

---

### v3.9.0 — 2026-11-26

#### Layouts variés et tailles personnalisables

- Sept nouveaux gabarits (grand gauche + 3 droite, grand droite + 2 gauche, grilles 4×1, 4×2 et 3×3, grand haut + 4 bas, barre gauche + grille 2×2) sont proposés en plus des dix existants.
- Chaque slide peut désormais ajuster à la souris la largeur de ses colonnes et la hauteur de ses lignes : l'outil « Ajuster » affiche des séparateurs dans l'aperçu, le glisser est sauvegardé automatiquement, et un bouton réinitialise la disposition.
- La personnalisation est stockée par slide dans une colonne optionnelle ; sans réglage, les gabarits gardent exactement leurs pistes égales et le ratio de hauteur historique. La migration est idempotente et ne modifie aucun layout existant.

---

### v3.8.13 — 2026-11-26

#### Cache des assets et widgets lisibles en cellules étroites

- Tous les CSS/JS locaux (style.css, utils.js, slides.css, parametres.js et Bootstrap) suivent désormais la version de l'application : un changement de version invalide leur cache au lieu de laisser d'anciens fichiers.
- Le timer passe en grille 2×2 sans séparateurs dans les cellules de moins de 300 px, et garde une seule ligne au-delà : plus de débordement à 1280/1366/1440, avec des unités lisibles dans les cellules étroites.
- La météo contient son chiffre principal dans sa boîte de ligne (line-height 1.2), sans débordement vertical.

---

### v3.8.12 — 2026-11-25

#### Défilement automatique : la page courante survit aux rafraîchissements

- Widget « Dépendances externes » : chaque rafraîchissement du store (30 s par défaut) réécrivait la liste et relançait le défilement en page 1. La page 2, à 53 px, ne restait affichée que quelques instants.
- Le rendu n'est réécrit que si le HTML change : à contenu identique, la liste, la position de défilement et le minuteur sont conservés. Un vrai changement de contenu repart en page 1, et le minuteur est relancé s'il s'était arrêté.
- Couverture : le pilote Node simule deux pages et deux tours (0 → 200 → 0 → 200) avec un refresh entre chaque ; la page 2 reste à 200 px sans réécriture ni minuteur recréé, et un changement de contenu réécrit une fois puis repart à 0. Vérifié aussi dans la slide sur deux cycles de rafraîchissement réels (intervalle 10 s).

---

### v3.8.11 — 2026-11-25

#### Écran de pause : largeur logique sans container-type

- Écran de pause : le texte se dimensionne désormais avec `--lw`, la même largeur logique que les widgets (1vw en paysage, 1vh en portrait), au lieu d'unités de conteneur (cqw).
- `container-type` est retiré de l'overlay : plus de containment (layout/style/inline-size) ni de containing block implicite pour d'éventuels descendants fixed, et plus de doublons de déclarations vw/cqw.
- Vérification navigateur : géométrie, centrage, padding et tailles de texte identiques au pixel en paysage, portrait et portrait inversé (1920×1080 et 1440×810) ; modes image et vidéo toujours en 1920×1080, `object-fit: cover`.

---

### v3.8.10 — 2026-11-25

#### Filtre de services simplifié, message d'attente raccourci

- Widget « Dépendances externes » : une seule normalisation (sans accents ni casse) sert désormais au filtre de services, aux statuts et aux regroupements ; le helper `sansAccents` et le remplacement ad hoc de `estTerminee` disparaissent.
- Quand aucun service ne correspond au filtre, le message ne liste plus jusqu'à 8 noms de services (plusieurs lignes sur une TV en portrait) : il reste « Aucune mission en attente des services sélectionnés ».
- Couverture : les six scénarios de filtre du pilote Node sont ramenés à trois — saisie partielle + plusieurs services + accents oubliés, noms complets, aucun résultat — avec une fixture de missions partagée ; le filtre vide reste couvert par les scénarios sans config `services`.

---

### v3.8.9 — 2026-11-25

#### Échéances du widget Dépendances externes : plus de décalage d'un jour

- Widget « Dépendances externes » : une échéance `YYYY-MM-DD` était lue à minuit UTC puis affichée en heure locale. À l'ouest de Greenwich, « 2026-11-15 » s'affichait « 14 nov. » et le décompte « En retard » pouvait glisser d'un jour.
- La date est désormais construite dans le fuseau du navigateur (date civile), sans changer le format ni les seuils des badges.
- Couverture : le pilote Node est rejoué avec `TZ=America/New_York` ; deux scénarios à date fixe vérifient qu'une échéance terminée et une échéance active restent au 15 novembre (échec avec l'ancienne lecture UTC).

---

### v3.8.8 — 2026-11-25

#### Filtre de services : la saisie partielle suffit

- Widget « Dépendances externes » : le filtre de services exigeait le nom exact — « Imprimerie » n'affichait rien alors que « Imprimerie municipale » fonctionnait.
- La comparaison accepte désormais une saisie partielle, sans tenir compte de la casse ni des accents (« periscolaire » trouve « Périscolaire »). Un nom complet continue de ne sélectionner que lui, et plusieurs saisies séparées par des virgules se cumulent.
- Quand le filtre ne correspond à rien, le message d'attente indique les services connus des missions, pour repérer une faute de frappe.
- Couverture : six scénarios de filtre dans le pilote Node (partiel, nom complet, multi, accents, filtre vide, inconnu).

---

### v3.8.7 — 2026-11-25

#### Réglage des missions terminées à nouveau visible

- Widget « Dépendances externes » : le réglage « Inclure les missions terminées » n'apparaissait pas dans le panneau de configuration d'un navigateur ayant déjà ouvert la page Slides — `slides.js` était chargé avec un numéro de cache figé (`?v=20260308-no-tenor`). Il suit désormais la version de l'application, comme `dashboard.js`.
- Le widget garde donc, comme le widget « Missions » avec « Afficher Terminé », la possibilité de ne pas afficher les missions terminées : case décochée par défaut, elles sont masquées.
- Couverture : test des pages (tous les scripts doivent être versionnés par `app_version`) et test du panneau de configuration du widget (case `inclure_terminees`, décochée par défaut).

---

### v3.8.6 — 2026-11-25

#### Dépendances externes : défilement automatique

- Widget « Dépendances externes » : dans une cellule 2×2, la liste dépassait la cellule et défilait en interne, mais personne ne fait défiler une TV — les groupes au-delà du visible restaient inaccessibles.
- La vue avance désormais seule : une page toutes les 10 s, chaque page démarrant sur une mission entière, puis retour en haut après la dernière. Rien ne bouge quand tout tient dans la cellule.
- La barre de défilement est masquée, elle n'avait plus d'utilité.
- Couverture : calcul des pages testé sous Node (contenu qui tient, alignement sur le haut des missions, bornes désordonnées, cas réel de la slide) ; cadence et remise en haut vérifiées dans une slide 2×2 à 1920×1080.

---

### v3.8.5 — 2026-11-25

#### Dépendances externes lisible à distance

- Widget « Dépendances externes » : à l'échelle 1 sur une TV 1920×1080, les titres de mission tombaient à 11,5 px et les badges à 8,8 px, illisibles à distance.
- Les tailles de texte suivent désormais la largeur logique de l'écran (`--lw`) avec des bornes basses et hautes : à 1920×1080 en échelle 1, titre de mission ~18 px, étape ~15 px, badges ~13 px. Les échelles 1,25 à 4 restent multiplicatives.
- Vérification navigateur dans une vraie slide 2×2 à 1920×1080 (paysage, échelle 1) : tailles relevées, aucun débordement horizontal, liste défilante conservée.

---

### v3.8.4 — 2026-11-25

#### Missions terminées lisibles dans les dépendances

- Widget « Dépendances externes » : une mission terminée pouvait s'afficher « À faire » avec une échéance « En retard (10j) ». Le badge « Terminé » s'appuie désormais sur un statut normalisé (casse, accents) et, à défaut de statut, sur `completed_at` des payloads antérieurs au marqueur.
- L'échéance d'une mission terminée reste affichée pour situer la mission, en style neutre : plus de « En retard » ni d'« Aujourd'hui ».
- L'option « Inclure les missions terminées » accepte aussi 1 et "1", pour les configurations éditées à la main qui la laissaient sans effet.
- Couverture : pilote Node `FabBoard/tests/js/dependances_widget_check.js` et 7 tests unittest sur le rendu (statut, échéance neutre, option, non-régression d'une mission active en retard).

---

### v3.8.3 — 2026-11-25

#### Texte des widgets à l'échelle de la largeur logique

- Les tailles de texte des widgets (horloge, météo, texte libre, timer) étaient en vw, c'est-à-dire sur la largeur physique du viewport : en portrait le body est tourné, sa largeur logique est plus étroite, et l'horloge débordait de sa cellule (438 px de contenu pour 384 px de place).
- Nouvelle variable --lw (1vw en paysage, 1vh en portrait et portrait inversé) utilisée par les widgets : le rendu paysage reste identique au pixel, le portrait se dimensionne sur la largeur réelle de l'écran.
- Vérification navigateur : horloge et widget texte mesurés en paysage, portrait et portrait inversé, débordement de cellule contrôlé dans les deux portraits.

---

### v3.8.2 — 2026-11-25

#### Texte de pause lisible en portrait

- Écran de pause : le texte se dimensionnait sur la largeur physique du viewport (vw) alors que le body tourné a une largeur logique plus étroite ; le titre débordait et se repliait en colonne sur un écran en portrait.
- L'overlay devient un conteneur de requête et le texte de pause se dimensionne sur sa largeur logique (cqw) : 48,6 px au lieu de 86,4 px sur un 1440×810 en portrait, paysage inchangé.
- Vérification navigateur : pause en portrait et portrait inversé (échelle 150 %, message long, redimensionnement pendant la pause) et widget « page web » aligné sur sa cellule après rotation et resize.

---

### v3.8.1 — 2026-11-25

#### Portrait plein écran et cache des assets

- Mode portrait corrigé : le dashboard remplit tout l'écran (bande vide à gauche et bas de contenu coupé sur un écran 16:9).
- CSS et JS du dashboard servis avec la version de l'application : un kiosque rechargé après mise à jour ne garde plus l'ancienne feuille en cache (max-age=3600).
- Vérification navigateur de / et /ecran/2 : paysage, portrait, portrait inversé, écran de pause et alignement des widgets « page web » (écart <= 0,4 px).

---

### v3.8.0 — 2026-11-25

#### Widget dépendances externes

- Nouveau widget FabBoard « Dépendances externes » : missions Fabtrack marquées comme dépendant d'un autre service, regroupées par service avec échéance et dernière étape.
- Liste de services à surveiller configurable par widget (vide = tous), missions terminées masquées par défaut, nombre max et échelle TV réglables.
- Lecture du marqueur service_id livré en Fabtrack 2.14.0 (repli sur service_id, couleur du service), aucun nouvel appel à Fabtrack.

---

### v3.7.0 — 2026-11-25

#### Double écran et orientation par écran

- Double écran : chaque slide est affectée à l'écran 1 (/) ou à l'écran 2 (/ecran/2), chaque fenêtre garde son propre cycle de slides et ses widgets.
- Orientation par écran (paysage, portrait, portrait inversé) dans Paramètres → Écrans ; la rotation inclut l'écran de pause et les widgets « page web ».
- Compatibilité totale : les slides existantes restent sur l'écran 1 et / reste l'écran principal.

---

### v3.6.0 — 2026-11-16

#### Depassements de seuil sur la TV

- Nouveau widget « Depassements de seuil » : saisies au-dessus du seuil de leur categorie sur les 7 derniers jours, toutes unites confondues
- Le widget se rafraichit avec le tableau de bord et affiche un etat vert quand toutes les saisies sont sous les seuils

---

### v3.5.4 — 2026-11-15

#### Cache et compression HTTP

- Le navigateur garde desormais les fichiers CSS, JavaScript et images une heure (Cache-Control public, max-age=3600), ce qui supprime une revalidation a chaque page ; les pages HTML et les reponses JSON sont compressees en gzip quand le navigateur l'accepte (Vary: Accept-Encoding).

---

### v3.5.3 — 2026-11-15

#### Attente de verrou SQLite

- Attente de verrou : chaque application attend jusqu'a 5 secondes qu'une ecriture concurrente libere la base SQLite, au lieu d'echouer immediatement sur un "database is locked".

---

### v3.5.2 — 2026-11-14

#### Version affichée dans À propos

- La carte « À propos » des paramètres affiche la version réelle de FabBoard au lieu d'un « v1.0 » figé.
- Le numéro vient de la constante APP_VERSION, désormais seule source de version côté serveur et dans les templates.

---

### v3.5.1 — 2026-11-14

#### Widgets plus légers sur Fabtrack

- Les widgets partageant la même source et la même période ne déclenchent plus qu'un seul appel vers Fabtrack par rafraichissement (cache de 10 secondes).
- Un rechargement forcé reste possible avec le paramètre refresh, et les erreurs ne sont jamais mises en cache.
- Nouvelle suite de tests FabBoard : bornes de période, proxy Fabtrack et comportement du cache sont couverts automatiquement.

---

### v3.5.0 — 2026-11-14

#### Période configurable par widget et listes enrichies

- Chaque widget Fabtrack choisit sa période : année scolaire (par défaut), mois en cours, semaine, jour ou cumul total.
- La période active est rappelée dans l'en-tête du widget (ex. « Année scolaire 2026-2027 »).
- Nouvelle limite d'éléments configurable pour le widget Répartition des activités, comme pour les activités récentes et les dernières consommations.
- Activités récentes et dernières consommations affichent le projet et la date de saisie, pour distinguer deux interventions du même type.
- Les compteurs, la répartition et les deux listes sont alimentés par les nouvelles routes Fabtrack (résumé par période et consommations filtrées).

---

### v3.4.0 — 2026-10-16

#### Widget page web et suivi des missions

- Nouveau widget page web : affichage plein écran d'un site dans une slide, avec conservation de l'iframe lors des changements de slide.
- Nouveau widget dernière étape de mission, alimenté par Fabtrack.

---

### v3.3.1 — 2026-05-18

#### Persistance des médias uploadés

- Les vidéos et images uploadées sont maintenant persistantes : le dossier static/uploads est monté en volume Docker (docker-data/uploads). Les fichiers ne sont plus perdus après un docker compose up --build.

---

### v3.3.0 — 2026-05-03

#### Pause hebdomadaire et indisponibilité prioritaire

- Nouvelle pause hebdomadaire récurrente configurable jour par jour (lundi à dimanche) avec horaires début/fin.
- Indisponibilité manuelle prioritaire ajoutée : prend le dessus sur toutes les slides tant qu'elle est active.
- Option d'heure de retour sur l'indisponibilité : affichable ou masquable via un simple switch.
- Taille de texte personnalisable pour la PAUSE et pour l'INDISPONIBILITÉ (réglages indépendants).
- Texte de pause personnalisé : titre et message configurables dans les paramètres.
- Nouveau mode image pour la pause récurrente (JPG/PNG) avec upload et aperçu.

---

### v3.2.0 — 2026-04-11

#### Popup de nouveautés et trace des évolutions

- Ajout de la popup Nouveautés pilotée par release-notes.json.
- Lien footer admin pour ouvrir l'historique des MAJ à la demande.
- Gestion du 'vu' local pour éviter les réaffichages répétés.

---

### v3.1.0 — 2026-04-10

#### Lisibilité dashboard horloge/timer

- Différence visuelle renforcée entre mode Horloge et mode Timer.
- Ajustement de hauteur pour le layout 'Large + 2/3 blocs' afin d'améliorer la lisibilité.

---

### v3.0.2 — 2026-03-21

#### Amélioration visuelle des missions

- Ajout de fonds couleurs pour les missions afin de clarifier l'état des cartes et leur priorité.

---

<!-- changelog:end -->

---

## 📄 Licence

MIT — © 2026 Fablab Loritz

---

## 🤝 Projet lié

[Fabtrack](https://github.com/fablabloritz-coder/Fabtrack) — Application de suivi des consommations Fablab
