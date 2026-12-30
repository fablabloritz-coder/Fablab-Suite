# FabBoard Pundus — proposition de tableau de bord complet (v2, 30/12/2026)

Maquette statique **hors application**, mise à jour après le retour de Steven.
Aucun fichier de l'application n'est modifié, le skin Classique n'est pas touché
et aucune PR n'a été ouverte.

## Ce qui a été retiré

- Le grand logo **Pundus** et sa légende « FABBOARD · LORITZ'LAB » en haut à gauche.
- La roue crantée de réglages à droite du bandeau.
- Toute la rangée de tuiles du bas (Missions, Activités, Imprimantes, Timer,
  Compteurs, Répartition).
- Les deux boutons ronds **aide** et **veille**.

Raison : l'écran mural ne reçoit aucune interaction humaine.

## Ce qui a grandi

- Le **panneau Missions** commence maintenant en haut de l'écran (onglet à 26 px
  du bord) et va jusqu'à 32 px du bas : cadre de **1396 × 980 px** contre
  1416 × 698 px avant. Les lignes de missions sont plus aérées, la typographie
  du détail et de la liste est agrandie.
- La **colonne de droite** monte à 28 px du haut et descend à 32 px du bas :
  **440 × 1020 px** contre 416 × 834 px avant. Heure actuelle et Météo sont plus
  grandes, la troisième carte occupe toute la hauteur restante.
- Le fond sombre grainé et les grandes feuilles vertes décoratives restent,
  visibles en haut et sur les bords.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080. `index.html?etat=2` montre la rotation suivante ; `index.html?etat=compact` remplace le Timer par le second widget Missions. |
| `01-tableau-de-bord-pundus-1920x1080.png` | Écran complet sans logo, sans tuiles, sans boutons ; troisième carte = Compte à rebours (mission 1 / 5 en avant). |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | Même écran complet après rotation : mission 2 / 5 en avant, ligne surlignée déplacée. |
| `03-colonne-droite-missions-compacte-1920x1080.png` | Variante : le second widget Missions compact remplace le Compte à rebours dans la colonne de droite. |

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices, le grain et les pictos sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
# variantes : index.html?etat=2 et index.html?etat=compact
```

## Écran 01 — tableau de bord complet

- Fond sombre grainé, feuilles vertes décoratives en haut et sur les bords.
- **Panneau Missions** en pleine hauteur, onglet « MISSIONS » avec picto drapeau :
  - À gauche : compteur **5 missions à faire** + badge **2 en cours · 1 en retard**,
    section **Missions chaudes** (2 missions) puis **Le reste des missions** (3 missions).
    Les lignes du reste s'étirent pour occuper la hauteur ; notes coupées aux
    espaces, étiquettes catégorie / état / priorité / échéance, épingle visible.
  - À droite : détail complet en rotation (note, dernière étape avec nombre
    d'étapes, auteur, catégorie, état, échéance), repère **1 / 5** et barre de
    progression. Aucun bouton « Voir détails », aucun texte de sélection.
- **Colonne de droite** :
  - **Heure actuelle** : `14:32:08`, « mercredi 30 décembre », Loritz'Lab / Nancy.
  - **Météo** : `7°C`, « Couvert », Nancy, France.
  - **Compte à rebours** : carte jaune du widget Timer, `00:42:18`, cible
    « Fermeture de l'atelier · 18:30 ».

## Écran 02 — rotation du détail

Même écran avec l'état de rotation suivant, toutes les 9 s et sans clic :
le détail passe à **« Réparer le laser de la découpeuse »** (Maintenance, En cours,
En retard 1 j, 4 étapes, Steven Loritz), le repère passe à **2 / 5** et la ligne
surlignée dans « Missions chaudes » se déplace.

## Écran 03 — second widget Missions compact dans la colonne de droite

La troisième carte de la colonne de droite n'est plus le Timer : c'est un second
widget **Missions** au format petit cadre, qui reprend le repli prévu en PR #617.

- Liste seule, **sans panneau de détail et sans rotation**.
- En-tête « MISSIONS » avec picto drapeau et badge total `5`.
- Compteur **5 missions à faire** + badge **2 en cours · 1 en retard**.
- **Missions chaudes** en premier (2 lignes), puis **Le reste des missions**.
- Aucune ligne surlignée dans ce petit cadre : la rotation reste dans le grand
  panneau Missions, qui conserve son détail 1 / 5.
- Quatre lignes sont visibles (2 chaudes + 2 du reste) ; la cinquième ligne
  (« Refaire les masters des imprimantes 3D ») est coupée par manque de place,
  sans réduire la taille du texte. Les notes trop longues sont coupées proprement
  en fin de ligne avec ellipsis.
- Cette variante est utile si Steven veut voir deux widgets Missions côte à côte :
  le grand pour le détail en rotation, le petit pour la liste condensée.

## Points à trancher par Steven

1. **Troisième carte de la colonne de droite** : garder le **Timer** par défaut
   (écran 01), le **Missions compact** (écran 03), ou les faire alterner ?
2. **Missions compactes** : est-ce que 2 missions chaudes + 2 du reste visibles
   (1 ligne coupée) conviennent, ou faut-il plutôt 1 chaude complète + 3 du reste ?
3. **Widgets retirés du bas** : Activités récentes, Imprimantes, Compteurs et
   Répartition activités n'apparaissent plus sur cet écran principal. Les placer
   sur un second slide, les intégrer à la colonne de droite, ou les retirer aussi
   de l'écran mural ?
4. **Accent du panneau Missions** : la maquette utilise le rouge Pundus (liseré du
   compteur, ligne active, barre de rotation). Garder ce rouge ou revenir à la
   teinte « planning » jaune avec le rouge en option ?
5. **Grand vide du panneau de détail** : le détail est en haut et la progression
   en bas, avec le filigrane au centre. Garder cette respiration ou ajouter une
   information (par exemple la liste complète des étapes, si l'API l'expose) ?
6. **Identité Pundus** : le logo et la légende sont supprimés. L'onglet « MISSIONS »
   et le style papier suffisent-ils, ou faut-il une petite signature discrète
   ailleurs (par exemple dans un coin du cadre) ?
7. **Aide et veille** : les boutons ronds sont supprimés. Confirmer qu'aucun
   raccourci de ce type n'est nécessaire sur l'écran mural.

## Vérifications

- Rendu Chromium headless en **1920 × 1080** : document 1920 × 1080, aucun
  débordement horizontal ou vertical aux trois états.
- Panneau Missions : 1396 × 980 px, de `y = 68` à `y = 1048`.
- Colonne de droite : 440 × 1020 px, de `y = 28` à `y = 1048`.
- Grand panneau : 5 lignes visibles, aucun défilement interne
  (`scrollHeight = clientHeight`).
- Variante compacte : 4 lignes visibles, 1 ligne coupée, carte 440 × 560 px,
  aucun défilement interne ; Timer masqué.
- Rotation : ligne active 1 → 2 et détail 1 / 5 → 2 / 5.
- Logo, roue crantée, tuiles et boutons ronds absents du DOM.

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : pas de branchement aux vrais widgets ni aux API
  FabBoard / FabTrack / Open-Meteo ; les valeurs (missions, heure, météo, timer,
  compteurs) sont des exemples fixes.
- Rendu vérifié dans Chromium headless à 1920 × 1080 seulement : pas de TV
  physique, pas d'autre résolution ni d'orientation portrait, pas de thème Pundus
  sombre.
- Les interactions, la rotation en direct et les états d'erreur / de repli ne sont
  pas simulés : les écrans 02 et 03 sont des états statiques.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
