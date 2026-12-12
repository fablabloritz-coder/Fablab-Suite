# FabBoard — widgets à la charte, mise en code

Date : 12 décembre 2026. Branche `maquette-fabboard-widgets`, PR brouillon
[#323](https://github.com/fablabloritz-coder/Fablab-Suite/pull/323) vers `beta`.
Aucun tag, aucune release, aucune fusion.

## 1. Décisions appliquées

1. Compteurs en **2 × 2**, une couleur par compteur.
2. Code couleur par catégorie pour les activités, la répartition et les
   missions.
3. Points de slide **toujours visibles**, discrets, sans barre ni fond.
4. Palette d'information de la Suite : bleu, violet, corail, jaune doux.
   Chaque app garde sa couleur d'identité ; FabBoard reste violet.
5. La couleur est toujours accompagnée d'un symbole : icône Bootstrap dans
   les compteurs, pastille devant les activités et les catégories de missions,
   icône de type dans la répartition. Pas d'emoji décoratif ajouté.

## 2. Ce qui est en place dans FabBoard

- `templates/widgets/compteurs.html` : grille 2 × 2, quatre classes de
  couleur, aucune couleur en style inline.
- `static/css/dashboard.css` : jetons `--fb-info-*`, grille 2 × 2, symboles,
  points de slide, plafonnement des textes de compteurs aux échelles 2× à 4×
  pour éviter le chevauchement des valeurs longues.
- `templates/widgets/activites.html` : mapping stable type → couleur et
  pastille devant chaque activité.
- `templates/widgets/fabtrack_stats.html` : même mapping, bord gauche, barre
  et compteur dans la couleur de la catégorie.
- `templates/widgets/fabtrack_missions.html` : mapping catégorie → couleur,
  pastille et fond de carte teinté.
- `tests/test_page_500.py` : isolation corrigée pour Flask 3.1, qui refuse
  l'ajout d'une route après la première requête. Le test vérifie le
  gestionnaire 500 sans modifier le routage.
- `tests/test_widgets_charte.py` : contrats de palette, 2 × 2, symboles,
  plafonnement des compteurs et points de slide.

Aucune personnalisation n'est modifiée : gabarits, colonnes et lignes,
échelle, polices, fonds, planning, deux écrans, orientations, bandeau, pause
et médias restent inchangés. La coquille TV, les cartes et les fonds gardent
leurs valeurs existantes.

## 3. Palette et contraste

Contraste calculé sur `#10151a`, le fond des cartes de la maquette.

| Information | Couleur | Emploi | Contraste |
|---|---|---|---|
| Bleu Suite | `#75c4ed` | Interventions, Impression 3D, Communication | 9,50:1 |
| Violet FabBoard | `#caade5` | Filament 3D, Atelier bois, Pédagogie, point actif | 9,28:1 |
| Corail Inventory | `#fea087` | Surface découpe, Découpe laser | 9,26:1 |
| Jaune FabHome | `#f9dd70` | Feuilles imprimées, Impression papier, Maintenance | 13,64:1 |

Texte principal : `#f2f3f5` à 16,53:1. Texte secondaire : `#a3aab8` à 7,87:1.
Les points inactifs sont à `rgba(226,232,240,.4)` avec un anneau sombre : ils
restent visibles sur un fond de slide clair.

## 4. Captures

Les captures « avant » viennent de `329ac71`, la base de la branche. Les
captures « après » viennent de l'application réelle avec les fichiers de ce
tour. Les deux jeux utilisent le même stub Fabtrack local, non versionné, et
trois slides, pour montrer les points de position.

- [Avant — 1440 × 900](avant-board-1440.png)
- [Après — 1440 × 900](apres-board-1440.png)
- [Avant — TV 1920 × 1080](avant-tv-plein-ecran-1920x1080.png)
- [Après — TV 1920 × 1080](apres-tv-plein-ecran-1920x1080.png)

Vérifié sur l'application après :

- compteurs 207 × 173 px à 1440, 287 × 218 px à 1920, aucun débordement ;
- quatre couleurs distinctes, grille 2 × 2 ;
- points 6 px, actif 18 px, sans fond ;
- TV 1920 × 1080 : aucun `nav`, aucun `footer`, `scrollWidth` = 1920,
  `scrollHeight` = 1080 ;
- échelle 4× testée à 1440 et 1920 : aucun débordement des quatre cartes.

## 5. Tests

- `cd FabBoard && python -m unittest discover -s tests -v` : **285 tests OK**
  (279 avant l'ajout du test de charte).
- Racine, hors contrôle des tags :
  `python -m unittest discover -s tests` : **1040 tests OK**, 5 ignorés.
- Contrat FabSuite : **25 tests OK**.
- Notes et changelogs des cinq apps : `--check` OK.
- `node --check` sur les scripts des quatre templates : OK.
- `git diff --check` : OK.

Le contrôle `test_release_versions.py` reste rouge : les notes Fabtrack et
PretGo sont en avance sur leurs derniers tags. C'est l'état de release de la
branche, et je ne pose pas de tag dans ce tour.

## 6. Ce qui reste ouvert

1. **Données réelles et écran physique.** Les captures utilisent un stub
   Fabtrack, pas la base de Steven ni une TV réelle. Le rendu 1920 est mesuré
   dans Chromium, pas sur le téléviseur du couloir.
2. **Palette commune de la Suite.** Elle est appliquée à FabBoard seulement.
   Les autres apps gardent leurs couleurs ; aucune copie de `fabsuite_core`
   n'est modifiée.
3. **Catégories inconnues.** Une catégorie Fabtrack absente des quatre
   catégories connues reçoit une couleur stable par hachage dans la palette.
   Deux catégories inconnues peuvent donc partager une couleur. Le libellé et
   la pastille restent lisibles.
4. **Fusion.** La PR #323 reste brouillon. Rien n'est fusionné sans le feu vert
   de Steven.
