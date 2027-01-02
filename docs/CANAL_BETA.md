# Canal beta FabLab Suite

## Bascule stable ↔ bêta (interface v2.68)

Le mode simple choisit d'abord la version (STABLE ou BÊTA) : les réglages
(domaine, exposition, connexion) vont dans son propre environnement, jamais
celui de l'autre. Le domaine bêta proposé est `beta.mawheart.fr` (cinq noms
`*.beta.mawheart.fr`), DNS `*.beta.mawheart.fr` et routes NPM restant manuels.

La bascule `simple_switch` / `fabsuite_bascule.py` est non destructive : une
seule version tourne (5 conteneurs + Caddy éventuel), l'autre est arrêtée et
conservée. Elle sauvegarde les deux versions, arrête la source et la cible,
copie les bases par sauvegarde SQLite et les uploads/icônes dans le sens
source → cible (stable → bêta ou bêta → stable), réécrit les URL FabHome vers
les ports cibles, démarre la cible et contrôle les cinq apps, l'intégrité, les
compteurs de tables et le marqueur `~/fabsuite-active-channel`. Un numéro de
schéma plus récent n'est pas un refus : si la source est plus récente que le
code cible, la structure copiée est comparée à celle que la cible savait lire
et écrire ; une colonne ou une table en plus est ignorée. Seule une vraie
incompatibilité (colonne renommée/supprimée, type changé, champ obligatoire
ajouté sans défaut, table découpée) ou un échec de contrôle déclenche le
rollback : arrêt cible, restauration de ses données d'avant, puis remise des
deux canaux dans leur état d'avant la bascule (source relancée si elle
tournait, cible relancée ou laissée arrêtée comme avant), avec un message qui
nomme l'app et la raison. Keycloak reste partagé
(`~/fablab-suite/keycloak`, realm `fabsuite`).

Pour un premier essai en local (sans DNS ni NPM), choisir une exposition
locale (« Local (ce serveur seulement) » ou « Réseau, sans chiffrement ») et
le compte admin local ou le SSO : aucun domaine n'est demandé ni conservé
pour cette version. Le champ domaine et l'aperçu `beta.mawheart.fr` /
`*.beta.mawheart.fr` restent disponibles quand « Nom de domaine » est choisi.

Installer une version beta **a cote** du stable, sans jamais toucher au stable.
Le canal se pilote depuis le GUI (`fabsuite_ssh_gui.py`), vue **Canal beta**
du menu lateral.

## Quel dossier, quelle commande

| | Stable | Beta |
|---|---|---|
| Dossier | `$HOME/fablab-suite` | `$HOME/fablab-suite-beta` |
| Environnement | `$HOME/fabsuite-installer/fabsuite-ubuntu.env` | `$HOME/fablab-suite-beta/.env` |
| Installation | `./fabsuite-ubuntu.sh install` (dossier stable) | `./fabsuite_beta.sh install` (dossier beta) |
| Mise a jour | `./fabsuite-ubuntu.sh update` (dossier stable) | `./fabsuite_beta.sh prepare` puis `install` |
| Sauvegarde | `./fabsuite-ubuntu.sh backup` | `./fabsuite_beta.sh backup` |
| Reparation de l'environnement | `./fabsuite-ubuntu.sh repair-env` | `./fabsuite_beta.sh repair-env` |

Les deux canaux cohabitent sur la meme machine. `fabsuite-ubuntu.sh` refuse
tout environnement beta (`FABSUITE_CHANNEL=beta`, dossier de sauvegarde
`-beta`, projet Compose beta) : ses conteneurs portent les noms stables
`fabhome`, `fabtrack`… et un `update` lance dedans les recreerait avec les
ports de la beta. `fabsuite_beta.sh` refuse un dossier ou un environnement
stable. Aucune action Docker n'est lancee avant ce refus.

## Ce que fait chaque bouton

| Bouton | Effet |
|---|---|
| **Installer la beta** | Clone (ou met a jour) le code de `beta` dans `$HOME/fablab-suite-beta`, copie les bases du stable, construit et demarre les cinq applications sur les ports du stable + 100. |
| **Revenir au stable** | Arrete les conteneurs beta (`docker compose down`), garde leurs donnees, puis relance le stable avec son helper. |

Le GUI affiche une confirmation avant chaque action. Chaque refus donne une
**cause** et une **action** faisable depuis la fenetre (pas de ligne de shell).

## Flux de branches et source du code : `beta`

`main` est la version stable. `beta` est l'integration : une PR de travail
vise `beta`, la beta installe `beta`, Steven valide, puis une PR `beta ->
main` livre le stable. Les tags et releases restent sur `main`.

```
chantier -> PR vers beta -> beta installe beta -> validation -> PR beta -> main
```

**Regle de depart** : avant un chantier, remettre `beta` sur le `main` a jour
(avance rapide). On part ainsi d'une integration propre, sans restes du
chantier precedent.

Pour ouvrir le GUI directement sur le canal bêta depuis Windows, prendre le
script dans `beta` et ajouter `-Branch beta` :

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create((Invoke-RestMethod 'https://raw.githubusercontent.com/fablabloritz-coder/Fablab-Suite/beta/run_fabsuite_ssh.ps1'))) -Branch beta"
```

La commande stable reste celle de `main`, sans `-Branch` : elle n'est pas
modifiée par un essai bêta.

La beta installe la branche `beta`. `fabsuite_beta.sh prepare` fait
`git fetch origin beta`, puis place le dossier beta sur ce commit :
`merge --ff-only` quand le dossier est deja sur `beta`, sinon
`checkout -B beta FETCH_HEAD`. Le journal donne la source et le SHA de
depart, par exemple : `code: beta sur beta, commit 746964e`.

## Garde-fou beta / main

Avant toute modification, `prepare` et `install` comparent `beta` et `main`
sur le depot :

| Etat | Effet |
|---|---|
| `beta` egale `main`, ou `beta` en avance (commits d'integration) | installation autorisee |
| `beta` en avance et arbre identique a celui de `main` (squash-merges sur `main`) | installation autorisee : beta contient deja tout `main` |
| `beta` en avance et contenu de chaque commit de `main` absent d'elle deja present (squash-merges a un seul parent compris) | installation autorisee : rien de `main` ne manque |
| `beta` en avance dont les commits de `main` absents sont des fusions deja presentes dans `beta` | installation autorisee |
| `beta` en retard sur `main` | refus, rien n'est copie, construit ni demarre |
| `beta` divergente (commits des deux cotes) | refus, rien n'est installe |
| `beta` absente | refus, creation de la branche demandee |
| depot injoignable | refus, verification de la connexion demandee |

Un fichier modifie, ajoute ou supprime differemment dans `beta` reste un
cas divergent : rien n'est ecrase. Le journal dit pourquoi un cas est
accepte (arbre identique, contenu deja present ou fusions deja presentes).

Le GUI affiche la cause en francais et l'action : mettre `beta` a jour sur
GitHub (ouvrir une PR de `main` vers `beta` et la fusionner), puis relancer
« Installer la
beta ». Il ne montre pas de ligne de shell. Le controle est refait par le
script, donc une ancienne copie du GUI ne peut pas contourner le refus.

`prepare` accepte encore l'argument `main` pour une ancienne copie du GUI :
il designe la meme source (`beta`). Toute autre valeur est refusee avant tout
appel git. `GIT_BRANCH=beta` figure dans le `.env` beta ; le canal reste
beta : conteneurs `-beta`, ports +100, bandeau « version beta », donnees
separees.

## Proteger `beta` comme `main`

`main` exige trois controles : `unittest (racine)`, `unittest FabInventory`,
`Cinq scénarios Playwright`. Le jeton disponible pour cette mission ne modifie
pas la protection des branches. A lancer une fois avec un compte administrateur
(`gh` authentifie) :

```bash
gh api --method PUT repos/fablabloritz-coder/Fablab-Suite/branches/beta/protection --input - <<'JSON'
{
  "required_status_checks": {
    "strict": true,
    "checks": [
      {"context": "unittest (racine)"},
      {"context": "unittest FabInventory"},
      {"context": "Cinq scénarios Playwright"}
    ]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null
}
JSON
```

Verifier ensuite : `gh api repos/fablabloritz-coder/Fablab-Suite/branches/beta`
→ `"protected": true` et les trois contextes.

Pour mettre `beta` a jour sans le GUI, depuis un clone du depot :

```bash
git fetch origin
git checkout beta
git merge --ff-only origin/main
git push origin beta
```

## Dossier, ports et conteneurs

| Element | Stable | Beta |
|---|---|---|
| Dossier | `~/fablab-suite` | `~/fablab-suite-beta` |
| FabHome | 3001 | 3101 |
| Fabtrack | 5555 | 5655 |
| PretGo | 5000 | 5100 |
| FabBoard | 5580 | 5680 |
| FabInventory | 5590 | 5690 |

Les ports beta sont lus dans l'environnement stable et augmentes de 100 : un
stable personnalise reste coherent. Les conteneurs beta s'appellent
`fabhome-beta`, `fabtrack-beta`, etc. Les projets compose sont
`fabsuite-beta-<app>` : aucun conflit avec les projets du stable.

## Sous-réseaux Docker : une plage par canal

Les deux canaux partagent le meme moteur Docker. Chacun a donc sa propre
plage de sous-réseaux, fixe et ecrite dans les fichiers Compose : le stable
garde `10.83.1.0/24` a `10.83.5.0/24`, la beta prend `10.83.21.0/24` a
`10.83.25.0/24` dans `docker-compose.beta.yml`.

| Application | Stable | Beta |
|---|---|---|
| FabHome | `10.83.1.0/24` | `10.83.21.0/24` |
| Fabtrack | `10.83.2.0/24` | `10.83.22.0/24` |
| PretGo | `10.83.3.0/24` | `10.83.23.0/24` |
| FabBoard | `10.83.4.0/24` | `10.83.24.0/24` |
| FabInventory | `10.83.5.0/24` | `10.83.25.0/24` |

Avant ce correctif, la beta reprenait les cinq plages du stable. Docker
refusait alors le second canal : `Pool overlaps with other one on this
address space`, et les conteneurs stables supprimes ne redemarraient plus.
Les deux plages restent dans `10.83.0.0/16`, donc `TRUSTED_PROXIES` continue
de couvrir les passerelles des deux canaux.

Une beta installee avant ce correctif doit etre recreee une fois pour
prendre sa nouvelle plage : `./fabsuite_beta.sh stop` puis
`./fabsuite_beta.sh install`. Ses donnees sont conservees ; le stable n'est
pas touche.

## Un dossier beta existant est reconnu

Un dossier `~/fablab-suite-beta` n'est plus traite comme un occupant des
qu'il contient une beta FabLab Suite. `fabsuite_beta.sh preflight` classe le
dossier et le GUI agit selon le cas :

| Dossier trouve | Cause | Action du bouton |
|---|---|---|
| absent | aucune beta installee | clone et installe |
| beta FabLab Suite sur `beta` ou `main` | beta legitime | met a jour si besoin ; si le commit est deja le bon, affiche « Bêta deja a jour » et ne touche a rien |
| beta FabLab Suite sur une autre branche | ancienne branche de travail | met a jour vers la branche attendue, sans supprimer le dossier |
| installation du canal stable | vrai conflit de canal | refuse et propose un autre dossier ; ne demande pas de renommer |
| dossier sans depot git ni `docker-compose.yml` | pas une installation FabLab Suite | refuse et propose un autre dossier |

Le GUI affiche ce qu'il a trouve : dossier, branche et commit. Il ne demande
plus de renommer un dossier identifie comme une beta de la suite. La mise a
jour ne touche ni aux donnees ni aux volumes ; seuls les fichiers de code du
dossier beta changent, et les conteneurs beta sont recrees si necessaire.

## Sous-reseaux : le script tranche

`fabsuite_beta.sh` fixe lui-meme le sous-reseau de l'application avant chaque
`docker compose` (10.83.21.0/24 pour FabHome, puis 22 a 25). Il passe un
fragment de compose ecrit hors du depot beta, apres les fichiers du dossier.
Une branche beta ancienne, dont la surcouche n'a pas de section `networks`,
ne peut donc plus reprendre 10.83.1.0/24, la plage du stable.

Sans ce fragment, compose repond « invalid pool request: Pool overlaps with
other one on this address space » et FabHome ne demarre pas (incident du
11/12/2026). Le dossier beta n'est pas modifie : aucune mise a jour n'est
bloquee par ce fichier.

## Fichier d'environnement du stable

Le fichier `fabsuite-ubuntu.env` du stable n'est pas exige dans le dossier de
code stable : sur `servlefchr` le code est dans `~/fablab-suite` et les
reglages dans `~/fabsuite-installer`. Le script cherche, dans cet ordre :

1. `$FABSUITE_STABLE_ENV` si la variable est definie ;
2. `$FABSUITE_STABLE_DIR/fabsuite-ubuntu.env` ;
3. `~/fabsuite-installer/fabsuite-ubuntu.env` ;
4. `~/fablab-suite/fabsuite-ubuntu.env` (ancien emplacement, derniere chance) ;
5. `~/fabsuite-ubuntu.env`.

Le premier fichier existant est retenu et `beta_stable_env` affiche son
chemin ; le fichier de l'installateur passe avant une ancienne copie du depot.
Si aucun candidat existe, la ligne montre le chemin par defaut
(`~/fabsuite-installer/fabsuite-ubuntu.env`). Le preflight donne aussi
`beta_stable_code` (dossier de code avec `docker-compose.yml`) et
`beta_stable_env_fichier` : le GUI peut donc nommer ce qui manque. Le dossier
de code stable vient d'`INSTALL_DIR` quand ce dossier contient bien
`docker-compose.yml`, sinon du dossier fourni ou du defaut. Les donnees stables
restent resolues dans `$STABLE_DIR/<app>` : une copie ne depend jamais de
l'emplacement du fichier de reglages.

## Donnees

La beta a sa propre copie : au premier `install`, `fabsuite_beta.sh` copie les
donnees du stable (bases SQLite via `.backup`, fichiers d'uploads) vers le
dossier beta. Une base deja presente dans la beta n'est **jamais** ecrasee :
« donnees : conservees ». Le script refuse un chemin de destination identique
au chemin stable.

- **Secret propre** : la beta recoit un `FLASK_SECRET_KEY` neuf. Un cookie du
  stable n'est donc jamais lisible dans la beta, meme sur le meme hote.
- **Tuiles FabHome** : les URLs de `suite_apps` sont reecrites vers les ports
  beta ; une tuile de la beta n'ouvre pas le stable.
- **Bases WAL** : la copie utilise `.backup` (CLI `sqlite3` ou module Python) et
  ne copie jamais un `-wal` / `-shm` seul a cote d'une base sauvegardee.
- **Sauvegardes** : `FABSUITE_BACKUP_DIR` et `FABSUITE_RESTORE_DIR` pointent
  vers `~/backup-fabsuite-beta` et `~/restore-fabsuite-beta`.
  `fabsuite_beta.sh` crée le dossier de sauvegarde à l'installation et refuse
  clairement l'installation s'il ne peut pas le créer.
- **Migration `TRUSTED_PROXIES`** : `./fabsuite_beta.sh repair-env` remplace
  une ancienne valeur (`10.83.0.0/24` à `10.83.5.0/24`, `172.16.0.0/12`,
  `192.168.0.0/16`) par `10.83.0.0/16`, avec la ligne
  `MIGRATION TRUSTED_PROXIES`. `install` l'exécute aussi. Une valeur choisie
  par l'administrateur est seulement signalée, jamais écrasée.
- **Pas de timer beta** : la bêta n'installe aucune sauvegarde automatique.
  Un snapshot se lance à la main, depuis le dossier bêta :
  `./fabsuite_beta.sh backup`. Le helper stable refuse l'environnement beta,
  donc cette action vit dans `fabsuite_beta.sh` (même module `suite_backup.py`,
  conteneurs `-beta`). Cette commande n'est pas testée ici (pas de Docker) ;
  vérifier le rapport avant de compter sur ces snapshots.
- Le SSO (OIDC) n'est pas repris : ses URLs de retour renverraient sur le
  stable.

## Bandeau beta

Les cinq applications beta affichent un bandeau **« version beta »** en haut de
page. Il est pilote par `FABSUITE_CHANNEL=beta`, present dans l'environnement
beta uniquement. Le bandeau vient du code de `beta`, comme le reste de la
beta : le stable ne l'affiche pas, parce que son environnement n'a pas cette
variable.

## Refus et actions

| Situation | Cause affichee | Action proposee |
|---|---|---|
| Pas de reseau, ou `beta` absente | le serveur ne joint pas le depot, ou la branche `beta` n'existe pas | verifier Internet ou creer `beta` depuis `main`, puis relancer |
| `beta` en retard sur `main` | il manque N commits de `main` dans `beta` | mettre `beta` a jour sur GitHub, puis relancer |
| `beta` divergente | commits des deux cotes | fusionner `main` dans `beta` sur GitHub, puis relancer |
| Dossier du stable dans le dossier beta | c'est une installation du canal stable | choisir un autre dossier ; ne pas renommer |
| Dossier non reconnu | pas de depot git ni de `docker-compose.yml` | choisir un autre dossier |
| Ports occupes par un autre service | ports 3101… pris par une application hors suite | liberer les ports, puis relancer |
| Docker absent | `docker compose` ne repond pas | « Preparer hote » |
| Service qui ne demarre pas | nom de l'application et etape | lire les lignes `[beta]` du journal, puis « Revenir au stable » |
| Code beta absent | clone non fait ou interrompu | relancer « Installer la beta » |
| Environnement stable illisible | `fabsuite-ubuntu.env` introuvable dans les cinq emplacements cherches | « Repair env » |

## Deux demons Docker (snap et apt)

Ubuntu peut faire tourner deux demons Docker a la fois : celui du snap et celui
des paquets apt. Les deux veulent `/var/run/docker.sock`. Le 11 decembre 2026,
`docker.socket` d'apt a pris ce chemin ; la suite, servie par le demon du snap,
est devenue invisible. Le controle des ports prenait alors les conteneurs beta
pour un occupant inconnu et refusait l'installation.

Avant tout controle et avant tout demarrage, les deux scripts appellent
`scripts/docker_suite_host.sh`. Il essaie, dans l'ordre :

1. `FABSUITE_DOCKER_HOST`, s'il est defini ;
2. `DOCKER_HOST`, s'il est defini ;
3. `unix:///run/snap.docker/docker.sock` ;
4. `unix:///var/snap/docker/current/run/docker.sock` ;
5. `unix:///var/run/docker.sock` et `unix:///run/docker.sock`.

Le premier demon qui fait tourner au moins un conteneur de la suite
(`fabhome`, `fabhome-beta`, …) est retenu et exporte dans `DOCKER_HOST`. Si
aucun ne montre la suite, le demon par defaut reste utilise : une premiere
installation ne change donc rien.

`fabsuite_beta.sh` appelle le helper avec `--beta` : il prefere un demon qui
montre deja `fabhome-beta`, pour ne pas suivre le stable si les deux canaux
vivent dans deux demons differents. Sans conteneur beta, il retombe sur un
demon qui montre la suite.

Les deux scripts passent par ce choix avant leurs commandes Docker, y compris
`status` et `backup`. Les compteurs Docker du GUI lisent encore le demon par
defaut : ils peuvent afficher 0 conteneur beta quand le socket a change.

Sur `servlefchr`, le demon du snap ecoute sur
`unix:///run/snap.docker/docker.sock` (cle `hosts` dans
`/var/snap/docker/current/config/daemon.json`) ; apt garde
`/var/run/docker.sock` pour Nginx Proxy Manager et frigoscan.

## Fichiers du mecanisme (sur `beta`)

- `fabsuite_beta.py` : logique pure (ports, environnement beta, refus, URLs).
- `scripts/docker_suite_host.sh` : choix du demon Docker qui fait tourner la suite.
- `fabsuite_beta.sh` : envoi au serveur, puis `preflight`, `prepare`, `install`, `stop`.
- `<App>/docker-compose.beta.yml` : surcouche de chaque compose (nom de conteneur
  et `FABSUITE_CHANNEL`). Le stable ne charge jamais ce fichier.
- `fabsuite_ssh_gui.py`, `web/index.html`, `web/js/app.js` : les deux boutons.
- `run_fabsuite_ssh.ps1` : les deux fichiers beta sont dans le cache du lanceur
  (schema 27).

Sur la branche `beta` uniquement : le bandeau dans
`fabsuite_core/templates/fabsuite_sso/bandeau.html` et l'etat `fabsuite_canal`
dans `fabsuite_core/sso_mode.py`, copies a l'identique dans les cinq apps.

## Test sur le serveur perso (`servlefchr`, SSH `steven`)

1. Relancer le lanceur Windows (cache 27) ou `python fabsuite_ssh_gui.py`.
2. Onglet **Serveur SSH**, cible `steven@servlefchr`, **Connecter**.
3. Vue **Canal beta** : **Installer la beta**, confirmer.
4. Ouvrir FabHome beta : `http://servlefchr:3101` — le bandeau doit etre visible.
5. **Revenir au stable**, puis ouvrir `http://servlefchr:3001` : la beta est
   arretee, le stable repond, les donnees beta sont toujours dans
   `~/fablab-suite-beta`.

En ligne de commande, sans le GUI :

```bash
ssh steven@servlefchr
bash ~/fabsuite-installer/fabsuite_beta.sh preflight
bash ~/fabsuite-installer/fabsuite_beta.sh stop
```

Le GUI renvoie `fabsuite_beta.sh` a chaque action : la copie distante ne peut
pas rester ancienne.
