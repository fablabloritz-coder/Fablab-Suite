# Règles de tri, de rapprochement et de classification de l'Annuaire

**Document unique et vivant** · dernière mise à jour : 2026-12-23 · canal `beta`.

Ce document rassemble les règles décidées par Steven pour trier, rapprocher et
classer les personnes et les comptes entre l'Annuaire FabHome, PretGo,
FabTrack et Keycloak. Il sert de référence pour le code, les écrans et les
arbitrages humains. En cas de doute entre une règle ancienne et une règle
datée plus récente ici, **la règle la plus récente de ce document prime**.

- **Aucune donnée personnelle réelle** : tous les exemples sont anonymisés ou
  fictifs. Les seuls libellés de comptes cités sont les libellés techniques
  transmis par Steven pour les comptes de test/service.
- **Chaque règle porte une date, une raison, des exemples et un comportement
  attendu.** Une règle sans date fait échouer le contrôle automatisé
  `tests/test_annuaire_regles_doc.py`.
- Documents liés : `docs/ANNUAIRE_SYNC_PRETGO.md` (synchro Pronote et écrans
  de correspondance), `docs/KEYCLOAK.md` (connexion, comptes, rôles),
  `docs/IDENTITY.md` (identité et secours local), `FabHome/README.md`
  (Annuaire, import CSV, profils), `docs/SESSION_LOG.md` (historique des
  chantiers).

## Vocabulaire des comportements

| Comportement | Signification dans les écrans et les données |
|---|---|
| **relié** | Lien enregistré entre une personne locale et une fiche de l'Annuaire. |
| **à confirmer** | Un seul candidat plausible ; une proposition est faite, jamais validée en silence. |
| **ambigu** | Plusieurs candidats ou divergence (identifiant, date, homonymie) : décision humaine obligatoire. |
| **sans fiche** | Aucun candidat retenu ; la personne reste autorisée avec l'étiquette « à rattacher » si elle est active. |
| **refusé** | Candidat ou rattachement interdit par une règle (archive incompatible, doublon actif, fiche archivée pour un compte). |
| **classé à part** | Compte de test/service ou copie technique : hors personnes, hors compteurs et hors propositions. |
| **copie secondaire** | Compte suffixé ou technique qui ne doit pas devenir une nouvelle personne. |

---

## 1. Normalisation et identité

### R1 — Seules les lettres comptent pour rapprocher un nom ou un prénom

- **Date** : 2026-12-23
- **Règle** : Pour comparer un nom ou un prénom, l'outil supprime les accents et la casse, ignore l'ordre des mots, les chiffres et tous les caractères non alphabétiques (`*`, `_`, `@`, `#`, tirets, ponctuation) ; seules les lettres sont conservées.
- **Raison** : Les comptes réels mélangent accents, majuscules, préfixes et suffixes ; sans cette normalisation, des personnes identiques restaient sans fiche ou devenaient des homonymes.
- **Exemples** : `Élodie MARTIN-2` et `MARTIN Élodie` donnent la même signature de lettres ; `@MARTIN#`, `MARTIN_10` et `MARTIN*` se rapprochent de `MARTIN` ; `S00x` ne contient que des lettres `sx` et reste traité comme copie technique (R8).
- **Comportement** : Rapprochement sur lettres normalisées uniquement. L'affichage garde le nom d'origine de chaque source.
- **État** : Appliqué dans PretGo et FabTrack (PR #490, commit `7cc75e6`). La recherche de fiches Annuaire utilise la même normalisation.

### R2 — L'ordre des clés de rapprochement est fixe et le nom seul n'est jamais une clé

- **Date** : 2026-12-22
- **Règle** : Un lien entre une application et l'Annuaire se cherche d'abord par identifiant stable (`id` Annuaire, puis `pronote_id` quand les deux côtés l'ont), puis par nom et prénom normalisés avec la date de naissance quand elle existe ; le nom seul ne crée jamais un lien.
- **Raison** : Un nom peut être incomplet, changer ou être partagé par plusieurs personnes ; l'identifiant stable et la date évitent les faux rattachements.
- **Exemples** : Même `pronote_id` → candidat unique à confirmer ; même nom normalisé et même date de naissance → proposition ; même nom sans date avec deux fiches → ambigu ; nom seul → sans fiche ou ambigu, jamais relié seul.
- **Comportement** : `relié` pour un lien déjà confirmé ; `à confirmer` pour un candidat unique ; `ambigu` en cas de pluralité ou de divergence d'identifiant/date ; `sans fiche` en l'absence de candidat.
- **État** : Appliqué dans l'import FabHome (`id` puis `pronote_id`), dans PretGo (`pronote_id` puis nom normalisé + date) et dans FabTrack (nom normalisé + rôle compatible). Les divergences entre sources sont gardées pour arbitrage humain.

## 2. Fiches, archives et comptes spéciaux

### R3 — Une fiche de l'Annuaire n'est jamais supprimée

- **Date** : 2026-12-22
- **Règle** : Une fiche Annuaire n'est jamais supprimée : un départ passe en `statut = archive`. Une fiche archivée n'est plus utilisable pour une nouvelle opération, mais un prêt en cours reste rendable et l'historique reste lisible.
- **Raison** : L'historique des prêts, des missions et des droits doit rester consultable et rattachable à une identité stable.
- **Exemples** : Un élève qui quitte l'établissement voit sa fiche passer en `archive` ; ses anciens prêts restent visibles ; l'archivage ne réutilise pas son identifiant `h-XXXX`.
- **Comportement** : `archive` conservée et consultable ; nouvelle opération refusée ; prêt en cours toujours retournable ; historique lisible.
- **État** : Appliqué dans FabHome (archivage groupé et unitaire, aucune suppression de fiche).

### R4 — Les inactifs ne sont jamais supprimés : on les masque et on les sort des compteurs

- **Date** : 2026-12-23
- **Règle** : Dans les applications locales (PretGo en particulier), un départ ou une suppression d'usage met la personne `actif = 0` sans effacer la ligne ; elle est masquée des listes et sortie des compteurs actifs, tout en gardant l'historique des prêts.
- **Raison** : Les prêts rendus et l'historique doivent survivre au départ de la personne ; les compteurs doivent refléter seulement les personnes réellement suivies.
- **Exemples** : Une personne avec 12 prêts rendus et aucun prêt en cours passe `actif = 0` ; elle disparaît de la liste et des compteurs actifs, mais ses 12 prêts restent dans l'historique. Une personne avec un prêt non rendu ne peut pas être retirée avant le retour.
- **Comportement** : Ligne conservée, masquée des listes, exclue des compteurs actifs ; historique des prêts conservé ; retrait refusé tant qu'un prêt est en cours.
- **État** : Appliqué au parcours courant de PretGo : l'action de suppression fait `UPDATE personnes SET actif = 0`, les listes et compteurs filtrent `actif = 1`, et la route refuse si un prêt est en cours. La remise à zéro complète des réglages (`admin.py`) reste une opération de maintenance volontaire, distincte de la suppression d'une personne.

### R5 — Les fiches archivées restent candidates, avec badge « archivée », mais une fiche active passe toujours avant

- **Date** : 2026-12-23
- **Règle** : Les fiches `archive` de l'Annuaire entrent dans les snapshots et les index de candidats sans être désarchivées ; elles portent le badge « archivée ». Si une fiche active et une archive ont la même identité normalisée, l'archive doublon est écartée des candidats et des décisions manuelles : la fiche active est prioritaire.
- **Raison** : Des personnes réelles n'existaient plus que sous forme de fiche archivée (enseignants partis) ; les laisser hors candidats créait des « sans fiche » à tort, tandis qu'un doublon archive ne doit pas masquer la fiche active.
- **Exemples** : `_MARTIN` Laurent (archive, enseignant) est proposé avec le badge « archivée » pour un compte enseignant sans équivalent actif. Si `_MARTIN` et `MARTIN` existent tous deux, seule la fiche active `MARTIN` est candidate ; une décision manuelle vers `_MARTIN` est refusée explicitement. Deux archives de même nom restent ambiguës.
- **Comportement** : Archive retenue comme candidate marquée « archivée » ; doublon archive d'une active → `refusé` ; deux archives même nom → `ambigu`.
- **État** : Appliqué dans PretGo et FabTrack (index de candidats, snapshots, badges, API de décision manuelle, PR #490).

### R6 — Aucune liaison automatique en cas de doute ; une archive de catégorie ou de rôle incompatible est refusée

- **Date** : 2026-12-23
- **Règle** : Plusieurs candidats, un identifiant ou une date divergents, ou une incompatibilité de catégorie/rôle ne produisent jamais de lien automatique : le cas reste ambigu ou à vérifier, et une archive de catégorie/rôle incompatible est refusée.
- **Raison** : Un faux rattachement peut attribuer des droits ou des prêts à la mauvaise personne ; le doute doit être tranché par un humain.
- **Exemples** : Un élève homonyme d'un ancien enseignant archivé → archive refusée, aucune proposition ; deux fiches actives du même nom sans date de naissance → ambigu ; rôle FabTrack « Préparateur » face à une fiche « Enseignant » → à vérifier, pas de rattachement automatique.
- **Comportement** : Candidat unique sans doute → `à confirmer` (PretGo) ou proposition soumise à validation de la table (FabTrack) ; doute → `ambigu` / à vérifier ; archive incompatible → `refusé`.
- **État** : Appliqué dans PretGo et FabTrack (PR #490 ; filtrage des archives incompatibles côté PretGo, non-rattachement automatique côté FabTrack).

### R7 — Les comptes de test/service sont classés à part, ce ne sont pas des personnes

- **Date** : 2026-12-23
- **Règle** : Les comptes de test ou de service sont classés à part et ne sont ni comptés comme des personnes ni proposés au rapprochement ou à la création d'une fiche.
- **Raison** : Ces libellés ne désignent pas des humains ; les compter ou les rapprocher fausse les compteurs et crée des fiches inutiles.
- **Exemples** : Libellés techniques transmis par Steven : `REZ Taym`, `EXAMEN .`, `EXAMEN -`, `UFA Loritz`, `ESSAI Loulou`.
- **Comportement** : `classé à part` (hors personnes, hors compteurs, hors candidats) ; jamais `relié`, jamais créé dans l'Annuaire.
- **État** : Règle décidée le 2026-12-23. La classification automatique n'est pas encore codée ; les comptes de service font partie des 29 archives hors classe 1 à trancher (voir « Cas en attente de décision »).

### R8 — Les comptes techniques ou suffixés sont des copies secondaires, pas des personnes à créer

- **Date** : 2026-12-23
- **Règle** : Un compte dont le nom ou le prénom porte un suffixe ou un préfixe technique (`_`, `*`, `#`, `S00x`, `NOM_10`) est une copie secondaire : il ne doit pas créer une nouvelle personne dans l'Annuaire.
- **Raison** : Ces variantes sont des copies techniques ou anciennes d'un même compte ; les créer comme personnes gonfle l'Annuaire et crée des doublons.
- **Exemples** : `_MARTIN`, `MARTIN*`, `MARTIN#`, `S00x`, `MARTIN_10` sont des copies secondaires ; seule la personne de référence `MARTIN` peut être candidate.
- **Comportement** : `copie secondaire` (jamais une création, jamais une personne comptée) ; les caractères sont ignorés pour le rapprochement par R1.
- **État** : Mise en œuvre partielle : l'import FabHome ignore par défaut les noms/prénoms contenant `_`, `#`, `*` (réglage 1.55.0) et la correspondance normalise ces caractères ; la classification explicite « copie secondaire » et le sort des 29 archives hors classe 1 restent à appliquer.

## 3. Connexion, comptes et droits

### R9 — Keycloak gère les comptes et mots de passe, l'Annuaire garde les profils de droits

- **Date** : 2026-12-20
- **Règle** : Keycloak sert uniquement à l'identité (comptes et mots de passe) ; il ne porte aucun rôle ni droit. Les profils et autorisations restent dans l'Annuaire FabHome, rattachés à la fiche par `keycloak_sub`.
- **Raison** : Une seule source pour les droits évite deux référentiels qui divergent ; le compte local admin reste un secours si Keycloak ne répond pas.
- **Exemples** : Un compte Keycloak créé sans fiche rattachée n'a ni profil ni droit ; un profil « Comptoir prêts » donne ses droits à la personne dont la fiche est liée par `keycloak_sub`, pas à partir d'un rôle Keycloak.
- **Comportement** : Identité par Keycloak ; droits par le profil de la fiche active ; compte non rattaché → aucun droit ; secours local admin conservé.
- **État** : Appliqué (profils Annuaire, lecture par les apps, connexion OIDC, secours local).

### R10 — Une fiche archivée ne capte jamais de compte Keycloak ; seul `statut = actif` connecte ; le compte admin partagé reste hors Annuaire

- **Date** : 2026-12-20 (précisé le 2026-12-22)
- **Règle** : Une fiche archivée ne peut porter ni recevoir aucun compte Keycloak ; FabHome ne connecte un compte qu'à une fiche `statut = actif`. Le compte admin partagé de la Suite reste hors Annuaire et est reconnu administrateur sans fiche.
- **Raison** : Un compte de connexion ne doit pas être capté par une ancienne fiche ou par un doublon ; l'admin partagé doit rester un secours toujours disponible sans fiche.
- **Exemples** : Archiver une fiche détache son `keycloak_sub` ; une fiche `archive` refuse un nouveau rattachement ; un ancien compte resté sur une archive est détaché par migration ; le compte admin partagé n'apparaît pas dans les comptes « à rattacher » et n'a pas de fiche.
- **Comportement** : Archive → rattachement `refusé` et compte détaché ; SSO → uniquement fiche active liée par `keycloak_sub` ; admin partagé → accès admin sans fiche et hors Annuaire.
- **État** : Appliqué dans FabHome (archivage, migration, écrans de rattachement, bandeau admin) et documenté dans `docs/KEYCLOAK.md` et `FabHome/README.md`.

### R11 — Une personne absente de l'Annuaire est autorisée avec l'étiquette « à rattacher », jamais créée automatiquement ; l'Annuaire gagne en cas de divergence

- **Date** : 2026-12-22
- **Règle** : Une personne absente de l'Annuaire n'est jamais créée automatiquement par un rapprochement : elle reste autorisée avec l'étiquette « à rattacher ». En cas de divergence entre l'Annuaire et une copie locale, l'Annuaire gagne et l'ancienne valeur est conservée dans l'historique.
- **Raison** : L'Annuaire est le référentiel humain unique ; créer automatiquement depuis une app ferait doublonner les fiches, et écraser l'ancienne valeur ferait perdre la trace des changements.
- **Exemples** : Un compte PretGo sans candidat Annuaire s'affiche « sans fiche » avec « à rattacher » ; une classe locale différente de l'Annuaire est alignée sur l'Annuaire, l'ancienne classe restant dans l'instantané/historique.
- **Comportement** : Absent → `sans fiche` + « à rattacher », aucune création ; divergence → valeur Annuaire retenue, ancienne valeur archivée dans l'historique.
- **État** : Étiquette « à rattacher » appliquée dans la correspondance PretGo (948 sans fiche au 2026-12-23, dont 60 actifs ; le filtre « Comptes actifs seulement » et la pastille unique sont précisés en R15 et R16) ; aucune création automatique dans le code. La conservation de l'ancienne valeur repose sur les instantanés et l'historique prévus par la synchro.

## 4. Import et données

### R12 — L'e-mail reste facultatif à l'import

- **Date** : 2026-12-22
- **Règle** : Un courriel vide ou partagé par plusieurs fiches est accepté à l'import ; il produit un avertissement non bloquant. Aucun rapprochement n'est fait par courriel.
- **Raison** : Beaucoup de personnes n'ont pas d'adresse ou partagent une adresse de service ; bloquer l'import ferait perdre des arrivées valides, et le courriel n'est pas un identifiant fiable.
- **Exemples** : Deux lignes avec un courriel vide passent l'essai à blanc et la validation avec avertissement ; deux fiches partageant `service@example.invalid` sont acceptées avec le même avertissement ; deux personnes avec le même courriel ne sont jamais fusionnées pour autant.
- **Comportement** : Import accepté avec avertissement ; jamais de lien ni de fusion par courriel.
- **État** : Appliqué dans FabHome (`analyze_import` / `apply_import`, avertissements non bloquants, aucun rapprochement par courriel).

### R13 — L'import CSV ne modifie jamais les champs protégés et conserve les clés déjà connues

- **Date** : 2026-12-22
- **Règle** : Un import CSV associe une ligne par `id` quand il est rempli, sinon par `pronote_id` quand une fiche le porte ; il ne modifie jamais `acces`, `profil_code` ni le compte Keycloak d'une fiche existante, et conserve les clés et dates déjà connues si le CSV ne les fournit pas.
- **Raison** : Les droits et le compte de connexion sont gérés dans l'Annuaire, pas dans un fichier importé ; un CSV partiel ne doit pas effacer une information déjà saisie.
- **Exemples** : Un CSV sans colonne `courriel` ne supprime pas le courriel existant ; un CSV qui ne fournit pas `pronote_id` ne l'efface pas ; une fiche sans `pronote_id` n'est jamais proposée en archive par l'import.
- **Comportement** : Mise à jour limitée aux champs fournis ; champs protégés intacts ; conflits proposés à l'arbitrage humain.
- **État** : Appliqué dans FabHome (import 1.55.x, gabarit et essai à blanc).

## 5. Affichage et filtres

### R15 — Le filtre « Comptes actifs seulement » de PretGo recalcule les compteurs et se mémorise en session, sans écrire

- **Date** : 2026-12-23
- **Règle** : Dans `/correspondance-annuaire` de PretGo, une bascule « Comptes actifs seulement (N) » limite les listes de candidats et le tableau des personnes aux comptes `actif = 1`, recalcule tous les compteurs affichés et laisse toujours la possibilité de tout afficher. Le choix est mémorisé dans la session ; filtrer n'écrit ni en base ni dans le stockage local.
- **Raison** : Sur la bêta, 888 des 948 « sans fiche » sont d'anciens comptes inactifs ; Steven veut voir l'état réel des actifs sans perdre l'accès à la vue complète.
- **Exemples** : Sur les données bêta du 2026-12-23, le filtre fait passer les « sans fiche » de 948 à 60 actifs et les compteurs du haut de 3 781 personnes à 2 884 actives ; « Voir tous les comptes » (ou décocher) ramène la vue complète. Un rechargement de la page conserve le choix de session.
- **Comportement** : Filtre serveur dans `_payload(actifs_seulement)` ; session `corr_actifs_seulement` via `POST /api/correspondance-annuaire/filtre` et `?actifs=1|0` sur la page ; `GET /etat?actifs=1|0` pour la lecture ; les comptes inactifs sont exclus quand le filtre est actif ; la confirmation en lot des liens sûrs ne porte que sur les comptes visibles sous le filtre ; les actions existantes (confirmer les liens sûrs, lien manuel, laisser tel quel) restent inchangées et n'écrivent rien pendant le filtrage.
- **État** : Appliqué dans PretGo (routes et gabarit `correspondance_annuaire.html`, tests `test_correspondance_annuaire.py` : filtre, session, compteurs, absence d'écriture). Captures clair/sombre dans `docs/captures/annuaire-rattachement-pastilles/`.

### R16 — Une seule pastille de rattachement par compte, toujours emoji + couleur, cliquable vers la fiche ou la correspondance

- **Date** : 2026-12-23
- **Règle** : Chaque compte ou personne affiche un seul indicateur de rattachement à l'Annuaire, toujours emoji + couleur : ✅ vert « Relié » = lien confirmé vers une fiche active sans divergence ; 🟡 ambre « À confirmer » = candidat trouvé (y compris archive ou divergence) ou ambigu ; ❌ rouge sobre « Sans fiche » = aucun rattachement possible. Le badge « archivée » reste visible dans le détail de correspondance, jamais dans la pastille (l'infobulle précise l'archive ou la divergence). La pastille est cliquable : vers la fiche de l'Annuaire quand relié, sinon vers l'écran de correspondance avec le compte déjà sélectionné ; une infobulle et le texte court restent lisibles sur écran étroit.
- **Raison** : Steven veut voir l'état de rattachement directement dans les apps, avec le principe simple ✅ si rattaché / ❌ sinon (note du 2026-12-23). Le 🟡 est conservé et validé pour ne pas confondre « à valider » avec « rien en face ».
- **Exemples** : Fiche active unique → ✅ « Relié » dans la liste et la fiche PretGo, et pour le référent/préparateur FabTrack ; candidat unique divergent, archive unique, candidat archivé ou homonymie → 🟡 « À confirmer » ; compte sans candidat → ❌ « Sans fiche ». Un compte inactif sans fiche, visible seulement hors filtre actifs, porte la même pastille grisée avec « compte inactif » dans l'infobulle ; avec le filtre actifs, il est exclu.
- **Comportement** : Dans PretGo, pastille dans `/personnes` (les actifs), la fiche de modification et l'historique ; dans FabTrack, pastille dans les listes Paramètres des référents et préparateurs, dans l'en-tête du formulaire d'édition et badge « archivée » dans le détail de correspondance. Lien fiche Annuaire `…/annuaire/personne/h-XXXX` quand relié, sinon lien de correspondance avec sélection (`personne_id`, `q`, `actifs` côté PretGo ; `cle=referent:<id>` ou `cle=preparateur:<id>` côté FabTrack), ligne surlignée et bouton « Effacer la sélection »/« Tout afficher ». Les comptes inactifs sont exclus par le filtre actifs seulement et grisés dans les rares vues qui les montrent. L'affichage ne crée ni ne confirme jamais aucun lien automatiquement.
- **État** : Appliqué dans PretGo et FabTrack (module, routes, gabarits, styles clair/sombre, tests ciblés des trois états, archive, ambigu, liens et compteurs). FabTrack utilise la table locale si elle existe, avec repli par nom tant qu'elle n'est pas validée, et calcule en mémoire sans créer de fichier si seule la snapshot est présente. Captures clair/sombre synthétiques dans `docs/captures/annuaire-rattachement-pastilles/`.

## 6. Moteur de règles de tri (écran Admin FabHome)

**Date** : 2026-12-23 · **Canal** : `beta` uniquement · **Liste validée par Steven le 2026-12-23**.

Le moteur de règles de tri reprend le principe « si … contient … alors … » de Thunderbird/Gmail, sans langage de programmation : écran **Annuaire → Règles de tri** dans FabHome, réservé aux admins. La liste initiale de **14 règles est livrée désactivée** ; depuis la validation de Steven le 2026-12-23, les 14 règles sont **activées sur la bêta** et leurs classements appliqués (voir § 7 pour l'avant/après des compteurs). Le bouton **Désactiver** reste disponible en un clic sur chaque règle : il retire immédiatement ses classements, puis « Appliquer » reclasse avec les autres règles actives. Le classement manuel de Steven reste toujours prioritaire.

- **Vocabulaire fermé** : conditions `nom` (contient / commence par / est exactement), `prénom` (contient / commence par), `nom_et_prenom` (nom ou prénom : contient / commence par / est exactement), compte actif ou non, **ancien compte** (inactif, sans prêt en cours, dernière activité de plus de N mois), fiche archivée, type (élève, enseignant, personnel), classe contient, nom sans aucune lettre, prénom vide, situation de correspondance (candidat unique, plusieurs candidats, aucun candidat). Chaque condition affiche sa portée : **Nom**, **Prénom** ou **Nom et prénom**.
- **Actions** (une seule par règle) : classer comme compte de test ou de service ; classer comme copie secondaire ; ignorer ; proposer à confirmer au lieu de relier ; interdire le lien automatique ; marquer « à rattacher ». **Aucune action ne crée ni ne modifie un lien de correspondance.**
- **R1 appliquée** : pour les valeurs alphabétiques, seules les lettres normalisées comptent (accents, casse et caractères spéciaux ignorés) ; pour les motifs techniques (`*`, `_`, `#`, `_10`, `S0`), le texte est débarrassé des accents et de la casse mais garde les caractères techniques (un préfixe ne se confond pas avec une lettre du nom).
- **Plusieurs conditions** dans une règle sont combinées en **ET**. Les règles s'appliquent dans l'ordre affiché ; la **première règle qui correspond** classe le compte. Une règle inactive n'a aucun effet.
- **Aperçu séparé** : « Tester sur les données actuelles » calcule, sans écrire, les compteurs par action, les comptes touchés par chaque règle et une simulation de toutes les règles (y compris inactives) dans l'ordre. L'écran indique aussi, pour chaque règle, le nombre de comptes qui correspondent à ses conditions.
- **Application séparée** : « Appliquer » demande une confirmation claire du nombre de comptes modifiés, remplace uniquement la table `annuaire_tri_classements` avec les règles actives, et ne touche jamais aux liens. Sans règle active, rien n'est écrit.
- **Cibles** : fiches de l'Annuaire FabHome (`fiche`) et comptes locaux PretGo lus en lecture seule via l'API inter-apps `GET /api/fabsuite/comptes-annuaire` (`pretgo`). La condition « compte actif » vise les comptes PretGo ; « fiche archivée » vise les fiches Annuaire et la fiche candidate ou liée d'un compte PretGo.
- **Affichage de la règle** : les classements des fiches sont propagés par `GET /api/annuaire/humains` (`tri_action`, `tri_action_libelle`, `tri_regle_id`, `tri_regle_nom`) dans les snapshots PretGo et FabTrack ; les classements PretGo sont lus par `GET /api/annuaire/regles-tri/classements` (admin ou jeton inter-apps). L'écran de correspondance PretGo et FabTrack affiche « ⚖️ Règle : … » et la pastille de rattachement ajoute `⚖️` avec l'infobulle « Règle : … ».

### Les 14 règles initiales (désactivées)

| # | Règle | Condition (ET) | Action | Lien document |
|---:|---|---|---|---|
| 1 | Compte de test ou de service — EXAMEN | Nom est exactement « EXAMEN » | Classer à part | R7 |
| 2 | Compte de test ou de service — ESSAI | Nom est exactement « ESSAI » | Classer à part | R7 |
| 3 | Compte de test ou de service — REZ | Nom est exactement « REZ » | Classer à part | R7 |
| 4 | Compte de test ou de service — UFA | Nom est exactement « UFA » | Classer à part | R7 |
| 5 | Copie secondaire — préfixe `*` | Nom ou prénom commence par `*` | Copie secondaire | R8 |
| 6 | Copie secondaire — préfixe `_` | Nom ou prénom commence par `_` | Copie secondaire | R8 |
| 7 | Copie secondaire — préfixe `#` | Nom ou prénom commence par `#` | Copie secondaire | R8 |
| 8 | Copie secondaire — suffixe `_10` | Nom ou prénom contient `_10` | Copie secondaire | R8 |
| 9 | Copie secondaire — S00x sans prénom | Nom commence par `S0` ET prénom vide | Copie secondaire | R8 |
| 10 | Nom sans aucune lettre | Le nom ne contient aucune lettre | Copie secondaire | R8 |
| 11 | Ancien compte — ignorer (inactif, sans prêt en cours) | Ancien compte : `actif` décoché ET aucun prêt en cours ET dernière activité de plus de **8 mois** (seuil réglable dans l'écran) | Ignorer | R4, R15 |
| 12 | Compte actif — un seul candidat à confirmer | Compte actif ET un seul candidat (à confirmer) | Proposer à confirmer | R2, R6 |
| 13 | Compte actif — plusieurs candidats (ambigu) | Compte actif ET plusieurs candidats (ambigu) | Interdire le lien automatique | R2, R6 |
| 14 | Compte actif — aucun candidat (à rattacher) | Compte actif ET aucun candidat | Marquer « à rattacher » | R11 |

Les règles 5 à 10 ne visent pas les comptes de service déjà classés à part par les règles 1 à 4 (l'ordre d'application fait gagner la première règle). Les compteurs affichés dans l'écran sont datés par l'aperçu sur la bêta.

### Critère « ancien compte » et seuil réglable (2026-12-23)

Le critère « ancien compte » n'utilise **aucune date fixe** dans le code ni dans la règle : il est recalculé à chaque évaluation (aperçu, comptage par règle et « Appliquer ») à partir de la date du jour. Un compte est « ancien » quand les trois conditions sont réunies :

1. **Compte inactif** : la case `actif` est décochée, c'est-à-dire `personnes.actif = 0` dans la base PretGo.
2. **Aucun prêt en cours** : aucune ligne de `prets` pour cette personne avec `retour_confirme = 0` (même définition que « prêt non rendu » dans PretGo).
3. **Dernière activité de plus de N mois** : la date la plus récente entre la création de la fiche (`personnes.date_creation`), le dernier prêt (`prets.date_emprunt`) et le dernier retour (`prets.date_retour`), comparée au seuil N de mois calculé depuis la date du jour. Une date inconnue n'est jamais classée « ancien ».

**Ce qui coche ou décoche `actif` dans PretGo** (vérifié dans le code le 2026-12-23 ; il n'existe pas de case à cocher `actif` dans l'écran PretGo, le champ est mis à jour par les flux suivants) :

- **Mise à 1 (actif)** : création d'une personne (valeur par défaut de `personnes.actif`) ; import CSV/Pronote `personnes_import.py` quand le champ `actif` est modifié en « présent » ; synchronisation Annuaire `annuaire_sync.py` lors d'une réactivation (`KIND_REACTIVATION`) ; création par synchronisation/import ; données de démonstration `routes/admin.py` (mélange 1/0).
- **Mise à 0 (inactif)** : suppression d'une personne `routes/personnes.py` (`supprimer_personne`) uniquement si elle n'a aucun prêt non rendu (`prets.retour_confirme = 0`), sinon la suppression est refusée ; départ détecté par l'import `personnes_import.py` (`KIND_DEPART`) ou par la synchronisation `annuaire_sync.py` (`KIND_DESACTIVATION`), uniquement si `_blocking` / `blocking_reason` ne trouve ni prêt non rendu ni réservation à venir (`statut` demandé/confirmé dont la fin n'est pas passée). Si un prêt ou une réservation bloque, `actif` reste à 1.

**Seuil réglable** : stocké en base avec les règles dans `annuaire_meta` (clé `regles_tri_seuil_ancien_compte_mois`), jamais dans un fichier de configuration ni dans `.env`. Valeur par défaut : **8 mois** ; plage autorisée 1 à 60 mois. Le seuil se règle dans l'écran **Règles de tri → Critère « ancien compte »** ; toute modification est relue à l'évaluation suivante et l'aperçu est recalculé sans redémarrage. « Appliquer » utilise le seuil en vigueur au moment du clic. L'initialisation écrit la valeur par défaut en base si aucune valeur n'existe ; une valeur déjà enregistrée n'est jamais écrasée. La migration de démarrage remplace l'ancienne condition par défaut « compte actif = non » par la condition `ancien_compte` si cette règle n'a pas été personnalisée.

## 7. Comportement effectif des actions de tri

Une règle activée puis appliquée par FabHome modifie réellement les écrans et
les compteurs de correspondance. Les classements sont lus en direct depuis
FabHome (endpoint `GET /api/annuaire/regles-tri/classements` avec le jeton
partagé) : aucune donnée métier PretGo, FabTrack ou Annuaire n'est modifiée,
seul `annuaire_tri_classements` porte l'état appliqué.

| Action | Effet dans PretGo et FabTrack | Compteurs et vues | Pastille |
|---|---|---|---|
| **Ignorer** | Le compte passe en statut `ignore` ; il n'est plus proposé comme candidat ni à la liaison, et les boutons de confirmation disparaissent. Le blocage vaut aussi pour la confirmation en lot des liens sûrs. | Sorti de `total`, `actifs`, `a_confirmer`, `ambigues` et `sans_fiche` ; compté dans `ignores` et `actifs_ignores`. Trace conservée dans le filtre « ⏭️ Ignorés ». | ⏭️ « Ignoré » (gris). |
| **Classer à part** | Le compte passe en statut `technique` ; il sort des compteurs personnes et n'est plus candidat à la liaison. L'historique de prêts et les fiches restent consultables. | Sorti des compteurs personnes ; compté dans `techniques` et `actifs_techniques`. Regroupé dans le filtre « 🧪 Techniques / tests ». | 🧪 « Classé à part » (cyan). |
| **Copie secondaire** | Le compte reste consultable mais n'est plus jamais candidat au lien automatique (exclu de la confirmation en lot). Une fiche active reste prioritaire sur sa copie archivée ; un lien manuel reste possible. | Le compteur `copie_secondaire` est affiché dans l'écran ; le compte reste dans son compteur de base s'il y en a un. | 👥 « Copie secondaire ». |
| **Proposer à confirmer** | Le compte reste 🟡 « À confirmer », avec un seul candidat visible et une confirmation manuelle ; la règle remplace le classement manuel. | Compté dans `a_confirmer` / `a_verifier`. | 🟡 « À confirmer ». |
| **Interdire le lien automatique** | Le compte reste 🟠 « Ambiguë », même si un seul candidat apparaît après normalisation ; jamais relié automatiquement ni confirmé en lot. | Compté dans `ambigues` / `a_verifier`. | 🟠 « Ambiguë » (orange). |
| **Marquer « à rattacher »** | Le compte affiche l'état « à rattacher » (même vocabulaire que le bandeau FabHome), sans créer de fiche et sans candidat automatique. | Compté dans `sans_fiche_a_rattacher` / `non_rattaches`. | 🏷️ « À rattacher ». |

**Priorité et retour arrière**

- Un compte ne reçoit qu'un classement effectif : la première règle active qui correspond dans l'ordre gagne (côté FabHome).
- Un classement manuel de Steven (lien confirmé, lien manuel FabTrack ou « laissée telle quelle » PretGo) reste toujours prioritaire sur une règle ; le classement est alors marqué `prioritaire_manuel` pour l'affichage.
- Quand une règle est désactivée ou supprimée, FabHome retire ses classements ; PretGo et FabTrack lisent une liste vide, effacent les anciens champs `tri_*` et les compteurs reviennent exactement à l'état normal, sans toucher aux décisions manuelles.
- Le bouton « Appliquer » affiche après coup un bilan : nombre de comptes par action, ajouts/changements/retraits, et compteurs de correspondance **avant / après** pour PretGo et FabTrack (endpoints `GET /api/fabsuite/compteurs-correspondance?fresh=1`, protégés par le jeton inter-apps). Si une application n'est pas configurée ou répond mal, le bilan l'indique sans annuler l'application.
- Variables de déploiement : `PRETGO_API_TOKEN`, `FABHOME_URL` et `FABSUITE_LOCAL_IP` côté FabTrack ; `FABTRACK_URL` et `PRETGO_API_TOKEN` côté FabHome ; `PRETGO_API_TOKEN` et `FABHOME_URL` côté PretGo. `FABHOME_PORT` n'est pas injecté dans les applications (garde-fou P39) : la bêta génère `FABHOME_URL=http://host.docker.internal:<port bêta de FabHome>` (3101 au 2026-12-23) et le compose racine passe `http://fabhome:3000` par défaut.

### Activation sur la bêta au 2026-12-23

Les **14 règles sont actives** sur la base bêta depuis le 2026-12-23 (PR #495, fusionnée sur `beta` au commit `bd2186d`, déployée par `fabsuite_beta.sh prepare && install`). `1 073` classements sont appliqués : `72` fiches de l'Annuaire et `1 001` comptes PretGo. Aucune liaison automatique n'est créée ; le classement manuel de Steven reste prioritaire et le bouton « Désactiver » de chaque règle retire ses classements en un clic (puis « Appliquer »).

| Action | Avant (0 règle active) | Après (14 règles actives) | Comptes concernés |
| --- | ---: | ---: | --- |
| Classer à part (règles 1 à 4) | 0 | 5 | 5 comptes de test/service (EXAMEN 2, ESSAI 1, REZ 1, UFA 1) |
| Copie secondaire (règles 5 à 10) | 0 | 72 | 72 fiches : préfixe `*` 32, `_` 25, `#` 1, suffixe `_10` 2, `S0x` sans prénom 12, nom sans lettre 0 |
| Ignorer (règle 11, ancien compte) | 0 | 884 | 884 comptes inactifs sans prêt en cours et sans activité depuis plus de 8 mois |
| Proposer à confirmer (règle 12) | 0 | 37 | 37 comptes actifs avec un seul candidat |
| Interdire le lien automatique (règle 13) | 0 | 16 | 16 comptes actifs ambigus |
| À rattacher (règle 14) | 0 | 59 | 59 comptes actifs sans candidat |
| **Total** | **0** | **1 073** | **1 073 classements (72 fiches + 1 001 comptes PretGo)** |

Le seuil « ancien compte » est de **8 mois** (valeur par défaut en base, réglable dans l'écran). Le compteur de prévisualisation avant application donnait 1 077 correspondances brutes ; l'ordre « première règle qui gagne » en retient 1 073 (3 anciens comptes déjà classés par une règle précédente et 1 « à rattacher » déjà pris).

Compteurs de correspondance PretGo avant / après activation : `inactifs` 897 → 18, `ignores` 0 → 875, `techniques` 0 → 5, `sans_fiche` 948 → 68, `actifs` 2 884 → 2 883, `total` 3 781 → 2 901 ; les autres compteurs restent stables (`reliees` 2 780, `ambigues` 16, `a_confirmer` 37, `actifs_reliees` 2 771, `actifs_sans_fiche` 60 → 59). FabTrack : aucun compteur enregistré sur la bêta (`present: false`), compteurs à zéro avant et après.

### Vérification visuelle du 2026-12-23 (Playwright sur la bêta)

Vérifié dans un vrai navigateur Chromium (Playwright, fenêtre 1400 × 1000) sur `http://192.168.1.65:3101/annuaire/regles-tri` de la bêta, avec une session admin :

- **Encart « Critère ancien compte »** : visible, texte « plus de 8 mois », champ « Seuil en mois (défaut 8) » de type nombre (bornes 1 à 60), valeur `8`, modifiable, bouton « Enregistrer le seuil ». Captures : `docs/captures/annuaire-regles-tri-seuil/clair.png` et `docs/captures/annuaire-regles-tri-seuil/sombre.png` (1400 × 6348 px, encart visible en haut).
- **Seuil réglable sans redémarrage** : passage de `8` à `12` mois → texte « plus de 12 mois » ; la règle 11 affiche « 0 compte concerné » et l'aperçu « Si vous cliquez Appliquer maintenant » passe à `189` comptes (0 ignoré). À 12 mois, plus aucun inactif ne dépasse le seuil (les inactifs historiques datent du 2026-03-04, soit environ 9,6 mois). Retour à `8` mois → règle 11 « 887 comptes concernés », aperçu `884` ignorés et `1 073` comptes classés. Le seuil est resté à 8 mois à la fin.
- **Désactivation / réactivation de la règle 11** : clic sur « Désactiver » → 14 → 13 règles actives, badge « Inactive », bouton « Activer » ; l'aperçu tombe à `0` ignoré et `189` comptes classés, et la base ne garde que `189` classements (les 884 classements de la règle 11 sont retirés). Clic sur « Activer » → retour à 14 règles actives ; après avoir cliqué « Tester sur les données actuelles » l'aperçu remonte à `884` ignorés et `1 073` comptes, puis « Appliquer » (confirmation acceptée) → bilan « 1 073 comptes classés par 14 règles actives : 884 ajouts » et `1 073` classements en base (5 classés à part, 72 copies secondaires, 884 ignorés, 37 proposés à confirmer, 16 liens auto interdits, 59 à rattacher). Toutes les règles sont restées actives.
- **Thème** : bascule clair → sombre par l'API de thème de FabHome (`PUT /api/theme`), capture sombre, puis retour au thème clair d'origine. Aucune erreur JavaScript dans la console de la page.

Non vérifié lors de cette séance : aucun autre navigateur que Chromium, aucune taille mobile, aucune désactivation des 13 autres règles une par une, et les compteurs de la page PretGo « Correspondance Annuaire » n'ont pas été ouverts pendant la désactivation (les compteurs lus sont ceux de l'aperçu et du bilan FabHome, plus le nombre de classements en base).

---

## 8. Référents FabTrack et Annuaire

### R17 — Les référents FabTrack existants sont rapprochés par lot avec le moteur existant

- **Date** : 2026-12-23
- **Règle** : Tous les référents déjà en base FabTrack sont rapprochés en une fois avec le moteur existant : normalisation `* _ @ #` et ponctuation ignorés, comparaison nom + prénom, rôle compatible. Une fiche active unique donne un lien automatique ; une homonymie ou un rôle divergent reste 🟡 à confirmer.
- **Raison** : Les référents saisis en texte libre avant la règle `fabtrack.referents` doivent retrouver leur fiche Annuaire sans attendre une action manuelle référent par référent.
- **Exemples** : `Paul DURAND` ou `Paul* DURAND@#` (type Professeur) trouve la fiche active unique Enseignant → ✅ ; deux `Claire MARTIN` actives → 🟡 ; `Nadia GARCIA` (Professeure locale, fiche Personnel) → 🟡 rôle divergent.
- **Comportement** : Rapprochement automatique au démarrage dès que FabHome répond, tableau de correspondance et snapshot locaux regénérés, liens mémorisés dans `referents.annuaire_id` pour les fiches actives reliées. Aucune donnée n'est modifiée si l'Annuaire est injoignable.
- **État** : Appliqué dans FabTrack (`referents_annuaire.synchroniser`, appelé à la première lecture des références et à l'ouverture de `/correspondance-annuaire`).

### R18 — Un référent sans fiche reste affiché « à rattacher », aucune fiche n'est jamais créée

- **Date** : 2026-12-23
- **Règle** : Un référent sans fiche Annuaire garde son nom et son identifiant local, avec la pastille ❌ « À rattacher » cliquable vers `/correspondance-annuaire?cle=referent:<id>`. FabTrack ne crée jamais de fiche dans l'Annuaire et n'invente jamais de personne ; pour ajouter une personne absente, on l'ajoute d'abord dans FabHome → Annuaire.
- **Raison** : L'Annuaire reste le seul référentiel humain ; l'historique des missions et le nom figé au moment du choix doivent rester lisibles sans disparition ni doublon.
- **Exemples** : Un référent `Personne ABSENTE` sans fiche reste ❌ avec son nom et ouvre l'écran de correspondance sur sa ligne ; l'écran de correspondance rappelle d'ajouter la fiche dans FabHome → Annuaire puis de régénérer.
- **Comportement** : `non_rattache` → ❌ (lien vers la correspondance) ; `a_verifier` ou archive → 🟡 ; jamais de création automatique ; bouton d'ajout local retiré du formulaire de saisie.
- **État** : Appliqué dans FabTrack (pastilles, écran de correspondance, suppression de `addNewReferent`).

### R19 — Le champ Référent choisit une fiche de l'Annuaire selon la règle `fabtrack.referents`

- **Date** : 2026-12-23
- **Règle** : En saisie, modification et filtre Statistiques, le référent se choisit dans la liste de la règle `fabtrack.referents` (aujourd'hui les enseignants actifs de l'Annuaire), avec recherche par nom et classe. Le choix stocke l'identifiant stable `h-XXXX`, le nom figé au moment du choix et l'ancien identifiant local `referents.id` quand un lien existe. Le texte libre n'est accepté que si la case `texte_libre` de la règle est cochée.
- **Raison** : Une seule source pour les référents, réglable depuis FabHome sans changer le code, tout en gardant l'historique local valable.
- **Exemples** : Un enseignant de la fiche `h-4001` est enregistré avec `fiche_id = h-4001` et le nom figé ; si la règle passe à tout l'Annuaire ou au type Personnel, la liste proposée change ; si `texte_libre = oui`, un nom libre est accepté sans casser les liens existants.
- **Comportement** : Liste filtrée par la règle avec repli sur les défauts puis sur les référents locaux ; fiche hors règle refusée ; choix simple ou multiple respecté ; préparateur principal, préparateur supplémentaire, barre « Je suis… » et comptes de poste inchangés.
- **État** : Appliqué dans FabTrack (`annuaire_personnes.choix_referents` / `resoudre_referents`, saisie, historique, statistiques).

## Cas en attente de décision

Chiffres relevés le **2026-12-23** sur la bêta, en lecture seule, avec le
snapshot de l'Annuaire **2 957 fiches actives + 72 archivées** et avant tout
clic de confirmation des liens sûrs. Aucune donnée nominative n'est reprise
ici ; les listes détaillées restent hors dépôt.

| Cas | Volume | Situation | Décision attendue |
|---|---:|---|---|
| **Ambiguës PretGo** | **16** | Plusieurs candidats, ou identifiant/date divergents ; aucune liaison automatique. Toutes sont actives. | Choisir une fiche, ou laisser « sans fiche » ; l'outil ne tranche pas seul. |
| **Sans fiche actifs PretGo** | **60** | Actifs sans candidat retenu ; étiquette « à rattacher ». | Créer/rattacher la fiche dans l'Annuaire, ou laisser à rattacher ; aucune création automatique. |
| **Archives hors classe 1** | **29** | Sur 72 archives : 6 doublons d'une active, 37 cas classe 1 (enseignants uniques), 29 restantes dont des comptes service à prénom vide. | Dire ce qu'on fait de ces 29 archives (les garder archivées, les classer à part / copies secondaires, ou les rattacher) ; jamais de suppression. |
| **Cas FabTrack** | **19** | 19 entrées « à vérifier » sur 416 (327 rattachés / 19 à vérifier / 70 non rattachés), après simulation sur copies avec les archives. | Trancher dans `/correspondance-annuaire` (homonymies, rôles divergents) ; aucune table de correspondance n'est encore validée sur la bêta. |

**Contexte utile** : 948 personnes PretGo sont sans fiche toutes catégories
(dont 60 actives et 888 inactives) ; 2 780 liens sont déjà enregistrés et
37 liens sûrs attendent le clic « Confirmer les liens sûrs » (2780 reliés
inchangés au 2026-12-23). Côté FabTrack, la simulation donne 416 entrées au
total : 327 rattachés, 19 à vérifier, 70 non rattachés.

### Points de règle à trancher par Steven

1. **Sort des 29 archives hors classe 1** : les garder archivées et rapprochables, en faire des copies secondaires/comptes de service classés à part, ou les rattacher à une personne existante.
2. **Comptes de service** : confirmer la liste des libellés à classer à part (`REZ Taym`, `EXAMEN .`, `EXAMEN -`, `UFA Loritz`, `ESSAI Loulou`) et le traitement des comptes de rôle sans prénom (administration, atelier, vie scolaire).
3. **37 liens sûrs PretGo** : confirmer le lot (ou les confirmer un par un) pour passer de « à confirmer » à « relié ».
4. **19 cas FabTrack** : choisir la fiche pour chaque cas à vérifier, puis valider la table de correspondance (la validation exige zéro cas à vérifier).
5. **16 ambiguës et 60 sans fiche actifs PretGo** : trancher les ambiguës et décider quelles fiches créer dans l'Annuaire pour les actifs sans fiche.
6. **Référents service** : décider s'ils restent locaux ou s'ils relèvent d'un type « Service » dans l'Annuaire.

## Comment tenir à jour

1. **Partir de la décision** : noter la date réelle de la décision de Steven, le lien vers la PR ou le commit, et la phrase applicative.
2. **Ajouter ou modifier un bloc `### R<n>`** avec les champs obligatoires ci-dessous ; ne jamais retirer une règle ancienne sans garder sa trace (ajouter « Remplacée le AAAA-MM-JJ par R<n> »).
3. **Anonymiser** : aucun nom, prénom, courriel, date de naissance ou identifiant de personne réelle ; utiliser des exemples fictifs ou les libellés techniques validés.
4. **Mettre à jour les compteurs datés** de la section « Cas en attente de décision » quand un lot est traité ou qu'un snapshot change.
5. **Lancer le contrôle** : `python -m unittest tests.test_annuaire_regles_doc -v` (ou `python3` sous Linux). Il vérifie l'existence du document, le renvoi depuis le README, les sections obligatoires, et qu'**aucune règle ne manque de date**.
6. **Faire la PR sur `beta` uniquement**, avec tests et CI verts, puis déployer la bêta et vérifier les cinq applications.

Modèle à copier pour une nouvelle règle :

```markdown
### R<n> — Titre court à l'impératif ou en une phrase

- **Date** : AAAA-MM-JJ
- **Règle** : phrase applicative en une phrase.
- **Raison** : une ligne, le pourquoi métier.
- **Exemples** : cas fictif ou anonymisé, avant/après si utile.
- **Comportement** : relié / à confirmer / ambigu / sans fiche / refusé / classé à part / copie secondaire.
- **État** : appliqué, partiel ou à appliquer, avec PR/commit si connu.
```

Le contrôle vérifie aussi qu'une règle sans date déclenche bien une erreur
(test sur un texte minimal), pour éviter qu'un future règle se glisse sans date
en silence.
