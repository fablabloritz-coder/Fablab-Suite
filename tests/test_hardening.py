"""Tests du durcissement commun (mission 16).

Trois règles vérifiées ici :

- le mode debug Flask est coupé sans ``FLASK_DEBUG=1``, dans les cinq app.py ;
- la limitation de connexion est la même partout : 5 échecs par IP sur
  15 minutes, et FabInventory lit les valeurs de ``fabsuite_core.auth`` ;
- le cookie de session passe en ``Secure`` derrière un proxy TLS de confiance,
  sans réglage ``COOKIE_SECURE``.

Les tests de debug et de fenêtre échouent sur le code d'avant la mission :
défaut ``1`` pour Fabtrack et FabBoard, fenêtre de 60 secondes dans le noyau,
valeurs recopiées dans FabInventory. Le cookie ``Secure``, déjà livré sur
``beta`` par les missions TLS, reste couvert par ``tests/test_auth_sessions``.
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
FABHOME = os.path.join(ROOT, "FabHome")
sys.path.insert(0, FABHOME)
try:
    from fabsuite_core.auth import (  # noqa: E402
        LOGIN_MAX_FAILURES,
        LOGIN_WINDOW_MINUTES,
        LOGIN_WINDOW_SECONDS,
        _clear_login_failures,
        init_admin_auth,
    )
finally:
    try:
        sys.path.remove(FABHOME)
    except ValueError:
        pass

from flask import Flask  # noqa: E402

APP_FILES = {
    "FabHome": ROOT / "FabHome" / "app.py",
    "Fabtrack": ROOT / "Fabtrack" / "app.py",
    "FabBoard": ROOT / "FabBoard" / "app.py",
    "PretGo": ROOT / "PretGo" / "app.py",
    "FabInventory": ROOT / "FabInventory" / "FabInventory" / "app.py",
}

CONFIG_COPIES = [
    ROOT / "FabHome" / "fabsuite_core" / "config.py",
    ROOT / "Fabtrack" / "fabsuite_core" / "config.py",
    ROOT / "FabBoard" / "fabsuite_core" / "config.py",
    ROOT / "PretGo" / "fabsuite_core" / "config.py",
    ROOT / "FabInventory" / "FabInventory" / "fabsuite_core" / "config.py",
]


def _load_config(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DebugDefaultTests(unittest.TestCase):
    def test_chaque_app_utilise_le_defaut_coupe(self):
        for app_name, path in APP_FILES.items():
            with self.subTest(app=app_name):
                source = path.read_text(encoding="utf-8")
                main_block = source.rsplit("if __name__", 1)[-1]
                self.assertIn("debug_enabled()", main_block)
                self.assertNotRegex(main_block, r"FLASK_DEBUG['\"],\s*['\"]1")
                self.assertNotRegex(main_block, r"debug\s*=\s*os\.environ")
                # FabInventory lisait `DEBUG` : ce nom n'active plus le debug.
                self.assertNotIn('os.environ.get("DEBUG", "0")', source)

    def test_variable_absente_ou_autre_valeur_coupe_le_debug(self):
        for index, path in enumerate(CONFIG_COPIES):
            with self.subTest(copy=str(path)):
                module = _load_config(path, f"fabsuite_config_{index}")
                self.assertFalse(module.debug_enabled({}))
                self.assertFalse(module.debug_enabled({"FLASK_DEBUG": "0"}))
                self.assertFalse(module.debug_enabled({"FLASK_DEBUG": "true"}))
                self.assertFalse(module.debug_enabled({"FLASK_DEBUG": "yes"}))

    def test_flask_debug_1_active_encore_le_debug(self):
        for index, path in enumerate(CONFIG_COPIES):
            with self.subTest(copy=str(path)):
                module = _load_config(path, f"fabsuite_config_on_{index}")
                self.assertTrue(module.debug_enabled({"FLASK_DEBUG": "1"}))


class LoginRuleTests(unittest.TestCase):
    def test_regle_unique_cinq_echecs_sur_quinze_minutes(self):
        self.assertEqual(LOGIN_MAX_FAILURES, 5)
        self.assertEqual(LOGIN_WINDOW_SECONDS, 15 * 60)
        self.assertEqual(LOGIN_WINDOW_MINUTES, 15)

    def test_fabinventory_config_runtime(self):
        """L'application importée porte bien la règle du noyau, pas un littéral."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = os.environ.copy()
        env.update(
            {
                "DB_PATH": os.path.join(tmp.name, "test.db"),
                "UPLOAD_FOLDER": os.path.join(tmp.name, "uploads"),
                "SECRET_KEY": "hardening-runtime-secret-0123456789",
                "ADMIN_PASSWORD": "hardening-runtime-password",
            }
        )
        code = (
            "from app import app\n"
            "print(app.config['LOGIN_MAX_ATTEMPTS'], "
            "app.config['LOGIN_WINDOW_SECONDS'], "
            "app.config['LOGIN_LOCKOUT_SECONDS'])\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT / "FabInventory" / "FabInventory",
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-800:])
        values = tuple(
            int(value) for value in result.stdout.strip().splitlines()[-1].split()
        )
        self.assertEqual(
            values,
            (LOGIN_MAX_FAILURES, LOGIN_WINDOW_SECONDS, LOGIN_WINDOW_SECONDS),
        )

    def test_fabinventory_lit_les_valeurs_du_noyau(self):
        source = APP_FILES["FabInventory"].read_text(encoding="utf-8")
        self.assertIn(
            'app.config["LOGIN_MAX_ATTEMPTS"] = LOGIN_MAX_FAILURES', source
        )
        self.assertIn(
            'app.config["LOGIN_WINDOW_SECONDS"] = LOGIN_WINDOW_SECONDS', source
        )
        self.assertIn(
            'app.config["LOGIN_LOCKOUT_SECONDS"] = LOGIN_WINDOW_SECONDS', source
        )
        self.assertNotRegex(source, r"LOGIN_WINDOW_SECONDS\"\]\s*=\s*15\s*\*\s*60")


class LoginWindowBehaviourTests(unittest.TestCase):
    """La fenêtre de 15 minutes tient même quand l'ancienne (60 s) est passée."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.app = Flask(__name__)
        self.app.secret_key = "hardening-test-secret-0123456789abcdef"
        self.app.config["TESTING"] = True
        init_admin_auth(self.app, data_dir=self._tmp.name, app_name="hardening")
        self.client = self.app.test_client()
        self.ip = "198.51.100.77"
        _clear_login_failures(self.ip)

    def _post(self, password="faux-mot-de-passe"):
        return self.client.post(
            "/admin/login",
            data={"username": "admin", "password": password},
            environ_overrides={"REMOTE_ADDR": self.ip},
        )

    def test_sixieme_tentative_bloquee_encore_apres_une_minute(self):
        base = time.monotonic()
        for _ in range(5):
            self.assertEqual(self._post().status_code, 200)

        # Sur l'ancienne fenêtre de 60 secondes, le bon mot de passe passait.
        with patch("fabsuite_core.auth.time.monotonic", return_value=base + 61):
            blocked = self._post("1234")
            self.assertEqual(blocked.status_code, 200)
            self.assertIn(b"Trop de tentatives", blocked.data)

        with patch("fabsuite_core.auth.time.monotonic", return_value=base + 901):
            self.assertEqual(self._post("1234").status_code, 302)


if __name__ == "__main__":
    unittest.main()
