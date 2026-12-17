# Échelle d'affichage fine des widgets FabBoard (17/12/2026)

## Cadrage

- **Avant** : commit `afd8c24` (FabBoard **3.28.1**), `main` après la PR #419.
- **Après** : branche `feat/fabboard-echelle-fine`, FabBoard **3.29.0**.
- Banc Playwright local : vraie application FabBoard Flask sur base SQLite temporaire, trois widgets réels côte à côte (Horloge, Timer, Texte libre) dans une grille 3 colonnes, viewport 1920 × 1080, données factices. Page `/slides` ouverte avec une session admin de test. Aucun serveur FabTrack/PrêtGo réel, aucune donnée réelle, aucun déploiement.

## Captures

| Fichier | Contenu |
|---|---|
| `avant/avant-dashboard-1x.png` | Avant, échelle 1× (référence) |
| `avant/avant-dashboard-1-10.png` | Avant, config forcée à 1,10× : la classe `widget-scale-1-1` est posée mais `--ws` reste vide, aucune taille ne change |
| `avant/avant-dashboard-1-25.png` | Avant, échelle 1,25× (liste fixe d'origine) |
| `avant/avant-editor-modal-1-10.png` | Avant, modale de configuration : menu déroulant 1 / 1.25 / 1.5 / 2 / 2.5 / 3 / 4 (1,10× impossible) |
| `avant/avant-editor-preview.png` | Avant, aperçu de l'éditeur : aucune indication d'échelle |
| `apres/apres-dashboard-1x.png` | Après, échelle 1× : identique à l'avant (aucune classe, `--ws` vide) |
| `apres/apres-dashboard-1-10.png` | Après, échelle 1,10× : `--ws: 1.1` appliqué, Timer et Texte libre agrandis |
| `apres/apres-dashboard-1-25.png` | Après, échelle 1,25× : identique à l'avant |
| `apres/apres-editor-modal-1-10.png` | Après, modale : curseur 0,50 à 4 par pas de 0,05, boutons − / +, valeur « 1,10× » |
| `apres/apres-editor-modal-1-15.png` | Après, un clic sur « + » : la valeur passe à « 1,15× » |
| `apres/apres-editor-preview.png` | Après, aperçu de l'éditeur : badge « 1,10× » et `--ws: 1.1` sur chaque widget |
| `metrics-avant-apres.json` | Mesures DOM et styles calculés (classes, `--ws`, tailles en px, contrôle de l'éditeur) |

## Mesures clés

- **1× (avant et après)** : aucune classe `widget-scale-*`, `--ws` vide ; horloge `114,9 px`, Timer `96 px`, Texte libre `48 px`. Aucune régression visuelle.
- **1,10× avant** : classes `widget-scale-1-1` posées, mais `--ws` vide → tailles inchangées (`96 px` et `48 px`). L'ancienne liste fixe ne savait pas appliquer 1,10×.
- **1,10× après** : `--ws: 1.1` en style inline → Timer `105,6 px` (+10 %), Texte libre `52,8 px` (+10 %). L'Horloge reste à `114,9 px` car sa taille est plafonnée par la largeur de la tuile (`cqw`, comportement voulu en 3.28.0).
- **1,25× (avant et après)** : `--ws: 1.25`, Timer `120 px`, Texte libre `60 px` ; identique avant/après, y compris le chevauchement du Timer dans cette tuile de banc étroite (623 px), déjà présent avant le chantier.
- **Éditeur avant** : contrôle `select`, options `1 / 1.25 / 1.5 / 2 / 2.5 / 3 / 4`, ni affichage ni aperçu d'échelle.
- **Éditeur après** : contrôle `range` `min=0.5`, `max=4`, `step=0.05`, valeur `1.1`, affichage « 1,10× », aperçu « 1,10× » avec `--ws: 1.1` ; le bouton « + » donne `1.15` / « 1,15× ».

## Vérifié

- Captures avant/après relues visuellement (rendu TV et modale de l'éditeur).
- Tests : suite FabBoard complète **410 tests OK** (dont 15 nouveaux dans `tests/test_echelle_widgets.py` et `tests/js/echelle_widget_check.js`), `node --check`, `git diff --check`, contrôles notes/changelog/version.
- Le test `test_dashboard_applique_la_valeur_fine_et_garde_le_selecteur` vérifie que le sélecteur `[class*="widget-scale-"]` et les anciennes classes fixes restent en place.

## Non vérifié / limites

- Pas d'écran TV physique ni de serveur FabTrack/PrêtGo réel : banc local avec widgets Horloge, Timer et Texte libre seulement. Les autres widgets utilisent le même mécanisme `--ws` et n'ont pas été recapturés un par un.
- Thème clair non recapturé (les règles d'échelle ne changent pas de thème).
- Le bouton « Appliquer » de la modale n'a pas été cliqué dans le navigateur (la confirmation d'accès admin n'était pas simulée) : l'enregistrement normalisé est couvert par les tests API (`POST` et `PUT /api/slides`). Le curseur HTML standard n'a pas été glissé à la souris ; la valeur 1,10× a été chargée depuis la config et le bouton « + » a été cliqué.
- Aucun déploiement.
