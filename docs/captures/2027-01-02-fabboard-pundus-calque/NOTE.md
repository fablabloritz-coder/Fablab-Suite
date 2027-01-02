# FabBoard — skin Pundus, calque de la capture de référence (3.51.3)

Date : 02/01/2027. Base : `main` 3.51.2 (`e582e57b`, PR #677, tag `fabboard-v3.51.2`).
Branche : `fix/fabboard-pundus-calque`.

## Méthode

La capture de référence de Steven fait foi comme calque : on recopie ses teintes,
ses en-têtes, ses lignes, son double filet, son volet « mission mise en avant », ses
trois cases de compte à rebours, son horloge et sa mascotte. Aucun choix qui n'y est
pas visible n'a été inventé : le reste conserve le comportement 3.51.2.

- Teintes posées en jetons `--fb-ref-*` dans `fabboard-tokens.css`, puis réparties
  dans les rôles clair et sombre (`--fb-cat-*`, `--fb-p-*`).
- Surcharges de structure regroupées en fin de `pundus.css` sous le titre
  `CALQUE DE RÉFÉRENCE`, avant les requêtes conteneur existantes ; les anciennes
  règles ruban/notch restent dans la feuille mais sont neutralisées par ces
  surcharges (`content: none`, `display: none`, `padding: 0`).
- Héros Missions Pundus (coche + chiffre + libellé + badge en cours/retard) ajouté
  dans `fabtrack_missions.html` derrière `document.body.dataset.fbSkin === 'pundus'` ;
  le héros Classique est inchangé.
- Aucun changement de données ni d'API : les captures « après » utilisent les mêmes
  réponses réelles de `https://fabboard.mawheart.fr/` (stable 3.51.1), avec les actifs
  statiques locaux et le gabarit Missions local injecté dans la réponse
  `/api/widgets/fabtrack_missions/render`.

## Teintes relevées sur la capture

| Rôle | Jeton | Valeur |
|---|---|---|
| Fond bleu nuit | `--fb-ref-navy` | `#0d1a2b` |
| Bleu nuit profond | `--fb-ref-navy-deep` | `#091421` |
| Ochre (Missions, Timer, Compteurs) | `--fb-ref-ochre` | `#f0b54a` |
| Lavande (Horloge) | `--fb-ref-lavender` | `#b59ee7` |
| Terracotta (Missions services, Dépendances) | `--fb-ref-terracotta` | `#b97a5d` |
| Crème (cartouches, lignes, volet) | `--fb-ref-cream` | `#f6e7c3` |
| Crème clair (cases du timer) | `--fb-ref-cream-2` | `#fbf1d8` |
| Encre noire | `--fb-ref-ink` | `#1b1712` |
| Encre atténuée | `--fb-ref-muted` | `#33271b` |
| Filet / pointillés | `--fb-ref-rule` | `#5b4a32` |
| Accent corail (barre de ligne) | `--fb-ref-accent` | `#e0664f` |

Mascotte : opacité 0,36 en clair / 0,38 en sombre, 44 % × 50 % en bas à droite.
Grain : opacité 0,22 en clair / 0,24 en sombre, en `multiply` (discret).
Bordures : 2 px encre + filet intérieur clair 2 px ; rayons carte 20 px, panneau 18 px, ligne 14 px.

## Captures

- `avant-mural-sombre.png`, `avant-mural-clair.png` : live 3.51.1, 1920×1080.
- `avant-1366-mural-sombre.png`, `avant-1366-mural-clair.png` : live 3.51.1, 1366×768.
- `apres-mural-sombre.png`, `apres-mural-clair.png` : actifs locaux + gabarit local, 1920×1080.
- `apres-1366-mural-sombre.png`, `apres-1366-mural-clair.png` : idem, 1366×768.
- `avant-mesures-reelles.json`, `apres-mesures-reelles.json` : mesures DOM et styles calculés.
- `tools/capture_calque.py` : script de capture et de mesure.

La capture de référence est la pièce jointe fournie par Steven dans la conversation ;
elle n'est pas présente comme fichier dans le dépôt, donc elle n'est pas dupliquée ici.
La comparaison ci-dessous se fonde sur cette capture.

## Les neuf points

| # | Point | Résultat | Mesure / preuve |
|---|---|---|---|
| 1 | Couleur du grand panneau Missions : ochre clair et lumineux | Réglé | Fond Mission `rgb(240, 181, 74)` = `#f0b54a` (avant `rgb(143, 82, 12)`). Catégories ochre / lavande / terracotta dans les jetons clair et sombre. |
| 2 | En-têtes noirs en gras + pastille d'icône sombre, sans ruban crème ni coin écorné | Réglé | `::after` du ruban : `content: none` ; en-tête transparent, sans bordure, `padding: 0` ; titre `Inter Tight`, 900, encre `#1b1712` ; pastille sombre 26 px, icône crème. |
| 3 | Lignes de mission compactes, barre d'accent à gauche, titre manuscrit, pastilles dessous | Réglé | Ligne crème `#f6e7c3`, rayon 14 px, bord gauche 5 px `#e0664f`, titre Kalam ; 8 lignes dans le grand panneau, dernière ligne non coupée à 1920×1080 (`derniereCoupee = 0`) et à 1366×768. |
| 4 | Volet « mission mise en avant » à droite | Réglé | Volet `.missions-detail` présent à 1920×1080 : fiche crème, rayon 18 px, largeur ~37 % de la carte, titre majuscules énorme, pastilles, NOTE, ÉTAPE, auteur, barre de progression ochre. |
| 5 | Compte à rebours en trois cases crème jours / heures / minutes | Réglé | 3 `.timer-unit` visibles (`display: flex`, y compris `[hidden]` à l'expiration), fond `#fbf1d8`, rayon 14 px ; drapeau `.timer-termine`, date cible, séparateurs et secondes masqués. |
| 6 | Horloge : « HEURE ACTUELLE » en petites capitales, date puis heure en gros chiffres | Réglé | Titre remplacé par `::before` « Heure actuelle » ; date `samedi 2 janvier` visible, 15 px, encre `#1b1712` ; heure 49,9 px en `#1b1712` (avant : date masquée et chiffres blancs). |
| 7 | Double filet fin sombre + filet intérieur clair, coins très arrondis | Réglé | Bordure 2 px `#1b1712`, filet intérieur 2 px crème en `inset`, rayon 20 px, aucune ombre dure (avant : bordure 5 px et ombre décalée). |
| 8 | Mascotte au trait visible | Réglé | Opacité 0,36/0,38 (avant 0,20), 44 % × 50 %, visible sur Horloge, Timer et Missions services. |
| 9 | Palette générale ochre / lavande / terracotta, cartes crème, encres noires, fond bleu nuit | Réglé | Tous les rôles des widgets visibles sont forcés sur les jetons de la référence ; contrastes ≥ 4,5:1 conservés (tests). |

## Limites et incertitudes

- Les valeurs de teintes ont été relevées visuellement sur la capture affichée, pas
  par lecture octet par octet du fichier PNG d'origine (absent du workspace).
  Elles sont posées telles quelles dans les jetons et faciles à corriger si Steven
  fournit les valeurs exactes.
- À 1366×768, le grand panneau Missions garde ses 8 missions entières ; la carte
  « Missions (services) » est coupée en bas comme avant (comportement 3.51.2, non
  modifié par ce calque).
- Le volet détail reste présent sur la grande carte Missions à 1366×768 ; la
  carte compacte masque le héros pour laisser tenir les 8 missions entières.
- La capture « après » est prise sur le stable 3.51.1 en ligne avec surcharge des
  actifs et du gabarit locaux ; elle ne remplace pas un déploiement de la 3.51.3.
