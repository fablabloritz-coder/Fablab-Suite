# Captures — Tableau de bord mural Pundus (FabBoard 3.46.0)

Contrôle Playwright en 1920×1080 sur une base de démonstration (15 missions internes
sur 3 services + 6 missions externes, météo Nancy fictive, 30/12/2026), serveur FabBoard local.
Ces captures sont issues de la branche de travail ; la référence figée
`captures/fabboard-pundus-refonte-2026-12-30` n'a pas été modifiée.

| Fichier | Contenu |
|---|---|
| `01-tableau-de-bord-mural-pundus-1920x1080.png` | Slide par défaut « Tableau de bord mural », skin Pundus : grand panneau Missions (groupement par échéance, départ du défilement), Heure, Météo, Dépendances externes. |
| `02-rotation-detail-mission-2-1920x1080.png` | Rotation automatique du détail : passage de la mission 1/15 à la mission 2/15 (9 s). |
| `03-defilement-milieu-1920x1080.png` | Défilement vertical automatique au milieu de la liste (section « Plus tard »). |
| `04-defilement-fin-1920x1080.png` | Fin de liste atteinte : pause de 2 s avant la boucle. |
| `05-animations-reduites-resume-1920x1080.png` | Animations réduites : défilement figé, 8 missions visibles et ligne de résumé « +7 autres missions · 7 plus tard ». |
| `06-groupement-chaudes-reste-1920x1080.png` | Variante d'option « Missions chaudes » : sections « Missions chaudes » et « Le reste des missions ». |
| `07-classique-avant-1920x1080.png` | Skin Classique, slide grille 3×2 à 5 widgets d'origine, code `main` (3.45.3). |
| `08-classique-apres-1920x1080.png` | Même slide Classique, code de la branche (3.46.0) : rendu identique, seules les secondes de l'horloge changent. |

Mesures relevées dans le navigateur (1920×1080) : titre de mission 23 px, lignes de 74 px,
sections 16,5 px, titre de détail 43 px, note 23 px, aucun texte tronqué ; défilement à
30 px/s avec pauses de 2 s en haut et en bas et boucle ; détail sur 15 missions tournant
toutes les 9 s ; dépendances : 3 services, badge « En avant » sur « Support éditeur »
(égalité au nombre de missions, premier service), blocs « +1 » avec titre suivant.
