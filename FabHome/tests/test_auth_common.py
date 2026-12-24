"""Contrat d'authentification administrateur commun à la suite.

Vérifie que les quatre applications qui embarquent ``fabsuite_core`` utilisent
le même module, le même compte de secours configuré (jamais 1234 par défaut)
et que chaque application isole son cookie de session.

Exécution (depuis FabHome/, ou via la découverte de sa suite) :
    python3 -m unittest discover -s tests -p 'test_auth_common.py' -v
"""

import hashlib
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from flask import Flask, jsonify
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parents[2]
APPS = ("Fabtrack", "FabBoard", "PretGo", "FabHome")
TEST_PASSWORD = "Test-Local-2026!"

from fabsuite_core.auth import (  # noqa: E402
    AUTH_FILENAME,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    AdminAuth,
    admin_required,
    init_admin_auth,
)


def _make_app(
    tmpdir,
    app_name="testapp",
    login_redirect="/",
    base_secret="test-secret-key",
    password=TEST_PASSWORD,
):
    app = Flask(__name__)
    app.secret_key = base_secret
    app.config["TESTING"] = True

    @app.route("/")
    def home():
        return "home"

    @app.route("/admin/only")
    @admin_required
    def only():
        return "admin-ok"

    @app.route("/api/admin")
    @admin_required
    def api_only():
        return jsonify(ok=True)

    init_admin_auth(
        app,
        data_dir=tmpdir,
        app_name=app_name,
        brand="Test",
        login_redirect=login_redirect,
    )
    if password:
        # Compte de secours réglé par le lanceur, comme en production.
        ok, message = app.extensions["fabsuite_auth"].reset_password(password)
        if not ok:
            raise RuntimeError(message)
    return app


class CoreAuthCopiesTests(unittest.TestCase):
    def test_les_copies_de_auth_sont_identiques(self):
        reference = hashlib.sha256(
            (ROOT / APPS[0] / "fabsuite_core" / "auth.py").read_bytes()
        ).hexdigest()
        for app in APPS[1:]:
            with self.subTest(app=app):
                digest = hashlib.sha256(
                    (ROOT / app / "fabsuite_core" / "auth.py").read_bytes()
                ).hexdigest()
                self.assertEqual(
                    digest, reference, f"{app}/fabsuite_core/auth.py diverge"
                )


class AdminAuthStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_dir = self._tmp.name
        self.store = AdminAuth(self.data_dir)

    def tearDown(self):
        self._tmp.cleanup()

    def test_aucun_compte_par_defaut_cree(self):
        self.store.ensure_account()
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        self.assertFalse(os.path.isfile(path))
        self.assertFalse(self.store.configured())
        self.assertFalse(self.store.verify("admin", "1234"))
        self.assertFalse(self.store.must_change_password())
        self.assertEqual(self.store.username(), DEFAULT_ADMIN_USERNAME)

    def test_reset_cree_le_compte_de_secours_avec_mot_de_passe_hache(self):
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["username"], DEFAULT_ADMIN_USERNAME)
        self.assertNotEqual(data["password_hash"], TEST_PASSWORD)
        self.assertFalse(data["must_change_password"])
        self.assertTrue(self.store.verify("admin", TEST_PASSWORD))
        self.assertTrue(self.store.verify("ADMIN", TEST_PASSWORD))
        self.assertFalse(self.store.verify("admin", "1234"))
        self.assertFalse(self.store.verify("autre", TEST_PASSWORD))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_reset_refuse_1234_et_mot_de_passe_faible(self):
        ok, _ = self.store.reset_password(DEFAULT_ADMIN_PASSWORD)
        self.assertFalse(ok)
        ok, _ = self.store.reset_password("abc")
        self.assertFalse(ok)
        self.assertFalse(self.store.configured())

    def test_changement_de_mot_de_passe(self):
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        ok, _ = self.store.change_password("faux", "nouveau-mdp")
        self.assertFalse(ok)
        ok, _ = self.store.change_password(TEST_PASSWORD, "1234")
        self.assertFalse(ok)
        ok, _ = self.store.change_password(TEST_PASSWORD, "abc")
        self.assertFalse(ok)
        ok, message = self.store.change_password(TEST_PASSWORD, "nouveau-mdp")
        self.assertTrue(ok, message)
        self.assertFalse(self.store.must_change_password())
        self.assertFalse(self.store.verify("admin", TEST_PASSWORD))
        self.assertTrue(self.store.verify("admin", "nouveau-mdp"))

    def test_changement_local_efface_le_marqueur_suite(self):
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        data["suite_credential_id"] = "marqueur-commun"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        ok, message = self.store.change_password(TEST_PASSWORD, "nouveau-mdp")
        self.assertTrue(ok, message)
        with open(path, encoding="utf-8") as handle:
            self.assertNotIn("suite_credential_id", json.load(handle))

        data["suite_credential_id"] = "marqueur-commun"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        ok, message = self.store.reset_password("autre-mdp-solide")
        self.assertTrue(ok, message)
        with open(path, encoding="utf-8") as handle:
            self.assertNotIn("suite_credential_id", json.load(handle))

    def test_reprise_d_un_hash_werkzeug_existant(self):
        legacy = generate_password_hash("ancien-mot-de-passe")
        self.store.ensure_account(legacy_hash=legacy, legacy_must_change=False)
        self.assertTrue(self.store.verify("admin", "ancien-mot-de-passe"))
        self.assertFalse(self.store.must_change_password())

    def test_ancien_hash_non_verifiable_ne_retombe_pas_sur_1234(self):
        self.store.ensure_account(
            legacy_hash="a" * 64, legacy_must_change=False
        )
        self.assertFalse(self.store.configured())
        self.assertFalse(self.store.verify("admin", "1234"))
        self.assertFalse(
            os.path.isfile(os.path.join(self.data_dir, AUTH_FILENAME))
        )

    def test_le_compte_existant_n_est_pas_ecrase(self):
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        self.store.change_password(TEST_PASSWORD, "conserve-moi")
        self.store.ensure_account(legacy_hash=generate_password_hash("autre"))
        self.assertTrue(self.store.verify("admin", "conserve-moi"))

    def test_compte_local_1234_legacy_impose_le_changement(self):
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "username": "admin",
                    "password_hash": generate_password_hash("1234"),
                    "must_change_password": False,
                    "session_version": 0,
                },
                handle,
            )
        self.assertTrue(self.store.verify("admin", "1234"))
        self.assertTrue(self.store.must_change_password())

    def test_suppression_a_chaud_ne_recree_pas_de_compte_par_defaut(self):
        ok, message = self.store.reset_password(TEST_PASSWORD)
        self.assertTrue(ok, message)
        os.remove(os.path.join(self.data_dir, AUTH_FILENAME))
        self.assertFalse(self.store.verify("admin", "1234"))
        self.assertFalse(
            os.path.isfile(os.path.join(self.data_dir, AUTH_FILENAME))
        )
        self.assertFalse(self.store.must_change_password())

    def test_fichier_invalide_signale_une_erreur_explicite(self):
        path = os.path.join(self.data_dir, AUTH_FILENAME)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{ pas du json")
        with self.assertRaises(RuntimeError):
            self.store.ensure_account()


class AdminAuthBlueprintTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.app = _make_app(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_compte_de_secours_configure_se_connecte_sans_changement_impose(self):
        client = self.app.test_client()
        page = client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        texte = page.get_data(as_text=True)
        self.assertIn("Keycloak non configuré", texte)
        self.assertIn("mode secours local", texte)
        self.assertIn('name="password"', texte)
        self.assertNotIn("1234", texte)

        login = client.post(
            "/admin/login",
            data={"username": "admin", "password": TEST_PASSWORD},
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/")
        self.assertEqual(client.get("/admin/only").status_code, 200)
        self.assertEqual(client.get("/admin/only").data, b"admin-ok")

        # Le changement de mot de passe reste disponible, sans changement imposé.
        os.environ["FABSUITE_OIDC_ENABLED"] = "1"
        self.addCleanup(os.environ.pop, "FABSUITE_OIDC_ENABLED", None)
        change = client.post(
            "/admin/password",
            data={
                "current_password": TEST_PASSWORD,
                "new_password": "mon-mot-de-passe",
                "confirm_password": "mon-mot-de-passe",
            },
        )
        self.assertEqual(change.status_code, 200)
        self.assertIn("Mot de passe enregistré", change.get_data(as_text=True))
        self.assertEqual(client.get("/admin/only").status_code, 200)
        self.assertTrue(client.get("/admin/only").data == b"admin-ok")

    def test_sans_compte_de_secours_lecrit_limpide_et_pas_de_formulaire(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(tmp, password=None)
            client = app.test_client()
            page = client.get("/admin/login")
            texte = page.get_data(as_text=True)
            self.assertEqual(page.status_code, 200)
            self.assertIn("Keycloak non configuré", texte)
            self.assertIn("Aucun compte de secours local", texte)
            self.assertNotIn("<form", texte)

    def test_compte_local_1234_legacy_impose_le_changement(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, AUTH_FILENAME).write_text(
                json.dumps(
                    {
                        "username": "admin",
                        "password_hash": generate_password_hash("1234"),
                        "must_change_password": False,
                        "session_version": 0,
                    }
                ),
                encoding="utf-8",
            )
            app = _make_app(tmp, password=None)
            client = app.test_client()
            login = client.post(
                "/admin/login",
                data={"username": "admin", "password": "1234"},
            )
            self.assertEqual(login.status_code, 302)
            self.assertIn("/admin/password", login.headers["Location"])
            blocked = client.get("/admin/only")
            self.assertEqual(blocked.status_code, 302)
            self.assertIn("/admin/password", blocked.headers["Location"])

    def test_compte_de_secours_avec_identifiant_personnalise(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / AUTH_FILENAME).write_text(
                json.dumps(
                    {
                        "username": "secours.fablab",
                        "password_hash": generate_password_hash("secret-secours"),
                        "must_change_password": False,
                        "session_version": 1,
                    }
                ),
                encoding="utf-8",
            )
            app = _make_app(tmp, password=None)
            client = app.test_client()

            login = client.post(
                "/admin/login",
                data={"username": "secours.fablab", "password": "secret-secours"},
            )
            self.assertEqual(login.status_code, 302)
            self.assertEqual(client.get("/admin/only").status_code, 200)

            client.get("/admin/logout")
            ancien = client.post(
                "/admin/login",
                data={"username": "admin", "password": "1234"},
            )
            self.assertEqual(ancien.status_code, 200)
            self.assertIn(
                "incorrect", ancien.get_data(as_text=True).lower()
            )

    def test_mauvais_mot_de_passe_refuse(self):
        client = self.app.test_client()
        response = client.post(
            "/admin/login",
            data={"username": "admin", "password": "faux"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "incorrect", response.get_data(as_text=True).lower()
        )
        self.assertEqual(client.get("/admin/only").status_code, 302)

    def test_api_non_connectee_repond_401_json(self):
        client = self.app.test_client()
        response = client.get("/api/admin")
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.get_json())

    def test_deconnexion_ferme_la_session(self):
        client = self.app.test_client()
        client.post(
            "/admin/login",
            data={"username": "admin", "password": TEST_PASSWORD},
        )
        client.get("/admin/logout")
        self.assertEqual(client.get("/admin/only").status_code, 302)

    def test_cookie_isole_par_application(self):
        other_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(other_tmp.cleanup)
        other = _make_app(other_tmp.name, app_name="autre")
        self.assertEqual(
            self.app.config["SESSION_COOKIE_NAME"],
            "fabsuite_testapp_session",
        )
        self.assertEqual(
            other.config["SESSION_COOKIE_NAME"],
            "fabsuite_autre_session",
        )


class SessionIsolationTests(unittest.TestCase):
    """Même secret partagé : un cookie PretGo n'ouvre pas FabInventory."""

    SHARED_SECRET = "secret-partage-suite-0123456789abcdef"

    def setUp(self):
        self._tmp_pretgo = tempfile.TemporaryDirectory()
        self._tmp_fabinventory = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_pretgo.cleanup)
        self.addCleanup(self._tmp_fabinventory.cleanup)
        self.pretgo = _make_app(
            self._tmp_pretgo.name,
            app_name="pretgo",
            base_secret=self.SHARED_SECRET,
        )
        self.fabinventory = _make_app(
            self._tmp_fabinventory.name,
            app_name="fabinventory",
            base_secret=self.SHARED_SECRET,
        )

    def _mint(self, secret, payload):
        probe = Flask("probe")
        probe.secret_key = secret
        serializer = probe.session_interface.get_signing_serializer(probe)
        return serializer.dumps(payload)

    def _send_to_fabinventory(self, value):
        client = self.fabinventory.test_client()
        client.set_cookie("fabsuite_fabinventory_session", value)
        return client.get("/admin/only")

    def test_les_deux_applications_derivent_des_cles_differentes(self):
        self.assertNotEqual(self.pretgo.secret_key, self.fabinventory.secret_key)
        self.assertNotEqual(self.pretgo.secret_key, self.SHARED_SECRET)
        self.assertNotEqual(self.fabinventory.secret_key, self.SHARED_SECRET)

    def test_cookie_pretgo_copie_refuse_par_fabinventory(self):
        pretgo_client = self.pretgo.test_client()
        login = pretgo_client.post(
            "/admin/login", data={"username": "admin", "password": TEST_PASSWORD}
        )
        self.assertEqual(login.status_code, 302)
        stolen = pretgo_client.get_cookie("fabsuite_pretgo_session")
        self.assertIsNotNone(stolen)

        response = self._send_to_fabinventory(stolen.value)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_signe_avec_le_secret_partage_refuse(self):
        value = self._mint(
            self.SHARED_SECRET,
            {
                "admin_logged_in": True,
                "admin_username": "admin",
                "admin_role": "admin",
            },
        )
        response = self._send_to_fabinventory(value)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    def test_cookie_fabinventory_valide_reste_accepte(self):
        value = self._mint(
            self.fabinventory.secret_key,
            {
                "admin_logged_in": True,
                "admin_username": "admin",
                "admin_role": "admin",
                "session_version": self.fabinventory.extensions[
                    "fabsuite_auth"
                ].session_version(),
            },
        )
        response = self._send_to_fabinventory(value)
        self.assertEqual(response.status_code, 200)


class AdminAuthWiringTests(unittest.TestCase):
    def test_chaque_application_initialise_le_compte_admin(self):
        for app in APPS:
            with self.subTest(app=app):
                source = (ROOT / app / "app.py").read_text(encoding="utf-8")
                self.assertIn("init_admin_auth(", source)
                self.assertIn(f"app_name='{app.lower()}'", source)


if __name__ == "__main__":
    unittest.main()
