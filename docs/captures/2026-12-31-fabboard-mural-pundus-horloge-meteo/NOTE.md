# Rendu final Horloge et Météo — tableau de bord mural Pundus (31/12/2026)

Retour de Steven après la 3.47.0 : seuls les widgets Horloge et Météo du
tableau de bord mural Pundus n'étaient pas encore au niveau de rendu de la
maquette validée. Missions, Dépendances externes et la charte commune ne sont
pas touchés.

Version FabBoard : **3.47.1** (correction de rendu).

## Ce qui change

- **Horloge**
  - Heure agrandie pour occuper la largeur utile de la carte, comme sur la
    maquette (82 px pour 384 px utiles) : à 1920 la colonne de droite fait
    505 px, l'heure occupe donc toute la largeur (facteur calculé sur la
    largeur de la carte, borné par la hauteur). La forme la plus longue
    `HH:MM:SS` tient sans déborder ; la forme 12 h (`AM/PM`) a un facteur
    plus petit.
  - Le grand soleil beige en filigrane derrière l'heure est supprimé.
  - Tailles et espacements de la maquette : icône 46 px dans un carré sombre
    arrondi, « HEURE ACTUELLE » 20 px, date 18,5 px, pied
    « LORITZ'LAB » / « NANCY » 12 px, marges 20/24/16 px.
  - Le réglage existant « Afficher les secondes » et le format 24 h/12 h sont
    respectés (aucun changement de format côté FabBoard).
- **Météo**
  - « 7°C » agrandi et proportionné à la largeur de la carte (98 px pour une
    carte de 440 px sur la maquette, soit environ 112 px à 1920), borné par la
    hauteur ; il occupe la largeur côté gauche, aligné en bas avec le bloc
    texte.
  - Voile nuage : couleur `#2a9bc9`, opacité 0,8, 232×156 px, collé à
    -26 px à droite et -28 px en bas, derrière le texte. Le fond bleu de la
    maquette (`#43b6e7`) est conservé aussi en mode de page clair : l'ancien
    fond `#35a9d8` rendait le nuage presque invisible.
  - « Couvert » 25 px et « NANCY, FRANCE » 13,5 px (majuscules espacées),
    collés à droite de la température, alignés en bas sur sa ligne ; l'écart
    description / ville est corrigé (3 px, comme la maquette).
  - Icône trait 45 px, titre « MÉTÉO » 21 px.
- **Thème sombre** : mêmes proportions et géométrie, palette sombre
  (Horloge `#22231e` / encre `#f3ebd4`, Météo `#1b5c78` / encre `#f3ebd4`,
  nuage `#0f4057` opacité 0,7).
- **Portée** : toutes les règles sont limitées à
  `body.dashboard-tv.pundus #dashboard-container.slide-mural-pundus` et aux
  widgets `horloge` et `meteo` du gabarit. Missions, Dépendances externes,
  autres slides Pundus et skin Classique restent intacts.
- **Grille inchangée** : la hauteur de la carte Météo suit la rangée 20 % du
  gabarit mural (202,6 px à 1920 contre 206 px sur la maquette) ; la carte
  Horloge mesure 222,8 px (maquette 222 px). Les tailles internes sont celles
  de la maquette.

## Captures (Playwright, Chromium, viewport 1920×1080)

Météo de démonstration fictive « Couvert 7°C, Nancy, France » (réponse
`/api/meteo` interceptée dans le test pour être identique à la maquette) ;
heure et date réelles du serveur local.

- `01-avant-colonne-droite-3.47.0.png` : colonne de droite de la 3.47.0
  (découpe de `02-apres-pundus-mural.png` de la retouche précédente) :
  `01:48` petit + soleil en filigrane, nuage pâle, textes trop petits.
- `02-apres-colonne-droite.png` : même cadrage sur la branche 3.47.1 :
  `HH:MM:SS` plein cadre, sans filigrane, nuage visible, textes et icônes aux
  tailles de la maquette.
- `03-comparaison-maquette.png` : côte à côte, à gauche la maquette validée
  (branche figée `captures/fabboard-pundus-refonte-2026-12-30`), à droite le
  tableau de bord FabBoard 3.47.1 recadré sur la colonne de droite.
- `04-theme-sombre-colonne-droite.png` : widgets Horloge et Météo en thème
  sombre (page sombre), mêmes proportions.
- `05-cas-charge-colonne-droite.png` : cas chargé — `14:32:08`,
  `mercredi 30 septembre`, `-12°C`, « Averses de pluie légère »,
  « NANCY, FRANCE ». Contrôles des rectangles au navigateur : heure, date,
  pied, température, description et ville dans la carte, sans chevauchement.
- `06-classique-avant.png` / `07-classique-apres.png` : skin Classique avec
  l'ancienne puis la nouvelle feuille `pundus-missions.css` (même serveur,
  même état, heure masquée, animations coupées). Les deux fichiers sont
  **identiques octet pour octet** (SHA-256
  `5c3ded3ba42682714011f4793277c357ac8d0164e67dbbb1e0052e3c9759413b`).

## Vérifications

- Suite FabBoard : `cd FabBoard && ../.venv/bin/python -m unittest discover -s tests`
  → **572 tests OK** (dont 2 nouveaux garde-fous : heure dimensionnée sur la
  largeur sans filigrane, température/nuage/textes de la maquette et fond bleu
  conservé en mode clair).
- Notes de version et changelog : `release_notes_gen.py --check` et
  `changelog_gen.py --check` OK (31 versions conservées dans l'historique).
- Navigateur 1920×1080 : captures ci-dessus ; mesures des boîtes (icône 46 px,
  libellé 20 px, date 18,5 px, pied 12 px, titre 21 px, icône météo 45 px,
  température 25 px / 13,5 px, nuage 232×156 px) et contrôle des débordements
  sur le cas chargé.
- Passe de code review : un point corrigé pendant la passe — l'alignement
  grille de la température étirait l'écart entre « Couvert » et
  « NANCY, FRANCE » ; la 3e rangée est maintenant bornée à la hauteur de la
  ville, ce qui rétablit l'empilement de la maquette.
- Notes de version : la génération par défaut tronque l'historique à 30
  entrées ; l'entrée 3.25.0 a été conservée pour ne pas supprimer d'historique
  sans rapport avec cette correction.

## Ce qui n'a pas été vérifié

- Les données réelles FabTrack et météo du lycée, et le déploiement sur le
  serveur du lycée (non demandé, stable non touchée).
- Les autres tailles d'écran et navigateurs : seule la résolution 1920×1080
  (Chromium) a été capturée.
- Les tests racine complets du dépôt (seule la suite FabBoard a été lancée).
- Le parcours de clic dans l'éditeur de slides : aucun réglage n'a été ajouté
  ou modifié, seul le rendu CSS change.
