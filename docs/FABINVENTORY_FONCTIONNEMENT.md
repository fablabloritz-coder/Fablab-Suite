# FabInventory — fonctionnement et décisions

**Date :** 26 novembre 2026<br>
**Périmètre :** `FabInventory/FabInventory`<br>
**Suite de référence :** `cd FabInventory/FabInventory && ../../.venv/bin/python tests/run_all.py`

## 1. Dernier scan

Le dernier scan d'un master est défini **par la date du scan**, pas par la date
d'import. La colonne `snapshots.scan_date_iso` est remplie à l'import ; les
anciennes lignes sont backfillées depuis `jj/mm/aaaa hh:mm`, `jj/mm/aaaa`, ISO
ou, à défaut, `created_at`.

Deux vues centralisent la règle :

- `snapshot_keys` : date comparable `scan_key` pour chaque snapshot ;
- `latest_snapshots` : un seul snapshot par master, avec `id` comme
  tie-breaker.

Toutes les pages (accueil, fiche master, mise à jour, comparaison, admin,
export, recherche `scope=latest`) lisent cette vue. Un scan ancien importé
après un scan récent ne devient donc jamais « le dernier ».

## 2. Identité d'un master

`masters.pc_name_key = lower(trim(pc_name))` est la clé d'identité. L'index
unique `(workflow_type, pc_name_key)` empêche deux fiches inventory du même
poste, tout en autorisant une fiche inventory et une fiche préparation.

`init_db()` fusionne les doublons existants : la fiche la plus ancienne est
conservée, les snapshots, flags et éléments de checklist sont réaffectés, puis
les autres fiches sont supprimées. Un import dont l'empreinte
(`snapshots.content_hash`) est identique au dernier scan est ignoré.

## 3. Catégories et couverture

`_normalize_software_fields()` est la seule règle de classement
(`main`, `update`, `composant`, `doublon`). La fiche master enrichit chaque
logiciel avec cette catégorie ; l'index et la fiche affichent donc la même
valeur.

`/api/category-stats` et `_software_masters_count()` ne comptent que le
**dernier scan** de chaque master. La correspondance catalogue reste un
`LIKE '%nom%'` approximatif, à remplacer par des alias si les faux positifs
deviennent gênants.

## 4. Intégrité et exploitation

- `PRAGMA foreign_keys = ON` sur chaque connexion ; les suppressions de
  logiciel/master sont en cascade.
- Les seeds admin/pack ne s'exécutent qu'une fois, marqués dans
  `app_meta.initial_seed`.
- SQLite est en `journal_mode=WAL` et `synchronous=NORMAL` (repli silencieux si
  le montage ne le supporte pas).
- `/healthz` exécute un `SELECT 1` et renvoie 200/500 pour une session administrateur (sans session : redirection vers `/admin/login`).
- `_ensure_software_index_ready()` répare un index partiel, pas seulement un
  index vide.

## 5. Sécurité et accès administrateur unique

- **Outil interne, accès admin uniquement** : une garde globale
  `_require_admin_for_all` ferme chaque page et chaque API sans session
  administrateur (compte local admin, compte de la suite ou profil admin
  Keycloak). Seules la page de connexion (`/admin/login`), le parcours OIDC de
  connexion (`/oidc/login`, `/oidc/callback`) et les fichiers statiques
  (`/static/*`, statiques partagés `fabsuite_*`) restent accessibles sans
  session. Sans session, une page renvoie `302` vers `/admin/login` et une API
  répond `401` en JSON ; une session au rôle non admin reçoit `403`.
- Les routes publiques historiques sont fermées une par une : `/`, `/upload`,
  `/master/*`, `/search`, `/compare`, `/roadmaps`, `/sante`, `/reseau`,
  `/rapports`, `/healthz`, `/robots.txt`, `/api/software`,
  `/api/category-stats`, `/api/compare`, `/api/fabsuite/*` et les exports.
- Les healthchecks Docker interrogent `/admin/login` (la page de connexion
  répond 200 sans session) au lieu de `/api/fabsuite/health`.
- **Gestion des professeurs retirée** : plus d'écran `/admin/profs`, plus de
  CRUD `/admin/profs*`, plus de portail `/prof/<token>` ni d'API
  `/api/prof/*` ; les gabarits correspondants sont supprimés. Les tables
  `prof_tokens` et `demandes.prof_token_id` existantes sont conservées, sans
  aucune suppression : les demandes historiques, l'export PDF et le dashboard
  affichent le professeur en **lecture seule**, avec la mention « l'Annuaire de
  FabHome fait foi ». Les actions héritées `fabinventory.request` et
  `fabinventory.admin.teacher_links` sont retirées des catalogues et des
  profils par défaut ; les droits déjà enregistrés dans d'anciens profils
  restent lisibles dans FabHome, sans être proposés aux nouveaux profils.
- `/admin/reindex-software` est protégé et dispose d'un bouton avec confirmation.
- Les entrées `/api/flag`, `/api/software`, `/api/compare` et les curseurs
  keyset sont validés ; les erreurs renvoient 400 au lieu d'un 500.
- Les rendus JS échappent les dates, sources, catégories, noms de masters et
  noms de fichiers CSV. Les guides Markdown ne sont plus rendus publiquement :
  ils restent éditables dans **Admin → Guides / Wiki** et échappés par Jinja
  dans les champs de formulaire.
- Le mot de passe admin par défaut déclenche une alerte dans le dashboard ;
  `SESSION_COOKIE_SAMESITE=Lax` et `HTTPONLY` sont actifs. `Secure` est
  automatique quand la requête arrive en HTTPS par un proxy de confiance
  (`TRUSTED_PROXIES` + `X-Forwarded-Proto: https`) ; `COOKIE_SECURE=1` reste
  possible pour le forcer.

## 6. Import HTML

Le script `static/downloads/inventaire_master.ps1` produit le JSON
`schema: 3` suivant, sérialisé par `ConvertTo-Json` :

```html
<script id="inventoryData" type="application/json">
{"schema":3,"pcName":"...","date":"...","system":{},"disks":[],"network":[],"services":[],"software":[{"n":"...","v":"...","e":"...","d":"...","s":0,"src":"..."}]}
</script>
```

L'application lit en priorité `system`, `disks`, `network` et `services` ; elle
complète ensuite avec les labels `<span class="label">OS</span>` et les
tableaux `<h2>Disques</h2>` / `<h2>Réseau</h2>` des anciens rapports. Les
fichiers v3 sans JSON enrichi restent donc importables, et `services_json`
reste vide pour eux.

Le script échappe les `<` du JSON en `\u003c` afin qu'un nom de logiciel
comme `Fin </script> test` ne ferme jamais le bloc. Le rapport HTML est
autonome et rend ses tableaux depuis le même JSON ; le CSV est écrit à côté.
Options utiles : `-OutputPath`, `-OutputDirectory`, `-NoGui`, `-SelfTest`,
`-SkipAppx`, `-SkipFolderScan`, `-SkipServices`.

## 7. État des lots

| Lot | État |
|---|---|
| 0 — Corrections immédiates | Livré, 12 tests |
| 1 — Dernier scan / dates | Livré, 9 tests |
| 2 — Identité / import | Livré partiellement (validation stricte du contrat et rapport de fusion restent) |
| 3 — Catégories / couverture | Livré partiellement (`scope=all` et helper historique restent) |
| 4 — Intégrité / seeds | Livré partiellement (audit des orphelins et migrations ordonnées restent) |
| 5 — Écritures / XSS | Livré partiellement (toutes les écritures et le rate limit restent) |
| 6 — Script unique | Livré et autotesté sous Linux (parseur + JSON) ; validation WMI/AppX/dialogue sur poste Windows restante |
| 7 — Finitions / docs | Livré (7.7 optionnel non fait) |
| 8 — Garde-fous | Tests de schéma/templates ajoutés ; test de liens et budgets admin restent |

## 8. Commandes utiles

```bash
# Suite officielle, un processus par module
cd FabInventory/FabInventory
../../.venv/bin/python tests/run_all.py

# Vérifications rapides
python3 -m py_compile app.py
git diff --check
```
