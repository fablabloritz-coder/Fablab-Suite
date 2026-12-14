# Quand la suite tombe : ce que voit l'utilisateur

Ce document décrit neuf pannes pendant une installation ou une mise à jour.
Pour chacune : ce qui se passe à l'écran, ce que la personne doit faire, et la
commande exacte pour la reproduire sur un vrai serveur de test.

Règle commune : la suite ne reste jamais muette, ne montre jamais une trace
Python, ne supprime aucune donnée et ne répète pas une réparation en boucle.
Chaque message dit la cause en une phrase, puis propose une action cliquable.
Le bouton **Revérifier** relit l'état sans rejouer la réparation.

## Le seul écran qui change : une réparation déjà tentée

Avant, un problème épuisé sans ligne de commande ne laissait que le mode
avancé. Maintenant, **Revérifier** relit l'état sans rejouer la réparation.

![Avant : seulement le mode avancé](captures/gui-mode-simple/avant-reparation-epuisee-1440.png)

![Après : Revérifier puis le mode avancé](captures/gui-mode-simple/apres-reparation-epuisee-1440.png)

## 1. Le moteur des applications s'arrête pendant l'installation

**À l'écran.** « Un port nécessaire est déjà utilisé par un autre programme »
ou « Le moteur des applications ne répond pas ». L'étape en cours reste
affichée, jamais « C'est prêt ».

**Que faire.** Attendre la fin du démarrage du moteur, puis **Revérifier**.
Si le port est occupé, le mode avancé propose de changer le port. Rien n'est
supprimé.

**Reproduire.**

```bash
sudo systemctl stop docker
# lancer l'installation depuis le centre de contrôle, puis :
sudo systemctl start docker
```

## 2. Le réseau du serveur tombe pendant que le poste travaille

**À l'écran.** « La connexion au serveur a été coupée. » L'action propose de
vérifier le réseau et de se reconnecter. Aucun faux succès n'est affiché.

**Que faire.** Rétablir le réseau, cliquer sur **Connecter**, puis
**Revérifier**. L'installation peut être relancée : elle repart proprement.

**Reproduire.** Couper l'interface du serveur pendant l'étape « On envoie les
fichiers » :

```bash
ip route get 1.1.1.1 | awk '{print $5; exit}'   # nom de l'interface
sudo ip link set <interface> down
sleep 20
sudo ip link set <interface> up
```

## 3. Le disque se remplit à la fin de l'installation

**À l'écran.** « Le disque du serveur est plein : l'écriture s'est arrêtée. »
L'action renvoie au mode avancé, onglet **Nettoyage**. Aucune donnée n'est
supprimée automatiquement.

**Que faire.** Libérer de la place, puis **Revérifier**. Le helper refuse
d'écrire et s'arrête avant de laisser une installation à moitié posée.

**Reproduire.** Remplir le disque juste avant l'étape d'écriture :

```bash
df -h /
sudo fallocate -l 50G /tmp/remplissage-disque || true
# lancer l'installation, constater le message, puis :
sudo rm -f /tmp/remplissage-disque
```

## 4. Le serveur redémarre brutalement en pleine opération

**À l'écran.** Au retour, la vérification ne dit pas « C'est prêt ». Le bandeau
signale une connexion coupée ou une étape interrompue, avec **Revérifier**.

**Que faire.** Se reconnecter, puis relancer l'installation ou la mise à jour.
Le helper est idempotent : `bootstrap_repo` et `docker compose up -d` ne
créent pas une deuxième suite. Le verrou serveur est libéré par le noyau.

**Reproduire.**

```bash
# pendant l'installation
sudo reboot
# après le retour :
cd ~/fablab-suite && NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh install
```

## 5. Deux personnes installent en même temps, ou double clic

**À l'écran.** Le second poste reçoit « Une autre installation ou mise à jour
est déjà en cours sur ce serveur. » avec l'action d'attendre puis
**Revérifier**. La tentative refusée n'a rien modifié.

**Que faire.** Attendre la fin de la première opération. Dans une seule
fenêtre, le deuxième clic est déjà refusé par « Action en cours ».

**Reproduire.** Deux terminaux sur le serveur :

```bash
cd ~/fablab-suite
NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh update &
NON_INTERACTIVE=1 ./fabsuite-ubuntu.sh update
# le second doit sortir avec le code 2 et le message « deja en cours »
wait
```

Le verrou est un fichier `flock` dans `/tmp` :
`/tmp/.fabsuite-operation-<uid>.lock`. On peut le déplacer avec
`FABSUITE_OPERATION_LOCK_FILE`.

## 6. La connexion SSH tombe et revient à chaque étape

**À l'écran.** À chaque étape, la même phrase : « La connexion au serveur a
été coupée. » L'étape suivante n'est pas lancée dans le vide.

**Que faire.** Se reconnecter, puis **Revérifier**. Une étape déjà faite n'est
pas refaite deux fois : la mise à jour reprend sur l'état réel du serveur.

**Reproduire.** Couper SSH pendant chaque étape, ou :

```bash
sudo systemctl restart ssh
# ou, depuis le poste, couper le Wi-Fi 10 secondes à chaque étape
```

## 7. Une application tombe en boucle

**À l'écran.** « L'application Fabtrack ne répond plus. » Le bandeau propose un
redémarrage avec accord. Après une tentative qui ne suffit pas, il dit que la
réparation a déjà été tentée, propose **Revérifier** et renvoie au mode
avancé. Il ne redémarre pas l'application une deuxième fois tout seul.

**Que faire.** Regarder le journal de l'application dans le mode avancé,
corriger la cause, puis **Revérifier**.

**Reproduire.**

```bash
for i in $(seq 10); do docker kill fabtrack; sleep 2; done   # fabtrack-beta sur la beta
```

## 8. La sauvegarde tombe sur un disque plein

**À l'écran.** « La sauvegarde de sécurité n'a pas pu être faite » ou « Le
disque du serveur est plein ». Le snapshot interrompu n'a pas de marqueur
`snapshot.ok` : il ne remplace jamais la dernière bonne sauvegarde.

**Que faire.** Libérer de la place, puis relancer la sauvegarde. Vérifier que
la dernière bonne sauvegarde est toujours listée.

**Reproduire.** Remplir le disque de sauvegarde pendant l'écriture :

```bash
df -h ~/backup-fabsuite
sudo fallocate -l 20G ~/backup-fabsuite/remplissage || true
cd ~/fablab-suite && ./fabsuite-ubuntu.sh backup
sudo rm -f ~/backup-fabsuite/remplissage
./fabsuite-ubuntu.sh backup
```

## 9. L'heure du serveur saute pendant l'installation

**À l'écran.** « L'heure du serveur a changé pendant l'opération : le
certificat a été refusé. » L'action propose de resynchroniser l'heure, puis de
revérifier. Ce n'est pas présenté comme une attaque.

**Que faire.** Remettre l'heure à jour, puis **Revérifier**. Le certificat est
renouvelé seulement après un accord explicite.

**Reproduire.**

```bash
sudo timedatectl set-ntp false
sudo date -s "+2 hours"
# lancer l'installation avec HTTPS local, constater le message, puis :
sudo timedatectl set-ntp true
```

## Ce qui est couvert par les tests, et ce qui ne l'est pas

`tests/test_pannes.py` simule les neuf pannes au niveau des workers et du
moteur de sauvegarde. Il vérifie aussi les non-régressions : aucun message
technique, aucun `snapshot.ok` partiel, aucune base corrompue, aucun second
redémarrage automatique, aucun second install.

Les cas suivants demandent un vrai serveur Ubuntu, un vrai Docker, un vrai
réseau et un vrai redémarrage ; ils ne sont pas exécutés ici :

- la coupure réelle de l'interface réseau et de SSH ;
- le disque réellement plein (le noyau peut refuser l'écriture avant le
  message applicatif) ;
- le redémarrage brutal et la libération du verrou par le noyau ;
- le comportement de `systemd`, Docker et Caddy après un arrêt sale ;
- le renouvellement réel du certificat après un saut d'heure.

Les commandes ci-dessus sont prévues pour un serveur de test, jamais pour la
production. Elles modifient l'état du serveur : les lancer uniquement sur une
machine jetable.
