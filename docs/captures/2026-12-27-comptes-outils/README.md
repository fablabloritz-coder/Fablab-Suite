# Captures — identifiants des outils d'entretien (27/12/2026)

Captures Playwright du rendu réel de la carte **Outils** (vue Entretien) avec des
données simulées. Aucun identifiant réel n'apparaît : le mot de passe affiché
est un exemple (`EXEMPLE-MOT-DE-PASSE-NON-REEL`).

| Fichier | Ce qui est montré |
| --- | --- |
| `avant-sans-identifiants.png` | Avant : boutons Ouvrir, Journaux, Redémarrer, Sauvegarder, Réinitialiser. Aucun bouton Identifiants. |
| `apres-identifiants-bouton.png` | Après : bouton **Identifiants** à côté de **Ouvrir** pour GlitchTip, Dozzle, Beszel et Healthchecks (pas pour Diun, qui n'a pas de compte). |
| `apres-identifiants-panneau.png` | Panneau ouvert : adresse, identifiant, bouton « Copier l'identifiant », mot de passe masqué avec « Afficher le mot de passe » et « Copier le mot de passe », date de création et note. |
| `apres-identifiants-affiche.png` | Après clic sur « Afficher le mot de passe » : le mot de passe d'exemple devient visible et le bouton passe à « Masquer le mot de passe ». |

Commande : `python tools/gui_capture/capture_comptes_outils.py`.

Ces captures prouvent le rendu et les interactions simulées. Elles ne prouvent
pas la lecture réelle sur `servlefchr` : voir les tests et la vérification
serveur dans `docs/SESSION_LOG.md`.
