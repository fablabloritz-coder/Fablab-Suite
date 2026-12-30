# FabBoard — widget Missions Pundus, refonte de l'agencement (30/12/2026)

Captures Playwright 1920 × 1080 sur une base SQLite temporaire (hors dépôt)
avec 8 missions d'essai (2 épinglées, 2 en cours, 2 en retard, catégories
Maintenance / Impression 3D / Bois / Numérique / Administratif, notes,
dernières étapes, auteurs). Thème clair Pundus, branche
`freebuff/fabboard-missions-pundus`.

| Fichier | Scénario | Constat visuel |
|---|---|---|
| `01-grand-deux-panneaux-1920x1080.png` | Missions plein cadre, 1886 × 1046 | Deux panneaux dans le même cadre. À gauche : bandeau « 5 missions à faire » + badge « 2 en cours · 2 en retard », « Missions chaudes » (3) et « Le reste des missions » (4). Les 4 premières lignes tiennent (3 chaudes + 1 reste), les 3 suivantes sont coupées sans réduire le texte. À droite : détail de la mission n° 102 (1 / 4), ligne correspondante surlignée (liseré + fond ambré, sans clignotement), barre de progression en bas. |
| `02-grand-rotation-suivante-1920x1080.png` | Même cadre ~9,4 s plus tard | Rotation autonome : détail passé à la mission n° 101 (2 / 4), surlignage déplacé sur sa ligne, barre de progression relancée. Aucun clic, aucun bouton « Voir détails », aucun texte « Sélectionnez une mission ». |
| `03-petit-cadre-colonne-droite-1920x1080.png` | Missions dans la carte en haut à droite, 445 × 618 | Repli : détail masqué, rotation arrêtée (aucune ligne surlignée). Bandeau de compteurs en grand, puis « Missions chaudes » en une seule ligne lisible (titre 18,5 px calculés, badge 13 px) avec étiquettes catégorie / état / urgence / épingle / échéance sur leur propre ligne, note coupée aux espaces, étape et auteur. 7 lignes masquées par manque de place ; les missions chaudes restent prioritaires. |
| `04-grand-echelle-1-5-1920x1080.png` | Missions plein cadre avec `echelle: 1.5` | Le curseur agit sur l'intérieur : numéro de compteur 81,1 px contre 54,1 px à l'échelle 1, titre de ligne 28,8 px contre 19,2 px (rapport 1,5). Moins de lignes tiennent (2 chaudes) mais le texte n'est jamais réduit pour les faire tenir. |
| `05-repli-cadre-etroit-1920x1080.png` | Missions dans une case droite plus basse, 445 × 515 | Repli dans une case plus basse : détail masqué, rotation arrêtée, bandeau « 5 missions à faire » + badge en grand (numéro 34 px), une mission chaude complète lisible, 7 lignes coupées. |
| `06-variante-accent-rouge-1920x1080.png` | Missions plein cadre avec accent `rouge` | Le rouge Pundus reste disponible comme accent de catégorie du widget : bandeau de titre, cadre, liseré de détail, pastilles de catégorie, points de catégorie et liserés des lignes en rouge `#ea524e`, papier beige conservé. |

## Contrôles automatisés dans le script de capture

- Rotation : détail n° 102 → n° 101 après ~9 s ; compteur 1 / 4 → 2 / 4 ;
  ligne active déplacée en même temps ; barre de progression animée.
- Ordre : missions chaudes d'abord, puis retard / priorité ; seules les
  lignes visibles (non coupées) participent à la rotation.
- Repli : `missions-detail` en `display: none`, aucun surlignage actif,
  lignes chaudes conservées en premier, lignes excédentaires en
  `display: none`. Seuil deux panneaux : largeur ≥ 900 px et hauteur ≥ 520 px
  (un cadre 900 × 360 tombe donc en repli au lieu de tronquer le détail).
- Échelle : `--ws` 1,5 appliqué aux tailles intérieures (ratio mesuré 1,5) ;
  la feuille `pundus-missions.css` est limitée à `body.dashboard-tv.pundus`
  et à `data-widget-code="fabtrack_missions"` (test dédié).
- Débordement horizontal : aucun sur les lignes visibles en petit cadre
  (`scrollWidth = clientWidth = 336 px`).
- Détail : si une note très longue dépasse la hauteur du panneau, seule la
  typographie du détail est resserrée par `--detail-fit` ; la liste n'est
  jamais réduite. Le service n'est masqué quand il a le même nom que la
  catégorie que sous Pundus (Classique inchangé).

## Non vérifié visuellement

- Téléviseur physique, box et polices autres que celles de Chromium headless.
- Vraies données FabTrack : jeu d'essai local uniquement (l'API réelle n'a
  pas été branchée pour ces captures).
- Thème Pundus sombre et skin Classique : seules les captures Pundus clair
  ont été prises ; la feuille ajoutée est sans effet hors Pundus, et les
  tests existants des autres skins restent verts.
- Autres résolutions / orientations et rotation sur plusieurs heures.
- Les autres widgets (horloge, météo, compteurs, répartition, timer) sont
  visibles inchangés sur les captures 03, 04 et 05 ; aucun sélecteur ne les
  cible dans la nouvelle feuille.

## Points à décider

- La petite carte de la colonne droite n'affiche qu'une seule mission
  chaude complète à 1920 × 1080 pour garder un texte lisible ; si Steven
  préfère deux lignes, il faudra tronquer la note à une ligne dans ce
  format.
- L'accent par défaut de Missions reste la teinte « planning » (jaune)
  choisie par le tableau de bord ; le rouge Pundus est disponible en
  sélectionnant l'accent « rouge » (capture 06).
- Le détail affiche la note complète, la dernière étape (avec le nombre
  d'étapes) et l'auteur ; `/missions/api/list` n'expose pas la liste
  complète des étapes. Si Steven veut toutes les étapes dans le panneau,
  il faudra ajouter leur lecture côté FabBoard/FabTrack.
