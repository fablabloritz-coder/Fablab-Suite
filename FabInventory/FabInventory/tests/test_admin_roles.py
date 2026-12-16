"""Tests du rôle unique administrateur : matrice des permissions.

Il n'existe plus que deux profils : le visiteur sans session, qui lit les pages
publiques du parc, et l'administrateur, qui ouvre tout l'espace /admin et les
écritures d'inventaire. Un compte au rôle inconnu est refusé : il n'est plus
converti en technicien à la connexion.
"""
import io
import json
import os
import re
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-roles-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "tests"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.security import generate_password_hash  # noqa: E402

from tests.support import reset_temp_db  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

from tests.access_support import enable_auto_access  # noqa: E402
enable_auto_access(
    app, {"admin_settings": "fabinventory.admin.space"}
)

ADMIN_GET = [
    "/admin/",
    "/admin/masters",
    "/admin/demandes",
    "/admin/logiciels",
    "/admin/profs",
    "/admin/wiki",
    "/admin/settings",
    "/admin/journal",
    "/admin/export-pdf",
    "/admin/comptes",
    "/admin/trash",
]

STAFF_READS = [
    "/sante",
    "/reseau",
    "/rapports",
]

# Routes /admin ouvertes sans session : connexion et sortie.
ADMIN_PUBLIC_ENDPOINTS = {
    "admin_login",
    "admin_logout",
}


def _admin_rules(methods):
    """Règles /admin acceptant l'une des méthodes, hors endpoints ouverts."""
    rules = []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/admin/"):
            continue
        if rule.endpoint in ADMIN_PUBLIC_ENDPOINTS:
            continue
        accepted = sorted(rule.methods & set(methods))
        if accepted:
            rules.append((rule, accepted))
    return rules


def _url(rule):
    """URL concrète : chaque paramètre reçoit 1, le décorateur passe avant la vue."""
    return re.sub(r"<[^>]+>", "1", rule.rule)


def _inventory_html(pc_name="PC-ADMIN"):
    payload = {
        "pcName": pc_name,
        "date": "27/11/2026 10:00",
        "software": [
            {
                "n": "Firefox",
                "v": "129",
                "e": "",
                "d": "27/11/2026 10:00",
                "s": 1,
                "src": "Registre",
            }
        ],
    }
    return (
        '<html><body><span class="label">OS</span><span>Windows 11</span>'
        '<script id="inventoryData" type="application/json">'
        f"{json.dumps(payload)}</script></body></html>"
    )


class AdminRoleTests(unittest.TestCase):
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
                ("admin-test", generate_password_hash("admin-pass")),
            )
            db.commit()
        self.client = app.test_client()

    def _login(self, username, password):
        response = self.client.post(
            "/admin/login",
            data={"username": username, "password": password},
        )
        self.assertEqual(response.status_code, 302)
        return response

    def _login_admin(self):
        return self._login("admin-test", "admin-pass")

    def _master_id(self, pc_name="PC-ADMIN"):
        with app.app_context():
            row = get_db().execute(
                "SELECT id FROM masters WHERE pc_name = ?", (pc_name,)
            ).fetchone()
        return row["id"] if row else None

    # ── connexion ────────────────────────────────────────────────────────────

    def test_connexion_admin_ouvre_l_administration(self):
        self.assertEqual(self._login_admin().headers["Location"], "/admin/")

    def test_role_inconnu_refuse_a_la_connexion(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES ('tech-bizarre', ?, 'superviseur')",
                (generate_password_hash("tech-pass"),),
            )
            db.commit()

        response = self.client.post(
            "/admin/login",
            data={"username": "tech-bizarre", "password": "tech-pass"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Identifiants incorrects", response.get_data(as_text=True))
        with self.client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))

    def test_role_vide_refuse_a_la_connexion(self):
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role) "
                "VALUES ('tech-vide', ?, '')",
                (generate_password_hash("tech-pass"),),
            )
            db.commit()

        response = self.client.post(
            "/admin/login",
            data={"username": "tech-vide", "password": "tech-pass"},
        )
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))

    def test_migration_18_convertit_un_technicien_en_admin(self):
        """Un ancien compte technicien devient admin et lit les rapports."""
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT INTO admin_users (username, password_hash, role, is_active) "
                "VALUES ('ancien-tech', ?, 'technicien', 1)",
                (generate_password_hash("ancien-pass"),),
            )
            db.execute("DELETE FROM schema_version WHERE version = 18")
            db.commit()

            init_db()

            role = db.execute(
                "SELECT role FROM admin_users WHERE username = 'ancien-tech'"
            ).fetchone()["role"]
        self.assertEqual(role, "admin")

        self.assertEqual(
            self._login("ancien-tech", "ancien-pass").headers["Location"], "/admin/"
        )
        self.assertEqual(self.client.get("/rapports").status_code, 200)
        self.assertEqual(
            self.client.get("/rapports/export/licences.csv").status_code, 200
        )

    def test_connexion_porte_l_epoch_d_authentification(self):
        self._login_admin()
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('auth_epoch', '3')"
            )
            db.commit()
        self.client.get("/admin/logout")
        self._login_admin()
        with self.client.session_transaction() as session:
            self.assertEqual(session["auth_epoch"], 3)

    def test_reset_admin_revoque_les_sessions_existantes(self):
        self._login_admin()
        with app.app_context():
            db = get_db()
            db.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) "
                "VALUES ('auth_epoch', '1')"
            )
            db.commit()

        response = self.client.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        with self.client.session_transaction() as session:
            self.assertFalse(session.get("admin_logged_in"))

    def test_changement_de_mot_de_passe_revoque_les_autres_sessions(self):
        autre = app.test_client()
        self._login_admin()
        autre.post(
            "/admin/login",
            data={"username": "admin-test", "password": "admin-pass"},
        )
        self.assertEqual(autre.get("/admin/logiciels").status_code, 200)

        response = self.client.post(
            "/admin/settings",
            data={
                "old_password": "admin-pass",
                "new_password": "nouveau-pass",
                "confirm_password": "nouveau-pass",
            },
        )
        self.assertEqual(response.status_code, 302)
        # La session qui a changé le mot de passe reste ouverte.
        self.assertEqual(self.client.get("/admin/logiciels").status_code, 200)
        # Les autres navigateurs sont renvoyés à la connexion.
        response = autre.get("/admin/logiciels")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])

    # ── administrateur : inventaire et administration ────────────────────────

    def test_admin_lit_et_ecrit_dans_linventaire(self):
        self._login_admin()
        for path in STAFF_READS:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        self.assertEqual(
            self.client.post("/master/new", data={"pc_name": "PC-NOUVEAU"}).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                "/upload",
                data={"file": (io.BytesIO(_inventory_html().encode("utf-8")), "scan.html")},
                content_type="multipart/form-data",
            ).status_code,
            302,
        )

        master_id = self._master_id()
        self.assertIsNotNone(self._master_id("PC-NOUVEAU"))

        flag = self.client.post(
            "/api/flag",
            json={"master_id": master_id, "name": "Firefox", "important": 1},
        )
        self.assertEqual(flag.status_code, 200)
        self.assertEqual(flag.get_json(), {"ok": True})

        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute(
                    "SELECT is_important FROM software_flags "
                    "WHERE master_id = ? AND software_name = 'Firefox'",
                    (master_id,),
                ).fetchone()["is_important"],
                1,
            )
            self.assertEqual(
                db.execute(
                    "SELECT username FROM audit_log WHERE action = 'flag' "
                    "ORDER BY id DESC"
                ).fetchone()["username"],
                "admin-test",
            )

    def _supprimer_master(self, pc_name):
        """Crée un master, le supprime et retourne l'archive correspondante."""
        self.assertEqual(
            self.client.post("/master/new", data={"pc_name": pc_name}).status_code,
            302,
        )
        master_id = self._master_id(pc_name)
        self.assertEqual(
            self.client.post(f"/master/{master_id}/delete").status_code, 302
        )
        self.assertIsNone(self._master_id(pc_name))
        with app.app_context():
            return get_db().execute(
                "SELECT id FROM deleted_items WHERE restored_at IS NULL "
                "ORDER BY id DESC"
            ).fetchone()["id"]

    def test_admin_restaure_et_purge_la_corbeille(self):
        self._login_admin()
        item_id = self._supprimer_master("PC-CORBEILLE")
        body = self.client.get("/admin/trash").get_data(as_text=True)
        self.assertIn("PC-CORBEILLE", body)
        self.assertIn("Restaurer", body)

        self.assertEqual(
            self.client.post(f"/admin/trash/{item_id}/restore").status_code, 302
        )
        self.assertIsNotNone(self._master_id("PC-CORBEILLE"))

        self._supprimer_master("PC-PURGEE")
        with app.app_context():
            db = get_db()
            db.execute("UPDATE deleted_items SET restored_at = CURRENT_TIMESTAMP")
            db.commit()
        self.assertIn(
            "Purger", self.client.get("/admin/trash").get_data(as_text=True)
        )
        self.assertEqual(self.client.post("/admin/trash/purge").status_code, 302)
        with app.app_context():
            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) AS c FROM deleted_items"
                ).fetchone()["c"],
                0,
            )

    def test_admin_garde_tous_ses_acces(self):
        self._login_admin()
        for path in ADMIN_GET:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        response = self.client.post(
            "/admin/logiciels/add",
            data={"nom": "Outil-Test", "categorie": "Test"},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertIsNotNone(
                get_db().execute(
                    "SELECT id FROM logiciels WHERE nom = 'Outil-Test'"
                ).fetchone()
            )

    def test_une_connexion_ouvre_toutes_les_entrees_du_menu_admin(self):
        """Après une seule connexion, chaque lien du menu admin répond 200."""
        self._login_admin()
        html = self.client.get("/admin/").get_data(as_text=True)
        liens = sorted(set(re.findall(r'href="(/admin/[^"#?]*)"', html)))
        liens = [
            lien for lien in liens
            if lien not in ("/admin/login", "/admin/logout")
        ]
        self.assertIn("/admin/settings", liens)
        self.assertGreaterEqual(len(liens), 8)
        for lien in liens:
            with self.subTest(lien=lien):
                response = self.client.get(lien)
                self.assertEqual(response.status_code, 200, lien)
                self.assertNotIn(
                    "/admin/unlock", response.headers.get("Location", "")
                )

    def test_export_pdf_annonce_les_demandes_d_installation(self):
        self._login_admin()
        menu = self.client.get("/admin/").get_data(as_text=True)
        self.assertIn("Export des demandes d'installation", menu)
        page = self.client.get("/admin/export-pdf").get_data(as_text=True)
        self.assertIn("Export des demandes d'installation", page)
        self.assertIn("uniquement les demandes d'installation", page)

    # ── session sans rôle admin : refusée ────────────────────────────────────

    def _session_sans_role(self, role=None):
        with self.client.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_username"] = "inconnu"
            session["admin_user_id"] = 1
            session["auth_epoch"] = 0
            if role is None:
                session.pop("admin_role", None)
            else:
                session["admin_role"] = role

    def test_session_sans_role_refusee(self):
        self._session_sans_role()
        self.assertEqual(self.client.get("/admin/logiciels").status_code, 403)
        self.assertEqual(self.client.get("/rapports").status_code, 403)

    def test_session_avec_role_technicien_refusee(self):
        self._session_sans_role("technicien")
        self.assertEqual(self.client.get("/admin/logiciels").status_code, 403)
        self.assertEqual(self.client.get("/rapports").status_code, 403)

    def test_session_sans_role_n_ecrit_pas(self):
        self._session_sans_role()
        self.assertEqual(
            self.client.post("/master/new", data={"pc_name": "PC-INTERDIT"}).status_code,
            403,
        )
        self.assertIsNone(self._master_id("PC-INTERDIT"))

    # ── anonyme ──────────────────────────────────────────────────────────────

    def test_anonyme_est_renvoye_vers_la_connexion(self):
        for rule, _ in _admin_rules({"GET"}):
            with self.subTest(endpoint=rule.endpoint):
                response = self.client.get(_url(rule))
                self.assertEqual(response.status_code, 302)
                self.assertIn("/admin/login", response.headers["Location"])

        response = self.client.post("/master/new", data={"pc_name": "PC-ANON"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login", response.headers["Location"])
        self.assertIsNone(self._master_id("PC-ANON"))

    def test_anonyme_lit_les_pages_publiques(self):
        for path in ("/", "/search?q=firefox", "/compare", "/roadmaps"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)


if __name__ == "__main__":
    unittest.main()
