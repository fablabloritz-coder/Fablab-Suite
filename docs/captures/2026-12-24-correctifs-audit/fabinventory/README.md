# FabInventory — captures avant/après (correctifs audit naïf/chaos)

Écrans du catalogue logiciels (`/admin/logiciels`), capturés sur un serveur local
temporaire avec une base synthétique jetable. L'administration FabInventory n'a
pas de thème sombre : captures en thème clair uniquement.

| Avant | Après |
|---|---|
| `avant-catalogue.png` | `apres-catalogue.png` |
| `avant-modal-version.png` | `apres-modal-version.png` |
| `avant-modal-ajout.png` | `apres-modal-ajout.png` |

- **Ajout d'une version sur un logiciel inexistant** : avant, la requête
  remontait une erreur d'intégrité (500). Après,
  `apres-erreur-logiciel-introuvable.png` montre le retour au catalogue avec le
  message clair « Logiciel introuvable. ».
- Les formulaires portent désormais un jeton de soumission à usage unique et
  désactivent leur bouton pendant l'envoi (vérifié par test et par le script de
  page ; non visible sur une capture statique).
