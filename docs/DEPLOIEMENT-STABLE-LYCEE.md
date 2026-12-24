# Déployer la nouvelle stable au lycée (reprise des données de la bêta)

Ce guide prépare la bascule de `servlefchr` vers la nouvelle version stable
(`main`), avec les données du lycée actuellement sur la bêta (dernier état :
export du 21/12/2026). Il est écrit pour être déroulé le jour J sans hésiter.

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
> affichée sur FabHome : la nouvelle stable attendue porte les versions
> `fabhome 1.56.2`, `fabtrack 2.33.0`, `pretgo 1.40.0`, `fabboard 3.43.0`,
> `fabinventory 2.25.0` (ou plus récent si le correctif de bascule ci-dessous
> a été livré).

### 3.2 Arrêter proprement les deux versions et relever les empreintes

- **Secours SSH** :

  ```bash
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

- **Relancer la bêta** avant la bascule par le GUI : le bouton
  « Revenir à la stable » n'apparaît que si le centre de contrôle voit des
  conteneurs bêta en marche (sinon il croit que la stable est déjà active et
  refuse la bascule). La bascule s'occupe ensuite de l'arrêter :

  ```bash
  cd ~/fablab-suite-beta && ./fabsuite_beta.sh start
  ```

  Ce redémarrage est inutile si vous utilisez la commande de secours de la
  section 4.1.

## 4. Reprendre les données de la bêta dans la stable

### 4.1 Bascule officielle (recommandée)

- **GUI** : mode simple, choisir la carte **STABLE** (la bêta est active),
  puis **« Revenir à la stable »** et confirmer. Le centre de contrôle :
  1. sauvegarde automatiquement les deux versions ;
  2. arrête la bêta et la stable ;
  3. copie les bases SQLite (par sauvegarde SQLite, sans fichier WAL brut),
     les uploads et les icônes de la bêta vers la stable, et réécrit les URL
     des tuiles FabHome vers les ports de la stable ;
  4. démarre la stable et contrôle les cinq applications ;
  5. en cas de refus ou d'échec de contrôle, remet les données de la stable
     d'avant, relance la bêta et affiche la cause. Aucune donnée n'est perdue.

  Ne pas cliquer sur « Revenir au stable » de la vue **Canal beta**
  (section 1).

- **Secours SSH** (même module, avec les chemins de `servlefchr`) :

  ```bash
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
  données intactes.

> **Correctif important vérifié en répétition** : avant le correctif livré
> avec ce guide, le contrôle de fin de bascule croyait FabInventory
> injoignable (son manifeste répond 401 sans session) et annulait **toujours**
> la bascule. Ce correctif (sonde `/admin/login` pour FabInventory, et export
> du realm Keycloak en `POST`) doit être présent dans `main` avant le jour J :
> sans lui, « Revenir à la stable » échoue et revient à la bêta. Vérifier avec
> `grep -n "SONDES_PUBLIQUES" ~/fabsuite-installer/fabsuite_bascule.py` et
> `grep -n "partial-export" ~/fabsuite-installer/fabsuite_keycloak.py` :
> la première commande doit trouver `SONDES_PUBLIQUES`, la seconde doit
> afficher `"POST"` avant `partial-export`. Sinon, mettre `main` à jour et
> refaire la section 3.1.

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
`cd ~/fabsuite-installer && ./fabsuite-ubuntu.sh start --env-file ~/fabsuite-installer/fabsuite-ubuntu.env`.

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
`fabsuite` (bouton « Se connecter avec FabDesk (Keycloak) ») :

- FabHome `http://servlefchr:3001`
- FabTrack `http://servlefchr:5555`
- PretGo `http://servlefchr:5000`
- FabBoard `http://servlefchr:5580`
- FabInventory `http://servlefchr:5590`

Vérifier aussi que `http://servlefchr:3001/api/fabsuite/health` (ou l'API de
santé de chaque application) répond en mode `sso`. Une connexion qui revient
sur l'ancienne adresse ou une erreur `redirect_uri` se règle par la section 5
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

  Attendu : `RESULTAT : aucune perte, aucun contenu modifie a tort.`
  (code de sortie 0). Les seuls écarts normaux après démarrage et connexion
  sont :
  - FabBoard `sources` et `sources_cache` : URLs et horodatages de cache
    réécrits pour les ports de la stable ;
  - FabInventory `audit_log` : une ligne de plus par connexion administrateur
    (le relevé se fait avant toute connexion pour l'éviter).
  Un écart sur une autre table est un signal d'alerte : ne pas continuer sans
  avoir comparé avec les snapshots de la section 2.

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
