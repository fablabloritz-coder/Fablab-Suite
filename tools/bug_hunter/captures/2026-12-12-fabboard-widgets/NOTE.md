# FabBoard — widgets à la charte, maquette v2

Date : 12 décembre 2026. **Aucun code FabBoard, PretGo ou Fabtrack n’est modifié.**
Cette version 2 applique les décisions de Steven sur la PR brouillon #323.

- Avant : [avant.html](avant.html) · [capture 1440 px](avant-board-1440.png)
- Après : [apres.html](apres.html) · [capture 1440 px](apres-board-1440.png)
- TV plein écran : [capture 1920 × 1080](apres-tv-plein-ecran-1920x1080.png)

## 1. Décisions de Steven

1. Compteurs en **2 × 2**, au lieu de 3 + 1.
2. **Une couleur propre par compteur**, et un code couleur par catégorie pour
   les widgets similaires, notamment « Répartition activités ».
3. **Points de slide conservés**, mais discrets : ils indiquent la position
   dans le carrousel.
4. Règle de Suite : **une couleur par information**, lisible sur le fond encre,
   sans teinte criarde. Pas de vert Fabtrack comme couleur d’identité.

## 2. Ce qui a changé en v2

- Les quatre compteurs sont en grille 2 × 2 et remplissent la carte.
- Chaque compteur a sa couleur : bleu, violet, corail, jaune doux.
- Les activités et la répartition reprennent le même code par catégorie :
  Impression 3D en bleu, découpe en corail, papier en jaune, atelier bois en
  violet.
- Les missions suivent la même logique pour leurs catégories : Maintenance en
  jaune, Pédagogie en violet, Communication en bleu.
- Les points de slide sont visibles en bas au centre : 6 px, point actif en
  violet FabBoard, forme allongée. Aucune barre autour.
- Le reste de la coquille ne bouge pas : encre, surfaces, accent `#75c4ed`,
  rayon 12 px, transitions 140/160 ms.

## 3. Palette et contraste

Les quatre couleurs sont des accents déjà présents dans la Suite. Elles sont
toutes au-dessus du seuil WCAG AA sur le fond des cartes (`#10151a`).

| Information | Couleur | Emploi | Contraste |
|---|---|---|---|
| Bleu Suite | `#75c4ed` | Interventions, Impression 3D, Communication | 9,50:1 |
| Violet FabBoard | `#caade5` | Filament 3D, Atelier bois, Pédagogie, point actif | 9,28:1 |
| Corail Inventory | `#fea087` | Surface découpe, Découpe laser | 9,26:1 |
| Jaune FabHome | `#f9dd70` | Feuilles imprimées, Impression papier, Maintenance | 13,64:1 |

Texte principal : `#f2f3f5` à 16,53:1. Texte secondaire : `#a3aab8` à 7,87:1.
Aucun vert d’identité Fabtrack. Le vert du filament reste seulement dans la
maquette « avant », parce que c’est la couleur actuelle de l’application.

## 4. Ce qui ne change pas

- La grille 3 × 2, les mêmes 5 widgets aux mêmes positions, le 6e vide.
- Les mêmes cellules de 463 × 431 px à 1440 × 900, la même densité.
- Les données, les libellés, les options et le comportement des widgets.
- Les 17 gabarits, les colonnes et lignes, l’échelle 1× à 4×, les 8 polices,
  le mode sombre, les fonds, le planning, les deux écrans, les orientations,
  le bandeau d’état, la pause et les médias.
- Les pages Slides, Paramètres et Médias : un seul profil, hamburger accepté,
  aucune barre sur la TV. Ces pages ne sont pas dans la maquette.

## 5. Fidélité de la copie « avant »

La copie reprend le balisage et les valeurs de `dashboard.css` et des gabarits.
Ce n’est pas une capture de la base de Steven :

- les données sont un jeu d’exemple réaliste ;
- l’emoji calendrier des missions est remplacé par l’icône `calendar3` pour la
  netteté de la capture ;
- la maquette montre la slide par défaut, pas les slides personnalisées.

## 6. Ce qui reste ouvert

1. **Mise en code.** Rien n’est implémenté dans FabBoard. Il faut valider cette
   v2 avant de toucher aux templates et au CSS de l’application.
2. **Comportement des points.** Ils restent visibles en permanence. Faut-il les
   masquer après quelques secondes, ou les garder toujours affichés ?
3. **Palette de Suite.** Les quatre accents sont cohérents, mais la règle
   « une couleur par information » n’est pas encore inscrite dans les jetons
   partagés de la Suite. Une décision globale est nécessaire avant de
   l’appliquer aux autres applications.

## 7. Livraison

Aucun changement de code FabBoard, PretGo ou Fabtrack. Aucun tag, aucune
release, aucune fusion de la PR #322. Les fichiers sont sur la branche
`maquette-fabboard-widgets`, dans la PR brouillon #323.
