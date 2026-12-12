# Chasseur de bugs FabLab Suite

Un outil qui rejoue de vrais gestes du lycée sur les applications, puis un
singe, et écrit une liste de bugs reproductibles. Il **ne corrige rien** : il
produit une liste triée que Steven choisit de traiter.

## Commande unique

```bash
python3 tools/bug_hunter/hunter.py
```

Le rapport s'écrit dans `tools/bug_hunter/rapport-AAAA-MM-JJ.md`, les captures
dans `tools/bug_hunter/captures/AAAA-MM-JJ/`. Un dossier daté par passage :
les captures d'un ancien rapport restent lisibles.

## Prérequis

Playwright et son navigateur, comme pour les tests de fumée
(`tests/e2e/README.md`) :

```bash
python3 -m venv .venv
.venv/bin/pip install -r PretGo/requirements.txt -r Fabtrack/requirements.txt \
  -r FabHome/requirements.txt -r FabInventory/FabInventory/requirements.txt \
  -r tests/e2e/requirements.txt
.venv/bin/playwright install chromium
bash tests/e2e/install_chromium_libs.sh
```

Puis lancer avec `.venv/bin/python tools/bug_hunter/hunter.py`.

## Options

| Option | Défaut | Effet |
|---|---|---|
| `--apps` | les cinq | Applications à parcourir, séparées par des virgules. Ordre conseillé : `pretgo,fabtrack,fabinventory,fabhome,fabboard`. |
| `--modes` | `utilisateur,singe,chaos` | `utilisateur` rejoue les gestes, `singe` envoie des saisies absurdes, `chaos` injecte des pannes réversibles. |
| `--chaos` | les six pannes | Pannes du mode chaos, séparées par des virgules. |
| `--largeurs` | `1366,1920,1024` | Largeurs d'écran testées pour chaque application. 1366 est l'écran du lycée, 1920 le grand écran, 1024 une largeur étroite. |
| `--max-bugs` | `20` | Le passage s'arrête au plafond. |
| `--graine` | `20261211` | Graine du singe et du chaos : un passage se rejoue à l'identique. |
| `--out` | `rapport-AAAA-MM-JJ.md` | Fichier du rapport. |
| `--comparer` | aucun | Rapport d'un passage précédent. Le nouveau rapport liste alors ce qui est corrigé, ce qui reste et ce qui est nouveau. |
| `--captures` | `tools/bug_hunter/captures/AAAA-MM-JJ` | Dossier des captures. |

Exemple court, pour ne parcourir que PretGo à 1366 px :

```bash
.venv/bin/python tools/bug_hunter/hunter.py --apps pretgo --largeurs 1366
```

## Garde-fous

- Chaque application démarre dans un dossier temporaire, avec une base vide et
  un compte admin d'usine. **Aucune base réelle n'est lue ni écrite.**
- Le dossier temporaire est effacé à la fin de chaque application.
- Aucun email, rappel ou webhook n'est envoyé : le SMTP n'est pas configuré et
  les parcours ne déclenchent pas d'envoi.
- Le passage s'arrête à 20 bugs pour ne pas noyer la liste.
- L'outil ne modifie aucun fichier de l'application.

## Ce que l'outil signale

- page en erreur 500 ou écran blanc ;
- exception JavaScript et erreur dans la console du navigateur ;
- calcul faux : date, retard, durée, compteur (comparaison écran / base de test) ;
- pastille ou bordure rouge alors que le prêt n'est pas en retard ;
- action qui ne fait rien, ou qui perd la saisie ;
- action qui échoue sans message ;
- page du quotidien qui met plus de deux secondes ;
- débordement horizontal à 1366 et 1920 px.

## Modes

### Simulateur d'utilisateur (`utilisateur`)

Scénarios PretGo, rejoués à 1366 et 1920 px :

1. prêter un objet à un élève, le rendre à l'heure, vérifier accueil,
   historique et inventaire ; retour arrière au milieu d'une saisie ;
2. prêt en retard de quelques heures puis de plusieurs jours : pastille,
   alertes, tournée ; cohérence accueil / alertes pour un prêt sans échéance ;
3. prolonger le jour de l'échéance, puis un jour après ;
4. retour partiel d'un prêt de deux objets ;
5. retour en masse de deux prêts ;
6. prêt à une personne en liste rouge ;
7. import Pronote puis changement de classe ;
8. catégorie, heure de fin de journée, étiquette ;
9. compteurs de /statistiques comparés à la base, tri de l'accueil ;
10. mise en page (débordement horizontal).

Tous les scénarios tournent à chaque largeur demandée.

Les autres applications ont un balayage commun (pages publiques, connexion
admin, page d'administration), puis :

- FabHome : ajouter un raccourci et le retrouver sur le lanceur ;
- FabInventory : créer un master ; sortir un master (corbeille), le rentrer,
  puis comparer le compteur et le journal ;
- Fabtrack : saisir une consommation, en saisir une deuxième le même jour,
  modifier une ligne existante, puis comparer le stock avant et après ;
- FabBoard : créer deux slides, glisser le dernier en tête, recharger la page
  et l'écran TV, puis supprimer un slide.

### Singe (`singe`)

Formulaire vide, texte de 5000 caractères, caractères spéciaux, double clic sur
le bouton d'envoi. Graine fixe : le même passage reproduit les mêmes gestes.

### Chaos (`chaos`)

Six pannes, jouées dans un ordre tiré par la graine :

| Panne | Ce qui est injecté |
|---|---|
| `base_injoignable` | Base temporaire rendue illisible (`chmod 000`). |
| `disque_plein` | Base temporaire en lecture seule : toute écriture échoue, comme sur un disque plein. Testé sur PretGo (prolongation), seule action d'écriture prête sans session. |
| `donnees_manquantes` | Table principale vidée, puis restaurée. |
| `cookie_invalide` | Cookie de session remplacé par une valeur fausse. |
| `reponse_lente` | Appels `/api/` retardés de 4 secondes. |
| `json_corrompu` | Les appels `/api/` renvoient un JSON invalide. |

Chaque panne est retirée aussitôt. Le contrôle porte sur trois points :

1. l'écran explique l'incident en français, sans trace technique ni page
   blanche ;
2. le nombre de lignes de la table principale est le même avant et après ;
3. la page repart sans redémarrer l'application.

Un « disque plein » n'est pas réellement simulé (il faudrait remplir le
volume) : la base passe en lecture seule, ce qui produit le même refus
d'écriture. Les autres applications n'ont pas d'action d'écriture sans
session : la panne est notée « non testée » pour elles.

Pour rejouer une seule panne :

```bash
.venv/bin/python tools/bug_hunter/hunter.py --apps pretgo --modes chaos \
  --chaos base_injoignable --graine 20261213 --largeurs 1366
```

## Format du rapport

Une entrée par bug, triée en **bloquant / gênant / cosmétique**, avec :

- titre court ;
- application, écran et chemin ;
- étapes de reproduction ;
- attendu et obtenu ;
- capture d'écran ;
- fichier probable quand le code le suggère ;
- correctif noté en une ligne, jamais appliqué ;
- commande exacte qui rejoue le scénario quand elle est connue.

Avec `--comparer`, une section compare le passage à un ancien rapport :
corrigés (absents), toujours là, nouveaux. Un bug absent n'est pas forcément
corrigé : il peut ne plus se reproduire.

En fin de rapport, une section dit ce qui n'a pas pu être testé et pourquoi.

## Ce que l'outil ne peut pas faire

- FabInventory ne gère pas d'exemplaire à sortir ou à rentrer : le seul cycle
  réel est master → corbeille → restauration. Le vrai prêt d'objet se vérifie
  dans PretGo (prêt, retour, retour partiel).
- Le glisser-déposer de FabBoard vient d'un CDN : sans réseau, le geste ne
  peut pas être rejoué.

## Ajouter un scénario

Un scénario est une fonction `def mon_scenario(h: Hunter) -> None` dans
`scenarios.py`. Elle utilise `h.goto(...)`, `h.etape(...)`, `h.exiger(...)` et
`h.add(...)`. Ajouter la fonction à `SCENARIOS_PRETGO` dans `hunter.py` suffit.
