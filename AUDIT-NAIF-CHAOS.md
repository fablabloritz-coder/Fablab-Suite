# Audit « utilisateur naïf » et « chaos monkey » — bêta FabLab Suite

**Date :** 24 décembre 2026  
**Cadre de l'audit :** branche `beta` uniquement (commit `19d675db`), aucun code modifié, aucune PR, aucun déploiement.  
**Périmètre :** FabHome `http://192.168.1.65:3101`, FabTrack `:5655`, PretGo `:5100`, FabBoard `:5680`, FabInventory `:5690`.  
**Suivi des correctifs (24 décembre 2026) :** les constats traités portent la mention « ✅ Corrigé (PR #…) » dans leur ligne. PR fusionnées dans `beta` : sauvegarde #527, FabInventory #528, FabHome #529, FabTrack #530, FabBoard #531, PretGo #532 ; documentation dans la PR #533. Bêta redéployée (`d58a4669`) et vérifiée : les cinq apps répondent (200, FabInventory redirige vers sa connexion), sauvegarde `suite-2026-12-24-074603` OK (35 bases SQLite, aucun sidecar hôte laissé), écritures `PUT /api/theme` 200 avant/après sauvegarde, latence de `GET /api/annuaire/emprunteurs?q=a` mesurée à 0,08–0,28 s (au lieu de ~4,2 s). Les points hors périmètre demandé restent listés tels quels.

## Méthode, sauvegarde et propreté des données

- **Sauvegarde faite avant tout essai :** `./fabsuite_beta.sh backup` → snapshot `/home/steven/backup-fabsuite-beta/suite-2026-12-24-062152`, statut `ok (35 base(s) SQLite verifiee(s))`, 6 snapshots conservés.
- **Bêta :** navigation et clics réels avec Chromium headless (Playwright), en 1280×900 et 390×844, + appels HTTP directs. Aucun compte admin n'étant disponible sur la bêta (OIDC Keycloak), les écritures protégées ont été refusées ou n'ont pas été tentées.
- **Parcours admin :** rejoués sur une **copie locale du code `beta`**, avec des **bases synthétiques jetables** (répertoires temporaires supprimés à la fin), session admin injectée et client Flask de test. C'est signalé « copie locale » dans les tableaux ; ce n'est pas la bêta.
- **Données de test :** aucune donnée de test n'a été créée sur la bêta (toutes les tentatives d'écriture ont été refusées ou ont échoué ; le thème clair a été remis en place après vérification). Les bases locales temporaires ont été supprimées. Seul fichier ajouté au dépôt : ce rapport.
- **Incident à connaître (voir FabHome) :** la sauvegarde obligatoire a rendu la base FabHome bêta en lecture seule (fichiers `fabhome.db-shm` et `fabhome.db-wal` créés par l'hôte avec l'utilisateur `steven` 1000:1000, alors que le conteneur tourne en 100:101). Toute écriture FabHome répondait alors `500 attempt to write a readonly database`. Les deux fichiers sidecars (WAL vide, 0 octet) ont été supprimés après l'audit ; le changement de thème a été retesté avec succès (200, bascule clair/sombre, retour à clair). Aucune donnée n'a été perdue. **Corrigé par la PR #527** et revérifié sur la bêta le 24/12 : sauvegarde sans sidecar hôte, puis `PUT /api/theme` 200 et valeur enregistrée en base.
- **Limites détaillées** en fin de rapport.

---

## FabHome

| Scénario | Attendu | Obtenu | Gravité | Correction proposée |
|---|---|---|---|---|
| **Bêta** — Lancer la sauvegarde obligatoire, puis changer de thème | La sauvegarde ne perturbe pas les écritures ; le thème bascule et persiste | `PUT /api/theme` → **500** `attempt to write a readonly database` ; le bouton de thème revient à l'état initial sans message ; logs FabHome : traceback SQLite. Cause : `-shm/-wal` créés par `sqlite3 .backup` côté hôte en 1000:1000 au lieu de 100:101. Sidecars supprimés, puis thème testé OK (200, clair→sombre→clair) | **bloquant** (toutes les écritures FabHome après sauvegarde) — ✅ Corrigé (PR #527) | Faire ouvrir la base source en lecture seule (`mode=ro`/`immutable`) ou lancer la sauvegarde dans le conteneur, puis supprimer tout `-shm/-wal` créé par l'hôte. |
| **Bêta** — URL inconnue `/inconnu-xyz-2026` | 404 ou message clair | HTTP 200, retour silencieux sur l'accueil sans message | cosmétique | Afficher une page 404 ou un message « page inconnue » avant la redirection d'accueil. |
| **Bêta** — Chargement de l'accueil | Aucune ressource en erreur | Un 404 console récurrent : `/api/suite/apps/4/favicon` | cosmétique | Fournir le favicon manquant ou ne pas le demander pour cette app. |
| **Bêta** — Recherche web avec accents, apostrophes, guillemets, `<script>` et 260 caractères | URL encodée, aucun script exécuté | URL Google correctement encodée, `<script>` reste dans la requête, aucune exécution | — (OK) | — |
| **Bêta** — Précédent au milieu d'une recherche | Retour à l'accueil sans erreur | Retour à l'accueil, champ vide, pas d'erreur | — (OK) | — |
| **Bêta** — Cookies `session` et `fabsuite_suite_admin` modifiés à la main | Page publique 200, pas d'élévation ni de 500 | HTTP 200, accueil normal, aucune session admin | — (OK) | — |
| **Bêta** — Coupure réseau puis rechargement | Message ou page hors ligne compréhensible | Erreur navigateur standard `net::ERR_INTERNET_DISCONNECTED`, pas de page personnalisée | cosmétique | Ajouter une page/service worker « hors ligne » minimale si l'usage hors réseau est prévu. |
| **Bêta** — Réponse volontairement retardée de 5 s | Indicateur d'attente ou page utilisable | Page affichée après 5,3 s, aucun indicateur d'attente | cosmétique | Afficher un étroit indicateur de chargement initial. |
| **Bêta** — Mobile 390×844 accueil | Pas de débordement horizontal | `scrollWidth=390`, boutons accessibles | — (OK) | — |
| **Copie locale** — Ajout de fiche Annuaire vide | Erreurs claires, pas de 500 | Formulaire réaffiché, « Le nom est obligatoire. » et « Le type est obligatoire. » | — (OK) | — |
| **Copie locale** — Ajout fiche « O'Neil-Éléonore Éàç » | Accents et apostrophe conservés | Fiche `h-0001` créée, texte intact | — (OK) | — |
| **Copie locale** — Double clic Enregistrer sur une fiche identique | Une seule fiche | Deux fiches identiques créées (deux 302) | gênant — ✅ Corrigé (PR #529) | Détecter une soumission identique récente (jeton d'idempotence ou anti-doublon) et afficher un message. |
| **Copie locale** — Nom/prénom/classe de 500 caractères | Valeur bornée ou refus propre | Accepté et stocké intégralement (501/500/500 caractères) | cosmétique | Borner la longueur des champs d'identité et afficher la limite. |
| **Copie locale** — Fiche absente `/annuaire/personne/h-999999` et `/modifier` (GET et POST) | Page « fiche absente » claire, pas de 500 | HTTP 404, page d'absence explicite | — (OK) | — |
| **Copie locale** — Titre de réglage de 800 caractères via `/api/settings` | Valeur bornée ou 200 propre | HTTP 200, valeur acceptée sans borne | cosmétique | Borner les réglages texte (ex. 500 caractères) côté serveur. |
| **Copie locale** — Double clic création d'un profil de même nom | Doublon signalé proprement | Nom vide → 400 ; 1er « Visiteur test » → 201 ; 2e → **500** (`UNIQUE constraint failed: profiles.name`) | gênant — ✅ Corrigé (PR #529) | Intercepter le doublon et renvoyer 409/400 avec un message clair. |
| **Copie locale** — Thème invalide `arc-en-ciel` | 400 avec message | HTTP 400 `Thème invalide` | — (OK) | — |

---

## FabTrack

| Scénario | Attendu | Obtenu | Gravité | Correction proposée |
|---|---|---|---|---|
| **Bêta** — Enregistrer un formulaire vide, puis double clic | Validation claire, aucune requête d'écriture | Aucun POST ; message « Veuillez sélectionner un préparateur… » ; le double clic déclenche deux alertes natives successives | cosmétique | Remplacer les alertes par une validation inline et désactiver le bouton pendant le contrôle. |
| **Bêta** — Valeurs très longues (1200 car.), accents, apostrophes et `<b>` dans intitulé, classe, référent, préparateur | Champs stables, pas de crash, pas de débordement | Aucun crash, aucun débordement ; valeur conservée | cosmétique | Borner la longueur de l'intitulé et des commentaires. |
| **Copie locale** — Intitulé et commentaire de 5000 caractères accentués | Enregistrement propre ou refus avec message | 201, 5006 caractères stockés dans chaque champ | cosmétique | Borner les champs texte longs et prévenir l'utilisateur. |
| **Bêta** — Référent recherché avec une faute (`Duppont`) | Message « aucun résultat » ou suggestion | Zone de résultats vide, aucun message explicite ; le texte d'aide renvoie seulement vers FabHome → Annuaire | gênant — ✅ Corrigé (PR #530) | Afficher « Aucun référent trouvé » quand la recherche ne renvoie rien. |
| **Bêta** — Précédent au milieu d'une saisie | Retour sans erreur, saisie restaurée si prévu | Intitulé restauré, message « Saisie restaurée après reconnexion. » | — (OK) | — |
| **Bêta** — Pages publiques `/historique`, `/statistiques`, `/calculateur`, `/etat-machines`, `/stock/`, `/missions/` | Pages publiques lisibles | HTTP 200 pour chacune | — (OK) | — |
| **Bêta** — Lien public `/correspondance-annuaire` | Page publique ou message d'accès clair | Redirection vers la connexion Keycloak | cosmétique | Masquer ce lien dans le menu public ou indiquer qu'il demande une connexion admin. |
| **Bêta** — Mobile 390×844 Nouvelle saisie | Formulaire utilisable sans débordement | `scrollWidth=390` ; boutons Enregistrer (170×48) et Enregistrer & Nouveau (262×48) visibles | — (OK) | — |
| **Bêta** — Identifiants inexistants `/missions/999999`, `/consommation/999999`, `/api/consommations/999999` | 404 propre | Pages 404 ; API JSON 404 `Saisie introuvable` | — (OK) | — |
| **Bêta** — Appels directs anonymes `POST /api/consommations` et `/batch` (vide, JSON vide, JSON malformé), DELETE/PUT anonymes | Refus propre, aucune écriture | 403 JSON `Jeton CSRF manquant ou invalide`, aucune écriture | — (OK) | — |
| **Bêta** — API `/api/reference` indisponible au chargement | Message clair et possibilité de réessayer | Page chargée, bouton « Réessayer » présent | — (OK) | — |
| **Bêta** — Cookie `session` altéré puis `/parametres` | Redirection connexion, pas 500 ni accès admin | Redirection vers la connexion | — (OK) | — |
| **Copie locale** — Double soumission séquentielle d'un batch | Une seule saisie, second refusé | 1er 201, 2e 409 `doublon` avec `duplicate_id` | — (OK) | — |
| **Copie locale** — Double soumission concurrente du même batch | Une seule saisie | Une réponse 201, une réponse 409, une seule ligne créée | — (OK) | — |
| **Copie locale** — `date_saisie` dans le futur lointain (`2099-01-01 10:00`) | Date refusée avec message | **201**, saisie créée | gênant — ✅ Corrigé (PR #530) | Refuser les dates futures au-delà d'une petite tolérance et afficher un message. |
| **Copie locale** — `date_saisie` invalide (`pas-une-date`) | 400 avec message clair | **201**, saisie créée avec la chaîne invalide | gênant — ✅ Corrigé (PR #530) | Valider le format de date côté serveur avant insertion. |
| **Copie locale** — Mission avec titre « Réparer l'imprimante éàç — atelier n°1 » | Création propre, accents conservés | 201, mission créée, texte conservé | — (OK) | — |
| **Copie locale** — Mission clôturée (`termine`), rouverte (`en_cours`), reclôturée | Transitions propres et historique cohérent | 200/200/200 ; événements `a_faire→termine→en_cours→termine` ; mission listée `termine`. À noter : `completed_at` est non nul même à la création d'une mission `a_faire` (repli sur `updated_at/created_at`) et `timeline_finished_at` garde la première date de clôture (MIN) | cosmétique — ✅ Corrigé (PR #530) | Ne renseigner la date de clôture que pour une mission terminée et utiliser la dernière clôture (MAX) après réouverture. |
| **Copie locale** — Mission avec `date_echeance: "2026-13-99"` et titre de 4000 caractères | Date invalide refusée, titre borné | **201**, date invalide stockée telle quelle, titre accepté | gênant — ✅ Corrigé (PR #530) pour la date ; longueur du titre non traitée | Valider la date d'échéance au format ISO et borner la longueur du titre. |
| **Copie locale** — PUT/DELETE mission 999999 et POST étape sur 999999 | 404 JSON propre | PUT 404 `Mission non trouvée`, étape 404 ; DELETE sans jeton de confirmation renvoie 403 (politique d'accès normale, non testé avec jeton) | — (OK) | — |

---

## PretGo

| Scénario | Attendu | Obtenu | Gravité | Correction proposée |
|---|---|---|---|---|
| **Bêta** — Ouvrir `/nouveau-pret` et taper une lettre dans la recherche d'emprunteur | Suggestions en moins d'une seconde | Requête `GET /api/annuaire/emprunteurs?q=a` : **~4,2 s systématiques** (mesuré aussi sur `q=le`, `q=zzzz` et `fiche_id`) ; aucune suggestion ni indicateur pendant 4 s ; logs Waitress avec `Task queue depth` qui monte. Cause locale mesurée : `_choix_depuis_fiches` fait pour chaque fiche une recherche linéaire dans 3781 locaux (≈2955 × 3781 comparaisons normalisées) | **gênant** (comptoir très ralenti) — ✅ Corrigé (PR #532) ; mesure locale : 152,5 ms → 20,4 ms (pire cas sans `annuaire_id` : 33 977 ms → 30,0 ms) ; bêta : ~4,2 s → 0,08–0,28 s | Indexer les locaux par identité normalisée (dict) et par `fiche_id` pour passer en O(n). |
| **Bêta** — Lien « Ajouter une fiche dans l'Annuaire FabHome » | Ouvre l'Annuaire FabHome de la bêta sur le réseau local | `href="http://host.docker.internal:3101/annuaire/ajouter"` ; résolution locale vers 192.168.1.74:3101 et connexion refusée : lien cassé depuis un navigateur du LAN | gênant — ✅ Corrigé (PR #532) | Construire le lien public avec `FABSUITE_LOCAL_IP`/`FABHOME_PORT` (ou une URL publique explicite), jamais `host.docker.internal`. |
| **Bêta** — Nom d'emprunteur mal orthographié | Résultat, suggestion ou message clair | « Aucun résultat dans l'Annuaire — Ajouter une fiche dans l'Annuaire » (pas de tolérance aux fautes, mais message clair) | — (OK) | — |
| **Bêta** — Formulaire vide : clic puis double clic sur Enregistrer le prêt | Validation claire, aucune écriture | Alertes natives « Veuillez sélectionner un emprunteur. » (deux fois au double clic), aucun POST, modale d'engagement non ouverte | cosmétique | Afficher une validation inline et désactiver le bouton pendant la vérification. |
| **Bêta** — Précédent au milieu de la saisie (nom + objet) | Formulaire retrouvé sans erreur | Nom et objet restaurés au retour | — (OK) | — |
| **Bêta** — Brouillon dont la fiche emprunteur n'existe plus (`h-999999-audit`) | Avertissement « Fiche absente » et choix d'une autre personne | Après ~4 s (latence ci-dessus) : « Fiche absente — cette fiche n'existe plus dans l'Annuaire. Choisissez une autre personne. » + bouton | — (OK, hors latence) | — |
| **Bêta** — Cookies `pg_poste_personne` et `session` modifiés à la main | Formulaire 200, aucune erreur ni privilège | HTTP 200, formulaire normal, pas de session injectée | — (OK) | — |
| **Bêta** — Recherche emprunteur hors ligne | Message d'erreur réseau ou état hors ligne | Zone de résultats reste masquée, aucun message : l'utilisateur ne sait pas si la recherche a échoué ou si la personne n'existe pas | gênant — ✅ Corrigé (PR #532) | Afficher un message « Recherche impossible (réseau/serveur indisponible) » en cas d'échec de `fetch`. |
| **Bêta** — Réponse de recherche retardée de 4 s | Indicateur d'attente | Aucun indicateur pendant l'attente ; résultats seulement après la réponse | gênant — ✅ Corrigé (PR #532) | Afficher un état « Recherche… » dans la liste d'autocomplétion. |
| **Bêta** — Identifiants/codes inexistants : `/pret/999999`, `/pret/999999/fiche`, `/api/personnes/999999/prets-actifs`, `/api/scan?code=audit-inexistant` | Message clair, pas de 500 | Redirection accueil + « Prêt non trouvé » ; API `[]` ; scan JSON `found:false` avec message | — (OK) | — |
| **Bêta** — POST directs sans jeton CSRF (`/nouveau-pret`, `/retour/999999`, `/pret/999999/retour-objet/999999`, `/reservations/999999/supprimer`) et API image anonyme | Refus propre, aucune écriture | 403 « Formulaire expiré » ou 403 JSON `Jeton CSRF manquant ou invalide` | — (OK) | — |
| **Bêta** — Pages publiques `/recherche`, `/historique`, `/reservations`, `/retour`, `/etiquettes`, `/alertes` | 200 sans erreur, pas de débordement | 200, titres corrects, aucun débordement à 1280 px ; recherche `<script>alert(1)</script>` échappée dans le texte | — (OK) | — |
| **Bêta** — Mobile 390×844 `/nouveau-pret` | Formulaire comptoir utilisable sans débordement | `scrollWidth=390`, formulaire lisible | — (OK) | — |
| **Copie locale** — Double soumission du même prêt (deux POST identiques) | Une seule ligne créée | Deux prêts créés (302 puis 302) | gênant — ✅ Corrigé (PR #532) | Ajouter un jeton d'idempotence par formulaire, désactiver le bouton pendant l'envoi et refuser un doublon récent. |
| **Copie locale** — Date de retour précise dans le passé (`2020-01-01`) | Date refusée ou corrigée avec message | 302, prêt créé avec `date_retour_prevue=2020-01-01` (antérieure à `date_emprunt`) | gênant — ✅ Corrigé (PR #532) | Refuser toute `date_retour_prevue` antérieure à maintenant ou à la date d'emprunt. |
| **Copie locale** — Même objet lié prêté deux fois de suite | Second prêt refusé | 1er prêt créé (matériel `prete`) ; 2e POST refusé, aucune ligne ajoutée | — (OK) | — |
| **Copie locale** — Prêt rendu deux fois (double clic / deux onglets sur `/retour/<id>`) | Second retour refusé, date et signature inchangées | Deux réponses 302 « Retour confirmé avec succès ! » ; `date_retour` et `signature_retour` écrasées par le second envoi | gênant — ✅ Corrigé (PR #532) | Vérifier `retour_confirme=0` avant update et répondre « Ce prêt est déjà rendu » sans modifier la trace. |
| **Copie locale** — Retour sur un prêt inexistant (`POST /retour/999999`) | Message « prêt introuvable » | 302 avec flash « Retour confirmé avec succès ! » malgré 0 ligne mise à jour | gênant — ✅ Corrigé (PR #532) | Vérifier l'existence du prêt et renvoyer une erreur/flash « Prêt non trouvé » avant toute mise à jour. |
| **Copie locale** — Notes de 5000 caractères accentués | Valeur bornée ou enregistrée proprement | 302, 5006 caractères stockés | cosmétique | Borner la longueur des notes et afficher la limite. |
| **Copie locale** — Scan `/api/scan?code=é×300` | JSON propre, pas de 500 | HTTP 200 JSON avec `found:false` | — (OK) | — |

---

## FabBoard

| Scénario | Attendu | Obtenu | Gravité | Correction proposée |
|---|---|---|---|---|
| **Bêta** — Dashboard TV public `/` | Widgets affichés, aucune ressource cassée | Dashboard et widgets affichés, mais une requête échoue : image de préparateur en `http://host.docker.internal:5655/static/uploads/...` (`ERR_CONNECTION_REFUSED`), donc image cassée sur l'écran TV | gênant — ✅ Corrigé (PR #531) | Ne jamais stocker/renvoyer une URL `host.docker.internal` au navigateur : utiliser l'URL publique LAN ou proxyfier l'image. |
| **Bêta** — Écrans `/ecran/2`, `/ecran/999`, `/ecran/0`, `/ecran/abc`, `/ecran/-1` | Écran 2 vide expliqué ; IDs invalides → 404 propre | `/ecran/2` : « Aucune slide affectée à l'écran 2 » ; les quatre autres : 404 propre | — (OK ; la modale « Nouveautés » s'affiche aussi sur la 404) | — |
| **Bêta** — Mobile 390×844 dashboard | Pas de débordement cassant | `scrollWidth=390`, dashboard lisible | — (OK) | — |
| **Bêta** — API dashboard en panne au chargement | Message d'erreur clair et bouton Réessayer | Widgets en « Chargement… » et bouton « Réessayer » ; pas de message d'erreur explicite | cosmétique — ✅ Corrigé (PR #531) | Remplacer « Chargement… » par un message d'erreur après échec et conserver le bouton Réessayer. |
| **Bêta** — Cookie `session` modifié à la main | Dashboard public 200 | HTTP 200, dashboard affiché | — (OK) | — |
| **Bêta** — Coupure réseau 2 s après chargement | Données déjà affichées restent lisibles | Contenu précédent conservé, pas de crash | — (OK) | — |
| **Bêta** — Réponse lente de `/api/dashboard/data` (5 s) | Indicateur d'attente | État « Chargement… » affiché pendant l'attente, pas de crash | — (OK) | — |
| **Bêta** — Appels directs anonymes : POST/PUT/DELETE `/api/slides`, `/api/parametres`, GET `/api/slides`, `/api/widget-data/999999` | Refus 401/403/404 JSON, pas de 500 ni écriture | 403 JSON CSRF pour les écritures, 401 JSON pour GET `/api/slides`, 404 JSON `Source non trouvée` pour la source inexistante | — (OK) | — |
| **Copie locale** — Création de slide sans nom ni layout | 400 avec message | 400 `Nom et layout_id requis` | — (OK) | — |
| **Copie locale** — Slide avec accents, apostrophe et nom de ~330 caractères | Création propre ou borne claire | 201, nom conservé intégralement | cosmétique | Borner la longueur du nom de slide. |
| **Copie locale** — Double clic Enregistrer sur une slide identique | Une seule slide | Deux slides créées (201 puis 201) | gênant — ✅ Corrigé (PR #531) | Ajouter un jeton d'idempotence ou bloquer la seconde création identique pendant la sauvegarde. |
| **Copie locale** — Slide invalide : écran 3, `layout_id` 999999 | 400 JSON propre | 400 `Écran invalide (1 ou 2)` et 400 `layout_id invalide` | — (OK) | — |
| **Copie locale** — Slide avec nom composé uniquement d'espaces | 400 « nom requis » | 201, slide créée avec un nom vide en apparence | cosmétique — ✅ Corrigé (PR #531) | Faire `.strip()` sur le nom avant le contrôle `if not nom`. |
| **Copie locale** — POST `/api/slides` avec JSON malformé (`{bad`) en admin | 400 JSON propre | **500** JSON avec le message interne Flask `400 Bad Request: The browser...` | gênant — ✅ Corrigé (PR #531) | Intercepter `BadRequest`/JSON invalide et renvoyer un 400 JSON court et stable. |
| **Copie locale** — Slide inexistante GET/PUT/DELETE `/api/slides/999999` | 404 JSON propre | 404 JSON `Slide non trouvée` pour les trois | — (OK) | — |
| **Copie locale** — Paramètre `titre_accueil` de ~630 caractères | 200 propre ou borne | 200, valeur stockée intégralement | cosmétique | Borner les valeurs de paramètres texte. |
| **Copie locale** — Paramètre `slide_repli_1` avec valeur non numérique `abc` | 400 avec message | 400 `Slide de repli invalide` | — (OK) | — |
| **Copie locale** — `GET /api/parametres` sans session | 401 JSON | 401 `Authentification administrateur requise` | — (OK) | — |

---

## FabInventory

| Scénario | Attendu | Obtenu | Gravité | Correction proposée |
|---|---|---|---|---|
| **Bêta** — Ouvrir `/admin/login` | Redirection vers Keycloak, formulaire lisible | Redirection OIDC Keycloak 200, titre « Se connecter à FabLab Suite », formulaire visible | — (OK) | — |
| **Bêta** — Soumettre le formulaire Keycloak vide | Message de champ obligatoire | « Nom d'utilisateur ou mot de passe invalide. » (message générique Keycloak) | cosmétique | Message plus précis côté thème Keycloak si souhaité (« renseignez identifiant et mot de passe »). |
| **Bêta** — Mobile 390×844 page de connexion | Pas de débordement | `scrollWidth=390`, formulaire lisible | — (OK) | — |
| **Bêta** — URL inconnues `/route-inconnue-audit`, `/admin/route-inconnue`, `/api/route-inconnue` | 404 propre HTML/JSON | 404 HTML pour les deux pages, 404 JSON `Ressource introuvable` pour l'API | — (OK) | — |
| **Bêta** — Appels directs anonymes API : GET `/api/software`, POST `/api/software` (JSON vide/malformé), GET `/api/software/999999`, GET `/api/loans/999999` | Refus 401/403/404 JSON, jamais 500 ni écriture | GET `/api/software` 401 ; POST 403 CSRF ; `/api/software/999999` et `/api/loans/999999` 404 JSON | — (OK) | — |
| **Bêta** — Cookie `session` modifié à la main sur `/api/software` | 401 JSON propre | 401 `Authentification admin requise` | — (OK) | — |
| **Copie locale** — Ajout logiciel avec nom vide | Refus, aucun logiciel créé | 302 vers le catalogue, aucun logiciel ajouté (nom obligatoire) | — (OK) | — |
| **Copie locale** — Ajout logiciel « Suite éàç l'atelier » | Accents et apostrophe conservés | Ligne créée avec nom et description intacts | — (OK) | — |
| **Copie locale** — Double clic ajout du même logiciel | Une seule fiche, doublon refusé proprement | Une seule ligne créée (contrainte unique interceptée) | — (OK) | — |
| **Copie locale** — Logiciel au nom de 1000 caractères | Création bornée ou refus propre | 302, nom de 1000 caractères stocké | cosmétique | Borner la longueur du nom de logiciel. |
| **Copie locale** — Édition d'un logiciel inexistant `/admin/logiciels/999999/edit` | 404 ou message, pas de succès trompeur | 302 vers le catalogue sans 404 ; aucune ligne modifiée | cosmétique — ✅ Corrigé (PR #528) | Vérifier l'existence avant l'UPDATE et renvoyer un 404/flash « Logiciel introuvable ». |
| **Copie locale** — Suppression d'un logiciel inexistant `/admin/logiciels/999999/delete` | 404 ou message clair | 302 vers le catalogue, pas de message d'erreur | cosmétique — ✅ Corrigé (PR #528) | Vérifier l'existence et signaler « Logiciel introuvable ». |
| **Copie locale** — Ajout d'une version sur un logiciel inexistant `/admin/logiciels/999999/versions/add` | 404 ou message clair | **Erreur non gérée** `sqlite3.IntegrityError: FOREIGN KEY constraint failed` → 500 en production | gênant — ✅ Corrigé (PR #528) | Vérifier que le logiciel existe avant l'insertion et renvoyer 404/flash. |
| **Copie locale** — Master inexistant `/master/999999` | 404 ou page explicite | 302 vers la liste | cosmétique — déjà clair via flash « Master inventorie introuvable » (constat affiné) ; test ajouté (PR #528) | Renvoyer un 404 ou un flash « master introuvable ». |
| **Copie locale** — Recherche `/api/software?q=é'%25` très longue | 200 JSON propre | 200 JSON, liste vide | — (OK) | — |
| **Copie locale** — `GET /api/software/999999` | 404 JSON propre | 404 `Ressource introuvable` | — (OK) | — |

---

## Ce qui n'a pas pu être testé

- **Session admin réelle sur la bêta :** aucun identifiant Keycloak fourni, donc pas de test des écrans d'administration réels de la bêta (annuaire, formulaires d'écriture, réglages, slides, catalogue, imports, exports, PDF, étiquettes, sauvegardes admin). Ces parcours ont été rejoués sur une copie locale synthétique via client Flask, pas dans un navigateur réel.
- **Parcours OIDC complet :** connexion, callback, déconnexion SSO, session partagée entre apps et éventuel `next` après connexion non testés (formulaire Keycloak vide seulement).
- **Coupure conteneur / arrêt serveur :** non testés (seuls le mode hors ligne du navigateur, l'abandon de requêtes par interception et une réponse retardée artificielle l'ont été) ; aucun conteneur bêta n'a été arrêté.
- **Deux onglets réels :** le scénario « deux onglets sur le même objet » a été approché par deux requêtes concurrentes et deux POST successifs en local, pas par deux vrais onglets pilotés simultanément.
- **Double suppression protégée FabTrack :** non testée avec jeton d'accès (le DELETE local sans jeton renvoie 403, ce qui est le comportement de politique d'accès attendu).
- **Test de lenteur FabInventory :** non concluant (la redirection interne `/admin/login` → `/oidc/login` n'a pas été retardée par l'interception ; temps mesuré 0,2 s).
- **Matériel / réel :** pas de test d'impression d'étiquettes, de scanner douchette, de webcam, d'import CSV volumineux, de PDF, ni de navigateurs autres que Chromium headless ; mobile testé uniquement en 390×844.
- **FabHome bêta :** après suppression des sidecars, le thème a été vérifié en écriture et remis à clair ; les autres écritures admin bêta n'ont pas été rejouées sur la bêta (pas de session admin). Le problème de permissions des sidecars est corrigé par la PR #527 et la sauvegarde a été rejouée avec succès sur la bêta (aucun sidecar hôte, écriture thème 200).

---

## Les 10 corrections les plus utiles

1. **Corriger la sauvegarde bêta qui rend FabHome en lecture seule** (ouvrir SQLite en lecture seule côté hôte ou sauvegarder depuis le conteneur, et nettoyer les `-shm/-wal` créés par l'hôte) : sans cela, tout changement de thème ou d'annuaire FabHome échoue en 500 après chaque sauvegarde.
2. **Supprimer les ~4 s de latence de l'autocomplétion emprunteur PretGo** en indexant les locaux par identité normalisée et `fiche_id` (remplacer la boucle `_choix_depuis_fiches` en O(n²)).
3. **Ne plus exposer `host.docker.internal` dans les URLs envoyées au navigateur** : lien « Ajouter une fiche » de PretGo et image de préparateur du dashboard FabBoard doivent utiliser l'adresse LAN publique ou un proxy.
4. **Refuser un second retour et un retour sur prêt inexistant dans PretGo** : contrôler l'existence et `retour_confirme=0` avant de modifier la date/signature, puis répondre « déjà rendu » ou « introuvable ».
5. **Empêcher la double création de prêt dans PretGo** (jeton d'idempotence par soumission, bouton désactivé pendant l'envoi et rejet d'un doublon récent).
6. **Valider les dates côté serveur** : refuser une date de retour PretGo dans le passé, une `date_saisie` FabTrack invalide ou future, et une `date_echeance` de mission invalide.
7. **Bloquer les doublons de formulaires admin** : double clic sur une fiche Annuaire FabHome identique (2 fiches créées) et sur une slide FabBoard identique (2 slides créées) — jeton d'idempotence ou détection de doublon.
8. **Traiter les erreurs d'intégrité au lieu de renvoyer 500** : profil FabHome en doublon (409/400 clair), version FabInventory sur logiciel inexistant (404 avant insertion), et vérifier l'existence avant UPDATE/DELETE.
9. **Rendre les API tolérantes aux JSON malformés** : FabBoard `/api/slides` renvoie actuellement 500 sur `{bad` ; intercepter la requête invalide et répondre 400 JSON, et valider le nom de slide après `.strip()`.
10. **Ajouter les retours utilisateur manquants** : « Aucun résultat » dans la recherche référent FabTrack, message hors ligne dans l'autocomplétion PretGo, et message d'erreur explicite (pas seulement « Chargement… ») quand l'API du dashboard FabBoard échoue.
