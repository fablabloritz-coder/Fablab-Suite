# Retours du mur FabBoard 3.50.0 — 2027-01-02

Corrections des trois défauts remontés après le déploiement de FabBoard 3.50.0
sur la stable (`main` `e9009bd6`) :

1. **Compte à rebours** : à 1280×720 et 1600×900, le texte « Terminé depuis
   23 h … » passait sous le bandeau du titre, à moitié coupé.
2. **Missions en pleine page, cadre étroit** : à 1280×720, la colonne SERVICE
   réapparaissait avec « Sans service » (le volet détails ne s'activait qu'à
   partir de 900 px de large).
3. **Liste Missions en pleine page étroite** : la dernière ligne et son badge
   étaient tronqués sous le bord arrondi, sans repli de défilement propre.

## Reproduction sur la beta déployée

Le mur réel `https://fabboard.mawheart.fr` a été ouvert dans Chromium à
1280×720, 1600×900, 1920×1080 et 2560×1440. La slide « tout » (gabarit
« Large gauche + 3 droite », colonnes 70,55 / 29,45) reproduit exactement les
trois défauts à 1280×720 :

- `deploye-beta-1280x720.png` et `deploye-beta-1920x1080.png` : captures du
  mur déployé avant correction ;
- à 1280×720, la carte Missions mesure 864×555 px : `largeur >= 900` était
  faux, donc `missions-avec-detail` absent, Service visible et liste coupée ;
- le Timer mesure 98 px de haut : le corps disponible fait 28 px mais le bloc
  « Terminé depuis… » en faisait 60 px, d'où le débordement sous le bandeau.

## Captures avant / après (Playwright local)

Méthode identique à `docs/captures/2026-01-01-fabboard-style-betha` : une base
SQLite temporaire, le même gabarit et les mêmes réglages que la slide réelle
(Missions simple `sans_externe`, Horloge, Timer arrivé à échéance, Missions
groupées `externes`), données FabTrack interceptées. Le script est
`tools/capture_retours.py`.

- `avant-1280x720.png`, `avant-1600x900.png`, `avant-1920x1080.png`,
  `avant-2560x1440.png` : code `origin/beta` (3.50.0).
- `apres-*.png` : code corrigé.
- `avant-mesures.json`, `apres-mesures.json` : géométrie relevée dans le
  navigateur (chevauchement en-tête, débordement du corps, Service, détail,
  défilement de la liste, débordement des cartes).

### Mesures utiles

| Taille | Timer avant | Timer après | Missions large avant | Missions large après |
|---|---|---|---|---|
| 1280×720 | chevauche l'en-tête, déborde du corps (corps 28 px, bloc 60 px) | dans le corps, ligne drapeau + texte, aucun débordement | Service `table-cell`, détail absent, liste coupée | Service masqué, volet détails actif, défilement interne + fondu bas |
| 1600×900 | chevauche l'en-tête, déborde du corps (corps 40 px, bloc 63 px) | dans le corps, ligne unique | Service masqué, détail actif | inchangé, aucun débordement |
| 1920×1080 | pas de chevauchement | dans le corps | Service masqué, détail actif | inchangé |
| 2560×1440 | pas de chevauchement | dans le corps, drapeau au-dessus du texte | Service masqué, détail actif | inchangé |

L'Horloge est vérifiée aux quatre tailles : aucun chevauchement de l'en-tête ni
débordement du corps. Aucune erreur JavaScript, aucun débordement de carte.

## Ce qui a été corrigé

- **Timer** (`timer.html`, `refonte.css`) : le bloc de fin est borné par la
  hauteur du corps (`max-height: 100%`, `overflow: hidden`) ; sa taille suit
  `cqw`/`cqh` sans plancher de 16 px ; dans une tuile basse (contenu
  `max-height: 140px`), drapeau et texte passent sur une ligne. Aux grandes
  tailles, le drapeau reste au-dessus du texte.
- **Missions pleine page** (`fabtrack_missions.html`, `refonte.css`) : nouvelle
  classe `missions-pleine-page` (largeur ≥ 600 px et hauteur ≥ 520 px) qui
  retire le Service quelle que soit la largeur ; le volet détails s'active dès
  760 px de large. En tuile réduite, le comportement existant est conservé.
- **Liste Missions** : en deux panneaux, la liste garde son propre défilement
  (automatique, ou interne avec barre fine si l'option est coupée), un fondu
  bas et une marge sous la piste pour que la dernière ligne et son badge
  restent entiers ; sans volet détails, le corps garde un défilement interne
  et une marge basse franche.

## Ce qui n'a pas pu être vérifié visuellement

- Le rendu sur la TV réelle et le serveur `fabboard.mawheart.fr` avec le code
  corrigé : les captures « après » sont locales (Chromium), pas le déploiement
  beta distant.
- Les autres slides et les autres widgets ne sont pas recapturés ici ; seuls
  le Timer, l'Horloge et les deux widgets Missions de la slide « tout » sont
  couverts.
- La rotation automatique du volet détails et le défilement automatique en
  mouvement ne sont pas visibles sur une image fixe ; seuls le départ et la
  géométrie ont été mesurés.
