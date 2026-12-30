<p align="center">
  <img src="static/img/Fabtrack%20(clair).png" alt="FabTrack Logo" height="80">
</p>

<h1 align="center">FabTrack</h1>

<p align="center">
  <strong>Application de suivi des consommations pour Fablabs</strong><br>
  Flask · SQLite · Bootstrap 5.3 · Chart.js
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?logo=python" alt="Python">
  <img src="https://img.shields.io/badge/flask-3.1-green?logo=flask" alt="Flask">
  <img src="https://img.shields.io/badge/bootstrap-5.3-purple?logo=bootstrap" alt="Bootstrap">
  <img src="https://img.shields.io/badge/sqlite-3-lightblue?logo=sqlite" alt="SQLite">
  <img src="https://img.shields.io/badge/license-MIT-orange" alt="License">
</p>

---

> **Monorepo** : FabTrack est développé et publié dans [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite). Le dépôt racine fournit le déploiement Docker unifié, la CI, les tests de contrat et les notes de version des cinq applications.

## 📋 Présentation

**FabTrack** est une application web locale de suivi et d'analyse des consommations de matériaux et de l'utilisation des machines d'un Fablab. Elle remplace un suivi par tableur par une interface moderne, rapide et entièrement autonome — **aucune dépendance cloud**.

La base de données par défaut est livrée **neutre** : les machines et matériaux sont pré-configurés, mais les classes, préparateurs et référents sont vides pour que chaque fablab puisse personnaliser son installation.

<img width="1918" height="917" alt="image" src="https://github.com/user-attachments/assets/9b3909b6-e80c-4fb3-865d-842a234fcd8d" />
<img width="1917" height="689" alt="image" src="https://github.com/user-attachments/assets/d049cb31-1f66-4347-95c5-0db0bbd8fe4a" />
<img width="1918" height="915" alt="image" src="https://github.com/user-attachments/assets/c6623aae-9cbb-4d57-b3d5-5b198000b03b" />



---

## ✨ Fonctionnalités

| Module | Description |
|--------|-------------|
| **Saisie multi-action** | Formulaire dynamique : informations projet (date, intitulé, classe, référent) + N actions indépendantes (type, machine, matériau, champs spécifiques) enregistrées en une seule requête |
| **Historique** | Tableau paginé avec filtres combinables (date, type, machine, classe, référent), modification et suppression inline |
| **Statistiques** | Tableaux de bord Chart.js : répartition par type, timeline, top machines/classes, activité journalière (par heure, jour de semaine, préparateur), détail impression papier (Couleur/N&B) |
| **État des machines** | Suivi temps réel : ✅ Disponible / 🔧 En réparation / ❌ Hors service, avec notes permanentes et raison de réparation |
| **Calculateur** | Calcul de surface (rectangle, cercle, triangle) avec presets papier A0–A5, zones machine, et envoi direct vers le formulaire de saisie |
| **Paramètres** | CRUD complet pour toutes les entités, images uploadées, champs personnalisés, slider taille icônes, informations du fablab personnalisables |
| **Import / Export** | Export CSV complet ou filtré (BOM UTF-8 + `;`), gabarits et import CSV pour machines et matériaux uniquement (les personnes viennent de l'Annuaire) |
| **Sauvegarde & Restauration** | Sauvegardes automatiques (journalières/hebdomadaires) ou manuelles au format `.fabtrack`, chemin personnalisable (serveur réseau, disque externe…), export/import entre instances |
| **Démonstration** | Génération de ~150 consommations fictives réalistes avec classes, préparateurs et référents fictifs |

---

## 🚀 Déploiement

### 🐳 Docker (recommandé)

Docker est la méthode officielle — comportement identique en local et en production sur serveur Ubuntu. Aucune installation Python requise.

**Prérequis :** [Docker Desktop](https://docs.docker.com/get-docker/) (Windows/macOS) ou Docker Engine (Linux).

```bash
git clone https://github.com/fablabloritz-coder/Fabtrack.git
cd Fabtrack
cp .env.example .env        # ajustez FABTRACK_PORT si besoin
docker compose up -d --build
```

L'application est accessible à **http://localhost:5555** (ou le port configuré dans `.env`).

---

### 🪟 Alternative Windows (sans Docker)

> Pour les environnements sans Docker. Python 3.10+ requis.

| Script | Rôle |
|--------|------|
| `installer.bat` | Crée le venv, installe les dépendances, prépare les dossiers |
| `lancer.bat` | Libère le port 5555 si occupé, lance le serveur et ouvre le navigateur |

### 👨‍💻 Alternative manuelle (développeurs)

```bash
git clone https://github.com/fablabloritz-coder/Fabtrack.git
cd Fabtrack
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate   # macOS/Linux
pip install -r requirements.txt
python app.py
```

L'application démarre sur **http://localhost:5555**.

---

### Procédures Docker détaillées

Fabtrack est prêt à être exécuté en conteneur avec persistance de la base SQLite et des images uploadées.

#### 1) Lancer en mode serveur

```bash
docker compose up -d --build
```

- Application : `http://localhost:5555`
- Données persistées sur le disque hôte :
    - `./docker-data/data` (SQLite, sauvegardes, configuration)
    - `./docker-data/uploads` (images des entités)

Arrêt :

```bash
docker compose down
```

#### 2) Variable d'environnement (serveur)

```bash
# Clé secrète Flask (recommandé en production)
export FLASK_SECRET_KEY="votre_cle_longue_et_aleatoire"

# Fuseau horaire (défaut : Europe/Paris)
export TZ="Europe/Paris"
```

Vous pouvez adapter les chemins hôte via un fichier `.env` :

```bash
FABTRACK_DATA_PATH=./docker-data/data
FABTRACK_UPLOADS_PATH=./docker-data/uploads
```

#### 3) Procédures d'exploitation Docker (Ubuntu serveur)

Commandes a executer depuis le dossier `Fabtrack/`.

Mise a jour applicative (code + image + conteneur) :

```bash
cd /chemin/vers/Fabtrack
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Arret du service :

```bash
cd /chemin/vers/Fabtrack
docker compose stop
```

Relance du service (sans rebuild) :

```bash
cd /chemin/vers/Fabtrack
docker compose start
```

Redemarrage complet du service (sans rebuild) :

```bash
cd /chemin/vers/Fabtrack
docker compose restart
```

Relance avec rebuild force (apres mise a jour ou changement Dockerfile) :

```bash
cd /chemin/vers/Fabtrack
docker compose down
docker compose up -d --build
```

Diagnostic rapide :

```bash
cd /chemin/vers/Fabtrack
docker compose ps
docker logs --tail=120 fabtrack
```

En cas de conflit `container name ... already in use` :

```bash
docker stop fabtrack 2>/dev/null || true
docker rm fabtrack
cd /chemin/vers/Fabtrack
docker compose up -d --build
```

Depannage : application inaccessible depuis le navigateur

1. Verifier que le conteneur tourne :

```bash
cd /chemin/vers/Fabtrack
docker compose ps
docker ps -a --filter "name=^/fabtrack$"
```

2. Lire les logs de demarrage :

```bash
docker logs --tail=200 fabtrack
```

3. Tester localement sur le serveur :

```bash
curl -I http://127.0.0.1:5555
```

4. Si le service repond en local mais pas depuis un autre poste, ouvrir le firewall :

```bash
sudo ufw allow 5555/tcp
sudo ufw status
```

5. Si l'etat est incoherent, remise a plat sans perte de donnees :

```bash
docker stop fabtrack 2>/dev/null || true
docker rm fabtrack 2>/dev/null || true
cd /chemin/vers/Fabtrack
docker compose up -d --build
```

#### 4) Sauvegarde / restauration

- Données critiques à conserver :
    - `docker-data/data/fabtrack.db` (base de données)
    - `docker-data/data/backup_config.json` (configuration sauvegardes)
    - `docker-data/uploads/` (images uploadées)
- Utilisez aussi les fonctions de sauvegarde intégrées pour exporter des archives `.fabtrack`.

#### 5) Déploiement multi-applications (Fablab Suite)

Fabtrack fait partie de la FabLab Suite :

| Application | Description | Port |
|---|---|---|
| **[FabHome](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabHome)** | Hub central — portail et dashboard | 3001 |
| **[PretGo](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/PretGo)** | Gestion de prêts de matériel | 5000 |
| **Fabtrack** | Suivi des consommations machines | 5555 |
| **[FabBoard](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabBoard)** | Dashboard TV temps réel | 5580 |
| **[FabInventory](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabInventory/FabInventory)** | Inventaire IT des masters | 5590 |

Pour déployer toute la suite en une commande, utilisez le `docker-compose.yml` de la racine du monorepo [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite).

---

## 🏗️ Architecture

```
Fabtrack/
├── app.py                  # Application Flask — routes, API REST, backups
├── models.py               # Schéma SQLite, migrations, seed, démo
├── requirements.txt        # Dépendances Python (Flask, Werkzeug)
├── installer.bat           # Script d'installation Windows
├── lancer.bat              # Script de lancement Windows
├── fabtrack.db             # Base SQLite (générée automatiquement)
├── backup_config.json      # Configuration sauvegardes (généré)
├── backups/                # Sauvegardes .fabtrack (ou chemin personnalisé)
├── static/
│   ├── css/
│   │   ├── style.css       # Thème principal (orange/ambre)
│   │   └── dark-mode.css   # Surcharges mode sombre
│   ├── img/                # Logos et images matériaux
│   └── uploads/            # Images uploadées (entités)
└── templates/
    ├── base.html           # Layout, navbar, dark mode, toasts, escHtml()
    ├── index.html          # Saisie multi-action
    ├── historique.html      # Historique paginé + filtres
    ├── statistiques.html    # Tableaux de bord Chart.js
    ├── parametres.html      # Gestion référentiels + champs personnalisés
    ├── etat_machines.html   # État des machines (statut, notes, réparation)
    ├── calculateur.html     # Calculateur de surface
    └── export.html          # Import/Export CSV, sauvegarde, démo, réinitialisation
```

### Stack technique

| Composant | Technologie |
|-----------|-------------|
| Backend | Flask 3.1 (Python) |
| Base de données | SQLite 3 (WAL mode, foreign keys) |
| Frontend | Bootstrap 5.3.2 + Bootstrap Icons 1.11.2 |
| Graphiques | Chart.js 4.4.7 |
| Polices | Inter (Google Fonts) |
| Serveur | Werkzeug (dev) — port 5555 |

> Aucune dépendance npm, aucun build. Toutes les librairies front sont chargées via CDN.

---

## 🗄️ Modèle de données

### Schéma principal

```
              ┌──────────────────┐
              │  types_activite  │
              └────────┬─────────┘
                       │ 1
                       │
                       │ N
              ┌────────┴─────────┐         ┌─────────────────┐
              │     machines     │────N:M───│    materiaux     │
              └────────┬─────────┘         └─────────────────┘
                       │                via materiau_machine
                       │                  (table de jonction)
              ┌────────┴─────────┐
              │  consommations   │──── FK → preparateurs
              │ (dénormalisées)  │──── FK → classes
              └──────────────────┘──── FK → referents
```

### Principes clés

| Concept | Détail |
|---------|--------|
| **Table de jonction** | `materiau_machine` lie chaque matériau aux machines compatibles (N :M). Plus de doublons de matériaux. |
| **Dénormalisation** | Chaque consommation stocke les noms (`nom_preparateur`, `nom_machine`, etc.) en plus des FK, garantissant la lisibilité même après suppression d'une entité. |
| **Soft-delete** | Les entités ne sont jamais supprimées physiquement — le champ `actif` passe à `0`. Les consommations existantes restent intactes. |
| **Principes de conception** | Chaque machine porte un attribut `principes_conception` (`ajout`, `enlevement`, `deformation`) pour classification pédagogique. |
| **Migration automatique** | `_migrate_db()` ajoute les colonnes manquantes pour les bases existantes, assurant la rétrocompatibilité. |
| **Base neutre** | L'installation par défaut contient uniquement les machines, matériaux et types d'activité. Les classes, préparateurs et référents sont à configurer par chaque fablab. |

---

## 🛠️ Parc machines par défaut

L'application est pré-configurée avec **13 machines** :

| Machine | Type | Qté | Marque | Zone de travail |
|---------|------| :--- :|--------|-----------------|
| Creality CR10-S | Impression 3D | ×2 | Creality | 300×300×400 mm |
| Creality Ender 3 | Impression 3D | ×1 | Creality | 220×220×250 mm |
| Raise 3D Pro | Impression 3D | ×1 | Raise3D | 305×305×305 mm |
| Raise 3D Pro 2 | Impression 3D | ×1 | Raise3D | 305×305×300 mm |
| Raise 3D Pro 3 | Impression 3D | ×1 | Raise3D | 300×300×300 mm |
| Creabot D600 | Impression 3D | ×1 | Creabot | 600×600×600 mm |
| JAMP 78 Moy | Découpe Laser | ×1 | JAMP | 780×460 mm |
| Grande Strato | CNC / Fraisage | ×1 | — | 1200×900 mm |
| Petite Strato | CNC / Fraisage | ×1 | — | 600×450 mm |
| Formech 300XQ | Thermoformage | ×1 | Formech | 300×300 mm |
| Kyocera | Impression Papier | ×1 | Kyocera | — |
| Epson Eco-tank | Impression Papier | ×1 | Epson | — |
| Traceur HP | Impression Papier | ×1 | HP | Grand format |

> Les machines sont entièrement personnalisables depuis les Paramètres (ajout, modification, suppression).

<img width="1915" height="916" alt="image" src="https://github.com/user-attachments/assets/822cc63e-b7e8-4808-a831-c8299c6c34af" />


### Matériaux par imprimante papier

| Imprimante | Formats | Mode |
|------------|---------|------|
| **Kyocera** | A3, A4 | N&B uniquement |
| **Epson Eco-tank** | A4 | Couleur + N&B |
| **Traceur HP** | A0 → A5 | Couleur + N&B |

---

## 📊 Types d'activité

| Type | Icône | Unité | Principe |
|------| :----- :|-------|----------|
| Impression 3D | 🖨️ | g | Ajout |
| Découpe Laser | ⚡ | m² | Enlèvement |
| CNC / Fraisage | ⚙️ | m² | Enlèvement |
| Impression Papier | 📄 | feuilles | — |
| Thermoformage | 🔥 | feuilles | Déformation |
| Bricolage | 🔧 | — | — |
| Broderie | 🧵 | — | Ajout |

Les types sont entièrement personnalisables (ajout, modification, suppression) depuis Paramètres.

### Champs spécifiques par type

| Type | Champs de saisie |
|------|------------------|
| Impression 3D | Poids (g) |
| Découpe Laser / CNC | Longueur, largeur, surface auto (mm/cm/m) |
| Impression Papier | Nb feuilles, format (A0–A5), couleur/N&B |
| Thermoformage | Nb feuilles plastique, type (opaque/transparente) |

---

## 💾 Sauvegarde & Restauration

### Format `.fabtrack`

Les sauvegardes sont des copies complètes de la base SQLite avec l'extension `.fabtrack`. Elles sont directement importables sur une autre instance de FabTrack.

### Fonctionnalités

| Fonctionnalité | Description |
|----------------|-------------|
| **Sauvegarde automatique** | Fréquence configurable : désactivée / journalière / hebdomadaire |
| **Sauvegarde manuelle** | Création à la demande depuis la page Export |
| **Emplacement personnalisé** | Chemin de sauvegarde configurable (dossier local, disque réseau, serveur externe…) avec test d'écriture |
| **Export** | Téléchargement de la base actuelle ou d'une sauvegarde existante en `.fabtrack` |
| **Import** | Restauration d'une base `.fabtrack` avec validation SQLite + tables requises. Sauvegarde de sécurité automatique avant remplacement |
| **Gestion** | Liste des sauvegardes (nom, date, taille), téléchargement individuel, suppression |
| **Nettoyage** | Maximum configurable de sauvegardes conservées (30 par défaut), rotation automatique |

### Configuration

La configuration est stockée dans `backup_config.json` :

```json
{
  "frequency": "daily",
  "last_backup": "2026-02-27 15:18:08",
  "max_backups": 30,
  "backup_path": ""
}
```

- `backup_path` vide = dossier par défaut `./backups/`
- `backup_path` renseigné = chemin personnalisé (ex : `\\serveur\partage\fabtrack_backups` ou `D:\sauvegardes`)

---

## 📈 Statistiques

Les tableaux de bord incluent :

- **Résumé** — Total interventions, poids 3D (g), surface découpe (m²), feuilles papier (Couleur/N&B)
- **Répartition par type** — Doughnut chart avec pourcentages
- **Timeline** — Courbes par type d'activité (jour/semaine/mois)
- **Consommation 3D** — Par matériau (PLA, PETG, ABS, TPU)
- **Surface découpe** — Laser + CNC combinés, par matériau
- **Impressions papier** — Répartition Couleur vs N&B + évolution temporelle
- **Top 10 machines / classes** — Bar charts
- **Activité journalière** — Répartition par heure, par jour de semaine, par préparateur
- **Filtres temporels** — Presets (7j, 30j, 90j, année, tout) ou dates personnalisées

<img width="1915" height="916" alt="image" src="https://github.com/user-attachments/assets/4cdd03a3-6557-4f13-ba88-26cd449e6425" />


---

## 📐 Calculateur de surface

- 3 formes : **rectangle**, **cercle**, **triangle**
- Unités : mm, cm, m avec conversion automatique
- **Presets papier** : A0 à A5
- **Zones machines** : remplissage automatique depuis la fiche technique
- **Historique** des calculs (localStorage)
- **Envoi direct** de la surface calculée dans le formulaire de saisie

<img width="1915" height="918" alt="image" src="https://github.com/user-attachments/assets/e6960452-c1ad-4e2d-8169-bbded19197f6" />

---

## 📥 Import / Export

### Export CSV
- **Complet** : toutes les consommations
- **Filtré** : par période et/ou type d'activité
- Format Excel-compatible (BOM UTF-8, séparateur `;`)

### Import CSV
- **Gabarits** téléchargeables pour 2 entités seulement : machines et matériaux
- **Import en masse** avec détection automatique du séparateur
- Support des liens matériau → machines dans le gabarit matériaux
- **Personnes** : l'Annuaire FabHome est la seule source (classes, référents, préparateurs). Les gabarits et imports `classes`, `referents` et `preparateurs` ne sont plus proposés ; un appel résiduel aux routes `/api/template/<entité>` ou `/api/import/<entité>` répond 404 avec un message clair et le lien `/annuaire/ajouter` de FabHome, sans jamais créer de fiche locale.

---

## 🔌 API REST

Toutes les données sont accessibles via une API JSON complète :

### Données de référence

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/reference` | Toutes les données de référence (machines, matériaux, liens, etc.) |

### Consommations

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/consommations` | Liste paginée avec filtres (date, type, classe, etc.) |
| `POST` | `/api/consommations` | Créer une consommation |
| `POST` | `/api/consommations/batch` | Créer plusieurs consommations (multi-action) |
| `PUT` | `/api/consommations/<id>` | Modifier une consommation |
| `DELETE` | `/api/consommations/<id>` | Supprimer une consommation |

### Statistiques

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/stats/summary` | Résumé statistique (totaux, répartitions) |
| `GET` | `/api/stats/timeline` | Données timeline pour graphiques |
| `GET` | `/api/stats/activity` | Activité journalière (heure, jour, préparateur) |
| `GET` | `/api/stats/school-years` | Totaux de consommation par année scolaire (année en cours + précédentes) |
| `GET` | `/api/stats/school-year-summary` | Résumé (compteurs, répartitions) borné à l'année scolaire configurée |

### Gestion des entités (CRUD)

Pour chaque entité (`types_activite`, `machines`, `materiaux`, `classes`, `referents`, `preparateurs`) :

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `POST` | `/api/<entity>` | Créer |
| `PUT` | `/api/<entity>/<id>` | Modifier |
| `DELETE` | `/api/<entity>/<id>` | Désactiver (soft-delete) |
| `GET` | `/api/<entity>/<id>/usage-count` | Nombre de saisies liées |
| `POST` | `/api/<entity>/<id>/replace-and-delete` | Remplacer les dépendances puis désactiver |
| `POST` | `/api/<entity>/mass-delete` | Désactivation en masse |

### Sauvegarde & Restauration

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/backup/settings` | Paramètres de sauvegarde |
| `PUT` | `/api/backup/settings` | Modifier fréquence, chemin, max sauvegardes |
| `POST` | `/api/backup/create` | Créer une sauvegarde manuelle |
| `GET` | `/api/backup/list` | Lister toutes les sauvegardes |
| `GET` | `/api/backup/export/<filename>` | Télécharger une sauvegarde |
| `GET` | `/api/backup/export-current` | Exporter la base actuelle en `.fabtrack` |
| `POST` | `/api/backup/import` | Importer un fichier `.fabtrack` |
| `DELETE` | `/api/backup/delete/<filename>` | Supprimer une sauvegarde |
| `POST` | `/api/backup/validate-path` | Valider un chemin de sauvegarde |

### Autres

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/export/csv` | Télécharger CSV (complet ou filtré) |
| `GET` | `/api/template/<entity>` | Télécharger un gabarit CSV (`machines`, `materiaux` ; 404 explicite pour les personnes) |
| `POST` | `/api/import/<entity>` | Importer un CSV (`machines`, `materiaux` ; 404 explicite pour les personnes) |
| `PUT` | `/api/machines/<id>/statut` | Changer statut machine |
| `POST` | `/api/upload-image` | Upload d'image pour une entité |
| `GET/POST` | `/api/custom-fields` | Gestion champs personnalisés |
| `PUT/DELETE` | `/api/custom-fields/<id>` | Modifier/supprimer champ personnalisé |
| `GET/POST` | `/api/custom-field-values/<type>/<id>` | Valeurs des champs personnalisés |
| `GET` | `/api/settings/school-year` | Période de l'année scolaire utilisée par les statistiques |
| `PUT` | `/api/settings/school-year` | Configurer l'année scolaire de date à date (dates vides = valeurs par défaut) |
| `POST` | `/api/demo/generate` | Générer données de démonstration |
| `POST` | `/api/reset` | Réinitialiser la base (confirmation requise) |

---

## 🔒 Sécurité

| Mesure | Détail |
|--------|--------|
| **XSS** | Fonction globale `escHtml()` appliquée à tous les contenus utilisateur injectés via JavaScript |
| **SQL Injection** | Requêtes paramétrées exclusivement (pas de concaténation de valeurs utilisateur) |
| **Whitelist** | `_resolve_nom()` accepte uniquement les tables autorisées |
| **Validation** | Pagination bornée (`per_page` max 10 000), parsing protégé des entiers, exceptions typées |
| **Soft-delete** | Suppression sécurisée avec vérification des dépendances et option de remplacement |
| **Réinitialisation** | Requiert de taper `REINITIALISER` en majuscules pour confirmer |
| **Sauvegarde import** | Validation SQLite + tables requises avant import, sauvegarde automatique pré-remplacement |
| **Chemin sauvegarde** | Test d'écriture automatique avant validation d'un chemin personnalisé |
| **Secret key** | Lecture depuis `FABTRACK_SECRET` (variable d'environnement) avec fallback |

---

## 🌙 Mode sombre

Basculez entre mode clair et sombre via le bouton 🌙/☀️ dans la navbar. Le choix est sauvegardé dans le `localStorage`. Les logos s'adaptent automatiquement.

---

## 🧪 Démonstration & Réinitialisation

Depuis la page **Export** :

- **Générer une démo** : crée ~150 consommations fictives réalistes réparties sur 6 mois, avec des **préparateurs fictifs** (Préparateur A, B, C…), des **classes fictives** (Classe 1A, 1B, 2A…, BTS, Licence Pro) et des **référents fictifs** de différentes catégories (professeurs, agents techniques, demandes extérieures, administration). Les 10 **missions de démonstration** sont datées par rapport au jour de la génération (en retard, dues aujourd'hui, à venir, une terminée) avec des **étapes récentes** ; un nouveau clic actualise leurs dates sans les dupliquer et retire les anciennes missions de démo figées en mars 2026.
- **Réinitialiser** : supprime toutes les données (consommations, classes, préparateurs, référents) et recrée les tables avec uniquement les **machines et matériaux par défaut**. Les types d'activité sont également recréés.

---

## Authentification unique FabDesk (OIDC, optionnel)

Fabtrack est branché sur Keycloak avec le même modèle que FabHome et le même
socle OIDC commun (`fabsuite_core/oidc_routes.py`, copié à l'identique dans les
cinq applications). **Sans variable `FABSUITE_OIDC_*`, rien ne change** : la
connexion locale `admin` reste la seule et la page de connexion est identique.

Quand le SSO est configuré, tout compte valide du realm `fabsuite` ouvre la
session d'administration de FabTrack ; Keycloak ne porte aucun rôle, aucun
groupe n'est exigé. Les profils, les postes de comptoir et les cases à cocher
existants restent la seule source des droits et continuent avec le compte qui
se connecte. Le compte local `admin` n'est ouvert qu'en **mode secours** si
Keycloak ne répond pas (bandeau « Mode secours ») ; quand Keycloak répond, la
page de connexion locale est masquée. La déconnexion ne renvoie vers FabDesk
qu'en état `sso`.

## Utilisateur actif et compte connecté

Le sélecteur « Utilisateur actif » vient de la personne réellement connectée :
compte Keycloak (SSO) ou compte admin local.

- **Compte Keycloak relié à une fiche** : l'Annuaire FabHome est interrogé en
  lecture seule (`/api/annuaire/humains`, jeton partagé) pour retrouver la fiche
  active dont `keycloak_sub` est le `sub` du compte. Le préparateur FabTrack
  relié à cette fiche par la correspondance (le même lien que les pastilles
  ✅🟡❌) est imposé : nom et fiche affichés clairement, plus de choix libre. Les
  saisies et les étapes de mission utilisent ce préparateur, et l'API refuse un
  autre `preparateur_id` ou `auteur_id` envoyé par le client. La trace garde la
  clé stable du compte (`identite_cle` = `sub`, `identite_nom` = nom affiché) en
  plus de l'identifiant local du préparateur.
- **Compte admin local partagé** (sans fiche dans l'Annuaire) ou **compte
  Keycloak sans fiche / sans préparateur FabTrack relié** : aucune fiche n'est
  inventée. Un bandeau « 🏷️ compte non rattaché à une fiche » s'affiche avec un
  lien vers la page Correspondance, et le choix manuel reste disponible comme
  secours provisoire (marqué « choix provisoire — non attribué à la personne
  connectée »).
- **Visiteur non connecté** : l'ancien sélecteur reste disponible.
- **Missions** : quand le SSO est configuré, une étape portée par un compte relié
  garde `identite_cle` = `sub` et reçoit l'identifiant du préparateur imposé
  dans `auteur_id`. Sans fiche reliée, le choix manuel provisoire est accepté
  s'il est fourni, sinon l'étape porte le nom affiché du compte. Les étapes et
  saisies antérieures ne sont jamais réécrites.
- **Préparateurs issus de l'Annuaire** : le sélecteur provisoire, la barre « Je suis… » du poste de comptoir et le préparateur principal utilisent les fiches actives de l'Annuaire de rôle `preparateur`, avec leur identifiant stable `h-XXXX` et le préparateur FabTrack relié quand la correspondance existe. Le contrôle « + ajouter un préparateur » propose toutes les fiches actives de l'Annuaire (élèves, enseignants, personnels, préparateurs) avec la recherche par nom, en gardant l'identifiant stable et le lien local quand il existe. Les comptes génériques non nominatifs (`Professeur`, `Eleve`, `EDUCATEUR SPORTIF`, `ASSISTANT EDUCATION`, `FABLAB Test`, `Préparateur A/B/C`…) ne sont jamais proposés, mais restent intacts dans les données et l'historique. Si l'Annuaire n'est pas configuré ou ne répond pas, la liste retombe sur les préparateurs locaux actifs non génériques.
- **Préparateur principal et ajout facultatif** : sur une saisie et sur une mission, le préparateur principal est la personne connectée (ou la personne active du poste de comptoir), affiché et imposé par le serveur. Un seul contrôle « + ajouter un préparateur » permet d'ajouter 0, 1 ou plusieurs fiches de l'Annuaire si quelqu'un d'autre a participé (facultatif). Les traces gardent la fiche principale (`consommations.preparateur_fiche_id`, `missions.preparateur_fiche_id`) et les fiches supplémentaires dans `consommation_preparateurs` et `mission_preparateurs` ; `preparateurs_supplementaires` est exposé par les API de détail et de liste. Une fiche sans préparateur FabTrack relié reste acceptée : la ligne de lien garde son identifiant stable `h-XXXX` et son nom figé, sans préparateur local ni fiche inventée, et l'historique affiche son nom à côté du principal. La liste de suggestions est positionnée hors du cadre (`position: fixed`, `z-index: 2000`) pour passer au-dessus des blocs suivants et de la modal de mission. Les données existantes ne sont jamais réécrites, et les fiches génériques, inactives ou inconnues sont refusées côté API.
- Sans SSO, le sélecteur manuel reste visible comme avant.

| Variable | Rôle |
|---|---|
| `FABSUITE_OIDC_ENABLED` | `1`, `true`, `yes` ou `on` pour activer le SSO |
| `FABSUITE_OIDC_ISSUER` | URL de l'émetteur OIDC (découverte automatique) |
| `FABSUITE_OIDC_CLIENT_ID` | Identifiant du client Keycloak de l'application (`fabtrack`) |
| `FABSUITE_OIDC_CLIENT_SECRET` | Secret du client confidentiel ; vide pour un client public (PKCE seul) |
| `FABSUITE_OIDC_REDIRECT_URL` | URL de retour, identique à celle enregistrée chez le fournisseur |
| `FABSUITE_OIDC_ADMIN_GROUP` | Inutilisé par FabTrack : laisser vide (aucun droit dans Keycloak) |

Exemple pour un lancement direct (sans Docker) :

```dotenv
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=https://auth.example.org/realms/fablab
FABSUITE_OIDC_CLIENT_ID=fabtrack
FABSUITE_OIDC_CLIENT_SECRET=change-me
FABSUITE_OIDC_REDIRECT_URL=https://fabtrack.example.org/oidc/callback
FABSUITE_OIDC_ADMIN_GROUP=
```

Le domaine de FabDesk peut changer : seules `FABSUITE_OIDC_ISSUER` et les URIs
de redirection déclarées côté Keycloak sont alors à reprendre. Les points de
terminaison (autorisation, jeton, JWKS, déconnexion) sont lus dans
`.well-known/openid-configuration`.

Côté client Keycloak : flux *authorization_code* avec PKCE `S256` et URI de
redirection exacte ci-dessus. Aucun mapper de groupes n'est nécessaire.

En Docker, le compose Fabtrack transmet les variables au service depuis le
`.env` : Fabtrack a son propre `FABTRACK_OIDC_CLIENT_ID`, son secret
`FABTRACK_OIDC_CLIENT_SECRET` et son URL `FABTRACK_OIDC_REDIRECT_URL`.
Le compose transmet ce secret sous `FABSUITE_OIDC_CLIENT_SECRET` (avec
repli sur l'ancienne variable commune si besoin). Chaque client du realm
garde son propre secret, placé uniquement dans l'environnement du service,
jamais dans le dépôt ni dans la base.

## Postes de comptoir

Sur un ordinateur partagé (comptoir des prêts, poste atelier), Fabtrack peut
ouvrir sans mot de passe si l'administrateur a déclaré ce poste depuis le
centre de contrôle (**carte « Postes de comptoir »**, mode avancé).

- Le sélecteur de profil devient **« Qui êtes-vous ? »** : un clic sur le nom
  du préparateur suffit, avec un filtre. La déclaration n'est pas une preuve ;
  elle vaut pour la journée et pour ce navigateur.
- **Le poste ne crée pas de session administrateur.** Il ouvre seulement les
  écritures réversibles : saisies, modification d'une saisie, mouvements de
  stock, création et suivi de mission. Paramètres, référentiel, sauvegardes et
  suppressions demandent toujours une connexion ; `admin_required` s'applique.
  Un poste validé puis révoqué perd l'accès à la requête suivante.
- **Barre « Je suis… »** : sur les écrans de saisie et de missions d'un poste,
  une barre visible affiche la personne active et les habitués du poste (5
  derniers choix, avatars à initiales) en un clic, plus une recherche dans les
  fiches de l'Annuaire. La personne reste active jusqu'au clic suivant, sans mot
  de passe ni session admin : cookie durable signé `ft_poste_personne` (365
  jours) lié au poste, synchronisé avec le cookie partagé du socle. Chaque clic
  enregistre l'habitude dans `poste_personnes_recentes`. Les fiches génériques
  ne sont jamais proposées.
- **Traces** : `consommations` et `mission_steps` gagnent `identite_cle`,
  `identite_nom`, `poste_id` et `poste_nom`, ainsi que la fiche Annuaire
  désignée (`preparateur_fiche_id`, `mission_steps.auteur_fiche_id`). La clé
  garde la fiche stable (`fiche:h-XXXX`) sur un poste et `preparateur:<id>` pour
  les anciennes déclarations locales ; le nom est un instantané ; les anciennes
  lignes gardent leurs valeurs vides et ne sont jamais réécrites.
- **Registre partagé** : `comptoir/postes.json`, monté en lecture seule
  (`FABSUITE_COMPTOIR_DIR=/app/comptoir`, `FABSUITE_COMPTOIR_PATH` côté hôte).
  Le lien d'activation est fourni par le centre de contrôle.

## Correspondance Annuaire

La page **Correspondance** (`/correspondance-annuaire`, réservée à l'administrateur) rapproche les référents et préparateurs FabTrack des fiches stables `h-XXXX` de l'Annuaire FabHome. Le rapprochement se fait uniquement sur les cas uniques et complets : une homonymie, un rôle divergent ou un nom incomplet reste explicitement « à vérifier » ou « non rattaché » et n'est jamais attaché automatiquement.

- **Écran** : charger l'Annuaire au format JSON (`/api/annuaire/humains` de FabHome) ou CSV d'import, consulter les compteurs (rattachées, à vérifier, non rattachées), choisir une fiche `h-XXXX` pour trancher un cas, régénérer la table puis la valider quand il ne reste aucun cas à vérifier. Le bouton « Liste des cas (.md) » télécharge le rapport dépersonnalisé.
- **Fichiers locaux** : la table `data/correspondance_annuaire.json` ne contient aucun nom (identifiants locaux, identifiants Annuaire, statuts, motifs, empreinte). Le snapshot `data/annuaire_snapshot.json` alimente le rapprochement et reste local, hors dépôt.
- **Lecture** : les réponses `/api/consommations` et `/api/consommations/<id>` exposent `preparateur_annuaire_id`, `referent_annuaire_id` (et `referent_annuaire_ids` pour le détail). Tant que la table n'est pas validée, un rapprochement unique par nom reste le repli ; une fois validée, seule la table fait foi et les noms ne sont plus utilisés.
- **Ligne de commande** (sans écriture dans les bases, copies SQLite en lecture seule) :

```bash
python3 -m correspondance_annuaire \
  --fabtrack-db /chemin/fabtrack.db \
  --annuaire-db /chemin/fabhome.db \
  --table correspondance_annuaire.json \
  --rapport cas-a-trancher.md
```

  `--annuaire` accepte aussi un fichier JSON ou CSV à la place de `--annuaire-db`.

## 📜 Changelog

<!-- changelog:start -->

### v2.34.6 — 2026-12-30

#### Changer de profil : fermer la session FabDesk

- Changer de profil ferme la session FabDesk (Keycloak) avant de revenir à l'écran de connexion avec prompt=login : on peut passer d'un compte à l'autre sans que le même compte soit reconnecté en silence.

---

### v2.34.5 — 2026-12-30

#### Robustesse du socle et tests de non-régression

- Client FabSuite partagé : santé et notifications tolèrent les réponses JSON non-objet
- Tests de non-régression sur les limites et l'atomicité des saisies de consommations

---

### v2.34.4 — 2026-12-27

#### Correctifs après la nouvelle campagne de tests réels

- Une fiche préparateur inconnue est de nouveau signalée clairement avant le contrôle du type d'activité.

---

### v2.34.3 — 2026-12-27

#### Corrections après la campagne de tests réels

- Le bouton Nouvelle mission ouvre de nouveau le formulaire ; les saisies vides ou négatives, les paramètres invalides et les imports CSV non UTF-8 sont refusés avec un message clair.

---

### v2.34.2 — 2026-12-27

#### Adresse FabHome déduite du domaine

- L'adresse de FabHome utilisée pour vérifier les droits est désormais déduite du domaine du canal (FABSUITE_DOMAINE) si elle n'est pas renseignée. FabTrack ne s'appelle plus lui-même par erreur et un message clair est journalisé si l'adresse reste introuvable.

---

### v2.34.1 — 2026-12-27

#### Droits d'administration pilotés par l'Annuaire

- Les droits d'administration viennent du profil de la personne dans l'Annuaire FabHome : un compte Keycloak sans droit ne voit plus ni n'utilise les commandes réservées aux administrateurs, avec un message clair en cas de refus.
- Les pages et actions de chaque application sont masquées ou refusées sans le droit correspondant ; la lecture reste possible et les données sensibles de FabInventory sont masquées (notes, licence, URL d'installation, réseau, numéro de série).

---

### v2.34.0 — 2026-12-27

#### Erreurs des applications envoyées à GlitchTip

- Les cinq applications envoient leurs erreurs non gérées à GlitchTip avec leur DSN propre, lue dans GLITCHTIP_DSN_<APP> : DSN absente ou invalide sans envoi ni bruit, formulaires, cookies, jetons et mots de passe jamais transmis, envoi asynchrone qui ne bloque pas l'application.

---

### v2.33.0 — 2026-12-20

#### Déconnexion Keycloak : retour automatique dans l'application

- FabTrack : la déconnexion SSO envoie id_token_hint et post_logout_redirect_uri vers Keycloak et revient automatiquement dans l'application (page d'accueil), en sortie classique comme en sortie JSON. Le mode secours local reste inchangé.
- Keycloak : realm fabsuite en français par défaut et URL de retour après déconnexion déclarées sur les cinq clients par fabsuite_keycloak.py, conservées par Réparer et la réinstallation.

---

### v2.32.0 — 2026-12-20

#### Connexion FabDesk (Keycloak) et attribution des missions

- Connexion unique OIDC via le socle commun `fabsuite_core/oidc_routes.py` (même implémentation que FabHome, copiée à l'identique dans les cinq applications) : bouton « Se connecter avec FabDesk », tout compte valide du realm `fabsuite` ouvre la session, aucun groupe ni rôle dans Keycloak.
- Compte local `admin` limité au mode secours quand Keycloak ne répond pas (bandeau « Mode secours ») ; déconnexion vers FabDesk seulement en état `sso`.
- Missions : quand le SSO est configuré, le sélecteur manuel de préparateur est masqué et les nouvelles étapes portent le nom lisible du compte Keycloak (`auteur_nom`, `identite_cle`, `identite_nom`) ; les anciennes étapes ne sont jamais réécrites. Sans SSO, comportement inchangé.
- Profils, cases à cocher et postes de comptoir inchangés ; le centre de contrôle branche FabHome, FabTrack et PretGo d'un seul geste.

---

### v2.31.0 — 2026-12-19

#### Données de test : missions et étapes relatives à la date du jour

- Données de démonstration : les 10 missions de test ne restent plus figées en mars 2026 ; leurs échéances et leurs étapes récentes sont calculées par rapport au jour de la génération (missions en retard, dues aujourd'hui, à venir, une terminée) avec un auteur.
- Un nouveau clic sur Générer les données de démonstration actualise les dates des missions de démo sans les dupliquer et retire les anciennes missions de démo figées en mars/avril 2026.

---

### v2.30.0 — 2026-12-17

#### Missions épinglées et socle d'accès fiabilisé

- Missions : nouvelle colonne epingle (0/1, migration automatique et idempotente qui conserve les données) ; GET /missions/api/list l'expose, la création et la modification l'acceptent, et la bascule se fait par POST /missions/api/<id>/epingle avec les droits de modification des missions et le jeton CSRF existant.
- Vue Missions : bouton d'épingle sur chaque carte (état visible, clic, clavier Entrée/Espace, focus conservé après reclassement, confirmation par message) et interrupteur d'épingle dans la fenêtre de détail.
- Socle partagé : un brouillon saisi en visiteur puis validé après connexion admin ne renvoie plus de faux refus CSRF, et le déverrouillage admin de 30 minutes n'est plus redemandé à chaque enregistrement.
- Tests ajoutés : migration, API et droits de l'épingle, CSRF, parcours navigateur.

---

### v2.29.1 — 2026-12-16

#### Socle partagé : drapeau Pronote désactivé par défaut

- Nouveau module fabsuite_core/pronote.py partagé (FABSUITE_PRONOTE_ENABLED=0 par défaut) et libellé des réglages sans mention Pronote.
- Aucun changement fonctionnel pour les écrans Fabtrack ; copies fabsuite_core alignées.

---

### v2.29.0 — 2026-12-16

#### Stock fiabilisé, identification unique et icônes dédoublonnées

- Stock fiabilisé : unités harmonisées g, m², feuilles et pièces, un seul article actif par matériau (doublons fusionnés sans perte au démarrage), saisie explicite en planches (L × l × nombre) ou en bobines, équivalents estimés affichés.
- Stock négatif non bloquant affiché en « Déficit » et compté comme alerte ; règle quantité <= seuil appliquée au badge, au filtre, au tableau de bord, au widget « Stock faible » et aux notifications.
- Déductions de stock strictes : plus de conversion silencieuse, avertissements visibles quand l'unité n'est pas convertible, quand aucun article n'est relié au matériau ou en cas d'erreur ; dates des mouvements en heure locale et auteur enregistré.
- Formulaire planches sans conversion cachée des seuils ni du prix, aperçu avant validation ; validations des saisies, erreurs JSON sur /stock/api/..., fournisseur en PUT partiel, catégories désactivées et articles sans catégorie visibles au tableau de bord.
- Une seule identification suffit pour ouvrir les Paramètres (verrou de 30 minutes conservé) et les icônes de matériaux ne sont plus en double, y compris sur une nouvelle installation.

---

### v2.28.2 — 2026-12-16

#### Exports CSV/PDF sous confirmation admin

- Exports FabTrack branchés sur la confirmation admin : /api/export/csv, /api/export/depassements.csv, le nouveau résumé /api/export/stats.csv et /missions/api/history/export (CSV/HTML/PDF) demandent le mot de passe admin quand l'action « Exporter les données depuis un écran (CSV, PDF) » est cochée ou verrouillée, puis téléchargent avec un jeton court sans quitter la page.
- Le clic sur un export libre télécharge directement comme avant ; un GET direct sans jeton est refusé en 403.
- Les exports PDF/HTML/CSV des statistiques FabTrack générés dans le navigateur passent aussi par la fenêtre de confirmation.

---

### v2.28.1 — 2026-12-16

#### Quitter le poste sans redirection

- « Quitter le poste » ferme toujours la session côté serveur, mais la page en cours reste affichée : un bandeau confirme « Le poste est verrouillé. La session est fermée. » avec un bouton Connexion qui ramène sur la même page après reconnexion.
- Le menu compte repasse en non connecté sans recharger la page ; sur un poste de comptoir, la déclaration de personne reste disponible et la sortie admin devient « Connexion administrateur ».
- Les écritures protégées redemandent la connexion comme avant, y compris depuis la page laissée ouverte ; le jeton CSRF de la page est conservé sans marqueur d'administration.

---

### v2.28.0 — 2026-12-16

#### Socle commun d'accès admin aligné

- Fenêtre du mot de passe admin recentrée même sur les pages qui remettent les marges à zéro.
- Connexion admin : redirection robuste vers la page de connexion, y compris quand l'URL de connexion est personnalisée.
- Socle commun partagé aligné sur les quatre autres applications (confirmation par mot de passe ou clé partagée, requêtes JSON).

---

### v2.27.2 — 2026-12-15

#### Le poste reste connecté toute la journée

- La session de poste tient 24 h d'inactivité et son cookie est persistant : fermer puis rouvrir le navigateur ne déconnecte plus.
- Le menu du compte propose « Quitter le poste », avec une confirmation sobre ; la session est coupée, retour à la connexion et brouillons locaux de saisie effacés.
- Le verrou des réglages de 30 minutes reste limité aux réglages : créer ou modifier une mission et enregistrer un mouvement de stock n'est jamais bloqué.
- Les écritures restent protégées par la session admin ; si elle tombe, le brouillon de saisie déjà en place est conservé.

---

### v2.27.1 — 2026-12-15

#### La saisie survit à la connexion admin

- Référents, classe, poids, surface, unité, commentaires et actions multiples reviennent après la connexion admin, prêts à être validés.
- La date saisie n'est plus remplacée par la date par défaut et le brouillon disparaît après un enregistrement réussi.

---

### v2.27.0 — 2026-12-14

#### En-tête collant et filet d'accent en bas

- Le filet plein de 5 px passe dans l'accent Fabtrack des jetons partagés #99e38a ; il reste en bas de l'en-tête et défile avec lui.
- L'en-tête est déclaré collant dans le CSS de l'application : la barre reste en haut de la fenêtre, au-dessus du contenu, et ses menus restent au-dessus des cartes.
- La carte collante des réglages reste sous l'en-tête (80 px, filet compris).

---

### v2.26.0 — 2026-12-13

#### Une seule connexion pour les cinq applications

- Se connecter à l'administration de Fabtrack ouvre aussi FabHome, PretGo, FabBoard et FabInventory, sans ressaisir le mot de passe.
- La déconnexion ferme les cinq applications ; une réinitialisation du compte admin révoque les sessions partout.
- Sans FABSUITE_SESSION_SECRET, chaque application garde son cookie comme avant.

---

### v2.25.0 — 2026-12-13

#### Postes de comptoir

- Un poste de comptoir declare depuis le centre de controle ouvre Fabtrack sans mot de passe et ne le redemande plus ; la personne qui agit se declare en un clic dans le selecteur de profil.
- La personne revoquee coupe l'acces a la requete suivante ; un poste ne cree jamais de session administrateur et n'allonge pas les 120 minutes d'inactivite des comptes normaux.
- Les saisies et les etapes de mission enregistrent la cle stable, le nom fige et le poste d'origine ; les traces anterieures ne sont pas reecrites.

---

### v2.24.7 — 2026-12-12

#### Données indisponibles avec retour sur place

- Quand une réponse de l'application est illisible ou absente, un message global « Données indisponibles » s'affiche en français.
- Le bouton « Réessayer » relance le chargement sans recharger la page ; le message disparaît dès que les données reviennent.

---

### v2.24.6 — 2026-12-12

#### Page 500 avec message

- La page 500 affiche un message au lieu d'une coquille vide

---

### v2.24.5 — 2026-12-12

#### Les couleurs de Fabtrack passent au vert propre

- La page Nouvelle saisie ne mélange plus trois verts : « Enregistrer » est un bouton plein vert foncé #0E7C5A, « Enregistrer & Nouveau » un bouton contour vert (#16A34A en bordure, texte vert foncé) sur fond clair. La hiérarchie entre les deux reste visible.
- Les surfaces teintées — en-têtes de tableau, survol des lignes, champs dynamiques, aperçus — passent au vert pâle #EDF3EF. L'onglet actif et les petits accents prennent #8FD9B6.
- Les boutons, tableaux et onglets verts des autres pages suivent la même palette : Saisie, Historique, Statistiques, Paramètres, Calculateur, État machines, Import/Export, Stock, Missions, modales. Aucune mise en page, aucun libellé, aucune icône ne change.
- Le vert secondaire plein est assombri d'un cran (#15803D) pour que le texte blanc garde 4,5:1 ; #16A34A reste la bordure du bouton contour. Les messages de réussite et les états de succès gardent leur vert d'information.
- La palette est documentée dans docs/STYLE-FABSUITE.md ; les jetons partagés fabsuite_core restent inchangés pour les autres applications.

---

### v2.24.4 — 2026-12-12

#### Corriger la surface met le stock à jour

- Le bouton « Corriger » du tableau des plus grosses saisies applique l'écart de surface au stock de la matière, au lieu de modifier la seule surface enregistrée.
- La surface corrigée reste la quantité consommée pour un article en m² : l'écart est rendu ou retiré avec la même règle que la modification d'une consommation (2.24.3).

---

### v2.24.3 — 2026-12-12

#### Modifier une consommation garde la quantité et le stock

- Le formulaire de modification d'une consommation affiche la quantité et l'unité enregistrées, et les conserve quand on ne les change pas. Elles n'étaient plus effacées à chaque enregistrement.
- Le stock suit désormais la modification : passer de 5 à 7 g retire 2 g de plus, passer de 5 à 3 g rend 2 g. Changer de matériau rend l'ancien puis retire le nouveau.
- Supprimer une consommation rend au stock ce qu'elle avait consommé, comme le fait la création.
- Chaque changement écrit un mouvement de stock « Consommation #id » : l'historique des mouvements explique le total. Nouveau test Fabtrack/tests/test_edition_consommation.py (9 tests).

---

### v2.24.2 — 2026-12-11

#### Résolution d'adresses partagée

- La résolution d'adresses suit `FABSUITE_DOMAINE` : `https://<nom>.<domaine>` quand le domaine est renseigné, adresse locale sinon. Le module `fabsuite_core/adresses.py` est le même dans les cinq applications.
- Aucun écran, aucune couleur et aucune fonctionnalité ne changent.

---

### v2.24.1 — 2026-12-10

#### Mode debug coupé et limite de connexion unique

- Le mode debug Flask reste coupé sans `FLASK_DEBUG=1` : l'application démarre sans la console Werkzeug, même hors Docker.
- La limitation de connexion passe à 5 échecs par IP sur 15 minutes, comme FabInventory, au lieu d'une minute.
- Les fenêtres de formulaire s'ouvrent de nouveau au-dessus de leur voile : l'animation de page ne bloque plus leurs boutons.

---

### v2.24.0 — 2026-12-08

#### P57 — mode SSO, mode local et mode secours

- Trois états de connexion — `local`, `sso`, `secours` — exposés par `fabsuite_core/sso_mode.py`, module identique dans les cinq applications. Sans configuration OIDC, rien ne change : formulaire local, comme aujourd'hui.
- En mode `sso` (fournisseur joignable), `/admin/login` en GET comme en POST redirige vers `/oidc/login` : plus aucun formulaire local, même en tapant l'adresse à la main. Aucune autre page d'administration ne change.
- Fournisseur injoignable : retour automatique au formulaire local avec le bandeau « mode secours » en haut du gabarit commun ; il disparaît seul au retour du fournisseur. Sonde de 2 s lancée en arrière-plan, résultat gardé 30 s, jamais d'erreur 500.
- Mode `sso` avec mot de passe admin encore celui d'usine : avertissement dans le journal et dans `/api/fabsuite/health`, sans blocage ni changement de mot de passe — la porte de secours doit rester utilisable.
- Tests : trois états, redirection GET et POST, bandeau présent puis absent, sonde en erreur, cache sans attente réelle, contrat des cinq copies. `docs/IDENTITY.md` décrit les états et le retour en local (retirer la configuration OIDC).

---

### v2.23.0 — 2026-12-08

#### Sélecteur de profil partagé

- Un sélecteur de profil apparaît en haut à gauche : pastille d'avatar, nom affiché et menu (Se connecter, Changer de profil, Se déconnecter). Les boutons existants et leur charte ne changent pas.
- L'avatar est une image déposée à la main dans static/avatars/<identifiant>.png, .jpg ou .webp ; sinon la pastille affiche les initiales, dans une couleur stable propre à chaque compte.
- Le bouton « Se connecter avec FabDesk » n'apparaît que si le SSO est configuré : il reste invisible aujourd'hui.
- Aucune page publique ne demande de connexion : la lecture libre et les formulaires actuels sont inchangés.

---

### v2.22.2 — 2026-12-08

#### Retrait de l'icône maison de la navigation

- L'icône maison ajoutée par erreur dans la barre de navigation est retirée, avec son script, son style et le réglage du port FabHome.

---

### v2.22.1 — 2026-12-08

#### Retour discret au lanceur FabHome

- Une icône maison discrète, juste après le nom de l'application, ramène au lanceur FabHome sans quitter la page en cours.
- Quand FabHome a ouvert l'application dans une fenêtre liée, le bouton ramène à cette fenêtre ; sinon FabHome s'ouvre dans une nouvelle fenêtre, sans perdre un formulaire non enregistré.

---

### v2.22.0 — 2026-12-07

#### Mode application : manifeste PWA

- Mode application : manifeste PWA standalone avec nom, nom court, start_url, scope et couleurs de la charte.
- Icônes 192×192 et 512×512 dérivées du logo existant, liées dans le <head> avec theme-color.
- Aucun changement de routes, de données ni de comportement métier.

---

### v2.21.1 — 2026-12-07

#### Client PretGo : tournée à l'heure de départ

- Client PretGo partagé : lit le mode instantané et la durée, et affiche le bandeau pause des tournées ; aucun changement d'usage.

---

### v2.21.0 — 2026-12-07

#### Retrait de la surveillance Raise3D

- La surveillance réseau des imprimantes Raise3D, sa route API, son widget et ses notifications « Authentification échouée » sont retirés.
- Les machines Raise3D restent dans l'inventaire ; les alertes légitimes (missions, stock, seuils) sont conservées.

---

### v2.20.2 — 2026-12-07

#### Nettoyage : scripts et styles obsolètes

- Retrait de huit scripts de test manuels à la racine de l'application, remplacés par le dossier tests/ et non exécutés par la CI.
- Retrait de deux fonds de cartes d'action jamais utilisés ; la page Export garde ses trois cartes.

---

### v2.20.1 — 2026-12-07

#### Sécurité : uploads vérifiés

- Les images envoyées (icônes, bibliothèque) sont vérifiées par leur signature réelle, pas seulement par leur extension.
- Un fichier texte renommé en image est refusé et rien n'est écrit sur le disque.
- Les erreurs d'enregistrement ne renvoient plus le message SQLite au navigateur.

---

### v2.20.0 — 2026-12-06

#### Connexion FabDesk (OIDC) optionnelle

- Fabtrack peut ouvrir la session d'administration depuis le Keycloak FabDesk : bouton « Se connecter avec FabDesk », PKCE S256, state et nonce en session, vérification RS256 du jeton et contrôle du groupe admin.
- Le SSO reste inactif par défaut ; sans FABSUITE_OIDC_*, la connexion locale, la page et la déconnexion sont inchangées. La déconnexion SSO ferme aussi la session du fournisseur.

---

### v2.19.1 — 2026-12-06

#### Socle OIDC partagé (inactif)

- Le socle partagé embarque un module OIDC inerte par défaut : configuration, PKCE S256, échange de code et vérification RS256 des ID tokens.
- Aucune route, session ni page de connexion ne change ; OIDC reste désactivé sans FABSUITE_OIDC_ENABLED.

---

### v2.19.0 — 2026-12-05

#### Récupération admin et révocation des sessions

- Le CLI local suite_admin.py réinitialise le compte admin de Fabtrack avec sauvegarde, écriture atomique et audit auth_reset_cli, sans route HTTP.
- session_version révoque les sessions ouvertes après un reset ou un changement de mot de passe.
- Le mot de passe est accepté par génération ou entrée standard, jamais en argument.

---

### v2.18.1 — 2026-12-05

#### Sauvegardes et export avec le WAL

- Les sauvegardes manuelles et l'export de la base Fabtrack incluent désormais les transactions encore dans le journal WAL.
- L'export courant travaille sur une copie SQLite cohérente temporaire, contrôlée par PRAGMA integrity_check.

---

### v2.18.0 — 2026-12-05

#### Écritures réservées à l'administrateur

- Toutes les écritures Fabtrack (consommations, référentiels, missions, stock, configuration et sauvegardes) demandent désormais une session administrateur ; les lectures et la page de saisie restent publiques.
- Les écritures anonymes reçoivent une réponse 401 en JSON, y compris sous /missions/api et /stock/api ; les pages protégées redirigent vers la connexion.
- La page /setup est protégée : après une installation neuve, se connecter avec le compte admin puis changer le mot de passe avant de choisir le pack de démarrage.

---

### v2.17.0 — 2026-12-02

#### Auteur des étapes dans les exports

- Exports CSV, HTML et PDF de l'historique des missions : chaque étape affiche désormais l'auteur qui l'a ajoutée, avec le nom courant du préparateur ou l'instantané enregistré.
- Le format des colonnes ne change pas : l'auteur est ajouté dans le texte de l'étape, et les étapes antérieures sans auteur gardent leur rendu actuel.

---

### v2.16.1 — 2026-12-02

#### Correction du chargement des photos d'auteur

- Les photos de profil des auteurs d'étapes se chargent à nouveau : l'image n'est plus différée tant qu'elle est masquée par la pastille, ce qui bloquait son affichage et laissait seulement les initiales.
- Les noms d'auteur contenant des guillemets sont correctement échappés dans les attributs de la timeline et des cartes.

---

### v2.16.0 — 2026-12-02

#### Auteur des étapes de mission

- Chaque étape de mission enregistre l'utilisateur actif qui l'a ajoutée : pastille avec initiales ou photo de profil, anneau de couleur et nom complet dans la timeline et sur la carte du kanban.
- Un préparateur renommé reste à jour ; les étapes antérieures, sans auteur, gardent leur affichage actuel sans valeur inventée.
- Ajouter une étape demande de choisir un utilisateur actif ; l'API refuse un auteur inconnu sans enregistrer l'étape.

---

### v2.15.0 — 2026-11-30

#### Authentification unifiée et suite e2e

- Authentification unifiée : les applications de la suite partagent la même implémentation de session et les mêmes écrans de connexion, l'ancien système de connexion PretGo étant retiré.
- Suite e2e : des parcours Playwright d'authentification et métier tournent désormais dans la CI à chaque push.

---

### v2.14.0 — 2026-11-25

#### Missions — catalogue de services externes et marqueur de dépendance

**Nouvelles fonctionnalités :**

- **Services externes** (bouton *Services* dans Missions) : catalogue paramétrable (CMIL, rectorat, collectivité…) avec nom, couleur et ordre. Un service peut être désactivé puis réactivé ; le désactiver ne retire jamais le marqueur des missions déjà liées.
- **Marqueur « dépend d'un autre service »** : une case à cocher dans la fiche mission révèle la liste des services actifs ; le service choisi s'affiche en badge ambré sur la carte kanban et dans l'historique.
- **Lecture pour les widgets** : chaque mission expose `depend_service_externe` (0/1, dérivé de `service_id`), `service_nom` et `service_couleur`. Aucune colonne booléenne à maintenir, donc aucun état incohérent possible.
- Les exports CSV/HTML/PDF gardent leur format actuel (le service n'y est pas ajouté).

**Endpoints ajoutés :**

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/missions/api/services` | Services actifs (`?include_inactive=true` pour la gestion) |
| `POST` | `/missions/api/services` | Création (`nom`, `couleur`) |
| `PUT` | `/missions/api/services/<id>` | Modification et réactivation (`actif: 1`) |
| `DELETE` | `/missions/api/services/<id>` | Désactivation, sans détacher les missions |
| `PUT` | `/missions/api/<id>` | Accepte `service_id` (`null` = aucune dépendance) |

**Migration de base de données :**
- Table `mission_services` et colonne `missions.service_id` (migration automatique idempotente, aucune donnée existante modifiée).

<!-- manuel -->

---

### v2.13.1 — 2026-11-17

#### Lisibilite des depassements de seuil

- Infobulle de la timeline : periode en clair (nov. 2026, semaine du 16/11/2026) et nombre de depassements
- La legende garde la couleur de la categorie : le rouge ne signale que les periodes en alerte
- Carte des depassements : dates au format francais et accords au pluriel corrects

---

### v2.13.0 — 2026-11-17

#### Depassements de seuil sur la timeline et export

- Semaines ISO : la timeline regroupe par lundi et affiche « Semaine du JJ/MM », y compris autour du 1er janvier
- Les periodes contenant une saisie au-dessus du seuil sont encadrees en rouge ; les seuils en vigueur et la liste des depassements (valeur, seuil, ecart, referent, classe) sont affiches et exportables en CSV
- Une periode sans donnee affiche un message explicite au lieu de cartes a zero ; un test DOM verifie le clic sur une periode

---

### v2.12.0 — 2026-11-17

#### Pas de regroupement adapte a la periode

- Depuis l'historique des seuils, le pas de la timeline suit la duree de la periode : jour jusqu'a 31 jours, semaine jusqu'a 120 jours, mois au-dela
- Les periodes ouvertes (premier seuil ou periode en cours) restent au mois ; le choix manuel du pas reste possible ensuite

---

### v2.11.1 — 2026-11-17

#### Filtre d'annee scolaire synchronise

- Apres un clic sur une periode de l'historique des seuils, le selecteur d'annee scolaire passe sur « Periode personnalisee » et le texte d'aide decrit les dates appliquees
- Le raccourci de periode actif est retire pour ne plus afficher une annee scolaire qui ne correspond pas aux dates

---

### v2.11.0 — 2026-11-16

#### Periodes de seuil cliquables

- Historique des seuils : un clic sur une periode applique ses dates aux statistiques et au tableau des plus grosses saisies
- On voit ainsi les saisies qui ont produit les alertes de cette configuration, y compris pendant les periodes desactivees ; la periode en cours s'arrete a aujourd'hui

---

### v2.10.0 — 2026-11-16

#### Historique des seuils dans Statistiques

- Statistiques : nouvel historique des seuils par categorie, avec les valeurs, les dates de changement et les periodes desactivees
- La periode en cours est mise en evidence et l'historique se rafraichit apres l'enregistrement des seuils
- L'API des seuils expose aussi l'historique complet, deja stocke par l'application

---

### v2.9.4 — 2026-11-16

#### Reactivation de seuil datee

- Desactiver un seuil puis le reactiver ne le traite plus comme un premier seuil : la reactivation est datee et ne s'applique qu'aux saisies posterieures
- Les saisies anterieures a la desactivation gardent l'ancien seuil, et celles de la periode desactivee ne sont plus signalees

---

### v2.9.3 — 2026-11-16

#### Seuil 2.9.0 conserve apres modification

- Un seuil herite de 2.9.0 puis modifie continue de couvrir tout l'historique : les saisies anterieures gardent l'ancien seuil au lieu de perdre toute alerte
- Le changement date s'applique a partir du jour de la modification, sans requalifier le passe

---

### v2.9.2 — 2026-11-16

#### Seuils existants rattaches a l'historique

- Un seuil enregistre en 2.9.0, reduit a une seule entree datee, couvre desormais tout l'historique : les anciennes saisies hors seuil redeviennent visibles
- Des qu'un seuil est modifie, la nouvelle valeur reste datee et ne requalifie pas les saisies anterieures

---

### v2.9.1 — 2026-11-16

#### Premier seuil applique a l'historique

- Un seuil defini pour la premiere fois s'applique a toutes les saisies deja enregistrees : les anciennes saisies hors seuil deviennent visibles
- Les modifications ulterieures restent datees : elles ne requalifient pas les saisies anterieures, qui gardent le seuil de leur epoque

---

### v2.9.0 — 2026-11-16

#### Seuils dates et corrections guidees

- Un avertissement non bloquant signale des la saisie une surface incoherente avec les dimensions ou un depassement de seuil, et la saisie peut etre confirmee
- Le tableau des plus grosses saisies propose « Corriger » pour remplacer une surface en cm2/mm2 par celle deduite des dimensions
- L'audit en ligne de commande lit les seuils par categorie et peut appliquer les corrections avec --corriger --appliquer, apres sauvegarde de la base
- Les seuils sont dates : modifier un seuil ne signale plus retroactivement les saisies anterieures
- Notification FabSuite et widget FabBoard « Depassements de seuil » pour les saisies des 7 derniers jours

---

### v2.8.0 — 2026-11-16

#### Seuils d'alerte par categorie

- Statistiques : un seuil d'alerte saisissable pour chaque categorie (g, m2 ou feuilles), avec mise en evidence des saisies qui le depassent
- Le tableau des plus grosses saisies suit la categorie choisie et affiche sa quantite dans la bonne unite, triee par valeur ou par date
- Une saisie signalee reste comptee une seule fois, meme si elle cumule depassement de seuil et incoherence d'unite

---

### v2.7.5 — 2026-11-16

#### Plus grosses surfaces triables

- Statistiques : nouveau tableau des plus grosses saisies de la periode, triable par surface (decroissant par defaut) ou par date
- Chaque saisie est confrontee a ses dimensions : une surface en cm2 ou mm2, une valeur au-dela de 2 m2 ou une surface sans dimensions est signalee
- Le diagnostic est partage avec audit_surface.py, donc les seuils sont identiques a l'audit en ligne de commande

---

### v2.7.4 — 2026-11-16

#### Surfaces de decoupe verifiables

- Corriger une longueur ou une largeur dans l'historique met desormais a jour la surface enregistree, au lieu de conserver l'ancienne valeur
- Nouveau script audit_surface.py (lecture seule) : totaux par annee scolaire et par mois, plus grosses saisies, et signalement des surfaces incoherentes avec les dimensions (erreur cm2 ou mm2)
- Tests permanents sur les bornes de l'annee scolaire et sur le multiplicateur d'occurrences

---

### v2.7.3 — 2026-11-15

#### Statut des imprimantes sans blocage

- Les statuts Raise3D sont interroges en parallele puis memorises 30 s : un widget ou une notification ne bloque plus sur une imprimante hors ligne
- Notifications et widget Raise3D bornes a 2 s par appel, ce qui rend de nouveau visibles dans FabHome les notifications Fabtrack
- Tests permanents sur le cache et le parallelisme des statuts d'imprimantes

---

### v2.7.2 — 2026-11-15

#### Cache et compression HTTP

- Le navigateur garde desormais les fichiers CSS, JavaScript et images une heure (Cache-Control public, max-age=3600), ce qui supprime une revalidation a chaque page ; les pages HTML et les reponses JSON sont compressees en gzip quand le navigateur l'accepte (Vary: Accept-Encoding).

---

### v2.7.1 — 2026-11-15

#### Attente de verrou SQLite

- Attente de verrou : chaque application attend jusqu'a 5 secondes qu'une ecriture concurrente libere la base SQLite, au lieu d'echouer immediatement sur un "database is locked".

---

### v2.7.0 — 2026-11-14

#### Garde-fou contre les doubles saisies

- Une saisie identique à une autre (même type, machine, matériau, quantités et projet, ainsi que même préparateur lorsqu'il est renseigné de part et d'autre) à moins de deux minutes d'intervalle est maintenant signalée.
- Un message demande confirmation avant d'enregistrer malgré tout, ce qui évite les doublons créés par un double clic sur Enregistrer.
- Le garde-fou fonctionne aussi sur la saisie multi-actions : la ligne concernée est indiquée et rien n'est enregistré tant que l'on n'a pas confirmé.

---

### v2.6.0 — 2026-11-14

#### Missions — Date de création automatique

- Les nouvelles missions enregistrent automatiquement leur date de création et l'affichent sur la carte kanban (« Créée le … ») ainsi que, en lecture seule, dans la fiche de la mission.
- Les missions créées avant cette version n'ont pas de date de création : rien n'est affiché pour elles (aucun remplissage rétroactif).
- La date de création est reprise dans les exports de l'historique (CSV, HTML, PDF) sous « Date creation » ; vide pour les missions antérieures.

#### Statistiques — Année scolaire

- La page Statistiques s'ouvre désormais sur l'**année scolaire en cours** au lieu du cumul historique.
- Nouveau sélecteur **Année scolaire** : année en cours, années précédentes et « Tout l'historique » (les anciennes années restent consultables).
- Nouveau tableau **Consommation par année scolaire** (interventions, filament 3D, surface découpée, feuilles) ; un clic sur une ligne affiche le détail de cette année.
- Période configurable de date à date dans Paramètres → Informations du Fablab → « Année scolaire des statistiques » (par défaut : 1er septembre → 31 août).
- Les widgets FabBoard « Compteurs Fabtrack » et « Répartition activités » utilisent le même cadrage (via `/api/stats/school-year-summary`) et affichent l'année concernée, au lieu du cumul historique. Avec « Activités récentes » et « Dernières consommations » (via `/api/fabtrack/consommations`), leur période est configurable widget par widget (année scolaire, mois, semaine, jour, cumul) et affichée à côté du titre.
- Export CSV des statistiques : récupération paginée complète (plus de troncature silencieuse à 10 000 lignes).

**Migration de base de données :**
- Ajout de la colonne `date_creation TEXT` sur la table `missions` (migration idempotente, sans remplissage rétroactif).

<!-- manuel -->

---

### v2.5.1 — 2026-11-02

#### Fenêtre de mission plus lisible

- Fenêtre de mission en deux colonnes : détails à gauche, timeline des étapes à droite.
- Dernière étape affichée directement sur les cartes du kanban.
- Étapes en zone de texte multiligne et fenêtre agrandie pour les longues descriptions.
- Correction d'une erreur JavaScript dans le kanban (constante de catégorie supprimée par erreur).

---

### v2.5.0 — 2026-10-19

#### Étapes de mission, recherche et exports enrichis

- Chaque mission peut maintenant contenir des étapes datées, avec timeline d'avancement.
- Recherche dans les missions terminées et dans les étapes, avec exports filtrés.
- Les exports CSV, HTML et PDF incluent les étapes des missions.

---

### v2.4.1 — 2026-05-18

#### Corrections saisie et historique

- Correction du calcul de surface pour les activités multi-occurrences : le champ occurrence était toujours lu depuis le panneau Impression 3D même lors d'une Découpe Laser/CNC.
- Historique > modal d'édition : les champs Format papier et Type de feuille sont maintenant des listes déroulantes (cohérentes avec la saisie principale).
- Historique > modal d'édition : les secondes de l'heure de saisie sont désormais préservées lors d'une modification, évitant le déplacement de la ligne dans le tri.

---

### v2.4.0 — 2026-05-16

#### Filtres avancés dans les statistiques et les exports

- Trois nouveaux filtres dans la page Statistiques : Référent, Classe et Mot-clé projet.
- Les filtres s'appliquent à la fois aux graphiques (actualisation) et aux exports.
- Export CSV : lignes de métadonnées en tête de fichier indiquant les filtres actifs.
- Export HTML : encart 'Filtres appliqués' intégré dans le fichier exporté.
- Export PDF (impression) : récapitulatif des filtres affiché uniquement à l'impression.
- Nom de fichier enrichi selon les filtres actifs (ex : FabTrack_Export_Ref-Martin_2026-05-16.csv).
- Preset 'Année scolaire' : période du 1er septembre à aujourd'hui en un clic.

---

### v2.3.4 — 2026-05-08

#### Missions — Catégories avec définitions, exports enrichis et statistiques

**Nouvelles fonctionnalités :**

- **Définitions de catégories** : chaque catégorie de mission peut désormais recevoir un texte de définition décrivant les types de missions qui la composent. Ce champ s'affiche :
  - dans la modale de gestion des catégories (création et modification)
  - dans la liste des catégories (sous le nom)
  - en infobulle (`title`) sur les badges de catégorie dans les cartes kanban
  - dans tous les formats d'export

- **Exports enrichis** (CSV, HTML, PDF) :
  - **CSV** : nouvelle colonne *Définition catégorie* ; bloc légende `# LEGENDES CATEGORIES` en tête de fichier avec nom + définition de chaque catégorie ; encodage `UTF-8 BOM` pour compatibilité Excel
  - **HTML** : légende colorée (pastille + nom + définition) affichée avant le tableau ; description des missions inline sous le titre ; couleurs de priorité distinctives
  - **PDF** : section `--- Categories ---` avec les définitions avant la liste des missions

- **Panneau statistiques** (bouton *Stats* dans la barre d'actions) :
  - 6 indicateurs : total, à faire, en cours, terminées, en retard, durée moyenne de completion (sur les 30 dernières missions terminées)
  - Répartition par catégorie avec barres de progression, compteurs par statut et définition affichée
  - Répartition par priorité (Normale / Haute / Urgente)

**Endpoint API ajouté :**

| Méthode | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/missions/api/stats` | Statistiques globales : `total`, `by_statut`, `by_prio`, `by_category` (avec description), `overdue`, `avg_completion_days` |

**Migration de base de données :**
- Ajout de la colonne `description TEXT DEFAULT ''` sur la table `mission_categories` (migration automatique idempotente au démarrage)

<!-- manuel -->

---

### v2.3.3 — 2026-05-01

#### Cohérence occurrences par type et matériau

- Le flag matériau count_occurrences ne s'applique plus hors des familles ciblées (g, m2, feuilles).
- Migration durcie : les valeurs NULL historiques de count_occurrences sont normalisées à 1.
- Edition matériau fiabilisée : si le champ est absent, la valeur par défaut reste 1 (plus de retour à NULL).
- Interface paramètres simplifiée : suppression du mode auto par nom, affichage explicite oui/non.
- Validation complète : 25 tests unitaires passés sur la suite Fabtrack.

---

### v2.3.1 — 2026-05-01

#### Occurrences 3D fiabilisées

- Correction du pilotage des occurrences pour les entrées PLA/ABS 3D.
- Mise à jour du popup de release pour aligner les notes de cette itération.

---

### v2.3.0 — 2026-04-30

#### Multi-referents et édition d'historique

- Support des multi-référents dans les flux de suivi.
- Edition de l'historique améliorée pour corriger les entrées plus facilement.
- Sécurisation du flux de saisie pour réduire les erreurs opérateur.

---

### v2.2.0 — 2026-04-10

#### Assistant de setup et bibliothèque d'images

- Ajout d'un assistant de configuration initiale.
- Ajout d'une bibliothèque d'images pour simplifier l'illustration des fiches.
- Améliorations UX successives sur le sélecteur d'images.

---

### v2.1.0 — 2026-04-09

#### Popup de nouveautés centralisée

- Popup Nouveautés chargée depuis release-notes.json.
- Lien footer pour consulter l'historique à tout moment.

---

<!-- changelog:end -->

## 📝 Licence

MIT — © 2025-2026
