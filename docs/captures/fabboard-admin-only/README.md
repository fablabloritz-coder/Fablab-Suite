# Captures FabBoard — réglages réservés admin, affichage TV public

Captures synthétiques Playwright (serveur local temporaire, base de démonstration
avec slides de démonstration et une slide d'accueil « Horloge », aucune donnée
réelle). Les captures « avant » viennent de la version bêta précédente ; les
« après » de la version de cette pièce.

- Le JSON des API est le corps réel renvoyé par le serveur, remis dans une page
  neutre pour être lisible en clair et en sombre.
- Le Board public utilise le thème Pundus clair et le thème sombre de
  l'application.
- La page 403 n'ayant pas de thème sombre propre côté serveur, sa variante
  sombre est simulée par CSS dans le navigateur (comme pour les captures
  FabInventory).
- Le modal « Nouveautés de la mise à jour » est fermé avant la capture de la
  page 403.

## Avant

- `01-avant-api-slides-anonyme-clair.png` : `GET /api/slides` sans compte
  renvoyait toute la configuration des slides et widgets.
- `02-avant-api-slides-anonyme-sombre.png` : même réponse en rendu sombre.

## Après

- `03-apres-api-slides-anonyme-clair.png` : `GET /api/slides` sans compte
  répond `401` JSON « Authentification administrateur requise ».
- `04-apres-api-slides-anonyme-sombre.png` : même refus en rendu sombre.
- `05-apres-api-parametres-anonyme-clair.png` : `GET /api/parametres` sans
  compte répond `401` JSON.
- `06-apres-api-parametres-anonyme-sombre.png` : même refus en rendu sombre.
- `07-apres-acces-refuse-non-admin-clair.png` : page `/parametres` avec une
  session authentifiée sans rôle admin : page française « Accès refusé » (403).
- `08-apres-acces-refuse-non-admin-sombre.png` : même page en rendu sombre.
- `09-apres-board-public-clair.png` : Board public (`/`) sans compte, thème
  Pundus clair, slide horloge toujours affichée.
- `10-apres-board-public-sombre.png` : même Board public en thème sombre.
