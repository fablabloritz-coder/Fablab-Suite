# Captures — accès admin réglable par cases

Captures Playwright réelles des cinq applications, produites par
`tests/e2e/test_acces_admin.py` (navigateur Chromium, base temporaire).

| Fichier | Ce qu'il montre |
|---|---|
| `1-reglages-acces-admin.png` | Page `/acces-admin` ouverte depuis les Paramètres de FabTrack : onglet FabTrack, sections « Tous les jours — libre », « Proposé (coché) », « Toujours protégé », cases verrouillées grisées avec cadenas, bouton « Revenir aux défauts ». |
| `2-demande-mot-de-passe-fabtrack.png` | Fenêtre ponctuelle affichée sur FabTrack avant l'action protégée « Gérer les classes, référents, préparateurs, services, types d'activité, catégories » : action nommée, mention « La session du poste reste ouverte », champ mot de passe. |
| `3-reglages-acces-admin-pretgo.png` | Page `/acces-admin`, onglet PretGo : prêts, réservations, personnes, inventaire, annuaire, liste rouge et réglages avec leurs cases libres, cochées ou verrouillées (cadenas). |
| `4-demande-mot-de-passe-pretgo.png` | Fenêtre ponctuelle sur PretGo avant la création d'une catégorie de personnes : la saisie « E2E Catégorie Acces Admin » est conservée sous la fenêtre, action et niveau affichés. |
| `5-reglages-acces-admin-fabinventory.png` | Page `/acces-admin`, onglet FabInventory : masters, feuille de route et demandes d'installation, sans section supplémentaire. |
| `6-demande-mot-de-passe-fabinventory.png` | Fenêtre ponctuelle sur FabInventory avant l'ajout d'un logiciel : la modale et la saisie restent en place, mention de l'action « Toujours protégé ». |
| `7-reglages-acces-admin-fabboard.png` | Page `/acces-admin`, onglet FabBoard : diapos, médias, sources et thème. |
| `8-demande-mot-de-passe-fabboard.png` | Fenêtre ponctuelle sur FabBoard avant l'enregistrement d'une diapo : la configuration en cours (durée, écran, widgets) reste visible derrière la fenêtre. |
| `9-reglages-acces-admin-fabhome.png` | Page `/acces-admin`, onglet FabHome : raccourcis, pages et widgets, applis de la Suite, services, profils et configuration ; aucune section « fonds ». |
| `10-demande-mot-de-passe-fabhome.png` | Fenêtre ponctuelle sur FabHome avant la création d'un groupe de raccourcis : le formulaire et la saisie « E2E Groupe Acces Admin » restent sur la page. |
| `11-export-demande-mot-de-passe-fabtrack.png` | Fenêtre ponctuelle sur FabTrack avant l'export CSV complet depuis `/export` : action « Exporter les données depuis un écran (CSV, PDF) », mention « La session du poste reste ouverte », page d'export conservée derrière. |
| `12-export-csv-pretgo.png` | Fenêtre ponctuelle sur PretGo avant l'export CSV depuis `/statistiques` : la confirmation précède le téléchargement, sans quitter la page. |
| `13-export-pdf-fabinventory.png` | Fenêtre ponctuelle sur FabInventory avant le téléchargement du PDF des logiciels importants depuis la checklist imprimable (checklist vide dans la base temporaire du test). |

Le scénario vérifie pour chaque application que `/acces-admin` affiche les
défauts du document validé, qu'une action « toujours protégée » est grisée avec
cadenas et refusée côté API, et qu'une écriture protégée ouvre la fenêtre sans
quitter la page ni perdre la saisie. Il vérifie aussi qu'un mauvais mot de passe
affiche une erreur sans fermer la fenêtre, que le bon mot de passe rejoue
l'action avec le jeton court, que la session administrateur reste ouverte et
que l'écriture aboutit. Sur FabTrack, il bascule aussi une case puis la remet et
vérifie les exports : GET direct refusé en 403 sans jeton, fenêtre de
confirmation avec action nommée, mauvais mot de passe refusé, CSV téléchargé et
lisible après confirmation sans quitter `/export`, puis niveau « libre » qui
télécharge directement. PretGo et FabInventory vérifient aussi le téléchargement
d'un CSV et d'un PDF réels derrière la confirmation. Sur FabInventory, un
formulaire d'authentification exempté affiche bien son erreur HTML après envoi.
