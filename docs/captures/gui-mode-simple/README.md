# Captures — centre de contrôle (GUI 2.29)

Captures Playwright du dossier `web/`, régénérées par
`tools/gui_capture/capture_gui.py`. Le script sert la page en local avec un faux
`/eel.js`, simule un serveur connecté (`run_mode: ssh`, actions actives) et
injecte un journal de santé réel (`build_health_report`) : aucune connexion SSH
n'est utilisée. Les versions des deux canaux viennent d'une réponse
`beta_status` figée (mêmes champs que la lecture serveur réelle). Pour le
premier écran, `get_state` et `test_ssh_connection` reçoivent aussi des réponses
figées, avec les mêmes textes que le backend.

| Fichier | Ce qu'il montre |
|---|---|
| `avant-interface-avancee-1440.png` | L'interface avant le chantier (GUI 2.25, code du commit précédent). |
| `apres-mode-simple-1440.png` | Mode simple, état normal, 1440 px. |
| `apres-mode-simple-1280.png` | Mode simple, état normal, portable 1280 px. |
| `apres-mode-simple-390.png` | Mode simple, état normal, téléphone 390 px. |
| `apres-mode-simple-probleme-1440.png` | Problème simulé : sauvegarde en échec et Fabtrack arrêté. |
| `apres-mode-simple-version-stable-1440.png` | Stable actif, deux changements d'avance sur la bêta. |
| `apres-mode-simple-version-beta-1440.png` | Bêta active, trois nouveautés d'avance sur le stable. |
| `apres-mode-simple-version-identiques-1440.png` | Les deux canaux au même commit : versions identiques. |
| `apres-premier-ecran-choix-1440.png` | Premier écran : les deux choix, aucun serveur enregistré. |
| `apres-premier-ecran-choix-390.png` | Les deux choix sur téléphone. |
| `apres-premier-ecran-connexion-1440.png` | Formulaire de connexion : adresse, identifiant, mot de passe jamais enregistré. |
| `apres-premier-ecran-echec-injoignable-1440.png` | Échec : serveur injoignable, avec l'action à faire. |
| `apres-premier-ecran-echec-ssh-ferme-1440.png` | Échec : SSH fermé. |
| `apres-premier-ecran-echec-identifiants-1440.png` | Échec : identifiants refusés. |
| `apres-premier-ecran-echec-droits-1440.png` | Échec : droits insuffisants. |
| `apres-premier-ecran-succes-1440.png` | Connexion réussie, avant le mode simple. |
| `apres-premier-ecran-tutoriel-1440.png` | Guide en quatre étapes, pour qui n'a pas encore de serveur. |
| `apres-premier-ecran-tutoriel-etapes-1440.png` | Les étapes 3 et 4 du guide, avec où vérifier. |
| `apres-mise-en-route-a-jour-1440.png` | Mise en route : local par défaut, compte admin, bouton « Tout est à jour ». |
| `apres-mise-en-route-installer-1440.png` | Rien n'est installé : le bouton propose « Installer la suite ». |
| `apres-mise-en-route-mise-a-jour-1440.png` | Une version plus récente existe : « Mettre à jour la suite ». |
| `apres-mise-en-route-https-1440.png` | Choix « Chiffré (HTTPS local) », à appliquer. |
| `apres-mise-en-route-domaine-1440.png` | Choix « Nom de domaine (HTTPS) », à appliquer. |
| `apres-mise-en-route-en-cours-1440.png` | Action en cours : étapes en français et barre à 32 %. |
| `apres-mise-en-route-echec-1440.png` | Échec : une phrase et l'action à faire. |
| `apres-mise-en-route-390.png` | La mise en route sur téléphone. |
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
