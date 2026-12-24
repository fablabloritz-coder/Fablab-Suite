# Politique de sécurité

## Versions prises en charge

La dernière version publiée de chaque application et la branche `main` reçoivent
les corrections de sécurité. Les versions antérieures ne sont pas maintenues.

## Signaler une vulnérabilité

N'ouvrez **pas** d'issue publique et ne publiez pas de détail exploitable.

Utilisez le signalement privé de GitHub :

1. ouvrir l'onglet **Security** du dépôt `fablabloritz-coder/Fablab-Suite` ;
2. choisir **Report a vulnerability** (GitHub Security Advisories) ;
3. décrire la version concernée, les étapes de reproduction, l'impact et, si
   possible, une proposition de correction.

Le mainteneur accuse réception dès que possible, évalue l'impact et coordonne
la correction et la publication. Merci de laisser un délai raisonnable avant
toute divulgation publique.

## Périmètre

Sont notamment concernés :

- l'authentification, les sessions, les cookies et les clés de signature ;
- les secrets (`FLASK_SECRET_KEY`, `FABHOME_SECRET`, `SECRET_KEY`) ;
- les API inter-applications `/api/fabsuite/*` et les appels sortants ;
- les imports, exports et restaurations de fichiers ;
- les scripts d'installation et de sauvegarde.

## Secrets de configuration FabHome

FabHome stocke les clés API des services dans sa base. Depuis la version 1.19.0 :

- la page d'accueil ne renvoie plus ces valeurs ; elle indique seulement
  qu'un secret est défini ;
- `GET /api/config/export` demande une session administrateur et masque les
  secrets par défaut ; `?include_secrets=1` est réservé à l'administration et
  journalisé (`config_export_secrets`) ;
- un champ secret vide conserve la valeur enregistrée ; l'effacement demande
  une case explicite.

Après une mise à jour depuis une version antérieure, considérer que les
secrets affichables par l'ancienne interface ont pu être exposés : les
renouveler (Pi-hole, AdGuard, Plex, Proxmox, etc.) puis les ressaisir
dans FabHome, Réglages → Connexions et Services.

## Appels sortants FabHome

Depuis la version 1.20.0, FabHome vérifie les certificats TLS des appels
sortants (manifestes, widgets, favicons, services, statuts de liens). Les URL
refusent les adresses de métadonnées cloud, le link-local, le loopback non
configuré et les schémas autres que HTTP(S) ; les redirections et la taille
des réponses sont bornées.

Une installation qui utilise un certificat auto-signé sur le LAN peut
rétablir l'ancien comportement avec `FABHOME_ALLOW_INSECURE_TLS=1`. Ce mode
désactive la vérification TLS pour tous les appels sortants : ne l'activer que
sur un réseau de confiance.

## Session admin partagée des cinq applications

Depuis FabHome 1.43.0, Fabtrack 2.26.0, PretGo 1.36.0, FabBoard 3.22.0 et
FabInventory 2.21.0, en administration locale (sans SSO), les cinq
applications peuvent partager un cookie admin signé, activé par
`FABSUITE_SESSION_SECRET`. Se connecter sur une application ouvre les quatre
autres ; une déconnexion les ferme toutes.

Ce que le partage change en cas de vol de cookie :

- un cookie volé ouvre **les cinq** administrations, pas une seule ;
- la déconnexion ne le révoque pas : elle supprime le cookie du navigateur,
  pas les copies qui circulent. Une copie reste valide jusqu'à l'expiration ;
- la révocation immédiate est la réinitialisation du compte admin (carte
  « Compte admin » ou `suite_admin.py`) : elle incrémente la version de
  session de chaque application, et chaque application refuse alors le cookie.

Ce qui borne le risque :

- durée de vie absolue de 24 heures (`FABSUITE_SHARED_SESSION_HOURS`, 0 pour
  désactiver) et expiration après 24 heures d'inactivité ;
- `HttpOnly` (aucun accès JavaScript), `SameSite=Lax`, `Secure` dès que la
  requête est HTTPS ;
- signature HMAC-SHA256 avec un secret propre au canal : un cookie du stable
  n'ouvre pas la bêta, et inversement ;
- le cookie ne contient ni mot de passe ni hash, seulement l'identité, les
  versions de session et des horodatages ;
- le mode SSO FabDesk n'utilise pas ce cookie : il garde son comportement
  application par application ;
- FabInventory n'a qu'un rôle administrateur : la connexion avec son compte
  `admin` pose le cookie commun et ouvre donc aussi les quatre autres
  applications. Un autre administrateur FabInventory reste local. Si ces
  comptes doivent rester séparés, ne pas activer `FABSUITE_SESSION_SECRET`.

Pour revenir au comportement précédent (un cookie par application), vider
`FABSUITE_SESSION_SECRET` et redémarrer les cinq applications.

## Sauvegardes SQLite

Les sauvegardes applicatives et les snapshots de la suite utilisent l'API
`Connection.backup` de SQLite : une base en mode WAL est copiée avec les
transactions validées qui restent dans le journal, sans archiver `-wal` ou
`-shm` à la place de la base. Chaque copie est contrôlée avec
`PRAGMA integrity_check` avant d'être livrée ou archivée.

Les snapshots `suite_backup` passent par un staging temporaire, suivent les
liens symboliques sans les traverser et vérifient chaque base archivée. Une
copie incohérente invalide le snapshot au lieu de produire une archive
trompeuse.

## Écritures Fabtrack

Depuis Fabtrack 2.18.0, toutes les écritures HTTP (`POST`, `PUT`, `PATCH`,
`DELETE`) demandent une session administrateur, y compris sous
`/missions/api/*` et `/stock/api/*`, ainsi que `/api/setup/apply` et la page
`/setup`. Les lectures, la page de saisie et les exports restent publics.

Une écriture anonyme reçoit une réponse `401` en JSON pour les API ; une page
protégée redirige vers `/admin/login`.

## Récupération du compte administrateur

Depuis la version 1.21.0 du socle, la récupération passe par le CLI local
`suite_admin.py` (voir `docs/RECUPERATION_ADMIN.md`). Il réinitialise le compte
`admin` sans exposer de route HTTP, sauvegarde l'ancien fichier avant écriture
et incrémente `session_version` (ou `auth_epoch` pour FabInventory) : les
sessions ouvertes avant le reset sont détruites à leur prochain appel.

Depuis la décision du 24 décembre 2026, toute la suite passe par Keycloak et le
compte local n'est plus qu'un secours : il n'est plus créé avec `1234`. Supprimer
`data/admin_auth.json` ne rétablit donc plus `admin` / `1234` ; cela retire le
secours local de l'application. Préférer le CLI, qui conserve une sauvegarde et
journalise `auth_reset_cli` sans mot de passe, ou régler le compte de secours
dans le lanceur.

`1234` n'est accepté que comme **mot de passe de départ du compte partagé
Keycloak** (`admin` du realm `fabsuite`), avec l'action exigée « Mettre à jour le
mot de passe » à la première connexion. Si `ADMIN_PASSWORD` ou le champ du
lanceur est renseigné, c'est ce mot de passe qui sert, sans changement imposé,
sauf s'il vaut `1234` (temporaire et changement imposé).
Aucune application n'ouvre de session locale sans changement quand l'empreinte
correspond encore à `1234`. Le compte de la console Keycloak reste `kcadmin`,
stocké dans `keycloak/config.json` (0600) et réinitialisable depuis le lanceur.

## Bonnes pratiques pour les contributeurs

- Ne jamais committer de secret, de jeton, de mot de passe ou de donnée réelle.
- Utiliser des variables d'environnement et les fichiers `.env` ignorés.
- Valider les entrées et conserver les contrôles d'accès existants.
- Signaler toute dépendance vulnérable via une PR dédiée.
