"""Tests de la clé FLASK_SECRET_KEY persistée dans .env.

Le README générait la clé dans le shell seulement : un relancement par le
lanceur ou le GUI local, qui lit .env, échouait sur FabInventory.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.ensure_secret_key import (  # noqa: E402
    SECRET_ENV_VAR,
    ensure_secret_key,
    existing_secret_key,
)


class EnsureSecretKeyTests(unittest.TestCase):
    def test_genere_une_cle_hexadecimale_dans_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "PRETGO_API_TOKEN=jeton\nFLASK_SECRET_KEY=\n", encoding="utf-8"
            )

            key, created = ensure_secret_key(env_file)

            self.assertTrue(created)
            self.assertRegex(key, r"^[0-9a-f]{64}$")
            contenu = env_file.read_text(encoding="utf-8")
            self.assertIn(f"{SECRET_ENV_VAR}={key}", contenu)
            self.assertIn("PRETGO_API_TOKEN=jeton", contenu)

    def test_conserve_une_cle_existante(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            original = "FLASK_SECRET_KEY=cle-personnalisee\nAUTRE=1\n"
            env_file.write_text(original, encoding="utf-8")

            key, created = ensure_secret_key(env_file)

            self.assertFalse(created)
            self.assertEqual(key, "cle-personnalisee")
            self.assertEqual(env_file.read_text(encoding="utf-8"), original)

    def test_remplace_une_valeur_vide_et_garde_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_bytes(
                b"FLASK_SECRET_KEY=\r\nPRETGO_API_TOKEN=\r\nAUTRE=1\r\n"
            )

            key, created = ensure_secret_key(env_file)

            self.assertTrue(created)
            data = env_file.read_bytes()
            self.assertNotIn(b"\r\r\n", data)
            self.assertIn(f"FLASK_SECRET_KEY={key}".encode(), data)
            self.assertTrue(data.endswith(b"\r\n"))

    def test_une_seule_affectation_est_ecrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "FLASK_SECRET_KEY=\nAUTRE=1\nFLASK_SECRET_KEY=\n", encoding="utf-8"
            )

            key, created = ensure_secret_key(env_file)

            self.assertTrue(created)
            contenu = env_file.read_text(encoding="utf-8")
            affectations = [
                ligne
                for ligne in contenu.splitlines()
                if ligne.startswith(f"{SECRET_ENV_VAR}=")
            ]
            self.assertEqual(affectations, [f"{SECRET_ENV_VAR}={key}"])

    def test_cree_le_fichier_depuis_env_example_si_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            (Path(tmp) / ".env.example").write_text(
                "AUTRE=1\nFLASK_SECRET_KEY=\n", encoding="utf-8"
            )

            key, created = ensure_secret_key(env_file)

            self.assertTrue(created)
            self.assertIn(
                f"{SECRET_ENV_VAR}={key}",
                env_file.read_text(encoding="utf-8"),
            )

    def test_preserve_une_valeur_avec_guillemets(self):
        trouve, valeur = existing_secret_key(
            "export FLASK_SECRET_KEY=\"abc123\"\nFLASK_SECRET_KEY=autre\n"
        )
        self.assertTrue(trouve)
        self.assertEqual(valeur, "abc123")


class GuiLocalSecretTests(unittest.TestCase):
    def test_le_gui_local_initialise_la_cle_avant_compose(self):
        from deploy_core import DeploymentMode, Operation, WorkflowContext, build_workflow

        for operation in (Operation.INSTALL, Operation.UPDATE):
            steps = build_workflow(
                operation, WorkflowContext(mode=DeploymentMode.LOCAL)
            )
            ids = [step.step_id for step in steps]
            self.assertEqual(
                ids[:3], ["local-secret-key", "local-pretgo-token", "local-up"]
            )
            self.assertIn("ensure_secret_key.py", steps[0].command)
            self.assertFalse(steps[0].stop_on_failure)
            self.assertIn("ensure_pretgo_token.py", steps[1].command)


if __name__ == "__main__":
    unittest.main()
