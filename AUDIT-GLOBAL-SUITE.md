# Audit global de la FabLab Suite — état après les pièces 1 à 5

**Date :** 24 décembre 2026
**Périmètre :** FabHome, FabTrack, PretGo, FabBoard, FabInventory
**Dépôt :** `beta`, commit `48acde0` (jamais `main`)
**Mode :** audit en lecture seule. Aucun code applicatif modifié, aucun commit, aucune PR, aucun push, aucun déploiement. Seule écriture : ce fichier.

**Méthode.** Les constats viennent de la lecture directe du code (fichier + ligne) et de requêtes SQLite en lecture seule sur les bases de la bêta via SSH (`mode=ro` + `PRAGMA query_only=ON`). Les lignes `comptes bêta` sont des constats datés du 24/12/2026. Les suppositions ou points non vérifiés sont signalés dans la dernière section.

**Règle de référence :** l'Annuaire FabHome fait foi pour toutes les personnes. Les bases propres aux apps restent chez elles : matériel pour PretGo, matériaux/machines pour FabTrack.

> **Mise à jour 24/12/2026** : les deux constats bloquants sont corrigés sur `beta` — **FT-1 (PR #518)** et **PT-3 (PR #519)** — ainsi que les liens morts et écrans associés : **FT-10 (PR #522)**, **PT-1 et PT-10 (PR #521)**, page « Fiche absente » pour les liens vers une fiche supprimée FabHome (PR #523), **FB-3 (PR #524)** et **FI-3 (PR #525)**. Les comptes et mesures datés ci-dessous restent l'état constaté avant correction.

## Convention de gravité

| Gravité | Sens retenu dans ce rapport |
|---|---|
| **Bloquant** | Contourne directement la règle « l'Annuaire fait foi » ou casse un parcours pour une part significative des données. À traiter avant de poursuivre le chantier. |
| **Gênant** | Incohérence ou risque réel (doublon actif, nom figé, sauvegarde incomplète, droit sans effet), avec contournement possible. |
| **Cosmétique** | Libellé, documentation, lien secondaire ou dette sans impact fonctionnel immédiat. |

## État mesuré de la bêta (lecture seule)

| App | Données relevées le 24/12/2026 |
|---|---|
| **FabHome** | 3 029 fiches dans `annuaire_humains` (2 957 actives, 72 archivées) ; 6 règles seulement dans `annuaire_champs_lies`. |
| **FabTrack** | 6 préparateurs, 410 référents dont 287 reliés à une fiche (`referents.annuaire_id`) et 123 sans lien, 74 classes, 598 consommations (598 avec `preparateur_id` local, **0 avec `preparateur_fiche_id`**, 492 avec `referent_fiche_id`). 499 lignes `consommation_referents` dont 492 avec `fiche_id`. 233 mouvements de stock : 4 avec `utilisateur`, 1 valeur distincte non retrouvée dans l'Annuaire. `correspondance_annuaire.json` contient 416 entrées ; snapshot présent. Aucune fiche référencée dans les consommations n'est absente de l'Annuaire. |
| **PretGo** | 3 781 personnes (2 884 actives, 897 inactives), 2 771 reliées à l'Annuaire (0 fiche absente), **113 actives sans lien**, 3 noms locaux différents du nom Annuaire courant après normalisation (51 en comparaison brute, surtout casse/ordre). 509 prêts et 9 réservations, **0 avec `emprunteur_fiche_id`** (tous par `personne_id` local). 0 liste rouge, 4 catégories personnes, 0 champ personnalisé personne, 0 habitude de poste. `comptoir_personnes.json` absent ; `correspondance_annuaire.json` et `annuaire_snapshot.json` présents. |
| **FabBoard** | 1 source de données, aucune en erreur. Les widgets sont alimentés par les apps sources. |
| **FabInventory** | 0 jeton professeur (`prof_tokens`), 0 demande, 1 compte administrateur local actif. Les chemins historiques sont donc latents sur la bêta. |

---

## 1. FabHome (Annuaire)

Aucun lien mort détecté dans les gabarits FabHome. Les constats portent sur les droits partagés et les libellés de l'Annuaire.

| # | Constat | Gravité | Fichier et ligne | Correction proposée |
|---|---|---|---|---|
| FH-1 | Deux actions FabInventory sans route subsistent dans le catalogue et la politique d'accès : `fabinventory.request` et `fabinventory.admin.teacher_links`. Elles restent accordables aux profils ; `Coordinateur` reçoit encore `fabinventory.request` par défaut. Les tests constatent explicitement l'absence de route. | Gênant | `FabHome/annuaire_catalogue.py:146-147,158-159,209` ; `FabHome/fabsuite_core/access_policy.py:419,455` ; `FabInventory/FabInventory/tests/test_access_policy.py:77,81,83,134-135` | Retirer ces deux actions du catalogue et des profils par défaut, ou les marquer « historique » sans les proposer à la création, en conservant leur lecture pour les profils déjà enregistrés. |
| FH-2 | Libellés de catalogue devenus faux : `pretgo.people.manage` annonce « Ajouter, modifier, importer » alors que l'ajout/modification de personne a disparu (l'import reste hélas actif, voir PT-3) ; `fabtrack.ref.manage` annonce encore la gestion des référents et préparateurs, désormais en lecture seule. | Cosmétique | `FabHome/annuaire_catalogue.py:76-77,109-110` ; usage résiduel de `pretgo.people.manage` dans `PretGo/app.py:252-257` | Renommer ces libellés pour décrire ce que l'action protège encore (correspondance Annuaire, services/catégories) et scinder l'action si nécessaire. |
| FH-3 | `initialiser_champs()` ne crée que les clés absentes : un libellé ou une description corrigés dans `annuaire_champs.json` ne sont jamais appliqués aux bases déjà migrées (la bêta a déjà les 6 lignes). | Gênant | `FabHome/annuaire_champs.py:48-77` | À chaque initialisation, mettre à jour `libelle`, `description` et `ordre` des clés existantes sans écraser les choix utilisateur (`source_mode`, `source_valeurs`, `choix_multiple`, `texte_libre`, `modifiable`). |
| FH-4 | Le tableau de correspondance ne couvre que 6 champs ; le sélecteur « personne » de la liste rouge PretGo reste hors tableau. Aucune clé n'existe pour ce champ. | Gênant | `FabHome/fabsuite_core/annuaire_champs.json` (6 clés) ; `PretGo/templates/liste_rouge.html:194` ; comptes bêta : 6 lignes dans `annuaire_champs_lies` | Ajouter une clé dédiée (par exemple `pretgo.liste_rouge.personne`) dans le contrat et l'écran FabHome quand le sélecteur liste rouge sera basculé sur l'Annuaire ; ne pas inventer de clé pour les demandes professeurs historiques de FabInventory. |
| FH-5 | Le formulaire Annuaire parle encore de « parent » alors que le type officiel de l'Annuaire est « responsable ». | Cosmétique | `FabHome/templates/annuaire_form.html:54` ; types bêta : `responsable` | Remplacer « parent » par « responsable » dans l'aide. |
| FH-6 | Deux notions homonymes de « profil » coexistent sans distinction claire : profils d'affichage locaux de FabHome (« Nouveau profil », « Gérer les profils ») et profils de droits de l'Annuaire. | Cosmétique | `FabHome/templates/index.html:18-43` ; `FabHome/templates/annuaire_profils.html:4,20-24` | Renommer les profils d'affichage en « profils d'affichage » (ou « ambiances ») et réserver « profil » aux droits de l'Annuaire. |

**Bilan FabHome : 0 bloquant, 3 gênants, 3 cosmétiques.**

---

## 2. FabTrack

La lecture seule des référents et préparateurs est bien en place dans l'écran Réglages, mais plusieurs chemins d'écriture ou d'affichage contournent encore l'Annuaire.

| # | Constat | Gravité | Fichier et ligne | Correction proposée |
|---|---|---|---|---|
| FT-1 | ✅ **Corrigé (PR #518)** — ~~**L'import CSV de personnes est toujours actif** malgré l'écran qui annonce « aucune création, modification ni suppression » : gabarits et import acceptent `classes`, `referents` et `preparateurs`, avec insertion directe dans les tables locales.~~ Gabarits et imports personnes retirés ; les routes répondent 404 avec un message clair et le renvoi vers `/annuaire/ajouter` ; machines et matériaux inchangés. | **Bloquant** (corrigé) | `FabTrack/templates/export.html:123,128,133,153-155` ; `FabTrack/routes/api_consommations.py:2443-2452,2454-2464,2467-2508` ; message contraire : `FabTrack/templates/parametres.html:533,563` | Retirer `classes`, `referents` et `preparateurs` des gabarits, de l'interface d'import et de `api_import_csv` ; ne garder que machines et matériaux. |
| FT-2 | Les classes restent une liste locale modifiable (ajout, modification, suppression, suppression de masse) alors qu'elles concernent les personnes et que l'Annuaire porte déjà `classe`. 74 classes et 507 consommations liées par `classe_id` sur la bêta. | Gênant | `FabTrack/routes/api_reference.py:390-430,505` ; `FabTrack/templates/parametres.html:471-472,1793-1836` ; `FabTrack/models.py:857-862` | Geler la création/modification/suppression des classes et n'utiliser l'Annuaire que pour les nouvelles saisies ; conserver `classes` et `consommations.classe_id` pour l'historique. |
| FT-3 | Le générateur de démonstration crée encore des personnes et des classes fictives locales (`Préparateur A/B/C`, `Élève`, `Professeur`, 12 classes, 12 référents). 1 préparateur de démo subsiste sur la bêta. | Gênant | `FabTrack/models.py:2091-2116` | Limiter la démo aux machines, matériaux, stock et missions ; ne plus insérer de préparateurs, référents ni classes locales (ou passer par l'Annuaire). |
| FT-4 | Dans Réglages, les noms des référents et préparateurs sont injectés sans échappement HTML et affichent le nom local figé même quand une fiche Annuaire est reliée (287 référents reliés sur 410). | Gênant | `FabTrack/templates/parametres.html:1866,1885` ; comptes bêta : 287/410 référents reliés | Échapper les noms avec `esc()` et afficher le nom courant de la fiche Annuaire quand le lien existe, avec le nom local en secours seulement. |
| FT-5 | Le filtre « Préparateur » et les statistiques SQL s'appuient sur l'identifiant local `preparateur_id` et non sur la fiche Annuaire ; sur la bêta, 598/598 consommations ont un `preparateur_id` local et 0 ont `preparateur_fiche_id`. | Gênant | `FabTrack/templates/historique.html:281-285` ; `FabTrack/routes/api_consommations.py:1032,1064,1080` ; `FabTrack/models.py:873-914` | Basculer filtres et statistiques sur la fiche Annuaire (`preparateur_fiche_id`) et rétro-remplir cette colonne depuis la correspondance ; garder `preparateur_id` pour l'historique. |
| FT-6 | 123 référents locaux n'ont pas de `annuaire_id` (410 au total). De plus, la clé locale `referent:<id>` est acceptée sans vérifier la règle du champ, contrairement à `libre:`. | Gênant | `FabTrack/annuaire_personnes.py:611-634` ; `FabTrack/models.py:864-871` ; comptes bêta : 123 référents sans lien | Proposer le rapprochement ou l'archivage des 123 référents sans fiche et refuser `referent:<id>` pour une nouvelle saisie si la fiche n'est pas reliée à l'Annuaire ; garder la lecture de l'historique. |
| FT-7 | La sauvegarde `.fabtrack` ne copie que la base SQLite, et la restauration ne remplace que la base : `correspondance_annuaire.json` et `annuaire_snapshot.json` ne sont pas inclus. Une restauration sur une autre installation perd donc le rapprochement des préparateurs. | Gênant | `FabTrack/routes/api_admin.py:90-100,629-659` ; fichiers présents sur la bêta : 416 entrées de correspondance + snapshot | Inclure les deux fichiers JSON dans l'archive `.fabtrack` et les restaurer avec la base, comme le fait déjà PretGo ; ne jamais les versionner. |
| FT-8 | Repli local silencieux : si l'Annuaire est indisponible, les listes repassent sur les préparateurs/référents locaux ; le cookie de poste conserve l'ancien nom quand la fiche n'est plus résolue. | Gênant | `FabTrack/annuaire_personnes.py:294-331,379-414,682` ; `FabTrack/poste_personne.py:96,145` | En mode dégradé, autoriser la lecture mais bloquer ou signaler clairement toute nouvelle création avec un nom local ; rafraîchir le nom du cookie dès que la fiche est retrouvée. |
| FT-9 | L'auteur d'un mouvement de stock est stocké en texte libre (`stock_mouvements.utilisateur`). Sur la bêta, 4 mouvements renseignés sur 233, une seule valeur distincte, non retrouvée dans l'Annuaire. | Gênant | `FabTrack/models.py:1015-1023` ; `FabTrack/routes/api_stock.py:929-935,1020-1025` | Stocker l'identifiant de fiche (ou une clé stable) avec le nom figé en snapshot, ou résoudre l'auteur via l'Annuaire ; conserver la colonne pour l'historique. |
| FT-10 | ✅ **Corrigé (PR #522)** — ~~Le lien « Ouvrir Paramètres → Données de test » pointe vers `/parametres#donnees_test`, mais le gestionnaire de hash de l'écran ne traite que `#personnalisation` et `#fablab` : le lien ouvre Paramètres sans aller sur la section.~~ Le gestionnaire de hash traite maintenant `#donnees_test` : le lien de `/export` ouvre directement la section Données de test. | Cosmétique (corrigé) | `FabTrack/templates/export.html:179` ; `FabTrack/templates/parametres.html:1105-1113` | Ajouter le cas `#donnees_test` dans `onReferenceDataLoaded()` (fait). |

**Bilan FabTrack : 1 bloquant (FT-1 corrigé, PR #518), 8 gênants, 1 cosmétique.**

---

## 3. PretGo

Le parcours emprunteur est globalement relié à l'Annuaire, mais la liste rouge, l'import CSV, les catégories/champs de personne et la démo gardent des chemins locaux. 113 personnes actives restent hors Annuaire.

| # | Constat | Gravité | Fichier et ligne | Correction proposée |
|---|---|---|---|---|
| PT-1 | ✅ **Corrigé (PR #521)** — ~~Lien mort vers la page supprimée `/personnes/ajouter`, proposé quand la recherche de la liste rouge ne trouve personne.~~ Le lien pointe vers l'ajout d'une fiche dans l'Annuaire FabHome (`/annuaire/ajouter`, nouvel onglet), ou affiche « Aucune fiche existante. » si FabHome n'est pas configuré. | Gênant (corrigé) | `PretGo/templates/liste_rouge.html:200` | Supprimer ce lien ou le remplacer par le lien d'ajout dans l'Annuaire déjà utilisé sur la page Personnes (`annuaire_ajouter_url`) (fait). |
| PT-2 | La liste rouge recherche et sélectionne encore dans la table locale `personnes` (`/api/personnes`), et la route exige un `personnes.id` local. Une fiche de l'Annuaire absente de la table locale ne peut donc pas être signalée ; le champ reste hors du tableau `annuaire_champs_lies`. 0 entrée en liste rouge sur la bêta. | Gênant | `PretGo/templates/liste_rouge.html:57,194` ; `PretGo/routes/api.py:21-67` ; `PretGo/routes/liste_rouge.py:30-33,57` | Utiliser le sélecteur partagé de l'Annuaire (règle `pretgo.liste_rouge.personne` à créer) et enregistrer la fiche stable en plus de l'identifiant local de compatibilité ; garder `liste_rouge.personne_id` pour les entrées historiques. |
| PT-3 | ✅ **Corrigé (PR #519)** — ~~L'import CSV en mode « ajouter uniquement » crée encore des personnes locales (`INSERT INTO personnes`). La route `/personnes/importer` reste accessible en admin ; le mode est proposé comme mode par défaut dans le formulaire.~~ Mode « Ajouter » supprimé ; `/personnes/importer` rapproche le CSV avec l'Annuaire en lecture seule, sans création ni modification locale, et renvoie les absents vers `/annuaire/ajouter`. | **Bloquant** (corrigé) | `PretGo/routes/personnes.py:203-223,342` ; `PretGo/templates/importer.html:182-193` | Supprimer le mode « ajouter » et masquer/rediriger l'import de personnes ; toute création doit passer par l'Annuaire, l'import ne pouvant servir qu'à la correspondance ou à la consultation. |
| PT-4 | Le code Pronote / synchronisation, désactivé par défaut et masqué du menu, écrit encore dans la table locale `personnes` (ajouts, mises à jour, désactivations) s'il est réactivé. | Gênant (latent) | `PretGo/pronote_config.py:28-30` ; `PretGo/pronote_gate.py:3-6` ; `PretGo/templates/base.html:115,170` ; `PretGo/annuaire_sync.py:540,584,597,625,656` ; `PretGo/personnes_import.py:677-753` | Avant toute réactivation, réécrire la synchronisation pour qu'elle alimente ou rapproche l'Annuaire, et non la table locale ; garder le drapeau désactivé en attendant. |
| PT-5 | Les catégories de personnes et les champs personnalisés « personne » restent gérés localement ; l'écran « Champs & Fiches » annonce encore des champs dans les formulaires d'ajout/modification de personne qui n'existent plus. 4 catégories et 0 champ personne sur la bêta. | Gênant | `PretGo/routes/personnes.py:574-683` ; `PretGo/routes/admin.py:1667-1741` ; `PretGo/templates/champs_personnalises.html:17,260` | Masquer la section « Fiches Personnes » et la gestion des catégories de personnes, ou les rendre dérivées en lecture seule des types de l'Annuaire ; conserver les valeurs existantes pour l'historique. |
| PT-6 | La démonstration crée jusqu'à 24 personnes fictives locales, en plus des catégories et du matériel. | Gênant | `PretGo/routes/admin.py:1020,1072,1104,1120` | Retirer la création de personnes de la démo (ne garder que le matériel et les prêts fictifs si besoin), ou créer les fiches via l'Annuaire. |
| PT-7 | Les écrans affichent le nom local (`p.nom`, `p.prenom`) et `annuaire_nom` n'est rempli qu'à la première liaison, jamais rafraîchi : 3 noms locaux diffèrent réellement du nom Annuaire courant sur 2 771 liés. Les 509 prêts et 9 réservations n'ont pas de `emprunteur_fiche_id` et dépendent de `personne_id`. | Gênant | `PretGo/templates/personnes.html:108,115` ; `PretGo/annuaire_personnes.py:508-510,618-620` ; comptes bêta : 3/2 771 noms différents après normalisation, 0/509 prêt et 0/9 réservation avec `emprunteur_fiche_id` | Afficher le nom courant de la fiche Annuaire quand le lien existe (nom figé en secours pour les fiches archivées) et rafraîchir `annuaire_nom` ; conserver les snapshots des prêts pour l'historique. |
| PT-8 | 113 personnes actives sur 2 884 n'ont pas de lien Annuaire. Comme `choix_emprunteurs()` construit ses choix depuis les fiches Annuaire quand FabHome répond, et que la règle `pretgo.emprunteur` a `texte_libre=0` sur la bêta, ces personnes ne sont pas proposées pour un nouveau prêt. | Gênant | `PretGo/annuaire_personnes.py:304-319` ; `FabHome/fabsuite_core/annuaire_champs.json` (règle `pretgo.emprunteur`) ; comptes bêta : 113 actives sans lien | Lancer un rapprochement des 113 personnes actives sans fiche dans l'écran de correspondance, puis les relier ou les archiver ; garder la table locale pour l'historique. |
| PT-9 | Si l'administrateur active `texte_libre` sur la règle emprunteur, la saisie libre crée encore une personne locale (`_creer_personne`) au lieu de rester une simple mention de prêt. Le paramètre est à 0 sur la bêta, donc latent. | Gênant (latent) | `PretGo/annuaire_personnes.py:551-562` | Si le texte libre est autorisé, l'enregistrer uniquement dans le prêt (snapshot) sans créer de ligne dans `personnes`, ou renvoyer vers la création d'une fiche dans l'Annuaire. |
| PT-10 | ✅ **Corrigé (PR #521)** — ~~Restauration d'un brouillon de prêt : si la fiche n'est plus disponible, l'écran affiche « Fiche h-XXXX » (ou « Personne #id ») ; le cookie de poste garde l'ancien nom quand la fiche n'est plus résolue.~~ La reprise d'un brouillon relit la fiche par son identifiant stable (`/api/annuaire/emprunteurs?fiche_id=`) et affiche le nom courant ou « Fiche absente »/« Fiche indisponible » en vidant les identifiants périmés ; le cookie de poste n'affiche plus l'ancien nom, signale « Fiche absente » et les cookies périmés sont retirés. | Cosmétique (corrigé) | `PretGo/templates/nouveau_pret.html:906-907` ; `PretGo/poste_personne.py:96,127` | Résoudre la fiche via l'Annuaire ou le snapshot et afficher le nom courant, sinon un libellé explicite « Fiche indisponible » ; nettoyer le nom figé du cookie à la résolution (fait). |

**Bilan PretGo : 1 bloquant (PT-3 corrigé, PR #519), 8 gênants, 1 cosmétique.**

---

## 4. FabBoard

FabBoard ne gère pas de liste de personnes ; il consomme les noms fournis par FabTrack et PretGo. Les constats portent sur l'exposition publique des notifications, l'affichage de noms figés, les fichiers orphelins et la documentation.

| # | Constat | Gravité | Fichier et ligne | Correction proposée |
|---|---|---|---|---|
| FB-1 | La route `/api/fabsuite/notifications` est publique (le préfixe d'endpoint `fabsuite.` est exempté d'authentification) et renvoie le nom de la source et les 200 premiers caractères de `derniere_erreur`. Or l'API dashboard masque déjà les détails réseau pour la même raison. Sur la bêta, aucune source active n'est en erreur, donc l'exposition est latente. | Gênant | `FabBoard/admin_guard.py:51` ; `FabBoard/fabsuite_core/manifest.py:158-162` ; `FabBoard/routes/__init__.py:41-57` | Pour le public, ne renvoyer qu'un message générique et le lien `/parametres` ; déplacer le détail (`nom`, `derniere_erreur`) dans une route admin. |
| FB-2 | Les widgets affichent des noms de personnes en texte, sans identifiant de fiche : un renommage dans l'Annuaire n'est pas résolu côté FabBoard (activités, consommations, tournée PretGo). | Gênant | `FabBoard/templates/widgets/activites.html:111` ; `FabBoard/templates/widgets/fabtrack_conso.html:49` ; `FabBoard/templates/widgets/pretgo_tournee.html:263` | Faire exposer par les apps sources le nom courant de l'Annuaire (ou l'identifiant de fiche avec le nom), et laisser FabBoard afficher ce libellé sans le reconstruire. |
| FB-3 | ✅ **Corrigé (PR #524)** — ~~Fichiers orphelins : `templates/widgets/missions.html` appelle `/api/missions`, route inexistante ; `static/js/dashboard_legacy.js`, `test_api.py` et `create_demo_slide.py` ne sont plus référencés par l'application.~~ Les quatre fichiers orphelins ont été supprimés ; `/api/missions` répond une 404 JSON propre et la compatibilité des slides existantes (config legacy `missions`) est conservée. | Cosmétique (corrigé) | `FabBoard/templates/widgets/missions.html:80` ; `FabBoard/static/js/dashboard_legacy.js` ; `FabBoard/test_api.py` ; `FabBoard/create_demo_slide.py` | Supprimer ces fichiers orphelins ou les remplacer par le widget `fabtrack_missions.html` / les tests actuels (fait). |
| FB-4 | Le README documente `PUT /api/parametres` alors que la route réelle est `PUT /api/parametres/<cle>` (et `GET /api/parametres`). | Cosmétique | `FabBoard/README.md:509` ; `FabBoard/routes/api_dashboard.py:310,322` | Corriger le tableau des API pour indiquer `PUT /api/parametres/<cle>`. |

**Bilan FabBoard : 0 bloquant, 2 gênants, 2 cosmétiques.**

---

## 5. FabInventory

Aucun lien actif mort ni gabarit pointant encore vers `/admin/profs`, `/prof/*` ou `/api/prof/*` n'a été trouvé. Les constats restants concernent les demandes historiques et les comptes locaux.

| # | Constat | Gravité | Fichier et ligne | Correction proposée |
|---|---|---|---|---|
| FI-1 | Les demandes historiques restent jointes à `prof_tokens` et affichent `prof_nom`/`prof_email` figés, sans lien avec l'Annuaire. La bêta a 0 jeton et 0 demande : le cas est latent, mais toute sauvegarde restaurée ou demande ancienne reste concernée. | Gênant (latent) | `FabInventory/FabInventory/app.py:2043-2047,2422-2424,2515-2519,2874-2878` ; `FabInventory/FabInventory/templates/admin/demandes.html:67-68` ; `templates/admin/dashboard.html:175` ; `templates/admin/export_pdf.html:61` | Conserver `prof_tokens`, `demandes.prof_token_id` et `demande_plugins` pour l'historique ; présenter ces lignes comme des demandes historiques et, si une fiche Annuaire existe par l'email, afficher aussi le nom courant sans réécrire le nom figé. |
| FI-2 | FabInventory conserve sa propre création de comptes administrateurs locaux (`/admin/comptes/add`, mot de passe local) en plus de l'identité de la suite (Keycloak/Annuaire). 1 compte local actif sur la bêta. | Gênant | `FabInventory/FabInventory/app.py:3377-3497` ; `FabInventory/FabInventory/templates/admin/accounts.html:12-22` | Garder la table `admin_users` et un seul compte de secours local si le mode autonome est voulu, ou rattacher les comptes à l'identité de la suite ; ne pas supprimer la table sans migration d'authentification. |
| FI-3 | ✅ **Corrigé (PR #525)** — ~~La documentation interne `MEMORY.md` mentionne encore le portail professeur par jeton (`/prof/token-inconnu`) et des exceptions d'écriture, alors que le README indique que ces routes n'existent plus.~~ `MEMORY.md` indique que toutes les pages et écritures exigent une session admin (sauf `/admin/login`, OIDC et statiques), que le portail professeur par jeton n'existe plus et que `/api/compare` exige une session (401 anonyme) ; des tests vérifient les routes retirées et l'absence de route morte dans les gabarits. | Cosmétique (corrigé) | `FabInventory/FabInventory/MEMORY.md:45,102,394` ; référence exacte de suppression : `FabInventory/FabInventory/README.md:58-59` | Mettre à jour `MEMORY.md` pour refléter la suppression du portail et des rôles techniciens ; garder les tests qui vérifient que `/admin/profs` répond 404 (`tests/test_admin_roles.py:463-468`) (fait). |

**Bilan FabInventory : 0 bloquant, 2 gênants, 1 cosmétique.**

---

## Dépendances historiques à ne pas supprimer

Ces éléments ne sont pas des défauts en soi : ils sont encore utilisés par des données ou du code historiques. Ne pas les supprimer avant migration et vérification des sauvegardes.

| App | Élément à préserver | Pourquoi / preuve |
|---|---|---|
| **FabInventory** | Tables `prof_tokens`, `demandes`, `demande_plugins` ; colonne `demandes.prof_token_id INTEGER NOT NULL` et clé étrangère `ON DELETE CASCADE`. | Les jointures des écrans et exports historiques en dépendent (`app.py:2043-2047,2422-2424,2515-2519,2874-2878`). Supprimer `prof_tokens` ou une ligne de jeton supprimerait les demandes liées en cascade (`app.py:946,954`). Sur la bêta : 0 jeton, 0 demande, mais une restauration ou un ancien site peut en contenir. Le portail `/prof/*` et `/admin/profs` ne doivent pas être recréés pour autant. |
| **FabInventory** | Table `admin_users` et le compte local de secours. | L'authentification locale et le mode secours s'appuient dessus (`app.py:3377-3497`, `templates/admin/accounts.html`) ; 1 compte actif sur la bêta. |
| **PretGo** | Table `personnes` (et colonnes `personne_id` de `prets`, `reservations`, `liste_rouge`), colonnes `annuaire_id`, `annuaire_nom` ; snapshots `classe_snapshot`, `emprunteur_nom`, noms figés des prêts. | 3 781 personnes locales, dont 2 771 reliées ; 509 prêts et 9 réservations ont tous un `personne_id` et aucun `emprunteur_fiche_id` sur la bêta ; `liste_rouge.py:30-33,57` joint sur `personnes.id`. La table reste l'historique local même quand les nouveaux sélecteurs passeront par l'Annuaire. |
| **PretGo** | `correspondance_annuaire.json` et `annuaire_snapshot.json` (dossier de données, non versionnés). | Présents sur la bêta ; la sauvegarde/restauration PretGo les traite explicitement (`PretGo/routes/admin.py:1424-1430,1473-1480`, `PretGo/correspondance_annuaire.py:1773`). Les supprimer perdrait le rapprochement et le repli hors ligne. |
| **PretGo** | `comptoir_personnes.json` : fichier absent sur la bêta, module `comptoir_personnes.py` neutralisé (no-op). | Le module documente que le fichier reste en place, intact (`PretGo/comptoir_personnes.py:6,14`) et les tests vérifient le no-op (`PretGo/tests/test_pret_comptoir.py:307-321`). Ne pas recréer ce fichier ; ne supprimer le module et ses tests qu'après validation explicite qu'aucune ancienne installation n'en dépend. |
| **PretGo** | Tables `poste_personnes_recentes` (clé `fiche_id`), `categories_personnes`, `champs_personnalises` et `valeurs_champs_personnalises`, `personnes_import_log`, `personnes_import_drafts`. | Données historiques et écrans de correspondance/import ; 4 catégories et 0 champ personne sur la bêta. Les garder en lecture même après retrait des écrans d'écriture. |
| **FabTrack** | Tables `preparateurs`, `referents` (avec `annuaire_id`), `classes`, `consommations` (`preparateur_id`, `referent_id`, `classe_id`, `preparateur_fiche_id`, `referent_fiche_id`, colonnes `nom_*`), `consommation_referents`, `poste_personnes_recentes`, `stock_mouvements.utilisateur`. | 6 préparateurs, 410 référents, 74 classes, 598 consommations, 499 lignes de référents de consommation. Les filtres, l'historique et les exports s'appuient encore sur les identifiants locaux (`routes/api_consommations.py:1032,1064,1080`). Ne supprimer aucune table ni colonne avant migration complète des liens. |
| **FabTrack** | `correspondance_annuaire.json` et `annuaire_snapshot.json` (dossier de données). | 416 entrées de correspondance sur la bêta ; nécessaires au rapprochement des préparateurs et au repli. Ils ne sont pas versionnés et, aujourd'hui, pas inclus dans la sauvegarde `.fabtrack` (FT-7) : à préserver et à intégrer à la sauvegarde. |
| **FabTrack** | Colonnes et tables de stock historiques (`stock_mouvements`, `stock_articles`, etc.). | `stock_mouvements.utilisateur` est un historique en texte libre (233 mouvements sur la bêta) ; ne pas vider la colonne lors de l'ajout d'un identifiant de fiche. |
| **FabBoard** | Codes de widgets et migrations associées, paramètres `tenor_gif_url`, widgets Pronote masqués, manifest PWA, contrat `/api/fabsuite/notifications`. | Les slides enregistrées et le contrat de suite (`FabBoard/tests/test_contract_fabsuite.py:122-131`) s'appuient sur ces codes et endpoints ; modifier le contenu des notifications sans casser la forme `{"notifications": [...]}`. |
| **FabHome** | `annuaire_humains` (archivage, jamais suppression), `annuaire_champs_lies`, profils et autorisations (`annuaire_profils_autorisations`, `annuaire_profils_droits`), les cinq copies de `fabsuite_core/access_policy.py`. | 3 029 humains dont 72 archivés ; les profils enregistrés peuvent contenir les actions historiques FH-1. Toute modification de politique doit être reportée sur les copies de `fabsuite_core` pour respecter le test de contrat des cinq apps. |

---

## Points non vérifiés et limites

- **Pas de test navigateur ni de clic** sur les pages de la bêta : les liens morts et orphelins ont été cherchés dans le code et les gabarits ; aucun crawl HTTP exhaustif n'a été fait. Les 404 résiduels ne sont donc pas garantis à zéro en dehors des routes vérifiées.
- **Aucun test automatisé lancé** ; aucune sauvegarde restaurée réellement ; le comportement de FT-7 est établi par lecture du code de sauvegarde/restauration.
- **Mode dégradé non simulé** : je n'ai pas arrêté FabHome pour observer le repli local de FabTrack (FT-8) ni celui de PretGo (`choix_emprunteurs()` → `_choix_locaux`, `annuaire_personnes.py:304-319`) ; ces constats sont issus du code.
- **Fichiers de correspondance FabTrack** : illisibles directement depuis l'hôte SSH pour cause de permissions, mais lus en lecture seule dans le conteneur (`416` entrées + snapshot présent) sans affichage de données nominatives. Les fichiers PretGo ont été inspectés de la même façon (clés présentes, pas de contenu nominatif reporté).
- **Données bêta ponctuelles** : les comptes du 24/12/2026 peuvent évoluer ; l'absence de `prof_tokens`/demandes dans FabInventory et de liste rouge dans PretGo rend certains constats latents. Le cas « 0 source en erreur » de FabBoard rend FB-1 latent.
- **Non vérifié en détail** : le contenu exact des sauvegardes FabInventory/FabHome, les gabarits non cités, et l'ensemble des routes publiques des cinq apps au-delà des routes citées. Les éléments non confirmés par lecture directe n'ont pas été ajoutés aux tableaux.

---

## Les 10 corrections les plus utiles en premier

1. **FabTrack — couper l'import CSV de personnes** (FT-1) : retirer `classes`, `referents` et `preparateurs` des gabarits, de l'interface et de `api_import_csv`. C'est le contournement le plus direct de la règle « l'Annuaire fait foi ».
2. **PretGo — couper l'import CSV en mode « ajouter »** (PT-3) et masquer l'import de personnes : plus aucune création de personne locale par fichier.
3. **FabTrack — geler les classes en lecture/historique** (FT-2) : arrêter le CRUD local des classes et utiliser la classe de l'Annuaire pour les nouvelles saisies, tout en gardant les 74 classes et `classe_id` pour l'historique.
4. **PretGo — basculer la liste rouge sur l'Annuaire** (PT-1, PT-2, FH-4) : supprimer le lien mort `/personnes/ajouter`, remplacer `/api/personnes` par le sélecteur partagé et ajouter la clé de correspondance `pretgo.liste_rouge.personne`.
5. **FabTrack — sécuriser et actualiser l'affichage des référents/préparateurs dans Réglages** (FT-4) : échapper les noms et afficher le nom courant de la fiche Annuaire lorsqu'elle est liée (287 référents reliés sur 410).
6. **FabTrack — intégrer les fichiers de correspondance à la sauvegarde** (FT-7) : inclure `correspondance_annuaire.json` et `annuaire_snapshot.json` dans l'archive et la restauration `.fabtrack` pour ne pas perdre le rapprochement des préparateurs.
7. **PretGo — traiter les 113 personnes actives sans fiche et les 3 noms locaux divergents** (PT-8, PT-7) : rapprocher ou archiver les personnes non liées, afficher le nom Annuaire courant quand le lien existe.
8. **FabTrack — traiter les 123 référents sans `annuaire_id` et fermer le contournement `referent:<id>`** (FT-6) : nettoyage des données et refus des clés locales hors règle pour les nouvelles saisies.
9. **FabHome — nettoyer les droits fantômes et les libellés du catalogue** (FH-1, FH-2) : retirer ou marquer « historique » `fabinventory.request` et `fabinventory.admin.teacher_links`, retirer `fabinventory.request` du profil `Coordinateur` par défaut, corriger les libellés `pretgo.people.manage` et `fabtrack.ref.manage` — puis reporter sur les cinq copies de `fabsuite_core`.
10. **FabBoard — rendre les notifications publiques génériques** (FB-1) : ne plus exposer `derniere_erreur` ni le nom des sources sur `/api/fabsuite/notifications`, et réserver le détail à une route administrateur.

*Corrections suivantes conseillées après ces dix points : PT-5/PT-6 (champs personnes et démo PretGo), FT-3 (démo FabTrack), FI-1/FI-2 (demandes et comptes historiques FabInventory), puis FH-3 (migration des libellés de champs liés) et les points cosmétiques FH-5, FH-6, FT-10, FB-3, FB-4 et FI-3.*

---

## Bilan chiffré

| App | Bloquant | Gênant | Cosmétique | Total |
|---|---:|---:|---:|---:|
| FabHome | 0 | 3 | 3 | 6 |
| FabTrack | 1 | 8 | 1 | 10 |
| PretGo | 1 | 8 | 1 | 10 |
| FabBoard | 0 | 2 | 2 | 4 |
| FabInventory | 0 | 2 | 1 | 3 |
| **Total** | **2** | **23** | **8** | **33** |
