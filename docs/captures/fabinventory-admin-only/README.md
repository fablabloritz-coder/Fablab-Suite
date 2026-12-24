# Captures FabInventory — gestion des professeurs retirée et accès admin unique

Captures synthétiques Playwright (serveur local temporaire, base de démonstration
avec trois professeurs, deux logiciels et trois demandes ; aucune donnée réelle).
Le thème sombre est simulé dans le navigateur pour la revue visuelle, FabInventory
n'ayant pas de bascule de thème intégrée.

## Avant

- `01-avant-professeurs-clair.png` : page `/admin/profs` avec la liste et le bouton
  « Ajouter un professeur ».
- `02-avant-professeurs-sombre.png` : même page en rendu sombre.
- `03-avant-ajout-professeur-clair.png` : modale « Ajouter un professeur ».
- `04-avant-ajout-professeur-sombre.png` : même modale en rendu sombre.

## Après

- `05-apres-demandes-historique-clair.png` : `/admin/demandes` administrateur,
  professeur affiché en historique lecture seule avec la mention « l'Annuaire de
  FabHome fait foi », sans entrée « Professeurs » dans le menu.
- `06-apres-demandes-historique-sombre.png` : même page en rendu sombre.
- `07-apres-connexion-obligatoire-clair.png` : `/` sans session redirige vers
  `/admin/login` (page de connexion, plus de retour inventaire).
- `08-apres-connexion-obligatoire-sombre.png` : même page en rendu sombre.
- `09-apres-dashboard-sans-professeurs-sombre.png` : dashboard admin sans carte
  « Professeurs actifs » ni entrée « Professeurs ».
