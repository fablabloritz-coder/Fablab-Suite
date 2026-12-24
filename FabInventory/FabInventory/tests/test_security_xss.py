"""Tests du Lot 5 : protections des ecritures admin et rendu sans innerHTML brut."""
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from werkzeug.test import EnvironBuilder

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-lot5-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"
ADMIN_PASSWORD = "security-test-password"
os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import generate_password_hash  # noqa: E402

from tests.support import LOCAL_PASSWORD, login_admin, reset_temp_db, seed_admin  # noqa: E402
from app import (  # noqa: E402
    _load_secret_key,
    app,
    get_db,
    init_db,
)


def _template(name):
    with open(os.path.join(_APP_DIR, "templates", name), encoding="utf-8") as handle:
        return handle.read()


class SecurityXssTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            reset_temp_db(init_db, seed_password=ADMIN_PASSWORD)
        login_admin(self.client)

    def test_les_reponses_portent_les_en_tetes_de_securite(self):
        anonymous = app.test_client()
        # Une reponse normale et une reponse d'erreur suffisent : le hook
        # s'applique globalement, quel que soit le statut.
        for path, expected_status in (
            ("/admin/login", 200),
            ("/api/software", 401),
        ):
            with self.subTest(path=path):
                # Accept-Encoding vérifie aussi que la compression ne perd pas
                # les en-têtes ajoutés par l'autre after_request.
                response = anonymous.get(
                    path, headers={"Accept-Encoding": "gzip"}
                )
                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(
                    response.headers.get("Referrer-Policy"), "same-origin"
                )
                self.assertIn(
                    "frame-ancestors 'none'",
                    response.headers.get("Content-Security-Policy", ""),
                )

    def test_les_pages_admin_exigent_une_session(self):
        anonymous = app.test_client()
        for path in ("/admin/", "/admin/masters", "/admin/settings"):
            response = anonymous.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response.headers["Location"].endswith("/admin/login"))
        self.assertEqual(anonymous.post("/admin/logiciels/1/delete").status_code, 302)
        self.assertEqual(
            anonymous.patch("/api/admin/demandes/1", json={"statut": "Validé"}).status_code,
            401,
        )

    @mock.patch.dict(os.environ, {"FABSUITE_OIDC_ENABLED": "1"})
    def test_mot_de_passe_admin_fourni_par_environnement(self):
        anonymous = app.test_client()
        env_password = ADMIN_PASSWORD
        with app.app_context():
            seed_admin(get_db(), password=env_password)
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": "admin"}
            ).status_code,
            200,
        )
        self.assertEqual(anonymous.get("/admin/").status_code, 302)
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": env_password}
            ).status_code,
            302,
        )

        change = anonymous.post(
            "/admin/settings",
            data={
                "old_password": env_password,
                "new_password": "secret123",
                "confirm_password": "secret123",
            },
        )
        self.assertEqual(change.status_code, 302)

        anonymous.get("/admin/logout")
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": env_password}
            ).status_code,
            200,
        )
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": "secret123"}
            ).status_code,
            302,
        )

    def _reset_seed_avec_mot_de_passe_par_defaut(self):
        """Compte historique encore sur 1234 (empreinte, aucun drapeau)."""
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            with app.app_context():
                db = get_db()
                db.execute("DELETE FROM admin_users")
                db.execute(
                    "INSERT INTO admin_users (username, password_hash, role, is_active) "
                    "VALUES ('admin', ?, 'admin', 1)",
                    (generate_password_hash("1234"),),
                )
                db.commit()

    @mock.patch.dict(os.environ, {"FABSUITE_OIDC_ENABLED": "1"})
    def test_premiere_connexion_admin_1234_impose_le_changement(self):
        self._reset_seed_avec_mot_de_passe_par_defaut()

        # Plus de fichier de mot de passe genere : le defaut est admin / 1234.
        fichier = os.path.join(
            os.path.dirname(os.environ["DB_PATH"]), "admin-initial-password.txt"
        )
        self.assertFalse(os.path.exists(fichier))

        anonymous = app.test_client()
        login = anonymous.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(login.status_code, 302)
        self.assertTrue(login.headers["Location"].endswith("/admin/settings"))

        # Le reste de l'administration reste inaccessible avant le changement.
        forced = anonymous.get("/admin/")
        self.assertEqual(forced.status_code, 302)
        self.assertTrue(forced.headers["Location"].endswith("/admin/settings"))

        change = anonymous.post(
            "/admin/settings",
            data={
                "old_password": "1234",
                "new_password": "secret123",
                "confirm_password": "secret123",
            },
        )
        self.assertEqual(change.status_code, 302)
        self.assertTrue(change.headers["Location"].endswith("/admin/"))
        self.assertEqual(anonymous.get("/admin/").status_code, 200)

        with app.app_context():
            db = get_db()
            flag = db.execute(
                "SELECT value FROM app_meta "
                "WHERE key = 'admin_password_is_default'"
            ).fetchone()
            self.assertIsNone(flag)

        anonymous.get("/admin/logout")
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": "1234"}
            ).status_code,
            200,
        )
        self.assertEqual(
            anonymous.post(
                "/admin/login", data={"username": "admin", "password": "secret123"}
            ).status_code,
            302,
        )

    def test_changement_force_ne_concerne_que_l_admin(self):
        self._reset_seed_avec_mot_de_passe_par_defaut()
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, 'admin')",
                ("tech-force", generate_password_hash("tech-pass")),
            )
            db.commit()

        anonymous = app.test_client()
        login = anonymous.post(
            "/admin/login", data={"username": "tech-force", "password": "tech-pass"}
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/admin/")
        self.assertEqual(anonymous.get("/").status_code, 200)
        self.assertEqual(anonymous.get("/admin/logiciels").status_code, 200)

    def test_autre_admin_ne_libere_pas_le_changement_force(self):
        self._reset_seed_avec_mot_de_passe_par_defaut()
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES (?, ?, 'admin')",
                ("admin-bis", generate_password_hash("admin-bis-pass")),
            )
            db.commit()

        autre = app.test_client()
        login = autre.post(
            "/admin/login",
            data={"username": "admin-bis", "password": "admin-bis-pass"},
        )
        self.assertEqual(login.status_code, 302)
        self.assertEqual(login.headers["Location"], "/admin/")
        self.assertEqual(autre.get("/admin/").status_code, 200)

        change = autre.post(
            "/admin/settings",
            data={
                "old_password": "admin-bis-pass",
                "new_password": "admin-bis-new",
                "confirm_password": "admin-bis-new",
            },
        )
        self.assertEqual(change.status_code, 302)
        self.assertEqual(autre.get("/admin/").status_code, 200)

        with app.app_context():
            flag = get_db().execute(
                "SELECT value FROM app_meta "
                "WHERE key = 'admin_password_is_default'"
            ).fetchone()
            self.assertIsNone(flag)

        defaut = app.test_client()
        forced = defaut.post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(forced.status_code, 302)
        self.assertTrue(forced.headers["Location"].endswith("/admin/settings"))

    def test_base_existante_garde_son_mot_de_passe_sans_1234(self):
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            with app.app_context():
                db = get_db()
                # Etat d'une base existante : compte de secours deja configure,
                # aucun drapeau necessaire.
                db.execute(
                    "UPDATE admin_users SET password_hash = ? WHERE username = 'admin'",
                    (generate_password_hash("ancien-mot-de-passe"),),
                )
                db.execute(
                    "DELETE FROM app_meta WHERE key = 'admin_password_is_default'"
                )
                db.commit()
                init_db()
                self.assertEqual(
                    db.execute(
                        "SELECT COUNT(*) AS c FROM admin_users"
                    ).fetchone()["c"],
                    1,
                )

        anonymous = app.test_client()
        login = anonymous.post(
            "/admin/login",
            data={"username": "admin", "password": "ancien-mot-de-passe"},
        )
        self.assertEqual(login.status_code, 302)
        self.assertFalse(login.headers["Location"].endswith("/admin/settings"))
        refus = app.test_client().post(
            "/admin/login", data={"username": "admin", "password": "1234"}
        )
        self.assertEqual(refus.status_code, 200)

        # Un second demarrage preserve le mot de passe choisi.
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            with app.app_context():
                db = get_db()
                db.execute(
                    "UPDATE admin_users SET password_hash = ? WHERE username = 'admin'",
                    (generate_password_hash("mot-de-passe-choisi"),),
                )
                db.commit()
                init_db()
        apres = app.test_client()
        self.assertEqual(
            apres.post(
                "/admin/login",
                data={"username": "admin", "password": "ancien-mot-de-passe"},
            ).status_code,
            200,
        )
        garde = apres.post(
            "/admin/login",
            data={"username": "admin", "password": "mot-de-passe-choisi"},
        )
        self.assertEqual(garde.status_code, 302)
        self.assertFalse(garde.headers["Location"].endswith("/admin/settings"))

    def test_cle_de_session_aleatoire_est_persistee(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "change-me-in-production"}):
            first = _load_secret_key()
            second = _load_secret_key()
        self.assertEqual(len(first), 64)
        self.assertEqual(first, second)

        with mock.patch.dict(
            os.environ, {"SECRET_KEY": "une-cle-fournie-par-environnement"}
        ):
            self.assertEqual(_load_secret_key(), "une-cle-fournie-par-environnement")

    def test_cle_de_session_trop_courte_ou_faible_est_remplacee(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "tests"}):
            generated = _load_secret_key()
        self.assertEqual(len(generated), 64)

        for weak in (
            "tests",
            "secret",
            "   ",
            "change-me-in-production",
            "x" * 31,
            "a" * 64,
            "abcdefghi" * 7,
            "change-me-in-production-mais-allongee-0123456789",
        ):
            with self.subTest(value=repr(weak)[:24]):
                with mock.patch.dict(os.environ, {"SECRET_KEY": weak}):
                    self.assertEqual(_load_secret_key(), generated)

        strong = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
        with mock.patch.dict(os.environ, {"SECRET_KEY": strong}):
            self.assertEqual(_load_secret_key(), strong)

        # 32 caracteres et exactement 10 caracteres distincts : la limite basse
        # doit rester acceptee, sinon le durcissement deviendrait arbitraire.
        boundary = "abcdefghij" * 3 + "ab"
        self.assertEqual(len(boundary), 32)
        with mock.patch.dict(os.environ, {"SECRET_KEY": boundary}):
            self.assertEqual(_load_secret_key(), boundary)

    def test_les_ecritures_refusent_les_visiteurs_anonymes(self):
        anonymous = app.test_client()
        page_routes = [
            ("/upload", {}),
            ("/master/new", {"pc_name": "PC-ANON"}),
            ("/master/1/edit", {"pc_name": "PC-ANON"}),
            ("/master/1/update", {}),
            ("/master/1/delete", {}),
            ("/master/1/absences", {"followup_id": "1", "status": "intentional"}),
            ("/master/1/roadmap/add", {"software_name": "Anon"}),
            ("/master/1/roadmap/apply-minimal-pack", {}),
            ("/roadmap/minimal-pack/add", {"software_name": "Anon"}),
            ("/roadmap/minimal-pack/1/update", {"software_name": "Anon"}),
            ("/roadmap/minimal-pack/1/delete", {}),
            ("/snapshot/1/delete", {}),
            ("/admin/logiciels/1/delete", {}),
        ]
        for path, data in page_routes:
            with self.subTest(path=path):
                response = anonymous.post(path, data=data)
                self.assertEqual(response.status_code, 302, path)
                self.assertTrue(
                    response.headers["Location"].endswith("/admin/login"), path
                )

        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM masters").fetchone()["c"], 0
            )
            self.assertEqual(
                db.execute("SELECT COUNT(*) AS c FROM roadmap_minimal_pack").fetchone()["c"],
                0,
            )

        for method, path, payload in (
            ("post", "/api/flag", {"master_id": 1, "name": "Firefox"}),
            ("patch", "/api/admin/demandes/1", {"statut": "Validé"}),
        ):
            with self.subTest(path=path):
                response = getattr(anonymous, method)(path, json=payload)
                self.assertEqual(response.status_code, 401, path)
                self.assertEqual(
                    response.get_json()["error"], "Authentification admin requise"
                )

    def test_api_compare_et_portail_prof_sont_fermes_aux_anonymes(self):
        anonymous = app.test_client()

        comparison = anonymous.post("/api/compare", json={})
        self.assertEqual(comparison.status_code, 401)
        self.assertEqual(
            comparison.get_json()["error"], "Authentification admin requise"
        )
        for method, path in (
            ("get", "/prof/token-inconnu"),
            ("post", "/api/prof/token-inconnu/demandes"),
        ):
            with self.subTest(path=path):
                response = getattr(anonymous, method)(path, json={})
                self.assertEqual(response.status_code, 404)

    def test_confirmations_ne_mettent_pas_de_donnees_dans_le_js(self):
        for name in (
            "master.html",
            "minimal_pack.html",
            "roadmap_master.html",
            "admin/logiciels.html",
        ):
            source = _template(name)
            with self.subTest(template=name):
                self.assertNotRegex(source, r"onsubmit=\"[^\"]*\{\{")
                self.assertIn("confirm(this.dataset.confirm)", source)

    def test_confirmation_master_echappe_le_nom_du_poste(self):
        with app.app_context():
            db = get_db()
            master_id = db.execute(
                "INSERT INTO masters (pc_name, pc_name_key, workflow_type) "
                "VALUES (?, ?, 'inventory')",
                ("');alert(1);//", "');alert(1);//"),
            ).lastrowid
            db.commit()

        html = self.client.get(f"/master/{master_id}").get_data(as_text=True)
        self.assertIn("onsubmit=\"return confirm(this.dataset.confirm)\"", html)
        self.assertIn("&#39;);alert(1);//", html)
        self.assertNotIn("confirm('Supprimer le master", html)

    def test_master_echappe_date_source_et_categorie(self):
        source = _template("master.html")
        self.assertIn("+esc(s.d)+", source)
        self.assertIn("+esc(s.src)+", source)
        self.assertIn("+esc(swCategory)+", source)
        self.assertIn("data-action=\"important\"", source)
        self.assertNotIn("onchange=\"flagSw", source)
        self.assertNotIn("onchange=\"noteSw", source)

    def test_compare_echappe_les_libelles_des_cartes(self):
        source = _template("compare.html")
        self.assertIn("esc(String(value))", source)
        self.assertIn("esc(label)", source)

    def test_wiki_admin_et_upload_echappent_les_donnees_utilisateur(self):
        wiki = _template("admin/wiki.html")
        self.assertIn("{{ guide.guide_markdown if guide else '' }}", wiki)
        self.assertNotIn("|safe", wiki)
        self.assertIn("escHtml(f.name)", _template("upload.html"))
        self.assertFalse(
            os.path.exists(os.path.join(_APP_DIR, "templates", "prof", "guide.html"))
        )

    def test_routes_retirees_repondent_proprement(self):
        for chemin in (
            "/admin/profs",
            "/prof/jeton",
            "/personnes/ajouter",
            "/personnes/modifier/1",
        ):
            with self.subTest(chemin=chemin):
                reponse = self.client.get(chemin)
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(";")[0], "text/html"
                )
                texte = reponse.get_data(as_text=True)
                self.assertNotIn("Traceback", texte)
                self.assertNotIn('{"error"', texte)

        for methode, chemin in (
            ("get", "/api/missions"),
            ("post", "/api/referents"),
            ("post", "/api/preparateurs"),
            ("post", "/api/import/classes"),
            ("post", "/api/template/referents"),
        ):
            with self.subTest(chemin=chemin):
                reponse = getattr(self.client, methode)(chemin, json={})
                self.assertEqual(reponse.status_code, 404)
                self.assertEqual(
                    reponse.content_type.split(";")[0], "application/json"
                )
                self.assertEqual(
                    reponse.get_json(), {"error": "Ressource introuvable"}
                )
                self.assertNotIn("Traceback", reponse.get_data(as_text=True))

    def test_aucun_gabarit_ne_reference_une_route_morte(self):
        interdits = (
            "/admin/profs",
            "/prof/",
            "/api/prof/",
            "/personnes/ajouter",
            "/api/missions",
            "/api/referents",
            "/api/preparateurs",
        )
        templates = Path(_APP_DIR) / "templates"
        adapter = app.url_map.bind_to_environ(
            EnvironBuilder().get_environ()
        )
        for chemin in sorted(templates.rglob("*.html")):
            source = chemin.read_text(encoding="utf-8")
            for interdit in interdits:
                with self.subTest(gabarit=chemin.name, motif=interdit):
                    self.assertNotIn(interdit, source)
            for endpoint in re.findall(
                r"url_for\(\s*['\"]([^'\"]+)['\"]", source
            ):
                with self.subTest(gabarit=chemin.name, endpoint=endpoint):
                    self.assertIn(endpoint, app.view_functions)
            for cible in re.findall(
                r"(?:href|action)=[\"'](/[^\"'{}%#?\s]+)", source
            ):
                if cible.startswith(
                    ("/static/", "/uploads/", "/api/fabsuite/", "/fabsuite/")
                ) or cible.endswith("/"):
                    continue
                existe = False
                for methode in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                    try:
                        adapter.match(cible, method=methode)
                        existe = True
                        break
                    except Exception:
                        continue
                with self.subTest(gabarit=chemin.name, cible=cible):
                    self.assertTrue(
                        existe, f"{chemin.name} pointe vers {cible}"
                    )


if __name__ == "__main__":
    unittest.main()
