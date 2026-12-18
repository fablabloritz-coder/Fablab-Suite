# FabBoard 3.31.0 — direction Verre & halo (vérification visuelle)

Captures Playwright 1600 × 900 sur une copie temporaire de la branche
`feat/fabboard-verre-halo`, base de démonstration (mêmes données que la
maquette : 1 284 interventions, 4 imprimantes, 10 missions dont 3 chaudes).

- `avant-*` : FabBoard 3.30.0 sans la direction (captures de la maquette,
  même base de démonstration).
- `apres-atelier-{sombre,clair}` : Atelier 2 × 2 (Compteurs, Répartition,
  Imprimantes, Missions) avec la direction intégrée.
- `apres-missions-{sombre,clair}` : Missions plein écran (héros, 3 missions
  chaudes, tableau avec colonne Service).
- `apres-modale-{sombre,clair}` : vraie modale `#widgetConfigModal` sur le
  widget Missions, avec le nouveau réglage « Accent de catégorie » ; le thème
  de la modale suit le thème de l'application (bascule en haut à droite).

Vérifié aussi par script : 3 ambiants en Atelier, 2 en Missions plein écran ;
teintes Compteurs/Répartition = Production, Imprimantes = Parc, Missions =
Planning ; aucun débordement de carte (scrollWidth = clientWidth,
scrollHeight = clientHeight) ; 7 lignes de tableau avec cellule Service.

Non vérifié : TV physique et box (noirs bouchés, reflets, `backdrop-filter`
limité), autres widgets que les quatre maquettés, autres résolutions et
orientations, vraies données FabTrack, libellés réels des services.
