# Captures — Annuaire FabHome (bêta)

## 1.55.0 — instance locale synthétique

Captures Playwright réelles de FabHome 1.55.0 sur une instance locale
temporaire (`127.0.0.1:3199`), base SQLite et données synthétiques, compte
Keycloak simulé (aucune donnée réelle du lycée). Elles n'ont pas été prises
sur la bêta déployée.

| Fichier | Ce qu'il montre |
|---|---|
| `01-fiche-avant.png` | Fiche `h-2961` avant rattachement, avec le formulaire « Compte Keycloak » et le bouton Rattacher. |
| `02-fenetre-mot-de-passe.png` | Fenêtre « Mot de passe administrateur demandé » ouverte depuis la fiche par `acces.js`, sans quitter la page ni perdre la recherche du compte. |
| `03-fiche-rattachee.png` | Retour sur la fiche après confirmation : flash de succès, compte `alice` rattaché, profil et droits inchangés. |
| `04-filtre-contient.png` | Liste filtrée par `contient=_` : seule la fiche `Dupont_Invité Jean` reste, bandeau « 1 fiche(s) active(s) » et bouton « Archiver ces 1 fiche(s) ». |
| `05-confirmation-archivage.png` | Dialogue de confirmation clair : archivage seulement, aucune suppression définitive, aucun changement Keycloak. |
| `06-import-reglage.png` | Page `/annuaire/import` : case « Ignorer les fiches… » cochée, caractères `_#*`, bouton « Enregistrer le réglage ». |

## 1.55.1 — bêta réelle (données masquées)

Captures prises sur la bêta réelle `http://192.168.1.65:3101` (FabHome
1.55.1, `beta` `bfa3cb9`) avec `/annuaire?contient=_` : 39 fiches réelles
répondent, bouton « Archiver les 39 fiches affichées » au-dessus de la liste.
Les colonnes de la liste sont volontairement floutées dans les images pour
ne pas publier de données personnelles réelles. La session administrateur a
été créée côté conteneur pour une lecture seule : le mot de passe réel n'a
pas été saisi, et la fenêtre de mot de passe a été annulée avant tout envoi
(la base est restée à 3029 actives, 0 archivée).

| Fichier | Ce qu'il montre |
|---|---|
| `07-beta-filtre-bouton-archivage.png` | Bêta réelle, filtre `contient=_` : panneau « 39 fiches actives affichées » et bouton « Archiver les 39 fiches affichées » juste au-dessus de la liste. |
| `08-beta-confirmation-archivage.png` | Dialogue de confirmation sur la bêta : archivage seulement, aucune suppression définitive, aucun changement Keycloak. |
| `09-beta-fenetre-mot-de-passe.png` | Fenêtre « Mot de passe administrateur demandé » ouverte après confirmation, puis annulée sans écriture. |

Vérifié aussi pendant le parcours 1.55.0 : la confirmation d'archivage est redemandée
après annulation de la fenêtre de mot de passe, et un POST direct reste protégé
par la politique d'accès (`fabhome.profiles.manage`).
