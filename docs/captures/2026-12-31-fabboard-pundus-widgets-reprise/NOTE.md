# Reprise des widgets Pundus hors maquette murale (31/12/2026)

Demande de Steven : « le design me satisfait. Il va falloir retravailler le
reste des widgets en ce sens, par exemple le widget timer a des soucis de
placement et de proportionnalité, pas de couleur de fond personnalisé, le
widget Horloge a une animation horloge qui ne va pas avec le design général.
Lors d'un redimensionnement du widget missions qui ne permet pas l'affichage
du bloc de droite (détails de mission) le fond des missions devient
transparent ce qui rend difficile la lecture ».

Version FabBoard : **3.48.0** (reprise des widgets Pundus).

## Ce qui change

### Timer Pundus (toutes tuiles et plein écran)

- Bloc `Timer Pundus` ajouté en fin de `FabBoard/static/css/pundus.css`,
  réservé à `body.dashboard-tv.pundus ... [data-widget-code="timer"]`.
- En-tête cohérent avec les autres panneaux : Luckiest Guy, encre
  `--p-ink`, icône sablier transformée en tache d'encre (26–34 px bornés par
  requêtes de conteneur), trait de feutre sous le titre.
- Chiffres, libellés, date et marges dimensionnés par requêtes de conteneur
  (`container-type: size` sur `.widget-timer`, `inline-size` sur
  `.timer-unit`) : `font-size: calc(min(58cqw, 34cqh) * var(--ws, 1))` pour
  les chiffres, `space-between` pour répartir titre / chiffres / date dans
  la hauteur. La grille de cellules passe en `--p-tile` + grain, encre
  `--p-ink`, bordure encre épaisse et ombre décalée : plus de placement fixe
  ni de tailles incohérentes entre petite tuile, tuile large et plein écran.
- Fond : palette `--p-panel` quand `data-tone` est posé (les 10 accents,
  thème clair et sombre), jaune Pundus d'origine sans accent et sur
  « Automatique » (`TONS_PAR_DEFAUT` inchangé, aucune entrée Timer).
- Le rendu Classique n'est pas touché (règles strictement limitées à
  `body.dashboard-tv.pundus`).

### Horloge Pundus (partout)

- Le cadran analogique `.anim-horloge-dial` est retiré en Pundus partout :
  styles et `@media` aiguilles supprimés de `pundus-animations.css`,
  `svgDial()` / `initHorloge()` retirés de `pundus-animations.js`, règle
  murale supprimée de `pundus-missions.css`.
- L'Horloge garde partout la présentation numérique validée de la maquette
  (heure pleine largeur, grande typo, date, iconographie de l'en-tête) et
  l'animation sobre de bascule des minutes (`majHorloge`, groupes
  `.anim-horloge-groupe` / `.anim-horloge-sep`) est conservée.
- Classique inchangé.

### Missions Pundus en mode repli

- Bloc `Missions Pundus en repli` ajouté dans `pundus-missions.css` : en
  `.missions-repli`, le widget porte lui-même le fond opaque
  `--p-panel` + grain (`--p-grain`), et non plus seulement la cellule.
- Toutes les surfaces du repli redeviennent solides : bandeau de compteurs,
  cartes chaudes, lignes du tableau et lignes paires en `--p-tile` + bordure
  encre, pastilles neutres opaques. Contraste encre/tuile >= 4,5 garanti
  pour les 10 accents, en clair et en sombre (vérifié par test).
- **Honnêteté sur la reproduction du bug** : dans Chromium local, la cellule
  `.dashboard-widget` est toujours restée opaque dans tous les cas testés
  (1/4 de tuile, mur étroit, bas, clair/sombre, avec et sans accent). Le
  « fond transparent » signalé n'a donc pas pu être reproduit au niveau du
  panneau extérieur. Ce qui a été mesuré avant correction, ce sont les
  surfaces internes du repli effectivement translucides : bandeau
  `color-mix(--p-panel 18%, transparent)`, lignes `color-mix(ink 4%,
  transparent)`, pastilles neutres transparentes. La correction rend le
  widget opaque et solidifie ces surfaces, ce qui couvre le symptôme même
  si la cause exacte côté Steven (navigateur/version différente) n'a pas été
  reproduite à l'identique.

### Autres widgets à x1

- Contrôle automatisé de débordement sur Compteurs, Imprimantes, Activités,
  FabTrack stats, PretGo menus et Texte libre en tuiles Pundus x1 : aucun
  débordement (seule la barre de progression des imprimantes dépasse
  volontairement son conteneur de remplissage). Aucune refonte nécessaire.

## Captures (Playwright, Chromium, viewport 1920×1080)

Captures avant obtenues avec les feuilles `main` (3.47.2) servies à
l'identique, puis après avec les feuilles de la branche. Cache navigateur et
service worker vidés entre chaque capture.

- Timer tuile clair sans accent : `01-timer-tuile-clair-sans-accent-avant.png`
  / `-apres.png`.
- Timer tuile sombre accent violet :
  `02-timer-tuile-sombre-accent-avant.png` / `-apres.png`.
- Timer plein écran clair sans accent :
  `03-timer-plein-clair-sans-accent-avant.png` / `-apres.png`.
- Timer plein écran sombre accent violet :
  `04-timer-plein-sombre-accent-avant.png` / `-apres.png`.
- Horloge hors mur Pundus, clair et sombre (le cadran en bas à droite dispa-
  raît) : `05-horloge-hors-mur-clair-avant.png` / `-apres.png`,
  `06-horloge-hors-mur-sombre-avant.png` / `-apres.png`.
- Missions en repli, clair : `07-missions-repli-clair-avant.png` /
  `07-missions-repli-clair-apres.png`.
- Missions en repli, sombre : `10-missions-repli-sombre-avant.png` /
  `10-missions-repli-sombre-apres.png`.
- Missions tailles intermédiaires (après) : `08-missions-repli-limite-clair.png`
  (cellule 880 px CSS, repli opaque) et `09-missions-deux-panneaux-clair.png`
  (cellule 943 px CSS, deux panneaux ans trou de fond) ; `08` avant :
  `08-missions-repli-limite-clair-avant.png`.
- Classique : `11-classique-avant.png` / `11-classique-apres.png` — heure et
  minuteur figés sur 12:00:00 pour une comparaison déterministe ; pixels
  identiques (0 pixel différent) et SHA-256 identique
  `2e50a225a62c4c5904bad19841cd2285fccd0c4e7a97856c22aaea544c1f1c6e`.
- Autres widgets à x1 : `12-autres-widgets-x1.png`.

## Vérifications

- Suite FabBoard complète : `cd FabBoard && ../.venv/bin/python -m unittest
  discover -s tests` → **577 tests OK** (574 avant + 3 nouveaux
  garde-fous : Timer Pundus, Missions repli, Horloge sans cadran).
- Notes de version et changelog : `release_notes_gen.py --check` et
  `changelog_gen.py --check` OK (voir CI).
- Revue de code : règles Pundus toutes préfixées `body.dashboard-tv.pundus`,
  aucune couleur figée dans le bloc Timer, contrastes couverts par tests,
  Classique non ciblé.

## Ce qui n'a pas été vérifié

- Le bug « fond transparent » extérieur du repli Missions n'a pas été
  reproduit au pixel près (cellule toujours opaque dans Chromium local) ;
  voir la note ci-dessus.
- Les données réelles FabTrack / météo du lycée (instance locale avec données
  simulées), le déploiement serveur (non demandé, stable non touchée) et les
  autres slides Pundus au-delà des widgets listés.
- Le rendu dans un autre navigateur que Chromium.
