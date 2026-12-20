# Keycloak du lanceur FabLab Suite

Le centre de contrôle installe et entretient son propre Keycloak. Aucune des
cinq applications n'est encadrée dans cette étape : le mode local et le compte
de secours restent inchangés.

## Règle anti-conflit

- Keycloak gère **seulement** les comptes et les mots de passe des utilisateurs
  des applications. Il ne définit aucun droit.
- FabHome garde les profils à cases à cocher.
- L'Annuaire garde les personnes extérieures aux applications.

## Architecture

```text
Centre de contrôle (GUI du lanceur, mode avancé)
        │  keycloak_state / keycloak_action (Eel)
        ▼
fabsuite_ssh_gui.py ──► helper SSH : fabsuite-ubuntu.sh keycloak-<action>
        │  envoie fabsuite_keycloak.py + keycloak/docker-compose.keycloak.yml
        │                       │
        │                       ▼
        │               fabsuite_keycloak.py
        │                       │ docker compose -f keycloak/docker-compose.keycloak.yml
        │                       ▼
        │        réseau fabsuite (10.83.0.0/24)
        │        ┌───────────────────────┐   ┌───────────────────────┐
        │        │ keycloak-db           │   │ keycloak              │
        │        │ postgres:16-alpine    │◄──│ quay.io/keycloak:26   │
        │        │ volume keycloak_db    │   │ volume keycloak_data  │
        │        └───────────────────────┘   └──────────┬────────────┘
        │                                               │ realm fabsuite
        │                                               │ 5 clients + secrets
        │                                               │ compte admin partagé
        │                                               │ compte console kcadmin
        ▼                                               ▼
Keycloak existant (bascule externe : URL, realm, client, secret)
```

Les volumes nommés `keycloak_db` et `keycloak_data` survivent aux mises à jour,
aux réinstallations et aux recréations de conteneurs. Le realm et les comptes
vivent dans PostgreSQL.

## Compose propre à Keycloak

Keycloak et sa base ne dépendent plus du `docker-compose.yml` de la suite.
Le fichier `keycloak/docker-compose.keycloak.yml` est livré dans le dépôt et
dans le cache du lanceur (schéma 62). Le GUI l'envoie sur le serveur avec
`fabsuite_keycloak.py`, dans le dossier du helper, et le helper préfère le
module envoyé par le GUI.

Le module utilise toujours le fichier
`<dossier Keycloak>/docker-compose.keycloak.yml` (par exemple
`~/fablab-suite/keycloak/docker-compose.keycloak.yml`). Avant chaque commande
Docker, il vérifie que ce fichier déclare bien les services `keycloak` et
`keycloak-db`. S'il manque ou s'il est incomplet, il le repose lui-même, à
partir de la copie livrée ou du contenu intégré au module, et le message du GUI
le signale. Une erreur Docker « no such service » est traduite en phrase claire
au lieu d'être affichée brute.

Compatibilité avec une installation bêta existante :

- projet Compose distinct `fabsuite-keycloak`, sans jamais utiliser
  `--remove-orphans` : les conteneurs des cinq applications ne sont jamais
  visés ;
- réseau Docker `fabsuite` (déclaré externe ; créé par le module s'il manque,
  y compris pour les actions arrêt, sauvegarde, restauration ou mise à jour) ;
- volumes explicites `keycloak_db` et `keycloak_data` par défaut
  (`${KEYCLOAK_DB_VOLUME:-keycloak_db}` et
  `${KEYCLOAK_DATA_VOLUME:-keycloak_data}`) ;
- conteneurs `fabsuite-keycloak-db` et `fabsuite-keycloak` ;
- si des conteneurs Keycloak d'un autre projet compose existent déjà, le
  module lit les volumes réellement montés (souvent préfixés par l'ancien
  projet, par exemple `fablab-suite-beta_keycloak_db`), inscrit ces noms dans
  `keycloak/.env` (`KEYCLOAK_DB_VOLUME`, `KEYCLOAK_DATA_VOLUME`), retire les
  anciens conteneurs sans toucher aux volumes, puis recrée les mêmes
  conteneurs sur ces volumes. Les données et les comptes existants sont
  conservés. La reprise est faite au démarrage, à la réparation, à la mise à
  jour, à la restauration, à la sauvegarde et à l'arrêt. L'export de
  sauvegarde de la suite transmet le même fichier d'environnement que les
  autres commandes, et le module fusionne `--env-file`, `keycloak/.env` et le
  `.env` de l'installation : un `keycloak/.env` partiel (noms de volumes
  repris) n'efface pas les secrets.

Ainsi la carte « Connexion (Keycloak) » fonctionne sur un serveur stable dont
le compose ne contient pas encore Keycloak, comme sur un serveur bêta qui les
contient déjà.

## Console locale et hostname public

La console Keycloak ne dépend pas du DNS public :

- le compose ne fixe plus de `KC_HOSTNAME` global. Avec `start-dev
  --hostname-strict=false`, Keycloak utilise l'adresse par laquelle le
  navigateur arrive (IP LAN ou nom local). La carte affiche
  `http://<hôte>:<port>` et ce lien s'ouvre sans DNS ni reverse proxy ;
- quand `FABSUITE_DOMAINE` est réglé, `fabsuite_keycloak.py` écrit
  `KEYCLOAK_HOSTNAME=https://keycloak.<domaine>` dans l'environnement et pose
  `attributes.frontendUrl=https://keycloak.<domaine>` sur le realm `fabsuite`.
  L'émetteur OIDC (`https://keycloak.<domaine>/realms/fabsuite`) et les URL
  OIDC de ce realm restent publics, et les URL de retour HTTPS
  `https://<app>.<domaine>/oidc/callback` restent enregistrées. La console et
  la connexion admin du realm `master` restent, elles, sur l'adresse locale ;
- sans domaine, aucun `frontendUrl` n'est posé : les URL OIDC suivent
  l'adresse locale utilisée par les applications ;
- l'état signale `config_a_reappliquer` si le compose contient encore
  l'ancien `KC_HOSTNAME` global (marqué obsolète) ou si le conteneur Keycloak
  tourne encore avec un `KC_HOSTNAME` non vide ;
- le bouton « Réparer » repose le compose, recrée le conteneur Keycloak avec
  `docker compose up -d`, réécrit l'environnement et ré-applique `frontendUrl`,
  les clients et les URL de retour. Les mots de passe ne changent pas.

Le cas « domaine réglé » est expliqué dans la carte : la console s'ouvre en
local, l'émetteur OIDC et les URL de retour HTTPS sont conservés. Si la
configuration date de l'ancien compose, la carte demande de cliquer sur
« Réparer ».

## Comptes : console d'administration et compte partagé

La carte sépare clairement les deux comptes :

- **Console d'administration Keycloak : `kcadmin`**. Ce compte vit dans le
  realm `master` et ouvre la console à l'adresse affichée par la carte
  (`http://<hôte>:<port>`). Son mot de passe est conservé dans
  `keycloak/config.json` (droits 0600), jamais journalisé. La carte propose
  « Afficher le mot de passe de la console » et « Copier » : le GUI lit le
  fichier sur le serveur à la demande, sans terminal. Le bouton
  « Réinitialiser le mot de passe de la console » génère un nouveau mot de
  passe, le pose sur le compte `kcadmin` du realm `master` via l'API Admin
  (`/admin/realms/master/users/<id>/reset-password`), met à jour
  `config.json` et l'environnement, puis l'affiche une seule fois. Le realm
  `fabsuite`, les cinq clients, leurs secrets et le compte partagé `admin`
  ne changent pas.
- **Compte partagé des applications : `admin`**. Ce compte vit dans le realm
  `fabsuite`. Son mot de passe n'est jamais écrit sur le disque : il est
  rendu une seule fois par « Installer » ou par « Changer le mot de passe
  partagé (admin) ». Il ne se connecte pas à la console d'administration.

Aucune lecture de `config.json` au terminal n'est nécessaire : tout se fait
par les boutons de la carte.

## Ce que fait la carte « Connexion (Keycloak) »

| Commande GUI | Effet |
| --- | --- |
| Rafraîchir | Lit l'état : arrêté, en démarrage, prêt ou erreur |
| Installer | Démarre Keycloak et PostgreSQL, crée le realm `fabsuite`, les cinq clients et le compte `admin`, puis affiche **une seule fois** son mot de passe |
| Réinstaller | Recrée les conteneurs sans supprimer les volumes ni les secrets |
| Démarrer / Arrêter | Démarre ou arrête les deux conteneurs |
| Réparer | Réapplique la configuration de la console locale (sans DNS public) et le `frontendUrl` du realm, puis vérifie le realm, les cinq clients, les URL de retour et les secrets, sans changer les mots de passe |
| Changer le mot de passe partagé (admin) | Génère un nouveau mot de passe pour `admin` (applications), affiché une seule fois ; la console reste sur `kcadmin` |
| Afficher / Copier le mot de passe de la console | Lit le mot de passe de `kcadmin` dans `config.json` sur le serveur et l'affiche ou le copie, sans journaliser |
| Réinitialiser le mot de passe de la console | Change le mot de passe de `kcadmin` (realm `master`) via l'API Admin, l'affiche une seule fois, sans toucher au realm `fabsuite`, aux clients ni au compte partagé |
| Sauvegarder | Exporte la base PostgreSQL (`base.sql`) et le realm (`realm-export.json`) dans la sauvegarde de la suite |
| Restaurer | Rejoue la base puis le realm depuis la sauvegarde de la suite |
| Mettre à jour | Télécharge la version d'image demandée et redémarre en gardant les volumes |
| Journal récent | Affiche les dernières lignes du conteneur Keycloak |
| Basculer | Enregistre un Keycloak existant (URL, realm, client, secret envoyé par stdin, jamais journalisé) |

## Realm et clients

- Realm : `fabsuite`.
- Un client confidentiel par application : `fabhome`, `fabtrack`, `pretgo`,
  `fabboard`, `fabinventory`. Secrets générés et conservés dans
  `keycloak/config.json` (droits 0600), jamais réaffichés.
- URL de retour locales en HTTP sur les ports actuels
  (`http://localhost:<port>/oidc/callback` et `http://127.0.0.1:<port>/oidc/callback`),
  plus `https://<app>.<domaine>/oidc/callback` quand `FABSUITE_DOMAINE` est réglé.
- Compte partagé des applications : `admin` dans le realm `fabsuite`. Son mot
  de passe n'est jamais écrit sur le disque ; il ne sert pas à la console.
- Compte de la console d'administration : `kcadmin` dans le realm `master`,
  mot de passe conservé dans `keycloak/config.json` (0600), consultable et
  réinitialisable depuis la carte Keycloak du GUI.

## Commandes de secours (terminal)

```bash
./fabsuite-ubuntu.sh keycloak-status
./fabsuite-ubuntu.sh keycloak-install
./fabsuite-ubuntu.sh keycloak-start
./fabsuite-ubuntu.sh keycloak-stop
./fabsuite-ubuntu.sh keycloak-repair
./fabsuite-ubuntu.sh keycloak-reset-password
./fabsuite-ubuntu.sh keycloak-console-password
./fabsuite-ubuntu.sh keycloak-console-reset-password
./fabsuite-ubuntu.sh keycloak-backup
./fabsuite-ubuntu.sh keycloak-restore
./fabsuite-ubuntu.sh keycloak-update --version 26.0
./fabsuite-ubuntu.sh keycloak-logs
printf '%s\n' "$SECRET" | ./fabsuite-ubuntu.sh keycloak-external \
  --url https://keycloak.exemple.org --realm fabsuite \
  --client-id fabhome --secret-stdin
```

Codes de sortie : `0` succès, `2` Docker ou arguments ou configuration
impossible (par exemple Docker indisponible), `1` échec de l'opération.

## Sauvegarde et restauration

Avant chaque snapshot de la suite, le helper exporte la base PostgreSQL
(`pg_dump`) et le realm (`partial-export`) dans `keycloak/backup/`, puis ajoute
la source `FabSuite/keycloak` au snapshot. Une restauration extrait cette source
et rejoue la base dans PostgreSQL puis vérifie le realm et les clients.

## Ce qui reste à vérifier sur une vraie machine Docker

Les tests racine simulent le moteur Docker, l'API REST Keycloak et la sonde
HTTP. Aucun test n'a tourné contre un vrai conteneur Keycloak ni contre un vrai
PostgreSQL : l'installation réelle, la console Keycloak, le mot de passe affiché
une seule fois, les URL de retour, le `frontendUrl` du realm, le compose propre
sur une vraie cible stable et la restauration réelle demandent une machine
Docker. Sur `servlefchr`, la configuration réelle a été lue en lecture seule :
`FABSUITE_DOMAINE=mawheart.fr` et `KEYCLOAK_HOSTNAME=https://keycloak.mawheart.fr`
et `http://127.0.0.1:8080/` répondait par une redirection vers
`https://keycloak.mawheart.fr/admin/` avant la réparation. Après réparation et
démarrage, la connexion au realm `master` a été vérifiée en lecture seule avec
le compte `kcadmin` et `console_admin.password` de `config.json` (jeton obtenu),
tandis que `admin` est refusé sur `master` (compte du realm `fabsuite`). La
réinitialisation du mot de passe de la console via l'API Admin n'a pas été
exécutée contre un vrai Keycloak : elle est couverte par les tests simulés.
