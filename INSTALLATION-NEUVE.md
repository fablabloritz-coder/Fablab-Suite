# Test d'installation neuve — 24 décembre 2026

Constat honnête du test sur la branche `beta` (commit `d25e03a`), avec Docker
Desktop actif. Les corrections sans risque sont appliquées dans la PR
`chore/installation-neuve-docker-beta` ; les points douteux sont laissés à
trancher plus bas.

## Méthode suivie

### Test Docker / Compose (Docker Desktop actif)

- Poste Windows, Docker Desktop 29.10.1 actif.
- Dossier temporaire vide, clone de `beta` :
  `git clone --no-local --branch beta <dépôt> fresh`
- Étapes du README racine (« Démarrage rapide local (dev) ») :
  1. `cp .env.example .env`
  2. génération de `FLASK_SECRET_KEY` et export dans le shell
  3. `python scripts/ensure_pretgo_token.py .env` (voir plus bas : `python3`
     échoue sur ce poste Windows)
  4. `docker compose up -d --build`

Résultat avant correction : les six conteneurs (`fabhome`, `fabtrack`,
`pretgo`, `fabboard`, `fabinventory` et `fabsuite-admin-agent`) démarrent et
deviennent `healthy` ; les cinq applications répondent. Le build complet des
images a fonctionné avec Docker actif.

| App | `/` sans suivre la redirection | Page finale après redirection | Capture |
|---|---|---|---|
| FabHome | 200 | `/` — tableau de bord, modale « Nouveautés » au premier écran puis fermée | `docs/captures/2026-12-24-installation-neuve-docker/fabhome-accueil.png` et `fabhome-premier-ecran.png` |
| Fabtrack | 302 → `/setup` | `/admin/login?next=/setup` (200), écran de connexion Keycloak ou badge « Keycloak non configuré » | `docs/captures/2026-12-24-installation-neuve-docker/fabtrack-accueil.png` |
| PretGo | 200 | `/` — tableau de bord, modale « Nouveautés » au premier écran puis fermée | `docs/captures/2026-12-24-installation-neuve-docker/pretgo-accueil.png` et `pretgo-premier-ecran.png` |
| FabBoard | 200 | `/` — Dashboard TV avec ses widgets | `docs/captures/2026-12-24-installation-neuve-docker/fabboard-accueil.png` |
| FabInventory | 302 → `/admin/login` | `/admin/login` (200) | `docs/captures/2026-12-24-installation-neuve-docker/fabinventory-accueil.png` |

Captures prises avec Playwright (Chromium, 1440×900, `fr-FR`) depuis le dossier
neuf après démarrage Compose. Elles se trouvent dans
`docs/captures/2026-12-24-installation-neuve-docker/`.

### Connexions après la décision du 24 décembre 2026

La décision de Steven du 24 décembre 2026 remplace le démarrage `admin` / `1234`
décrit dans les captures historiques ci-dessus : **toute la suite passe par
Keycloak, même à la première connexion**.

- **Keycloak configuré et joignable** : `/admin/login` n'affiche que le bouton
  « Se connecter avec FabDesk (Keycloak) ». Le formulaire local n'est pas
  proposé ; un lien discret « Keycloak indisponible ? » permet de l'ouvrir. Le
  compte partagé `admin` du realm `fabsuite` démarre avec `1234` et l'action
  exigée « Mettre à jour le mot de passe » ; si `ADMIN_PASSWORD` ou le champ du
  lanceur est renseigné, ce mot de passe sert sans changement imposé, sauf s'il
  vaut `1234` (temporaire, changement imposé).
- **Keycloak injoignable** : le formulaire local revient automatiquement avec
  le bandeau et le badge « Mode secours ».
- **Keycloak non configuré** : badge « Keycloak non configuré », explication et
  formulaire local si le compte de secours est réglé dans le lanceur ou avec
  `suite_admin.py`. Le compte local n'est plus créé avec `1234` ; une base
  existante garde son empreinte et un ancien compte encore sur `1234` doit
  changer son mot de passe à la connexion locale.
- **Keycloak** : non démarré et non testé dans le dossier neuf ; le compose
  racine ne le lance que par le profil `keycloak`. La console reste accessible
  avec `kcadmin`, dont le lanceur affiche et réinitialise le mot de passe.

### Ce qui a coincé avant correction

1. **`FLASK_SECRET_KEY` absente de `.env`** : la procédure README l'exportait
   seulement dans le shell. `docker compose up -d --build` passait dans ce shell,
   mais les commandes suivantes dans un autre terminal (`docker compose ps`,
   `logs`, `down`) échouaient sur :
   `required variable FLASK_SECRET_KEY is missing a value: Definir FLASK_SECRET_KEY dans .env`.
   Un lanceur ou le GUI local, qui lisent `.env`, aurait échoué de la même
   façon. `FLASK_SECRET_KEY=` restait vide dans `.env`.
2. **`python3` absent sous Windows** : la commande du README appelait l'alias
   Microsoft Store (`Python est introuvable`). `python` et `py -3` fonctionnent.
3. **Installation recommandée = `main`** : la commande PowerShell du README
   télécharge `run_fabsuite_ssh.ps1` depuis `main` ; le canal `beta` n'était
   pas expliqué dans cette section.
4. **Démarrage direct en Python non documenté** : variables `DB_PATH`,
   `UPLOAD_FOLDER`, `SECRET_KEY`, ports et adresses locales à deviner.
5. **Redirections de premier démarrage** : `/` de Fabtrack et FabInventory
   renvoie 302 vers la connexion ; un contrôle strict « `/` = 200 » échoue
   sur ces deux apps sans suivre la redirection. Comportement attendu.
6. **Avertissement Docker Compose `logs`** : sans la clé dans `.env`, même
   consulter les journaux ou l'état échoue, car Compose interprète tout le
   fichier avant de cibler un service.

## Corrections appliquées

- **Clé persistée dans `.env`** : nouveau script
  `scripts/ensure_secret_key.py` (crée `FLASK_SECRET_KEY`, 64 caractères
  hexadécimaux, dans `.env` si absent ou vide, conserve une valeur existante,
  ne l'affiche jamais). Le README l'appelle dans le démarrage rapide à la place
  de l'export shell ; `.env.example` le cite en commentaire. Le GUI local
  l'exécute aussi avant `docker compose` (`deploy_core/workflows.py`, étape
  `local-secret-key`). Tests : `tests/test_secret_key.py` et
  `tests/test_pretgo_token.py` mis à jour.
- **Choix du canal documenté** : section « Choisir le canal : stable (`main`)
  ou bêta (`beta`) » dans le README ; commande bêta
  `.../beta/run_fabsuite_ssh.ps1` avec `-Branch beta` (et `-Update`), sans
  modifier la commande stable ni la branche `main`. `docs/CANAL_BETA.md`
  rappelle la commande du GUI bêta.
- **Démarrage direct en Python documenté** : nouvelle section README avec le
  venv et les dépendances, le tableau des cinq apps, `PORT`/`FABHOME_APP_PORT`
  et `FABBOARD_PORT`, `DB_PATH` et `UPLOAD_FOLDER` (FabInventory seulement),
  `SECRET_KEY` (FabInventory lit cette variable, pas `FLASK_SECRET_KEY`),
  les ports fixes 5555 et 5000 de Fabtrack et PretGo, les dossiers `data/`
  locaux et les URL locales `FABHOME_URL`, `FABTRACK_URL`, `PRETGO_URL`.
- **Nettoyage Fabtrack** : suppression des aides internes inutilisées
  `_choix_locaux` et `_choix_locaux_referents` dans
  `Fabtrack/annuaire_personnes.py`, ainsi que leurs deux aides devenues sans
  appelant (`_choix_local_referent`, `_type_annuaire_depuis_categorie`).

### Nouveau test après correction

Nouveau dossier temporaire vide, clone de `beta` avec les fichiers corrigés,
puis les nouvelles commandes du README :

```bash
cp .env.example .env
python scripts/ensure_secret_key.py .env
python scripts/ensure_pretgo_token.py .env
docker compose up -d --build
```

Résultat :

- `.env` contient `FLASK_SECRET_KEY` (64 caractères) et `PRETGO_API_TOKEN`
  (64 caractères). Une seconde exécution des deux scripts affiche « déjà
  configuré, conservé ».
- `docker compose up -d --build` fonctionne **sans variable exportée dans le
  shell** ; les six conteneurs sont `healthy`.
- `docker compose ps` et `docker compose logs fabboard` fonctionnent aussi
  sans export dans un nouveau terminal.
- Les cinq applications répondent comme dans le tableau ci-dessus
  (FabHome 200, Fabtrack 302 → connexion puis 200, PretGo 200, FabBoard 200,
  FabInventory 302 → connexion puis 200).
- Les captures Playwright n'ont pas été refaites après correction : seuls la
  documentation, le script `.env` et le nettoyage Fabtrack ont changé, pas
  l'interface des applications.

## Ancien test en Python direct (sans Docker)

Le test précédent, sur la branche `chore/nettoyage-sans-risque-beta`, avait
vérifié le démarrage des cinq apps en Python direct avec les dépendances déjà
présentes sur le poste et des variables passées dans le shell. Captures :
`docs/captures/2026-12-24-installation-neuve/`. Ce chemin est maintenant
documenté dans le README ; aucun environnement virtuel ni `pip install` frais
n'a encore été testé.

## Points douteux laissés à trancher

Ces points ont été observés pendant le test mais ne sont pas modifiés ici :

1. **Modale « Nouveautés » au premier écran** : FabHome et PretGo l'affichent
   par-dessus le tableau de bord dès la première visite (captures
   `*-premier-ecran.png`). Proposition : ne l'afficher qu'après un changement
   de version ou la remplacer par une bannière discrète fermable. Décision
   d'ergonomie à prendre avant de changer le comportement commun.
2. **Profil et raccourcis Loritz par défaut dans FabHome** : une base vide
   affiche « Bonjour Steven » et les raccourcis Mon Bureau Numérique, GitHub
   FabLab, FabDesk, pc21.fr, Messagerie académique. Proposition : accueil
   neutre avec choix des raccourcis au premier lancement, ou valeurs par défaut
   configurables. Aucune donnée Loritz n'a été retirée dans cette mission.
3. **Première connexion FabInventory** : elle arrive sur `/admin/settings`
   avec un bandeau, au lieu de l'écran forcé `/admin/password` des quatre
   autres apps. Proposition : aligner FabInventory sur l'écran dédié si le
   changement forcé doit être strictement identique partout.

## Limites du test

- Test réel effectué : clone neuf + Docker Compose local sur Windows, avec le
  compte admin local. Le GUI PowerShell/SSH et Keycloak n'ont pas été lancés.
- Les temps de build, la première installation Windows avec téléchargement des
  images et le fonctionnement hors ligne n'ont pas été mesurés finement.
- La stable (`main`) n'a pas été touchée ; aucun redéploiement de la bêta
  serveur n'a été fait, car le code des applications n'a pas changé.
- Les dossiers temporaires de test ont été supprimés après les vérifications.
