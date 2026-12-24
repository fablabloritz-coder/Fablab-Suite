"""Tests de fumée navigateur des cinq applications FabSuite.

Chaque application démarre sur un port libre avec une base temporaire, puis le
scénario vérifie le parcours anonyme, le refus d'une action admin, la connexion
par le secours local (sans Keycloak configuré, badge « Keycloak non configuré »),
le changement volontaire de mot de passe et l'accès admin. Les
applications concernées terminent par un parcours métier : bascule
FabHome grille/launchpad avec rafraîchissement des statuts, saisie Fabtrack,
prêt PretGo, ajout d'un slide FabBoard, ou préparation d'un master
FabInventory depuis une liste enregistrée puis import d'un scan avec alias du
catalogue, génération de la préparation depuis les importants et contrôle des
checklists par master et globale.
"""

import unittest

from playwright.sync_api import sync_playwright

from apps import SPECS
from business import BUSINESS_FLOWS
from support import SmokeRun


class SmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._playwright = sync_playwright().start()
        cls.browser = cls._playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._playwright.stop()

    def _run(self, key: str) -> None:
        new_password = f"E2e-{key}-2026!"
        with SmokeRun(SPECS[key], self.browser) as run:
            run.anonymous()
            run.protected_action()
            run.login_and_change_password(new_password)
            run.liberer_actions_proposees()
            business = BUSINESS_FLOWS.get(key)
            if business is not None:
                business(run)
            run.assert_no_page_errors()

    def test_fabhome(self):
        self._run("fabhome")

    def test_fabtrack(self):
        self._run("fabtrack")

    def test_pretgo(self):
        self._run("pretgo")

    def test_fabboard(self):
        self._run("fabboard")

    def test_fabinventory(self):
        self._run("fabinventory")
