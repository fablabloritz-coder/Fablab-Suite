# Captures — accès admin réglable par cases

Captures Playwright réelles de FabTrack, produites par
`tests/e2e/test_acces_admin.py` (navigateur Chromium, base temporaire).

| Fichier | Ce qu'il montre |
|---|---|
| `1-reglages-acces-admin.png` | Page `/acces-admin` ouverte depuis les Paramètres de FabTrack : onglet FabTrack, sections « Tous les jours — libre », « Proposé (coché) », « Toujours protégé », cases verrouillées grisées avec cadenas, bouton « Revenir aux défauts ». |
| `2-demande-mot-de-passe-fabtrack.png` | Fenêtre ponctuelle affichée sur FabTrack avant l'action protégée « Gérer les classes, référents, préparateurs, services, types d'activité, catégories » : action nommée, mention « La session du poste reste ouverte », champ mot de passe. |

Le scénario vérifie aussi qu'un mauvais mot de passe affiche une erreur sans
fermer la fenêtre, que le bon mot de passe rejoue l'action avec le jeton court
et que la session administrateur reste ouverte après la confirmation. Il bascule
aussi une case (sans en-tête CSRF injecté par le banc) puis la remet, et ajoute
un article par le formulaire HTML natif de `/stock/articles` : la fenêtre
s'ouvre avant l'envoi, la saisie reste sur la page et l'article est créé.
