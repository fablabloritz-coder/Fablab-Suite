# Captures — champ emprunteur PretGo lié à l'Annuaire

Captures Playwright du 2026-12-23, sur bases et Annuaire **100 % synthétiques**
(noms fictifs : Durand Alice, Martin Paul, Bernard Chloe).

- `01` et `02` : écran **avant**, depuis l'ancien code bêta (`7381b99`) :
  recherche locale des personnes, puis absence de résultat avec le lien
  « Ajouter une personne ».
- `03` : écran **après** dans « Enregistrer un nouveau prêt » : recherche
  « Paul » dans l'Annuaire (règle `pretgo.emprunteur`), résultat
  `Paul Martin — 6e A · Élève` avec la classe et le type.
- `04` : sélection de la fiche Annuaire, nom figé affiché et identifiant
  `h-0002` conservé dans le formulaire.
- `05` : absence de résultat : renvoi vers l'écran d'ajout de fiche FabHome
  (`/annuaire/ajouter`), calculé depuis `FABHOME_URL` de la configuration
  (`http://fabhome.exemple:3101` dans la capture).
- `06` et `07` : champ emprunteur de l'écran Réservations avec la même
  recherche Annuaire, thèmes clair et sombre.

Le rendu réel sur la bêta après redéploiement n'est pas couvert par ces
captures (elles sont faites sur serveur temporaire, avec une session admin
locale et des fiches fictives).
