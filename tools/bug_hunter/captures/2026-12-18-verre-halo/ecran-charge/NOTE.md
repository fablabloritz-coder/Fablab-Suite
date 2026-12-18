# Écran mural chargé — vérification Verre & halo (corrigée)

Slide 3 × 3 de 9 widgets, grille 16:9, colonnes 24 % / 52 % / 24 %,
lignes 25 % / 50 % / 25 % : Horloge, Compteurs, Timer en haut ;
Répartition, Missions (héros central), Imprimantes au milieu ;
Météo, Dépendances, Activités en bas.

Slide complémentaire « Cartes étroites » (3 × 2, colonnes 24 % / 52 % / 24 %) :
Missions, Compteurs et Imprimantes dans une carte de 365 px de large ;
Répartition dans une grande carte de 790 px.

Captures Playwright 1600 × 900 et 1920 × 1080, sombre et clair, avant
(FabBoard 3.30.0, commit 0cad7f7) et après (branche `feat/fabboard-verre-halo`),
même base de démo. Les fichiers `.json` associés contiennent les mesures
(rectangles, débordements, chevauchements, ambiants, lignes de Répartition).

## Correction apportée

- **Répartition** : container query `vh-stats` (max-width 620 px). En carte
  étroite, le héros `1 284` passe au-dessus de la liste, avec une taille
  adaptative `clamp(56px, 18cqw, 84px)` ; les 4 activités et leurs nombres
  restent entiers à 1600 comme à 1920. En grande carte (790 px), le héros
  garde 114 px et sa colonne de 300 px.
- **Compteurs** : même principe avec `vh-compteurs` (max-width 620 px) pour
  éviter que le héros `1 284` de 124 px n'écrase les mesures secondaires dans
  une carte étroite ; en grande carte, la mise en page reste inchangée.
- Aucune couleur modifiée : les contrastes calculés précédemment restent
  valables.

## Constats après correction

- **Répartition** : 4 lignes complètes, nombres `612 / 386 / 198 / 88`
  visibles et dans la carte, à 1600 et 1920, sombre et clair. En carte large
  de vérification, le héros reste à 114 px.
- **Compteurs** : en carte étroite 365 × 420, le héros et les 3 mesures
  secondaires sont lisibles sans chevauchement. À 1600 × 900 sur l'écran
  chargé (carte large mais basse de 205 px), le bas reste coupé : défaut
  déjà présent avant, hors périmètre de cette PR.
- **Missions** en carte étroite 365 × 420 : héros `8`, une mission chaude,
  pas de débordement. En carte large, le tableau reste inchangé.
- **Imprimantes** en carte étroite 365 × 420 : 4 cartes en 2 × 2, pas de
  débordement.
- **Ambiants** : 3 maximum, règle tenue. Les boîtes « parc » et « planning »
  se chevauchent légèrement en bas au centre (~3–5 % de leur surface) ;
  visuellement les lueurs se fondent sans conflit net.
- **Cartes** : aucune paire de cartes ne se chevauche ; gouttière 20 px,
  verre lisible en sombre et en clair.
- **Météo** : `undefined%` / `undefined km/h` vient du payload de démo
  (`humidite` / `vent` au lieu de `humidity` / `wind_speed`), visible aussi
  avant ; non traité dans cette PR.
- **Dépendances** et **Activités** : contenu qui dépasse la hauteur en 1600
  (Activités aussi en 1920) ; déjà le cas avant, non corrigé par A.

## Non vérifié

TV physique et box (noirs, reflets, `backdrop-filter`), autres résolutions
et orientations, autres widgets (image, vidéo, page web, PrêtGo), vraies
données FabTrack.
