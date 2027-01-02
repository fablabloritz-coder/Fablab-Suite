# FabBoard — skin Pundus reconstruit (3.51.3, PR #678)

Date : 02/01/2027. Base : `main` 3.51.2 (`e582e57b`, PR #677, tag `fabboard-v3.51.2`).
Branche : `fix/fabboard-pundus-calque` — PR #678, non fusionnée, rien déployé.

## Ce qui a été reconstruit

Le premier lot #678 empilait un bloc « CALQUE DE RÉFÉRENCE » par-dessus l'ancienne
feuille et neutralisait l'ancienne structure (`content: none`, `padding: 0`,
`[hidden]` forcé en `flex`, pseudo-élément pour le libellé « Heure actuelle »).
Ce lot est remplacé par une reconstruction propre, pilotée par variables :

- `pundus.css` est réécrit en composants cohérents (page, carte, en-tête, horloge,
  timer, compteurs, missions, météo, dépendances, dépassements, tailles et
  dégradations). Tous les sélecteurs restent préfixés
  `body.dashboard-tv[data-fb-skin="pundus"]` : le skin Classique n'est pas touché.
- Aucun contournement de structure : plus de bloc « CALQUE », plus de
  `content: none`, plus de `[hidden]` forcé en `flex`, plus de pseudo-élément
  détourné en libellé, plus de ruban ni de coin écorné en Pundus.
- Les gabarits conditionnels `fb_skin` (rendu serveur par `api_slides.py`) ne
  rendent plus en Pundus ce que la référence ne montre pas : `_carte.html` omet
  badge et pied, `horloge.html` met le titre réel « Heure actuelle » et omet
  `.horloge-info`, `timer.html` omet séparateurs, secondes, drapeau et date cible,
  `fabtrack_missions.html` omet le bandeau de compteurs et rend le héros Pundus.
  Le skin Classique garde sa structure et son héros historiques.
- Le choix du skin dans le JS des widgets passe par `data-fb-skin` posé sur la
  racine du widget (plus de test `document.body.dataset.fbSkin` dans le gabarit).
- Jetons de structure dans `fabboard-tokens.css` : carte, en-tête, horloge, héros,
  lignes, proportions du volet détail (`--fb-detail-list-fr` / `--fb-detail-side-fr`),
  cases du timer (`--fb-timer-cell-*`), largeurs `--fb-w-*` par taille de widget.
  Les alias qui dépendent de la taille (`--fb-row-title-size`,
  `--fb-hero-badge-size`) se résolvent sur `.dashboard-widget`.
- Un seul jeu de variables par thème clair/sombre ; un seul jeu de composants.
- `_carte.html`/templates : plus de valeur visuelle en dur dans les composants.

## Changements par rapport à #678

| Point | #678 (calque) | Ce lot (reconstruction) |
|---|---|---|
| CSS | ancienne feuille + bloc de surcharges « CALQUE DE RÉFÉRENCE » | `pundus.css` réécrit, sections par composant |
| Ruban / coin écorné | conservés puis neutralisés en CSS (`content: none`, `padding: 0`) | absents du gabarit Pundus et de la feuille |
| Libellé horloge | pseudo-élément `::before` « Heure actuelle » | titre réel dans `horloge.html` |
| Timer expiré | `[hidden]` forcé en `flex` en CSS | 3 cases « -- » gérées par le JS Pundus |
| Héros Missions | injecté côté client d'après `document.body.dataset.fbSkin` | `data-fb-skin` serveur, rendu Pundus / Classique distinct |
| Structure | quelques hex et mesures en dur dans les surcharges | jetons de structure, aucun hex ni px de composant dans `pundus.css` |
| Services 1366×768 | carte coupée en bas | compactage par requête conteneur, carte complète, dernière ligne visible (`derniereCoupee = 0`) |
| Horloge | date masquée par la requête conteneur de `refonte.css` | date rétablie dans le composant Pundus (`display: block !important`) |

## Teintes

**Blocage honnête :** le fichier PNG d'origine `fabboard PUNDUS.png` n'est pas
présent dans le workspace (recherche dans `/workspace` négative ; l'image n'existe
que comme pièce jointe de la conversation). Il n'a donc pas été possible de
prélever les pixels octet par octet ni de donner des coordonnées d'échantillonnage.
Les valeurs ci-dessous restent des **estimations visuelles** posées en jetons
`--fb-ref-*` ; elles sont centralisées et faciles à corriger dès que le PNG est
fourni dans le workspace.

| Rôle | Jeton | Valeur estimée |
|---|---|---|
| Fond bleu nuit | `--fb-ref-navy` | `#0d1a2b` |
| Bleu nuit profond | `--fb-ref-navy-deep` | `#091421` |
| Ochre (Missions, Timer, Compteurs) | `--fb-ref-ochre` | `#f0b54a` |
| Lavande (Horloge) | `--fb-ref-lavender` | `#b59ee7` |
| Terracotta (Missions services, Dépendances) | `--fb-ref-terracotta` | `#b97a5d` |
| Crème (cartouches, lignes, volet) | `--fb-ref-cream` | `#f6e7c3` |
| Crème clair (cases du timer) | `--fb-ref-cream-2` | `#fbf1d8` |
| Encre noire | `--fb-ref-ink` | `#1b1712` |
| Encre atténuée | `--fb-ref-muted` | `#33271b` |
| Filet / pointillés | `--fb-ref-rule` | `#5b4a32` |
| Accent corail (barre de ligne) | `--fb-ref-accent` | `#e0664f` |
| Lavande atténuée / panneau / filet | `--fb-ref-lavender-muted/inner/rule` | `#2e263f` / `#f1ebff` / `#5d4f7a` |
| Terracotta atténuée | `--fb-ref-terracotta-muted` | `#24160f` |

Mascotte : opacité 0,36 clair / 0,38 sombre, 44 % × 50 % en bas à droite.
Grain : opacité 0,22 clair / 0,24 sombre, en `multiply`. Double filet : 2 px encre
+ 2 px crème intérieur ; rayons carte 20 px, panneau 18 px, ligne 14 px.

## Captures et mesures réelles

Captures sur le vrai tableau `https://fabboard.mawheart.fr/` (stable 3.51.1) :
« avant » = live ; « après » = réponses réelles `/api/display/slides` et
`/api/widgets/*/render`, avec actifs statiques locaux et gabarits locaux rendus
par Jinja2 (`fb_skin = 'pundus'`).

- `avant-mural-sombre.png`, `avant-mural-clair.png` : 1920×1080.
- `avant-1366-mural-sombre.png`, `avant-1366-mural-clair.png` : 1366×768.
- `apres-mural-sombre.png`, `apres-mural-clair.png` : 1920×1080.
- `apres-1366-mural-sombre.png`, `apres-1366-mural-clair.png` : 1366×768.
- `avant-mesures-reelles.json`, `apres-mesures-reelles.json` : mesures DOM et styles calculés.
- `tools/capture_calque.py` : script de capture et de mesure.

Mesures « après » (dernier passage) :

| Vue | Carte | Taille | Missions | Lignes | Dernière ligne coupée |
|---|---|---|---|---|---|
| 1920×1080 sombre/clair | Missions | 1327×1054 | 8 | 65 px | 0 |
| 1920×1080 sombre/clair | Missions (services) | 554×737 | 2 | 96 px | 0 |
| 1366×768 sombre/clair | Missions | 937×601 | 8 | 53 px | 0 |
| 1366×768 sombre/clair | Missions (services) | 391×356 | 2 | 44 px | 0 |

Timer : 3 `.timer-unit` visibles avec fond crème, y compris expiré (« -- »).
Horloge : titre « Heure actuelle », date `samedi 2 janvier` visible, heure noire.
Les quatre captures « après » ont été contrôlées à l'œil ; les quatre mesures
sont dans `apres-mesures-reelles.json`.

## Limites et reste à faire

- Prélèvement au pixel sur `fabboard PUNDUS.png` impossible : fichier absent du
  workspace. Fournir le PNG pour remplacer les estimations par des valeurs
  mesurées avec coordonnées/zone.
- Les captures « après » utilisent le stable 3.51.1 en ligne avec actifs et
  gabarits locaux ; elles ne remplacent pas un déploiement de la 3.51.3 (non fait).
- Vérification visuelle faite sur captures Chromium 1920×1080 et 1366×768, pas sur
  un téléviseur physique.
- `test_release_versions.py` échoue sur la version 3.51.3 non taguée : attendu tant
  que la release n'est pas publiée (aucun tag posé, aucun déploiement).
