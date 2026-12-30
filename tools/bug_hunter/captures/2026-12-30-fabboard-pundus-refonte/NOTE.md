# FabBoard Pundus — proposition de tableau de bord complet (v3, 30/12/2026)

Maquette statique **hors application**, mise à jour après le « pourquoi pas » de
Steven sur la carte de la colonne de droite. Aucun fichier de l'application n'est
modifié, le skin Classique n'est pas touché et aucune PR n'a été ouverte.

## Ce qui change en v3

- La liste compacte de missions dans la colonne de droite (ancien écran 03) est
  supprimée : elle répétait les cinq missions du grand panneau et coupait la
  cinquième ligne.
- Elle est remplacée par une carte **« Mission en avant »** : un résumé condensé
  de la mission actuellement en rotation dans le grand panneau, la même que celle
  marquée `1 / 5` ou `2 / 5`.
- La carte suit la rotation : l'écran 03 montre la mission 1 / 5, l'écran 04
  montre la mission 2 / 5, comme le grand panneau au même instant.
- Le reste de la maquette ne change pas : pas de logo, pas de roue crantée, pas de
  tuiles du bas, pas de boutons ronds ; Heure actuelle et Météo restent en haut de
  la colonne de droite. Le fond sombre grainé et les feuilles vertes restent.

## Contenu de la carte « Mission en avant »

- En-tête avec picto drapeau, libellé court **« MISSION EN AVANT »** et rang de
  rotation `1 / 5` ou `2 / 5`.
- Titre de la mission sur 3 lignes pour la mission 1, 2 lignes pour la mission 2,
  sans troncature.
- Badges catégorie / état / priorité / échéance sur une seule ligne.
- Encadré **Dernière étape** avec le texte de l'étape, l'auteur et la date.
- Rang de l'étape affiché : **« Étape 3 sur 3 »** pour la mission 1 et
  **« Étape 4 sur 4 »** pour la mission 2. C'est le rang de la dernière étape,
  cohérent avec le grand panneau ; ce n'est pas « étape 1 sur 3 ».
- Barre de progression de la rotation (`1 / 5` à 20 %, `2 / 5` à 40 %) et mention
  « Suit la mission du grand panneau ».
- Aucune liste, aucun défilement, aucun texte coupé.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080. `?etat=2` : rotation du grand panneau seule ; `?etat=featured` : carte Mission en avant sur la mission 1 ; `?etat=featured2` : carte Mission en avant sur la mission 2, synchronisée avec le grand panneau. |
| `01-tableau-de-bord-pundus-1920x1080.png` | Écran complet, troisième carte = Compte à rebours (mission 1 / 5). |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | Écran complet, rotation du grand panneau (mission 2 / 5), troisième carte = Compte à rebours. |
| `03-colonne-droite-mission-en-avant-1920x1080.png` | Variante : carte **Mission en avant** à la place du Timer ; mission 1 / 5, identique au grand panneau. |
| `04-colonne-droite-mission-en-avant-rotation-1920x1080.png` | Variante : même carte après rotation ; mission 2 / 5, identique au grand panneau. |

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices, le grain et les pictos sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
# variantes : index.html?etat=2, index.html?etat=featured, index.html?etat=featured2
```

## Écrans

### Écran 01 — tableau de bord complet (Timer)

Fond sombre grainé et feuilles vertes. Grand panneau Missions en pleine hauteur :
compteur **5 missions à faire** + badge **2 en cours · 1 en retard**, **Missions
chaudes** (2), **Le reste des missions** (3), détail de la mission 1 / 5 en
rotation à droite du même cadre. Colonne de droite : Heure actuelle, Météo,
Compte à rebours (`00:42:18`, fermeture 18:30). Aucun logo, aucune tuile, aucun
bouton.

### Écran 02 — rotation du grand panneau (Timer)

Même écran avec la rotation suivante : le détail passe à **« Réparer le laser de
la découpeuse »** (Maintenance, En cours, En retard 1 j, 4 étapes, Steven Loritz),
repère **2 / 5**, ligne surlignée déplacée dans « Missions chaudes ». La troisième
carte reste le Timer.

### Écran 03 — carte Mission en avant, mission 1 / 5

La troisième carte remplace le Timer par le résumé de la mission en rotation :
titre **« Préparer la commande de PLA pour les stages »**, badges Impression 3D /
À faire / Urgente / Dans 1 j, dernière étape **« Recensement des bobines
restantes »** (Mawen, 28/12/2026, **Étape 3 sur 3**), repère `1 / 5` et barre à
20 %. Le grand panneau affiche la même mission et la ligne 1 est surlignée.

### Écran 04 — carte Mission en avant, mission 2 / 5

Même écran après rotation : la carte et le grand panneau montrent tous les deux
**« Réparer le laser de la découpeuse »**, badges Maintenance / En cours / En
retard 1 j / 29 déc., dernière étape **« Diagnostic du miroir fait, commande du
tube laser »** (Steven Loritz, 29/12/2026, **Étape 4 sur 4**), repère `2 / 5` et
barre à 40 %. La ligne 2 est surlignée dans le grand panneau.

## Points à trancher par Steven

1. **Troisième carte par défaut** : garder le **Timer** (écrans 01 et 02), la
   **carte Mission en avant** (écrans 03 et 04), ou les faire alterner ?
2. **Rang de l'étape** : la carte affiche le rang de la dernière étape
   (`Étape 3 sur 3`, `Étape 4 sur 4`) pour rester cohérente avec le grand panneau.
   Faut-il un autre libellé (par exemple « 3 étapes sur 3 ») ou le nombre total
   seulement ?
3. **Contenu de la carte** : la note complète n'est pas reprise, seuls le titre,
   les badges et la dernière étape le sont. Faut-il ajouter une ligne de note
   courte ou garder cette version condensée ?
4. **Widgets retirés du bas** : Activités récentes, Imprimantes, Compteurs et
   Répartition activités n'apparaissent plus sur cet écran principal. Les placer
   sur un second slide, les intégrer à la colonne de droite, ou les retirer aussi
   de l'écran mural ?
5. **Accent du panneau Missions** : rouge Pundus utilisé ici (liseré du compteur,
   ligne active, barre de rotation). Garder ce rouge ou revenir à la teinte
   « planning » jaune avec le rouge en option ?
6. **Grand vide du panneau de détail** : le détail est en haut et la progression
   en bas, avec le filigrane au centre. Garder cette respiration ou ajouter une
   information (par exemple la liste complète des étapes, si l'API l'expose) ?
7. **Identité Pundus** : logo et légende supprimés. L'onglet « MISSIONS » et le
   style papier suffisent-ils, ou faut-il une petite signature discrète ailleurs ?
8. **Aide et veille** : boutons ronds supprimés. Confirmer qu'aucun raccourci de
   ce type n'est nécessaire sur l'écran mural.

## Vérifications

- Rendu Chromium headless en **1920 × 1080** : document 1920 × 1080, aucun
  débordement horizontal ou vertical aux quatre états.
- Panneau Missions : 1396 × 980 px, de `y = 68` à `y = 1048`.
- Colonne de droite : 440 × 1020 px, de `y = 28` à `y = 1048`.
- Carte Mission en avant : 440 × 560 px, contenu intérieur 432 × 552 px,
  `scrollHeight = clientHeight`, aucun défilement interne.
- Les quatre badges tiennent sur une seule ligne ; le titre n'est pas tronqué
  (3 lignes pour la mission 1, 2 lignes pour la mission 2).
- Synchronisation vérifiée : titre et rang (`1 / 5` ou `2 / 5`) identiques entre
  la carte de droite et le grand panneau ; barres à 20 % et 40 %.
- Aucun élément de l'ancienne liste compacte ni des tuiles / logo / boutons
  n'est présent dans le DOM.

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : pas de branchement aux vrais widgets ni aux API
  FabBoard / FabTrack / Open-Meteo ; les valeurs (missions, heure, météo, timer)
  sont des exemples fixes.
- Rendu vérifié dans Chromium headless à 1920 × 1080 seulement : pas de TV
  physique, pas d'autre résolution ni d'orientation portrait, pas de thème Pundus
  sombre.
- Les interactions, la rotation en direct et les états d'erreur / de repli ne sont
  pas simulés : les écrans 02, 03 et 04 sont des états statiques.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
