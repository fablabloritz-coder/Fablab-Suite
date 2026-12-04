# Tests de fumée navigateur

Cinq scénarios de fumée Playwright, un par application, plus un scénario dédié
à la liste rouge PretGo. Chaque test démarre l'app sur un port libre avec un
dossier de données temporaire, puis vérifie :

1. les pages publiques (parcours anonyme) ;
2. le refus d'une action d'administration sans session ;
3. la connexion `admin` / `1234` ;
4. le changement de mot de passe imposé à la première connexion ;
5. l'accès à l'espace d'administration avec le nouveau mot de passe.

Pour FabHome, le scénario bascule l'accueil entre la grille et le launchpad
via les réglages, puis vérifie le rafraîchissement des statuts : succès du
réseau, échec réseau et conservation de l'heure du dernier succès. Il réduit
ensuite une carte Bento, clique sur « Réinitialiser Bento » et vérifie le
retour en 6/3/3 + 6/6 ainsi que la conservation des noms, icônes et couleurs.
Il ouvre aussi les modales de groupe et de widget pour vérifier les quatre
largeurs Bento proposées et l'absence des champs hérités (`row_span`,
`icon_size`, `text_size`).
Il déplace enfin une carte puis un widget autonome par glisser-déposer vers une
ligne vide, vérifie la position après rechargement puis les remet à leur place
d'origine. Il pose de même un groupe non placé depuis la palette puis le retire
de la grille, et réordonne les liens d'une carte par glisser-déposer, l'ordre
étant contrôlé après rechargement avant le retour à l'ordre d'origine.
Pour Fabtrack, PretGo, FabBoard et FabInventory, il se poursuit par un parcours
métier : saisie d'une consommation, création d'un prêt, ajout d'une slide sur
l'écran 2, puis sélection de logiciels analysés, enregistrement d'une liste de
préparation et création d'une checklist qui la réutilise. FabInventory ajoute
un logiciel au catalogue avec la catégorie « plugin » et l'alias `Firefox E2E`,
importe un scan HTML et vérifie que l'alias impose cette catégorie tandis qu'un
logiciel sans override reste en catégorie principale. Il marque ensuite un
logiciel important, ouvre la checklist du master, génère la préparation depuis
les importants et vérifie la note, la licence et l'unicité de la ligne, puis
contrôle la même liste dans la checklist globale du parc. Les données minimales
(préparateur, type d'activité, personne, master source avec deux logiciels)
sont créées dans la même base temporaire ; FabBoard utilise ses gabarits par
défaut.

Le scénario `test_liste_rouge.py` est consacré à la page Administration →
Liste rouge de PretGo. Il vérifie le refus d'accès sans session, l'ajout d'un
signalement par autocomplétion, le remplacement du motif sans doublon,
l'alerte au prêt et la confirmation par le mot de passe administrateur (mot de
passe vide puis valide), la trace sur la fiche du prêt, le retrait du
signalement et la disparition de l'alerte. Les refus serveur (motif
obligatoire, mauvais mot de passe, limitation des tentatives, API sans motif)
restent couverts par `PretGo/tests/test_liste_rouge.py`.

Chaque scénario échoue aussi si la page laisse une exception JavaScript non
capturée (`pageerror`), même lorsque le parcours visible réussit. Le parcours
PretGo vérifie en plus que les deux sélecteurs de couleur mettent à jour
l'aperçu du thème et les codes hexadécimaux.

Aucune base réelle n'est utilisée. En cas d'échec, une capture pleine page, le
HTML et les journaux sont écrits dans `artifacts/e2e/`.

## Installation

La suite démarre les cinq applications avec le Python du `.venv` : elles doivent
avoir leurs dépendances installées, pas seulement Playwright.

```bash
python3 -m venv .venv
.venv/bin/pip install -r FabHome/requirements.txt -r Fabtrack/requirements.txt \
  -r PretGo/requirements.txt -r FabBoard/requirements.txt \
  -r FabInventory/FabInventory/requirements.txt
.venv/bin/pip install -r tests/e2e/requirements.txt
.venv/bin/playwright install chromium
```

Sous Linux, si les bibliothèques graphiques manquent (`libglib-2.0.so.0`,
`libnss3.so`, etc.), installer les dépendances système une fois :

```bash
.venv/bin/playwright install-deps chromium   # nécessite sudo/root
```

Sans sudo (conteneur ou poste verrouillé), le lanceur suivant télécharge les
paquets `.deb` et les extrait dans un préfixe utilisateur, sans modifier le
système :

```bash
tests/e2e/run_smoke_local.sh
```

Le premier passage télécharge environ 200 Mo dans
`${XDG_CACHE_HOME:-~/.cache}/fabsuite-playwright-libs` et les réutilise
ensuite. `FABSUITE_CHROMIUM_LIBS` permet de choisir un autre dossier ;
`PYTHON` permet de choisir l'interpréteur. Le script cible Ubuntu 22.04 ou
plus récent et ne remplace pas `install-deps` quand sudo est disponible.

## Lancement

```bash
.venv/bin/python tests/e2e/run_smoke.py
```

Le code de sortie vaut `0` si tous les scénarios passent, `1` sinon.

## CI

Le workflow `.github/workflows/e2e.yml` exécute ces scénarios sur chaque push
sur `main` et chaque pull request. En cas d'échec, `artifacts/e2e/` est publié
dans l'artefact `e2e-captures-<n>` (conservation 7 jours).

## Portée

Ces tests complètent les suites Flask et le smoke test HTTP ; ils ne testent
ni l'imprimante Zebra, ni le scanner de codes-barres, ni les données réelles du
FabLab.
