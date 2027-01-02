# Inventaire des contrôles de la FabLab Suite

État au 2 janvier 2027 (branche `main`, base `b1f1e7ca`). Ce document recense
les contrôles qui existent déjà, puis les trous restants et les endroits où la
structure gêne. Les contrôles marqués **« lot 1 »** ont été ajoutés par la
branche `fix/controles-preflight-et-maj`.

Légende des échecs : **refus** = l'action s'arrête et rien n'est modifié ;
**avert.** = l'action continue ou l'élément est signalé sans blocage ;
**info** = affichage ou journal seulement.

## 1. Installation stable et bêta

| Où (fichier / fonction) | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite-ubuntu.sh` `run_prepare_host` | Paquets, utilisateur, Docker, dossiers de base | Installation / préparation serveur | refus | `tests/test_suite_backup.py`, smoke serveur |
| `fabsuite-ubuntu.sh` `run_suite_preflight` | `docker compose config`, présence des services et ports des cinq apps, conflits de ports | Avant installation et avant mise à jour | refus | `tests/test_bascule.py`, `tests/test_simple_setup.py` |
| `fabsuite-ubuntu.sh` `normalize_env_file` / `run_repair_env` | Clés d'environnement, valeurs valides, chemins, variables OIDC et exposition | Installation, réparation, mise à jour | refus ou correction | `tests/test_health_center.py`, `tests/test_simple_setup.py` |
| `fabsuite-ubuntu.sh` `run_check_data_safety` | Propriétaire et droits des dossiers de données, bases lisibles | Avant écrasement ou réparation | refus | `tests/test_suite_backup.py` (`CleanupSafeHardeningTest`) |
| `fabsuite-ubuntu.sh` `run_https_local`, `run_install_tls_timer`, `run_https_local_status` | Certificat local, clé, timer TLS, port HTTPS | Activation / renouvellement HTTPS local | refus ou avert. | `tests/test_secret_key.py`, `tests/test_simple_setup.py` |
| `fabsuite_beta.sh` `cmd_preflight`, `verifier_ports_beta`, `moteur_docker_repond`, `verifier_moteur_docker`, `nettoyer_homonymes_autres_moteurs` | Ports bêta (stable + 100), moteur Docker visé, homonymes sur un autre moteur | Avant installation ou bascule bêta | refus | `tests/test_beta_channel.py` |
| `fabsuite_beta.sh` `cmd_install`, `cmd_prepare`, `delta_main_est_fusions`, `refuser_si_beta_decalee` | Écart de branches `beta`/`main`, arbres identiques, fusion déjà présente | Préparation et installation bêta | refus | `tests/test_beta_channel.py` |
| `fabsuite_beta.sh` `verifier_copie_dossier`, `verifier_base_copie` | Copie des données bêta et ouverture SQLite après copie | Installation bêta | refus | `tests/test_beta_channel.py` |
| `fabsuite_health.py` `build_health_report` (`_check_rights`, `_check_resources`, `_check_sources`, `_check_fiche`) | Droits logs PretGo, icônes, sources de données, fiche d'installation | Écran santé du lanceur | avert. / info | `tests/test_health_center.py` |

## 2. Mise à jour (git, images, versions)

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite-ubuntu.sh` `run_update_prebackup` | Snapshot valide et vérifié avant `git` | Avant chaque mise à jour | refus (sauf dérogation explicite) | `tests/test_suite_backup.py` (`UpdateSnapshotTest`) |
| `fabsuite-ubuntu.sh` `run_update` / `bootstrap_repo` | Branche, dépôt git, commit disponible, sauvegarde préalable | Mise à jour stable | refus | `tests/test_suite_backup.py` |
| `fabsuite_ssh_gui.py` `_ecart_avec_origine`, `marqueurs_version` | Écart entre le commit installé et la branche distante, dates et commits affichés | Écran « Installer / mettre à jour » | info / déclenche l'update | `tests/test_simple_setup.py` |
| `fabsuite_bascule.py` `verifier_apps` | Cinq applications joignent leur manifeste et leur santé après démarrage | Fin de bascule | refus + rollback | `tests/test_bascule.py` (`VerifierAppsTest`, `BasculerTest`) |
| `fabsuite_demarrage.py` `verifier_canal`, `analyser_canal`, `rapport_complet` | Conteneurs, moteur Docker, port, version servie = version du dépôt, santé HTTP | Écran santé et contrôle de démarrage | refus / attention | `tests/test_health_center.py` |
| `fabsuite_ssh_gui.py` `_simple_verifier_maj` (**lot 1**) | Après installation ou mise à jour : cinq apps répondent, version = dépôt, bases SQLite intactes et non vides (0 ligne refusée sur une installation existante) | Fin du worker « Installer / mettre à jour » | **refus** affiché sur l'écran de résultat avec le détail | `tests/test_simple_setup.py` (`VerificationApresMajTest`, `test_echec_verification_apres_maj_affiche_le_detail`) |
| `fabsuite_ssh_gui.py` `_ensure_remote_demarrage_module`, `_ensure_remote_empreintes_module` | Mise à jour ou envoi du module de démarrage et du module d'empreintes | Avant le contrôle post-mise à jour | erreur lisible | `tests/test_simple_setup.py` |
| `scripts/empreintes_bases.py` `relever --sortie -` (**lot 1**) | Sortie JSON directe pour le lanceur, sans fichier temporaire distant | Contrôle post-mise à jour | refus du contrôle si illisible | `tests/test_empreintes_bases.py` |

## 3. Préflight et exécution de la bascule

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite_bascule.py` `preflight` | Source ≠ cible, dossiers et `docker-compose.yml`, fichiers d'env présents | Avant aperçu et avant bascule | refus | `tests/test_bascule.py` (`PreflightTest`) |
| `fabsuite_bascule.py` `preflight` | Intégrité, schéma, structure compatible, compatibilité cible, mode d'écriture des bases | Avant bascule | refus | `tests/test_bascule.py` (`PreflightChangementsTest`, `CompatibiliteStructureTest`) |
| `fabsuite_bascule.py` `comparer_bases_donnees`, `phrases_ecart_donnees`, `TABLE_LIBELLES` | Écarts de données source/cible par table (clé primaire, index unique ou toutes colonnes), nombre de lignes et libellé simple avec endroit dans l'app ; état `fusion_proposee`, sans refus | Préflight bascule | info (fusion proposée) | `tests/test_bascule.py` (`PreflightDonneesTest`) |
| `fabsuite_bascule.py` `controler_secrets_env` (**lot 1**) | Secret vide (`FLASK_SECRET_KEY`, `FABSUITE_SESSION_SECRET`, `ADMIN_PASSWORD`, `KEYCLOAK_*`, `*_SECRET*`) ou valeur par défaut (`1234`, `admin`, `keycloak`, `change-me`…), sans afficher la valeur | Préflight bascule | **avert.** | `tests/test_bascule.py` (`ControlesPreflightTest`) |
| `fabsuite_bascule.py` `analyser_conteneurs_bascule` (**lot 1**) | Présence et état des cinq conteneurs de chaque canal, port attendu libre ou tenu par le bon conteneur, conflit de ports entre canaux | Préflight bascule | **refus** si conflit ou mauvais occupant ; **avert.** si conteneur absent/arrêté ou Docker muet | `tests/test_bascule.py` (`ControlesPreflightTest`) |
| `fabsuite_bascule.py` `controler_droits_donnees` (**lot 1**) | Propriétaire `dhcpcd:lxd`, dossiers `755`, fichiers `600` ou `640` (groupe opérateur) sur les dossiers de données des deux canaux; lecture seule, limite 2000 éléments | Préflight bascule | **avert.** | `tests/test_bascule.py` (`ControlesPreflightTest`) |
| `fabsuite_bascule.py` `espace_disque_bascule` (**lot 1**) | Besoin chiffré (données à copier + marge 100 Mo) et espace libre, message affiché dans l'aperçu | Préflight bascule | **refus** si insuffisant, avec chiffres ; **avert.** si libre illisible | `tests/test_bascule.py` (`ControlesPreflightTest`), `tests/test_simple_setup.py`, `tests/js/simple_setup_check.js` |
| `fabsuite_bascule.py` `analyser_versions_images` (**lot 1**) | Version servie par chaque image en marche comparée à `APP_VERSION` du dépôt | Préflight bascule | **refus** si écart ; **avert.** si version non lue | `tests/test_bascule.py` (`ControlesPreflightTest`) |
| `fabsuite_bascule.py` `_executer_bascule`, `fusionner_base`, `fusionner_donnees`, `_dossier_travail_bascule`, `partager_bases_lecture` | Base attendue absente refusée au préflight et au relevé, empreintes source obligatoires (échec clair, pas d'avertissement silencieux), relevé dans le dossier de travail visible du démon Docker, sauvegarde des deux versions, arrêt, copie, fusion optionnelle après copie et avant démarrage, démarrage, partage en lecture des bases des deux canaux (groupe opérateur, mode `640`, propriétaire app inchangé pour l'écriture des conteneurs), vérifications, rollback qui remet les deux canaux dans leur état d'avant, marqueur et fiche ; tous les dossiers temporaires restent dans le dossier de travail (`racine_etat`), jamais dans `/tmp`, et sont libérés | Exécution bascule | refus + rollback | `tests/test_bascule.py` (`BasculerTest`, `FusionDonneesTest`, `BasculeInterrompueTest`, `CopieTest`), `tests/test_empreintes_bases.py` |
| `fabsuite_bascule.py` `comparer_empreintes_bascule` (**lot 1**) | Empreintes source avant / cible après via `scripts/empreintes_bases.py` : intégrité, table/colonne disparue, lignes en moins, contenu modifié à lignes égales, base vide ou rétrécie de plus de 90 %; ajouts et migrations tolérés; `suite_apps.url` FabHome exempté (réécriture attendue) ; en mode fusion, le contrôle des compteurs compare chaque table à l'union attendue et refuse toute perte | Vérification de fin de bascule | **refus + rollback** | `tests/test_bascule.py` (`EmpreintesVerificationTest`, `FusionDonneesTest`) |
| `fabsuite_bascule.py` `reparer` | État résiduel, verrou, restauration de la cible et remise des deux canaux dans leur état d'avant la bascule | Au lancement d'une bascule après interruption | reprise sûre | `tests/test_bascule.py` (`BasculeInterrompueTest`) |
| `fabsuite_ssh_gui.py` `_simple_switch_worker`, `_simple_switch_verifier` | Canal actif lu par marqueur/fiche (jamais par conteneurs), cible installée, aperçu sans écriture, réparation préalable | Aperçu et exécution depuis le lanceur | refus | `tests/test_simple_setup.py` |
| `fabsuite_ssh_gui.py` `_simple_switch_preview_data`, `web/js/app.js` `simpleSwitchApercuTexte`, `choixFusionDialog` | Restitution versions, bases, écarts de données détaillés (chiffres et endroits), choix explicite « Garder les données de la source » ou « Fusionner les deux données » avec confirmation, espace disque chiffré, sauvegarde | Aperçu et confirmation bascule | info + confirmation explicite | `tests/test_simple_setup.py`, `tests/js/simple_setup_check.js` |

## 4. Sauvegarde et snapshot

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `suite_backup.py` `verifier_destination_inscriptible`, `verifier_espace_disque`, verrous | Destination inscriptible, espace suffisant, verrou par action | Avant snapshot | refus | `tests/test_suite_backup.py` |
| `suite_backup.py` `copier_sqlite`, `_copier_sqlite_avec_secours`, `_verifier_membre_sqlite`, `_verifier_archive`, `_integrite_sqlite` | Copie cohérente SQLite (WAL compris), repli conteneur root si 0600/uid app, SHA-256, intégrité de chaque base | Création et vérification de snapshot | refus | `tests/test_suite_backup.py` (`PermissionLectureTest`, `SnapshotTest`, `VerifyTest`) |
| `suite_backup.py` `verifier_snapshot` | Manifeste, archives, SHA-256, bases SQLite, volumes | Vérification planifiée et avant restauration | refus / snapshot invalide | `tests/test_suite_backup.py` (`VerifyTest`) |
| `suite_backup.py` `rotation_snapshots`, `inventaire_snapshots_invalides`, `deplacer_snapshots_invalides` | Rétention par nombre/jours, dernier snapshot valide conservé, mise en quarantaine | Après snapshot et entretien | info / avert. | `tests/test_suite_backup.py` (`RotationTest`) |
| `suite_backup.py` `marqueur_sauvegarde_perimee`, `rapport_sauvegardes`, `drill_snapshot` | Fraîcheur, échec de sauvegarde, simulation de restauration | Timers et écran santé | avert. / refus | `tests/test_suite_backup.py`, `tests/test_health_center.py` |
| `fabsuite-ubuntu.sh` `run_suite_backup`, `run_install_backup_timer`, `run_backup_timer_status`, `run_suite_entretien` | Planification, marqueurs, ping Healthchecks optionnel | Timer et commandes d'exploitation | refus / avert. | `tests/test_suite_backup.py` |

## 5. Restauration

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `suite_backup.py` `restaurer_snapshot`, `_erreurs_snapshot` | Snapshot valide, manifeste, sélection de volumes, chemins sûrs, destination vide/non symlink, verrou | Commande de restauration | refus | `tests/test_suite_backup.py` (`RestoreTest`) |
| `suite_backup.py` `_verifier_sqlite_restauree`, `_extraire_archive`, `_verifier_membres` | Membres d'archive sans traversée, base restaurée ouverte et intègre, sidecars SQLite | Pendant la restauration | refus + nettoyage | `tests/test_suite_backup.py` (`HelperRestoreIntegrationTest`) |
| `fabsuite-ubuntu.sh` `run_suite_restore`, `run_suite_verify`, `run_suite_quarantine` | Orchestration CLI, vérification complète, quarantaine confirmée | Exploitation | refus | `tests/test_suite_backup.py` |

## 6. Copie hors-site

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite_offsite.py` `est_nom_snapshot`, `nom_fichier_sur`, `verifier_destination`, `dossier_copies` | Noms sûrs, destination accessible et inscriptible, espace requis | Copie hors-site | refus | `tests/test_offsite_pull.py` |
| `fabsuite_offsite.py` `choisir_snapshot`, `lire_marqueur` | Choix du dernier snapshot valide, marqueur de synchronisation | Copie hors-site | refus / avert. | `tests/test_offsite_pull.py` |
| `fabsuite_offsite.py` `verifier_copie`, `_sha256_fichier` | SHA-256 de chaque fichier copié comparé au snapshot | Après copie | refus | `tests/test_offsite_pull.py` |
| `fabsuite_offsite.py` `appliquer_retention`, `fraicheur`, `noter_echec` | Rétention des copies, âge de la dernière copie, marqueur d'échec | Entretien et écran santé | avert. / info | `tests/test_offsite_pull.py`, `tests/test_health_center.py` |
| `fabsuite-ubuntu.sh` `run_suite_copy_offsite` | Enchaînement copie + vérification | Timer / commande | refus | `tests/test_offsite_pull.py` |
| `fabsuite_ssh_gui.py` copie hors-site de secours avant update | Échec de la copie hors-site non bloquant pour l'update | Mise à jour | avert. | `tests/test_suite_backup.py` (`UpdateSnapshotTest`) |

## 7. Lanceur GUI

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite_ssh_gui.py` `analyser_raccourci_lanceur` | Raccourci Bureau, cible, arguments et présence de l'interface locale | Démarrage du lanceur / diagnostic | avert. | `tests/test_launcher_gui_version.py` |
| `run_fabsuite_ssh.ps1` `$requiredFiles`, `$optionalFiles`, `$cacheSchemaVersion` | Intégrité des fichiers locaux et version du cache de modules | Lancement du lanceur | message de mise à jour | `tests/test_launcher_cache_modules.py` |
| `fabsuite_ssh_gui.py` `beta_status`, `_simple_channel_label`, `_simple_switch_verifier` | Version installée, canal actif via marqueur/fiche, dossiers des deux canaux | Écran simple et bascule | refus / avert. | `tests/test_launcher_canal.py`, `tests/test_simple_setup.py`, `tests/test_beta_channel.py` |
| `fabsuite_ssh_gui.py` `_simple_verifier_maj` (**lot 1**) | Version affichée des cinq apps et état des bases après mise à jour | Fin d'installation/mise à jour | refus affiché avec détail | `tests/test_simple_setup.py` |
| `fabsuite_ssh_gui.py` `_health_*` | Santé, conteneurs, timers, notifications, sauvegardes, hors-site, OIDC, droits, ressources | Écran santé | avert. / info | `tests/test_health_center.py`, `tests/test_simple_setup.py` |
| `web/js/app.js` bascule et mode simple | Affichage des versions, bases, données, espace disque, messages | Interface web locale | info | `tests/test_simple_setup.py`, `tests/test_launcher_canal.py` |

## 8. Santé des services et outils

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `fabsuite_health.py` `_check_containers`, `_check_backup`, `_check_offsite`, `_check_timer`, `_check_notify`, `_check_oidc`, `_check_trusted_proxies` | Conteneurs des apps et outils, sauvegarde, hors-site, timers, notifications, SSO, proxies de confiance | Écran santé / audit | avert. ou refus selon check | `tests/test_health_center.py` |
| `fabsuite_health.py` `_check_demarrage` + `fabsuite_demarrage.py` | Rapport de démarrage complet (ports, moteur, versions) | Écran santé | avert. / bloqué | `tests/test_health_center.py` |
| `fabsuite_outils.py` + `outils/glitchtip`, `dozzle`, `beszel`, `diun`, `healthchecks` | Configuration et disponibilité des outils (collecteur GlitchTip, Dozzle, Beszel, Diun, Healthchecks) | Installation/outils et écran santé | avert. / refus d'installation de l'outil | `tests/test_outils.py`, `tests/test_glitchtip.py`, `tests/test_backup_outils.py` |
| `fabsuite_ssh_gui.py` `_health_pretgo_logs`, `_health_icons`, `_health_timer`, `_health_notify` | Logs PretGo, icônes, timers et notifications | Écran santé | info / avert. | `tests/test_health_center.py` |

## 9. Cohérence versions, tags et release-notes

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `release_notes_gen.py` | Génération de `static/release-notes.json`, remplacement d'une version existante, dry-run | Publication d'une version | refus | `tests/test_release_notes.py` |
| `release_publish.py` `--check` / `--tag` / corps de release | Version du code = tête des notes = tag (`<app>-vX.Y.Z`), corps GitHub Release | Publication et CI | refus | `tests/test_release_publish.py` |
| `tests/test_release_versions.py` (et workflow CI) | Version des cinq apps, notes de version et tags cohérents | CI | refus | `tests/test_release_versions.py` |
| `fabsuite_bascule.py` `analyser_versions_images` (**lot 1**) | Version servie par les images en marche = version du dépôt | Préflight bascule | refus si écart | `tests/test_bascule.py` |
| `fabsuite_demarrage.py` `verifier_canal` | Version servie par les apps = version du dépôt | Contrôle de démarrage | bloqué / attention | `tests/test_health_center.py` |

## 10. Sécurité

| Où | Ce qui est vérifié | Quand | Échec | Tests |
|---|---|---|---|---|
| `suite_backup.py` `copier_sqlite`, `_copier_sqlite_avec_secours` | Base 0600/uid app lue par conteneur root sans modifier propriétaire ni créer de sidecar | Snapshot et restauration | refus propre | `tests/test_suite_backup.py` |
| `fabsuite_core/auth.py` `DEFAULT_ADMIN_PASSWORD`, `COMMON_WEAK_PASSWORDS` | Mot de passe par défaut et mots de passe faibles refusés/forcés au changement | Connexion / création de compte | refus | `tests/test_security_common.py`, `tests/test_hardening.py` |
| `fabsuite-ubuntu.sh` / `fabsuite_deploiement.py` `KEYCLOAK_ADMIN_MOT_DE_PASSE`, `KEYCLOAK_DB_MOT_DE_PASSE` | Valeurs par défaut des secrets Keycloak à l'installation | Déploiement | refus / avert. | `tests/test_generation_deploiement.py` |
| `fabsuite_ssh_gui.py` / `tests/test_secret_key.py` `ensure_secret_key` | `FLASK_SECRET_KEY` vide remplacée par une clé hexadécimale, une seule affectation | Installation/initialisation locale | refus / correction | `tests/test_secret_key.py` |
| `fabsuite-ubuntu.sh` `run_audit`, `profil_securite_docker` | Mots de passe par défaut, permissions des fichiers d'env, Docker socket, ports exposés | Audit et préflight | avert. / refus | `tests/test_audit_docker_socket.py`, `tests/test_hardening.py` |
| `fabsuite_health.py` `_check_adresses`, `_check_trusted_proxies`, `_check_oidc` | Adresses d'écoute, proxies de confiance, configuration OIDC complète | Écran santé | avert. | `tests/test_health_center.py` |
| `fabsuite_bascule.py` `controler_secrets_env` (**lot 1**) | Secrets vides ou restés à une valeur par défaut dans les `.env` des deux canaux, sans afficher les valeurs | Préflight bascule | **avert.** | `tests/test_bascule.py` |

## Trous restants

| Priorité | Trou | Comment le combler |
|---|---|---|
| **Bloquant** | Les ports, noms de conteneurs et chemins de données sont encore recopiés dans plusieurs scripts (`fabsuite-ubuntu.sh`, `fabsuite_beta.sh`, `fabsuite_demarrage.py`, `scripts/empreintes_bases.py`, `fabsuite_health.py`) au lieu de venir tous de `fabsuite_modes.py`. | Faire lire les constantes par les scripts shell via un petit `python3 -c` sur `fabsuite_modes.py` (ou générer un fichier `.env` de constantes), puis supprimer les listes locales. |
| **Bloquant** | Le préflight de bascule ne vérifie pas que les images Docker existent pour la version du dépôt cible (tag/image absente ou plus ancienne) quand les conteneurs ne tournent pas encore ou après un `git pull` avant reconstruction. | Ajouter un contrôle des images (`docker image inspect` ou manifeste local) dans le préflight cible, avec avertissement si Docker ne répond pas. |
| **Important** | Les droits attendus `dhcpcd:lxd` sont désormais testés mais aucune règle ne les rétablit automatiquement; le lanceur et les scripts de sauvegarde ont chacun leur logique. | Centraliser la règle dans `fabsuite_modes.py`, l'utiliser dans `controler_droits_donnees`, `fabsuite-ubuntu.sh` et le lanceur, puis proposer une réparation explicite. |
| **Important** | Le contrôle des secrets ne couvre que les variables connues et les valeurs par défaut évidentes; il ne détecte pas un secret trop court ou réutilisé entre deux clés. | Ajouter longueur minimale, comparaison entre clés et liste de motifs, toujours sans afficher la valeur. |
| **Important** | Le préflight des versions d'images ne lit que les conteneurs en marche; un canal arrêté n'est pas contrôlé, et un conteneur tournant sur une image locale non reconstruite n'est pas distingué du code du dépôt si l'API ne répond pas. | Coupler le contrôle avec les images Docker (`Config.Image`/labels de build) et avertir clairement quand la version ne peut pas être lue. |
| **Important** | La vérification post-mise à jour lance `empreintes_bases.py` sur toutes les bases avec le même `--env-file`; une base absente (app pas encore initialisée) est signalée comme vide si `exiger_donnees` est vrai. | Vérifier la liste des bases attendues par app et distinguer « base absente » de « base vide » avec un message dédié. |
| **Important** | Le lanceur ne contrôle pas le raccourci Bureau lui-même après une mise à jour de l'interface locale (version du lanceur, cible du raccourci) hors diagnostic manuel. | Intégrer `analyser_raccourci_lanceur` au contrôle de fin de mise à jour du lanceur et afficher le résultat sur l'écran de résultat. |
| **Important** | Les contrôles de santé des outils (GlitchTip, Dozzle, Beszel, Diun, Healthchecks) restent surtout des contrôles de configuration et de présence; pas de sonde HTTP ou de version d'image par outil. | Ajouter un contrôle par outil (conteneur, port, endpoint de santé, version d'image) dans `fabsuite_health.py` et `fabsuite_outils.py`. |
| **Utile** | La cohérence tags/notes/versions n'est vérifiée qu'en CI (`test_release_versions.py`), pas dans le préflight serveur. | Exposer un mode `--check` local appelable par le lanceur avant publication. |
| **Utile** | Pas de contrôle de l'espace disque pour les sauvegardes/outils hors bascule (seulement `verifier_espace_disque` au moment d'un snapshot). | Ajouter un seuil et un message chiffré dans l'écran santé. |
| **Utile** | Les sauvegardes automatiques de la bascule ne sont pas vérifiées par empreinte après création avant de continuer; seul le code de sortie du helper est contrôlé. | Après `backup`, lancer `suite_backup.py` vérifier sur le snapshot créé et refuser la bascule s'il est invalide. |
| **Utile** | Le contrôle de contenu des bases compare des digests par colonne mais exempte toute la table `suite_apps` FabHome à cause de la réécriture d'URL; une altération d'une autre colonne de cette table passerait. | Réécrire les URL dans une copie de référence ou recalculer l'empreinte attendue après remplacement des ports. |
| **Utile** | Les tests d'échec avant correctif ne sont pas automatisés dans la CI; la preuve se fait à la main via un worktree `origin/main`. | Ajouter une étape CI ou un script court qui rejoue les nouveaux tests contre le commit de base. |

## Endroits où la structure gêne

- **Canaux** : `NOM_CHANNEL` est défini en fin de `fabsuite_bascule.py`, le canal actif est relu par `fabsuite_modes.normaliser_version`, `fabsuite_ssh_gui._simple_target_channel`, `fabsuite_demarrage._canal_beta_actif` et plusieurs fonctions shell. Il faut une seule fonction de lecture du canal actif (marqueur, puis fiche, jamais les conteneurs) et des libellés uniques.
- **Ports** : `PORTS_PAR_APP` et `ports_apps()` sont la bonne source, mais `fabsuite-ubuntu.sh`, `fabsuite_beta.sh` et `fabsuite_modes.beta_ports_depuis_stable` gardent des calculs ou listes séparés. Les scripts doivent appeler `ports_apps(env, version=canal)`.
- **Conteneurs** : le suffixe `-beta` est dans `modes.CONTAINER_BETA_SUFFIX`, mais les scripts shell construisent encore les noms avec `${app}${suffixe}` ou des listes locales; `fabsuite_demarrage.py` et `scripts/empreintes_bases.py` ont leurs propres `APPS`/`APPS_IMAGES`. À dériver de `modes.APP_IDS`.
- **Bases et chemins** : `modes.APP_DONNEES` est recopié dans `scripts/empreintes_bases.py` (`SOURCES`) et partiellement dans `suite_backup.py` et les scripts shell. Le module d'empreintes devrait importer `fabsuite_modes.py` (ou être généré depuis celui-ci) pour éviter qu'un nouveau chemin soit oublié d'un côté.
- **Droits de données** : la règle `dhcpcd:lxd` / `755` / `600` est maintenant une constante de `fabsuite_bascule.py`, mais elle doit vivre dans `fabsuite_modes.py` pour être partagée par le lanceur, les scripts d'installation et de sauvegarde.
- **Versions d'images** : le nom d'image est construit à plusieurs endroits (`docker-compose.yml`, `fabsuite_demarrage.py`, outils). Une convention unique (`fablabsuite-<app>:<version>` ou labels Docker) et une fonction de lecture doivent remplacer les chaînes recopiées.
- **Secrets** : les listes de clés sensibles existent dans `fabsuite-ubuntu.env.example`, `fabsuite_modes.py`, `fabsuite_health.py` et maintenant `fabsuite_bascule.py`. Il faut une table unique des clés sensibles et de leurs valeurs par défaut, partagée par le préflight, la santé et la génération d'environnement.
