# Validation à la maison

Fiche de contrôle pour Steven, à faire dans l'ordre, depuis le lanceur.
Aucune commande à taper : tout se fait par un bouton, un écran ou un onglet.
Coche chaque point. Ne lance pas de sauvegarde ni de bascule en même temps.

## 0. Retrouver cette fiche

- Sur le Bureau du PC, double-clique sur le raccourci **Validation FabLab Suite**.
- **Ce qui doit être vu** : une fenêtre Explorateur s'ouvre sur le dossier
  `docs` du dépôt FabLab Suite (`E:\Fablab-suite\repo\docs`) et le fichier
  `VALIDATION-MAISON.md` apparaît dans la liste avec les autres documents.
- **Si ce n'est pas le cas** : ouvre l'Explorateur Windows et va dans
  `E:\Fablab-suite\repo\docs`. Le raccourci ne modifie rien ; le raccourci
  **FabLab Suite** du Bureau reste celui du lanceur.

## 1. Lancer le lanceur et vérifier la version

- Ferme toutes les fenêtres du lanceur déjà ouvertes (fenêtre « FabSuite
  Installer » et console « FabLab Suite »), puis ouvre le lanceur par le
  raccourci du Bureau (ou l'icône épinglée de la barre des tâches, réparée en
  même temps) et connecte-le au serveur si demandé.
- En mode simple, regarde le bloc « Version active en ce moment » et les
  cartes « STABLE » et « BÊTA ». En mode avancé, regarde le badge de version
  dans la barre latérale et l'onglet « Installation ».
- **Ce qui doit être vu** : le lanceur s'ouvre, le canal actif est « stable »,
  la version du serveur est lue, et elle correspond à la version publiée (ou la
  mise à jour est proposée clairement). En haut du lanceur, la ligne indique
  « interface v2.72 · stable », et le message de version précise
  « Interface 2.72 utilisée · stable (téléchargée à chaque lancement) ».
  Il n'y a plus de cache local : chaque lancement retélécharge l'interface du
  canal installé. La carte « Santé » est verte.
- **Si l'en-tête indique bêta ou une ancienne version** : vérifie d'abord que
  tu as fermé toutes les fenêtres du lanceur, puis clique sur « Réparer le
  raccourci » (il répare aussi le raccourci épinglé de la barre des tâches et
  du menu Démarrer s'il existe), ferme le lanceur et rouvre-le. Il n'y a plus
  de bouton « Réparer le cache » : le lanceur télécharge toujours la bonne
  interface.
- **S'il n'y a pas de réseau** : le lanceur affiche « Pas de réseau : interface
  locale X utilisée · stable (non vérifiée) » et s'ouvre quand même avec le
  secours hors ligne. Reconnecte le PC à Internet puis relance le raccourci
  pour vérifier la dernière version ; ne te fie pas à ce numéro hors ligne.
  S'il n'y a jamais eu de lancement en ligne, il affiche une erreur claire et
  demande de se connecter à Internet.
- **Si ce n'est pas le cas** : clique sur « Rafraîchir ». Si une version plus
  récente est publiée, clique sur « Mettre à jour la suite » et attends la fin.
  Si le lanceur ne s'ouvre pas, ferme-le et relance-le.

## 2. Ouvrir les cinq applications et se connecter par Keycloak

- Ouvre FabHome, FabTrack, PretGo, FabBoard et FabInventory avec leur bouton
  « Ouvrir » (ou leurs tuiles du lanceur).
- Déconnecte-toi si une session est déjà ouverte, puis reconnecte-toi.
- **Ce qui doit être vu** : les cinq applications s'ouvrent, la page de
  connexion Keycloak apparaît, la connexion réussit et chaque application
  affiche ses données habituelles. La page Keycloak est la même pour les cinq.
- **Si ce n'est pas le cas** : vérifie dans la vue « Santé » que les cinq
  applications et Keycloak sont verts. Si une application affiche une erreur,
  ouvre la vue « Entretien » puis la carte « Outils », clique sur « Journaux »
  pour voir le journal de l'application. Si Keycloak refuse la connexion,
  vérifie la vue « Connexion » (ou le raccourci « Connexion et comptes » de
  l'écran « Santé »).

## 3. Vérifier la carte Outils et ses descriptions

- Va dans la barre latérale « Entretien » (écran « Entretien et espace »),
  puis dans le bloc « Outils de diagnostic », carte « 🛠️ Outils ».
- Regarde les cinq outils : GlitchTip, Dozzle, Beszel, Diun et Healthchecks.
- **Ce qui doit être vu** : chaque outil affiche son nom, son état, sa
  version, sa mémoire et une description courte et compréhensible :
  - GlitchTip : remonte les erreurs des applications ;
  - Dozzle : affiche les journaux des conteneurs ;
  - Beszel : montre la mémoire, le processeur et le disque en direct ;
  - Diun : prévient quand une image a une nouvelle version ;
  - Healthchecks : surveille les tâches prévues (sauvegarde et reboot).
- **Si ce n'est pas le cas** : clique sur « Rafraîchir ». Si un outil est
  arrêté, ouvre la vue « Entretien » et utilise le bouton « Redémarrer » de
  cet outil. Une description vide ou bizarre doit être signalée.
- Pour chaque outil avec un compte (GlitchTip, Dozzle, Beszel, Healthchecks),
  clique sur le bouton **Identifiants** à côté d'**Ouvrir**.
- **Ce qui doit être vu** : le panneau affiche l'adresse, l'identifiant, le
  bouton « Copier l'identifiant », le mot de passe masqué avec « Afficher le
  mot de passe » et « Copier le mot de passe », et la date de création. Le mot
  de passe n'apparaît qu'après le clic sur « Afficher le mot de passe ». Diun
  n'a pas de bouton Identifiants (pas de page web ni de compte).
- **Modifier un mot de passe (même endroit)** : pour GlitchTip, Dozzle,
  Beszel et Healthchecks, le bouton « Réinitialiser le mot de passe <outil> »
  est à côté d'« Identifiants ». Un clic demande confirmation ; après
  confirmation, le nouveau mot de passe s'affiche une seule fois dans la ligne
  (avec « Copier le mot de passe » et « Fermer ») et il est aussi enregistré
  dans les identifiants et dans le registre. Si un outil n'a pas de méthode
  possible, le bouton est grisé et la raison est écrite à côté. Diun n'a pas de
  bouton de réinitialisation (pas de compte).
- **Ce qui doit être vu** : après « Confirmer », le bloc « Nouveau mot de passe
  de <outil> » montre l'identifiant, le mot de passe en clair, « Copier le mot
  de passe » et « Fermer » ; « Fermer » retire le bloc. Le mot de passe n'est
  jamais écrit dans le bandeau de statut. Le bouton Identifiants permet de le
  retrouver plus tard.
- **Si ce n'est pas le cas** : ne relance pas l'opération et ne recopie pas le
  mot de passe dans un message ; signale le nom de l'outil et le message
  affiché.
- **Si ce n'est pas le cas** : clique sur « Rafraîchir ». Si le panneau dit
  qu'aucun identifiant n'est enregistré, le fichier
  `~/fabsuite-installer/outils-entretien.json` est absent ou illisible :
  signale-le sans recopier aucun mot de passe.

## 4. Vérifier que GlitchTip reçoit une erreur

- Dans la carte « 🛠️ Outils », clique sur « Ouvrir » pour GlitchTip.
- Si besoin, clique sur **Identifiants** et connecte-toi avec le compte dédié
  `admin@fabsuite.local` (le mot de passe s'affiche ou se copie depuis ce
  panneau). Ton compte personnel reste actif à côté. Ouvre ensuite le projet
  `fabhome` (les cinq projets sont `fabhome`, `fabtrack`, `pretgo`, `fabboard`
  et `fabinventory`).
- Il n'y a pas de bouton dans le lanceur pour déclencher une nouvelle erreur :
  ce contrôle vérifie la réception déjà prouvée côté serveur.
- **Ce qui doit être vu** : le projet `fabhome` montre au moins un événement
  de test récent, avec le titre qui commence par « RuntimeError:
  Verification filtre durci GlitchTip fabhome ». Un événement « Verification
  technique GlitchTip fabhome » peut aussi être présent. Les données
  personnelles sont remplacées par `[filtré]`.
- **Si ce n'est pas le cas** : vérifie que la date de l'événement est bien
  affichée dans le bon projet. Si aucun événement n'apparaît, ouvre les
  journaux de l'application concernée dans la carte Outils et signale-le :
  la réception a déjà été prouvée côté serveur, mais pas encore avec ton
  compte à toi.

## 5. Vérifier Dozzle et les journaux

- Dans la carte « 🛠️ Outils », clique sur « Ouvrir » pour Dozzle.
- Choisis un conteneur, par exemple `fabhome` ou `fabtrack`.
- **Ce qui doit être vu** : les journaux défilent en clair, avec la date et
  l'heure, sans page vide ni erreur de connexion.
- **Si ce n'est pas le cas** : reviens dans la carte Outils et clique sur
  « Journaux » pour l'application choisie. Si Dozzle est arrêté, clique sur
  « Redémarrer » dans sa ligne.

## 6. Vérifier Healthchecks et son alerte

- Dans la carte « 🛠️ Outils », clique sur « Ouvrir » pour Healthchecks.
- **Ce qui doit être vu** : les contrôles « Espace disque », « Sauvegarde »
  et « Reboot hebdo » sont verts et affichent une date récente. « Reboot
  hebdo » montre le dernier ping du dimanche matin.
- Pour l'alerte : reviens dans le lanceur, ouvre la vue « Alertes » dans la
  barre latérale, carte « Alertes et acquittement », puis clique sur
  « Tester l'alerte ».
- **Ce qui doit être vu** : une confirmation s'affiche et un message de test
  arrive réellement sur le canal enregistré (webhook ou e-mail). Le message
  ne modifie ni les données ni les sauvegardes.
- **Si ce n'est pas le cas** : si un contrôle Healthchecks est rouge, ouvre
  le contrôle pour lire son journal et vérifie que le service concerné
  tourne. Si le test d'alerte échoue, clique sur « Configurer les alertes »,
  vérifie l'adresse ou l'e-mail, enregistre, puis relance « Tester l'alerte ».

## 7. Vérifier Beszel

- Dans la carte « 🛠️ Outils », clique sur « Ouvrir » pour Beszel.
- Ouvre la liste des systèmes puis le serveur.
- **Ce qui doit être vu** : le serveur apparaît en ligne, avec des courbes
  récentes pour le processeur, la mémoire et le disque. Les valeurs ne sont
  pas figées.
- **Si ce n'est pas le cas** : vérifie que Beszel est démarré dans la carte
  Outils (bouton « Redémarrer » si besoin), puis rafraîchis la page. Si le
  serveur reste hors ligne, vérifie que l'agent Beszel tourne dans Dozzle.

## 8. Vérifier la sauvegarde et son bouton

- En mode simple : utilise le bouton « ↧ Sauvegarder ».
  En mode avancé : va dans « Sauvegardes », clique sur « État sauvegarde »,
  puis sur « 💾 Sauvegarder ».
- Lis le message de confirmation et attends la fin (cela peut prendre
  plusieurs minutes). Ne clique pas deux fois.
- **Ce qui doit être vu** : « Sauvegarde planifiée » indique que la
  planification est active avec une prochaine date ; après le bouton, une
  nouvelle sauvegarde datée (snapshot) apparaît, avec un état de succès et
  sans erreur. Le bouton « 💾 Sauvegarder les comptes » (Keycloak) peut être
  lancé de la même façon : il doit finir sans erreur.
- **Si ce n'est pas le cas** : ouvre la vue « Journal » et regarde la
  dernière ligne de sauvegarde. Relance le bouton une seule fois si l'échec
  est ancien. Si l'erreur revient, ne supprime aucune sauvegarde et signale
  le message affiché.

## 9. Vérifier la bascule stable / bêta

- Fais ce test après une sauvegarde réussie.
- En mode simple : dans la section « Changer de version active », clique sur
  « Basculer sur la bêta » et confirme.
- En mode avancé : ouvre l'onglet « 🧪 Bêta », clique sur « Changer de version
  dans le mode simple », puis utilise le bouton « Basculer sur la bêta ».
- Attends la fin sans fermer le lanceur : la stable est sauvegardée, arrêtée
  et conservée, les données sont copiées vers la bêta, puis la bêta démarre.
- **Ce qui doit être vu** : le canal affiché devient « bêta », les cinq
  applications s'ouvrent sur la bêta et les données sont bien là. Le bouton
  devient « Revenir à la stable ». Clique dessus, confirme et attends : la
  stable redémarre avec ses données intactes et le canal redevient « stable ».
- **Si ce n'est pas le cas** : ne force rien et ne supprime pas les dossiers
  bêta. Ouvre la vue « Journal » et note l'étape qui a échoué. Le dossier
  `~/fablab-suite-beta` et `~/.fabsuite-bascule` sont conservés pour revenir
  en arrière.

## Ce qui n'est pas encore prouvé (à vérifier ou laissé de côté)

- **Ping du reboot de dimanche** : Healthchecks montre un dernier ping pour
  « Reboot hebdo » le 27/12 à 02:02 UTC (2 pings enregistrés), mais il faut le
  confirmer à l'écran dans Healthchecks. L'alerte en cas de ping absent n'a
  pas encore été testée en vrai.
- **Connexion réelle du compte GlitchTip dédié** : la présence du compte
  `admin@fabsuite.local` (superuser, role owner, 5 projets) et son mot de passe
  sont vérifiés côté serveur ; la connexion dans la page web GlitchTip depuis
  ton navigateur reste à faire.
- **Connexion réelle depuis les boutons Identifiants** : les comptes Dozzle,
  Beszel et Healthchecks sont relus depuis leurs fichiers 600 et Beszel a été
  vérifié par son API ; la connexion dans chaque page web depuis le panneau
  Identifiants reste à confirmer.
- **Alertes et bascule en vrai** : le test d'alerte et la bascule stable/bêta
  n'ont pas été rejoués pendant ce nettoyage (aucun conteneur redémarré).
- **Laissé de côté volontairement** : `~/fablab-suite-beta` (bêta installée,
  nécessaire pour la bascule), `~/backup-fabsuite-beta` (sauvegardes bêta),
  `~/.fabsuite-bascule` (point de retour de la dernière bascule) et les
  sauvegardes actives. Le cache de construction Docker (17,78 Go de
  références, partagées avec les images) a été élagué : environ 93 Mo de
  disque gagnés, aucune image utilisée supprimée.
- Les anciens fichiers de configuration sont dans `~/backups-env/` et les
  anciens dossiers de test ou de restauration dans
  `~/archives-nettoyage-20261227/`.
