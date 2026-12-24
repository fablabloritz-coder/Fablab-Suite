# Captures — correctifs audit naïf/chaos PretGo

Captures prises sur un serveur local temporaire (base SQLite et Annuaire synthétiques jetables, supprimés après), écran `/nouveau-pret` et `/retour`, thèmes clair et sombre.

## Avant / après

- `before-{clair,sombre}-sans-resultat.png` : état « aucun résultat » avant correctif. Le lien « Ajouter une fiche dans l'Annuaire » pointait vers `http://host.docker.internal:3101/annuaire/ajouter` (constat de l'audit et du code avant correctif).
- `after-{clair,sombre}-sans-resultat.png` : même état après correctif. Le lien pointe vers `http://192.168.1.65:3101/annuaire/ajouter` (vérifié dans le DOM, aucune occurrence de `host.docker.internal` dans la page).
- `before-{clair,sombre}-recherche-en-cours.png` : pendant une recherche suspendue, aucun indicateur n'était affiché.
- `after-{clair,sombre}-recherche-en-cours.png` : état « Recherche… » affiché pendant l'attente.
- `after-{clair,sombre}-erreur-reseau.png` : message « Recherche impossible (réseau ou serveur indisponible). » quand la requête échoue.
- `before-{clair,sombre}-retour.png` / `after-{clair,sombre}-retour.png` : écran des retours (bouton « Confirmer le retour » désactivé pendant l'envoi ; le serveur refuse aussi un second retour).

## Latence autocomplétion (jeu synthétique 2 955 fiches × 3 781 locaux)

Mesure locale de `_choix_depuis_fiches` (+ présentation des résultats), sur ce poste Windows :

| Scénario | Avant | Après |
|---|---:|---:|
| Locaux liés par `annuaire_id` (recherche linéaire moyenne) | 152,5 ms | 20,4 ms |
| Locaux sans `annuaire_id` (repli identité normalisée, pire cas) | 33 977 ms | 30,0 ms |

La mesure terrain bêta avant correctif était d'environ 4,2 s par requête `GET /api/annuaire/emprunteurs`.
