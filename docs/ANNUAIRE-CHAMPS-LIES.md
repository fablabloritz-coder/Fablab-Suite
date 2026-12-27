# Annuaire — Champs liés aux apps

> Mis en place le 23 décembre 2026 (schéma FabHome `2026122301`).
> Écran : FabHome → **Annuaire** → onglet **Champs liés aux apps**
> (`/annuaire/champs-lies`, réservé à l'administration).

Ce tableau arrête de décider dans le code quelle liste de l'Annuaire alimente
tel champ d'une application. Une règle par champ est enregistrée dans la base
de l'Annuaire (FabHome). Les applications la lisent par un module partagé,
avec un repli sur des valeurs par défaut déclarées à un seul endroit.

## Modèle de données

Table SQLite FabHome `annuaire_champs_lies` :

| Colonne | Type | Rôle |
| --- | --- | --- |
| `cle` | TEXT (PK) | Clé stable `app.champ`, par exemple `fabtrack.preparateur_supplementaire`. Ne change jamais. |
| `app` | TEXT | Application concernée (`fabtrack`, `pretgo`, …). |
| `libelle` | TEXT | Nom lisible affiché sur l'écran. |
| `description` | TEXT | Une phrase d'explication, montrée dans le détail. |
| `source_mode` | TEXT | `tout`, `types` ou `profils` (contrainte `CHECK`). |
| `source_valeurs` | TEXT (JSON) | Liste de codes stables : codes de types ou codes de profils. Vide pour `tout`. |
| `choix_multiple` | INTEGER 0/1 | Une seule personne (0) ou plusieurs (1) pour ce champ. |
| `texte_libre` | INTEGER 0/1 | Saisie libre autorisée en plus de la liste (0/1). |
| `modifiable` | INTEGER 0/1 | 0 = lecture seule, valeur par défaut figée. |
| `ordre` | INTEGER | Ordre d'affichage. |
| `modifie_le` | TEXT | Date de dernière modification (UTC SQLite). |

La migration crée la table et insère les champs connus **seulement s'ils
manquent** (`INSERT OR IGNORE` par clé) : un choix enregistré dans l'écran
n'est jamais écrasé par une migration suivante.

### Format exact d'une règle

Objet JSON échangé par l'API et manipulé par le module partagé :

```json
{
  "cle": "fabtrack.preparateur_supplementaire",
  "app": "fabtrack",
  "libelle": "Préparateur supplémentaire",
  "description": "Liste « + ajouter un préparateur » sur les saisies et les missions FabTrack.",
  "source": {
    "mode": "tout",
    "valeurs": []
  },
  "choix_multiple": true,
  "texte_libre": false,
  "modifiable": true
}
```

- `source.mode = "tout"` : tout l'Annuaire, `source.valeurs` est vide.
- `source.mode = "types"` : un ou plusieurs codes de types (`enseignant`,
  `personnel`, `eleve`, …). Plusieurs codes = choix multiple de types.
- `source.mode = "profils"` : un ou plusieurs codes de profils
  (`administrateur`, `coordinateur`, `comptoir_prets`, `comptoir_atelier`,
  `enseignant`, `lecteur`, …). Plusieurs codes = choix multiple de profils.
- Les codes sont comparés sans tenir compte de la casse.
- `choix_multiple` et `texte_libre` décrivent le comportement attendu du
  champ côté app ; ils sont enregistrés et exposés dans l'écran.
- FabTrack lit maintenant `fabtrack.referents` dans ce tableau : la liste du
  champ **Référent(s)** (saisie, modification, filtre Statistiques et
  correspondance) vient de la règle, avec recherche par nom et classe dans
  l'Annuaire. `choix_multiple` impose choix simple ou multiple et
  `texte_libre` autorise (ou non) la saisie d'un nom libre. Si la case texte
  libre est décochée, un référent absent doit d'abord être ajouté dans
  **FabHome → Annuaire** ; FabTrack ne crée jamais de fiche.
- Le préparateur supplémentaire utilise `source` pour filtrer sa liste.
- PretGo lit maintenant `pretgo.emprunteur` sur « Enregistrer un nouveau
  prêt », les réservations et leurs écrans de modification : la liste des
  emprunteurs vient de l'Annuaire (fiches actives non génériques), avec
  recherche par nom/prénom/classe/type et affichage `nom — classe · type`,
  avec le même composant de recherche que les référents FabTrack. Le bouton
  « Nouvelle personne » est retiré de ces écrans ; le renvoi « Ajouter une
  fiche dans l'Annuaire FabHome » pointe vers `/annuaire/ajouter` construit
  depuis `FABHOME_URL` (ou les autres variables de la Suite), jamais une
  adresse en dur. Si `texte_libre` est coché, une saisie libre est acceptée ;
  sinon elle est refusée. À l'enregistrement, la fiche Annuaire est reliée à
  la personne PretGo (`personnes.annuaire_id`, nom figé `personnes.annuaire_nom`)
  sans renommer une personne existante ni toucher son historique, et le prêt
  ou la réservation garde `emprunteur_fiche_id` et `emprunteur_nom`. Quand
  FabHome est absent, la liste retombe sur les personnes locales actives et
  les identifiants locaux restent acceptés. Le rapprochement rejoue le moteur
  `correspondance_annuaire` sur les personnes PretGo et laisse les cas 🟡
  intacts.
- PretGo lit maintenant `pretgo.comptoir_personne` pour la barre « Je suis… »
  des postes de comptoir (`PretGo/poste_personne.py`, même composant et même
  principe que FabTrack) : la liste vient des fiches actives non génériques
  de l'Annuaire filtrées par la règle (défaut : profil **Administrateur**),
  avec recherche, 5 habitués par poste (`poste_personnes_recentes`) et choix
  en un clic. Le choix est mémorisé par identifiant de fiche stable
  (`fiche:h-XXXX`) dans le cookie durable `pg_poste_personne` (365 jours, lié
  au poste), synchronisé avec le cookie partagé du socle ; la trace des
  prêts/retours garde la clé `fiche:h-XXXX`, le nom figé et le poste. Le
  fichier local de noms libres `comptoir_personnes.json` reste en place,
  intact : `comptoir_personnes.py` est neutralisé et ne le lit plus ni ne
  l'écrit. L'écran **Personnes** devient une consultation : pastilles ✅ Relié
  / 🟡 À confirmer / ❌ Sans fiche cliquables vers `/correspondance-annuaire`,
  bouton « Relancer le rapprochement » (`annuaire_personnes.synchroniser`,
  liens sûrs confirmés, cas 🟡 conservés) et renvoi `/annuaire/ajouter`
  calculé depuis `FABHOME_URL` ; la création, la modification et la
  suppression d'une personne ne sont plus proposées depuis PretGo, les
  personnes existantes et leur historique restent intacts. L'import CSV
  `/personnes/importer` ne crée plus de personne locale : il rapproche le
  fichier de l'Annuaire en lecture seule et renvoie les absents vers
  `/annuaire/ajouter`.
- Le champ `pretgo.liste_rouge.personne` est déclaré dans ce tableau (tout
  l'Annuaire, choix simple, texte libre non, modifiable) pour que la liste
  rouge de PretGo passe par l'Annuaire et sorte du tableau local. La bascule
  de l'écran et des routes PretGo vers cette clé est prévue dans la mission
  PretGo suivante ; cette mission ne livre que la clé et le contrat partagé.

- Les écrans de réglages FabTrack **Référents** et **Préparateurs**
  (`/parametres`) sont maintenant des consultations de l'existant : les
  formulaires d'ajout/modification, cases à cocher, boutons de suppression et
  de sélection de masse ont été retirés, ainsi que les routes locales
  `POST/PUT/DELETE /api/referents...` et `/api/preparateurs...` (et la
  suppression de masse ou le remplacement pour ces deux entités). Chaque ligne
  garde sa pastille ✅ Relié / 🟡 À confirmer / ❌ Sans fiche cliquable vers
  `/correspondance-annuaire?cle=...`, y compris pour une personne reliée, et
  une phrase renvoie vers `/annuaire/ajouter` calculé depuis `FABHOME_URL`
  (`annuaire_personnes.url_ajout_fiche`). Les données et l'historique restent
  en place ; les anciens référents sans fiche restent utilisables et marqués
  ❌ « Sans fiche » à rattacher. Les gabarits et imports CSV `classes`,
  `referents` et `preparateurs` sont retirés (404 explicite avec renvoi vers
  l'Annuaire) ; seuls les imports machines et matériaux restent disponibles.
  Les autres réglages FabTrack (matériaux,
  machines, classes, types d'activité, champs personnalisés, stock) restent
  inchangés ; les habitués du poste et l'utilisateur actif viennent déjà de
  l'Annuaire.

## Champs connus et valeurs par défaut

Les valeurs par défaut vivent à **un seul endroit** :
`fabsuite_core/annuaire_champs.json` (copie identique dans FabHome, FabTrack,
PretGo, FabBoard et FabInventory/FabInventory, contrôlée par
`tests/contract_fabsuite.py`).

| Clé | App | Source par défaut | Choix | Texte libre | Modifiable |
| --- | --- | --- | --- | --- | --- |
| `fabtrack.referents` | FabTrack | Type : Enseignant (`enseignant`) | Multiple | Non | Oui |
| `fabtrack.preparateur_supplementaire` | FabTrack | Tout l'Annuaire | Multiple | Non | Oui |
| `pretgo.emprunteur` | PretGo | Tout l'Annuaire | Simple | Non | Oui |
| `pretgo.comptoir_personne` | PretGo | Profil : Administrateur (`administrateur`) | Simple | Non | Oui |
| `pretgo.liste_rouge.personne` | PretGo | Tout l'Annuaire | Simple | Non | Oui |
| `fabtrack.preparateur_principal` | FabTrack | Type : Préparateur (`preparateur`) | Simple | Non | Non (lecture seule) |
| `fabtrack.je_suis` | FabTrack | Type : Préparateur (`preparateur`) | Simple | Non | Non (lecture seule) |

Les deux champs en lecture seule correspondent au préparateur principal et à
la barre « Je suis… » : ils sont listés pour information et ne se règlent pas
depuis cet écran.

## Comment une app lit une règle

1. Côté FabHome, l'API `GET /api/annuaire/champs-lies` renvoie
   `{"version": 1, "champs": [<règle>, …]}`. Elle accepte une session
   administrateur ou le jeton partagé `X-FabSuite-Token` (ou
   `Authorization: Bearer`) égal à `PRETGO_API_TOKEN`. Une écriture passe par
   le formulaire admin de `/annuaire/champs-lies` (session admin + CSRF +
   contrôle d'accès `fabhome.profiles.manage`).
2. Côté app, le module partagé `fabsuite_core/annuaire_champs.py` :

   ```python
   from fabsuite_core import annuaire_champs

   regle = annuaire_champs.regle_champ("fabtrack.preparateur_supplementaire")
   fiches = annuaire_champs.filtrer_humains(regle, fiches_annuaire)
   ```

   - `regles_champs_lies(env=None, transport=None, ...)` : toutes les règles
     par clé.
   - `regle_champ(cle, ...)` : une règle ; si la clé est inconnue, repli sur
     « tout l'Annuaire ».
   - `filtrer_humains(regle, humains)` : garde les fiches dont `type_code`
     ou `profil_code` correspond à `source` ; `tout` garde tout.
   - `resume_regle(regle, libelles_types, libelles_profils)` : phrase lisible
     pour l'écran.
   - `charger_defaults()` : lit `annuaire_champs.json`.
   - `reinitialiser_cache()` : vide le cache d'échec réseau (5 s).

3. Adresse de FabHome : `FABHOME_URL`, sinon `FABHOME_OIDC_REDIRECT_URL`,
   sinon l'adresse publique déduite de `FABSUITE_DOMAINE`
   (`fabsuite_core.adresses.url_app("fabhome")`), sinon `FABSUITE_LOCAL_IP`
   + `FABHOME_PORT`, sinon `FABHOME_PORT` avec `host.docker.internal`
   (Docker) ou `127.0.0.1`. La redirection OIDC propre à l'application
   (`FABSUITE_OIDC_REDIRECT_URL`) n'est jamais utilisée. Sans adresse ou sans
   `PRETGO_API_TOKEN`, aucun appel réseau : les valeurs par défaut
   s'appliquent immédiatement.
4. Si FabHome ne répond pas, renvoie une erreur ou une réponse illisible, le
   module retombe sur les valeurs par défaut du fichier JSON (cache d'échec
   de 5 secondes pour ne pas ralentir chaque page). Une réponse réussie n'est
   pas mise en cache : un changement fait dans l'écran est pris en compte au
   prochain rechargement de l'app.

Exemple réel branché : dans `Fabtrack/annuaire_personnes.py`,
`choix_personnes_supplementaires()` lit
`fabtrack.preparateur_supplementaire` et filtre les fiches actives non
génériques de l'Annuaire. Par défaut la liste reste tout l'Annuaire. Si
FabHome ou l'Annuaire est indisponible, la liste retombe sur les
préparateurs locaux actifs non génériques. Le préparateur principal
(`choix_personnes`) et la barre « Je suis… » de FabTrack ne lisent pas cette
règle ; côté PretGo, la barre du comptoir lit `pretgo.comptoir_personne`
(voir ci-dessus).

## Comment ajouter un champ

1. Ajouter une entrée dans `FabHome/fabsuite_core/annuaire_champs.json`
   (`version`, `champs`) avec une clé stable `app.champ`, un libellé, une
   description, la source par défaut, `choix_multiple`, `texte_libre` et
   `modifiable`. C'est le seul endroit où déclarer le défaut.
2. Synchroniser les cinq copies :
   `python scripts/sync_fabsuite_core.py --apply` depuis FabHome (ou depuis la
   racine du dépôt). Le contrat `tests/contract_fabsuite.py` vérifie que les
   copies restent identiques.
3. Au démarrage ou à la migration FabHome (`models.init_db`),
   `annuaire_champs.initialiser_champs(conn)` crée la ligne si la clé manque.
   Si le champ doit être prérempli avec un autre choix, modifier seulement le
   JSON avant la migration ; une base déjà migrée garde son choix existant.
4. Dans l'application, remplacer la liste codée en dur par :


   ```python
   regle = annuaire_champs.regle_champ("monapp.mon_champ")
   liste = annuaire_champs.filtrer_humains(regle, fiches_annuaire)
   ```

   Garder le filtrage métier existant (comptes génériques exclus, statut
   actif, etc.) après ce filtre.
5. Ajouter un test dans l'app (valeur par défaut, changement de règle) et,
   si le champ est de nouveau exposé, compléter ce document et la liste
   ci-dessus.

## Limites connues

- L'écran ne modifie que la table `annuaire_champs_lies` ; il ne touche
  jamais aux fiches de l'Annuaire.
- Les champs `modifiable = 0` restent en lecture seule tant qu'une évolution
  ne les rend pas modifiables.
- Les autres champs et apps (FabBoard et FabInventory) ne lisent pas encore
  leurs règles dans ce tableau : leur branchement viendra dans les étapes
  suivantes du chantier.
