# Maquette — widgets du tableau de bord FabBoard à la charte FabLab Suite

Date : 16 décembre 2026. Branche `maquette/widgets-fabboard-charte`, PR brouillon
[#413](https://github.com/fablabloritz-coder/Fablab-Suite/pull/413) vers `beta`.
**Proposition à valider par Steven : aucun template, JS ou CSS d'application
n'est modifié.** Aucune version, release, ni serveur (`servlefchr`, lycée) n'est
touché.

## Fichiers

| Fichier | Contenu |
|---|---|
| `index.html` / `00-planche-clair.png`, `00-planche-sombre.png` | Planche d'accueil : liens, choix, comparatif avant / après, 7 dispositions Missions |
| `01-tableau-de-bord-avant.html` / `-clair.png`, `-sombre.png` | Tableau de bord TV actuel reproduit (sombre par défaut), mêmes données que la capture |
| `02-tableau-de-bord-apres.html` / `-clair.png`, `-sombre.png` | Mêmes widgets à la charte Suite, thème clair ou sombre au choix |
| `03-missions-avant-apres.html` / `-clair.png`, `-sombre.png` | **Proposition A** — deux colonnes compactes (capture réelle de Steven puis proposition) |
| `05-missions-proposition-b.html` / `-clair.png`, `-sombre.png` | **Proposition B** — liste unique triée par urgence avec filtres |
| `06-missions-proposition-c.html` / `-clair.png`, `-sombre.png` | **Proposition C** — tableau compact en colonnes |
| `07-missions-proposition-d.html` / `-clair.png`, `-sombre.png` | **Proposition D** — sections empilées (En cours en bandeau, À faire en grille) |
| `08-missions-proposition-e.html` / `-clair.png`, `-sombre.png` | **Proposition E** — la mission chaude en grand (3 cartes prioritaires puis liste compacte) |
| `09-missions-proposition-f.html` / `-clair.png`, `-sombre.png` | **Proposition F** — une colonne par catégorie (version par catégorie, faute d'auteurs dans les données) |
| `10-missions-proposition-g.html` / `-clair.png`, `-sombre.png` | **Proposition G** — missions chaudes façon E + tableau compact façon C, sélecteur de critère (Épinglées, Échéance, Urgence, Mix, Épinglées + Mix) et étoiles d'épinglage |
| `04-autres-apps.html` / `-clair.png`, `-sombre.png` | Déclinaison sur FabHome, FabTrack, PretGo et FabInventory |
| `assets/missions-avant-capture-steven.png` | Capture d'origine de Steven (16/12) |
| `theme.js` | Sélecteur de thème Clair / Sombre (bouton en bas à droite, choix gardé dans le navigateur) |
| `charte.css`, `avant.css` | Styles des maquettes (valeurs de `docs/STYLE-FABSUITE.md` et `fabsuite-tokens.css`) |
| `capturer.py` | Régénère les PNG des deux thèmes : `python docs/maquettes/widgets-fabboard/capturer.py` |

Les pages sont statiques et se lisent avec un navigateur (`file://`). Elles
chargent les icônes Bootstrap, les jetons et les logos depuis les dossiers du
dépôt par chemins relatifs.

## Thème clair / sombre

- Un bouton **Clair / Sombre** flotte en bas à droite de chaque page. Il change
  d'un coup tous les widgets, les cartes, les pastilles et les fonds, sans
  changer la structure ni les données.
- Le thème clair suit la coquille de la Suite (`#f6f7f9`, cartes blanches,
  bordures `#e3e5ea`). Le thème sombre reprend les jetons `--fs-*-dark`
  (`#101318`, `#191d24`, `#2b313b`) et éclaircit les tons d'information pour
  garder le contraste.
- Le choix est mémorisé dans le navigateur ; le paramètre d'URL
  `?theme=clair` ou `?theme=sombre` force un thème (utilisé par `capturer.py`).
- Sur la planche `index.html`, les vignettes changent aussi de thème.
- La page « avant » garde le thème sombre par défaut (c'est l'existant réel) ;
  le bouton permet de voir la même ancienne disposition en clair.
- Chaque app garde son accent d'identité dans les deux thèmes : violet
  FabBoard, jaune FabHome, vert FabTrack, bleu PretGo, corail FabInventory.

## Widget Missions : sept dispositions, mêmes données d'essai

Les 10 missions d'essai sont les mêmes sur toutes les pages (7 « À faire »,
3 « En cours », doublon « Réparer imprimante Ender 3 » ; 10 en retard sur
A à F). La proposition G reprend ces 10 missions avec en plus des échéances
et des urgences variées (6 en retard, 3 sans échéance, 5 sans urgence,
2 sans échéance ni urgence). Aucune logique de dédoublonnage n'est proposée.

- **Proposition A — Deux colonnes compactes.** Deux colonnes de cartes
  compactes, badge « En retard » en haut à droite sur la ligne de la catégorie,
  totaux dans l'en-tête, synthèse en bas de la colonne « En cours ».
  *Apporte* : lecture kanban gardée, cartes plus courtes, bas de colonne utile.
  *Coûte* : colonnes à hauteurs inégales, « À faire » défile pour 7 cartes.
- **Proposition B — Liste unique triée par urgence.** Une seule liste, triée par
  retard décroissant, avec des filtres Toutes / À faire / En cours / En retard.
  *Apporte* : plus de colonne vide, la plus urgente en premier, tout au même
  format.
  *Coûte* : on perd le coup d'œil « deux colonnes » ; les filtres demandent un
  clic et restent décoratifs sur une TV sans souris.
- **Proposition C — Tableau compact en colonnes.** Lignes de tableau : Mission,
  Catégorie, État, Dernière étape, Retard.
  *Apporte* : les 10 missions tiennent sur une seule vue, colonnes alignées,
  comparaison des retards immédiate.
  *Coûte* : moins chaleureux qu'une carte, descriptions tronquées à une ligne,
  lecture plus fine sur une TV vue de loin.
- **Proposition D — Sections empilées.** « En cours » en bandeau de 3 cartes,
  puis « À faire » en grille sur toute la largeur, avec les cartes de A.
  *Apporte* : aucune colonne vide, largeur utilisée de bout en bout.
  *Coûte* : sur un widget étroit la grille retombe à deux colonnes et la
  hauteur augmente ; un peu plus de défilement vertical.
- **Proposition E — La mission chaude en grand.** En haut, les 3 missions les
  plus en retard en grosses cartes (titre 19 px, badge rouge, catégorie,
  auteur) ; en dessous, les 7 autres en liste compacte. Les 3 missions du haut
  sont retirées de la liste du bas (3 + 7 = 10, aucune répétition).
  *Apporte* : l'urgence saute aux yeux sur la TV ; le doublon apparaît en grand
  avec deux catégories et deux auteurs.
  *Coûte* : il faut comprendre que la liste du bas est « le reste » ; widget
  plus haut et classement qui bouge avec les données.
- **Proposition F — Une colonne par catégorie.** Cinq colonnes : Maintenance,
  Approvisionnement, Formation, Organisation, Sans catégorie ; chaque carte
  garde son état, son badge de retard et son auteur. Version par catégorie et
  non par personne : les données d'essai ne donnent un auteur que pour 2
  missions sur 10 (Préparateur A et B), donc des colonnes par personne
  donneraient 1 / 1 / 8.
  *Apporte* : on voit ce qui pèse sur chaque domaine ; le doublon tombe dans
  deux colonnes différentes.
  *Coûte* : colonnes très inégales (4 catégories à 1 carte, « Sans catégorie »
  à 6) ; l'état n'est plus lisible par colonne, il faut lire chaque carte.
- **Proposition G — Missions chaudes + tableau compact.** Demande de Steven :
  proposition C (tableau compact) mixée avec la proposition E (missions chaudes
  en grand). En haut, un bandeau de 3 missions chaudes façon E (titre 19 px,
  badge de retard, catégorie, auteur, échéance et urgence si renseignées,
  étoile) ; en dessous, le reste en tableau compact façon C, colonnes
  identiques (Mission, Catégorie, État, Dernière étape, Retard) et sans
  répétition. Un sélecteur sur la page change le critère des chaudes :
  Épinglées, Échéance, Urgence, Mix, Épinglées + Mix (par défaut).
  *Apporte* : l'urgence lisible de loin sur la TV + toutes les missions
  comparables en colonnes ; critère réglable sans code et épinglage manuel.
  *Coûte* : deux traitements dans un même widget ; il faut choisir un critère
  par défaut et ajouter un champ « épinglé » côté code (absent aujourd'hui).

### Proposition G : critères et jeu d'essai

Le jeu d'essai de G reprend les 10 missions des pages A à F (7 « À faire »,
3 « En cours », doublon « Réparer imprimante Ender 3 ») avec une échéance et une
urgence variées. Date de référence : 17/12/2026.

| Mission | Catégorie | Priorité | Échéance | Retard | Épinglée |
|---|---|---|---|---|---|
| Commander filament PLA | Organisation | Urgente | 15/03/2026 | En retard (277 j) | non |
| Réparer imprimante Ender 3 | Maintenance | Normale | 16/03/2026 | En retard (276 j) | non |
| Réparer imprimante Ender 3 | Approvisionnement | Urgente | 16/03/2026 | En retard (276 j) | non |
| Inventaire stock papier | Sans catégorie | Normale | 17/03/2026 | En retard (275 j) | non |
| Maintenance préventive CNC grande strato | Formation | Haute | 19/03/2026 | En retard (273 j) | non |
| Formation découpe laser nouveaux élèves | Sans catégorie | Normale | 21/03/2026 | En retard (271 j) | non |
| Calibrer thermofourmeuse | Sans catégorie | Normale | — | — | non |
| Installer nouveau logiciel CAO | Sans catégorie | Normale | — | — | oui |
| Mettre à jour documentation sécurité | Sans catégorie | Urgente | — | — | non |
| Organiser portes ouvertes FabLab | Sans catégorie | Haute | 19/12/2026 | Dans 2 j | oui |

Résultat par critère sur ce jeu (missions chaudes montrées en grand) :

- **Épinglées** : Organiser portes ouvertes, Installer logiciel CAO (2 cartes ;
  les 3 cartes ne sont jamais remplies avec une mission non épinglée).
- **Échéance** : Commander filament PLA (277 j), Réparer Ender 3 Approvisionnement
  (276 j, Urgente), Réparer Ender 3 Maintenance (276 j, Normale).
- **Urgence** : Commander filament PLA (Urgente, 277 j), Réparer Ender 3
  Approvisionnement (Urgente, 276 j), Mettre à jour documentation sécurité
  (Urgente, sans échéance).
- **Mix** : Commander filament PLA (5), Réparer Ender 3 Approvisionnement (5),
  Maintenance préventive CNC (4, plus en retard que les portes ouvertes à 4).
- **Épinglées + Mix** (défaut, montré sur les captures) : Organiser portes
  ouvertes (épinglée, score 4), Installer logiciel CAO (épinglée, score 0),
  Commander filament PLA (meilleur score non épinglé, 5).

Règles écrites sur la page :

- **Épinglées** : uniquement les missions épinglées, 3 au maximum, classées par
  le mix. Rien d'épinglé : bandeau vide avec message, et les 10 missions
  restent dans le tableau.
- **Échéance** : les missions en retard d'abord (la plus en retard en tête),
  puis les échéances les plus proches (aujourd'hui, dans X jours, date) ; une
  mission sans échéance reste dans le tableau.
- **Urgence** : Urgente, puis Haute, puis Normale ; à urgence égale, la plus en
  retard d'abord, puis l'échéance la plus proche, puis l'ordre de la liste.
- **Mix** : score simple — +3 si en retard ou échéance dans 7 jours, +2 si
  échéance dans 30 jours, +2 si Urgente, +1 si Haute ; les 3 meilleurs scores
  passent en grand. Une mission sans échéance ni urgence a 0 et n'entre jamais
  dans le bandeau, sauf si elle est épinglée (mode Épinglées + Mix).
- **Épinglées + Mix** : les épinglées passent toujours en tête (classées par le
  mix), puis le mix complète le bandeau jusqu'à 3 missions ; sans épinglée, le
  mix seul décide.
- **Égalités** : la plus en retard, puis la plus urgente, puis l'ordre de la
  liste (id). **Doublon** : les deux « Réparer imprimante Ender 3 » sont deux
  missions distinctes (deux id, deux catégories, deux auteurs), jamais
  fusionnées, et peuvent être chaudes toutes les deux. **Le reste du tableau**
  suit le critère actif (ou le mix pour le mode Épinglées).

### Modèle de données réel et ajout « épinglé »

Champs réels aujourd'hui (FabTrack, table `missions` dans `Fabtrack/models.py`,
servis par `/missions/api/list` puis recopiés tels quels par FabBoard dans
`_extract_fabtrack_payload` de `FabBoard/routes/api_sources.py`) :

- `titre`, `description`, `statut` (`a_faire`, `en_cours`, `termine`), `ordre` ;
- `priorite` : entier 0 Normale, 1 Haute, 2 Urgente (défaut 0) ;
- `date_echeance` : texte `AAAA-MM-JJ` ou `NULL` (défaut `NULL`, indexé) ;
- `date_creation` : texte ou `NULL` (pas de remplissage rétroactif) ;
- `category_id` → `categorie_nom`, `categorie_couleur` ; `service_id` →
  `service_nom`, `service_couleur`, `depend_service_externe` ;
- `timeline_created_at`, `timeline_started_at`, `timeline_finished_at`,
  `completed_at`, `derniere_etape_texte`, `derniere_etape_at`,
  `derniere_etape_auteur_nom`, `derniere_etape_auteur_image`, `nb_etapes`.
  L'auteur n'est pas un champ de la mission : c'est l'auteur de la dernière étape.

**Aucun champ « épinglé » n'existe** dans FabTrack ni dans FabBoard. Ajout
proposé si Steven retient ce critère :

1. **Stockage** : colonne `epingle INTEGER NOT NULL DEFAULT 0 CHECK (epingle IN (0,1))`
   sur la table `missions` de FabTrack, avec migration idempotente
   (`ALTER TABLE missions ADD COLUMN epingle ...` si la colonne manque, comme
   `date_creation`). Un drapeau global par mission, pas par personne : l'écran
   TV est partagé.
2. **API** : `/missions/api/list` la renvoie automatiquement (`SELECT m.*`) et
   FabBoard la reçoit sans changement (recopie de `data` + cache de source).
   Pour la bascule : soit accepter `epingle` dans le `PUT /missions/api/<id>`
   existant (`require_poste_ou_admin`), soit ajouter
   `POST /missions/api/<id>/epingle` (même contrôle) qui renvoie la mission à jour.
3. **Étoile** : bouton étoile sur chaque carte de la vue Missions FabTrack
   (`Fabtrack/templates/missions/index.html`) et sur chaque ligne/carte du
   widget FabBoard (`FabBoard/templates/widgets/fabtrack_missions.html`) ; sur
   une TV sans souris, l'étoile reste un repère en lecture seule (étoile pleine).
4. **Réglages du widget** : ajouter dans `static/js/slides.js`
   (`fabtrack_missions.fields`) une option `critere_chaudes` (Épinglées + Mix
   par défaut, Mix, Échéance, Urgence, Épinglées) et `nombre_chaudes` (3 par
   défaut), avec repli sur le mix quand rien n'est épinglé. Le widget actuel
   lit déjà `priorite` (bordure de carte) et `date_echeance` (badge) ; il ne lit
   pas encore `epingle`.

## Choix de design communs

1. **Même existant redessiné.** Les cinq widgets (Compteurs Fabtrack,
   Activités récentes, Répartition activités, Imprimantes 3D, Missions) gardent
   leurs données, leurs libellés et leur place dans la grille 3 × 2.
2. **Charte de la coquille.** Barre encre `#292d30` de 64 px, filet de 5 px
   `#caade5` (FabBoard), contenu sur `#f6f7f9`, cartes blanches bordées 1 px
   `#e3e5ea`, rayon 12 px, sans ombre au repos ; mouvements 120 à 160 ms.
3. **Couleur d'identité et couleurs d'information.** L'accent FabBoard
   (#caade5 / #6b21a8) habille la coquille et les titres. Les données gardent
   les quatre couleurs validées (bleu, violet, corail, jaune), toujours avec un
   symbole (icône Bootstrap ou emoji), jamais la couleur seule.
4. **Doublons.** Les deux « Réparer imprimante Ender 3 » restent visibles et se
   distinguent par catégorie, heure et auteur dans toutes les propositions.

## Non vérifié

- Maquettes statiques sous Windows avec Chromium (Playwright) uniquement : pas
  de test sur la TV réelle, ni sur Raspberry Pi, ni sur mobile.
- Les pages ne sont pas branchées dans les applications : aucun rendu serveur
  Flask n'a été rejoué, et aucun contraste n'a été recalculé automatiquement
  au-delà des valeurs de `STYLE-FABSUITE.md`.
- Le sélecteur de thème est propre aux maquettes (`theme.js`) ; il n'est pas
  prévu ici pour être repris tel quel dans les applications.
- La police est la police système de repli (Inter non embarquée dans la
  maquette) ; les applications gardent leur chargement de police habituel.
