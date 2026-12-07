# Diagnostic Pronote — mode d'emploi

Ce dossier contient un **diagnostic** et un **outil en lecture seule**, pas une
application de la FabLab Suite. Il sert à répondre à une question concrète :

> Où est cet élève maintenant, et dans quel cours ?

`probe.py` établit la connexion et diagnostique les droits. `whereis.py`
recherche un élève, sa classe et son cours en cours (ou son prochain cours),
à partir d'un compte **vie scolaire**. `tournee_lib.py` contient la logique de
la **tournée du jour** des élèves qui n'ont pas rendu un prêt de matériel, et
`tournee.py` l'expose en ligne de commande avec la même connexion.

Une extension vise aussi l'**espace direction** : emploi du temps d'une classe ou
d'un élève à un instant donné, et menu de la cantine. Elle utilise le transport
bas niveau de `pronotepy` mais pas ses classes de compte, qui ne gèrent pas la
direction.

Les scripts sont en **lecture seule** : ils ne modifient aucune note, aucun
emploi du temps, aucune donnée scolaire et aucun prêt. Ils lisent seulement ce
que le compte Pronote a le droit de voir.

> **Important** : ce test n'est pas mergé dans `main`, ne crée pas de tag et ne change
> aucune version. Il vit sur la branche locale `diagnostic/pronote-faisabilite`.

---

## 1. Ce que le script affiche

1. Le type de compte réellement reconnu par Pronote (élève, parent, vie scolaire,
   professeur/personnel, ou profil non géré).
2. Les périodes de l'année.
3. Les classes accessibles (si le compte a le droit de les voir).
4. L'emploi du temps du compte pour le jour demandé.
5. Pour un élève précis : son emploi du temps du jour, si le compte a le droit
   de le consulter.
6. En espace direction : la page réellement servie (`mobile.direction.html`, `a=17`),
   les classes accessibles, l'emploi du temps d'une classe ou d'un élève à l'heure
   demandée, et le menu de la cantine si le serveur l'expose.

Il affiche aussi la version de Pronote et l'espace utilisé, ce qui aide à comprendre
les refus.

---

## 2. Ce qu'il faut installer

### Python

Il faut **Python 3.10 ou plus récent**, en 64 bits.

1. Va sur <https://www.python.org/downloads/windows/>.
2. Télécharge l'installateur Windows.
3. Au premier écran, coche **« Add python.exe to PATH »**.
4. Clique sur « Install Now ».

Vérifie ensuite dans PowerShell ou dans Git Bash :

```powershell
python --version
```

Tu dois voir quelque chose comme `Python 3.12.x`. Si Windows ouvre le Microsoft Store
à la place, utilise `py -3 --version`.

### La dépendance `pronotepy`

Ouvre un terminal **dans le dossier du dépôt** (le dossier qui contient `README.md`,
`FabBoard`, `PretGo`, etc.) et lance :

```powershell
python -m pip install -r tools\pronote\requirements.txt
```

Si `python` n'est pas reconnu, essaie :

```powershell
py -3 -m pip install -r tools\pronote\requirements.txt
```

> `pronotepy` est en **mode maintenance** : il corrige les bugs et suit les changements
> de Pronote, mais n'ajoute plus de nouvelles fonctionnalités. C'est suffisant pour ce test.

---

## 3. Mettre les identifiants

Les identifiants ne sont **jamais** dans le code. Ils vont dans un fichier `.env`
local, ignoré par git.

Dans le dossier du dépôt :

```powershell
cd tools\pronote
copy .env.example .env
notepad .env
```

Remplis au minimum :

```dotenv
PRONOTE_URL=https://0123456a.index-education.net/pronote/eleve.html?login=true
PRONOTE_USERNAME=ton_identifiant_pronote
PRONOTE_PASSWORD=ton_mot_de_passe_pronote
```

Ce sont les identifiants **Pronote**, pas ceux de Mon Bureau Numérique.

### Trouver la bonne URL

L'URL doit pointer **directement vers Pronote**, sans passer par l'ENT :

- `https://<id>.index-education.net/pronote/eleve.html`
- `https://<id>.index-education.net/pronote/parent.html`
- `https://<id>.index-education.net/pronote/viescolaire.html`
- `https://<id>.index-education.net/pronote/mobile.direction.html` (direction)

Le script ajoute `?login=true` pour éviter que Pronote renvoie vers l'ENT. En
direction, il normalise aussi `direction.html` vers la page mobile et ajoute
`fd=1` et un identifiant d'appareil mobile.

Si tu ne connais pas la page : ouvre Pronote dans ton navigateur **sans passer par
Mon Bureau Numérique**, connecte-toi, et copie l'adresse de la page de connexion.
Elle finit souvent par `eleve.html`, `parent.html`, `viescolaire.html` ou
`mobile.direction.html`.

Pour un compte **vie scolaire** :

```dotenv
PRONOTE_SPACE=viescolaire
PRONOTE_URL=https://<id>.index-education.net/pronote/viescolaire.html?login=true
```

Pour un compte **direction / administration** :

```dotenv
PRONOTE_SPACE=direction
PRONOTE_URL=https://<id>.index-education.net/pronote/mobile.direction.html?login=true
PRONOTE_USERNAME=identifiant_direction
PRONOTE_PASSWORD=mot_de_passe_direction
```

> La direction n'est acceptée qu'en **mot de passe direct**. Le QR code et le
> jeton direction sont refusés par ce diagnostic. Si le serveur redirige vers
> l'ENT, le script le dit et s'arrête : aucun contournement n'est tenté.
>
> `pronotepy` ne gère **pas** les pages `professeur.html`, `administratif.html`
> ou `administration.html`. La page direction attendue est `mobile.direction.html`
> (ou `direction.html`, normalisée). Si ton compte n'existe que sur une autre
> page, le script s'arrêtera avec un message explicite : c'est déjà une réponse
> au diagnostic.

---

## 4. Lancer le diagnostic

Depuis la racine du dépôt :

```powershell
python tools\pronote\probe.py
```

Le script charge automatiquement `tools\pronote\.env`, même si tu le lances depuis
un autre dossier.

### Tester un élève précis

```powershell
python tools\pronote\probe.py --student "DUPONT Marie"
```

Avec un compte vie scolaire, indique l'espace :

```powershell
python tools\pronote\probe.py --space viescolaire --student "DUPONT Marie"
```

Le script cherche l'élève dans les classes accessibles, puis tente de lire son emploi
du temps du jour. **Attention** : `pronotepy` n'a pas d'API officielle pour l'emploi du
temps d'un autre élève. Le script fait une tentative interne, en lecture seule, et te
dit clairement si elle fonctionne ou non. C'est justement le cœur du diagnostic.

### Espace direction : classe, élève, cantine

```powershell
# Emploi du temps d'une classe à l'instant présent
python tools\pronote\probe.py --space direction --class "2nde A"

# Emploi du temps d'un élève à une heure précise
python tools\pronote\probe.py --space direction --class "2nde A" --student "DUPONT Marie" --at 10:30

# Menu de la cantine du jour demandé
python tools\pronote\probe.py --space direction --class "2nde A" --date 2026-12-05
```

Le script affiche d'abord la page et le type d'espace réellement reçus, puis les
classes accessibles. Il lit ensuite l'emploi du temps avec l'onglet direction
(`PageEmploiDuTemps`, onglet 60) et le menu avec `PageMenus` (onglet 10), puis
`PageAccueil` (onglet 7) en repli. **Le menu n'est pas garanti** : un refus ou un
menu vide est signalé comme résultat de diagnostic, pas comme une erreur de
configuration.

### Changer de date

```powershell
python tools\pronote\probe.py --date 2026-12-05
```

---

## 4 bis. `whereis.py` — où est cet élève ?

`whereis.py` est l'outil utile pour le prêt de matériel : il cherche un élève
dans les classes accessibles au compte vie scolaire, puis lit son emploi du temps.
Il ne fait aucune écriture.

### Commandes de base

Depuis la racine du dépôt :

```powershell
# Un élève, à l'instant présent
python tools\pronote\whereis.py --student "DUPONT Marie"

# En limitant à une classe (plus rapide et sans ambiguïté)
python tools\pronote\whereis.py --class 501 --student "DUPONT Marie"

# À une heure précise, pour tester ou pour un appel différé
python tools\pronote\whereis.py --class 501 --student "DUPONT Marie" --at 10:30

# Plusieurs élèves dans un fichier
python tools\pronote\whereis.py --file eleves.txt

# Sortie JSON pour Fabtrack
python tools\pronote\whereis.py --file eleves.txt --json

# Menu de la cantine en bonus
python tools\pronote\whereis.py --class 501 --student "DUPONT Marie" --menu

# Structure brute de la reponse EDT (sur stderr, sans identifiant Pronote)
python tools\pronote\whereis.py --class 501 --student "DUPONT Marie" --debug
```

Options principales :

| Option | Effet |
|---|---|
| `--student "NOM Prénom"` | Élève à chercher ; répétable. L'ordre nom/prénom et la casse sont tolérés. |
| `--class 501` | Limite la recherche à une classe. Sans `--student`, affiche la liste des élèves de la classe. |
| `--at 10:30` | Simule l'heure de recherche (défaut : maintenant). |
| `--date 2026-12-05` | Change la date de référence. |
| `--file eleves.txt` | Traite une liste, un élève par ligne. |
| `--json` | Sortie compacte pour une intégration. |
| `--menu` | Ajoute le menu de la cantine du jour si le compte y a accès. |
| `--debug` / `--raw` | Affiche la structure des réponses EDT, la ressource envoyée, l'onglet qui a répondu et le calcul de fin. Sortie sur stderr, sans identifiant Pronote. |

Le fichier `eleves.txt` accepte :

```text
DUPONT Marie
MARTIN Paul | 502
# une ligne vide ou commencant par # est ignoree
```

Une classe indiquée après `|` (ou une tabulation, ou un `;`) est prioritaire sur
l'option globale `--class`.

### Ce que la sortie affiche

Pour un élève trouvé, le script affiche :

```text
DUPONT Marie - 501
  En cours :
    - 10:00-11:00 | MATHEMATIQUES | M. X | 12
```

ou, s'il n'a pas cours :

```text
DUPONT Marie - 501
  Pas en cours.
  Prochain cours : lundi 07/12 09:00-10:00 | FRANCAIS | Mme Y | 5
```

Si plusieurs élèves portent le même nom, le script ne choisit pas au hasard :
il liste les candidats et demande `--class` (ou un nom plus précis). Si un nom
n'est pas trouvé, il propose des orthographes proches.

La sortie normale ne contient que l'élève, sa classe, le cours en cours ou le
prochain cours. Les informations de diagnostic (onglet essayé, structures,
identifiants masqués) ne sortent qu'avec `--debug`/`--raw`, sur stderr.

### Comment l'emploi du temps est lu

Le compte vie scolaire n'a pas de méthode `lessons()` dans `pronotepy` 2.15.7.
`whereis.py` utilise donc les requêtes HTTP brutes, en lecture seule :

- **liste des classes** : `client.classes` (`ParametresUtilisateur`) ;
- **liste des élèves d'une classe ou d'un groupe** : `ListeRessources`, onglet `105`,
  payload `{"classe": {"N": id, "G": 1|2}, "periode": {"N": id, "G": 1}}`
  (`G=1` pour une classe, `G=2` pour un groupe) ;
- **emploi du temps d'un élève** : `PageEmploiDuTemps`, onglet **`60`** en
  premier (c'est le seul qui répond sur notre serveur), puis `16`, puis `171`
  (`{NOTSpace.SCHOOL_LIFE}` dans Blocksnote), avec
  `ressource = {"G": 4, "N": id}` et les **semaines complètes
  lundi-dimanche** couvrant la fenêtre de 14 jours, comme Blocksnote ; les deux
  casses `ressource`/`Ressource` et `dateDebut`/`DateDebut` sont envoyées ;
- **pas de conclusion prématurée** : les semaines et les onglets sont essayés
  avant de conclure qu'il n'y a aucun cours ;
- **repli de fenêtre** : si les dates ne donnent rien, l'outil essaie aussi
  `numeroSemaine`/`NumeroSemaine` ;
- **menu** : `PageMenus`, onglet `10`, seulement avec `--menu`.

Le 05/12/2026 au soir, le premier essai réel a bien connecté le compte et trouvé
l'élève, mais les onglets 171 et 16 renvoyaient une `ListeCours` vide. Le debug a
montré que l'onglet **60** renvoie les cours (36, 29 et 31 sur les trois semaines
testées) et que `ListeCours` n'est **pas triée** : le premier élément peut être
un cours du vendredi alors que la semaine contient des cours du lundi. L'outil
trie donc tous les cours sur `DateDuCours` avant de chercher le cours en cours ou
le prochain, et filtre la fenêtre élément par élément. Le debug n'affiche jamais
la valeur d'un identifiant Pronote : seulement sa présence, sa longueur et le
fait qu'il soit ou non identique à celui de la classe.

Les contenus d'un cours sont dans `ListeContenus` : `G=16` est la matière,
`G=3` le professeur, `G=17` la salle et `G=2` un groupe. Le champ `place` du
cours est un **créneau global dans la semaine**, pas une salle ; la salle est le
contenu `G=17`. La durée `duree` est un nombre de créneaux : avec
`PlacesParHeure=2`, `duree=6` vaut 3 heures. La fin exacte vient de
`DateDuCoursFin` si elle est fournie, sinon de `ListeHeuresFin`, et en dernier
recours de `duree / PlacesParHeure`. Le debug affiche la grille trouvée et la fin
calculée.

Les libellés de matière, professeur et salle sont déjà dans `ListeContenus.L` :
aucun appel `ListeRessources` supplémentaire n'est nécessaire pour les afficher.

Les champs `absences` et `recreations` renvoyés par l'onglet 60 ne sont pas
encore exploités : ils ne changent pas le calcul du cours en cours ou du
prochain cours.

La période utilisée pour les listes est celle qui contient la date demandée
(par exemple Trimestre 2), pas systématiquement la première période de l'année.

La fin d'un cours vient de `DateDuCoursFin` si le serveur la fournit ; sinon elle
est calculée comme dans `pronotepy` avec `ListeHeuresFin`, puis en dernier
recours avec `duree / PlacesParHeure` (valeurs Pronote).

### Recherche sans `--class`

Sans `--class`, l'outil essaie d'abord les endpoints globaux de lecture
(`ListePublics`, `ListeRessourcesPourCommunication`, `ListeRessources` sans
classe, `PageTrombinoscope`). S'ils sont refusés par le serveur, il parcourt les
classes/groupes accessibles un par un avec `ListeRessources` onglet `105`.

Sur notre établissement, le compte voit **736 classes/groupes**. Le parcours complet peut
donc prendre du temps et solliciter le serveur. Pour un usage quotidien, passe
`--class` quand elle est connue : un seul appel de liste suffit alors.

Si un nom n'est pas trouvé dans une liste globale, l'outil fait une vérification
complémentaire dans les classes avant de conclure à une absence. C'est plus lent,
mais cela évite un faux négatif si la liste globale est partielle.

### JSON pour Fabtrack

`--json` ne contient que les champs utiles : élève, classe, état, cours en cours
ou prochain, matière, salle, professeur, début et fin. Aucun identifiant Pronote,
mail, date de naissance ou adresse n'est exporté.

Exemple :

```json
{
  "instant": "2026-12-05T10:30",
  "results": [
    {
      "query": "DUPONT Marie",
      "student": "DUPONT Marie",
      "class": "501",
      "status": "in_class",
      "current": [
        {
          "date": "2026-12-05",
          "start": "10:00",
          "end": "11:00",
          "subject": "MATHEMATIQUES",
          "room": "12",
          "teacher": "M. X",
          "canceled": false
        }
      ],
      "next": null,
      "canceled": [],
      "message": "En cours.",
      "edt": { "status": "ok", "tab": 60 }
    }
  ]
}
```

États possibles : `in_class`, `free` (pas en cours mais un prochain cours),
`no_lesson`, `ambiguous`, `not_found`, `class_not_found`, `error`.

Le champ `edt` distingue les cas : `ok` (cours lus), `empty` (réponse vide),
`refused` (onglets refusés), `no_liste` (`ListeCours` absent), `parse_error`
(cours reçus mais illisibles) et `outside_window` (cours reçus hors fenêtre).

Le code de sortie vaut `0` si tous les élèves sont résolus (même sans cours),
`4` si au moins un nom/classe est introuvable ou ambigu, `2` pour la configuration,
`3` pour l'authentification et `5` pour un problème réseau.

### Limites de `whereis.py`

- Les onglets **171** et **16** renvoient une liste vide sur notre serveur ;
  l'onglet **60** est donc essayé en premier. Les autres restent en repli pour
  les établissements qui les exposent.
- Les endpoints globaux d'élèves ne sont pas documentés officiellement. S'ils
  sont refusés, le parcours des 736 classes/groupes reste le repli, avec le coût associé.
- `--menu` dépend des droits du compte sur `PageMenus` onglet 10 ; un refus est
  signalé, pas contourné.
- L'outil ne gère pas l'ENT : il utilise la même connexion directe que `probe.py`.

---

## 4 ter. `tournee_lib.py` + `tournee.py` — la tournée du jour

C'est l'objectif final du diagnostic : produire une feuille de route
**imprimable** pour aller chercher les élèves qui ont encore un prêt de
matériel en retard. Le script se régénère chaque jour : un élève qui a rendu
son matériel entre-temps n'apparaît simplement plus.

### Organisation : un module réutilisable, une CLI

La logique a été sortie de `tournee.py` pour pouvoir être appelée plus tard
par une page PretGo, sans terminal :

- **`PretGo/tournee_lib.py`** contient toute la logique : lecture des prêts,
  agrégation par élève, rapprochement des classes/élèves, tri tournée/pause/
  EPS/personnel/à vérifier et compteurs. Le module **n'imprime rien**, ne se
  connecte pas à Pronote et n'importe ni `pronotepy`, ni `whereis`, ni `probe`.
  Il est placé dans `PretGo/` parce que le conteneur Docker de PretGo n'a que
  le dossier `./PretGo` dans son contexte : un module dans `tools/pronote` ne
  serait pas embarqué dans l'image.
- **`tools/pronote/tournee.py`** reste la CLI : options, connexion Pronote via
  `whereis.py`, mise en forme texte/JSON et codes de sortie. Elle ne contient
  plus la logique de tournée.

Contrat public pour PretGo (depuis la racine du dépôt) :

```python
from pathlib import Path
from PretGo import tournee_lib

resultat = tournee_lib.run_tournee(
    Path("PretGo/data/gestion_prets.db"),
    day=date_du_jour,
    at=heure_reference,
    limit=tournee_lib.DEFAULT_LIMIT,  # défaut : 150 ; 0 = tous
    source_kind="auto",    # auto, csv, backup ou db
    reference=datetime_maintenant,  # pour calculer les retards
    pronote=tournee_lib.PronoteGateway(
        classes=classes_pronote,
        class_kinds={},
        roster=lambda classe, kind: ...,       # liste de la classe
        timetable=lambda eleve, jour: ...,     # EDT de sa classe
        summarize=lambda cours, instant: ...,  # cours en cours / suivant
        personnel=lambda: (personnels, nb_requetes),
    ),
)
```

Depuis un module qui vit déjà dans `PretGo/`, remplacer l'import par
`import tournee_lib`. `run_tournee` renvoie directement un `dict` sérialisable,
sans affichage :

```text
date, at, count, total, truncated, tournee_count,
stops: [{start, end, room, students: [...]}],
pause: [...], eps: [...], personnel: [...],
no_course: [...], unresolved: [...], pronote_requests
```

Chaque élève contient `name`, `class`, `materiel`, `dates_pret`, `status`, et
si un cours a été trouvé `subject`, `teacher`, `room`, `start`, `end`. Une
ligne personnel ajoute `personnel`, `personnel_type`, `personnel_label`,
`personnel_kind` et `personnel_fonction`. Les clés `stops` sont déjà groupées
par créneau et par salle ; `pause`, `eps`, `personnel`, `no_course` et
`unresolved` sont des listes à plat.

`PronoteGateway` est un simple conteneur de six callables/données : la
bibliothèque ne sait pas si l'appelant utilise `pronotepy`, un client HTTP ou
un faux client de test. `run_report` renvoie la représentation interne
`Report` utilisée par la CLI pour le texte, et `report_to_dict` la sérialise.
`load_students` et `select_students` sont aussi publics pour préparer
l'affichage, mais la page PretGo peut se contenter de `run_tournee`.

### Page PretGo `/tournee` (étape 3)

PretGo expose maintenant la même tournée dans le navigateur, sans terminal :

- **route** : `/tournee`, protégée par la connexion administrateur de PretGo ;
- **navigation** : entrée « Tournée » dans la barre principale ;
- **affichage** : Tournée groupée par créneau/salle, pause, EPS, personnel,
  avec le compteur de requêtes Pronote discret ;
- **cache** : 5 minutes en mémoire, clé = date + heure + chemin de la base ;
  une erreur Pronote est gardée 30 secondes. Un seul calcul Pronote tourne à
  la fois ;
- **heure** : l'heure actuelle par défaut, avec sélection de la date et de
  l'heure puis bouton « Rafraîchir » ;
- **panne Pronote** : message « Pronote injoignable, tournée indisponible. »
  et page HTTP 200 ; le reste de PretGo reste disponible ;
- **lecture seule** : la base PretGo est ouverte en `mode=ro`, sans trace ni
  audit en base.

Comme `whereis.py` n'est pas embarqué dans le contexte Docker `./PretGo`, le
lecteur minimal **`PretGo/pronote_tournee.py`** porte seulement la connexion
vie scolaire, les listes de classe et les emplois du temps nécessaires. La
configuration se fait par `PRONOTE_URL`, `PRONOTE_USERNAME`,
`PRONOTE_PASSWORD` et `PRONOTE_SPACE=viescolaire` (voir `PretGo/.env.example`).
La CLI `tournee.py` n'est pas modifiée par cette page.

Tests : `cd PretGo && python -m unittest tests.test_tournee_page -v` (route,
rendu, panne, cache et base inchangée), puis la suite PretGo complète. La page
se teste à la main sur `http://localhost:5000/tournee` après connexion.

### Choisir l'ordre de visite : deux modes

Le regroupement des arrêts ne change pas (créneau, salle) ; seul **l'ordre de
visite** change. Trois règles sont toujours disponibles, sans configuration :

| `--tri` | Ordre |
|---|---|
| `heure_salle` (défaut) | créneau, puis salle, puis nom : comportement historique |
| `salle` | salle, puis créneau : on fait le tour salle par salle |
| `urgence` | créneaux habituels, mais retard le plus long d'abord dans chaque arrêt |

La quatrième règle, `etablissement`, lit une **disposition JSON** commune à
tous les lycées (même schéma, aucun nom d'établissement dans le code), stockée
en priorité dans la **base PretGo** (clé `tournee_etablissement_json` de la
table `parametres`) :

```json
{
  "version": 1,
  "etablissement": "Lycée Exemple",
  "zones": [
    {"id": "B", "nom": "Bâtiment B", "ordre": 10},
    {"id": "A1", "nom": "Bâtiment A — 1er étage", "ordre": 20}
  ],
  "salles": [
    {"motif": "B2", "zone": "B"},
    {"motif": "L1*", "zone": "A1"}
  ],
  "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"}
}
```

Règles de lecture :

- `motif` : nom de salle exact (`B2`) ou préfixe terminé par `*` (`L1*`) ;
  comparaison sans casse ni accents. Pas d'expression régulière.
- Dans un même créneau, les arrêts passent par `ordre` de zone croissant, puis
  par salle dans la zone.
- Une salle qui ne correspond à aucun motif tombe dans la zone `defaut` et
  passe **en fin de créneau** : elle n'est jamais perdue.
- La base PretGo est lue en premier ; si elle ne contient pas la clé, le
  fichier de repli est utilisé, sinon le tri `heure_salle` par défaut. Un
  fichier invalide n'empêche jamais l'affichage : message lisible et repli.

La configuration vit donc dans la **base PretGo**, déjà persistée : aucun
montage de volume n'est nécessaire pour la conserver au rebuild ou à la mise
à jour. Le fichier `PretGo/data/etablissement.json` reste un **repli
facultatif** (versionnement à la main) ; son emplacement est surchargeable par
`PRETGO_ETABLISSEMENT_CONFIG`. La page `/tournee` permet d'**exporter** le JSON
standard et d'en **importer** un autre ; l'import est validé puis enregistré en
une seule ligne, sans aucune écriture Pronote.

En ligne de commande, `--tri etablissement` lit la base quand elle est
disponible, sinon le fichier :

```bash
python tools/pronote/tournee.py --tri salle
python tools/pronote/tournee.py --tri urgence
python tools/pronote/tournee.py --tri etablissement --layout ./etablissement.json
```

Dans la page PretGo, un sélecteur « Ordre de visite » propose les quatre modes.
Le panneau « Adapter l'ordre à mon établissement » permet d'ajouter une zone
(identifiant, nom, ordre), d'ajouter/supprimer un motif rattaché à une zone,
de nommer l'établissement et la zone par défaut, et d'exporter ou d'importer
le JSON. Chaque enregistrement est validé (zone inconnue, doublon, ordre non
numérique, motif invalide) avant l'écriture en base, en un seul
enregistrement transactionnel. Aucune autre table ni Pronote n'est modifiée.
Un aperçu numéroté montre l'ordre obtenu sur la tournée du moment. Le tri est
appliqué après le cache : changer de mode ou de disposition ne relance aucune
requête Pronote.

Le contrat Python accepte les mêmes options :

```python
layout, message = tournee_lib.read_layout(db_path=chemins.db)  # base puis fichier
resultat = tournee_lib.run_tournee(
    ..., sort_mode="etablissement", layout=layout
)
```

Tests : `SortModeTests`, `LayoutTests`, `DbLayoutTests` et
`TourneeSortCliTests` dans `tools/pronote/test_tournee.py`, plus les tests de
la page PretGo (priorité base > fichier, import/export, repli).

### D'où viennent les retards ?

Les prêts de matériel du fablab sont gérés par **PretGo**, pas par Fabtrack.
Fabtrack gère les machines, les consommations et les missions ; PretGo stocke
les prêts dans sa base SQLite. La tournée lit donc la même base que PretGo,
en mode SQLite **`mode=ro`** (lecture seule) : aucune ligne n'est modifiée.

La base est cherchée automatiquement :

1. variable `PRETGO_DB_PATH` (chemin complet du fichier) ;
2. variable `PRETGO_DB` (même chose) ;
3. variable `PRETGO_DATA_PATH` (dossier contenant `gestion_prets.db`) ;
4. `PretGo/data/gestion_prets.db` ;
5. `PretGo/docker-data/data/gestion_prets.db` (installation Docker).

Pour forcer un fichier :

```powershell
python tools\pronote\tournee.py --db PretGo\data\gestion_prets.db
```

### Utiliser la sauvegarde `.pretgo` de PretGo

Le moyen le plus simple est de télécharger la sauvegarde depuis PretGo :

1. dans PretGo, ouvrir **Administration > Sauvegarde & Restauration** ;
2. cliquer sur **Télécharger la sauvegarde** ;
3. lancer la tournée sur le fichier téléchargé, sans le décompresser :

```powershell
python tools\pronote\tournee.py --backup "C:\Users\vous\Downloads\PretGo_auto_20261205_232100.pretgo"
```

`--pretgo` est un alias de `--backup`. Ces options sont incompatibles avec
`--db` et `--file`.

Le fichier `.pretgo` est une **archive ZIP**, pas une base SQLite brute. La
structure produite par PretGo est la suivante :

```text
gestion_prets.db                 <- base SQLite à la racine
uploads/materiel/<images>        <- images, ignorées par la tournée
documents/<documents>            <- documents, ignorés par la tournée
```

La tournée extrait **uniquement** `gestion_prets.db` dans un dossier
temporaire, l'ouvre en lecture seule, puis supprime ce dossier, même si la
lecture échoue. L'archive d'origine n'est jamais modifiée et les images ou
documents ne sont jamais extraits. Une archive sans `gestion_prets.db`, une
archive corrompue ou un chemin d'archive invalide est refusé avec un message
explicite ; les entrées `..` ou absolues de l'archive ne peuvent pas servir de
chemin d'extraction.

Un prêt est considéré en retard comme dans PretGo :

- le prêt n'est pas encore rendu (`prets.retour_confirme = 0`) ;
- son échéance est dépassée. L'échéance vient de `date_retour_prevue` si elle
  existe, sinon de la durée du prêt (`duree_pret_heures` ou
  `duree_pret_jours`), sinon des réglages `duree_alerte_defaut` et
  `duree_alerte_unite` ;
- le matériel affiché est la description des objets de `pret_materiels` qui ne
  sont pas rendus. Si aucun objet détaillé n'existe, le script utilise
  `descriptif_objets`. Un prêt dont tous les objets ont été rendus disparaît,
  même si la fiche parent est encore ouverte.

### Commande normale (vraie base PretGo)

Depuis la racine du dépôt, avec le `.env` Pronote déjà configuré :

```powershell
python tools\pronote\tournee.py
```

Par défaut, la sortie est **une ligne par personne**, sans matière, sans nom de
professeur et sans écho Pronote. On garde l'heure, la salle et le matériel :

```text
Tournée du lundi 07/12/2026 — 4 enregistrements en retard
Instant : 10:30
=========================================================

Tournée (1) :
10:15-11:10 | Salle : L120 | DUPONT Marie (506) | Matériel : Ordinateur portable

Hors tournée — pause (1) :
12:05-13:00 | ROUSSEAU Emma (805) | Matériel : Enceinte

Hors tournée — EPS (1) :
10:15-12:05 | PETIT Hugo (713) | Matériel : Chargeur

Personnel (1) :
DUPONT Daniel (Professeur) | Matériel : Routeur

Requêtes Pronote : 6
```

Pour le debug, `--verbose` réaffiche la matière, le professeur, la fonction
complète, le nom Pronote et regroupe à nouveau par créneau/salle :

```text
Tournée du lundi 07/12/2026 — 4 enregistrements en retard
Instant : 10:30
=========================================================

Tournée (1) :
10:15-11:10  Salle : L120
  - DUPONT Marie (506) | SC. ECONO.& SOCIALES | M. X | Matériel : Ordinateur portable

Hors tournée — pause (1) :
  - ROUSSEAU Emma (805) | 12:05-13:00 | PAUSE MERIDIENNE | professeur inconnu | Matériel : Enceinte

Hors tournée — EPS (1) :
  - PETIT Hugo (713) | 10:15-12:05 | ED.PHYSIQUE & SPORT. | M. GOMES K. | Matériel : Chargeur

Personnel (1) :
  - DUPONT Daniel (Professeur) | Pronote : M. DUPONT D. | Matériel : Routeur

Requêtes Pronote : 6
```

Les noms ci-dessus sont fictifs. Sur la vraie sauvegarde du 06/12/2026
(9 retards), le tri réel donne : **2 élèves dans la tournée, 1 pause, 3 EPS,
3 personnels, 0 à vérifier, 11 requêtes Pronote**.

Exemples réels anonymisés de la rubrique Personnel :

- `M. DUPONT D.` dans `listeProfesseurs` → `DUPONT Daniel (Professeur)` ;
- `Mme LEFEBVRE Johanna`, fonction `Chef d'établissement adjoint` dans
  l'onglet 131 → `LEFEBVRE Johanna (Personnel de direction)` en mode court ;
  `--verbose` et le JSON gardent la fonction exacte ;
- une ressource de l'onglet 131 sans fonction → `Personnel` (repli).

La ligne `Requêtes Pronote` est une estimation du nombre d'appels de liste,
d'emploi du temps et de personnels effectués. Elle ne compte pas la connexion
elle-même.

### Tester sans base réelle : `--file`

Le fichier `exemple_retards.csv` contient des noms fictifs. Format attendu :

```text
nom;prenom;classe;materiel;date de prêt
DUPONT;Marie;501;Ordinateur portable;2026-11-24
MARTIN;Paul;502;Arduino Uno;2026-11-28
```

Les séparateurs `;`, tabulation et `,` sont acceptés. Les en-têtes accentués
sont normalisés. Les colonnes obligatoires sont `nom`, `prénom`, `classe`,
`matériel` et `date de prêt` ; les noms `date_pret` et `date_emprunt` sont
acceptés en repli. Deux lignes du même élève sont regroupées, avec la somme de
leur matériel.

```powershell
python tools\pronote\tournee.py --file tools\pronote\exemple_retards.csv
```

Le fichier CSV ne remplace pas la base : il sert à tester la mise en page et la
recherche Pronote sans toucher aux vrais prêts. Avec ce mode, aucune base
PretGo n'est ouverte.

### Options utiles

```powershell
# Sortie JSON pour FabBoard
python tools\pronote\tournee.py --json

# Sortie texte détaillée pour le debug
python tools\pronote\tournee.py --verbose

# Simuler une autre date ou une autre heure
python tools\pronote\tournee.py --date 2026-12-07 --at 10:30

# Ne traiter que 10 élèves (défaut : tous, plafond de sécurité 150)
python tools\pronote\tournee.py --limit 10

# Tout traiter, sans plafond
python tools\pronote\tournee.py --limit 0

# Forcer la base
python tools\pronote\tournee.py --db PretGo\data\gestion_prets.db

# Lire directement une sauvegarde téléchargée depuis PretGo
python tools\pronote\tournee.py --backup "C:\Users\vous\Downloads\PretGo_auto_20261205_232100.pretgo"
```

Le JSON contient `date`, `at`, `count`, `total`, `truncated`, `tournee_count`,
`stops`, `pause`, `eps`, `personnel`, `no_course`, `unresolved` et
`pronote_requests`. Chaque élève a son nom, sa classe, son matériel, ses dates
de prêt, son état, puis la matière, le professeur, la salle et les horaires
quand un cours a été trouvé. Une ligne personnel porte aussi `personnel` (nom
Pronote), `personnel_type` (catégorie normalisée : `professeur`,
`personnel_de_direction`, `vie_scolaire`, `aesh`, `agent`, `personnel`…),
`personnel_label` (libellé lisible), `personnel_kind` (ancienne catégorie large
`professeur`/`personnel`, conservée pour compatibilité) et `personnel_fonction`
(libellé exact Pronote, seulement s'il est présent). La simplification de la
sortie texte ne touche pas le JSON : il garde tous les champs, y compris la
matière, le professeur, la salle, les horaires et la fonction exacte. Aucun
identifiant Pronote ni aucune donnée personnelle inutile n'est exporté.

### Champs Pronote réellement observés pour classer une personne

Avec le compte vie scolaire du lycée, deux listes seulement sont accessibles :

| Liste | Champs observés | Usage |
|---|---|---|
| `listeProfesseurs` (déjà chargé à la connexion) | `L` (civilité, nom, initiale), `N` (identifiant), `G=3`, `P` (ordre), `listeClasses` (identifiants de classes) | `G=3` confirme **Professeur**. Aucune matière, aucun service, aucun profil dans cette liste. |
| `ListeRessourcesPourCommunication`, onglet 131, `G=34` | `L`, `N`, `G=34`, `P`, `fonction` (`_T=24`, `V.L` = libellé exact, `V.N` = identifiant), `email`, `avecDiscussion` | `fonction.V.L` est la seule classification précise : `Chef d'établissement adjoint`, `CPE`, `AESH`, `intendance`, `Service Général`… |

`G` est un type large (3 = professeur, 34 = personnel) ; `P` est un ordre
d'affichage et ne doit pas servir de catégorie. `PageEquipePedagogique`
(onglet 37) est refusée à ce compte (« Action not permitted »), donc aucune
matière ni service d'enseignement n'est disponible par cette voie. Les
catégories sont déduites uniquement de `G=3` et de `fonction.V.L`, jamais du
nom ni d'une supposition.

### Ordre de priorité des catégories

1. **Fonction explicite de l'onglet 131**, si elle est reconnue : direction,
inspection, vie scolaire, AESH, santé, psychologue, documentaliste, secrétariat,
gestion, intendance, laboratoire, informatique, maintenance, cuisine,
magasinage, agent. C'est la donnée la plus précise.
2. **`listeProfesseurs` avec `G=3`** : `Professeur`.
3. **Repli `Personnel`** quand la fonction est absente ou inconnue. Une
fonction vide ou inconnue ne remplace jamais une catégorie déjà connue.

Quand la même personne apparaît dans les deux listes, les libellés sont
fusionnés (par exemple `M. MARTIN E.` et `M. MARTIN Eric`). La catégorie de
plus haute priorité gagne, et une seule ligne est produite. `personnel_kind`
conserve l'ancienne valeur large (`professeur` ou `personnel`).

### Coût en requêtes Pronote

Le script est conçu pour un compte lent :

- **une liste de classe** (`ListeRessources`, onglet 105) par classe, pas par
  élève ;
- **un emploi du temps** (`PageEmploiDuTemps`) par classe, réutilisé pour tous
  les élèves de cette classe ;
- **une liste de personnels** (`ListeRessourcesPourCommunication`, onglet 131,
  `G=34`) au maximum une fois par exécution, et seulement si au moins un retard
  n'a pas de classe. Les professeurs viennent de `listeProfesseurs`, déjà
  chargé à la connexion ; cette liste de personnels compte pour une requête ;
- **tous les retards par défaut**, plafonnés à `SAFETY_LIMIT = 150` élèves
  (`DEFAULT_LIMIT` dans `PretGo/tournee_lib.py`). `--limit N` force une valeur
  plus basse et `--limit 0` demande explicitement la liste complète, sans
  plafond.

Ordre de grandeur, dans le pire cas où chaque élève est dans une classe
 différente (une liste et un emploi du temps par classe) :

| Élèves traités | Requêtes Pronote (hors connexion) |
|---|---|
| 25 | ~50 |
| 50 | ~100 |
| 150 (plafond) | ~300 |

En pratique, plusieurs élèves partagent une classe : le coût plafonne donc au
nombre de classes distinctes, pas au nombre d'élèves. Avec 40 classes, 25, 50
ou 150 élèves coûtent tous au plus ~80 requêtes ; la vraie sauvegarde du
06/12/2026 (9 retards) en demandait 11. Si l'onglet 60 est vide, chaque classe
peut coûter jusqu'à 6 tentatives d'emploi du temps au lieu d'une.

Quand l'onglet 60 répond, le coût normal est donc d'environ **1 liste + 1 EDT
par classe**, plus la connexion. Si l'onglet 60 est vide, `whereis.py` essaie
les onglets 16 et 171 et les deux formes de dates : jusqu'à **6 tentatives EDT
par classe** avant de conclure. C'est pour cette raison que le cache par classe
est important.

### Règles de tri et cas signalés

La tournée ne contient que les cours où l'élève est réellement et où on peut
aller le chercher. Les pauses et l'EPS sortent dans deux rubriques séparées ;
les fiches sans classe sont rapprochées des professeurs et personnels Pronote.

- **sélection** : quand il faut couper (plafond de sécurité de 150 élèves ou
  `--limit N`), ce sont les **retards les plus longs** qui restent, puis les
  prêts les plus anciens (`overdue_hours`, puis `dates_pret`). Ce tri ne sert
  qu'à choisir qui entre : l'affichage reste groupé par créneau, puis salle,
  puis nom dans chaque arrêt. La sortie texte et le JSON signalent la coupe
  (`Sélection : 25 élèves sur 40 retards, les plus anciens d'abord.` et
  `truncated: true` avec `count` / `total` cohérents) ;
- **classe** : le code demandé doit correspondre **exactement** à un libellé de
  classe Pronote, à la casse et aux espaces près. Aucun préfixe, sous-chaîne ni
  similarité n'est accepté. Si plusieurs classes portent exactement le même
  code, le script le signale et ne choisit pas. Si aucune ne correspond, il
  affiche « classe introuvable » avec le code demandé, sans suggestion ;
- **élève introuvable** dans la classe : le script ne devine pas, il propose
  seulement des noms qui ont exactement le même nom de famille, au maximum 3,
  et jamais comme choix automatique. Seul un nom complet exact et unique peut
  être placé dans un cours ;
- **sans classe** : si la fiche PretGo n'a pas de classe exploitable, le nom
  est cherché dans les professeurs (`listeProfesseurs`, déjà chargé à la
  connexion) et les personnels (`ListeRessourcesPourCommunication`, onglet
  131, `G=34`). Un nom de famille exact avec initiale (ou prénom) cohérente
  donne une ligne **Personnel** avec le nom Pronote et le matériel ; ce n'est
  plus une erreur. « À vérifier » ne reste que si aucun nom ne correspond, ou
  si plusieurs personnels différents sont ambigus ;
- **pause** : les libellés `PAUSE MERIDIENNE`, `PAUSE`, `REPAS`,
  `INTERCLASSE`, `CANTINE`, `DEJEUNER`, `DINER`, `TEMPS LIBRE` ne sont pas des
  cours. Ils vont dans « Hors tournée — pause », avec l'heure. La liste
  `PAUSE_LABELS` est en haut de `PretGo/tournee_lib.py`, facile à compléter ;
- **EPS** : `ED.PHYSIQUE & SPORT.`, `ED PHYSIQUE`, `EDUCATION PHYSIQUE` et
  `EPS` vont dans « Hors tournée — EPS », avec l'heure et le professeur.
  Aucun gymnase n'est deviné ; les listes `EPS_LABELS` et `PAUSE_LABELS` sont
  volontairement simples ;
- **homonymes** : si deux élèves de la même classe correspondent, aucun n'est
  choisi ; les candidats exacts sont affichés, au maximum 3 ;
- **aucun cours aujourd'hui** : l'élève apparaît dans « Sans cours », avec son
  matériel, mais sans faux créneau.

### Limites de la tournée

- L'emploi du temps est lu **une fois par classe** et appliqué à tous ses
  élèves. Les groupes et options qui changent l'emploi du temps d'un élève à
  l'intérieur d'une même classe ne sont donc pas distingués. C'est le prix du
  cache qui évite 30 requêtes identiques.
- Le script ne remplace pas une vérification humaine : un cours annulé, une
  salle changée ou un élève absent peut modifier la tournée.
- Il ne fait aucune écriture dans Pronote ni dans PretGo, et ne crée aucun
  prêt, retour ou commentaire.

### Tester la résolution des classes et des élèves

```powershell
python tools\pronote\test_tournee.py -v
```

Ce test reproduit notamment le cas `999` : une classe inexistante ne doit
jamais être rapprochée d'une classe `919A`, ni produire de suggestion.

Il couvre aussi la pause, l'EPS, un professeur reconnu, un personnel de
direction reconnu, un personnel sans fonction (repli), une personne présente
dans les deux listes et un nom réellement inconnu : aucun ne doit apparaître
dans la tournée, chacun doit atterrir dans sa rubrique. Les tests de sortie
vérifient la ligne courte (heure, salle, nom, matériel), l'absence de matière,
de professeur et d'écho Pronote, puis le retour de ces détails avec
`--verbose`.

Les tests directs du module vérifient en plus :

- `run_tournee` renvoie bien une entrée de tournée, une pause, une EPS et un
  personnel dans les bonnes listes, avec `count`, `total`, `tournee_count` et
  `pronote_requests` justes ;
- le module n'écrit rien sur `stdout`/`stderr` ;
- une base PretGo est ouverte avec `mode=ro`, et son contenu comme sa date de
  modification restent identiques après lecture.

---

## 5. Si le mot de passe direct est refusé : QR code ou jeton

C'est une solution de repli. Le mode mot de passe suffit pour le premier test.

### Option A — QR code du client desktop

1. Dans le client desktop Pronote, génère un QR code de connexion mobile.
2. Scanne-le avec un lecteur de QR code sur ton téléphone : tu obtiens un JSON
   avec `login`, `jeton` et `url`.
3. Colle ce JSON **sur une seule ligne** dans `.env`, entre apostrophes :

```dotenv
PRONOTE_QR_JSON='{"login":"...","jeton":"...","url":"https://.../pronote/eleve.html"}'
PRONOTE_PIN=1234
PRONOTE_UUID=fabsuite-diagnostic-001
```

Le PIN est le code à **4 chiffres** défini lors de la création du QR code.
Le QR code expire en **10 minutes** : fais l'opération rapidement.

Puis :

```powershell
python tools\pronote\probe.py --mode qrcode --save-credentials tools\pronote\credentials.json
```

Le script ne les affiche pas, mais écrit les identifiants de session dans
`tools\pronote\credentials.json`. Ce fichier est ignoré par git et ne doit jamais
être partagé.

### Option B — réutiliser le jeton

Après un premier login QR, le script peut sauvegarder un jeton dans
`tools\pronote\credentials.json`. Pour les essais suivants, ajoute dans `.env` :

```dotenv
PRONOTE_CREDENTIALS_FILE=credentials.json
```

Un chemin relatif est résolu depuis `tools\pronote\`. Le fichier produit par
`--save-credentials tools\pronote\credentials.json` convient.

Puis relance simplement :

```powershell
python tools\pronote\probe.py
```

Le jeton **change à chaque connexion** : le script met le fichier à jour tout seul.
Sans ce fichier, un ancien jeton ne fonctionnera plus.

Si tu préfères mettre le jeton directement dans `.env` :

```dotenv
PRONOTE_URL=https://<id>.index-education.net/pronote/eleve.html
PRONOTE_TOKEN_LOGIN=le_champ_username_exporte
PRONOTE_TOKEN=le_champ_password_exporte
PRONOTE_UUID=fabsuite-diagnostic-001
```

`PRONOTE_TOKEN_LOGIN` n'est **pas** ton identifiant habituel : c'est la valeur
`username` du JSON exporté par `qrcode_login`.

---

## 6. Ce que je dois recevoir en retour

Pour `whereis.py`, la sortie utile est simplement le bloc commençant par
`Instant : ...`, avec les noms masqués si besoin. Pour `probe.py`, copie **toute
la sortie du terminal**, de :

```text
=== Diagnostic Pronote / pronotepy ===
```

jusqu'à :

```text
=== Fin du diagnostic ===
```

Tu peux masquer :

- les noms et prénoms des élèves ;
- le nom de l'établissement si tu préfères ;
- toute donnée personnelle inutile.

Ne m'envoie **jamais** :

- le contenu de `.env` ;
- ton mot de passe ou ton jeton ;
- le fichier `credentials.json`.

Le script n'affiche jamais ces secrets. Si une erreur parle de mot de passe, donne
seulement le **type d'erreur** et le message, pas la valeur.

### À quoi ressemble une sortie utile

Exemple fictif :

```text
=== Diagnostic Pronote / pronotepy ===
pronotepy : 2.15.7
Mode de connexion : mot de passe direct
Espace vise : espace vie scolaire
URL : https://0123456a.index-education.net/pronote/viescolaire.html
Date du diagnostic : 05/12/2026

Connexion en cours...

[OK] Connexion etablie.

--- 1. Compte reconnu ---
  Espace utilise : espace vie scolaire (VieScolaireClient)
  Nom : ...
  Etablissement : ...
  Classe : (non fourni)
  Type de ressource Pronote (G) : 3 (professeur/personnel)
  Version Pronote : 2026.x
...
--- 3. Classes / eleves accessibles ---
  12 classe(s) accessible(s) :
  - 2nde A
  - 2nde B
...
--- 4. Emploi du temps du compte (jour demande) ---
  Non expose par pronotepy pour cet espace.
...
--- 5. Eleve demande ---
  Trouve : ELEVE Exemple (2nde A)
  Source : viescolaire

  [!] Emploi du temps d'un AUTRE eleve : tentative experimentale.
  ...
```

Une sortie qui s'arrête sur `[ECHEC]` est **aussi utile** : elle dit exactement ce qui
bloque.

---

## 7. Erreurs fréquentes

| Message | Ce que ça veut dire | Quoi faire |
|---|---|---|
| `PRONOTE_PASSWORD est absent ou vide` | Le `.env` n'est pas rempli ou n'est pas au bon endroit. | Vérifie `tools\pronote\.env`, pas un autre fichier. |
| `CryptoError` | Mot de passe refusé, ou mot de passe ENT utilisé à la place. | Utilise le mot de passe Pronote direct. |
| `ENTLoginError` | Pronote renvoie vers Mon Bureau Numérique. | Utilise l'URL directe avec `?login=true`, ou le mode QR. |
| `Espace Pronote non gere` | L'URL pointe vers `professeur.html`, `administratif.html` ou une page inconnue. | Pour la direction, utilise `mobile.direction.html` et `PRONOTE_SPACE=direction`. |
| `Mauvais type d'espace pour la direction mobile` | La page annonce `a=16` (direction desktop) au lieu de `a=17`. | Utilise `mobile.direction.html` : le script normalise `direction.html`. |
| `Page mobile.direction.html lue, mais initialisation Pronote echouee` | La page est correcte, mais la version Pronote ne repond pas au handshake attendu. | Envoie la sortie : c'est un probleme de version ou de page, pas de mot de passe. |
| `Could not follow path ('estResponsable',)` | Le serveur ne renvoie pas `estResponsable` dans les classes vie scolaire, alors que pronotepy 2.15.7 l'exige. | Le correctif local `pronotepy_compat.py` doit être actif ; relance et vérifie la ligne « Correctif local pronotepy actif ». |
| `Could not follow path ('sexe',)` ou un autre champ `Student` (`entree`, `neLe`, `listeProjets`, `nom`, `prenoms`) | Une classe renvoie une fiche élève incomplète ; pronotepy 2.15.7 lit ces champs en mode strict. Ce n'est **pas** un refus de droit. | Le correctif local ajoute le champ manquant, journalise le chemin exact et poursuit. Vérifie la ligne « champ Student absent » dans le journal ; transmets-la si un autre champ apparaît. |
| `La page a ete redirigee vers l'ENT` | Le serveur exige Mon Bureau Numérique. | Le diagnostic s'arrête : aucun contournement ENT n'est tenté. |
| `double authentification` | Le compte direction demande un PIN ou l'enregistrement d'un appareil. | Le diagnostic ne fait aucune écriture : fais valider l'appareil dans le client officiel, puis relance. |
| `ParsingError` | La page ou la version de Pronote n'est pas gérée. | Envoie la sortie : c'est une information de diagnostic. |
| `ModuleNotFoundError: pronotepy` | La dépendance n'est pas installée. | Relance `python -m pip install -r tools\pronote\requirements.txt`. |
| `Aucun eleve trouve` | Nom mal orthographié, ou classes non accessibles. | Vérifie l'orthographe ; sinon le compte n'a pas les droits. |
| `pycryptodome` ne s'installe pas | Souci de compilation sous Windows. | Utilise Python 3.12/3.13 64 bits, puis réessaie. |

---

## 8. Limites connues

- `pronotepy` est en **maintenance** : les comptes élève sont bien couverts, les
  comptes parent et vie scolaire partiellement, les comptes professeur très
  partiellement. La direction n'est **pas** couverte par ses classes de compte ;
  ce diagnostic utilise son transport bas niveau et des requêtes direction.
- L'emploi du temps d'un **autre élève** n'est pas une fonction officielle de
  `pronotepy`. `whereis.py` utilise la requête interne `PageEmploiDuTemps`
  onglet **60** (le seul qui répond sur notre serveur), avec repli sur les
  onglets 16 et 171 ; elle peut être refusée selon les droits.
- `whereis.py` n'a pas été exécuté sur le serveur de l'établissement depuis ce
  dépôt : le `.env` et les secrets restent locaux. Le debug réel du 05/12/2026 a
  confirmé l'onglet 60, les 36/29/31 cours et l'absence de tri de `ListeCours` ;
  il reste à valider la sortie normale et le calcul de fin sur un élève réel.
- En direction, l'onglet emploi du temps 60 est documenté par Blocksnote et le
  roster `ListeRessources` 105 par pronotepy, mais pas par la documentation
  officielle. Le menu (`PageMenus` 10) n'est pas prouvé pour la direction : il
  est tenté en repli et peut être refusé.
- En vie scolaire, `PageMenus` onglet 10 fonctionne depuis que le droit
  « consulter le menu » a été accordé au compte du dépôt ; voir la section
  8 bis pour le test réel du 06/12/2026.
- Le correctif de compatibilité couvre `estResponsable` sur les classes et
  les champs obligatoires de `Student` (`sexe`, `entree`, `neLe`,
  `listeProjets`, `nom`, `prenoms`). Il ne transforme pas pronotepy en client
  direction et ne rend pas tolérant un champ inconnu qui apparaîtrait plus
  loin : dans ce cas, la classe est nommée dans le journal avec le chemin
  exact, sans faire tomber les autres classes.
- Le script ne gère pas l'ENT. Si Pronote exige l'ENT, le diagnostic direction
  s'arrête avec un message explicite ; le QR/jeton reste disponible pour les
  espaces élève/parent/vie scolaire, pas pour la direction.
- Le script ne fait pas de cache et ne tourne pas en permanence : c'est un test
  ponctuel.

### Correctif local `estResponsable` et champs `Student`

Certaines instances Pronote 2026.x ne renvoient pas le champ `estResponsable`
dans la liste des classes d'un compte vie scolaire, ni certains champs
obligatoires d'une fiche élève. `pronotepy` 2.15.7 les lit en mode strict et
lève alors, par exemple :

```text
ParsingError: Could not follow path ('estResponsable',)
ParsingError: Could not follow path ('sexe',)
```

Le second cas a été observé le 07/12/2026 dans PretGo → Annuaire et Pronote :
seule la classe **507** échouait, avec `Could not follow path` ; le message
affiché accusait à tort un défaut de droits. `Class.students()` construisait
un `Student` strict pour chaque élève. La lecture de l'annuaire passe
désormais par la même route brute que la tournée (`ListeRessources` onglet 105,
JSON non typé), et la compatibilité pronotepy est étendue en secours.

Le `master` du dépôt pronotepy et les PR consultées au 05/12/2026 gardent encore
ces lectures strictes ; il n'y a donc pas de commit amont à épingler. Le dossier
contient un petit module local, `pronotepy_compat.py`, importé automatiquement
par `probe.py` avant la connexion. Il copie le dictionnaire d'entrée et :

- ajoute `estResponsable=False` **uniquement** si le champ manque ;
- ajoute une valeur neutre au champ `Student` absent (`sexe` vide,
  `listeProjets` vide, `nom`/`prenoms` dérivés de `L`) ; pour `entree` et
  `neLe`, une date technique permet le parsing puis est remise à `None` après
  l'initialisation, afin de ne jamais inventer une date réelle ;
- journalise `repr(exc)`, le chemin `ParsingError.path` et la traceback, puis
  relance la construction.

Il ne modifie pas la réponse du serveur et ne touche à aucune donnée scolaire.

Le script affiche au démarrage :

```text
[i] Correctif local pronotepy actif : estResponsable absent dans les classes vie scolaire -> False ; champs Student obligatoires absents (sexe, entree, neLe, listeProjets) -> valeur neutre, sans inventer de date.
```

À retirer le jour où `StudentClass.__init__` et `Student.__init__` de la version
pronotepy installée utilisent `default=` ou `strict=False` pour ces champs, ou
si la version minimale de `requirements.txt` contient ce correctif.

### Cas 507 : diagnostic et garde-fou

Dans PretGo, un échec de lecture d'une classe est maintenant isolé :

- la classe est journalisée avec `repr(exc)`, le chemin du champ et la
traceback, puis les autres classes continuent ;
- si aucune classe n'a pu être lue, le message distingue un vrai refus de
droit (`annuaire_refuse`) d'une réponse Pronote inattendue
  (`annuaire_inattendu`, qui nomme la classe et l'erreur réelle) ;
- si une seule classe échoue, le diff est **refusé** : aucune désactivation
  n'est proposée pour ses élèves, et l'interface liste les classes concernées.

Le champ exact manquant sur le serveur de l'établissement ne peut pas être
connu sans la traceback réelle : la ligne « classe 507 illisible (repr=...,
champ=..., droits=False) » la donnera au prochain clic sur « Recalculer le
diff ».

### Alternatives si `pronotepy` ne suffit pas

- **Pawnote** (TypeScript/JavaScript) : <https://github.com/LiterateInk/Pawnote>
- **Blocksnote** (TypeScript/JavaScript) : <https://github.com/BlocksHub/Blocksnote>
- **Papillon** (application open source) : <https://github.com/PapillonApp/Papillon>
- `pronotepy` : <https://github.com/bain3/pronotepy>

Ces projets sont non officiels et ne sont pas affiliés à Index Éducation.

### Ce que la recherche a établi (05/12/2026)

**Vérifié dans le code ou dans les pages publiques :**

- `direction.html` expose `a=16` ; `mobile.direction.html` expose `a=17`.
- `InfoMobileApp.json` annonce l'« Espace Direction » avec `genreEspace=17` et
  l'URL `mobile.direction.html`.
- Blocksnote définit `ADMINISTRATOR = 17`, un `AdministratorAuthenticator`, et
  utilise l'onglet 60 pour `PageEmploiDuTemps` et les classes de
  `ParametresUtilisateur`.
- `pronotepy` documente `ListeRessources` onglet 105 et `PageMenus` onglet 10,
  mais ne fournit aucune classe de compte direction.
- Dans `pronotepy` 2.15.7, `StudentClass.__init__` lit `estResponsable` en mode
  strict ; le `master` consulté le 05/12/2026 fait encore de même, et aucune
  issue ou PR ne mentionne ce champ. D'où le correctif local.
- Pawnote-LTS ne connaît que les types élève, parent et professeur ; Papillon
  force un compte élève ; les serveurs MCP `HAL-XP/mcp-pronotes` et
  `thomasgreissler/pronote-mcp` utilisent les clients `pronotepy` élève/parent.
  Aucun ne fournit de client direction prêt à l'emploi.

**Supposé ou non validé pour notre établissement :**

- L'onglet 60, le roster 105 et le menu 10 peuvent être refusés selon les droits
  du compte direction.
- Le menu de la cantine n'est pas prouvé pour la direction ; c'est un essai avec
  repli, pas une garantie.
- La connexion directe par mot de passe est implémentée, mais aucun test réel
  n'a été fait sur notre Pronote. Si l'ENT impose son passage, le script le dit
  et s'arrête.

Sources principales :

- <https://github.com/bain3/pronotepy/blob/master/PRONOTE%20protocol.md>
- <https://github.com/BlocksHub/Blocksnote/blob/main/src/types/authentication.ts>
- <https://github.com/BlocksHub/Blocksnote/blob/main/src/structures/authentication/AdministratorAuthenticator.ts>
- <https://github.com/BlocksHub/Blocksnote/blob/main/src/routes/PageEmploiDuTemps/Common.ts>
- <https://github.com/BlocksHub/Pawnote-LTS/blob/main/src/models/account-kind.ts>
- <https://github.com/BlocksHub/Pawnote-LTS/blob/main/src/api/menus.ts>
- <https://github.com/PapillonApp/Papillon/blob/dev/app/%28onboarding%29/services/pronote/browser.tsx>
- <https://github.com/HAL-XP/mcp-pronotes/blob/master/server.py>
- <https://github.com/thomasgreissler/pronote-mcp/blob/main/src/pronote_mcp/client.py>

---

## 8 bis. Menu de la semaine — étude de faisabilité (06/12/2026)

**Verdict : faisable et lisible en lecture seule.** Depuis que le compte vie
scolaire du `.env` a reçu le droit « consulter le menu », `PageMenus` renvoie
les menus réels. Aucun espace « Restauration » séparé n'est nécessaire :
`InfoMobileApp.json` n'annonce toujours que les six espaces habituels.

### Structure réellement observée

Requête : `PageMenus`, onglet `10`, payload
`{"date": {"_T": 7, "V": "07/12/2026 0:0:0"}}`.

`dataSec.data` contient :

- `AvecRepasMidi` et `AvecRepasSoir` (`true` sur cette instance) ;
- `ListeAllergenes` : liste de référence des 14 allergènes ;
- `Listelabels` : liste de référence des labels qualité ;
- `DomaineDePresence` : ici `"[1..6,11..15]"` ;
- `ListeJours[]` : 5 jours (lundi → vendredi).

Chaque jour (`Date`, `ListeRepas[]`) contient un ou deux repas :

- repas : `L` (`DÉJEUNER` / `DÎNER`), `G` (`0` midi, `1` soir),
  `ListePlats[]` ;
- plat : `G` (`0` entrée, `1` plat, `2` accompagnement, `3` boisson,
  `4` dessert, `5` fromage), `ListeAliments[]` ;
- aliment : `L` (nom), `N`, `listeLabelsAlimentaires[]` et
  `listeAllergenesAlimentaire[]`.

Les labels qualité et les allergènes sont **deux champs distincts**. Les labels
observés sont par exemple « Issu de l'Agriculture Biologique », « Fait maison -
Recette du chef », « Produits locaux ». Les allergènes observés sont
« Arachides », « Soja », « Moutarde », « Lait ». Les lignes non renseignées
renvoient des listes vides.

Exemple réel et non nominatif, déjeuner du lundi 07/12/2026 :

```text
Entrée          : salades composées, charcuterie, crudités ;
                  entrées variées (bar à salades) — allergènes : arachides, soja, moutarde
Plat            : steak haché bourguignon ; OU poisson/œuf, OU préparation vegan
Accompagnement  : frites ; poêlée d'antan
Fromage         : 1 fromage au choix ou 1 yaourt — allergène : lait
Dessert         : 1 dessert au choix + 1 fruit
Dîner           : poisson à la bordelaise ; semoule (AB) ; julienne de légumes ;
                  fromage ou yaourt ; dessert au choix + fruit
```

### Étendue publiée

- Semaine courante (lundi **30/11/2026**) : publiée, 5 jours, 10 repas.
- Semaine du **07/12/2026** : publiée, 5 jours, 10 repas.
- Semaines suivantes (14/12, 21/12, 28/12) : vides.
- Après les vacances, 04/01, 11/01, 18/01, 25/01 et 01/02/2027 sont aussi
  vides. L'horizon publié est donc d'**une seule semaine à l'avance**.
- En arrière : 23/11, 16/11 et 09/11 sont publiées ; 02/11 et les semaines
  précédentes testées sont vides. L'historique immédiat existe, mais l'outil
  n'a pas besoin de le parcourir.

Une requête couvre **une semaine** (date d'un lundi). Pour un calendrier, il
faut une requête par semaine.

### `PageAccueil` et espaces

`PageAccueil` (onglet `7`) avec `menuDeLaCantine` renvoie maintenant le menu du
jour : 2 repas (déjeuner, dîner), 5 catégories de plats par repas. C'est un
repli valable, mais `PageMenus` reste la source complète pour la semaine.

`InfoMobileApp.json` n'expose toujours **aucun espace Restauration** : le menu
est une autorisation du compte, pas un espace Pronote séparé.

### `whereis.py --menu`

La commande utilise déjà `PageMenus` (onglet 10). Elle distingue maintenant un
refus de droits Pronote (`dataSec.Signature.Erreur` + `MessageErreur`) d'un
menu réellement vide : le message du serveur est remonté sur stderr au lieu de
« aucun menu retourné ». Essai réel sur lundi 07/12/2026 : 2 repas, 5 catégories
de plats par repas.

### API PretGo pour FabBoard (implémentée)

La lecture validée de `PageMenus` a été portée dans **PretGo**, qui devient le
seul propriétaire de la connexion Pronote. `whereis.py --menu` reste l'outil de
diagnostic ; **FabBoard sera le premier consommateur** des endpoints suivants.

| Endpoint | Paramètres | Contenu |
|---|---|---|
| `GET /api/fabsuite/tournee` | `date`, `time`, `tri` (optionnels) | tournée du jour au format `report_to_dict`, avec `sort_mode` |
| `GET /api/fabsuite/menus` | aucun | semaine en cours : jours, midi/soir, catégories, allergènes, labels qualité |

Accès réservé aux applications de la suite avec le jeton partagé
`PRETGO_API_TOKEN`, en `Authorization: Bearer <jeton>` ou
`X-FabSuite-Token: <jeton>`. Sans jeton configuré : `503 api_not_configured` ;
jeton absent ou faux : `401 unauthorized`. Aucun mot de passe Pronote n'est
renvoyé.

```bash
curl -s -H "Authorization: Bearer $PRETGO_API_TOKEN" \
  "http://localhost:5000/api/fabsuite/menus"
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

**Cache.** Une seule requête `PageMenus` par semaine : clé = lundi de la
semaine courante, résultat gardé 7 jours. Aucun appel pour la semaine suivante
(un `?week=` est ignoré) ; une semaine vide reste un `200` avec `days: []`.
Les erreurs de menus sont gardées 30 secondes. La tournée garde son cache de
5 minutes (date + heure).

**Erreurs JSON** `{"error": "…", "code": "…"}` : `401 unauthorized`,
`403 menu_forbidden` (droit « consulter le menu » manquant, message Pronote
conservé), `502 pronote_invalid_response`, `503 api_not_configured`,
`503 pronote_unavailable`, `503 menus_unavailable`, `503 tournee_unavailable`.
Pronote injoignable ou droit manquant ne bloque jamais le reste de PretGo.

Détails d'implémentation et exemples complets : `PretGo/README.md`, section
« API inter-apps Pronote (lecture seule) » (`pronote_menus.py`,
`menus_service.py`, `routes/api_pronote.py`).

### Reste à vérifier à la main

- Confirmer avec l'intendance le rythme de publication (une semaine à l'avance
  seulement) et le moment où la semaine suivante apparaît.
- Vérifier que le dîner est réellement servi et doit être affiché : les données
  le contiennent, mais l'établissement peut ne pas le proposer aux élèves.
- Vérifier la complétude des allergènes : certaines lignes sont vides.
- Tester l'intégration FabBoard (cache, fuseau, affichage) sur une TV réelle.

---

## 9. Sécurité

- `.env` est ignoré par git (règle globale du dépôt) ; `tools/pronote/.gitignore`
  ignore aussi les fichiers de credentials.
- Le script ne lit jamais les identifiants depuis le code : uniquement depuis
  l'environnement ou `.env`.
- Le script ne les affiche pas et ne les envoie nulle part.
- Le mode QR peut enregistrer un appareil et faire tourner le jeton : c'est le
  fonctionnement normal de l'authentification Pronote, pas une modification de
  données scolaires. Ce mode n'est pas utilisé pour la direction.
- En direction, le diagnostic ne fait **aucun** appel de sécurisation (pas
  d'enregistrement d'appareil, pas de validation de PIN) : la double
  authentification est un blocage signalé, pas contournée.
- Après le test, tu peux supprimer `tools\pronote\.env` et
  `tools\pronote\credentials.json`.

---

## 10. Résumé des commandes

```powershell
# 0. Où est cet élève ? (lecture seule, compte vie scolaire)
python tools\pronote\whereis.py --class 501 --student "DUPONT Marie"
python tools\pronote\whereis.py --student "DUPONT Marie" --at 10:30
python tools\pronote\whereis.py --file eleves.txt --json

# 0 bis. Diagnostiquer une réponse EDT vide (sans identifiant Pronote)
python tools\pronote\whereis.py --class 501 --student "BAROTTE XXXX" --date 2026-12-05 --at 22:27 --debug --json > resultat.json 2> edt-debug.txt

# 1. Installation
python -m pip install -r tools\pronote\requirements.txt

# 2. Configuration
cd tools\pronote
copy .env.example .env
notepad .env
cd ..\..

# 3. Diagnostic simple
python tools\pronote\probe.py

# 4. Avec un élève
python tools\pronote\probe.py --student "DUPONT Marie"

# 5. Avec un compte vie scolaire
python tools\pronote\probe.py --space viescolaire --student "DUPONT Marie"

# 6. Espace direction (lecture seule)
python tools\pronote\probe.py --space direction --class "2nde A" --at 10:30
python tools\pronote\probe.py --space direction --class "2nde A" --student "DUPONT Marie"

# 7. Repli QR code (puis réutilisation du jeton) — pas pour la direction
python tools\pronote\probe.py --mode qrcode --save-credentials tools\pronote\credentials.json
python tools\pronote\probe.py
```
