# Captures — version stable, 24 décembre 2026

Captures Playwright réelles de l'interface courante des cinq applications et de
la connexion Keycloak, prises sur des serveurs locaux temporaires avec des
données **100 % synthétiques**. Aucune donnée réelle du FabLab n'est lue ni
modifiée ; les serveurs et le dossier temporaire sont supprimés après les
captures.

| Fichier | Application | Ce que montre la capture |
|---|---|---|
| `fabhome.png` | FabHome | Page d'accueil : lanceur, quatre tuiles d'outils en ligne avec leurs versions, raccourcis et pied de page |
| `fabtrack.png` | FabTrack | Écran « Nouvelle saisie » : informations générales, action, préparateur et dernières saisies |
| `pretgo.png` | PretGo | Tableau de bord des prêts et des retours |
| `fabboard.png` | FabBoard | Écran TV 1920 × 1080 : slide 2 × 2 avec missions, activités récentes, imprimantes 3D et horloge |
| `fabinventory.png` | FabInventory | Écran de connexion de l'espace d'administration, avec le bouton Keycloak |
| `connexion-keycloak.png` | FabHome | Connexion lorsque Keycloak est configuré et joignable : seul le bouton « Se connecter avec FabDesk (Keycloak) » et le lien de secours |
| `connexion-secours.png` | FabHome | Connexion lorsque Keycloak est injoignable : bandeau « Mode secours », explication et formulaire local de secours |

## Reproduction

```bash
python docs/captures/version-stable/tools/capture.py
```

Le script utilise `tests/e2e/server.py` avec des bases temporaires, un faux
point de découverte OIDC local pour l'état « Keycloak joignable », un port
fermé pour l'état « Keycloak injoignable », et une slide FabBoard synthétique
posée dans la base temporaire. Il exige Playwright avec Chromium.

## Limites

- Les comptes et les données visibles sont synthétiques ou ceux du compte de
  test local ; aucune capture ne contient de mot de passe ni de donnée réelle.
- FabHome affiche « Bonjour Steven » et ses raccourcis par défaut : ce sont les
  valeurs de l'installation de démonstration.
- Le libellé « Fabtrack » de la tuile FabHome est encore celui du code actuel
  de l'interface ; il n'a pas été modifié dans cette mission de documentation.
- Les captures ne remplacent pas une vérification sur une installation réelle
  avec un vrai Keycloak après déploiement.
