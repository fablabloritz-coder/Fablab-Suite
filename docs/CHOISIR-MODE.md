# Choisir le mode de connexion (guide court)

Tout est calculé par un seul module, `fabsuite_modes.py`. Le GUI, l'écriture
des environnements, Keycloak et la bascule stable ↔ bêta lisent le même
résultat : aucune adresse, URL ou port n'est recopié ailleurs.

## Règles de cohérence

- L'adresse des applications et l'URL de retour OIDC viennent du même calcul :
  retour = `<adresse application>/oidc/callback`.
- **Nom de domaine** : adresses `https://<app>.<domaine>` sans port local,
  émetteur `https://keycloak.<domaine>/realms/fabsuite`.
- **HTTPS local** : adresses et retours `https://<IP locale>:<port TLS>`
  (certificat local, jamais un nom public). Réservé à la **stable**.
- **SSO** : l'émetteur public déjà configuré (par exemple
  `https://keycloak.mawheart.fr/realms/fabsuite`) reste tel quel, même en
  réseau HTTP ou HTTPS local. Sans émetteur configuré, Keycloak local prend
  `http://<hôte local>:8080/realms/fabsuite`.
- `FABSUITE_LOCAL_IP` ne reçoit jamais un nom de domaine public.
- Impossible de mélanger domaine public + port local, ou IP locale + certificat
  public : le GUI refuse avec un message simple.

## Que choisir selon la situation

| Situation | Mode conseillé | Connexion | Adresses produites (stable) |
|---|---|---|---|
| Lycée sans nom de domaine, accès depuis les postes du réseau | **Réseau local (HTTP)** | Compte admin local (ou SSO si Keycloak public configuré) | `http://192.168.1.65:3001`, `:5555`, `:5000`, `:5580`, `:5590` |
| Lycée sans domaine, serveur utilisé sur place seulement | **Local (serveur seulement)** | Compte admin local | `http://127.0.0.1:3001` … `:5590` |
| Maison / petit réseau, sans domaine public | **Réseau local (HTTP)** ou **Local (serveur seulement)** | Compte admin local | idem ci-dessus |
| Maison, chiffrement sans nom public (stable uniquement) | **HTTPS local** | Compte admin local ou SSO | `https://192.168.1.65:3443` … `:3447` |
| Domaine public disponible (`mawheart.fr`) | **Nom de domaine** | **Un compte pour tout le monde** (SSO) | `https://fabhome.mawheart.fr`, `https://fabtrack.mawheart.fr`, `https://pretgo.mawheart.fr`, `https://fabboard.mawheart.fr`, `https://fabinventory.mawheart.fr` |

En **bêta**, les ports valent ceux du stable + 100 : `3101`, `5655`, `5100`,
`5680`, `5690` (exemple réseau : `http://192.168.1.65:3101`). Le HTTPS local
bêta est refusé (réservé à la stable) ; choisir « Nom de domaine » pour la bêta.

## Les 16 combinaisons

`S` = stable, `B` = bêta. `<ip>` = IP locale du serveur (ex. `192.168.1.65`),
`<dom>` = domaine public. `<ports>` = ports de la version (`3001…` en S,
`3101…` en B) ; `<tls>` = `3443…3447` (S seulement).

| Version | Exposition | Connexion | Hôte des apps | Émetteur Keycloak | Retour OIDC | Écrit dans le `.env` actif |
|---|---|---|---|---|---|---|
| S | local-only | local | `http://127.0.0.1:<ports>` | aucun | `http://127.0.0.1:<port>/oidc/callback` (non utilisé) | `FABSUITE_EXPOSITION=local-only`, `FABSUITE_DOMAINE=`, `FABSUITE_BIND_IP=127.0.0.1`, `FABSUITE_LOCAL_IP=`, `FABSUITE_OIDC_ENABLED=0` |
| S | local-only | sso | `http://127.0.0.1:<ports>` | émetteur configuré (sinon `http://127.0.0.1:8080/realms/fabsuite`) | `http://127.0.0.1:<port>/oidc/callback` | idem + `FABSUITE_OIDC_ENABLED=1`, `FABSUITE_OIDC_ISSUER=<émetteur>`, `<APP>_OIDC_REDIRECT_URL` |
| S | local | local | `http://<ip>:<ports>` | aucun | `http://<ip>:<port>/oidc/callback` (non utilisé) | `FABSUITE_EXPOSITION=local`, `FABSUITE_DOMAINE=`, `FABSUITE_BIND_IP=0.0.0.0`, `FABSUITE_LOCAL_IP=<ip>`, `FABSUITE_OIDC_ENABLED=0` |
| S | local | sso | `http://<ip>:<ports>` | émetteur configuré (sinon `http://<ip>:8080/realms/fabsuite`) | `http://<ip>:<port>/oidc/callback` | idem + `FABSUITE_OIDC_ENABLED=1`, `FABSUITE_OIDC_ISSUER=<émetteur>`, `<APP>_OIDC_REDIRECT_URL` |
| S | https-local | local | `https://<ip>:<tls>` | aucun | `https://<ip>:<tls>/oidc/callback` (non utilisé) | `FABSUITE_EXPOSITION=https-local`, `FABSUITE_DOMAINE=`, `TLS_HOST=<ip>`, `FABSUITE_BIND_IP=0.0.0.0`, `FABSUITE_LOCAL_IP=<ip>`, `FABSUITE_OIDC_ENABLED=0` |
| S | https-local | sso | `https://<ip>:<tls>` | émetteur configuré (sinon `http://<ip>:8080/realms/fabsuite`) | `https://<ip>:<tls>/oidc/callback` | idem + `FABSUITE_OIDC_ENABLED=1`, `FABSUITE_OIDC_ISSUER=<émetteur>`, `<APP>_OIDC_REDIRECT_URL` |
| S | domaine | local | `https://<app>.<dom>` | aucun | `https://<app>.<dom>/oidc/callback` (non utilisé) | `FABSUITE_EXPOSITION=domaine`, `FABSUITE_DOMAINE=<dom>`, `FABSUITE_BIND_IP=0.0.0.0`, `FABSUITE_LOCAL_IP=`, `FABSUITE_OIDC_ENABLED=0` |
| S | domaine | sso | `https://<app>.<dom>` | `https://keycloak.<dom>/realms/fabsuite` | `https://<app>.<dom>/oidc/callback` | idem + `FABSUITE_OIDC_ENABLED=1`, `FABSUITE_OIDC_ISSUER=https://keycloak.<dom>/realms/fabsuite`, `<APP>_OIDC_REDIRECT_URL` |
| B | local-only | local | `http://127.0.0.1:<ports B>` | aucun | `http://127.0.0.1:<port B>/oidc/callback` (non utilisé) | comme S, ports beta |
| B | local-only | sso | `http://127.0.0.1:<ports B>` | émetteur configuré (sinon `http://127.0.0.1:8080/realms/fabsuite`) | `http://127.0.0.1:<port B>/oidc/callback` | comme S, ports beta |
| B | local | local | `http://<ip>:<ports B>` | aucun | `http://<ip>:<port B>/oidc/callback` (non utilisé) | comme S, ports beta |
| B | local | sso | `http://<ip>:<ports B>` | émetteur configuré (sinon `http://<ip>:8080/realms/fabsuite`) | `http://<ip>:<port B>/oidc/callback` | comme S, ports beta |
| B | https-local | local | **refusé** : HTTPS local réservé à la stable | — | — | aucune écriture |
| B | https-local | sso | **refusé** : HTTPS local réservé à la stable | — | — | aucune écriture |
| B | domaine | local | `https://<app>.<dom>` (ou `<dom>` = `beta.mawheart.fr`) | aucun | `https://<app>.<dom>/oidc/callback` (non utilisé) | comme S, ports beta |
| B | domaine | sso | `https://<app>.<dom>` (ou `<dom>` = `beta.mawheart.fr`) | `https://keycloak.<dom>/realms/fabsuite` | `https://<app>.<dom>/oidc/callback` | comme S, ports beta |

## Valeurs OIDC écrites par Keycloak

En SSO, « Brancher les applications » écrit : `FABSUITE_OIDC_ENABLED=1`,
`FABSUITE_OIDC_ISSUER`, `FABSUITE_LOCAL_IP` (vide en local-only et en domaine),
`<APP>_OIDC_CLIENT_ID`, `<APP>_OIDC_CLIENT_SECRET` et
`<APP>_OIDC_REDIRECT_URL` pour FabHome, Fabtrack, PretGo, FabBoard et
FabInventory. Keycloak déclare aussi ces retours et leurs origines de
déconnexion : boucle locale, hôte local HTTP, hôte local HTTPS en HTTPS local,
et URL publique HTTPS en mode domaine.

## Contrôles du GUI

Le GUI refuse avant d'agir, avec une phrase simple :

- nom de domaine manquant ou invalide ;
- HTTPS local demandé pour la bêta ;
- adresse locale du serveur introuvable (ni IP, ni `FABSUITE_LOCAL_IP`, ni
  `TLS_HOST` local) ;
- SSO choisi alors que Keycloak/Docker est explicitement injoignable (le
  compte admin local reste toujours disponible ; un service simplement arrêté
  ou non installé est préparé automatiquement).
