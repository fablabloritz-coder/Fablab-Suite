# Accent de catégorie sur le fond des widgets Pundus (31/12/2026)

Demande de Steven : « je voudrais que l'accentuation de couleur s'applique
sur le fond des widgets (à la place de base crème ou de la couleur bleu du
widget météo) ».

Version FabBoard : **3.47.2** (correction de rendu).

## Ce qui change

- **Palettes d'accent étendues à tous les panneaux Pundus** : les règles
  `[data-tone]` de `pundus.css` (palettes `--p-panel`, `--p-ink`, `--p-line`,
  `--p-tile`, `--p-track` + jetons `--vh-*`), auparavant limitées à
  `[data-widget-code="fabtrack_missions"]`, s'appliquent désormais à tout
  `.dashboard-widget` Pundus porteur de `data-tone`, en mode normal et en
  `body.dashboard-tv.pundus.vh-clair`. Contrastes encre/panneau et
  encre/tuile >= 4,5 (WCAG AA) pour les 10 teintes dans les deux modes.
- **Sans data-tone, rien ne change** : chaque widget garde exactement sa
  couleur Pundus d'origine (Horloge et PretGo menus crème, Météo et
  Compteurs bleu, Timer et Activités jaune, FabTrack stats et Imprimantes
  menthe, Dépendances crème). « Aucun » retire `data-tone` ; « Automatique »
  garde `TONS_PAR_DEFAUT` (Compteurs et FabTrack stats = production,
  Imprimantes = parc, Missions = planning) et ne pose rien pour les autres.
  Le panneau neutre `:not([data-tone])` reste limité à Missions.
- **Gabarit mural Pundus** (`pundus-missions.css`) : les jetons `--mur-*`
  suivent la palette `--p-*` dès qu'un `data-tone` est posé, y compris pour
  Missions (qui restait sur fond crème dans le gabarit mural), Horloge,
  Météo et Dépendances externes, en thème de page clair et sombre. Le nuage
  de Météo et les encadrés de service de Dépendances suivent la palette.
- **Widgets à couleurs figées** : dépendances externes (encadrés, pastilles,
  compteur, lignes « en avant »), barres de progression des stats et des
  imprimantes, jour en cours PretGo et Missions murale (bandeau, cartes,
  détail, pastilles) passent par des jetons dont les valeurs par défaut
  reproduisent exactement le rendu actuel.
- **Style Classique** : aucune règle nouvelle ne le cible. Les captures
  avant/après sont identiques octet pour octet.

## Captures (Playwright, Chromium, viewport 1920×1080)

- `01-mur-pundus-defaut-apres.png` : mur Pundus par défaut, thème de page
  clair, 3.47.2 (Missions ambre automatique, Horloge crème, Météo bleue,
  Dépendances crème).
- `02-mur-pundus-defaut-avant.png` : même état sur `main` avant la PR.
- `03-accents-horloge-rouge-meteo-parc-dependances-violet.png` : Horloge
  rouge, Météo menthe (parc), Dépendances violet, sur le mur Pundus.
- `04-accents-theme-sombre.png` : mêmes accents, thème de page sombre.
- `05-mur-defaut-theme-sombre.png` : mur par défaut, thème de page sombre.
- `06-classique-apres.png` / `07-classique-avant.png` : skin Classique avec
  l'ancienne puis la nouvelle feuille, heure figée et animations coupées ;
  SHA-256 identique `5d89362bcddcc747e3ac38d9cffc9aa7fc7254870872b0ab27fea758f704fc6c`.
- `08-accents-dependances-contenu-exemple.png` : encadrés de Dépendances
  externes avec accent violet (contenu d'exemple injecté dans le DOM car
  FabTrack n'est pas connecté dans l'instance locale) ; couleurs calculées :
  panneau `rgb(157, 127, 232)`, encadrés `rgb(231, 221, 251)`, encre
  `rgb(27, 16, 51)`.

## Vérifications

- Suite FabBoard : `cd FabBoard && ../.venv/bin/python -m unittest discover -s tests`
  → **574 tests OK**, dont les nouveaux garde-fous : palettes d'accent sur
  tous les widgets Pundus (contraste >= 4,5 panneau et tuile dans les deux
  modes), jetons d'accent du gabarit mural et des dépendances, valeurs par
  défaut conservées, style Classique inchangé.
- Captures Classique avant/après identiques octet pour octet.
- Notes de version et changelog : `release_notes_gen.py --check` et
  `changelog_gen.py --check` OK.

## Ce qui n'a pas été vérifié

- Les widgets Pundus hors gabarit mural (tuiles et autres slides, par
  exemple Texte libre, Timer, Compteurs, Imprimantes, Activités, stats,
  PretGo menus) n'ont pas été capturés un par un sous accent : leur palette
  est la même (variables `--p-*` communes) et couverte par les tests de
  contraste, mais seules Horloge, Météo, Missions et Dépendances externes
  du mur sont vues en capture.
- Les données réelles FabTrack / météo du lycée et le déploiement serveur
  (non demandé, stable non touchée).
