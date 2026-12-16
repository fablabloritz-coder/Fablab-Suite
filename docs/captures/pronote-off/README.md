# Captures avant/après — intégration Pronote coupée

Captures Playwright (Chromium, `fr-FR`) réalisées le 16/12/2026 sur des
instances temporaires lancées par `tests/e2e/server.py`.

- **Avant** : worktree détaché sur `beta` avant la modification (`e2c4905`).
- **Après** : arbre de travail de la branche de la PR, avec le drapeau par
  défaut (`FABSUITE_PRONOTE_ENABLED` non défini, donc désactivé).

| Capture avant | Capture après | Constat |
|---|---|---|
| `avant-pretgo-reglages.png` | `apres-pretgo-reglages.png` | Le raccourci « Pronote » des réglages rapides disparaît. |
| `avant-pretgo-import-personnes.png` | `apres-pretgo-import-personnes.png` | Les boutons « Réglages Pronote » et « Préparer depuis Pronote » disparaissent. |
| `avant-pretgo-personnes.png` | `apres-pretgo-personnes.png` | Le bouton « Synchro Pronote » disparaît de la page Personnes. |
| `avant-pretgo-accueil.png` | `apres-pretgo-accueil.png` | Le tableau de bord reste sans onglet Tournée. |
| `avant-fabboard-widgets.png` | `apres-fabboard-widgets.png` | « Menu de la semaine » et « Tournée du jour » ne sont plus proposés (19 → 17 widgets). |
| `avant-fabboard-slides.png` | `apres-fabboard-slides.png` | L'éditeur de slides reste utilisable sans les widgets Pronote. |
| `avant-fabboard-parametres.png` | `apres-fabboard-parametres.png` | Les paramètres restent accessibles, sans mention Pronote. |
| `avant-fabhome-raccourcis.png` | `apres-fabhome-raccourcis.png` | Le raccourci « Pronote vie scolaire » disparaît de la liste (6 → 5). |
| `avant-fabhome-accueil.png` | `apres-fabhome-accueil.png` | L'accueil ne montre plus le bandeau ni le raccourci Pronote. |

`avant-rapport.json` et `apres-rapport.json` contiennent les statuts HTTP, la
présence visible du mot « Pronote » dans le texte affiché, les codes des
widgets exposés par `/api/widgets` et la liste des requêtes vers un domaine
contenant « pronote » (vide dans les deux cas). Les captures ne portent pas
sur le centre de contrôle/GUI (Tkinter), hors Playwright.
