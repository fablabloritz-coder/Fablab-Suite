# Tests de fumée navigateur

Cinq scénarios de fumée Playwright, un par application, plus un scénario dédié
à la liste rouge PretGo et un scénario de régression visuelle du launchpad
FabHome. Chaque test démarre l'app sur un port libre avec un
dossier de données temporaire, puis vérifie :

1. les pages publiques (parcours anonyme) ;
2. le refus d'une action d'administration sans session ;
3. la connexion par le secours local dans une application sans Keycloak
   configuré (badge « Keycloak non configuré » et formulaire local de test) ;
4. le changement volontaire du mot de passe depuis la page prévue ;
5. l'accès à l'espace d'administration avec le nouveau mot de passe.

Le banc n'a pas de Keycloak : chaque application démarre avec l'OIDC activé
mais sans configuration complète, donc en état `local`, et un compte de secours
de test est créé dans son dossier temporaire uniquement.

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

Le scénario `test_pretgo_menu.py` couvre l'empilement de l'en-tête PretGo. Il
se connecte en administrateur, ouvre le menu « Admin » sur `/etiquettes` puis
sur l'accueil en 1600 × 900, et vérifie pour chaque entrée que le point central
de son rectangle appartient au menu et non à un élément de la page ; il clique
ensuite la dernière entrée et contrôle l'arrivée sur `/admin/rentree`. Une carte
Bootstrap (`position: relative` sans `z-index`) peinte après l'en-tête recouvrait
la fin du menu tant que l'en-tête n'avait pas son propre contexte d'empilement.

Le scénario `test_pretgo_entete.py` couvre la coquille de l'en-tête (1.33.3 et
ses icônes d'onglet en 1.33.4). Il vérifie le filet de 5 px `#0369a1` en bas
de la barre collante (`position: sticky`, décision de Steven du 14 décembre
2026), l'absence de débordement et d'élément hors fenêtre à 1920, 1440,
1400 et 1280 px, l'ordre des six onglets et des actions avec leur fond, leur
rayon de 8 px et leur hauteur de 32 px, le fond blanc translucide de l'onglet
actif, puis le tiroir vertical à 900 px (une entrée par ligne, pleine largeur).
Il vérifie aussi l'icône décorative de chaque onglet : glyphe Bootstrap Icons
attendu, `aria-hidden="true"`, 20 px, 8 px avant le libellé, couleur du libellé,
icône blanche sur l'onglet actif, police d'icônes réellement chargée, aucune
image cassée dans la barre, et les mêmes icônes alignées dans le tiroir.

Le scénario `test_visual_regression.py` couvre les réglages d'illustration du
launchpad côté administration et leur rendu. Il bascule l'accueil en launchpad,
déplace les trois curseurs (vignettage, flou, voile) en vérifiant l'aperçu live,
enregistre, contrôle le flou calculé sur l'illustration, recharge la page et
relit les curseurs depuis la base. Il capture ensuite `.launchpad-apps` en
desktop sombre, desktop clair et mobile 390 px, puis compare chaque image à sa
référence dans `tests/e2e/snapshots/fabhome-launchpad/`.

La comparaison est tolérante : les deux images sont ramenées à 320 px de large,
légèrement floutées (rayon 2) et un pixel ne compte comme différent qu'au-delà
de 18 niveaux par canal ; l'échec demande plus de 2 % de pixels différents ou
un écart moyen supérieur à 6. Cette marge absorbe les variations
d'antialiasing et de polices, sans masquer un changement de thème, de flou, de
voile, de vignettage ou de mise en page. Les animations et transitions sont coupées et les éléments fixes
(en-tête système, bouton d'édition, toasts) masqués avant la capture ; les
quatre tuiles viennent de `server.py`, avec des versions figées pour ne pas
casser les références à chaque montée de version.

Aucune base réelle n'est utilisée. En cas d'échec, une capture pleine page, le
HTML et les journaux sont écrits dans `artifacts/e2e/` ; pour la régression
visuelle, l'image obtenue et la différence sont écrites dans le même dossier.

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

## Régénérer les références visuelles

Les références sont rendues par le runner de la CI. Pour les régénérer, lancer
le workflow « Tests e2e navigateur » manuellement (branche de travail) avec
`update_snapshots` coché : le job écrit les captures dans
`tests/e2e/snapshots/` et publie l'artefact `snapshots-visuels-<n>`. Il reste à
dézipper cet artefact et à committer les PNG modifiés.

En local, la même régénération passe par l'image Docker Playwright
(`playwright==1.65.2`, la version de la CI) :

```bash
docker run --rm -v "$PWD:/work" -w /work \
  -e FABSUITE_UPDATE_SNAPSHOTS=1 \
  mcr.microsoft.com/playwright/python:v1.65.2-noble \
  bash -lc "pip install -q -r FabHome/requirements.txt \
    -r tests/e2e/requirements.txt \
    && cd tests/e2e && python -m unittest -v test_visual_regression"
```

Sans `FABSUITE_UPDATE_SNAPSHOTS=1`, la même commande vérifie les références
existantes sans les modifier. Une référence absente fait échouer le test : elle
ne doit jamais être créée silencieusement en CI.

## CI

Le workflow `.github/workflows/e2e.yml` exécute ces scénarios sur chaque push
sur `main` et chaque pull request. En cas d'échec, `artifacts/e2e/` est publié
dans l'artefact `e2e-captures-<n>` (conservation 7 jours).

## Portée

Ces tests complètent les suites Flask et le smoke test HTTP ; ils ne testent
ni l'imprimante Zebra, ni le scanner de codes-barres, ni les données réelles du
FabLab.
