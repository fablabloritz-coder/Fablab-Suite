# Maquette — widgets du tableau de bord FabBoard à la charte FabLab Suite

Date : 16 décembre 2026. Branche `maquette/widgets-fabboard-charte`, PR brouillon
[#413](https://github.com/fablabloritz-coder/Fablab-Suite/pull/413) vers `beta`.
**Proposition à valider par Steven : aucun template, JS ou CSS d'application
n'est modifié.** Aucune version, release, ni serveur (`servlefchr`, lycée) n'est
touché.

## Fichiers

| Fichier | Contenu |
|---|---|
| `index.html` / `00-planche-clair.png`, `00-planche-sombre.png` | Planche d'accueil : liens, choix, comparatif avant / après, 6 dispositions Missions |
| `01-tableau-de-bord-avant.html` / `-clair.png`, `-sombre.png` | Tableau de bord TV actuel reproduit (sombre par défaut), mêmes données que la capture |
| `02-tableau-de-bord-apres.html` / `-clair.png`, `-sombre.png` | Mêmes widgets à la charte Suite, thème clair ou sombre au choix |
| `03-missions-avant-apres.html` / `-clair.png`, `-sombre.png` | **Proposition A** — deux colonnes compactes (capture réelle de Steven puis proposition) |
| `05-missions-proposition-b.html` / `-clair.png`, `-sombre.png` | **Proposition B** — liste unique triée par urgence avec filtres |
| `06-missions-proposition-c.html` / `-clair.png`, `-sombre.png` | **Proposition C** — tableau compact en colonnes |
| `07-missions-proposition-d.html` / `-clair.png`, `-sombre.png` | **Proposition D** — sections empilées (En cours en bandeau, À faire en grille) |
| `08-missions-proposition-e.html` / `-clair.png`, `-sombre.png` | **Proposition E** — la mission chaude en grand (3 cartes prioritaires puis liste compacte) |
| `09-missions-proposition-f.html` / `-clair.png`, `-sombre.png` | **Proposition F** — une colonne par catégorie (version par catégorie, faute d'auteurs dans les données) |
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

## Widget Missions : six dispositions, mêmes données d'essai

Les 10 missions d'essai sont identiques partout (7 « À faire », 3 « En cours »,
doublon « Réparer imprimante Ender 3 », badge de retard en jours). Aucune
logique de dédoublonnage n'est proposée.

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
   distinguent par catégorie, heure et auteur dans les quatre propositions.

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
