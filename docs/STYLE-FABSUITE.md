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

## 11. Widget Missions de FabBoard (disposition G)

11.1. Le widget « Missions Fabtrack » de FabBoard s'appelle widget Missions. Il
affiche en haut un bandeau **« Missions chaudes »** montrant **une seule
mission critique à la fois** dans un bandeau coloré pleine largeur (1 à 3
missions chaudes en rotation), puis le reste des missions en tableau compact.
Référence : `docs/maquettes/widgets-fabboard/10-missions-proposition-g.html`
(branche de maquette, PR #413). Écarts assumés du code réel par rapport à la
maquette : le bandeau est unique (les missions chaudes tournent toutes les 9 s
au lieu d'une grille de 3 cartes), l'icône est une épingle `bi-pin-angle` (et
non une étoile de démo), et la lecture reste en seul sens sur FabBoard
(l'épingle se pose dans FabTrack).

11.2. **Nombre réglable (1 à 3)** : le réglage `nombre_chaudes` (défaut 3,
borné de 1 à 3) fixe le nombre de missions chaudes retenues ; les missions
chaudes tournent dans le bandeau unique (une seule `.est-active` visible à la
fois, compteur « 1 / N »). Les classes `missions-chaudes--1`, `--2`, `--3` et
`mission--grande` sont conservées sur le conteneur et chaque bannière. Sans
aucune mission chaude, un message remplace le bandeau.

11.3. **Critère par défaut : Épinglées + Mix.** Les missions actives épinglées
passent en tête, classées par le mix, jusqu'à 3. Le mix complète ensuite le
bandeau avec les missions actives de score strictement positif, jusqu'à 3 au
total. Sans aucune mission épinglée, le mix décide seul. Les missions
terminées sont toujours exclues du bandeau. Une mission **non épinglée** sans
échéance ni urgence a un score 0 : elle reste dans le tableau et ne complète
jamais un bandeau incomplet (une mission épinglée reste en tête, même avec un
score 0).

11.4. **Formule du mix**, par mission active :
- +3 si elle est en retard ou si son échéance est dans 7 jours ou moins ;
- +2 si son échéance est entre 8 et 30 jours ;
- +2 si sa priorité est « Urgente » ;
- +1 si sa priorité est « Haute ».

11.5. **Égalités** : à score égal, la mission la plus en retard passe devant,
puis la plus urgente, puis l'ordre de la liste reçue de FabTrack.

11.6. **Bandeau chaud** : chaque bannière chaude montre le service (point et
nom, couleur du service en liseré et fond dégradé), la catégorie (pastille et
point de couleur), le titre en **19 px** (base TV), l'urgence si elle est
renseignée (Urgente ou Haute), l'échéance (rouge « En retard X j » sans
parenthèses en bannière, jaune aujourd'hui ou dans 7 jours, neutre au-delà),
l'auteur de la dernière étape (icône + nom), la description sur 2 lignes au
plus et la dernière étape avec l'avatar de son auteur (photo ronde ou
initiales en repli), et l'icône épingle si la mission est épinglée. En tuile
étroite (< 760 px), la description et la dernière étape du bandeau sont
masquées pour garder service, retard, titre et auteur visibles. En mode
`externes`, chaque groupe de service conserve son propre bandeau chaud.

11.7. **Tableau compact** : colonnes **Mission, Catégorie, État, Dernière
étape, Retard**. La colonne État porte le statut (À faire, En cours, Terminé)
et l'urgence. La colonne Retard porte le retard, l'échéance proche ou la date
neutre, et « — » sans échéance. Le texte de la dernière étape revient à la
ligne automatiquement dans sa colonne, sans troncature à une ligne ni
débordement horizontal du tableau. Les missions du bandeau ne sont jamais
répétées dans le tableau. Le réglage `nombre_max` limite le nombre de lignes
du tableau.

11.8. **Icône épingle** : icône `bi-pin-angle` (vide) ou `bi-pin-angle-fill`
(épinglée), sur pastille douce jaune. Côté FabTrack, la colonne `epingle`
(entier 0/1, défaut 0) est modifiable depuis la carte par un bouton cliquable
(`aria-pressed`, focus clavier visible, toast de confirmation) et depuis la
fenêtre de détail ; l'accès suit la règle poste ou admin et le motif CSRF
habituel. Côté FabBoard, l'icône est en lecture seule, sur les cartes chaudes
et sur la ligne du tableau quand la mission est épinglée.

11.9. **Thème du widget (Clair / Sombre)** : chaque widget propose le réglage
`Affichage` (`theme` = `clair` ou `sombre`, défaut `sombre`), y compris les
widgets PrêtGo et les alias historiques. Tous les widgets appliquent ce thème à
toute leur surface : fonds, textes, tableaux, jauges, puces et états. Le thème
clair reprend la charte Suite (fond `#ffffff`, sections `#f6f7f9`, texte
`#292d30`) ; le thème sombre reprend les contrastes de la maquette G (fond
`#191d24`, sections `#101318`, cartes `#262c37`, texte `#f2f3f5`, texte
secondaire `#a3aab8`, bordures `#2b313b`).

11.10. **Convention réutilisable** : la racine d'un widget pose
`fs-widget-theme-clair` ou `fs-widget-theme-sombre` (et `data-widget-theme`) et
n'utilise que les jetons `--fs-w-*` définis dans
`FabBoard/static/css/widgets-theme.css`. Les surcharges claires des styles
spécifiques aux widgets vivent dans cette feuille, chargée par le tableau de
bord et la page Slides. Un nouveau widget doit proposer le champ `theme`,
poser la classe sur sa racine et décliner ses couleurs dans les deux thèmes.

11.11. **Avatar de l'auteur de la dernière étape** : l'avatar est une pastille
ronde de 20 px, bordure et anneau de couleur conservés. Si
`derniere_etape_auteur_image` est fourni par FabTrack, la photo du préparateur
remplace les initiales ; un chemin relatif est résolu avec l'URL de la source
FabTrack (`source_url` du cache, exposé par `sync_worker.py`), une URL absolue
ou `data:` est gardée telle quelle. Si l'image est absente ou ne se charge pas,
les initiales sur code de couleur restent affichées. Le nom complet du
préparateur n'est plus écrit dans la ligne : il reste seulement dans
l'infobulle `title` de l'avatar.

11.12. **Filtre des dépendances externes et filtre par service** : la
configuration du widget propose `filtre_dependances` avec trois valeurs :
`toutes` (défaut), `externes` (uniquement les missions dont
`depend_service_externe` vaut vrai) et `sans_externe` (masquer ces missions).
L'ancienne clé `afficher_dependances` reste lue en repli pour les slides
existantes (`false` équivaut à `sans_externe`, sinon `toutes`) ;
`filtre_dependances` est prioritaire. En mode `externes`, les missions sont
regroupées par service dans l'ordre de la liste FabTrack : chaque groupe porte
une pastille de service (point et nom, couleur du service) et conserve la
logique complète du widget (bandeau des missions chaudes et tableau compact).
Le quota `nombre_max` s'applique au total des lignes du tableau, tous groupes
confondus. Sans mission externe, le message « Aucune mission dépendante d'un
service externe » remplace le contenu. La détection de service lit
`service_id`, `depend_service_externe`, `service_nom` et un éventuel objet
`service` imbriqué (`id`, `nom`, `couleur`). En plus, une barre de **pastilles de
filtre par service** (Tous, chaque service avec compteur, Sans service) est
calculée côté client dès qu'au moins deux services sont présents ; elle
defile horizontalement et filtre le bandeau et le tableau sans toucher au
réglage `filtre_dependances`.

11.13. **Widgets Horloge et Timer adaptatifs** : les deux widgets sont des
conteneurs de requête (`container-type: size`) et dimensionnent leurs textes et
espaces en `cqw` / `cqh`, sans taille minimale fixe de 48 ou 72 px. Dans une
tuile basse (hauteur ≤ 190 px), l'Horloge masque le badge et le pied ; dans une
tuile étroite (largeur ≤ 260 px), elle masque le badge. Le Timer passe en
grille 2 × 2 sans séparateurs sous 330 px de large, masque la puce « compte à
rebours » sous 220 px de haut et la date cible sous 170 px de haut. Les deux
widgets restent lisibles à la taille minimale x1 comme dans les grandes
tuiles, sans débordement ni texte tronqué.

11.14. **Horloge et Timer (propositions du 17/12)** :
- Horloge : date sobre « jeudi 17 décembre » en minuscules, sans année ni
`text-transform: capitalize` ; l'option `afficher_date=false` masque aussi
`.horloge-top` (aucun espace vide) ; format 12 h avec période AM/PM discrète
(`.horloge-period`) et casse identique 24 h/12 h ; l'heure vient de
`getServerNow()` et `startClockTimer()` attend `syncServerTime()` avant le
premier rendu.
- Timer : option `affichage_compact` (défaut vrai, débrayable) -> jours +
heures au-delà de 24 h, heures + minutes entre 1 h et 24 h, minutes +
secondes sous 1 h (secondes selon `afficher_secondes`) ; chiffres agrandis en
mode compact ; à l'échéance, le compteur est masqué et remplacé par
« Terminé depuis … » (temps écoulé formaté) ou le message `message_fin`.
Le Timer utilise la même heure serveur `getServerNow()` que l'Horloge.

11.15. **Défilement des listes sur TV** : en mode `externes`, la rotation des
bandeaux chauds est propre à chaque groupe de service : une mission épinglée
d'un service reste visible quand le bandeau d'un autre service tourne. Un
helper partagé
`static/js/auto_scroll.js` (`window.FabBoardAutoScroll`) attache un défilement
doux par pages toutes les 9 s aux listes qui débordent : Activités,
Consommations, Stats, Imprimantes, Missions (tableau), Menus PrêtGo
(`.pm-meals`) et Dépendances (défilement local aligné sur le même état). Une
page démarre sur un élément entier quand c'est possible ; le rafraîchissement
sans changement de contenu ne remet pas la liste en page 1. Le défilement est
mis en pause sur une slide fixe, sur l'écran de pause et onglet masqué via
`window.FabBoardRotationAuto` / `document.body.dataset.slideRotation` et
l'événement `fabboard:rotation` ; les pastilles de filtre par service des
Missions défilent aussi horizontalement.

11.16. **Échelle d'affichage fine des widgets** : le réglage `echelle` d'un widget n'est plus une liste fixe. La modale de configuration propose un curseur de **0,50× à 4× par pas de 0,05×** avec boutons − / + et valeur en clair (« 1,10× »). Les anciennes valeurs (`1`, `1.25`, `1.5`, `2`, `2.5`, `3`, `4`) restent valables et le défaut 1× ne change pas le rendu. Le rendu TV pose `--ws` en style inline sur `.dashboard-widget` avec une classe `widget-scale-<valeur>` ; le sélecteur `[class*="widget-scale-"]` de `dashboard.css` reste le déclencheur des tailles (y compris `cqw` et les thèmes clair/sombre). L'aperçu `/slides` applique la même échelle et affiche un badge. La valeur est normalisée côté client (`normaliserEchelle` dans `utils.js`) et côté serveur (`normaliser_echelle` dans `routes/api_slides.py`) : nombre fini borné de 0,5 à 4, valeur invalide retombée sur 1.
