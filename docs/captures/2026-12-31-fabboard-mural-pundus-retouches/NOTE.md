# Retouches du tableau de bord mural Pundus (31/12/2026)

Retours de Steven après la 3.46.0 : supprimer l'onglet du widget Missions,
refaire Horloge et Météo fidèlement à la maquette validée, rendre l'intitulé
Missions personnalisable, et appliquer une charte commune aux quatre widgets
du tableau de bord mural (couleurs dont accent personnalisable, espacements,
polices, bordures, proportions, thèmes clair et sombre).

## Ce qui change

- **Missions sans onglet** : le cartouche qui dépassait de la carte est
  supprimé. L'en-tête (icône + titre) est dans le flux normal de la carte
  papier, avec bordure basse ; le titre revient à la ligne si besoin et ne
  chevauche jamais la bordure ni le contenu.
- **Intitulé Missions personnalisable** : nouveau réglage « Intitulé du
  widget » dans l'éditeur de slides (défaut « Missions », vide = « Missions »),
  conservé dans la configuration JSON du widget (pas de migration). Le titre
  est échappé au rendu.
- **Horloge et Météo** : reprise de la maquette : icône dans un carré sombre
  arrondi, « HEURE ACTUELLE » puis la date, très grande heure, pied
  « LORITZ'LAB » / « NANCY » et filigrane pour l'horloge ; carte bleue, icône
  en trait, titre « MÉTÉO », très grand « 7°C », « Couvert » / « NANCY, FRANCE »
  et nuage en fond pour la météo. Le libellé « France » n'est appliqué qu'à la
  slide murale Pundus (les autres slides Pundus et Classique gardent « FR »).
- **Charte commune** : cartes papier grainées, bord franc, liseré intérieur
  fin, coins dessinés, ombre unique, variables `--mur-*`, accent personnalisable
  conservé (bandeau Missions, couleurs de service). Les quatre widgets
  proposent « Affichage : Clair / Sombre » ; sans choix explicite, le rendu de
  la maquette reste (thème clair). La variante sombre reste sombre même si le
  mode de page est clair.
- **Classique et autres slides Pundus** : toute la charte murale est scopée à
  `body.dashboard-tv.pundus #dashboard-container.slide-mural-pundus` et aux
  quatre codes de widget du gabarit.

## Captures (Playwright, Chromium, 1920×1080)

Données de démonstration fictives (15 missions internes, 6 externes sur
3 services, météo « Couvert 7°C, Nancy »), base locale non livrée.

- `01-avant-pundus-mural.png` : `main` (3.46.0), thème clair, onglet Missions
  visible et Horloge/Météo compactes.
- `02-apres-pundus-mural.png` : branche de retouches, même état : Missions sans
  onglet, Horloge/Météo de la maquette, ensemble cohérent.
- `03-avant-classique.png` / `04-apres-classique.png` : skin Classique sur
  `main` et sur la branche. Les deux captures sont **identiques octet pour
  octet** (SHA-256 `8cda76136920785d6326c7307b7a6a8ad23477e4303b0dde8195c9e8390df65f`)
  après masquage de l'heure de l'horloge, seul élément qui change entre deux
  prises (secondes désactivées pour la comparaison).
- `05-titre-personnalise.png` : intitulé réglé à « Missions du Labo ».
- `06-theme-sombre.png` : « Affichage : Sombre » sur les quatre widgets, page
  sombre.
- `07-titre-long.png` : intitulé long sur une ligne ; un titre beaucoup plus
  long passe sur deux lignes (en-tête 105 px au lieu de 79 px) sans déborder
  de la carte ni chevaucher le contenu (vérifié au navigateur).
- `08-page-claire-widgets-sombres.png` : mode de page clair + widgets choisis
  « Sombre » : fonds sombres et textes clairs conservés (contraste lisible).

## Vérifications

- Suite FabBoard : `cd FabBoard && ../.venv/bin/python -m unittest discover -s tests`
  → **570 tests OK**. Dont nouveaux garde-fous : titre personnalisable et
  défaut, absence d'onglet, en-tête dans le flux, structure Horloge/Météo,
  charte et thèmes des quatre widgets, thème sombre prioritaire sur le mode de
  page clair, portée murale du libellé « France ».
- Navigateur 1920×1080 : captures ci-dessus, titres par défaut, personnalisé
  et très long, thèmes clair/sombre, mode de page clair/sombre, contrôle des
  rectangles (titre dans la carte, contenu sous l'en-tête).
- Passe de code review : un point bloquant trouvé puis corrigé (thème sombre
  d'un widget en mode de page clair donnait papier clair + encre claire) et
  rayonnement du libellé « France » limité à la slide murale.

## Ce qui n'a pas été vérifié

- Le parcours de clic dans l'éditeur de slides (ouverture de la modale,
  saisie du titre, bouton Enregistrer) n'a pas été joué dans le navigateur ;
  le champ est déclaré dans `slides.js` et la persistance JSON de la config
  passe par le chemin existant (`nettoyer_config_widget` conserve les clés).
- Les autres tailles d'écran et navigateurs, les données réelles FabTrack /
  météo du lycée, et le déploiement sur le serveur du lycée.
- Les tests racine complets du dépôt (non relancés ici ; la suite FabBoard
  passe).
