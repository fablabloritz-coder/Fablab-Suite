# Captures — Annuaire FabHome 1.55.0 (bêta)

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

Vérifié aussi pendant ce parcours : la confirmation d'archivage est redemandée
après annulation de la fenêtre de mot de passe, et un POST direct reste protégé
par la politique d'accès (`fabhome.profiles.manage`).
