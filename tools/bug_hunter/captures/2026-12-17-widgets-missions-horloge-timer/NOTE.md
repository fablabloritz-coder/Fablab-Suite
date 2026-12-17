# Captures — widget Missions (avatar, retour à la ligne, filtre externe) et Horloge/Timer adaptatifs (17/12/2026)

Vérification visuelle Playwright avant/après sur les applications réelles
FabBoard (serveur Flask local) et un serveur FabTrack de test (fichiers
JSON/PNG factices), avec base SQLite temporaire hors dépôt. Les captures
`avant-*` viennent de `origin/main` (3.25.0), les captures `apres-*` de la
branche de la PR. Les mesures sont dans `metrics-avant.json` et
`metrics-apres.json`.

## Scénarios (prefixes `avant-` et `apres-`)

| Fichier | Contenu |
|---|---|
| `01-missions-sombre-1440x900.png` | widget Missions, thème sombre, photo d'avatar + repli initiales, texte d'étape sur plusieurs lignes |
| `02-missions-clair-1440x900.png` | même rendu, thème clair |
| `03-missions-externes-sombre-1440x900.png` | filtre « Uniquement avec service externe », groupes CMIL, Rectorat, Maintenance |
| `04-missions-externes-clair-1440x900.png` | même rendu, thème clair |
| `05-horloge-timer-steven-sombre-1920x1080.png` | disposition proche de Steven (Missions large + colonne droite Horloge/Timer), sombre |
| `06-horloge-timer-steven-clair-1920x1080.png` | même disposition, fond de slide clair |
| `07-horloge-timer-steven-sombre-1440x900.png` | même disposition à 1440 × 900, colonne droite étroite |
| `08-horloge-timer-min-sombre-1280x720.png` | Horloge + Timer en grille 4 × 2 (tuile minimale x1), 1280 × 720 |
| `09-horloge-timer-min-clair-1280x720.png` | même grille minimale, fond de slide clair |
| `10-horloge-timer-min-sombre-1024x768.png` | même grille minimale à 1024 × 768 (tuiles plus étroites) |
| `11-horloge-timer-min-3x2-sombre-1280x720.png` | Horloge + Timer en grille 3 × 2, 1280 × 720 |
| `12-slides-config-filtre.png` | configuration du widget Missions sur `/slides` (avant : case à cocher ; après : liste « Missions avec service externe ») |

## Contrôles automatisés dans le script de capture

- Missions : photos chargées (`naturalWidth > 0`), au moins 3 avatars photo,
  aucun nom d'auteur affiché (`auteursAffiches = 0`), textes d'étape sur
  2 lignes dans le tableau après (1 ligne avant), largeur du tableau sans
  débordement.
- Filtre externe : 3 groupes rendus dans l'ordre FabTrack (`CMIL`, `Rectorat`,
  `Maintenance`), chaque groupe garde mission chaude + tableau.
- Configuration : la page `/slides` réelle affiche `filtre_dependances` avec
  les options `Toutes les missions`, `Uniquement avec service externe`,
  `Masquer celles avec service externe`, valeur initiale `toutes` ; l'ancienne
  case `afficher_dependances` n'est plus rendue.
- Horloge/Timer : aucun élément enfant hors des limites de la tuile
  (`outOfBounds = []` après, contre 5 éléments débordants avant à 1920 × 1080,
  1 à 1280 × 720 et 1 à 1024 × 768), pas de débordement interne
  (`scrollWidth/scrollHeight <= clientWidth/clientHeight`).

## Non vérifié visuellement

- Rendu sur un téléviseur physique ou une police autre que Chromium headless.
- Les widgets Horloge et Timer n'ont pas de réglage de thème : en thème clair,
  seul le fond de slide change, leur fond interne reste sombre (comportement
  voulu et testé ; pas de nouvelle classe de thème).
- Formats d'horloge 12 h et autres styles d'horloge que `classic` 24 h, et
  autres fonds de Timer que `countdown` : non capturés.
- Groupement par service avec de vraies données FabTrack (noms/couleurs/ordre
  réels) : les captures utilisent des missions et services d'essai ; la logique
  est couverte par les tests unitaires et JS.
- Mise à jour de la stable sur le serveur du lycée : non déployée.
