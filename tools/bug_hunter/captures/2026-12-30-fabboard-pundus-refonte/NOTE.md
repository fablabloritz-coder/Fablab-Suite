# FabBoard Pundus — proposition de tableau de bord complet (v6, 30/12/2026)

Maquette statique **hors application**, mise à jour après la précision de
Steven : le « défilement » est un **défilement vertical automatique et lent**
de la liste des missions, pas la ligne de résumé. Aucun fichier de
l'application n'est modifié, le skin Classique n'est pas touché et aucune PR
n'a été ouverte.

## Ce qui change en v6

- Nouvel état **`?etat=charge-scroll`** : version « défilement automatique »
  de l'état charge (15 missions). Le grand panneau gauche garde le bandeau, le
  compteur géant **« 15 missions à faire · 3 en cours · 2 en retard »**, les
  deux sections **Missions chaudes (4)** et **Le reste des missions (11)**, et
  la rotation du détail à droite. **La ligne de résumé « +7 autres missions »
  disparaît** : les 15 lignes défilent seules dans une zone de 721 × 770 px,
  en boucle, avec un **fondu de 42 px en haut et en bas**.
- Rien d'autre ne bouge à l'écran : le bandeau, le compteur, le panneau de
  détail, la colonne de droite (Heure, Météo, Dépendances externes) et les
  feuilles restent fixes. Seule la piste de liste se déplace.
- Trois captures fixes montrent le cycle à trois moments : début (mission
  1 / 15 surlignée), milieu (mission 8 / 15), fin (mission 15 / 15).
- Les états précédents (`01` à `06`) ne changent pas.

## Défilement : description du mouvement

- **Vitesse retenue : 30 px par seconde** (fourchette demandée : 25 à 35).
  Une ligne de 71 px + 7 px d'espace (pas de 78 px) met **2,6 s** à passer.
- **Pause de 2 s en haut**, puis **descente continue à 30 px/s**, puis **pause
  de 2 s en bas**, puis **retour instantané en haut** (masqué par le fondu),
  puis pause de 2 s en haut : la boucle recommence.
- **Piste des 15 lignes** : 15 lignes de 71 px + les 2 en-têtes de section
  (`Missions chaudes 4`, `Le reste des missions 11`) + marges = **1311 px** de
  contenu pour **770 px** de zone visible, soit **541 px de déplacement**.
  - Descente : 541 / 30 = **18,03 s**.
  - Pauses : 2 × 2 s = **4 s**.
  - **Cycle complet : 22,03 s** (arrondi 22 s) pour les 15 lignes.
- **Rotation du détail (9 s)** : elle continue normalement pendant que la
  liste défile ; un tour complet des 15 missions dure 9 × 15 = **135 s**,
  indépendant du cycle de défilement de 22 s. La ligne surlignée est toujours
  celle de la mission affichée dans le détail ; les captures 07, 08 et 09
  montrent les trois moments alignés (1 / 15, 8 / 15, 15 / 15).
- **Moins de missions que la place disponible** : le script calcule
  `déplacement = hauteur de la piste − hauteur de la zone visible`. Si ce
  déplacement est inférieur ou égal à 8 px (par exemple 5 missions, état
  normal), le cycle est désactivé : **la liste reste fixe en haut, aucun
  défilement inutile**. Le défilement ne démarre que si la liste dépasse
  réellement la zone.
- **Captures fixes** : `&vue=1|8|15` choisit la mission surlignée et le détail ;
  `&pos=debut|milieu|fin` fige la position de la liste. Sans `pos`, le
  défilement automatique tourne en direct.

## Accessibilité à deux mètres (conséquence du défilement)

- **Taille de ligne minimale** : 71 px de hauteur, titre en 23 px gras (poids
  800) ; les badges (catégorie, état, échéance) sont en 11,5 px et restent une
  information secondaire, lisible de près seulement.
- **Espace entre les lignes** : 7 px de marge, soit un pas vertical de 78 px ;
  environ 10 lignes sont visibles dans 770 px.
- **Fondu** : 42 px en haut et en bas (environ une demi-ligne) ; les lignes
  entrent et sortent en fondu, et une ligne partiellement masquée par le fondu
  n'est pas lisible.
- **On ne peut pas lire deux lignes éloignées en même temps** : avec une
  liste qui défile et ~10 lignes visibles, l'œil suit une ligne à la fois ;
  la ligne mise en avant (surlignée) et le détail à droite sont la référence.
  La pause de 2 s en haut laisse le temps de lire les premières lignes.
- Une ligne met 2,6 s à traverser un pas de 78 px ; à 30 px/s le texte d'une
  ligne reste lisible environ 23 s dans la zone visible (770 − 71 = 699 px).

## Données d'exemple (FICTIVES)

Toutes les missions, services, heures et compteurs sont **inventés pour la
maquette**. Ils ne viennent pas de FabBoard / FabTrack et ne correspondent à
aucune donnée réelle.

### Grand panneau — 15 missions sans dépendance externe (fictives)

Missions chaudes (urgentes ou en retard) :

| # | Mission | Catégorie | État | Priorité / retard | Échéance |
|---|---|---|---|---|---|
| 1 | Préparer la commande de PLA pour les stages (épinglée) | Impression 3D | À faire | Urgente | Dans 1 j |
| 2 | Réparer le laser de la découpeuse | Maintenance | En cours | En retard 1 j | 29 déc. |
| 3 | Sécuriser le câblage de la CNC | Électronique | À faire | Urgente | Aujourd'hui |
| 4 | Remplacer le ventilateur du four | Maintenance | En cours | En retard 2 j | 28 déc. |

Le reste des missions (11) :

| # | Mission | Catégorie | État | Priorité | Échéance |
|---|---|---|---|---|---|
| 5 | Mettre à jour le parc informatique | Numérique | À faire | Haute | 12 janv. |
| 6 | Ranger le stock de contreplaqué | Bois | En cours | — | Dans 4 j |
| 7 | Refaire les masters des imprimantes 3D | Impression 3D | À faire | — | 18 janv. |
| 8 | Nettoyer le filtre de l'aspirateur à copeaux | Bois | À faire | — | 15 janv. |
| 9 | Commander des gants anti-coupure | Atelier | À faire | — | Dans 3 j |
| 10 | Vérifier les extincteurs de l'atelier | Sécurité | À faire | — | 3 janv. |
| 11 | Recharger la bobine de fil de soudure | Électronique | À faire | — | 4 janv. |
| 12 | Trier les chutes d'acrylique | Atelier | À faire | — | 20 janv. |
| 13 | Réparer la porte du local peinture | Maintenance | À faire | — | 25 janv. |
| 14 | Mettre à jour l'affichage des consignes | Communication | À faire | — | 28 janv. |
| 15 | Préparer l'inventaire de fin de trimestre | Gestion | À faire | — | 5 févr. |

Contrôle : 4 chaudes + 11 du reste = 15 ; 3 en cours (n° 2, 4, 6) ; 2 en
retard (n° 2, 4). Dans les états `?etat=charge` et `?etat=charge-echeance`, les
7 dernières lignes sont résumées par « +7 autres missions · 3 cette semaine ·
4 plus tard » ; dans `?etat=charge-scroll`, elles sont dans la liste qui défile.

### Widget « Dépendances externes » — 6 missions fictives, 3 services fictifs

| Service (fictif) | Picto | Ligne affichée | Catégorie | État | Échéance | « +1 » |
|---|---|---|---|---|---|---|
| **Support éditeur** (2) | casque | Renouveler la licence du logiciel | Logiciel | En attente | Dans 3 j | Installer la mise à jour annuelle |
| **Hébergement du site** (2) | globe | Rétablir le formulaire du site | Site web | En cours | Dans 2 j | Renouveler le certificat du site |
| **API HelloAsso** (2) | carte bancaire | Rétablir le lien d'adhésion | Adhésions | En cours | Dans 1 j (alerte) | Relancer le support pour les paiements |

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080. `?etat=charge-scroll` (+ `&vue=1|8|15`, `&pos=debut|milieu|fin`) : 15 missions, défilement automatique ; `?etat=charge` : 15 missions + résumé ; `?etat=charge-rot` : charge, mission 8 / 15 ; `?etat=charge-echeance` : par échéance ; `?etat=2` et `?etat=service2` : états v4. |
| `01-tableau-de-bord-pundus-1920x1080.png` | v4 : 5 missions sans dépendance externe + widget 4 missions / 2 services, mission 1 / 5. |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | v4 : rotation du grand panneau, mission 2 / 5. |
| `03-dependances-externes-service-en-avant-1920x1080.png` | v4 : service « Hébergement du site » mis en avant. |
| `04-charge-15-missions-1920x1080.png` | v5 : charge avec 4 chaudes + 4 du reste + ligne de résumé « +7 autres missions », widget 3 services. |
| `05-charge-rotation-mission-8-1920x1080.png` | v5 : charge, rotation mission 8 / 15. |
| `06-charge-variante-par-echeance-1920x1080.png` | v5 : variante Aujourd'hui / Cette semaine / Plus tard. |
| `07-charge-scroll-debut-1920x1080.png` | **v6 (a)** : charge-scroll, position **début** (piste à 0 px), mission 1 / 15 surlignée, détail 1 / 15. |
| `08-charge-scroll-milieu-1920x1080.png` | **v6 (b)** : charge-scroll, position **milieu** (270,5 px), mission 8 / 15 surlignée, détail 8 / 15. |
| `09-charge-scroll-fin-1920x1080.png` | **v6 (c)** : charge-scroll, position **fin** (541 px), mission 15 / 15 surlignée, détail 15 / 15. |

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices, le grain et les pictos sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
# défilement : ?etat=charge-scroll
# captures fixes : ?etat=charge-scroll&vue=1&pos=debut
#                  ?etat=charge-scroll&vue=8&pos=milieu
#                  ?etat=charge-scroll&vue=15&pos=fin
# autres états : ?etat=charge, ?etat=charge-rot, ?etat=charge-echeance,
#                ?etat=2, ?etat=service2
```

## Écrans v6 (charge-scroll)

### Écran 07 — début de liste

La piste est à 0 px (pause haute). On voit `Missions chaudes 4` et les lignes
1 à 4, puis `Le reste des missions 11` et les lignes 5 à 9 ; la ligne 9
(« Commander des gants anti-coupure ») entre en fondu en bas. La ligne 1 est
surlignée et le détail affiche `1 / 15`. Le widget droit reste à 6 missions /
3 services.

### Écran 08 — milieu de liste

La piste est à 270,5 px (milieu du déplacement). On voit la fin de la ligne 4
en fondu en haut, les lignes 5 à 12 (la 12 en fondu en bas). La ligne 8
(« Nettoyer le filtre de l'aspirateur à copeaux ») est surlignée et le détail
affiche `8 / 15` avec la note et la dernière étape de cette mission.

### Écran 09 — fin de liste

La piste est à 541 px (pause basse). On voit la ligne 6 en fondu en haut, puis
les lignes 7 à 15. La ligne 15 (« Préparer l'inventaire de fin de trimestre »)
est surlignée, le détail affiche `15 / 15` et la barre est à 100 %.

## Points à trancher par Steven

1. **Défilement des 15 lignes** : la liste complète (chaudes + reste) défile
   dans une seule zone à fondu. Préfère-t-il garder « Missions chaudes » fixe
   en haut et ne faire défiler que « Le reste des missions » (11 lignes) ?
2. **Vitesse et pauses** : 30 px/s, pause 2 s en haut et 2 s en bas, cycle
   22 s. Faut-il plus lent (25 px/s) ou plus rapide (35 px/s) ?
3. **Retour en haut** : retour instantané masqué par le fondu, ou remontée
   rapide visible ?
4. **Synchronisation** : rotation de 9 s indépendante du défilement (retenue
   ici). Faut-il plutôt que la rotation ne montre que les missions visibles
   dans la zone, ou qu'elle attende que la ligne surlignée soit visible ?
5. **Ligne de résumé** : conservée pour `?etat=charge` et
   `?etat=charge-echeance`, retirée de `?etat=charge-scroll`. Faut-il garder
   les deux variantes ou une seule ?
6. **Seuil de bascule** : à partir de combien de missions (par exemple plus de
   8 à faire) l'écran doit-il passer en défilement automatique ?
7. **Widgets retirés** (Timer, widgets du bas) : toujours en attente de
   décision, comme en v3 / v4.

## Vérifications

- Rendu Chromium (Cloud browser) : document **1920 × 1080** aux trois captures
  `charge-scroll` ; panneau gauche `scrollHeight = clientHeight = 972 px` ;
  détail droit 972 px ; widget Dépendances externes 552 px ; aucun texte
  tronqué (`scrollWidth <= clientWidth`).
- **Zone de défilement** : 721 × 770 px (de `y = 254` à `y = 1024`), 15 lignes
  de 71 px, piste de 1311 px, déplacement de 541 px, fondu de 42 px en haut et
  en bas (`mask-image`), `overflow: hidden` et `pointer-events: none` : aucun
  défilement manuel possible, aucune barre de défilement.
- **Mouvement mesuré dans le navigateur** (échantillonnage de la position) :
  - pause haute : `0,0 px` de 0,25 s à 2,00 s après le chargement, puis
    départ à 2,0 s ;
  - descente : **+7,5 px toutes les 250 ms = 30 px/s** exactement ;
  - arrivée en bas à 541 px (18,03 s après le départ), **pause basse :
    541,0 px pendant 2 s** (échantillons de 7,5 s à 9,0 s de la fenêtre),
    puis retour à 0,0 px ;
  - fluidité : 569 images en 9,5 s, intervalle moyen **16,67 ms** (60 i/s),
    maximum 16,8 ms, aucune image au-delà de 50 ms.
  - éléments fixes : positions du bandeau compteur et du titre du détail
    identiques avant/après 3,6 s de défilement.
- **Surlignage et détail alignés** : capture 07 = ligne 1 / détail 1 / 15 ;
  capture 08 = ligne 8 (visible, surlignée) / détail 8 / 15 ; capture 09 =
  ligne 15 (visible, surlignée) / détail 15 / 15.
- **Non-régression** : `?etat=charge`, `?etat=charge-rot`,
  `?etat=charge-echeance` et l'état normal (sans paramètre) vérifiés dans des
  iframes : mêmes hauteurs (972 / 552 px), résumé présent pour `charge` et
  `charge-echeance`, bloc défilement masqué partout ailleurs, compteurs
  « 15 », « 8 / 15 », « 1 / 15 », « 5 missions » inchangés.

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : pas de branchement aux vrais widgets ni aux
  API FabBoard / FabTrack / Open-Meteo ; les 15 missions, les 6 missions
  externes, les 3 services, l'heure, la météo et les compteurs sont des
  exemples fixes et **fictifs**.
- Les captures 07 à 09 sont des images fixes : elles ne montrent pas le
  mouvement en soi. La vitesse, les pauses et la boucle ont été mesurées dans
  le navigateur par échantillonnage, pas sur une TV physique.
- Pas de mesure réelle de lisibilité à deux mètres ; les tailles indiquées
  sont des valeurs de la maquette.
- Rotation réelle sur 135 s non simulée en continu : seuls trois instants
  alignés (1 / 15, 8 / 15, 15 / 15) sont capturés. La rotation de 9 s reste une
  indication de la maquette, comme dans les états v3 à v5.
- Rendu vérifié dans le Cloud browser à 1920 × 1080 seulement : pas d'autre
  résolution, pas d'orientation portrait, pas de thème Pundus sombre, pas de
  test de performance sur le matériel de la TV.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
