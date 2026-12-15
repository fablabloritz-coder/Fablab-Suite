"""Politique d'accès commune : modèle, fichier partagé, garde et confirmation.

Couvre le catalogue par défaut du document, l'interdiction de désactiver une
action verrouillée, la confirmation ponctuelle du mot de passe sans couper la
session, et le branchement complet de FabTrack.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

from flask import Flask, jsonify

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_APP_DIR)
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _chemin in (_APP_DIR, _ROOT, _TESTS_DIR):
    if _chemin not in sys.path:
        sys.path.insert(0, _chemin)

import app as app_module  # noqa: E402
import models  # noqa: E402
from auth_support import login_admin  # noqa: E402
from fabsuite_core import access_policy as politique  # noqa: E402
from fabsuite_core.auth import admin_required, init_admin_auth  # noqa: E402


class CatalogueTests(unittest.TestCase):
    def test_catalogue_unique_et_complet(self):
        actions = politique.catalogue()
        ids = [item["id"] for item in actions]
        self.assertEqual(len(ids), len(set(ids)), "identifiants d'action en double")
        apps = {item["app"] for item in actions}
        self.assertEqual(apps, set(politique.APP_ORDER))
        for item in actions:
            self.assertTrue(item["label"].strip(), item)
            self.assertIn(item["default"], politique.LEVELS)

    def test_defauts_du_document_pour_fabtrack(self):
        attendus = {
            "fabtrack.mission.create": "free",
            "fabtrack.mission.edit": "free",
            "fabtrack.mission.steps": "free",
            "fabtrack.consumption.create": "free",
            "fabtrack.stock.movement": "free",
            "fabtrack.machine.status": "free",
            "fabtrack.consult": "free",
            "fabtrack.draft.referent_class": "free",
            "fabtrack.mission.delete": "checked",
            "fabtrack.consumption.edit": "checked",
            "fabtrack.stock.inventory.validate": "checked",
            "fabtrack.ref.manage": "checked",
            "fabtrack.machine.material.manage": "checked",
            "fabtrack.stock.manage": "checked",
            "fabtrack.custom.settings": "checked",
            "fabtrack.import.csv": "checked",
            "fabtrack.image.library": "checked",
            "fabtrack.ref.bulk": "checked",
            "fabtrack.settings": "locked",
            "fabtrack.backup": "locked",
            "fabtrack.restore": "locked",
            "fabtrack.reset": "locked",
            "fabtrack.demo": "locked",
        }
        for action_id, niveau_attendu in attendus.items():
            with self.subTest(action=action_id):
                self.assertEqual(
                    politique.niveau_defaut(action_id), niveau_attendu
                )

    def test_verrouilles_des_autres_apps(self):
        for action_id in (
            "pretgo.backup.restore",
            "pretgo.reset",
            "pretgo.demo",
            "fabinventory.admin.catalog",
            "fabinventory.admin.teacher_links",
            "fabinventory.admin.space",
            "fabinventory.admin.trash",
            "fabinventory.admin.backup",
            "fabboard.slides.delete_all",
            "fabboard.demo",
            "fabhome.secure_access",
            "suite.accounts_postes",
            "suite.all_data",
        ):
            with self.subTest(action=action_id):
                self.assertEqual(
                    politique.niveau_defaut(action_id), politique.LEVEL_LOCKED
                )

    def test_fabhome_sans_section_fonds(self):
        for item in politique.catalogue():
            self.assertNotIn("fonds", item["id"].lower())
            self.assertNotIn("fonds d'applis", item["label"].lower())
        # Le libellé corrigé du document est bien présent.
        self.assertTrue(
            any(
                item["label"]
                == "Gérer les applis de la Suite affichées"
                for item in politique.catalogue()
            )
        )


class FichierPartageTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="fabsuite-policy-")
        self.policy_file = os.path.join(self.tmpdir, "access_policy.json")
        self._ancien = os.environ.get(politique.POLICY_ENV)
        os.environ[politique.POLICY_ENV] = self.policy_file

    def tearDown(self):
        if self._ancien is None:
            os.environ.pop(politique.POLICY_ENV, None)
        else:
            os.environ[politique.POLICY_ENV] = self._ancien
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_defaut_sans_fichier(self):
        self.assertEqual(
            politique.niveau("fabtrack.mission.delete"), "checked"
        )
        self.assertEqual(politique.niveau("fabtrack.mission.create"), "free")
        self.assertEqual(politique.niveau("fabtrack.settings"), "locked")
        self.assertFalse(os.path.exists(self.policy_file))

    def test_surcharge_persistee_et_reinitialisation(self):
        self.assertEqual(
            politique.enregistrer_niveau("fabtrack.mission.create", "checked"),
            "checked",
        )
        with open(self.policy_file, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["version"], 1)
        self.assertEqual(
            data["overrides"], {"fabtrack.mission.create": "checked"}
        )
        self.assertEqual(politique.niveau("fabtrack.mission.create"), "checked")
        # Une autre lecture (autre requête) relit bien le fichier partagé.
        self.assertEqual(
            politique.niveau("fabtrack.mission.create", chemin=self.policy_file),
            "checked",
        )
        politique.reinitialiser()
        self.assertEqual(politique.niveau("fabtrack.mission.create"), "free")

    def test_verrouille_non_decochable(self):
        with self.assertRaises(politique.PolitiqueErreur) as ctx:
            politique.enregistrer_niveau("fabtrack.settings", "free")
        self.assertEqual(ctx.exception.code, "action_locked")
        self.assertIn("toujours protégée", ctx.exception.message)
        self.assertEqual(politique.niveau("fabtrack.settings"), "locked")
        self.assertFalse(os.path.exists(self.policy_file))

        with self.assertRaises(politique.PolitiqueErreur) as ctx:
            politique.modifier_niveaux(
                {
                    "fabtrack.settings": "free",
                    "fabtrack.mission.create": "checked",
                }
            )
        self.assertEqual(ctx.exception.code, "action_locked")
        # Tout l'ensemble est refusé sans écriture partielle.
        self.assertFalse(os.path.exists(self.policy_file))
        self.assertEqual(politique.niveau("fabtrack.mission.create"), "free")

    def test_fichier_corrompu_ou_tentative_sur_verrouille(self):
        with open(self.policy_file, "w", encoding="utf-8") as handle:
            handle.write("{ceci n'est pas du json")
        self.assertEqual(
            politique.niveau("fabtrack.mission.delete"), "checked"
        )
        with open(self.policy_file, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "version": 1,
                    "overrides": {
                        "fabtrack.settings": "free",
                        "fabtrack.mission.delete": "free",
                        "inconnue": "checked",
                    },
                },
                handle,
            )
        self.assertEqual(politique.niveau("fabtrack.settings"), "locked")
        self.assertEqual(politique.niveau("fabtrack.mission.delete"), "free")
        with self.assertRaises(politique.PolitiqueErreur):
            politique.enregistrer_niveau("fabtrack.settings", "free")


class AccessApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix="fabsuite-access-api-")
        cls.policy_file = os.path.join(cls.tmpdir, "access_policy.json")
        cls._ancien_env = os.environ.get(politique.POLICY_ENV)
        os.environ[politique.POLICY_ENV] = cls.policy_file

        cls.app = Flask(__name__)
        cls.app.secret_key = "test-access-policy-secret-key-0123456789"
        cls.app.config.update(TESTING=True)
        init_admin_auth(
            cls.app,
            data_dir=cls.tmpdir,
            app_name="acces_test",
            brand="Test",
            login_redirect="/",
            admin_zone_paths=(),
            admin_zone_write_paths=(),
        )
        cls.app.register_blueprint(politique.create_access_blueprint())

        @cls.app.route("/api/missions/create", methods=["POST"])
        def mission_create():
            return jsonify(ok=True, action="create")

        @cls.app.route("/api/missions/delete", methods=["POST"])
        @admin_required
        def mission_delete():
            return jsonify(ok=True, action="delete")

        @cls.app.route("/api/locked/reset", methods=["POST"])
        @admin_required
        def locked_reset():
            return jsonify(ok=True, action="reset")

        @cls.app.route("/api/ecran/export", methods=["POST"])
        def screen_export():
            return jsonify(ok=True, action="export")

        cls.routes = {
            "mission_create": "fabtrack.mission.create",
            "mission_delete": "fabtrack.mission.delete",
            "locked_reset": "fabtrack.reset",
            "screen_export": "suite.screen_export",
        }
        politique.init_access_policy(
            cls.app,
            app_name="fabtrack",
            action_routes=cls.routes,
            accent="#8FD9B6",
        )

    @classmethod
    def tearDownClass(cls):
        if cls._ancien_env is None:
            os.environ.pop(politique.POLICY_ENV, None)
        else:
            os.environ[politique.POLICY_ENV] = cls._ancien_env
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def setUp(self):
        if os.path.exists(self.policy_file):
            os.remove(self.policy_file)
        self.client = self.app.test_client()
        login_admin(self.client)

    def _confirmer(self, action_id, password="1234"):
        return self.client.post(
            "/acces-admin/api/confirmer",
            json={"action_id": action_id, "password": password},
        )

    def test_action_libre_ne_demande_rien(self):
        reponse = self.client.post("/api/missions/create")
        self.assertEqual(reponse.status_code, 200, reponse.data)

    def test_action_cochee_refuse_sans_mot_de_passe_puis_accepte(self):
        refus = self.client.post("/api/missions/delete")
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["code"], "access_password_required")
        self.assertTrue(corps["password_required"])
        self.assertEqual(corps["action_id"], "fabtrack.mission.delete")
        self.assertIn("Supprimer une mission", corps["action_label"])
        self.assertEqual(
            corps["confirm_url"], "/acces-admin/api/confirmer"
        )

        mauvais = self._confirmer("fabtrack.mission.delete", "faux")
        self.assertEqual(mauvais.status_code, 403, mauvais.data)
        self.assertEqual(mauvais.get_json()["code"], "access_password_invalid")

        with self.client.session_transaction() as avant:
            etat_avant = dict(avant)
        bon = self._confirmer("fabtrack.mission.delete")
        self.assertEqual(bon.status_code, 200, bon.data)
        token = bon.get_json()["token"]
        self.assertTrue(token)
        with self.client.session_transaction() as apres:
            # La confirmation ne coupe ni n'ouvre la session du poste.
            self.assertTrue(apres.get("admin_logged_in"))
            self.assertNotIn("must_change_password", apres)
            self.assertEqual(
                apres.get("admin_unlocked_at"), etat_avant.get("admin_unlocked_at")
            )

        # Un jeton d'une autre action ne convient pas.
        jeton_etranger = self._confirmer("fabtrack.reset").get_json()["token"]
        refuse = self.client.post(
            "/api/missions/delete",
            headers={politique.ACTION_TOKEN_HEADER: jeton_etranger},
        )
        self.assertEqual(refuse.status_code, 403, refuse.data)

        accepte = self.client.post(
            "/api/missions/delete",
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 200, accepte.data)
        self.assertTrue(accepte.get_json()["ok"])

        # La session admin reste valide après la confirmation.
        self.assertEqual(self.client.get("/acces-admin").status_code, 200)

    def test_action_libre_cochee_par_api_demande_le_mot_de_passe(self):
        changement = self.client.put(
            "/acces-admin/api/policy",
            json={"action_id": "fabtrack.mission.create", "level": "checked"},
        )
        self.assertEqual(changement.status_code, 200, changement.data)
        self.assertEqual(changement.get_json()["level"], "checked")

        refus = self.client.post("/api/missions/create")
        self.assertEqual(refus.status_code, 403, refus.data)
        self.assertEqual(
            refus.get_json()["action_id"], "fabtrack.mission.create"
        )
        token = self._confirmer("fabtrack.mission.create").get_json()["token"]
        accepte = self.client.post(
            "/api/missions/create",
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 200, accepte.data)

        retour = self.client.put(
            "/acces-admin/api/policy",
            json={"action_id": "fabtrack.mission.create", "level": "free"},
        )
        self.assertEqual(retour.status_code, 200, retour.data)
        self.assertEqual(self.client.post("/api/missions/create").status_code, 200)

    def test_verrouille_api_refuse_de_le_desactiver(self):
        refus = self.client.post("/api/locked/reset")
        self.assertEqual(refus.status_code, 403, refus.data)
        corps = refus.get_json()
        self.assertEqual(corps["action_id"], "fabtrack.reset")
        self.assertEqual(corps["level"], "locked")

        token = self._confirmer("fabtrack.reset").get_json()["token"]
        accepte = self.client.post(
            "/api/locked/reset",
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 200, accepte.data)

        for tentative in ("free", "checked"):
            with self.subTest(level=tentative):
                reponse = self.client.put(
                    "/acces-admin/api/policy",
                    json={"action_id": "fabtrack.reset", "level": tentative},
                )
                self.assertEqual(reponse.status_code, 400, reponse.data)
                erreur = reponse.get_json()
                self.assertEqual(erreur["code"], "action_locked")
                self.assertIn("toujours protégée", erreur["error"])

        etat = self.client.get("/acces-admin/api/policy").get_json()
        actions = {
            item["id"]: item
            for espace in etat["apps"]
            for item in espace["actions"]
        }
        self.assertEqual(actions["fabtrack.reset"]["level"], "locked")
        self.assertTrue(actions["fabtrack.reset"]["locked"])
        self.assertEqual(actions["suite.accounts_postes"]["level"], "locked")

    def test_page_reglages_et_reinitialisation(self):
        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        for app_id in politique.APP_ORDER:
            self.assertIn(f'data-fs-acces-onglet="{app_id}"', html)
        for titre in (
            "Tous les jours — libre",
            "Proposé (coché)",
            "Toujours protégé",
        ):
            self.assertIn(titre, html)
        self.assertIn("Supprimer une mission ou une étape", html)
        self.assertIn("Créer une saisie de mission avec ses étapes", html)
        self.assertIn("Réinitialiser la base", html)
        self.assertIn("Revenir aux défauts", html)
        self.assertIn("data-verrouille=\"1\"", html)
        self.assertIn("disabled", html)
        self.assertIn("🔒", html)
        self.assertNotIn("fonds d'applis", html.lower())

        # Une surcharge puis « Revenir aux défauts » efface l'écart.
        self.client.put(
            "/acces-admin/api/policy",
            json={"action_id": "fabtrack.mission.delete", "level": "free"},
        )
        self.assertEqual(
            politique.niveau("fabtrack.mission.delete"), "free"
        )
        reset = self.client.post(
            "/acces-admin/reinitialiser", data={"retour": "/acces-admin"}
        )
        self.assertEqual(reset.status_code, 302)
        self.assertEqual(
            politique.niveau("fabtrack.mission.delete"), "checked"
        )

    def test_api_protegee_et_confirmation_anonyme_refusee(self):
        anonyme = self.app.test_client()
        self.assertEqual(
            anonyme.post("/api/missions/delete").status_code, 401
        )
        self.assertEqual(
            anonyme.put(
                "/acces-admin/api/policy",
                json={"action_id": "fabtrack.mission.delete", "level": "free"},
            ).status_code,
            401,
        )
        self.assertEqual(
            anonyme.get("/acces-admin").status_code, 302
        )
        self.assertEqual(
            anonyme.post(
                "/acces-admin/api/confirmer",
                json={
                    "action_id": "fabtrack.mission.delete",
                    "password": "1234",
                },
            ).status_code,
            401,
        )


class FabTrackBranchmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data_dir = models.DATA_DIR
        cls._orig_db_path = models.DB_PATH
        cls._tmpdir = tempfile.mkdtemp(prefix="fabtrack-access-policy-")
        cls._policy_file = os.path.join(cls._tmpdir, "access_policy.json")
        cls._ancien_env = os.environ.get(politique.POLICY_ENV)
        os.environ[politique.POLICY_ENV] = cls._policy_file

        models.DATA_DIR = cls._tmpdir
        models.DB_PATH = os.path.join(cls._tmpdir, "fabtrack_test.db")
        models.init_db()
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = True
        cls.app = app_module.app
        cls.client = cls.app.test_client()
        login_admin(cls.client)

    @classmethod
    def tearDownClass(cls):
        if cls._ancien_env is None:
            os.environ.pop(politique.POLICY_ENV, None)
        else:
            os.environ[politique.POLICY_ENV] = cls._ancien_env
        models.DATA_DIR = cls._orig_data_dir
        models.DB_PATH = cls._orig_db_path
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_toutes_les_ecritures_fabtrack_sont_branchees(self):
        routes = self.app.config["FABSUITE_ACCESS_ROUTES"]
        exempts = (
            "fabsuite.",
            "fabsuite_poste.",
            "fabsuite_admin.",
            "fabsuite_acces.",
            "static",
        )
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith(exempts):
                continue
            if not (rule.methods & {"POST", "PUT", "PATCH", "DELETE"}):
                continue
            with self.subTest(endpoint=rule.endpoint):
                self.assertIn(rule.endpoint, routes)
        utilisees = set()
        for endpoint, mapped in routes.items():
            action_ids = (
                [mapped] if isinstance(mapped, str) else list(mapped)
            )
            for action_id in action_ids:
                utilisees.add(action_id)
                with self.subTest(action=action_id):
                    self.assertIn(endpoint, self.app.view_functions)
                    self.assertIsNotNone(
                        politique.action(action_id),
                        f"action inconnue pour {endpoint}",
                    )
        # Toutes les actions FabTrack sont branchées, sauf la consultation
        # (lecture seule, hors routes d'écriture).
        fabtrack_actions = {
            item["id"]
            for item in politique.catalogue()
            if item["app"] == "fabtrack"
        }
        self.assertEqual(
            fabtrack_actions - utilisees, {"fabtrack.consult"}
        )

    def test_comportement_fabtrack_par_defaut(self):
        creation = self.client.post(
            "/missions/api/create", json={"titre": "Mission libre"}
        )
        self.assertEqual(creation.status_code, 201, creation.data)
        mission_id = creation.get_json()["data"]["id"]

        suppression = self.client.delete(f"/missions/api/{mission_id}")
        self.assertEqual(suppression.status_code, 403, suppression.data)
        self.assertEqual(
            suppression.get_json()["action_id"], "fabtrack.mission.delete"
        )

        with self.app.app_context():
            token = politique.signer_jeton("fabtrack.mission.delete")
        accepte = self.client.delete(
            f"/missions/api/{mission_id}",
            headers={politique.ACTION_TOKEN_HEADER: token},
        )
        self.assertEqual(accepte.status_code, 200, accepte.data)

        verrou = self.client.post("/api/reset", json={})
        self.assertEqual(verrou.status_code, 403, verrou.data)
        self.assertEqual(verrou.get_json()["action_id"], "fabtrack.reset")

    def test_page_reglages_fabtrack(self):
        page = self.client.get("/acces-admin")
        self.assertEqual(page.status_code, 200, page.data[:500])
        html = page.get_data(as_text=True)
        self.assertIn("Supprimer ou corriger une consommation", html)
        self.assertIn("Générer des données de démonstration", html)
        self.assertIn("data-fs-acces-panneau=\"suite\"", html)


if __name__ == "__main__":
    unittest.main()
