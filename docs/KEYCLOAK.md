# Keycloak du lanceur FabLab Suite

Le centre de contrôle installe et entretient son propre Keycloak. **Les cinq
applications de la FabLab Suite sont branchées** : FabHome (1.53.0), FabTrack
(2.33.0), PretGo (1.40.0), FabBoard (3.43.0) et FabInventory (2.25.0). Elles
partagent le même socle OIDC commun, le même état `sso` / `secours` / `local`
et le même compte local de secours.

## Règle anti-conflit

- Keycloak gère **seulement** les comptes et les mots de passe des utilisateurs
  des applications. Il ne définit aucun droit.
- FabHome garde l'Annuaire, ses personnes extérieures et ses profils à cases à
  cocher.
- FabTrack et PretGo gardent leurs profils, leurs postes de comptoir et leurs
  cases à cocher ; une logique d'administration locale continue avec le compte
  qui se connecte.

## Architecture

```text
Centre de contrôle (GUI du lanceur, mode avancé)
        │  keycloak_state / keycloak_action (Eel)
        ▼
fabsuite_ssh_gui.py ──► helper SSH : fabsuite-ubuntu.sh keycloak-<action>
        │  envoie fabsuite_keycloak.py + keycloak/docker-compose.keycloak.yml
        │  app-env : émetteur OIDC -> config.json, frontendUrl, URL de retour, env des 5 apps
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

Keycloak 26 sépare l'adresse publique (découverte OIDC, jetons, redirections)
de l'adresse locale de la console d'administration :

- le compose transmet `KC_HOSTNAME: ${KEYCLOAK_HOSTNAME:-}`,
  `KC_HOSTNAME_ADMIN: ${KEYCLOAK_HOSTNAME_ADMIN:-}` et
  `KC_PROXY_HEADERS: xforwarded`. Derrière le reverse proxy (NPM, Let's
  Encrypt), NPM termine HTTPS et transmet `X-Forwarded-*` ;
- quand `FABSUITE_DOMAINE` (ou `TLS_DOMAIN`) est réglé dans le lanceur, le
  domaine est la référence : le module écrit
  `KEYCLOAK_HOSTNAME=https://keycloak.<domaine>`, `frontendUrl` du realm
  `fabsuite` vaut cette URL publique et l'émetteur OIDC est
  `https://keycloak.<domaine>/realms/fabsuite`. La découverte publique et les
  jetons annoncent uniquement l'URL HTTPS publique ;
- `KEYCLOAK_HOSTNAME_ADMIN` garde la console locale (`http://<hôte>:<port>`,
  par exemple `http://192.168.1.65:8080`). L'hôte est recalculé depuis
  `FABSUITE_LOCAL_IP`, puis l'IP locale du serveur, puis `TLS_HOST` seulement
  s'il désigne un hôte local (une adresse publique n'est jamais reprise) ; il
  peut être fixé explicitement par `KEYCLOAK_HOSTNAME_ADMIN`. La dernière
  valeur dérivée est mémorisée dans `KEYCLOAK_HOSTNAME_ADMIN_AUTO` pour
  qu'une surcharge manuelle reste prioritaire et qu'un changement de
  `FABSUITE_LOCAL_IP` ou d'IP serveur soit suivi. La console et la connexion
  admin du realm `master` restent donc accessibles par l'adresse locale, sans
  DNS ni reverse proxy ; la page de connexion publique reste, elle, servie
  par `https://keycloak.<domaine>` ; si aucun hôte local n'est déduit, la note
  le signale au lieu d'affirmer une console locale ;
- si un ancien `config.json` garde un émetteur local alors que le domaine est
  réglé, « Réparer » (et l'installation) le remplace par l'émetteur public ;
  « Brancher les applications » refuse un émetteur local différent quand un
  domaine public est réglé (message clair : retirer le domaine pour un essai
  local) ;
- sans domaine et sans `KEYCLOAK_HOSTNAME`, les deux variables sont vides et
  Keycloak suit l'adresse utilisée par le navigateur (découverte dynamique
  locale). Un émetteur local enregistré lors de l'essai local reste possible
  sans domaine ;
- les URL de retour des cinq clients gardent les URL locales déjà déclarées
  (`localhost`, `127.0.0.1`, ports bêta) et ajoutent
  `https://<app>.<domaine>/oidc/callback` ainsi que l'origine publique de
  déconnexion `https://<app>.<domaine>/`. Les URL locales ne sont jamais
  supprimées ;
- l'état signale `config_a_reappliquer` si le compose ou le conteneur Keycloak
  n'a pas les `KC_HOSTNAME` / `KC_HOSTNAME_ADMIN` attendus (ancien compose ou
  conteneur lancé avant la correction) ;
- le bouton « Réparer » repose le compose, recrée le conteneur Keycloak avec
  `docker compose up -d`, réécrit l'environnement et ré-applique `frontendUrl`,
  les clients et les URL de retour. Les mots de passe ne changent pas.

Le cas « domaine réglé » est expliqué dans la carte : l'adresse publique est
réglée, la console locale reste sur `http://<hôte>:<port>`, l'émetteur OIDC et
les URL de retour HTTPS sont conservés. Si le conteneur tourne encore avec
l'ancienne configuration, la carte demande de cliquer sur « Réparer ».

### Revenir en arrière (frontendUrl)

- Pour passer de l'essai local à l'URL publique : régler le domaine dans le
  lanceur (ou saisir `https://keycloak.<domaine>/realms/fabsuite` dans le champ
  d'émetteur de la carte), cliquer sur « Réparer » ou « Brancher les
  applications », puis redémarrer les cinq applications. Aucun code ne change.
- Pour revenir à l'essai local : retirer `FABSUITE_DOMAINE` du lanceur (ou vider
  `KEYCLOAK_HOSTNAME`), puis ressaisir l'émetteur local prérempli et recliquer
  sur « Brancher les applications ». Un émetteur public déduit du domaine est
  retiré de `config.json` par « Réparer » quand le domaine disparaît.
- Pour retirer complètement la surcharge : supprimer la clé `issuer` de
  `keycloak/config.json` puis cliquer sur « Réparer ». `frontendUrl` reprend
  alors la règle par défaut (domaine public s'il est réglé, sinon aucun).
- Le compose conserve `start-dev --hostname-strict=false` : `frontendUrl` et
  `KC_HOSTNAME` n'empêchent pas la console locale sur `http://<hôte>:<port>`
  grâce à `KC_HOSTNAME_ADMIN`.

## Brancher les cinq applications sur Keycloak (OIDC)

La carte « Connexion (Keycloak) » (mode avancé) contient le champ **« Émetteur
OIDC pour les cinq applications (issuer) »** et le bouton **« Brancher les
applications »**.

- Le champ est prérempli avec l'émetteur résolu :
  `https://keycloak.<domaine>/realms/fabsuite` quand un domaine public est
  réglé dans le lanceur, sinon l'émetteur local du serveur
  (`http://<hôte>:<port>/realms/fabsuite`, par exemple
  `http://192.168.1.65:8080/realms/fabsuite`) pour l'essai réel sans DNS ni
  certificat publics.
- Le bouton valide l'émetteur (`http://` ou `https://`, chemin
  `/realms/<realm>`), l'enregistre dans `config.json`. Pour un essai local, il
  ajoute l'hôte local à `FABSUITE_LOCAL_IP` et déclare les URL de retour de
  cet hôte dans les cinq clients (`http://<hôte>:3001/oidc/callback` pour
  FabHome, `:5555/oidc/callback` pour FabTrack, `:5000/oidc/callback` pour
  PretGo, `:5580/oidc/callback` pour FabBoard et `:5590/oidc/callback` pour
  FabInventory) ; avec un domaine public, il vide `FABSUITE_LOCAL_IP` de
  l'environnement mais conserve toutes les URL de retour déjà déclarées dans
  `config.json` (locales, bêta, ajoutées) en plus des URL HTTPS publiques. Il
  met à jour `frontendUrl` du realm en réconciliant les clients, puis écrit
  dans l'environnement du serveur : `FABSUITE_OIDC_ENABLED=1`,
  `FABSUITE_OIDC_ISSUER`, `FABSUITE_OIDC_CLIENT_SECRET` (repli FabHome, jamais
  renvoyé au GUI ni journalisé), `FABSUITE_OIDC_ADMIN_GROUP=` (vide), les paires
  client / secret / retour `FABHOME_OIDC_*`, `FABTRACK_OIDC_*`,
  `PRETGO_OIDC_*`, `FABBOARD_OIDC_*`, `FABINVENTORY_OIDC_*` et
  `FABSUITE_LOCAL_IP`.
- Chaque client garde son propre secret (`config.json` et realm inchangés) ;
  le geste écrit `FABHOME_OIDC_CLIENT_SECRET`, `FABTRACK_OIDC_CLIENT_SECRET`,
  `PRETGO_OIDC_CLIENT_SECRET`, `FABBOARD_OIDC_CLIENT_SECRET` et
  `FABINVENTORY_OIDC_CLIENT_SECRET` côté serveur, et le compose de chaque
  service le transmet sous `FABSUITE_OIDC_CLIENT_SECRET` (avec repli sur
  l'ancienne variable commune `FABSUITE_OIDC_CLIENT_SECRET` si elle seule
  existe). Aucun secret n'est affiché ni journalisé.
- En bascule vers un Keycloak existant, un seul client est enregistré : le
  branchement y est limité à une application (le GUI n'y branche que FabHome,
  et l'option `--apps` refuse plusieurs applications). Les variables OIDC des
  quatre autres applications sont vidées pour qu'elles ne restent pas actives
  avec l'émetteur externe et d'anciens identifiants locaux.
- Avec l'URL publique (`https://keycloak.<domaine>/realms/fabsuite`), les URL de
  retour deviennent `https://<app>.<domaine>/oidc/callback` pour les cinq
  applications quand un domaine est réglé ; sinon les URL locales sont
  utilisées.
- Redémarrer ensuite FabHome, FabTrack, PretGo, FabBoard et FabInventory (bouton
  de redémarrage de la suite ou `docker compose`). Le branchement partiel reste
  possible en ligne de commande : `./fabsuite-ubuntu.sh keycloak-app-env --issuer
  ... --apps fabhome,fabtrack`. Il n'écrit que les variables des applications
  choisies, sans toucher aux autres clients ni à leurs secrets.

Règles appliquées aux cinq applications :

- **Socle OIDC commun** : toute la mécanique (routes `/oidc/login` et
  `/oidc/callback`, vérification du jeton, session, bouton sur la page de
  connexion, déconnexion vers le fournisseur) vit dans un seul fichier,
  `fabsuite_core/oidc_routes.py`, copié **à l'identique** dans les cinq copies
  `fabsuite_core`. Chaque `routes/oidc.py` n'est plus qu'une enveloppe de
  quelques lignes. La cohérence est vérifiée à chaque CI par
  `tests/contract_fabsuite.py` (empreintes SHA256 des cinq copies identiques) :
  une correction se fait dans le fichier commun puis se recopie partout, jamais
  dans une seule application.
- **Aucun droit dans Keycloak** : tout compte valide du realm `fabsuite` ouvre
  la session des cinq applications ; `FABSUITE_OIDC_ADMIN_GROUP` reste vide et
  aucun groupe n'est exigé. La connexion remplit les mêmes clés historiques que
  le compte local (`admin_logged_in`, `admin_role=admin`), donc les règles
  d'accès, profils, postes de comptoir et cases à cocher existants continuent
  avec le compte qui se connecte. La seule identité du compte est son nom
  lisible (`name`, repli sur `preferred_username`, le courriel ou `sub`).
- **FabHome** : la fiche de l'Annuaire est rattachée **en lecture seule** par
  le compte Keycloak explicitement lié à la personne (`keycloak_sub`, identifiant
  stable du compte), jamais par le courriel. La session garde `oidc_sub`,
  `oidc_email`, `oidc_username`, `oidc_fiche_id`, `oidc_profil`,
  `oidc_profil_nom` et `oidc_annuaire_rattache` ; un compte sans fiche est
  affiché « 🏷️ à rattacher » avec un accès au rattachement explicite dans
  `/annuaire/rattacher-compte` (il n'a ni fiche, ni profil, ni droit avant le
  rattachement). Le compte admin partagé de la Suite, hors Annuaire, est
  reconnu administrateur sans fiche (nom lu dans
  `FABSUITE_ADMIN_PARTAGE_USERNAME`, sinon `shared_admin.username` de
  `keycloak/config.json`) et ne voit jamais cet état. Un même contrôle de
  configuration sert au bandeau, à la page Annuaire, à l'écran de rattachement
  et à la liste des comptes à rattacher ; il est évalué à chaque rendu, donc
  une session SSO ouverte avant l'ajout du contrôle est reconnue sans
  reconnexion. Une fiche archivée ne capte plus de compte Keycloak. Les profils
  à cases et les droits restent dans l'Annuaire de FabHome et ne sont jamais
  modifiés par la connexion.
- **FabTrack** : quand le SSO est configuré, la session dit qui agit. Dans la
  vue Missions, le sélecteur manuel de préparateur est masqué et une nouvelle
  étape porte le nom lisible du compte Keycloak dans `auteur_nom` (instantané),
  avec `identite_cle` = `sub` et `identite_nom` = nom affiché. Les anciennes
  étapes gardent leurs valeurs et ne sont jamais réécrites. Sans SSO, le
  sélecteur reste visible et fonctionne comme avant. Les postes de comptoir et
  les consommations gardent leur fonctionnement.
- **PretGo** : chaque prêt écrit la trace d'auteur (`modifie_par_cle` = `sub`
  ou clé de la personne déclarée sur un poste, `modifie_par_nom` = nom lisible,
  plus les colonnes de poste) dès sa création, puis à chaque modification,
  retour ou prolongation. Les prêts antérieurs gardent leur historique et ne
  sont jamais réécrits. Les postes de comptoir et leurs traces restent
  inchangés.
- **FabBoard** : elle n'a aucune colonne d'auteur ou de « modifié par » à
  alimenter ; aucune n'est inventée. La session OIDC ouvre les mêmes pages
  d'administration et réglages que le compte local, et le dashboard TV reste
  public en lecture.
- **FabInventory** : ses routes historiques `/admin/login` et `/admin/logout`
  restent en place ; le socle commun les utilise via son enveloppe, sans
  dupliquer le protocole. La session reçoit `auth_epoch` et `last_activity`
  comme pour la connexion locale, l'audit `login_sso` est journalisé avec le nom
  affiché et le `sub`, et les traces d'écriture existantes
  (`created_by`/`created_by_identifiant`, journal d'audit) reçoivent l'auteur
  depuis la session OIDC (`auteur_courant()`). Les rôles locaux et le portail
  professeur gardent leur comportement.
- **Annuaire FabHome et comptes Keycloak** : l'écran Annuaire lit la liste des
  comptes du realm dans l'API Admin Keycloak **en lecture seule**, avec le
  compte de service `console_admin` de `keycloak/config.json` monté en lecture
  seule dans FabHome (`FABSUITE_KEYCLOAK_DIR`, copie mémoire par l'entrypoint).
  Aucune création, modification ni suppression de compte n'est faite depuis
  FabHome. Chaque fiche porte un champ « Compte Keycloak » (recherche,
  rattachement, détachement) ; `keycloak_sub` est unique et `keycloak_username`
  sert à l'affichage, avec migration dans la chaîne schéma existante. Les
  personnes extérieures sans compte restent listées. La fiche affiche le profil
  et les droits qui en découlent. Si Keycloak ne répond pas, l'écran reste
  lisible, les rattachements enregistrés s'affichent et l'édition du
  rattachement est désactivée avec une explication. Le mode simulé
  (`FABSUITE_KEYCLOAK_COMPTES_MODE=simule`) permet les tests sans vrai Keycloak.
- **Compte local de secours** : il ne s'ouvre que si Keycloak ne répond pas
  (état `secours` de `fabsuite_core/sso_mode.py`, bandeau « Mode secours »).
  Quand Keycloak répond, la page de connexion locale est masquée et il n'est
  jamais un choix par défaut. Après un refus SSO réel (state, nonce, jeton,
  échange ou refus du fournisseur), la page « La connexion SSO n'a pas
  abouti » propose de relancer la connexion et d'utiliser la connexion locale
  de secours ; celle-ci reste accessible pendant 15 minutes, sans jamais
  s'ouvrir sur une simple URL forgée. La déconnexion ne renvoie vers Keycloak
  qu'en état `sso` ; en mode secours, elle reste locale pour ne pas bloquer
  l'utilisateur.
- **Contrôle de santé** : il demande l'émetteur et les paires
  client/secret/retour des cinq applications (seize valeurs,
  `fabsuite_health.OIDC_REQUIRED`), et le formulaire de santé du GUI affiche
  les mêmes champs sans jamais réafficher un secret.
- Le compte partagé `admin` du realm `fabsuite` reste le compte des
  applications. Les routes publiques des cinq applications ne changent pas, et
  aucun secret n'est journalisé ni affiché.

## Connexion des cinq applications

Depuis la décision du 24 décembre 2026, **toute la FabLab Suite passe par
Keycloak, même à la première connexion**. Quand Keycloak est configuré et
joignable (état `sso`), `/admin/login` n'affiche que le bouton « Se connecter
avec FabDesk (Keycloak) » : le formulaire local `admin` / `1234` n'est plus
proposé. Un lien discret « Keycloak indisponible ? » (`?secours=1`) permet de
l'ouvrir volontairement ; un POST local sans ce lien est redirigé vers
`/oidc/login`. Si Keycloak ne répond pas (état `secours`), le formulaire local
revient automatiquement avec un bandeau et un badge « Mode secours ». Sans
configuration OIDC (état `local`), la page affiche « Keycloak non configuré »
avec une explication et le formulaire de secours si un compte local est réglé,
sinon la marche à suivre pour le régler. Le compte local n'est plus créé avec
`1234` ; une base existante garde son empreinte et un ancien compte encore sur
`1234` doit changer son mot de passe à la connexion locale.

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
  À la création, si aucun mot de passe n'est fourni (champ « Mot de passe initial
  du compte partagé admin » vide et `ADMIN_PASSWORD` absent), il démarre avec
  **`1234`** et l'action exigée **« Mettre à jour le mot de passe »**
  (`requiredActions: ["UPDATE_PASSWORD"]`, mot de passe temporaire) : la première
  connexion impose donc d'en choisir un autre. Si `ADMIN_PASSWORD` ou le champ du
  lanceur est renseigné, c'est ce mot de passe qui sert, **sans changement imposé**,
  sauf s'il vaut `1234` : il reste alors temporaire avec changement imposé.
  Réinstaller ne change pas un compte existant : seul « Changer le mot de passe
  partagé (admin) » génère un nouveau mot de passe aléatoire, affiché une seule
  fois, sans changement imposé. `1234` n'est jamais un mot de passe local
  d'application : le compte de secours local se règle dans le lanceur ou avec
  `suite_admin.py`.

Aucune lecture de `config.json` au terminal n'est nécessaire : tout se fait
par les boutons de la carte.

## Mode simple par version (interface v2.68)

Keycloak reste unique et partagé (`~/fablab-suite/keycloak`, realm `fabsuite`,
5 clients, émetteur `https://keycloak.mawheart.fr/realms/fabsuite`). Le mode
simple branche les applications de la version choisie : pour la bêta il appelle
`fabsuite_keycloak.py --base ~/fablab-suite/keycloak --env-file
~/fablab-suite-beta/.env app-env ...`. Les secrets sont écrits dans le `.env`
bêta seulement et les URL de retour/déconnexion bêta s'ajoutent aux cinq
clients sans retirer celles de la stable. « Compte admin local » ne coupe
OIDC que pour la version choisie. La modale avancée ne saisit plus domaine,
exposition ni SSO (résumé en lecture + lien vers le mode simple) ; les boutons
de réparation Keycloak restent disponibles.

## Mode simple : un seul bouton (interface v2.66)

Le mode simple pose trois étapes sans jargon. Le choix « Un compte pour tout le
monde (recommandé) » est coché par défaut ; il correspond à Keycloak et au
compte partagé des cinq applications. Le récapitulatif montre trois lignes :
**Service de connexion**, **Applications branchées** et **Premier compte**.

Le bouton unique (« Installer et préparer la connexion », « Mettre à jour et
préparer la connexion », « Préparer la connexion » ou « Tout est prêt »)
enchaîne côté serveur :

1. installation ou mise à jour de la suite si besoin ;
2. installation, démarrage et réparation de Keycloak et de sa base PostgreSQL ;
3. branchement des cinq applications (émetteur OIDC, secrets et URL de retour
   côté serveur, puis redémarrage de la suite) ;
4. création du premier compte administrateur dans le realm `fabsuite`, ou
   réutilisation du compte admin partagé `admin` s'il existe déjà.

`simple_plan()` indique `keycloak_ready`, `apps_connected`,
`first_account_ready`, le nom du premier compte et l'état du service de
connexion. Le mot de passe d'un compte nouvellement créé n'est affiché qu'une
fois dans la fenêtre de résultat (bouton **Copier**), puis effacé ; il n'est
jamais écrit dans le journal. Si une étape échoue, le message dit en français
simple ce qui a bloqué et quoi faire, sans jargon. Le compte admin local de
chaque application reste l'issue de secours : la suite reste utilisable même
si le service de connexion ne démarre pas.

## Ce que fait la carte « Service de connexion (Keycloak) » (vue Connexion)

La carte est rangée dans la vue **Connexion** du mode avancé. Les boutons
**Sauvegarder** et **Restaurer** de la connexion sont dans la vue
**Sauvegardes** (carte « Sauvegarde de la connexion »).

| Commande GUI | Effet |
| --- | --- |
| Rafraîchir | Lit l'état : arrêté, en démarrage, prêt ou erreur |
| Installer | Démarre Keycloak et PostgreSQL, crée le realm `fabsuite`, les cinq clients et le compte `admin`, puis affiche **une seule fois** son mot de passe |
| Réinstaller | Recrée les conteneurs sans supprimer les volumes ni les secrets |
| Démarrer / Arrêter | Démarre ou arrête les deux conteneurs |
| Réparer | Réapplique le compose (`KC_HOSTNAME`, `KC_HOSTNAME_ADMIN`, `KC_PROXY_HEADERS`), recrée le conteneur si besoin, règle le `frontendUrl` du realm (public si domaine réglé), la localisation française et les URL de retour et de déconnexion des cinq clients (locales + publiques), puis vérifie les secrets, sans changer les mots de passe |
| Changer le mot de passe partagé (admin) | Génère un nouveau mot de passe pour `admin` (applications), affiché une seule fois ; la console reste sur `kcadmin` |
| Afficher / Copier le mot de passe de la console | Lit le mot de passe de `kcadmin` dans `config.json` sur le serveur et l'affiche ou le copie, sans journaliser |
| Réinitialiser le mot de passe de la console | Change le mot de passe de `kcadmin` (realm `master`) via l'API Admin, l'affiche une seule fois, sans toucher au realm `fabsuite`, aux clients ni au compte partagé |
| Sauvegarder | Exporte la base PostgreSQL (`base.sql`) et le realm (`realm-export.json`) dans la sauvegarde de la suite |
| Restaurer | Rejoue la base puis le realm depuis la sauvegarde de la suite |
| Mettre à jour | Télécharge la version d'image demandée et redémarre en gardant les volumes |
| Journal récent | Affiche les dernières lignes du conteneur Keycloak |
| Basculer | Enregistre un Keycloak existant (URL, realm, client, secret envoyé par stdin, jamais journalisé) |
| Brancher les applications | Enregistre l'émetteur OIDC saisi (local par défaut ou public), règle `frontendUrl`, les URL de retour de l'hôte local et les environnements de FabHome, FabTrack, PretGo, FabBoard et FabInventory, sans afficher le secret ; redémarrer les cinq applications ensuite |

## Realm et clients

- Realm : `fabsuite`, interface en français par défaut
  (`internationalizationEnabled`, `supportedLocales` = `fr`, `defaultLocale`
  = `fr`) : pages de connexion et de déconnexion en français, réappliquées par
  Réparer et la réinstallation.
- Un client confidentiel par application : `fabhome`, `fabtrack`, `pretgo`,
  `fabboard`, `fabinventory`. Secrets générés et conservés dans
  `keycloak/config.json` (droits 0600), jamais réaffichés.
- URL de retour locales en HTTP sur les ports actuels
  (`http://localhost:<port>/oidc/callback` et `http://127.0.0.1:<port>/oidc/callback`),
  plus `http://<FABSUITE_LOCAL_IP>:<port>/oidc/callback` pour l'essai par l'IP ou
  le nom du serveur, plus `https://<app>.<domaine>/oidc/callback` quand
  `FABSUITE_DOMAINE` est réglé.
- URL de retour après déconnexion déclarées sur chaque client
  (`post.logout.redirect.uris`) : les origines de l'application
  (`http://localhost:<port>/`, `http://127.0.0.1:<port>/`,
  `http://<FABSUITE_LOCAL_IP>:<port>/`, `https://<app>.<domaine>/`).
  Après déconnexion, le socle OIDC commun envoie `id_token_hint` et
  `post_logout_redirect_uri` (origine de l'application) : Keycloak ferme la
  session et renvoie automatiquement sur la page de l'application. En mode
  secours (Keycloak arrêté), la déconnexion reste locale.
- **Console Keycloak depuis FabHome** : une session admin voit un bouton
  « Console Keycloak » dans l'en-tête du lanceur et de l'Annuaire (absent pour
  les autres). Son adresse est déduite de l'issuer OIDC actif (ou de
  `keycloak/config.json`), sans valeur codée en dur : elle suit donc le
  passage à l'issuer public.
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
  --issuer http://192.168.1.65:8080/realms/fabsuite \
  --apps fabhome,fabtrack,pretgo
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

Le 21 décembre 2026, la configuration réelle de `servlefchr` a été vérifiée après
réparation : Keycloak 26.0.8 lancé avec `KC_HOSTNAME=https://keycloak.mawheart.fr`,
`KC_HOSTNAME_ADMIN=http://192.168.1.65:8080` et `KC_PROXY_HEADERS=xforwarded` ;
la découverte publique et locale annonce l'émetteur public
`https://keycloak.mawheart.fr/realms/fabsuite` et des points de terminaison HTTPS ;
la page de connexion publique (client `fabhome`, PKCE, URL de retour publique)
répond 200 ; la console locale `/` → `/admin/` → `/admin/master/console/`
répond 200 ; les cinq clients déclarent l'URL de retour publique et l'origine
publique de déconnexion en plus des URL locales et bêta ; les cinq apps bêta
ont été relancées avec `FABSUITE_OIDC_ISSUER=https://keycloak.mawheart.fr/realms/fabsuite`
et redirigent `/oidc/login` vers Keycloak public, tout en répondant 200 sur leurs
ports locaux ; les cinq conteneurs stables n'ont pas été recréés. Ce même 21
décembre, un ancien compose sans `KC_HOSTNAME_ADMIN` était encore détecté comme
obsolète par le module et corrigé par « Réparer ». La soumission réelle d'un mot
de passe sur la page de connexion publique et le parcours SSO complet des apps
stables restent à faire par Steven.

Le parcours OIDC des cinq applications est couvert par des tests simulés
(faux fournisseur, sonde de mode). Sur la bêta de `servlefchr` (ports 5680 et
5690), un essai réel du 20 décembre 2026 a connecté un compte jetable du realm
`fabsuite` sur FabBoard et FabInventory : `/admin/login` a redirigé vers
`/oidc/login`, le callback Keycloak a ouvert la session (`/parametres` sur
FabBoard, `/admin/` sur FabInventory), la déconnexion a renvoyé vers Keycloak,
et l'audit `login_sso` de FabInventory a porté le nom affiché et le `sub` du
compte. Le compte jetable a été supprimé après l'essai. Le mode secours a été
essayé sur les deux applications pendant un arrêt bref du Keycloak partagé :
bandeau « Mode secours » et formulaire local affichés, puis retour automatique
en mode SSO au redémarrage ; les écrans ont été capturés dans un Chromium
headless. Un essai réel de l'étape 4 sur FabHome (bêta, commit `bf4f564`) a
ensuite créé un compte Keycloak jetable par l'API Admin, vérifié l'avertissement
« compte sans personne rattachée » à la connexion SSO, créé une personne
jetable dans l'Annuaire, rattaché le compte par l'écran, lu sur la fiche et
l'API le profil `Lecteur` et les droits qui en découlent, confirmé par l'audit
qu'une seconde connexion SSO retrouvait la fiche par `sub`, détaché le compte,
puis supprimé la personne et le compte jetables et contrôlé leur absence. La
première installation bêta a révélé un ordre `chmod`/`chown` incorrect dans le
point d'entrée FabHome (absence de `CAP_FOWNER`), corrigé par la PR #458. Les
captures de l'étape 4 sont des rendus Chromium headless locaux en mode simulé et
Keycloak injoignable ; aucun clic dans un vrai navigateur n'a été fait pour ces
écrans. L'essai n'a pas retesté FabTrack et PretGo, ni l'attribution des étapes,
prêts et checklists, le compte `admin` partagé ni la bascule vers l'URL
publique : ces points restent à vérifier sur la machine.
