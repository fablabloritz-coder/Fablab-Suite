# FabHome — correctifs audit naïf/chaos (24/12/2026)

Captures prises sur une base SQLite synthétique jetable, avec un compte admin local temporaire (aucune donnée réelle).

## Formulaire « Ajouter une personne »

- `avant-annuaire-formulaire-light.png` / `avant-annuaire-formulaire-dark.png` : formulaire avant correctif, thème clair et sombre.
- `apres-annuaire-bouton-desactive-light.png` / `apres-annuaire-bouton-desactive-dark.png` : au déclenchement de l'envoi, le bouton « Créer la fiche » est désactivé (état `disabled`). La requête a été empêchée volontairement pour capturer l'état pendant l'envoi.
- `apres-annuaire-fiche-creee-clair.png` : redirection PRG vers la fiche créée avec le message de succès.
- `apres-annuaire-double-soumission-message-clair.png` : même jeton de soumission renvoyé après création ; aucune seconde fiche n'est créée et la fiche existante affiche « Cette fiche a déjà été créée : aucune nouvelle fiche n'a été ajoutée. ».

## Profils

- `avant-profil-doublon-clair.png` / `avant-profil-doublon-sombre.png` : création d'un profil en double avant correctif ; toast « Erreur création profil: Erreur interne » (réponse 500).
- `apres-profil-doublon-light.png` / `apres-profil-doublon-dark.png` : même scénario après correctif ; toast « Erreur création profil: Le profil « … » existe déjà. » (réponse 409, sans trace interne).
- `avant-profils-menu-clair.png` : menu des profils avant correctif.

## Vérifications associées

- Deux POST identiques (jeton de soumission) et deux POST concurrents ne créent qu'une fiche (tests `test_double_soumission_ajout_une_seule_fiche` et `test_double_soumission_concurrente_une_seule_fiche`).
- Un jeton reste utilisable après une erreur de validation ; le formulaire est réaffiché avec les erreurs en français.
- JSON malformé, identifiant de profil invalide et doublon de profil renvoient 400/404/409 avec un message français, jamais une trace.
