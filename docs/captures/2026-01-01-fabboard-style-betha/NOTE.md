# FabBoard — style bêta : âme de la stable, palette dérivée et Missions

Captures Playwright du 1er janvier 2027, 1920×1080, sur l'application réelle
(serveur Flask local, base SQLite temporaire, données FabTrack/météo/PretGo
réalistes interceptées côté navigateur). `avant-*` provient de `origin/beta`
(`9acac74a`), `apres-*` de la branche `feat/fabboard-style-betha`.

## Ce que montrent les captures

- `*-mural-clair.png` / `*-mural-sombre.png` : slide Mural Pundus avec les
  quatre widgets du mur. En pleine page, la colonne et le libellé « Service »
  sont retirés du tableau, des missions chaudes et du volet détails ; il reste
  titre, note, état, échéance, étape et auteur. La mission mise en avant, la
  note et l'étape sont dans des panneaux plus clairs à bordure continue et
  coins irréguliers.
- `*-grille1-clair/sombre.png` : 9 widgets (Horloge, Compteurs, Activités,
  Stats, Consommations, Machines, Dépassements, Imprimantes, Météo).
- `*-grille2-clair/sombre.png` : 9 widgets (Missions en tuile, Dépendances,
  Menu PretGo, Timer, Texte libre, Image, GIF, Vidéo, Page web).
- `*-accents-clair/sombre.png` : les neuf accents de fond sur des widgets
  différents ; chaque palette complète (fond, panneaux, bordures, textes,
  en-tête, accent) est dérivée de l'accent choisi par la roue des couleurs,
  en clair et en sombre. Les états restent fixes : bleu à faire, orange en
  cours, rouge en retard, toujours avec leur symbole.
- `*-ardoise-clair/sombre.png` : accent ardoise sur 4 widgets en tuile
  haute/étroite ; les filtres de service se replient sur plusieurs lignes.
- `*-petite-clair/sombre.png` : tuile Missions de 346 × 356 px (la plus
  petite du mur). Avant : les pastilles À faire / En cours / En retard
  débordent au-dessus de la carte et le titre est coupé. Après : les
  compteurs tiennent sur une ligne dans la carte, la mission chaude tient
  entière, le filtre par service est masqué et le reste de la liste défile.

## Contrôles automatiques

- `tools/capture.py` mesure pour chaque carte `scrollWidth - clientWidth`,
  `scrollHeight - clientHeight` et l'écart hors cadre, ainsi que la zone des
  compteurs Missions. `avant-mesures.json` et `apres-mesures.json` conservent
  les résultats ; aucune carte ni zone de compteurs ne dépasse après.
- 0 erreur JavaScript (`pageerror`) sur les 12 captures après.
- Vérification visuelle directe des 24 captures avant/après, en clair et en
  sombre.

## Reproduire

```bash
export LD_LIBRARY_PATH="$PWD/.libs/root/usr/lib/x86_64-linux-gnu:$PWD/.libs/root/usr/lib:$PWD/.libs/root/lib/x86_64-linux-gnu"
export FONTCONFIG_FILE="$PWD/.libs/fonts.conf" FONTCONFIG_PATH="$PWD/.libs/root/etc/fonts"
.venv/bin/python docs/captures/2026-01-01-fabboard-style-betha/tools/capture.py \
  --app-root . --label apres --out-dir "$PWD/docs/captures/2026-01-01-fabboard-style-betha"
```

Les bibliothèques système de Chromium sont dans `.libs/` (hors dépôt) ; le
script n'est pas nécessaire à l'application.
