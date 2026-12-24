# Captures — liens morts et fiches absentes (PT-1, FT-10, PT-10, FabHome)

Captures Playwright du 2026-12-24, sur bases et Annuaire **100 % synthétiques**
(aucun nom ni aucune donnée réelle du lycée), sur serveur temporaire local
avec session admin locale. Les captures « avant » viennent du code bêta
`6a2590a` (worktree détaché), les « après » du code bêta avec les PR #521,
#522 et #523 fusionnées (`4a8d643` ; les PR #524 et #525 ne modifient aucun de
ces trois écrans).

- `avant-pretgo-liste-rouge-clair.png` et
  `avant-pretgo-liste-rouge-sombre.png` : PretGo `/admin/liste-rouge`
  **avant**, recherche sans résultat : le menu propose « Ajouter une
  personne » avec le lien mort `/personnes/ajouter`.
- `apres-pretgo-liste-rouge-clair.png` et
  `apres-pretgo-liste-rouge-sombre.png` : PretGo **après** : le menu propose
  « Ajouter une fiche dans l'Annuaire » vers
  `http://fabhome.exemple:3101/annuaire/ajouter` (URL FabHome fictive de
  capture), lien ouvrant un nouvel onglet.
- `avant-fabtrack-parametres-donnees-test-clair.png` et
  `avant-fabtrack-parametres-donnees-test-sombre.png` : FabTrack **avant**,
  après clic sur le lien « Ouvrir Paramètres → Données de test » de
  `/export` : Paramètres s'ouvre sur l'onglet « Types d'activité » et la
  section Données de test reste masquée.
- `apres-fabtrack-parametres-donnees-test-clair.png` et
  `apres-fabtrack-parametres-donnees-test-sombre.png` : FabTrack **après** :
  le même lien ouvre bien l'onglet « Données de test ».
- `avant-fabhome-fiche-absente-clair.png` et
  `avant-fabhome-fiche-absente-sombre.png` : FabHome **avant**,
  `/annuaire/personne/h-9999` (fiche absente) redirige silencieusement vers
  l'accueil FabHome (HTTP 200, URL finale `/`).
- `apres-fabhome-fiche-absente-clair.png` et
  `apres-fabhome-fiche-absente-sombre.png` : FabHome **après** : la même URL
  répond 404 avec une page « Fiche absente » lisible (identifiant `h-9999`,
  retour à l'Annuaire, bouton « Ajouter une fiche »), sans erreur technique.

Le rendu réel sur la bêta après redéploiement n'est pas couvert par ces
captures.
