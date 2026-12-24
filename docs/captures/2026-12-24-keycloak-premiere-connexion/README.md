# Captures — connexion Keycloak et secours local, 24 décembre 2026

Captures Playwright **avant/après** sur serveurs locaux temporaires et données
**100 % synthétiques** (aucune donnée réelle, serveurs arrêtés et dossier
temporaire supprimé après les captures).

- **Avant** : archive git de la bêta au commit `72fea8c` (écran de connexion
  local historique, sans mention Keycloak).
- **Après** : copie du dossier de travail courant avec la décision du
  24 décembre 2026 (toute la suite passe par Keycloak, le local devient un
  secours).

Pour chacune des cinq applications, le dossier `<app>/` (par exemple
`fabhome/`) contient :

| Fichier | État | Ce que montre la capture |
|---|---|---|
| `avant-local.png` | Avant `72fea8c`, aucune configuration OIDC | Formulaire local habituel, sans message Keycloak |
| `apres-local.png` | Après, Keycloak non configuré | Badge « Keycloak non configuré », explication et formulaire de secours local (compte de test temporaire) |
| `apres-sso.png` | Après, Keycloak configuré et joignable | Bouton « Se connecter avec FabDesk (Keycloak) » seul et lien discret « Keycloak indisponible ? » ; aucun formulaire local |
| `apres-secours.png` | Après, Keycloak configuré mais injoignable | Bandeau et badge « Mode secours », message clair et formulaire local affiché automatiquement |

## Reproduction

```bash
python docs/captures/2026-12-24-keycloak-premiere-connexion/tools/capture.py
```

Le script utilise `tests/e2e/server.py` (compte de secours de test créé dans le
dossier temporaire uniquement), un faux point de découverte OIDC local pour
l'état `sso`, et un port fermé pour l'état `secours`. Il exige Playwright avec
Chromium et l'archive git du commit `72fea8c`.

## Limites

- Le compte de secours local visible sur les captures est un compte de test ;
  aucune capture ne contient de mot de passe ni de donnée réelle.
- Les captures ne remplacent pas la vérification sur la bêta réelle après
  redéploiement.
