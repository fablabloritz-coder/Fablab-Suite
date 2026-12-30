# FabBoard Pundus — proposition de tableau de bord complet (30/12/2026)

Maquette statique **hors application** pour montrer à Steven l'esprit du tableau de
bord complet inspiré de l'image de référence Pundus « Domino Magic & Adventure ».
Aucun fichier de l'application n'est modifié, le skin Classique n'est pas touché,
et aucune PR ni fusion n'a été faite pour ce tour.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080, polices locales, grain et pictos repris de `FabBoard/static/pundus/`. `index.html?etat=2` montre l'état de rotation suivant. |
| `01-tableau-de-bord-pundus-1920x1080.png` | Écran principal : mission n° 1 en avant (1 / 5). |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | Même écran après rotation : mission n° 2 en avant (2 / 5), surlignage déplacé. |

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices et le grain sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
```

## Écran 01 — tableau de bord complet

- **Fond et décor** : fond sombre uni avec grain de papier, grandes feuilles vertes
  dessinées en haut et sur les bords gauche / droit, derrière les panneaux.
- **En-tête** : logo **Pundus** dessiné en haut à gauche avec sa légende
  « FABBOARD · LORITZ'LAB », et roue crantée de réglages à droite du bandeau.
- **Grand panneau Missions** (celui de la PR #617, conservé dans son principe) :
  onglet « MISSIONS » avec picto drapeau, deux panneaux dans le même cadre.
  - À gauche : compteur **5 missions à faire** + badge **2 en cours · 1 en retard**,
    section **Missions chaudes** (2 missions) puis **Le reste des missions** (3 missions).
    Lignes translucides alternées, étiquettes catégorie / état / priorité / échéance,
    épingle visible, note coupée aux espaces, ligne active surlignée sans clignotement.
  - À droite : détail complet de la mission en rotation (note, dernière étape avec
    nombre d'étapes, auteur, catégorie, état, échéance), repère de progression
    « 1 / 5 » et barre animée ; aucun bouton « Voir détails », aucun texte de sélection.
- **Colonne de droite** :
  - **Heure actuelle** : papier beige, date « mercredi 30 décembre », grande horloge
    `14:32:08`.
  - **Météo** : carte bleue, picto météo dessiné, `7°C`, « Couvert », « Nancy, France ».
  - **Compte à rebours** : carte jaune du widget Timer (choisie à la place d'une
    seconde carte « Mission sélectionnée », puisque le détail est déjà dans le cadre
    Missions) : `00:42:18`, cible « Fermeture de l'atelier · 18:30 ».
- **Rangée du bas** : six grandes tuiles colorées façon jeu de société, avec picto
  dessiné, libellé en majuscules et valeur réelle du widget :
  1. **MISSIONS** (rouge) — `5 à faire · 2 en cours`
  2. **ACTIVITÉS** (corail) — `12 aujourd'hui`
  3. **IMPRIMANTES** (vert) — `2 en cours · 1 prête`
  4. **TIMER** (jaune) — `42:18 · fermeture 18:30`
  5. **COMPTEURS** (bleu) — `128 interventions`
  6. **RÉPARTITION** (menthe) — `3 services · 128`
  À droite, deux boutons ronds beige : **?** (aide) et **power** (veille de l'écran).

## Écran 02 — rotation du détail

Même tableau de bord, avec la rotation autonome du panneau droit toutes les 9 s :
le détail passe à **« Réparer le laser de la découpeuse »** (Maintenance, En cours,
En retard 1 j, 4 étapes, auteur Steven Loritz), le repère passe à **2 / 5** et la
barre progresse. La ligne correspondante dans « Missions chaudes » devient la ligne
surlignée ; la première reprend son fond normal. Les compteurs, la colonne de droite,
les tuiles et le décor restent identiques : aucun clic n'est nécessaire.

## Correspondance proposée entre les tuiles et FabBoard

| Tuile de la maquette | Widget ou raccourci FabBoard | Pourquoi |
|---|---|---|
| Missions | Widget **Missions** | Le grand panneau reste au centre ; la tuile résume le nombre à faire / en cours. |
| Activités | Widget **Activités récentes** | Résumé du jour sans ouvrir un second grand panneau. |
| Imprimantes | Widget **Imprimantes** | État du parc 3D en un coup d'œil. |
| Timer | Widget **Timer** | Compte à rebours vers la fermeture ou un temps fort de l'atelier. |
| Compteurs | Widget **Compteurs Fabtrack** | Total interventions et volumes, cohérent avec le panneau Pundus bleu. |
| Répartition | Widget **Répartition activités** | Donne la tendance par service / type d'activité. |
| Aide / power | Raccourcis d'affichage | Aide à l'écran et veille ; à relier à la télécommande ou au poste kiosque, car il n'y a ni souris ni clic. |

## Points à trancher par Steven

1. **Rôle des tuiles du bas** : résumés passifs des widgets (proposition actuelle) ou
   raccourcis vers d'autres slides / écrans ? Faut-il garder les six, ou passer à
   quatre tuiles plus grandes (Missions, Imprimantes, Timer, Compteurs) ?
2. **Carte jaune de la colonne droite** : garder le **Timer** à la place de la carte
   « Mission sélectionnée » de l'image de référence, ou préférer un autre widget ?
3. **Widgets absents de l'image** : Tournée du jour et Menu de la semaine sont
   masqués par défaut ; Image, Texte libre, Dépendances externes et le détail des
   statistiques n'ont pas de place dédiée ici. Les mettre sur un second slide, ou
   remplacer certaines tuiles / cartes ?
4. **Accent du panneau Missions** : la maquette utilise le rouge Pundus en accent
   (liseré du compteur, ligne active, barre de rotation). Garder ce rouge par défaut
   ou conserver la teinte « planning » jaune avec le rouge en option ?
5. **Boutons ronds** : boutons réellement utiles (aide, veille) ou simple décor ?
   Sans souris, il faut décider comment ils sont déclenchés (télécommande, clavier,
   automatisme).
6. **Légende du logo** : « FABBOARD · LORITZ'LAB » (proposé) ou une accroche plus
   ludique dans l'esprit « Domino Magic & Adventure » ?
7. **Densité** : le grand panneau Missions montre ici 5 lignes complètes. Faut-il
   privilégier plus de lignes (quitte à réduire les notes) ou garder ce confort de
   lecture pour une TV murale à 1920 × 1080 ?

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : elle n'est pas branchée aux vrais widgets ni aux
  API FabBoard / FabTrack / Open-Meteo ; les valeurs (missions, heure, météo, timer,
  compteurs, imprimantes) sont des exemples réalistes fixes.
- Rendu vérifié dans Chromium headless à 1920 × 1080 uniquement ; pas de TV physique,
  pas d'autre résolution ni d'orientation portrait, pas de thème Pundus sombre.
- Les interactions, la rotation en direct et les états d'erreur / de repli ne sont pas
  simulés ; l'écran 02 montre l'état statique suivant de la rotation.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
