# Captures — réinitialisation des mots de passe des outils (27/12/2026)

Captures Playwright du rendu réel de la carte **Outils** (vue Entretien) avec des
données simulées. Aucun identifiant réel n'apparaît : le nouveau mot de passe
affiché est un exemple (`NOUVEAU-EXEMPLE-MOT-DE-PASSE-NON-REEL`).

| Fichier | Ce qui est montré |
| --- | --- |
| `avant-reset-glitchtip-seul.png` | Avant (commit `39a4eb0`) : seul GlitchTip a « Réinitialiser le mot de passe GlitchTip » ; Dozzle, Beszel et Healthchecks ont seulement « Identifiants ». Diun n'a ni compte ni réinitialisation. |
| `apres-reset-quatre-outils.png` | Après : « Réinitialiser le mot de passe <outil> » pour GlitchTip, Dozzle, Beszel et Healthchecks, à côté d'« Identifiants ». |
| `apres-reset-bouton-desactive-raison.png` | Outil avec compte mais sans méthode : le bouton de Dozzle est grisé et la raison « Changement du mot de passe indisponible : méthode absente pour cet outil. » est écrite à côté. |
| `apres-reset-confirmation.png` | Modale de confirmation avant le changement : compte administrateur concerné, application dans l'outil, enregistrement en 600 et dans les identifiants, affichage une seule fois, jamais dans le journal, redémarrage seulement si nécessaire. |
| `apres-reset-nouveau-mot-de-passe.png` | Après confirmation : bloc « Nouveau mot de passe de GlitchTip » avec identifiant, mot de passe d'exemple visible, « Copier le mot de passe » et « Fermer ». Le bandeau de statut ne contient pas le mot de passe. |

Commande : `python tools/gui_capture/capture_reset_mots_de_passe_outils.py`.

Ces captures prouvent le rendu et les interactions simulées. Elles ne prouvent
pas la modification réelle sur `servlefchr` : voir les tests et la vérification
serveur dans `docs/SESSION_LOG.md` et `docs/AUDIT-ETAT-INSTALLATION.md`.
