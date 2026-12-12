# Chasseur de bugs FabLab Suite

Un outil qui rejoue de vrais gestes du lycée sur les applications, puis un
singe, et écrit une liste de bugs reproductibles. Il **ne corrige rien** : il
produit une liste triée que Steven choisit de traiter.

## Commande unique

```bash
python3 tools/bug_hunter/hunter.py
```

Le rapport s'écrit dans `tools/bug_hunter/rapport-AAAA-MM-JJ.md`, les captures
dans `tools/bug_hunter/captures/`.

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
| `--modes` | `utilisateur,singe` | `utilisateur` rejoue les gestes, `singe` envoie des saisies absurdes. |
| `--largeurs` | `1366,1920` | Largeurs d'écran pour PretGo (l'écran du lycée est en 1366). |
| `--max-bugs` | `20` | Le passage s'arrête au plafond. |
| `--graine` | `20261211` | Graine du singe : un passage se rejoue à l'identique. |
| `--out` | `rapport-AAAA-MM-JJ.md` | Fichier du rapport. |
| `--captures` | `tools/bug_hunter/captures` | Dossier des captures. |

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

Les autres applications ont un balayage commun (pages publiques, connexion
admin, page d'administration), puis :

- FabHome : ajouter un raccourci et le retrouver sur le lanceur ;
- FabInventory : créer un master ;
- Fabtrack et FabBoard : balayage et singe seulement.

### Singe (`singe`)

Formulaire vide, texte de 5000 caractères, caractères spéciaux, double clic sur
le bouton d'envoi. Graine fixe : le même passage reproduit les mêmes gestes.

## Format du rapport

Une entrée par bug, triée en **bloquant / gênant / cosmétique**, avec :

- titre court ;
- application, écran et chemin ;
- étapes de reproduction ;
- attendu et obtenu ;
- capture d'écran ;
- fichier probable quand le code le suggère ;
- correctif noté en une ligne, jamais appliqué.

En fin de rapport, une section dit ce qui n'a pas pu être testé et pourquoi.

## Ajouter un scénario

Un scénario est une fonction `def mon_scenario(h: Hunter) -> None` dans
`scenarios.py`. Elle utilise `h.goto(...)`, `h.etape(...)`, `h.exiger(...)` et
`h.add(...)`. Ajouter la fonction à `SCENARIOS_PRETGO` dans `hunter.py` suffit.
