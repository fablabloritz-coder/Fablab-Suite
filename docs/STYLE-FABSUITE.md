# Style commun FabLab Suite

Ces règles viennent de la planche validée. Elles s'appliquent aux cinq applications.
Les valeurs sont celles de FabInventory, qui sert de référence.

## 1. En-tête

1.1. L'en-tête est une barre encre `#292d30`, de **64 px de haut**, filet d'accent compris.
1.2. La marge latérale est de 20 à 24 px.
1.3. Le filet d'accent fait **5 px** de haut, sur toute la largeur, et se place
**en bas** de l'en-tête dans les cinq applications (décision de Steven du
14 décembre 2026 ; PretGo l'a déplacé du haut vers le bas, la maquette 1.33.3
le posait en haut). Il fait partie de la barre et défile avec elle. Sa
couleur est l'accent d'identité de l'application : `--fs-app-*` des jetons
partagés, `--pg-accent` pour PretGo.
1.4. Le logo a **40 px de haut** et une largeur automatique. Il est centré verticalement.
1.5. Sous 700 px de large, le logo fait **34 px** de haut.
1.6. Le logo est **une seule image** : l'icône et le nom sont dans l'image. On n'ajoute jamais le nom en texte à côté.
1.7. Les liens de la barre encre sont en `#c9ccd1`.
1.8. L'en-tête est **collant** (`position: sticky`, `top: 0`) : il reste en
haut de la fenêtre pendant le défilement, fond opaque, filet compris. Il porte
son propre contexte d'empilement (`z-index: 3` pour PretGo, 1020 ailleurs,
sous les modales à 1050) et passe donc toujours au-dessus du contenu. Une barre
latérale collante se place sous lui (`top` supérieur à sa hauteur). `.fs-onglets` pose
`isolation: isolate` pour le fond glissant de l'onglet actif : sans ce contexte
sur l'en-tête, le `z-index` d'un menu déroulant reste enfermé dans la barre et
les cartes, peintes après elle, recouvrent la fin du menu. La valeur 3 reste
sous les modales Bootstrap (1050) et sous le menu de profil (1080).
1.9. Une barre peut séparer deux zones : les **onglets** de section à droite du
logo, puis les **actions** à droite, puis le compte. Un onglet a une **icône
décorative** puis son texte, en `#c9ccd1` ; l'onglet de la page en cours prend un
fond blanc à 10 % et un texte blanc en gras, sans soulignement ni bordure. Une
action a un fond plein, une icône, un texte blanc en gras, un rayon de 8 px et
une hauteur de 32 px. Aucun libellé nu ne reste entre les deux zones : une entrée
est un onglet ou une action. Référence : `PretGo/templates/base.html`, 1.33.4.
1.10. Sous 1440 px, le menu replié est un **tiroir vertical** : une entrée par
ligne, pleine largeur. Jamais une bande horizontale qui déborde.
1.11. Une icône d'onglet suit le style des icônes d'action : **20 px**, alignée
sur le texte, **8 px** avant le libellé, et la couleur du libellé
(`currentColor`) dans chaque état. Elle est **décorative** (`aria-hidden="true"`) :
le libellé reste le seul nom lu. On reprend le jeu **Bootstrap Icons** déjà
chargé par la suite, et le même symbole que les autres applications quand le sens
est identique (`bi-house-door`, `bi-search`, `bi-clock-history`,
`bi-signpost-split`). Pas de police d'icônes supplémentaire.
1.12. Une barre n'a qu'**une seule taille d'icône** : 20 px pour les onglets
comme pour les actions (PretGo 1.33.5). Un bouton à icône seule reste **carré**
(32 × 32 px) et son icône est centrée. Référence : `PretGo/static/css/style.css`.
1.13. Les actions d'une barre sont **écartées régulièrement** : même écart entre
chaque bouton, jamais deux boutons collés (PretGo 1.33.7 : 6 px). L'écart ne
force ni débordement ni retour à la ligne à 1440 px ; si la place manque, on
réduit l'écart plutôt qu'une autre marge.

## 2. Contenu

2.1. Le contenu est centré sur **1200 px** au maximum.
2.2. Les marges sont de **26 px** en haut et en bas, et de **32 px** sur les côtés.
2.3. L'espace entre deux blocs est de **18 à 20 px**.
2.4. Le titre de page fait **26 px**, en graisse **700**.
2.5. Une phrase décrit la page sous le titre, en `#565d6b`.
2.6. Les actions de la page sont à droite du titre, sur la même ligne.
2.7. Le bloc des applications reste visible pendant le défilement de la page.

## 3. Pied de page

3.1. Le pied fait **44 px** de haut.
3.2. Le fond est blanc, avec un filet de **1 px** en haut.
3.3. Il a deux zones : la marque à gauche, la version et « Nouveautés » à droite.
3.4. Une information ne se répète pas dans les deux zones.

## 4. Cartes et boutons

4.1. Une carte a un fond blanc, une bordure de **1 px** `#e3e5ea` et un rayon de **12 px**.
4.2. Un raccourci a un rayon de **10 px** et une hauteur de **56 px**.
4.3. Dans le contenu, tout ce qui se clique fait au moins **44 px** de haut. Les pastilles et les contrôles de la barre gardent leur propre hauteur (22 à 40 px), imposée par l'en-tête.
4.4. On n'ajoute pas d'ombre portée sur les cartes et les raccourcis.

## 5. Couleurs

5.1. Fond de page : `#f6f7f9`.
5.2. Texte : `#292d30`. Texte secondaire : `#565d6b`.
5.3. Accents par application :

| Application | Accent clair | Accent fort | Texte de pastille |
|---|---|---|---|
| FabHome | `#f9dd70` | `#a16207` | `#8a5205` |
| FabTrack | `#8FD9B6` | `#0E7C5A` | `#0A5F45` |
| FabBoard | `#caade5` | `#6b21a8` | `#5b1a8f` |
| PretGo | `#75c4ed` | `#0369a1` | `#0b3d55` |
| FabInventory | `#fea087` | `#9a3412` | `#7a2a0e` |

5.4. L'accent clair sert aux fonds doux. L'accent fort sert au texte et aux liens.

FabTrack (2.24.5) porte sa palette « vert propre » dans
`Fabtrack/static/css/style.css` : accent clair `#8FD9B6`, accent fort `#0E7C5A`,
surfaces teintées `#EDF3EF`, action secondaire `#16A34A`. Les boutons pleins à
texte blanc prennent `#15803D` (5,0:1) ; `#16A34A` reste la bordure du bouton
contour. Les jetons `--fs-app-track*` de `fabsuite_core` restent inchangés pour
les autres applications.
5.5. Le **texte de pastille** est un ton foncé du même accent, réservé aux pastilles :
posé sur l'accent clair de la même application, il atteint au moins **4,5:1**.
Les cinq valeurs sont dans `fabsuite-tokens.css` (`--fs-app-*-pastille`).

## 6. Pastilles d'état

6.1. Une pastille est arrondie (rayon **999 px**), fait **22 à 24 px** de haut, avec un texte de **11 à 12 px** en graisse **700**.
6.2. « En ligne » a un point vert et un fond vert doux.
6.3. « À jour » a un fond neutre doux et un texte gris foncé.
6.4. « Mise à jour disponible » a un fond plein de l'accent clair de l'application et le texte de son **texte de pastille** (règle 5.5). Le point et la flèche de la pastille reprennent ce texte.
6.5. « En ligne » se place dans l'en-tête, à côté du compte. La pastille de mise à jour se place à côté de « Installer l'application ».
6.6. Les pastilles restent lisibles sur la barre encre et en thème sombre. Elles ne débordent pas entre 900 et 1100 px de large.

## 7. Mouvements

7.1. Un mouvement dure **120 à 160 ms**. La pastille d'alerte garde un rebond de 160 ms et une onde unique de 900 ms.
7.2. Aucun mouvement ne boucle.
7.3. Les mouvements communs sont dans `fabsuite_core/static/fabsuite-anim.css` :
- `fs-anim-bouton` : ombre douce au survol, appui de 1 px ;
- `fs-anim-carte` : monte de 2 px et pose une ombre ;
- `fs-anim-menu` : glisse de 6 px vers le bas ;
- `fs-anim-chevron` : pivote de 180° quand le menu est ouvert ;
- `fs-anim-pastille` : rebond à l'arrivée ;
- `fs-anim-onde` : une seule onde, jamais répétée ;
- `fs-anim-notif` : entre par la droite ;
- `fs-anim-page` : fondu de 8 px vers le haut.
7.4. L'état ouvert se pose avec la classe `fs-ouvert`, l'état joué avec `fs-joue`.
7.5. Rien ne bouge en boucle, et tout se coupe si le système demande moins d'animations (`prefers-reduced-motion: reduce`).

## 8. Contraste et accessibilité

8.1. Tout texte atteint **4,5:1** de contraste au minimum.
8.2. Le focus clavier reste visible sur la barre encre.
8.3. Un élément graphique qui porte une information (point d'état, flèche de pastille,
icône de raccourci) atteint **3:1** sur le fond qui l'entoure.
8.4. Ratios mesurés des pastilles, texte sur l'accent clair de l'app :

| Application | Avant | Après |
|---|---|---|
| FabHome | 3,66:1 | 4,74:1 |
| FabTrack | 4,62:1 | 4,73:1 |
| FabBoard | 4,41:1 | 5,34:1 |
| PretGo | 3,07:1 | 6,00:1 |
| FabInventory | 3,69:1 | 4,89:1 |

8.5. Points de couleur des raccourcis : le point du sélecteur et l'icône de la tuile
utilisent le ton fort de la couleur de l'utilisateur. Sur la teinte de la tuile, l'icône
atteint au moins 3:1 : bleu 4,64:1, vert 4,56:1, violet 4,67:1, orange 4,82:1, cyan 4,71:1.

## 9. Logos et pages de connexion

9.1. Une page de connexion ou un back-office affiche le logo à **34 px** dans la barre.
9.2. La carte centrale de connexion affiche **l'icône seule**, sans le nom.

## 10. Où trouver les valeurs

Les valeurs ci-dessus sont aussi des variables CSS dans `fabsuite_core/static/fabsuite-tokens.css`,
sauf la palette propre à FabTrack (voir 5.4), portée par `Fabtrack/static/css/style.css`.
Une application les charge avec une seule ligne :

```html
<link rel="stylesheet" href="{{ url_for('fabsuite_profil.static', filename='fabsuite-tokens.css') }}">
```

Le fichier existe dans les cinq copies de `fabsuite_core` (FabHome, Fabtrack, PretGo, FabBoard, FabInventory).
Charger ce fichier ne change aucun rendu tant que l'application n'utilise pas les variables `--fs-*`.
