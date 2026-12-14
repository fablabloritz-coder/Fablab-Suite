"""Tests des postes de comptoir (registre, cookies, garde des écritures).

Le module est chargé depuis une copie vendored, comme `contract_fabsuite.py`.
Le registre est un simple fichier JSON : ces tests n'ont besoin ni de Docker
ni d'un réseau.
"""

import contextlib
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from flask import Blueprint, Flask, session

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "Fabtrack" / "fabsuite_core"

sys.path.insert(0, str(ROOT))
import comptoir_admin  # noqa: E402


def _load_poste(app: str = "Fabtrack"):
    nom = f"_fabsuite_poste_{app.lower()}"
    if nom in sys.modules:
        return sys.modules[nom]
    spec = importlib.util.spec_from_file_location(
        nom, ROOT / app / "fabsuite_core" / "poste.py",
        submodule_search_locations=[str(ROOT / app / "fabsuite_core")],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


POSTE = _load_poste("Fabtrack")
AUTH = None


def _load_auth():
    global AUTH
    if AUTH is None:
        spec = importlib.util.spec_from_file_location(
            "_fabsuite_auth_poste", CORE / "auth.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        AUTH = module
    return AUTH


class RegistreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "comptoir"

    def test_ajout_liste_et_revocation(self):
        poste = comptoir_admin.ajouter(self.root, "Comptoir prêts", cree_par="admin")
        self.assertTrue(poste["id"].startswith("p-"))
        self.assertEqual(poste["secret"], poste["secret"].strip())
        self.assertEqual([p["nom"] for p in comptoir_admin.lister(self.root)], ["Comptoir prêts"])

        comptoir_admin.revoquer(self.root, poste["id"])
        donnees = json.loads((self.root / "postes.json").read_text(encoding="utf-8"))
        self.assertTrue(donnees["postes"][0]["revoque_le"])

    def test_doublon_actif_refuse(self):
        comptoir_admin.ajouter(self.root, "Comptoir atelier")
        with self.assertRaises(comptoir_admin.ErreurPoste):
            comptoir_admin.ajouter(self.root, "comptoir atelier")

    def test_revocation_inconnue_refusee(self):
        with self.assertRaises(comptoir_admin.ErreurPoste):
            comptoir_admin.revoquer(self.root, "p-inconnu")

    def test_fichier_prive_et_ecriture_atomique(self):
        poste = comptoir_admin.ajouter(self.root, "Comptoir prêts")
        chemin = self.root / "postes.json"
        mode = stat.S_IMODE(chemin.stat().st_mode)
        # Le registre porte les secrets des postes : lisible par le seul
        # operateur, en 0600 dans un dossier 0700. Les conteneurs en tiennent
        # une copie privee (points d'entree Fabtrack et PretGo).
        self.assertEqual(mode, 0o600)
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        self.assertEqual(len(comptoir_admin.lister(self.root)), 1)
        # Un second ajout réécrit le fichier sans laisser de temporaire.
        comptoir_admin.ajouter(self.root, "Comptoir atelier")
        restes = [p.name for p in self.root.iterdir() if p.name.startswith(".postes-")]
        self.assertEqual(restes, [])
        self.assertEqual(poste["id"], comptoir_admin.lister(self.root)[0]["id"])

    def test_ajout_en_texte_ne_montre_pas_le_secret(self):
        sortie = io.StringIO()
        with contextlib.redirect_stdout(sortie):
            code = comptoir_admin.main([
                "--root", str(self.root), "add", "--nom", "Comptoir atelier",
            ])
        self.assertEqual(code, 0)
        texte = sortie.getvalue()
        secret = comptoir_admin.lister(self.root)[0]["secret"]
        self.assertNotIn(secret, texte)
        self.assertNotIn("code=" + secret, texte)
        self.assertIn("Code d'activation", texte)
        self.assertIn("32 caractères (non affiché)", texte)

    def test_json_de_commande(self):
        code = comptoir_admin.main([
            "--root", str(self.root), "--json", "--operateur", "Steven",
            "add", "--nom", "Comptoir prêts",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(comptoir_admin.lister(self.root)[0]["cree_par"], "Steven")


class CheminInterneTests(unittest.TestCase):
    """Garde commune des redirections (fabsuite_core.security)."""

    def test_accepte_un_chemin_interne(self):
        for chemin in ("/", "/__qui", "/admin/login", "/pret?x=1", "/a/b#c"):
            with self.subTest(chemin=chemin):
                self.assertEqual(POSTE.chemin_interne(chemin, "/"), chemin)

    def test_cible_de_redirection_reconstruite(self):
        self.assertEqual(POSTE.cible_redirection("/__qui"), "/__qui")
        self.assertEqual(POSTE.cible_redirection("/"), "/")
        for valeur in (
            "https://exemple.test/piege",
            "//exemple.test/piege",
            "/\\exemple.test",
            None,
        ):
            with self.subTest(valeur=valeur):
                self.assertEqual(POSTE.cible_redirection(valeur), "/")

    def test_refuse_tout_le_reste(self):
        for valeur in (
            "",
            "   ",
            "admin",
            "//exemple.test/piege",
            "https://exemple.test/piege",
            "http:/exemple.test",
            "/\\exemple.test",
            "javascript:alert(1)",
            "/page\r\nSet-Cookie: a=b",
            None,
            42,
        ):
            with self.subTest(valeur=valeur):
                self.assertIsNone(POSTE.chemin_interne(valeur))
                self.assertEqual(POSTE.chemin_interne(valeur, "/"), "/")


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.racine = Path(self._tmp.name)
        self.donnees = self.racine / "data"
        self.donnees.mkdir()
        self.comptoir = self.racine / "comptoir"
        self.poste = comptoir_admin.ajouter(self.comptoir, "Comptoir prêts")
        os.environ[POSTE.ENV_COMPTOIR] = str(self.comptoir)
        self.addCleanup(os.environ.pop, POSTE.ENV_COMPTOIR, None)

        self.app = Flask(f"poste_{id(object())}")
        self.app.secret_key = "secret-poste-test-0123456789abcdef"
        self.app.config["TESTING"] = True
        self.app.config["CSRF_ENABLED"] = False
        POSTE.init_poste(self.app, app_name="test", data_dir=self.donnees)

        @self.app.route("/__qui")
        def qui():
            return {
                "poste": POSTE.poste_courant(),
                "personne": POSTE.personne_declaree(),
                "admin": bool(session.get("admin_logged_in")),
                "auteur": POSTE.auteur_trace(),
            }

        @self.app.route("/__ecrire", methods=["POST"])
        @POSTE.require_poste_ou_admin
        def ecrire():
            return {"ok": True}

        self.client = self.app.test_client()

    # ── Activation et révocation ──

    def _activer(self, poste=None, secret=None):
        poste = poste or self.poste
        return self.client.get(
            POSTE.CHEMIN_ACTIVATION,
            query_string={
                "poste": poste["id"],
                "code": secret if secret is not None else poste["secret"],
            },
        )

    def test_activation_pose_un_cookie_durable(self):
        reponse = self._activer()
        self.assertEqual(reponse.status_code, 302)
        cookies = reponse.headers.getlist("Set-Cookie")
        poste_cookie = [c for c in cookies if c.startswith("fabsuite_poste_test=")]
        self.assertEqual(len(poste_cookie), 1)
        self.assertIn("Max-Age=", poste_cookie[0])
        self.assertIn("HttpOnly", poste_cookie[0])
        corps = self.client.get("/__qui").get_json()
        self.assertEqual(corps["poste"]["nom"], "Comptoir prêts")

    def test_activation_suit_un_chemin_interne(self):
        reponse = self.client.get(
            POSTE.CHEMIN_ACTIVATION,
            query_string={
                "poste": self.poste["id"],
                "code": self.poste["secret"],
                "next": "/__qui",
            },
        )
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(reponse.headers["Location"], "/__qui")

    def test_activation_refuse_une_redirection_externe(self):
        for cible in (
            "https://exemple.test/piege",
            "//exemple.test/piege",
            "/\\exemple.test/piege",
            "javascript:alert(1)",
        ):
            with self.subTest(cible=cible):
                reponse = self.client.get(
                    POSTE.CHEMIN_ACTIVATION,
                    query_string={
                        "poste": self.poste["id"],
                        "code": self.poste["secret"],
                        "next": cible,
                    },
                )
                self.assertEqual(reponse.status_code, 302)
                self.assertEqual(reponse.headers["Location"], "/")

    def test_code_faux_refuse(self):
        reponse = self._activer(secret="faux")
        self.assertEqual(reponse.status_code, 403)
        self.assertIsNone(self.client.get("/__qui").get_json()["poste"])

    def test_poste_revoque_perd_l_acces_a_la_requete_suivante(self):
        self._activer()
        self.assertIsNotNone(self.client.get("/__qui").get_json()["poste"])

        comptoir_admin.revoquer(self.comptoir, self.poste["id"])
        corps = self.client.get("/__qui").get_json()
        self.assertIsNone(corps["poste"])
        self.assertEqual(self.client.post("/__ecrire").status_code, 302)

    def test_le_poste_n_ouvre_jamais_de_session_admin(self):
        self._activer()
        corps = self.client.get("/__qui").get_json()
        self.assertFalse(corps["admin"])
        self.assertEqual(self.client.post("/__ecrire").status_code, 200)
        with self.client.session_transaction() as donnees:
            self.assertNotIn("admin_logged_in", donnees)

    def test_un_compte_normal_garde_admin_required(self):
        auth = _load_auth()
        app = Flask(f"poste_admin_{id(object())}")
        app.secret_key = "secret-poste-admin-0123456789abcdef"
        app.config["TESTING"] = True
        app.config["CSRF_ENABLED"] = False
        auth.init_admin_auth(app, data_dir=str(self.donnees), app_name="testadmin")

        admin = Blueprint("fabsuite_admin_test", __name__)
        app.register_blueprint(admin)
        POSTE.init_poste(app, app_name="testadmin", data_dir=self.donnees)

        @app.route("/panneau")
        @auth.admin_required
        def panneau():
            return "panneau"

        client = app.test_client()
        client.get(POSTE.CHEMIN_ACTIVATION, query_string={
            "poste": self.poste["id"], "code": self.poste["secret"],
        })
        self.assertEqual(client.get("/panneau").status_code, 302)
        self.assertIn("/admin/login", client.get("/panneau").headers["Location"])

    # ── Personne déclarée ──

    def _declarer(self, **donnees):
        with self.client.session_transaction() as jeton:
            jeton["_csrf_token"] = "jeton-test"
        return self.client.post(
            POSTE.CHEMIN_PERSONNE,
            data={"_csrf_token": "jeton-test", **donnees},
        )

    def test_liste_de_personnes_et_declaration(self):
        POSTE.declarer_personnes(self.app, {
            "mode": "liste",
            "liste": lambda: [{"cle": "preparateur:12", "nom": "Alice Fablab"}],
        })
        self._activer()
        reponse = self._declarer(cle="preparateur:12")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(
            self.client.get("/__qui").get_json()["personne"],
            {"cle": "preparateur:12", "nom": "Alice Fablab"},
        )
        with self.client.session_transaction() as vide:
            self.assertNotIn("admin_logged_in", vide)

    def test_liste_inconnue_refusee(self):
        POSTE.declarer_personnes(self.app, {
            "mode": "liste",
            "liste": lambda: [{"cle": "preparateur:12", "nom": "Alice"}],
        })
        self._activer()
        self.assertEqual(self._declarer(cle="preparateur:99").status_code, 400)
        self.assertIsNone(self.client.get("/__qui").get_json()["personne"])

    def test_mode_libre_normalise_la_cle_et_garde_le_nom(self):
        enregistres = []
        POSTE.declarer_personnes(self.app, {
            "mode": "libre",
            "liste": lambda: [],
            "enregistrer": enregistres.append,
        })
        self._activer()
        self._declarer(nom="  Élodie   Dupont ")
        personne = self.client.get("/__qui").get_json()["personne"]
        self.assertEqual(personne, {"cle": "elodie dupont", "nom": "Élodie   Dupont"})
        self.assertEqual(enregistres, ["Élodie   Dupont"])

    def test_personne_expire_au_changement_de_jour(self):
        POSTE.declarer_personnes(self.app, {
            "mode": "liste",
            "liste": lambda: [{"cle": "preparateur:12", "nom": "Alice"}],
        })
        self._activer()
        self._declarer(cle="preparateur:12")
        original = POSTE.date_du_jour
        POSTE.date_du_jour = lambda: "1999-01-01"
        self.addCleanup(setattr, POSTE, "date_du_jour", original)
        self.assertIsNone(self.client.get("/__qui").get_json()["personne"])
        # Le poste, lui, reste actif.
        self.assertIsNotNone(self.client.get("/__qui").get_json()["poste"])

    def test_declaration_refuse_une_redirection_externe(self):
        POSTE.declarer_personnes(self.app, {
            "mode": "liste",
            "liste": lambda: [{"cle": "preparateur:12", "nom": "Alice"}],
        })
        self._activer()
        reponse = self._declarer(cle="preparateur:12", next="https://exemple.test/piege")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(reponse.headers["Location"], "/")

    def test_personne_sans_poste_refusee(self):
        self.assertEqual(self._declarer(nom="Alice").status_code, 403)

    def test_auteur_trace_porte_cle_nom_et_poste(self):
        POSTE.declarer_personnes(self.app, {
            "mode": "liste",
            "liste": lambda: [{"cle": "preparateur:12", "nom": "Alice"}],
        })
        self._activer()
        self._declarer(cle="preparateur:12")
        auteur = self.client.get("/__qui").get_json()["auteur"]
        self.assertEqual(auteur["cle"], "preparateur:12")
        self.assertEqual(auteur["nom"], "Alice")
        self.assertEqual(auteur["poste_id"], self.poste["id"])
        self.assertEqual(auteur["poste_nom"], "Comptoir prêts")

    def test_auteur_trace_sans_poste_ni_session_reste_vide(self):
        auteur = self.client.get("/__qui").get_json()["auteur"]
        self.assertEqual(auteur["cle"], "")
        self.assertEqual(auteur["nom"], "")

    def test_normaliser_nom(self):
        cas = {
            "Élodie Dupont": "elodie dupont",
            "  JEAN-PIERRE   Martin ": "jean pierre martin",
            "O'Brien": "o brien",
            "": "",
            None: "",
        }
        for entree, attendu in cas.items():
            with self.subTest(entree=entree):
                self.assertEqual(POSTE.normaliser_nom(entree), attendu)


if __name__ == "__main__":
    unittest.main()
