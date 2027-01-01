# FabBoard 3.49.5 — deuxième passe de cohérence (non-régression 3.49.4)

Captures Playwright (Chromium, 1400 px, cartes 900 × 500 px en échelle 2×) des
écarts corrigés après le contrôle de la 3.49.4 : `before` = `origin/main` (3.49.4), `after` = branche
3.49.5. Les pages de test sont des gabarits locaux temporaires (non commités)
qui chargent les CSS/JS réels et des données simulées.

- `echelle-dependances-2x-before.png` / `echelle-dependances-2x-after.png` :
  Dépendances en échelle 2×. Avant, les titres de missions, le sous-titre et
  les blocs « +N » restaient à 16 px ; après, ils suivent l'échelle (32 px).
- `echelle-depassements-2x-before.png` / `echelle-depassements-2x-after.png` :
  Dépassements en échelle 2×. Avant, le type et les métadonnées restaient à
  15 px et 12 px ; après, ils suivent l'échelle (30 px et 24 px).
- `echelle-horloge-2x-before.png` / `echelle-horloge-2x-after.png` : Horloge
  en échelle 2×. Avant, la date et « Heure actuelle » restaient à 14 px et
  12 px ; après, elles suivent l'échelle (28 px et 24 px).
- `echelle-timer-2x-before.png` / `echelle-timer-2x-after.png` : Timer en
  échelle 2×. Avant, le séparateur restait à 48 px et la date cible à 14 px ;
  après, ils suivent l'échelle (96 px et 28 px), le message de fin aussi.
- `echelle-meteo-2x-before.png` / `echelle-meteo-2x-after.png` : Météo en
  échelle 2×. Avant, l'icône restait à 44 px et la description à 16 px ;
  après, elles suivent l'échelle (bornée par la carte).
- `echelle-horloge-2x-sombre-after.png` /
  `echelle-meteo-2x-sombre-after.png` : même échelle 2× en thème sombre.
- `echelle-missions-2x-before.png` / `echelle-missions-2x-after.png` :
  Missions en échelle 2×. Avant, le bloc résumé (valeur, libellé, état) restait
  à 16 px ; après, il suit l'échelle (32 px).
- `page-web-before.png` / `page-web-after.png` : réglages du widget Page web.
  Avant, le champ « Intitulé » manquait ; après, il est rétabli avec « URL de
  la page » et le rafraîchissement propre. Les champs de carte sans effet
  (fond, affichage, échelle) restent retirés.

Limites honnêtes : les données FabTrack, la météo et les sources sont simulées
dans le navigateur (aucun serveur FabTrack/PretGo joignable ici) ; les pages de
capture ne sont pas une slide enregistrée ni le dashboard public complet. Le
formulaire d'enregistrement de la page de réglages a été vérifié dans un
navigateur avec une API simulée (chargement, ouverture, fermeture, envoi de la
configuration) et par les tests serveur existants. L'iframe réelle de Page web
et un écran TV physique n'ont pas été rejoués visuellement. En échelle 2× sur
une carte basse (560 × 300 px), les listes Dépendances groupées et
Dépassements dépassent la hauteur (groupes suivants ou dernière ligne masqués
par la carte), comme avant la correction : le débordement des cartes basses
est une limite de mise en page préexistante, pas une régression 3.49.5. Les vérifications
de structure et de comportement sont couvertes par
`tests/test_coherence_reglages.py`.
