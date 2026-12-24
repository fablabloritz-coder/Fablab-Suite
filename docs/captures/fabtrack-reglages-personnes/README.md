# Captures — FabTrack : réglages Référents et Préparateurs en consultation

Captures Playwright du 2026-12-24, sur base et Annuaire **100 % synthétiques**
(personnes fictives : Élodie Dupont, Claire Martin, Marc Leroy, Camille Petit,
Inconnu Anonyme ; fiches `h-9201` à `h-9206`).

- `01` et `02` : écran **avant** des Référents (ancien gabarit bêta `HEAD`),
  thème clair et thème sombre : formulaire « Ajouter un référent », cases à
  cocher, crayon de modification et corbeille de suppression.
- `03` et `04` : écran **avant** des Préparateurs, thème clair et sombre :
  formulaire « Ajouter un préparateur », cases à cocher, modification et
  suppression locales.
- `05` et `06` : écran **après** des Référents, thème clair et sombre :
  consultation seule, phrase et renvoi « ajouter une fiche dans l'Annuaire »
  (`/annuaire/ajouter` calculé depuis `FABHOME_URL`, ici
  `http://fabhome.exemple:3101`), pastilles ✅ Relié / 🟡 À confirmer /
  ❌ Sans fiche cliquables vers la correspondance. Plus aucun formulaire,
  bouton d'ajout, de modification ou de suppression.
- `07` et `08` : écran **après** des Préparateurs, thème clair et sombre, même
  consultation seule avec les trois états de pastille.

Le rendu réel sur la bêta après redéploiement n'est pas couvert par ces
captures (elles sont faites sur un serveur temporaire local, session admin
locale et données fictives).
