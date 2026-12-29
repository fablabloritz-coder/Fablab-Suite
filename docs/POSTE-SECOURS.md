# Page de secours locale des postes kiosque

Quand le serveur FabLab Suite ne répond pas, un poste kiosque (écran mural
FabBoard, comptoir PretGo) n'affiche plus la page d'erreur du navigateur ni une
page blanche : il affiche une page de secours locale, aux couleurs de
l'application du poste. Dès que le serveur répond, l'écran revient tout seul
dans l'application, sans aucune touche à presser.

Aucune modification n'est apportée aux applications, à Keycloak, aux règles
d'accès ni aux données. Le serveur n'est pas modifié : la page est servie par le
poste lui-même.

## Postes concernés

| Poste | Fichier de lancement | Application | Page locale |
|---|---|---|---|
| Écran mural FabBoard (kiosque, sans clavier) | `FabBoard/ecran_kiosque.bat` | FabBoard (violet `#caade5` / `#6b21a8`) | `http://127.0.0.1:5589/` |
| Comptoir PretGo (plein écran au démarrage) | `PretGo/comptoir_kiosque.bat` | PretGo (bleu `#75c4ed` / `#0369a1`) | `http://127.0.0.1:5099/` |

La même page existe pour les cinq applications avec leur couleur et leur
symbole (`scripts/poste_secours.py`, table `APPS`) : FabHome (jaune), FabTrack
(vert `#8FD9B6` / `#0E7C5A`), PretGo (bleu), FabBoard (violet), FabInventory
(orange). Les ports locaux sont distincts : FabHome 3099, FabTrack 5699, PretGo
5099, FabBoard 5589, FabInventory 5799.

## Ce que voit le poste

- **Avant** : le serveur est injoignable, le navigateur montre sa page d'erreur
  ou une page blanche (capture `avant-navigateur-injoignable.png`).
- **Pendant la panne** : page claire et lisible à 3 mètres sur un écran mural
  (captures `apres-fabboard.png`, `apres-pretgo.png`, `apres-fabtrack.png`),
  avec le symbole et les couleurs de l'application, le nom de l'application, le
  message « Serveur injoignable. Nouvel essai… », le compteur d'essais et la
  mention « Aucune touche à presser : l'écran revient tout seul dans
  <application> dès que le serveur répond. »
- **Retour** : dès que le serveur répond, la page revient d'elle-même dans
  l'application (`retour-automatique-fabboard.png`).

## Fonctionnement

`scripts/poste_secours.py` (bibliothèque standard Python uniquement, aucune
dépendance à installer) assure les trois rôles :

1. **Petit serveur local**, lié à `127.0.0.1` seulement, sur le port local du
   poste. Il sert :
   - `/` : la page de secours HTML (sans ressource externe, sans CDN) ;
   - `/etat` : l'état JSON de la surveillance (`en_ligne`, `essais`,
     `intervalle`, `app`, `nom`) ; aucune adresse de serveur ni secret ;
   - `/ouvrir` : redirection `302` vers l'application si le serveur répond,
     sinon retour à la page de secours (aucune redirection ouverte possible :
     seule l'adresse configurée est utilisée) ;
   - tout le reste : `404`, et les méthodes d'écriture sont refusées (`405`).
2. **Surveillance** : toutes les `--intervalle` secondes (5 s par défaut), le
   poste interroge `/api/fabsuite/health` du serveur. Une réponse HTTP
   inférieure à 500 (même 401 ou 403) prouve que le serveur répond ; une erreur
   5xx, un délai dépassé (3 s par défaut) ou une connexion refusée veulent dire
   « injoignable ».
3. **Navigateur kiosque** (`--kiosque`) : il lance Edge ou Chrome en plein
   écran (`--kiosk`) avec un profil dédié
   (`%LOCALAPPDATA%\FabSuite\kiosque-<app>`), pour ne jamais toucher aux autres
   fenêtres du poste.
   - Le serveur tombe pendant que l'application est affichée : le navigateur
     kiosque est arrêté et relancé sur la page de secours locale.
   - Le serveur revient : la page de secours interroge `/etat` toutes les
     secondes et revient dans l'application via `/ouvrir`, sans touche à
     presser.
   - Le navigateur est fermé ou planté : il est relancé.
   - Le poste Python tombe : le fichier `.bat` le relance dans une boucle
     (`:boucle` … `goto boucle`, attente de 3 secondes).

La page est aussi enregistrée sur le poste dans
`%LOCALAPPDATA%\FabSuite\secours-poste\<app>.html`, avec un manifeste
`secours.json` (port local, intervalle, nom). C'est le même principe que le
**secours hors ligne du lanceur** `%LOCALAPPDATA%\FabSuite\secours-hors-ligne` :
un repli local, sur le poste, jamais servi par le serveur. La page est servie
par le petit serveur local `http://127.0.0.1:<port>/` ; le fichier écrit sur le
disque sert de copie de contrôle.

## Lancer un poste

Sur le poste Windows, il suffit de double-cliquer sur le `.bat` (ou de le mettre
au démarrage de session pour le comptoir / l'écran mural) :

- `PretGo/comptoir_kiosque.bat` ;
- `FabBoard/ecran_kiosque.bat`.

Chaque `.bat` contient en tête l'adresse du serveur surveillé :

```bat
set "URL_SERVEUR=http://servlefchr:5000/"
```

Remplacez `servlefchr` par le nom ou l'adresse IP du serveur si besoin. On peut
aussi passer l'adresse en argument du `.bat` :
`comptoir_kiosque.bat http://192.168.1.20:5000/`. Pour l'écran 2 de FabBoard,
utilisez `http://servlefchr:5580/ecran/2/`.

Le `.bat` doit rester dans son dossier de l'application, dans le dépôt FabLab
Suite : il appelle `..\scripts\poste_secours.py`. Il cherche Python 3 (`py -3`
puis `python`) et affiche un message clair s'il manque.

Lancement manuel possible depuis la racine du dépôt :

```bash
# Serveur local seul (sans navigateur), utile pour essayer ou capturer
python scripts/poste_secours.py --app fabboard --url http://servlefchr:5580/ --port 5589

# Poste complet : navigateur kiosque plein écran surveillé
python scripts/poste_secours.py --app pretgo --url http://servlefchr:5000/ --port 5099 --kiosque
```

Options utiles : `--intervalle` (secondes entre deux essais, 5 par défaut),
`--delai` (délai maximal d'un essai, 3 s par défaut), `--navigateur <chemin>`
(si Edge/Chrome n'est pas détecté automatiquement), `--sans-copie-locale`
(n'écrit pas la copie dans `%LOCALAPPDATA%`).

## Sécurité

- Le serveur local écoute **uniquement sur `127.0.0.1`** ; il n'est pas
  joignable depuis le réseau.
- La page ne contient aucun secret, aucun jeton, aucun mot de passe, aucune
  adresse de serveur, aucune ressource externe, aucun formulaire. Elle n'ouvre
  aucun accès et ne change rien à Keycloak, aux sessions, aux cookies de poste
  ni aux droits.
- `/ouvrir` ne redirige que vers l'adresse d'application configurée au
  lancement ; un paramètre `url` ajouté à la main est ignoré.
- En-têtes envoyés par le serveur local : `Cache-Control: no-store`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY` et une CSP fermée
  (`default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline';
  connect-src 'self'; frame-ancestors 'none'`).
- L'adresse du serveur est refusée si elle contient des identifiants
  (`http://utilisateur:motdepasse@…`) ou des caractères de contrôle.
- Le navigateur kiosque utilise son propre profil : aucune autre fenêtre du
  poste n'est fermée quand le serveur tombe.

## Vérifications

Tests automatiques (racine) :

```bash
python3 -m unittest tests.test_poste_secours -v
```

Ils couvrent le contenu et les couleurs de la page pour les cinq applications,
l'absence de ressource externe et de secret, le serveur local (boucle locale
seulement, en-têtes, `/etat`, `/ouvrir` sans redirection ouverte, méthodes
refusées), la logique de nouvel essai (`Surveillance`, décision du navigateur),
la copie locale et le contenu CRLF des deux `.bat`.

Captures et retour automatique (Playwright, Chromium) :

```bash
. "$(bash tests/e2e/install_chromium_libs.sh)"   # bibliothèques Chromium sans root
python tools/gui_capture/capture_poste_secours.py
```

Le script vérifie aussi le retour automatique : la page de secours s'affiche
hors ligne, le serveur simulé démarre, et la page revient seule dans
l'application sans clic ni touche. Les captures sont dans
[`docs/captures/2026-12-29-poste-secours/`](captures/2026-12-29-poste-secours/README.md).

## Ce qui n'a pas été vérifié en vrai

- **Poste kiosque Windows réel** : le `.bat` n'a pas été exécuté sur un poste
  Windows ; le lancement réel d'Edge/Chrome en `--kiosk`, l'arrêt ciblé du
  navigateur kiosque (`taskkill /PID … /T /F`) et le retour visuel sur l'écran
  mural restent à vérifier sur le poste.
- **Coupure réseau réelle** : la panne est simulée (port fermé / serveur
  simulé qui répond). Une coupure Wi-Fi ou un arrêt réel du serveur n'a pas été
  reproduit.
- **Session Keycloak réelle** : le retour dans l'application réutilise la
  session du navigateur kiosque ; la connexion Keycloak n'a pas été rejouée.
- Le rendu des emojis a été vérifié dans Chromium avec la police
  Noto Color Emoji ; sur Windows, c'est Segoe UI Emoji qui les affiche.
