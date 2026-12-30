"""Tests : robustesse du catalogue logiciels (erreurs propres, anti-doublon).

Routes admin ``/admin/logiciels/...`` : un logiciel ou une version inexistante
renvoie un message clair, jamais une erreur 500 ni un faux succes. Les
formulaires portent un jeton de soumission a usage unique et desactivent leur
bouton pendant l'envoi pour eviter les doubles clics.
"""

import os
import re
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-logiciels-robustesse-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "logiciels-robustesse-tests"
ADMIN_PASSWORD = "logiciels-robustesse-password"
os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import reset_temp_db  # noqa: E402
from app import app, get_db, init_db  # noqa: E402


class LogicielsRobustesseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True, CSRF_ENABLED=False)

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db, seed_password=ADMIN_PASSWORD)
        self.client = app.test_client()
        response = self.client.post(
            "/admin/login",
            data={
                "username": "admin",
                "password": ADMIN_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            db = get_db()
            self.logiciel_id = db.execute(
                "INSERT INTO logiciels (nom, categorie) VALUES (?, ?)",
                ("AlphaTest", "Bureautique"),
            ).lastrowid
            db.commit()

    def _compte(self, table, colonne, valeur):
        with app.app_context():
            db = get_db()
            return db.execute(
                f"SELECT COUNT(*) AS c FROM {table} WHERE {colonne} = ?",
                (valeur,),
            ).fetchone()["c"]

    def _post(self, url, data, **kwargs):
        return self.client.post(url, data=data, **kwargs)

    def _post_message(self, url, data):
        response = self._post(url, data, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    # ── Existence / erreurs claires ──────────────────────────────────────────

    def test_version_sur_logiciel_inexistant_message_clair_sans_500(self):
        html = self._post_message(
            "/admin/logiciels/999999/versions/add",
            {"numero_version": "1.0", "_submission_token": "jeton-version-1"},
        )

        self.assertIn("Logiciel introuvable.", html)
        self.assertNotIn("IntegrityError", html)
        self.assertNotIn("FOREIGN KEY", html)
        self.assertEqual(self._compte("logiciel_versions", "logiciel_id", 999999), 0)

    def test_edition_logiciel_inexistant_message_clair(self):
        html = self._post_message(
            "/admin/logiciels/999999/edit",
            {"nom": "Fantome", "actif": "1", "_submission_token": "jeton-edit-1"},
        )

        self.assertIn("Logiciel introuvable.", html)
        self.assertEqual(self._compte("logiciels", "nom", "Fantome"), 0)

    def test_suppression_logiciel_inexistant_message_clair(self):
        html = self._post_message(
            "/admin/logiciels/999999/delete",
            {"_submission_token": "jeton-delete-1"},
        )

        self.assertIn("Logiciel introuvable.", html)

    def test_master_inexistant_message_clair(self):
        response = self.client.get("/master/999999", follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Master inventorie introuvable", response.get_data(as_text=True))

    def test_suppressions_inexistantes_message_clair(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO logiciel_versions (logiciel_id, numero_version) "
                "VALUES (?, '1.0')",
                (self.logiciel_id,),
            )
            db.execute(
                "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, 'Plugin A')",
                (self.logiciel_id,),
            )
            db.execute(
                "INSERT INTO logiciel_aliases "
                "(logiciel_id, alias_nom, alias_norm) VALUES (?, 'Alpha', 'alpha')",
                (self.logiciel_id,),
            )
            db.commit()

        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/versions/999999/delete",
            {"_submission_token": "jeton-suppr-version"},
        )
        self.assertIn("Version introuvable.", html)
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/plugins/999999/delete",
            {"_submission_token": "jeton-suppr-plugin"},
        )
        self.assertIn("Plugin introuvable.", html)
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/aliases/999999/delete",
            {"_submission_token": "jeton-suppr-alias"},
        )
        self.assertIn("Alias introuvable.", html)
        self.assertEqual(self._compte("logiciel_versions", "logiciel_id", self.logiciel_id), 1)
        self.assertEqual(self._compte("logiciel_plugins", "logiciel_id", self.logiciel_id), 1)
        self.assertEqual(self._compte("logiciel_aliases", "logiciel_id", self.logiciel_id), 1)

    # ── Doubles soumissions et doublons ──────────────────────────────────────

    def test_ajout_logiciel_double_clic_meme_jeton_une_seule_ligne(self):
        donnees = {"nom": "UniqueTest", "_submission_token": "jeton-ajout-logiciel"}
        self._post("/admin/logiciels/add", donnees)
        html = self._post_message("/admin/logiciels/add", donnees)

        self.assertIn("Ce formulaire a déjà été envoyé.", html)
        self.assertEqual(self._compte("logiciels", "nom", "UniqueTest"), 1)

    def test_ajout_logiciel_doublon_nom_refuse_proprement(self):
        html = self._post_message(
            "/admin/logiciels/add",
            {"nom": "AlphaTest", "_submission_token": "jeton-doublon-nom"},
        )

        self.assertIn("Ce nom de logiciel existe déjà.", html)
        self.assertEqual(self._compte("logiciels", "nom", "AlphaTest"), 1)
        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT COUNT(*) AS c FROM logiciels WHERE nom = 'AlphaTest'"
                ).fetchone()["c"],
                1,
            )

    def test_ajout_logiciel_refuse_si_le_nom_est_deja_un_alias(self):
        with app.app_context():
            vid = get_db().execute(
                "SELECT id FROM logiciels WHERE nom = 'VLC media player'"
            ).fetchone()["id"]
        html = self._post_message(
            f"/admin/logiciels/{vid}/aliases/add", {"alias_nom": "VLC"}
        )
        self.assertIn("Alias « VLC » ajouté.", html)

        html = self._post_message(
            "/admin/logiciels/add",
            {"nom": "VLC", "_submission_token": "jeton-alias-nom"},
        )
        self.assertIn("Ce nom de logiciel existe déjà.", html)
        self.assertEqual(self._compte("logiciels", "nom", "VLC"), 0)

    def test_edition_logiciel_refusee_si_le_nom_est_un_alias(self):
        with app.app_context():
            db = get_db()
            autre_id = db.execute(
                "INSERT INTO logiciels (nom) VALUES ('BetaTest')"
            ).lastrowid
            db.execute(
                "INSERT INTO logiciel_aliases (logiciel_id, alias_nom, alias_norm) "
                "VALUES (?, 'Mozilla Firefox', 'firefox')",
                (self.logiciel_id,),
            )
            db.commit()
        html = self._post_message(
            f"/admin/logiciels/{autre_id}/edit",
            {
                "nom": "Firefox",
                "actif": "1",
                "_submission_token": "jeton-edit-alias",
            },
        )
        self.assertIn("Ce nom de logiciel existe déjà.", html)
        with app.app_context():
            nom = get_db().execute(
                "SELECT nom FROM logiciels WHERE id = ?", (autre_id,)
            ).fetchone()["nom"]
        self.assertEqual(nom, "BetaTest")

    def test_alias_refuse_si_deja_utilise_par_un_autre_logiciel(self):
        with app.app_context():
            db = get_db()
            autre_id = db.execute(
                "INSERT INTO logiciels (nom) VALUES ('BetaTest')"
            ).lastrowid
            db.commit()
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/aliases/add",
            {"alias_nom": "Outils Partagés"},
        )
        self.assertIn("Alias « Outils Partagés » ajouté.", html)

        html = self._post_message(
            f"/admin/logiciels/{autre_id}/aliases/add",
            {"alias_nom": "outils-partages"},
        )
        self.assertIn(
            "Cet alias est déjà utilisé par le logiciel « AlphaTest ».", html
        )
        self.assertEqual(self._compte("logiciel_aliases", "logiciel_id", autre_id), 0)

        # Un alias ne peut pas non plus reprendre le nom d'un autre logiciel.
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/aliases/add",
            {"alias_nom": "7 zip"},
        )
        self.assertIn(
            "Cet alias est déjà utilisé par le logiciel « 7-Zip ».", html
        )

    def test_ajout_version_double_clic_meme_jeton_une_seule_version(self):
        donnees = {
            "numero_version": "3.2.0",
            "_submission_token": "jeton-ajout-version",
        }
        self._post(f"/admin/logiciels/{self.logiciel_id}/versions/add", donnees)
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/versions/add", donnees
        )

        self.assertIn("Ce formulaire a déjà été envoyé.", html)
        self.assertEqual(
            self._compte("logiciel_versions", "logiciel_id", self.logiciel_id), 1
        )

    def test_ajout_version_doublon_numero_refuse(self):
        self._post(
            f"/admin/logiciels/{self.logiciel_id}/versions/add",
            {"numero_version": "4.0", "_submission_token": "jeton-v1"},
        )
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/versions/add",
            {"numero_version": "4.0", "_submission_token": "jeton-v2"},
        )

        self.assertIn("Cette version existe déjà pour ce logiciel.", html)
        self.assertEqual(
            self._compte("logiciel_versions", "logiciel_id", self.logiciel_id), 1
        )

    def test_ajout_plugin_double_et_doublon(self):
        donnees = {"nom": "PluginX", "_submission_token": "jeton-plugin-1"}
        self._post(f"/admin/logiciels/{self.logiciel_id}/plugins/add", donnees)
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/plugins/add", donnees
        )
        self.assertIn("Ce formulaire a déjà été envoyé.", html)
        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/plugins/add",
            {"nom": "plugInX", "_submission_token": "jeton-plugin-2"},
        )
        self.assertIn("Ce plugin existe déjà pour ce logiciel.", html)
        self.assertEqual(
            self._compte("logiciel_plugins", "logiciel_id", self.logiciel_id), 1
        )

    def test_edition_doublon_nom_refusee_sans_rollback_casse(self):
        with app.app_context():
            db = get_db()
            autre_id = db.execute(
                "INSERT INTO logiciels (nom) VALUES ('BetaTest')"
            ).lastrowid
            db.commit()

        html = self._post_message(
            f"/admin/logiciels/{self.logiciel_id}/edit",
            {"nom": "BetaTest", "actif": "1", "_submission_token": "jeton-edit-doublon"},
        )

        self.assertIn("Ce nom de logiciel existe déjà.", html)
        with app.app_context():
            db = get_db()
            noms = {
                row["id"]: row["nom"]
                for row in db.execute("SELECT id, nom FROM logiciels").fetchall()
            }
        self.assertEqual(noms[self.logiciel_id], "AlphaTest")
        self.assertEqual(noms[autre_id], "BetaTest")

    # ── Formulaire et retour arriere ─────────────────────────────────────────

    def test_formulaires_ont_un_jeton_unique_et_desactivent_le_bouton(self):
        html = self.client.get("/admin/logiciels").get_data(as_text=True)
        formulaires = re.findall(r'<form method="POST".*?</form>', html, re.S)
        self.assertGreaterEqual(len(formulaires), 6)
        jetons = []
        for formulaire in formulaires:
            self.assertIn('name="_submission_token"', formulaire)
            jetons.append(
                re.search(
                    r'name="_submission_token" value="([^"]+)"', formulaire
                ).group(1)
            )
        self.assertEqual(len(jetons), len(set(jetons)))
        self.assertIn("form.dataset.submitting", html)
        self.assertIn("addEventListener('pageshow'", html)

    def test_retour_arriere_reenvoi_meme_jeton_sans_doublon(self):
        donnees = {"nom": "RetourTest", "_submission_token": "jeton-retour"}
        premiere = self._post("/admin/logiciels/add", donnees)
        self.assertEqual(premiere.status_code, 302)
        self.assertEqual(self._compte("logiciels", "nom", "RetourTest"), 1)

        # Rechargement / bouton Precedent qui renvoie le formulaire : le meme
        # jeton est refuse proprement et la page de catalogue reste lisible.
        seconde = self._post("/admin/logiciels/add", donnees, follow_redirects=True)
        self.assertEqual(seconde.status_code, 200)
        self.assertIn("Catalogue logiciels", seconde.get_data(as_text=True))
        self.assertIn("Ce formulaire a déjà été envoyé.", seconde.get_data(as_text=True))
        self.assertEqual(self._compte("logiciels", "nom", "RetourTest"), 1)

    # ── JSON malforme / identifiants invalides ───────────────────────────────

    def test_json_malforme_api_renvoie_400_francais_sans_trace(self):
        for url in ("/api/flag", "/api/compare"):
            with self.subTest(url=url):
                response = self._post(
                    url,
                    data="{bad",
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)
                payload = response.get_json()
                self.assertIsInstance(payload, dict)
                self.assertIn("error", payload)
                self.assertNotIn("Traceback", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
