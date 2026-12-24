# Modes d'installation

> **Mode simple par version (interface v2.68)** : le choix STABLE/BÊTA en tête
du mode simple oriente toutes les actions vers l'environnement de cette seule
version (`~/fabsuite-installer/fabsuite-ubuntu.env` ou
`~/fablab-suite-beta/.env`). Le domaine se saisit dans le mode simple ; la
bascule stable ↔ bêta est un geste séparé, non destructif et contrôlé : un
schéma source plus récent est accepté s'il reste lisible par la cible (colonnes
ou tables en plus ignorées), sinon un rollback automatique restaure la cible et
le message nomme l'app et la raison. En mode local, aucun domaine, DNS ou NPM
n'est requis ; un ancien domaine est effacé de l'environnement choisi. Voir
`docs/CANAL_BETA.md`.

Installer la suite ne demande pas de choisir « un type d'installation ». Deux
questions séparées se posent, et se combinent librement :

1. **Comment on s'identifie** — un compte administrateur local, ou le SSO.
2. **Comment on expose** — HTTP sur le réseau local, HTTPS local avec un
   certificat maison, ou HTTPS avec un nom de domaine et un certificat public.

Ce document décrit les deux axes, les six combinaisons, quatre profils qui
couvrent les besoins réels, et ce qui **n'existe pas encore**. Il ne décrit que
ce qui est réglable dans le code au 11/12/2026 ; les points vérifiables
renvoient au fichier qui les porte.

![Deux axes : comment on s'identifie, comment on expose](IMAGES/installation-modes.png)

## 1. Comment on s'identifie

| Choix | Ce que voit la personne | Ce qu'il faut | État dans le code |
|---|---|---|---|
| **Compte administrateur local (secours)** | Une page de connexion par application avec le badge « Keycloak non configuré » et le formulaire de secours si le compte est réglé. Plus de départ `admin` / `1234` : le mot de passe local est celui réglé dans le lanceur ou `suite_admin.py`. | Rien de plus que l'installation. | Présent partout (`fabsuite_core/auth.py`). |
| **SSO (Keycloak ou autre fournisseur OIDC) — voie normale** | Un bouton « Se connecter avec FabDesk » seul. Le formulaire local n'est pas proposé ; un lien discret « Keycloak indisponible ? » l'ouvre, et il revient automatiquement avec un bandeau « Mode secours » si le fournisseur ne répond plus. | Un serveur d'identité, un client OIDC par application, un groupe administrateur pour les apps qui l'utilisent (aucun groupe requis pour les cinq applications de la suite). | Code présent dans les cinq applications ; les composes transmettent les variables à chacune d'elles. |

Deux précisions qui évitent les malentendus :

- **« Compte administrateur commun » veut dire même contrat, un seul mot de
  passe.** Les cinq applications gardent chacune leur stockage : un fichier
  `admin_auth.json` pour FabHome, Fabtrack, PretGo et FabBoard, la table
  `admin_users` pour FabInventory. Un changement de mot de passe fait dans
  n'importe laquelle des cinq applications — changement forcé de la première
  connexion comme changement volontaire — écrit le même mot de passe dans les
  cinq, puis relit les cinq comptes. Les sessions ouvertes sur les cinq
  applications sont alors fermées. En mode SSO, le changement ne touche que le
  compte de secours local de l'application où il est fait.
- **FabInventory n'a qu'un compte local, le compte admin partagé de la suite.**
  Ce compte est reconnu administrateur sans fiche Annuaire ; Keycloak reste la
  connexion des personnes. Les deux servent seulement à entrer dans le logiciel
  et à accéder à ses fonctions : FabInventory ne crée pas de doublon de compte
  admin local (`/admin/comptes/add` refuse la création) et la page `/admin/comptes`
  explique ce choix. La table `admin_users` et le compte existant sont conservés ;
  un éventuel compte local historique hors compte partagé reste gérable. Il n'y
  a plus de rôle technicien (migration 18).
- **Le SSO donne un compte par personne, avec un seul niveau.** Pour les cinq
  applications de la suite, `FABSUITE_OIDC_ADMIN_GROUP` est vide : tout compte
  du realm ouvre la session, sans groupe requis (voir `docs/IDENTITY.md`). Il
  n'existe pas de niveau « visiteur / staff / admin » : seulement authentifié
  ou non, et la seule hiérarchie locale Restante est le rôle unique `admin` de
  FabInventory.

### Les trois états de connexion

Le mode n'est pas un réglage à choisir : il découle de la configuration OIDC et
de la réponse du fournisseur (`fabsuite_core/sso_mode.py`). Sans configuration,
l'état est `local` et le formulaire reste ouvert. Configuration complète et
fournisseur qui répond : `sso`, le formulaire local est masqué. Fournisseur
injoignable : `secours`, le formulaire revient avec un bandeau. La porte locale n'est jamais supprimée : c'est le secours le jour où le fournisseur tombe.
Détail : [`docs/IDENTITY.md`](IDENTITY.md) §4.

### L'agent des mots de passe

Un changement de mot de passe doit écrire cinq stockages, dont des fichiers
appartenant à root sur le serveur. Aucune application web ne reçoit ce pouvoir :
un service Compose dédié, `suite-admin`, tourne en root dans son conteneur et
n'accepte qu'une action, « écrire le mot de passe des cinq applications ».

- Il monte les cinq dossiers de données en écriture et `suite_admin.py` en
  lecture seule : un seul écrivain, une seule version du code.
- Il n'a aucune entrée réseau (`network_mode: none`). Les applications lui
  parlent par une socket Unix locale, dans `./suite-admin/run/admin.sock`,
  montée dans les cinq conteneurs (`FABSUITE_ADMIN_SOCKET`).
- La socket et le jeton (`./suite-admin/run/token`) sont en 0600, propriétaire
  fixé sur l'utilisateur des applications (lu sur les dossiers de données).
  L'agent vérifie l'uid du pair et le jeton avant toute lecture, refuse une
  action inconnue et n'accepte qu'une action à la fois.
- Le mot de passe arrive par la socket, puis par l'entrée standard de
  `suite_admin.py`. Il n'est jamais un argument de commande, jamais écrit dans
  `audit.log`, jamais affiché dans un journal.
- Après l'écriture, l'agent relit les cinq comptes (`auth verify`). Si une
  application refuse le nouveau mot de passe, elle est nommée avec sa cause.

L'agent est installé par `install`, `update`, `start` et `restart` :
`./fabsuite-ubuntu.sh` lance `docker compose -f docker-compose.yml up -d
suite-admin`. Avant cet appel, le helper résout en chemins absolus les cinq
variables de données (`FABHOME_DATA_PATH`, etc.) à partir du dossier de chaque
application : leurs valeurs relatives (par défaut `./data` et
`./docker-data/data`) désignent ainsi les mêmes dossiers que ceux montés dans
les applications, et non des dossiers vides à la racine du dépôt. Le montage
du dossier `./suite-admin` est ajouté aux cinq services Compose (racine et par
application).

Le conteneur reçoit `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETUID` et `SETGID`.
`FOWNER` est nécessaire au redémarrage : le dossier `run` appartient alors à
l'utilisateur des applications, et l'agent root doit encore pouvoir y remettre
les droits. Deux `docker restart` de suite repartent sans erreur.

Docker crée `./suite-admin` en `root:root` au premier démarrage. Le helper ne
le cache plus : il dit que l'agent root y crée lui-même `run/` et le jeton.
Seul le cas inverse (dossier absent et compte sans droit d'écriture) affiche
une cause et l'action `sudo mkdir` à faire faire par un administrateur.

**La bêta a son propre agent.** `fabsuite_beta.sh` installe et démarre le même
service `suite-admin` dans `~/fablab-suite-beta`, avec le socket
`~/fablab-suite-beta/suite-admin/run/admin.sock` et les dossiers de la bêta.
`install` le démarre, `stop` l'arrête. Le stable et la bêta ne partagent ni le
socket ni le jeton.

**Garde-fou de branche** : `prepare` et `install` refusent une bêta en retard
ou divergente, sauf quand les commits de `main` absents de `beta` sont
toutes des fusions de branches déjà contenues dans `beta`. Ce cas n'écrase
rien : la bêta avance, et le journal dit pourquoi.

**Mise à jour de la bêta** : le bouton de changement de mot de passe d'une
application ne peut pas marcher avant que la bêta ait reçu le nouveau helper
(version `2026-12-14-correctifs-agent-v39`) et que les conteneurs aient été
recréés. L'écran le dit lui-même : « L'agent des mots de passe n'est pas
installé sur le serveur. » avec l'action « Ouvre le centre de contrôle, puis
lance « Mettre à jour la suite » ». Le centre de contrôle affiche la même
consigne sous la carte « Compte admin ». Aucun code technique n'est montré :
la cause et l'action suffisent.

## 2. Comment on expose

Les trois niveaux sont décrits en détail, avec les commandes et les limites,
dans [`docs/ACCES_TLS.md`](ACCES_TLS.md).

| Niveau | Adresse vue par le navigateur | Avertissement navigateur | Réglage |
|---|---|---|---|
| **1. HTTP, réseau local** | `http://192.168.1.65:3001` … `:5590` | Aucun, mais le trafic n'est pas chiffré | Aucun : c'est l'état par défaut |
| **2. HTTPS local, certificat maison** | `https://192.168.1.65:3443` … `:3447` | Oui, une fois par poste, sauf si le certificat local est installé | `TLS_HOST` + `docker-compose.tls-interne.yml` + profil `tls` |
| **3. HTTPS avec nom de domaine** | `https://fabhome.exemple.org` … | Aucun : certificat public | `TLS_DOMAIN`, `TLS_EMAIL`, cinq noms DNS, ports 80/443, `docker-compose.tls-acme.yml` |

Le niveau 2 ajoute le chiffrement sans fermer les ports HTTP. Le niveau 3 exige
un vrai nom public : une IP ou un nom en `.local`, `.lan` ou `.internal` est
refusé par FabHome, parce qu'aucune autorité publique ne délivre de certificat
pour ces noms (`FabHome/routes/tls_access.py`).

### Une variable pour les adresses publiques

Une seule variable, `FABSUITE_DOMAINE`, règle l'adresse publique des cinq
applications. Chacune la déduit seule, sans adresse écrite à la main :

| `FABSUITE_DOMAINE` | Adresses déduites |
|---|---|
| vide | Adresses locales `http://<serveur>:<port>`, comportement d'avant |
| `mawheart.fr` | `https://fabhome.mawheart.fr` (FabHome), `https://fabtrack.mawheart.fr`, `https://pretgo.mawheart.fr`, `https://fabboard.mawheart.fr`, `https://fabinventory.mawheart.fr` |

Le domaine se règle dans le centre de contrôle, fenêtre « Centre de contrôle
— configuration », mode « Nom de domaine » : le champ « Domaine public des
applications » écrit `FABSUITE_DOMAINE` dans le fichier d'environnement, sans
toucher aux autres lignes ni aux commentaires. Il affiche la valeur actuelle
quand elle a pu être lue. Pendant la saisie, l'aperçu montre les cinq adresses ;
un `http://`, un `https://`, un `/` ou un espace est refusé avec la correction
à faire. Un champ vidé puis enregistré revient aux adresses locales : c'est un
cas normal, pas une erreur. Le bouton « Relancer la suite » applique la valeur.

### Une clé pour le mode d'exposition

La même fenêtre enregistre le mode choisi, pour que le fichier dise l'intention
et pas seulement le domaine :

| `FABSUITE_EXPOSITION` | Bouton de la fenêtre | Champs affichés |
|---|---|---|
| `local-only` | Local (serveur seulement) | Aucun champ de domaine, aucun champ OIDC hors SSO. Les ports ne sont publiés que sur `127.0.0.1` |
| `local` | Réseau, sans chiffrement (HTTP) | Aucun champ de domaine, aucun champ OIDC hors SSO. Les ports restent ouverts sur toutes les interfaces |
| `https-local` | Chiffré (HTTPS local) | Idem, avec `TLS_*` à régler à la main |
| `domaine` | Nom de domaine | Champ « Domaine public des applications » et aperçu des cinq adresses |

Règles, pour éviter les surprises :

- la clé n'est écrite **que si l'opérateur clique un mode** : une installation
  qui ne l'a pas n'en reçoit pas au premier enregistrement ;
- **sans la clé**, la fenêtre déduit le mode : `FABSUITE_DOMAINE` renseigné =
  `domaine`, sinon `local`. Aucune erreur, aucune écriture ;
- changer de mode **ne supprime aucune valeur** : un champ masqué garde son
  contenu, et le retour sur l'autre mode le retrouve intact ;
- la connexion reste lue dans `FABSUITE_OIDC_ENABLED` : la liste « Connexion »
  n'invente pas de variable et « Compte local » masque seulement les champs
  OIDC ;
- **le mode ne remplace pas `FABSUITE_DOMAINE`** : les applications continuent
  de suivre cette variable. En mode local, un domaine encore enregistré reste
  donc utilisé ; la fenêtre le dit, et pour revenir aux adresses locales il
  faut vider le champ en mode « Nom de domaine ».
- un mode inconnu est refusé à l'écriture avec la correction, pas remplacé en
  silence.

Ce que la variable change :

- les liens du lanceur FabHome pointent vers le domaine ;
- l'URL de retour SSO est déduite (`https://<nom>.<domaine>/oidc/callback`)
  quand `FABHOME_OIDC_REDIRECT_URL` ou l'équivalent n'est pas renseignée ;
- le centre de contrôle du GUI SSH affiche les cinq adresses résolues, ligne
  « Adresses des applications ». Domaine vide, la même ligne montre les
  adresses locales.

Ce qu'elle ne fait pas : elle ne crée ni les noms DNS, ni le certificat, ni la
route du proxy. Caddy (niveau 3) ou Nginx Proxy Manager doivent déjà répondre
sur ces cinq noms.

Priorités, pour éviter les surprises :

- **avec un domaine**, les liens publics suivent le domaine, y compris quand
  une application n'est pas encore enregistrée dans FabHome ;
- **sans domaine**, rien ne change : `IP:port`, `FABHOME_REGISTER_HOST` et
  `*_URL` gardent leur rôle actuel ;
- **seule l'URL de retour SSO** écrite à la main (`*_OIDC_REDIRECT_URL`) garde
  la priorité sur la déduction : c'est un contrat avec le fournisseur
  d'identité ;
- l'URL stockée dans `suite_apps.url` reste l'adresse interne que FabHome
  interroge (elle est écrite par le helper d'installation, jamais saisie à la
  main). Elle ne sert plus de lien quand le domaine est renseigné.

Changer de domaine = changer cette ligne dans `fabsuite-ubuntu.env`, puis
redémarrer la suite ; aucune réinstallation. Le bouton « Relancer la suite » du GUI
SSH et `./fabsuite-ubuntu.sh restart` recréent les conteneurs avec le fichier
courant (`docker compose up -d`), donc la nouvelle valeur s'applique.

## 3. Les six combinaisons

L'identification et l'exposition sont indépendantes : chaque ligne du tableau
est une installation valide, avec le même produit.

| Exposition | Compte admin local | SSO |
|---|---|---|
| HTTP, réseau local | **Local simple** | **Local + SSO** |
| HTTPS local, certificat maison | Réalisable | Réalisable |
| HTTPS avec nom de domaine | **Domaine, admin local** | **Domaine + SSO** |

Les six combinaisons sont réglables avec le code actuel, pour les quatre
applications branchées sur le SSO ; FabInventory reste à part (§5). Deux
conditions pour la colonne SSO :

- au niveau 1 (HTTP), le fournisseur doit accepter une URI de retour en
  `http://`. Keycloak l'autorise ou non selon son réglage « Require SSL », qui
  exige HTTPS pour les requêtes externes par défaut ; aux niveaux 2 et 3, l'URI
  est en `https://` et la question ne se pose pas ;
- le fournisseur doit être joignable depuis les conteneurs (découverte
  `.well-known/openid-configuration` et échange du code), pas seulement depuis
  le navigateur ;
- sans `FABSUITE_DOMAINE` ni URL de retour écrite à la main, le SSO reste
  inactif : l'URL de retour ne peut pas être déduite.

En HTTP, les mots de passe et les jetons circulent en clair sur le réseau : le
profil « Local + SSO » fonctionne, mais il n'est pas recommandé au-delà d'un
réseau fermé et de confiance.

## 4. Les quatre profils

### Local simple

- **Pour qui** : un lycée, un seul poste d'administration, un réseau local fermé.
- **Ce qu'il faut** : un serveur Ubuntu avec Docker, et les ports 3001, 5555,
  5000, 5580 et 5590 joignables depuis le réseau local.
- **Ce qui change** : rien. `./fabsuite-ubuntu.sh install` ; l'écran affiche
  « Keycloak non configuré » et le formulaire local n'est utilisable qu'après
  avoir réglé le compte de secours dans le lanceur ou avec `suite_admin.py`
  (jamais `1234`).
- **À faire à la main** : régler le compte de secours local avec un mot de passe
  choisi, puis le changer si besoin depuis l'application. Sans ce compte, la
  page explique comment le régler au lieu d'ouvrir une session par défaut.

### Local + SSO

- **Pour qui** : plusieurs personnes doivent modifier les données, sans accès
  depuis l'extérieur.
- **Ce qu'il faut** : un serveur d'identité (Keycloak ou autre fournisseur
  OIDC) sur le réseau, un client par application avec son URI de retour, et un
  groupe administrateur.
- **Ce qui change** : la page de connexion locale disparaît au profit du bouton
  SSO, avec retour automatique au formulaire local si le fournisseur ne répond
  plus.
- **À faire à la main** : créer les clients et le groupe chez le fournisseur ;
  renseigner une douzaine de variables `FABSUITE_OIDC_*` et `*_OIDC_*` dans
  `fabsuite-ubuntu.env`, puis redémarrer. FabInventory n'est pas couvert par le
  Compose pour le SSO (§5).

### Domaine, admin local

- **Pour qui** : accès depuis l'extérieur du lycée, avec peu d'administrateurs.
- **Ce qu'il faut** : cinq noms DNS, les ports 80 et 443 joignables depuis
  Internet, `TLS_DOMAIN` et `TLS_EMAIL`, et `FABSUITE_DOMAINE` pour que les
  liens et le retour SSO suivent le domaine.
- **Ce qui change** : une adresse par application en `https://` avec un
  certificat public ; le cookie de session passe en `Secure`.
- **À faire à la main** : les enregistrements DNS, la redirection des ports sur
  la box, puis la commande Compose du niveau 3.

### Domaine + SSO

- **Pour qui** : le profil complet, plusieurs établissements ou plusieurs
  personnes, avec accès à distance.
- **Ce qu'il faut** : tout le profil précédent, plus un fournisseur OIDC
  joignable depuis Internet et un client par application.
- **Ce qui change** : l'identité vient du fournisseur, l'exposition du domaine.
  Les deux réglages ne se remplacent pas : il faut les deux.
- **À faire à la main** : les mêmes étapes que les deux profils précédents, sur
  les mêmes fichiers.

## 5. Ce qui n'existe pas encore

### L'assistant tout-en-un

L'idée : le même script installe tout, puis l'interface pose deux questions
(« comment voulez-vous vous connecter ? », « comment exposez-vous les
applications ? ») et active les réglages correspondants.

**Les deux questions existent depuis le 11/12/2026 (GUI 2.23) ; le reste est
encore manuel.** Aujourd'hui :

- la fenêtre « Centre de contrôle — configuration » pose les deux questions et
  écrit le fichier : « Connexion » (liste : Compte local, SSO OIDC) et
  « Exposition » (quatre boutons : Local serveur seulement, Réseau HTTP,
  HTTPS local, Nom de domaine).
  Elle écrit `FABSUITE_EXPOSITION`, `FABSUITE_OIDC_ENABLED` et, en mode
  domaine, `FABSUITE_DOMAINE` ;
- `./fabsuite-ubuntu.sh install` installe la suite sans poser aucune de ces deux
  questions : il clone le dépôt, génère les secrets, démarre les conteneurs et
  enregistre les applications dans FabHome ;
- le mode HTTPS local ne démarre pas le profil Compose `tls`, et le mode
  domaine ne crée ni les noms DNS, ni le certificat, ni la route du proxy ;
- il n'existe pas de notion de « profil d'installation » dans le code. Le mot
  « profil » y désigne ailleurs le sélecteur d'identité
  (`fabsuite_core/profile.py`) et les ambiances d'affichage du lanceur FabHome,
  jamais un choix d'installation ;
- le panneau **Accès sécurisé** de FabHome (`/acces-securise`) enregistre le
  niveau choisi dans `tls_access.json`, affiche les commandes exactes et les
  avertissements. Il ne modifie pas `fabsuite-ubuntu.env` et ne redémarre pas
  Caddy : l'opérateur colle les commandes ;
- le centre de contrôle n'écrit rien chez le fournisseur d'identité, et il ne
  vérifie que les quatre applications branchées sur le SSO.

### Ce qu'il reste à faire pour que l'assistant existe

| Aujourd'hui | Pour l'assistant |
|---|---|
| Le mode d'exposition est enregistré, mais `TLS_*` reste à écrire à la main | Un choix qui écrit aussi `TLS_*` et lève l'avertissement de certificat |
| Commandes Compose à coller pour Caddy | Le script démarre le bon profil `tls` selon le mode |
| Clients OIDC à créer chez le fournisseur | Reste manuel : aucune API standard ne crée un client chez tous les fournisseurs |
| Quatre applications branchées pour le SSO | Brancher FabInventory dans le Compose |
| Connexion réelle à un Keycloak jamais testée | Un test de bout en bout avec un vrai royaume |

### Le cas FabInventory

Le parcours SSO existe dans le code de FabInventory (`oidc_routes.py`,
`/oidc/login`, `/oidc/callback`), mais son fichier Compose ne transmet aucune
variable `FABSUITE_OIDC_*`. Activer le SSO sur cette application demande donc
d'injecter les variables à la main dans le conteneur : c'est un bricolage, pas
un réglage prévu. Le SSO est branché sur FabHome, Fabtrack, PretGo et FabBoard ;
il n'a pas encore été essayé avec un vrai Keycloak (§7).

## 6. Ce qui a été vérifié dans le code

- Compte local de secours : `fabsuite_core/auth.py` (pas de seed `admin` /
  `1234`, mot de passe réglé par le lanceur ou `suite_admin.py`, forçage du
  changement si une empreinte historique vérifie encore `1234`, `admin_auth.json`
  pour quatre applications, `admin_users` pour FabInventory) et `docs/APPLICATIONS.md`.
- Comptes multiples : `FabInventory/FabInventory/app.py`, routes
  `/admin/comptes` (ajout, mot de passe, activation, rôle).
- SSO : `fabsuite_core/oidc.py`, `fabsuite_core/sso_mode.py`, les paires
  `*_OIDC_CLIENT_ID` / `*_OIDC_REDIRECT_URL` dans `docker-compose.yml` pour
  FabHome, Fabtrack, PretGo et FabBoard — aucune pour FabInventory.
- HTTPS : `docs/ACCES_TLS.md`, `docker-compose.tls-interne.yml`,
  `docker-compose.tls-acme.yml`, `FabHome/routes/tls_access.py`.
- Installation : `INSTALL_UBUNTU.md`, `fabsuite-ubuntu.env.example`, et le
  formulaire du centre de contrôle (`fabsuite_health.py`, `web/js/app.js`,
  `health_save_env`) : modes de connexion et d'exposition, champ « Domaine
  public des applications », aperçu des cinq adresses et validation avant
  envoi. Clé `FABSUITE_EXPOSITION`, déduction sans clé et non-perte des valeurs
  testées par `tests/test_config_modes.py` et `tests/js/config_modes_check.js`.
- Adresses publiques : `fabsuite_adresses.py`, copie identique dans les cinq
  `fabsuite_core/adresses.py`, transmise par `docker-compose.yml`
  (`FABSUITE_DOMAINE`, `FABSUITE_APP_ID`) ; dérivation testée dans
  `tests/test_adresses.py`. La ligne « Adresses des applications » du centre de
  contrôle est vérifiée par `tests/test_adresses.py`.

## 7. Ce qui n'a pas été vérifié

- Une connexion réelle à un Keycloak : le parcours est testé avec un
  fournisseur simulé. Aucun royaume réel n'a servi aux tests.
- Le SSO en HTTP simple, de bout en bout : le code accepte une URI de retour en
  `http://`, mais le comportement d'un vrai Keycloak en HTTP n'a pas été mesuré.
- Le niveau 3 avec un vrai nom de domaine et un certificat public : il faut un
  DNS public et les ports 80/443 ouverts.
- L'import du certificat local sur Windows, macOS, iOS et Android.
- Le démarrage réel de Caddy en Docker : aucun binaire `docker` dans
  l'environnement de développement.
- `FABSUITE_DOMAINE` derrière un vrai Nginx Proxy Manager et un vrai certificat :
  la dérivation est testée, mais aucun nom public n'a été basculé dans cette
  session. La bascule d'un vrai domaine n'a pas été mesurée.
- La fenêtre de configuration a été rendue en local par Playwright (trois
  modes, deux connexions, captures `docs/IMAGES/configuration-*.png`), pas
  branchée à un serveur SSH réel. Aucune écriture réelle dans
  `fabsuite-ubuntu.env` : l'écriture est testée sur un fichier temporaire.
- Aucune écriture réelle dans le fichier d'environnement d'un serveur et aucun
  redémarrage réel : la capture utilise un rapport simulé, l'écriture est
  testée sur un fichier temporaire.
