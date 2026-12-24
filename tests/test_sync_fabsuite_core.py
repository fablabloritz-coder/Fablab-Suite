"""Tests du script de synchronisation des copies de fabsuite_core.

Couvre la copie à jour, l'aperçu sans écriture, la correction d'une
application en retard ou réalignée à version égale, et le refus d'écraser une
divergence inverse (application plus récente, fichier en plus).
"""

from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.sync_fabsuite_core import (  # noqa: E402
    REFERENCE_APP,
    TARGET_APPS,
    main,
    plan_sync,
)


class SyncFabsuiteCoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.reference = self.root / REFERENCE_APP / "fabsuite_core"
        self.reference.mkdir(parents=True)
        self._write(self.reference / "VERSION", "2.0.0\n")
        self._write(self.reference / "module.py", "valeur = 1\n")
        self._write(
            self.reference / "static" / "style.css",
            "body { color: black; }\n",
        )
        for app in TARGET_APPS:
            app_dir = self.root / app
            app_dir.mkdir(parents=True)
            shutil.copytree(self.reference, app_dir / "fabsuite_core")

    @staticmethod
    def _write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    @staticmethod
    def _snapshot_core(core: Path) -> dict[str, bytes]:
        if not core.is_dir():
            return {}
        files = {}
        for path in sorted(core.rglob("*")):
            if path.is_file():
                files[path.relative_to(core).as_posix()] = path.read_bytes()
        return files

    def _snapshot_all(self) -> dict[str, dict[str, bytes]]:
        return {
            app: self._snapshot_core(self.root / app / "fabsuite_core")
            for app in TARGET_APPS
        }

    def _run(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--root", str(self.root), *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def _app_core(self, app: str = "Fabtrack") -> Path:
        return self.root / app / "fabsuite_core"

    def _mettre_fabtrack_en_retard(self) -> None:
        self._write(self.reference / "VERSION", "2.1.0\n")
        self._write(self.reference / "module.py", "valeur = 2\n")
        self._write(self.reference / "nouveau.py", "nouveau = True\n")
        (self._app_core() / "static" / "style.css").unlink()
        # Les autres apps suivent déjà la référence : seule Fabtrack est en retard.
        for app in TARGET_APPS:
            if app == "Fabtrack":
                continue
            other = self.root / app / "fabsuite_core"
            shutil.rmtree(other)
            shutil.copytree(self.reference, other)

    def test_copie_a_jour_aucune_modification(self):
        # Les caches Python sont ignores, comme dans le test de contrat.
        cache = self._app_core("PretGo") / "__pycache__"
        cache.mkdir(parents=True)
        (cache / "module.cpython-312.pyc").write_bytes(b"cache")
        avant = self._snapshot_all()

        plan = plan_sync(self.root)
        self.assertEqual(
            [app.app for app in plan.apps if app.reverse or app.issues],
            [],
        )
        self.assertEqual(plan.reference_label, "FabHome/fabsuite_core")

        code, sortie, erreur = self._run()
        self.assertEqual(code, 0, erreur)
        self.assertIn("Référence : FabHome/fabsuite_core", sortie)
        self.assertIn("[OK] Fabtrack", sortie)
        self.assertIn("[OK] FabInventory/FabInventory", sortie)
        self.assertEqual(self._snapshot_all(), avant)

        code, sortie, erreur = self._run("--apply")
        self.assertEqual(code, 0, erreur)
        self.assertIn("copie à jour", sortie)
        self.assertEqual(self._snapshot_all(), avant)

    def test_apercu_montre_fichier_par_fichier_sans_rien_changer(self):
        self._mettre_fabtrack_en_retard()
        avant = self._snapshot_all()

        code, sortie, erreur = self._run("--check")

        self.assertEqual(code, 0, erreur)
        self.assertIn("[A METTRE A JOUR] Fabtrack", sortie)
        self.assertIn("+ nouveau.py : à copier", sortie)
        self.assertIn("~ module.py : à mettre à jour", sortie)
        self.assertIn("~ VERSION : à mettre à jour", sortie)
        self.assertIn("+ static/style.css : à copier", sortie)
        self.assertEqual(self._snapshot_all(), avant)

    def test_apply_corrige_une_app_en_retard(self):
        self._mettre_fabtrack_en_retard()
        avant = self._snapshot_all()

        code, sortie, erreur = self._run("--apply")

        self.assertEqual(code, 0, erreur)
        self.assertIn("[MIS A JOUR] Fabtrack", sortie)
        self.assertIn("+ nouveau.py : copié", sortie)
        self.assertIn("~ module.py : mis à jour", sortie)
        reference = self._snapshot_core(self.reference)
        self.assertEqual(self._snapshot_core(self._app_core()), reference)
        apres = self._snapshot_all()
        for app in TARGET_APPS:
            if app != "Fabtrack":
                self.assertEqual(apres[app], avant[app], app)

    def test_divergence_inverse_app_plus_recente_signalee_sans_ecrasement(self):
        core = self._app_core()
        self._write(core / "VERSION", "2.2.0\n")
        self._write(core / "module.py", "valeur = 99\n")
        (core / "static" / "style.css").unlink()
        avant = self._snapshot_core(core)

        code, sortie, erreur = self._run("--apply")

        self.assertEqual(code, 2, sortie + erreur)
        self.assertIn("[DIVERGENCE INVERSE] Fabtrack", sortie)
        self.assertIn("module.py", sortie)
        self.assertIn("style.css", sortie)
        self.assertIn("fichier conservé", sortie)
        self.assertIn("non ajouté", sortie)
        self.assertEqual(self._snapshot_core(core), avant)
        self.assertEqual((core / "module.py").read_text(encoding="utf-8"), "valeur = 99\n")
        self.assertFalse((core / "static" / "style.css").exists())

    def test_fichier_en_plus_signale_conserve_et_maj_sure_appliquee(self):
        self._mettre_fabtrack_en_retard()
        extra = self._app_core() / "static" / "extra.txt"
        self._write(extra, "fichier local\n")

        code, sortie, erreur = self._run("--apply")

        self.assertEqual(code, 2, sortie + erreur)
        self.assertIn("[MIS A JOUR + DIVERGENCE INVERSE] Fabtrack", sortie)
        self.assertIn("static/extra.txt", sortie)
        self.assertIn("fichier en plus", sortie)
        self.assertIn("conservé", sortie)
        self.assertEqual(extra.read_text(encoding="utf-8"), "fichier local\n")
        self.assertEqual(
            (self._app_core() / "module.py").read_text(encoding="utf-8"),
            "valeur = 2\n",
        )
        self.assertTrue((self._app_core() / "nouveau.py").is_file())

    def test_reference_modifiee_sans_bump_version_met_l_app_a_jour(self):
        core = self._app_core()
        self._write(self.reference / "module.py", "valeur = 2\n")

        code, sortie, erreur = self._run("--apply")

        self.assertEqual(code, 0, sortie + erreur)
        self.assertIn("[MIS A JOUR] Fabtrack", sortie)
        self.assertIn("module.py", sortie)
        self.assertIn("écart réaligné sur la référence", sortie)
        self.assertEqual(
            (core / "module.py").read_text(encoding="utf-8"),
            "valeur = 2\n",
        )
        self.assertEqual(
            (core / "VERSION").read_text(encoding="utf-8").strip(),
            "2.0.0",
        )

    def test_reference_introuvable_renvoie_erreur(self):
        code, sortie, erreur = self._run(
            "--reference",
            str(self.root / "absente"),
        )
        self.assertEqual(code, 1)
        self.assertEqual(sortie, "")
        self.assertIn("Référence introuvable", erreur)


if __name__ == "__main__":
    unittest.main()
