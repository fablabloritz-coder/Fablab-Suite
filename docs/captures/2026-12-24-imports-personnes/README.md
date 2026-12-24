# Captures — imports de personnes fermés (FT-1 FabTrack, PT-3 PretGo)

Captures Playwright du 2026-12-24, sur bases et Annuaire **100 % synthétiques**
(aucun nom ni aucune donnée réelle du lycée), sur serveur temporaire local
avec session admin locale. Les captures « avant » viennent du code bêta
`48acde0` (worktree détaché), les « après » du code corrigé.

- `01` et `02` : FabTrack `/export` **avant**, thème clair et sombre :
  gabarits et imports `classes`, `référents`, `préparateurs` encore proposés.
- `03` et `04` : FabTrack `/export` **après**, thème clair et sombre :
  seuls `machines` et `matériaux` restent ; alerte « Les personnes viennent
  uniquement de l'Annuaire FabHome » avec bouton d'ajout vers
  `/annuaire/ajouter` (lien pointé vers une URL FabHome fictive de capture).
- `05` et `06` : PretGo `/personnes/importer` **avant**, thème clair et sombre :
  mode « Ajouter uniquement » coché par défaut et mode « Synchroniser la base ».
- `07` et `08` : PretGo `/personnes/importer` **après**, thème clair et sombre :
  écran de rapprochement en lecture seule avec renvoi vers l'Annuaire.
- `09` et `10` : PretGo **après** rapprochement d'un CSV synthétique (DUPONT
  trouvée dans l'Annuaire, NOUVEAU absente), thème clair et sombre : aucune
  création locale, message clair et lien « Ajouter une fiche » pour l'absente.

Le rendu réel sur la bêta après redéploiement n'est pas couvert par ces
captures.
