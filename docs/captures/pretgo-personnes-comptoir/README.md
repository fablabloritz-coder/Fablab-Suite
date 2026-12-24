# Captures — PretGo : écran Personnes en consultation et barre « Je suis… »

Captures Playwright du 2026-12-24, sur base et Annuaire **100 % synthétiques**
(personnes fictives : Élodie Dupont, Marc Leroy, Claire Martin, Inconnu
Anonyme ; fiches `h-9201` à `h-9206`).

- `01` : écran **avant**, depuis l'ancien gabarit bêta (`HEAD`) : boutons
  « Ajouter », crayon de modification et corbeille de suppression, colonne
  « Actions ».
- `02` : écran **après** en clair : consultation seule, pastilles ✅ Relié /
  🟡 À confirmer / ❌ Sans fiche, bouton « Relancer le rapprochement »,
  phrase expliquant l'ajout préalable dans l'Annuaire et renvoi
  « Ajouter dans l'Annuaire » (`/annuaire/ajouter` calculé depuis
  `FABHOME_URL`, ici `http://fabhome.exemple:3101`). Plus aucun bouton
  d'ajout, de modification ou de suppression d'une personne.
- `03` : même écran **après** en thème sombre.
- `04` : accueil **avant** sans poste déclaré, donc sans barre « Je suis… ».
- `05` : accueil **après** sur un poste « Comptoir prêts » déclaré : la barre
  « Je suis… » propose uniquement les fiches du profil Administrateur
  (`Élodie Dupont`, `Marc Leroy`), pas l'enseignante ni la fiche générique
  « Administrateur » ni l'archive.
- `06` : choix en un clic de `Marc Leroy` : personne active affichée avec la
  fiche stable `h-9202`, et habitué du poste ajouté.
- `07` : recherche « Élodie » dans la barre : la liste est filtrée en direct.
- `08` : barre « Je suis… » avec la personne active en thème sombre.

Le rendu réel sur la bêta après redéploiement n'est pas couvert par ces
captures (elles sont faites sur un serveur temporaire local, session admin
locale et données fictives).
