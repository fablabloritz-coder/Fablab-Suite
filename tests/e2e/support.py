"""Support commun des tests de fumée navigateur FabSuite."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from apps import AppSpec

ROOT = Path(__file__).resolve().parents[2]
SERVER = Path(__file__).with_name("server.py")
ARTIFACTS = ROOT / "artifacts" / "e2e"
LOGIN_PATH = "/admin/login"
E2E_ADMIN_PASSWORD = "E2e-Local-2026!"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class AppServer:
    """Une application lancée sur un port libre, avec un dossier temporaire."""

    def __init__(self, spec: AppSpec):
        self.spec = spec
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.data_dir = Path(
            tempfile.mkdtemp(prefix=f"fabsuite-e2e-{spec.key}-")
        )
        self.log_path = self.data_dir / "server.log"
        self.proc: subprocess.Popen | None = None
        self._log = None

    def start(self) -> None:
        env = os.environ.copy()
        # Le préfixe de bibliothèques et les polices du navigateur ne doivent
        # pas contaminer les processus Flask, qui utilisent le système.
        for key in ("LD_LIBRARY_PATH", "FONTCONFIG_FILE", "FONTCONFIG_PATH"):
            env.pop(key, None)
        env["PYTHONUNBUFFERED"] = "1"
        # Le banc E2E n'a pas d'agent de la suite : mode SSO, ou le changement
        # de mot de passe porte seulement sur le compte de secours local.
        env["FABSUITE_OIDC_ENABLED"] = "1"
        self._log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(
            [
                sys.executable,
                str(SERVER),
                self.spec.key,
                str(self.port),
                str(self.data_dir),
            ],
            cwd=str(ROOT / self.spec.cwd),
            stdout=self._log,
            stderr=subprocess.STDOUT,
            env=env,
        )
        try:
            self._wait_ready()
        except Exception:
            self.stop(cleanup=True)
            raise

    def _wait_ready(self) -> None:
        deadline = time.time() + 45
        url = self.base_url + LOGIN_PATH
        last_error = None
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(
                    f"{self.spec.key} s'est arrêté au démarrage "
                    f"(code {self.proc.returncode}).\n{self.log_tail()}"
                )
            try:
                with urllib.request.urlopen(url, timeout=1):
                    return
            except urllib.error.HTTPError:
                # Une réponse HTTP, même 404/500, prouve que le serveur écoute.
                return
            except Exception as exc:
                last_error = exc
                time.sleep(0.3)
        raise RuntimeError(
            f"{self.spec.key} ne répond pas sur {url} après 45 s "
            f"({last_error}).\n{self.log_tail()}"
        )

    def log_tail(self) -> str:
        try:
            content = self.log_path.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            return "(journal indisponible)"
        return "\n".join(content.splitlines()[-60:])

    def stop(self, cleanup: bool = True) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self._log is not None:
            self._log.close()
            self._log = None
        if cleanup:
            shutil.rmtree(self.data_dir, ignore_errors=True)


class SmokeRun:
    """Un scénario de fumée : serveur, navigateur et captures d'échec."""

    def __init__(self, spec: AppSpec, browser):
        self.spec = spec
        self.browser = browser
        self.server = AppServer(spec)
        self.context = None
        self.page = None
        self.console: list[str] = []
        self.page_errors: list[str] = []
        self.failed = False

    @property
    def base(self) -> str:
        return self.server.base_url

    def __enter__(self):
        self.server.start()
        try:
            self.context = self.browser.new_context(
                viewport=self.spec.viewport,
                locale="fr-FR",
            )
            self.page = self.context.new_page()
            self.page.set_default_timeout(15000)
            self.page.set_default_navigation_timeout(20000)
            self.page.on(
                "console",
                lambda msg: self.console.append(
                    f"[{msg.type}] {msg.text}"
                ),
            )
            self.page.on("pageerror", self._record_page_error)
        except Exception:
            self.server.stop(cleanup=True)
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.failed = True
        try:
            if self.context is not None:
                self.context.close()
        finally:
            self.server.stop(cleanup=not self.failed)
        return False

    @contextmanager
    def step(self, name: str):
        print(f"[e2e] {self.spec.key} — {name}")
        try:
            yield
        except Exception:
            self.failed = True
            self.capture(name)
            raise

    def capture(self, name: str) -> None:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        prefix = ARTIFACTS / f"{self.spec.key}-{name}-{stamp}"
        if self.page is not None:
            try:
                self.page.screenshot(
                    path=str(prefix) + ".png", full_page=True
                )
            except Exception as exc:
                self.console.append(f"[capture] screenshot impossible : {exc}")
            try:
                Path(str(prefix) + ".html").write_text(
                    self.page.content(), encoding="utf-8"
                )
            except Exception:
                pass
        details = [
            f"app: {self.spec.key}",
            f"étape: {name}",
            f"url: {self.page.url if self.page else '?'}",
            "",
            "Console:",
            *self.console[-80:],
            "",
            "Serveur:",
            self.server.log_tail(),
        ]
        Path(str(prefix) + ".txt").write_text(
            "\n".join(details), encoding="utf-8"
        )
        print(f"[e2e] échec capturé : {prefix}.png")

    def _record_page_error(self, exc) -> None:
        message = str(exc)
        self.page_errors.append(message)
        self.console.append(f"[pageerror] {message}")

    def assert_no_page_errors(self) -> None:
        """Échoue si le navigateur a laissé une exception JavaScript."""
        if not self.page_errors:
            return
        details = "\n".join(f"  - {error}" for error in self.page_errors)
        url = self.page.url if self.page is not None else "?"
        raise AssertionError(
            f"{self.spec.key} : exception(s) JavaScript non capturée(s) "
            f"sur {url} :\n{details}"
        )

    def dismiss_updates(self) -> None:
        """Ferme la modale des notes de version et les brouillons restaurés.

        Un rechargement peut rouvrir une modale de formulaire depuis le
        brouillon de saisie (`fabsuite:brouillon:`) : le test part d'une page
        neutre, sans état hérité de l'étape précédente.
        """
        if self.page.locator("#updatesModal").count():
            try:
                self.page.wait_for_selector(
                    "#updatesModal.show", timeout=2500
                )
            except PlaywrightTimeoutError:
                pass
            else:
                # Laisser la transition d'ouverture se terminer : un hide()
                # pendant l'animation est ignoré par Bootstrap.
                self.page.wait_for_timeout(500)
                # Fermeture par l'API : un clic sur la croix peut atteindre
                # un bouton de la page quand la modale disparaît sous le
                # curseur.
                self.page.evaluate(
                    """() => bootstrap.Modal
                        .getOrCreateInstance(
                            document.getElementById('updatesModal'))
                        .hide()"""
                )
                self.page.wait_for_selector("#updatesModal", state="hidden")

        self.page.evaluate(
            """() => {
                try {
                    for (let i = sessionStorage.length - 1; i >= 0; i--) {
                        const key = sessionStorage.key(i);
                        if (key && key.indexOf('fabsuite:brouillon:') === 0) {
                            sessionStorage.removeItem(key);
                        }
                    }
                } catch (e) {}
                document.querySelectorAll('.modal.show').forEach(el => {
                    bootstrap.Modal.getOrCreateInstance(el).hide();
                });
            }"""
        )
        # Une transition interrompue peut laisser le voile seul : il
        # intercepterait les clics du formulaire suivant.
        try:
            self.page.wait_for_selector(
                ".modal-backdrop", state="detached", timeout=2000
            )
        except PlaywrightTimeoutError:
            self.page.evaluate(
                """() => {
                    document.querySelectorAll('.modal-backdrop')
                        .forEach(el => el.remove());
                    document.body.classList.remove('modal-open');
                    document.body.style.removeProperty('padding-right');
                }"""
            )

    def liberer_actions_proposees(self) -> None:
        """Rend libres les actions « proposées » pour les parcours métier.

        Les scénarios métier ne testent pas la politique d'accès : celle-ci
        garde ses défauts dans test_acces_admin. Les actions toujours
        protégées restent verrouillées et leurs rares formulaires sont
        confirmés explicitement par ``confirmer_acces``.
        """
        reponse = self.context.request.get(self.base + "/acces-admin/api/policy")
        assert reponse.status == 200, (
            f"lecture politique : HTTP {reponse.status} {reponse.text()}"
        )
        actions = {}
        for app in reponse.json().get("apps", []):
            for row in app.get("actions", []):
                if row.get("level") == "checked" and not row.get("locked"):
                    actions[row["id"]] = "free"
        if not actions:
            return
        reponse = self.context.request.put(
            self.base + "/acces-admin/api/policy",
            data=json.dumps({"actions": actions}),
            headers={"Content-Type": "application/json"},
        )
        assert reponse.status == 200, (
            f"libération des actions proposées : HTTP {reponse.status} "
            f"{reponse.text()}"
        )

    def confirmer_acces(self, password: str | None = None) -> None:
        """Renseigne et valide la fenêtre ponctuelle d'un formulaire protégé.

        L'envoi natif qui suit recharge la page : on attend la navigation.
        Si le déverrouillage admin est encore valide (30 min après la
        connexion ou une confirmation), le formulaire part directement sans
        fenêtre : on attend simplement la fin de la navigation native.
        """
        dialogue = self.page.locator("dialog.fs-acces-demande[open]")
        try:
            dialogue.wait_for(state="visible", timeout=2000)
        except PlaywrightTimeoutError:
            self.page.wait_for_load_state("domcontentloaded")
            return
        dialogue.locator('input[type="password"]').fill(password or self.password)
        with self.page.expect_navigation(wait_until="domcontentloaded"):
            dialogue.locator("[data-fs-acces-confirmer]").click()
        dialogue.wait_for(state="hidden")

    def anonymous(self) -> None:
        with self.step("parcours-anonyme"):
            if self.spec.anonymous_login_required:
                # Application interne : l'accueil anonyme mène à la connexion
                # et l'API FabSuite refuse l'appel sans session admin.
                response = self.page.goto(
                    self.base + "/", wait_until="domcontentloaded"
                )
                status = response.status if response else "?"
                assert response is not None and response.ok, (
                    f"/ : HTTP {status}"
                )
                assert self.page.url.split("?")[0].endswith(LOGIN_PATH), (
                    f"/ : redirection attendue vers {LOGIN_PATH}, URL {self.page.url}"
                )
                assert "Espace administration" in self.page.content(), (
                    "page de connexion introuvable après redirection anonyme"
                )
                api = self.context.request.get(
                    self.base + "/api/fabsuite/health", max_redirects=0
                )
                assert api.status == 401, (
                    f"/api/fabsuite/health anonyme : HTTP {api.status} {api.text()}"
                )
                return
            for path, marker in self.spec.public_pages:
                response = self.page.goto(
                    self.base + path, wait_until="domcontentloaded"
                )
                status = response.status if response else "?"
                assert response is not None and response.ok, (
                    f"{path} : HTTP {status}"
                )
                if marker:
                    assert marker in self.page.content(), (
                        f"{path} : marqueur {marker!r} absent"
                    )

    def protected_action(self) -> None:
        with self.step("action-admin-refusee"):
            kwargs = {"method": "POST", "max_redirects": 0}
            if self.spec.protected_body == "csrf":
                self.page.goto(
                    self.base + LOGIN_PATH,
                    wait_until="domcontentloaded",
                )
                token = self.page.input_value(
                    'input[name="_csrf_token"]'
                )
                kwargs["form"] = dict(
                    self.spec.protected_payload, _csrf_token=token
                )
            elif self.spec.protected_body == "json":
                kwargs["data"] = json.dumps(self.spec.protected_payload)
                kwargs["headers"] = {"Content-Type": "application/json"}
            else:
                kwargs["form"] = self.spec.protected_payload

            response = self.context.request.fetch(
                self.base + self.spec.protected_path, **kwargs
            )
            location = response.headers.get("location", "")
            refused = response.status in (401, 403) or (
                response.status in (301, 302, 303, 307, 308)
                and "/admin/login" in location
            )
            assert refused, (
                f"{self.spec.protected_path} : HTTP {response.status} "
                f"Location={location!r} — l'action admin n'est pas protégée"
            )

    def login_and_change_password(self, new_password: str) -> None:
        """Connexion par le secours local (sans Keycloak), puis changement libre.

        Le banc n'a pas de Keycloak configuré : l'écran affiche le badge
        « Keycloak non configuré » et le formulaire local. Le compte de test a
        été créé dans le dossier temporaire ; le changement de mot de passe
        n'est plus imposé, le parcours le fait volontairement.
        """
        self.password = new_password
        with self.step("connexion-admin"):
            self.page.goto(
                self.base + LOGIN_PATH,
                wait_until="domcontentloaded",
            )
            assert "Keycloak non configuré" in self.page.content(), (
                "l'explication « Keycloak non configuré » est absente"
            )
            assert self.page.locator('input[name="password"]').count(), (
                "le formulaire de secours local n'est pas proposé"
            )
            self.page.fill('input[name="username"]', "admin")
            self.page.fill('input[name="password"]', E2E_ADMIN_PASSWORD)
            with self.page.expect_navigation(wait_until="domcontentloaded"):
                self.page.locator(
                    'form:has(input[name="password"]) button[type="submit"]'
                ).click()
            assert LOGIN_PATH not in self.page.url, (
                f"connexion locale refusée : {self.page.url}"
            )

        with self.step("changement-mot-de-passe"):
            self.page.goto(
                self.base + self.spec.forced_path,
                wait_until="domcontentloaded",
            )
            for field, value in zip(
                self.spec.change_fields,
                (E2E_ADMIN_PASSWORD, new_password, new_password),
            ):
                self.page.fill(f'input[name="{field}"]', value)
            self.page.locator(
                'form:has(input[name="new_password"]) button[type="submit"]'
            ).click(no_wait_after=True)
            # FabInventory redirige ; les autres affichent la page de succes
            # avec le lien « Continuer ».
            self.page.wait_for_function(
                "path => window.location.pathname === path "
                "|| !!document.querySelector('a.back')",
                arg=self.spec.after_change_path,
            )
            if self.page.locator("a.back").count():
                self.page.locator("a.back").click(no_wait_after=True)
                self.page.wait_for_function(
                    "path => window.location.pathname === path",
                    arg=self.spec.after_change_path,
                )

        # Depuis la politique de session commune, les réglages redemandent le
        # mot de passe (30 minutes). Le parcours le ressaisit comme un vrai
        # administrateur avant d'ouvrir les pages et les écritures de réglages.
        with self.step("deverrouillage-reglages"):
            self.page.goto(
                self.base + "/admin/unlock?next=/",
                wait_until="domcontentloaded",
            )
            if self.page.locator('input[name="password"]').count():
                self.page.fill('input[name="password"]', self.password)
                self.page.locator(
                    'form:has(input[name="password"]) button[type="submit"]'
                ).click(no_wait_after=True)
                self.page.wait_for_function(
                    "() => window.location.pathname === '/'", timeout=15000
                )
                self.page.wait_for_load_state("domcontentloaded")

        with self.step("admin-accessible"):
            response = self.page.goto(
                self.base + self.spec.admin_path,
                wait_until="domcontentloaded",
            )
            status = response.status if response else "?"
            assert response is not None and response.ok, (
                f"{self.spec.admin_path} : HTTP {status}"
            )
            if self.spec.admin_marker:
                assert self.spec.admin_marker in self.page.content(), (
                    f"{self.spec.admin_path} : marqueur "
                    f"{self.spec.admin_marker!r} absent"
                )
            # Les appels `context.request` du parcours métier ne passent pas
            # par le navigateur : ils doivent porter le jeton CSRF comme le
            # ferait le fetch de la page.
            token = self.page.get_attribute(
                'meta[name="csrf-token"]', "content"
            )
            assert token, "jeton CSRF absent de la page admin"
            self.context.set_extra_http_headers({"X-CSRF-Token": token})
