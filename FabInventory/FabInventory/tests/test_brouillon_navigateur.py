"""Preuve navigateur : saisie restaurée et administration ouverte d'un coup.

Ce test démarre un vrai serveur FabInventory puis pilote Chromium. Il remplit
une fiche master, provoque l'expiration de la session, se reconnecte, vérifie
que la saisie revient, puis ouvre les paramètres et l'export sans redemander le
mot de passe.

Il n'est pas lancé par défaut :

    FABSUITE_E2E=1 python -m unittest discover -s tests -t tests \
        -p "test_brouillon_navigateur.py"

Prérequis : `playwright install chromium` et ses bibliothèques système.
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-e2e-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "e2e-brouillon-tests-0123456789abcdef"
os.environ["ADMIN_PASSWORD"] = "e2e-password"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
CAPTURES = os.path.join(
    _APP_DIR, "docs", "captures", "beta-2026-12-12"
)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - playwright absent
    sync_playwright = None

from werkzeug.serving import make_server

from app import app, init_db

E2E = os.environ.get("FABSUITE_E2E") == "1"
IDLE_ENV = "FABSUITE_SESSION_IDLE_MINUTES"
PASSWORD = "e2e-password"
PC_NAME = "MASTER-E2E-SESSION"
LABEL = "Atelier E2E — saisie conservée"


def _chromium_du_cache():
    base = os.path.expanduser("~/.cache/ms-playwright")
    if not os.path.isdir(base):
        return None
    for nom in sorted(os.listdir(base), reverse=True):
        if not nom.startswith("chromium-"):
            continue
        for sous_dossier in ("chrome-linux", "chrome-linux64"):
            chemin = os.path.join(base, nom, sous_dossier, "chrome")
            if os.path.exists(chemin):
                return chemin
    return None


@unittest.skipUnless(E2E, "preuve navigateur : lancer avec FABSUITE_E2E=1")
@unittest.skipUnless(sync_playwright, "playwright introuvable")
class BrouillonFabInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with app.app_context():
            init_db()
        app.config.update(TESTING=True)

        cls.server = make_server("127.0.0.1", 0, app)
        cls.base = "http://127.0.0.1:%s" % cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        os.makedirs(CAPTURES, exist_ok=True)
        cls._playwright = sync_playwright().start()
        try:
            cls.browser = cls._playwright.chromium.launch(args=["--no-sandbox"])
        except Exception:
            # Version de Chromium déjà présente dans le cache, quand le paquet
            # playwright installé en attend une autre.
            chrome = _chromium_du_cache()
            if not chrome:
                cls._playwright.stop()
                raise unittest.SkipTest("chromium introuvable")
            try:
                cls.browser = cls._playwright.chromium.launch(
                    executable_path=chrome, args=["--no-sandbox"]
                )
            except Exception:
                cls._playwright.stop()
                raise unittest.SkipTest(
                    "chromium introuvable (bibliothèques système manquantes)"
                )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()
        cls.server.shutdown()
        shutil.rmtree(_MODULE_TMP, ignore_errors=True)

    def _connexion(self, page):
        """Se connecte en gardant l'URL courante, qui porte `next`."""
        if page.locator('input[name="username"]').count() == 0:
            page.goto(self.base + "/admin/login")
        page.fill('input[name="username"]', "admin")
        page.fill('input[name="password"]', PASSWORD)
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")

    def _fermer_nouveautes(self, page):
        """Le modal « Nouveautés » intercepte les clics : on le ferme."""
        page.evaluate(
            """() => {
              document.querySelectorAll('.modal.show').forEach(m => {
                const inst = window.bootstrap && bootstrap.Modal.getInstance(m);
                if (inst) inst.hide(); else m.classList.remove('show');
              });
              document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
            }"""
        )
        page.wait_for_timeout(400)

    def _brouillons(self, page):
        return page.evaluate(
            "() => Object.keys(sessionStorage)"
            ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
        )

    def test_saisie_restauree_apres_expiration_et_parametres_verrouilles(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            self._connexion(page)
            page.goto(self.base + "/master/new")
            page.wait_for_load_state("networkidle")
            page.fill('input[name="pc_name"]', PC_NAME)
            page.fill('input[name="label"]', LABEL)
            page.wait_for_timeout(700)

            self.assertIn(
                "fabsuite:brouillon:/master/new", self._brouillons(page)
            )

            # L'expiration arrive pendant la saisie. La limite est lue à
            # chaque requête : on la ramène à une minute le temps du
            # contrôle, sans modifier le code de l'application.
            with mock.patch.dict(os.environ, {IDLE_ENV: "1"}):
                page.wait_for_timeout(65000)
                page.reload()
                page.wait_for_url("**/admin/login**", timeout=20000)
                self.assertIn("session=expired", page.url)
            page.screenshot(
                path=os.path.join(CAPTURES, "1-connexion-redemandee.png"),
                full_page=True,
            )

            self._connexion(page)
            page.wait_for_url("**/master/new", timeout=20000)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)

            self.assertEqual(page.input_value('input[name="pc_name"]'), PC_NAME)
            self.assertEqual(page.input_value('input[name="label"]'), LABEL)
            self.assertIn(
                "Saisie restaurée après reconnexion.", page.content()
            )
            self._fermer_nouveautes(page)
            page.screenshot(
                path=os.path.join(CAPTURES, "2-saisie-restauree.png"),
                full_page=True,
            )

            # La même connexion ouvre les réglages, sans ressaisie.
            page.goto(self.base + "/admin/settings")
            page.wait_for_load_state("networkidle")
            self.assertNotIn("/admin/unlock", page.url)
            self.assertIn("Changer le mot de passe", page.content())
            page.screenshot(
                path=os.path.join(CAPTURES, "05-fabinventory-parametres-ouverts.png"),
                full_page=True,
            )

            # L'export annonce clairement qu'il ne traite que les demandes.
            page.goto(self.base + "/admin/export-pdf")
            page.wait_for_load_state("networkidle")
            self.assertIn("Export des demandes d'installation", page.content())
            page.screenshot(
                path=os.path.join(CAPTURES, "06-fabinventory-export-demandes.png"),
                full_page=True,
            )

            # Une écriture pleine page réussie efface son brouillon.
            page.goto(self.base + "/master/new")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
            self._fermer_nouveautes(page)
            page.fill('input[name="pc_name"]', "MASTER-E2E-ECRIT")
            page.fill('input[name="label"]', "Créé par le test")
            page.wait_for_timeout(700)
            page.click("button[type=submit]")
            page.wait_for_load_state("networkidle")
            page.goto(self.base + "/master/new")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
            self.assertEqual(page.input_value('input[name="pc_name"]'), "")
            self.assertNotIn(
                "fabsuite:brouillon:/master/new", self._brouillons(page)
            )

            # Même chose quand le formulaire poste vers une autre route que
            # celle de la page (pack minimal) : la clé est la page d'origine.
            page.goto(self.base + "/roadmap/minimal-pack")
            page.wait_for_load_state("networkidle")
            self._fermer_nouveautes(page)
            champ = 'form[action="/roadmap/minimal-pack/add"] input[name="software_name"]'
            page.fill(champ, "Pack-E2E")
            page.wait_for_timeout(700)
            page.click(
                'form[action="/roadmap/minimal-pack/add"] button[type=submit]'
            )
            page.wait_for_load_state("networkidle")
            page.goto(self.base + "/roadmap/minimal-pack")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
            self.assertEqual(page.input_value(champ), "")
            self.assertNotIn(
                "Pack-E2E",
                page.evaluate(
                    "() => sessionStorage.getItem("
                    "'fabsuite:brouillon:/roadmap/minimal-pack') || ''"
                ),
            )
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
