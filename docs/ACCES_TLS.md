# Accès sécurisé (TLS) — trois niveaux

La suite fonctionne sans nom de domaine : c'est le niveau par défaut. Le
chiffrement est optionnel, activé par un profil Compose dédié. Chaque
application garde sa propre adresse et reste à la racine de cette adresse :
aucun chemin n'est réécrit.

| Niveau | Nom | Ce que voit le navigateur | Configuration |
|---|---|---|---|
| 1 | Simple | `http://adresse:port` | Aucune (état par défaut) |
| 2 | Chiffré sans domaine | `https://adresse:3443` … `3447`, avertissement à accepter une fois par poste | Aucune : le GUI fabrique le certificat (`TLS_CERT_FILE` seulement pour un certificat fourni) |
| 3 | Domaine + certificat public | `https://fabhome.exemple.org` … | `TLS_DOMAIN`, `TLS_EMAIL`, DNS, ports 80/443 |

Le panneau **Accès sécurisé** de FabHome (mode édition du lanceur, ou
`/acces-securise` connecté en administrateur) enregistre le niveau choisi,
affiche les ports publiés, leur état quand il peut le lire, les commandes
exactes et les avertissements. FabHome ne redémarre pas les conteneurs.

## Niveau 1 — Simple (par défaut)

Rien à faire. `docker compose up -d` démarre les cinq applications en HTTP sur
les ports publiés (3001, 5555, 5000, 5580, 5590). Le service Caddy est dans le
profil `tls` : il n'est jamais démarré par cette commande.

Retour au niveau 1 depuis un autre niveau :

```bash
docker compose --profile tls down caddy
```

## Niveau 2 — Chiffré sans domaine

Dans le mode simple, cochez **Chiffré (HTTPS local)** puis cliquez sur
**Appliquer les choix**. Le centre de contrôle fait tout le reste : il fabrique
le certificat, démarre Caddy et affiche les adresses en `https://`. Rien à
taper, rien à générer à la main.

### Ce que le serveur fabrique

Le helper `fabsuite_tls.py` appelle `openssl` et crée **un seul certificat**
avec plusieurs noms dans son SAN :

- `localhost`, `127.0.0.1` et `::1` ;
- l'adresse IP locale du serveur ;
- son nom d'hôte court et complet, quand il en a un.

Une seule base couvre donc les trois façons d'ouvrir la suite. Si l'adresse IP
ou le nom change, le renouvellement suivant refabrique le certificat avec les
nouveaux noms.

Fichiers sur le serveur :

```
deploy/caddy/local/cert.pem    certificat public (0644)
deploy/caddy/local/key.pem     clé privée (0600, dossier 0700)
deploy/caddy/local/names.json  noms couverts et date de fabrication
```

Pour le certificat fabriqué, la clé privée ne quitte jamais le serveur. Elle
n'est jamais affichée, ni dans le journal, ni dans une réponse du helper :
`status` lit seulement le certificat public et indique si la clé existe. Le
mode avancé accepte aussi une clé fournie par l'établissement : elle est
envoyée du poste vers le serveur par SFTP, puis n'est ni relue, ni affichée,
ni recopiée ailleurs.

### Adresses obtenues

| Application | Adresse HTTPS |
|---|---|
| FabHome | `https://adresse:3443` |
| Fabtrack | `https://adresse:3444` |
| PretGo | `https://adresse:3445` |
| FabBoard | `https://adresse:3446` |
| FabInventory | `https://adresse:3447` |

Caddy utilise des blocs `https://:PORT` : tous les noms sont acceptés sur ces
ports, sans dépendre de `TLS_HOST`. `default_sni` présente le nom du serveur
quand un client n'envoie pas de SNI (cas d'une IP). Les ports HTTP d'origine
restent ouverts : le niveau 2 ajoute le chiffrement, il ne ferme rien. Seuls
les cinq ports HTTPS sont publiés, pas 80 ni 443.

### L'avertissement du navigateur est normal

Le certificat est signé par le serveur lui-même. Aucun navigateur ne le
connaît d'avance : il affiche « Votre connexion n'est pas privée ». Ce n'est
pas une attaque, et la connexion reste chiffrée. L'écran du mode simple donne
l'empreinte SHA-256 et la marche à suivre :

1. **Avancé**, puis **Continuer vers l'adresse** (Chrome, Edge) ou
   **Accepter le risque** (Firefox).
2. Vérifier que l'empreinte affichée par le navigateur correspond à celle du
   centre de contrôle.
3. Accepter une fois par poste. Les visites suivantes ne demandent plus rien.

Une installation dans le magasin du système n'est plus nécessaire. Si vous la
voulez quand même, exportez le certificat public et installez-le comme
autorité : le certificat local est auto-signé, il n'y a pas de volume
`caddy_data` à copier.

### Renouvellement automatique

Le certificat est valable un an. Un timer systemd, `fabsuite-tls.timer`, lance
chaque jour `./fabsuite-ubuntu.sh renew-https-local`. Le helper refabrique le
certificat seulement s'il reste moins de 30 jours, si la clé manque ou si les
noms ont changé. Il recharge ensuite Caddy avec `caddy reload` :

- aucun redémarrage du conteneur ;
- aucune coupure visible pour les postes connectés ;
- le mode simple voit les jours restants et prévient quand la fin approche.

Vérifier l'état :

```bash
./fabsuite-ubuntu.sh https-local-status
./fabsuite-ubuntu.sh tls-timer-status
./fabsuite-ubuntu.sh renew-https-local
```

### Revenir à HTTP

Le bouton **Revenir à HTTP** du mode simple enregistre le mode réseau HTTP et
arrête Caddy. Les applications restent joignables en HTTP sur leurs ports
d'origine. Aucune donnée n'est supprimée.

### Certificat fourni par l'établissement

Le mode avancé garde la main : **Centre de contrôle → configuration → HTTPS
local** propose deux fichiers, le certificat et sa clé. Ils sont envoyés par
SFTP, vérifiés ensemble avec `openssl`, puis installés dans
`deploy/caddy/custom/`. Le helper refuse une clé qui ne correspond pas au
certificat. Le renouvellement de ce certificat reste à la charge de
l'établissement ; le timer le signale et ne l'écrase pas.

```bash
TLS_CERT_FILE=/etc/caddy/custom/cert.pem
TLS_KEY_FILE=/etc/caddy/custom/key.pem
```

### Ligne de commande (dépannage)

```bash
./fabsuite-ubuntu.sh enable-https-local --host 192.168.1.65
./fabsuite-ubuntu.sh import-tls-certificate \
  --cert-source /chemin/cert.pem --key-source /chemin/key.pem
./fabsuite-ubuntu.sh disable-https-local
```

`enable-https-local` refuse de démarrer si un certificat personnalisé est
configuré mais introuvable. Caddy ne publie pas son port d'administration :
`admin localhost:2019` reste dans le conteneur.

### Changer les ports du niveau 2

Les cinq ports HTTPS sont réglables un par un. Un port occupé empêche Caddy de
démarrer avec un message Docker peu clair (`failed to bind host port`).

```bash
TLS_PORT_FABHOME=13443
TLS_PORT_FABTRACK=13444
TLS_PORT_PRETGO=13445
TLS_PORT_FABBOARD=13446
TLS_PORT_FABINVENTORY=13447
```

Vérifier les ports sur le serveur :

```bash
python3 scripts/tls_ports_check.py
sudo ss -ltnp | grep -E ':(3443|3444|3445|3446|3447)\b'
```

Le script sépare trois états : libre, occupé, et non vérifiable faute de
droits. Un port qu'il ne peut pas vérifier n'est jamais annoncé libre. Codes
de sortie : `0` tout est libre, `1` au moins un port est occupé, `3` contrôle
incomplet (au moins un port non vérifiable), `2` argument illisible. Les ports
inférieurs à 1024 (80, 443) sont les seuls qui demandent des droits : sans
droits, le script lit `/proc/net/tcp`, qui liste les ports liés, et déclare
« non vérifiable » ce qu'il ne peut pas prouver.

Vérifier le certificat et le proxy :

```bash
curl -k https://192.168.1.65:3443/api/fabsuite/health
```

Limites honnêtes : le certificat local n'est pas reconnu par défaut, et il
faut l'accepter sur chaque poste. Un vrai navigateur du réseau local et un vrai
avertissement ne peuvent pas être testés dans l'environnement de développement.
L'ancien message Caddy `alert internal error` n'apparaît plus : le certificat
n'est plus demandé à l'autorité interne de Caddy, il est fourni par fichier.

## Niveau 3 — Domaine + certificat public

Caddy obtient un certificat public (Let's Encrypt) pour cinq noms.

1. Créez cinq enregistrements DNS de type A (ou AAAA) vers le serveur :

```
fabhome.exemple.org
fabtrack.exemple.org
pretgo.exemple.org
fabboard.exemple.org
fabinventory.exemple.org
```

2. Ouvrez les ports 80 et 443 depuis Internet. Le port 80 sert à la validation
   du certificat ; Caddy redirige ensuite vers 443.

3. Dans `.env` :

```bash
TLS_DOMAIN=exemple.org
TLS_EMAIL=admin@exemple.org
TRUSTED_PROXIES=10.83.0.0/16
```

Le niveau 3 exige un vrai nom public. Une IP ou un nom terminé par `.local`,
`.lan`, `.home`, `.internal`, `.localhost` ou `.test` est refusé par le panneau :
aucune autorité publique ne délivre de certificat pour ces noms. Utilisez le
niveau 2 dans ce cas.

4. Démarrez le proxy avec le fichier de ce niveau, qui publie 80 et 443 et
   sélectionne `Caddyfile.acme` :

```bash
docker compose -f docker-compose.yml -f docker-compose.tls-acme.yml --profile tls up -d caddy
```

Les deux fichiers de niveau ne se cumulent pas : `docker-compose.tls-interne.yml`
publie 3443-3447, `docker-compose.tls-acme.yml` publie 80 et 443. Chacun
remplace la commande de Caddy par son Caddyfile.

5. Adresses obtenues : `https://fabhome.exemple.org`, `https://fabtrack.exemple.org`,
   `https://pretgo.exemple.org`, `https://fabboard.exemple.org`,
   `https://fabinventory.exemple.org`.

### Ports 80 et 443 déjà pris

C'est le cas courant quand un serveur web (nginx, Apache, un autre Caddy) est
déjà installé. Deux solutions :

```bash
# a) libérer 80 et 443 sur l'autre service, puis relancer la commande du point 4

# b) décaler Caddy, et rediriger 80/443 de la box vers ces ports
TLS_HTTP_PORT=18080
TLS_HTTPS_PORT=18443
```

Avec la solution b, la validation ACME doit joindre le port 80 depuis
Internet : la redirection de la box vers `18080` est obligatoire, sinon Caddy
ne peut pas obtenir de certificat. Vérifier avant de démarrer :

```bash
python3 scripts/tls_ports_check.py
sudo ss -ltnp | grep -E ':(80|443)\b'
```

Pour identifier le processus qui occupe un port sans saisir de mot de passe,
autorisez seulement `ss` et `lsof` dans un fichier sudoers. Remplacez
`votre_utilisateur` par votre nom de connexion :

```bash
sudo visudo -f /etc/sudoers.d/fabsuite-ports
# contenu :
votre_utilisateur ALL=(root) NOPASSWD: /usr/bin/ss -ltn, /usr/bin/ss -ltnp, /usr/bin/lsof -nP -iTCP -sTCP:LISTEN
```

Vérifiez le fichier (`sudo visudo -cf /etc/sudoers.d/fabsuite-ports`), puis
testez avec `sudo -n ss -ltnp` : aucune question de mot de passe. La règle ne
donne aucun autre droit que lister les ports ouverts.

Limites honnêtes : sans les cinq noms DNS et sans les ports 80/443 joignables,
Caddy ne peut pas obtenir de certificat et le site reste injoignable en HTTPS.
Un nom existant déjà utilisé ailleurs ne peut pas être réutilisé. Testez d'abord
avec un nom de test si possible.

## Côté applications

Le cookie de session doit sortir en `Secure` quand la requête arrive par
HTTPS, et rester sans `Secure` en HTTP simple. Un seul réglage décide :

- `TRUSTED_PROXIES` liste les réseaux (CIDR) des proxies, par défaut
  `10.83.0.0/16` dans Compose et dans les images. Les en-têtes
  `X-Forwarded-Proto`, `X-Forwarded-Host` et `X-Forwarded-For` ne sont lus que
  si le pair TCP appartient à ces réseaux : un client direct ne peut ni
  inventer son adresse ni forcer HTTPS. Une valeur vide ou absente reprend le
  défaut ; pour couper la confiance, mettez une valeur qui n'est pas un réseau,
  par exemple `TRUSTED_PROXIES=none`.

Le cookie passe en `Secure` sans `COOKIE_SECURE` : le critère est un pair TCP
dans `TRUSTED_PROXIES` **et** un `X-Forwarded-Proto: https` (ou une requête
TLS directe). `COOKIE_SECURE=1` reste accepté pour forcer le drapeau, mais il
n'est plus nécessaire derrière Caddy. En HTTP simple, le cookie reste
utilisable, sans `Secure`.

La plage `/16` couvre **nos** sous-réseaux Docker, et rien d'autre :
`10.83.0.0/24` quand les cinq applications partagent le projet stable, et
`10.83.1.0/24` à `10.83.5.0/24` quand chaque application a son propre projet
(bêta). Elle n'ouvre pas la confiance aux réseaux locaux du lycée (192.168.x,
172.16.x) ni à Internet.

### Adressage réseau fixe : le cookie `Secure` sur les cinq applications

Sans sous-réseau imposé, Docker choisit la plage à la création du réseau. Au
second test réel, FabHome était dans `172.16.0.0/12` (donc `Secure`), mais les
quatre autres applications avaient reçu `192.168.16.0/20`, `192.168.32.0/20`,
`192.168.48.0/20` et `192.168.64.0/20` : leur cookie restait sans `Secure`.

Le fichier Compose racine fixe donc le réseau lui-même :

```yaml
networks:
  default:
    name: fabsuite
    ipam:
      config:
        - subnet: ${FABSUITE_SUBNET:-10.83.0.0/24}
```

Le pair vu par une application derrière Caddy est soit la passerelle du
réseau, soit l'adresse de Caddy sur ce même réseau : les deux sont dans la
plage. En stable, c'est `10.83.0.1` ou `10.83.0.x`. En bêta, chaque
application a son projet Docker : FabHome voit `10.83.1.1`, Fabtrack
`10.83.2.1`, PretGo `10.83.3.1`, FabBoard `10.83.4.1`, FabInventory
`10.83.5.1`. Un seul `/24` ne couvrait pas ces cinq passerelles : le cookie
restait sans `Secure` sur la bêta. Le défaut est donc `10.83.0.0/16`, qui
couvre le stable **et** la bêta. La confiance reste étroite : jamais
`0.0.0.0/0`, jamais un réseau du lycée.

`FABSUITE_SUBNET` reste le sous-réseau du réseau stable et garde son défaut
`10.83.0.0/24`. `TRUSTED_PROXIES` n'a plus à lui être égal : il doit couvrir
ce sous-réseau **et** `10.83.1.0/24` à `10.83.5.0/24`. Ne changez le
sous-réseau que si `10.83.0.0/24` est déjà pris, et gardez la plage de
confiance sur `10.83.0.0/16` :

```bash
FABSUITE_SUBNET=10.84.0.0/24
TRUSTED_PROXIES=10.83.0.0/16,10.84.0.0/24
```

Au premier démarrage après cette mise à jour, Compose crée le réseau `fabsuite`
avec le sous-réseau fixe. L'ancien réseau `<dossier>_default`, créé au hasard,
reste inutilisé : `docker compose down` ne le supprime pas. Vous pouvez
l'enlever avec `docker network rm <dossier>_default` (facultatif). Les données
ne sont pas touchées.

Vérifier avant de démarrer qu'aucun réseau ne porte déjà ce nom et que la
plage est libre :

```bash
docker network ls --filter name=fabsuite
ip -4 route show | grep 10.83.0.0/24
```

Si le réseau `fabsuite` existe avec une autre plage, supprimez-le quand aucun
conteneur ne l'utilise (`docker network rm fabsuite`). Si la plage est déjà
utilisée par le réseau local, choisissez-en une autre (`10.84.0.0/24`, par
exemple) et reportez-la dans `TRUSTED_PROXIES`.

### Une ancienne valeur de `TRUSTED_PROXIES` sur le serveur

Un `.env` déjà écrit garde sa valeur : changer le défaut de Compose ne
corrige pas une installation existante. Trois cas sont reconnus comme
« anciens » et migrés vers `10.83.0.0/16` :
`172.16.0.0/12`, `192.168.0.0/16`, et nos propres `10.83.0.0/24` à
`10.83.5.0/24`. Sur `servlefchr`, la bêta gardait `10.83.0.0/24` : elle ne
couvre pas `10.83.1.1` à `10.83.5.1`, donc le cookie restait sans `Secure`.

- **Stable** : `./fabsuite-ubuntu.sh repair-env` remplace l'ancienne valeur,
  avec la ligne `MIGRATION TRUSTED_PROXIES`, puis redémarre les conteneurs qui
  tournent (`docker compose up -d`, sans reconstruction) pour appliquer le
  réglage. `update` exécute cette migration lui-même avant de redémarrer.
- **Bêta existante** : `./fabsuite_beta.sh repair-env`, depuis le dossier bêta.
  Aucun helper stable n'est nécessaire. La commande redémarre aussi les
  conteneurs bêta en marche. Si Docker n'est pas disponible, elle le dit et
  `fabsuite_beta.sh install` appliquera la valeur. `install` exécute la
  migration dans tous les cas.
- Les lignes avec espaces autour du `=` (`TRUSTED_PROXIES = …`) et les
  commentaires de fin de ligne sont lus et réécrits correctement.
- Une valeur volontairement choisie qui ne ressemble pas aux nôtres n'est
  **jamais** écrasée : le script affiche un avertissement avec la correction à
  faire. Le centre de contrôle la signale en « Attention », sans bouton de
  réparation ; une valeur trop étroite est « Bloqué » avec le bouton
  « Réparer l'environnement ».
- Le panneau n'écrit plus de ligne `TRUSTED_PROXIES` : le défaut de Compose
  s'applique, et il reste juste tant que `FABSUITE_SUBNET` n'est pas changé.

Chaque fichier Compose d'application lancée seule fixe aussi son sous-réseau
(`10.83.1.0/24` FabHome, `10.83.2.0/24` Fabtrack, `10.83.3.0/24` PretGo,
`10.83.4.0/24` FabBoard, `10.83.5.0/24` FabInventory) et le même défaut de
`TRUSTED_PROXIES` (`10.83.0.0/16`). Deux applications lancées seules côte à
côte ne se gênent donc pas, et la bêta garde le cookie `Secure`.

### Vérifier le cookie depuis la ligne de commande

Sur l'URL HTTPS réellement utilisée, avec une page qui ouvre une session
(`/admin/login` par exemple) :

```bash
python3 scripts/verifier_cookie_secure.py \
  --url https://serveur:3443/admin/login --insecure
```

Répétez `--url` pour chaque application. Le script affiche chaque cookie
`Set-Cookie` et s'il porte `Secure`. Codes de sortie : `0` un cookie de session
a été vu et tous sont `Secure` ; `1` un cookie de session n'a pas `Secure` ;
`3` aucun cookie de session visible (page sans session, à vérifier à la main) ;
`2` erreur réseau. `--insecure` accepte le certificat interne de Caddy.

La bêta publie ses cinq applications en HTTP direct sur les ports 3101 à 5690 :
sans TLS, aucun cookie n'y porte `Secure`, et c'est normal. Ce contrôle ne
décrit donc la bêta que si elle est placée derrière le Caddy TLS (le même
`Caddyfile.securise` avec `CADDY_APP_HOST` et les ports bêta), pas sur ses
ports HTTP directs.

Deux mécanismes se sont chevauchés, ils sont maintenant séparés :

- **waitress 3** efface par défaut tous les en-têtes `X-Forwarded-*`, même
  quand ils viennent du proxy : c'est la cause du cookie sans `Secure`. Les
  cinq images démarrent waitress avec `--no-clear-untrusted-proxy-headers`,
  qui conserve les en-têtes sans les croire.
- **l'application** décide ensuite, avec le filtre CIDR de `TRUSTED_PROXIES`.
  L'option waitress `--trusted-proxy` n'est volontairement pas utilisée : elle
  n'accepte qu'une IP exacte ou le joker `*`. Une valeur CIDR y est ignorée
  silencieusement (vérifié avec waitress 3.0.2), et `*` ferait confiance à
  n'importe quel client, qui pourrait alors falsifier son IP pour contourner
  la limitation des tentatives de connexion.

Conséquence : derrière Caddy, le cookie devient `Secure` à chaque requête ; en
HTTP direct, rien ne change. Les adresses entre applications restent en HTTP
interne : le chiffrement protège le navigateur, pas les échanges entre
conteneurs.

## Docker installé par snap (défaut Ubuntu)

Le profil AppArmor du snap refuse l'option `no-new-privileges` : les conteneurs
bouclent sur `exec /entrypoint.sh: operation not permitted`
(snapd LP#1908448).

`fabsuite-ubuntu.sh` exécute `scripts/docker_snap_check.sh` à chaque chargement
de son environnement. `fabsuite_beta.sh` fait de même dans `repair-env` et dans
`install`, avec le même détecteur et la même clé. Si Docker vient du snap, les
deux écrivent `FABSUITE_NO_NEW_PRIVILEGES=false` dans leur fichier
d'environnement (`fabsuite-ubuntu.env` pour le stable, `~/fablab-suite-beta/.env`
pour la bêta) et affichent une phrase claire. Sur Docker installé par apt, aucun
des deux ne touche la valeur : le défaut `true` du Compose s'applique et le
durcissement reste complet.

Un serveur Ubuntu peut aussi faire tourner le démon apt **et** celui du snap.
Les deux veulent `/var/run/docker.sock`. Le 11 décembre 2026, le socket d'apt a
pris ce chemin : la suite, servie par le démon du snap, est devenue invisible.
Les deux scripts choisissent donc le démon qui fait déjà tourner la suite avec
`scripts/docker_suite_host.sh` (`FABSUITE_DOCKER_HOST` force un choix). Sur
`servlefchr`, le démon du snap écoute sur
`unix:///run/snap.docker/docker.sock` ; apt garde `/var/run/docker.sock` pour
Nginx Proxy Manager et frigoscan.

**Recommandation** : installer Docker depuis le dépôt apt officiel, comme le fait
`./fabsuite-ubuntu.sh prepare-host`, plutôt que depuis le snap. Le snap impose des
contraintes AppArmor que le Compose ne peut pas contourner proprement.

Vérifier l'origine de Docker :

```bash
command -v docker        # /snap/bin/docker → snap ; /usr/bin/docker → apt
sh scripts/docker_snap_check.sh
```

## Ce qui a été vérifié

- Les deux Caddyfiles passent `caddy fmt --diff` (aucune différence) et
  `caddy validate` (Caddy 2.11.9). HTTP/3 est coupé (`protocols h1 h2`) :
  l'avertissement de tampon QUIC au démarrage disparaît, HTTP/1.1 et HTTP/2
  restent disponibles.
- Niveau 2 avec une adresse en IP (`127.0.0.1`, client sans SNI) : certificat
  avec `IP Address:` dans le SAN, réponse 200 avec `curl -k` et avec le
  `default_sni` ajouté ; même résultat avec deux certificats sur le même port.
- Cookie `Secure` avec waitress 3.0.2 et `--no-clear-untrusted-proxy-headers`
  quand `TRUSTED_PROXIES` couvre le pair, absence de `Secure` en HTTP simple,
  y compris à travers Caddy sur `https://127.0.0.1:3443`.
- Les **cinq** applications servies par le vrai binaire Caddy sur `127.0.0.1`
  (ports HTTPS 4443 à 4447) : chaque page `/admin/login` renvoie
  `fabsuite_<app>_session=…; Secure; HttpOnly; Path=/; SameSite=Lax`.
  En HTTP direct, le même cookie reste sans `Secure`. Le journal de Caddy
  contient zéro avertissement QUIC.
- `scripts/tls_ports_check.py` : un port occupé est signalé (code de sortie 1),
  un port libre passe (code 0), un port non vérifiable donne le code 3 et
  n'est jamais annoncé libre. Les ports liés vus dans `/proc/net/tcp` sont
  détectés même quand un bind non privilégié ne peut pas les tester.
- Un CIDR passé à `--trusted-proxy` de waitress est ignoré : mesuré, en-têtes
  effacés. C'est pourquoi le filtre est dans l'application.
- En-têtes de proxy, cookie `Secure` et non-régression HTTP : tests unitaires
  des applications et du socle partagé.

## Ce qui n'a pas été vérifié

- Le démarrage réel des conteneurs (`docker compose --profile tls up -d caddy`)
  et le message Docker d'un port déjà pris : aucun binaire `docker` dans
  l'environnement de développement de la suite.
- L'erreur exacte `alert internal error` observée en production : non
  reproduite ici. `default_sni` est le réglage prévu par Caddy pour un client
  sans SNI, et il est validé.
- Un nom mDNS (`servlefchr.local`) de bout en bout : demande un poste et un
  serveur sur le même réseau local.
- Le niveau 3 avec un vrai nom de domaine et un vrai certificat public : il faut
  un DNS public et les ports 80/443 joignables depuis Internet.
- L'import du certificat local sur Windows, macOS, Firefox, Android et iOS.
- La règle sudoers `ss`/`lsof` : elle est décrite, pas installée ici.
- Le cookie `Secure` des cinq applications avec le réseau Docker `10.83.0.0/24`
  (stable) et `10.83.1.0/24` à `10.83.5.0/24` (bêta) : la preuve passe par le
  vrai Caddy sur `127.0.0.1` avec `TRUSTED_PROXIES=127.0.0.1/32`. Le mécanisme
  est le même, mais les passerelles Docker `10.83.x.1` ne sont pas observées ici.
- `scripts/verifier_cookie_secure.py` : lecture des en-têtes testée sur un faux
  serveur local, pas encore lancée contre une vraie bêta sur `servlefchr`.
- La migration `repair-env` n'est pas exécutée sur un vrai serveur : le code
  est présent et testé comme texte, pas avec un vrai `fabsuite-ubuntu.env`.
