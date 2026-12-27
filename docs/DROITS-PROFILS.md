# Droits d'administration et profils de l'Annuaire

## Principe

Keycloak sert uniquement à prouver l'identité (compte et mot de passe). Les
droits sont portés par le **profil** de la fiche Annuaire rattachée au compte
dans FabHome. Chaque application applique ces droits à l'affichage et côté
serveur : un compte sans droit d'administration reste en lecture seule, avec un
message clair en cas de refus (jamais de page blanche ni d'erreur technique).

Sans fiche rattachée ou sans droit nécessaire, l'accès est refusé par défaut
(*fail-closed*). Si la résolution des droits est indisponible, les applications
refusent les actions protégées et affichent l'information.

## Deux niveaux de contrôle dans chaque application

1. **Contrôle des routes et actions (`fabsuite_core/access_policy.py`)** : pour
   un compte Keycloak ordinaire, le profil fait foi. Chaque route protégée porte
   une action du catalogue (`annuaire.*`, `fabtrack.*`, `pretgo.*`, `fabboard.*`,
   `fabinventory.*`, `suite.*`). Le contrôle s'applique avant la politique de
   mot de passe admin historique ; les exports restent soumis à
   `suite.screen_export`.
2. **Masquage des commandes dans les pages** : les boutons, menus et pages de
   gestion ne sont affichés que si la personne possède le droit correspondant
   (`a_droit(...)`). Les routes restent protégées côté serveur.

## Comptes admin partagé et local

- `admin` (admin partagé de la Suite) et les sessions locales de secours gardent
  le comportement historique (mot de passe admin et verrou).
- Une session locale sans rôle est refusée dans FabBoard et FabInventory
  (`local_role_requis=True`) ; FabHome, FabTrack et PretGo conservent la connexion
  locale de secours.

## Actions par application

- **FabHome** : `annuaire.consulter` (lecture), `annuaire.gerer`,
  `annuaire.profils`, `annuaire.annee`. L'accueil, le tableau de bord et la
  lecture de l'Annuaire restent lisibles par tout compte connecté.
- **FabTrack** : `fabtrack.mission.create` pour « Nouvelle mission »,
  `fabtrack.settings`, `fabtrack.correspondence`, etc.
- **PretGo** : `pretgo.loan.create`, `pretgo.loan.return`, actions d'admin
  (`pretgo.settings`, `pretgo.people.*`, ...). Le menu Admin n'est visible que
  si la personne possède au moins une action d'administration PretGo.
- **FabBoard** : `/slides` et `/parametres` exigent les droits FabBoard
  correspondants ; le tableau de bord public reste accessible.
- **FabInventory** : `fabinventory.consulter` pour la lecture. L'action
  `fabinventory.sensitive.view` contrôle l'accès aux champs sensibles (notes,
  type de licence, URL d'installation, réseau, numéro de série, fabricant,
  domaine) et aux pages `/reseau`, `/rapports`, historique et absences. Seul le
  profil `administrateur` l'obtient par défaut. Sur les pages de lecture
  autorisées (`/master/<id>`, `/snapshot/<id>`, feuilles de route), ces champs
  sont masqués côté serveur sans droit.

## Choix tranchés au plus prudent

- Par défaut, aucun profil non-administrateur ne reçoit `fabinventory.sensitive.view`.
- Les suppressions (scan, fiche, prêt, etc.) restent réservées aux actions
  d'administration ou d'écriture correspondantes.
- Les signatures des modules communs sont vérifiées par
  `tests/contract_fabsuite.py`.
