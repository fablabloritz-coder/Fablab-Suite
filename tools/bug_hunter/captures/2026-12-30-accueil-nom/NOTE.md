# Accueil FabHome — nom de la personne connectée

FabHome local, base temporaire, port 3000.

- `accueil-anonyme.png` : visiteur non connecté → « Bonjour » seul.
- `accueil-admin-local.png` : connexion au compte local « Alice » → « Bonjour Alice ».

Le parcours Keycloak (fiche Annuaire liée / compte sans fiche) n'a pas été
déroulé dans le navigateur : pas de fournisseur Keycloak dans le bac à sable.
Ces cas sont couverts par `FabHome/tests/test_launcher.py`.
