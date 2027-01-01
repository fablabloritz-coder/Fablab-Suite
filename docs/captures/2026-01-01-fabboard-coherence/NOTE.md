# FabBoard 3.49.4 — cohérence des réglages et de l'affichage

Captures Playwright (Chromium, 1900 px de large) des cas corrigés, rendu réel
des templates FabBoard avec des données simulées : `before` = archive de
`origin/main` (3.49.3), `after` = branche 3.49.4. Les pages de test sont des
gabarits locaux temporaires (non commités) qui chargent les CSS/JS réels.

- `compteurs-before.png` / `compteurs-after.png` : les trois cases décochées.
  Avant, un bloc « À faire » restait affiché avec un pied « Période » vide ;
  après, message « Aucun compteur affiché » centré et plus de pied Période.
- `fond-image-before.png` / `fond-image-after.png` : Horloge et Timer avec une
  image de fond. Avant, l'image s'insérait dans le corps et poussait l'heure et
  le compte à rebours hors carte ; après, elle couvre la carte derrière le
  contenu (opacité 0,22).
- `echelle-before.png` / `echelle-after.png` : même widget en échelle 1× puis
  échelle 2×. Avant, les deux rendus étaient identiques (règles px fixes de la
  refonte) ; après, titres, textes, tableaux, chiffres et texte libre grandissent
  (ex. titre 20 px → 40 px, chiffre 64 px → 79,9 px dans une carte de 900 px).
- `dependances-before.png` / `dependances-after.png` : option « Afficher la
  dernière étape » cochée, mode groupé par service. Avant, l'étape n'apparaissait
  pas ; après, l'auteur et l'étape sont visibles sous la mission.
- `meteo-before.png` / `meteo-after.png` : source Nancy (7 °C) + ville de
  remplacement « Paris, FR » (21 °C). Avant, Nancy restait affichée ; après,
  Paris, FR et 21 °C.
- `conso-before.png` / `conso-after.png` : consommation avec le réglage par
  défaut, carte haute. Avant, 6 lignes (repli du template) ; après, 10 lignes,
  comme le réglage par défaut.

Limites honnêtes : les données FabTrack, la météo et les sources sont simulées
dans le navigateur (aucun serveur FabTrack/PretGo joignable ici) ; les pages de
capture ne sont pas une slide enregistrée ni le dashboard public complet ; le
thème sombre, la refonte sur un vrai écran TV et le widget Page web (iframe
réelle) n'ont pas été rejoués visuellement. Les vérifications de structure et
de comportement sont couvertes par `tests/test_coherence_reglages.py`.
