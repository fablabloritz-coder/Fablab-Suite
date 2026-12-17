# Correctifs des widgets FabBoard — captures avant/après (17/12/2026)

Branche `fix/fabboard-widgets-audit` (depuis `main` 3.26.0, `15d3034`).

## Contenu

- `avant/` : captures et mesures de l'audit précédent (`2026-12-17-audit-widgets`, 86 PNG + `metrics-audit.json`).
- `apres/` : 236 captures Playwright après correctifs (Chromium headless, polices locales, requêtes externes bloquées) :
  - `grille-S1..S4-{sombre,clair}-{1920x1080,1440x900,1280x720,1024x768}.png` : 32 captures des 4 slides 4×2 (S1 compteurs/activités/conso/stats/machines/dépassements/dépendances/imprimantes ; S2 horloge/météo/timer/texte/image/GIF/page web/vidéo ; S3 missions étroites + sources indisponibles + météo °F ; S4 focus états d'erreur, image/GIF cassés, timer expiré/invalide).
  - `pretgo-{sombre,clair}-{4 résolutions}.png` : 8 captures des 2 widgets PrêtGo (serveur avec `FABSUITE_PRONOTE_ENABLED=1`, faux client PrêtGo).
  - `focus-*.png` : captures ciblées par widget à 1440×900, 1280×720 et 1024×768 en sombre et clair (compteurs, activités, conso, stats, machines, dépassements, dépendances, imprimantes, horloge, météo brouillard et °F, timer expiré/date invalide, texte libre, image/GIF cassés, page web, vidéo, erreurs source, liste missions en tuile étroite, bannière + page web avant/après).
- `metrics-apres.json` : mesures API, thèmes, débordements, mots longs sans espace, bannière/iframe, intervalles Timer, grilles machines/imprimantes, PrêtGo.

## Banc de test

Serveur local temporaire (supprimé après captures) : serveur factice `127.0.0.1:5566` (FabTrack summary/consommations/référence/missions/dépassements, image SVG, GIF, page web locale, 404), base SQLite temporaire avec sources FabTrack (avec et sans cache), Repetier (format brut), PrusaLink (format brut), OpenWeatherMap en cache, worker neutralisé ; serveur principal `5581` sans PrêtGo et serveur `5582` avec PrêtGo et faux `PretGoClient` (`state=fresh`). Open-Meteo factice renvoie un brouillard WMO 45.

## Vérifié (mesures + lecture des captures)

- **Thème Clair/Sombre** : les 23 définitions de `slides.js` (dont alias) proposent `Affichage` (défaut Sombre, Clair) ; les 20 templates posent `fs-widget-theme-*` et `data-widget-theme` ; les 8 slides × 4 résolutions en clair portent la bonne classe, fond clair `#ffffff` (météo/horloge dégradés clairs) et textes lisibles ; aucune régression de thème sombre.
- **Dépassements de seuil** : `/api/dashboard/data` expose `depassements` (3 lignes affichées sans source_id) ; config `source_id`, `max_items` (défaut 8), `theme` ; lignes type/date/projet sur plusieurs lignes à 1440 et 1024 (plus de troncature) ; états « Source indisponible » et « Fabtrack non connecté ».
- **Missions tuile étroite** : mode étroit (< 760 px) actif en 4×2, cartes chaudes pleine largeur sur une colonne, tableau en liste à deux lignes sans débordement horizontal (`scrollWidth = clientWidth = 204 px` à 1024), mots longs coupés proprement ; liste vérifiée par capture après défilement.
- **Page web + bandeau** : avant, tuile et iframe coïncident (x=726, y=456, 344×431) ; avec le bandeau (47 px), tuile et iframe coïncident à y=480, h=407, bas 887 : l'iframe est replacée sous le bandeau sans décalage. Thème clair/sombre de la cellule page web posé.
- **Météo** : Open-Meteo local `7°C`, icône 🌫️, description « Brouillard » (casse de phrase) ; source OpenWeatherMap `source_id=5` + `unite=fahrenheit` : `45°F`, icône 🌫️, description « Brouillard » ; `text-transform: capitalize` retiré ; double échappement corrigé.
- **Imprimantes** : cache Repetier brut et PrusaLink brut normalisés par l'API et le widget (Raise3D Pro2 42 % En cours ; Ender 3 Inconnu ; Prusa MK4 42 % En cours ; Prusa Mini Prêt ; Anycubic hors ligne masquée avec `afficher_inactives=false`) ; config propose Repetier/PrusaLink (`source_types`) et `afficher_inactives` ; 4 cartes visibles en 2 colonnes sans découpe à 1024.
- **Repli de source / erreurs** : avec `source_id` inconnu/sans cache, Missions, Machines, Imprimantes, Dépassements, Dépendances, Activités, Consommations, Stats et Compteurs affichent « Source indisponible » sans retomber sur les données d'une autre source ; `/api/fabtrack/summary|consommations?source_id=inconnu` renvoient 502 « Source indisponible » au lieu de la source par défaut ; état « Fabtrack non connecté » pour les erreurs sans source ; `sourceData` supprimé en cas d'échec.
- **Timer** : date invalide → « Date cible invalide » sans `NaN` ; expiré → classe `timer-expired` puis retirée si la date change ; intervalle 1 s actif sur la slide avec Timer puis 0 sur la slide suivante (comptage instrumenté) ; puce « Compte à rebours » accentuée.
- **Compteurs** : plafonds `cqw` (`min(1.7rem, 16cqw)`, label `8cqw`, sub `7.5cqw`) ; `123,456 m²` tient dans la tuile à 1024×768.
- **État des machines** : grille adaptative 2 colonnes sous 430 px, cartes sur 2–3 lignes, 6 cartes entièrement visibles à 1024 et 1280 sans découpe ni défilement caché ; titre « État des machines » accentué.
- **Dépendances** : titre et étape longs sans espace (`mise-en-place-…`) : `overflow-wrap: anywhere` ; aucun débordement relevé sur les 24 éléments à 1920/1440/1280/1024.
- **Texte libre** : contenu ajusté à la tuile, URL longue sans espace repliée, dernière ligne visible ; `overflow-wrap: anywhere`.
- **Image/GIF locaux cassés** : image introuvable → « Image introuvable » ; GIF local introuvable → « GIF inaccessible » ; plus d'icône cassée brute, en sombre et en clair.
- **PrêtGo** : toujours masqué par défaut (`/api/widgets` principal renvoie 17 widgets, sans PrêtGo ; 19 avec le drapeau activé côté serveur de test) ; menus : en-têtes de jours sans troncature ni ellipsis, plats repliés sur plusieurs lignes, défilement de secours ; thème clair/sombre lisible.
- **Accents** : « Activités récentes », « Dernières consommations », « État des machines », puce « Compte à rebours ».
- **`filtre_urgence`** : retiré de la config Activités.
- **Tests** : suite FabBoard complète (dont `tests/test_correctifs_widgets.py` et le test `source_id` inconnu) verte ; `node --check` sur `slides.js` et `dashboard.js`.

## Non vérifié visuellement

- Aucune donnée réelle (FabTrack, Repetier/PrusaLink, OpenWeatherMap/Open-Meteo, PrêtGo) : fixtures et faux serveurs locaux uniquement ; pas de vrai réseau ni de vraie clé API.
- Modale de configuration `/slides` (rouage) non cliquée dans le navigateur : définitions `slides.js`, rendu des templates et routes vérifiés par tests + captures dashboard ; le parcours admin complet (connexion, ouverture du rouage, enregistrement) n'a pas été rejoué.
- Widget Vidéo : aucun média réel ni flux (ffmpeg absent) ; seul l'état vide est capturé.
- Page web refusée par `X-Frame-Options`/CSP : non testée (seule une page locale sans restriction).
- Thème clair sur un écran physique / Police réelle : polices externes bloquées, rendu Chromium headless.
- Aucun test sur les autres apps (FabTrack, FabHome, etc.) au-delà de la suite FabBoard ; la suite racine reste non exécutable intégralement sur Windows sans Docker/WSL.
- Non déployé (aucun serveur touché).
