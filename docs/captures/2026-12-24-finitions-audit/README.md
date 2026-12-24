# Finitions de l'audit global — 24/12/2026

Captures playright (Chromium, 1280×900, clair et sombre quand l'écran le
propose) réalisées sur des bases SQLite synthétiques jetables, avec session
admin locale temporaire ou données de démonstration. Aucune donnée de la bêta
n'a été utilisée. Les bases, serveurs et scripts temporaires ont été supprimés.

| App | Captures | Écran / changement |
|---|---|---|
| FabHome | [`fabhome/`](fabhome/) | Aide du champ Classe ; libellés des profils PretGo et FabTrack. |
| FabTrack | [`fabtrack/`](fabtrack/) | Référents : nom courant de l'Annuaire à la place de l'ancien nom local. |
| PretGo | [`pretgo/`](pretgo/) | Personnes : démonstration sans personnes et noms courants de l'Annuaire. |
| FabBoard | — | Aucun changement d'interface (FB-1 : charge utile publique générique et détail admin ; FB-4 : documentation). |
| FabInventory | [`fabinventory/`](fabinventory/) | Demandes, dashboard et export imprimable : nom figé + nom courant de l'Annuaire (clair uniquement, l'admin ne propose pas de thème sombre). |

Voir le `README.md` de chaque dossier pour le détail avant/après.
