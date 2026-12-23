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
- **État** : Étiquette « à rattacher » appliquée dans la correspondance PretGo (948 sans fiche au 2026-12-23, dont 60 actifs) ; aucune création automatique dans le code. La conservation de l'ancienne valeur repose sur les instantanés et l'historique prévus par la synchro.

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

---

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
