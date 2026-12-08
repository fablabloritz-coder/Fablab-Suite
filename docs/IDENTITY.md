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
  première connexion. Le mot de passe est stocké haché dans
  `admin_auth.json`.
- **Porte 2 — le SSO Keycloak** (plus tard) : la personne se connecte chez le
  fournisseur d'identité, qui confirme qui elle est.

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

Les historiques existants qui ne stockent qu'un nom libre — les prêts de
Fabtrack notamment — restent lisibles tels quels. Rien n'est supprimé ni
renommé : ils seront rattachés à un identifiant au fur et à mesure des pièces
suivantes.

Conséquence pour Fabtrack : quand le SSO est configuré, le choix manuel du
préparateur devient inutile — c'est la session qui dit qui agit — et le
sélecteur disparaît. Sans SSO, il reste visible et fonctionne exactement comme
aujourd'hui.

## 4. La passerelle de secours, permanente

Le formulaire de connexion local reste **toujours** disponible, même si le
fournisseur SSO est injoignable, mal configuré ou simplement absent. Le SSO est
désactivé par défaut : sans configuration, rien ne change et **aucun démarrage
d'application ne peut échouer faute de Keycloak**. La connexion locale est la
voie de secours officielle, pas un pis-aller temporaire.

## 5. Où cela vit dans le code

Le socle est un module partagé, `fabsuite_core/identity.py`, dont chaque
application embarque une **copie identique** (comme les autres modules de
`fabsuite_core` ; un test vérifie que les copies ne divergent pas).

Il expose :

- `current_identity()` — le nom affiché, les initiales, l'avatar, l'identifiant
  stable et la source ;
- `is_authenticated()` — vrai ou faux ;
- `require_authenticated` — la garde des écritures ;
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

Le sélecteur est branché dans **les cinq applications** : FabHome, Fabtrack,
FabBoard, PretGo et FabInventory. Sur l'affichage public de FabBoard (la TV du
couloir), il n'apparaît pas tant que personne n'est connecté : une plaque
« Se connecter » n'y a rien à faire. Dans FabInventory, le composant réutilise
les routes historiques `/admin/login` et `/admin/logout` : seule la sortie du
sélecteur passe par un alias qui redirige vers `/admin/logout`, pour ne pas
dupliquer le traitement de déconnexion.

## 6. Ce qui reste ouvert

- Relier les écritures de chaque application au compte (identifiant stable +
  nom affiché, voir « Qui a fait quoi »).
- Permettre un jour de déposer un avatar depuis l'interface, et de le stocker
  proprement (le fichier manuel reste le repli).

Ne sont pas au programme : les rôles, les groupes, les droits fins, ou le
remplacement du formulaire de connexion actuel.
