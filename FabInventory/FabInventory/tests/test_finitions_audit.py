"""Tests des finitions d'audit FabInventory : nom courant de l'Annuaire.

FI-1 : les demandes gardent le nom figé de `prof_tokens`, mais les écrans
admin et l'export imprimable affichent aussi le nom courant trouvé par
courriel dans l'Annuaire FabHome, en lecture seule.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-finitions-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import generate_password_hash  # noqa: E402

from tests.support import reset_temp_db  # noqa: E402
import annuaire_noms  # noqa: E402
import app as app_module  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)

ADMIN_USER = "admin-test"
ADMIN_PASSWORD = "admin-pass"


class AnnuaireNomsTests(unittest.TestCase):
    def test_lit_le_nom_courant_par_courriel_sans_tenir_compte_de_la_casse(self):
        appels = []

        def transport(url, headers, timeout):
            appels.append((url, headers, timeout))
            return 200, {
                "humains": [
                    {"prenom": "Paul", "nom": "Martin",
                     "courriel": "Paul.Martin@Example.FR"},
                    {"prenom": "Autre", "nom": "Fiche",
                     "courriel": "autre@example.fr"},
                    {"prenom": "Sans", "nom": "Courriel", "courriel": ""},
                ]
            }, ""

        noms = annuaire_noms.noms_courants_par_email(
            {"paul.martin@example.fr", "absent@example.fr"},
            env={"FABHOME_URL": "http://fabhome.test/",
                 "PRETGO_API_TOKEN": "jeton-test"},
            transport=transport,
        )
        self.assertEqual(noms, {"paul.martin@example.fr": "Paul Martin"})
        self.assertEqual(len(appels), 1)
        url, headers, _timeout = appels[0]
        self.assertEqual(url, "http://fabhome.test/api/annuaire/humains")
        self.assertEqual(headers["X-FabSuite-Token"], "jeton-test")

    def test_sans_jeton_ne_contacte_pas_fabhome(self):
        def transport(*_args):
            raise AssertionError("transport appelé sans jeton")

        noms = annuaire_noms.noms_courants_par_email(
            {"paul@example.fr"},
            env={"FABHOME_URL": "http://fabhome.test"},
            transport=transport,
        )
        self.assertEqual(noms, {})

    def test_reponse_en_erreur_ou_illisible_reste_sans_nom_courant(self):
        def erreur(url, headers, timeout):
            return 503, None, "HTTP 503"

        def illisible(url, headers, timeout):
            return 200, ["pas", "un", "objet"], ""

        env = {"FABHOME_URL": "http://fabhome.test", "PRETGO_API_TOKEN": "j"}
        self.assertEqual(annuaire_noms.noms_courants_par_email(
            {"paul@example.fr"}, env=env, transport=erreur), {})
        self.assertEqual(annuaire_noms.noms_courants_par_email(
            {"paul@example.fr"}, env=env, transport=illisible), {})

    def test_base_deduite_de_la_redirection_oidc_fabhome(self):
        vus = []

        def transport(url, headers, timeout):
            vus.append(url)
            return 200, {"humains": []}, ""

        annuaire_noms.noms_courants_par_email(
            {"paul@example.fr"},
            env={"FABHOME_OIDC_REDIRECT_URL":
                 "https://fabhome.exemple.fr/oidc/callback?x=1",
                 "PRETGO_API_TOKEN": "j"},
            transport=transport,
        )
        self.assertEqual(vus, ["https://fabhome.exemple.fr/api/annuaire/humains"])


class DemandesNomCourantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, 'admin')",
                (ADMIN_USER, generate_password_hash(ADMIN_PASSWORD)),
            )
            db.execute(
                "INSERT INTO prof_tokens (email, nom, token) VALUES (?, ?, ?)",
                ("paul.martin@example.fr", "Ancien Nom", "jeton-prof"),
            )
            db.execute(
                "INSERT INTO logiciels (nom, actif) VALUES (?, 1)",
                ("Logiciel Test",),
            )
            db.execute(
                "INSERT INTO demandes (prof_token_id, logiciel_id, statut) "
                "VALUES (1, 1, 'Validé')"
            )
            db.commit()
        self.client = app.test_client()

    def _login_admin(self):
        response = self.client.post(
            "/admin/login",
            data={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)

    def test_les_ecrans_affichent_ancien_nom_et_nom_courant(self):
        self._login_admin()
        with mock.patch.object(
            app_module, "noms_courants_par_email",
            return_value={"paul.martin@example.fr": "Paul Martin"},
        ) as lookup:
            for chemin in ("/admin/demandes", "/admin/", "/admin/export-pdf"):
                page = self.client.get(chemin)
                self.assertEqual(page.status_code, 200, chemin)
                texte = page.get_data(as_text=True)
                self.assertIn("Ancien Nom", texte, chemin)
                self.assertIn("Paul Martin", texte, chemin)
            self.assertGreaterEqual(lookup.call_count, 3)

    def test_sans_nom_courant_le_nom_fige_reste_affiche(self):
        self._login_admin()
        with mock.patch.object(
            app_module, "noms_courants_par_email", return_value={}
        ):
            page = self.client.get("/admin/demandes")
            texte = page.get_data(as_text=True)
        self.assertIn("Ancien Nom", texte)
        self.assertNotIn("Annuaire :", texte)

    def test_la_table_historique_n_est_pas_modifiee(self):
        self._login_admin()
        with mock.patch.object(
            app_module, "noms_courants_par_email",
            return_value={"paul.martin@example.fr": "Paul Martin"},
        ):
            self.client.get("/admin/demandes")
        with app.app_context():
            row = get_db().execute(
                "SELECT nom, email FROM prof_tokens WHERE id = 1"
            ).fetchone()
        self.assertEqual(row["nom"], "Ancien Nom")
        self.assertEqual(row["email"], "paul.martin@example.fr")


if __name__ == "__main__":
    unittest.main()
