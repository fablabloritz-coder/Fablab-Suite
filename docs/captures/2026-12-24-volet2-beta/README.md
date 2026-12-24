# Captures — volet 2 (PretGo, FabBoard, FabInventory), 24 décembre 2026

Captures Playwright **avant/après** sur serveurs locaux temporaires et données
**100 % synthétiques** (aucune donnée de la bêta, serveurs arrêtés et dossier
temporaire supprimé après les captures). Version « avant » : commit bêta
`53bdcc4` (`git archive`). Version « après » : copie du dossier de travail
courant avec les changements du volet 2.

| Dossier | Paire avant / après | Scénario |
|---|---|---|
| `pretgo/` | `pt2-avant-liste-rouge.png` / `pt2-apres-liste-rouge.png` + `pt2-apres-recherche-annuaire.png` | PT-2 : avant, recherche locale des personnes et signalement local `DUPONT Alice` ; après, règle `pretgo.liste_rouge.personne`, signalement porté par la fiche Annuaire `h-0042` (nom courant `Alice Durand`), ancien signalement local conservé et retirable, recherche dans l'Annuaire. |
| `pretgo/` | `pt5-avant-champs.png` / `pt5-apres-champs.png` | PT-5 : avant, deux colonnes « Fiches Personnes » et « Fiches Matériel » ; après, « Champs matériel » uniquement, note « l'Annuaire fait foi », champ personne historique conservé en base mais masqué. |
| `pretgo/` | `pt5-avant-admin.png` / `pt5-apres-admin.png` + `pt5-avant-reglages.png` / `pt5-apres-reglages.png` | PT-5 : retrait du lien « Catégories de personnes » de l'administration et des cases « Catégories personnes » / « Champs personnalisés personnes » de la réinitialisation sélective. |
| `pretgo/` | `pt8-avant-correspondance.png` / `pt8-apres-correspondance.png` + `pt8-apres-actifs-sans-fiche.png` | PT-8 : avant, pas de bouton dédié ; après, bouton « Actifs sans fiche (6) », filtre actif listant les 6 personnes actives sans fiche et bandeau « aucune fiche n'est créée automatiquement et aucune personne n'est archivée automatiquement… un administrateur tranche ». |
| `fabboard/` | `fb2-avant-widget.png` / `fb2-apres-widget.png` | FB-2 : widget « Dernières consommations » alimenté par un stub FabTrack qui renvoie `preparateur_fiche_id=h-2953` et le nom figé `Ancien Nom` ; un stub FabHome renvoie le nom courant `Benjamin HIRTZ`. Avant : `Ancien Nom` ; après : `Benjamin HIRTZ`, sans réécriture du widget. |
| `fabinventory/` | `fi2-avant-comptes.png` / `fi2-apres-comptes.png` | FI-2 : avant, formulaire « Nouveau compte administrateur » ; après, bandeau explicatif (compte admin local = compte admin partagé de la suite, sans fiche Annuaire ; Keycloak reste la connexion), plus de formulaire, compte partagé signalé. |
| `fabinventory/` | `fi1-avant-demandes.png` / `fi1-apres-demandes.png` | FI-1 : demande historique avec `Ancien Nom FIGE` et e-mail `prof@example.org`. Avant : code `53bdcc4` sans `FABHOME_URL` ni `PRETGO_API_TOKEN`, seul le nom figé s'affiche. Après : code courant avec les deux variables pointant vers le stub FabHome, le nom courant `Annuaire : Paul Martin` s'affiche à côté du nom figé. (Le code FI-1 existait déjà en bêta ; le changement illustré est la configuration de l'environnement. La bêta ayant 0 demande, l'écran réel y reste vide.) |

## Commandes

Les scripts de seed, le stub FabHome/FabTrack et l'orchestrateur Playwright
sont conservés dans `tools/` pour reproduction :

```bash
TMP="${TMPDIR:-/tmp}/volet2-captures"
TOOLS="docs/captures/2026-12-24-volet2-beta/tools"

# 1. Copie avant (bêta 53bdcc4) et après (dossier courant)
mkdir -p "$TMP/before" "$TMP/after"
git archive 53bdcc4 PretGo FabBoard FabInventory/FabInventory | tar -x -C "$TMP/before"
cp -r PretGo FabBoard "$TMP/after/"
mkdir -p "$TMP/after/FabInventory" && cp -r FabInventory/FabInventory "$TMP/after/FabInventory/FabInventory"

# 2. Seeds synthétiques (comptes admin locaux, mot de passe de capture)
(cd "$TMP/before/PretGo" && python "$TOOLS/seed_pretgo.py" before)
(cd "$TMP/after/PretGo" && python "$TOOLS/seed_pretgo.py" after)
(cd "$TMP/before/FabBoard" && python "$TOOLS/seed_fabboard.py")
(cd "$TMP/after/FabBoard" && python "$TOOLS/seed_fabboard.py")
(cd "$TMP/before/FabInventory/FabInventory" && DB_PATH="$TMP/before/inv.db" UPLOAD_FOLDER="$TMP/before/uploads" SECRET_KEY="capture-secret-key-0123456789abcdef0123456789abcdef" ADMIN_PASSWORD="CapturePass2026!" python "$TOOLS/seed_fabinventory.py")
(cd "$TMP/after/FabInventory/FabInventory" && DB_PATH="$TMP/after/inv.db" UPLOAD_FOLDER="$TMP/after/uploads" SECRET_KEY="capture-secret-key-0123456789abcdef0123456789abcdef" ADMIN_PASSWORD="CapturePass2026!" python "$TOOLS/seed_fabinventory.py")

# 3. Stub, serveurs locaux, connexion admin et captures
PYTHONDONTWRITEBYTECODE=1 python "$TOOLS/capture.py" "$TMP" "E:/Fablab-suite/repo/docs/captures/2026-12-24-volet2-beta"
```

## Non couvert par ces captures

- La bêta réelle n'a pas été modifiée pour ces captures ; le rendu réel après
  redéploiement et les données réelles de la bêta sont vérifiés séparément.
- FI-1 sur la bêta a 0 demande : le cas avec une demande historique est
  démontré ici avec une base synthétique.
- Les thèmes sombres ne sont pas déclinés pour ces écrans d'administration ;
  les captures sont en thème clair.
