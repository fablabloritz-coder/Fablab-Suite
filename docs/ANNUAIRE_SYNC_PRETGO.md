# Annuaire PretGo — synchro Pronote et autres sources

**Date** : 7 décembre 2026 · **État** : implémenté et testé avec des élèves
injectés ; **aucune vérification sur un compte Pronote réel disposant des
droits élèves n'a pu être faite depuis ce poste** (voir §7).

> **Intégration Pronote désactivée par défaut (16/12/2026).** Aucun appel
> vers Pronote n'est émis et les écrans liés sont masqués. Le code et les
> données restent en place ; réactiver avec `FABSUITE_PRONOTE_ENABLED=1` dans
> le fichier d'environnement de la suite (`fabsuite-ubuntu.env` en stable,
> `.env` du dossier bêta pour `servlefchr`) puis redémarrer la suite.

## 1. Ce que fait la synchro

> **L'Annuaire FabHome est la seule source des personnes.** Depuis la correction
> PT-3 (24/12/2026), l'écran `/personnes/importer` ne crée, ne modifie et ne
> désactive plus aucune personne : il rapproche le fichier CSV de l'Annuaire en
> lecture seule et renvoie les absents vers `/annuaire/ajouter`. La table locale
> `personnes` reste en place comme historique (prêts, réservations, liste
> rouge) ; le code Pronote ci-dessous reste désactivé par défaut (PT-4 latent).

Pronote ne sert qu'à **proposer un diff** :

- **ajout** d'un élève présent dans Pronote et absent de PretGo, avec sa classe ;
- **classe** : seule la colonne `classe` change ;
- **désactivation** d'un élève absent de Pronote — jamais de suppression ;
- **réactivation** d'une personne déjà connue mais inactive, sans doublon ;
- **rattachement** d'une personne locale à son identifiant Pronote.

Rien n'est appliqué sans cases cochées et bouton « Appliquer la sélection ».
Aucune synchro automatique n'existe ; la préparation du diff est elle-même un
bouton.

## 2. Droits Pronote réellement nécessaires

Lire l'annuaire demande **plus** que le droit « consulter le menu » :

- voir les **classes** de l'établissement (liste des classes du compte) ;
- voir la **liste des élèves d'une classe** (`ListeRessources`, onglet 105),
  avec la période scolaire courante. C'est le même accès que la tournée du jour.

Les libellés exacts des droits varient selon la version de Pronote ; ce qui
compte est que le compte voie les classes et leurs élèves. Sans cela, PretGo
affiche un refus actionnable (réglages Pronote, aucun message brut) au lieu
d'un diff vide trompeur. La classe n'est **jamais** utilisée pour reconnaître
une personne.

## 3. Rapprochement

Ordre strict :

1. `pronote_id` identique (rattachement déjà validé) ;
2. nom + prénom **normalisés** (sans accents, casse ni ponctuation) avec la
   même date de naissance quand les deux côtés en ont une ;
3. nom + prénom **uniques des deux côtés** quand la date manque.

Un homonyme (plusieurs candidats locaux, ou plusieurs élèves Pronote du même
nom) n'est jamais fusionné : il apparaît en « À vérifier », hors sélection.
Un identifiant Pronote déjà enregistré n'est **jamais** remplacé par simple
homonymie : un identifiant différent produit aussi une ligne « À vérifier »,
et la personne locale n'est pas désactivée dans le même diff.
Les personnes locales **sans `pronote_id`** et absentes de Pronote ne sont
jamais désactivées : enseignants, agents et saisies manuelles restent hors du
périmètre.

## 4. Départs bloqués

Un élève absent de Pronote ne peut pas être désactivé si :

- il a un **prêt non rendu** ;
- ou une **réservation à venir** (demandée/confirmée dont la fin n'est pas
  passée).

La ligne indique lequel des deux bloque, avec l'objet ou la date. Si le nombre
de départs dépasse un tiers des personnes rattachées (ou 5), un avertissement de
volume demande une confirmation explicite : c'est le garde-fou contre un compte
Pronote qui ne verrait qu'une partie des classes. L'historique
reste lisible : `personnes.actif = 0`, aucun prêt n'est modifié, et
`prets.classe_snapshot` conserve la classe de l'époque.

## 5. Journal et réversibilité

Chaque application écrit une ligne dans `annuaire_sync_log` : date, nombre
d'ajouts, de classes, de rattachements, de réactivations, de désactivations et
de départs bloqués, plus le détail nominatif. Le journal est affiché en bas de
`/annuaire/synchronisation`.

Une personne désactivée peut être réactivée par la synchro suivante si elle
réapparaît ; elle n'est jamais recréée.

## 6. Brancher une autre source (CSV, MME, autre ENT)

Le cœur (`PretGo/annuaire_sync.py`) ne connaît que des `SourcePerson` :
`source_id`, nom, prénom, classe, date de naissance. Il suffit de produire
cette liste :

| Source | Où brancher | Ce qui change |
|---|---|---|
| CSV | `/personnes/importer` : rapprochement lecture seule avec l'Annuaire (personnes trouvées, homonymes, absentes ; renvoi vers `/annuaire/ajouter`) | aucune création ni modification de personne locale |
| MME / autre ENT | nouveau `PretGo/pronote_annuaire.py` équivalent, par ex. `PretGo/annuaire_ent.py` | une fonction `fetch_students() -> list[SourcePerson]` |
| Saisie manuelle | pages Personnes existantes | rien : la synchro ne touche pas les personnes sans `pronote_id` |

**À changer** : le module de source et son import dans
`PretGo/routes/annuaire.py` ; éventuellement un réglage de choix de source dans
`PretGo/routes/admin.py` et `templates/admin_reglages.html`.

**À ne pas changer** : `PretGo/annuaire_sync.py` (diff, blocages, journal),
`PretGo/database.py` (colonnes et journal), `templates/annuaire_sync.html`,
les personnes, les prêts et les réservations.

## 7. Vérification réelle et limites

Aucun identifiant Pronote n'est disponible sur ce poste. À faire avec un
compte ayant les droits élèves :

1. **Préparer** : `/personnes` → « Synchro Pronote » → « Préparer l'aperçu ».
   Attendu : les compteurs correspondent à l'écart réel, sans erreur de droit.
2. **Valider** : cocher quelques lignes, appliquer, vérifier le résumé et le
   journal ; les personnes non cochées ne changent pas.
3. **Contrôler un départ** : un élève avec prêt ouvert ou réservation à venir
   doit être bloqué avec le motif ; un élève libre doit passer inactif.

Limites assumées : les libellés de droits Pronote ne sont pas vérifiés sur un
serveur réel ; le rapprochement CSV avec l'Annuaire affiche un résultat par
ligne (trouvée, homonyme, absente) sans aucune écriture ; aucune source
alternative (MME/ENT) n'est implémentée ni testée.

## 8. Correspondance avec l'Annuaire FabHome

L'écran `/correspondance-annuaire` (ou `/personnes/correspondance-annuaire`,
menu Admin → Correspondance Annuaire) rapproche les personnes PretGo des fiches
actives et archivées de l'Annuaire FabHome. Il est indépendant de la synchro
Pronote.

- **Mise à jour depuis FabHome** : le bouton « Mettre à jour depuis l'Annuaire »
  lit directement `GET /api/annuaire/humains` sur FabHome (jeton partagé de la
  Suite `PRETGO_API_TOKEN`, déjà présent dans les deux conteneurs) et enregistre
  le snapshot local `data/annuaire_snapshot.json`. Aucun fichier à télécharger,
  aucune saisie manuelle. À la première ouverture de l'écran, si aucun snapshot
  n'existe encore, la mise à jour démarre automatiquement et l'écran l'indique.
  Si FabHome ne répond pas ou refuse l'accès, un message clair s'affiche en
  français et le snapshot précédent reste intact. Le chargement d'un fichier
  JSON ou CSV reste disponible en secours seulement ; un CSV d'import FabHome
  (sans identifiants internes) est refusé avec un message qui renvoie vers le
  bouton direct, sans message technique « h-XXXX requis ».
- **Adresse de FabHome** : déduite des variables de la Suite, aucune adresse en
  dur dans le code : `FABHOME_URL` si renseignée (le Compose racine la fixe par
  défaut au service `fabhome`), sinon l'origine de `FABHOME_OIDC_REDIRECT_URL`.
  Si un déploiement fournit `FABSUITE_LOCAL_IP` et `FABHOME_PORT`, ils servent
  aussi de repli.
- **Sécurité** : l'API FabHome accepte la session administrateur habituelle ou
  le jeton partagé `PRETGO_API_TOKEN` (en-tête `X-FabSuite-Token` ou
  `Authorization: Bearer`) pour ce seul appel serveur à serveur. Sans jeton
  valide, la réponse reste 401/302 comme avant.
- **Normalisation des noms** : seules les lettres comptent dans le nom et le
  prénom (accents, casse, ordre des mots, chiffres et caractères spéciaux
  `*`, `_`, `@`, `#`, tirets et ponctuation ignorés). Un compte local comme
  `Laurent AGENOR` correspond donc à la fiche `_AGENOR` comme à une fiche
  active `AGENOR`.
- **Fiches archivées** : les fiches `archive` de l'Annuaire restent des
  personnes rapprochables (snapshot et index de candidats), sans être
  désarchivées. Quand une fiche active et une fiche archivée ont la même
  identité normalisée (doublon technique, ex. `_LAMBERT` et `LAMBERT`), la
  fiche active est prioritaire : l'archive est retirée des candidats et une
  décision manuelle vers cette archive est refusée avec un message clair. Une
  archive de catégorie incompatible avec la personne locale est ignorée (un
  élève homonyme d'un ancien enseignant archivé reste sans fiche). Les fiches
  archivées ne captent aucun compte Keycloak (voir § Keycloak ci-dessous) :
  seul le lien PretGo ↔ Annuaire (personne) est concerné ici.
- **Keycloak** : l'archivage d'une fiche Annuaire reste exclusif pour la
  connexion : une fiche archivée ne porte ni `keycloak_sub` ni compte de
  connexion et ne peut pas capter un compte Keycloak. Le rapprochement
  PretGo ↔ Annuaire est indépendant de la connexion ; aucune archive n'a de
  `keycloak_sub` ni de `profil_code`, donc aucun conflit.
- **Proposition** : identifiant Pronote identique s'il existe des deux côtés,
  puis nom + prénom normalisés (avec date de naissance si les deux côtés en ont
  une). Un nom unique produit une proposition « À confirmer » (fiche active ou
  archivée, cette dernière signalée par un badge « archivée ») ; plusieurs
  candidats restent « Ambiguës » ; une personne absente est « Sans fiche » avec
  l'étiquette « à rattacher ». Rien n'est confirmé automatiquement et aucune
  fiche n'est créée.
- **Décisions** : confirmer une proposition, choisir parmi les candidats,
  chercher une fiche, rattacher manuellement, détacher, écarter une proposition
  ou une ambiguïté (« Laisser tel quel ») ou rétablir l'alerte. Tout est
  enregistré dans `data/correspondance_annuaire.json` (liens, personnes
  laissées telles quelles, historique des changements et ancien nom local).
  L'écran affiche l'historique récent des décisions et permet de réinitialiser
  les liens locaux (utile si le fichier local est corrompu), sans toucher aux
  bases.
- **Confirmer les liens sûrs** : le bouton « Confirmer les liens sûrs »
  confirme en une fois toutes les propositions 🟡 non ambiguës, c'est-à-dire
  les cas « À confirmer » par nom + prénom (`nom_unique` ou `nom_et_date`) avec
  une seule fiche candidate (active ou archivée) et sans ancien lien. Les 🟠 ambiguës
  (homonymes), les ⚪ sans fiche, les personnes laissées telles quelles, les
  fiches disparues et les rapprochements par identifiant Pronote au nom
  divergent restent hors du lot. Rien n'est automatique : c'est un clic de
  l'admin. Une modale annonce le nombre de liens à confirmer et demande
  confirmation. Chaque lien est enregistré comme une confirmation individuelle
  (donc détachable un par un) et l'historique reçoit un événement de bilan ;
  le message final donne le nombre confirmé et le restant (🟡 à confirmer,
  🟠 ambiguës, ⚪ sans fiche à rattacher). Rien n'est écrit dans l'Annuaire.
- **Annuaire prioritaire** : en cas de divergence de nom, de catégorie ou de
  date, la fiche Annuaire fait foi à l'affichage ; le nom local PretGo reste
  conservé. Ni la base de l'Annuaire ni les tables métier de PretGo ne sont
  modifiées.
- **Étiquette** : les personnes sans fiche portent le badge « À rattacher » sur
  la liste Personnes, la fiche de modification et le détail d'un prêt.
- **Sauvegarde / restauration** : les deux fichiers JSON locaux sont inclus
  dans les sauvegardes `.pretgo` (dossier `correspondance/`) et restaurés avec
  la base. Si une archive plus ancienne ne les contient pas, les fichiers
  locaux présents sont retirés pour ne pas réappliquer d'anciens liens.

API admin : `GET /api/correspondance-annuaire/etat`,
`POST /api/correspondance-annuaire/mettre-a-jour`,
`POST /api/correspondance-annuaire/snapshot`,
`POST /api/correspondance-annuaire/confirmer-liens-surs`,
`POST /api/correspondance-annuaire/decision`,
`POST /api/correspondance-annuaire/reinitialiser`,
`GET /api/correspondance-annuaire/annuaire?q=...`. Les routes d'écriture sont
rattachées à l'action d'accès existante `pretgo.people.manage`.
