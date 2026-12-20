"""Tests : cohérence des versions exactes entre les cinq applications.

Le job Playwright installe tous les ``requirements.txt`` dans le même
environnement. Deux versions exactes différentes pour un même paquet y
provoquent un ``ResolutionImpossible`` : c'est ce qui est arrivé avec Flask
3.1.1 dans quatre applications et 3.1.3 dans FabBoard.

Ce test lit les fichiers sans pip et suit les inclusions ``-c``/``--constraint``
pour comparer les pins effectifs. Les plages (``>=``, ``<``, ...) ne sont pas
comparées : elles peuvent coexister tant que pip trouve une version commune.

    python3 -m unittest discover -s tests
"""

import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIREMENTS = {
    "Fabtrack": ROOT / "Fabtrack" / "requirements.txt",
    "FabBoard": ROOT / "FabBoard" / "requirements.txt",
    "PretGo": ROOT / "PretGo" / "requirements.txt",
    "FabHome": ROOT / "FabHome" / "requirements.txt",
    "FabInventory": ROOT / "FabInventory" / "FabInventory" / "requirements.txt",
}

INCLUDE_PATTERN = re.compile(r"^(?:-c|--constraint)\s+(.+)$")
REQUIREMENT_PATTERN = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]*)"
    r"(?:\[[^\]]*\])?"
    r"\s*(==|!=|<=|>=|~=|<|>)\s*([^;\s]+)"
)


def normalize(name: str) -> str:
    """Nom de paquet normalisé selon PEP 503 (Flask, flask, FLASK)."""
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def read_exact_pins(path: Path, seen=None):
    """Retourne {paquet: [(version, fichier source), ...]} pour les pins exacts.

    Les fichiers de contraintes inclus avec ``-c`` sont lus récursivement, avec
    un chemin résolu relativement au fichier qui les inclut.
    """
    path = Path(path).resolve()
    if seen is None:
        seen = set()
    if path in seen:
        return {}
    seen.add(path)

    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue

        include = INCLUDE_PATTERN.match(line)
        if include:
            target = (path.parent / include.group(1).strip()).resolve()
            for name, entries in read_exact_pins(target, seen).items():
                pins.setdefault(name, []).extend(entries)
            continue

        match = REQUIREMENT_PATTERN.match(line)
        if match and match.group(2) == "==":
            name = normalize(match.group(1))
            pins.setdefault(name, []).append((match.group(3).strip(), path))
    return pins


def find_conflicts(sources):
    """Décrit les paquets qui ont plusieurs versions exactes parmi les sources."""
    versions = {}
    for pins in sources.values():
        for name, entries in pins.items():
            for version, origin in entries:
                versions.setdefault(name, {}).setdefault(version, set()).add(origin)

    conflicts = []
    for name, by_version in sorted(versions.items()):
        if len(by_version) <= 1:
            continue
        details = []
        for version, origins in sorted(by_version.items()):
            files = ", ".join(sorted(str(origin) for origin in origins))
            details.append(f"{version} ({files})")
        conflicts.append(f"{name} : " + " / ".join(details))
    return conflicts


class RequirementsConsistencyTests(unittest.TestCase):

    def test_versions_exactes_partagees_identiques(self):
        """Un même paquet ne doit pas être épinglé à deux versions exactes."""
        sources = {
            app: read_exact_pins(path)
            for app, path in REQUIREMENTS.items()
        }
        self.assertEqual(find_conflicts(sources), [])

    def test_flask_et_waitress_epingles_pour_chaque_app(self):
        """Flask et Waitress sont communs aux cinq apps : le pin doit exister."""
        for app, path in REQUIREMENTS.items():
            pins = read_exact_pins(path)
            for package in ("flask", "waitress"):
                self.assertIn(
                    package, pins,
                    f"{app} doit épingler {package} exactement "
                    f"(directement ou via un fichier de contraintes)",
                )

    def test_requests_installe_pour_les_cinq_apps_oidc(self):
        """Le socle OIDC commun importe requests : chaque image doit l'installer."""
        for app, path in REQUIREMENTS.items():
            lignes = [
                raw.split("#", 1)[0].strip()
                for raw in path.read_text(encoding="utf-8").splitlines()
            ]
            noms = []
            for ligne in lignes:
                if not ligne or ligne.startswith(("-c", "--constraint")):
                    continue
                noms.append(normalize(re.split(r"[<>=!~\s]", ligne, maxsplit=1)[0]))
            self.assertIn(
                "requests",
                noms,
                f"{app} : requests absent de requirements.txt",
            )

    def test_conflit_entre_deux_apps_detecte(self):
        """Deux pins divergents, comme Flask 3.1.1 / 3.1.3, sont signalés."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").mkdir()
            (root / "b").mkdir()
            (root / "a" / "requirements.txt").write_text(
                "flask==3.1.1\n", encoding="utf-8"
            )
            (root / "b" / "requirements.txt").write_text(
                "flask==3.1.3\n", encoding="utf-8"
            )
            sources = {
                "a": read_exact_pins(root / "a" / "requirements.txt"),
                "b": read_exact_pins(root / "b" / "requirements.txt"),
            }

            conflicts = find_conflicts(sources)

            self.assertEqual(len(conflicts), 1)
            self.assertIn("flask", conflicts[0])
            self.assertIn("3.1.1", conflicts[0])
            self.assertIn("3.1.3", conflicts[0])

    def test_fichier_de_contraintes_resolu_relativement(self):
        """Un requirements qui inclut ``-c ../constraints.txt`` hérite du pin."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app"
            app.mkdir()
            constraints = root / "constraints.txt"
            constraints.write_text("flask==3.1.3\n", encoding="utf-8")
            requirements = app / "requirements.txt"
            requirements.write_text(
                "-c ../constraints.txt\nflask\n", encoding="utf-8"
            )

            pins = read_exact_pins(requirements)

            self.assertEqual(pins["flask"], [("3.1.3", constraints.resolve())])


if __name__ == "__main__":
    unittest.main()
