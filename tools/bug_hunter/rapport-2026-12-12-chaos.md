# Chasseur de bugs — rapport

Passage réel du 2026-12-12 12:55 au 2026-12-12 13:08.

- **Applications** : pretgo, fabtrack, fabinventory, fabhome, fabboard
- **Modes** : utilisateur, singe, chaos
- **Largeurs** : 1366, 1920, 1024 px
- **Graine du singe** : 20261213
- **Plafond** : 60 bugs
- **Scénarios joués** : 96

## Synthèse

| Gravité | Nombre |
|---|---|
| Bloquant | 0 |
| Gênant | 6 |
| Cosmétique | 0 |
| **Total** | **6** |

## Pannes injectées (mode chaos)

- pretgo@1366 cookie_invalide : propre
- pretgo@1366 json_corrompu : propre
- pretgo@1366 reponse_lente : propre
- pretgo@1366 donnees_manquantes : propre
- pretgo@1366 disque_plein : propre
- pretgo@1366 base_injoignable : propre
- pretgo@1920 donnees_manquantes : propre
- pretgo@1920 cookie_invalide : propre
- pretgo@1920 disque_plein : propre
- pretgo@1920 base_injoignable : propre
- pretgo@1920 json_corrompu : propre
- pretgo@1920 reponse_lente : propre
- pretgo@1024 json_corrompu : propre
- pretgo@1024 cookie_invalide : propre
- pretgo@1024 base_injoignable : propre
- pretgo@1024 donnees_manquantes : propre
- pretgo@1024 reponse_lente : propre
- pretgo@1024 disque_plein : propre
- fabtrack@1366 base_injoignable : propre
- fabtrack@1366 cookie_invalide : propre
- fabtrack@1366 json_corrompu : échec
- fabtrack@1366 disque_plein : non testée
- fabtrack@1366 donnees_manquantes : propre
- fabtrack@1366 reponse_lente : propre
- fabtrack@1920 reponse_lente : propre
- fabtrack@1920 base_injoignable : propre
- fabtrack@1920 donnees_manquantes : propre
- fabtrack@1920 cookie_invalide : propre
- fabtrack@1920 disque_plein : non testée
- fabtrack@1920 json_corrompu : échec
- fabtrack@1024 base_injoignable : propre
- fabtrack@1024 disque_plein : non testée
- fabtrack@1024 json_corrompu : échec
- fabtrack@1024 cookie_invalide : propre
- fabtrack@1024 donnees_manquantes : propre
- fabtrack@1024 reponse_lente : propre
- fabinventory@1366 reponse_lente : propre
- fabinventory@1366 base_injoignable : propre
- fabinventory@1366 donnees_manquantes : propre
- fabinventory@1366 cookie_invalide : propre
- fabinventory@1366 disque_plein : non testée
- fabinventory@1366 json_corrompu : échec
- fabinventory@1920 donnees_manquantes : propre
- fabinventory@1920 reponse_lente : propre
- fabinventory@1920 base_injoignable : propre
- fabinventory@1920 disque_plein : non testée
- fabinventory@1920 json_corrompu : échec
- fabinventory@1920 cookie_invalide : propre
- fabinventory@1024 json_corrompu : échec
- fabinventory@1024 base_injoignable : propre
- fabinventory@1024 cookie_invalide : propre
- fabinventory@1024 disque_plein : non testée
- fabinventory@1024 donnees_manquantes : propre
- fabinventory@1024 reponse_lente : propre
- fabhome@1366 reponse_lente : propre
- fabhome@1366 base_injoignable : propre
- fabhome@1366 donnees_manquantes : propre
- fabhome@1366 cookie_invalide : propre
- fabhome@1366 json_corrompu : propre
- fabhome@1366 disque_plein : non testée
- fabhome@1920 donnees_manquantes : propre
- fabhome@1920 reponse_lente : propre
- fabhome@1920 base_injoignable : propre
- fabhome@1920 cookie_invalide : propre
- fabhome@1920 json_corrompu : propre
- fabhome@1920 disque_plein : non testée
- fabhome@1024 disque_plein : non testée
- fabhome@1024 base_injoignable : propre
- fabhome@1024 reponse_lente : propre
- fabhome@1024 donnees_manquantes : propre
- fabhome@1024 json_corrompu : propre
- fabhome@1024 cookie_invalide : propre
- fabboard@1366 base_injoignable : propre
- fabboard@1366 donnees_manquantes : propre
- fabboard@1366 disque_plein : non testée
- fabboard@1366 cookie_invalide : propre
- fabboard@1366 json_corrompu : échec
- fabboard@1366 reponse_lente : propre
- fabboard@1920 base_injoignable : propre
- fabboard@1920 json_corrompu : échec
- fabboard@1920 disque_plein : non testée
- fabboard@1920 donnees_manquantes : propre
- fabboard@1920 reponse_lente : propre
- fabboard@1920 cookie_invalide : propre
- fabboard@1024 disque_plein : non testée
- fabboard@1024 cookie_invalide : propre
- fabboard@1024 json_corrompu : échec
- fabboard@1024 base_injoignable : propre
- fabboard@1024 reponse_lente : échec
- fabboard@1024 donnees_manquantes : propre

Une panne est « propre » quand l'écran explique l'incident, que la base de test garde ses lignes et que la page repart sans redémarrer l'application.

## Corrigés pendant la mission

Trois écrans de panne ne répondaient pas au critère « ça plante proprement ». Ils sont corrigés sur des branches visant `beta`, avec un test chacune ; les versions, tags et releases n'ont pas été touchés.

| Bug | Application | Correction | PR | Capture après correction |
|---|---|---|---|---|
| Page 500 anglaise quand la base est illisible | PretGo | Page de secours sans accès base ni réglages | [#319](https://github.com/fablabloritz-coder/Fablab-Suite/pull/319) | [pretgo-500.png](captures/2026-12-12-chaos/fixes/pretgo-500.png) |
| Page 500 vide (en-tête et pied de page seuls) | FabTrack | Modèle `erreur.html` avec message et retour | [#317](https://github.com/fablabloritz-coder/Fablab-Suite/pull/317) | [fabtrack-500.png](captures/2026-12-12-chaos/fixes/fabtrack-500.png) |
| Page 500 vide (en-tête et pied de page seuls) | FabBoard | Modèle `erreur.html` avec message et retour | [#318](https://github.com/fablabloritz-coder/Fablab-Suite/pull/318) | [fabboard-500.png](captures/2026-12-12-chaos/fixes/fabboard-500.png) |

Le mode chaos et ce rapport sont dans la PR [#316](https://github.com/fablabloritz-coder/Fablab-Suite/pull/316).

Rejeu de chaque panne après correction :

```bash
python3 tools/bug_hunter/hunter.py --apps pretgo --modes chaos --chaos base_injoignable --graine 20261213 --largeurs 1366
python3 tools/bug_hunter/hunter.py --apps fabtrack --modes chaos --chaos base_injoignable --graine 20261213 --largeurs 1366
python3 tools/bug_hunter/hunter.py --apps fabboard --modes chaos --chaos base_injoignable --graine 20261213 --largeurs 1366
```

## Suites décidées

- **Import Pronote** : un réimport écrase la classe modifiée à la main (B1). Steven a tranché la règle : un choix par différence détectée, valeur manuelle conservée par défaut. Non corrigé ici ; c'est l'objet du chantier suivant.
- **JSON corrompu (FabTrack, FabInventory, FabBoard)** : corrigé (B2 à B5). Un message global « Données indisponibles » en français et un bouton « Réessayer » relancent le chargement sans recharger la page. La PR [#320](https://github.com/fablabloritz-coder/Fablab-Suite/pull/320) vise `beta`, avec un test par application et une capture.
- **Réponse lente FabBoard** : rien n'est corrigé pour l'instant (B6). À vérifier sur le vrai serveur avant de conclure : les six HTTP 500 peuvent venir de l'injection du chasseur, pas de l'application.
- **Protection de `beta`** : elle est active depuis le matin. Elle exige « unittest (racine) », « unittest FabInventory » et « Cinq scénarios Playwright », plus la condition d'être à jour sur `main`. Si le jeton de la mission ne la lit pas, c'est une limite de droits, pas une absence.
- **Notes de version** : chaque application corrigée reçoit un bump patch et sa note (PretGo 1.33.14, FabTrack 2.24.6, FabBoard 3.20.5). Aucun tag et aucune release ne sont posés : la publication reste à la validation de Steven.

## Flux `beta` vu de l'intérieur

- `beta` était à `e924639`, identique à `main` au départ. Les quatre PR visent bien `beta` : #316 (chasseur), #317, #318 et #319 (pages 500).
- Obstacle : le clone local n'avait pas de branche `beta` (seulement `origin/main`) ; il a fallu `git fetch origin beta:beta`. À prévoir dans le poste qui ouvre les PR.
- La protection de `beta` est active : trois contrôles obligatoires et la condition d'être à jour sur `main`. Le jeton de la mission ne lit pas cette configuration (limite de droits), mais elle bloque bien les fusions tant que les contrôles ne sont pas verts.
- CI des PR de correction : le contrôle « Notes de version en attente » a exigé un bump patch par application. Après le bump et les notes, `unittest (racine)`, `unittest FabInventory`, PowerShell, Parc 500 et Playwright passent.
- CI de la PR chasseur : `unittest (racine)`, `unittest FabInventory` et le contrôle PowerShell passent ; les scénarios Playwright restent à confirmer.
- Les tests des trois applications ont été lancés localement (ils ne font pas partie de la CI de ces applications) ; voir la section « Corrigés ».

## Gênants

### B1 — Un import Pronote écrase une classe changée à la main

- **Application** : pretgo
- **Écran** : Personnes (/personnes) après réimport Pronote
- **Étapes** :
  1. Relancer le même import Pronote
  2. Vérifier la classe de Dupont Alice
- **Attendu** : La classe modifiée à la main est conservée.
- **Obtenu** : Classe après réimport : 990 DNM3.
- **Capture** : [01-un-import-pronote-crase-une-classe-chang-e-la-main.png](captures/2026-12-12-chaos/01-un-import-pronote-crase-une-classe-chang-e-la-main.png)
- **Fichier probable** : `routes/personnes.py`
- **Suivi** : non corrigé ici. Steven a tranché la règle (un choix par différence détectée, valeur manuelle conservée par défaut) ; le correctif ouvre le chantier suivant.

### B2 — Panne json_corrompu : message « Données indisponibles » ajouté

- **Application** : fabtrack
- **Écran** : Chaos — JSON corrompu
- **Étapes** :
  1. Renvoyer un JSON invalide sur les API
  2. Ouvrir /historique
- **Attendu** : Un JSON invalide affiche un message, sans exception JS.
- **Obtenu** : Première erreur : Erreur: SyntaxError: Unexpected end of JSON input
- **Capture** : [02-panne-json-corrompu-erreur-console-non-g-r-e.png](captures/2026-12-12-chaos/02-panne-json-corrompu-erreur-console-non-g-r-e.png)
- **Fichier probable** : `static/js/`
- **Correctif appliqué** : bandeau « Données indisponibles » et bouton « Réessayer » qui relance le chargement sans recharger la page.
- **Commande** : `python3 tools/bug_hunter/hunter.py --apps fabtrack --modes chaos --chaos json_corrompu --graine 20261213 --largeurs 1366`

### B3 — Panne json_corrompu : message « Données indisponibles » ajouté

- **Application** : fabinventory
- **Écran** : Chaos — JSON corrompu
- **Étapes** :
  1. Renvoyer un JSON invalide sur les API
  2. Ouvrir /
- **Attendu** : Un JSON invalide affiche un message, sans exception JS.
- **Obtenu** : Première erreur : Failed to load category stats: SyntaxError: Unexpected end of JSON input
- **Capture** : [03-panne-json-corrompu-erreur-console-non-g-r-e.png](captures/2026-12-12-chaos/03-panne-json-corrompu-erreur-console-non-g-r-e.png)
- **Fichier probable** : `static/js/`
- **Correctif appliqué** : bandeau « Données indisponibles » et bouton « Réessayer » qui relance le chargement sans recharger la page.
- **Commande** : `python3 tools/bug_hunter/hunter.py --apps fabinventory --modes chaos --chaos json_corrompu --graine 20261213 --largeurs 1366`

### B4 — Panne json_corrompu : message « Données indisponibles » ajouté

- **Application** : fabboard
- **Écran** : Chaos — JSON corrompu
- **Étapes** :
  1. Renvoyer un JSON invalide sur les API
  2. Ouvrir /
- **Attendu** : Un JSON invalide affiche un message, sans exception JS.
- **Obtenu** : Première erreur : Erreur API /api/theme: Error: HTTP 500
    at apiCall (http://127.0.0.1:60305/static/js/dashboard.js?v=3.20.4:944:19)
    at async loadThemeSettings (http://127.0.0.1:60305/static/js/dashboard.js?v=3.
- **Capture** : [04-panne-json-corrompu-erreur-console-non-g-r-e.png](captures/2026-12-12-chaos/04-panne-json-corrompu-erreur-console-non-g-r-e.png)
- **Fichier probable** : `static/js/`
- **Correctif appliqué** : bandeau « Données indisponibles » et bouton « Réessayer » qui relance le chargement sans recharger la page.
- **Commande** : `python3 tools/bug_hunter/hunter.py --apps fabboard --modes chaos --chaos json_corrompu --graine 20261213 --largeurs 1366`

### B5 — Panne json_corrompu : message « Données indisponibles » ajouté

- **Application** : fabboard
- **Écran** : Chaos — JSON corrompu
- **Étapes** :
  1. Renvoyer un JSON invalide sur les API
  2. Ouvrir /
- **Attendu** : Un JSON invalide affiche un message, sans exception JS.
- **Obtenu** : Première erreur : Erreur API /api/theme: SyntaxError: Unexpected end of JSON input
- **Capture** : [05-panne-json-corrompu-erreur-console-non-g-r-e.png](captures/2026-12-12-chaos/05-panne-json-corrompu-erreur-console-non-g-r-e.png)
- **Fichier probable** : `static/js/`
- **Correctif appliqué** : bandeau « Données indisponibles » et bouton « Réessayer » qui relance le chargement sans recharger la page.
- **Commande** : `python3 tools/bug_hunter/hunter.py --apps fabboard --modes chaos --chaos json_corrompu --graine 20261213 --largeurs 1024`

### B6 — Panne reponse_lente : erreurs dans la console

- **Application** : fabboard
- **Écran** : Chaos — réponse lente
- **Étapes** :
  1. Retarder les appels API de 4 s
  2. Ouvrir /
- **Attendu** : Une réponse lente ne produit aucune erreur console.
- **Obtenu** : 6 erreur(s), première : Erreur API /api/theme: Error: HTTP 500
    at apiCall (http://127.0.0.1:53661/static/js/dashboard.js?v=3.20.4:944:19)
    at async loadThemeSettings (http://127.0.0.1:53661/static/js/dashboard.js?v=3.
- **Capture** : [06-panne-reponse-lente-erreurs-dans-la-console.png](captures/2026-12-12-chaos/06-panne-reponse-lente-erreurs-dans-la-console.png)
- **Fichier probable** : `static/js/`
- **Suivi** : rien n'est corrigé pour l'instant. À confirmer sur le vrai serveur : le retard de 4 s vient peut-être du chasseur, pas de FabBoard.
- **Commande** : `python3 tools/bug_hunter/hunter.py --apps fabboard --modes chaos --chaos reponse_lente --graine 20261213 --largeurs 1024`

## Ce qui n'a pas pu être testé

- Navigateur : Chromium seulement. Firefox, Safari et un vrai écran tactile ne sont pas testés.
- Aucun email, rappel ou webhook n'est envoyé : le SMTP n'est pas configuré et les envois sortants ne sont pas déclenchés.
- Pronote n'est pas joignable : l'import est testé avec un CSV local, pas avec la vraie connexion de l'établissement.
- Les données sont inventées : une base neuve par application, effacée à la fin du passage. Aucune base réelle n'est lue.
- La tournée du jour ne liste que les arrêts Pronote : sans connexion Pronote configurée, elle ne montre aucun prêt et ne peut pas être vérifiée sur un retard.
- Chaos disque plein non testé sur fabtrack : aucune action d'écriture ne peut être déclenchée sans préparer une session.
- FabInventory ne gère pas d'exemplaire à sortir ou à rentrer : le cycle vérifié est master → corbeille → restauration. Le prêt d'objet se vérifie dans PretGo.
- Chaos disque plein non testé sur fabinventory : aucune action d'écriture ne peut être déclenchée sans préparer une session.
- Chaos disque plein non testé sur fabhome : aucune action d'écriture ne peut être déclenchée sans préparer une session.
- Le glisser-déposer de FabBoard vient d'un CDN : si le réseau du lycée le bloque, le geste ne peut pas être rejoué et il n'existe aucun bouton monter/descendre.
- Chaos disque plein non testé sur fabboard : aucune action d'écriture ne peut être déclenchée sans préparer une session.
- FabHome et FabBoard : la page d'accueil ne lit pas la base au rendu. La panne `base_injoignable` y est donc « propre » pour la coquille statique, mais elle ne prouve pas que les données affichées résistent : cela reste à vérifier sur une page qui lit la base au chargement.

## Comment relancer

```bash
python3 tools/bug_hunter/hunter.py --apps pretgo,fabtrack,fabinventory,fabhome,fabboard --modes utilisateur,singe,chaos --graine 20261213 --largeurs 1366,1920,1024
```

Voir `tools/bug_hunter/README.md` pour les options et les prérequis.
