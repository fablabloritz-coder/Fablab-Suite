# Captures — rafraîchissement automatique des cartes FabHome (30 décembre 2026)

Captures Playwright du lanceur FabHome (`/`) : vrai HTML, vrai CSS, vrai
`launcher.js`, vraies routes Flask servies sur une base temporaire. Les apps,
GitHub et les notifications sont simulés côté serveur : le `POST`
`/api/suite/apps/refresh` existant lit des manifestes simulés et met la base à
jour, comme en production. L'horloge Playwright est avancée de 60 s pour
déclencher le tour automatique sans attendre une minute réelle ; **la page
n'est jamais rechargée** (une seule navigation par scénario, même nœud DOM
pour la carte FabTrack et la cloche avant/après).

- **Avant** : `static/js/launcher.js` de `main` (commit `2d9497df`), sans
  rafraîchissement automatique. Le seul écart de balisage est le `span`
  `data-lz-refresh-warn` caché, invisible.
- **Après** : le lanceur courant (FabHome 1.58.0).

| Fichier | Ce que montre la capture |
|---|---|
| `avant-initial-1440.png` | Avant, au chargement : FabTrack v2.34.0 avec « Mise à jour disponible », PretGo « En ligne », bandeau « Mise à jour disponible », cloche 1. |
| `avant-apres-60s-1440.png` | Avant, 60 s plus tard avec des valeurs serveur changées : rien n'a bougé (FabTrack v2.34.0, PretGo « En ligne », cloche 1, bandeau « Mise à jour disponible »). Aucun appel API n'est parti. |
| `apres-initial-1440.png` | Après, au chargement : mêmes valeurs initiales (FabTrack v2.34.0 à mettre à jour, PretGo « En ligne », cloche 1). |
| `apres-apres-60s-1440.png` | Après, 60 s plus tard, sans rechargement : FabTrack passée en v2.35.0 avec « À jour », PretGo « Hors ligne » (plus de pastille), bandeau « À jour », cloche 2. |
| `apres-echec-reseau-1440.png` | Après, tour suivant en échec (réponses 503) : les valeurs restent celles du dernier tour et un petit « ⚠️ Actualisation indisponible » apparaît à côté de « TES OUTILS ». |
| `apres-panneau-defilement-1440.png` | Après, page défilée (74 px) avec le panneau de notifications ouvert : après le tour, les valeurs ont changé (FabTrack v2.35.0, PretGo « Hors ligne », deux notifications) et le panneau reste ouvert, le focus reste sur le panneau, le défilement reste à 74 px. |
| `apres-telephone-initial-390.png` | Après sur téléphone (390 px), au chargement. |
| `apres-telephone-apres-60s-390.png` | Après sur téléphone, 60 s plus tard : FabTrack v2.35.0 « À jour », PretGo « Hors ligne », cloche 2, sans rechargement. |

Les mesures détaillées du script sont dans `mesures.json` (valeurs avant/après,
appels API, nombre de navigations, nœuds DOM épinglés, position de défilement,
focus).

## Remarques de lecture

- Un tour automatique = exactement quatre appels aux routes existantes :
  `POST /api/suite/apps/refresh`, `GET /api/suite/apps`,
  `GET /api/suite/updates`, `GET /api/suite/notifications`. Aucune route
  nouvelle, aucun `refresh=1` (GitHub reste servi par le cache serveur de
  300 s).
- Le bandeau, les pastilles, les versions et le compteur de cloche gardent
  leur code couleur et leurs symboles ; le jaune FabHome de l'en-tête et du
  pied ne change pas. L'avertissement ⚠️ est en texte simple, sans animation.
- La carte FabTrack et la cloche sont les mêmes nœuds DOM avant et après le
  tour (`meme_carte_dom` et `meme_cloche_dom` valent `true` dans
  `mesures.json`).

## Reproduction

```bash
pip install -r FabHome/requirements.txt playwright && playwright install chromium
python tools/gui_capture/capture_rafraichissement_fabhome.py
```

Le script lit `FabHome/static/js/launcher.js` du commit `2d9497df` via
`git show` pour la série « avant ».

## Limites

- Les manifestes des apps, les releases GitHub et les notifications sont
  simulés ; aucune vraie app n'a été arrêtée et le vrai réseau du lycée n'est
  pas testé.
- La bascule « onglet masqué puis retour » est couverte par les tests
  unitaires (minuteur simulé), pas par une capture : l'état caché d'un onglet
  ne se voit pas sur une image.
- Le tableau de bord `/tableau-de-bord` (santé, météo, widgets, services) a
  ses propres intervalles et n'est pas concerné par ces captures.
