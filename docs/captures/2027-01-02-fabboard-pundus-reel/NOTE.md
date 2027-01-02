# Pundus 3.51.1 — vérification sur le vrai tableau (02/01/2027)

Version : **3.51.1** (branche `fix/fabboard-pundus-reel`).
Cible : `https://fabboard.mawheart.fr/`, slide réelle `tout`
(`large_left_3right`, Missions, Horloge, Compte à rebours, Missions services),
données et API réelles. Aucune fixture.

## Captures

- `avant-mural-sombre.png` / `apres-mural-sombre.png` : tableau réel tel
  qu'il est configuré (skin `pundus`, mode global `light`, widgets `sombre`).
  Avant = actifs du stable **3.51.0** servis par le serveur.
  Après = mêmes données et API réelles, seuls les actifs statiques modifiés
  (tokens, pundus, polices, mascotte) sont servis depuis le dépôt.
- `avant-mural-clair.png` / `apres-mural-clair.png` : mêmes widgets réels
  passés en thème `clair` via `/api/display/slides`.
- `avant-petite-tuile-sombre.png` / `apres-petite-tuile-sombre.png` et
  `avant-petite-tuile-clair.png` / `apres-petite-tuile-clair.png` : slide
  réelle transformée en grille 4×2 de huit petites tuiles (les quatre widgets
  réels répétés avec des identifiants de rendu uniques), toujours avec les
  mêmes données réelles.
- `avant-mesures-reelles.json` / `apres-mesures-reelles.json` : polices,
  tailles, bordures, grain, mascotte, débordements et en-têtes mesurés dans
  le navigateur.
- `apres-dependances-depassements-sombre.png` : diagnostic sombre hors slide
  réelle, avec les données réelles de Dépendances (3 missions) et de
  Dépassements (0) ; vérifie les encres internes des deux widgets.
- `tools/capture_reel.py` : script de capture (Playwright, 1920×1080).

Pour stabiliser les captures, la rotation et le défilement des widgets
Missions sont coupés dans la réponse `/api/display/slides` interceptée ;
les données et le rendu ne sont pas simulés.

## Causes trouvées

1. **Couleurs ternes** : la rampe sombre Pundus utilisait un olive délavé
   (`#5d4716`) et les panneaux intérieurs reprenaient les encres crème du
   fond. Remplacée par des cartes chaudes (ochre `#8f520c`, brun, lavande,
   bleu, etc.) et des panneaux papier ambré clair avec encres sombres dédiées
   (`--fb-cat-*-inner-d`, `-inner-ink-d`, `-inner-muted-d`).
2. **Contours plats** : les bordures utilisaient `--fb-p-ink`, qui devient
   crème en sombre. Nouveau rôle `--fb-p-outline` (`--fb-c-outline`,
   `--fb-c-outline-d`) pour tous les traits et ombres.
3. **Grain et mascotte invisibles** : grain à `0.12` en `screen` et mascotte
   à `0.07` inversée. Surtout, le SVG `pundus-mascotte.svg` était **invalide**
   (commentaire XML contenant `--fb-mascot-image`, interdit en XML) : le
   navigateur ne le décodait pas du tout. Commentaire corrigé, mascotte
   remise derrière les panneaux (`--fb-z-mascot: 0`), grain `0.85/0.75` en
   `multiply`, mascotte `0.16/0.20` sans inversion.
4. **Missions vides** : la table gardait six colonnes et un `td` par colonne
   vide (tirets `.missions-vide`), avec descriptions redondantes. En liste
   large Pundus, les lignes deviennent des cartes denses (titre manuscrit,
   catégorie, état, retard), les tirets sont masqués et la note reste dans
   le panneau de détail. Les huit missions tiennent sans trou.
5. **En-têtes trop larges** : le ruban était étiré sur toute la carte.
   Il passe en `width: fit-content; align-self: flex-start`, avec coin haut
   droit écorné (`::after`) et ombre de ruban.
6. **Titre de mission chaude en capitales grasses** : la carte chaude réelle
   n'était pas stylée à cause de la coquille `.missions-chaud-banniere`
   (pluriel) dans `pundus.css` ; la classe réelle est
   `.mission-chaud-banniere`. Corrigée, et titres de missions passés en
   **Kalam Bold** embarquée (woff2 + licence OFL), casse naturelle.

Classique (`refonte.css`) n'est pas modifié ; les règles Pundus restent
toutes préfixées par `data-fb-skin="pundus"`.

## Limites honnêtes

- L'après est vérifié sur le vrai serveur avec les actifs locaux interceptés
  dans le navigateur, pas après déploiement : le rendu final dépendra du
  redéploiement stable de Steven.
- Le tableau réel est configuré en mode global `light` avec widgets
  `sombre` ; le thème « clair » est obtenu en repassant les widgets réels en
  `clair` via l'API, sans modifier la base.
- La « petite tuile » est une grille 4×2 construite à partir de la slide
  réelle (quatre widgets réels répétés) ; ce n'est pas une slide enregistrée
  sur le serveur.
- Seuls les quatre widgets de la slide réelle sont capturés ; les autres
  widgets partagent les mêmes jetons mais ne sont pas rejoués ici.
- Comparaison à `files/fabboard PUNDUS.png` : la référence est claire
  (papier jaune vif, encre noire, Kalam, mascotte sur le widget Services) ;
  l'après s'en approche en clair et transpose la même logique en sombre
  (ochre chaud, papier ambré, contours noirs, mascotte sur Services, Horloge
  et Compte à rebours). Sur la grande carte Missions, la mascotte reste
  masquée par les panneaux papier qui occupent presque toute la carte.
- Le diagnostic Dépendances/Dépassements a aussi corrigé les encres internes
  (`dep-meta-pundus`, `dep-plus-pundus`, `dep-meta` en `--fb-p-inner-muted`,
  icône de service sur `--fb-p-outline`, lignes paires de table en
  `--fb-p-inner-ink`), invisibles en sombre avant ce passage.
- Mesures : aucune erreur console, aucun débordement signalé sur les cartes
  capturées ; les tests FabBoard passent (dont `test_pundus_skin`).
