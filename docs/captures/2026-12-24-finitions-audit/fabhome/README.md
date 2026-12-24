# FabHome — finitions de l'audit global (24/12/2026)

Captures Playwright (Chromium, 1280×900, thèmes clair et sombre) sur une base
SQLite synthétique jetable avec session admin locale temporaire. Aucune donnée
de la bêta n'a été utilisée.

| Avant | Après | Écran |
|---|---|---|
| `avant-annuaire-formulaire-{light,dark}.png` | `apres-annuaire-formulaire-{light,dark}.png` | Aide du champ Classe : « parent » devient « responsable ». |
| `avant-profils-pretgo-{light,dark}.png` | `apres-profils-pretgo-{light,dark}.png` | Libellé `pretgo.people.manage` recentré sur la correspondance Annuaire ; deux actions FabInventory historiques retirées du catalogue (86 → 84 droits pour l'Administrateur, 35 → 34 pour Coordinateur). |
| `avant-profils-fabtrack-{light,dark}.png` | `apres-profils-fabtrack-{light,dark}.png` | Libellé `fabtrack.ref.manage` : référents et préparateurs en lecture seule. |

Les captures utilisent le code `beta` précédant le correctif pour « avant » et le
code corrigé pour « après ». Les bases temporaires et serveurs ont été supprimés.
