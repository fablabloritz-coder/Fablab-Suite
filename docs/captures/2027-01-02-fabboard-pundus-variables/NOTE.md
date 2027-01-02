# Skin Pundus et variables à trois niveaux — vérification visuelle (02/01/2027)

Version FabBoard : **3.51.0**. Base : `main` (`90176507`), branche
`feat/fabboard-pundus-skin`. Captures Playwright (Chromium headless,
1920×1080) sur une base SQLite temporaire avec des données simulées côté
navigateur (mêmes fixtures missions, dépendances, météo, activités, compteurs
et imprimantes que les captures du 01/01/2027).

## Captures

- `avant-mural-clair.png` / `apres-mural-clair.png` : slide `mural_pundus`
  (Missions, Horloge, Météo, Dépendances) en thème clair.
- `avant-mural-sombre.png` / `apres-mural-sombre.png` : même slide en thème
  sombre (thème global `dark` et widgets `sombre`).
- `avant-petite-clair.png` / `apres-petite-clair.png` : grille 4×2 de huit
  widgets (petites tuiles) en thème clair.
- `avant-petite-sombre.png` / `apres-petite-sombre.png` : même grille en
  thème sombre.
- `apres-plein-clair.png` / `apres-plein-sombre.png` : slide 1×1 (`small`,
  Missions seule) pour exercer la taille `plein` hors murale ; pas de capture
  avant équivalente (la slide n'existe que dans le script de capture).
- `avant-mesures.json` / `apres-mesures.json` : mesures de débordement
  (`scrollWidth`/`scrollHeight` des cartes et zones de compteurs), skin et
  thème appliqués.

Avant = `main` `90176507` (refonte 3.49–3.50, fond crème uniforme).
Après = branche 3.51.0 (skin Pundus par défaut, thème Classique conservé).

- `classique-mural-clair.png` / `classique-petite-clair.png` : skin Classique
  (`style=classique`) sur la branche 3.51.0, comparé à `avant-*` : même rendu
  crème uniforme, mêmes tailles et mêmes positions, débordement nul
  (`classique-mesures.json`).

## Résultats mesurés

- Skin après : `pundus` sur les quatre captures ; thème `clair` / `sombre`
  appliqué via `/api/theme` (`data-fb-skin` et `data-fb-theme`).
- Débordement cartes : `overflowX = 0`, `overflowY = 0`, `horsCarte = 0` sur
  les 4 cartes murales et les 8 tuiles des deux thèmes.
- Zones de compteurs Missions : `overflowX = 0`, bord droit dans la carte
  (1376 px en mural, 341 px en petite tuile).
- Tailles observées : Missions en `murale` sur la slide Mural, `plein` sur
  la slide 1×1, `tuile` sur la petite grille ; les autres widgets en `tuile`
  ou `large` selon leur case. Débordement nul aussi pour les deux captures
  `plein` (`overflowX = 0`, `overflowY = 0`, `horsCarte = 0`).
- Variables : `refonte.css` et les styles inline des widgets ne contiennent
  plus aucun hexadécimal, rgba ni px hors définitions de jetons et seuils de
  requête (valeurs centralisées dans `fabboard-tokens.css`, section 4).
- Aucune erreur console (`erreurs = []`) sur les quatre captures après.

## Limites honnêtes

- Les données FabTrack, la météo et les services externes sont simulées dans
  le navigateur : aucun serveur FabTrack/PretGo réel n'est joignable ici.
- L'icône emoji de la Météo n'est pas rendue dans Chromium headless sans
  police emoji système (carré vide visible sur les captures avant et après) :
  ce défaut d'environnement de capture n'est pas causé par le skin.
- Le skin Classique est recapturé en mural et petite grille clair
  (`classique-*`) ; son rendu reste celui de la refonte 3.49–3.50. Le contrôle
  visuel sur le serveur maison reste à faire par Steven.
- Les widgets Image/GIF/Vidéo/Page web, le Menu de la semaine et les autres
  slides de la grille 3×3 ne sont pas capturés ici ; ils partagent les mêmes
  jetons de carte et de taille.
