# 📦 PretGo

Application web de gestion de prêt de matériel pour **établissements scolaires** — Python/Flask, SQLite, zéro installation requise. Interface moderne et tactile, base de données locale, aucun cloud requis.

![Python](https://img.shields.io/badge/Python-3.8+-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0-green?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-local-lightgrey?logo=sqlite&logoColor=white)
![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-purple?logo=bootstrap&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

---

> **Monorepo** : PretGo est développé et publié dans [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite). Le dépôt racine fournit le déploiement Docker unifié, la CI, les tests de contrat et les notes de version des cinq applications.

## 🎯 À quoi ça sert ?

Vous gérez le matériel informatique d'un établissement scolaire (collège, lycée…) et vous avez besoin de :

- **Suivre qui a emprunté quoi** et depuis quand
- **Être alerté des retards** de restitution
- **Gérer un inventaire** de matériel avec numéros de série, étiquettes, images
- **Exporter** facilement des listes en CSV, **rapprocher** un fichier CSV de personnes avec l'Annuaire et importer le matériel en CSV
- **Imprimer des étiquettes** avec code-barres pour le matériel
- **Consulter des statistiques** détaillées sur l’activité de prêt
- **Personnaliser l’interface** : thème couleur, mode sombre, champs dynamiques

Cette application tourne **en local** sur votre poste — aucun serveur externe, aucune donnée dans le cloud.

---

## ✨ Fonctionnalités

### Gestion des prêts
- Création rapide de prêt avec autocomplétion des personnes et du matériel
- Durée configurable : heures, jours, fin de journée (heure configurable), date précise (calendrier visuel Flatpickr), ou durée par défaut
- Retour en un clic avec mise à jour automatique de l'état du matériel
- Détail, modification et suppression de chaque prêt
- Historique complet des prêts restitués

### Gestion des personnes
- Fiche personne avec nom, prénom, catégorie (élève, enseignant, agent…) et classe
- Catégories personnalisables avec icônes, couleurs et badges visuels
- Rapprochement CSV avec l'Annuaire FabHome (lecture seule : aucune création, modification ni désactivation locale ; les personnes absentes renvoient vers l'ajout d'une fiche dans l'Annuaire)
- Suppression logique (soft delete) — les personnes avec des prêts actifs sont protégées

### Inventaire de matériel
- Fiche matériel : type, marque, modèle, n° de série, n° d'inventaire, état, image
- Numérotation automatique par préfixe de catégorie (ex : `PC-00001`, `VID-00012`)
- Catégories de matériel personnalisables avec préfixes
- Import CSV en masse (avec gabarit dynamique et aperçu des premières lignes avant envoi)
- Synchronisation automatique de l'état (disponible / prêté) avec les prêts

### Étiquettes & impression
- Génération d'étiquettes avec code-barres pour le matériel inventorié
- Mise en page optimisée pour impression sur planches d'étiquettes
- Support optionnel d'imprimante Zebra (ZPL via port série)

### Alertes & suivi
- Tableau de bord avec alertes de prêts en dépassement
- Badge de notification dans la barre de navigation
- Export CSV des alertes en cours
### 📧 Rappels email automatiques (NEW)
- **Scheduler automatique** : configurations des jours, heures et minutes pour les envois
- **Tentatives de rappel** : suivi du nombre de relances par prêt (max configurable, par défaut 3)
- **Anti-spam** : blocage automatique après limite de tentatives pour éviter la surcharge
- **Template configurable** : personnalisez le corps du rappel avec variables (`{nom}`, `{prenom}`, `{depassement}`, etc.)
- **Rappel de réservation J-1** : un email la veille du retrait aux réservations confirmées, avec son interrupteur et son journal dédiés ; un seul envoi par réservation, sans toucher aux rappels de retard
- **Historique complet** : dashboard d'administration avec filtres (statut, date) et export CSV
- **FabHome Integration** : notifications centralisées dans le hub FabHome (alertes en temps réel)
- **Tracking robuste** : tentative N/M, statuts détaillés (Envoyé / Erreur / Bloqué), messages d'erreur SMTP stockés

👉 **Documentation complète** : voir [SYSTEM_EMAIL_GUIDE.md](SYSTEM_EMAIL_GUIDE.md)



### Administration
- **Première connexion guidée** : identifiant `admin`, mot de passe par défaut `1234`, personnalisation obligatoire au premier lancement
- Compte commun à la suite, stocké haché dans `data/admin_auth.json` (scrypt/pbkdf2)
- Cookie de session propre à PretGo : aucune connexion croisée avec les autres applications
- Réglages : durée par défaut, heure de fin de journée, nom de l'établissement, taille des étiquettes
- **Personnalisation du bip sonore** lors des scans webcam : choix du volume et du type de bip (sine, carré, triangle, dent de scie), test instantané, réglages persistants sur toutes les pages
- Réinitialisation de la base de données
- Génération de données de démonstration dynamiques (s'adapte aux catégories configurées)
- **Configuration email SMTP** : test connexion, activation/désactivation, template customisable ; sert aussi au lien « Mot de passe oublié » quand l'adresse de référence est renseignée
- **Gestion du scheduler email** : configure horaire, jours, limite de tentatives avec interface visuelle
### Ergonomie du scan
- Bouton de scan toujours visible dans la barre de navigation
- Icône contextuelle selon le mode (webcam ou douchette)
- Bip sonore configurable à chaque scan webcam (volume/type)
- Test du bip en direct dans les réglages admin

### Import / Export
- Export CSV : prêts (tous / en cours), personnes, inventaire, alertes
- Import CSV : rapprochement des personnes avec l'Annuaire (lecture seule), inventaire (avec détection des doublons)
- Gabarits CSV dynamiques : les fichiers téléchargeables reflètent automatiquement les catégories configurées dans l'application

---

### Tournée du jour (Pronote)

> **Désactivée par défaut.** Aucune requête n'est envoyée vers Pronote et les
> pages Tournée, Synchro annuaire, import Pronote et réglages Pronote redirigent
> proprement. Le code, les routes et les données existantes sont conservés.
> Réactivation complète, sans ressaisir le mot de passe : mettre
> `FABSUITE_PRONOTE_ENABLED=1` dans le fichier d'environnement de la suite
> (`fabsuite-ubuntu.env` en stable, `.env` du dossier bêta pour `servlefchr`, ou
> `.env` de PretGo) puis redémarrer PretGo. La valeur `0` ou absente laisse
> l'intégration coupée.

La page **Tournée du jour** est disponible sur **`/tournee`** et dans la
navigation (« Tournée »). Elle demande la connexion administrateur de PretGo :
contrairement aux pages de prêt publiques, elle affiche des noms d'élèves et
n'est donc pas exposée sans session.

Elle couvre par défaut la **journée complète 08:00–18:00** et garde l'heure
courante comme point de repère (« maintenant »). Une **plage personnalisée**
reste possible dans l'option avancée du formulaire, jamais dans le chemin
normal. Les cours déjà terminés ne sont plus affichés : à 12h30 la tournée
liste ce qui reste à faire, pas l'historique du matin.

Elle affiche les quatre rubriques utiles sur téléphone : **Tournée** (groupée
par créneau puis par salle), **Hors tournée — pause**, **Hors tournée — EPS**
et **Personnel**. Le compteur de requêtes Pronote reste discret en haut de
page. Le bouton **Interroger Pronote** (ou **Rafraîchir la tournée** quand des
données existent) lance la requête pour la date, l'heure et la plage affichées,
puis remplace les données ; « Revenir à maintenant » reprend l'heure courante.

**Pause méridienne et EPS** ne rendent plus une case vide : la fiche propose
un lieu **déduit**, jamais une certitude. Une pause avec une salle indiquée
(cantine, self…) utilise cette salle ; sinon, et pour l'EPS, elle propose le
**prochain cours avec une salle**, donc un lieu dans l'enceinte. Le gymnase
n'est jamais proposé par déduction, car il peut être hors du lycée. Sans
information raisonnable, la fiche écrit « Pas de lieu connu pour ce
créneau ».

**Salle des professeurs** : quand l'emploi du temps d'un professeur la
mentionne, elle est proposée en priorité (badge « Salle des professeurs »),
y compris pendant une heure libre, explicitement comme déduction. La
direction, la vie scolaire et les agents ne sont pas des professeurs : leur
fiche n'interroge pas d'emploi du temps. Sans salle, elle affiche le **lieu de
repli** configuré dans la page (cantine, vie scolaire, secrétariat…) ou
« Sans salle » si aucun lieu n'est configuré. Aucune salle n'est inventée.

**Personnes sans salle** : un professeur libre sans salle des professeurs, un
adulte sans lieu de repli ou un enseignant sans emploi du temps n'est ni muet
ni placé dans une salle au hasard. Il apparaît dans la carte **« Sans salle —
à localiser »** de `/tournee` et dans une section dédiée de la feuille
imprimable, avec le badge « Salle inconnue », la raison sur sa ligne (pas
d'emploi du temps, salle absente de l'EDT, aucun cours ni salle des
professeurs connu) et son matériel. Deux fiches PretGo du même professeur
(`DORN Daniel` et `#DORN`) sont fusionnées en une seule ligne : matériels
repris, mention « Doublon d'identifiant … fusionné », jamais deux arrêts ni
deux salles contradictoires. Le rapprochement d'un nom seul n'a lieu que
s'il ne correspond qu'à une personne de la tournée.

La sélection prend **tous les retards** par défaut, avec un plafond de sécurité
de **150 élèves** (`SAFETY_LIMIT` dans `tournee_lib.py`) : le coût Pronote est
d'une liste et d'un emploi du temps par **classe**, pas par élève. Quand la
sélection est partielle, les **retards les plus longs** restent (puis les prêts
les plus anciens) et un bandeau indique « X élèves sur Y retards, les plus
anciens d'abord ». Par défaut, l'affichage de la feuille de route ne change
pas : créneau, puis salle, puis nom.

L'**ordre de visite** se choisit dans la page : créneau puis salle (défaut),
salle puis créneau, retard le plus long d'abord, ou **disposition de mon
établissement**. Ce dernier mode lit d'abord la **base PretGo** (clé
`tournee_etablissement_json`, table `parametres`), puis, si la clé est absente,
le fichier de repli `PretGo/data/etablissement.json` (surchargeable par
`PRETGO_ETABLISSEMENT_CONFIG`), puis le tri par défaut. Un JSON commun à tous
les lycées : des zones ordonnées, un mode d'ordre par zone (`simple`, `etage`
ou `manuel`), des noms de salle exacts et des règles larges conservées (`L1*`),
plus une zone par défaut. Dans un même créneau, les zones passent par ordre
croissant, puis les salles selon le mode de leur zone ; les salles non
reconnues passent en dernier. Un fichier invalide n'empêche jamais l'affichage :
message clair et repli, sans plantage. La configuration étant dans la base déjà
persistée, **aucun montage de volume n'est nécessaire** pour la conserver au
rebuild.

La page **Ordre de passage** (`/tournee/etablissement`, réservée aux
administrateurs) est accessible depuis le résumé de `/tournee`. Elle lit les
salles déjà vues dans les emplois du temps Pronote, les garde dans un
catalogue séparé (30 jours), puis permet de les classer par zone, de renommer
et déplacer les zones, de choisir leur mode d'ordre et de régler un ordre
manuel par salle. Les salles absentes depuis plus de 30 jours sont masquées.
La page propose aussi la détection initiale des zones, l'ajout manuel d'une
salle, le lieu de repli du personnel, et **l'export ou l'import** du JSON
standard (validé puis enregistré, sans aucune écriture Pronote). Le fichier de
repli reste modifiable à la main pour un dépôt/versionnement.

La page **ne déclenche aucun appel Pronote au chargement** : elle lit le
dernier résultat enregistré dans la table `parametres` (clé
`tournee_derniere_donnee`, module `tournee_snapshot.py`) et s'affiche
immédiatement. Sans résultat, elle explique qu'il faut appuyer sur le bouton.
Seul le bouton interroge Pronote, pour la date, l'heure et la plage du
formulaire ; un seul calcul à la fois, borné à 25 secondes. Le nouveau
résultat **remplace** l'ancien, sans doublon, et reste disponible après un
redémarrage. En cas d'échec, le message est conservé
(`tournee_derniere_erreur`) et les anciennes données restent affichées
jusqu'au prochain succès. Le widget FabBoard lit uniquement cet instantané via
`/api/fabsuite/tournee` ; aucune tâche de fond ne lance Pronote.

La connexion se configure désormais dans **Réglages → Connexion Pronote**
(`/admin/reglages#section-pronote`), accessible aux administrateurs : URL,
identifiant, mot de passe, espace (`viescolaire`), PIN et nom d'appareil
optionnels. Les valeurs sont enregistrées dans la table `parametres` de la
base PretGo. Le mot de passe n'est jamais réaffiché : le champ revient vide
avec la mention « enregistré » et un nouveau mot de passe le remplace
seulement. Il n'est jamais journalisé, exporté ni renvoyé dans une réponse
HTML ou API ; seuls des booléens d'état sont exposés. Comme le mot de passe
SMTP, il est stocké dans la base PretGo : la base et ses sauvegardes doivent
être protégées comme tout secret local.

**Priorité : base PretGo, puis `.env` en repli.** Une instance déjà configurée
uniquement par `.env` continue donc de fonctionner sans modification ; dès
qu'une configuration complète (URL + identifiant + mot de passe) est
enregistrée en base, elle prend le relais. L'écran indique la source utilisée
et, si la base est incomplète, le repli effectif. Pour migrer une configuration
`.env` vers la base, ressaisissez le mot de passe dans le formulaire : il n'est
jamais recopié automatiquement depuis l'environnement.

Le bouton **Tester la connexion** ouvre une session en lecture seule, lit la
liste des classes puis les menus de la semaine (aucune écriture Pronote),
n'enregistre rien et borne l'attente à 8 secondes. Il distingue succès,
identifiants refusés, espace inconnu, serveur injoignable, double
authentification requise et droit « consulter le menu » manquant (ce dernier
reste un avertissement : la tournée peut fonctionner sans les menus). En cas
d'absence de configuration ou de panne, `/tournee` affiche un bouton vers
cette section et les API renvoient un champ `config_url`.

Configuration historique, conservée en repli dans le `.env` racine ou
`PretGo/.env` (jamais dans le dépôt) :

```dotenv
PRONOTE_URL=https://…/pronote/viescolaire.html?login=true
PRONOTE_USERNAME=…
PRONOTE_PASSWORD=…
PRONOTE_SPACE=viescolaire
# Optionnel si la double authentification est déjà validée :
# PRONOTE_ACCOUNT_PIN=…
# PRONOTE_DEVICE_NAME=pretgo-tournee
```

`pronotepy` et ses dépendances sont dans `PretGo/requirements.txt` ; après une
mise à jour, reconstruire l'image (`docker compose up -d --build pretgo`).

**Si Pronote est absent, mal configuré ou injoignable**, le bouton affiche un
message compréhensible (cause et action possible) et les données déjà
enregistrées restent visibles ; la page, elle, répond toujours (HTTP 200)
sans appeler Pronote. Le reste de PretGo continue de fonctionner. Le calcul de
la tournée lit la base PretGo en SQLite **`mode=ro`** et n'écrit aucune trace,
aucun audit. Seuls le bouton (dernier résultat et dernière erreur), les
réglages explicitement enregistrés depuis la page (disposition, lieu de
repli) écrivent dans `parametres`, sans modifier le schéma.

### Annuaire et synchro Pronote

> **Désactivée par défaut** avec le reste de l'intégration Pronote
> (`FABSUITE_PRONOTE_ENABLED=0`). Le rapprochement CSV avec l'Annuaire reste
> disponible (lecture seule, aucune création de personne locale).


La page **`/annuaire/synchronisation`** (bouton « Synchro Pronote » sur
`/personnes`, menu Admin) compare la base locale avec les élèves Pronote et
propose un **diff**, jamais appliqué directement. Le compte Pronote doit voir
les classes et la liste de leurs élèves (`ListeRessources`, onglet 105) ; le
droit « consulter le menu » ne suffit pas.

La lecture utilise la même route brute que la tournée (`ListeRessources`,
onglet 105) et non `Class.students()`, qui échoue en bloc sur une fiche élève
incomplète (`ParsingError: Could not follow path`). Une classe illisible est
nommée dans le journal avec le champ et la traceback, sans interrompre les
autres. Si au moins une classe n'a pas pu être lue, **le diff n'est pas
calculé** et aucune désactivation n'est proposée : l'interface liste les
classes concernées et distingue un refus de droit d'une réponse Pronote
inattendue. Voir `tools/pronote/README.md`, « Correctif local
`estResponsable` et champs `Student` ».

Le rapprochement se fait par identifiant Pronote, puis nom + prénom normalisés
avec la date de naissance quand elle existe, puis nom + prénom uniques : un
homonyme n'est jamais fusionné. Les personnes sans identifiant Pronote et les
personnes absentes de Pronote ne sont jamais désactivées automatiquement. Un
départ est bloqué, avec le motif affiché, s'il reste un prêt non rendu ou une
réservation à venir. Les ajouts, changements de classe, réactivations et
désactivations ne s'appliquent qu'aux lignes cochées ; chaque application est
journalisée dans l'interface. Aucune synchro ne tourne en tâche de fond.

Sans Pronote, l'écran **`/personnes/importer`** ne crée, ne modifie et ne
désactive plus aucune personne : il **rapproche en lecture seule** un fichier
CSV avec l'Annuaire FabHome (personnes trouvées, homonymes, absentes). Une
personne absente renvoie vers l'ajout d'une fiche dans l'Annuaire
(`/annuaire/ajouter`). Les prêts et réservations existants gardent leurs liens
(`emprunteur_fiche_id`, `emprunteur_nom`). L'ancien mode « Ajouter » est
supprimé ; la table locale `personnes`, les catégories, champs et journaux
historiques restent en place en lecture pour l'historique.

Pour brancher un CSV, une saisie manuelle ou un autre ENT, voir
**`docs/ANNUAIRE_SYNC_PRETGO.md`**.

### Feuille de tournée imprimable

Le bouton **Imprimer la tournée**, visible en haut de **`/tournee`**, ouvre une
feuille papier sur **`/tournee/imprimer`** avec la date, l'heure et le mode de
tri de la tournée affichée :

```text
/tournee/imprimer?date=2026-12-07&time=10:30&tri=heure_salle
```

La feuille reprend les mêmes arrêts, les mêmes élèves, les mêmes salles, le
même matériel et le **tri effectif** que la page `/tournee`. Elle passe par la
même fonction de lecture et le même cache mémoire : aucune requête Pronote
supplémentaire n'est faite pour l'impression et **rien n'est écrit** dans la
base PretGo ni côté Pronote.

Chaque arrêt forme un bloc insécable avec son créneau et sa salle en titre, puis
une ligne par élève : case à cocher dessinée en CSS, nom, classe et matériel.
L'en-tête papier indique la date, l'heure de génération, l'ordre de visite, le
nombre d'arrêts et d'élèves, la sélection partielle éventuelle et le rappel
« feuille de saisie — à reporter dans PretGo au retour ». Les en-têtes de
colonnes sont répétés si le tableau dépasse une page. Une section finale
**« Sans salle — à localiser »** liste les personnes sans salle connue
(personne, classe ou fonction, matériel, motif) pour qu'elles ne disparaissent
jamais du papier ; elle ne compte ni comme arrêt ni comme élève.

Pour obtenir un PDF, ouvrir la page puis utiliser **Imprimer → Enregistrer au
format PDF** du navigateur (Ctrl+P ou Cmd+P). Aucune dépendance n'est ajoutée et
la feuille est utilisable depuis un téléphone. La mise en page est en noir et
blanc, au format A4 portrait par défaut ; la feuille de style dédiée est
`static/css/tournee-impression.css`. Si Pronote est indisponible, la page
affiche un message sobre sans plantage ni page blanche.

Le lecteur Pronote minimal est dans **`PretGo/pronote_tournee.py`** : il porte
uniquement la connexion vie scolaire, les listes de classe et les emplois du
temps nécessaires à `tournee_lib.py`. `tools/pronote/whereis.py` n'est pas dans
le contexte Docker `./PretGo`, donc il n'est pas dupliqué en entier ; la CLI
`tools/pronote/tournee.py` reste inchangée.

Les règles de tri et le schéma du fichier sont détaillés dans
`tools/pronote/README.md` (section « Choisir l'ordre de visite »).

### API inter-apps Pronote (lecture seule)

> **Désactivée par défaut** : les endpoints `/api/fabsuite/tournee` et
> `/api/fabsuite/menus` répondent `503` (`code: feature_disabled`) sans aucun
> appel sortant. Réactivation : `FABSUITE_PRONOTE_ENABLED=1` puis redémarrage.


PretGo est le **seul propriétaire de la connexion Pronote**. Les autres
applications de la suite, dont **FabBoard sera le premier consommateur**, lisent
ces deux endpoints JSON sous le préfixe FabSuite :

| Endpoint | Contenu |
|---|---|
| `GET /api/fabsuite/tournee` | Tournée du jour, au format exact de `report_to_dict` : arrêts groupés, compteurs, sélection partielle, `sort_mode`, personnel, pause, EPS, sans cours et non résolus. |
| `GET /api/fabsuite/menus` | Menus de la **semaine en cours** : jours, repas midi/soir, catégories de plats, allergènes et labels qualité. |

**Accès réservé à la suite.** Les deux routes exigent le jeton partagé
`PRETGO_API_TOKEN`, envoyé dans `Authorization: Bearer <jeton>` ou
`X-FabSuite-Token: <jeton>`. Sans jeton configuré côté serveur, l'API répond
`503 api_not_configured` et ne sert aucune donnée ; un jeton absent ou faux
répond `401 unauthorized`. Aucun mot de passe Pronote n'est renvoyé.

En déploiement suite, **aucune saisie manuelle n'est nécessaire** : le jeton
est généré automatiquement une seule fois dans le `.env` racine partagé par
`fabsuite-ubuntu.sh` (installation/mise à jour) ou par
`scripts/ensure_pretgo_token.py` (compose local), puis réutilisé tel quel par
PretGo et FabBoard. Laissez `PRETGO_API_TOKEN=` vide dans les fichiers
d'exemple : ne le fabriquez pas à la main.

Pour un lancement PretGo seul, renseignez la variable dans son `.env` ou son
environnement. Une valeur existante n'est **jamais** remplacée. Pour une
rotation volontaire, modifiez-la puis redémarrez PretGo et FabBoard avec le
même `.env` ; au prochain `install`/`update`, la nouvelle valeur est conservée.
Le jeton est transmis au conteneur par `docker-compose.yml` (`PRETGO_API_TOKEN`).

Sans jeton, PretGo démarre normalement mais les deux routes inter-apps
répondent `503 api_not_configured` et un avertissement est écrit dans le
journal ; FabBoard affiche ses widgets PretGo en état indisponible.

Paramètres de `GET /api/fabsuite/tournee` (tous optionnels) :

| Paramètre | Défaut | Rôle |
|---|---|---|
| `date` | aujourd'hui | date ISO `AAAA-MM-JJ` |
| `time` | maintenant | heure `HH:MM` (point de repère « maintenant ») |
| `debut`, `fin` | `08:00`, `18:00` | plage `HH:MM` de la journée complète ; l'heure `time` reste seulement le repère « maintenant » |
| `tri` | `heure_salle` | `heure_salle`, `salle`, `urgence` ou `etablissement` |

`GET /api/fabsuite/menus` n'accepte **aucun paramètre de semaine** : il lit
toujours la semaine courante (lundi → dimanche) et ignore un éventuel
`?week=`. Une semaine sans menu publié reste un `200` avec `days: []`.

Exemple de tournée :

```bash
curl -s \
  -H "Authorization: Bearer $PRETGO_API_TOKEN" \
  "http://localhost:5000/api/fabsuite/tournee?date=2026-12-07&time=10:30&tri=salle"
```

```json
{
  "date": "2026-12-07",
  "at": "10:30",
  "sort_mode": "salle",
  "count": 4,
  "total": 4,
  "truncated": false,
  "tournee_count": 1,
  "stops": [
    {
      "start": "10:15",
      "end": "11:10",
      "room": "L120",
      "students": [
        {"name": "DUPONT Marie", "class": "506", "materiel": ["Calculatrice"], "status": "en_cours"}
      ]
    }
  ],
  "pause": [],
  "eps": [],
  "personnel": [],
  "no_course": [],
  "unresolved": [],
  "pronote_requests": 7
}
```

Exemple de menus :

```bash
curl -s -H "X-FabSuite-Token: $PRETGO_API_TOKEN" \
  http://localhost:5000/api/fabsuite/menus
```

```json
{
  "week_start": "2026-12-07",
  "week_end": "2026-12-13",
  "source": "PageMenus",
  "days": [
    {
      "date": "2026-12-07",
      "weekday": "lundi",
      "meals": [
        {
          "kind": "midi",
          "label": "DÉJEUNER",
          "dishes": [
            {
              "category": "Entrée",
              "items": [
                {
                  "name": "Salades composées",
                  "allergens": ["Arachides"],
                  "quality_labels": ["Produits locaux"]
                }
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

**Cache.** La tournée garde son cache mémoire de 5 minutes (date + heure).
Les menus font **une seule requête Pronote par semaine** : le lundi de la
semaine courante est la clé, le résultat reste 7 jours, et aucun appel n'est
fait pour la semaine suivante. Une erreur de menus est conservée 30 secondes
pour laisser une chance à une correction de droits. Ce cache est **en mémoire
du processus** : il est perdu au redémarrage de PretGo (une requête est alors
refaite) et n'est pas partagé entre plusieurs workers.

**Dégradation.** Pronote injoignable, base PretGo illisible ou droit manquant
ne produisent jamais une 500 muette : la réponse est un JSON
`{"error": "…", "code": "…"}` avec un code HTTP explicite.

| HTTP | `code` | Cas |
|---|---|---|
| 401 | `unauthorized` | jeton absent ou invalide |
| 403 | `menu_forbidden` | droit « consulter le menu » manquant : message français actionnable et `config_url` vers les réglages Pronote ; le message Pronote brut reste dans le journal serveur |
| 502 | `pronote_invalid_response` | réponse Pronote inexploitable |
| 503 | `api_not_configured` | `PRETGO_API_TOKEN` absent côté PretGo (généré automatiquement dans la suite ; l'application démarre quand même avec un avertissement) |
| 503 | `tournee_unavailable` | Pronote ou base indisponible pour la tournée |
| 503 | `pronote_unavailable` | Pronote indisponible pour les menus |
| 503 | `menus_unavailable` | erreur interne des menus |

Le portage des menus vit dans **`pronote_menus.py`** (requête `PageMenus`
onglet 10, contrôle `Signature.Erreur`, allergènes/labels) et
**`menus_service.py`** (cache hebdomadaire). Le blueprint est
`routes/api_pronote.py`. Aucune donnée nominative supplémentaire n'est exposée
par rapport à la page Tournée ; les menus ne contiennent aucun nom d'élève.
Pour brancher plus tard un CSV, une saisie manuelle ou un autre ENT sans
toucher à FabBoard, voir **`docs/MENUS_SOURCES_PRETGO.md`** : `MenusGateway`
est déjà le point de branchement.

Tests locaux :

```bash
cd PretGo
python -m unittest tests.test_tournee_page tests.test_api_pronote -v
python -m unittest discover -s tests -v
```

Pour un essai manuel, renseigner les variables Pronote puis lancer
`python app.py`, se connecter à `/admin/login` et ouvrir
`http://localhost:5000/tournee`.

## 🚀 Déploiement

### 🐳 Docker (recommandé)

Docker est la méthode officielle — comportement identique en local et en production sur serveur Ubuntu. Aucune installation Python requise.

**Prérequis :** [Docker Desktop](https://docs.docker.com/get-docker/) (Windows/macOS) ou Docker Engine (Linux).

```bash
git clone https://github.com/fablabloritz-coder/PretGo.git
cd PretGo
cp .env.example .env        # ajustez PRETGO_PORT si besoin
docker compose up -d --build
```

L'application est accessible à **http://localhost:5000** (ou le port configuré dans `.env`).
Pour l'administration, connectez-vous avec l'identifiant **`admin`** et le mot de passe par défaut **`1234`**, puis personnalisez le mot de passe.

---

### 🪟 Alternative Windows (sans Docker)

> Pour les environnements sans Docker. Aucune installation Python requise — Python portable téléchargé automatiquement.

1. **Double-cliquez sur `installer.bat`** — télécharge Python portable + Flask (~15 Mo)
2. **Double-cliquez sur `lancer.bat`** — lance le serveur et ouvre le navigateur

#### 🖥️ Poste de comptoir plein écran (secours local)

Pour un comptoir PretGo lancé plein écran au démarrage, utilisez
`comptoir_kiosque.bat` : il ouvre PretGo en mode kiosque et affiche une page de
secours locale aux couleurs de PretGo si le serveur ne répond pas. Le poste
réessaie tout seul et revient dans PretGo dès que le serveur répond, sans
touche à presser ; le `.bat` relance le poste s'il tombe. Ajustez l'adresse du
serveur en tête du fichier (`URL_SERVEUR`) ou passez-la en argument. Détail :
[`docs/POSTE-SECOURS.md`](../docs/POSTE-SECOURS.md).

### 👨‍💻 Alternative manuelle (développeurs)

```bash
git clone https://github.com/fablabloritz-coder/PretGo.git
cd PretGo
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate   # macOS/Linux
pip install -r requirements.txt
python app.py
```

L'application est accessible sur **http://localhost:5000**.

---

### Procédures Docker détaillées

PretGo est prêt à être exécuté en conteneur avec persistance de la base SQLite et des images uploadées.

#### 1) Lancer en mode serveur (stable)

```bash
docker compose up -d --build
```

- Application : `http://localhost:5000`
- Données persistées sur le disque hôte (bind mounts) :
    - `./docker-data/data` (SQLite, sauvegardes, clé secrète, documents)
    - `./docker-data/uploads/materiel` (images matériel)

Arrêt :

```bash
docker compose down
```

#### 2) Lancer en mode développement (code monté en direct)

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
```

Ce mode monte le code local dans le conteneur et lance `python app.py`.

#### 3) Variable d'environnement conseillée (serveur)

Définissez une clé secrète forte avant de lancer en production :

```bash
cp .env.example .env
```

Vous pouvez adapter les chemins hôte via `.env` :

```bash
PRETGO_DATA_PATH=./docker-data/data
PRETGO_UPLOADS_PATH=./docker-data/uploads/materiel
```

```bash
# Linux/macOS
export FLASK_SECRET_KEY="votre_cle_longue_et_aleatoire"

# PowerShell
$env:FLASK_SECRET_KEY="votre_cle_longue_et_aleatoire"
```

#### 4) Procedures d'exploitation Docker (Ubuntu serveur)

Commandes a executer depuis le dossier `PretGo/`.

Mise a jour applicative (code + image + conteneur) :

```bash
cd /chemin/vers/PretGo
git pull --ff-only origin main
docker compose up -d --build
docker compose ps
```

Arret du service :

```bash
cd /chemin/vers/PretGo
docker compose stop
```

Relance du service (sans rebuild) :

```bash
cd /chemin/vers/PretGo
docker compose start
```

Redemarrage complet (sans rebuild) :

```bash
cd /chemin/vers/PretGo
docker compose restart
```

Relance avec rebuild force :

```bash
cd /chemin/vers/PretGo
docker compose down
docker compose up -d --build
```

Diagnostic rapide :

```bash
cd /chemin/vers/PretGo
docker compose ps
docker logs --tail=120 pretgo
```

En cas de conflit `container name ... already in use` :

```bash
docker stop pretgo 2>/dev/null || true
docker rm pretgo
cd /chemin/vers/PretGo
docker compose up -d --build
```

Depannage : application inaccessible depuis le navigateur

1. Verifier que le conteneur tourne :

```bash
cd /chemin/vers/PretGo
docker compose ps
docker ps -a --filter "name=^/pretgo$"
```

2. Lire les logs de demarrage :

```bash
docker logs --tail=200 pretgo
```

3. Tester localement sur le serveur :

```bash
curl -I http://127.0.0.1:5000
```

4. Si local OK mais acces distant KO, ouvrir le firewall :

```bash
sudo ufw allow 5000/tcp
sudo ufw status
```

5. Si l'etat est incoherent, remise a plat sans perte de donnees :

```bash
docker stop pretgo 2>/dev/null || true
docker rm pretgo 2>/dev/null || true
cd /chemin/vers/PretGo
docker compose up -d --build
```

#### 5) Sauvegarde / restauration

- La persistance est assurée par des dossiers hôte (donc indépendants du conteneur).
- Données critiques à conserver :
    - `docker-data/data/gestion_prets.db`
    - `docker-data/data/secret_key.txt`
    - `docker-data/data/documents/`
    - `docker-data/data/sauvegardes/` (sauvegardes auto/manuelles côté app)
    - `docker-data/uploads/materiel/`
- En plus, utilisez les fonctions de sauvegarde intégrées de PretGo pour exporter des archives `.pretgo` hors de la machine.

#### 6) Déploiement multi-applications (Fablab Suite)

PretGo fait partie de la FabLab Suite :

| Application | Description | Port |
|---|---|---|
| **[FabHome](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabHome)** | Hub central — portail et dashboard | 3001 |
| **PretGo** | Gestion de prêts de matériel | 5000 |
| **[Fabtrack](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/Fabtrack)** | Suivi des consommations machines | 5555 |
| **[FabBoard](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabBoard)** | Dashboard TV temps réel | 5580 |
| **[FabInventory](https://github.com/fablabloritz-coder/Fablab-Suite/tree/main/FabInventory/FabInventory)** | Inventaire IT des masters | 5590 |

Pour déployer toute la suite en une commande, utilisez le `docker-compose.yml` de la racine du monorepo [FabLab Suite](https://github.com/fablabloritz-coder/Fablab-Suite).

---

## 📁 Structure du projet

```
├── app.py                  # Point d'entrée Flask (~185 lignes)
├── database.py             # Gestion SQLite (init, migrations, helpers) (~380 lignes)
├── utils.py                # Utilitaires, filtres Jinja2, backup (~740 lignes)
├── routes/                 # 7 Blueprints Flask
│   ├── admin.py            # Administration, réglages, backup (~1200 lignes)
│   ├── prets.py            # Gestion des prêts (~400 lignes)
│   ├── personnes.py        # Gestion des personnes (~580 lignes)
│   ├── inventaire.py       # Inventaire, imports CSV (~600 lignes)
│   ├── core.py             # Pages principales (~190 lignes)
│   ├── api.py              # API JSON (scan, autocomplete) (~280 lignes)
│   └── export.py           # Exports CSV (~200 lignes)
├── test_routes.py          # Tests automatisés (81 tests, ~500 lignes)
├── requirements.txt        # Dépendances Python (Flask, Waitress)
├── installer.bat           # Télécharge Python portable + installe Flask
├── lancer.bat              # Lance l'app avec le Python embarqué
├── python/                 # Python portable (créé par installer.bat)
├── data/
│   └── admin_auth.json         # Compte administrateur (mot de passe haché)
├── static/
│   ├── css/
│   │   └── style.css       # Styles personnalisés
│   ├── js/
│   │   └── app.js          # JavaScript front-end
│   └── uploads/             # Images de matériel uploadées
└── templates/               # Templates Jinja2 (35 fichiers)
    ├── base.html            # Layout principal (navbar, Bootstrap 5, mode sombre)
    ├── index.html           # Tableau de bord / prêts en cours (paginé)
    ├── nouveau_pret.html    # Formulaire de nouveau prêt
    ├── retour.html          # Interface de retour
    ├── inventaire.html      # Liste du matériel
    ├── personnes.html       # Liste des personnes
    └── ...
```

---

## ⚙️ Configuration

Au premier lancement, l'application crée automatiquement :
- La base de données `data/gestion_prets.db`
- Les tables et migrations nécessaires

### Accès administrateur

1. **Première connexion** : identifiant **`admin`**, mot de passe **`1234`**
2. L'application vous demande immédiatement de **personnaliser votre mot de passe**
3. Le compte est stocké haché dans `data/admin_auth.json`, avec un cookie de session propre à PretGo

### Récupération du mot de passe admin

Deux voies existent. La première ne dépend ni du réseau ni du serveur mail.

#### Voie de secours, sans email (toujours disponible)

Sur le serveur Ubuntu, depuis le dossier d'installation :

```bash
cd ~/fablab-suite
./fabsuite-ubuntu.sh reset-password --confirm
```

La commande demande le nouveau mot de passe deux fois, sans l'afficher. Pour
générer un mot de passe temporaire complexe, affiché **une seule fois** :

```bash
./fabsuite-ubuntu.sh reset-password --confirm --generate
```

Elle agit directement sur `PretGo/docker-data/data/admin_auth.json` (ou le
dossier `PRETGO_DATA_PATH` du `.env`), même si PretGo est arrêté ou injoignable.
Avant d'écrire, elle sauvegarde l'ancien fichier en
`admin_auth.json.bak-AAAAMMJJ-HHMMSS`, incrémente `session_version` (les
sessions admin ouvertes sont révoquées) et ajoute un événement
`auth_reset_cli` dans `audit.log`. Le mot de passe n'est jamais écrit dans le
journal ni passé en argument. L'application n'a pas besoin d'être redémarrée :
elle relit le fichier à la connexion suivante.

En local, dans le monorepo, sans Docker :

```bash
python3 suite_admin.py auth reset --app pretgo \
  --data-dir PretGo/data --yes --generate
```

Pour une installation Docker vue depuis la racine du monorepo, remplacez
`--data-dir PretGo/data` par `--data-dir PretGo/docker-data/data`. Sans
`--generate`, le CLI lit le mot de passe sur l'entrée standard avec
`--password-stdin`. `--yes` (ou `--confirm`) est obligatoire : sans lui, rien
n'est modifié. `python3 suite_admin.py auth reset --help` liste toutes les
options.

#### Voie par email (complément)

Le lien **Mot de passe oublié** n'apparaît sur la page de connexion que si les
réglages SMTP sont complets : hôte, expéditeur (`rappel_email_from`) et adresse
de référence (`rappel_email_reference_email`) dans **Admin → Réglages → Email**.
Le lien est envoyé à cette adresse de référence, jamais à une adresse saisie
dans le formulaire. Il est valable **15 minutes**, à **usage unique**, et lié au
compte `admin` ; demander un nouveau lien invalide le précédent.

La page de demande ne révèle pas si un compte existe : elle affiche toujours le
même message neutre. Les demandes sont limitées à 3 par tranche de 15 minutes
et les tentatives sur un jeton à 5. Le jeton n'est stocké que sous forme
d'empreinte SHA-256 dans la table `password_reset_tokens`.

Si le SMTP est absent, incomplet ou en panne, aucun message n'est envoyé : la
page affiche la commande de secours ci-dessus. La voie email n'est jamais le
seul moyen de récupérer le compte. Un lien invalide, expiré ou déjà utilisé
affiche le même message générique et ne modifie rien.


### Réglages disponibles

| Paramètre | Description | Valeur par défaut |
|-----------|-------------|-------------------|
| Durée d'alerte | Durée avant qu'un prêt soit considéré en retard | 7 jours |
| Unité de durée | Jours ou heures | Jours |
| Heure de fin de journée | Limite pour le mode "fin de journée" | 17:45 |
| Nom de l'établissement | Affiché sur les étiquettes | — |
| Taille code-barres | Hauteur des codes-barres sur les étiquettes | 50 |
| Volume du bip | Volume du bip sonore lors du scan webcam | 15% |
| Type de bip | Forme d'onde du bip (sine, carré, triangle, dent de scie) | Sine |
| Couleur primaire | Couleur du thème de l'interface | #4361ee |
| Mode sombre | Activer/désactiver le thème sombre | Désactivé |

---

## 🖥️ Technologies

| Composant | Technologie |
|-----------|------------|
| Backend | **Python 3** / **Flask 3.0** / **Waitress** (WSGI production) |
| Base de données | **SQLite** (locale, WAL mode, sans serveur) |
| Frontend | **Bootstrap 5.3** / **Bootstrap Icons** |
| Codes-barres | **JsBarcode** (client-side) |
| Graphiques | **Chart.js** (statistiques interactives) |
| Calendrier | **Flatpickr** (sélection de date visuelle, thème sombre, locale FR) |
| Sécurité | **scrypt/pbkdf2** (hachage des mots de passe) |

**Aucune dépendance lourde** — seul Flask est requis côté Python. L'interface charge Bootstrap et les icônes via CDN.

**Déploiement autonome** — `installer.bat` télécharge un Python portable (~10 Mo) dans le dossier du projet. Aucune installation système requise, aucun droit administrateur nécessaire. Idéal pour les environnements scolaires restreints.

---

## 🔒 Sécurité

- **Première connexion sécurisée** : compte `admin` / `1234` avec changement de mot de passe obligatoire ; mot de passe stocké haché dans `data/admin_auth.json`.
- **Mots de passe** hachés avec scrypt/pbkdf2 (via werkzeug). Migration automatique depuis l'ancien format SHA-256.
- **En-têtes de sécurité** : Content-Security-Policy (CSP) stricte, X-Content-Type-Options, X-Frame-Options.
- **Protection CSRF** : tokens de sécurité sur tous les formulaires, exemptions limitées aux API JSON.
- **Regénération de session** après authentification pour prévenir la fixation de session.
- **Serveur WSGI Waitress** en production (au lieu du serveur de développement Flask).
- **Audit logging** : les actions sensibles (login, logout, reset password, reset DB, restauration, génération démo) sont tracées dans les logs.
- **Protection anti-bruteforce** : rate limiter sur les tentatives de connexion avec nettoyage mémoire automatique.
- **Clé secrète Flask** configurable via variable d'environnement `FLASK_SECRET_KEY` (une valeur par défaut est fournie pour simplifier le démarrage).
- **Protection contre l'open redirect** sur le paramètre `next` après authentification.
- **Autocomplétion sécurisée** : les données utilisateur sont insérées dans le DOM via `textContent` (pas `innerHTML`) pour prévenir les injections XSS.
- **Validation des couleurs du thème** par regex pour éviter les injections CSS.

---

## 📸 Aperçu

<img width="1912" height="1076" alt="image" src="https://github.com/user-attachments/assets/beee0068-c3bc-4680-9ca2-a835db76bb93" />


### Tableau de bord
Liste des prêts en cours avec indicateur de durée et alertes de dépassement.

### Nouveau prêt
Formulaire avec autocomplétion des personnes, sélection du matériel inventorié, choix de la durée, modal d'engagement.

### Inventaire
Tableau filtrable avec image, type, marque/modèle, n° de série, état et actions rapides.

### Étiquettes
Génération d'étiquettes avec code-barres, optimisées pour l'impression.

---

## 🤝 Contribution

Les contributions sont les bienvenues ! N'hésitez pas à :

1. **Fork** le projet
2. Créer une **branche** pour votre fonctionnalité (`git checkout -b feature/ma-fonctionnalite`)
3. **Commit** vos changements (`git commit -m "Ajout de ma fonctionnalité"`)
4. **Push** sur votre branche (`git push origin feature/ma-fonctionnalite`)
5. Ouvrir une **Pull Request**

### Améliorations récentes

- 🏗️ **Architecture Blueprints** : `app.py` refactorisé en 7 modules (core, prets, personnes, inventaire, admin, api, export)
- 🛡️ **Sécurité renforcée** : CSP header, session regeneration, audit logging, rate limiter, Waitress WSGI
- ⚡ **Performance** : cache de settings, requêtes GROUP BY au lieu de N+1, pagination du tableau de bord
- 📁 **Explorateur de dossiers** : sélection visuelle du répertoire de sauvegarde
- 📊 **Backup automatique** : sauvegardes planifiées avec rotation configurable
- 📅 **Date de retour précise** : nouveau type de durée avec calendrier visuel (Flatpickr, thème sombre, locale FR)
- ⏰ **Heure de retour configurable** : l'heure limite de retour utilise désormais l'heure de fin de journée configurée dans les réglages (au lieu de 23h59)
- 🎨 **Thème couleur personnalisable** et **mode sombre** complet
- 📊 **Tableau de bord statistiques** avec graphiques interactifs (Chart.js)
- 🔊 **Bip sonore configurable** pour le scan webcam (volume, type d'onde)
- 🏷️ **Catégories personnalisables** pour personnes et matériel (icônes, couleurs, badges, préfixes)
- 📥 **Gabarits CSV dynamiques** adaptés aux catégories configurées

### Idées d'améliorations futures

- 📅 Système de réservation / planification
- 📧 Notifications par email (rappels, retards)
- 👥 Mode multi-utilisateurs avec rôles (admin, gestionnaire, consultant)
- 🔧 Gestion du cycle de vie du matériel (maintenance, garantie, rebut)
- 🌐 Mode hors-ligne (PWA)

---

## Authentification unique FabDesk (OIDC, optionnel)

PretGo est branché sur Keycloak avec le même modèle que FabHome et le même
socle OIDC commun (`fabsuite_core/oidc_routes.py`, copié à l'identique dans les
cinq applications). **Sans variable `FABSUITE_OIDC_*`, rien ne change** : la
connexion locale `admin` reste la seule et la page de connexion est identique.

Quand le SSO est configuré, tout compte valide du realm `fabsuite` ouvre la
session d'administration de PretGo ; Keycloak ne porte aucun rôle, aucun groupe
n'est exigé. Les profils, les postes de comptoir et les cases à cocher existants
restent la seule source des droits et continuent avec le compte qui se connecte.
Le compte local `admin` n'est ouvert qu'en **mode secours** si Keycloak ne
répond pas (bandeau « Mode secours ») ; quand Keycloak répond, la page de
connexion locale est masquée. La déconnexion ne renvoie vers FabDesk qu'en état
`sso`.

Chaque prêt écrit la trace d'auteur dès sa création puis à chaque modification,
retour ou prolongation : `modifie_par_cle` reçoit le `sub` du compte Keycloak
(ou la clé de la personne déclarée sur un poste), `modifie_par_nom` le nom
lisible du compte Keycloak, avec les colonnes de poste. Les prêts antérieurs
gardent leur historique et ne sont jamais réécrits.

| Variable | Rôle |
|---|---|
| `FABSUITE_OIDC_ENABLED` | `1`, `true`, `yes` ou `on` pour activer le SSO |
| `FABSUITE_OIDC_ISSUER` | URL de l'émetteur OIDC (découverte automatique) |
| `FABSUITE_OIDC_CLIENT_ID` | Identifiant du client Keycloak de l'application (`pretgo`) |
| `FABSUITE_OIDC_CLIENT_SECRET` | Secret du client confidentiel ; vide pour un client public (PKCE seul) |
| `FABSUITE_OIDC_REDIRECT_URL` | URL de retour, identique à celle enregistrée chez le fournisseur |
| `FABSUITE_OIDC_ADMIN_GROUP` | Inutilisé par PretGo : laisser vide (aucun droit dans Keycloak) |

Exemple pour un lancement direct (sans Docker) :

```dotenv
FABSUITE_OIDC_ENABLED=1
FABSUITE_OIDC_ISSUER=https://auth.example.org/realms/fablab
FABSUITE_OIDC_CLIENT_ID=pretgo
FABSUITE_OIDC_CLIENT_SECRET=change-me
FABSUITE_OIDC_REDIRECT_URL=https://pretgo.example.org/oidc/callback
FABSUITE_OIDC_ADMIN_GROUP=
```

Le domaine de FabDesk peut changer : seules `FABSUITE_OIDC_ISSUER` et les URIs
de redirection déclarées côté Keycloak sont alors à reprendre. Les points de
terminaison (autorisation, jeton, JWKS, déconnexion) sont lus dans
`.well-known/openid-configuration`.

Côté client Keycloak : flux *authorization_code* avec PKCE `S256` et URI de
redirection exacte ci-dessus. Aucun mapper de groupes n'est nécessaire.

En Docker, le compose PretGo transmet les variables au service depuis le
`.env` : PretGo a son propre `PRETGO_OIDC_CLIENT_ID`, son secret
`PRETGO_OIDC_CLIENT_SECRET` et son URL `PRETGO_OIDC_REDIRECT_URL`.
Le compose transmet ce secret sous `FABSUITE_OIDC_CLIENT_SECRET` (avec
repli sur l'ancienne variable commune si besoin). Chaque client du realm
garde son propre secret, placé uniquement dans l'environnement du service,
jamais dans le dépôt ni dans la base.

## Postes de comptoir

Sur un ordinateur partagé (comptoir des prêts), PretGo peut ouvrir sans mot de
passe si l'administrateur a déclaré ce poste depuis le centre de contrôle
(**carte « Postes de comptoir »**, mode avancé).

- Le sélecteur de profil devient **« Qui êtes-vous ? »** : la personne tape
  son nom une fois. La clé stable est le nom normalisé (minuscules, accents
  retirés, espaces réduits), le nom affiché est ce qui a été tapé, et les noms
  déjà utilisés sont proposés en suggestion. La déclaration vaut pour la
  journée et pour ce navigateur ; elle n'est pas une preuve.
- **Le poste ne crée pas de session administrateur.** Il ouvre uniquement les
  actions réversibles d'un prêt : modification et prolongation. Supprimer un
  prêt, changer un réglage, importer ou exporter depuis l'administration
  demande toujours une connexion. Un poste révoqué perd l'accès à la requête
  suivante.
- **Traces** : `prets` gagne `modifie_par_cle`, `modifie_par_nom`,
  `modifie_sur_poste_id` et `modifie_sur_poste_nom`, remplis dès la création
  puis à chaque modification, retour ou prolongation (compte local, compte
  Keycloak ou personne déclarée sur un poste). Les anciennes lignes gardent
  leurs valeurs et ne sont jamais réécrites.
- **Registre partagé** : `comptoir/postes.json`, monté en lecture seule
  (`FABSUITE_COMPTOIR_DIR=/app/comptoir`, `FABSUITE_COMPTOIR_PATH` côté hôte).
  Le lien d'activation est fourni par le centre de contrôle.

## 📜 Changelog

<!-- changelog:start -->

### v1.43.2 — 2026-12-30

#### Changer de profil : fermer la session FabDesk

- Changer de profil ferme la session FabDesk (Keycloak) avant de revenir à l'écran de connexion avec prompt=login : on peut passer d'un compte à l'autre sans que le même compte soit reconnecté en silence.

---

### v1.43.1 — 2026-12-30

#### Durées de prêt validées et tests de non-régression

- Durées de prêt négatives, nulles, non finies ou démesurées refusées à la création et à la modification
- Client FabSuite partagé : santé et notifications tolèrent les réponses JSON non-objet
- Tests de non-régression sur les durées de prêt

---

### v1.43.0 — 2026-12-29

#### Poste comptoir : écran de secours local

- Le comptoir PretGo lancé plein écran (comptoir_kiosque.bat) affiche une page de secours locale aux couleurs de PretGo quand le serveur ne répond pas : « Serveur injoignable. Nouvel essai… », nouvel essai régulier et retour automatique dans l'application dès que le serveur répond, sans touche à presser ; le poste est relancé s'il tombe.
- Aucune modification de l'authentification, de Keycloak, des règles d'accès ni des données : la page est servie par le poste sur 127.0.0.1 uniquement, avec un profil navigateur dédié.

---

### v1.42.2 — 2026-12-27

#### Adresse FabHome déduite du domaine

- L'adresse de FabHome utilisée pour vérifier les droits est désormais déduite du domaine du canal (FABSUITE_DOMAINE) si elle n'est pas renseignée. FabTrack ne s'appelle plus lui-même par erreur et un message clair est journalisé si l'adresse reste introuvable.

---

### v1.42.1 — 2026-12-27

#### Droits d'administration pilotés par l'Annuaire

- Les droits d'administration viennent du profil de la personne dans l'Annuaire FabHome : un compte Keycloak sans droit ne voit plus ni n'utilise les commandes réservées aux administrateurs, avec un message clair en cas de refus.
- Les pages et actions de chaque application sont masquées ou refusées sans le droit correspondant ; la lecture reste possible et les données sensibles de FabInventory sont masquées (notes, licence, URL d'installation, réseau, numéro de série).

---

### v1.42.0 — 2026-12-27

#### Retour de prêt individuel rétabli

- Le retour individuel d'un prêt depuis la page Retour fonctionne de nouveau : « Confirmer le retour » puis « Oui, valider le retour » enregistre le retour et le prêt quitte la liste des prêts en cours.

---

### v1.41.0 — 2026-12-27

#### Erreurs des applications envoyées à GlitchTip

- Les cinq applications envoient leurs erreurs non gérées à GlitchTip avec leur DSN propre, lue dans GLITCHTIP_DSN_<APP> : DSN absente ou invalide sans envoi ni bruit, formulaires, cookies, jetons et mots de passe jamais transmis, envoi asynchrone qui ne bloque pas l'application.

---

### v1.40.0 — 2026-12-20

#### Déconnexion Keycloak : retour automatique dans l'application

- PretGo : la déconnexion SSO envoie id_token_hint et post_logout_redirect_uri vers Keycloak et revient automatiquement dans l'application (page d'accueil), en sortie classique comme en sortie JSON. Le mode secours local reste inchangé.
- Keycloak : realm fabsuite en français par défaut et URL de retour après déconnexion déclarées sur les cinq clients par fabsuite_keycloak.py, conservées par Réparer et la réinstallation.

---

### v1.39.0 — 2026-12-20

#### Connexion FabDesk (Keycloak) et trace d'auteur des prêts

- Connexion unique OIDC via le socle commun `fabsuite_core/oidc_routes.py` (même implémentation que FabHome, copiée à l'identique dans les cinq applications) : bouton « Se connecter avec FabDesk », tout compte valide du realm `fabsuite` ouvre la session, aucun groupe ni rôle dans Keycloak.
- Compte local `admin` limité au mode secours quand Keycloak ne répond pas (bandeau « Mode secours ») ; déconnexion vers FabDesk seulement en état `sso`.
- Prêts : la trace d'auteur (`modifie_par_cle`, `modifie_par_nom`, colonnes de poste) est écrite dès la création puis à chaque modification, retour ou prolongation avec le nom lisible du compte Keycloak ; les anciennes lignes ne sont jamais réécrites.
- Profils, cases à cocher et postes de comptoir inchangés ; le centre de contrôle branche FabHome, FabTrack et PretGo d'un seul geste.

---

### v1.38.5 — 2026-12-17

#### Socle d'accès : CSRF et déverrouillage admin fiabilisés

- Socle partagé fabsuite_core : un brouillon restauré puis validé après connexion admin ne renvoie plus de faux refus CSRF (jeton CSRF conservé dans la session vidée ; une application déjà réinitialisée est reliée si le cookie commun a été émis après son dernier changement de mot de passe).
- Déverrouillage admin : l'heure est portée par le cookie commun signé, toujours bornée à 30 minutes ; le navigateur rejoue les requêtes en attente après une confirmation sans rouvrir le dialogue.
- Copies fabsuite_core alignées ; aucun changement d'écran pour PretGo.

---

### v1.38.4 — 2026-12-16

#### Intégration Pronote coupée par défaut

- Tournée, synchro annuaire, import Pronote et réglages Pronote masqués et routés proprement ; aucun appel sortant vers Pronote.
- API inter-apps /api/fabsuite/tournee et /api/fabsuite/menus en 503 sans accès réseau ; test de connexion et enregistrement refusés.
- Code, routes, tables et configuration Pronote conservés ; réactivation par FABSUITE_PRONOTE_ENABLED=1 sans ressaisir le mot de passe.

---

### v1.38.3 — 2026-12-16

#### Identification admin unique

- Connexion admin : les réglages s'ouvrent directement après l'identification, sans second écran de mot de passe (verrou de 30 minutes conservé) ; la connexion OIDC et la session partagée suivent la même règle.

---

### v1.38.2 — 2026-12-16

#### Exports CSV sous confirmation admin

- Exports CSV PretGo branchés : /export-prets, /export-prets-en-cours, /export-alertes, /export-personnes, /export-inventaire, /export-reservations, /statistiques/export et /api/admin/rappels-export demandent la confirmation admin (mot de passe ponctuel, jeton court lié à l'action) quand l'action est cochée ou verrouillée.
- En niveau libre, le téléchargement reste direct ; sans jeton, un GET direct sur une route d'export est refusé en 403, pour un administrateur connecté comme pour un visiteur anonyme.

---

### v1.38.1 — 2026-12-16

#### Quitter le poste sans redirection

- « Quitter le poste » ferme toujours la session côté serveur, mais la page en cours reste affichée : un bandeau confirme « Le poste est verrouillé. La session est fermée. » avec un bouton Connexion qui ramène sur la même page après reconnexion.
- Le menu compte repasse en non connecté sans recharger la page ; sur un poste de comptoir, la déclaration de personne reste disponible et la sortie admin devient « Connexion administrateur ».
- Les écritures protégées redemandent la connexion comme avant, y compris depuis la page laissée ouverte ; le jeton CSRF de la page est conservé sans marqueur d'administration.

---

### v1.38.0 — 2026-12-16

#### Accès admin réglable par action

- Page /acces-admin : onglet PretGo, actions des prêts, réservations, personnes, inventaire, annuaire, liste rouge et réglages classées libre, proposée (coché) ou toujours protégée ; les actions toujours protégées sont verrouillées avec cadenas et refusées côté serveur si on tente de les désactiver.
- Chaque écriture protégée demande le mot de passe admin une seule fois, sans quitter la page ni perdre la saisie ; la session du poste reste ouverte.
- Les exports CSV/PDF restent classés « coché » et ne demandent pas encore de mot de passe.

---

### v1.37.2 — 2026-12-15

#### Le poste reste connecté toute la journée

- La session de poste tient 24 h d'inactivité et son cookie est persistant : fermer puis rouvrir le navigateur ne déconnecte plus.
- Le menu du compte propose « Quitter le poste », avec une confirmation sobre ; la session est coupée, retour à la connexion et brouillons locaux de saisie effacés.
- Le verrou des réglages de 30 minutes reste limité aux réglages : créer un prêt, enregistrer un retour ou une réservation n'est jamais bloqué.
- Les écritures restent protégées par la session admin ; si elle tombe, le brouillon de saisie déjà en place est conservé.

---

### v1.37.1 — 2026-12-15

#### Nouveau prêt sans reprise du précédent

- Un prêt enregistré efface son brouillon : le prêt suivant repart vierge pour la personne et les objets.
- Le préremplissage n'apparaît que pour une réservation ouverte explicitement ; une saisie en cours restaure aussi la personne et les lignes d'objets.

---

### v1.37.0 — 2026-12-14

#### En-tête collant et filet d'accent en bas

- Le filet plein de 5 px #0369a1 passe du haut vers le bas de l'en-tête (décision de Steven du 14 décembre 2026).
- L'en-tête devient collant : la barre reste en haut de la fenêtre pendant le défilement, garde son fond encre opaque et passe au-dessus du contenu ; ses menus restent au-dessus des cartes.

---

### v1.36.0 — 2026-12-13

#### Une seule connexion pour les cinq applications

- Se connecter à l'administration de PretGo ouvre aussi FabHome, Fabtrack, FabBoard et FabInventory, sans ressaisir le mot de passe.
- La déconnexion ferme les cinq applications ; une réinitialisation du compte admin révoque les sessions partout.
- Sans FABSUITE_SESSION_SECRET, chaque application garde son cookie comme avant.

---

### v1.35.0 — 2026-12-13

#### Modification et prolongation réservées à l'administrateur

- Créer un prêt et enregistrer un retour restent ouverts au comptoir, sans connexion.
- Modifier, prolonger ou supprimer un prêt redevient une action d'administration ; les exports, les statistiques et la tournée aussi.

---

### v1.34.0 — 2026-12-13

#### Postes de comptoir

- Un poste de comptoir declare depuis le centre de controle ouvre PretGo sans mot de passe ; la personne tape son nom une fois et les noms deja utilises sont proposes.
- La modification, la prolongation et la confirmation de retour d'un pret enregistrent la cle stable (nom normalise), le nom tape et le poste ; la revocation coupe l'acces a la requete suivante.
- Le poste ne cree jamais de session administrateur ; les suppressions, les reglages et l'export des statistiques demandent toujours une connexion.

---

### v1.33.15 — 2026-12-12

#### Tournée et import Pronote

- La page Tournée s'affiche immédiatement avec le dernier résultat enregistré, sans appel Pronote au chargement
- Le bouton Interroger Pronote / Rafraîchir la tournée lance la requête, remplace les données et conserve les anciennes en cas d'erreur
- Le widget FabBoard lit uniquement les données enregistrées ; aucune tâche de fond n'interroge Pronote
- L'import CSV ou Pronote prépare un aperçu : chaque différence est une ligne avec la valeur actuelle et la valeur proposée.
- La valeur actuelle reste choisie par défaut ; les actions de masse permettent de tout garder ou de tout prendre, pour toute la liste ou la sélection.
- Un départ avec un prêt en cours ou une réservation à venir reste bloqué et la liste des prêts concernés est affichée.
- Après application, un compte rendu et une trace détaillée sont conservés ; la classe historique des prêts n'est pas modifiée.
- Si Pronote est illisible, aucune ligne n'est appliquée et la cause est affichée.

---

### v1.33.14 — 2026-12-12

#### Page 500 lisible sans base

- Page 500 lisible quand la base est injoignable

---

### v1.33.13 — 2026-12-12

#### L'historique affiche la catégorie longue durée

- Dans l'historique général et dans l'historique d'une personne, un prêt longue durée porte un badge « Longue durée » sur sa ligne ; un prêt normal n'en porte pas.
- L'historique n'a pas de filtre par catégorie : il garde son filtre par année et son bouton « Prêts longue durée ». Aucun filtre n'a été ajouté.
- La tournée continue d'exclure ces prêts. Aucun libellé existant ni mise en page n'a changé.

---

### v1.33.12 — 2026-12-12

#### La tournée ne marque plus un prêt sans échéance en retard

- La tournée ne crée plus de ligne pour un prêt sans échéance ou longue durée : seuls les vrais retards comptent.
- Quand un élève est déjà retenu pour un vrai retard, son matériel sans échéance reste visible sur sa ligne, sans retard_heures côté FabBoard.
- Les bases anciennes sans colonne type_duree restent lisibles.

---

### v1.33.11 — 2026-12-12

#### Le retard est le même sur toutes les pages

- L'historique, la fiche d'un prêt, la recherche et l'historique d'une personne n'affichent plus « En retard » pour un prêt sans échéance ou en longue durée.
- Les rappels email écartent aussi ces prêts sans échéance, sans toucher au rappel « Retour < 24h ».
- Un vrai retard reste signalé comme avant ; la mise en page et les libellés ne changent pas.

---

### v1.33.10 — 2026-12-12

#### Le badge d'alertes ignore les prêts sans échéance

- Le badge d'alertes ne compte plus les prêts sans échéance : un prêt de type « aucune » ne peut pas être en retard, il ne gonfle donc plus le compteur de la barre, même emprunté depuis 40 jours.
- Ces prêts restent visibles dans la page Alertes, dans leur section « Sans échéance » qui garde son propre compte ; le badge de la page suit la même règle que celui de la barre : seuls les prêts réellement en retard et les réservations à risque comptent.
- Les prêts vraiment en retard continuent de compter et la page des alertes les liste toujours en rouge. Le calcul vient de retard_pret(), déjà utilisé par l'accueil, les retours et les notifications.
- Nouveau test PretGo/tests/test_badge_alertes_sans_echeance.py : un retard et un prêt sans échéance donnent un badge à 1, aucun badge sans retard réel, deux retards comptent deux, la page Alertes liste toujours les deux types.

---

### v1.33.9 — 2026-12-12

#### La page des alertes suit le retard réel

- La page Alertes ne signale plus un prêt sans échéance comme en retard : plus de « +33 jour(s) de dépassement » sur un prêt qui n'a pas de date de retour, et plus de « Retour prévu : — » suivi d'un retard.
- Ces prêts restent visibles dans une ligne neutre « Sans échéance », sans rouge, comme sur l'accueil et la page des retours. Le compte du badge ne change pas.
- Les widgets FabBoard, les notifications, l'export des alertes et le taux de ponctualité suivent la même règle, celle de retard_pret().
- Nouveau test PretGo/tests/test_alertes_sans_echeance.py : prêt en retard toujours signalé, prêt sans échéance et longue durée jamais en dépassement, accueil et alertes d'accord entre eux.

---

### v1.33.8 — 2026-12-11

#### Le retard affiché est le vrai retard

- La pastille de la colonne « Durée » de l'accueil affiche le retard réel, calculé sur la date de retour prévue : « 6h » pour un prêt dépassé de quelques heures, « 3j » au-delà. Elle n'affiche plus le nombre de jours depuis l'emprunt.
- Le rouge ne s'allume que si le prêt est réellement dépassé. Un prêt ancien mais non échu garde son ancienneté en gris, sans pastille rouge ni orange.
- Sur la page des retours, la bordure de la carte suit le même calcul : rouge au-delà de 24 h de retard, orange en deçà, aucune bordure sinon. Elle ne dépend plus de l'ancienneté.
- Sur l'accueil et la page des retours, les prêts sans échéance — longue durée et type « aucune » — ne sont jamais affichés en retard.
- Nouveau test PretGo/tests/test_retard_affichage.py : retard de quelques heures, retard de plusieurs jours, prêt ancien non échu (cas #423), longue durée, type « aucune », durée en heures et en jours, ligne incomplète, et rendu réel de l'accueil et de la page des retours.

---

### v1.33.7 — 2026-12-11

#### Les actions de l'en-tête respirent

- Les boutons d'action de l'en-tête ne se touchent plus : l'écart horizontal passe de 2 px à 6 px, identique entre chaque bouton (Nouveau Prêt, Retour, Alertes, Webcam, Douchette, Admin).
- Rien d'autre ne change : mêmes libellés, même ordre, mêmes icônes de 20 px, mêmes couleurs, même hauteur de 32 px, mêmes pastilles. Le logo, les onglets et le bloc Connexion ne bougent pas.
- 6 px est le maximum tenable à 1440 px avec les six actions et une pastille d'alertes « 99+ » : au-delà, la barre déborde. Sans pastille, 12 px tiendraient.
- La barre ne déborde pas et ne revient pas à la ligne à 1920 et 1440 px. À 1366 px, le menu se replie en hamburger et le tiroir vertical garde son écart de 6 px : rien ne change là.

---

### v1.33.6 — 2026-12-11

#### Résolution d'adresses partagée

- La résolution d'adresses suit `FABSUITE_DOMAINE` : `https://<nom>.<domaine>` quand le domaine est renseigné, adresse locale sinon. Le module `fabsuite_core/adresses.py` est le même dans les cinq applications.
- Aucun écran, aucune couleur et aucune fonctionnalité ne changent.

---

### v1.33.5 — 2026-12-11

#### Une seule taille d'icône dans la barre : 20 px

- Les icônes des actions de l'en-tête passent de 12,8 px à 20 px, la taille des icônes d'onglet : une seule taille d'icône dans toute la barre. L'écart avec le libellé passe à 8 px, comme dans les onglets.
- Rien d'autre ne change : mêmes libellés, même ordre, mêmes couleurs, mêmes icônes, même pastille d'alertes.
- Les boutons à icône seule (Webcam, Douchette) restent carrés : 32 × 32 px, icône centrée. La pastille d'alertes reste centrée à droite du texte.
- La barre ne déborde pas : 0 px à 1920, 1440, 1400 et 1280 px, y compris avec la pastille d'alertes au plus large (« 99+ »). Les icônes plus grandes ajoutent 61 px ; les espacements sont resserrés en conséquence (14 px au bord, 3 px dans un onglet, 6 px dans une action, gouttière de 2 px entre actions).
- Le test e2e verrouille la taille de 20 px des deux côtés, l'écart de 8 px, le carré de 32 px, la position de la pastille et l'absence de débordement avec une pastille « 3 » puis « 99+ ».
- Le bouton de compte (« Connexion » sans session) ne change pas : c'est le sélecteur de profil partagé par les cinq applications, il n'utilise pas Bootstrap Icons.

---

### v1.33.4 — 2026-12-11

#### Une icône sur chaque onglet de l'en-tête

- Chaque onglet de l'en-tête porte une icône à gauche de son libellé : accueil, réservations, étiquettes, recherche, historique, tournée. Les six onglets gardent leur ordre et leur libellé : aucune entrée ne bouge, aucune fonction ne change.
- Les icônes reprennent le jeu Bootstrap Icons que PretGo charge déjà, et les mêmes symboles que les autres applications quand le sens est identique : `bi-house-door` et `bi-search` viennent de FabInventory, `bi-clock-history` de Fabtrack, `bi-signpost-split` du widget « Tournée du jour » de FabBoard ; `bi-calendar-check` et `bi-printer` servent déjà dans PretGo.
- Trait fin de 20 px, alignée sur le texte, 8 px avant le libellé. L'icône prend la couleur du libellé (`currentColor`) : gris clair `#c9ccd1` au repos, blanche sur l'onglet actif. Les icônes des quatre actions gardent leur taille actuelle : elles ne changent pas.
- Toutes les icônes sont décoratives (`aria-hidden="true"`) : le libellé reste le seul nom lu par les lecteurs d'écran, et aucune information ne dépend d'une image.
- Le tiroir sous 1440 px montre les mêmes icônes, alignées comme celles des actions.
- La barre reste dans la fenêtre à 1920, 1440, 1400 et 1280 px. Les six icônes ajoutent 168 px : les marges et les espacements internes de la barre sont resserrés (20 px au bord, 6 px dans un onglet, 9 px dans une action) pour tenir à 1440 px. Le test e2e mesure le débordement à ces quatre largeurs.

---

### v1.33.3 — 2026-12-10

#### Un nouvel en-tête : onglets de section et actions pleines

- L'en-tête suit la maquette validée : filet plein de 5 px `#0369a1` en haut de la barre, logo, onglets de section juste à droite du logo, actions pleines à droite, compte tout à droite. Plus aucun libellé nu au milieu de la barre.
- Six onglets : Accueil, Réservations, Étiquettes, Recherche, Historique, Tournée. L'onglet de la page en cours prend un fond blanc translucide à 10 % et un texte blanc en gras, sans soulignement ni bordure ; le fond glisse d'un onglet à l'autre en 140 ms.
- Quatre actions à fond plein, icône et texte blanc en gras, rayon de 8 px, hauteur de 32 px : Nouveau Prêt (`#0369a1`), Retour (`#1c7a4b`), Alertes (`#b23b3b`, avec sa pastille de comptage) et Admin (`#4a4f55`). Les outils de scan gardent leur icône seule, dans le gris neutre.
- Toutes les entrées restent accessibles : « Longue durée » se rattache à la page Tournée par le bouton « Prêts longue durée » ; « Personnes », « Matériel » et les réglages restent dans le menu Admin ; le menu de profil devient « Connexion » sans session.
- Plus de débordement : à 1440 px, la barre dépassait de 119 px et le compte sortait de l'écran. Sous 1440 px, le hamburger ouvre un tiroir vertical (onglets empilés, puis actions, puis compte) au lieu d'une bande horizontale qui débordait.
- Aucune fonction retirée et aucun contenu de page modifié : seuls `PretGo/templates/base.html`, `PretGo/static/css/style.css` et le bouton de la page Tournée changent.

---

### v1.33.2 — 2026-12-10

#### Le menu Admin reste au-dessus du contenu

- Le menu déroulant « Admin » de l'en-tête s'ouvre de nouveau en entier, au-dessus des cartes, sur toutes les pages : impressions d'étiquettes, accueil, personnes, formulaires.
- Cause : `isolation: isolate` sur la barre d'onglets `.fs-onglets` (nécessaire au fond glissant de l'onglet actif) créait un contexte d'empilement qui enfermait le `z-index` du menu ; les cartes Bootstrap, peintes après l'en-tête, recouvraient la fin du menu.
- L'en-tête porte désormais son propre contexte d'empilement dans `PretGo/static/css/style.css` : une seule règle pour tous les écrans, sans correctif par page. Il reste sous les modales (1050) et sous le menu de profil (1080).

---

### v1.33.1 — 2026-12-10

#### Mode debug coupé et limite de connexion unique

- Le mode debug Flask reste coupé sans `FLASK_DEBUG=1` : l'application démarre sans la console Werkzeug, même hors Docker.
- La limitation de connexion passe à 5 échecs par IP sur 15 minutes, comme FabInventory, au lieu d'une minute.
- Les fenêtres de formulaire s'ouvrent de nouveau au-dessus de leur voile : l'animation de page ne bloque plus leurs boutons.

---

### v1.33.0 — 2026-12-08

#### P59 — l'auteur du signalement liste rouge

- Liste rouge : le signalement enregistre l'identifiant stable de la session (`sub` en SSO, `admin` en local) dans `ajoute_par_identifiant` ; `ajoute_par` garde le nom affiché au moment de l'action.
- Les signalements antérieurs restent lisibles tels quels, avec un identifiant vide.
- Aucune règle d'accès modifiée : les mêmes personnes ajoutent et retirent les signalements qu'avant.

---

### v1.32.0 — 2026-12-08

#### P57 — mode SSO, mode local et mode secours

- Trois états de connexion — `local`, `sso`, `secours` — exposés par `fabsuite_core/sso_mode.py`, module identique dans les cinq applications. Sans configuration OIDC, rien ne change : formulaire local, comme aujourd'hui.
- En mode `sso` (fournisseur joignable), `/admin/login` en GET comme en POST redirige vers `/oidc/login` : plus aucun formulaire local, même en tapant l'adresse à la main. Aucune autre page d'administration ne change.
- Fournisseur injoignable : retour automatique au formulaire local avec le bandeau « mode secours » en haut du gabarit commun ; il disparaît seul au retour du fournisseur. Sonde de 2 s lancée en arrière-plan, résultat gardé 30 s, jamais d'erreur 500.
- Mode `sso` avec mot de passe admin encore celui d'usine : avertissement dans le journal et dans `/api/fabsuite/health`, sans blocage ni changement de mot de passe — la porte de secours doit rester utilisable.
- Tests : trois états, redirection GET et POST, bandeau présent puis absent, sonde en erreur, cache sans attente réelle, contrat des cinq copies. `docs/IDENTITY.md` décrit les états et le retour en local (retirer la configuration OIDC).

---

### v1.31.0 — 2026-12-08

#### Le sélecteur de profil dans PretGo

- En haut à gauche de chaque page, une pastille indique qui est connecté : silhouette discrète sans session, initiales avec un compte local.
- Le menu propose « Se connecter », puis le nom, « Changer de profil » et « Se déconnecter » une fois connecté.
- L'avatar se dépose à la main dans static/avatars/ ; sinon les initiales prennent le relais, dans une couleur stable par personne.
- Prêts, réservations et fiches restent consultables sans compte ; la barre de navigation et ses boutons ne changent pas.

---

### v1.30.1 — 2026-12-08

#### Les personnes sans salle restent visibles dans la tournée

- Un professeur ou un personnel sans salle connue n'est plus muet : la page Tournée du jour affiche une carte « Sans salle — à localiser » et la feuille imprimable une section dédiée, avec le badge « Salle inconnue » et la raison sur la ligne (pas d'emploi du temps, salle absente de l'EDT, aucun cours ni salle des professeurs connu).
- Aucune salle n'est inventée et personne n'est supprimé : la personne garde son nom, sa classe ou fonction et son matériel. Une leçon dont la salle manque dans Pronote est libellée « Salle inconnue » au lieu d'un code interne.
- Un même professeur saisi sous deux identifiants (par exemple DORN Daniel et #DORN) est fusionné en une seule ligne : matériels repris et mention « Doublon d'identifiant … fusionné ». Un nom seul n'est rapproché que s'il ne correspond qu'à une personne de la tournée, jamais au hasard.
- La feuille imprimable garde ses compteurs d'arrêts et d'élèves : la section Sans salle est comptée à part et n'ajoute aucune heure ni aucun arrêt fictif.

---

### v1.30.0 — 2026-12-08

#### Tournée imprimable lisible sur papier

- La feuille imprimable est découpée en sections par zone (LOBEAU, VALLIN, GÉOMÈTRES, cas particuliers / administration), avec les horaires rappelés dans chaque section : le document se lit en marchant, sans retraverser un bâtiment dans les deux sens.
- Colonnes fixes et complètes : Fait, Heure, Salle, Professeur, Classe, Élève, Matériel. Les en-têtes de colonnes sont répétés en haut de chaque page et plus aucun texte ne se superpose.
- Pagination A4 maîtrisée : une zone qui ne tient pas sur la page restante commence sur la page suivante, une ligne n'est jamais coupée, et les pages suivantes portent « Tournée (suite) », la date, l'établissement et leurs en-têtes de colonnes.
- En-tête du document : date, établissement, nombre de salles, d'arrêts et d'élèves, heure d'impression et ordre de visite. Le pied de page indique « page 2 / 4 ».
- Noms longs et salles particulières (Forum, Multimédia, PSDS, administration) gérés par retour à la ligne et césure des lieux et du matériel, sans couper un nom de personne ; un arrêt sans heure reste lisible.
- Rien ne change à l'écran : la page Tournée du jour garde ses boutons et son lien « Planning du jour (imprimable) ». La feuille ne lit que les données déjà affichées et n'écrit jamais dans Pronote.

---

### v1.29.0 — 2026-12-08

#### Toutes les salles Pronote et classement par paquet

- Toutes les salles de Pronote : l’écran d’ordre de passage lit la liste des salles de l’établissement en plus des salles déjà vues dans un emploi du temps. Si Pronote ne la donne pas, l’écran le dit clairement et garde les salles connues ; aucune salle n’est inventée.
- Classement par paquet : filtres bâtiment / étage / début de nom, cases à cocher, « tout sélectionner ce qui est filtré », affectation d’une zone et/ou d’un bâtiment et d’un étage en une fois. Une salle déjà classée ailleurs est signalée avant d’appliquer.
- Bâtiment, étage et numéro déclarés par salle, saisis à la main ou par paquet ; les trois modes de zone les lisent. Sans bâtiment déclaré, l’ancienne lecture du nom reste le repli, sans régression.
- Migration des configurations existantes : zones, ordre manuel et salle par défaut conservés. Les bâtiments sont proposés (L → LOBEAU, V → VALLIN, G → GÉOMÈTRES, sans préfixe → cas particuliers), applicables d’un clic ou ignorables ; les fichiers v1 restent lisibles.

---

### v1.28.3 — 2026-12-08

#### Retrait de l'icône maison de la navigation

- L'icône maison ajoutée par erreur dans la barre de navigation est retirée, avec son script, son style et le réglage du port FabHome.
- La barre de navigation retrouve exactement ses boutons, ses fonds et ses couleurs d'avant.

---

### v1.28.2 — 2026-12-08

#### Salles lues datées du jour de la tournée

- Les salles détectées dans Pronote sont maintenant datées du jour de la tournée consulté, et non du jour réel : le badge « vue aujourd’hui » reste juste quand on ouvre un autre jour.

---

### v1.28.1 — 2026-12-08

#### Retour discret au lanceur FabHome

- Une icône maison discrète, juste après le nom de l'application, ramène au lanceur FabHome sans quitter la page en cours.
- Quand FabHome a ouvert l'application dans une fenêtre liée, le bouton ramène à cette fenêtre ; sinon FabHome s'ouvre dans une nouvelle fenêtre, sans perdre un formulaire non enregistré.

---

### v1.28.0 — 2026-12-07

#### Tournée : ordre de passage par zones

- Page « Ordre de passage » (/tournee/etablissement, administrateurs) : les salles lues dans Pronote sont classées par zone, avec renommage, glisser-déposer, flèches et suppression d’une zone avec réaffectation de ses salles.
- Chaque zone choisit son ordre des salles : numéro simple, étage puis numéro, ou ordre manuel. Un ordre manuel n’est pris en compte que dans une zone réglée en manuel ; repasser en numéro simple ou en étage ignore ces valeurs sans les effacer.
- Catalogue des salles séparé de la configuration et conservé 30 jours : les salles non vues depuis 30 jours sont repliées, restent visibles dans l’aperçu et restent enregistrées si elles étaient déjà classées.
- Détection initiale des zones LOBEAU, VALLIN, GÉOMÈTRES et « Cas particuliers / ADMIN », ajout manuel d’une salle avec retrait possible, lieu de repli du personnel, import et export de la configuration.
- Une configuration v1 reste lisible et est migrée en v2 à l’enregistrement ; les règles larges L1* sont conservées.
- Chaque refus indique la cause et l’action possible depuis la page : zone disparue, salle en double, ordre invalide ou Pronote indisponible. Aucune écriture Pronote.
- Tests ajoutés pour la migration, les modes d’ordre, la sauvegarde, la suppression d’une zone avec réaffectation et les messages de refus.

---

### v1.27.1 — 2026-12-07

#### Annuaire : une classe illisible ne bloque plus le diff

- La lecture des élèves passe par la même route brute que la tournée (ListeRessources, onglet 105) au lieu de Class.students() : la classe 507, qui levait ParsingError: Could not follow path, n'interrompt plus toute la synchro.
- Une classe illisible est nommée, comptée et journalisée avec repr(exc), le champ exact et la traceback ; les autres classes continuent. Si aucune classe n'a pu être lue, le message distingue un vrai refus de droit d'une réponse Pronote inattendue et ne demande plus de faire accorder un droit dans le second cas.
- Si au moins une classe n'a pas pu être lue, le diff n'est pas calculé et aucune désactivation n'est proposée : l'interface liste les classes concernées et invite à relancer « Recalculer le diff ».
- La compatibilité pronotepy complète désormais les champs Student manquants (sexe, entree, neLe, listeProjets, nom, prenoms) sans inventer de date, en plus de estResponsable.
- Tests ajoutés : classe en échec parmi plusieurs, réponse sans listeRessources, élève sans identifiant ou de type inattendu, toutes classes en échec, diff refusé sur lecture partielle, champ Student manquant.

---

### v1.27.0 — 2026-12-07

#### Mode application : manifeste PWA

- Mode application : manifeste PWA standalone avec nom, nom court, start_url, scope et couleurs de la charte.
- Icônes 192×192 et 512×512 dérivées du logo existant, liées dans le <head> avec theme-color.
- Aucun changement de routes, de données ni de comportement métier.

---

### v1.26.7 — 2026-12-07

#### Tournée : l'heure de départ redevient le mode principal

- La tournée se prépare à une heure de départ (défaut : maintenant, modifiable) : une seule salle par personne, aucun doublon, et le tri par salle redevient un parcours à pied.
- Durée indicative 30/45/60 min (45 par défaut) : elle signale « change de salle à HH:MM → salle » et les cours qui se terminent avant l'arrivée, sans ajouter d'arrêt ni inventer de salle.
- Bandeau pause méridienne : si l'heure tombe pendant la pause, ou si la majorité des élèves est en « Déduction », la page l'explique et propose « Reprendre à HH:MM » au lieu d'une tournée vide.
- « Journée complète » reste uniquement dans la feuille « Planning du jour (imprimable) » : c'est un planning, pas un parcours ; /tournee ne l'utilise plus par défaut et debut/fin restent acceptés pour les appelants.
- Contrat multi-app, widget FabBoard et CLI à jour ; acquis P28 conservés (salle des professeurs G=3, lieu de repli, distinction prof/personnel, pause/EPS, cours terminés masqués, lecture seule Pronote).

---

### v1.26.6 — 2026-12-07

#### Tournée : journée 8h-18h, alternatives et adultes

- La tournée couvre par défaut 08:00–18:00 et garde l'heure courante comme repère « maintenant » ; une plage personnalisée reste dans une option avancée, et les cours déjà terminés ne sont plus affichés.
- Pause méridienne et EPS : un lieu est proposé comme déduction (salle de pause indiquée, sinon prochain cours en salle) ; le gymnase n'est jamais proposé par déduction, et sans information la fiche écrit « Pas de lieu connu pour ce créneau ».
- Salle des professeurs : quand l'emploi du temps d'un professeur la mentionne, elle est proposée en priorité, y compris pendant une heure libre ; la direction et les agents ne sont jamais traités comme des professeurs.
- Personnel sans salle : lieu de repli configurable dans la page, sinon « Sans salle » ; aucune salle inventée, aucune écriture Pronote.
- Tests dédiés : plage par défaut, pause avec et sans alternative, EPS, salle des professeurs prioritaire, lieu de repli configuré ou non, distinction professeur/personnel.

---

### v1.26.5 — 2026-12-07

#### Annuaire : synchro Pronote proposée, validée et journalisée

- La synchro de l'annuaire compare la base locale et Pronote, propose un diff (ajouts, classes, réactivations, départs) et n'applique que les lignes cochées ; les homonymes et les identifiants Pronote différents ne sont jamais fusionnés
- Un départ est bloqué par un prêt non rendu ou une réservation à venir, avec le motif affiché ; un volume anormal de départs (droits partiels) demande une confirmation explicite
- Les droits élèves de Pronote sont vérifiés : un refus ou une configuration invalide affiche un message actionnable vers les réglages, sans trace brute ; le droit « consulter le menu » ne suffit pas
- Chaque synchro appliquée est journalisée dans l'interface (compteurs et noms) ; aucune synchro ne tourne en tâche de fond
- L'import CSV affiche les premières lignes avant envoi et protège aussi les personnes ayant une réservation à venir

---

### v1.26.4 — 2026-12-07

#### Menus : droit manquant actionnable et cache documenté

- Un refus Pronote renvoie un message français actionnable (droit probablement manquant, sinon vérifier la connexion) avec config_url vers les réglages ; le message Pronote brut reste dans le journal
- Le cache hebdomadaire est documenté comme mémoire de processus, perdu au redémarrage ; les tests couvrent lundi 00:00, dimanche soir, le passage de semaine et l'absence de requête automatique pour la semaine suivante

---

### v1.26.3 — 2026-12-07

#### Performance : page Personnes et réglages

- La page Personnes calcule les compteurs par catégorie en une seule requête groupée, quel que soit le nombre de catégories configurées.
- Les réglages du thème, du mode scanner et de l'alerte de sauvegarde sont lus en une seule requête par page, sans cache : un réglage modifié est visible dès le chargement suivant.
- Tests ajoutés : exactitude des compteurs par catégorie et budget SQL de la page Personnes.

---

### v1.26.2 — 2026-12-07

#### Nettoyage : scripts et styles morts

- Retrait de sept scripts de test et de diagnostic à la racine, non référencés ; tests/ reste la référence.
- Retrait des fonds de gabarit par rôle et du style de suggestion de tag, jamais appliqués par un template ou un script.

---

### v1.26.1 — 2026-12-07

#### Sécurité : images et messages

- Les images de matériel sont vérifiées par leur contenu réel (PNG, JPEG, GIF, WebP).
- Les erreurs SMTP et d'imprimante ne renvoient plus le détail technique ; il reste dans les journaux.

---

### v1.26.0 — 2026-12-06

#### Connexion FabDesk (OIDC) optionnelle

- PretGo peut ouvrir la session d'administration depuis le Keycloak FabDesk : bouton « Se connecter avec FabDesk », PKCE S256, state et nonce en session, vérification RS256 du jeton et contrôle du groupe admin.
- Le SSO reste inactif par défaut ; sans FABSUITE_OIDC_*, la connexion locale, la page et la déconnexion sont inchangées. La déconnexion SSO ferme aussi la session du fournisseur.

---

### v1.25.1 — 2026-12-06

#### Socle OIDC partagé (inactif)

- Le socle partagé embarque un module OIDC inerte par défaut : configuration, PKCE S256, échange de code et vérification RS256 des ID tokens.
- Aucune route, session ni page de connexion ne change ; OIDC reste désactivé sans FABSUITE_OIDC_ENABLED.

---

### v1.25.0 — 2026-12-06

#### Récupération du mot de passe admin

- Commande de secours `./fabsuite-ubuntu.sh reset-password --confirm` (ou `--generate`) : elle agit directement sur `admin_auth.json`, avec sauvegarde, audit sans secret et révocation des sessions, même si PretGo est arrêté.
- Le CLI `suite_admin.py` accepte `--data-dir` pour cibler le volume Docker, et exige désormais `--yes`/`--confirm` pour toute écriture.
- Lien « Mot de passe oublié » sur la connexion lorsque le SMTP est configuré : jeton à usage unique de 15 minutes, stocké uniquement haché, message neutre et limitation des demandes.
- Le jeton est consommé avant l'écriture du compte ; un jeton expiré, déjà utilisé ou inconnu ne modifie rien et n'est jamais réaffiché.
- Documentation des deux voies dans `PretGo/README.md`, `INSTALL_UBUNTU.md` et `docs/RECUPERATION_ADMIN.md`.

---

### v1.24.1 — 2026-12-06

#### Réglages Pronote : messages de repli clarifiés

- En repli .env, le formulaire indique que le mot de passe doit être ressaisi pour être enregistré en base, car il n'est jamais recopié automatiquement.
- L'aide du PIN ne prétend plus qu'il n'est pas réaffiché ; le README précise le parcours de migration .env vers la base.

---

### v1.24.0 — 2026-12-06

#### PretGo 1.24.0 — réglages Pronote dans l'application

- Nouvelle section « Connexion Pronote » dans Réglages (/admin/reglages#section-pronote) : URL, identifiant, mot de passe, espace, PIN et nom d'appareil, enregistrés dans la base PretGo. Le mot de passe n'est jamais réaffiché.
- Priorité à la base PretGo, avec repli sur les variables d'environnement existantes : les instances déjà configurées par .env continuent de fonctionner.
- Bouton « Tester la connexion » en lecture seule (classes + menus, 8 s maximum), sans écriture Pronote ni enregistrement du formulaire.
- Les erreurs de /tournee et des API renvoient vers la section de configuration ; le test distingue identifiants refusés, espace inconnu, serveur injoignable et droit menus manquant.

---

### v1.23.0 — 2026-12-06

#### Tournée imprimable pour la ronde

- La page /tournee propose un bouton « Imprimer la tournée » qui ouvre /tournee/imprimer avec la même date, la même heure et le même tri effectif ; aucune requête Pronote supplémentaire et aucune écriture en base.
- La feuille papier A4 en noir et blanc reprend chaque arrêt dans un bloc insécable, avec créneau, salle, une case à cocher CSS, le nom, la classe et le matériel ; les en-têtes sont répétés si le tableau dépasse une page.
- L'en-tête imprimé indique la date, l'heure de génération, l'ordre de visite, les compteurs et la sélection partielle éventuelle ; un message sobre remplace la feuille si Pronote est indisponible.
- Tests de la page, du contenu identique à /tournee, de la sélection partielle, des arrêts vides, de l'absence de navigation/boutons et de l'absence d'écriture ; documentation dans PretGo/README.md.

---

### v1.22.1 — 2026-12-06

#### Jeton partagé automatique et démarrage sans jeton

- Le jeton partagé PRETGO_API_TOKEN est désormais généré automatiquement une seule fois dans le .env racine, à l'installation et à la mise à jour, par fabsuite-ubuntu.sh ou scripts/ensure_pretgo_token.py. Une valeur existante ou modifiée volontairement n'est jamais remplacée.
- Sans jeton, PretGo démarre quand même : l'API inter-apps répond 503 api_not_configured, les widgets FabBoard restent indisponibles et un avertissement explicite est écrit dans le journal.
- Documentation du jeton dans README.md, INSTALL_UBUNTU.md et PretGo/README.md (génération automatique, rotation volontaire, transmission par le compose racine) et tests de génération, de non-régénération et de démarrage sans jeton.

---

### v1.22.0 — 2026-12-06

#### PretGo : API Pronote lecture seule pour FabBoard

- PretGo expose deux endpoints inter-apps en lecture seule : GET /api/fabsuite/tournee (format exact de report_to_dict, avec le mode de tri utilisé) et GET /api/fabsuite/menus (semaine en cours, repas midi/soir, catégories, allergènes et labels qualité).
- Les deux routes sont réservées aux applications de la suite par le jeton partagé PRETGO_API_TOKEN (Authorization Bearer ou X-FabSuite-Token) ; sans jeton configuré, l'API répond 503 et ne sert aucune donnée. Aucun mot de passe Pronote n'est renvoyé.
- La lecture des menus est portée depuis tools/pronote (PageMenus onglet 10, contrôle du droit « consulter le menu », allergènes et labels distincts) et garde une seule requête Pronote par semaine en cache ; la tournée garde son cache de 5 minutes. Pronote injoignable ou droit manquant renvoient un JSON 401/403/502/503 explicite, jamais une 500 muette.
- Documentation des endpoints, du cache et des codes d'erreur dans PretGo/README.md et tools/pronote/README.md ; FabBoard est le premier consommateur prévu.

---

### v1.21.0 — 2026-12-06

#### Tournée : configuration d'établissement persistée en base

- La configuration d'établissement de la tournée est désormais stockée dans la base PretGo (clé tournee_etablissement_json), donc conservée aux rebuilds et aux mises à jour sans monter de volume.
- Ordre de lecture : base PretGo d'abord, puis le fichier PretGo/data/etablissement.json s'il existe, puis le tri par défaut ; un fichier invalide affiche un message clair sans empêcher la tournée de s'afficher.
- Le panneau « Adapter l'ordre à mon établissement » propose Exporter et Importer le JSON standard ; l'import est validé (doublons, zone inconnue, ordre non numérique, motif invalide) et enregistré en une seule ligne, sans aucune écriture Pronote.
- La CLI --tri etablissement lit la base quand elle est disponible, sinon le fichier.

---

### v1.20.0 — 2026-12-06

#### Tournée : ordre de visite par établissement

- La tournée propose désormais quatre ordres de visite : créneau puis salle (défaut), salle puis créneau, retard le plus long d'abord, et disposition de mon établissement.
- Le mode établissement lit un fichier JSON commun à tous les lycées (zones ordonnées, motifs de salle comme L1* ou B2) ; les salles inconnues passent en dernier, et un fichier absent ou invalide retombe sur le tri par défaut sans erreur.
- La page Tournée permet d'ajouter et supprimer zones et motifs avec validation et aperçu, et la CLI expose --tri et --layout ; sans option, la sortie reste identique.

---

### v1.19.0 — 2026-12-06

#### Tournée : sélection par ancienneté du retard

- La tournée prend désormais tous les retards par défaut, avec un plafond de sécurité de 150 élèves, au lieu de s'arrêter à 25.
- Quand la sélection est partielle, les retards les plus longs restent (puis les prêts les plus anciens), et non les premiers noms par classe.
- L'affichage reste groupé par créneau, puis salle, puis nom ; un bandeau et la sortie texte signalent « X élèves sur Y retards, les plus anciens d'abord ».

---

### v1.18.0 — 2026-12-06

#### Tournée du jour et outils Pronote

- Nouvelle page « Tournée du jour » dans PretGo, protégée par la connexion admin, avec cache de 5 minutes, formulaire date/heure et bouton Rafraîchir.
- La page croise les prêts en retard avec les emplois du temps Pronote pour afficher la tournée par salle, la pause, l'EPS et le personnel, avec le compteur de requêtes.
- Lecture seule : Pronote et la base PretGo ne sont jamais modifiés ; si Pronote est injoignable, la page affiche un message clair sans bloquer PretGo.
- Les outils de diagnostic Pronote (whereis, tournee, probe) et leur documentation sont ajoutés dans tools/pronote ; PretGo/tournee_lib.py reste la logique réutilisable.

---

### v1.17.0 — 2026-12-05

#### Rappel de réservation la veille du retrait

- Une réservation confirmée dont le retrait est prévu demain reçoit un rappel email la veille, avec un interrupteur dédié dans Admin → Réglages.
- L'envoi réutilise le SMTP, le rendu HTML, la signature et l'heure du scheduler existants, mais tient son propre journal : un seul email par réservation, même si le scheduler repasse.
- Les réservations annulées, expirées, en demande, déjà converties en prêt ou sans email valide sont ignorées ; les rappels de retard et leur compteur ne changent pas.

---

### v1.16.0 — 2026-12-05

#### Relance manuelle d'un rappel

- Un bouton « Relancer » sur chaque destinataire éligible de la page Rappel Mail envoie immédiatement le rappel, sans attendre le scheduler.
- L'envoi réutilise la même sélection (retard ou retour < 24 h) et les mêmes garde-fous que l'envoi automatique : email valide, cooldown, plafond de tentatives et journal ; un envoi manuel réussi est tracé dans le journal d'audit.
- Les cas bloqués restent explicites : hors fenêtre, email absent, cooldown avec le temps restant, ou plafond atteint.

---

### v1.15.0 — 2026-12-05

#### Prolongation en un clic depuis la fiche prêt

- Un bouton « Prolonger » sur la fiche d'un prêt actif propose +1 jour, +7 jours, la fin de journée ou une date précise, sans repasser par le formulaire de modification.
- La nouvelle échéance part de l'échéance actuelle, ou de maintenant si le prêt est en retard ; la marge de réservation et la fenêtre de verrouillage sont contrôlées et un conflit est refusé avec la réservation qui bloque.
- Les prêts retournés et les prêts longue durée ne sont pas prolongeables ; la fiche conserve la date de modification.

---

### v1.14.0 — 2026-12-05

#### Récupération admin et révocation des sessions

- Le CLI local suite_admin.py réinitialise le compte admin de PretGo avec sauvegarde, écriture atomique et audit auth_reset_cli, sans route HTTP.
- session_version révoque les sessions ouvertes après un reset ou un changement de mot de passe.
- Le mot de passe est accepté par génération ou entrée standard, jamais en argument.

---

### v1.13.4 — 2026-12-05

#### Archives PretGo avec le WAL

- Les archives .pretgo incluent les transactions encore dans le journal WAL : la base est copiée dans un fichier temporaire cohérent avant d'être ajoutée au zip.

---

### v1.13.3 — 2026-12-04

#### Empreinte des IP et purge des tentatives liste rouge

- Les tentatives de confirmation en liste rouge sont indexées par une empreinte HMAC de l'adresse IP : la table ne contient plus d'adresse brute.
- Les échecs expirés sont purgés même lorsque la limite de cinq tentatives est déjà atteinte ; la remise à zéro après un mot de passe correct est conservée.
- Aucun changement d'interface : les tentatives déjà enregistrées expirent dans la minute.

---

### v1.13.2 — 2026-12-04

#### Limitation des tentatives liste rouge persistante

- Les échecs de confirmation d'un prêt en liste rouge sont enregistrés dans SQLite, par adresse IP, sur une fenêtre de 60 secondes.
- Un redémarrage de PretGo ne remet plus le compteur à zéro : cinq échecs bloquent toujours le bon mot de passe pendant la minute.
- Les échecs expirés sont purgés et un mot de passe correct efface le compteur ; aucun changement d'interface.

---

### v1.13.1 — 2026-12-03

#### Aperçu du thème sans erreur JavaScript

- La page /admin/reglages ne produit plus d'erreur JavaScript au chargement : l'aperçu du thème n'est câblé que si ses champs et ses codes couleur sont présents dans la page.
- L'aperçu du thème continue de refléter les deux couleurs choisies, dégradé et codes hexadécimaux compris.

---

### v1.13.0 — 2026-12-03

#### Liste rouge des emprunteurs

- Une liste rouge administrative permet de signaler une personne avec un motif obligatoire ; le motif peut être remplacé en réajoutant la personne et le signalement se retire manuellement.
- Un prêt pour une personne signalée affiche une alerte et impose la ressaisie du mot de passe administrateur ; le prêt reste possible et conserve la trace de la confirmation et du motif.
- Le signalement est rattaché à la fiche de la personne, pas à sa classe ni à son année : il est conservé lors d'un changement de classe, d'une absence ou d'un retour à la rentrée.

---

### v1.12.1 — 2026-12-03

#### Catégories supprimées conservées

- Les catégories de matériel, les catégories de personnes et les lieux supprimés ne réapparaissent plus après un redémarrage ou une mise à jour : les valeurs par défaut ne sont semées qu'à la création de la base.

---

### v1.12.0 — 2026-11-30

#### Authentification unifiée et suite e2e

- Authentification unifiée : PretGo adopte le module de session commun à la suite et abandonne ses anciens écrans de connexion et de réinitialisation.
- Suite e2e : des parcours Playwright d'authentification et métier tournent désormais dans la CI à chaque push.

---

### v1.11.4 — 2026-11-26

#### Retour : état du matériel constaté

- Au retour, l'état du matériel peut être constaté : disponible, en réparation ou hors service, avec un motif facultatif — sur le retour complet comme sur le retour objet par objet.
- Un matériel en réparation ou hors service n'est plus proposé aux réservations ; le scan et la fiche affichent ces états, et le motif reste consultable dans l'historique. Les anciens libellés « en panne » et « réformé » sont convertis automatiquement.
- Sans choix explicite, le retour remet le matériel disponible comme avant ; le retour en masse reste inchangé.

---

### v1.11.3 — 2026-11-26

#### Purge des rappels réversible

- La purge des lignes de blocage redondantes ne supprime plus l'historique sans trace : chaque ligne retirée est archivée dans `rappels_email_log_archive` avec ses colonnes d'origine, la date d'archivage et le motif, ce qui permet une restauration SQL.
- La table d'archive est créée dès `init_db()` et remplie en un seul `INSERT ... SELECT` avant le `DELETE` ; les tests vérifient le contenu colonne par colonne et la restauration complète de l'historique.

---

### v1.11.2 — 2026-11-18

#### Historique des rappels alleger

- Reprise douce au demarrage : les lignes de blocage redondantes des anciennes bases sont supprimees, une seule est conservee par episode
- Les lignes envoyees et en echec ne sont jamais touchees : le rang de chaque tentative reste inchange

---

### v1.11.1 — 2026-11-18

#### Historique des rappels plus lisible

- Chaque tentative reelle affiche son rang sur la limite configuree (ex. 8/12) ; les lignes de blocage affichent « — » avec une infobulle
- Dates et en-tetes tiennent sur une ligne, colonne Tentative centree

---

### v1.11.0 — 2026-11-18

#### Compteur de rappels fiable

- Le compteur de rappels ne compte plus les lignes de blocage : seules les tentatives reelles (envoyees ou en echec) comptent
- L'affichage et les mails indiquent « tentative / limite configuree » (ex. 3/12) au lieu de « tentative suivante / tentatives passees »
- Un seul enregistrement de blocage par episode : relever la limite debloque a nouveau le pret, et l'historique conserve le numero de chaque tentative

---

### v1.10.10 — 2026-11-15

#### Badge d'alertes borne et chevauchements indexes

- Le badge d'alertes affiche sur toutes les pages ne calcule plus la liste complete des alertes : il est plafonne a 99 et affiche "99+" au-dela, avec un calcul lui-meme borne (limite de risques et parcours des couples pret/reservation sans materialisation prealable). Le cumul des demandes des reservations chevauchantes passe d'une boucle par reservation a un index trie avec sommes cumulees, ce qui ramene N carres analyses de dates a N log N. Sur un jeu de 800 reservations actives, le badge tombe de 8 897 ms a 73 ms et le comptage complet de 8 584 ms a 1 102 ms. Les 84 alertes produites par le jeu de controle sont identiques a la version precedente, comme les 30 cas de conflits de creation.

---

### v1.10.9 — 2026-11-15

#### Un seul contexte par formulaire de reservation

- Un formulaire de reservation verifie plusieurs materiaux et plusieurs categories d'un coup : capacites, prets actifs, reglages de retard, reservations existantes et materiaux etaient relus a chaque ligne. Ces lectures sont desormais faites une seule fois par soumission, puis partagees par tous les controles : un formulaire de 4 materiaux et 3 categories passe de 55 a 13 requetes SQL, avec exactement les memes messages de conflit (30 cas de controle compares, aucun ecart). Les fonctions restent utilisables sans contexte partage, avec le comportement precedent.

---

### v1.10.8 — 2026-11-15

#### Controles de creation sans requetes par ligne

- Les controles de creation d'un pret et d'une reservation par categorie relisent desormais capacites, prets actifs, reglages de retard et materiaux une seule fois par verification, au lieu d'une requete par reservation, par categorie et par materiel : sur un jeu de 30 prets et 30 reservations, la verification d'un pret passe de 254 a 9 requetes SQL. La lecture des materiaux est aussi decoupee en lots de 900 identifiants, pour rester sous la limite de parametres des anciennes versions de SQLite. Six tests couvrent ces controles, dont les demandes portees par materiel_id historique et par items_json multi-materiels, et mesurent leur budget SQL.

---

### v1.10.7 — 2026-11-15

#### Alertes de reservation sans requetes en boucle

- Le calcul des alertes de reservation ne relance plus une requete par couple (reservation x categorie) : demandes, capacites de stock et prets actifs sont lus une seule fois puis reutilises, et les materiels d'une reservation arrivent en une requete au lieu d'un SELECT par identifiant. Sur un jeu de 40 prets et 40 reservations generant 40 alertes, une page passe de 5038 a 42 requetes SQL. Un test mesure desormais le budget SQL des pages pour empecher le retour de ces requetes en boucle.

---

### v1.10.6 — 2026-11-15

#### Reglages lus une seule fois par page

- Les reglages de retard ne sont plus relus pour chaque pret affiche : ils viennent du cache de la requete au lieu d'ouvrir une connexion par ligne. Sur un jeu de 40 prets et 40 reservations, une page courante passe de 90 a 18 requetes SQL (292 avant les deux corrections).

---

### v1.10.5 — 2026-11-15

#### Alertes sans recalcul a chaque page

- Le badge d'alertes ne recalcule plus l'ensemble des risques de reservation a chaque page : le compte est conserve 60 secondes en cache et vide des qu'une action modifie les donnees, donc une action de l'utilisateur se voit immediatement. Mesure sur une base de 12 reservations : une page courante passe de 164 a 98 requetes SQL et ne recalcule les risques qu'une fois par minute.

---

### v1.10.4 — 2026-11-15

#### Cache et compression HTTP

- Le navigateur garde desormais les fichiers CSS, JavaScript et images une heure (Cache-Control public, max-age=3600), ce qui supprime une revalidation a chaque page ; les pages HTML et les reponses JSON sont compressees en gzip quand le navigateur l'accepte (Vary: Accept-Encoding).

---

### v1.10.3 — 2026-11-15

#### Attente de verrou SQLite

- Attente de verrou : chaque application attend jusqu'a 5 secondes qu'une ecriture concurrente libere la base SQLite, au lieu d'echouer immediatement sur un "database is locked".

---

### v1.10.2 — 2026-11-14

#### Filtre des retours partiels

- <strong>Filtre « Retours partiels »</strong> — la page Retour n'affiche que les prêts entamés dont un objet au moins est déjà revenu, pour retrouver en un clic ce qu'il reste à récupérer ; la recherche par nom reste combinable avec le filtre.

---

### v1.10.1 — 2026-11-14

#### Retours partiels visibles dans la liste des retours

- <strong>Progression affichée</strong> — chaque prêt de la page Retour indique le nombre d'objets qu'il contient, et remplace ce compteur par un badge « Retour partiel : 1/2 rendus » dès qu'un objet est revenu, avec un lien vers la fiche.

---

### v1.10.0 — 2026-11-14

#### Retour partiel objet par objet

- <strong>Rendre un objet à la fois</strong> — la fiche d'un prêt liste chaque objet avec son bouton « Rendre cet objet » : l'objet repasse en stock et le prêt reste ouvert pour les autres.
- <strong>Clôture automatique</strong> — le prêt se ferme dès que le dernier objet est rendu ; « Enregistrer le retour » et le retour en masse continuent de clôturer l'ensemble d'un coup.
- <strong>Traçabilité</strong> — chaque objet porte sa propre date de retour, affichée dans la fiche du prêt.

---

### v1.9.1 — 2026-11-14

#### Prêts longue durée hors des compteurs et date de fin masquée

- <strong>Compteurs cohérents</strong> — les prêts longue durée sont exclus de la liste d'accueil et des compteurs « Prêts en cours » (accueil, tableau de bord admin, page Statistiques, widget FabHome) ; l'onglet dédié reste leur seul point de consultation.
- <strong>Plus de 31/12/2999 à l'écran</strong> — la date technique n'apparaît plus dans la fiche de modification, le sélecteur d'emprunteur ni le planning des réservations, qui étale le prêt sur le mois affiché.
- <strong>Rappels et exports protégés</strong> — une date sentinelle vaut désormais « pas d'échéance » dans les calculs : aucun rappel email ni export CSV ne peut la reprendre.
- <strong>Couverture de tests</strong> — saisie avec inventaire lié seul, texte libre seul, réservations hybrides (catégorie seule, conflits, capacité) et leur cycle de vie admin (conversion, annulation, suppression), refus de prêt en conflit (objet déjà prêté, marge de sécurité, réservation imminente, capacité), retours, prolongations et retards, compteurs, écrans, exports et rappels sont vérifiés automatiquement.

---

### v1.9.0 — 2026-10-16

#### Prêts longue durée sans date de fin

- <strong>Prêts longue durée sans date de fin</strong> — un prêt peut désormais rester ouvert sans échéance.
- <strong>Onglet dédié</strong> — les prêts longue durée se consultent dans leur propre onglet et sont exclus de la liste d'accueil comme des compteurs « Prêts en cours » (accueil, tableau de bord admin, widget FabHome).

---

### v1.8.1 — 2026-06-29

#### Corrections sur la saisie des prêts

- <strong>Texte libre optionnel</strong> — un prêt peut être enregistré uniquement avec l'inventaire lié.
- <strong>Modification de prêt fiabilisée</strong> — plus d'erreur 500 à l'enregistrement d'une modification.

---

### v1.8.0 — 2026-06-24

#### Séparation inventaire/texte libre et douchette optimisée

- <strong>Saisie divisée en deux zones</strong> — création et modification de prêt proposent maintenant une zone inventaire lié et une zone texte libre.
- <strong>Réglage douchette configurable</strong> — nouvel élément admin pour contrôler la validation automatique sur Entrée/Tab.
- <strong>Auto-validation sur correspondance exacte</strong> — si un numéro d'inventaire ou série existe exactement une seule fois, le matériel est validé automatiquement (scan ou frappe manuelle).
- <strong>Liste déroulante robustifiée</strong> — suppression des cas où la liste réapparaît après un scan en raison de réponses API asynchrones tardives.

---

### v1.7.5 — 2026-05-18

#### Protection contre le double prêt

- <strong>Vérification de disponibilité au moment de la soumission</strong> — un objet déjà emprunté entre l'affichage du formulaire et sa validation est maintenant détecté et le prêt est refusé avec un message explicite.

---

### v1.7.4 — 2026-05-04

#### Réservations hybrides et alertes capacitaires

- <strong>Réservation catégorie seule autorisée</strong> — une réservation peut maintenant être enregistrée avec catégorie(s) et/ou objet(s) scanne(s).
- <strong>Conflits hybrides vérifiés</strong> — couverture renforcée sur les cas catégorie, objet exact et texte libre.
- <strong>Alertes catégorie basées sur la capacité réelle</strong> — les alertes ne remontent que si le stock devient insuffisant après cumul des prêts à risque et réservations chevauchantes.
- <strong>Tests admin en conditions réelles</strong> — scénarios admin durcis pour conversion, annulation et suppression de réservations.

---

### v1.7.1 — 2026-04-30

#### Réservations exportables et administration fiabilisée

- <strong>Export CSV des réservations</strong> — la page Export propose maintenant un fichier dédié avec statut, dates, objets réservés et notes.
- <strong>Reset sélectif étendu</strong> — les réservations sont désormais prises en charge dans la réinitialisation sélective de l'administration.
- <strong>Intégrité des liaisons préservée</strong> — la suppression sélective de prêts, personnes et matériels gère maintenant correctement les références de réservations.
- <strong>Compatibilité anciennes réservations vérifiée</strong> — les tests couvrent explicitement les formats historiques avec <em>materiel_id</em> et <em>items_json</em>.
- <strong>Validation complète</strong> — la suite PretGo passe à <em>113/113 OK</em> sur ce lot de corrections.

---

### v1.7.0 — 2026-04-29

#### Rappels avancés et pilotage des notifications

- <strong>Nouveaux modes de rappel</strong> — gestion plus fine des relances selon le contexte de prêt.
- <strong>Stabilité opérationnelle</strong> — renforcement du comportement des rappels en exécution réelle.

---

### v1.6.2 — 2026-04-28

#### Fiabilité popup et migrations SQLite

- <strong>Popup de nouveautés robuste</strong> — rafraichissement fiable du contenu release-notes.
- <strong>Migrations durcies</strong> — suivi schéma SQLite plus strict pour éviter les régressions de MAJ.

---

### v1.6.0 — 2026-04-28

#### Conversion réservation et calendrier

- <strong>Conversion réservation vers prêt</strong> — flux de transformation clarifié pour l'admin.
- <strong>Vue calendrier réservation</strong> — meilleure visualisation des périodes et conflits potentiels.

---

<!-- changelog:end -->

---

## 📄 Licence

Ce projet est distribué sous licence **MIT**. Voir le fichier [LICENSE](LICENSE) pour plus de détails.

---

## 🙏 Remerciements

- [Flask](https://flask.palletsprojects.com/) — micro-framework web Python
- [Bootstrap](https://getbootstrap.com/) — framework CSS responsive
- [Bootstrap Icons](https://icons.getbootstrap.com/) — icônes SVG
- [JsBarcode](https://github.com/lindell/JsBarcode) — génération de codes-barres côté client
- [Chart.js](https://www.chartjs.org/) — graphiques interactifs
