# Pundus 3.51.2 — trois défauts corrigés sur le vrai tableau (02/01/2027)

Version : **3.51.2** (branche `fix/fabboard-pundus-reel-2`).
Cible : `https://fabboard.mawheart.fr/`, slide réelle `tout`
(`large_left_3right` : Missions, Horloge, Compte à rebours, Missions services),
données et API réelles. Aucune fixture.

## Captures

- `avant-mural-sombre.png` / `apres-mural-sombre.png` (1920×1080) : tableau
  réel tel qu'il est configuré (skin `pundus`, mode global `light`, widgets
  `sombre`). Avant = actifs du stable **3.51.1** servis par le serveur.
  Après = mêmes données et API réelles, seuls les actifs statiques modifiés
  (tokens, pundus, polices, mascotte) sont servis depuis le dépôt.
- `avant-mural-clair.png` / `apres-mural-clair.png` : mêmes widgets réels
  passés en thème `clair` via `/api/display/slides`.
- `avant-petite-tuile-sombre.png` / `apres-petite-tuile-sombre.png` et
  `clair` : slide réelle transformée en grille 4×2 de huit petites tuiles
  (quatre widgets réels répétés, identifiants de rendu uniques).
- `avant-1366-*.png` / `apres-1366-*.png` : mêmes variantes en 1366×768
  (mural sombre/clair, petite tuile sombre/clair).
- `apres-ruban-130px.png` : vérification ciblée, carte Horloge ramenée à
  130 px de large ; le titre s'ellipse avant le losange (aucun chevauchement).
- `apres-mural-sans-detail.png` : preuve du mode **sans volet détail** à
  1920×1080 (classe `missions-avec-detail` retirée dans le navigateur, mêmes
  données réelles) ; mesures dans `apres-mesures-reelles.json` clé
  `mural-sans-detail` (8 lignes, 0 px coupé, description visible et encre
  `rgb(59, 42, 17)` sur papier ambré ; la colonne service est masquée en mode
  dense, comme en 3.51.1).
- `avant-mesures-reelles.json` / `apres-mesures-reelles.json` : tailles,
  en-têtes, position du titre par rapport au losange, hauteurs de liste et
  de lignes, dernière ligne coupée, couleurs des textes secondaires.
- `tools/capture_reel.py` : script Playwright (1920×1080 et 1366×768,
  variantes mural/petite tuile, thèmes sombre/clair, carte 130 px).
  Rotation et défilement automatiques des Missions sont coupés dans la
  réponse `/api/display/slides` interceptée ; le rendu et les données restent
  réels.

## Choix pour les Missions : densité adaptative, pas défilement

La densité s'ajuste pour que **les huit missions tiennent en entier** :

1. Toutes les cartes larges (`:not(.missions-etroit)`) partagent les cartes
   denses, avec ou sans volet détail. En mode détail, la description reste
   dans le volet ; sans volet détail, service, description et pastilles
   restent visibles, avec un rembourrage vertical réduit (0,75 × jeton)
   pour tenir à 1920×1080.
2. Dès que la carte passe sous la hauteur où huit lignes normales tiennent
   (`@container fb-carte (max-height: 1040px)` : 1366×768, 1920×900,
   1600×900, etc.), la section chaude vide et le grand chiffre décoratif
   s'effacent et chaque mission passe en **deux lignes compactes** : titre
   entier sur une ligne (ellipse si trop long) puis catégorie, état, retard.
   La description est masquée dans ce mode pour laisser la place aux huit
   missions ; elle reste lisible dès que la carte reprend sa taille normale.
3. Pourquoi pas le défilement : à 1366×768 la liste fait 350 px pour 746 px
   de contenu ; même un défilement propre cacherait des missions à un écran
   de couloir. La densité compacte montre les huit lignes immédiatement
   (mesuré : liste 434 px, contenu 434 px, dernière ligne coupée = 0 px).
   À 1920×1080 la densité normale tient déjà exactement (liste 803 px,
   contenu 803 px, 0 px coupé) et le grand chiffre reste affiché.

## Causes trouvées

1. **Ruban écorné** : l'écornure est un carré de 20 px tourné à 45° posé à
   `right:-bordure`, dont la portée horizontale est d'environ 21 px depuis le
   bord droit du ruban (14,1 px de demi-diagonale + centrage). Le ruban
   n'avait que 16 px de marge droite en base et **8 px** dans les requêtes
   conteneur 420 px et 220 px : le losange recouvrait la fin du titre
   (chevauchement mesuré 8 px à 1366 px sur Horloge, Compte à rebours et
   Missions services ; à 1920 px le titre touchait déjà le losange).
   → Jetons `--fb-ribbon-notch-size: 20px` et `--fb-ribbon-pad-right: 30px` ;
   les trois blocs d'en-tête (base, 420 px, 220 px) utilisent la réserve
   droite. Après : 0 chevauchement partout, 14 px d'écart à 1366 px et à
   1920 px ; à 130 px de carte le titre s'ellipse 14 px avant le losange.
2. **Missions coupées** : seules les cartes `.missions-avec-detail` avaient
   les lignes denses ; la capture réelle sans volet détail gardait des lignes
   hautes (service + description) et coupait la dernière mission. À 1366×768,
   la liste de 350 px contenait 746 px, avec défilement automatique à
   `translateY(-25,5 px)` qui coupait la 4e ligne. → Densité adaptative
   ci-dessus ; vérifié à 1366×768, 1366×900, 1920×1000, 1920×900, 1600×900,
   1920×1080 (avec et sans volet détail simulé) : 0 px coupé.
3. **Contrastes** : les textes secondaires utilisaient des encres atténuées
   trop proches du fond. → Encres `--fb-cat-*-muted` assombries en clair
   (minimum 5,14:1), `--fb-cat-*-muted-d` éclaircies sur les cartes sombres
   (minimum 5,16:1) et `--fb-cat-*-inner-muted-d` nettement assombries sur
   les panneaux ambrés (minimum 9,17:1), pour les dix catégories. Les seuils
   ≥ 4,5:1 existants sont conservés et renforcés par le test (≥ 5,0 clair,
   ≥ 5,0 sombre sur fond, ≥ 8,5 sombre sur panneau).

## Tests

- `test_ruban_ne_chevauche_jamais_son_texte` : géométrie (réserve droite ≥
  portée du losange + bordure + marge), présence du jeton dans les trois
  blocs d'en-tête, aucune surcharge en dur, largeur au contenu avec ellipse.
- `test_missions_densite_adaptative_sans_ligne_coupee` : sélecteurs non
  étroits généralisés, requête `max-height: 1040px` (deux lignes compactes,
  hero et section chaude vide masqués, description masquée en compact),
  rembourrage réduit hors volet détail.
- `test_contrastes_des_categories_et_de_leurs_panneaux` : seuils renforcés
  des textes secondaires en plus des 4,5:1.
- Suite complète FabBoard relancée (voir journal de livraison), plus
  vérifications navigateur ci-dessus.

## Limites honnêtes

- L'après est vérifié sur le vrai serveur avec les actifs locaux interceptés
  dans le navigateur, pas après déploiement : le rendu final dépendra du
  redéploiement stable.
- La slide réelle actuelle affiche le volet détail ; le cas « sans volet
  détail » (capture utilisateur) est prouvé par
  `apres-mural-sans-detail.png` et la mesure JSON : classe
  `missions-avec-detail` retirée dans le navigateur, mêmes données réelles,
  8 lignes, 0 px coupé, description visible à 1920×1080 (service masqué en
  mode dense).
- La garantie « les huit missions tiennent » est calée sur les données
  actuelles (8 missions, descriptions de longueur courante). Avec 9 missions
  ou des descriptions beaucoup plus longues, la liste large retrouverait un
  contenu plus haut que la carte : le défilement automatique ou le passage en
  lignes compactes resterait à ajuster.
- Les cartes étroites et hautes (par exemple ~608×874 dans une grille 4×2 à
  900 px de large) ne suivent pas la densité compacte des cartes larges et
  peuvent encore couper la liste ; ce lot cible la grande carte Missions du
  tableau mural et les tailles 1920×1080 / 1366×768 demandées.
- À 1366×768 et en dessous de 1040 px de carte, le grand chiffre « N missions
  à faire » et la description dans la liste sont masqués pour que les huit
  missions tiennent ; les pastilles À faire / En cours / En retard au-dessus
  gardent les compteurs.
- À 130 px de carte, le ruban ne chevauche jamais le texte, mais le titre est
  tronqué avec une ellipse avant le losange (l'icône et la réserve droite
  laissent peu de place) ; c'est le comportement attendu d'une tuile aussi
  étroite.
- Seuls les quatre widgets de la slide réelle sont capturés ; les autres
  widgets partagent les mêmes jetons mais ne sont pas rejoués ici.
- Classique (`refonte.css`) n'est pas modifié ; les règles Pundus restent
  toutes préfixées par `data-fb-skin="pundus"`.
