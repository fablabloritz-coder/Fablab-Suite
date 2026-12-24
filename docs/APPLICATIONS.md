# Applications de la FabLab Suite

## FabHome (hub central)

Rôle:
- centraliser les services et applications de la suite
- agréger les widgets FabSuite
- gérer les enregistrements d'apps (`/api/suite/*`)

Pour qui:
- responsable FabLab
- superviseur infrastructure

Cas d'usage:
- visualiser l'état global
- ouvrir rapidement chaque application
- superviser les alertes consolidées

## FabTrack (production et atelier)

Rôle:
- suivi des machines et disponibilités
- suivi des consommations
- gestion stock atelier (module intégré)
- gestion missions/tâches (kanban intégré)

Pour qui:
- équipe technique
- encadrants atelier

Cas d'usage:
- savoir quelles machines sont disponibles/en panne
- suivre les matières consommées
- piloter missions et priorités opérationnelles

## PretGo (prêts de matériel)

Rôle:
- gérer les prêts/retours d'équipements
- historiser les emprunts
- suivre les retards

Pour qui:
- accueil
- responsables prêt matériel

Cas d'usage:
- enregistrer un nouveau prêt
- marquer un retour
- contrôler les prêts en retard

## FabBoard (affichage TV)

Rôle:
- afficher les informations de la suite sur écran (dashboard)
- consommer les données de FabTrack/PretGo en lecture
- afficher la tournée du jour et les menus de la semaine en cours via l'API PretGo, sans connexion Pronote (widgets masqués par défaut tant que `FABSUITE_PRONOTE_ENABLED` n'est pas activé ; le Menu de la semaine demande aussi `FABSUITE_MENU_SEMAINE_ENABLED=1`)
- présenter des widgets dynamiques et des slides

Pour qui:
- public atelier
- équipe sur zone de production

Cas d'usage:
- afficher l'état machines en temps réel
- afficher missions en cours
- diffuser informations synthétiques sur écran

Accès:
- affichage TV **public sans compte**, en lecture seule : `/`, `/ecran/<n>`, `/api/display/config` (réglages d'affichage limités), `/api/display/slides` et lectures des widgets ; aucun nom, e-mail, jeton ni erreur serveur dans ces réponses
- paramètres et API de configuration **réservés au compte admin de la suite** (local admin, session partagée admin ou Keycloak admin) : slides, widgets, layouts, réglages, rotation, couleurs, médias, sources, cache, menu de la semaine ; sans session une page renvoie vers `/admin/login` et une API répond `401` JSON, un rôle non admin reçoit `403`

## FabInventory (inventaire IT)

Rôle:
- centraliser les inventaires logiciels des masters
- suivre les versions, licences, absences et l'évolution du parc
- produire les rapports et exports d'audit
- outil interne réservé aux administrateurs : toutes les pages et API exigent
  une session admin (hors `/admin/login`, parcours OIDC et fichiers statiques) ;
  la gestion des professeurs a été retirée, l'Annuaire de FabHome fait foi

Pour qui:
- équipe informatique du FabLab
- administrateurs

Cas d'usage:
- importer un scan de master et comparer deux scans
- préparer un pack logiciel et suivre les absences
- consulter les rapports parc et les exports CSV

## Compte administrateur commun

Les cinq applications partagent le même contrat d'administration :

- connexion par Keycloak (bouton « Se connecter avec FabDesk »), même à la première connexion ; le formulaire local n'est qu'un secours (lien discret, mode secours automatique si le fournisseur ne répond pas, badge « Keycloak non configuré » sinon) ;
- compte de secours local sans seed `admin` / `1234` : mot de passe réglé par le lanceur ou `suite_admin.py` ; un ancien compte local dont l'empreinte vérifie encore `1234` force le changement à la connexion locale ; `1234` n'est que le mot de passe de départ temporaire du compte partagé Keycloak (changement imposé) quand aucun mot de passe n'est fourni ;
- un cookie et une clé de signature par application (`fabsuite_<app>_session`, sous-clé HMAC de la clé de base de l'application), donc aucune connexion croisée entre deux ports ; FabHome lit `FABHOME_SECRET`, les autres applications lisent `FLASK_SECRET_KEY` (FabInventory : `SECRET_KEY`) ;
- pages `/admin/login`, `/admin/logout` et `/admin/password` ;
- l'administration ne conditionne que les écrans de configuration : la saisie, la consultation et l'affichage TV restent libres, sauf FabInventory, outil interne dont toutes les pages et API demandent une session admin.

Les cinq applications embarquent la copie commune `fabsuite_core/auth.py`. FabHome, FabTrack, PretGo et FabBoard lui confient aussi leur compte administrateur. FabInventory garde ses comptes en base (rôle unique `admin` depuis la version 2.20.0, migration 18) sans seed automatique et avec un contrôle de rôle fail-closed : un rôle absent ou inconnu n'ouvre jamais l'administration ; depuis la version 2.19.0, il lui emprunte la **politique de session** (`init_session_policy` : inactivité 1440 minutes, verrou des réglages 30 minutes), pas son stockage de mot de passe. **Son compte admin local est le compte admin partagé de la suite** (`suite_admin_username`), reconnu administrateur sans fiche Annuaire ; **Keycloak reste la connexion** des personnes. Les deux servent seulement à entrer dans le logiciel et à accéder à ses fonctions : la page `/admin/comptes` explique ce choix, `/admin/comptes/add` refuse de créer un doublon de compte local, et le compte partagé n'est ni réinitialisé ni désactivé depuis cette page. La table `admin_users` et le compte existant sont conservés ; un éventuel compte local historique hors compte partagé reste listé et gérable.

### Règle de synchronisation de `fabsuite_core`

`fabsuite_core` est **vendored** : ce n'est pas un paquet pip, chaque application en embarque une copie. Les cinq copies doivent rester **identiques octet pour octet**.

- Copies concernées : `FabHome/fabsuite_core/`, `Fabtrack/fabsuite_core/`, `PretGo/fabsuite_core/`, `FabBoard/fabsuite_core/` et `FabInventory/FabInventory/fabsuite_core/`. Cette dernière n'existait pas à l'origine : FabInventory expose aussi ses propres endpoints `/api/fabsuite/*`, et son dossier `fabsuite_core` est arrivé avec le socle commun (gabarit, SSO, proxy). Il ne sert pas à son compte administrateur, qui reste en base.
- **Source de vérité : la copie de FabHome** (`FabHome/fabsuite_core/`). Toute évolution part de là, puis est recopiée sur les quatre autres **dans le même commit**. Une copie d'application qui diverge est réalignée sur FabHome, jamais l'inverse ; personne ne modifie une seule copie en croyant toucher le noyau global.
- Aucune divergence volontaire n'est admise : si une application a besoin d'un comportement différent, il passe par un paramètre d'appel ou du code local à l'application, jamais par une retouche de la copie. Exemple : FabInventory passe `login_endpoint`, `unlock_endpoint` et `zone_applies` à `init_session_policy`, sans modifier la règle commune.
- `fabsuite_core/VERSION` est la version du noyau, commune aux cinq copies. Elle ne suit pas `APP_VERSION` de l'application hôte et ne se confond pas avec elle.
- Contrôle avant commit :

```bash
for app in Fabtrack PretGo FabBoard FabInventory/FabInventory; do
  diff -rq --exclude=__pycache__ FabHome/fabsuite_core "$app/fabsuite_core" || echo "DIVERGENCE: $app"
done
python3 -m unittest discover -s tests -p 'contract_*.py' -v
```

Recopie après une modification validée dans FabHome (relancer le contrôle ci-dessus ensuite) :

```bash
find FabHome/fabsuite_core -name __pycache__ -type d -prune -exec rm -rf {} +
for app in Fabtrack PretGo FabBoard FabInventory/FabInventory; do
  rm -rf "$app/fabsuite_core"
  cp -a FabHome/fabsuite_core "$app/fabsuite_core"
done
```

Le script `scripts/sync_fabsuite_core.py` automatise ce contrôle et cette recopie depuis la référence `FabHome/fabsuite_core/` : `python3 scripts/sync_fabsuite_core.py` affiche fichier par fichier ce qui serait copié sans rien changer, et `python3 scripts/sync_fabsuite_core.py --apply` applique les mises à jour sûres. Toute divergence inverse (application de `VERSION` strictement plus récente ou fichier en plus) est signalée et conservée, jamais écrasée.

Au dernier contrôle (2026-12-22), les cinq copies de `fabsuite_core` sont identiques et `VERSION` vaut `1.1.0` partout.

Récupération : ne pas supprimer `data/admin_auth.json` (cela retire le secours local de l'application). Utiliser `python3 suite_admin.py auth reset --app <application> --generate --yes`, ou régler le compte de secours dans le lanceur. FabInventory n'utilise pas ce fichier : sa commande de réinitialisation est dans son README.

## Communication inter-apps

Principe:
- chaque app expose un manifest et un health endpoint FabSuite
- FabHome référence les apps et agrège les widgets
- FabBoard synchronise ses données depuis les apps sources

Endpoints FabSuite standard:
- `/api/fabsuite/manifest`
- `/api/fabsuite/health`

## Ports par défaut

- FabHome: 3001 (container 3000)
- FabTrack : 5555
- PretGo: 5000
- FabBoard: 5580
- FabInventory: 5590

## Pourquoi ce découpage en apps

- séparation claire des responsabilités
- maintenance plus simple
- déploiement flexible (app par app)
- meilleure résilience: une app peut être redémarrée sans bloquer toute la suite
