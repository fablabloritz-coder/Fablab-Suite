# Runbook — Restauration d'un snapshot

Procedure de reprise apres incident. La restauration du GUI ecrit toujours
dans un dossier de staging : elle ne remplace jamais les donnees en service.

## 1. Choisir le snapshot

- Dans la carte « Sauvegarde & restauration », cliquer « Restaurer un snapshot ».
- Le dialogue ne propose que les snapshots valides et affiche la date, les
  volumes et leur taille decompressee.
- Verifier l'age affiche dans « Dernier snapshot valide » : un snapshot ancien
  peut ne pas contenir les dernieres donnees.

## 2. Choisir la destination

- Laisser vide pour le staging par defaut du helper
  (`${FABSUITE_RESTORE_DIR:-$HOME/restore-fabsuite}/<snapshot>`).
- Sinon, saisir un chemin absolu, vide, sous le HOME ou un volume dedie.
  Le GUI refuse `/`, les remontees `..` et le HOME lui-meme.
- Ne jamais pointer vers un dossier de donnees applicatif.

## 3. Restaurer et verifier

1. Lancer la restauration ; attendre l'alerte « Restauration terminee ».
2. Sur le serveur, controler le staging :

   ```bash
   SNAPSHOT=~/restore-fabsuite/suite-AAAA-MM-JJ-HHMMSS
   find "$SNAPSHOT" -maxdepth 3 -type f -printf '%P %s\n'
   ```

3. Le module revalide l'integrite SQLite apres extraction ; une alerte
   « integrite SQLite KO » impose de changer de snapshot.
4. Verifier la coherence applicative : `sqlite3 <base> 'PRAGMA integrity_check;'`
   et presence des uploads attendus.

## 4. Basculer les donnees

1. Arreter la suite : `./fabsuite-ubuntu.sh stop`.
2. Sauvegarder l'etat courant avant ecrasement :
   `mv "$INSTALL_DIR/Fabtrack/docker-data/data" "$INSTALL_DIR/Fabtrack/docker-data/data.avant-restauration"`.
3. Copier les volumes du staging vers leurs chemins de donnees, avec les
   memes droits que l'original.
4. Redemarrer : `./fabsuite-ubuntu.sh start`.
5. Verifier l'application (connexion, donnees recentes, uploads).

## 5. Retour arriere

Si l'application ne demarre pas ou si les donnees sont incoherentes :

1. Arreter la suite.
2. Renommer les dossiers restaures et remettre les dossiers
   `*.avant-restauration` a leur place.
3. Redemarrer et verifier.
4. Conserver le staging et les anciens dossiers jusqu'a validation complete.

## 6. Clore

- Verifier qu'un nouveau backup planifie reussit apres la reprise.
- Mettre a jour le journal d'incident avec le snapshot utilise, la duree et
  les ecarts constates.

## 7. Base SQLite WAL refusee par l'hote

Le service de sauvegarde tourne sous l'utilisateur operateur (`steven`), alors
que les bases et leurs fichiers `-wal`/`-shm` appartiennent a l'utilisateur
`app` du conteneur (souvent uid 100 / gid 101 sur le serveur). Une lecture
hote peut donc echouer avec `attempt to write a readonly database`.

- Le module tente d'abord `PRAGMA integrity_check` sur une copie hote.
- Si l'ouverture WAL est refusee, il execute le snapshot SQLite dans le
  conteneur avec l'identite privilegiee du conteneur (`docker exec --user
  0:0`, lecture seule), sur un temporaire du volume supprime aussitot, puis
  recupere le fichier verifie cote hote. Le WAL est inclus ; aucune copie
  brute n'est validee. Le proprietaire du dossier hote n'est pas utilise :
  il peut differer de celui des fichiers 0600 (dossier uid 1000, fichiers
  uid 100). Aucun `chmod`, aucun `chown`, aucun sudo cote hote.
- Si le conteneur est arrete ou si le dossier de la base n'est pas accessible
  en ecriture dans le conteneur, le snapshot est refuse avec le nom de la
  base, du conteneur et du dossier. Dans le GUI : **Status** pour verifier le
  conteneur, **Relancer la suite** s'il est arrete, puis **Sauvegarder**.
- Une lecture `mode=ro` sur l'hote peut elle-meme creer un `-shm` et un `-wal`
  vide appartenant a l'operateur : SQLite ne peut plus les ecrire ensuite sous
  l'utilisateur `app`. Le module supprime uniquement les compagnons qu'il a
  crees, qui lui appartiennent et dont le WAL est vide ; les `-wal`/`-shm`
  actifs de l'application sont conserves. Les controles d'integrite des copies
  autonomes (snapshot et restauration) utilisent `immutable=1` et ne creent
  donc aucun compagnon.
- Apres une sauvegarde, verifier qu'une ecriture applicative fonctionne encore
  (par exemple un changement de theme FabHome) et qu'aucun `-wal`/`-shm`
  n'appartient a l'operateur dans les dossiers de donnees.

Un snapshot produit avant ce correctif peut etre valide mais ne pas contenir
les dernieres transactions WAL : creer un snapshot frais apres la mise a jour.

## 8. Cleanup Docker prudent

`cleanup-safe` sert uniquement a retirer les conteneurs FabSuite nommes avant
une remise a zero. Il ne remplace pas une sauvegarde manuelle et ne nettoie ni
les volumes, ni les donnees, ni les images, ni les reseaux.

1. Depuis le GUI, cliquer « Cleanup Docker » et lire la confirmation : elle
   indique le snapshot verifie et la liste exacte des conteneurs.
2. En CLI, lancer explicitement :

   ```bash
   ./fabsuite-ubuntu.sh cleanup-safe --confirm
   ```

   Sans `--confirm`, le helper refuse l'action.
3. Le helper cree d'abord un snapshot complet avec `suite_backup.py` et verifie
   `snapshot.ok` ainsi que l'integrite SQLite. La rotation de sauvegarde est
   desactivee pour ce snapshot : les snapshots existants et les copies
   hors-site sont conserves. Si le snapshot echoue, le helper s'arrete sans
   supprimer aucun conteneur.
4. Il supprime ensuite uniquement `fabhome`, `fabtrack`, `pretgo`, `fabboard`
   et `fabinventory`. Aucun conteneur n'est selectionne par port, aucun
   processus n'est tue par port, et aucune image, volume, donnee ou reseau
   n'est supprime.
5. Si un port reste occupe par un processus etranger, l'identifier et l'arreter
   manuellement ; ne pas contourner le helper avec un `kill` global.
6. Relancer `install` ou `update` pour redemarrer la suite.
7. Apres une mise a jour qui change la facon dont les bases sont sauvegardees
   (par exemple l'inclusion du journal WAL), creer un snapshot frais avec
   `./fabsuite-ubuntu.sh backup` avant de reprendre l'exploitation. Les
   snapshots anterieurs restent valides, mais seul un snapshot posterieur au
   deploiement garantit que les transactions encore dans le WAL sont couvertes.

## 9. « unknown argument » : helper distant trop ancien

Le GUI et le helper evoluent separement : un lanceur mis a jour peut appeler
une commande (`quarantine --inventory`, par exemple) que la copie presente sur
le serveur ne connait pas encore.

1. Ne rien taper sur le serveur : dans le GUI, la mise de cote et la
   verification detectent `unknown argument` / `MISE A JOUR REQUISE`, envoient
   elles-memes `fabsuite-ubuntu.sh` et `suite_backup.py`, puis relancent
   l'action une seule fois.
2. Si le message revient, cliquer « ↑ Upload fichiers ». Le GUI reapplique
   `chmod +x` et les fins de ligne, puis relance.
3. Si la copie distante reste ancienne, cliquer « Mettre a jour » : le helper
   fait un snapshot verifie avant de reprendre le depot et de reconstruire.
4. La ligne technique du serveur est dans le journal du GUI, jamais dans la
   boite de dialogue.

## 10. Copie hors-site tiree par le poste Windows

Le serveur du lycee n'a pas de cible externe : c'est le poste de l'operateur
qui se connecte et recopie, en lecture seule. Rien n'est pousse ni modifie sur
le serveur.

1. Onglet « Serveur SSH » : se connecter, puis dans la carte « Copie hors-site
   (ce poste) », cliquer sur « Choisir un dossier… » (disque USB, dossier
   OneDrive/Nextcloud synchronise ou NAS monte). Le dossier est memorise.
2. Cliquer sur « Récupérer la dernière sauvegarde » : le GUI choisit le
   dernier snapshot **valide**, le copie dans
   `<dossier>/FabSuite-copies/<snapshot>`, verifie les tailles et les
   empreintes SHA-256 du manifeste, du marqueur et des archives, puis
   affiche nom, date, taille, destination, duree et resultat du controle.
3. Regler l'heure proposee, puis cliquer sur « Activer la copie automatique ».
   Windows cree une tache quotidienne qui rattrape l'heure manquee au
   redemarrage et lance `pythonw.exe fabsuite_ssh_gui.py --pull-backup` sans
   fenetre. Le nom du serveur et l'utilisateur sont enregistres sur le poste
   (necessaires a la tache), et le mot de passe SSH est chiffre par DPAPI, lie
   au compte Windows. « Désactiver » efface cette connexion.
4. La ligne « Dernière copie hors-site » et le controle « Copie hors-site » de
   la carte Sante distinguent explicitement deux choses : le serveur
   sauvegarde (snapshot local) et une copie existe hors du serveur. Vert
   < 7 jours, orange au-dela ou sans aucune copie. Cet avertissement ne bloque
   ni la mise a jour ni l'installation : seule la securite des donnees bloque.
5. Conservation : seules les copies du sous-dossier `FabSuite-copies` sont
   concernees, 7 au maximum, et jamais la plus recente. Aucun fichier du
   serveur n'est supprime ni deplace.
6. « Désactiver » supprime la tache Windows et efface la connexion
   enregistree ; les copies deja faites restent sur le disque. La copie
   manuelle reste disponible et n'a besoin d'aucun secret enregistre.
7. Serveur eteint ou hors du reseau du lycee : la tache se termine proprement,
   ecrit un etat lisible (visible dans la ligne du voyant) et reessaie le
   lendemain. Aucune fenetre d'erreur ne bloque le poste.
