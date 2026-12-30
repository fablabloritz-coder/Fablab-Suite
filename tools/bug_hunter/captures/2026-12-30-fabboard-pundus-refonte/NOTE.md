# FabBoard Pundus — proposition de tableau de bord complet (v5, 30/12/2026)

Maquette statique **hors application**, mise à jour après la validation de
Steven sur le principe et sa demande sur la **charge** : montrer une version
avec beaucoup de missions pour décider du comportement de l'écran mural.
Aucun fichier de l'application n'est modifié, le skin Classique n'est pas
touché et aucune PR n'a été ouverte.

## Ce qui change en v5

- Nouvel état **`?etat=charge`** : **15 missions à faire sans dépendance
  externe** dans le grand panneau et **6 missions dépendantes de services
  externes** dans le widget de droite (3 services fictifs, 2 missions chacun).
- Grand panneau : bandeau et compteur géant **« 15 missions à faire »** avec le
  détail **« 3 en cours · 2 en retard »**, **Missions chaudes** (4 : urgentes ou
  en retard), **Le reste des missions** (4 lignes affichées sur 11), et une
  **ligne de résumé** en bas : **« +7 autres missions · 3 cette semaine ·
  4 plus tard »**. Les lignes visibles sont sur une seule ligne de titre avec
  titre + badges, sans note (la note reste dans le détail à droite), pour rester
  lisibles à deux mètres. Aucune ligne coupée, aucun défilement.
- Widget **Dépendances externes** en charge : 6 missions sur 3 services ne
  tiennent pas avec 2 lignes par service dans 440 × 560 px. Le widget affiche
  donc **1 ligne par service** + un compteur **« +1 »** avec le titre de
  l'autre mission du service, et un pied **« 6 missions · une affichée par
  service »**.
- Deux autres états de charge : **`?etat=charge-rot`** (rotation du détail sur
  la mission n° 8 / 15, au milieu de la liste, avec la ligne 8 surlignée) et
  **`?etat=charge-echeance`** (variante où le grand panneau regroupe par
  échéance : **Aujourd'hui** 3, **Cette semaine** 5, **Plus tard** 7, au lieu
  de « chaudes / reste »).
- Les états v4 (`01` à `03`) ne changent pas. Le reste ne change pas non plus :
  pas de logo, pas de tuiles, pas de boutons, Heure actuelle et Météo en haut
  de la colonne, accent rouge Pundus, code couleur toujours accompagné d'un
  texte, d'un picto ou d'un symbole.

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

Le reste des missions — 11 au total, 4 affichées :

| # | Mission | Catégorie | État | Priorité | Échéance |
|---|---|---|---|---|---|
| 5 | Mettre à jour le parc informatique | Numérique | À faire | Haute | 12 janv. |
| 6 | Ranger le stock de contreplaqué | Bois | En cours | — | Dans 4 j |
| 7 | Refaire les masters des imprimantes 3D | Impression 3D | À faire | — | 18 janv. |
| 8 | Nettoyer le filtre de l'aspirateur à copeaux | Bois | À faire | — | 15 janv. |

Les 7 missions résumées dans la ligne « +7 autres missions » :

| # | Mission | Catégorie | Échéance | Groupe du résumé |
|---|---|---|---|---|
| 9 | Commander des gants anti-coupure | Atelier | Dans 3 j | cette semaine |
| 10 | Vérifier les extincteurs de l'atelier | Sécurité | 3 janv. | cette semaine |
| 11 | Recharger la bobine de fil de soudure | Électronique | 4 janv. | cette semaine |
| 12 | Trier les chutes d'acrylique | Atelier | 20 janv. | plus tard |
| 13 | Réparer la porte du local peinture | Maintenance | 25 janv. | plus tard |
| 14 | Mettre à jour l'affichage des consignes | Communication | 28 janv. | plus tard |
| 15 | Préparer l'inventaire de fin de trimestre | Gestion | 5 févr. | plus tard |

Contrôle des totaux : 4 chaudes + 4 du reste affichées + 7 résumées = 15 ;
3 en cours (n° 2, 4, 6) ; 2 en retard (n° 2, 4) ; les 7 résumées = 3 cette
semaine + 4 plus tard.

### Widget « Dépendances externes » — 6 missions fictives, 3 services fictifs

| Service (fictif) | Picto | Ligne affichée | Catégorie | État | Échéance | « +1 » |
|---|---|---|---|---|---|---|
| **Support éditeur** (2) | casque | Renouveler la licence du logiciel | Logiciel | En attente | Dans 3 j | Installer la mise à jour annuelle |
| **Hébergement du site** (2) | globe | Rétablir le formulaire du site | Site web | En cours | Dans 2 j | Renouveler le certificat du site |
| **API HelloAsso** (2) | carte bancaire | Rétablir le lien d'adhésion | Adhésions | En cours | Dans 1 j (alerte) | Relancer le support pour les paiements |

### Variante par échéance (`?etat=charge-echeance`)

Mêmes 15 missions, regroupées autrement :

- **Aujourd'hui** (3) : n° 4, 2, 3 — les trois lignes sont affichées.
- **Cette semaine** (5) : n° 1 (surlignée, en rotation) et 6 affichées ; les
  n° 9, 10, 11 sont résumées.
- **Plus tard** (7) : n° 5, 8, 7 affichées ; les n° 12, 13, 14, 15 sont résumées.
- Ligne de résumé identique : « +7 autres missions · 3 cette semaine ·
  4 plus tard ».
- La ligne de résumé utilise les pictos déjà présents (horloge, calendrier) et
  les teintes Pundus (jaune pour « cette semaine », papier clair pour « plus
  tard ») ; chaque ligne garde l'accent de couleur de sa catégorie.

## Recommandation

Je recommande **la variante par échéance** (`?etat=charge-echeance`) : sur un
écran mural sans interaction, « Aujourd'hui / Cette semaine / Plus tard » range
les 15 missions dans l'ordre où l'atelier doit les traiter, alors que
« chaudes / reste » cache la notion d'échéance dans les badges. « Missions
chaudes » reste utile si Steven veut garder le même titre que l'écran normal à
faible charge ; dans ce cas l'état `?etat=charge` est prêt.

## Choix de densité (à valider)

- **Pourquoi 8 lignes visibles** : dans 780 × 972 px, avec le compteur géant
  (114 px), deux en-têtes de section et la ligne de résumé (61 px), 8 lignes de
  71 px tiennent avec leurs badges. Une 9e ligne ne rentre pas sans réduire le
  texte sous un taille lisible à deux mètres.
- **Notes retirées en charge** : les lignes visibles n'affichent que le titre et
  les badges ; la note et la dernière étape restent dans le panneau de détail à
  droite pour la mission en rotation.
- **Widget droit** : 3 services × 2 lignes ne tiennent pas proprement dans
  440 × 560 px (il faudrait environ 600 px). Le choix retenu est 1 ligne par
  service + « +1 » avec le titre de la seconde mission, soit 134 px par service
  et un total de 552 px sans défilement. Si Steven préfère voir les 6 lignes,
  il faut passer par une variante plus large (bandeau sous le grand panneau),
  comme déjà évoqué en v4.
- **Rotation** : la rotation de 9 s passe sur les 15 missions ; l'écran 05
  montre l'état à la mission 8 / 15 (« Nettoyer le filtre de l'aspirateur à
  copeaux »), avec la ligne 8 surlignée dans « Le reste des missions ».

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` + `style.css` | Maquette 1920 × 1080. `?etat=2` : rotation v4 ; `?etat=service2` : service mis en avant v4 ; `?etat=charge` : 15 missions + 6 externes ; `?etat=charge-rot` : charge avec rotation mission 8 / 15 ; `?etat=charge-echeance` : charge regroupée par échéance. |
| `01-tableau-de-bord-pundus-1920x1080.png` | v4 : écran complet, 5 missions sans dépendance externe, widget Dépendances externes (4 missions, 2 services), mission 1 / 5. |
| `02-tableau-de-bord-pundus-rotation-1920x1080.png` | v4 : rotation du grand panneau, mission 2 / 5. |
| `03-dependances-externes-service-en-avant-1920x1080.png` | v4 : service « Hébergement du site » mis en avant. |
| `04-charge-15-missions-1920x1080.png` | **(a)** État charge : 15 missions, 4 chaudes + 4 du reste visibles, ligne « +7 autres missions · 3 cette semaine · 4 plus tard », widget 6 missions / 3 services avec « +1 », détail mission 1 / 15. |
| `05-charge-rotation-mission-8-1920x1080.png` | **(b)** Même état, rotation du détail sur la mission 8 / 15 (« Nettoyer le filtre de l'aspirateur à copeaux »), ligne 8 surlignée. |
| `06-charge-variante-par-echeance-1920x1080.png` | **(c)** Variante : grand panneau regroupé par échéance (Aujourd'hui 3, Cette semaine 5, Plus tard 7), même ligne de résumé. |

Pour ouvrir la maquette localement, servir la racine du dépôt avec un serveur
HTTP (les polices, le grain et les pictos sont chargés par chemin relatif) :

```bash
python3 -m http.server 3000
# puis ouvrir /tools/bug_hunter/captures/2026-12-30-fabboard-pundus-refonte/index.html
# variantes : ?etat=charge, ?etat=charge-rot, ?etat=charge-echeance,
#             ?etat=2, ?etat=service2
```

## Points à trancher par Steven

1. **Disposition en charge** : « chaudes / reste » (`?etat=charge`) ou
   « Aujourd'hui / Cette semaine / Plus tard » (`?etat=charge-echeance`) ?
2. **Ligne de résumé** : « +7 autres missions · 3 cette semaine · 4 plus tard »
   convient-elle, ou faut-il un autre découpage (par catégorie, par service) ?
3. **Notes retirées en charge** : garder titre + badges seulement sur les
   lignes, ou réduire le nombre de lignes visibles pour garder les notes ?
4. **Widget droit en charge** : 1 ligne par service + « +1 » (retenu ici), ou
   variante plus large pour afficher les 6 lignes ?
5. **Seuil de bascule** : à partir de combien de missions (par exemple plus de
   8 à faire) l'écran doit-il passer en disposition « charge » avec résumé ?
6. **Widgets retirés** (Timer, widgets du bas) : toujours en attente de
   décision, comme en v3 / v4.

## Vérifications

- Rendu Chromium (Cloud browser) : document **1920 × 1080**, aucune barre de
  défilement horizontale ou verticale, aux états `charge`, `charge-rot`,
  `charge-echeance`, et état normal sans paramètre (non-régression).
- État `charge` : panneau gauche `scrollHeight = clientHeight = 972 px` ;
  détail droit 972 px ; widget Dépendances externes
  `scrollHeight = clientHeight = 552 px` ; 8 lignes de 721 × 71 px ; ligne de
  résumé 721 × 61 px, tous les textes sur une ligne (`scrollWidth <=
  clientWidth`), aucun élément coupé.
- État `charge-rot` : mêmes hauteurs (972 / 552 / 972 px), détail « 8 / 15 »,
  barre à 53 %, ligne 8 surlignée, aucune troncature.
- État `charge-echeance` : mêmes hauteurs (972 / 552 / 972 px), trois groupes
  (Aujourd'hui 3, Cette semaine 5, Plus tard 7), 8 lignes visibles, ligne de
  résumé à `y = 963`, aucune troncature.
- État normal : compteur « 5 missions à faire », « 2 en cours · 1 en retard »,
  widget « 4 missions », « 2 services », aucun élément `charge-only` visible.
- Widget droit en charge : 3 services, 3 lignes + 3 blocs « +1 », pied
  « 6 missions · une affichée par service » visible, aucun chevauchement.

## Ce qui n'a pas été vérifié

- Maquette statique uniquement : pas de branchement aux vrais widgets ni aux
  API FabBoard / FabTrack / Open-Meteo ; les 15 missions, les 6 missions
  externes, les 3 services, l'heure, la météo et les compteurs sont des
  exemples fixes et **fictifs**.
- Rendu vérifié dans le Cloud browser à 1920 × 1080 seulement : pas de TV
  physique, pas de mesure réelle de lisibilité à deux mètres, pas d'autre
  résolution ni d'orientation portrait, pas de thème Pundus sombre.
- La rotation en direct, le filtrage réel « Dépendances externes », le
  groupement par service et les états d'erreur ne sont pas simulés : les
  écrans 04, 05 et 06 sont des états statiques.
- La variante « widget plus large » (6 lignes externes visibles) n'est pas
  réalisée en capture.
- Aucun code applicatif n'a été modifié pour ce tour : le skin Classique et les
  widgets existants restent inchangés.
