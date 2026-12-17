# Widget Missions — mission de service épinglée dans le filtre « externes » (17/12/2026)

## Cadrage

- **Avant** : commit `25b7197` (FabBoard **3.28.0**), template `fabtrack_missions.html` de `main`.
- **Après** : branche de correction, FabBoard **3.28.1**.
- Banc Playwright local : rendu du vrai template Jinja dans Chromium, trois widgets côte à côte (`toutes`, `externes`, `sans_externe`) avec les mêmes 5 missions fixture, dont une mission de service épinglée (`Courrier Rectorat épinglé`, service Rectorat) et une mission interne épinglée témoin. Thème sombre, viewport 2400 × 1100.
- Aucun serveur FabTrack réel, aucune donnée réelle, aucun déploiement.

## Cause trouvée

En mode `externes`, le widget crée un groupe par service, et chaque groupe a son propre bandeau `.missions-chaudes`. La rotation des bandeaux chauds introduite en 3.28.0 était globale à tout le widget : toutes les 9 s, elle ne laissait qu'un seul `.mission-chaud-banniere.est-active` dans tout le widget. Les bandeaux des autres services passaient en `display: none`. Comme une mission chaude n'est jamais répétée dans le tableau, la mission épinglée du service Rectorat disparaissait totalement du widget, et le compteur global affichait `2 / 3` au lieu de `2 / 2`.

La correction fait tourner chaque conteneur `.missions-chaudes` indépendamment, avec son propre compteur. La pause sur slide fixe est conservée. La détection de service accepte aussi un objet `service` imbriqué et les marqueurs booléens/chaînes, sans changer les filtres existants.

## Captures

| Fichier | Contenu |
|---|---|
| `avant/trois-modes-initial-2400x1100.png` | Avant, au chargement : les trois modes montrent la mission de service épinglée dans `toutes` et `externes`, et la mission interne épinglée dans `sans_externe` |
| `avant/trois-modes-rotation-2400x1100.png` | Avant, après ~9,6 s : en `externes`, le groupe Rectorat est vide (titre « Missions chaudes 1 » sans bandeau) et la mission a disparu ; compteur CMIL `2 / 3` |
| `apres/trois-modes-initial-2400x1100.png` | Après, au chargement : identique à l’avant |
| `apres/trois-modes-rotation-2400x1100.png` | Après, après ~9,6 s : en `externes`, CMIL tourne (`2 / 2`) et « Courrier Rectorat épinglé » reste visible avec son épingle ; `sans_externe` garde la mission interne épinglée et exclut les missions de service |
| `metrics-avant-apres.json` | Mesures DOM et styles calculés (bandeaux visibles, compteurs, épingle visible, titres du tableau) |

## Mesures clés

- **Avant, `externes`, après 9,6 s** : bandeaux visibles `['Affiches exposition atelier']` ; groupe Rectorat visible `[]` ; `Courrier Rectorat épinglé` absent du texte visible ; 0 épingle visible ; compteur CMIL `2 / 3`.
- **Après, `externes`, après 9,6 s** : bandeaux visibles `['Affiches exposition atelier', 'Courrier Rectorat épinglé']` ; groupe Rectorat visible `['Courrier Rectorat épinglé']` ; 1 épingle visible ; compteur CMIL `2 / 2`.
- **`sans_externe` (avant et après)** : seule `Inventaire interne épinglé` est visible (bannière chaude avec épingle), `Réserve papier` au tableau ; les missions CMIL et Rectorat sont absentes.
- **`toutes` (avant et après)** : les trois missions épinglées sont dans le bandeau chaud et tournent (`1 / 3` → `2 / 3`) ; les missions non épinglées restent au tableau.

## Vérifié

- Captures avant/après relues visuellement (aperçus) : bannière, épingle, compteurs et trois modes.
- Tests : suite FabBoard complète **395 tests OK**, `node --check`, `git diff --check`, contrôles notes/changelog.
- Le test de régression de rotation échoue sur l’ancien template (`Rectorat` actif `false`, compteur `2 / 3`) et passe après correction.

## Non vérifié / limites

- Pas de serveur FabTrack réel ni de données réelles : fixtures locales.
- Pas d’écran TV physique ni de plein écran réel ; captures Chromium desktop uniquement.
- Modale `/slides` non cliquée ; thème clair non recapturé (CSS inchangé) ; PrêtGo et les autres widgets non touchés.
