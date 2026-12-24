# FabInventory — finitions de l'audit global (24/12/2026)

Captures Playwright (Chromium, 1280×900, thème clair) sur une base SQLite
synthétique jetable avec session admin locale temporaire et une réponse mock
du contrat `GET /api/annuaire/humains` de FabHome. Aucune donnée de la bêta
n'a été utilisée.

| Avant | Après | Écran |
|---|---|---|
| `avant-demandes-light.png` | `apres-demandes-light.png` | Demandes : le nom courant de l'Annuaire (« Annuaire : Paul Martin ») s'affiche sous le nom figé (« Ancien Nom »), sans modifier l'historique. |
| `avant-dashboard-light.png` | `apres-dashboard-light.png` | Dashboard, demandes récentes : nom figé + nom courant. |
| `avant-export-pdf-light.png` | `apres-export-pdf-light.png` | Export imprimable : nom figé + nom courant. |

L'écran d'administration FabInventory ne propose pas de thème sombre : aucune
capture sombre n'est donc produite. Les captures utilisent le code `beta`
précédant le correctif pour « avant » et le code corrigé pour « après ». Les
bases temporaires, le mock et les serveurs ont été supprimés.
