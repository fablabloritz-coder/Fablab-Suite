# Déployer la nouvelle stable au lycée (reprise des données de la bêta)

Ce guide a servi à la bascule réelle de `servlefchr` le 26/12/2026 : la stable
tourne sur `main` (`d920bcf`) avec les données du lycée (export du 21/12/2026),
la bêta est arrêtée et conservée. Il reste la référence pour une nouvelle
reprise de données (par exemple un export plus récent) et se déroule en entier
sans hésiter.

Les quatre défauts rencontrés pendant la bascule réelle sont corrigés dans le
lanceur, le helper et `fabsuite_bascule.py` (sauvegarde d'une version arrêtée,
copie des fichiers possédés par les conteneurs, choix du démon Docker de
Keycloak, fichiers en plus dans les uploads). La section 9 garde le compte
rendu de la répétition du 24/12 et de la bascule réelle du 26/12.

Répétition à blanc faite le 24/12/2026 sur des copies des données du lycée,
avec les conteneurs réels et un vrai Keycloak : cinq applications saines,
connexion Keycloak sur les cinq, données du lycée présentes, bascule et retour
arrière vérifiés par empreintes.

## 1. Ce qu'il faut savoir avant de commencer

- **Serveur** : `servlefchr`, compte SSH `steven`.
- **Code stable** : `~/fablab-suite`. **Réglages et helper stable** :
  `~/fabsuite-installer` (`fabsuite-ubuntu.sh`, `fabsuite_beta.sh`,
  `fabsuite-ubuntu.env`, `fabsuite_bascule.py`).
- **Bêta** : `~/fablab-suite-beta` (code et données), réglages dans
  `~/fablab-suite-beta/.env`, sauvegardes dans `~/backup-fabsuite-beta`.
- **Sauvegardes de la stable** : `~/backup-fabsuite`.
- **Keycloak est partagé** par les deux versions : dossier
  `~/fablab-suite/keycloak`, realm `fabsuite`, cinq clients
  (`fabhome`, `fabtrack`, `pretgo`, `fabboard`, `fabinventory`). Voir la
  section 5 : rien à réimporter, les comptes créés pendant la bêta restent.
- **Deux démons Docker sur `servlefchr`** : la suite et Keycloak tournent sur
  le démon snap (`unix:///run/snap.docker/docker.sock`), pas sur celui des
  paquets (`unix:///var/run/docker.sock`). Le lanceur, le helper et la bascule
  visent maintenant tout seuls le démon qui héberge `fabsuite-keycloak`, même
  quand tous les conteneurs de la suite sont arrêtés. Pour une commande de
  secours SSH, exporter la variable par sécurité :
  `export FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock`.
- **Ne rien supprimer** : ni snapshot, ni dossier `data`, ni `keycloak`.
- **Prévenir les utilisateurs** : la suite est indisponible pendant la bascule
  (compter 15 à 30 minutes avec les sauvegardes et les contrôles).
- **Deux boutons qui se ressemblent** :
  - dans le **mode simple** du centre de contrôle, choisir la carte **STABLE**
    puis **« Revenir à la stable »** exécute la vraie bascule (sauvegardes,
    arrêt, copie des données de la bêta vers la stable, démarrage, contrôle).
  - dans la vue **Canal beta**, **« Revenir au stable »** arrête seulement la
    bêta et relance la stable **sans copier les données**. Ne pas l'utiliser
    pour ce déploiement.
- **Commandes de secours** : ouvrir une session SSH sur `servlefchr`
  (`ssh steven@servlefchr`), puis `cd ~/fabsuite-installer`. Si le helper ou
  le module de bascule manque, lancer d'abord le centre de contrôle : il
  renvoie les fichiers sur le serveur.

## 2. Sauvegarder avant tout (obligatoire)

Faire les deux sauvegardes avant de toucher aux conteneurs.

### 2.1 Stable actuelle (avec Keycloak)

- **GUI** : mode simple, bouton **« Sauvegarder »** (ou vue **Sauvegardes**,
  bouton **« Sauvegarder »**).
- **Secours SSH** :

  ```bash
  cd ~/fabsuite-installer
  ./fabsuite-ubuntu.sh backup --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  ```

  Attendre `statut: ok`. Le snapshot est dans `~/backup-fabsuite/suite-...`
  et contient les cinq applications **et** `FabSuite-keycloak.tgz` (dossier
  Keycloak partagé, avec `backup/base.sql`). C'est lui qui protège les comptes
  et sert au retour arrière de la stable.

### 2.2 Bêta (données du lycée)

- **Secours SSH** (pas de bouton dédié pour la sauvegarde bêta) :

  ```bash
  cd ~/fablab-suite-beta
  ./fabsuite_beta.sh backup
  ```

  Attendre le snapshot valide dans `~/backup-fabsuite-beta/suite-...`.
  Ce snapshot contient les cinq bases et les uploads de la bêta. **Il ne
  contient pas Keycloak** : c'est normal, la sauvegarde stable ci-dessus
  couvre le Keycloak partagé.

### 2.3 Empreintes de contrôle

Copier `scripts/empreintes_bases.py` du dépôt sur le serveur (par exemple
dans `~/fabsuite-installer/`). Relever les empreintes **conteneurs arrêtés**
(voir 3.2) pour éviter toute lecture du journal SQLite WAL pendant que les
applications écrivent.

- Le relevé de la **bêta** (`~/empreintes-beta-avant.json`) est la référence
  du contrôle après bascule : le garder jusqu'à la validation complète.
- Le relevé direct de la **stable** peut être refusé par l'hôte (fichiers
  `0600` de l'utilisateur des conteneurs, dossiers non lisibles sans changer
  les droits). Dans ce cas, ne pas modifier les droits à la main : sauter le
  relevé stable et utiliser le snapshot de la section 2.1 comme référence de
  l'ancienne stable. La comparaison qui compte reste
  `empreintes-beta-avant.json` → `empreintes-stable-apres.json` (section 6.4).

## 3. Mettre le code stable à jour, puis arrêter proprement

### 3.1 Mettre le code stable au niveau de `main`

La bascule copie les données mais ne change pas le code de la stable : il faut
d'abord installer la nouvelle stable (`main`).

- **GUI** : mode simple, carte **STABLE**, puis **« Mettre à jour la suite »**
  (le bouton peut aussi s'appeler **« Appliquer à la stable »** ; il choisit
  la branche `main`). Confirmer et attendre la fin.
- **Secours SSH** :

  ```bash
  cd ~/fabsuite-installer
  ./fabsuite-ubuntu.sh update --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  ```

La stable redémarre avec son ancienne base (les migrations éventuelles
s'appliquent). La bêta n'est pas touchée. Vérifier que la stable répond sur
`http://servlefchr:3001` ou `http://<IP>:3001`.

> Si le bouton indique déjà que la suite est à jour, vérifier la version
> affichée sur FabHome : la stable déployée le 26/12/2026 porte les versions
> `fabhome 1.56.2`, `fabtrack 2.33.0`, `pretgo 1.40.0`, `fabboard 3.43.0`,
> `fabinventory 2.25.0` (ou plus récent après un correctif livré).

### 3.2 Arrêter proprement les deux versions et relever les empreintes

- **Secours SSH** :

  ```bash
  export FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock
  cd ~/fablab-suite-beta && ./fabsuite_beta.sh stop
  cd ~/fabsuite-installer && ./fabsuite-ubuntu.sh stop --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  ```

- **Empreintes « avant »** (sur les données arrêtées) :

  ```bash
  cd ~/fabsuite-installer
  python3 scripts/empreintes_bases.py relever \
      --install-dir ~/fablab-suite-beta \
      --env-file ~/fablab-suite-beta/.env \
      --sortie ~/empreintes-beta-avant.json
  python3 scripts/empreintes_bases.py relever \
      --install-dir ~/fablab-suite \
      --env-file ~/fabsuite-installer/fabsuite-ubuntu.env \
      --sortie ~/empreintes-stable-avant.json
  ```

  Garder ces deux fichiers jusqu'à la validation complète.

- **Relancer la bêta et la stable** avant la bascule par le GUI : le bouton
  « Revenir à la stable » n'apparaît que si le centre de contrôle voit des
  conteneurs bêta en marche (sinon il croit que la stable est déjà active et
  refuse la bascule). La bascule s'occupe ensuite de les arrêter :

  ```bash
  export FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock
  cd ~/fablab-suite-beta && ./fabsuite_beta.sh start
  cd ~/fabsuite-installer && ./fabsuite-ubuntu.sh start --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  ```

  Redémarrer aussi la stable permet de voir tout de suite un problème avant
  de basculer. La bascule redémarre désormais elle-même une version arrêtée
  pour sa sauvegarde automatique (voir 4.1), mais il vaut mieux que les deux
  tours déjà avant la commande de secours ou le clic. Ce redémarrage manuel
  est inutile si vous utilisez la commande de secours de la section 4.1 et
  que la bascule démarre seule la version arrêtée.

## 4. Reprendre les données de la bêta dans la stable

### 4.1 Bascule officielle (recommandée)

- **GUI** : mode simple, choisir la carte **STABLE** (la bêta est active),
  puis **« Revenir à la stable »** et confirmer. Le centre de contrôle :
  1. sauvegarde automatiquement les deux versions. Si l'une est arrêtée, elle
     est démarrée juste pour sa sauvegarde (les conteneurs lisent les fichiers
     `0600` de l'utilisateur des applications), puis arrêtée de nouveau ;
  2. arrête la bêta et la stable ;
  3. copie les bases SQLite (par sauvegarde SQLite, sans fichier WAL brut),
     les uploads et les icônes de la bêta vers la stable, et réécrit les URL
     des tuiles FabHome vers les ports de la stable. La copie passe par un
     conteneur jetable monté sur les dossiers (root seulement dans ce
     conteneur, sans sudo) : elle lit les fichiers `0600` et remplace les
     dossiers des applications sans changer durablement les droits sur
     l'hôte. Les fichiers déjà présents dans la cible et absents de la source
     sont conservés et signalés dans `avertissements` (et en remarque dans le
     message) ; un fichier attendu qui manque après copie annule la bascule ;
  4. démarre la stable et contrôle les cinq applications ;
  5. en cas de refus ou d'échec de contrôle, remet les données de la stable
     d'avant, relance la bêta et affiche la cause. Aucune donnée n'est perdue.

  Ne pas cliquer sur « Revenir au stable » de la vue **Canal beta**
  (section 1).

- **Secours SSH** (même module, avec les chemins de `servlefchr`) :

  Avant la commande, redémarrer la stable et la bêta si elles sont arrêtées
  (section 3.2). La bascule redémarre aussi elle-même une version arrêtée
  pour sa sauvegarde, mais un démarrage manuel préalable montre tout de suite
  un problème de santé ou de port. Exporter aussi le démon Docker de la suite :

  ```bash
  export FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock
  cd ~/fabsuite-installer
  NON_INTERACTIVE=1 python3 fabsuite_bascule.py basculer \
      --source beta --cible stable \
      --dossier-source ~/fablab-suite-beta \
      --dossier-cible ~/fablab-suite \
      --env-source ~/fablab-suite-beta/.env \
      --env-cible ~/fabsuite-installer/fabsuite-ubuntu.env \
      --scripts-dir ~/fabsuite-installer \
      --marqueur ~/fabsuite-active-channel \
      --racine-etat ~/.fabsuite-bascule
  ```

  La dernière ligne de sortie `[bascule] JSON: {...}` doit contenir
  `"ok": true`. En cas d'échec, lire `message` : la bêta est relancée avec ses
  données intactes. Un fichier en plus dans la cible est signalé dans
  `avertissements` sans annuler la bascule.

#### Si la sauvegarde automatique ne peut pas être faite

Messages possibles : « La sauvegarde automatique de la stable n'a pas pu être
faite : la stable n'a pas démarré. Rien n'a été modifié. » ou « La sauvegarde
la stable a échoué ; rien n'a été modifié. » (idem pour la bêta).

1. **Ne rien forcer** : la bascule s'est arrêtée avant tout arrêt ou copie.
   Si elle avait démarré une version arrêtée pour la sauvegarde, elle l'a
   arrêtée de nouveau. Les données de la bêta et de la stable sont intactes.
2. Lire `detail` dans la ligne JSON : disque plein, moteur Docker injoignable,
   conteneur qui ne démarre pas, ou fichier illisible.
3. Réparer la cause, puis lancer une sauvegarde manuelle et vérifier son
   `statut: ok` : bouton **« Sauvegarder »** pour la stable (section 2.1) et
   `./fabsuite_beta.sh backup` pour la bêta (section 2.2). Si un démarrage
   depuis l'arrêt complet échoue, relancer avec
   `FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock` exposé
   (section 1).
4. Ne relancer la bascule qu'une fois les deux sauvegardes valides. Ne jamais
   copier les données sans sauvegarde préalable.

> **Correctifs déjà livrés et vérifiés sur `servlefchr` le 26/12/2026** : le
> contrôle de fin de bascule sonde `/admin/login` pour FabInventory (son
> manifeste répond 401 sans session) et l'export du realm Keycloak passe en
> `POST`. Ces correctifs sont dans `main` depuis avant la bascule réelle ; la
> bascule corrigée du 26/12 gère aussi la sauvegarde d'une version arrêtée, la
> copie via un conteneur monté, le démon Docker de Keycloak et les fichiers en
> plus dans les uploads. Pour vérifier un serveur qui aurait un ancien helper :
> `grep -n "SONDES_PUBLIQUES" ~/fabsuite-installer/fabsuite_bascule.py` et
> `grep -n "partial-export" ~/fabsuite-installer/fabsuite_keycloak.py` (la
> seconde doit afficher `"POST"` avant `partial-export`). Sinon, mettre `main`
> à jour et refaire la section 3.1.

### 4.2 Si la bascule n'est pas disponible : copie manuelle

Utiliser seulement si le module de bascule est absent ou refuse de démarrer.
La bêta et la stable sont déjà arrêtées (3.2) et sauvegardées (2).

```bash
# 1. Garder l'ancienne base stable de côté (jamais la supprimer)
cd ~/fablab-suite
for d in FabHome/data Fabtrack/docker-data/data PretGo/docker-data/data \
         FabBoard/docker-data/data FabInventory/docker-data/data; do
  [ -d "$d" ] && mv "$d" "$d.avant-bascule-20261226"
done

# 2. Copier les données bêta vers la stable (mêmes chemins relatifs)
cd ~/fablab-suite-beta
for d in FabHome/data FabHome/icons Fabtrack/docker-data/data \
         Fabtrack/docker-data/uploads PretGo/docker-data/data \
         PretGo/docker-data/uploads FabBoard/docker-data/data \
         FabBoard/docker-data/uploads FabInventory/docker-data/data; do
  mkdir -p "$HOME/fablab-suite/$(dirname "$d")"
  cp -a "$d/." "$HOME/fablab-suite/$d/"
done
```

Ne pas copier les fichiers `-wal` et `-shm` seuls : les conteneurs étant
arrêtés proprement, les bases copiées sont complètes. Vérifier aussi les URLs
des tuiles FabHome (`suite_apps`) : elles doivent pointer sur les ports de la
stable (`3001`, `5555`, `5000`, `5580`, `5590`) et non sur les ports bêta
(`3101`, `5655`, `5100`, `5680`, `5690`). Redémarrer ensuite la stable
(section 6).

> En secours manuel, `cp -a` peut être refusé sur les fichiers `0600` de
> l'utilisateur des applications ou sur les dossiers des conteneurs. Ne pas
> changer les droits à la main pour forcer la copie : préférer la bascule
> officielle corrigée (section 4.1), qui passe par un conteneur monté sans
> sudo. Garder tout de même les dossiers `*.avant-bascule-*` au lieu de les
> supprimer.

## 5. Keycloak : realm, comptes et sauvegardes

- **Un seul Keycloak pour les deux versions** : dossier
  `~/fablab-suite/keycloak`, realm `fabsuite`, cinq clients. La bêta pointe
  vers ce dossier (`FABSUITE_KEYCLOAK_DIR`) et n'a pas de second Keycloak.
- **Realm et comptes** : la copie des données ne touche pas à Keycloak. Les
  comptes et mots de passe créés ou modifiés pendant la période bêta restent
  donc valables après le retour à la stable, y compris le compte partagé
  `admin` et le compte de console `kcadmin`. Il n'y a aucun realm à exporter
  ni à réimporter, et aucun choix entre « realm bêta » et « realm stable » :
  c'est le même.
- **URLs de retour** : le branchement Keycloak conserve les URLs déjà
  déclarées et ajoute celles du canal courant. Les URLs de retour de la stable
  (`:3001`, `:5555`, `:5000`, `:5580`, `:5590`, ou les noms de domaine) sont
  donc toujours présentes dans les clients.
- **Secrets des clients** : ils sont dans `~/fablab-suite/keycloak/config.json`
  (droits 0600) et dans `fabsuite-ubuntu.env` côté stable. La bascule ne les
  modifie pas : la stable reste branchée sur le même Keycloak.
- **Si la connexion stable ne s'affiche pas** : GUI, vue **Connexion**,
  **« Brancher les applications »** avec la stable sélectionnée, puis
  redémarrer la suite. Secours SSH :

  ```bash
  cd ~/fabsuite-installer
  ./fabsuite-ubuntu.sh keycloak-app-env \
      --issuer http://<IP-ou-nom-du-serveur>:8080/realms/fabsuite
  ```

  (remplacer l'émetteur par celui de `FABSUITE_OIDC_ISSUER` dans
  `fabsuite-ubuntu.env` s'il diffère).
- **Sauvegardes Keycloak** :
  - la sauvegarde de la **stable** (`./fabsuite-ubuntu.sh backup`, bouton
    **« Sauvegarder »**) inclut le dossier Keycloak partagé et lance l'export
    de la base (`keycloak/backup/base.sql`) et du realm
    (`keycloak/backup/realm-export.json`). Le bouton **« Sauvegarder les
    comptes »** (`./fabsuite-ubuntu.sh keycloak-backup`) met à jour ces deux
    fichiers à la demande ;
  - la sauvegarde de la **bêta** (`./fabsuite_beta.sh backup`) ne contient
    **pas** Keycloak. Ne pas la considérer comme une sauvegarde des comptes ;
  - après la bascule, la première sauvegarde stable planifiée couvre les
    comptes dans leur état final.

> **Défaut corrigé dans ce guide** : sous Keycloak 26, `partial-export`
> répond 404 en GET ; le message « Base et realm Keycloak exportés » était
> affiché alors que `realm-export.json` n'était pas écrit. L'export passe
> maintenant en POST (vérifié sur un vrai Keycloak 26, `realm-export.json`
> créé). `base.sql` restait valide avant le correctif et suffisait à la
> restauration, mais le fichier realm manquait.

## 6. Démarrer et contrôler

Si la bascule a réussi, la stable tourne déjà. Sinon :

```bash
export FABSUITE_DOCKER_HOST=unix:///run/snap.docker/docker.sock
cd ~/fabsuite-installer
./fabsuite-ubuntu.sh start --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
```

Le helper et le lanceur retiennent tout seuls le démon Docker qui héberge
Keycloak, même après un arrêt complet ; exporter la variable reste utile pour
une commande tapée à la main sur un serveur à deux démons.

### 6.1 Santé des cinq applications

- **GUI** : vue **Santé** (carte **« Santé de la suite »**), bouton
  **« Vérifier »** ; les cinq conteneurs doivent être verts.
- **Secours SSH** :

  ```bash
  cd ~/fabsuite-installer
  ./fabsuite-ubuntu.sh status --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  docker ps --format '{{.Names}}\t{{.Status}}' | grep -E 'fabhome|fabtrack|pretgo|fabboard|fabinventory'
  ```

  Attendu : `fabhome`, `fabtrack`, `pretgo`, `fabboard`, `fabinventory`
  (sans suffixe `-beta`) `healthy`. Aucun conteneur `*-beta` ne doit tourner.

### 6.2 Connexions Keycloak

Ouvrir les cinq applications et se connecter avec un compte du realm
`fabsuite` (bouton « Se connecter avec FabDesk (Keycloak) »). Sur `servlefchr`,
la stable est exposée par le domaine (`FABSUITE_EXPOSITION=domaine`) :

- FabHome `https://fabhome.mawheart.fr` (ou `http://servlefchr:3001`)
- FabTrack `https://fabtrack.mawheart.fr` (ou `http://servlefchr:5555`)
- PretGo `https://pretgo.mawheart.fr` (ou `http://servlefchr:5000`)
- FabBoard `https://fabboard.mawheart.fr` (ou `http://servlefchr:5580`)
- FabInventory `https://fabinventory.mawheart.fr` (ou `http://servlefchr:5590`)

Le bouton mène à `https://keycloak.mawheart.fr/realms/fabsuite/...` avec le
`client_id` de l'application (`fabhome`, `fabtrack`, `pretgo`, `fabboard`,
`fabinventory`) et une URL de retour `https://<app>.mawheart.fr/oidc/callback`.
Les cinq clients Keycloak doivent autoriser ces URLs de retour (section 5).

Vérifier aussi que `https://fabhome.mawheart.fr/api/fabsuite/health` (ou l'API
de santé de chaque application) répond en mode `sso`. Pour FabInventory, l'API
santé exige une session admin (401 sans session, normal) : la page
`/admin/login` (ou `/oidc/login`) sert de sonde. Une connexion qui revient sur
l'ancienne adresse ou une erreur `redirect_uri` se règle par la section 5
(« Brancher les applications »).

### 6.3 Données du lycée

Contrôler quelques repères dans les applications (ou en base) :

- PretGo : 3 781 personnes, 509 prêts ; ouvrir un prêt ancien et un prêt en
  cours.
- FabTrack : 74 classes (501, 502…), 212 missions (par exemple « Créer boite
  Antho (Croatie) », « Disparition logiciel T106 (CPGE) »), 598 consommations.
- FabInventory : 3 logiciels (VLC media player, 7-Zip…) et 601 entrées au
  catalogue (Microsoft 365 Apps for enterprise…).
- FabBoard : 6 diapositives (Missions, Timer vacances…).
- FabHome : les quatre tuiles des applications pointent sur les ports de la
  stable (`3001`, `5555`, `5000`, `5580`, `5590`).

### 6.4 Empreintes après bascule

- **Secours SSH** : arrêter la stable le temps du relevé, ou accepter les
  écarts de fonctionnement normaux ci-dessous (préférer l'arrêt si la lecture
  des bases WAL est refusée) :

  ```bash
  cd ~/fabsuite-installer
  ./fabsuite-ubuntu.sh stop --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
  python3 scripts/empreintes_bases.py relever \
      --install-dir ~/fablab-suite \
      --env-file ~/fabsuite-installer/fabsuite-ubuntu.env \
      --sortie ~/empreintes-stable-apres.json
  ./fabsuite-ubuntu.sh start --env-file ~/fabsuite-installer/fabsuite-ubuntu.env

  # Comparer avec les données du lycée relevées sur la bêta avant la bascule
  python3 scripts/empreintes_bases.py comparer \
      ~/empreintes-beta-avant.json ~/empreintes-stable-apres.json
  ```

  Attendu : `RESULTAT : aucune perte, aucun contenu modifie a tort.` (code de
  sortie 0), ou `RESULTAT : ECART detecte` avec **seulement** les écarts
  normaux ci-dessous (relevés sur la bascule réelle du 26/12/2026), sans
  aucune donnée du lycée perdue :
  - FabHome `suite_apps.url` : ports bêta remplacés par les ports stable ;
  - FabBoard `sources` (`nom` `Fabtrack`→`FabTrack`, URL, `derniere_sync`,
    `derniere_erreur`) et `sources_cache` (`data_json`, horodatages) : cache
    réécrit par la nouvelle version pour les ports de la stable ;
  - FabBoard `widgets_disponibles.nom` et `.description` : libellé
    `Fabtrack`→`FabTrack` mis à jour par le catalogue de la nouvelle version ;
  - FabInventory `audit_log` : une ligne de plus par connexion administrateur
    (le relevé se fait avant toute connexion pour l'éviter).
  Un écart sur une autre table, un nombre de lignes différent ou un fichier
  manquant/modifié est un signal d'alerte : ne pas continuer sans avoir
  comparé avec les snapshots de la section 2.

- **Si la stable a été mise à jour (§3.1) avant le relevé** : des tables ou
  colonnes ajoutées par migration sont normales et signalées `AJOUT` ; aucune
  ligne ni colonne existante ne doit manquer ou changer.

## 7. Retour arrière : revenir à l'ancienne stable

Le moyen le plus sûr est le snapshot de la section 2.1 (stable d'avant la
bascule, avec son Keycloak). La bêta, elle, n'est jamais modifiée par la
bascule : ses données restent dans `~/fablab-suite-beta`.

1. **Restaurer le snapshot dans un dossier de staging** (pas dans les données
   en service) :

   - **GUI** : vue **Sauvegardes**, **« Restaurer un snapshot »**, choisir le
     snapshot stable de la section 2.1, laisser la destination par défaut
     (`~/restore-fabsuite/<snapshot>`). Attendre « Restauration terminée ».
   - **Secours SSH** :

     ```bash
     cd ~/fabsuite-installer
     ./fabsuite-ubuntu.sh restore --snapshot ~/backup-fabsuite/suite-AAAA-MM-JJ-HHMMSS \
         --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
     ```

   Le staging se trouve dans `~/restore-fabsuite/suite-AAAA-MM-JJ-HHMMSS`,
   avec un dossier par application (`FabHome/data`, `FabHome/icons`,
   `Fabtrack/data`, `Fabtrack/uploads`, `PretGo/data`, `PretGo/uploads`,
   `FabBoard/data`, `FabBoard/uploads`, `FabInventory/data`,
   `FabSuite/keycloak`, `FabSuite/comptoir`).

2. **Arrêter la stable** :

   ```bash
   cd ~/fabsuite-installer
   ./fabsuite-ubuntu.sh stop --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
   ```

3. **Mettre l'état courant de côté et remettre les données du staging**.
   Adapter `STAGING` au dossier restauré :

   ```bash
   INSTALL_DIR=~/fablab-suite
   STAGING=~/restore-fabsuite/suite-AAAA-MM-JJ-HHMMSS
   HORO=20261226

   # Données de la stable après bascule : conservées, jamais supprimées
   for d in FabHome/data FabHome/icons Fabtrack/docker-data/data \
            Fabtrack/docker-data/uploads PretGo/docker-data/data \
            PretGo/docker-data/uploads/materiel FabBoard/docker-data/data \
            FabBoard/docker-data/uploads FabInventory/docker-data/data; do
     [ -d "$INSTALL_DIR/$d" ] && mv "$INSTALL_DIR/$d" "$INSTALL_DIR/$d.apres-bascule-$HORO"
   done

   mkdir -p "$INSTALL_DIR/FabHome" "$INSTALL_DIR/Fabtrack/docker-data" \
            "$INSTALL_DIR/PretGo/docker-data/uploads" \
            "$INSTALL_DIR/FabBoard/docker-data" "$INSTALL_DIR/FabInventory/docker-data"
   cp -a "$STAGING/FabHome/data" "$INSTALL_DIR/FabHome/data"
   cp -a "$STAGING/FabHome/icons" "$INSTALL_DIR/FabHome/icons"
   cp -a "$STAGING/Fabtrack/data" "$INSTALL_DIR/Fabtrack/docker-data/data"
   cp -a "$STAGING/Fabtrack/uploads" "$INSTALL_DIR/Fabtrack/docker-data/uploads"
   cp -a "$STAGING/PretGo/data" "$INSTALL_DIR/PretGo/docker-data/data"
   mkdir -p "$INSTALL_DIR/PretGo/docker-data/uploads/materiel"
   cp -a "$STAGING/PretGo/uploads/." "$INSTALL_DIR/PretGo/docker-data/uploads/materiel/"
   cp -a "$STAGING/FabBoard/data" "$INSTALL_DIR/FabBoard/docker-data/data"
   cp -a "$STAGING/FabBoard/uploads" "$INSTALL_DIR/FabBoard/docker-data/uploads"
   cp -a "$STAGING/FabInventory/data" "$INSTALL_DIR/FabInventory/docker-data/data"
   ```

   Les droits des dossiers restaurés sont ceux du staging ; les conteneurs
   remettent les leurs au démarrage. Ne pas restaurer `FabSuite/keycloak` :
   le Keycloak partagé n'a pas été modifié par la bascule, le remplacer
   pendant qu'il tourne est inutile et risqué. Pour un incident Keycloak,
   utiliser `./fabsuite-ubuntu.sh keycloak-restore --snapshot ...` (outil
   dédié).

4. **Redémarrer et vérifier** :

   ```bash
   cd ~/fabsuite-installer
   ./fabsuite-ubuntu.sh start --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
   ./fabsuite-ubuntu.sh status --env-file ~/fabsuite-installer/fabsuite-ubuntu.env
   python3 scripts/empreintes_bases.py relever \
       --install-dir ~/fablab-suite \
       --env-file ~/fabsuite-installer/fabsuite-ubuntu.env \
       --sortie ~/empreintes-stable-retour.json
   python3 scripts/empreintes_bases.py comparer \
       ~/empreintes-stable-avant.json ~/empreintes-stable-retour.json
   ```

   Attendu : cinq conteneurs `healthy`, connexion Keycloak OK, empreintes
   identiques à l'ancienne stable (mêmes écarts normaux FabBoard ci-dessus).

5. **Si le retour arrière échoue** : les dossiers
   `*.apres-bascule-20261226` contiennent l'état d'après bascule. Arrêter la
   stable, remettre ces dossiers à leur place (retirer le suffixe), redémarrer.
   Le dossier `~/.fabsuite-bascule/bascule-rollback/<horodatage>` gardé par
   la bascule contient aussi une copie de l'ancienne stable.

6. La bêta peut être relancée à tout moment pour retrouver son état :
   `cd ~/fablab-suite-beta && ./fabsuite_beta.sh start` (elle n'a jamais été
   modifiée). Ne pas faire cohabiter les deux canaux plus longtemps que
   nécessaire ; une seule version doit servir les utilisateurs.

## 8. Après la bascule

- Créer un snapshot stable de référence : **« Sauvegarder »** ou
  `./fabsuite-ubuntu.sh backup --env-file ~/fabsuite-installer/fabsuite-ubuntu.env`.
  Lors de la bascule du 26/12/2026, le snapshot de référence était
  `~/backup-fabsuite/suite-2026-12-26-153034` (statut `ok`, avec
  `FabSuite-keycloak.tgz`) ; celui d'avant bascule, utilisé pour le retour
  arrière, était `~/backup-fabsuite/suite-2026-12-26-143600`.
- Vérifier les snapshots : **« Vérifier les snapshots »** ou
  `./fabsuite-ubuntu.sh verify --all`.
- Laisser la bêta arrêtée, sans supprimer `~/fablab-suite-beta` ni
  `~/backup-fabsuite-beta` (rollback possible).
- La copie hors-site (bouton **« Récupérer la dernière sauvegarde »**) prend
  le dernier snapshot stable valide, désormais celui de la nouvelle stable.

## 9. Résultat de la répétition à blanc du 24/12/2026

- Copie des données du lycée (export du 21/12/2026), vrais conteneurs Docker
  du dépôt, vrai Keycloak 26 isolé (port 18080, realm `fabsuite`).
- Bascule bêta → stable : d'abord **échec** au contrôle final (FabInventory
  cru injoignable à cause du 401 sur son manifeste) avec retour arrière
  automatique réussi et données de la stable restaurées à l'identique. Après
  correctif (sonde `/admin/login`), bascule réussie : cinq conteneurs sains,
  cinq connexions OIDC réelles, compteurs du lycée présents, empreintes
  identiques à la bêta (hors cache FabBoard et ligne `audit_log` de connexion).
- Retour arrière par snapshot : ancienne stable restaurée, empreintes
  identiques à l'ancienne stable (hors cache FabBoard au démarrage).
- Bascule inverse stable → bêta : réussie avec le même module.
- Installation neuve avec Keycloak : cinq bases créées à partir de zéro,
  cinq conteneurs sains, cinq connexions OIDC réelles avec le compte partagé,
  FabTrack ouvre `/setup` comme attendu au premier démarrage.
- Export Keycloak : GET répondait 404 (`realm-export.json` absent), POST
  répond 200 et écrit le fichier.

### Répétition locale des correctifs du 26/12/2026

- Copies locales des données du lycée, conteneurs Docker isolés (ports
  `151xx`/`152xx`), réutilisant un Keycloak local sans le modifier, OIDC
  désactivé pour cette répétition.
- Bascule bêta → stable lancée avec la stable arrêtée : la bascule a démarré
  la stable pour sa sauvegarde, validé les deux snapshots, copié les données
  par conteneur monté, puis redémarré la stable. Cinq applications saines,
  106 tables identiques à la bêta, fichier en plus dans les uploads de la
  stable conservé et signalé dans `avertissements` sans annuler la bascule.

### Bascule réelle du 26/12/2026 (servlefchr)

- Bascule bêta → stable réussie avec le module corrigé, marqueur
  `~/fabsuite-active-channel` = `stable`, stable `main` `d920bcf`, cinq
  conteneurs sains sur le démon snap, Keycloak et sa base sur le même démon,
  cinq redirections `/oidc/login` vers `https://keycloak.mawheart.fr`.
- Contrôles : PretGo 3 781 personnes / 509 prêts, FabTrack 74 classes /
  212 missions / 598 consommations, FabInventory 3 logiciels / 601 catalogue,
  FabBoard 6 diapositives, FabHome 4 tuiles ; empreintes identiques à la bêta
  (hors écarts normaux de la section 6.4). Snapshot de référence
  `suite-2026-12-26-153034` (`ok`, 7 snapshots vérifiés `ok`), avant bascule
  `suite-2026-12-26-143600`.
- Quatre défauts rencontrés puis corrigés dans le lanceur/la bascule :
  1. sauvegarde automatique refusée quand la stable était arrêtée ;
  2. copie hôte refusée par les fichiers `0600` et dossiers des conteneurs
     (`copystat`, `Permission denied`) ;
  3. `start` depuis l'arrêt complet retombait sur le démon Docker système au
     lieu du démon snap ;
  4. contrôle des uploads refusé par des fichiers présents dans la stable et
     pas dans la bêta.
  Les corrections sont couvertes par les tests unitaires de `tests/test_bascule.py`
  et `tests/test_beta_channel.py` ; la répétition sur copies locales est
  décrite dans le compte rendu de la PR.
