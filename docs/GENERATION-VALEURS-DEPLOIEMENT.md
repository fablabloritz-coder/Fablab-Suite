# Génération des scripts shell et des fichiers Compose

Date : 22/12/2026 — suite de `docs/AUDIT-VALEURS-EN-DUR.md` (point 3).

## Résumé pour Steven

- **203 valeurs centralisées** dans `fabsuite_deploiement.py` (qui dérive de
  `fabsuite_modes.py`), soit **1535 occurrences** dans :
  - les 2 scripts shell (`fabsuite-ubuntu.sh`, `fabsuite_beta.sh`) ;
  - les 16 fichiers Compose du dépôt (racine, TLS, Keycloak, applications,
    surcouches bêta et développement).
- Les **18 fichiers générés restent identiques** : aucune valeur, aucun nom de
  conteneur, aucun port, aucun chemin et aucun message ne change aujourd'hui.
- Les scripts restent **autonomes sur le serveur** : ils sont versionnés tels
  quels et n'ont pas besoin de Python ni de `fabsuite_deploiement.py` pour
  tourner. Seul le dépôt a besoin du générateur.

## Fonctionnement

- **Source unique des valeurs** : `fabsuite_deploiement.py`. Il reprend les
  applications, ports, ports TLS, fichiers et dossiers de `fabsuite_modes.py`
  et ajoute les valeurs de déploiement : conteneurs bêta, projets Compose,
  images et versions, valeurs Keycloak par défaut, sous-réseaux, services et
  timers systemd, limites mémoire, chemins d'installation/sauvegarde, version
  du helper.
- **Modèles** : `scripts/modeles/` contient la structure et les commentaires
  avec des jetons `@@NOM@@` (par exemple `@@APP_PORT_FABHOME@@`,
  `@@CONTAINER_KEYCLOAK_DB@@`). Aucune valeur technique centrale n'y est
  recopiée.
- **Générateur** : `scripts/generer_deploiement.py`.
  - `python3 scripts/generer_deploiement.py` : **aperçu**, affiche les fichiers
    en écart et le diff, sans rien écrire.
  - `python3 scripts/generer_deploiement.py --check` : même aperçu, mais code
    de sortie 1 dès qu'un fichier versionné ne correspond plus aux modèles ou à
    la source. La CI racine lance cette commande à chaque PR.
  - `python3 scripts/generer_deploiement.py --apply` : régénère les fichiers en
    écart (LF pour les scripts, style de fin de ligne existant pour les
    Compose).
- **Contrôle automatique** : `tests/test_generation_deploiement.py` vérifie la
  dérivation depuis `fabsuite_modes.py`, l'alignement des 18 fichiers,
  l'égalité avec le Compose Keycloak embarqué par `fabsuite_keycloak.py`,
  l'échec de `--check` sur un écart, un jeton inconnu, un changement de source
  ou un fichier non UTF-8, l'aperçu sans écriture, `--apply` (dont le droit
  exécutable des scripts recréés), les valeurs inchangées et la syntaxe
  `bash -n`.
- **Fins de ligne** : le contrôle compare le texte normalisé LF pour rester
  vert sous Windows et Linux ; `--apply` écrit les scripts en LF et conserve
  le style existant des fichiers Compose.

## Ce qui reste en dur, et pourquoi

| Cas | Exemple | Raison |
|---|---|---|
| Identifiants de modes et de branches | `beta`, `main`, `stable`, `local-only`, `https-local`, `domaine`, `sso` | Contrat partagé avec le GUI, les tests et les scripts ; ce ne sont pas des valeurs de déploiement à changer seules. |
| Noms d'actions, options CLI et fonctions shell | `prepare`, `--env-file`, `compose_root`, `port_beta` | Interface et logique des scripts, pas des valeurs d'environnement. |
| Clés d'environnement du contrat | `FABSUITE_*`, `TZ`, `PRONOTE_*`, `FLASK_SECRET_KEY`, clés `OIDC_*` | Noms d'interface lus par les applications ; les valeurs par défaut des ports, chemins de données, mémoire, images et Keycloak sont, elles, centralisées. Les valeurs OIDC propres à chaque application restent dans les modèles. |
| Structure Compose | noms de services `keycloak`, `suite-admin`, volumes `keycloak_db`, `caddy_data`, options `read_only`, `cap_drop`, `healthcheck`, tailles `128m`/`50m`/`20m`, délais | Syntaxe et réglages de la plateforme, pas des identifiants de port, domaine ou version. |
| Casse historique de l'URL bêta | `FabLab-Suite.git` au lieu de `Fablab-Suite.git` | Conservée pour ne changer aucune valeur ; elle est dérivée du dépôt de `fabsuite_modes.py`, et un changement de dépôt suivra. |
| Chemins internes aux conteneurs | `/app/data`, `/suite-admin`, `/data`, `/etc/caddy/...`, `/opt/keycloak/data` | Découpage interne des images ; les chemins de l'hôte et les chemins d'installation sont centralisés. |
| Exemples et prose | `13443`/`13447` dans l'aide, `192.168.1.65`, textes des messages | Documentation et exemples volontairement fixes. |
| `run_fabsuite_ssh.ps1` et code des applications | valeurs propres au bootstrap Windows ou aux applications Flask | Hors du périmètre de cet audit (GUI déjà couvert par la PR #481 ; applications non modifiées). |

## Vérifications

- `python scripts/generer_deploiement.py --check` : 18 fichiers alignés.
- `tests/test_generation_deploiement.py` : 17 tests OK (1 ignoré sous Windows pour le droit exécutable POSIX).
- Tests racine ciblés (audit des valeurs en dur, TLS, mémoire, bêta, canaux
  isolés, comptoir, agents, keycloak, migration proxies, audit GUI) : les
  échecs locaux restants sont les tests qui appellent `bash`/WSL absent sous
  Windows ; la CI Linux exécute ces tests.
- `bash -n` sur les deux scripts : OK.
- Les 16 fichiers Compose se chargent avec PyYAML et restent inchangés.
- Aucun changement visible ou fonctionnel : pas de capture nécessaire.

## Limite à assumer

Aucun cycle complet d'installation sur une machine neuve n'a été fait ici.
Les fichiers générés sont identiques à ceux déjà testés, mais il reste à
vérifier sur `servlefchr` : `docker compose config`/`up` des 16 fichiers
Compose, un cycle `install`/`update`/`backup`/`restore` stable, un
`prepare`/`install` bêta, et le mode HTTPS local/domaine.
