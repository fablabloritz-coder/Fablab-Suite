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
from fabsuite_core.auth import (
    AdminAuth,
    AuditLog,
    init_shared_admin_session,
    shared_session_cookie_name,
    shared_session_enabled,
)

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
SECRET_PARTAGE = "secret-e2e-session-partagee-0123456789"


def _enregistrer_session_partagee():
    """Enregistre la garde commune avant la première requête du serveur E2E.

    Flask refuse before_request une fois l'application lancée ; le module est
    importé avant le démarrage du serveur. La garde ne fait rien sans secret :
    le secret n'est posé que le temps de l'enregistrement, puis pendant le test
    qui vérifie la suppression du cookie commun par une autre application.
    """
    deja = any(
        getattr(fonction, "__name__", "") == "_sync_shared_admin"
        for fonction in app_module.app.before_request_funcs.get(None, [])
    )
    if not deja and not shared_session_enabled():
        os.environ["FABSUITE_SESSION_SECRET"] = SECRET_PARTAGE
        try:
            init_shared_admin_session(app_module.app, app_name="fabtrack")
        finally:
            os.environ.pop("FABSUITE_SESSION_SECRET", None)
    # En production, init_admin_auth enregistre la session partagée avant la
    # garde CSRF ; on replace la garde au même endroit.
    fonctions = app_module.app.before_request_funcs.get(None, [])
    noms = [getattr(fonction, "__name__", "") for fonction in fonctions]
    if "_sync_shared_admin" in noms and "_protect_csrf" in noms:
        synchro = fonctions.pop(noms.index("_sync_shared_admin"))
        noms = [getattr(fonction, "__name__", "") for fonction in fonctions]
        fonctions.insert(noms.index("_protect_csrf"), synchro)


_enregistrer_session_partagee()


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
        db = models.get_db()
        try:
            db.execute(
                "INSERT INTO preparateurs (nom, actif) VALUES (?, 1)",
                ("E2E Préparateur",),
            )
            db.execute(
                "INSERT INTO types_activite (nom, unite_defaut, actif) "
                "VALUES (?, ?, 1)",
                ("Impression 3D", "g"),
            )
            db.execute(
                "INSERT INTO types_activite (nom, unite_defaut, actif) "
                "VALUES (?, ?, 1)",
                ("Découpe Laser", "m²"),
            )
            db.execute(
                "INSERT INTO referents (nom, categorie, actif) VALUES (?, ?, 1)",
                ("Référent Test", "Professeur"),
            )
            db.commit()
        finally:
            db.close()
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

    def _missions(self, titre=None):
        db = models.get_db()
        try:
            if titre is None:
                return db.execute(
                    "SELECT COUNT(*) AS n FROM missions"
                ).fetchone()["n"]
            return db.execute(
                "SELECT COUNT(*) AS n FROM missions WHERE titre = ?", (titre,)
            ).fetchone()["n"]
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


    def test_saisie_fabtrack_survit_a_la_demande_de_connexion_admin(self):
        """Référent, poids, surface et unité reviennent après connexion admin."""
        marker = "E2E reprise saisie admin"
        date_voulue = "2026-01-15T10:30"
        page = self.browser.new_page(viewport={"width": 1440, "height": 1000})
        try:
            self._connexion(page)
            page.goto(self.base + "/", wait_until="networkidle")
            _fermer_fenetres(page)
            page.wait_for_selector(
                '#currentUser option:not([value=""])', state="attached"
            )
            page.select_option("#currentUser", label="E2E Préparateur")
            page.wait_for_selector("[data-action-id] .activity-type-btn")

            # Référent choisi dans la liste.
            page.fill("#referent_search", "Référent Test")
            page.wait_for_selector(
                "#referent_suggestions .lookup-suggestion-item"
            )
            page.click("#referent_suggestions .lookup-suggestion-item")
            page.fill("#projet_nom", marker)
            page.fill("#date_saisie", date_voulue)

            # Action 1 : Impression 3D, poids et commentaire.
            card1 = page.locator('[data-action-id="1"]')
            card1.locator(
                ".activity-type-btn", has_text="Impression 3D"
            ).click()
            card1.locator(".f-poids").fill("150.5")
            card1.locator(".f-commentaire").fill("Pièce 3D")

            # Action 2 : Découpe Laser en cm, surface saisie à la main.
            page.click('button[onclick="addAction()"]')
            page.wait_for_selector('[data-action-id="2"]')
            card2 = page.locator('[data-action-id="2"]')
            card2.locator(
                ".activity-type-btn", has_text="Découpe Laser"
            ).click()
            card2.locator(
                ".unit-tabs .filter-tab", has_text="cm"
            ).click()
            card2.locator(".f-longueur").fill("50")
            card2.locator(".f-largeur").fill("40")
            card2.locator(".f-surface").fill("0.25")
            card2.locator(".f-commentaire").fill("Plaque découpée")
            page.wait_for_timeout(700)

            cles = page.evaluate(
                "() => Object.keys(sessionStorage)"
                ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
            )
            self.assertIn("fabsuite:brouillon:/", cles)

            # Plus de session admin : la validation demande la connexion.
            page.context.clear_cookies()
            page.click("#submitBtn")
            page.wait_for_url("**/admin/login**", timeout=20000)

            # Rien n'a été enregistré sans admin.
            db = models.get_db()
            try:
                avant = db.execute(
                    "SELECT COUNT(*) AS n FROM consommations "
                    "WHERE projet_nom = ?",
                    (marker,),
                ).fetchone()["n"]
            finally:
                db.close()
            self.assertEqual(avant, 0)

            self._connexion(page)
            page.wait_for_function(
                "() => window.location.pathname === '/'", timeout=20000
            )
            page.wait_for_selector("[data-action-id] .activity-type-btn")
            _fermer_fenetres(page)
            page.wait_for_function(
                "marker => document.querySelector('#projet_nom')?.value === marker"
                " && document.querySelectorAll('[data-action-id]').length === 2"
                " && document.querySelector('[data-action-id=\"2\"] .f-surface')"
                "?.value === '0.25'",
                arg=marker,
                timeout=15000,
            )
            _fermer_fenetres(page)

            self.assertEqual(page.input_value("#projet_nom"), marker)
            self.assertEqual(page.input_value("#date_saisie"), date_voulue)
            self.assertTrue(page.input_value("#referent_ids"))
            self.assertIn(
                "Référent Test",
                page.locator("#referent_selected").inner_text(),
            )

            self.assertEqual(
                card1.locator(".f-type-activite").input_value() != "", True
            )
            self.assertEqual(card1.locator(".f-poids").input_value(), "150.5")
            self.assertEqual(
                card1.locator(".f-commentaire").input_value(), "Pièce 3D"
            )
            self.assertEqual(
                card2.locator(".f-type-activite").input_value() != "", True
            )
            self.assertEqual(
                card2.locator(".unit-tabs .filter-tab.active").inner_text(),
                "cm",
            )
            self.assertEqual(
                card2.locator(".unit-label").first.inner_text(), "cm"
            )
            self.assertEqual(card2.locator(".f-longueur").input_value(), "50")
            self.assertEqual(card2.locator(".f-largeur").input_value(), "40")
            self.assertEqual(card2.locator(".f-surface").input_value(), "0.25")
            self.assertEqual(
                card2.locator(".f-commentaire").input_value(),
                "Plaque découpée",
            )

            # Prête à valider : une seule saisie, avec référent et valeurs.
            page.on("dialog", lambda dialog: dialog.accept())
            page.click("#submitBtn")
            page.wait_for_function(
                "marker => (document.querySelector('#recentTable')"
                "?.innerText || '').includes(marker)",
                arg=marker,
                timeout=15000,
            )
            db = models.get_db()
            try:
                lignes = db.execute(
                    "SELECT id, poids_grammes, surface_m2, commentaire "
                    "FROM consommations WHERE projet_nom = ? ORDER BY id",
                    (marker,),
                ).fetchall()
                liens = db.execute(
                    "SELECT cr.referent_id FROM consommation_referents cr "
                    "JOIN consommations c ON c.id = cr.consommation_id "
                    "WHERE c.projet_nom = ?",
                    (marker,),
                ).fetchall()
            finally:
                db.close()
            self.assertEqual(len(lignes), 2)
            self.assertEqual(lignes[0]["poids_grammes"], 150.5)
            self.assertEqual(lignes[1]["surface_m2"], 0.25)
            self.assertEqual(len(liens), 2)
            self.assertTrue(all(row["referent_id"] for row in liens))
            restants = page.evaluate(
                "() => Object.keys(sessionStorage)"
                ".filter(k => k.indexOf('fabsuite:brouillon:') === 0)"
            )
            self.assertNotIn("fabsuite:brouillon:/", restants)
        finally:
            page.close()
            db = models.get_db()
            try:
                db.execute(
                    "DELETE FROM consommations WHERE projet_nom = ?", (marker,)
                )
                db.commit()
            finally:
                db.close()


    def test_visiteur_connexion_puis_validation_avec_csrf_actif(self):
        """Signalé par Steven : visiteur, connexion, brouillon restauré, validation.

        Le contrôle CSRF reste actif (`TESTING=False`) et la session partagée
        de la suite aussi : après la première reconnexion, le cookie commun est
        supprimé comme le ferait une autre application ouverte dans le
        navigateur. La validation redemande alors la connexion au lieu de
        répondre « Jeton CSRF manquant ou invalide », restaure la saisie, puis
        aboutit avec le jeton de la nouvelle session.
        """
        titre = TITRE + " (visiteur)"
        capture_dir = os.environ.get("FABSUITE_CAPTURE_DIR")
        if capture_dir:
            os.makedirs(capture_dir, exist_ok=True)
        ancien_testing = app_module.app.config.get("TESTING", False)
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            app_module.app.config["TESTING"] = False
            with patch.dict(
                os.environ, {"FABSUITE_SESSION_SECRET": SECRET_PARTAGE}
            ):
                page.goto(self.base + "/missions/")
                page.wait_for_load_state("networkidle")
                _fermer_fenetres(page)
                page.click("button:has-text('Nouvelle mission')")
                page.wait_for_selector("#modalMission.show")
                page.fill("#missionTitre", titre)
                page.fill("#missionDesc", DESC)
                page.wait_for_timeout(700)

                # Visiteur : la validation demande la connexion admin.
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
                self.assertEqual(page.input_value("#missionTitre"), titre)
                self.assertEqual(page.input_value("#missionDesc"), DESC)
                self.assertEqual(self._missions(titre), 0)
                if capture_dir:
                    page.screenshot(
                        path=os.path.join(capture_dir, "01-brouillon-restaure.png"),
                        full_page=True,
                    )

                # Une autre application de la suite supprime le cookie commun.
                nom_cookie = shared_session_cookie_name()
                self.assertTrue(
                    any(c["name"] == nom_cookie for c in page.context.cookies())
                )
                page.context.clear_cookies(name=nom_cookie)

                # La validation redemande la connexion, sans refus CSRF.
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
                self.assertEqual(page.input_value("#missionTitre"), titre)
                self.assertEqual(self._missions(titre), 0)
                if capture_dir:
                    page.screenshot(
                        path=os.path.join(
                            capture_dir,
                            "02-brouillon-restaure-cookie-commun-supprime.png",
                        ),
                        full_page=True,
                    )

                # Validation : la mission part avec le jeton de la nouvelle
                # session.
                with page.expect_response(
                    lambda r: "/missions/api/create" in r.url
                    and r.request.method == "POST",
                    timeout=15000,
                ) as reponse:
                    page.evaluate(
                        """() => {
                          document.querySelectorAll('.modal-backdrop').forEach(b => b.remove());
                          document.querySelector('#missionSaveBtn').click();
                        }"""
                    )
                self.assertEqual(reponse.value.status, 201)
                page.wait_for_timeout(1200)
                self.assertFalse(page.locator("#modalMission.show").count())
                self.assertEqual(self._missions(titre), 1)
                if capture_dir:
                    page.screenshot(
                        path=os.path.join(capture_dir, "03-mission-creee.png"),
                        full_page=True,
                    )
        finally:
            app_module.app.config["TESTING"] = ancien_testing
            page.close()
            db = models.get_db()
            try:
                db.execute("DELETE FROM missions WHERE titre = ?", (titre,))
                db.commit()
            finally:
                db.close()

    def test_quitter_le_poste_confirme_coupe_la_session_et_vide_les_brouillons(self):
        """« Quitter le poste » : Annuler garde tout ; confirmer reste sur la page."""
        page = self.browser.new_page(viewport={"width": 1440, "height": 900})
        capture_dir = os.environ.get("FABSUITE_CAPTURE_DIR")
        try:
            self._connexion(page)
            page.goto(self.base + "/missions/")
            page.wait_for_load_state("networkidle")
            _fermer_fenetres(page)
            page.click("button:has-text('Nouvelle mission')")
            page.wait_for_selector("#modalMission.show")
            page.fill("#missionTitre", TITRE)
            page.fill("#missionDesc", DESC)
            page.wait_for_timeout(700)
            _fermer_fenetres(page)
            page.evaluate(
                """() => {
                  sessionStorage.setItem('fabsuite:brouillon:test-local', '{\"x\":1}');
                  localStorage.setItem('fabsuite:brouillon:test-local', '{\"x\":1}');
                }"""
            )

            # Annuler ne coupe rien et ne touche pas au brouillon.
            page.click(".fs-profil-bouton")
            page.wait_for_selector(".fs-profil-menu:not([hidden])")
            if capture_dir:
                page.screenshot(path=os.path.join(capture_dir, "menu-quitter-poste.png"))
            page.click("[data-fs-quitter-poste]")
            page.wait_for_selector("dialog.fs-verrou[open]")
            self.assertIn("Le poste sera verrouillé.", page.locator("dialog.fs-verrou").inner_text())
            if capture_dir:
                page.screenshot(
                    path=os.path.join(capture_dir, "confirmation-quitter-poste.png")
                )
            page.click("dialog.fs-verrou [data-fs-verrou-annuler]")
            page.wait_for_timeout(200)
            self.assertFalse(page.locator("dialog.fs-verrou[open]").count())
            self.assertIn("/missions/", page.url)
            self.assertTrue(
                page.evaluate(
                    "() => Object.keys(sessionStorage)"
                    ".some(k => k.indexOf('fabsuite:brouillon:') === 0)"
                )
            )

            # Confirmer : la page reste affichée avec le message, le menu
            # repasse en non connecté et les brouillons sont effacés.
            page.click(".fs-profil-bouton")
            page.wait_for_selector(".fs-profil-menu:not([hidden])")
            page.click("[data-fs-quitter-poste]")
            page.wait_for_selector("dialog.fs-verrou[open]")
            page.click("dialog.fs-verrou [data-fs-verrou-confirmer]")
            page.wait_for_selector("[data-fs-sortie]", timeout=15000)
            self.assertIn("/missions/", page.url)
            self.assertNotIn("/admin/login", page.url)
            self.assertIn(
                "Le poste est verrouillé. La session est fermée.",
                page.locator("[data-fs-sortie]").inner_text(),
            )
            if capture_dir:
                page.screenshot(
                    path=os.path.join(capture_dir, "apres-quitter-poste.png")
                )
            restants = page.evaluate(
                """() => ({
                  session: Object.keys(sessionStorage)
                    .filter(k => k.indexOf('fabsuite:brouillon:') === 0),
                  local: Object.keys(localStorage)
                    .filter(k => k.indexOf('fabsuite:brouillon:') === 0)
                })"""
            )
            self.assertEqual(restants, {"session": [], "local": []})

            # Le menu compte propose la reconnexion vers la page courante.
            page.click(".fs-profil-bouton")
            page.wait_for_selector(".fs-profil-menu:not([hidden])")
            self.assertIn("Non connecté", page.locator(".fs-profil-menu").inner_text())
            lien = page.locator(
                ".fs-profil-menu a:has-text('Se connecter')"
            ).first
            self.assertIn("/admin/login", lien.get_attribute("href"))
            self.assertIn("missions", lien.get_attribute("href"))

            # La session est bien fermée côté serveur : écriture refusée.
            # Requête hors page pour ne pas déclencher le repli 401 existant
            # de l'application, qui renvoie normalement vers la connexion.
            refus = page.context.request.post(
                self.base + "/api/preparateurs",
                data="{}",
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(refus.status, 401)
            self.assertIn("/missions/", page.url)

            # Le bouton Connexion ramène sur la même page après connexion.
            cible = page.locator(
                "[data-fs-sortie] a.fs-sortie-lien"
            ).get_attribute("href")
            self.assertIn("/admin/login", cible)
            self.assertIn("missions", cible)
            page.goto(self.base + cible)
            self.assertIn("next=", page.url)
            self._connexion(page)
            page.wait_for_url("**/missions/**", timeout=15000)
            self.assertIn("/missions/", page.url)
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()
