# FabBoard — verre sombre plus profond et contrasté (passe sur la direction A)

Captures Playwright 1600 × 900 de l'écran chargé 3 × 3 (9 widgets, colonnes
24 % / 52 % / 24 %, lignes 25 % / 50 % / 25 %), avec le widget Missions au
centre comme dans la capture de Steven. Base de démonstration identique
avant/après (1 284 interventions, 4 imprimantes, 10 missions dont 3 épinglées,
7 dépendances externes).

- `avant-*` : FabBoard 3.31.0, commit `439c3ec` (direction A d'origine).
- `apres-*` : même écran avec la carte sombre assombrie et les halos réduits.
- `*-missions.png` : plan rapproché du widget Missions (carte 790 × 410).
- `clair` : thème clair, feuille non modifiée, contrôle visuel de non-régression.

Changements (`FabBoard/static/css/verre-halo.css`, jetons du thème sombre ; la
baisse de saturation du flou d'arrière-plan `saturate(150%)` → `saturate(130%)`
est partagée avec le clair, sans changement visible sur la capture claire) :

- carte : `rgba(26, 31, 37, 0.74)` → `rgba(13, 17, 22, 0.88)`, repli opaque
  `#14181e` → `#0d1116` ;
- panneaux internes (mission chaude, cartes imprimantes, tableau Missions) :
  voile blanc 4,5 % → voile sombre 42 % (`rgba(5, 8, 12, 0.42)`) ;
- halos ambiants : bleu 26 % → 13 %, menthe 17 % → 8 %, ambre 17 % → 8 %,
  opacité 0,9 → 0,65, flou 78 → 86 px ; halos de valeur et liserés des
  pastilles réduits ou resserrés ;
- texte : `#f3f7fa` → `#f5f9fc`, secondaire `#b6c0ca` → `#c4cfd9`,
  discret `#93a0ad` → `#a3afbb` ; pastilles et bordures légèrement renforcées.

Mesures CSS relevées dans le DOM (Missions, sombre) :

| | avant | après |
|---|---|---|
| fond de carte | `rgba(26, 31, 37, 0.74)` | `rgba(13, 17, 22, 0.88)` |
| fond panneau mission | `rgba(255, 255, 255, 0.043)` | `rgba(5, 8, 12, 0.42)` |
| couleur de texte | `rgb(243, 247, 250)` | `rgb(245, 249, 252)` |
| rectangle de la carte | 405, 245, 790 × 410 | 405, 245, 790 × 410 |
| débordement | 788/788, 408/408 | 788/788, 408/408 |

Thème clair : mêmes fonds et couleurs avant/après (`rgba(255, 255, 255, 0.72)`
sur carte, panneau `rgba(255, 255, 255, 0.56)`, texte `rgb(20, 32, 42)`),
aucune règle claire modifiée. Les ratios de contraste sont dans
`contrastes.txt` (calculés sur les couleurs CSS compositées).

## Non vérifié

- Rendu réel sur la TV de Steven (dalles, noirs bouchés, reflets,
  `backdrop-filter` de la box, luminosité de la pièce).
- Autres résolutions que 1600 × 900 et autres widgets que cet écran chargé.
- Déploiement ou publication : rien n'est publié ni déployé.
