# Propositions d'amélioration des widgets FabBoard — 17/12/2026

## Cadrage

- **Avant** : `main` à `13d0ba1`, FabBoard **3.27.0** (copie temporaire du dépôt).
- **Après** : branche `feat/fabboard-propositions-widgets`, FabBoard **3.28.0** (arbre de travail, mêmes données).
- Banc Playwright local : copies temporaires isolées, bases SQLite dédiées, faux serveur FabTrack sur `127.0.0.1:5566`, serveurs FabBoard dédiés.
- PrêtGo reste **masqué par défaut** : `/api/widgets` renvoie 17 widgets sans widget PrêtGo avant et après. Les captures des Menus PrêtGo sont prises uniquement avec `FABSUITE_PRONOTE_ENABLED=1` et une route `/api/pretgo/menus` simulée par Playwright ; aucun code PrêtGo n'est modifié.
- Les mesures détaillées (DOM, styles calculés, hauteurs, pages, thèmes) sont dans `metrics-avant-apres.json`.

## Captures

| Fichier | Contenu |
|---|---|
| `avant/` et `apres/horloge-timer-{1920x1080,1024x768}.png` | Horloge (24 h, 12 h clair, date masquée) et Timer (compact > 24 h, < 1 h, échéance « Terminé depuis … », message personnalisé, compact désactivé) |
| `avant/` et `apres/missions-{1920x1080,1440x900,1024x768}.png` | Widget Missions en thème sombre et clair : bannière chaude unique, service, « En retard 4 j », auteur, pastilles de filtre par service |
| `avant/` et `apres/missions-nombre-1-1920x1080.png` | Réglage `nombre_chaudes=1` respecté (1 mission chaude, les autres au tableau) |
| `apres/missions-rotation-1920x1080.png` | Rotation des missions chaudes après 9 s (`2 / 3`, deuxième mission) |
| `avant/` et `apres/listes-{1920x1080,1024x768}.png` | Activités, Consommations, Stats, Imprimantes, Missions, Dépendances, Horloge, Timer sur la même slide |
| `avant/` et `apres/listes-attente-9s-1024x768.png` | Même slide après ~9,6 s : avancement automatique des listes |
| `avant/` et `apres/listes-slide-fixe-1920x1080.png` | Slide fixe unique : aucune avancement automatique (`slideRotation=fixe`, `rotationAuto=false`) |
| `avant/` et `apres/pretgo-menus-{1920x1080,1024x768}.png` | Menus PrêtGo (drapeau de test + route simulée) avant/après défilement |
| `avant/` et `apres/pretgo-menus-clair-1920x1080.png` | Menus PrêtGo en thème clair |

## Mesures clés

### Horloge

- Avant : `Jeudi 17 décembre 2026` avec `text-transform: capitalize` ; après : `jeudi 17 décembre`, casse `none`.
- 12 h : période `PM` discrète (`23,28 px`, opacité `0,72`) après le temps ; casse et format identiques au premier rendu et aux ticks.
- Date masquée : `.horloge-top` passe de `display: block` à `display: none`, sans trou ; l'heure reste centrée.
- Heure serveur : `startClockTimer()` attend `syncServerTime()` avant `updateClock()` ; le Timer lit `getServerNow()`.

### Timer

- Avant : toujours 4 cellules (`jours`, `heures`, `min`, `sec`), y compris `00:00:00:00` à l'échéance.
- Après : compact 2 cellules (`jours + heures` pour 2 j 5 h, `minutes + secondes` pour 12 min), chiffres `96 px` (51,6 px avant sur la même tuile) ; `affichage_compact=false` conserve 4 cellules.
- Échéance : grille masquée et remplacée par « Terminé depuis 2 h » ou le message personnalisé « C'est l'heure ! ».

### Missions

- Avant : 3 mini-cartes chaudes (bordure gauche neutre), aucune pastille de filtre.
- Après : 3 bannières chaudes dans le DOM dont 1 seule active (`.est-active`) ; bordure et fond dégradés par service (`CMIL`), service, catégorie, urgence, épingle, « En retard 4 j » sans parenthèses, auteur (`Ada Lovelace`) et avatar uniques.
- Rotation : titre actif passé de `Relance convention CMIL` à `Affiches exposition atelier`, compteur `1 / 3` → `2 / 3` après ~9 s.
- Filtre par service : 5 pastilles à 1920 (une seule page), 2 pages à 1024 (`scrollWidth=518`, `clientWidth=491`) avec passage en page 1 après ~9 s.
- `nombre_chaudes=1` : compteur `1`, une bannière affichée.
- Thème clair et sombre : bannières, pastilles, tableau et badges lisibles (captures couleurs calculées).
- Tuile étroite (`missions-etroit`, 1024) : la bannière masque description et dernière étape pour garder service, titre, « En retard 4 j » et auteur visibles ; ces éléments restent dans le DOM pour le tableau et les grandes tuiles.

### Listes TV (pagination toutes les 9 s)

- Avant : seules les Dépendances défilaient (minuteur local ~10 s) ; Activités, Consommations, Stats, Missions, Imprimantes et Menus PrêtGo restaient bloqués en haut malgré un débordement.
- Après, 1920×1080 : Activités 3 pages (456 px), Consommations 3 pages (456 px), Stats 3 pages (232 px), Missions 5 pages (426 px), Dépendances défilement local (443 px), Imprimantes non débordante (1 page), Menus PrêtGo 7 pages (169 px). Après ~9,6 s : page 1 sur chaque liste débordante.
- Après, 1024×768 : Activités 8 pages (250 px), Consommations 8 pages (157 px), Stats 4 pages (282 px), Imprimantes 2 pages (208 px), Missions 13 pages (229 px), Dépendances 195 px, Menus PrêtGo 24 pages (100 px) ; toutes avancent en page 1.
- Slide fixe : `slideRotation=fixe`, `rotationAuto=false`, `scrollTop=0` et page 0 après 9,6 s ; la pause est partagée par tous les widgets via `FabBoardAutoScroll.estRotationAuto()` et l'événement `fabboard:rotation`.

## Vérifié

- Captures Playwright Chromium lues visuellement (aperçus) : Horloge/Timer avant/après, Missions sombre/clair à 1024 et 1920, rotation, `nombre_chaudes=1`, listes avant/après, PrêtGo sombre/clair.
- Mesures JSON ci-dessus, `node --check` sur les JS modifiés/nouveaux, suite FabBoard complète (**389 tests OK**), contrôles `release_notes_gen.py --check` et `changelog_gen.py --check`.

## Non vérifié visuellement / limites

- Aucun écran TV physique, navigateur de TV ou plein écran réel (captures Playwright desktop uniquement) ; pas de test tactile ni de lecture à distance réelle.
- Données réelles et vrais serveurs FabTrack, PrêtGo, Repetier/PrusaLink non testés : fixtures et faux serveurs locaux.
- Modale `/slides` de configuration non cliquée pour les nouveaux champs (`nombre_chaudes`, `affichage_compact`, `message_fin`) ; les définitions et le rendu sont couverts par les tests.
- Média vidéo réel non testé (`ffmpeg` absent).
- Aucun déploiement serveur ; PrêtGo non modifié et toujours masqué par défaut.
