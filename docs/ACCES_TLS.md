# Accès sécurisé (TLS) — trois niveaux

La suite fonctionne sans nom de domaine : c'est le niveau par défaut. Le
chiffrement est optionnel, activé par un profil Compose dédié. Chaque
application garde sa propre adresse et reste à la racine de cette adresse :
aucun chemin n'est réécrit.

| Niveau | Nom | Ce que voit le navigateur | Configuration |
|---|---|---|---|
| 1 | Simple | `http://adresse:port` | Aucune (état par défaut) |
| 2 | Chiffré sans domaine | `https://adresse:3443` … `3447`, avertissement à accepter une fois par poste | `TLS_HOST` |
| 3 | Domaine + certificat public | `https://fabhome.exemple.org` … | `TLS_DOMAIN`, `TLS_EMAIL`, DNS, ports 80/443 |

Le panneau **Accès sécurisé** de FabHome (mode édition du lanceur, ou
`/acces-securise` connecté en administrateur) enregistre le niveau choisi et
affiche les commandes exactes. FabHome ne redémarre pas les conteneurs.

## Niveau 1 — Simple (par défaut)

Rien à faire. `docker compose up -d` démarre les cinq applications en HTTP sur
les ports publiés (3001, 5555, 5000, 5580, 5590). Le service Caddy est dans le
profil `tls` : il n'est jamais démarré par cette commande.

Retour au niveau 1 depuis un autre niveau :

```bash
docker compose --profile tls down caddy
```

## Niveau 2 — Chiffré sans domaine

Caddy crée une autorité de certification locale au premier démarrage et signe
un certificat pour l'adresse indiquée. Le trafic est chiffré.

1. Renseignez l'adresse du serveur dans le panneau, ou dans le fichier `.env` :

```bash
TLS_HOST=192.168.1.20
TRUSTED_PROXIES=172.16.0.0/12
```

`TLS_HOST` est l'adresse ou l'IP par laquelle les postes ouvrent FabHome, sans
`http://` et sans port. Le certificat porte ce nom : si vous ouvrez le site par
un autre nom, l'avertissement revient.

2. Démarrez le proxy :

```bash
docker compose --profile tls up -d caddy
```

3. Adresses obtenues :

| Application | Adresse HTTPS |
|---|---|
| FabHome | `https://192.168.1.20:3443` |
| Fabtrack | `https://192.168.1.20:3444` |
| PretGo | `https://192.168.1.20:3445` |
| FabBoard | `https://192.168.1.20:3446` |
| FabInventory | `https://192.168.1.20:3447` |

Les ports HTTP d'origine restent ouverts : le niveau 2 ajoute le chiffrement, il
ne ferme rien.

4. Accepter le certificat local, une fois par poste :

```bash
docker compose --profile tls cp caddy:/data/caddy/pki/authorities/local/root.crt fabsuite-ca.crt
```

- **Windows** : double-clic sur `fabsuite-ca.crt`, « Installer le certificat »,
  « Ordinateur local », « Placer tous les certificats dans le magasin suivant »,
  « Autorités de certification racines de confiance ».
- **macOS** : double-clic, trousseau « Système », puis « Toujours approuver ».
- **Firefox** : Paramètres → Vie privée et sécurité → Certificats →
  Afficher les certificats → Autorités → Importer.
- **Android / iOS** : installer le fichier comme certificat d'autorité.

Sans installation, acceptez l'avertissement du navigateur (« Avancé »,
« Continuer ») une fois par poste et par adresse.

5. Vérifier :

```bash
curl -k https://192.168.1.20:3443/api/fabsuite/health
```

Limites honnêtes : le certificat local n'est pas reconnu par défaut, il porte
sur une adresse et pas sur un nom de domaine, et il faut le réinstaller si le
volume `caddy_data` est supprimé.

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
TLS_CADDYFILE=Caddyfile.acme
TRUSTED_PROXIES=172.16.0.0/12
```

4. Démarrez ou rechargez le proxy :

```bash
docker compose --profile tls up -d caddy
```

5. Adresses obtenues : `https://fabhome.exemple.org`, `https://fabtrack.exemple.org`,
   `https://pretgo.exemple.org`, `https://fabboard.exemple.org`,
   `https://fabinventory.exemple.org`.

Limites honnêtes : sans les cinq noms DNS et sans les ports 80/443 ouverts,
Caddy ne peut pas obtenir de certificat et le site reste injoignable en HTTPS.
Un nom existant déjà utilisé ailleurs ne peut pas être réutilisé. Testez d'abord
avec un nom de test si possible.

## Côté applications

- `TRUSTED_PROXIES` liste les réseaux du proxy (par défaut Docker :
  `172.16.0.0/12`). Les en-têtes `X-Forwarded-Proto`, `X-Forwarded-Host` et
  `X-Forwarded-For` ne sont lus que si le pair TCP appartient à ces réseaux :
  un client direct ne peut pas inventer son adresse ni forcer HTTPS.
- Derrière le proxy, le cookie de session devient `Secure` automatiquement
  (la décision est prise à chaque requête). En HTTP simple, rien ne change.
- Les adresses entre applications restent en HTTP interne : le chiffrement
  protège le navigateur, pas les échanges entre conteneurs.

## Docker installé par snap (défaut Ubuntu)

Le profil AppArmor du snap refuse l'option `no-new-privileges` : les conteneurs
bouclent sur `exec /entrypoint.sh: operation not permitted`
(snapd LP#1908448).

`fabsuite-ubuntu.sh` exécute `scripts/docker_snap_check.sh` à chaque chargement
de son environnement. Si Docker vient du snap, il écrit
`FABSUITE_NO_NEW_PRIVILEGES=false` dans `fabsuite-ubuntu.env` et affiche une
phrase claire. Sur Docker installé par apt, la valeur reste `true` : le
durcissement ne change pas.

**Recommandation** : installer Docker depuis le dépôt apt officiel, comme le fait
`./fabsuite-ubuntu.sh prepare-host`, plutôt que depuis le snap. Le snap impose des
contraintes AppArmor que le Compose ne peut pas contourner proprement.

Vérifier l'origine de Docker :

```bash
command -v docker        # /snap/bin/docker → snap ; /usr/bin/docker → apt
sh scripts/docker_snap_check.sh
```

## Ce qui a été vérifié

- Les deux Caddyfiles passent `caddy validate` (Caddy 2.11.9).
- Le niveau 2 a été servi localement par Caddy avec `tls internal` : page FabHome
  en HTTPS, certificat signé par l'autorité locale.
- En-têtes de proxy, cookie `Secure` et non-régression HTTP : tests unitaires des
  applications et du socle partagé.

## Ce qui n'a pas été vérifié

- Le niveau 3 avec un vrai nom de domaine et un vrai certificat public : il faut
  un DNS public et les ports 80/443 joignables depuis Internet.
- L'import du certificat local sur Windows, macOS, Firefox, Android et iOS.
- Le démarrage des conteneurs Caddy via Docker dans l'environnement de
  développement de la suite (Docker n'y est pas disponible) ; le binaire Caddy a
  été utilisé directement pour la vérification du niveau 2.
