# FabHome — Page d'accueil personnalisée

Page d'accueil web auto-hébergée avec **interface d'administration graphique**.
Remplace avantageusement Homepage (gethomepage.dev) sans avoir à toucher du YAML : tout se configure depuis le navigateur.

> **Monorepo** : FabHome est développé et publié dans [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite). Le dépôt racine fournit le déploiement Docker unifié, la CI, les tests de contrat et les notes de version des cinq applications.

## Fonctionnalités

- **Groupes de liens** organisés en grille responsive
- **Surveillance de statut** (pastille verte/rouge) pour vos services
- **Barre de recherche** (Google, DuckDuckGo, Bing, Startpage)
- **Horloge & date** en temps réel
- **Message d'accueil** personnalisé (Bonjour / Bon après-midi / Bonsoir)
- **Widget météo** via Open-Meteo (sans clé API)
- **Thème sombre / clair** + image de fond personnalisable
- **Sélecteur d'icônes** intégré (Bootstrap Icons, émojis, ou URL d'image)
- **Administration 100 % web** — aucun fichier de configuration à éditer

## Déploiement Docker

### Prérequis

- Docker + Docker Compose installés
- Port 3001 disponible (ou configurable via `FABHOME_PORT`)

### Lancement

```bash
cd ~/fabhome          # ou le dossier de votre choix
cp .env.example .env  # une seule fois
docker compose up -d --build
```

L'application est accessible à `http://<IP-SERVEUR>:3001`.

### Mise à jour

```bash
cd ~/fabhome
git pull --ff-only origin main
./deploy_safe.sh
```

Cette commande sécurise la MAJ : build, redemarrage, attente de healthcheck, logs automatiques en cas d'echec.

Si le script n'est pas executable :

```bash
chmod +x deploy_safe.sh
./deploy_safe.sh
```

### Arrêt / Relance / Redémarrage

```bash
docker compose stop       # Arrêter
docker compose start      # Relancer
docker compose restart    # Redémarrer
```

### Rebuild complet (sans perte de données)

```bash
docker compose down
docker compose up -d --build
```

## Utilisation

1. Ouvrir `http://<IP-SERVEUR>:3001` (Docker) ou `http://<IP-SERVEUR>:3000` (lancement Python direct) dans le navigateur
2. La page d'accueil est un **lanceur** : les quatre outils de la suite, les raccourcis web et l'alerte du jour (voir ci-dessous)
3. Le tableau de bord configurable reste disponible sur `/tableau-de-bord` ; son **engrenage** ouvre l'administration
4. **Onglet Groupes & Liens** : créer des groupes, ajouter des liens, les réordonner
5. **Onglet Widgets** : activer/désactiver horloge, recherche, météo, message d'accueil
6. **Onglet Apparence** : titre, thème sombre/clair, image de fond

## Lanceur (page d'accueil)

`/` affiche le lanceur : barre haute « Loritz'Labs » et date du jour, accueil
personnalisé, bandeau « ce qui presse aujourd'hui », tuiles des quatre outils
(PretGo, Fabtrack, FabBoard, FabInventory) puis raccourcis web. La page est
pensée pour 1440 px comme pour un téléphone (390 px).

**Intégration Pronote désactivée par défaut.** Le bandeau du jour lié à l'API
PretGo `/api/fabsuite/tournee` est masqué sans appel réseau, et le raccourci
Pronote n'est ni installé ni affiché (un raccourci déjà présent en base reste
conservé et masqué). Pour réactiver : `FABSUITE_PRONOTE_ENABLED=1` dans le
fichier d'environnement de la suite (`fabsuite-ubuntu.env` en stable, `.env` du
dossier bêta pour `servlefchr`) puis redémarrage de la suite.

**Bandeau du jour.** Il interroge PretGo en lecture seule
(`GET /api/fabsuite/tournee`, jeton `PRETGO_API_TOKEN`) et n'affiche qu'une
ligne : le nombre de prêts en retard, avec un bouton « Ouvrir PretGo ». Si
PretGo est injoignable ou que l'API n'est pas configurée, le bandeau
disparaît : aucune erreur n'est montrée, le reste de la page reste utilisable.
L'appel est borné par `FABHOME_PRETGO_TIMEOUT` (1,5 s par défaut) et mis en
cache `FABHOME_PRETGO_CACHE_TTL` secondes (60 par défaut). Aucune donnée
périmée n'est réutilisée.

| Variable | Rôle |
|---|---|
| `FABSUITE_PRONOTE_ENABLED` | Active le bandeau PretGo et le raccourci Pronote (`0` par défaut) |
| `PRETGO_URL` | URL de PretGo côté serveur (`http://pretgo:5000` en Docker) |
| `PRETGO_API_TOKEN` | Jeton partagé des API inter-apps, généré par le déploiement |
| `FABHOME_PRETGO_TIMEOUT` | Délai maximal de l'appel, en secondes (0,5 à 10) |
| `FABHOME_PRETGO_CACHE_TTL` | Durée du cache du bandeau, en secondes (0 = désactivé) |

Les liens des tuiles viennent des applications enregistrées dans la suite
(manifeste) ; à défaut, les ports locaux publiés sont utilisés. Le message
d'accueil affiche « Bonjour » suivi du prénom de la personne connectée :
prénom de la fiche Annuaire liée pour un compte Keycloak, sinon premier mot du
nom affiché par Keycloak, ou nom du compte admin local. Sans nom (visiteur,
compte de service), il affiche seulement « Bonjour ».

**Onglets des applications.** Un clic sur une tuile de la suite ramène l'onglet
déjà ouvert de cette application au lieu d'en créer un autre. Le navigateur seul
ne suffit pas : Chrome ne retrouve un onglet par son nom (`target="fabsuite-…"`)
que dans certaines conditions, et FabHome rouvert dans un second onglet, un
favori ou une fenêtre en mode application ouvrait alors une nouvelle page à
chaque clic. `static/js/suite-tabs.js`, chargé par toutes les pages de la suite,
garde donc la référence de la fenêtre ouverte (`window.open`) : le clic suivant
la remet au premier plan (`focus`) sans la recharger, donc la page en cours de
l'application et sa recherche restent intactes. Les onglets FabHome se
coordonnent par `BroadcastChannel` et un marqueur `localStorage`, si bien qu'un
second onglet FabHome ramène aussi l'application ouverte par le premier. Si
l'onglet a été fermé, le clic le rouvre. Ctrl, Cmd, Maj, Alt et le clic milieu
gardent leur comportement, et les raccourcis web ne sont pas concernés : seules
les tuiles portent `data-suite-tab`. Le `target` d'origine reste en repli si le
script ne peut pas agir.

**Raccourcis.** À la première ouverture, cinq raccourcis de départ sont
installés en base (table `shortcuts`) : Mon Bureau Numérique, GitHub FabLab,
FabDesk, pc21.fr et la messagerie. Le raccourci Pronote n'est plus installé ni
affiché tant que l'intégration est coupée ; `FABSUITE_PRONOTE_ENABLED=1` le
réactive. Ce sont des destinations à adapter.
Un admin connecté voit une tuile « Ajouter un raccourci » dans chaque groupe
visible, qui ouvre `/raccourcis` : ajout, renommage, changement d'adresse,
suppression, ordre et changement de groupe y sont possibles. Seules les
adresses `http://` et `https://` sont acceptées. L'écran et ses actions sont
réservés à l'administrateur ; la page d'accueil, elle, reste publique.

**Groupes de raccourcis.** Les raccourcis sont rangés dans des groupes
(`shortcut_groups`) ordonnés et affichés ou masqués individuellement. Le
groupe par défaut « Mes raccourcis » reçoit les raccourcis existants lors de
la migration ; il ne peut pas être supprimé. Supprimer un autre groupe
réaffecte ses raccourcis à ce groupe par défaut, sans les perdre. Un groupe
vide ou masqué n'apparaît pas sur le lanceur. La zone des quatre apps
FabSuite reste collante en haut de la page pendant le défilement des groupes,
y compris à 390 px.

**Mode édition.** Un admin connecté voit un bouton « Mode édition » dans la
barre haute ; il bascule le lanceur sur `/?edition=1`. Le bouton passe alors
à « Terminer l'édition » et un bandeau « Mode édition » rappelle l'état, avec
les liens vers `/outils` (cartes et arrière-plans) et `/raccourcis`. Un
visiteur ne voit ni bouton ni bandeau, même avec `?edition=1`. Le mode est un
état de la page, pas une session : il se perd en quittant `/`, et les écrans
de réglage gardent leur propre retour au lanceur. Les cartes, les raccourcis
et leurs liens restent inchangés et cliquables ; le mode ne fait qu'ouvrir
les écrans d'administration existants.

**Boutons et mises à jour.** Les boutons du lanceur et de `/raccourcis` sont
ceux de la suite : classes Bootstrap `.btn`, comme le tableau de bord, sans
style de bouton local. Une pastille « Mise à jour dispo · <version> » apparaît
dans la barre haute **uniquement** si une release plus récente existe. Sur
chaque carte d'outil en ligne, l'état de version reste lisible : pastille verte
« À jour » quand l'application est à jour, pastille ambre pleine « ↑ Mise à
jour » quand une version plus récente est publiée, avec la version disponible
dans `title` et `aria-label`. Une carte hors ligne n'affiche aucun badge de
version. En fenêtre courte, quand les pastilles sont masquées pour tenir en
2 × 2, la carte à mettre à jour garde un liseré ambre. Le badge ambre pulse
lentement, et `prefers-reduced-motion: reduce` supprime cette animation. Ces
signaux s'appuient sur l'endpoint existant `/api/suite/updates` (releases GitHub
et manifestes des apps) et ne téléchargent ni n'installent rien. Le pied de page
affiche la version de FabHome (`APP_VERSION`) et celle des apps déjà annoncées
à la suite ; une app jamais annoncée reste en « — ». Sur téléphone, il tient
sur une ligne compacte, noms d'apps abrégés.

**Rafraîchissement automatique.** Toutes les 60 secondes, le lanceur met à
jour ses cartes sans recharger la page : état et version des quatre outils,
pastilles « À jour / Mise à jour », bandeau de mise à jour, compteur et liste
de la cloche. Le tour réutilise les routes existantes, sans nouvelle route :
`POST /api/suite/apps/refresh` relit d'abord les manifestes (statut et version
effectifs des apps), puis `GET /api/suite/apps`, `GET /api/suite/updates`
(comparaison GitHub servie par le cache de 300 s) et
`GET /api/suite/notifications` partent en parallèle, en `cache: no-store`.
Seules les valeurs qui changent sont réécrites : la carte et la cloche ne sont
pas reconstruites, le défilement est conservé, un panneau de notifications
ouvert reste ouvert et le focus ne bouge pas. Chaque requête est bornée à 8 s :
si une requête échoue ou reste figée, les dernières valeurs restent affichées
avec un petit `⚠️ Actualisation indisponible` à côté de « TES OUTILS », et le
tour suivant (60 s plus tard) réessaie puis efface l'avertissement. Quand
l'onglet est masqué (`document.visibilityState`), le minuteur est suspendu ;
au retour, un seul tour part immédiatement. L'intervalle est fixe (60 s) : le
réglage `refresh_interval` du tableau de bord n'est pas réutilisé.

## Authentification unique Keycloak (OIDC, optionnel)

FabHome est la première application branchée sur Keycloak (realm `fabsuite`,
client `fabhome`). **Sans variable `FABSUITE_OIDC_*`, rien ne change** : seule
la connexion locale `admin` existe et la page de connexion est identique.

Quand le SSO est configuré et que Keycloak répond :

- la page de connexion locale est masquée et un bouton **« Se connecter avec
  Keycloak »** (ou le nom du fournisseur) mène au parcours authorization_code
  avec PKCE `S256` ;
- **tout compte valide du realm ouvre la session**, sans groupe ni rôle dans
  Keycloak : Keycloak gère seulement les comptes et mots de passe. Dans cette
  étape pilote, la session ouvre l'administration FabHome (`admin_logged_in`,
  comme le compte partagé) ; le profil n'est pas encore utilisé pour restreindre
  l'accès ;
- la fiche de l'Annuaire **explicitement rattachée au compte Keycloak** (par
  son identifiant stable `sub`) est lue **en lecture seule**
  (`oidc_fiche_id`, `oidc_profil`) ; les profils à cases et les droits restent
  dans l'Annuaire de FabHome et ne sont pas modifiés par la connexion ;
- le **compte admin partagé de la Suite** (compte Keycloak de service, hors
  Annuaire) est reconnu administrateur sans fiche : il ne voit jamais l'état
  « 🏷️ à rattacher ». Son nom vient de `FABSUITE_ADMIN_PARTAGE_USERNAME`, sinon
  de `shared_admin.username` dans `keycloak/config.json` (aucune valeur en dur).
  Un même contrôle sert au bandeau, à la page Annuaire, à l'écran de
  rattachement et à la liste des comptes à rattacher ; il est calculé à chaque
  rendu, donc une session SSO ouverte avant ce contrôle ne voit pas non plus le
  bandeau ;
- un autre compte Keycloak sans fiche est **« 🏷️ à rattacher »** : un bandeau
  clair (couleur FabHome) dans l'application et un état dédié dans l'Annuaire
  expliquent qu'un administrateur doit le relier à une fiche active. Le lien
  « Rattacher ce compte à une fiche » ouvre `/annuaire/rattacher-compte` :
  l'administrateur cherche la fiche et valide le rattachement explicite, qui
  réutilise le mécanisme existant (jamais de rattachement automatique par nom
  ou courriel) ;
- la déconnexion renvoie vers Keycloak avec `id_token_hint` et `post_logout_redirect_uri` pour fermer sa session puis revenir automatiquement sur la page de l'application ;
- une session admin affiche un bouton « Console Keycloak » dans l'en-tête du lanceur et de l'Annuaire ; hors session, le même lien est dans le menu déroulant à côté du bouton « Connexion » du lanceur. L'adresse de la console est toujours déduite de l'issuer OIDC actif ou de la configuration Keycloak (aucune valeur codée en dur), et le bouton « Connexion » reste un lien direct vers la connexion.

Quand Keycloak ne répond pas (mode **secours**), le formulaire local et le
compte de secours `admin` redeviennent disponibles avec le bandeau « Mode
secours » ; ce repli est automatique, jamais un choix par défaut quand Keycloak
répond. En mode secours, la déconnexion reste locale.

Quand Keycloak répond mais que la connexion SSO échoue (state, nonce, jeton,
échange ou refus du fournisseur), la page « La connexion SSO n'a pas abouti »
ne bloque pas : elle propose « Réessayer la connexion » et ouvre la connexion
locale de secours pendant 15 minutes, uniquement après un refus SSO réel. Le
bouton « Connexion » garde le parcours SSO par défaut ; la connexion locale
reste un secours explicite.

| Variable | Rôle |
|---|---|
| `FABSUITE_OIDC_ENABLED` | `1`, `true`, `yes` ou `on` pour activer le SSO |
| `FABSUITE_OIDC_ISSUER` | URL de l'émetteur OIDC, par exemple `http://192.168.1.65:8080/realms/fabsuite` en essai local ou `https://keycloak.mawheart.fr/realms/fabsuite` en public |
| `FABSUITE_OIDC_CLIENT_ID` | Identifiant du client Keycloak (`fabhome`) |
| `FABSUITE_OIDC_CLIENT_SECRET` | Secret du client confidentiel ; vide pour un client public (PKCE seul) |
| `FABSUITE_OIDC_REDIRECT_URL` | URL de retour, identique à celle enregistrée dans le client Keycloak, par exemple `http://192.168.1.65:3001/oidc/callback` |
| `FABSUITE_OIDC_ADMIN_GROUP` | Vide pour FabHome : aucun groupe n'est exigé, tout compte du realm est accepté |
| `FABSUITE_LOCAL_IP` | Hôte local (IP ou nom du serveur) à déclarer dans les URL de retour du realm local, ajouté par « Brancher les applications » |

Exemple pour un lancement direct (sans Docker) :

```dotenv
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=http://192.168.1.65:8080/realms/fabsuite
FABSUITE_OIDC_CLIENT_ID=fabhome
FABSUITE_OIDC_CLIENT_SECRET=change-me
FABSUITE_OIDC_REDIRECT_URL=http://192.168.1.65:3001/oidc/callback
FABSUITE_OIDC_ADMIN_GROUP=
```

Le lanceur règle ces valeurs depuis la carte « Connexion (Keycloak) » (champ
« Émetteur OIDC pour les cinq applications », bouton « Brancher les applications ») : l'émetteur est
enregistré dans `keycloak/config.json`, le `frontendUrl` du realm et les URL de
retour sont mis à jour, et le secret reste sur le serveur. Pour passer de
l'essai local à l'URL publique, saisir `https://keycloak.mawheart.fr/realms/fabsuite`
et recliquer, puis redémarrer FabHome : aucun code à modifier.

Les points de terminaison (autorisation, jeton, JWKS, déconnexion) sont lus dans
`.well-known/openid-configuration` de l'émetteur.

Côté client Keycloak : flux *authorization_code* avec PKCE `S256` et URI de
redirection exacte ci-dessus. Aucun *mapper* de groupes ni rôle n'est nécessaire
pour FabHome.

Le secret OIDC se place uniquement dans l'environnement de l'application (variables
exportées, `.env` exporté ou `environment:` Docker), jamais dans le dépôt ni dans la base.
En Docker, le compose FabHome attend `FABHOME_OIDC_CLIENT_ID` et
`FABHOME_OIDC_REDIRECT_URL` pour ces deux valeurs, les autres restant communes ; il
transmet les six variables au service depuis le `.env` fourni au compose. Ne jamais committer
ce fichier.

### Annuaire : comptes Keycloak rattachés (lecture seule)

FabHome lit la liste des comptes du realm avec l'API Admin Keycloak, **en
lecture seule**, avec le compte de service `console_admin` de
`keycloak/config.json` (monté en lecture seule dans `/keycloak`, puis copié en
mémoire par l'entrypoint). Aucune création, modification ou suppression de
compte n'est faite depuis FabHome ; seuls `sub`, `username`, le nom, le courriel
et l'état activé sont gardés en mémoire courte (cache 15 s, timeout 3 s).

- chaque fiche de l'Annuaire porte un champ **Compte Keycloak** avec recherche,
  bouton rattacher et bouton détacher ; `annuaire_humains.keycloak_sub`
  (identifiant stable) est unique parmi les fiches et `keycloak_username` sert
  à l'affichage ;
- le **compte admin partagé** est exclu des listes « à rattacher » et des
  comptes proposés au rattachement par le même contrôle de configuration que le
  bandeau et l'écran de rattachement : il reste hors Annuaire avec tous les
  droits d'administration sans fiche ;
- une fiche **archivée ne capte plus de compte** : l'archivage détache le
  compte Keycloak (le profil et les droits restent), une fiche archivée refuse
  tout nouveau rattachement et une migration détache les anciens comptes
  restés sur des fiches archivées ;
- un compte Keycloak **🏷️ à rattacher** n'a **aucun profil et aucun droit**
  tant qu'il n'est pas relié à une fiche active : l'écran Annuaire le liste
  et renvoie vers l'écran guidé de rattachement ;
- la fiche d'une personne affiche son profil et la liste des droits qui en
  découlent ; les personnes extérieures sans compte Keycloak restent listées
  sans compte rattaché ;
- si Keycloak ne répond pas, l'Annuaire reste lisible : les rattachements
  enregistrés s'affichent, l'édition du rattachement est désactivée avec une
  explication, et une tentative d'écriture est refusée proprement ;
- la connexion SSO ne rattache une fiche que par `keycloak_sub` ; un compte
  non rattaché reçoit un message clair et n'a ni profil ni droit.

| Variable | Rôle |
|---|---|
| `FABSUITE_KEYCLOAK_DIR` | Dossier hôte contenant `config.json`, monté en lecture seule dans `/keycloak` (sur une bêta, pointer vers le Keycloak partagé) |
| `FABSUITE_ADMIN_PARTAGE_USERNAME` | Nom du compte Keycloak admin partagé de la Suite, hors Annuaire ; vide : lu dans `shared_admin.username` de `keycloak/config.json`, aucune valeur en dur |
| `FABSUITE_KEYCLOAK_CONFIG` | Chemin du `config.json` dans le conteneur (`/keycloak/config.json`, copié en mémoire par l'entrypoint) |
| `FABSUITE_KEYCLOAK_COMPTES_MODE` | `simule` pour une liste fixe sans réseau (tests, développement) |
| `FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON` / `FABSUITE_KEYCLOAK_COMPTES_SIMULES_FICHIER` | Comptes simulés (JSON ou fichier) quand le mode simulé est actif |
| `FABSUITE_KEYCLOAK_TIMEOUT` | Délai réseau de l'API Admin en secondes (3 par défaut) |

## L'Annuaire

Répertoire de référence des humains de la FabLab Suite, réservé aux administrateurs FabHome (`/annuaire`). Une carte « Annuaire » du même composant que les apps de la Suite apparaît sur l'accueil pour les admins ; l'Annuaire reste une page de FabHome, avec la version de FabHome. Les règles de tri, de rapprochement et de classification (dates, raisons, exemples, comportements attendus) sont dans `docs/ANNUAIRE-REGLES-RAPPROCHEMENT.md`.

- **Fiches** : une ligne par personne avec identifiant stable `h-0001`, `h-0002`... jamais réutilisé ni modifié. Une fiche n'est jamais supprimée : un départ passe en `archive`.
- **Colonnes** : `id`, `nom` (obligatoire), `prenom`, `courriel` (vide ou partagé accepté), `type`, `classe` (seulement pour un élève), `acces` (`aucun`, `admin`, `partage`, `sso`), `statut` (`actif`, `archive`), `telephone`, `note`, `keycloak_sub` et `keycloak_username` (compte Keycloak rattaché, facultatifs), ainsi que `pronote_id` (identifiant Pronote stable, unique parmi les fiches quand il est rempli) et `date_naissance` (`AAAA-MM-JJ`), facultatifs et alimentés par l'import CSV. Le champ `acces` est déclaratif pour l'instant : il ne donne aucun droit dans les autres applications.
- **Types** : table `annuaire_types` avec un code stable et un libellé modifiable (ajout et renommage dans `/annuaire/types`). Types initiaux : `eleve`, `enseignant`, `personnel`, `externe`, `responsable` (Responsable, parents d'élèves), `preparateur` (Préparateur, fabmanagers). La migration ajoute les types manquants sans toucher aux types existants ni aux libellés renommés. Pour l'import, les anciens noms `parent` et `fabmanager` correspondent à `responsable` et `preparateur` si aucun type ne porte déjà ce code ou ce libellé ; les fichiers déjà importés gardent leur type.
- **Profils et autorisations** (`/annuaire/profils`, admins) : un profil est un ensemble de droits cochés, rangés en 6 sections par app (Générale et Annuaire, FabHome, PretGo, Fabtrack, FabBoard, FabInventory). Le catalogue (`annuaire_catalogue.py`) reprend les actions `access_policy` existantes et ajoute quelques actions de lecture ; une action inconnue (ajoutée plus tard par une app) est conservée proprement dans une section « Autres actions ». Profils proposés à la première migration, modifiables ensuite : Administrateur, Coordinateur, Comptoir prêts, Comptoir atelier, Enseignant, Lecteur. `Administrateur` (tous les droits) et `Lecteur` (consultation seule) sont des profils système non supprimables ; un profil utilisé par des personnes ne peut pas être supprimé. Chaque fiche reçoit un profil depuis sa fiche ou l'écran des profils ; sans profil, elle n'a aucun droit. Le compte admin partagé local garde tous les droits en secours ; le SSO Keycloak ne donne que l'identité, et la fiche n'est rattachée que par le compte Keycloak explicitement lié (`keycloak_sub`). La fiche affiche le profil et les droits qui en découlent ; un compte Keycloak sans personne rattachée n'a ni profil ni droit. Contrat de lecture : `annuaire.get_human_rights(id)`, `annuaire.has_right(id, action)`, `GET /api/annuaire/profils`, `GET /api/annuaire/humains/<id>/droits`. Toutes les applications sont branchées sur Keycloak et `acces` reste déclaratif.
- **Année scolaire** : une seule année active pour tout l'Annuaire (`/annuaire/annee`), avec historique des classes par année dans `annuaire_historique_classes`. La date de début est réglable (1er septembre par défaut) et la date de fin en découle (la veille de cette date l'année suivante, soit le 31 août par défaut). Le changement d'année est automatique à cette date et une date mal réglée se corrige dans les deux sens. Aucune fiche n'est archivée automatiquement : l'archivage reste coché et validé par l'admin. Un rappel discret de rentrée s'affiche à partir de la date de début ; il peut être acquitté pour l'année sans aucun import CSV et revient à la rentrée suivante. Une case à cocher sur `/annuaire/annee` active ou désactive ce rappel pour tout l'Annuaire (réglage gardé en base, activé par défaut) : décoché, le bandeau ne s'affiche plus ; réactivé, il revient si l'année active n'est pas acquittée. L'année n'est pas une colonne du CSV.
- **Import CSV** (`/annuaire/import`) : séparateur point-virgule ou virgule détecté, UTF-8, en-tête complet (les colonnes facultatives `pronote_id` et `date_naissance` sont acceptées en plus du gabarit à 10 colonnes). Essai à blanc sans aucune écriture, rapport ligne par ligne, puis validation. Association par `id` quand il est rempli, sinon par `pronote_id` quand une fiche le porte ; une fiche sans `pronote_id` n'est jamais proposée en archive, et un import ne modifie jamais `acces`, `profil_code` ni le compte Keycloak d'une fiche existante. Les clés et dates déjà connues sont conservées si le CSV ne les fournit pas. Arrivées, changements, départs proposés en archive, conflits à trancher ; blocages : en-tête manquant/renommé, nom vide, `acces` ou `statut` hors liste, type inconnu, date de naissance hors format `AAAA-MM-JJ`, `pronote_id` en double dans le fichier. Gabarit téléchargeable (`/annuaire/import/gabarit`) : en-tête complet et un exemple par type configuré, mis à jour à chaque ajout ou renommage de type ; réimporté tel quel, il passe l'essai à blanc.
- **Lecture par les autres apps (à brancher plus tard)** : `annuaire.get_humains_for_apps()` ou `GET /api/annuaire/humains` (chaque ligne porte aussi `profil_code` et `profil_nom`). Recopier `type_code` et `type_libelle` dans les journaux/prêts pour garder le type de l'époque en cas de renommage. Les droits fins passent par les profils de l'Annuaire, seule source des droits.

## Icônes

Trois formats supportés :
- **Bootstrap Icons** : `bi-server`, `bi-globe`, `bi-house`… (sélecteur intégré)
- **Émojis** : `🖥️`, `📊`, `🏠`…
- **URL d'image** : `https://exemple.com/icone.png`

Vous pouvez aussi placer des icônes personnalisées dans le dossier `icons/` — elles seront accessibles à `/static/icons/nom-fichier.png`.

## Structure

```
FabHome/
├── app.py              # Application Flask + API REST
├── models.py           # Couche base de données SQLite
├── requirements.txt    # Dépendances Python
├── Dockerfile          # Image Docker
├── docker-compose.yml  # Orchestration
├── data/               # Base de données (volume Docker)
├── icons/              # Icônes personnalisées (volume Docker)
├── static/
│   ├── css/style.css
│   └── js/
│       ├── app.js      # Logique page d'accueil
│       └── admin.js    # Logique administration
└── templates/
    ├── base.html
    ├── index.html      # Page d'accueil
    └── admin.html      # Interface d'administration
```

## Dépannage

### L'application ne répond pas

```bash
docker compose ps              # Vérifier l'état du conteneur
docker compose logs --tail=50  # Lire les logs
curl http://localhost:3001/    # Tester localement
```

### Port 3001 inaccessible après MAJ

```bash
cd ~/fabhome
docker compose ps
docker compose logs --tail=150 fabhome
docker compose up -d --build fabhome
docker compose ps
```

Points a verifier :
- Le service doit etre `Up` et `healthy`.
- Le mapping doit etre `3001->3000/tcp`.
- Si besoin, forcer le port : `FABHOME_PORT=3001 docker compose up -d`.

Sous Windows, une erreur `dockerDesktopLinuxEngine pipe not found` signifie que Docker Desktop n'est pas demarre.

### Conflit de nom de conteneur

```bash
docker stop fabhome && docker rm fabhome
docker compose up -d --build
```

### Réinitialiser la configuration

Supprimer le fichier `data/fabhome.db` et redémarrer — la base sera recréée avec les valeurs par défaut.

---

## 📜 Changelog

## Keycloak du lanceur

Le centre de contrôle (mode avancé) porte une carte « Connexion (Keycloak) » qui installe et pilote un Keycloak interne : deux conteneurs dédiés (Keycloak et PostgreSQL) sur le réseau de la suite, volumes `keycloak_db` et `keycloak_data` conservés entre les mises à jour, realm `fabsuite` avec un client par application, secrets conservés sur le serveur et URL de retour HTTP locales ou HTTPS avec domaine. Le compte administrateur partagé `admin` reçoit un mot de passe généré, affiché une seule fois dans le GUI ; le compte technique `kcadmin` ouvre la console. La carte gère état, installation, réinstallation, démarrage, arrêt, réparation, changement du mot de passe partagé, sauvegarde et restauration (base PostgreSQL et realm), mise à jour, journal récent et bascule vers un Keycloak existant. FabHome est branché sur Keycloak depuis la version 1.51.0 ; FabTrack et PretGo le sont depuis leurs versions 2.32.0 et 1.39.0, avec le même socle OIDC commun et le même bouton « Brancher les applications » (essai local par IP puis bascule publique sans toucher au code) ; FabBoard et FabInventory sont branchés sur le même socle depuis leurs versions 3.42.0 et 2.24.0. Depuis FabHome 1.53.0, un admin dispose d'un bouton « Console Keycloak » et la déconnexion revient automatiquement dans l'application ; le realm `fabsuite` est réglé en français par défaut et les URL de déconnexion des cinq clients sont posées par `fabsuite_keycloak.py`. Détail : `docs/KEYCLOAK.md`.

<!-- changelog:start -->

### v1.58.3 — 2026-12-30

#### Changer de profil : fermer la session FabDesk

- Changer de profil ferme la session FabDesk (Keycloak) avant de revenir à l'écran de connexion avec prompt=login : on peut passer d'un compte à l'autre sans que le même compte soit reconnecté en silence.

---

### v1.58.2 — 2026-12-30

#### Accueil : nom de la personne connectée

- Le message d'accueil affiche le nom de la personne connectée au lieu du prénom en dur « Steven » : prénom de la fiche Annuaire liée pour un compte Keycloak, sinon nom affiché par Keycloak, ou nom du compte admin local. Un visiteur ou le compte admin partagé voit « Bonjour » seul.

---

### v1.58.1 — 2026-12-30

#### Robustesse du socle et tests de non-régression

- Client FabSuite partagé : santé et notifications tolèrent les réponses JSON non-objet
- Création d'ambiance : une icône ou une couleur non textuelle ne provoque plus d'erreur
- Tests de non-régression sur les profils, les icônes et le socle commun

---

### v1.58.0 — 2026-12-30

#### Rafraîchissement automatique des cartes du lanceur

- Les cartes du lanceur (état et version des applications, pastilles de mise à jour, compteur et liste des notifications) se mettent à jour toutes seules toutes les 60 secondes, sans recharger la page, sans perdre le défilement ni fermer un panneau ouvert et sans voler le focus.
- Si une requête échoue ou reste figée, les dernières valeurs restent affichées avec un petit indicateur ⚠️ « Actualisation indisponible » et un nouvel essai a lieu au tour suivant. Le rafraîchissement est suspendu quand l'onglet est masqué et reprend une fois au retour.

---

### v1.57.5 — 2026-12-27

#### Correctifs après la nouvelle campagne de tests réels

- Le bouton Créer la fiche envoie de nouveau le formulaire malgré le garde anti double clic, y compris après le contrôle d'accès.

---

### v1.57.4 — 2026-12-27

#### Corrections après la campagne de tests réels

- L'enregistrement d'une fiche Annuaire par le bouton du formulaire fonctionne de nouveau, sans double envoi.

---

### v1.57.3 — 2026-12-27

#### Adresse FabHome déduite du domaine

- L'adresse de FabHome utilisée pour vérifier les droits est désormais déduite du domaine du canal (FABSUITE_DOMAINE) si elle n'est pas renseignée. FabTrack ne s'appelle plus lui-même par erreur et un message clair est journalisé si l'adresse reste introuvable.

---

### v1.57.2 — 2026-12-27

#### Droits d'administration pilotés par l'Annuaire

- Les droits d'administration viennent du profil de la personne dans l'Annuaire FabHome : un compte Keycloak sans droit ne voit plus ni n'utilise les commandes réservées aux administrateurs, avec un message clair en cas de refus.
- Les pages et actions de chaque application sont masquées ou refusées sans le droit correspondant ; la lecture reste possible et les données sensibles de FabInventory sont masquées (notes, licence, URL d'installation, réseau, numéro de série).

---

### v1.57.1 — 2026-12-27

#### Icône FabInventory et test d'URL des applications

- Carte Outils : l'icône de FabInventory vient du manifeste enregistré (repli bi-pc-display) au lieu de l'ancienne icône cylindre ; le favicon de l'application est chargé depuis FabInventory dès qu'il est disponible.
- Le test d'URL des applications accepte un 401 comme preuve que l'application répond (FabInventory est admin-only) ; une erreur 5xx reste une erreur.

---

### v1.57.0 — 2026-12-27

#### Erreurs des applications envoyées à GlitchTip

- Les cinq applications envoient leurs erreurs non gérées à GlitchTip avec leur DSN propre, lue dans GLITCHTIP_DSN_<APP> : DSN absente ou invalide sans envoi ni bruit, formulaires, cookies, jetons et mots de passe jamais transmis, envoi asynchrone qui ne bloque pas l'application.

---

### v1.56.2 — 2026-12-23

#### Compte admin partagé : même contrôle partout, sans bandeau à rattacher

- Compte admin partagé de la Suite : un seul contrôle sert partout (bandeau, page Annuaire, écran de rattachement, liste des comptes à rattacher). Il lit FABSUITE_ADMIN_PARTAGE_USERNAME, sinon shared_admin.username de keycloak/config.json, sans nom en dur, et s'applique à chaque rendu : une session SSO ouverte avant ce correctif ne voit plus le bandeau « Compte Keycloak à rattacher ».
- Le compte admin partagé reste hors Annuaire avec tous les droits d'administration sans fiche, n'est jamais proposé au rattachement et l'écran /annuaire/rattacher-compte?compte=admin affiche un titre et un texte cohérents « hors Annuaire ».
- Un autre compte Keycloak sans fiche garde le bandeau « à rattacher », reste listé dans l'Annuaire, et aucun écran n'affiche l'ancien message « aucun profil, aucun droit ».
- Tests : session ancienne sans marqueur reconnue, configuration sans nom en dur, exclusion des listes à rattacher, parcours de rattachement d'un compte personnel et affichage cohérent.

---

### v1.56.1 — 2026-12-23

#### Connexion SSO : reprise après échec et accès à la connexion locale de secours

- Page « La connexion SSO n'a pas abouti » : elle ne bloque plus. Le bouton « Réessayer la connexion » relance le parcours SSO avec une destination sûre, sans repasser par /admin/login. Un bouton « Utiliser la connexion locale de secours » ouvre le formulaire local immédiatement après l'échec, pendant 15 minutes ; le libellé générique « Réessayer avec FabDesk » est retiré.
- Le bouton « Connexion » garde le comportement décidé : parcours SSO par défaut quand Keycloak répond, formulaire local automatique quand Keycloak ne répond pas (mode secours), et désormais accessible aussi après un échec SSO. La page d'échec suit le thème clair ou sombre du poste.
- Le module partagé du mode SSO est identique dans les cinq applications ; les tests couvrent la relance, le retour au formulaire local après échec, l'expiration de la fenêtre de secours et la copie identique du socle.

---

### v1.56.0 — 2026-12-22

#### Annuaire : compte Keycloak à rattacher et compte admin partagé hors Annuaire

- Compte Keycloak sans fiche : l'état « 🏷️ à rattacher » remplace le message « aucun profil, aucun droit ». Un bandeau en couleur FabHome (thème clair et sombre) et l'écran Annuaire expliquent qu'un administrateur doit relier le compte à une fiche active ; le lien « Rattacher ce compte à une fiche » ouvre /annuaire/rattacher-compte, qui réutilise le rattachement explicite existant (recherche de fiche, aucun rattachement automatique par nom ou courriel).
- Compte admin partagé de la Suite : il est reconnu administrateur sans fiche dans l'Annuaire, reste hors Annuaire (exclu des listes à rattacher et du rattachement) et ne voit jamais l'avertissement. Son nom vient de FABSUITE_ADMIN_PARTAGE_USERNAME, sinon de shared_admin.username dans keycloak/config.json, sans valeur en dur.
- Fiche archivée : elle ne capte plus de compte Keycloak. L'archivage détache le compte (le profil et les droits restent), une fiche archivée refuse tout nouveau rattachement et une migration détache les anciens comptes restés sur des fiches archivées. Seules les fiches actives comptent dans l'état des comptes.
- Tests : rattachement explicite par l'écran guidé, compte admin partagé exclu, archivage sans capture de compte, unicité et migration.

---

### v1.55.1 — 2026-12-21

#### Annuaire : bouton d'archivage des fiches affichées visible au-dessus de la liste

- Liste de l'Annuaire : dès que le filtre « contient » est actif, un panneau « Archivage groupé » apparaît juste au-dessus de la liste avec un bouton clair « Archiver les N fiches affichées » (ou « Archiver la fiche affichée »), le dialogue de confirmation et la fenêtre de mot de passe administrateur.
- Sans fiche correspondante, la page l'indique clairement (« Aucune fiche à archiver ») ; si les fiches du filtre sont déjà archivées, elle le dit aussi. Sans filtre « contient », une aide indique comment afficher le bouton d'archivage.
- Archivage seulement : aucune suppression définitive, aucun changement de droits et aucun appel Keycloak (inchangé).
- Tests : position du panneau au-dessus de la liste, libellé du bouton, messages sans résultat et fiches déjà archivées.

---

### v1.55.0 — 2026-12-21

#### Annuaire : fenêtre de mot de passe réparée, filtre contient, archivage groupé et import filtré

- Annuaire FabHome : la fenêtre de mot de passe administrateur s'ouvre de nouveau depuis les pages de l'Annuaire (fiche, liste, import), y compris pour rattacher ou détacher un compte Keycloak ; la protection reste active et la session du poste n'est pas coupée.
- Liste de l'Annuaire : champ de filtre « contient » sur le nom et le prénom, littéral (les caractères _, # et * ne sont pas des jokers), avec archivage groupé des fiches actives du filtre après une confirmation claire.
- Archivage seulement : les fiches passent au statut Archivé sans suppression définitive ; le compte Keycloak, le profil et les droits ne changent pas et rien n'est envoyé à Keycloak.
- Import CSV/Pronote : réglage GUI « Ignorer les fiches dont le nom ou le prénom contient ces caractères » (défaut _#* activé), modifiable et enregistré dans l'Annuaire ; les lignes exclues sont comptées et listées, sans écriture, et ne provoquent pas de départ en archive.
- Tests : filtre littéral _, # et *, archivage groupé limité aux fiches affichées, conservation du profil et du compte Keycloak, réglage d'import persistant, fenêtre de mot de passe sur les pages Annuaire ; capture navigateur locale de la fenêtre, du filtre et de la confirmation.

---

### v1.54.0 — 2026-12-21

#### Annuaire : import Pronote avec clé Pronote et date de naissance

- Annuaire FabHome : annuaire_humains reçoit pronote_id et date_naissance (migration additive sans perte, index unique partiel sur pronote_id non vide, schéma 2026122101). Les champs propres à FabHome et Keycloak (acces, profil_code, keycloak_sub) ne sont jamais écrasés par un import.
- Import CSV de l'Annuaire : colonnes facultatives pronote_id et date_naissance acceptées en plus du gabarit à 10 colonnes ; date validée au format ISO AAAA-MM-JJ et identifiant Pronote en double dans le fichier refusé, avec des messages qui ne recopient jamais les valeurs.
- Association à l'import : par id prioritaire quand il est rempli, sinon par pronote_id ; les clés et dates déjà connues sont conservées quand le CSV ne les fournit pas, une fiche sans pronote_id n'est jamais proposée en archive, et un conflit de pronote_id n'écrase rien.
- Écran d'import : colonnes facultatives et règles d'association, de blocage et de préservation affichées ; tests unittest sur l'import des deux colonnes, la mise à jour par pronote_id, l'idempotence, les fiches sans pronote_id et la migration.

---

### v1.53.0 — 2026-12-20

#### Console Keycloak admin, déconnexion avec retour dans l'app et Keycloak en français

- Lanceur FabHome : bouton « Console Keycloak » visible uniquement pour une session admin, ouvert dans un nouvel onglet, URL construite depuis l'issuer OIDC actif (ou keycloak/config.json) sans valeur codée en dur ; style encre et accent #75c4ed dans l'en-tête du lanceur et de l'Annuaire.
- Déconnexion SSO : le socle OIDC commun envoie id_token_hint et post_logout_redirect_uri (origine de l'application) vers Keycloak, en sortie classique comme en sortie JSON ; l'utilisateur revient automatiquement dans l'application au lieu de rester sur la page Keycloak. Le mode secours local reste inchangé.
- Keycloak : realm fabsuite réglé en français par défaut (internationalisation activée, locale fr) et URL de retour après déconnexion déclarées sur les cinq clients par fabsuite_keycloak.py, conservées par Réparer et la réinstallation.

---

### v1.52.0 — 2026-12-20

#### Annuaire FabHome : profils et droits rattachés aux comptes Keycloak (lecture seule)

- Annuaire FabHome : champ « Compte Keycloak » par personne (recherche, rattacher, détacher) avec identifiant stable keycloak_sub unique et keycloak_username pour l'affichage ; migration du schéma existant, index et unicité.
- Keycloak reste la source des comptes et mots de passe uniquement : FabHome lit la liste des comptes via l'API Admin en lecture seule avec le compte de service de keycloak/config.json monté en lecture seule, sans jamais créer, modifier ni supprimer de compte. Les profils et cases de droits restent dans annuaire_profils_autorisations, annuaire_profils_droits et profil_code.
- La connexion SSO ne rattache une fiche que par keycloak_sub ; un compte Keycloak sans personne rattachée n'a ni profil ni droit, avec un avertissement visible. Les personnes extérieures sans compte restent listées. La fiche d'une personne affiche son profil et les droits qui en découlent.
- Keycloak injoignable : l'Annuaire reste lisible, les rattachements enregistrés s'affichent, l'édition du rattachement est désactivée avec une explication et toute écriture est refusée. Le compte local de secours reste le seul repli de connexion.
- Mode simulé (FABSUITE_KEYCLOAK_COMPTES_MODE=simule), cache court et délai réseau ; tests unitaires rattachement, droits, unicité, lecture seule et panne Keycloak. Aucun changement pour les quatre autres applications.

---

### v1.51.0 — 2026-12-20

#### Connexion FabHome par Keycloak (OIDC) et compte local de secours

- FabHome se branche sur Keycloak : tout compte valide du realm fabsuite ouvre la session, sans groupe ni rôle dans Keycloak. Keycloak gère seulement les comptes et mots de passe ; les profils à cases et les droits restent dans l'Annuaire de FabHome, rattachés en lecture seule par courriel (fiche et profil affichés, aucune modification des droits).
- Carte « Connexion (Keycloak) » du lanceur : champ d'émetteur OIDC (issuer) prérempli avec l'adresse locale du serveur (http://<hôte>:<port>/realms/fabsuite), utilisable aujourd'hui sans DNS ni certificat publics, et bouton « Brancher FabHome » qui enregistre l'émetteur et le client côté serveur, règle le frontendUrl du realm et les URL de retour de l'hôte local, puis écrit l'environnement de FabHome sans afficher ni journaliser le secret. Pour basculer vers https://keycloak.<domaine>/realms/fabsuite, ressaisir l'URL publique et recliquer : aucun code à modifier.
- En cas de panne de Keycloak, le compte local de secours de FabHome rouvre la page de connexion locale avec le bandeau « Mode secours » ; jamais un choix par défaut quand Keycloak répond. La déconnexion ne renvoie vers Keycloak qu'en mode SSO.
- Les quatre autres applications ne sont pas branchées dans cette étape ; leurs versions et leur mode local restent inchangés. Routes publiques inchangées.

---

### v1.50.0 — 2026-12-20

#### Lanceur : Keycloak installé et piloté depuis le centre de contrôle

- Carte « Connexion (Keycloak) » dans le centre de contrôle (mode avancé) : état (arrêté, en démarrage, prêt, erreur), installation et réinstallation, démarrage et arrêt, réparation, changement du mot de passe du compte partagé, sauvegarde et restauration, mise à jour de version, journal récent et bascule vers un Keycloak existant (URL, realm, client, secret envoyé par stdin).
- Keycloak et sa base PostgreSQL tournent dans deux conteneurs dédiés sur le réseau de la suite, avec les volumes nommés keycloak_db et keycloak_data qui survivent aux mises à jour. Realm fabsuite créé avec un client par application, secrets générés et conservés sur le serveur, URL de retour en HTTP local sur les ports actuels et en HTTPS quand un domaine est réglé.
- Compte administrateur partagé admin créé dans Keycloak, mot de passe généré et affiché une seule fois dans le GUI comme le compte admin actuel. Compte technique kcadmin pour la console. Keycloak gère seulement les comptes et mots de passe : les profils restent dans FabHome, les personnes extérieures dans l'Annuaire ; aucune app n'est branchée, le mode local et le compte de secours restent inchangés.
- Sauvegarde de la suite enrichie : export pg_dump de la base et export du realm avant le snapshot, source FabSuite/keycloak sauvegardée et restaurable. Commandes de secours keycloak-* du helper (codes de sortie 0, 2 si Docker ou configuration impossible, 1 en échec) et module fabsuite_keycloak.py.
- Tests ciblés : installation, état, arrêt/démarrage, réparation, sauvegarde/restauration, bascule externe et Docker indisponible avec faux moteur Docker et faux client HTTP ; la vérification sur une vraie machine Docker reste à faire.

---

### v1.49.0 — 2026-12-20

#### Annuaire : profils et autorisations

- Écran « Profils et autorisations » de l'Annuaire (admins) : liste des profils à gauche, détail à droite avec nom, description, compteurs de droits et de personnes, recherche d'autorisation et actions à cocher rangées en 6 sections par app (Générale et Annuaire, FabHome, PretGo, Fabtrack, FabBoard, FabInventory) ; en bas les personnes du profil à assigner ou retirer, et un bandeau qui rappelle que le compte admin partagé local garde tous les droits en secours.
- Profils proposés et modifiables : Administrateur, Coordinateur, Comptoir prêts, Comptoir atelier, Enseignant, Lecteur. Administrateur (tous les droits) et Lecteur (consultation seule) sont des profils système non supprimables ; la suppression d'un profil utilisé par des personnes est bloquée avec un message clair. Le profil se choisit sur la fiche d'une personne ou depuis l'écran des profils ; une fiche sans profil n'a aucun droit.
- Base et contrat : tables annuaire_profils_autorisations et annuaire_profils_droits, colonne profil_code sur les fiches (migration sans perte, fiches existantes sans profil). Catalogue stable d'actions (actions access_policy reprises et actions de lecture), actions inconnues conservées proprement. Contrat de lecture get_human_rights, has_right, GET /api/annuaire/profils et /api/annuaire/humains/<id>/droits ; aucune autre app n'est branchée et le champ acces reste déclaratif.

---

### v1.48.0 — 2026-12-20

#### Annuaire : rappel de rentrée réglable et acquittement sans import

- Rappel de rentrée : l'acquittement pour l'année active ne demande aucun import CSV et l'Annuaire reste entièrement utilisable ; un test verrouille ce fonctionnement.
- Case à cocher sur /annuaire/annee pour activer ou désactiver le rappel de rentrée. Réglage gardé en base avec les autres réglages de l'Annuaire, activé par défaut : décoché, le bandeau ne s'affiche plus ; réactivé, il revient si l'année active n'est pas acquittée.

---

### v1.47.0 — 2026-12-20

#### Annuaire : carte d'accès, nouveaux types, année automatique et gabarit CSV

- Carte « Annuaire » sur l'accueil FabHome, visible par les admins seulement, avec le même composant que les cartes des apps de la Suite ; l'Annuaire reste une page de FabHome avec sa version.
- Deux types par défaut en plus : Responsable (parents d'élèves) et Préparateur (fabmanagers). Migration idempotente qui ajoute les types manquants sans toucher aux types créés ou renommés ; anciens noms CSV parent et fabmanager reconnus vers Responsable et Préparateur si absent.
- Année scolaire automatique : date de début réglable (1er septembre par défaut), date de fin calculée (31 août par défaut), changement automatique sans bouton « Passer à », correction dans les deux sens, historique conservé et archivage uniquement manuel et validé.
- Rappel de rentrée discret et non bloquant à partir de la date de début, masquable pour l'année active et de retour à la rentrée suivante.
- Import CSV : gabarit dynamique téléchargeable qui suit les types configurés (en-tête et exemple par type, dont Responsable et Préparateur) ; réimporté tel quel, il passe l'essai à blanc.

---

### v1.46.0 — 2026-12-19

#### L'Annuaire des humains de la FabLab Suite

- Annuaire dans FabHome (réservé aux admins) : liste avec recherche et filtres (type, classe, statut), fiche détail, ajout manuel avec identifiant stable h-0001 jamais réutilisé, modification, éditeur de types à code stable et libellé modifiable, réglage de l'année scolaire et historique des classes.
- Import CSV avec détection du séparateur point-virgule ou virgule, essai à blanc sans écriture, rapport ligne par ligne et validation : arrivées, changements, départs proposés en archive (jamais supprimés), conflits à trancher, blocages d'en-tête ou de ligne ; courriel vide ou partagé accepté, nom en double signalé.
- Stockage en base FabHome (tables annuaire_humains, annuaire_types, annuaire_annees, annuaire_historique_classes) avec contrat de lecture pour les futures applications ; le champ acces est enregistré et éditable mais ne donne encore aucun droit réel dans les autres apps.
- Tests automatiques des règles d'import, conflits, blocages, courriel partagé, départs en archive, type inconnu et changement de classe.

---

### v1.45.5 — 2026-12-17

#### Socle d'accès : CSRF et déverrouillage admin fiabilisés

- Socle partagé fabsuite_core : un brouillon restauré puis validé après connexion admin ne renvoie plus de faux refus CSRF (jeton CSRF conservé dans la session vidée ; une application déjà réinitialisée est reliée si le cookie commun a été émis après son dernier changement de mot de passe).
- Déverrouillage admin : l'heure est portée par le cookie commun signé, toujours bornée à 30 minutes ; le navigateur rejoue les requêtes en attente après une confirmation sans rouvrir le dialogue.
- Copies fabsuite_core alignées ; aucun changement d'écran pour FabHome.

---

### v1.45.4 — 2026-12-16

#### Raccourci et bandeau Pronote masqués par défaut

- Le raccourci Pronote n'est plus installé ni affiché (un raccourci existant reste conservé en base) et le bandeau PretGo n'émet plus d'appel.
- Réactivation par FABSUITE_PRONOTE_ENABLED=1 puis redémarrage.

---

### v1.45.3 — 2026-12-16

#### Identification admin unique

- Connexion admin : les réglages s'ouvrent directement après l'identification, sans second écran de mot de passe (verrou de 30 minutes conservé) ; la connexion OIDC et la session partagée suivent la même règle.

---

### v1.45.2 — 2026-12-16

#### Socle d'accès : exports CSV/PDF sous confirmation admin

- Le socle d'accès admin gère désormais les téléchargements GET d'export CSV/PDF : en niveau libre le fichier part directement ; en niveau coché ou verrouillé, une fenêtre demande le mot de passe admin, nomme l'action et rappelle que la session du poste reste ouverte, puis le téléchargement est rejoué avec un jeton court signé lié à l'action.
- Sans jeton, un GET direct sur une route d'export est refusé en 403, pour un administrateur connecté comme pour un visiteur anonyme.
- FabHome n'a pas d'export CSV/PDF à ce jour ; son export JSON de configuration garde son contrôle administrateur existant.

---

### v1.45.1 — 2026-12-16

#### Quitter le poste sans redirection

- « Quitter le poste » ferme toujours la session côté serveur, mais la page en cours reste affichée : un bandeau confirme « Le poste est verrouillé. La session est fermée. » avec un bouton Connexion qui ramène sur la même page après reconnexion.
- Le menu compte repasse en non connecté sans recharger la page ; sur un poste de comptoir, la déclaration de personne reste disponible et la sortie admin devient « Connexion administrateur ». Sur le lanceur, le compte devient le bouton Connexion.
- Les écritures protégées redemandent la connexion comme avant, y compris depuis la page laissée ouverte ; le jeton CSRF de la page est conservé sans marqueur d'administration.

---

### v1.45.0 — 2026-12-16

#### Accès admin réglable par action

- Page /acces-admin : onglet de l'application, actions classées libre, proposée (coché) ou toujours protégée ; les actions toujours protégées sont verrouillées avec cadenas et refusées côté serveur si on tente de les désactiver.
- Chaque écriture protégée demande le mot de passe admin une seule fois, sans quitter la page ni perdre la saisie ; la session du poste reste ouverte.
- Les exports CSV/PDF restent classés « coché » et ne demandent pas encore de mot de passe.

---

### v1.44.2 — 2026-12-15

#### Le poste reste connecté toute la journée

- La session de poste tient 24 h d'inactivité et son cookie est persistant : fermer puis rouvrir le navigateur ne déconnecte plus.
- Le menu du compte propose « Quitter le poste », avec une confirmation sobre ; la session est coupée, retour à la connexion et brouillons locaux de saisie effacés.
- Le verrou des réglages de 30 minutes reste limité à l'administration ; le lanceur et les pages courantes ne demandent jamais le mot de passe.
- Les écritures restent protégées par la session admin ; si elle tombe, le brouillon de saisie déjà en place est conservé.

---

### v1.44.1 — 2026-12-15

#### Brouillon de saisie fiabilisé

- Le brouillon de saisie commun garde aussi les champs cachés autorisés et les champs ajoutés après le chargement, puis les restaure après reconnexion.
- Une écriture pleine page réussie efface le brouillon de sa page d'origine sans bloquer le brouillon d'une autre page.

---

### v1.44.0 — 2026-12-14

#### En-tête collant et filet d'accent en bas

- Le trait de 1 px sous l'en-tête devient un filet plein de 5 px dans l'accent FabHome #f9dd70 ; l'en-tête déjà fixé garde sa hauteur et son fond opaque.
- La palette d'édition collante se place sous l'en-tête : elle ne passe plus derrière la barre.

---

### v1.43.0 — 2026-12-13

#### Une seule connexion pour les cinq applications

- Se connecter à l'administration de FabHome ouvre aussi Fabtrack, PretGo, FabBoard et FabInventory, sans ressaisir le mot de passe.
- La déconnexion ferme les cinq applications ; une réinitialisation du compte admin révoque les sessions partout.
- Sans FABSUITE_SESSION_SECRET, chaque application garde son cookie comme avant.

---

### v1.42.2 — 2026-12-13

#### Réorganisation du tableau de bord réservée à l'administrateur

- Déplacer une carte, réordonner les pages ou les liens et déplacer un widget de grille demandent une connexion administrateur.
- La lecture du tableau de bord, des tuiles et du lanceur reste publique.

---

### v1.42.1 — 2026-12-13

#### Postes de comptoir : module partage

- La copie partagee `fabsuite_core/poste.py` suit Fabtrack et PretGo : postes de comptoir, cookies signes et traces. Aucun ecran, aucune route et aucune donnee ne changent dans cette application.

---

### v1.42.0 — 2026-12-11

#### Adresses publiques déduites d'un seul domaine

- Une seule variable, FABSUITE_DOMAINE, donne l'adresse publique des cinq applications : https://fabhome.<domaine> pour FabHome, puis https://fabtrack.<domaine>, https://pretgo.<domaine>, https://fabboard.<domaine> et https://fabinventory.<domaine>. Vide, les adresses locales IP:port restent utilisées.
- Les liens du lanceur suivent le domaine, y compris pour une application pas encore enregistrée dans FabHome. L'URL de retour SSO est déduite quand *_OIDC_REDIRECT_URL est vide ; une URL écrite à la main garde la priorité.
- Le centre de contrôle du GUI SSH affiche les cinq adresses résolues, ligne « Adresses des applications » ; domaine vide, il montre les adresses locales et demande une vérification si le fichier d'environnement est illisible. Changer de domaine = changer une ligne et redémarrer, sans réinstaller.
- Tests : variable vide, domaine simple, point final, sous-domaine déjà présent, valeur invalide, port ignoré, copie identique dans les cinq fabsuite_core, refus d'une IP en dur dans les fichiers de configuration, liens du lanceur avec et sans domaine.
- Les copies de fabsuite_core de Fabtrack, PretGo, FabBoard et FabInventory portent le même changement ; leurs versions le décrivent (Fabtrack 2.24.2, PretGo 1.33.6, FabBoard 3.20.3, FabInventory 2.19.2).

---

### v1.41.1 — 2026-12-10

#### Mode debug coupé et limite de connexion unique

- Le mode debug Flask reste coupé sans `FLASK_DEBUG=1` : l'application démarre sans la console Werkzeug, même hors Docker.
- La limitation de connexion passe à 5 échecs par IP sur 15 minutes, comme FabInventory, au lieu d'une minute.
- Les fenêtres de formulaire s'ouvrent de nouveau au-dessus de leur voile : l'animation de page ne bloque plus leurs boutons.

---

### v1.41.0 — 2026-12-09

#### P62 — la coquille commune dans FabHome

- En-tête commun : barre encre #292d30 de 64 px, filet d'accent FabHome #f9dd70 de 5 px, logo FabHome et « Loritz'Labs ». Date, recherche web, « Installer l'application », badge de mise à jour, cloche, bascule de thème, mode édition et compte tiennent sur la même barre.
- Une seule règle de connexion : bouton « Connexion » hors session ; pastille ronde avec les initiales et le nom du compte en session, avec « Changer de profil » et « Se déconnecter » dans le menu. Le sélecteur de profil ne figure plus dans le corps du lanceur.
- Pied de page à deux zones : la marque à gauche, la version et le lien « Nouveautés » à droite. Ce lien lit les notes de FabHome, jamais celles d'une autre application.
- Les cartes d'application gardent leur forme, leur voile photo, leur ombre et leur survol ; seule la couleur suit la palette. Raccourcis, catégories, mode édition, CPU/RAM/disque, météo et thèmes clair et sombre ne changent pas. Animations de 140 ms au plus.

---

### v1.40.0 — 2026-12-08

#### P57 — mode SSO, mode local et mode secours

- Trois états de connexion — `local`, `sso`, `secours` — exposés par `fabsuite_core/sso_mode.py`, module identique dans les cinq applications. Sans configuration OIDC, rien ne change : formulaire local, comme aujourd'hui.
- En mode `sso` (fournisseur joignable), `/admin/login` en GET comme en POST redirige vers `/oidc/login` : plus aucun formulaire local, même en tapant l'adresse à la main. Aucune autre page d'administration ne change.
- Fournisseur injoignable : retour automatique au formulaire local avec le bandeau « mode secours » en haut du gabarit commun ; il disparaît seul au retour du fournisseur. Sonde de 2 s lancée en arrière-plan, résultat gardé 30 s, jamais d'erreur 500.
- Mode `sso` avec mot de passe admin encore celui d'usine : avertissement dans le journal et dans `/api/fabsuite/health`, sans blocage ni changement de mot de passe — la porte de secours doit rester utilisable.
- Tests : trois états, redirection GET et POST, bandeau présent puis absent, sonde en erreur, cache sans attente réelle, contrat des cinq copies. `docs/IDENTITY.md` décrit les états et le retour en local (retirer la configuration OIDC).

---

### v1.39.0 — 2026-12-08

#### Le sélecteur de profil sur le lanceur

- La pastille de profil apparaît en haut à gauche du lanceur, des réglages d'outils, des raccourcis et du tableau de bord.
- Sans session, elle propose « Se connecter » ; avec un compte local, elle montre les initiales, le nom, « Changer de profil » et « Se déconnecter ».
- Un avatar déposé à la main dans static/avatars/ remplace les initiales ; sans fichier, les initiales reviennent, dans une couleur stable par personne.
- Les boutons du lanceur et son en-tête ne changent pas : le sélecteur se pose à côté. Toutes les pages restent en lecture libre ; seule l'écriture demande un compte.

---

### v1.38.3 — 2026-12-08

#### Un clic ramène l'onglet déjà ouvert

- Un clic sur une application de la suite ramène l'onglet déjà ouvert au lieu d'en créer un autre, y compris sous Chrome quand FabHome est ouvert dans un second onglet, un favori ou une fenêtre en mode application.
- FabHome garde la référence de l'onglet qu'il a ouvert : le clic le remet au premier plan sans recharger l'application, la page en cours et la recherche restent donc intactes. Si l'onglet a été fermé, un clic le rouvre.
- Ctrl, Cmd, Maj, Alt et le clic milieu gardent leur comportement (nouvel onglet volontaire), et les raccourcis web ne changent pas. Aucune tuile ne change d'apparence.

---

### v1.38.2 — 2026-12-08

#### Retour vers l'accueil depuis les raccourcis

- La page « Raccourcis et groupes » a un lien « ← Retour » discret, toujours visible en haut pendant le défilement, qui ramène à l'accueil.
- Le lien marche sans JavaScript, à la souris comme au clavier. Si un formulaire contient des changements non enregistrés, une confirmation propose de rester sur la page.
- Le nom de fenêtre publié par FabHome est retiré : les applications ne s'en servent plus.

---

### v1.38.1 — 2026-12-08

#### Retour des applications vers le lanceur

- FabHome se nomme pour être retrouvé par les applications ; chaque application reçoit son adresse du serveur.
- Quand FabHome a ouvert l'application dans une fenêtre liée, le retour ramène à cette fenêtre ; sinon FabHome s'ouvre dans une nouvelle fenêtre, sans quitter la page en cours.
- Le port de FabHome reste configurable ; Docker Compose fournit le port public aux quatre applications.

---

### v1.38.0 — 2026-12-07

#### Mode application : fenêtres nommées et installation

- Mode application : les cartes d'outils ouvrent PretGo, Fabtrack, FabBoard et FabInventory dans une fenêtre nommée (fabsuite-pretgo, etc.) ; un second clic réutilise l'onglet au lieu d'en créer un autre.
- Manifeste PWA manifest.webmanifest avec affichage standalone, icônes 192 et 512 dérivées du logo existant et theme-color cohérent.
- Bouton « Installer l'application » quand le navigateur le propose, et page /installer avec les instructions Edge/Chrome et les commandes --app pour le repli en http://.
- Les liens vers des sites externes gardent noopener ; seules les apps de la suite utilisent la fenêtre nommée.

---

### v1.37.1 — 2026-12-07

#### Client PretGo : tournée à l'heure de départ

- Client PretGo partagé : lit le mode instantané et la durée, et affiche le bandeau pause des tournées ; aucun changement d'usage.

---

### v1.37.0 — 2026-12-07

#### Lanceur : 3 px de flou par défaut sur les cartes d'outils

- Les cartes d'outils du lanceur démarrent à 3 px de flou au lieu de 0, sans toucher au fond photo, au voile ni à la teinte.
- Les profils existants dont le flou n'a jamais été réglé (valeur absente ou 0 px, l'ancien défaut) sont alignés une seule fois sur 3 px ; toute valeur choisie entre 1 et 10 px est conservée et la migration n'est pas rejouée.
- Le curseur et l'aperçu des Réglages des outils affichent la même valeur par défaut.

---

### v1.36.0 — 2026-12-07

#### Retrait de CalDAV et des widgets calendrier

- La route CalDAV, les réglages d'identification et le widget calendrier sont retirés de FabHome.
- Les anciens réglages caldav_* et les widgets calendrier sont purgés au démarrage ; les autres widgets et les clés API des services sont conservés.

---

### v1.35.1 — 2026-12-07

#### Entretien : pied de page mobile et erreurs d'API

- Pied de page du lanceur : la ligne d'état des mises à jour se replie au lieu d'élargir la page au-delà de l'écran (téléphone en paysage, tablette) ; 390, 360, 320 et 1440 restent inchangés
- Le rafraîchissement, l'enregistrement et le test d'URL des apps n'exposent plus le détail d'une exception : message français constant, trace complète dans le journal serveur ; les erreurs 400/405 des API restent en JSON
- La palette des raccourcis est définie une seule fois côté Python et reprise pour les libellés et les teintes ; un test échoue si le CSS ou le JS en diverge

---

### v1.35.0 — 2026-12-07

#### Lanceur : choisir son thème clair ou sombre

- Le lanceur suit le thème du système (clair ou sombre) tant qu'aucun choix n'a été fait. Une installation encore en sombre repasse une seule fois en Auto, car l'ancien sombre était le défaut ; ensuite tout choix explicite est conservé.
- Nouveau bouton soleil/lune dans la barre haute du lanceur : bascule immédiate clair ↔ sombre, avec libellé accessible et aria-pressed. Accessible à l'admin comme à un utilisateur connecté, sans page de réglages.
- Le choix est enregistré par utilisateur et prend le pas sur le système ; il est conservé au rechargement. Le tableau de bord et les pages outils/raccourcis lisent la même clé.
- Le thème s'applique au lanceur, au bandeau de mise à jour, au panneau de notifications et aux cartes, en 1440 comme en 390.

---

### v1.34.0 — 2026-12-07

#### Lanceur : des mises à jour fiables et une cloche utile

- Le bandeau de mise à jour résume désormais la suite : il indique le nombre d'applications concernées et renvoie vers la page des releases, au lieu d'afficher la version d'une app avec le lien d'une autre.
- Clochette : un panneau s'ouvre et dit clairement quand il n'y a aucune notification. Le compteur n'apparaît que s'il y a réellement des notifications ; la source reste l'agrégat FabSuite existant.
- Nouveau bouton « Vérifier » dans le pied de page : il relit les versions installées puis force la comparaison GitHub sans attendre le cache de cinq minutes, et affiche le résultat (vérification en cours, à jour ou mise à jour disponible).
- Faux positif après mise à jour corrigé : le lanceur comparait les releases GitHub aux versions de la dernière annonce des apps, jamais relues depuis le lanceur. La vérification manuelle relit les manifestes avant de comparer.

---

### v1.33.3 — 2026-12-07

#### Performance : lanceur et tableau de bord

- Le lanceur lit la liste des applications une seule fois par affichage : tuiles, bandeau et pied de page partagent la même lecture.
- Les notifications et les widgets du tableau de bord interrogent les applications en parallèle, avec le même ordre et les mêmes erreurs tolérées.
- Garde-fous ajoutés : budget SQL du lanceur et un test qui vérifie le parallélisme des appels inter-apps.

---

### v1.33.2 — 2026-12-07

#### Sécurité : erreurs neutres

- Les erreurs internes des API ne renvoient plus le détail technique au navigateur ; il reste dans le journal du serveur.
- Les erreurs CalDAV et de services externes sont neutralisées de la même façon.

---

### v1.33.1 — 2026-12-07

#### Nettoyage du lanceur et des styles morts

- Nettoyage du code du lanceur : les règles CSS héritées des anciennes cartes d'outils et des écrans retirés sont supprimées (environ 560 lignes au total dans launcher.css et style.css). Le rendu est inchangé : positions et styles calculés identiques sur 3 060 valeurs mesurées en clair et en sombre, 1440 et 390, et page tableau de bord pixel pour pixel identique.
- La table des statuts d'outil n'est plus recopiée dans les routes : le lanceur lit celle de models, une seule source pour « En ligne », « Attention », « Maintenance » et « Hors ligne ».
- Fenêtre « Nouveautés » : accents rétablis dans les textes d'historique (évolutions, récente, mise à jour, renseignée, détail).
- Documentation : la règle de synchronisation des quatre copies de fabsuite_core est explicitée dans docs/APPLICATIONS.md.

---

### v1.33.0 — 2026-12-06

#### Un signal de mise à jour qui se voit

- Le badge « Mise à jour » d'une carte d'outil devient une pastille ambre pleine avec flèche ↑, texte sombre et libellé explicite. Il n'apparaît que sur une carte en ligne dont l'application annonce une version plus récente ; la pastille verte « À jour » reste discrète et une carte hors ligne n'affiche aucun badge. En fenêtre courte, quand les pastilles sont masquées pour tenir en 2 × 2, la carte à mettre à jour garde un liseré ambre.
- Le badge global de la barre haute reprend la même famille ambre, en pill contour, pour que les deux signaux se répondent sans se confondre.
- Un anneau lumineux lent de 2,8 s attire l'œil sur la carte à mettre à jour ; il est supprimé sous prefers-reduced-motion: reduce, sans clignotement ni mouvement obligatoire.
- Les contrastes sont vérifiés en clair et en sombre : badge ambre 11,13:1, badge d'en-tête 8,15:1 en clair et 10,68:1 en sombre.

---

### v1.32.0 — 2026-12-06

#### Des groupes de raccourcis sous les apps

- Le bloc « Mes raccourcis » devient un groupe parmi d'autres. Un admin peut créer, renommer, ordonner, afficher ou masquer et supprimer des groupes dans /raccourcis, accessible depuis le mode édition ; les tuiles et leur charte restent celles livrées en 1.29.0, 1.30.0 et 1.31.0.
- La migration crée la table shortcut_groups et rattache chaque raccourci existant au groupe par défaut « Mes raccourcis », sans perte. Un groupe vide ou masqué n'apparaît pas sur le lanceur. Supprimer un groupe réaffecte ses raccourcis au groupe par défaut, qui ne peut pas être supprimé.
- La zone des quatre apps FabSuite est désormais collante en haut de la page : elle reste visible pendant le défilement des groupes, y compris à 390 px. Les réglages de fond et le rendu des cartes d'outils ne changent pas.
- L'export et l'import conservent les groupes et le rattachement des raccourcis ; le formulaire de /raccourcis permet de choisir le groupe d'un raccourci.

---

### v1.31.0 — 2026-12-06

#### Le lanceur passe en mode édition

- Un bouton « Mode édition » apparaît dans la barre haute pour l'admin connecté ; un clic ouvre le lanceur en mode édition et le bouton devient « Terminer l'édition », un second clic revient au mode normal.
- Le mode est porté par ?edition=1 et n'est honoré que pour un admin : un visiteur ne voit ni bouton ni bandeau. Aucun état de session n'est conservé, donc le mode ne reste pas actif après coup.
- En mode édition, un bandeau « Mode édition » rappelle l'état et donne accès à /outils (cartes et arrière-plans) et à /raccourcis. Les cartes, les raccourcis et leurs liens restent inchangés ; le mode ne fait qu'ouvrir les écrans existants.
- Le bouton reprend les classes .btn de la suite : contour au repos, fond plein à l'état actif, mêmes arrondis, ombre et survol que les autres boutons FabHome. Sur téléphone, son libellé reste visible et l'en-tête se replie sans débordement.

---

### v1.30.0 — 2026-12-06

#### La teinte des raccourcis arrive enfin à l'écran

- La pastille colorée des raccourcis ne dépend plus de color-mix() : le serveur fournit une teinte rgba précalculée pour chaque couleur, avec sa variante sombre. Elle reste donc colorée même sur un navigateur qui ne comprend pas color-mix().
- La teinte passe à 20 % en clair et 32 % en sombre, avec une icône éclaircie précalculée en sombre. La tuile du raccourci reste blanche ou sombre, seule la pastille derrière l'icône prend la couleur, et l'icône garde sa couleur pleine en clair.
- L'aperçu de /raccourcis suit immédiatement la couleur choisie avec les mêmes variables, sans attendre l'enregistrement. Un raccourci sans couleur garde exactement le rendu précédent.

---

### v1.29.0 — 2026-12-06

#### Les cartes d'origine, avec un voile vraiment visible

- Les quatre cartes d'outils reprennent le markup et le CSS de FabHome 1.24.1 : photo en bandeau, icône en haut à gauche, pastilles EN LIGNE et À JOUR, titre, description, version, Paramètres et Ouvrir, avec le texte posé sous la photo sur le fond de la carte.
- Le voile est maintenant un calque de couleur en mode multiply posé sur la photo ; son opacité suit le curseur de voile, avec un minimum de 25 % dès qu'il est non nul et aucun voile à zéro. Le vignettage reste au-dessus et la couleur de base alimente le voile.
- L'accent de chaque application reste utilisé pour l'icône et Ouvrir, tandis que le voile prend la couleur choisie dans /outils. L'écran /outils garde ses réglages et son aperçu avec la carte d'origine.
- Sur téléphone, les cartes reprennent la disposition compacte historique, sans photo, avec l'icône, le statut et le texte.

---

### v1.28.1 — 2026-12-06

#### Les réglages de fond s'appliquent vraiment

- Les réglages de /outils ne sont plus perdus quand une application se réannonce ou rafraîchit son manifeste : le flou, le vignettage, le voile et la couleur de base sont conservés, et la couleur de base dispose désormais de sa propre colonne au lieu d'être écrasée par la couleur du manifeste.
- La couleur de base teinte la photo et reste visible, avec le vignettage, sur une carte sans photo. Le flou s'applique à un calque agrandi qui déborde de la carte, sans couture sur les bords.
- Une migration reprend les anciens réglages globaux de flou et de vignettage ainsi que la couleur déjà enregistrée, sans écraser une valeur déjà réglée ; elle est idempotente et rejouable.
- /outils affiche pour chaque application les valeurs en base et les valeurs réellement appliquées à la carte, avec l'URL ou l'absence de photo. L'aperçu de /outils et la carte de l'accueil utilisent le même composant de rendu.

---

### v1.28.0 — 2026-12-06

#### Des cartes d'outils plein cadre, avec leurs états réels

- La photo des quatre cartes d'outils occupe toute la carte, jusqu'aux coins arrondis, et le texte se pose sur le bas de l'image. Une vignette d'icône translucide apparaît en haut à gauche ; le titre passe en blanc gras et la description tient sur une ligne, avec un pied version, « Paramètres » sur FabBoard et « Ouvrir → » dans la couleur d'accent de chaque app.
- Les pastilles « EN LIGNE » et « À JOUR » reprennent l'état réel de la suite : « EN LIGNE » seulement pour une app au statut running, « À JOUR » seulement après la vérification /api/suite/updates, et jamais de pastille pour une app injoignable. La grille garde quatre colonnes en 1440, deux sur téléphone et une sur petit téléphone.
- Les réglages de /outils (photo, flou, vignettage, voile, couleur) s'appliquent toujours à la photo plein cadre avec le cadrage corrigé en 1.27.1, sans couture ni débordement. Aucune migration de base n'est nécessaire.

---

### v1.27.1 — 2026-12-06

#### Note de version 1.27.0 corrigée

- Le flou des cartes d'outils part de 0 pour garder la photo nette ; seul le vignettage reprend le réglage global. La note de 1.27.0 et le changelog sont corrigés, sans changement de comportement.

---

### v1.27.0 — 2026-12-06

#### Les cartes photo des outils et leurs réglages

- Les quatre tuiles d'outils redeviennent des cartes photo : image en couverture centrée, dégradé bas, titre, description, version et lien « Ouvrir → ». La grille 4/2 colonnes, le bandeau et les raccourcis colorés de 1.26.0 ne changent pas ; si l'image manque, la tuile icône + titre revient à la place.
- Un écran /outils réservé à l'admin règle chaque application : photo (bibliothèque, import ou URL), flou 0-10, vignettage 0-80, voile 0-50 et couleur de base, avec un aperçu de carte à côté. Les onglets Widgets et Services ne reviennent pas.
- Les réglages déjà en base (background_url, background_opacity, color) sont réutilisés tels quels ; deux colonnes nullables background_blur et background_vignette migrent sans écraser l'existant. Le flou part de 0 pour garder la photo nette, le vignettage reprend le réglage global, puis chaque app conserve ses propres valeurs. Le fond couvre et se centre sur les quatre cartes, ce qui supprime le raccord de PretGo.

---

### v1.26.0 — 2026-12-06

#### Une couleur par raccourci

- Chaque raccourci peut recevoir une couleur discrète (bleu, vert, violet, orange, cyan) depuis /raccourcis : une pastille teintée de 34 px porte l'icône, la tuile garde sa surface blanche ou sombre.
- Sans couleur, le raccourci garde exactement le rendu précédent ; la migration ajoute une colonne nullable et aucun raccourci existant n'est modifié.
- L'écran /raccourcis propose une rangée de pastilles accessibles au clavier avec un anneau sur le choix, « Aucune couleur » et un aperçu de tuile qui suit la couleur, le nom et l'icône. Les tuiles d'outils ne changent pas.

---

### v1.25.1 — 2026-12-06

#### Boutons de la suite et connexion admin

- Les boutons du lanceur et de /raccourcis retrouvent le rendu de la suite : fond plein, coins arrondis, texte compact, via une feuille de contrôles partagée avec le tableau de bord et des tokens identiques en clair et en sombre.
- La barre haute du lanceur accueille une entrée sobre « Connexion » vers l'administration ; une fois connecté, elle affiche le nom de l'admin et « Déconnexion ». La tuile « Ajouter un raccourci » reste réservée à l'admin.
- Quand le SSO est configuré, « Connexion » passe par le fournisseur OIDC ; sans SSO, elle utilise la page de connexion locale, sans changer le HTML du lanceur.

---

### v1.25.0 — 2026-12-06

#### Réglages allégés et lanceur clair/sombre

- Le menu Réglages ne garde que le thème (Clair/Sombre) et l'export/import JSON ; les onglets Widgets, Services et Icônes, le titre de la page, le mode d'accueil et l'intervalle de rafraîchissement disparaissent, les données existantes restent en base en lecture seule.
- La bibliothèque d'icônes rejoint l'écran /raccourcis : icône du site, image importée ou nom Bootstrap, avec aperçu, sélection et suppression, et les raccourcis peuvent afficher une image.
- Le lanceur / suit le thème enregistré : palette claire alignée sur les tokens de la maquette, sombre lisible avec la même hiérarchie, boutons Bootstrap de la suite inchangés.

---

### v1.24.1 — 2026-12-06

#### Correction du titre de la release 1.24.0

- Le titre de la release 1.24.0 est publié sans préfixe dupliqué. Aucun changement fonctionnel.

---

### v1.24.0 — 2026-12-06

#### Boutons de la suite et suivi des mises à jour

- Les boutons du lanceur et de l'écran des raccourcis reprennent ceux de la suite (Bootstrap .btn), plus aucun style de bouton local.
- Une pastille « Mise à jour dispo » apparaît dans la barre haute uniquement quand une release plus récente est publiée, avec le numéro de version.
- Le pied de page affiche la version de FabHome et celle des apps déjà annoncées, ainsi que l'heure de la dernière vérification des mises à jour.

---

### v1.23.0 — 2026-12-06

#### Accueil lanceur : outils, raccourcis et bandeau PretGo

- La page d'accueil devient un lanceur : outils FabSuite, raccourcis web et une seule alerte du jour, sur ordinateur comme sur téléphone.
- Bandeau « ce qui presse aujourd'hui » alimenté par PretGo en lecture seule ; masqué sans erreur si PretGo est injoignable ou non configuré.
- Raccourcis stockés en base et modifiables par l'admin : ajout, renommage, URL, suppression et ordre depuis /raccourcis.
- Le tableau de bord configurable (grille, widgets, profils) reste disponible sur /tableau-de-bord.

---

### v1.22.0 — 2026-12-06

#### Connexion FabDesk (OIDC) optionnelle

- FabHome peut ouvrir la session d'administration depuis le Keycloak FabDesk : bouton « Se connecter avec FabDesk », PKCE S256, state et nonce en session, vérification RS256 du jeton et contrôle du groupe admin.
- Le SSO reste inactif par défaut ; sans FABSUITE_OIDC_*, la connexion locale, la page et la déconnexion sont inchangées. La déconnexion SSO ferme aussi la session du fournisseur.

---

### v1.21.1 — 2026-12-06

#### Socle OIDC partagé (inactif)

- Le socle partagé embarque un module OIDC inerte par défaut : configuration, PKCE S256, échange de code et vérification RS256 des ID tokens.
- Aucune route, session ni page de connexion ne change ; OIDC reste désactivé sans FABSUITE_OIDC_ENABLED.

---

### v1.21.0 — 2026-12-05

#### Récupération admin et révocation des sessions

- Le socle partagé expose session_version : un changement de mot de passe ou un reset révoque les sessions des autres navigateurs.
- Le CLI local suite_admin.py réinitialise admin sans route HTTP, avec sauvegarde 0600, écriture atomique et audit auth_reset_cli.
- Le mot de passe est fourni par génération ou entrée standard uniquement, jamais en argument.

---

### v1.20.1 — 2026-12-05

#### Sauvegardes SQLite cohérentes

- Le socle partagé FabHome embarque une copie SQLite cohérente qui inclut le journal WAL, sans archiver les fichiers -wal/-shm à la place de la base.

---

### v1.20.0 — 2026-12-05

#### Écritures protégées et appels sortants sécurisés

- Les écritures FabHome restent réservées à l'administration ; le diagnostic d'un service demande une session admin, tandis que le changement de profil reste public.
- Les appels sortants vérifient désormais les certificats TLS et refusent les métadonnées cloud, le link-local et le loopback non configuré ; la taille des réponses et les redirections sont bornées.
- Le CORS « * » est retiré de /api/suite/* : le hub et les applications sont utilisés en même origine.
- Certificats auto-signés du LAN : FABHOME_ALLOW_INSECURE_TLS=1 rétablit explicitement l'ancien comportement (voir SECURITY.md).

---

### v1.19.0 — 2026-12-05

#### Secrets protégés dans l'interface et les exports

- Les mots de passe CalDAV et les clés API des services ne sont plus renvoyés à la page d'accueil : les formulaires indiquent seulement « défini » et un champ vide conserve la valeur existante.
- L'export de configuration masque les secrets par défaut ; l'export complet (?include_secrets=1), l'import et les uploads demandent une session administrateur, et l'export complet est journalisé.
- Un export masqué réimporté conserve les secrets déjà enregistrés ; une case explicite permet de les effacer.
- Après mise à jour, renouveler les secrets qui ont pu être affichés par une version antérieure (voir SECURITY.md).

---

### v1.18.0 — 2026-12-05

#### Illustrations du launchpad : défauts plus contrastés

- Valeurs de base des illustrations du launchpad : 3 px de flou, 30 % de voile coloré et 80 % de vignettage, pour des cartes plus contrastées et un texte plus lisible.
- Les installations encore sur les anciennes valeurs de base (2 px, 14 %, 45 %) sont alignées une fois ; tout réglage personnalisé par l'utilisateur est conservé.
- Réglages → Apparence continue de régler le flou (0 à 10 px), le voile (0 à 50 %) et le vignettage (0 à 80 %) par profil.

---

### v1.17.0 — 2026-12-05

#### Réglages du voile et du flou du launchpad

- Réglages → Apparence : le flou (0 à 10 px), le voile coloré (0 à 50 %) et le vignettage (0 à 80 %) des illustrations du launchpad sont désormais réglables.
- Le launchpad se met à jour pendant le déplacement des curseurs ; les valeurs sont bornées côté serveur et enregistrées par profil. Valeurs par défaut : 2 px de flou, 14 % de voile et 45 % de vignettage.
- Correction : les variables de flou et de voile ne sont plus réinitialisées par chaque carte ; le réglage global s'applique réellement aux illustrations.

---

### v1.16.1 — 2026-12-05

#### Correction du launchpad mobile

- Mobile : les cartes du launchpad reprennent leur disposition compacte sans vignette d'illustration résiduelle ; l'image n'est plus insérée comme une cellule supplémentaire dans la grille.
- Le voile coloré, le flou et le cadrage PretGo restent actifs sur les cartes illustrées à partir de 769 px.

---

### v1.16.0 — 2026-12-05

#### Voile coloré et flou sur le launchpad

- Launchpad : chaque illustration reçoit un voile transparent de la couleur du lien « Ouvrir » de son application ; les images personnalisées restent affichées en entier.
- Les illustrations sont légèrement floutées (2 px) pour garder le texte, les badges et les statuts lisibles sans masquer le visuel.
- PretGo : le cadrage de l'illustration est décalé vers le bas pour conserver l'échange de matériel et le clavier dans le bandeau.
- Le vignettage et les réglages d'opacité existants restent appliqués par-dessus l'image.

---

### v1.15.0 — 2026-12-04

#### Mise à jour FabHome dans le launchpad

- Launchpad : la vérification GitHub inclut maintenant les releases fabhome-v*. Une mise à jour de FabHome apparaît dans le statut de la suite et dans la liste des mises à jour disponibles, sans carte ni bouton dédié.
- Affichage : la release FabHome est présentée comme celle des autres applications (nom, version, extrait, lien) et compte dans le libellé « n mises à jour disponibles ».

---

### v1.14.0 — 2026-12-04

#### Launchpad en média object

- Les cartes du launchpad reprennent la maquette Media Object : l'illustration entière (ratio 1200×561) occupe le haut de la carte, le texte reposant sur un fond uni en dessous.
- L'icône de l'application et les badges En ligne / À jour restent en surimpression sur l'image, avec un fond translucide pour rester lisibles.
- Les réglages d'opacité et de vignette continuent de s'appliquer au média, et les illustrations personnalisées restent prises en charge.
- Le texte utilise toute la largeur de la carte et la description reste limitée à deux lignes.

---

### v1.13.0 — 2026-12-04

#### Illustrations définitives du launchpad

- Les cartes du launchpad affichent les illustrations définitives livrées avec FabHome : Fabtrack (suivi des consommations), PretGo (prêt de matériel), FabBoard (écran d'atelier) et FabInventory (parc logiciel).
- Les images sont incluses dans l'installation et servent de visuel par défaut ; un upload personnalisé continue de les remplacer, et « Retirer » rétablit le nouveau visuel.
- Fichiers WebP 1200×561 px, moins de 100 Ko chacun : le launchpad reste net sans alourdir le chargement.

---

### v1.12.0 — 2026-12-04

#### Illustrations du launchpad plein cadre et vignettage

- L'illustration de fond couvre desormais toute la carte du launchpad (cadrage centre, cover), au lieu d'un bandeau colle a droite.
- La description des applications est limitee a deux lignes pour laisser plus de place au visuel.
- Un vignettage reglable assombrit les bords de l'image : 45 % par defaut, de 0 a 80 % dans Reglages > Apparence.
- Pour un rendu net, prevoir une image d'environ 1200x560 px (ratio 2:1), WebP ou JPEG, moins de 2 Mo.

---

### v1.11.1 — 2026-12-03

#### Launchpad lisible dans les deux thèmes

- L'opacité par défaut des illustrations passe à 20 % : les visuels restent discrets en thème sombre et deviennent lisibles en thème clair. Les applications encore réglées à 15 % par la version 1.11.0 sont alignées une seule fois ; les autres valeurs choisies sont conservées.
- Les illustrations sont plus compactes et décalées à droite, avec un voile renforcé : le nom et la description ne croisent plus les traits.
- Le compteur du launchpad ne compte plus que les cartes affichées (FabHome exclu), et les vignettes des réglages montrent l'illustration entière.

---

### v1.11.0 — 2026-12-03

#### Illustrations du launchpad

- Chaque carte du launchpad affiche une illustration de fond propre à l'application (Fabtrack, PretGo, FabBoard, FabInventory) : le rôle de l'app se lit d'un coup d'œil, sans ouvrir sa description.
- L'opacité de chaque illustration se règle de 0 à 50 % dans Réglages → Apparence ; le volet dégradé de la carte garde le nom et la description lisibles dans tous les thèmes.
- Un administrateur peut remplacer l'illustration par sa propre capture (PNG, JPEG ou WebP, 2 Mo max). L'image est stockée dans le volume de données, validée par sa signature réelle, et « Retirer » rétablit le visuel par défaut.

---

### v1.10.0 — 2026-12-01

#### Poignée de redimensionnement Bento

- En mode édition, une poignée sur le bord droit de chaque carte permet de la faire glisser entre les quatre largeurs Bento (3, 6, 9 et 12 sur 12). La largeur est enregistrée au relâchement ; si elle chevauche une autre carte, la carte revient à sa taille d'origine avec un message.

---

### v1.9.3 — 2026-12-01

#### Réglages et modales : onglets compacts et focus propre

- Réglages : les cinq onglets tiennent sur une ligne même sur écran étroit ; la fermeture des modales ne laisse plus le focus dans un contenu masqué, ce qui supprime l'avertissement d'accessibilité de Bootstrap.

---

### v1.9.2 — 2026-12-01

#### Réglages : retrait de l'onglet FabBoard

- Réglages : l'onglet FabBoard disparaît ; son URL vient désormais du registre des applications FabSuite, et le launchpad fournit l'accès direct comme le lien vers les paramètres FabBoard.

---

### v1.9.1 — 2026-12-01

#### Modifier le widget : largeurs Bento et réglages allégés

- Modifier le widget : la largeur s'exprime en fractions Bento (3/12 à 12/12), comme pour les groupes, et la hauteur ainsi que les tailles d'icône et de texte héritées de l'ancienne grille disparaissent.

---

### v1.9.0 — 2026-12-01

#### Launchpad et menus d'édition allégés

- Launchpad : la commande de mise à jour s'affiche en texte sélectionnable, sans copie automatique, pour ne plus déclencher les alertes ClickFix.
- Modifier le groupe : la largeur s'exprime en fractions Bento (3/12 à 12/12), et la hauteur ainsi que les tailles de texte héritées de l'ancienne grille disparaissent.
- Réglages : l'onglet FabLab Suite et les modales d'ajout manuel sont retirés, les applications étant enregistrées nativement par l'installation et la mise à jour.

---

### v1.8.1 — 2026-11-30

#### Launchpad et vérification des mises à jour fiabilisés

- Launchpad : le bloc « Applications FabSuite » affiche à nouveau ses titres et ses mises à jour ; une erreur de portée JavaScript laissait les panneaux vides.
- Vérification des mises à jour : repli borné à 6 s, watchdog de 15 s et libération garantie du bouton, sans relire les manifestes au chargement.

---

### v1.8.0 — 2026-11-30

#### Accueil Bento et launchpad fiabilisés

- Accueil : la disposition Bento est persistée (6/3/3 + 6/6), les badges de largeur sont visibles en édition et le rendu se rapproche de la maquette.
- Launchpad : l'ancien widget FabSuite masqué ne bloque plus les cases de la grille ; sa place se libère quand une autre carte la réclame, sans jamais superposer deux cartes.
- Bouton Vérifier : la vérification automatique au chargement ne désactive plus le bouton et ne relit plus les manifestes ; un clic l'occupe le temps du contrôle puis le libère, même si l'affichage échoue.

---

### v1.7.4 — 2026-11-15

#### Cache et compression HTTP

- Le navigateur garde desormais les fichiers CSS, JavaScript et images une heure (Cache-Control public, max-age=3600), ce qui supprime une revalidation a chaque page ; les pages HTML et les reponses JSON sont compressees en gzip quand le navigateur l'accepte (Vary: Accept-Encoding).

---

### v1.7.3 — 2026-11-15

#### Attente de verrou SQLite

- Attente de verrou : chaque application attend jusqu'a 5 secondes qu'une ecriture concurrente libere la base SQLite, au lieu d'echouer immediatement sur un "database is locked".

---

### v1.7.2 — 2026-11-15

#### Tests automatises dans la CI

- Nouvelle suite de tests FabHome : accueil, API des profils (creation, renommage, suppression, refus du profil par defaut), sante et manifeste FabSuite.
- Les tests FabHome et FabInventory tournent desormais a chaque push dans le job matriciel de la CI.

---

### v1.7.1 — 2026-05-14

#### Lisibilité des cellules et des widgets

- Cellules carrées restaurées : la mesure se fait sur la hauteur réelle de la cellule, sans débordement de la grille.
- Libellés des raccourcis toujours visibles, y compris dans les petites cellules.
- Dimensionnement de la grille et des widgets entièrement en CSS pour un rendu stable à toutes les résolutions.
- Correction de l'affichage des informations tronquées dans les widgets de liste.

---

### v1.7.0 — 2026-05-13

#### Grille 16:9, cellules carrées et bibliothèque d'icônes

- Grille fixe 16×9 cellules carrées : les cellules s'adaptent automatiquement à la résolution de l'écran sans jamais déborder (calcul min largeur / hauteur viewport).
- Widget Raccourci enrichi : prévisualisation de l'icône en temps réel, extraction automatique du favicon depuis l'URL du lien, upload d'une image personnalisée.
- Bibliothèque d'icônes intégrée : retrouvez directement dans la modale toutes les images que vous avez uploadées pour les sélectionner en un clic.
- Onglet Icônes dans les Réglages : gérez votre bibliothèque d'icônes (ajout et suppression) sans quitter FabHome.

---

### v1.6.0 — 2026-04-28

#### Fiabilité popup et robustesse des mises à jour

- Popup Nouveautés fiabilisée : détection basée sur signature complète de release et non plus uniquement la version.
- Chargement des notes de release via URL statique Flask pour un comportement plus robuste.
- Migrations SQLite durcies : version de schéma tracée dans la base et contrôlée au démarrage.
- Suivi centralisé des migrations avec historique idempotent pour limiter les régressions de mise à jour.
- Validation de compatibilité schéma au boot du hub avant activation complète des services.

---

### v1.5.0 — 2026-04-11

#### Popup de nouveautés centralisée

- Ajout de la popup de nouveautés basée sur fichier JSON.
- Ajout d'un lien footer pour reconsulter les mises à jour à tout moment.
- Affichage conditionnel une fois par release via signature stockée localement.

---

### v1.4.2 — 2026-03-21

#### Confort de navigation et UX d'accueil

- Autofocus automatique sur la barre de recherche au chargement de la page.
- Amélioration de la fluidité du flux de recherche pour un usage quotidien plus rapide.

---

### v1.4.0 — 2026-03-15

#### Personnalisation des groupes et widgets

- Ajout de la couleur de fond par groupe pour différencier visuellement les zones.
- Ajout d'un widget dédié pour enrichir le tableau de bord FabHome.

---

<!-- changelog:end -->
