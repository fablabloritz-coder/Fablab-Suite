# FabLab Suite - Installation Ubuntu (guide rapide et fiable)

Ce guide installe la suite complète depuis un **monorepo unique**.

Applications incluses:
- FabHome (hub central)
- Fabtrack (machines, stats, stock, missions)
- PretGo (emprunts)
- FabBoard (dashboard TV)
- FabInventory (inventaire IT des masters)

## 1) Préparer le serveur Ubuntu

Depuis votre machine locale, copiez les fichiers d'installation:

```bash
scp fabsuite-ubuntu.sh fabsuite-ubuntu.env.example INSTALL_UBUNTU.md user@SERVER_IP:~/fabsuite-installer/
```

Puis en SSH:

```bash
ssh user@SERVER_IP
cd ~/fabsuite-installer
chmod +x fabsuite-ubuntu.sh
./fabsuite-ubuntu.sh prepare-host
```

Optionnel (évite d'ouvrir une nouvelle session SSH):

```bash
newgrp docker
```

> **Docker installé par snap** : si `command -v docker` renvoie `/snap/bin/docker`,
> le profil AppArmor du snap refuse `no-new-privileges` et les conteneurs bouclent
> sur `exec /entrypoint.sh: operation not permitted` (snapd LP#1908448).
> `fabsuite-ubuntu.sh` (stable) et `fabsuite_beta.sh` (bêta) lancent
> `scripts/docker_snap_check.sh` : sur Docker snap, ils écrivent
> `FABSUITE_NO_NEW_PRIVILEGES=false` dans le fichier d'environnement et les
> conteneurs démarrent. Sur Docker installé par apt, rien ne change et le
> durcissement reste complet. Détails : `docs/ACCES_TLS.md`.

## 2) Configurer le monorepo

```bash
cp fabsuite-ubuntu.env.example fabsuite-ubuntu.env
nano fabsuite-ubuntu.env
```

Paramètres importants:
- `GIT_REPO_URL` : URL Git du monorepo (ex: `https://github.com/fablabloritz-coder/Fablab-Suite.git`)
- `GIT_BRANCH` : branche à déployer (`main` par défaut)
- `INSTALL_DIR` : dossier cible sur le serveur (`$HOME/fablab-suite` conseillé)
- Ports (`FABHOME_PORT`, `FABTRACK_PORT`, `PRETGO_PORT`, `FABBOARD_PORT`, `FABINVENTORY_PORT`)
- URLs inter-apps (`FABTRACK_URL`, `PRETGO_URL`, `FABBOARD_URL`, `FABINVENTORY_URL`) : laissez vide pour utiliser automatiquement `host.docker.internal:<port>`
- `PRETGO_API_TOKEN` : laissez la ligne vide. Le script génère automatiquement un jeton partagé PretGo/FabBoard au premier `install` ou `update`, l'écrit dans `fabsuite-ubuntu.env` et le réutilise ensuite. Ne le saisissez pas à la main ; pour une rotation volontaire, modifiez la ligne puis relancez `update` (la valeur modifiée est respectée).
- Connexion unique FabDesk (optionnelle) : renseignez les valeurs communes `FABSUITE_OIDC_ENABLED`, `FABSUITE_OIDC_ISSUER`, `FABSUITE_OIDC_CLIENT_SECRET` et `FABSUITE_OIDC_ADMIN_GROUP` (vide pour les cinq applications).
- Puis, pour chaque application, son client, son secret et son URL de retour : `FABHOME_OIDC_CLIENT_ID` / `FABHOME_OIDC_CLIENT_SECRET` / `FABHOME_OIDC_REDIRECT_URL`, idem `FABTRACK_*`, `PRETGO_*`, `FABBOARD_*` et `FABINVENTORY_*`. `FABSUITE_OIDC_CLIENT_SECRET` reste un repli pour les anciennes installations.
- Laisser `FABSUITE_OIDC_ENABLED` vide ou à `0` conserve la connexion locale. `fabsuite-ubuntu.env` est transmis au compose par le helper et doit rester hors du dépôt.

Important:
- Le mode legacy (un repo Git par app) n'est plus utilisé pour `install`/`update`.
- La mise à jour globale passe uniquement par le monorepo (`INSTALL_DIR` doit être un checkout Git racine du monorepo).
- Si un ancien dossier legacy est détecté (ex: `$HOME/fabsuite`), `repair-env` bascule automatiquement `INSTALL_DIR` vers `$HOME/fablab-suite` et conserve les chemins de données existants via les variables `*_DATA_PATH`.

## 3) Installer la suite

```bash
./fabsuite-ubuntu.sh install
```

Ce que fait la commande:
1. Clone (ou met à jour) le monorepo.
2. Génère `FLASK_SECRET_KEY` si vide.
3. Génère `PRETGO_API_TOKEN` si absent ou vide, une seule fois, dans le `.env` partagé ; une valeur existante n'est jamais remplacée.
4. Démarre chaque app avec son propre `docker-compose.yml`.
5. Auto-enregistre Fabtrack/PretGo/FabBoard/FabInventory dans FabHome.

Sans jeton (par exemple sur une ancienne instance avant son premier `update`), les applications démarrent quand même : PretGo répond `503` sur l'API inter-apps et FabBoard affiche les widgets PretGo en état indisponible. Un avertissement explicite apparaît dans les journaux.

## Deux canaux : stable et bêta

Les deux canaux cohabitent sur la même machine : dossiers, conteneurs, projets
Docker et ports différents. Ne lancez jamais le helper d'un canal avec
l'environnement de l'autre.

| | Stable | Bêta |
|---|---|---|
| Dossier | `$HOME/fablab-suite` | `$HOME/fablab-suite-beta` |
| Environnement | `$HOME/fabsuite-installer/fabsuite-ubuntu.env` | `$HOME/fablab-suite-beta/.env` |
| Installation | `./fabsuite-ubuntu.sh install` (dossier stable) | `./fabsuite_beta.sh install` (dossier bêta) ou bouton GUI |
| Mise à jour | `./fabsuite-ubuntu.sh update` (dossier stable) | `./fabsuite_beta.sh prepare` puis `install`, ou bouton GUI |
| Conteneurs | `fabhome`, `fabtrack`, … | `fabhome-beta`, `fabtrack-beta`, … |
| Sauvegarde | `./fabsuite-ubuntu.sh backup` | `./fabsuite_beta.sh backup` |
| Réparation de l'environnement | `./fabsuite-ubuntu.sh repair-env` | `./fabsuite_beta.sh repair-env` |

`main` est la version stable ; `beta` est l'intégration. Une PR de travail vise
`beta`, la bêta installe `beta`, puis une PR `beta -> main` livre le stable.
Avant un chantier, remettez `beta` sur le `main` à jour. Si `beta` est en retard
ou divergente, la préparation est refusée : rien n'est copié ni démarré, et le
centre de contrôle indique l'action « mettre beta à jour ». Les tags et
releases restent sur `main`. Détail : `docs/CANAL_BETA.md`.

`fabsuite-ubuntu.sh` refuse un environnement bêta (`FABSUITE_CHANNEL=beta`) :
sans ce refus, il recréerait les conteneurs stables avec les réglages de la
bêta. `fabsuite_beta.sh` refuse l'inverse (dossier ou environnement stable).

### Un seul moteur Docker, nommé

Un serveur Ubuntu peut avoir deux moteurs Docker : celui du paquet `snap` et
celui des paquets `apt`. Chacun écoute son socket :

| Moteur | Socket | Rôle sur `servlefchr` |
|---|---|---|
| snap | `/run/snap.docker/docker.sock` | la suite FabLab (stable et bêta) |
| apt | `/var/run/docker.sock` | Nginx Proxy Manager, frigoscan |

La suite utilise **un seul** de ces moteurs : celui qui fait déjà tourner ses
conteneurs. Les scripts le choisissent seuls et l'annoncent. Pour le nommer à
la main, utilisez `FABSUITE_DOCKER_HOST` :

```bash
FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock ./fabsuite-ubuntu.sh status
```

Le helper retient le moteur choisi : il écrit `DOCKER_HOST` dans
`fabsuite-ubuntu.env`, une seule fois, et le message le dit une fois
(`[suite] moteur Docker retenu : unix:///run/snap.docker/docker.sock`). Les
commandes suivantes, le GUI et les timers visent alors le même démon sans
dépendre de `/var/run/docker.sock`. Si la valeur est déjà la bonne, le fichier
n'est pas réécrit et rien ne s'affiche.

Un `docker ps` vide alors que les applications répondent veut dire « mauvais
moteur », pas « rien ne tourne ». Un `install` dans cet état s'arrête sur une
seule ligne :

```
ERROR: moteur Docker injoignable (socket unix:///var/run/docker.sock) : les ports ne sont pas en cause. Fix: FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock ./fabsuite-ubuntu.sh install
```

Ce message nomme le socket essayé. Il ne parle pas des ports : dans ce cas,
les ports sont tenus par les conteneurs de la suite, pas par un intrus.

Une commande qui n'a rien à faire n'écrit rien : plus de `Docker snap detecte`
répété, plus de `FABSUITE_NO_NEW_PRIVILEGES=false ecrit` quand la valeur est
déjà là, et le dossier `scripts/` manquant est signalé une seule fois.

Pour retrouver le bon moteur :

```bash
snap services docker         # le moteur du snap
systemctl status docker      # le moteur des paquets apt
ls -l /run/snap.docker/docker.sock /var/run/docker.sock
```

### Sous-réseaux Docker : une plage par canal

Les deux canaux peuvent tourner sur le **même moteur Docker**. Pour cela,
chaque canal a sa propre plage de sous-réseaux, fixe et connue :

| Application | Stable | Bêta |
|---|---|---|
| FabHome | `10.83.1.0/24` | `10.83.21.0/24` |
| Fabtrack | `10.83.2.0/24` | `10.83.22.0/24` |
| PretGo | `10.83.3.0/24` | `10.83.23.0/24` |
| FabBoard | `10.83.4.0/24` | `10.83.24.0/24` |
| FabInventory | `10.83.5.0/24` | `10.83.25.0/24` |

Les valeurs sont écrites dans les fichiers Compose : `docker-compose.yml`
pour le stable, `docker-compose.beta.yml` pour la bêta. Elles ne changent
jamais d'une installation à l'autre et restent dans `10.83.0.0/16`, la valeur
par défaut de `TRUSTED_PROXIES` : les cookies `Secure` et l'adresse du client
vue par les applications restent corrects derrière un proxy.

Ne donnez jamais la même plage aux deux canaux. Docker refuse alors la
création du réseau : `invalid pool request: Pool overlaps with other one on
this address space`. Le test `tests/test_canaux_isoles.py` vérifie que les
deux plages ne se chevauchent pas et restent dans `10.83.0.0/16`.

**Conséquence sur une installation existante** : une bêta créée avant ce
correctif occupe encore `10.83.1.0/24` à `10.83.5.0/24`. Recréez-la une fois
(`./fabsuite_beta.sh stop`, puis `install`) pour qu'elle prenne sa nouvelle
plage. Le stable n'a rien à faire.

### Ce que veut dire le résultat d'une installation

`install` attend que chaque conteneur soit `healthy` pendant 120 secondes
avant de conclure. Le code de sortie `0` veut dire que les cinq conteneurs
sont sains. Le code `1` veut dire que l'installation est incomplète : la ligne
`ECHEC: installation incomplete. Applications non saines : <App>` nomme
l'application fautive. Dans ce cas, lisez `./fabsuite-ubuntu.sh logs <App>`,
corrigez la cause, puis relancez `install`.

## 4) Commandes de maintenance

```bash
# Mettre à jour le code puis rebuild/redémarrer toutes les apps
# (prend d'abord un snapshot vérifié dans ~/backup-fabsuite ; s'arrête si le
# snapshot est invalide, sauf FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1)
# Pour installer un correctif de sauvegarde sur un serveur déjà cassé :
# FABSUITE_UPDATE_ALLOW_UNVERIFIED_BACKUP=1 ./fabsuite-ubuntu.sh update
# Génère aussi PRETGO_API_TOKEN s'il manque, sans écraser une valeur existante.
./fabsuite-ubuntu.sh update

# Restaurer un snapshot dans un dossier de staging vérifié
./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-2026-11-19-120000

# Restaurer seulement certains volumes (--source APP|ROLE répétable)
./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-2026-11-19-120000 \
  --source Fabtrack/data

# Vérifier un snapshot (ou tous ceux du dossier) sans rien modifier
./fabsuite-ubuntu.sh verify --snapshot ~/backup-fabsuite/suite-2026-11-19-120000
./fabsuite-ubuntu.sh verify --all

# Copier le dernier snapshot valide vers un disque externe / NAS monté
./fabsuite-ubuntu.sh copy-offsite --dest /media/sauvegardes

# Répéter une restauration (staging temporaire vérifié puis supprimé)
./fabsuite-ubuntu.sh drill

# Rapport (dernier snapshot, âge, copie hors-site) et sauvegarde périmée
./fabsuite-ubuntu.sh report --target /media/sauvegardes
./fabsuite-ubuntu.sh stale --max-age-days 7

# Acquitter les marqueurs (verify-degrade : après un verify --all sain ;
# backup-failed : après un snapshot valide postérieur à l'échec)
./fabsuite-ubuntu.sh clear-markers

# Planifier les snapshots (timer systemd, rotation incluse)
# échec signalé par ~/backup-fabsuite/backup-failed et l'unité systemd
./fabsuite-ubuntu.sh install-backup-timer

# Planifier verify --all (timer systemd, signal ~/backup-fabsuite/verify-degrade)
./fabsuite-ubuntu.sh install-verify-timer

# Arreter la planification (unites conservees ; reactivation par bouton
# Reactiver ou install-*-timer)
./fabsuite-ubuntu.sh disable-backup-timer
./fabsuite-ubuntu.sh disable-verify-timer

# Notifications externes des échecs planifiés (facultatif, dans fabsuite-ubuntu.env)
# FABSUITE_NOTIFY_WEBHOOK_URL=https://hooks.exemple.invalid/fabsuite
# FABSUITE_NOTIFY_EMAIL=admin@exemple.invalid
# Une seule alerte par serie d'echecs consecutifs (anti-rebond) ;
# un succes reinitialise l'etat, une nouvelle panne est donc renvoyee :
./fabsuite-ubuntu.sh notify-reset --notify-service backup
# Etat des notifications (destinations + anti-rebond), aussi lu par le GUI :
./fabsuite-ubuntu.sh notify-status
# Test manuel :
./fabsuite-ubuntu.sh notify-failure --notify-service backup --notify-code 1

# Démarrer / arrêter / redémarrer
./fabsuite-ubuntu.sh start
./fabsuite-ubuntu.sh stop
./fabsuite-ubuntu.sh restart

# Vérifier l'état
./fabsuite-ubuntu.sh status

# Diagnostiquer rapidement Docker + connectivité inter-apps
./fabsuite-ubuntu.sh audit

# Snapshot horodate et verifie des bases SQLite, uploads et configuration
# Les fichiers app:app 0600 sont relus via le conteneur si l'opérateur ne peut
# pas les lire ; un dossier d'icônes FabHome vide est normal.
./fabsuite-ubuntu.sh backup

# Logs
./fabsuite-ubuntu.sh logs
./fabsuite-ubuntu.sh logs Fabtrack
```

## Récupération du mot de passe admin PretGo

Depuis le GUI SSH, la carte **Maintenance serveur — compte admin PretGo**
(entre **Sauvegarde & restauration** et **Maintenance dossiers**) exécute la
même commande que le CLI, par la session SSH déjà ouverte. Il faut saisir
exactement `PretGo` pour confirmer, puis choisir un mot de passe saisi (transmis
par l'entrée standard, jamais dans la commande) ou généré. Le mot de passe
temporaire n'est affiché qu'une fois, avec un bouton **Copier** ; il n'est
jamais réaffiché après rechargement et la réinitialisation révoque les sessions
admin existantes. Le résultat indique la sauvegarde `admin_auth.json.bak-*`
créée ; si l'application ou le fichier d'authentification manque, rien n'est
modifié et le message invite à restaurer une sauvegarde.

Si le GUI est inaccessible, la commande de secours fonctionne sans serveur mail
et sans que PretGo soit joignable. Depuis le dossier d'installation :

```bash
cd ~/fablab-suite
./fabsuite-ubuntu.sh reset-password --confirm
```

Elle demande le nouveau mot de passe deux fois sans l'afficher. Le GUI utilise
la variante `--password-stdin` pour ne jamais placer le secret dans la commande
SSH. Pour un mot de passe temporaire complexe, affiché une seule fois :

```bash
./fabsuite-ubuntu.sh reset-password --confirm --generate
```

La commande écrit dans `PretGo/docker-data/data/admin_auth.json` (ou le chemin
`PRETGO_DATA_PATH` du `.env`), avec sauvegarde horodatée, audit sans secret et
incrémentation de `session_version` : les sessions admin déjà ouvertes sont
révoquées. Le conteneur peut rester démarré. Si le volume appartient à `root`,
exécutez la commande avec `sudo`.

En local, sans Docker :

```bash
python3 suite_admin.py auth reset --app pretgo \
  --data-dir PretGo/data --yes --generate
```

La voie par email est un complément : le lien **Mot de passe oublié** de la page
de connexion n'apparaît que lorsque l'hôte SMTP, l'expéditeur et l'adresse de
référence sont renseignés dans **Réglages → Email**. Le jeton est valable
15 minutes et à usage unique. Si le SMTP est absent ou en panne, aucun message
n'est envoyé et la page renvoie vers la commande `reset-password` ci-dessus.

### Timers planifiés dans le GUI

La carte **Sauvegarde & restauration** adapte la ligne d'état et le bouton
d'installation :

- après `disable-*-timer` : « timer désactivé », prochaine exécution masquée,
  bouton **Réactiver** (au lieu d'« Installer timer ») ;
- timer relancé à la main après désactivation : « timer actif (désactivé au
  démarrage) », prochaine exécution conservée, bouton **Réactiver** pour
  rétablir l'activation au démarrage.

Le détail des états et des commandes est dans le README, section
« Timers planifiés ».

## 5) Accès navigateur

Depuis votre PC:
- `http://SERVER_IP:3001` -> FabHome
- `http://SERVER_IP:5555` -> Fabtrack
- `http://SERVER_IP:5000` -> PretGo
- `http://SERVER_IP:5580` -> FabBoard
- `http://SERVER_IP:5590` -> FabInventory

## 6) Installation assistée via interface graphique (optionnel)

Le script local `fabsuite_ssh_gui.py` permet de piloter l'installation en SSH.
Le canal beta (boutons « Installer la beta » et « Revenir au stable ») est
decrit dans `docs/CANAL_BETA.md` : dossier separe, ports +100, copie des bases
du stable.

Installation:

```bash
pip install -r requirements-ssh-gui.txt
python fabsuite_ssh_gui.py
```

Ordre conseillé dans la GUI:
1. Connect SSH
2. Upload installer files
3. Audit serveur (inclut automatiquement un pré-check sécurité données)
4. Prepare host
5. Réparer env monorepo
6. Pré-check sécurité données
7. Install suite
8. Status suite

Conseil pratique:
- Si nécessaire, renseignez l'option avancée "URL repo monorepo" dans la GUI
  (ex: `https://github.com/fablabloritz-coder/Fablab-Suite.git`).
- Install et Update lancent automatiquement une réparation d'env avant exécution.
- Install et Update lancent automatiquement un pré-check sécurité données.
- Si un risque d'écrasement/perte de liaison data est détecté, l'action est stoppée et une alerte est affichée.

## Notes sécurité

- Le helper ne stocke pas de hostname utilisateur en dur dans le repo.
- Le fichier `fabsuite-ubuntu.env` est local serveur et ne doit pas être publié.
- Le mot de passe sudo saisi dans la GUI sert uniquement aux actions nécessitant privilèges (`prepare-host`, etc.).
