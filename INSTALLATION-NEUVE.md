# Test d'installation neuve — 24 décembre 2026

Constat honnête du test de l'étape (b) sur la branche
`chore/nettoyage-sans-risque-beta`, sans réécriture de la documentation
existante. Les corrections de documentation ou de lanceur restent à décider.

## Méthode suivie

- Dossier temporaire vide, clone de la branche :
  `git clone --no-local --branch chore/nettoyage-sans-risque-beta <dépôt> fresh`
- Étapes du README racine (« Démarrage rapide local (dev) ») :
  1. `cp .env.example .env`
  2. génération de `FLASK_SECRET_KEY` dans le shell
  3. `python scripts/ensure_pretgo_token.py .env` → OK, jeton écrit dans `.env`
  4. `docker compose up -d --build`
- Poste de test : Windows, Docker Desktop installé mais **non démarré**
  (`npipe:////./pipe/dockerDesktopLinuxEngine` inaccessible). Le chemin Docker
  recommandé n'a donc pas pu être validé jusqu'au démarrage des conteneurs.

## Résultats constatés

### Chemin Docker / lanceur

- `docker compose up -d --build` avec `FLASK_SECRET_KEY` exporté dans le même
  shell : échec attendu faute de démon Docker
  (`failed to connect to the docker API at
  npipe:////./pipe/dockerDesktopLinuxEngine`). Aucun build ni conteneur n'a été testé.
- `fabsuite-docker.bat start` : code retour 1 et message clair
  « ERREUR: Docker n'est pas démarré ou pas accessible. Lancez Docker Desktop
  puis réessayez. »
- `fabsuite-docker.bat status` : code retour 0 avec les 5 apps « arrêté » même
  quand Docker est inaccessible (simple constat, non bloquant).
- Sans `FLASK_SECRET_KEY` exporté dans le shell, Compose échoue avant Docker :
  `required variable FLASK_SECRET_KEY is missing a value: Definir
  FLASK_SECRET_KEY dans .env`.

### Contournement testé : démarrage direct en Python local

Le README ne documente pas ce chemin ; il a été utilisé uniquement pour
vérifier que les 5 apps démarrent depuis un clone neuf, avec les dépendances
Python déjà présentes sur le poste (Python 3.14, Flask, waitress, requests,
apscheduler, Playwright). Aucun environnement virtuel ni `pip install` frais
n'a été testé.

Variables passées dans l'environnement du shell (pas dans `.env`) :
`FLASK_SECRET_KEY`, `SECRET_KEY`, `ADMIN_PASSWORD`, `PRETGO_API_TOKEN`,
`FABSUITE_SESSION_SECRET`, plus les ports et chemins de données locaux.

| App | Démarrage | HTTP final après redirection | Page finale | Capture |
|---|---|---|---|---|
| FabHome | OK | 200 | `/` — tableau de bord, modale « Nouveautés » fermée | `docs/captures/2026-12-24-installation-neuve/fabhome-accueil.png` |
| Fabtrack | OK | 200 | `/admin/login?next=/setup` (`/` redirige vers la connexion admin puis `/setup`) | `docs/captures/2026-12-24-installation-neuve/fabtrack-accueil.png` |
| PretGo | OK | 200 | `/` — tableau de bord, modale « Nouveautés » fermée | `docs/captures/2026-12-24-installation-neuve/pretgo-accueil.png` |
| FabBoard | OK | 200 | `/` — Dashboard TV | `docs/captures/2026-12-24-installation-neuve/fabboard-accueil.png` |
| FabInventory | OK | 200 | `/admin/login` (`/` redirige vers la connexion admin) | `docs/captures/2026-12-24-installation-neuve/fabinventory-accueil.png` |

Les 5 apps ont créé seules leurs dossiers `data/` et `uploads/` dans le clone
neuf. Aucune erreur applicative dans les logs de démarrage (seulement les
avertissements habituels de serveur de développement/waitress).

## Points de casse et zones floues

1. **`FLASK_SECRET_KEY` non persistée par la procédure README** : le snippet
   l'exporte dans le shell seulement. Un lancement ultérieur par le lanceur ou
   le GUI (qui lit `.env`) sans cette variable échoue sur
   `required variable FLASK_SECRET_KEY is missing a value`. La copie de
   `.env.example` laisse aussi `FLASK_SECRET_KEY=` vide.
2. **Installation recommandée = `main`** : le GUI de l'installation
   recommandée télécharge `run_fabsuite_ssh.ps1` depuis `main`, pas depuis la
   branche testée. Le test d'installation neuve de `beta` ne peut donc pas
   suivre cette voie sans changer de canal.
3. **Chemin Docker non validé jusqu'au bout** : Docker Desktop n'était pas
   démarré sur le poste ; le build Compose, les volumes, les healthchecks et
   l'enregistrement des apps dans FabHome restent à vérifier sur un poste avec
   Docker actif.
4. **Démarrage direct Python non documenté** : hors Docker/Compose, aucune
   marche à suivre README. Il faut fournir à la main `PORT`/`FABHOME_APP_PORT`,
   `DB_PATH` et `UPLOAD_FOLDER` pour FabInventory (sinon elle vise `/data`, le
   volume Docker), `SECRET_KEY`, `ADMIN_PASSWORD`, `FABBOARD_PORT` et le jeton
   `PRETGO_API_TOKEN`. Fabtrack et PretGo gardent leurs ports internes fixes
   5555 et 5000 ; les variables `*_PORT` de `.env` ne servent qu'à Compose.
5. **Premier écran** : FabHome et PretGo affichent dès la première visite la
   modale « Nouveautés de la mise à jour » par-dessus la page d'accueil ; elle
   a été fermée pour les captures. Point d'ergonomie préexistant, non modifié.
6. **Données de départ FabHome** : une base vide crée un profil « Steven »
   avec les raccourcis Loritz (Mon Bureau Numérique, GitHub FabLab, FabDesk,
   pc21.fr, Messagerie académique). Aucune base n'est suivie dans Git ; ce
   sont les valeurs par défaut de l'application. Non touché ici (pas de
   neutralisation des données Loritz dans cette mission).
7. **Redirections de premier démarrage** : `/` de Fabtrack renvoie vers
   `/admin/login?next=/setup` et `/` de FabInventory vers `/admin/login`.
   Comportement attendu, mais un contrôle strict « `/` = 200 » échoue sur ces
   deux apps sans suivre la redirection.
8. **Mots de passe initiaux** : Fabtrack et FabInventory rappellent `admin` /
   `1234` à la première connexion (changement imposé). Comportement existant,
   non modifié.

## Limite du test

Ce test prouve qu'un clone neuf de la branche démarre les 5 applications en
Python local et sert leurs pages principales. Il **ne prouve pas** le chemin
Docker/Compose ni le GUI d'installation recommandée, faute de démon Docker
local.
