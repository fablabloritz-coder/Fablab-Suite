# Captures — écran de chargement du lanceur (29 décembre 2026)

Captures Playwright du dossier `web/` réel, servi en local avec un faux
`/eel.js` : aucun serveur du lycée, aucune connexion SSH, aucune donnée réelle.
Le faux module laisse certains appels en attente pour photographier chaque
étape de l'écran de chargement.

- **Avant** : `web/` tel qu'il était sur `main` avant ce chantier (commit
  `791d8e07`, interface v2.70). Il n'existe pas d'écran de chargement dédié :
  seule une petite ligne d'état avec un anneau apparaît dans la carte
  « Connexion au serveur ».
- **Après** : `web/` courant (interface v2.71). Une carte sobre s'affiche
  par-dessus le lanceur : une ligne par étape, coche ✅ quand l'étape est
  passée, anneau discret sur celle en cours, cercle vide sur celles à venir.

| Fichier | Ce que montre la capture |
|---|---|
| `avant-demarrage-connexion-1440.png` | Avant : au démarrage, la connexion en cours n'apparaît que par une petite ligne « Connexion au serveur… » et un anneau dans la carte ; le reste de la page semble figé. |
| `avant-reconnecter-1440.png` | Avant : serveur injoignable, la phrase et le lien « Se reconnecter » existent déjà ; aucun écran de chargement n'accompagne le clic. |
| `apres-demarrage-connexion-1440.png` | Après : au démarrage, l'écran de chargement « FabLab Suite — Démarrage de la suite » montre « Connexion au serveur… » en cours (anneau), les trois autres étapes en attente (cercle vide). |
| `apres-demarrage-version-1440.png` | Après : connexion passée (✅), « Vérification de la version… » en cours, les deux dernières étapes en attente. |
| `apres-demarrage-suite-1440.png` | Après : connexion et version passées (✅, ✅), « Vérifications de la suite… » en cours, « Ouverture de FabLab Suite… » en attente. |
| `apres-demarrage-termine-1440.png` | Après : l'écran de chargement s'est refermé seul ; la ligne « ✓ Connecté à fablab@192.168.1.50. » et l'état « Tout va bien, la suite est à jour. » sont visibles. |
| `apres-version-non-verifiee-1440.png` | Après, vérification de la version lente (backend muet) : au bout du délai, l'étape devient un avertissement ⚠️ « Version non vérifiée. Le lanceur continue. » et les vérifications de la suite démarrent quand même. |
| `apres-reconnecter-avant-clic-1440.png` | Après : serveur injoignable, la phrase et le bouton « Se reconnecter » restent affichés (comme avant). |
| `apres-reconnexion-1440.png` | Après, clic sur « Se reconnecter » : même écran de chargement, titre « Reconnexion au serveur », mêmes quatre étapes. |
| `apres-ouverture-fabhome-1440.png` | Après, clic sur « Ouvrir » pour FabHome : mêmes étapes, les trois premières cochées, dernière ligne « Ouverture de FabHome… », carte jaune et symbole 🏠 de FabHome. |
| `apres-ouverture-fabtrack-1440.png` | Après, clic sur « Ouvrir » pour Fabtrack : carte verte et symbole 🛠️ de FabTrack, « Ouverture de Fabtrack… ». |
| `apres-demarrage-connexion-390.png` | Après sur téléphone (390 px) : l'écran de chargement reste lisible et centré. |
| `apres-mouvement-reduit-1440.png` | Après avec `prefers-reduced-motion: reduce` : l'anneau animé est remplacé par le symbole fixe ⏳, sans mouvement. |

## Remarques de lecture

- Dans les captures, l'animation de l'anneau est gelée par la feuille de style
  des captures (`FREEZE_CSS`) : l'anneau reste visible, immobile sur l'image.
- La page derrière l'écran de chargement suit déjà les réponses simulées
  (canal stable, santé verte) ; l'écran de chargement est au premier plan.
- Le nom « Fabtrack » dans la ligne d'ouverture reprend le nom de l'adresse
  affichée dans « Vos adresses » ; la carte garde le symbole et le vert de
  FabTrack.

## Reproduction

```bash
pip install playwright && playwright install chromium
. "$(bash tests/e2e/install_chromium_libs.sh)"   # bibliothèques Chromium sans root
python tools/gui_capture/capture_chargement_lanceur.py
```

Le script archive `web/` du commit `791d8e07` pour la série « avant », puis
sert le `web/` courant pour la série « après ». La version « avant » vient de
l'historique Git local : sans ce commit, seule la série « après » peut être
rejouée (adapter `web_avant`).

## Limites

- Le faux `/eel.js` remplace le backend Windows : la connexion SSH, la lecture
  réelle de santé et le vrai navigateur du poste ne sont pas exécutés ici.
- Aucune capture d'une vraie fenêtre Edge/WebView2 sous Windows n'a été prise ;
  le rendu vient de Chromium avec le vrai HTML, le vrai CSS et le vrai JS.
- La vérification « version lente » est simulée par une promesse qui ne répond
  pas avant le plafond de 4 secondes ; le vrai réseau du lycée n'est pas testé.
- L'étape « Vérification de la version… » lit le canal et le helper du lanceur
  (`launcher_channel_status`). La version GitHub de l'interface est vérifiée par
  `run_fabsuite_ssh.ps1` avant l'ouverture de la fenêtre.
