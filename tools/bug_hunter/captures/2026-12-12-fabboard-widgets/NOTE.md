# FabBoard — widgets à la charte, maquette avant / après

Date : 12 décembre 2026. Aucun code FabBoard n’est modifié dans cette pièce.
Les deux pages sont des maquettes statiques. Elles servent à choisir un habillage,
pas à changer la logique ni les pages de l’application.

- Avant : [avant.html](avant.html) · [capture 1440 px](avant-board-1440.png)
- Après : [apres.html](apres.html) · [capture 1440 px](apres-board-1440.png)
- TV plein écran : [capture 1920 × 1080](apres-tv-plein-ecran-1920x1080.png)

## 1. Inventaire des widgets

FabBoard a deux sorties : **board TV** = écran 1 (`/`) et **board écran** =
écran 2 (`/ecran/2`). Aucun widget n’est réservé à une sortie : chacun peut
être placé sur une slide de l’écran 1 ou de l’écran 2. La colonne « Défaut »
indique seulement ce que la slide créée automatiquement utilise aujourd’hui,
sur l’écran 1.

| Widget | Ce qu’il affiche | Board TV | Board écran | Défaut |
|---|---|:---:|:---:|:---:|
| Horloge | Heure, date, semaine, fond au choix | Oui | Oui | — |
| Compteurs Fabtrack | 4 totaux : interventions, filament, découpe, papier | Oui | Oui | Oui |
| Activités Fabtrack | Dernières consommations avec machine, auteur, date | Oui | Oui | Oui |
| Stats Fabtrack | Répartition par type d’activité, barres et total | Oui | Oui | Oui |
| Consommations Fabtrack | Liste détaillée des dernières consommations | Oui | Oui | — |
| État machines | Machines Fabtrack et badge de statut | Oui | Oui | — |
| Missions Fabtrack | Kanban À faire / En cours / Terminé | Oui | Oui | Oui |
| Dépendances externes | Missions en attente d’un service, groupées et défilantes | Oui | Oui | — |
| Dépassements de seuil | Saisies au-dessus du seuil sur 7 jours | Oui | Oui | — |
| Tournée du jour | Arrêts Pronote exposés par PretGo, salles, élèves, compteur | Oui | Oui | — |
| Menu de la semaine | Menus midi / soir, jour courant, allergènes, labels | Oui | Oui | — |
| Imprimantes 3D | Imprimantes Repetier / PrusaLink, statut, progression | Oui | Oui | Oui |
| Météo | Température, icône, description, humidité, vent | Oui | Oui | — |
| Texte libre | Titre et texte HTML, taille et alignement | Oui | Oui | — |
| Image | Image uploadée, contain / cover / fill | Oui | Oui | — |
| Vidéo | Vidéo locale, YouTube ou Dailymotion | Oui | Oui | — |
| Timer | Compte à rebours vers une date et une heure | Oui | Oui | — |
| GIF | GIF local ou URL directe | Oui | Oui | — |
| Page web | Page HTTP(S) dans un iframe persistant | Oui | Oui | — |

La slide par défaut utilise 5 widgets sur 6 emplacements. Le 6e emplacement
reste vide et transparent. Tous les widgets ci-dessus sont disponibles dans
l’éditeur de slides ; aucun n’est supprimé ni renommé par la maquette.

## 2. Ce qui change visuellement dans l’après

- Fond encre plus profond, surfaces `#191d24`, bordures `#2b313b`, texte
  `#f2f3f5` : les mêmes jetons sombres que la suite.
- Accent `#75c4ed` pour les chiffres, barres, liens et états actifs.
- Violet FabBoard conservé pour les icônes de titre (identité de l’app) ;
  aucun vert Fabtrack n’est utilisé comme couleur d’identité.
- Cartes à 12 px de rayon, en-têtes en casse normale, badges en pastille.
- Transitions de 140 ms, apparition de 160 ms, coupées si le système demande
  moins d’animations.
- Points de slide retirés de l’après : le board TV reste plein écran, sans
  aucune barre.

## 3. Ce qui ne change pas

- La grille 3 × 2, les mêmes 5 widgets aux mêmes positions, le 6e vide.
- Les mêmes tailles de cellules et la même densité de texte.
- Les données, les libellés, les options et le comportement des widgets.
- Les 17 gabarits, le réglage des colonnes et des lignes, l’échelle 1× à 4×,
  les 8 polices, le mode sombre, les fonds de slide, le planning, les deux
  écrans, les orientations, le bandeau d’état, la pause et les médias.
- Les pages Slides, Paramètres et Médias : un seul profil, hamburger accepté,
  aucune barre sur la TV. Ces pages ne sont pas dans la maquette.

## 4. Fidélité de la copie « avant »

La copie reprend le balisage et les valeurs de `dashboard.css` et des gabarits
de widgets : grille, gouttières, rayons, tailles, couleurs et en-têtes.
Elle n’est pas une capture de la base de Steven :

- les données sont un jeu d’exemple réaliste, pas les données du serveur ;
- la capture utilise les icônes Bootstrap locales ; l’emoji calendrier des
  missions est remplacé par l’icône `calendar3` pour que la capture soit nette ;
- la maquette montre la slide par défaut, pas les slides personnalisées de
  Steven. Les personnalisations ne sont donc pas représentées une par une.

## 5. Trois points à trancher

1. **Compteurs : 3 + 1 ou 2 × 2 ?** L’après conserve la grille actuelle :
   trois compteurs en haut, le quatrième seul en dessous. Un 2 × 2 remplirait
   mieux la carte, mais change la disposition. Je recommande de garder 3 + 1
   pour cette pièce, puis de décider séparément.
2. **Couleurs des compteurs : bleu unique ou code couleur ?** L’après met les
   quatre chiffres en bleu accent. L’avant utilisait quatre couleurs. Garder
   quatre couleurs est possible, mais s’éloigne de la charte.
3. **Points de slide : retirés ou discrets ?** L’après les retire pour un
   plein écran strict. Si Steven veut garder le repère de slide, je remets une
   pastille très discrète, sans barre.

## 6. Livraison

Aucun changement de code FabBoard, PretGo ou Fabtrack. Aucun tag, aucune
release, aucune fusion de la PR #322. Les fichiers sont sur une branche dédiée,
avec une PR brouillon vers `beta`.
