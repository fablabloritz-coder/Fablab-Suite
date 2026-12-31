# Refonte des widgets FabBoard (31/12/2026)

Version FabBoard : **3.49.0**. Demande de Steven : refonte complète des
widgets sur la charte papier/encre, un seul skin, thème sombre par widget,
couleur de fond par widget (dix accents), réglages communs, suppression de
la Tournée du jour. La référence est le texte de la demande (aucune maquette
dans le dépôt).

## Ce qui change

- **Un seul skin** : `static/css/refonte.css` (chargée en dernier sur le mur et
  les écrans) remplace `pundus.css`, `pundus-animations.css`,
  `pundus-missions.css`, `verre-halo.css` et `pundus-animations.js`, supprimés.
  Le sélecteur Pundus/Classique des Paramètres et le plateau Pundus disparaissent.
  La structure (placement, gabarits, réglages) ne bouge pas.
- **Carte commune** (`templates/widgets/_carte.html`) : en-tête 40 px (picto
  24 px, titre 20 px en majuscules, badge), filet, corps, pied 12 px ; marges
  16/20/24 px ; lignes 44/56 px ; pastille 10 px ; chiffre clé 64–96 px ;
  tableau en-tête 12 px, lignes 40 px, zébrage. Charte claire : panneau
  #f3ecd7, tuile #e8dfc5, encre #1f1e19, trait #cdbf9d, bordure encre 2 px,
  coins 14 px, ombre dure 4 px 4 px, grain. Thème sombre par widget : page
  #1a1914, panneau #24221b, tuile #302d24, encre #f3ecd8, atténué #bfb59d,
  trait #5a5440, pastilles rouge #f2857f, jaune #f6c445, bleu #6dc7e8, vert
  #5ad3a8.
- **18 widgets refaits** : horloge, compteurs, activités, stats, consommations,
  machines, dépassements, imprimantes, image, gif, vidéo, page web, texte
  libre, timer, météo (balisage refait, script d'origine conservé), menus,
  dépendances, missions (détail « DÉTAIL · MISSION n SUR x », 8 s/mission,
  rotation conservée au rafraîchissement, détail masqué si trop étroit).
- **Dix accents de fond** + Neutre ; en fond accent : encre #1f1e19, voile
  clair 35 %, filets encre, couleurs de sens ramenées à l'encre.
- **Réglages communs** (une seule fois dans `slides.js`, ordre fixe) :
  Intitulé, Couleur de fond, Clair/Sombre (clair par défaut), Échelle, Source
  de données (si l'appli), Rafraîchissement (0 = page, min 5 s). Plus de
  libellés Pundus/Classique ; « Fond du widget » d'Horloge/Timer retiré,
  images de fond conservées.
- **Tournée du jour retirée** : template, route `/api/pretgo/tournee`,
  enrichissement annuaire, registre et migration de suppression ; une slide
  qui contient le widget s'affiche sans erreur (le widget est ignoré).
  Anciens codes `fabtrack`, `graph_conso`, `machines`, `missions` remappés.
- **Polices** : Inter Tight + Inter (woff2 latin et latin-ext, licences OFL)
  dans `static/fonts/`, plus aucun appel Google Fonts.

## Contrôles effectués

- `cd FabBoard && python -m unittest discover -s tests` : **424 tests OK**
  (dont `tests/test_refonte_widgets.py` : contrastes WCAG calculés sur les
  jetons réels — encre sur panneau/tuile clair et sombre, atténué clair
  5,7:1, atténué sombre 6,8:1, encre sur les dix accents ≥ 4,98:1, pastilles
  de sens sombres ≥ 5,5:1 —, ordre du bloc commun, accents, polices locales,
  suppression de la Tournée, migration).
- Captures Playwright (Chromium, viewport 1920×1080) sur une base temporaire
  avec le même jeu de huit widgets par slide, avant (main 3.48.1) et après :
  - `00-avant-clair-grille-1.png`, `00-avant-sombre-grille-1.png`,
    `00-avant-clair-grille-2.png`, `00-avant-sombre-grille-2.png` ;
  - `02-refonte-clair-grille-1.png`, `03-refonte-sombre-grille-1.png`,
    `04-refonte-clair-grille-2.png`, `05-refonte-sombre-grille-2.png` ;
  - `06-refonte-accents-1.png`, `07-refonte-accents-2.png` (huit accents) ;
  - `08-refonte-slide-widget-retire.png` (slide avec une référence
    `pretgo_tournee` orpheline : s'affiche sans erreur, widgets visibles).
- Aucun débordement mesuré (`scrollWidth/scrollHeight` des cartes) sur les
  sept slides ; seules erreurs console : HTTP 502 des appels externes
  FabTrack/PretGo absents dans l'environnement de capture.

## Ce qui n'a pas pu être vérifié visuellement

- **Données réelles** : FabTrack, PretGo et l'API météo ne sont pas joignables
  depuis l'environnement de capture ; les widgets correspondants sont donc
  vus à l'état vide ou en erreur (« FabTrack non connecté », météo depuis un
  cache), pas avec des listes, tableaux ou missions remplis. La rotation du
  détail de mission, les pastilles de service et les tableaux zébrés sont
  couverts par les tests Node/Python, pas par une capture avec données.
- **`pretgo_menus`** : masqué par défaut (drapeau
  `FABSUITE_MENU_SEMAINE_ENABLED`), non présent dans les captures.
- **GIF, vidéo, image avec fichier, page web chargée** : vus seulement à
  l'état vide (aucun média ni URL fournis).
- La bascule « échelle » sur de très grandes tuiles (plein écran 4K) et le
  rendu sur un vrai poste avec polices système/emoji complets restent à
  regarder par Steven.
