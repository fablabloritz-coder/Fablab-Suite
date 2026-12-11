# L'identité dans la FabLab Suite

Ce document est le contrat commun à toutes les applications (FabHome, Fabtrack,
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

- **Porte 1 — le compte local** (ce qui fonctionne aujourd'hui) : un compte
  `admin` / `1234` créé au premier démarrage, mot de passe à changer à la
  première connexion. Le mot de passe est stocké haché dans `admin_auth.json`
  (ou dans la table `admin_users` pour FabInventory).
- **Porte 2 — le SSO Keycloak** (configurable) : la personne se connecte chez
  le fournisseur d'identité, qui confirme qui elle est. Les trois états de
  connexion sont décrits au §4.

Les deux portes écrivent le même état dans la session, avec la clé historique
`admin_logged_in` conservée : une session ouverte avant ce chantier reste
valide, et aucune application n'a besoin de savoir par quelle porte la personne
est entrée. Aucun module de la suite n'importe Keycloak ni ne dépend de lui :
le fournisseur pourra changer sans toucher aux applications.

## 3. Lecture libre, écriture authentifiée

- **Lire ne demande jamais de connexion.** Fabtrack public, l'affichage TV de
  FabBoard, les pages consultables de PretGo, les plannings, les listes :
  tout reste accessible à un visiteur anonyme, exactement comme aujourd'hui.
  Aucune page publique existante ne doit se mettre à exiger une connexion.
- **Modifier demande une identité authentifiée.** Pages d'administration,
  API qui écrivent, imports, suppressions : elles passent par la garde
  commune `require_authenticated`. Sans connexion, une page renvoie vers le
  formulaire de connexion et une API répond `401` en JSON.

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

Les traces de Fabtrack (consommation, étape de mission, mouvement de stock)
désignent un préparateur choisi dans le référentiel, pas la session : elles
n'ont pas d'identifiant stable de `current_identity()` et restent en l'état.
Les rattacher demande de trancher entre « la session remplace le sélecteur » et
« le préparateur reçoit une identité stable » (P60).

Conséquence pour Fabtrack : quand le SSO est configuré, le choix manuel du
préparateur devient inutile — c'est la session qui dit qui agit — et le
sélecteur disparaît. Sans SSO, il reste visible et fonctionne exactement comme
aujourd'hui.

## 4. Trois états : local, SSO, secours

Le mode de connexion n'est pas un réglage à choisir : il découle de la
configuration OIDC et de la réponse du fournisseur. `fabsuite_core/sso_mode.py`
expose l'état courant, identique dans les cinq applications.

| État | Quand | Connexion locale (`/admin/login`) | Bandeau |
|---|---|---|---|
| **local** | Aucune configuration OIDC | Comme aujourd'hui : formulaire local | Aucun |
| **sso** | Configuration complète et fournisseur qui répond | Masquée : toute visite (GET ou POST) redirige vers `/oidc/login` | Aucun |
| **secours** | Configuration présente, fournisseur injoignable | De nouveau ouverte : formulaire local | « Mode secours » en haut du gabarit commun |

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
- Si le mode est `sso` et que le mot de passe du compte local est encore celui
  d'usine, le journal et `/api/fabsuite/health` (et la page `/sante` de
  FabInventory) le disent en clair. Rien n'est bloqué ni forcé : la porte de
  secours doit rester utilisable le jour où le fournisseur tombe.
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
logique d'environnement que le reste de la suite.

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
- `initiales(nom)` — le calcul des initiales, réutilisable par l'interface.

Le **sélecteur de profil** (pièce 3) vit à côté, dans `fabsuite_core/profile.py`
avec son gabarit, son CSS et son JS, également copiés à l'identique. Il affiche
en haut à gauche une pastille, le nom affiché et un menu (« Se connecter » sans
session ; le nom, « Changer de profil » et « Se déconnecter » avec une session).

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

Le sélecteur est branché dans **les cinq applications** : FabHome, Fabtrack,
FabBoard, PretGo et FabInventory. Sur l'affichage public de FabBoard (la TV du
couloir), il n'apparaît pas tant que personne n'est connecté : une plaque
« Se connecter » n'y a rien à faire. Dans FabInventory, le composant réutilise
les routes historiques `/admin/login` et `/admin/logout` : seule la sortie du
sélecteur passe par un alias qui redirige vers `/admin/logout`, pour ne pas
dupliquer le traitement de déconnexion.

## 6. Ce qui reste ouvert

- Relier au compte les écritures qui ne portent encore aucun auteur
  (notamment FabHome et FabBoard), et trancher le cas des traces de Fabtrack
  qui désignent un préparateur du référentiel (voir « Qui a fait quoi »).
- Permettre un jour de déposer un avatar depuis l'interface, et de le stocker
  proprement (le fichier manuel reste le repli).

Ne sont pas au programme : les rôles, les groupes et les droits fins. Le
formulaire de connexion local, lui, n'est pas supprimé : il est masqué en mode
SSO et redevient la porte d'entrée en mode secours (§4).
