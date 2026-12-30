# FabBoard Pundus — proposition de tableau de bord complet (v4, 30/12/2026)

Maquette statique **hors application**, mise à jour après le retour de Steven sur
le second widget : il est spécialisé sur les missions qui **dépendent de services
externes**. Aucun fichier de l'application n'est modifié, le skin Classique n'est
pas touché et aucune PR n'a été ouverte.

## Ce qui change en v4

- Le Compte à rebours et la carte « Mission en avant » de la colonne de droite
  sont remplacés par un widget **« Dépendances externes »**.
- Le grand panneau de gauche (pleine hauteur) montre désormais les **missions à
  faire sans dépendance à un service externe** : compteur **5 missions à faire**
  (2 en cours · 1 en retard), **Missions chaudes** (2), **Le reste des missions**
  (3), détail de la mission en rotation toutes les 9 s avec repère `1 / 5` puis
  `2 / 5`, mise en avant de la ligne active. Rien ne change dans ce panneau.
- Le widget de droite liste **uniquement les missions liées à un service
  externe**, **groupées par service**, sur le même moule Pundus que le grand
  panneau : bandeau de titre (picto globe, « DÉPENDANCES EXTERNES », compteur
  **4 missions**), sous-bandeau « 2 services · groupées par service », un encadré
  par service avec picto, nom du service et nombre de missions, puis les lignes
  de mission avec accent de catégorie, titre, badges catégorie / état / échéance.
- Le reste ne change pas : pas de logo, pas de roue crantée, pas de tuiles du
  bas, pas de boutons ronds ; Heure actuelle et Météo en haut de la colonne de
  droite ; fond sombre grainé et feuilles vertes ; accent rouge Pundus ; chaque
  code couleur est accompagné d'un texte, d'un picto ou d'un symbole.

## Données d'exemple (FICTIVES)

Les missions et les services ci-dessous sont **inventés pour la maquette**. Ils
ne viennent pas de FabBoard / FabTrack et ne correspondent à aucune donnée réelle.

### Grand panneau — 5 missions sans dépendance externe (inchangées)

1. **Préparer la commande de PLA pour les stages** — Impression 3D, À faire,
   Urgente, Dans 1 j, étape 3 sur 3 (Mawen, 28/12/2026).
2. **Réparer le laser de la découpeuse** — Maintenance, En cours, En retard 1 j,
   29 déc., étape 4 sur 4 (Steven Loritz, 29/12/2026).
3. **Mettre à jour le parc informatique** — Numérique, À faire, Haute, 12 janv.
4. **Ranger le stock de contreplaqué** — Bois, En cours, Dans 4 j.
5. **Refaire les masters des imprimantes 3D** — Impression 3D, À faire, 18 janv.

### Widget « Dépendances externes » — 4 missions fictives, 2 services fictifs

| Service (fictif) | Picto | Mission (fictive) | Catégorie | État | Échéance |
|---|---|---|---|---|---|
| **Support éditeur** (2) | casque | Renouveler la licence du logiciel | Logiciel | En attente | Dans 3 j |
| **Support éditeur** (2) | casque | Installer la mise à jour annuelle | Logiciel | À faire | 8 janv. |
| **Hébergement du site** (2) | globe | Rétablir le formulaire du site | Site web | En cours | Dans 2 j |
| **Hébergement du site** (2) | globe | Renouveler le certificat du site | Site web | À faire | En retard 1 j (symbole triangle) |

- Les deux services sont regroupés dans deux encadrés distincts, avec le nombre
  de missions du groupe en badge sombre.
- Chaque ligne montre le titre de la mission, le badge de catégorie (accent de
  couleur à gauche de la ligne), l'état et l'échéance. Pas de note, pas de
  détail, pas de rotation, pas de défilement, pas de ligne coupée.
- L'échéance « En retard 1 j » est un badge sombre avec un picto triangle
  d'alerte ; les autres échéances ont un picto horloge ou calendrier. L'état
  « En attente » est un badge jaune pâle, « À faire » bleu pâle, « En cours »
  saumon, toujours avec le texte de l'état (le code couleur n'est jamais seul).
- Pied de carte : « Suit l'option « Dépendances externes » du widget Missions. »
  pour rappeler le lien avec l'option existante du produit.

## Tenue dans la colonne de 440 px

Le widget occupe la troisième carte de la colonne de droite : **440 × 560 px**
(de `y = 488` à `y = 1048`), sous Heure actuelle (222 px) et Météo (206 px).
Avec 2 services et 4 lignes au total, tout le contenu tient sans défilement ni
troncature (`scrollHeight = clientHeight = 552 px`). La limite retenue est donc
**4 lignes au total pour 2 services** ; au-delà, il faudrait masquer des badges
(échéance), réduire à 3 lignes, ou passer à la variante plus large ci-dessous.

**Variante plus large (non réalisée)** : comme le contenu tient dans la colonne
de 440 px avec 4 lignes, aucune variante plus large n'a été capturée. Si Steven
veut plus de 4 missions externes ou 3 services, la variante proposée est un
bandeau « Dépendances externes » en bas du grand panneau (pleine largeur,
environ 1396 px, une colonne par service) ou une deuxième colonne à droite du
grand panneau. Elle pourra être produite sur demande.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080. `?etat=2` : rotation du grand panneau (mission 2 / 5) ; `?etat=service2` : service « Hébergement du site » mis en avant dans le widget. Sans paramètre : mission 1 / 5, aucun service mis en avant. |
| `01-tableau-de-bord-pundus-1920x1080.png` | Écran complet avec les deux widgets ; grand panneau sur la mission 1 / 5, widget « Dépendances externes » (4 missions, 2 services). |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | Même écran après rotation du grand panneau : mission 2 / 5 (« Réparer le laser de la découpeuse »), widget inchangé. |
| `03-dependances-externes-service-en-avant-1920x1080.png` | Variante d'état : service **Hébergement du site** mis en avant (encadré jaune, liseré rouge, badge « En avant »), grand panneau sur la mission 1 / 5. |

Les anciennes captures `03-colonne-droite-mission-en-avant-*` et
`04-colonne-droite-mission-en-avant-rotation-*` (Timer et carte Mission en avant)
sont supprimées.

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices, le grain et les pictos sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
# variantes : index.html?etat=2, index.html?etat=service2
```

## Écrans

### Écran 01 — tableau de bord complet (mission 1 / 5)

Fond sombre grainé et feuilles vertes. Grand panneau Missions en pleine hauteur
(1396 × 980 px) : compteur **5 missions à faire** + badge **2 en cours · 1 en
retard**, **Missions chaudes** (2), **Le reste des missions** (3), détail de la
mission 1 / 5 en rotation à droite du même cadre. Colonne de droite (440 ×
1020 px) : Heure actuelle, Météo, puis widget **Dépendances externes**
(4 missions, 2 services, 4 lignes). Aucun logo, aucune tuile, aucun bouton.

### Écran 02 — rotation du grand panneau (mission 2 / 5)

Le détail passe à **« Réparer le laser de la découpeuse »** (Maintenance, En
cours, En retard 1 j, 4 étapes, Steven Loritz), repère **2 / 5**, ligne
surlignée déplacée dans « Missions chaudes ». Le widget « Dépendances
externes » ne change pas.

### Écran 03 — service « Hébergement du site » mis en avant

Le groupe **Hébergement du site** est mis en avant dans le widget : encadré
jaune pâle, liseré rouge, ombre rouge, badge rouge **« En avant »** avec picto
lecture, nom du service légèrement réduit pour que le badge et le compteur `2`
tiennent sur la même ligne. Le grand panneau reste sur la mission 1 / 5.

## Points à trancher par Steven

1. **Limite de lignes** : le widget montre 4 missions sur 2 services dans
   440 px. Faut-il couper à 4 lignes (et afficher « + N autres »), limiter à
   3, ou passer à la variante plus large sous le grand panneau ?
2. **Variante plus large** : à produire seulement si le nombre de missions
   externes dépasse 4 ou les services dépassent 2.
3. **Mise en avant d'un service** : rotation automatique entre les services
   (comme le grand panneau), service en avant seulement si une mission externe
   est en retard, ou aucun, comme sur les écrans 01 et 02 ?
4. **Badge d'état « En attente »** : nouvel état ajouté pour la maquette (jaune
   pâle). Existe-t-il déjà dans FabBoard / FabTrack, ou faut-il se limiter aux
   états existants (À faire, En cours, En retard) ?
5. **Regroupement par service** : l'option « Dépendances externes » du widget
   Missions a un groupement optionnel par service. Le groupement est-il actif
   par défaut dans ce widget dédié ?
6. **Compteur** : « 4 missions » et « 2 services » dans le bandeau. Faut-il
   aussi le nombre de missions en retard parmi les dépendances externes ?
7. **Widgets retirés** : le Compte à rebours et la carte « Mission en avant »
   n'apparaissent plus dans la colonne de droite. Le Timer doit-il revenir
   ailleurs (autre slide, autre emplacement), ou être retiré de l'écran mural ?
8. **Widgets du bas** : Activités récentes, Imprimantes, Compteurs et
   Répartition activités restent absents de cet écran principal (comme en v3).

## Vérifications

- Rendu Chromium (Cloud browser) : document **1920 × 1080**, aucune barre de
  défilement horizontale ou verticale, aux trois états (`01`, `02`, `03`).
- Panneau Missions : 1396 × 980 px, de `y = 68` à `y = 1048`.
- Colonne de droite : 440 × 1020 px, de `y = 28` à `y = 1048` ; Heure 440 × 222
  (`y = 28`), Météo 440 × 206 (`y = 266`), Dépendances externes 440 × 560
  (`y = 488`).
- Widget Dépendances externes : contenu 432 × 552 px,
  `scrollHeight = clientHeight = 552 px` aux trois états, aucun défilement
  interne. Groupes de 388 × 189 px, lignes de 355 × 63 px.
- Titres et noms de service sur une seule ligne, aucun texte tronqué
  (`scrollWidth <= clientWidth` pour tous les titres, noms, badges et pastilles).
- Badges des 4 lignes sur une seule ligne chacun (catégorie, état, échéance).
- État `?etat=service2` : en-tête du groupe 2 sur une ligne (355 px pour 355 px
  disponibles), aucun chevauchement du badge « En avant » et du compteur.
- Aucun élément Timer, carte « Mission en avant », logo, roue crantée, tuile du
  bas ou bouton rond dans le DOM.

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : pas de branchement aux vrais widgets ni aux API
  FabBoard / FabTrack / Open-Meteo ; les missions, services, heures, météo et
  compteurs sont des exemples fixes, et les missions / services externes sont
  **fictifs**.
- Rendu vérifié dans le Cloud browser à 1920 × 1080 seulement : pas de TV
  physique, pas d'autre résolution ni d'orientation portrait, pas de thème
  Pundus sombre.
- La rotation en direct du grand panneau, le filtrage réel par dépendance
  externe, le groupement par service et les états d'erreur / de repli ne sont
  pas simulés : les écrans 01, 02 et 03 sont des états statiques.
- La variante « widget plus large » évoquée dans le NOTE n'est pas réalisée en
  capture, car le contenu tient dans la colonne de 440 px.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
