# L'identité dans la FabLab Suite

Ce document est le contrat commun à toutes les applications (FabHome, FabTrack,
FabBoard, PretGo, FabInventory). Il dit ce qu'est une identité, ce que veut dire
« connecté », et ce qui est permis sans être connecté. En cas de doute dans une
application, c'est ce texte qui tranche.

## 1. Ce qu'est une identité

Une identité répond à une seule question : **qui agit en ce moment ?** Elle
porte quatre informations, et rien d'autre :

| Information | Définition | Exemple |
|---|---|---|
| **Nom affiché** | Le nom lisible choisi par la personne, ou son adresse e-mail à défaut, ou `admin` pour l'ancien compte local | `Alice Fablab` |
| **Initiales** | Calculées à partir du nom affiché (première lettre du premier mot + première lettre du dernier) | `AF` |
| **Avatar** | Une image, si elle existe. **Facultatif** : par défaut il n'y en a pas | *(aucun)* |
| **Source** | D'où vient l'identité : `local`, `sso` ou `anonyme` | `local` |

Il n'y a **pas** de niveaux du type « visiteur / staff / administrateur ».
Avec le SSO, chaque personne aura son propre compte et sera de fait
administratrice de ces logiciels : afficher une hiérarchie serait faux et
inquiétant. Une seule distinction compte : authentifié ou non.

## 2. « Authentifié ou non »

Il existe deux portes d'entrée, et une seule notion à l'arrivée :

- **Porte 1 — le compte local de secours** : il n'est plus créé avec `1234` au
  premier démarrage. Son mot de passe est celui réglé dans le lanceur (carte
  compte de secours) ou avec `suite_admin.py`, stocké haché dans `admin_auth.json`
  (ou dans la table `admin_users` pour FabInventory). Une base existante garde
  son compte ; un ancien compte dont l'empreinte vérifie encore `1234` impose le
  changement à la connexion locale. Le drapeau « mot de passe par défaut »
  n'existe plus.
- **Porte 2 — le SSO Keycloak** (voie normale depuis le 24 décembre 2026) : la
  personne se connecte chez le fournisseur d'identité, qui confirme qui elle est.
  Même la première connexion passe par Keycloak. Les trois états de connexion
  sont décrits au §4.

Les deux portes écrivent le même état dans la session, avec la clé historique
`admin_logged_in` conservée : une session ouverte avant ce changement reste
valide, et aucune application n'a besoin de savoir par quelle porte la personne
est entrée. Aucun module de la suite n'importe Keycloak ni ne dépend de lui :
le fournisseur pourra changer sans toucher aux applications.

## 3. Lecture libre, écriture authentifiée

- **Lire ne demande jamais de connexion**, sauf les réglages réservés aux
  administrateurs de la suite : FabInventory (outil interne, toutes ses pages
  et API, hors `/admin/login`, parcours OIDC de connexion et fichiers
  statiques) et les paramètres de FabBoard (pages `/slides`, `/parametres`,
  `/medias`, `/test-api` et API de configuration : slides, widgets, layouts,
  réglages, rotation, couleurs, médias, sources, cache, menu de la semaine).
  **L'affichage TV de FabBoard reste public** : `/`, `/ecran/<n>`, la
  configuration minimale d'affichage `/api/display/config`, les slides
  publiées et les lectures des widgets restent accessibles sans compte, y
  compris le rafraîchissement automatique. FabTrack public, les pages
  consultables de PretGo, les plannings et les listes restent accessibles à un
  visiteur anonyme, exactement comme aujourd'hui.
- **Contrôle admin de la suite.** Les réglages de FabBoard passent par la
  garde commune `admin_required` complétée par le contrôle du rôle `admin` :
  compte local admin de la suite, session partagée d'un admin local ou compte
  Keycloak admin. Sans session, une page renvoie vers `/admin/login` et une API
  répond `401` en JSON ; une session authentifiée sans rôle admin reçoit `403`
  (page française « Accès refusé » ou JSON). Une session sans rôle est refusée
  par défaut.
- **Modifier demande une identité authentifiée.** Pages d'administration,
  API qui écrivent, imports, suppressions : elles passent par la garde
  commune `require_authenticated`. Sans connexion, une page renvoie vers le
  formulaire de connexion et une API répond `401` en JSON.

**Les exports CSV/PDF sont branchés sur la politique d'accès admin.** Tous les
téléchargements CSV/PDF des applications — y compris les exports FabTrack
(`/api/export/csv`, `/api/export/depassements.csv`, `/api/export/stats.csv`,
`/missions/api/history/export`) et ceux de PretGo et FabInventory — relèvent de
l'action « Exporter les données depuis un écran (CSV, PDF) », classée « coché »
par défaut :

- en niveau **libre**, le téléchargement reste direct comme avant ;
- en niveau **coché** ou **verrouillé**, la fenêtre de confirmation demande le
  mot de passe administrateur, nomme l'action et rappelle que la session du
  poste reste ouverte ; une confirmation réussie déverrouille l'accès admin
  pour `FABSUITE_ADMIN_UNLOCK_MINUTES` (30 minutes par défaut), comme la
  connexion : la garde, les exports et le préflight le reconnaissent sans
  nouvelle demande à chaque navigation ou requête de fond. Le fichier est
  ensuite délivré avec un jeton court signé lié à l'action
  (`X-FabSuite-Access-Token`), ou directement pendant cette fenêtre de
  déverrouillage valide, sans quitter la page ;
- sans jeton, même en GET direct avec l'URL à la main, la route d'export refuse
  `403`, pour un administrateur connecté comme pour un visiteur anonyme. Un
  poste de comptoir n'ouvre aucun export.

La page `/export` de FabTrack reste une page publique, mais ses boutons
passent la confirmation admin. Les exports qui ne sont pas des fichiers
CSV/PDF (export JSON de configuration FabHome, export JSON de la tournée
PretGo, sauvegardes, impressions HTML de checklists) gardent leurs contrôles
existants ; FabBoard n'a pas d'export CSV/PDF à ce jour.

### Qui a fait quoi

Toute trace d'auteur — journal, historique, dernière modification, prêt —
s'écrit avec **deux colonnes**, jamais avec un nom seul :

| Colonne | Contenu |
|---|---|
| **Identifiant** | l'identifiant stable de `identity.current_identity().identifiant` : le `sub` du fournisseur SSO, sinon `admin` pour l'unique compte local |
| **Nom affiché** | le nom lisible au moment de l'action, conservé comme **instantané** |

L'identifiant est la seule clé de rapprochement : jamais un nom libre comme
clé, jamais une comparaison sur le nom. Deux personnes peuvent porter le même
nom, et une personne peut en changer. Le nom affiché reste figé dans
l'enregistrement : si la personne est renommée plus tard, l'historique garde ce
qu'elle s'appelait au moment de l'action — c'est voulu.

Depuis P59, deux traces suivent ce contrat :

- **FabInventory** — le journal d'audit (`audit_log.identifiant`, à côté de
  `username`) et l'historique des checklists
  (`checklist_runs.created_by_identifiant`, à côté de `created_by`) ;
- **PretGo** — le signalement de la liste rouge
  (`liste_rouge.ajoute_par_identifiant`, à côté de `ajoute_par`).

Les enregistrements antérieurs gardent leur nom et un identifiant vide : ils
restent lisibles tels quels et ne sont jamais réécrits.

Les traces de FabTrack (consommation, étape de mission) enregistrent désormais
deux choses en plus du préparateur choisi dans le référentiel : `identite_cle`
avec `identite_nom` (la clé stable et le nom figé de la personne déclarée sur
un poste, sinon de la session) et `poste_id` avec `poste_nom` (d'où l'action
est partie). Le préparateur du référentiel reste une référence métier.
Les traces antérieures gardent des chaînes vides et ne sont jamais réécrites.

Conséquence pour FabTrack (appliquée depuis la version 2.32.0) : quand le SSO
est configuré, le choix manuel du préparateur devient inutile — c'est la
session qui dit qui agit — et le sélecteur disparaît de la vue Missions. Une
étape ajoutée porte alors le nom lisible du compte Keycloak dans `auteur_nom`
(instantané), avec `identite_cle` = `sub` et `identite_nom` = nom affiché. Sans
SSO, le sélecteur reste visible et fonctionne exactement comme aujourd'hui.

Dans PretGo (version 1.39.0), chaque prêt écrit la trace d'auteur dès sa
création puis à chaque modification, retour ou prolongation : `modifie_par_cle`
reçoit le `sub` du compte Keycloak (ou la clé de la personne déclarée sur un
poste) et `modifie_par_nom` le nom lisible, accompagnés des colonnes de poste.
Les prêts antérieurs gardent leurs valeurs et ne sont jamais réécrits.

## 4. Trois états : local, SSO, secours

Le mode de connexion n'est pas un réglage à choisir : il découle de la
configuration OIDC et de la réponse du fournisseur. `fabsuite_core/sso_mode.py`
expose l'état courant, identique dans les cinq applications.

| État | Quand | Connexion locale (`/admin/login`) | Bandeau |
|---|---|---|---|
| **local** | Aucune configuration OIDC | Badge « Keycloak non configuré » et explication ; formulaire local si un compte de secours est réglé, sinon message pour le régler | Aucun |
| **sso** | Configuration complète et fournisseur qui répond | Seul le bouton « Se connecter avec FabDesk (Keycloak) » est affiché. Le formulaire local n'est pas proposé ; le lien discret « Keycloak indisponible ? » (`?secours=1`) l'ouvre volontairement. Un POST local sans secours redirige vers `/oidc/login` | Aucun |
| **secours** | Configuration présente, fournisseur injoignable | Formulaire local affiché automatiquement, avec message clair | Bandeau et badge « Mode secours » en haut du gabarit commun |

Ce que ces états ne changent pas : le reste des pages d'administration, les
routes publiques, les droits, les rôles, le mot de passe local et les données.
Seule la page de connexion locale disparaît en mode SSO — les pages de gestion
restent identiques.

- La vérification est automatique, sans bouton à cliquer : découverte
  `/.well-known/openid-configuration` avec un délai de 2 s, résultat gardé
  30 s, exécutée en arrière-plan. Une page ne bloque jamais sur le fournisseur
  et un échec réseau ne produit jamais d'erreur 500 : au pire, mode secours.
- Le bandeau disparaît de lui-même au contrôle suivant, quand le fournisseur
  répond de nouveau.
- Il n'existe plus de mot de passe local d'usine : le compte de secours est
  celui réglé par le lanceur ou `suite_admin.py`, et la santé ne signale plus
  de « mot de passe par défaut » en mode SSO. Une base existante dont l'empreinte
  locale vérifie encore `1234` force le changement à la connexion locale, jamais
  une session ouverte sans changement.
- Les **cinq** applications ont leur parcours `/oidc/login` : FabInventory l'a
  reçu en P58, donc le masquage y est identique aux quatre autres. Sa
  déconnexion ne renvoie vers le fournisseur qu'en mode `sso` ; en mode secours,
  elle reste locale, sinon un fournisseur muet empêcherait de sortir.

### Revenir au mode local

Retirer la configuration OIDC suffit : `FABSUITE_OIDC_ENABLED` à `0` (ou
supprimée), ou l'un des trois champs obligatoires absent. Au démarrage suivant
l'état est `local` et tout fonctionne comme avant, sans autre changement. Les
variables sont celles documentées dans `fabsuite_core/oidc.py` —
`FABSUITE_OIDC_ISSUER`, `FABSUITE_OIDC_CLIENT_ID`, `FABSUITE_OIDC_REDIRECT_URL`,
et facultativement `..._CLIENT_SECRET` et `..._ADMIN_GROUP` — donc la même
logique d'environnement que le reste de la suite. Pour FabHome, FabTrack, PretGo,
FabBoard et FabInventory, les cinq applications branchées sur Keycloak,
`..._ADMIN_GROUP` est vide : Keycloak ne porte aucun rôle et tout compte du
realm ouvre la session ; pour FabHome, la fiche et le profil de l'Annuaire sont
rattachés en lecture seule par le compte Keycloak explicitement lié (`sub`), un
compte sans personne rattachée n'ayant ni profil ni droit ; FabInventory trace l'auteur de ses
écritures et de son audit depuis la session (`sub` et nom affiché), et le
compte admin local — compte admin partagé de la suite (`suite_admin_username`) —
reste le secours quand le fournisseur ne répond pas. Ce compte local est
reconnu administrateur sans fiche Annuaire ; Keycloak reste la connexion des
personnes et les deux servent seulement à entrer dans le logiciel et à accéder
à ses fonctions (aucun doublon de compte admin local, voir README FabInventory). Les règles
OIDC elles-mêmes vivent dans un seul module partagé,
`fabsuite_core/oidc_routes.py`, copié à l'identique dans les cinq applications
et contrôlé par `tests/contract_fabsuite.py`.

## 5. Où cela vit dans le code

Le socle est un module partagé, `fabsuite_core/identity.py`, dont chaque
application embarque une **copie identique** (comme les autres modules de
`fabsuite_core` ; un test vérifie que les copies ne divergent pas).

Il expose :

- `current_identity()` — le nom affiché, les initiales, l'avatar, l'identifiant
  stable et la source ;
- `is_authenticated()` — vrai ou faux ;
- `require_authenticated` — la garde des écritures ;
- `auteur_courant()` — le couple `(identifiant, nom affiché)` à figer dans une
  trace d'écriture ;
- `poste.py` — les postes de comptoir, décrits au §6 (registre, cookies,
  garde des écritures réversibles, `auteur_trace()`) ;
- `initiales(nom)` — le calcul des initiales, réutilisable par l'interface.

Le **sélecteur de profil** (pièce 3) vit à côté, dans `fabsuite_core/profile.py`
avec son gabarit, son CSS et son JS, également copiés à l'identique. Il affiche
en haut à gauche une pastille, le nom affiché et un menu (« Se connecter » sans
session ; le nom, « Changer de profil » et « Quitter le poste » avec une session).

L'avatar est une image **déposée à la main** dans
`static/avatars/<identifiant>.png`, `.jpg` ou `.webp` : l'identifiant est
`admin` pour le compte local, le `sub` du fournisseur pour une session SSO.
Sans image, la pastille affiche les initiales dans une couleur stable dérivée de
l'identifiant — même personne, même couleur dans toutes les applications.
L'envoi d'image depuis l'interface viendra plus tard.

Le **mode de connexion** (pièce P57) vit à côté, dans
`fabsuite_core/sso_mode.py`, avec son bandeau `templates/fabsuite_sso/bandeau.html`,
les deux copiés à l'identique. Il enregistre un blueprint qui masque la page de
connexion locale en mode SSO et fournit `fs_sso` aux gabarits ; les applications
l'installent avant leur garde d'authentification (voir §4).

Le sélecteur est branché dans **les cinq applications** : FabHome, FabTrack,
FabBoard, PretGo et FabInventory. Sur l'affichage public de FabBoard (la TV du
couloir), il n'apparaît pas tant que personne n'est connecté : une plaque
« Se connecter » n'y a rien à faire. Dans FabInventory, le composant réutilise
les routes historiques `/admin/login` et `/admin/logout` : seule la sortie du
sélecteur passe par un alias qui redirige vers `/admin/logout`, pour ne pas
dupliquer le traitement de déconnexion.

« Quitter le poste » ferme toujours la session côté serveur et le cookie
partagé, mais la page en cours reste affichée : un bandeau confirme que le poste
est verrouillé et que la session est fermée, et le menu repasse en non connecté
avec un lien Connexion qui revient sur la même page après reconnexion. En SSO
actif, la fin de session du fournisseur FabDesk reste une redirection vers le
fournisseur.

« Changer de profil » sert à changer de compte. Il ferme la session locale et,
en SSO actif et joignable, passe par la fin de session du fournisseur FabDesk
(`id_token_hint` et retour sur l'origine de l'application). L'application
reprend ensuite sur l'écran de connexion avec `prompt=login` : le bouton
FabDesk force la saisie d'un compte et ne reconnecte pas silencieusement le
compte précédent. Sans fournisseur joignable (mode local ou secours), il revient
directement au formulaire de connexion local.

## 6. Postes de comptoir

Un poste de comptoir est un ordinateur partagé — comptoir des prêts, poste
atelier — déclaré une fois par un administrateur depuis le centre de contrôle.
Il ouvre ensuite FabTrack et PretGo sans mot de passe.

- **Un registre unique**, `comptoir/postes.json`, partagé par FabTrack et
  PretGo (monté en lecture seule). Il porte l'identifiant stable, le nom du
  poste, son secret et la date de révocation. Un poste révoqué perd l'accès à
  la requête suivante : le registre est relu dès que le fichier change.
- **Deux cookies par application** (`fabsuite_poste_<app>` et
  `fabsuite_poste_personne_<app>`). Le premier est durable (365 jours) : le
  poste ne redemande plus son lien d'activation. Le second est un cookie de
  session : la personne déclarée tombe à la fermeture du navigateur ou au
  changement de jour.
- **Un poste ne crée ni ne prolonge jamais de session administrateur.** Il ne
  pose pas `admin_logged_in` et ne touche pas à
  `FABSUITE_SESSION_IDLE_MINUTES` (1440 minutes pour les comptes normaux). Sur
  un poste, seules les écritures réversibles passent ; le panneau admin, les
  suppressions, les réglages et les exports protégés exigent une connexion.
- **La personne déclarée n'est pas une preuve.** Elle dit qui elle est : un
  clic dans la liste des préparateurs pour FabTrack, un nom tapé pour PretGo.
  La trace enregistre la clé stable, le nom figé et le poste.
- **L'activation se fait par origine** : un cookie ne traverse pas deux ports,
  donc chaque application reçoit son lien (`:5555`, `:5000`). Un navigateur
  nettoyé redemande le lien une fois ; des données copiées d'un poste à
  l'autre sont traitées comme le même poste, d'où la révocation en un clic.
- **Indépendant du mode local/SSO.** Le poste n'est jamais comparé au compte
  `admin` : le jour où chaque poste a son propre compte SSO, la couture est le
  cookie de poste.

Code : `fabsuite_core/poste.py` (copie identique dans les cinq applications),
`comptoir_admin.py` (écriture du registre, appelé par le centre de contrôle),
et la carte « Postes de comptoir » du centre de contrôle, en mode avancé.

## 7. Ce qui reste ouvert

- Relier au compte les écritures qui ne portent encore aucun auteur
  (notamment FabHome et FabBoard), et trancher si le préparateur choisi dans
  FabTrack doit disparaître au profit de la personne déclarée (voir « Qui a
  fait quoi »).
- Permettre un jour de déposer un avatar depuis l'interface, et de le stocker
  proprement (le fichier manuel reste le repli).

Ne sont pas au programme : les rôles, les groupes et les droits fins. Le
formulaire de connexion local, lui, n'est pas supprimé : il est masqué en mode
SSO et redevient la porte d'entrée en mode secours (§4).
