"""Preuve navigateur : la saisie survit à une expiration de session.

Ce test démarre un vrai serveur Fabtrack puis pilote Chromium : il remplit une
mission, attend l'expiration (1 minute), clique sur Enregistrer, se reconnecte
et vérifie que la fenêtre revient avec le texte. Il contrôle aussi qu'une
mission enregistrée ne revient pas comme brouillon (pas de doublon).

Il n'est pas lancé par défaut (une minute d'attente) :

    FABSUITE_E2E=1 python -m unittest discover -s tests -t tests \
        -p "test_brouillon_navigateur.py"

Prérequis : `playwright install chromium` et ses bibliothèques système.
"""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import app as app_module
import models
from fabsuite_core.auth import AdminAuth, AuditLog

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - playwright absent
    sync_playwright = None

from werkzeug.serving import make_server

E2E = os.environ.get("FABSUITE_E2E") == "1"
IDLE_ENV = "FABSUITE_SESSION_IDLE_MINUTES"
MOT_DE_PASSE = "test1234"
TITRE = "Réparation imprimante 3D — atelier"
DESC = "Remplacer la buse, recalibrer le plateau et tester une impression."
CAPTURES = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "docs", "captures", "beta-2026-12-12",
)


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


def _fermer_fenetres(page, garder=None):
    page.evaluate(
        """(garder) => {
          document.querySelectorAll('.modal.show').forEach(m => {
            if (garder && m.id === garder) return;
            const inst = window.bootstrap && bootstrap.Modal.getInstance(m);
            if (inst) inst.hide(); else m.classList.remove('show');
          });
        }""",
        garder,
    )
    page.wait_for_timeout(500)


@unittest.skipUnless(E2E, "preuve navigateur : lancer avec FABSUITE_E2E=1")
@unittest.skipUnless(sync_playwright, "playwright introuvable")
class BrouillonNavigateurTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_data = models.DATA_DIR
        cls._orig_db = models.DB_PATH
        cls._tmp = tempfile.mkdtemp(prefix="fabtrack-e2e-brouillon-")
        models.DATA_DIR = cls._tmp
        models.DB_PATH = os.path.join(cls._tmp, "fabtrack.db")
        models.init_db()
        models.apply_starter_pack("empty")
        os.makedirs(CAPTURES, exist_ok=True)

        # Compte de test isolé : le dépôt ne dépend pas du vrai mot de passe.
        store = AdminAuth(cls._tmp)
        store.ensure_account()
        store.reset_password(MOT_DE_PASSE)
        app_module.app.extensions["fabsuite_auth"] = store
        app_module.app.extensions["fabsuite_audit"] = AuditLog(cls._tmp, "fabtrack")
        app_module.app.config.update(TESTING=True)
        app_module._db_initialized = False

        cls.server = make_server("127.0.0.1", 0, app_module.app)
        cls.base = "http://127.0.0.1:%s" % cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

        cls._playwright = sync_playwright().start()
        try:
            cls.browser = cls._playwright.chromium.launch(args=["--no-sandbox"])
        except Exception:
            # Version de Chromium déjà présente dans le cache, quand le
            # paquet playwright installé en attend une autre.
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
        models.DATA_DIR = cls._orig_data
        models.DB_PATH = cls._orig_db
        shutil.rmtree(cls._tmp, ignore_errors=True)

    def _connexion(self, page):
        # Garde l'URL courante quand elle porte déjà next=... après expiration.
        if page.locator("#username").count() == 0:
            page.goto(self.base + "/admin/login")
        page.fill("#username", "admin")
        page.fill("#password", MOT_DE_PASSE)
        page.click("button[type=submit]")
        page.wait_for_load_state("networkidle")

    def _missions(self):
        db = models.get_db()
        try:
            return db.execute("SELECT COUNT(*) AS n FROM missions").fetchone()["n"]
        finally:
            db.close()

    def test_saisie_survit_a_l_expiration_puis_disparait_apres_enregistrement(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            with patch.dict(os.environ, {IDLE_ENV: "1"}):
                self._connexion(page)
                page.goto(self.base + "/missions/")
                page.wait_for_load_state("networkidle")
                _fermer_fenetres(page)
                page.click("button:has-text('Nouvelle mission')")
                page.wait_for_selector("#modalMission.show")
                page.fill("#missionTitre", TITRE)
                page.fill("#missionDesc", DESC)
                page.wait_for_timeout(700)

                cles = page.evaluate(
                    "() => Object.keys(sessionStorage)"
                    ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
                )
                self.assertIn("fabsuite:brouillon:/missions/", cles)

                # L'expiration arrive pendant la saisie.
                page.wait_for_timeout(65000)
                page.evaluate(
                    """() => {
                      document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
                      document.querySelector('#modalMission .modal-footer .btn-success').click();
                    }"""
                )
                page.wait_for_url("**/admin/login**", timeout=20000)

                self._connexion(page)
                page.wait_for_url("**/missions/**", timeout=20000)
                page.wait_for_selector("#modalMission.show", timeout=10000)

                self.assertEqual(page.input_value("#missionTitre"), TITRE)
                self.assertEqual(page.input_value("#missionDesc"), DESC)
                self.assertEqual(self._missions(), 0)
                page.screenshot(
                    path=os.path.join(CAPTURES, "01-fabtrack-saisie-restauree.png"),
                    full_page=True,
                )

                # Deux clics de suite : la session est fraîche, la mission part
                # une seule fois (pas de doublon).
                page.evaluate(
                    """() => {
                      document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
                      const bouton = document.querySelector('#modalMission .modal-footer .btn-success');
                      bouton.click();
                      bouton.click();
                    }"""
                )
                page.wait_for_timeout(2500)
                self.assertEqual(self._missions(), 1)
                page.screenshot(
                    path=os.path.join(CAPTURES, "02-fabtrack-une-seule-mission.png"),
                    full_page=True,
                )

                # Le brouillon ne doit pas ressusciter la mission enregistrée.
                page.goto(self.base + "/historique")
                page.wait_for_load_state("networkidle")
                page.goto(self.base + "/missions/")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1500)
                _fermer_fenetres(page)
                self.assertFalse(page.locator("#modalMission.show").count())
                self.assertEqual(page.input_value("#missionTitre"), "")
                restants = page.evaluate(
                    "() => Object.keys(sessionStorage)"
                    ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
                )
                self.assertNotIn("fabsuite:brouillon:/missions/", restants)
        finally:
            page.close()

    def test_modification_restauree_ne_cree_pas_de_doublon(self):
        """Cas exact de Steven : modifier, expirer, se reconnecter, cliquer 2 fois."""
        db = models.get_db()
        try:
            mission_id = db.execute(
                "INSERT INTO missions (titre, description, statut, priorite, ordre, "
                "date_creation) VALUES (?, ?, 'a_faire', 0, 0, "
                "datetime('now','localtime'))",
                (TITRE, DESC),
            ).lastrowid
            db.commit()
        finally:
            db.close()

        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            with patch.dict(os.environ, {IDLE_ENV: "1"}):
                self._connexion(page)
                page.goto(self.base + "/missions/")
                page.wait_for_load_state("networkidle")
                _fermer_fenetres(page)
                page.click(f'.mission-card[data-id="{mission_id}"]')
                page.wait_for_selector("#modalMission.show")
                page.fill("#missionTitre", TITRE + " (modifiée)")
                page.wait_for_timeout(700)

                page.wait_for_timeout(65000)
                page.evaluate(
                    """() => {
                      document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
                      document.querySelector('#missionSaveBtn').click();
                    }"""
                )
                page.wait_for_url("**/admin/login**", timeout=20000)

                self._connexion(page)
                page.wait_for_url("**/missions/**", timeout=20000)
                page.wait_for_selector("#modalMission.show", timeout=10000)
                self.assertEqual(page.input_value("#missionId"), str(mission_id))
                self.assertEqual(
                    page.locator("#modalMissionTitle").inner_text(),
                    "Modifier la mission",
                )
                self.assertEqual(
                    page.input_value("#missionTitre"), TITRE + " (modifiée)"
                )
                page.screenshot(
                    path=os.path.join(
                        CAPTURES, "03-fabtrack-modification-restauree.png"
                    ),
                    full_page=True,
                )

                page.evaluate(
                    """() => {
                      const b = document.querySelector('#missionSaveBtn');
                      b.click();
                      b.click();
                    }"""
                )
                page.wait_for_timeout(2500)
                db = models.get_db()
                try:
                    lignes = db.execute(
                        "SELECT id, titre FROM missions WHERE id = ?",
                        (mission_id,),
                    ).fetchall()
                finally:
                    db.close()
                self.assertEqual(len(lignes), 1)
                self.assertEqual(lignes[0]["titre"], TITRE + " (modifiée)")
                self.assertFalse(page.locator("#modalMission.show").count())
                page.screenshot(
                    path=os.path.join(
                        CAPTURES, "04-fabtrack-modification-sans-doublon.png"
                    ),
                    full_page=True,
                )
        finally:
            page.close()
            db = models.get_db()
            try:
                db.execute("DELETE FROM missions WHERE id = ?", (mission_id,))
                db.commit()
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
