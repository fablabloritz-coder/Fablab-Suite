# Keycloak du lanceur FabLab Suite

Le centre de contrôle installe et entretient son propre Keycloak. **FabHome est
la première application branchée** (1.51.0) ; les quatre autres applications ne
sont pas touchées dans cette étape et gardent leur mode local.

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
        │  app-env : émetteur OIDC -> config.json, frontendUrl, URL de retour, env FabHome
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
- quand un émetteur a été réglé depuis la carte (« Brancher FabHome »),
  `config.json` garde sa base (`issuer`, par exemple
  `http://192.168.1.65:8080` ou `https://keycloak.<domaine>`) et
  `fabsuite_keycloak.py` pose `attributes.frontendUrl` sur cette base, même si
  `FABSUITE_DOMAINE` est réglé. C'est ce qui permet l'essai réel en local
  (`http://192.168.1.65:8080/realms/fabsuite`) malgré un domaine public déjà
  configuré : la découverte `/.well-known/openid-configuration` renvoie alors
  les points de terminaison locaux, et les redirections restent sur l'hôte
  utilisé par le navigateur ;
- si aucun émetteur n'est réglé et que `FABSUITE_DOMAINE` est réglé,
  `fabsuite_keycloak.py` écrit `KEYCLOAK_HOSTNAME=https://keycloak.<domaine>`
  dans l'environnement et pose `attributes.frontendUrl=https://keycloak.<domaine>`
  sur le realm `fabsuite`. L'émetteur OIDC
  (`https://keycloak.<domaine>/realms/fabsuite`) et les URL OIDC de ce realm
  restent publics, et les URL de retour HTTPS
  `https://<app>.<domaine>/oidc/callback` restent enregistrées. La console et
  la connexion admin du realm `master` restent, elles, sur l'adresse locale ;
- sans domaine et sans émetteur réglé, aucun `frontendUrl` n'est posé : les URL
  OIDC suivent l'adresse locale utilisée par les applications ;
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

### Revenir en arrière (frontendUrl)

- Pour repasser de l'essai local à l'URL publique : ressaisir
  `https://keycloak.<domaine>/realms/fabsuite` dans le champ d'émetteur de la
  carte et cliquer sur « Brancher FabHome », puis redémarrer FabHome. Aucun
  code ne change.
- Pour revenir à l'émetteur local : ressaisir l'émetteur local prérempli et
  recliquer.
- Pour retirer complètement la surcharge : supprimer la clé `issuer` de
  `keycloak/config.json` puis cliquer sur « Réparer ». `frontendUrl` reprend
  alors la règle par défaut (domaine public s'il est réglé, sinon aucun).
- Le compose conserve `start-dev --hostname-strict=false` : `frontendUrl` ne
  bloque pas la console locale sur `http://<hôte>:<port>`.

## Brancher FabHome sur Keycloak (OIDC)

La carte « Connexion (Keycloak) » (mode avancé) contient le champ **« Émetteur
OIDC pour FabHome (issuer) »** et le bouton **« Brancher FabHome »**.

- Le champ est prérempli avec l'émetteur local du serveur
  (`http://<hôte>:<port>/realms/fabsuite`, par exemple
  `http://192.168.1.65:8080/realms/fabsuite`) : l'essai réel fonctionne
  aujourd'hui sans DNS ni certificat publics.
- Le bouton valide l'émetteur (`http://` ou `https://`, chemin
  `/realms/<realm>`), l'enregistre dans `config.json`, ajoute l'hôte local à
  `FABSUITE_LOCAL_IP`, déclare les URL de retour de cet hôte dans le client
  `fabhome` (`http://<hôte>:3001/oidc/callback`), met à jour `frontendUrl` du
  realm en réconciliant les clients, puis écrit dans l'environnement du serveur :
  `FABSUITE_OIDC_ENABLED=1`, `FABSUITE_OIDC_ISSUER`,
  `FABSUITE_OIDC_CLIENT_SECRET` (lu dans `config.json`, jamais renvoyé au GUI
  ni journalisé), `FABSUITE_OIDC_ADMIN_GROUP=` (vide),
  `FABHOME_OIDC_CLIENT_ID=fabhome`, `FABHOME_OIDC_REDIRECT_URL` et
  `FABSUITE_LOCAL_IP`.
- Avec l'URL publique (`https://keycloak.<domaine>/realms/fabsuite`), l'URL de
  retour devient `https://fabhome.<domaine>/oidc/callback` quand un domaine est
  réglé ; sinon l'URL locale est utilisée.
- Redémarrer ensuite FabHome (bouton de redémarrage de la suite ou
  `docker compose`).

Règles appliquées côté FabHome :

- Keycloak ne porte **aucun droit, rôle ou groupe** : tout compte valide du
  realm `fabsuite` ouvre la session FabHome ; `FABSUITE_OIDC_ADMIN_GROUP` reste
  vide et n'est pas exigé. Dans cette étape pilote, la session ouvre
  l'administration FabHome (`admin_logged_in`, comme le compte partagé) ; le
  profil de l'Annuaire ne restreint pas encore l'accès, il est rattaché pour la
  suite.
- La fiche de l'Annuaire est rattachée **en lecture seule** par le courriel du
  compte (courriel normalisé, uniquement si une seule fiche active correspond).
  La session garde `oidc_sub`, `oidc_email`, `oidc_username`, `oidc_fiche_id`,
  `oidc_profil` et `oidc_profil_nom`. Les profils à cases et les droits ne sont
  jamais modifiés par la connexion. Le contrôle de santé et la mise en route ne
  demandent plus que les quatre valeurs de FabHome (émetteur, secret, client,
  retour) : ni groupe administrateur, ni les paires des applications non
  branchées.
- Le compte local `admin` de FabHome est un **compte de secours** : il ne
  s'ouvre que si Keycloak ne répond pas (état `secours` de
  `fabsuite_core/sso_mode.py`, bandeau « Mode secours »). Quand Keycloak répond,
  la page de connexion locale est masquée et il n'est jamais un choix par défaut.
- La déconnexion ne renvoie vers Keycloak qu'en état `sso` ; en mode secours,
  elle reste locale pour ne pas bloquer l'utilisateur.
- Le compte partagé `admin` du realm `fabsuite` reste le compte des applications.
- Les routes publiques de FabHome ne changent pas. Les quatre autres
  applications ne sont pas branchées.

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
| Brancher FabHome | Enregistre l'émetteur OIDC saisi (local par défaut ou public), règle `frontendUrl`, les URL de retour de l'hôte local et l'environnement de FabHome, sans afficher le secret ; redémarrer FabHome ensuite |

## Realm et clients

- Realm : `fabsuite`.
- Un client confidentiel par application : `fabhome`, `fabtrack`, `pretgo`,
  `fabboard`, `fabinventory`. Secrets générés et conservés dans
  `keycloak/config.json` (droits 0600), jamais réaffichés.
- URL de retour locales en HTTP sur les ports actuels
  (`http://localhost:<port>/oidc/callback` et `http://127.0.0.1:<port>/oidc/callback`),
  plus `http://<FABSUITE_LOCAL_IP>:<port>/oidc/callback` pour l'essai par l'IP ou
  le nom du serveur, plus `https://<app>.<domaine>/oidc/callback` quand
  `FABSUITE_DOMAINE` est réglé.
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
./fabsuite-ubuntu.sh keycloak-app-env \
  --issuer http://192.168.1.65:8080/realms/fabsuite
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

Pour le branchement de FabHome, le parcours OIDC complet est couvert par des
tests simulés (faux fournisseur, sonde de mode) et l'écran de connexion a été
vérifié dans les deux états (SSO et secours) sur un état simulé. **Aucun essai
n'a été fait contre le vrai conteneur Keycloak de `servlefchr`** : la connexion
réelle avec le compte `admin`, le retour de Keycloak vers
`http://192.168.1.65:3001/oidc/callback`, le rattachement de la fiche de
l'Annuaire et la bascule vers l'URL publique restent à tester sur la machine.
