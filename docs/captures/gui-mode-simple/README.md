# Captures — mode simple du centre de contrôle (GUI 2.26)

Captures Playwright du dossier `web/`, régénérées par
`tools/gui_capture/capture_gui.py`. Le script sert la page en local avec un faux
`/eel.js`, simule un serveur connecté (`run_mode: ssh`, actions actives) et
injecte un journal de santé réel (`build_health_report`) : aucune connexion SSH
n'est utilisée.

| Fichier | Ce qu'il montre |
|---|---|
| `avant-interface-avancee-1440.png` | L'interface avant le chantier (GUI 2.25, code du commit précédent). |
| `apres-mode-simple-1440.png` | Mode simple, état normal, 1440 px. |
| `apres-mode-simple-1280.png` | Mode simple, état normal, portable 1280 px. |
| `apres-mode-simple-390.png` | Mode simple, état normal, téléphone 390 px. |
| `apres-mode-simple-probleme-1440.png` | Problème simulé : sauvegarde en échec et Fabtrack arrêté. |
| `apres-interface-avancee-1440.png` | Interface avancée retrouvée : sept rubriques, tous les boutons, plus la case de bascule au bas du menu. |

## Régénérer

```bash
python3 -m venv .venv
.venv/bin/pip install playwright==1.65.3
.venv/bin/playwright install chromium
.venv/bin/python tools/gui_capture/capture_gui.py
```

Sans sudo pour les bibliothèques système :

```bash
tests/e2e/install_chromium_libs.sh      # écrit env.sh
. ~/.cache/fabsuite-playwright-libs/env.sh
.venv/bin/python tools/gui_capture/capture_gui.py
```

La capture « avant » vient du code précédent : elle se régénère en servant une
copie de `web/` extraite du commit d'avant (`git show <commit>:web/...`). Elle
est conservée telle quelle dans ce dossier.

## Ce que les captures ne prouvent pas

- L'état vient de `build_health_report` avec des données figées, pas d'un
  serveur SSH réel.
- Les captures montrent le rendu Chromium. Elles ne remplacent pas un essai sur
  le poste de Steven (Windows, police emoji et zoom système différents).
