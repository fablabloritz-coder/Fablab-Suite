# Maquette — widgets du tableau de bord FabBoard à la charte FabLab Suite

Date : 16 décembre 2026. Branche `maquette/widgets-fabboard-charte`, PR vers
`beta`. **Proposition à valider par Steven : aucun template, JS ou CSS
d'application n'est modifié.** Aucune version, release, ni serveur (`servlefchr`,
lycée) n'est touché.

## Fichiers

| Fichier | Contenu |
|---|---|
| `index.html` / `00-planche.png` | Planche d'accueil : liens, choix et comparatif avant / après |
| `01-tableau-de-bord-avant.html` / `01-tableau-de-bord-avant.png` | Tableau de bord TV actuel reproduit (sombre) avec les données de la capture |
| `02-tableau-de-bord-apres.html` / `02-tableau-de-bord-apres.png` | Même tableau de bord à la charte Suite (thème clair de la coquille) |
| `02b-tableau-de-bord-apres-tv.html` / `03-tableau-de-bord-apres-tv.png` | Même proposition avec les jetons sombres `--fs-*-dark`, pour l'écran TV |
| `03-missions-avant-apres.html` / `03-missions-avant-apres.png` | Zoom widget Missions : capture réelle de Steven, puis proposition |
| `04-autres-apps.html` / `04-autres-apps.png` | Déclinaison sur FabHome, FabTrack, PretGo et FabInventory |
| `assets/missions-avant-capture-steven.png` | Capture d'origine de Steven (16/12) |
| `charte.css`, `avant.css` | Styles des maquettes (valeurs de `docs/STYLE-FABSUITE.md` et `fabsuite-tokens.css`) |
| `capturer.py` | Régénère les PNG : `python docs/maquettes/widgets-fabboard/capturer.py` |

Les pages sont statiques et se lisent avec un navigateur (`file://`). Elles
chargent les icônes Bootstrap, les jetons et les logos depuis les dossiers du
dépôt par chemins relatifs.

## Choix de design

1. **Même existant redessiné.** Les cinq widgets (Compteurs Fabtrack,
   Activités récentes, Répartition activités, Imprimantes 3D, Missions) gardent
   leurs données, leurs libellés et leur place dans la grille 3 × 2.
2. **Charte de la coquille.** Barre encre `#292d30` de 64 px, filet de 5 px
   `#caade5` (FabBoard), contenu sur `#f6f7f9`, cartes blanches bordées 1 px
   `#e3e5ea`, rayon 12 px, sans ombre au repos ; texte `#292d30`, secondaire
   `#565d6b` ; mouvements 120 à 160 ms (`fabsuite-anim.css`).
3. **Couleur d'identité et couleurs d'information.** L'accent FabBoard
   (#caade5 / #6b21a8) habille la coquille et les titres de widgets. Les
   données gardent les quatre couleurs validées (bleu, violet, corail, jaune)
   en ton foncé lisible sur blanc, toujours avec un symbole (icône Bootstrap
   ou emoji), jamais la couleur seule.
4. **Widget Missions** (demande de Steven) :
   - **Hiérarchie de carte** : catégorie en pastille colorée avec symbole,
     titre en gras sur toute la largeur, description limitée à deux lignes,
     étape sur une seule ligne (avatar, heure, texte, auteur en gras).
   - **Badge de retard** : déplacé en haut à droite de la carte, sur la ligne
     de la catégorie, au lieu d'une ligne à part. Total « En retard 10 » dans
     l'en-tête du widget.
   - **Disposition** : deux colonnes de cartes compactes, panneaux à fond doux
     avec compteur, étirés à la même hauteur ; la colonne « À faire » défile
     à l'intérieur ; sous les trois cartes « En cours », un encadré de synthèse
     (calculé sur les cartes visibles : 10 en retard, maximum 277 j) remplit le
     bas au lieu de laisser un vide.
   - **Doublons** : les deux « Réparer imprimante Ender 3 » restent visibles.
     Chaque carte montre sa catégorie, son heure et son auteur, donc on voit
     tout de suite qu'il s'agit de deux saisies différentes. Aucune logique de
     dédoublonnage n'est proposée ici.
5. **Déclinaison** : la même anatomie de carte, de tuile 2 × 2, de ligne de
   liste et de pastille est montrée sur FabHome (jaune), FabTrack (vert),
   PretGo (bleu) et FabInventory (corail), chacune avec son accent.

## Non vérifié

- Maquettes statiques sous Windows avec Chromium (Playwright) uniquement : pas
  de test sur la TV réelle, ni sur Raspberry Pi, ni sur mobile.
- Les pages ne sont pas branchées dans les applications : aucun rendu serveur
  Flask n'a été rejoué, et aucun contraste n'a été recalculé automatiquement
  au-delà des valeurs de `STYLE-FABSUITE.md`.
- La police est la police système de repli (Inter non embarquée dans la
  maquette) ; les applications gardent leur chargement de police habituel.
