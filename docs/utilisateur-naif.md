# L'utilisateur naïf : ce qui a gêné, ce qui a été corrigé

Date : 13/12/2026. Branche : `phase5f-utilisateur-naif`.

J'ai joué quelqu'un qui ne connaît ni Linux, ni Docker, ni le mode avancé. Le
parcours complet est dans `tests/js/naive_journey_check.js` et
`tests/test_utilisateur_naif.py`. Le serveur est simulé : je n'ai pas utilisé
une vraie machine Ubuntu.

## 1. Page de téléchargement et documentation

**Gêne.** Le README commençait par les cinq applications et Docker. Il ne disait
pas quoi faire sur un serveur Ubuntu, ni où télécharger Ubuntu.

**Corrigé.** Le README commence par quatre gestes : préparer Ubuntu, ouvrir
PowerShell, coller la commande unique, suivre la fenêtre. Le guide du premier
écran dit maintenant : écran, clavier, câble réseau, lien de téléchargement
Ubuntu, terminal `Ctrl + Alt + T`, commandes `sudo apt update`,
`sudo apt install -y openssh-server`, `sudo systemctl status ssh`, puis
`hostname -I`. Il dit aussi de demander une adresse fixe au responsable du
réseau du lycée.

## 2. Commande unique

**Gêne.** Rien de bloquant trouvé dans la commande elle-même.

**Corrigé.** Le texte du README rappelle qu'il faut Python sur le poste Windows
et comment l'installer. La commande ne redemande pas le mot de passe : il reste
seulement en mémoire pour la session.

## 3. Connexion, clé SSH et raccourci bureau

**Gêne réelle.** Le mode simple cherchait `simpleAuthSso`, alors que la page
contient `simpleSsoRadio`. En production, le choix SSO ne pouvait donc jamais
être lu. Les tests ne le voyaient pas parce que leur faux DOM crée n'importe
quel identifiant à la demande.

**Corrigé.** Le JavaScript utilise `simpleSsoRadio`. Un test de cohérence
(`tests/test_interface_ids.py`) échoue maintenant si un `getElementById("...")`
statique n'existe pas dans `web/index.html`. Le premier écran dit que le mot de
passe n'est jamais enregistré et que la clé SSH évite de le ressaisir. Le
raccourci bureau n'est pas écrasé : l'interface propose « Mettre à jour » quand
il existe déjà.

## 4. Premier écran et installation

**Gêne.** Après l'installation, l'écran disait « C'est prêt » sans dire quoi
faire ensuite. Le message d'erreur parlait encore de « trois options » alors
qu'il y en a quatre.

**Corrigé.** Le message final donne la prochaine étape : ouvrir FabHome, se
connecter avec `admin / 1234`, puis choisir son mot de passe. Le message parle
maintenant de quatre options. Les étapes d'installation sont annoncées une par
une, avec un pourcentage.

**Gêne réelle.** Un chargement tardif de l'état du serveur pouvait remettre le
choix « local seulement » après que l'utilisateur avait cliqué sur « Chiffré
(HTTPS local) ».

**Corrigé.** Un choix touché par l'utilisateur n'est plus remplacé par un
chargement tardif. Le conseil HTTPS est visible sous « Mise en route », avec le
badge « recommandé ».

## 5. Premier compte administrateur

**Gêne.** Le formulaire de première connexion ne disait pas quel mot de passe
utiliser au départ, ni ce qu'on attend dans chaque champ. La règle refusait
`1234` et les mots trop courts, mais acceptait `123456`, `azerty` ou
`password`.

**Corrigé.** Le formulaire affiche « À la première connexion, le mot de passe de
départ est 1234 », demande une phrase facile à retenir, et rappelle de taper le
même mot de passe une seconde fois. Une liste courte de mots de passe trop
simples est refusée avec la phrase : « Ce mot de passe est trop simple.
Choisissez une phrase que vous seul connaissez, avec plusieurs mots. » La règle
est renforcée, pas désactivée.

**Reste trop gros pour cette mission.** Le tout premier compte n'est pas créé
dans la fenêtre du centre de contrôle. Il se crée sur la page de première
connexion de chaque application. Le faire dans le GUI demande un nouveau canal
SSH pour envoyer le mot de passe et une écriture dans les cinq applications.
C'est noté ici, pas bâclé.

## 6. Les cinq adresses

**Gêne.** Rien de bloquant. Les cinq lignes sont là, avec un bouton « Ouvrir »
par application.

**Corrigé.** Le test vérifie que FabHome, Fabtrack, PretGo, FabBoard et
FabInventory sont présents et que chaque bouton demande l'ouverture de la bonne
adresse.

## 7. Les erreurs provoquées

| Erreur | Ce que voit l'utilisateur | Corrigé |
| --- | --- | --- |
| Mauvais mot de passe | « Identifiants refusés », puis « Vérifie l'identifiant et le mot de passe » | Oui, aucun texte technique |
| Adresse déjà utilisée | « Un port nécessaire est déjà utilisé par un autre programme », puis « Ferme l'autre programme » | Oui, cas ajouté au traducteur d'erreurs |
| Nom vide | « Il manque une information », puis « Remplis les deux champs » | Oui, aucun appel réseau |
| Redémarrage en plein milieu | L'état est relu, les adresses restent là | Oui, testé avec un rechargement simulé |
| Double clic | « Action en cours », puis « Attends la fin » | Oui, le backend refuse la deuxième action |
| Retour en arrière | Le choix précédent reste affiché | Oui, testé |
| Deuxième onglet | Le deuxième onglet relit l'état, il ne relance pas l'installation | Oui, testé |

Aucune règle de sécurité n'a été changée pour faire passer un test. Aucune
confirmation d'action irréversible n'a été supprimée. Si un test avait demandé
de casser une règle, il aurait été corrigé, pas la règle.

## 8. Revenir un mois plus tard

**Gêne.** Rien à redemander : le serveur est mémorisé, la clé SSH est en place,
les cinq adresses sont relues. Le bouton affiche « Tout est à jour » et reste
inactif, ce qui est normal : il n'y a rien à installer.

**Corrigé.** Le test simule ce retour et vérifie qu'aucune nouvelle
installation n'est lancée.

## Ce que je n'ai pas pu vérifier

- Une vraie machine Ubuntu, un vrai Docker et un vrai systemd.
- Une vraie connexion SSH et un vrai avertissement de certificat dans un
  navigateur du réseau local.
- Le comportement d'un vrai deuxième onglet et d'un vrai redémarrage du poste.
- Les cinq applications réellement ouvertes : le test vérifie seulement que la
  bonne adresse est demandée au navigateur.

Ces points sont la prochaine mission « essayer côté serveur ».

## Rejouer le parcours

```bash
node tests/js/naive_journey_check.js web/js/app.js
/tmp/civenv/bin/python -m unittest tests.test_utilisateur_naif tests.test_interface_ids -v
```
