# Récupération du compte administrateur

Ce document décrit la procédure locale de récupération du compte `admin` des
cinq applications FabLab Suite. Elle ne passe par aucune route HTTP : il faut
un accès shell à l'installation.

## Quand l'utiliser

- Le mot de passe du compte de secours local est perdu ou le compte est verrouillé.
- Une session administrateur doit être révoquée immédiatement.
- Le compte de secours local doit être créé ou réglé après une installation
  (il n'est plus seedé avec `1234`).

Pour la connexion normale, le compte est désormais celui de Keycloak (realm
`fabsuite`) : un mot de passe oublié se règle dans Keycloak, ou avec le bouton
« Changer le mot de passe partagé (admin) » du lanceur. Le CLI ci-dessous ne
sert pas à créer un compte Keycloak, à changer de rôle ni à remplacer une
politique de mots de passe. Le drapeau « mot de passe par défaut » n'existe plus.

## Fichiers concernés

| Application | Fichier | Version de session |
|---|---|---|
| FabHome | `FabHome/data/admin_auth.json` | `session_version` |
| Fabtrack | `Fabtrack/data/admin_auth.json` | `session_version` |
| PretGo | `PretGo/data/admin_auth.json` | `session_version` |
| FabBoard | `FabBoard/data/admin_auth.json` | `session_version` |
| FabInventory | `FabInventory/FabInventory/fabinventory.db` | `app_meta.auth_epoch` |

FabInventory utilise SQLite (`admin_users`, `app_meta`, `audit_log`). En
déploiement Docker, sa base se trouve par défaut dans `/data/fabinventory.db` ;
la variable `FABINVENTORY_DB_PATH` permet de pointer le CLI vers un autre
fichier. Les quatre autres applications stockent leur état dans le volume
`data/` monté par `docker compose`.

## Commandes

Depuis la racine du dépôt (ou de l'installation) :

```bash
# État des cinq comptes, sans divulgation de hash ni de mot de passe
python3 suite_admin.py auth status

# Cibler une application
python3 suite_admin.py auth status --app fabtrack

# Réinitialiser un compte avec un mot de passe généré, affiché une seule fois
python3 suite_admin.py auth reset --app fabhome --generate --yes

# Fournir le mot de passe par l'entrée standard (jamais en argument)
printf '%s\n' "$NOUVEAU_MOT_DE_PASSE" | \
  python3 suite_admin.py auth reset --app fabinventory --password-stdin --yes

# Les cinq applications, avec confirmation explicite
python3 suite_admin.py auth reset --app all --generate --yes

# Simuler sans écrire (aucune confirmation nécessaire)
python3 suite_admin.py auth reset --app pretgo --generate --dry-run
```

`--yes` (ou son alias `--confirm`) est obligatoire pour toute écriture, y
compris sur une seule application. Sans lui, le CLI s'arrête avant toute
sauvegarde ou modification.

### PretGo : commande de secours intégrée

Sur un serveur Ubuntu accessible depuis le GUI SSH, la carte **Maintenance
serveur — compte admin PretGo** exécute cette même commande sans dupliquer sa
logique. Elle exige la saisie exacte de `PretGo`, permet de saisir un mot de
passe (transmis par `--password-stdin`) ou d'en générer un, et n'affiche le
temporaire qu'une seule fois. Le résultat donne la version et la sauvegarde
créée ; l'absence de l'application ou de `admin_auth.json` est refusée avec le
rappel de restaurer une sauvegarde. Les sessions admin existantes sont
révoquées.

Si le GUI est inaccessible, la commande reste disponible en SSH sur le serveur,
sans passer par Docker :

```bash
cd ~/fablab-suite
./fabsuite-ubuntu.sh reset-password --confirm
./fabsuite-ubuntu.sh reset-password --confirm --generate
```

Elle demande le mot de passe sans écho, ou génère un temporaire affiché une
seule fois. Elle résout le dossier de données PretGo depuis `PRETGO_DATA_PATH`
(par défaut `PretGo/docker-data/data`) et appelle `suite_admin.py` avec
`--data-dir`. Elle refuse de continuer si `admin_auth.json` est absent.

En local, dans le monorepo :

```bash
python3 suite_admin.py auth reset --app pretgo \
  --data-dir PretGo/data --yes --generate
```

Pour un volume Docker vu depuis la racine, utilisez
`--data-dir PretGo/docker-data/data`. Cette voie ne touche que
`admin_auth.json`, `audit.log` et la sauvegarde du compte : aucune table métier
n'est modifiée.

`--root` désigne le dossier qui contient les applications :

```bash
python3 suite_admin.py auth status --root /srv/fablab-suite
```

Par défaut, `--root` est le dossier du script.

## Options de `auth reset`

| Option | Effet |
|---|---|
| `--app <nom>` | `fabhome`, `fabtrack`, `pretgo`, `fabboard`, `fabinventory` ou `all` (obligatoire). |
| `--generate` | Génère un mot de passe aléatoire et l'affiche une fois. |
| `--password-stdin` | Lit le mot de passe sur l'entrée standard, sans écho. |
| `--dry-run` | Affiche l'action et la version cible sans écrire ni sauvegarder. |
| `--yes`, `--confirm` | Confirme toute réinitialisation (obligatoire hors `--dry-run`). |
| `--data-dir <dossier>` | Dossier de données d'une application JSON, par exemple `PretGo/docker-data/data`. Incompatible avec `--app all` et FabInventory. |
| `--force-change` | Impose le changement à la prochaine connexion (défaut). |
| `--no-force-change` | Ne l'impose pas ; exige aussi `--i-know`. |
| `--wait <secondes>` | Attente d'un éventuel verrou SQLite pour FabInventory. |
| `--json` | Sortie machine ; `--generate` exige alors `--show-password`. |
| `--show-password` | Avec `--json`, inclut le mot de passe généré. |

Un seul des modes `--generate` et `--password-stdin` doit être fourni. Le CLI
refuse un mot de passe vide, un fichier JSON illisible et une base FabInventory
sans schéma `admin_users` / `app_meta`.

## Garanties

- **Sauvegarde avant écriture** : l'ancien fichier est copié en
  `admin_auth.json.bak-AAAAMMJJ-HHMMSS` (ou
  `fabinventory.db.bak-AAAAMMJJ-HHMMSS`) avec des droits `0600` sur POSIX.
- **Écriture atomique** : le JSON est écrit dans un fichier temporaire du même
  dossier, synchronisé puis renommé ; les droits finaux sont `0600`.
- **Pas de secret en argument** : le mot de passe ne figure ni dans la ligne de
  commande, ni dans le journal, ni dans la sortie `--json` sans
  `--show-password`.
- **Version de session incrémentée** : `session_version` passe de `N` à `N+1`
  (ou `auth_epoch` pour FabInventory). Toutes les sessions déjà ouvertes sont
  détruites à leur prochain appel, y compris celles d'autres navigateurs.
- **Journalisation** : un événement `auth_reset_cli` est ajouté avec l'acteur
  `cli`, l'adresse `local`, le drapeau de changement et la nouvelle version.
  Les quatre applications JSON écrivent dans `data/audit.log` ; FabInventory
  écrit dans sa table `audit_log`.
- **Changement forcé** : par défaut, la page de mot de passe est imposée à la
  prochaine connexion. `1234` n'est jamais rétabli ni accepté par le CLI comme
  mot de passe local ; c'est seulement le mot de passe de départ temporaire du
  compte partagé Keycloak lorsque aucun mot de passe n'est fourni.

Le CLI n'écrit pas de route HTTP et ne contacte aucun service. Il doit être
exécuté avec les droits du compte qui possède les fichiers de données.

## Compte SSH sans sudo : le passage par Docker

Sur un serveur où les conteneurs écrivent en root, les fichiers de données
appartiennent à root et un compte SSH sans sudo ne peut pas les modifier.
`./fabsuite-ubuntu.sh reset-suite-admin --confirm --generate` teste alors les
cibles exactes, puis relance le même `suite_admin.py` dans un conteneur
jetable, avec l'uid 0 :

```bash
docker run --rm -u 0 --network none -w / \
  -v /home/steven/fablab-suite/FabHome/data:/home/steven/fablab-suite/FabHome/data \
  -v /home/steven/fablab-suite/suite_admin.py:/opt/fabsuite/suite_admin.py:ro \
  --entrypoint python3 <image-d-une-application> /opt/fabsuite/suite_admin.py \
  auth reset --app all --data-dirs ... --generate --show-password --json --yes
```

L'image est celle d'une application déjà construite, retrouvée par
`docker inspect` puis par nom ; `FABSUITE_ADMIN_IMAGE` la force si besoin.
Aucune image n'est téléchargée. Le module vient de l'hôte, en lecture seule.
Chaque fichier écrit revient ensuite à son propriétaire d'origine, sinon
l'application (utilisateur `app`) ne pourrait plus le lire.

Si docker est absent, refusé au compte ou sans image de la suite, le helper
s'arrête avant toute écriture et nomme le dossier, le propriétaire et l'action
(`sudo chown -R` par un administrateur, ajout au groupe docker, ou
`install`/`update` pour construire les images).

## Voie par email (PretGo)

PretGo ajoute un lien **Mot de passe oublié** sur la page de connexion lorsque
l'hôte SMTP, l'expéditeur et l'adresse de référence sont renseignés dans
**Admin → Réglages → Email**. Le lien est envoyé uniquement à cette adresse de
référence ; aucun email n'est demandé dans le formulaire, ce qui évite de
révéler si le compte existe.

- Jeton aléatoire de 32 octets, stocké seulement sous forme d'empreinte
  SHA-256 dans `password_reset_tokens` ; jamais en clair dans la base.
- Durée de vie de 15 minutes, usage unique, lié au compte `admin`. Un nouveau
  lien invalide l'ancien.
- Message neutre dans tous les cas ; 3 demandes par 15 minutes et 5 tentatives
  par jeton et par IP.
- Après succès, le mot de passe est remplacé, `session_version` est incrémentée
  et toutes les sessions admin sont révoquées. Le jeton est consommé avant
  l'écriture du compte pour ne jamais pouvoir être rejoué.
- Si le SMTP est absent, incomplet ou en panne, aucun message n'est envoyé et
  la page propose la commande `./fabsuite-ubuntu.sh reset-password --confirm`.

Un jeton expiré, déjà utilisé ou inconnu affiche le même message générique et
ne modifie aucun fichier.

## Après un reset

1. Se connecter avec `admin` et le mot de passe affiché.
2. Changer immédiatement le mot de passe si `--no-force-change` a été utilisé.
3. Vérifier `auth status` : `CHANGEMENT` doit valoir `oui` tant que le mot de
   passe par défaut n'a pas été remplacé.
4. Vérifier que les autres navigateurs sont renvoyés à `/admin/login`.

## Restaurer une sauvegarde

Arrêter l'application concernée, puis remplacer le fichier courant par la
sauvegarde `*.bak-*` en conservant ses droits, et redémarrer. Pour FabInventory,
arrêter l'application avant de remplacer la base et supprimer les éventuels
fichiers `-wal` / `-shm` associés. La version de session de la sauvegarde
antérieure ne correspondra plus aux cookies courants : les sessions seront
révoquées, ce qui est attendu.

## Limites connues

- Un accès shell au volume de données reste nécessaire ; le CLI n'est pas
  exposé par HTTP.
- Le compte `admin` est partagé : le journal distingue `cli` et les actions
  nominatives, mais pas plusieurs administrateurs.
- Un fichier JSON corrompu n'est pas réparé automatiquement ; le CLI s'arrête
  et demande une restauration manuelle.
- FabInventory doit être arrêté ou son verrou attendu (`--wait`) pendant un
  reset SQLite.
