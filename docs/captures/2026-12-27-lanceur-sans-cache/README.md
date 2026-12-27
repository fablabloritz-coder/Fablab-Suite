# Lanceur sans cache local — 27/12/2026

Captures réelles de la fenêtre du lanceur sur le PC Windows de Steven.

- `avant-vraie-fenetre.png` : vraie fenêtre ouverte avant le correctif v2.70.
  L'en-tête affiche l'interface v2.69 servie par l'ancien cache du lanceur
  (« Interface 2.69 utilisée · stable (cache du lanceur) »).
- `apres-vraie-fenetre.png` : vraie fenêtre ouverte avec le raccourci réparé
  après v2.70. L'interface est téléchargée à chaque lancement depuis le canal
  installé ; l'en-tête affiche « Interface 2.70 utilisée · stable (téléchargée
  à chaque lancement) » et aucun dossier `FabSuite\ssh-gui` ni
  `FabSuite\workspace` ne subsiste.

## Retour réel du 27/12 à 13:31 — ancien raccourci épinglé de la barre des tâches

- `diagnostic-1331-fenetre-268.png` : fenêtre réellement ouverte à 13:29 après
  un clic sur l'ancien raccourci épinglé de la barre des tâches
  (`%APPDATA%\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\FabLab Suite.lnk`,
  daté du 20/12). Ce raccourci oublié lors du premier nettoyage lançait encore
  `beta/run_fabsuite_ssh.ps1` avec `-Branch beta` ; l'ancien script a recréé
  `FabSuite\ssh-gui` (cache v2.68 bêta, schéma 66) et `FabSuite\workspace`.
  Le raccourci du Bureau était déjà correct : c'était bien un autre fichier
  `.lnk` qui était lancé.
- `apres-correction-raccourci-barre-taches.png` : vraie fenêtre ouverte en
  cliquant sur le raccourci de la barre des tâches réécrit (canal stable,
  branche `main`, repli secours hors ligne) ; en-tête « interface v2.70 ·
  stable » et « Interface 2.70 utilisée · stable (téléchargée à chaque
  lancement). » ; aucun dossier `ssh-gui` ni `workspace` et aucun temporaire
  restant après fermeture.
- `apres-correction-raccourci-bureau.png` : même contrôle avec le raccourci du
  Bureau réécrit ; même en-tête v2.70 stable et même nettoyage observé.
- L'ancien raccourci épinglé est sauvegardé dans
  `E:\Fablab-suite\artifacts\sauvegarde-pc-lanceur-20261227\raccourcis\FabLab Suite (barre des taches, 2026-12-20).lnk`.
