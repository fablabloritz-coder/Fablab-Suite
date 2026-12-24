# Captures de la refonte du parcours graphique FabHome

Paires avant/après pour l'étape 5 (Keycloak dans le mode simple, rangement du mode avancé).

- **Avant** : fichiers `web/` réels du commit bêta `e4720663` (interface v2.65, FabHome 1.53.0).
- **Après** : mêmes fichiers + couche de maquette `tools/gui_capture/refonte_mockup.css` et `refonte_mockup.js` (déplacement et renommage des cartes existantes ; aucun fichier de `web/` n'est modifié).
- **Cadrage** : Playwright headless Chromium, 1440 × 1000, animations et transitions gelées, même jeu de données dans chaque paire.
- **Document** : `docs/REFONTE_GUI_SSO.md` (inventaire, structure cible, matrice des actions, décisions).

| Paire | Contenu | Avant | Après |
|---|---|---|---|
| 1 | Mode simple, état de la bêta réelle (Keycloak prêt, 5 apps branchées, compte admin) | `01-simple-pret-avant.png` | `02-simple-pret-apres.png` |
| 2 | Mode simple, serveur neuf simulé (tout est à préparer) | `03-simple-a-preparer-avant.png` | `04-simple-a-preparer-apres.png` |
| 3 | Santé | `05-avance-sante-avant.png` | `06-avance-sante-apres.png` |
| 4 | Installation > Serveur SSH | `07-avance-installation-avant.png` | `08-avance-installation-apres.png` |
| 5 | Bêta : vue Canal bêta avant, onglet Bêta d'Installation après | `09-avance-beta-avant.png` | `10-avance-beta-apres.png` |
| 6 | Connexion : carte Keycloak dans Santé avant, vue Connexion après | `11-avance-connexion-avant.png` | `12-avance-connexion-apres.png` |
| 7 | Sauvegardes | `13-avance-sauvegardes-avant.png` | `14-avance-sauvegardes-apres.png` |
| 8 | Alertes | `15-avance-alertes-avant.png` | `16-avance-alertes-apres.png` |
| 9 | Entretien : carte Entretien dans Santé avant, vue Entretien après | `17-avance-entretien-avant.png` | `18-avance-entretien-apres.png` |
| 10 | Journal | `19-avance-journal-avant.png` | `20-avance-journal-apres.png` |

Pour régénérer les images (les deux versions utilisent la même source bêta) :

```bash
mkdir -p /tmp/fabsuite-beta-web
git archive e4720663 web | tar -x -C /tmp/fabsuite-beta-web
python3 tools/gui_capture/capture_refonte_gui.py --web-dir /tmp/fabsuite-beta-web/web
```

## Captures du vrai GUI refondu (interface v2.66)

Le dossier `reel/` contient les captures du vrai dossier `web/` de la branche
`beta` après la refonte, sans couche de maquette : `capture_refonte_reelle.py`
sert `web/` tel quel avec le même jeu de données simulé et vérifie le DOM réel
(sept vues dans l'ordre, un seul bouton bêta, un seul acquittement d'alerte,
un seul bouton Domaine public, cartes rangées, aucun identifiant dupliqué,
mode simple sans jargon, récapitulatif 3 ✓ / 3 ○, liens de Santé).

| Fichier | Contenu |
|---|---|
| `reel/simple-pret.png` | Mode simple, bêta prête : Service de connexion ✓, Applications branchées ✓, Premier compte ✓ |
| `reel/simple-a-preparer.png` | Mode simple, serveur neuf : trois ○ et bouton « Installer et préparer la connexion » |
| `reel/avance-01-sante.png` | Santé, vue de synthèse et liens vers les vues dédiées |
| `reel/avance-02-installation.png` | Installation > Serveur SSH, domaine public et frise 1→8 |
| `reel/avance-03-installation-beta.png` | Installation > onglet Bêta, bouton unique |
| `reel/avance-04-connexion.png` | Connexion : service de connexion, comptes de secours, postes |
| `reel/avance-05-sauvegardes.png` | Sauvegardes, dont la sauvegarde de la connexion |
| `reel/avance-06-alertes.png` | Alertes et acquittement |
| `reel/avance-07-entretien.png` | Entretien : entretien, espace, nettoyage, dossiers |
| `reel/avance-08-journal.png` | Journal, terminal complet |

Régénérer les captures et la vérification du vrai GUI :

```bash
python3 tools/gui_capture/capture_refonte_reelle.py
```
