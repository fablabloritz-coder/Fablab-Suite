# MEMORY - FabInventory

> **Mise à jour 2026-12-24 (comptes harmonisés, FI-2).** Le compte admin local
> de FabInventory est le compte admin partagé de la suite
> (`suite_admin_username`) : reconnu administrateur sans fiche Annuaire, il ne
> se réinitialise ni ne se désactive plus depuis `/admin/comptes`, même via une
> session Keycloak. `/admin/comptes/add` refuse de créer un autre compte local
> (pas de doublon admin) ; Keycloak reste la connexion des personnes. La table
> `admin_users` et le compte existant sont conservés ; un éventuel compte
> historique hors compte partagé reste listé et gérable. Les composes
> transmettent `FABHOME_URL` et `PRETGO_API_TOKEN` à FabInventory (FI-1) et
> `FABHOME_URL` à FabBoard (FB-2).

> **Mise à jour 2026-12-04 (catalogue des logiciels découverts).** Chaque
> import alimente `software_catalog` (migration 13), une ligne par nom
> normalisé avec la dernière version, l'éditeur, la catégorie et les dates de
> première/dernière détection. La création d'une liste de préparation et
> l'ajout à une checklist lisent ce catalogue, y compris les logiciels absents
> des derniers scans, avec l'icône et le nombre de masters actuels. Le
> catalogue reste distinct du catalogue de demandes professeurs. Suite
> FabInventory : 43 modules, 282 tests.
>
> **Mise à jour 2026-12-04 (icônes des applications).** Le script PowerShell
> 3.3.0 joint à chaque logiciel une icône PNG 32×32 en data URI, lue depuis
> `DisplayIcon` du registre, le logo du manifeste AppX ou l'exécutable du
> dossier ; le cache évite les lectures répétées et l'autotest Windows vérifie
> une icône réelle. L'import retire l'icône du `software_json` et de l'empreinte
> du scan, puis la conserve une seule fois par nom normalisé dans
> `software_icons` (migration 12), ce qui évite de dupliquer les logos dans
> chaque snapshot. Les fiches master et le détail d'un scan affichent l'icône
> avec un repli générique ; le CSV, les anciens rapports et le schéma 3 restent
> compatibles. Suite FabInventory : 42 modules, 277 tests. Les tests racine de
> sauvegarde/SSH restent dépendants de `systemd` et des outils Ubuntu.

> **Mise à jour 2026-11-28 (confidentialité des lectures et limitation des connexions).**
> `admin_required` protège `/reseau`, `/rapports`, les deux exports de rapports,
> `/master/<id>/export` et `/snapshot/<id>`. La note de licence
> `software_flags.note` est vide hors session ; `/master/<id>/evolution` masque
> le numéro de série et la section réseau aux anonymes tout en conservant la
> comparaison logicielle. `/api/compare` ne renvoie que les différences de
> logiciels. La connexion est limitée à 5 échecs par IP sur 15 minutes
> (`Retry-After`) ; `TRUSTED_PROXIES` encadre la lecture de `X-Forwarded-For`.
> Les pages de préparation `/master/new`, `/master/<id>/roadmap`, son
> impression et `/roadmap/minimal-pack` sont réservées aux administrateurs ;
> `software_flags.license_type` est masqué sur la fiche master publique.
> Suite de référence : 34 modules, 221 tests.

> **Mise à jour 2026-11-28 (en-têtes HTTP).** Un hook `after_request`
> `_add_security_headers` ajoute `Referrer-Policy: same-origin` et
> `Content-Security-Policy: frame-ancestors 'none'` à toutes les réponses.
> `X-Frame-Options: DENY` n'est pas conservé : CSP couvre le cadrage des
> navigateurs supportés par Bootstrap 5 et évite un second en-tête redondant.
> Les after_request s'exécutent dans l'ordre inverse d'enregistrement : les
> en-têtes passent après CORS et le log, avant la compression gzip. Le test
> `tests/test_security_xss.py` couvre une réponse 200 (`/admin/login`) et une
> erreur 401 (`/api/software`), avec `Accept-Encoding: gzip`. Suite : 32 modules,
> 210 tests.

> **Mise à jour 2026-11-28 (revue sauvegarde).** La génération passe par une
> copie SQLite temporaire et un ZIP en mémoire (pic ~66 Mo pour 500 PC / 10 000
> scans) ; la restauration streame la base vers un fichier temporaire et extrait
> les uploads dans un staging adjacent à `uploads/` (même volume, indispensable
> pour `os.rename`), puis supprime les fichiers temporaires. Le manifeste ne
> contient plus la liste `uploads` inutilisée ; `format_version` est vérifiée ;
> les noms d'archive avec NUL, `:`, chemin absolu ou `..` sont refusés. Si le
> remplacement des uploads échoue, la base reste restaurée, `init_db()` et
> l'audit sont exécutés, et le message indique la copie de secours. Pic mesuré :
> 66 Mo en sauvegarde, 73 Mo en restauration. Une archive v1 avec
> `manifest.uploads` reste compatible (test dédié). Suite : 32 modules, 209 tests.

> **Mise à jour 2026-11-28 (sauvegarde).** La sauvegarde complète est
> disponible dans **Admin → Sauvegarde** (`/admin/backup`). L'archive ZIP
> contient une copie cohérente de `fabinventory.db` (via
> `sqlite3.Connection.backup`), `manifest.json` avec SHA256 et compteurs, et le
> dossier `uploads/`. La restauration vérifie le manifeste, le SHA256,
> `PRAGMA integrity_check`, les chemins d'archive et refuse un schéma plus
> récent ; elle copie la base courante dans
> `fabinventory-before-restore-*.db` avant remplacement, échange les uploads en
> conservant l'ancien dossier, puis appelle `init_db()` pour migrer une base
> antérieure. `app_meta.last_backup_at` alimente l'alerte `/sante` après 48 h ;
> `tools/backup.py [destination.zip]` permet une sauvegarde cron hors ligne.
> La restauration accepte une archive jusqu'à 128 Mo (limite relevée pour cette
> seule route) ; les imports de scans restent limités à 32 Mo. Un parc 500 PC /
> 10 000 scans produit une base de 139 Mo et une archive de 28,8 Mo, restaurée
> en test. Suite de référence : 32 modules, 209 tests.

> **Mise à jour 2026-11-28 (licences).** Le cycle de vie des licences est
> abandonné ; `is_licensed` et `license_type` restent facultatifs. Vérifié dans
> le code : `/upload` et `/master/<id>/update` ne lisent jamais les drapeaux de
> licence, `/api/flag` accepte un `license_type` vide, `/rapports` affiche
> « Sans information » et les exports CSV marquent `information_manquante=oui`
> sans bloquer. Le module `tests/test_licence_optional.py` verrouille les quatre
> parcours (import, mise à jour, rapports, exports). Suite : 31 modules,
> 199 tests.

> **Mise à jour 2026-11-28 (UI).** Les tableaux master, roadmap et pack minimal
> réservent 110 px à la colonne Licence et 210 px à Type licence (`min-width`
> 6 rem / 13 rem sur les selects) ; la colonne Actions est en `min-width:200px`
> pour que « Mettre a jour » reste sur une ligne. Les formulaires d'ajout
> roadmap et pack minimal sont rééquilibrés en `col-12` / `col-6` / `col-md-*` /
> `col-lg-*` (aucune largeur fixe, sommes de 12 par ligne). Vérifié dans
> Chromium à 1366, 992 et 768 px : libellés entiers, aucun débordement de page
> ni de grille, tableaux en défilement interne sous 1366. Suite : 30 modules,
> 197 tests.

> **Mise à jour 2026-11-26 (consolidation).** Le schéma ajoute
> `snapshots.scan_date_iso`, `snapshots.content_hash` et
> `masters.pc_name_key` ; les vues `snapshot_keys` et `latest_snapshots`
> définissent le dernier scan par date de scan (ISO), avec `id` comme
> tie-breaker. Les seeds admin/pack ne s'exécutent qu'au premier démarrage
> (`app_meta.initial_seed`), les clés étrangères sont actives, SQLite est en
> WAL, et `/healthz` teste la base. Toutes les pages et écritures exigent une
> session admin (sauf `/admin/login`, OIDC et statiques) ; le portail professeur
> par jeton n'existe plus et `/api/compare` exige aussi une session admin. La clé de session est
> aléatoire et persistée, et le compte admin initial est `admin` / `1234` avec
> changement impose a la premiere connexion (modele PretGo ; `ADMIN_PASSWORD`
> fournit un mot de passe definitif). Les suppressions de masters et de scans passent par une corbeille
> restaurable (`deleted_items`, `/admin/trash`). Le schéma est porté par des
> migrations ordonnées et idempotentes (`_SCHEMA_MIGRATIONS`, constante
> `SCHEMA_VERSION`) enregistrées dans la table `schema_version` : une base vide
> comme une base v2.1.4 rejoue les étapes manquantes au démarrage, une base à
> jour n'en rejoue aucune. Suite de référence : `python tests/run_all.py`
> (25 modules, 143 tests). Un parc synthétique de 500 PC
> (`tools/parc_scale.py`) mesure les pages critiques et leur budget SQL. Les
> scans conservent aussi `warnings_json`, `script_version`, `scan_schema` et
> `generated_at` ; `/master/<id>/evolution`, `/sante` et `/reseau` exploitent
> ces données. La couverture logicielle compare une clé normalisée
> (`software_name_norm`) et des alias explicites (`logiciel_aliases`), jamais
> une sous-chaîne. Les absences de logiciels sont suivies dans
> `software_followups` (statut `pending` par défaut, résolution automatique
> au retour du logiciel). La version courante du script est exposée
> (`CURRENT_SCRIPT_VERSION`) avec un badge « scan avec un script ancien » sur
> la fiche master et `/sante`, et son SHA256 est affiché sur le dashboard. Le
> test Windows réel du script reste à faire.

## 1) Purpose of this file

This file is the single quick context handover for any new AI/session working on FabInventory.
If something conflicts with old notes, trust this file + current code in repository.

## 2) Project identity

- Project name: FabInventory
- Parent project: [Fablab-Suite](https://github.com/fablabloritz-coder/Fablab-Suite)
- Stack: Flask + SQLite + Bootstrap 5 + Vanilla JS (same as Fablab-Suite)
- Deployment model: Docker Compose (standalone or integrated in Fablab-Suite)
- Language: French UI, English code/API naming (same convention as Fablab-Suite)

## 3) What this app does

FabInventory is a web application for managing FOG master image inventories in a school IT environment (~500 PCs).

Core workflow:
1. A PowerShell script (v3) runs on each Windows master PC before FOG capture
2. The script generates an HTML file containing a `<script id="inventoryData" type="application/json">` block with all software, system info, disks, network data
3. Users upload these HTML files to FabInventory via drag-and-drop
4. FabInventory parses the embedded JSON, stores data in SQLite, and provides a web UI to browse, search, flag, annotate, compare

## 4) Data model

### Tables

```
masters
├── id (PK)
├── pc_name (TEXT, unique identifier from scan)
├── label (TEXT, user-friendly name e.g. "Salle Info 1 - SolidWorks")
├── notes (TEXT, free-form notes)
└── created_at (TIMESTAMP)

snapshots
├── id (PK)
├── master_id (FK -> masters.id, CASCADE)
├── scan_date (TEXT, from HTML report)
├── os_info, cpu_info, ram_go, fabricant, num_serie, domaine
├── software_json (TEXT, JSON array of software objects)
├── disks_json, network_json, services_json (TEXT, JSON arrays)
├── warnings_json (TEXT, avertissements de collecte)
├── script_version, scan_schema, generated_at (métadonnées du scan)
├── total_software (INTEGER)
└── created_at (TIMESTAMP)

software_flags
├── id (PK)
├── master_id (FK -> masters.id, CASCADE)
├── software_name (TEXT)
├── is_important (INTEGER 0/1)
├── note (TEXT)
├── is_licensed (INTEGER 0/1, défaut 0, facultatif)
├── license_type (TEXT, défaut '', facultatif)
└── UNIQUE(master_id, software_name)

software_index (couverture au dernier scan)
├── snapshot_id, master_id
├── software_name, software_name_norm (clé de comparaison)
├── software_version, software_editor, software_source, software_category
└── search_blob

logiciel_aliases (couverture du catalogue)
├── logiciel_id (FK -> logiciels.id, CASCADE)
├── alias_nom (nom observé dans un scan)
└── alias_norm (clé normalisée, UNIQUE par logiciel)

software_followups
├── master_id (FK -> masters.id, CASCADE)
├── software_key, software_name
├── old_version, old_editor, old_source
├── source_snapshot_id, last_seen_snapshot_id/date
├── last_missing_snapshot_id/date
├── status : pending | intentional | to_install | resolved
├── note, decided_at
└── resolved_snapshot_id, resolved_at

deleted_items (corbeille)
├── id (PK)
├── kind : master | snapshot
├── label, payload_json (lignes archivees avec leurs ids d'origine)
├── deleted_at
└── restored_at (NULL tant que la restauration est possible)
```

### Software JSON object structure (inside snapshots.software_json)

```json
{"n": "Firefox", "v": "128.0", "e": "Mozilla", "d": "15/03/2026", "s": 245.3, "src": "Registre"}
```

Fields: `n`=name, `v`=version, `e`=editor/publisher, `d`=install date, `s`=size in MB, `src`=source (Registre|Utilisateur|AppX|Dossier)

## 5) Port and URL

- Default port: **5590** (container and host)
- URL: `http://IP:5590`
- Chose 5590 to avoid conflict with other Fablab-Suite apps (3001, 5000, 5555, 5580)

## 6) File structure

```
FabInventory/
├── app.py                      # Flask app (routes, parser, DB init, API)
├── templates/
│   ├── base.html               # Layout: navbar, Bootstrap 5, flash messages
│   ├── index.html              # Dashboard: master cards with stats
│   ├── upload.html             # Drag-and-drop HTML file upload
│   ├── master.html             # Master detail: software table, flags, notes, history
│   ├── snapshot.html           # Single scan detail (read-only)
│   └── compare.html            # Side-by-side master comparison
├── static/css/style.css        # Custom styles
├── tests/                      # Suite de non-regression (run_all.py)
├── tools/parc_scale.py         # Parc synthetique 500 PC + mesure des pages
├── tools/backup.py             # Sauvegarde hors ligne pour cron
├── Dockerfile                  # Python 3.11 slim + gunicorn
├── docker-compose.yml          # Standalone deployment
├── requirements.txt            # flask, gunicorn
├── README.md                   # User-facing docs
├── MEMORY.md                   # This file
└── AGENTS.md                   # Workflow rules
```

## 7) Key routes

| Route | Method | Purpose |
|-------|--------|---------|
| `/` | GET | Dashboard - list all masters |
| `/upload` | GET/POST | Upload HTML inventory files |
| `/master/<id>` | GET | Master detail with software table |
| `/master/<id>/edit` | POST | Update label/notes |
| `/master/<id>/delete` | POST | Archive then delete master + all snapshots |
| `/snapshot/<id>` | GET | View a specific scan |
| `/snapshot/<id>/delete` | POST | Archive then delete a scan |
| `/admin/trash` | GET | Corbeille : masters et scans restaurables |
| `/admin/trash/<id>/restore` | POST | Restaure un master ou un scan archive |
| `/admin/trash/purge` | POST | Supprime définitivement les archives restaurées ou de plus de 90 jours |
| `/admin/backup` | GET | Téléchargement d'une sauvegarde et restauration guidée (admin) |
| `/admin/backup/download` | GET | Archive ZIP autonome (base + uploads + manifeste SHA256) |
| `/admin/backup/restore` | POST | Restaure une archive après vérification et copie de sécurité |
| `/master/<id>/absences` | GET/POST | Follow-up list for missing software and decisions |
| `/master/<id>/evolution` | GET | Compare two scans of the same master |
| `/sante` | GET | Fleet health: stale scans, low disks, warnings, duplicates |
| `/reseau` | GET | Registry of last known IP/MAC per interface |
| `/compare` | GET | Comparison page (select 2 masters) |
| `/api/compare` | POST | JSON comparison endpoint |
| `/api/flag` | POST | Set/update software flag (important + note) |
| `/api/fabsuite/status` | GET | FabSuite inter-app status endpoint |

## 8) HTML parser logic

The parser (`parse_inventory_html()`) looks for:
```html
<script id="inventoryData" type="application/json">{"pcName":"...","date":"...","software":[...]}</script>
```

This JSON block is generated by the PowerShell script v3. If the block is missing, the file is rejected with a warning.

System info (OS, CPU, RAM, etc.) is extracted separately via regex from the HTML body because it's not included in the JSON block.

### Important: backward compatibility

If the PowerShell script changes, ensure the `inventoryData` JSON block structure is preserved. The parser depends on:
- `pcName` (string): used as master identifier
- `date` (string): scan timestamp
- `software` (array of objects with keys `n`, `v`, `e`, `d`, `s`, `src`)

## 9) Frontend behavior

### Master detail page (master.html)

- Software table rendered client-side from JSON (`SW` variable injected by Jinja)
- Flags stored server-side in SQLite (not localStorage) via `/api/flag` fetch calls
- Sorting: click column headers, toggles asc/desc
- Filtering: search box + "importants uniquement" toggle
- Notes: inline text inputs, saved on change via `/api/flag`
- Licence/Type licence : colonnes de 110/210 px, selects `min-width` 6 rem /
  13 rem ; colonne Actions `min-width:200px` ; formulaires d'ajout en grille
  responsive sans largeur fixe (vérifié à 1366, 992 et 768 px)

### Compare page (compare.html)

- Two dropdown selectors (latest snapshot of each master)
- Calls `/api/compare` POST with snapshot IDs
- Results: common (blue), only in A (green), only in B (red)
- Client-side search filter on results

### Upload page (upload.html)

- Drag-and-drop zone + click to browse
- Accepts multiple `.html` files
- Server-side parsing and import on form submit

## 10) FabSuite integration

FabInventory follows the FabSuite inter-app contract:

- Exposes `GET /api/fabsuite/status` returning:
  ```json
  {"app": "FabInventory", "status": "ok", "masters": 13, "snapshots": 27}
  ```
- Can be registered in FabHome via its app registry
- Does NOT currently expose `/api/fabsuite/manifest` or `/api/fabsuite/health` (to be added if integrated into main Fablab-Suite)

### To integrate into Fablab-Suite monorepo:

1. Copy `FabInventory/` folder into monorepo root
2. Add service to root `docker-compose.yml`:
   ```yaml
   fabinventory:
     build: ./FabInventory
     container_name: fabinventory
     ports:
       - "5590:5590"
     volumes:
       - fabinventory-data:/data
     restart: unless-stopped
   ```
3. Add to `fabsuite-ubuntu.sh` service list if needed
4. Register in FabHome via API or helper script

## 11) Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PORT` | `5590` | App port |
| `DB_PATH` | `/data/fabinventory.db` | SQLite database path |
| `UPLOAD_FOLDER` | `/data/uploads` | Upload directory |
| `SECRET_KEY` | générée | Clé de session Flask ; une valeur absente, de moins de 32 caractères, trop peu variée ou connue est ignorée et remplacée par une clé aléatoire persistée dans `app_meta`. Le compose exige `FLASK_SECRET_KEY`. |
| `ADMIN_PASSWORD` | `1234` | Mot de passe initial du compte `admin` ; absent ou vide, le compte est `admin` / `1234` et le changement est imposé a la premiere connexion. |
| `DEBUG` | `0` | Set to `1` for Flask debug mode |

## 12) Data persistence

- SQLite database: `/data/fabinventory.db` (inside Docker volume `fabinventory-data`) ; WAL et `synchronous=NORMAL` activés par `init_db()`
- Upload folder: `/data/uploads` (same volume)
- All data survives container restarts/rebuilds via the named volume

## 13) PowerShell script companion (v3.1)

La source unique est `static/downloads/inventaire_master.ps1`, servie par
`/download/master-script` et incluse dans le pack ZIP. `usb_v3/` est
l'ancien emplacement de distribution, pas la source servie.

- Compatible Windows PowerShell 5.1 et PowerShell 7+ ; le lanceur `.bat` force `-STA` pour la fenêtre de sauvegarde
- Collecte : registre machine et utilisateur, AppX, dossiers Program Files, disques, réseau, services automatiques, système
- JSON `schema: 3` sérialisé par `ConvertTo-Json`, avec `warnings` et `services` ; les `<` sont échappés en `\u003c` pour ne jamais fermer le bloc `<script>`
- Repli de l'application sur l'ancien format HTML (labels OS/CPU/RAM et tableaux Disques/Réseau) quand le JSON enrichi est absent
- Sorties : HTML autonome + CSV ; options `-OutputPath`, `-OutputDirectory`, `-NoGui`, `-SelfTest`, `-SkipAppx`, `-SkipFolderScan`, `-SkipServices`
- Les erreurs WMI/AppX/dossier sont non bloquantes et visibles dans le rapport ; un échec fatal écrit un journal dans `%TEMP%`
- Le test Windows manuel reste obligatoire avant diffusion (le CI Linux ne peut pas exécuter WMI/AppX)
- `CURRENT_SCRIPT_VERSION = "3.1.0"` doit rester aligné sur `$script:ScriptVersion` ; un test le vérifie
- Un scan dont la version est absente ou antérieure porte le badge « scan avec un script ancien » (fiche master, `/sante`); `/sante` donne le nombre de postes concernés
- Le dashboard affiche la version courante et le SHA256 du `.ps1` servi, pour vérifier le fichier téléchargé

## 14) Project conventions (must keep)

- Same stack as Fablab-Suite: Flask + SQLite + Bootstrap 5 + vanilla JS
- No React/Vue/npm build step
- DB schema naming: French (snake_case)
- API routes naming: English (snake_case/kebab-case)
- UI language: French
- Code comments: French or English (flexible)
- All templates extend `base.html`
- Bootstrap Icons for iconography (loaded via CDN)
- Responsive design (works on mobile/tablet for quick lookup)

## 15) Known limitations / future improvements

- Toutes les pages et écritures exigent une session admin (`before_request`), y compris `/api/compare` (401 anonyme) ; seuls `/admin/login`, OIDC et les fichiers statiques restent accessibles sans session. Le portail professeur par jeton a été supprimé.
- Les suppressions de masters et de scans sont archivees dans `deleted_items` avant effacement ; la restauration depuis `/admin/trash` réinsère les lignes avec leurs ids d'origine (AUTOINCREMENT ne les réattribue pas). La purge est manuelle (`POST /admin/trash/purge`) : archives restaurées et archives de plus de `TRASH_RETENTION_DAYS` (90 jours) ; aucune purge automatique.
- No automatic PowerShell script version detection.
- Le JSON schema 3 fournit le système, les disques, le réseau et les services ; le parsing regex/HTML ne sert plus que de repli pour les anciens rapports.
- Le script PowerShell doit encore être validé sur un poste Windows réel (WMI, AppX, fenêtre de sauvegarde) ; l'autotest Linux vérifie le parseur et le JSON mais pas la collecte Windows.
- No export functionality (PDF/Excel of flagged software).
- L'évolution d'un même master est disponible dans `/master/<id>/evolution` (sélection de deux scans, sans nouvelle collecte).
- Les absences de logiciels sont créées avec le statut `pending` (À vérifier) et suivies dans `/master/<id>/absences` ; `intentional` et `to_install` sont des décisions, et un retour du logiciel résout automatiquement le suivi.
- Une absence peut être un faux positif si le scan est partiel : les avertissements sont affichés sur l'écran de confirmation et le statut par défaut reste `pending`.
- `/sante` et `/reseau` agrègent uniquement le dernier scan de chaque poste ; ce ne sont pas des vues temps réel.
- Seuils d'alerte disque fixes : moins de 10 Go libres ou moins de 15 % d'espace libre.
- Les services ne sont collectés que s'ils sont `Running` et en démarrage automatique ; un service absent peut être arrêté ou désinstallé.
- `/api/fabsuite/manifest`, `/api/fabsuite/health` et `/healthz` sont présents ; `healthz` teste la base.

## 16) If you are a new AI entering this project

Start here:
1. Read this file (MEMORY.md)
2. Read `README.md`
3. Read `app.py` (single-file Flask app, ~3800 lines)
4. Read `templates/master.html` (most complex template, has JS logic)
5. Understand the data flow: PowerShell script -> HTML file -> upload -> parse JSON -> SQLite -> web UI

Then act with this assumption:
- Keep it simple, keep it Flask+SQLite, keep it compatible with Fablab-Suite conventions.
- The user (Steven) manages IT for a technical high school with ~500 PCs and is not a developer. Code must be straightforward and well-commented.
