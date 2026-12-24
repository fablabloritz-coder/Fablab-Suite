# Contribuer à FabLab Suite

Merci de contribuer au monorepo. Ce guide décrit l'installation locale, les
tests et le flux de pull request attendu.

## Avant de commencer

- Lire `AGENTS.md` et le skill correspondant à la zone modifiée.
- Garder **une amélioration par PR** : pas de refonte ou de nettoyage sans
  rapport avec le sujet.
- Ne jamais committer de secret, de base SQLite, de sauvegarde ou de donnée
  réelle du FabLab.
- Rester cohérent avec le style existant : français pour l'interface et la
  documentation, code et noms techniques en anglais lorsque le fichier le fait
  déjà.

## Installation locale

Prérequis : Python 3.10+ (3.12 recommandé), `venv`, et Docker uniquement si
vous testez le déploiement unifié.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip

# Dépendances de la suite et des cinq applications
pip install -r requirements.txt -r requirements-ssh-gui.txt
pip install -r FabHome/requirements.txt -r Fabtrack/requirements.txt \
  -r PretGo/requirements.txt -r FabBoard/requirements.txt \
  -r FabInventory/FabInventory/requirements.txt
```

Pour les scénarios navigateur :

```bash
pip install -r tests/e2e/requirements.txt
playwright install chromium
```

## Tests

### Racine

`test_release_versions.py` dépend de tags publiés et n'est pas exécuté par la CI
`tests.yml` ; les autres modules racine le sont :

```bash
modules=$(cd tests && ls test_*.py | grep -vx 'test_release_versions.py' | sed 's/\.py$//' | sort)
PYTHONPATH="$PWD/tests" python -m unittest $modules -v
```

### Applications

```bash
(cd Fabtrack && python -m unittest discover -s tests -v)
(cd FabBoard && python -m unittest discover -s tests -v)
(cd PretGo && python -m unittest discover -s tests -v)
(cd FabHome && python -m unittest discover -s tests -v)
```

### FabInventory

```bash
(cd FabInventory/FabInventory && python tests/run_all.py)
```

### Contrat et fumée

```bash
PYTHONPATH="$PWD/tests" python -m unittest test_fabsuite_contract -v
python smoke_test_apps.py
```

Les scénarios Playwright complets sont décrits dans `tests/e2e/README.md` et se
lancent avec `python tests/e2e/run_smoke.py`.

## Pull request

1. Créer une branche depuis `beta` : `fix/...`, `feat/...`, `docs/...` ou
   `ci/...`. Les PR de travail visent `beta`, jamais `main`.
2. Committer avec un message court et explicite.
3. Ouvrir une PR et remplir le modèle.
4. Attendre les trois checks requis de `main` :
   - `unittest (racine)` ;
   - `unittest FabInventory` ;
   - `Cinq scénarios Playwright`.
5. Fusionner en squash après revue.

`main` est protégée : pas de push direct, pas de force push, pas de suppression.

## Versions et releases

Ne pas modifier `APP_VERSION`, les notes ou les tags pour une simple PR de code :
la publication est un acte séparé. Le flux `Auto release` crée les tags et les
releases quand une note de version est prête. Voir le README racine et
`release_notes_gen.py --check`.

## Sécurité

Pour signaler une vulnérabilité, suivre `SECURITY.md` et ne pas ouvrir
d'issue publique.
