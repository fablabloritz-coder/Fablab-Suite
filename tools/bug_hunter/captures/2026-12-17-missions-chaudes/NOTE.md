# Captures — missions chaudes, épingle et thème du widget Missions (17/12/2026)

Vérification visuelle Playwright des applications réelles FabBoard et FabTrack,
sur des bases SQLite temporaires (hors dépôt) avec des missions d'essai
couvrant échéances, urgences, catégories, auteurs d'étape et épingles.

## Scénarios

| Fichier | Application | Contenu |
|---|---|---|
| `01-clair-epingles-3-chaudes.png` | FabBoard | widget Missions, thème clair, 2 épinglées + mix, 3 cartes chaudes |
| `02-clair-epingles-1-chaude.png` | FabBoard | thème clair, 1 seule épinglée (score 0), 1 carte chaude pleine largeur |
| `03-clair-sans-epingle-3-chaudes.png` | FabBoard | thème clair, aucune épingle, mix seul, 3 cartes chaudes |
| `04-clair-sans-epingle-1-chaude.png` | FabBoard | thème clair, aucune épingle, une seule mission avec score > 0, 1 carte |
| `05-sombre-epingles-3-chaudes.png` | FabBoard | thème sombre, 2 épinglées + mix, 3 cartes chaudes |
| `06-sombre-epingles-1-chaude.png` | FabBoard | thème sombre, 1 seule épinglée, 1 carte chaude |
| `07-sombre-sans-epingle-3-chaudes.png` | FabBoard | thème sombre, aucune épingle, mix seul, 3 cartes chaudes |
| `08-sombre-sans-epingle-1-chaude.png` | FabBoard | thème sombre, aucune épingle, 1 carte chaude |
| `09-sombre-1920x1080-3-chaudes.png` | FabBoard | même rendu sombre à 1920 × 1080 |
| `10-slides-config-affichage.png` | FabBoard | réglage « Affichage » (Sombre par défaut / Clair) dans la configuration du widget sur la page Slides |
| `11-fabtrack-missions-avant-epinglage.png` | FabTrack | épingles visibles sur les cartes avant bascule |
| `12-fabtrack-missions-apres-clic.png` | FabTrack | clic souris sur une épingle : état doré, toast « Mission épinglée », fenêtre de détail non ouverte |
| `13-fabtrack-missions-epingles-clavier.png` | FabTrack | parcours clavier réel Tab → Entrée puis Tab → Espace, focus conservé sur l'épingle après re-rendu |
| `14-fabtrack-modal-epingle.png` | FabTrack | fenêtre de détail d'une mission épinglée : interrupteur « Épingler cette mission » coché |

## Contrôles automatisés dans le script de capture

- FabBoard : classe de thème `fs-widget-theme-clair` / `fs-widget-theme-sombre`
  et jeton de fond/contexte conformes, nombre exact de cartes chaudes (1 ou 3),
  en-têtes `Mission, Catégorie, État, Dernière étape, Retard`, aucun débordement
  horizontal à 1440 et 1920 px, aucune erreur console.
- Réglage UI : ouverture de la configuration du widget sur `/slides`, options
  `Sombre (par défaut)` et `Clair`, valeur initiale `sombre`, bascule sur
  `clair` puis vérification que le dashboard réel rend `fs-widget-theme-clair`.
- FabTrack : opacité 1 des épingles sans survol, clic sans ouverture de modale,
  toast, `aria-pressed`, focus clavier conservé après la bascule, état coché
  dans `#missionEpingle`, et 3 missions épinglées relues via
  `GET /missions/api/list`.

## Non vérifié visuellement

- Rendu sur un téléviseur physique ou avec une police système autre que celle
  de Chromium headless (1440 × 900 et 1920 × 1080 testés).
- Thème sombre de l'application FabTrack (non demandé ; la page Missions a été
  vérifiée en thème clair).
- Refus anonyme, révocation de poste et jeton CSRF invalide : couverts par les
  tests unitaires et d'intégration, pas par une capture.
- Défaut `sombre` du widget : conforme au tableau de bord TV actuel ; à
  confirmer par Steven s'il préfère `clair` par défaut.
