# Captures — correctifs de l'audit naïf/chaos (24 décembre 2026)

Captures Playwright avant/après des écrans modifiés par les PR de correctifs de
l'audit `AUDIT-NAIF-CHAOS.md`, sur des serveurs locaux temporaires avec des
bases **100 % synthétiques** (aucune donnée de la bêta, serveurs et bases
supprimés après les captures).

| Application | PR | Dossier | Thèmes | Contenu |
|---|---|---|---|---|
| FabHome | #529 | `fabhome/` | clair et sombre | bouton Annuaire désactivé, message de rejeu, doublon de profil (409) |
| FabTrack | #530 | `fabtrack/` | clair et sombre | « Aucun référent trouvé », refus d'une date future |
| PretGo | #532 | `pretgo/` | clair et sombre | « Recherche… », erreur réseau, aucun résultat, retour |
| FabBoard | #531 | `fabboard/` | clair et sombre | avatar préparateur chargé, état d'erreur du dashboard |
| FabInventory | #528 | `fabinventory/` | clair uniquement (pas de thème sombre en admin) | catalogue, modales, message « Logiciel introuvable. » |

La sauvegarde (#527) ne change pas d'écran : elle est vérifiée par les tests
`test_suite_backup.py`, la CI et un essai réel sur la bêta (sauvegarde puis
écriture FabHome). Chaque dossier contient un README détaillant les scénarios.
