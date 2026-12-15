"""Preuve navigateur : un nouveau prêt PretGo repart vierge.

Le brouillon commun garde une saisie en cours (rechargement, connexion), puis
disparaît après un prêt réussi ou un départ explicite : le prêt suivant ne
reprend ni la personne ni les objets du précédent. Plusieurs lignes libres
reviennent sans réinjecter une ligne supprimée.

    FABSUITE_E2E=1 python -m unittest discover -s tests \
        -p "test_brouillon_navigateur.py"
"""

import os
import shutil
import sys
import tempfile
import threading
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

os.environ["TESTING"] = "1"

import database  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - playwright absent
    sync_playwright = None

from werkzeug.serving import make_server  # noqa: E402

E2E = os.environ.get("FABSUITE_E2E") == "1"


def _fermer_modales(page):
    page.evaluate(
        """() => {
          document.querySelectorAll('.modal.show').forEach(m => {
            const inst = window.bootstrap && bootstrap.Modal.getInstance(m);
            if (inst) inst.hide(); else m.classList.remove('show');
          });
          document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
          document.body.classList.remove('modal-open');
        }"""
    )
    page.wait_for_timeout(300)


@unittest.skipUnless(E2E, "preuve navigateur : lancer avec FABSUITE_E2E=1")
@unittest.skipUnless(sync_playwright, "playwright introuvable")
class BrouillonPretGoNavigateurTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_db = database.DATABASE_PATH
        cls._orig_data = database.DATA_DIR
        cls._tmp = tempfile.mkdtemp(prefix="pretgo-e2e-brouillon-")
        database.DATA_DIR = cls._tmp
        database.DATABASE_PATH = os.path.join(cls._tmp, "test.db")
        database.init_db()

        import app as app_module

        app_module.app.config.update(TESTING=True, SECRET_KEY="test-pretgo-e2e")
        conn = database.get_db()
        try:
            conn.execute(
                "INSERT INTO personnes (nom, prenom, categorie) "
                "VALUES ('Durand', 'Alice', 'enseignant')"
            )
            conn.commit()
        finally:
            conn.close()

        cls.app_module = app_module
        cls.server = make_server("127.0.0.1", 0, app_module.app)
        cls.base = "http://127.0.0.1:%s" % cls.server.server_port
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls.thread.start()

        cls._playwright = sync_playwright().start()
        try:
            cls.browser = cls._playwright.chromium.launch(args=["--no-sandbox"])
        except Exception as exc:  # pragma: no cover - poste sans Chromium
            cls._playwright.stop()
            cls.server.shutdown()
            database.DATABASE_PATH = cls._orig_db
            database.DATA_DIR = cls._orig_data
            shutil.rmtree(cls._tmp, ignore_errors=True)
            raise unittest.SkipTest("chromium introuvable : %s" % exc)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()
        cls.server.shutdown()
        database.DATABASE_PATH = cls._orig_db
        database.DATA_DIR = cls._orig_data
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _prets(self):
        conn = database.get_db()
        try:
            return conn.execute("SELECT COUNT(*) FROM prets").fetchone()[0]
        finally:
            conn.close()

    def _cles_brouillon(self, page):
        return page.evaluate(
            "() => Object.keys(sessionStorage)"
            ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
        )

    def _choisir_personne(self, page):
        page.fill("#personne-search", "Durand")
        page.wait_for_selector("#autocomplete-results .autocomplete-item")
        page.locator("#autocomplete-results .autocomplete-item").first.click()

    def _formulaire_viere(self, page):
        self.assertEqual(page.input_value("#personne_id"), "")
        self.assertEqual(page.input_value("#personne-search"), "")
        self.assertTrue(page.locator("#personne-selected").is_hidden())
        self.assertEqual(
            page.locator('input[name="free_text_items[]"]').first.input_value(),
            "",
        )
        self.assertEqual(page.input_value("#notes"), "")
        self.assertNotIn(
            "fabsuite:brouillon:/nouveau-pret", self._cles_brouillon(page)
        )

    def test_brouillon_survit_au_rechargement_puis_nouveau_pret_viere(self):
        marker = "E2E prêt brouillon"
        marker_bis = "E2E prêt brouillon bis"
        page = self.browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            page.goto(self.base + "/nouveau-pret", wait_until="networkidle")
            page.wait_for_selector(
                '#formNouveauPret input[name="_csrf_token"]', state="attached"
            )
            _fermer_modales(page)
            self._choisir_personne(page)
            self.assertTrue(page.input_value("#personne_id"))
            page.locator('input[name="free_text_items[]"]').first.fill(marker)
            page.click("#btn-add-free-text")
            page.locator('input[name="free_text_items[]"]').nth(1).fill(
                marker_bis
            )
            page.fill("#notes", "Note du brouillon")
            page.wait_for_timeout(700)
            self.assertIn(
                "fabsuite:brouillon:/nouveau-pret", self._cles_brouillon(page)
            )

            # Rechargement de la page : la saisie en cours revient.
            page.reload(wait_until="networkidle")
            _fermer_modales(page)
            page.wait_for_function(
                "marker => document.querySelector('#personne_id')?.value"
                " && document.querySelector('#personne-selected')"
                "?.style.display !== 'none'"
                " && document.querySelectorAll("
                "'input[name=\"free_text_items[]\"]').length === 2"
                " && document.querySelector("
                "'input[name=\"free_text_items[]\"]')?.value === marker",
                arg=marker,
                timeout=10000,
            )
            self.assertEqual(
                page.input_value("#personne-search"), "Durand Alice"
            )
            self.assertEqual(page.input_value("#notes"), "Note du brouillon")
            self.assertEqual(
                page.locator('input[name="free_text_items[]"]').nth(1)
                .input_value(),
                marker_bis,
            )

            # Supprimer la première ligne puis en ajouter une ne doit pas
            # réinjecter l'ancienne valeur dans la nouvelle ligne.
            page.locator(".free-text-row .btn-remove-free-text").first.click()
            page.click("#btn-add-free-text")
            self.assertEqual(
                page.locator('input[name="free_text_items[]"]').nth(0)
                .input_value(),
                marker_bis,
            )
            self.assertEqual(
                page.locator('input[name="free_text_items[]"]').nth(1)
                .input_value(),
                "",
            )

            # Prêt validé : le brouillon doit disparaître.
            page.click("#btn-valider-pret")
            page.wait_for_selector("#modalEngagement.show")
            page.click("#btn-confirmer-pret")
            page.wait_for_function(
                "() => window.location.pathname === '/'", timeout=15000
            )
            self.assertEqual(self._prets(), 1)

            # Prêt suivant : formulaire vierge, aucune reprise automatique.
            page.goto(self.base + "/nouveau-pret", wait_until="networkidle")
            _fermer_modales(page)
            page.wait_for_timeout(500)
            self._formulaire_viere(page)

            # Brouillon abandonné : un départ explicite le vide, le prêt
            # suivant reste vierge.
            self._choisir_personne(page)
            page.locator('input[name="free_text_items[]"]').first.fill(
                "E2E abandon brouillon"
            )
            page.wait_for_timeout(600)
            page.locator("a.navbar-brand").click()
            page.wait_for_function(
                "() => window.location.pathname === '/'", timeout=15000
            )
            page.goto(self.base + "/nouveau-pret", wait_until="networkidle")
            _fermer_modales(page)
            page.wait_for_timeout(500)
            self._formulaire_viere(page)
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
