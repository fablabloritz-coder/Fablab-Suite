# Captures avant/après — correctifs audit FabTrack (2026-12-24)

Captures Playwright (Chromium, 1280×900), thème clair et sombre, sur serveur
FabTrack local temporaire avec base synthétique jetable (`Prep Test`,
`Impression 3D`, aucun référent enregistré). Les captures « avant » viennent
du code beta `19d675d` ; les captures « après » du correctif. Aucune donnée
de la bêta n'a été utilisée.

| Fichier | Écran / scénario |
|---|---|
| `01-avant-referent-sans-resultat-light.png` | Avant : recherche « Duppont », aucune suggestion ni message, zone vide. |
| `02-apres-referent-sans-resultat-light.png` | Après : message « Aucun référent trouvé » sous le champ. |
| `01-avant-referent-sans-resultat-dark.png` | Avant, thème sombre. |
| `02-apres-referent-sans-resultat-dark.png` | Après, thème sombre. |
| `03-avant-date-future-acceptee-light.png` | Avant : date 2099 acceptée, toast de succès et ligne créée dans « Dernières saisies ». |
| `04-apres-date-future-refusee-light.png` | Après : date 2099 refusée, toast « La date de saisie ne peut pas être dans le futur. », aucune ligne créée. |
| `05-avant-date-future-acceptee-dark.png` | Avant, thème sombre. |
| `06-apres-date-future-refusee-dark.png` | Après, thème sombre. |

Le serveur local, la base synthétique et les navigateurs ont été arrêtés et
supprimés après les captures.
