"""Socle du chasseur de bugs : constats, serveur local, vérifications communes.

Le chasseur réutilise l'infrastructure des tests de fumée (`tests/e2e`) : chaque
application démarre dans un dossier temporaire, avec une base vide et un compte
admin d'usine. Rien ne touche une installation réelle.
"""

from __future__ import annotations

import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E2E = ROOT / "tests" / "e2e"
if str(E2E) not in sys.path:
    sys.path.insert(0, str(E2E))

from apps import SPECS  # noqa: E402
from support import AppServer  # noqa: E402

DB_FILES = {
    "pretgo": "gestion_prets.db",
    "fabtrack": "fabtrack.db",
    "fabhome": "fabhome.db",
    "fabboard": "fabboard.db",
    "fabinventory": "fabinventory.db",
}

ORDRE_GRAVITE = {"bloquant": 0, "genant": 1, "cosmetique": 2}

# Bruit réseau du bac à sable : les CDN ne répondent pas hors ligne. Ce n'est
# pas un bug de l'application, donc on ne le signale pas.
BRUIT_RESEAU = re.compile(
    r"(favicon"
    r"|net::ERR_(NAME_NOT_RESOLVED|CONNECTION|INTERNET_DISCONNECTED"
    r"|ADDRESS_UNREACHABLE|CONNECTION_REFUSED)"
    r"|Failed to load resource)"
)


class LimiteAtteinte(Exception):
    """Le plafond de bugs est atteint : le passage s'arrête proprement."""


@dataclass
class Finding:
    """Un bug reproductible, tel qu'il entre dans le rapport."""

    gravite: str
    titre: str
    app: str
    ecran: str
    etapes: list[str]
    attendu: str
    obtenu: str
    capture: str = ""
    fichier: str = ""
    correctif: str = ""
    cle: str = ""
    commande: str = ""


@dataclass
class Passage:
    """Trace d'un passage : ce qui a tourné, ce qui n'a pas pu tourner."""

    apps: list[str] = field(default_factory=list)
    modes: list[str] = field(default_factory=list)
    viewports: list[int] = field(default_factory=list)
    graine: int = 0
    debut: str = ""
    fin: str = ""
    limites: list[str] = field(default_factory=list)
    scenarios: list[str] = field(default_factory=list)
    comparaison: dict = field(default_factory=dict)
    pannes: list[str] = field(default_factory=list)
    commande: str = ""


class Hunter:
    """Un passage : un navigateur, une application à la fois, une liste de bugs."""

    def __init__(self, max_bugs: int = 20, captures: Path | None = None,
                 graine: int = 20261211):
        self.max_bugs = max_bugs
        self.captures = captures or (ROOT / "tools" / "bug_hunter" / "captures")
        self.graine = graine
        self.findings: list[Finding] = []
        self._cles: set[str] = set()
        self.passage = Passage(graine=graine)
        self.browser = None
        self.context = None
        self.page = None
        self.server: AppServer | None = None
        self.app = ""
        self.ecran = ""
        self.etapes: list[str] = []
        self.console: list[str] = []
        self.page_errors: list[str] = []
        self.dialogs: list[str] = []
        self._captures = 0
        self._modale_vue = False
        self._chauffes: set[str] = set()
        self.mot_de_passe_admin = "Chasseur-2026!"

    # ── cycle de vie ─────────────────────────────────────────
    def ouvrir_navigateur(self, playwright) -> None:
        self.browser = playwright.chromium.launch()

    def fermer_navigateur(self) -> None:
        if self.browser is not None:
            self.browser.close()
            self.browser = None

    def demarrer(self, app: str, viewport: dict) -> None:
        """Démarre l'application sur une base neuve et ouvre une page."""
        self.fermer_app()
        spec = SPECS[app]
        self.app = app
        self.server = AppServer(spec)
        self.server.start()
        self.context = self.browser.new_context(
            viewport=viewport, locale="fr-FR"
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(15000)
        self.page.set_default_navigation_timeout(20000)
        self.page.on("console", self._sur_console)
        self.page.on("pageerror", self._sur_pageerror)
        self.page.on("dialog", self._sur_dialogue)
        self.console.clear()
        self.page_errors.clear()
        self.dialogs.clear()
        self._modale_vue = False
        self._chauffes = set()

    def fermer_app(self) -> None:
        if self.context is not None:
            try:
                self.context.close()
            except Exception:
                pass
            self.context = None
        self.page = None
        if self.server is not None:
            self.server.stop(cleanup=True)
            self.server = None

    @property
    def base(self) -> str:
        return self.server.base_url if self.server else ""

    # ── écoute du navigateur ─────────────────────────────────
    def _sur_console(self, message) -> None:
        if message.type == "error":
            self.console.append(message.text)

    def _sur_pageerror(self, erreur) -> None:
        self.page_errors.append(str(erreur))

    def _sur_dialogue(self, dialogue) -> None:
        """Retient le texte d'une alerte native : c'est souvent le seul message."""
        self.dialogs.append(dialogue.message)
        dialogue.accept()

    # ── constats ─────────────────────────────────────────────
    def add(self, gravite: str, titre: str, attendu: str, obtenu: str,
            fichier: str = "", correctif: str = "", capture: bool = True,
            cle: str | None = None, commande: str = "") -> None:
        """Ajoute un bug. Lève LimiteAtteinte au-delà du plafond."""
        if len(self.findings) >= self.max_bugs:
            raise LimiteAtteinte()
        cle = cle or f"{self.app}|{titre}|{obtenu[:80]}"
        if cle in self._cles:
            return
        self._cles.add(cle)
        chemin = self.capture(titre) if capture else ""
        self.findings.append(Finding(
            gravite=gravite,
            titre=titre,
            app=self.app,
            ecran=self.ecran,
            etapes=list(self.etapes),
            attendu=attendu,
            obtenu=obtenu,
            capture=chemin,
            fichier=fichier,
            correctif=correctif,
            cle=cle,
            commande=commande,
        ))

    def capture(self, nom: str) -> str:
        if self.page is None:
            return ""
        self._captures += 1
        self.captures.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", nom.lower()).strip("-")[:50]
        chemin = self.captures / f"{self._captures:02d}-{slug}.png"
        try:
            self.page.screenshot(path=str(chemin), full_page=True)
        except Exception:
            return ""
        try:
            return str(chemin.relative_to(ROOT))
        except ValueError:
            return str(chemin)

    def etape(self, *gestes: str) -> None:
        """Fixe l'écran courant et les étapes de reproduction."""
        self.ecran = gestes[0]
        self.etapes = list(gestes)

    # ── vérifications communes ───────────────────────────────
    def verifier_console(self) -> None:
        for message in self.page_errors:
            self.add(
                "bloquant",
                "Exception JavaScript non capturée",
                "Aucune exception JavaScript dans la console.",
                message,
                fichier="static/js/",
                correctif="Corriger l'exception à sa première ligne de pile.",
            )
        self.page_errors.clear()
        for message in self.console:
            if BRUIT_RESEAU.search(message):
                continue
            self.add(
                "genant",
                "Erreur dans la console du navigateur",
                "Console sans erreur.",
                message,
                fichier="static/js/",
            )
        self.console.clear()

    def verifier_ecran(self) -> None:
        """Écran blanc : page sans texte visible ni titre."""
        try:
            texte = self.page.inner_text("body").strip()
        except Exception:
            texte = ""
        titres = self.page.locator("h1, h2, h3").count()
        if len(texte) < 30 and titres == 0:
            self.add(
                "bloquant",
                "Écran blanc",
                "La page affiche un titre et du contenu.",
                f"Page presque vide ({len(texte)} caractères visibles).",
                fichier="templates/",
            )

    def fermer_modales(self) -> None:
        """Ferme la modale des notes de version et les voiles résiduels.

        Sans cela, la modale « Nouveautés de la mise à jour » intercepte tous
        les clics : le chasseur ne verrait que des timeouts, pas des bugs.
        Elle s'ouvre après un appel réseau, donc on l'attend une fois par
        contexte ; ensuite la signature est mémorisée par l'application.
        """
        if not self._modale_vue and self.page.locator("#updatesModal").count():
            try:
                self.page.wait_for_selector("#updatesModal.show", timeout=2000)
            except Exception:
                pass
            else:
                self.page.wait_for_timeout(400)
                try:
                    self.page.evaluate(
                        """() => bootstrap.Modal.getOrCreateInstance(
                            document.getElementById('updatesModal')).hide()"""
                    )
                    self.page.wait_for_selector(
                        "#updatesModal", state="hidden", timeout=3000)
                except Exception:
                    pass
            self._modale_vue = True
        try:
            self.page.evaluate(
                """() => {
                    document.querySelectorAll('.modal.show').forEach(el => {
                        try {
                            bootstrap.Modal.getOrCreateInstance(el).hide();
                        } catch (e) {}
                    });
                    document.querySelectorAll('.modal-backdrop')
                        .forEach(el => el.remove());
                    document.body.classList.remove('modal-open');
                    document.body.style.removeProperty('padding-right');
                }"""
            )
        except Exception:
            pass
        self.page.wait_for_timeout(200)

    def goto(self, chemin: str, attente: str = "domcontentloaded"):
        """Ouvre une page, mesure le temps et vérifie 500, écran blanc, console.

        La première visite d'un chemin sert de chauffe : le démarrage à froid
        du serveur ne compte pas comme une lenteur de la page.
        """
        if chemin not in self._chauffes:
            try:
                self.page.goto(self.base + chemin, wait_until=attente)
                self.page.wait_for_timeout(150)
            except Exception:
                pass
            self._chauffes.add(chemin)
        debut = time.monotonic()
        try:
            reponse = self.page.goto(self.base + chemin, wait_until=attente)
        except Exception as erreur:
            if "ERR_ABORTED" not in str(erreur):
                raise
            # Une navigation précédente (déverrouillage, redirection) peut
            # encore être en vol : on laisse finir puis on réessaie une fois.
            self.page.wait_for_timeout(600)
            reponse = self.page.goto(self.base + chemin, wait_until=attente)
        duree = time.monotonic() - debut
        self.page.wait_for_timeout(400)
        self.fermer_modales()
        statut = reponse.status if reponse else 0
        if statut >= 500:
            self.add(
                "bloquant",
                f"Erreur {statut} sur {chemin}",
                "La page répond en 200.",
                f"HTTP {statut} sur {chemin}.",
                fichier="routes/",
            )
        elif statut >= 400:
            self.add(
                "genant",
                f"Erreur {statut} sur {chemin}",
                "La page répond en 200.",
                f"HTTP {statut} sur {chemin}.",
                fichier="routes/",
            )
        if duree > 2.0:
            self.add(
                "genant",
                f"Page lente : {chemin}",
                "La page s'ouvre en moins de deux secondes.",
                f"{duree:.1f} s pour {chemin}.",
                fichier="routes/",
            )
        self.verifier_ecran()
        self.verifier_console()
        return reponse

    def attendre_texte(self, texte: str, delai: int = 4000) -> bool:
        try:
            self.page.wait_for_function(
                "t => document.body.innerText.includes(t)", arg=texte,
                timeout=delai,
            )
            return True
        except Exception:
            return False

    def exiger(self, condition: bool, gravite: str, titre: str, attendu: str,
               obtenu: str, fichier: str = "", correctif: str = "") -> bool:
        if not condition:
            self.add(gravite, titre, attendu, obtenu, fichier, correctif)
        return condition

    # ── base de test ─────────────────────────────────────────
    def db(self, app: str | None = None, ecriture: bool = False) -> sqlite3.Connection:
        """Connexion à la base de test de l'application courante."""
        app = app or self.app
        chemin = Path(self.server.data_dir) / DB_FILES[app]
        if ecriture:
            conn = sqlite3.connect(str(chemin))
        else:
            conn = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def valeur(self, requete: str, params: tuple = ()) -> object:
        conn = self.db()
        try:
            ligne = conn.execute(requete, params).fetchone()
            return ligne[0] if ligne else None
        finally:
            conn.close()

    # ── connexion admin ──────────────────────────────────────
    def connexion_admin(self, mot_de_passe: str | None = None,
                        deverrouiller: str = "/") -> None:
        """Connexion admin, changement de mot de passe imposé, déverrouillage.

        Idempotent : un scénario peut l'appeler après un autre sans rouvrir
        une session déjà active. Le déverrouillage vaut pour une seule
        destination : `deverrouiller` indique la page à ouvrir ensuite.
        """
        mot_de_passe = mot_de_passe or self.mot_de_passe_admin
        spec = SPECS[self.app]
        self.etape("Connexion administrateur", "Ouvrir /admin/login",
                   "Saisir admin / 1234", "Valider")
        self.goto("/admin/login")
        if self.page.locator('input[name="username"]').count():
            self.page.fill('input[name="username"]', "admin")
            self.page.fill('input[name="password"]', "1234")
            self.page.locator(
                'form:has(input[name="password"]) button[type="submit"]'
            ).click(no_wait_after=True)
            self.page.wait_for_function(
                "p => window.location.pathname === p", arg=spec.forced_path
            )
            self.page.wait_for_load_state("domcontentloaded")
            self.etape("Changement de mot de passe imposé",
                       "Remplir les trois champs", "Valider")
            for champ, valeur in zip(
                spec.change_fields, ("1234", mot_de_passe, mot_de_passe)
            ):
                self.page.fill(f'input[name="{champ}"]', valeur)
            self.page.locator(
                'form:has(input[name="new_password"]) button[type="submit"]'
            ).click(no_wait_after=True)
            self.page.wait_for_function(
                "p => window.location.pathname === p",
                arg=spec.after_change_path,
            )
            self.page.wait_for_load_state("domcontentloaded")
            self.mot_de_passe_admin = mot_de_passe
        self.etape("Déverrouillage des réglages",
                   f"Ouvrir /admin/unlock?next={deverrouiller}",
                   "Saisir le mot de passe")
        self.goto(f"/admin/unlock?next={deverrouiller}")
        if self.page.locator('input[name="password"]').count():
            self.page.fill('input[name="password"]', mot_de_passe)
            self.page.locator(
                'form:has(input[name="password"]) button[type="submit"]'
            ).click(no_wait_after=True)
            # Le POST de déverrouillage redirige : attendre de quitter la
            # page, sinon la navigation suivante est avortée en plein vol.
            try:
                self.page.wait_for_function(
                    "() => !window.location.pathname.endsWith('/unlock')",
                    timeout=10000,
                )
            except Exception:
                pass
        try:
            self.page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass
        self.verifier_console()

    # ── divers ───────────────────────────────────────────────
    def note_limite(self, texte: str) -> None:
        if texte not in self.passage.limites:
            self.passage.limites.append(texte)

    def horodatage(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
