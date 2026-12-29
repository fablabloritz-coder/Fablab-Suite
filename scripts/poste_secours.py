#!/usr/bin/env python3
"""Page de secours locale des postes kiosque (FabBoard, PretGo, ...).

Sur un poste kiosque (l'ecran mural FabBoard, le comptoir PretGo), le
navigateur ouvre une petite page servie par le poste lui-meme, sur la boucle
locale uniquement (127.0.0.1). Cette page :

- porte le nom, le symbole et les couleurs d'identite de l'application ;
- dit clairement « Serveur injoignable. Nouvel essai... » ;
- reessaie toute seule a intervalle regulier et revient dans l'application
  des que le serveur FabLab Suite repond, sans aucune touche a presser.

Le poste sonde le serveur sur ``/api/fabsuite/health`` (une reponse HTTP
inferieure a 500 suffit : le serveur repond). Si le serveur tombe pendant que
l'application est affichee, le navigateur kiosque est relance sur la page de
secours locale ; quand le serveur revient, la page revient d'elle-meme dans
l'application.

Aucune dependance hors bibliotheque standard, aucun secret, aucune modification
des applications, de Keycloak ni des regles d'acces. La copie locale de la page
est ecrite dans ``%LOCALAPPDATA%\\FabSuite\\secours-poste`` (meme principe que
le secours hors ligne du lanceur, ``secours-hors-ligne``).

Usage :
    python scripts/poste_secours.py --app fabboard --url http://servlefchr:5580/ --kiosque
    python scripts/poste_secours.py --app pretgo --url http://servlefchr:5000/ --kiosque
"""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Sous-dossier local, voisin de « secours-hors-ligne » du lanceur Windows.
SOUS_DOSSIER_SECOURS = "secours-poste"
CHEMIN_SANTE = "/api/fabsuite/health"
INTERVALLE_DEFAUT = 5.0
DELAI_DEFAUT = 3.0
DELAI_PAGE_MS = 1000

# Couleurs d'identite de la suite (docs/STYLE-FABSUITE.md, section 5.3).
APPS = {
    "fabhome": {
        "nom": "FabHome",
        "emoji": "🏠",
        "accent_clair": "#f9dd70",
        "accent_fort": "#a16207",
        "texte_pastille": "#8a5205",
        "port_serveur": 3001,
        "port_secours": 3099,
    },
    "fabtrack": {
        "nom": "FabTrack",
        "emoji": "🛠️",
        "accent_clair": "#8FD9B6",
        "accent_fort": "#0E7C5A",
        "texte_pastille": "#0A5F45",
        "port_serveur": 5555,
        "port_secours": 5699,
    },
    "pretgo": {
        "nom": "PretGo",
        "emoji": "📦",
        "accent_clair": "#75c4ed",
        "accent_fort": "#0369a1",
        "texte_pastille": "#0b3d55",
        "port_serveur": 5000,
        "port_secours": 5099,
    },
    "fabboard": {
        "nom": "FabBoard",
        "emoji": "📺",
        "accent_clair": "#caade5",
        "accent_fort": "#6b21a8",
        "texte_pastille": "#5b1a8f",
        "port_serveur": 5580,
        "port_secours": 5589,
    },
    "fabinventory": {
        "nom": "FabInventory",
        "emoji": "💻",
        "accent_clair": "#fea087",
        "accent_fort": "#9a3412",
        "texte_pastille": "#7a2a0e",
        "port_serveur": 5590,
        "port_secours": 5799,
    },
}


# ============================================================
#  Adresses et verification
# ============================================================

def valider_url(url: str) -> str:
    """Valide l'adresse HTTP(S) de l'application, sans identifiants ni caractere de controle."""
    texte = str(url or "").strip()
    if not texte or any(
        caractere.isspace() or ord(caractere) < 0x20 or ord(caractere) == 0x7F for caractere in texte
    ):
        raise ValueError("adresse du serveur invalide")
    morceaux = urllib.parse.urlsplit(texte)
    if morceaux.scheme not in ("http", "https") or not morceaux.netloc:
        raise ValueError("adresse du serveur invalide (http:// ou https:// attendu)")
    if morceaux.username is not None or morceaux.password is not None:
        raise ValueError("aucun identifiant ne doit figurer dans l'adresse du serveur")
    if not texte.isascii():
        raise ValueError("adresse du serveur invalide (caracteres non ASCII : utilisez une adresse encodee)")
    return texte


def url_sante(url_app: str) -> str:
    """Adresse de sante FabSuite du serveur, quel que soit le chemin de l'application."""
    morceaux = urllib.parse.urlsplit(valider_url(url_app))
    return urllib.parse.urlunsplit((morceaux.scheme, morceaux.netloc, CHEMIN_SANTE, "", ""))


def verifier_serveur(url_app: str, timeout: float = DELAI_DEFAUT, ouvrir=None) -> bool:
    """Vrai si le serveur repond (statut HTTP < 500), faux sinon."""
    requete = urllib.request.Request(
        url_sante(url_app),
        headers={"User-Agent": "FabSuite-poste-secours"},
        method="GET",
    )
    fonction = ouvrir or urllib.request.urlopen
    try:
        with fonction(requete, timeout=timeout) as reponse:
            code = getattr(reponse, "status", None)
            if code is None:
                code = reponse.getcode()
            return 200 <= int(code) < 500
    except urllib.error.HTTPError as erreur:
        return int(erreur.code) < 500
    except Exception:
        return False


def dossier_secours_par_defaut() -> Path:
    """Dossier local de la copie de secours, comme le repli hors ligne du lanceur."""
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        return Path(local_appdata) / "FabSuite" / SOUS_DOSSIER_SECOURS
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    if xdg:
        return Path(xdg) / "FabSuite" / SOUS_DOSSIER_SECOURS
    return Path.home() / ".local" / "state" / "FabSuite" / SOUS_DOSSIER_SECOURS


def dossier_profil_par_defaut(app: str) -> Path:
    """Profil navigateur dedie au kiosque, pour ne jamais toucher aux autres fenetres."""
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        base = Path(local_appdata)
    else:
        xdg = os.environ.get("XDG_STATE_HOME", "").strip()
        base = Path(xdg) if xdg else Path.home() / ".local" / "state"
    return base / "FabSuite" / f"kiosque-{app}"


# ============================================================
#  Page de secours
# ============================================================

PAGE_SECOURS = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Secours — {nom}</title>
<style>
  * {{ box-sizing: border-box; }}
  html, body {{ height: 100%; margin: 0; }}
  body {{
    font-family: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif;
    background: #f6f7f9; color: #292d30;
    display: flex; flex-direction: column; min-height: 100vh;
    --accent-clair: {accent_clair};
    --accent-fort: {accent_fort};
    --accent-texte: {texte_pastille};
  }}
  .bande {{
    flex: none; height: 22px; background: var(--accent-clair);
    border-bottom: 7px solid var(--accent-fort);
  }}
  main {{
    flex: 1; display: flex; flex-direction: column; align-items: center;
    justify-content: center; text-align: center; padding: 3vh 5vw 2vh;
  }}
  .symbole {{
    width: clamp(120px, 13vw, 230px); height: clamp(120px, 13vw, 230px);
    display: flex; align-items: center; justify-content: center;
    font-size: clamp(68px, 8.6vw, 156px); line-height: 1;
    border-radius: 50%; background: var(--accent-clair);
    border: clamp(4px, 0.45vw, 9px) solid var(--accent-fort);
    margin-bottom: 2.4vh;
  }}
  .app {{
    margin: 0 0 1.4vh; font-size: clamp(26px, 2.6vw, 54px);
    font-weight: 800; color: var(--accent-texte);
    letter-spacing: 0.06em; text-transform: uppercase;
  }}
  h1 {{
    margin: 0; font-size: clamp(42px, 5.4vw, 112px); line-height: 1.05;
    font-weight: 800; letter-spacing: -0.01em;
  }}
  .message {{
    margin: 1.4vh 0 0; font-size: clamp(26px, 2.9vw, 60px); font-weight: 700;
    color: var(--accent-texte); display: inline-flex; align-items: center;
    gap: 0.45em;
  }}
  .point {{
    display: inline-block; width: 0.55em; height: 0.55em; border-radius: 50%;
    background: var(--accent-fort); animation: pulse 1.4s ease-in-out infinite;
    flex: none;
  }}
  @keyframes pulse {{
    0%, 100% {{ opacity: 1; transform: scale(1); }}
    50% {{ opacity: 0.35; transform: scale(0.8); }}
  }}
  .detail {{
    margin: 1.8vh 0 0; font-size: clamp(16px, 1.45vw, 30px); line-height: 1.35;
    color: #565d6b; max-width: 48em;
  }}
  .compteur {{
    margin: 1.4vh 0 0; font-size: clamp(14px, 1.15vw, 24px);
    font-weight: 600; color: #565d6b;
  }}
  footer {{
    flex: none; padding: 1.4vh 3vw; text-align: center;
    font-size: clamp(12px, 0.95vw, 19px); color: #565d6b;
    border-top: 2px solid #e3e5ea; background: #ffffff;
  }}
  footer strong {{ color: var(--accent-texte); }}
  @media (max-width: 700px) {{
    main {{ padding: 3vh 6vw; }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    .point {{ animation: none; }}
  }}
</style>
</head>
<body data-app="{cle}" data-nom="{nom}">
<header class="bande" aria-hidden="true"></header>
<main>
  <div class="symbole" aria-hidden="true">{emoji}</div>
  <p class="app">{nom}</p>
  <h1>Serveur injoignable.</h1>
  <p class="message" role="status" aria-live="polite"><span class="point" aria-hidden="true"></span>Nouvel essai…</p>
  <p class="detail">Le serveur FabLab Suite ne répond pas pour le moment. Aucune touche à presser : l'écran revient tout seul dans {nom} dès que le serveur répond.</p>
  <p class="compteur" id="compteur">Nouvel essai toutes les {secondes} s</p>
</main>
<footer><strong>FabLab Suite</strong> · Écran de secours local · {nom}</footer>
<script>
(function () {{
  var delai = {delai_ms};
  var secondes = {secondes};
  var essais = 0;
  var compteur = document.getElementById('compteur');
  function afficher(texte) {{
    if (compteur) {{ compteur.textContent = texte; }}
  }}
  function essayer() {{
    essais += 1;
    fetch('/etat', {{ cache: 'no-store' }})
      .then(function (reponse) {{
        if (!reponse.ok) {{ throw new Error('etat'); }}
        return reponse.json();
      }})
      .then(function (etat) {{
        if (etat && etat.en_ligne === true) {{
          window.location.replace('/ouvrir');
          return;
        }}
        var numero = (etat && etat.essais) ? etat.essais : essais;
        afficher('Essai n° ' + numero + ' · nouvel essai toutes les ' + secondes + ' s');
        window.setTimeout(essayer, delai);
      }})
      .catch(function () {{
        afficher('Essai n° ' + essais + ' · nouvel essai toutes les ' + secondes + ' s');
        window.setTimeout(essayer, delai);
      }});
  }}
  essayer();
}})();
</script>
</body>
</html>
"""


def page_secours(app: str, intervalle: float = INTERVALLE_DEFAUT) -> str:
    """Page HTML de secours de l'application, aux couleurs de son identite."""
    infos = APPS[app]
    secondes = max(1, int(round(float(intervalle))))
    return PAGE_SECOURS.format(
        cle=app,
        nom=html.escape(infos["nom"]),
        emoji=html.escape(infos["emoji"]),
        accent_clair=infos["accent_clair"],
        accent_fort=infos["accent_fort"],
        texte_pastille=infos["texte_pastille"],
        secondes=secondes,
        delai_ms=DELAI_PAGE_MS,
    )


def ecrire_page_locale(dossier, app: str, intervalle: float, port_local: int) -> Path:
    """Ecrit la copie locale de la page et son manifeste, comme le secours du lanceur."""
    racine = Path(dossier)
    racine.mkdir(parents=True, exist_ok=True)
    page = racine / f"{app}.html"
    page.write_text(page_secours(app, intervalle), encoding="utf-8")
    manifeste = {
        "schema": 1,
        "app": app,
        "nom": APPS[app]["nom"],
        "fichier": page.name,
        "adresse_locale": f"http://127.0.0.1:{int(port_local)}/",
        "intervalle_s": float(intervalle),
    }
    (racine / "secours.json").write_text(
        json.dumps(manifeste, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return page


# ============================================================
#  Surveillance et nouvel essai
# ============================================================

class EtatLocal:
    """Etat partage entre la surveillance et le petit serveur local."""

    def __init__(self, app: str, intervalle: float):
        self._verrou = threading.Lock()
        self._app = app
        self._intervalle = float(intervalle)
        self._en_ligne = False
        self._essais = 0

    @property
    def en_ligne(self) -> bool:
        with self._verrou:
            return self._en_ligne

    def maj(self, en_ligne: bool, essais: int | None = None) -> None:
        with self._verrou:
            self._en_ligne = bool(en_ligne)
            if essais is not None:
                self._essais = int(essais)

    def instantane(self) -> dict:
        with self._verrou:
            return {
                "app": self._app,
                "nom": APPS[self._app]["nom"],
                "en_ligne": self._en_ligne,
                "essais": self._essais,
                "intervalle": self._intervalle,
            }


class Surveillance:
    """Sonde le serveur a intervalle regulier et qualifie chaque essai."""

    def __init__(self, verifier, intervalle: float = INTERVALLE_DEFAUT, horloge=time.monotonic):
        self._verifier = verifier
        self.intervalle = max(0.2, float(intervalle))
        self._horloge = horloge
        self.en_ligne: bool | None = None
        self.essais = 0
        self.dernier_essai: float | None = None
        self._prochain: float | None = None

    def delai_restant(self) -> float:
        if self._prochain is None:
            return 0.0
        return max(0.0, self._prochain - self._horloge())

    def sonder_maintenant(self) -> str:
        """Execute un essai sans attendre et renvoie l'evenement correspondant."""
        avant = self.en_ligne
        self.essais += 1
        self.dernier_essai = self._horloge()
        self._prochain = self.dernier_essai + self.intervalle
        try:
            self.en_ligne = bool(self._verifier())
        except Exception:
            self.en_ligne = False
        if avant is None:
            return "premier_en_ligne" if self.en_ligne else "premier_hors_ligne"
        if avant and not self.en_ligne:
            return "tombe"
        if not avant and self.en_ligne:
            return "retour"
        return "stable_en_ligne" if self.en_ligne else "stable_hors_ligne"

    def attendre(self, arret: threading.Event) -> bool:
        """Attend le prochain essai ; renvoie False si l'arret est demande."""
        return not arret.wait(self.delai_restant())


def action_navigateur(evenement: str, navigateur_actif: bool) -> str:
    """Decision pour le navigateur kiosque apres un essai.

    - pas de navigateur vivant : le lancer (la page se redirige d'elle-meme si
      le serveur repond) ;
    - serveur qui tombe : relancer le navigateur sur la page de secours locale ;
    - retour du serveur : ne rien faire, la page de secours revient d'elle-meme
      dans l'application via /etat puis /ouvrir ;
    - etat stable : ne rien faire.
    """
    if not navigateur_actif:
        return "lancer"
    if evenement == "tombe":
        return "relancer"
    return "aucune"


# ============================================================
#  Petit serveur local (127.0.0.1 uniquement)
# ============================================================

CONSIGNE_SECURITE = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


class GestionnaireSecours(BaseHTTPRequestHandler):
    """Repond a /, /etat, /ouvrir et refuse le reste."""

    server_version = "FabSuiteSecoursLocal"
    sys_version = ""

    def log_message(self, format, *args):  # noqa: A002 - signature imposee
        return

    def _envoyer(self, code: int, corps: bytes = b"", type_mime: str = "text/html; charset=utf-8",
                 entetes: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CONSIGNE_SECURITE)
        self.send_header("X-Frame-Options", "DENY")
        for cle, valeur in (entetes or {}).items():
            self.send_header(cle, valeur)
        self.end_headers()
        if self.command != "HEAD" and corps:
            self.wfile.write(corps)

    def _chemin(self) -> str:
        return urllib.parse.urlsplit(self.path).path

    def do_GET(self):  # noqa: N802 - nom impose par BaseHTTPRequestHandler
        chemin = self._chemin()
        serveur = self.server
        if chemin in ("/", "/index.html"):
            self._envoyer(200, serveur.page)
            return
        if chemin == "/etat":
            corps = json.dumps(serveur.etat.instantane(), ensure_ascii=False).encode("utf-8")
            self._envoyer(200, corps, "application/json; charset=utf-8")
            return
        if chemin == "/ouvrir":
            destination = serveur.url_app if serveur.etat.en_ligne else "/"
            self._envoyer(302, b"Redirection...", entetes={"Location": destination})
            return
        if chemin == "/favicon.ico":
            self._envoyer(204)
            return
        self._envoyer(404, b"<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">"
                          b"<title>Introuvable</title><p>Page inconnue.</p></html>")

    def do_HEAD(self):  # noqa: N802 - nom impose par BaseHTTPRequestHandler
        self.do_GET()

    def _refuser(self):
        self._envoyer(405, b"Methode non autorisee.", "text/plain; charset=utf-8",
                      entetes={"Allow": "GET, HEAD"})

    do_POST = _refuser
    do_PUT = _refuser
    do_DELETE = _refuser
    do_PATCH = _refuser


class ServeurSecours(ThreadingHTTPServer):
    """Serveur HTTP local de la page de secours, lie a 127.0.0.1 seulement."""

    daemon_threads = True
    # Sous Windows, SO_REUSEADDR autoriserait deux postes a ecouter le meme port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, page: bytes, url_app: str, etat: EtatLocal, intervalle: float):
        self.page = page
        self.url_app = valider_url(url_app)
        self.etat = etat
        self.intervalle = float(intervalle)
        super().__init__(("127.0.0.1", int(port)), GestionnaireSecours)

    @property
    def port(self) -> int:
        return int(self.server_address[1])


def creer_serveur(app: str, url_app: str, port: int, etat: EtatLocal,
                  intervalle: float = INTERVALLE_DEFAUT) -> ServeurSecours:
    page = page_secours(app, intervalle).encode("utf-8")
    return ServeurSecours(port, page, url_app, etat, intervalle)


# ============================================================
#  Navigateur kiosque
# ============================================================

def trouver_navigateur() -> str | None:
    """Cherche Edge ou Chrome, dans le PATH puis aux emplacements Windows usuels."""
    for nom in ("msedge", "microsoft-edge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        chemin = shutil.which(nom)
        if chemin:
            return chemin
    if os.name == "nt":
        racines = [
            os.environ.get("PROGRAMFILES(X86)", ""),
            os.environ.get("PROGRAMFILES", ""),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        relatifs = [
            ("Microsoft", "Edge", "Application", "msedge.exe"),
            ("Google", "Chrome", "Application", "chrome.exe"),
        ]
        for racine in racines:
            if not racine:
                continue
            for relatif in relatifs:
                candidat = Path(racine).joinpath(*relatif)
                if candidat.is_file():
                    return str(candidat)
    return None


def commande_kiosque(executable, url_locale: str, dossier_profil) -> list[str]:
    """Commande du navigateur en mode kiosque, avec un profil dedie au poste."""
    return [
        str(executable),
        "--kiosk",
        f"--user-data-dir={Path(dossier_profil)}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--hide-crash-restore-bubble",
        "--disable-popup-blocking",
        "--disable-features=Translate,msEdgeTranslate",
        str(url_locale),
    ]


def arreter_processus(processus) -> None:
    """Arrete le navigateur kiosque et ses sous-processus, sans toucher aux autres fenetres."""
    if processus is None or processus.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(processus.pid), "/T", "/F"],
                capture_output=True, timeout=10, check=False,
            )
        except Exception:
            pass
        try:
            processus.wait(timeout=5)
        except Exception:
            pass
        return
    try:
        processus.terminate()
        processus.wait(timeout=5)
    except Exception:
        try:
            processus.kill()
        except Exception:
            pass


class NavigateurKiosque:
    """Cycle de vie du navigateur plein ecran du poste."""

    def __init__(self, url_locale: str, app: str, navigateur: str = "auto", dossier_profil=None,
                 lanceur=None):
        self.url_locale = str(url_locale)
        self.app = app
        self.navigateur = navigateur or "auto"
        self.dossier_profil = (
            Path(dossier_profil) if dossier_profil else dossier_profil_par_defaut(app)
        )
        self._lanceur = lanceur or subprocess.Popen
        self._processus = None

    def executable(self) -> str | None:
        if self.navigateur != "auto":
            return self.navigateur
        return trouver_navigateur()

    def actif(self) -> bool:
        return self._processus is not None and self._processus.poll() is None

    def lancer(self):
        if self.actif():
            return self._processus
        executable = self.executable()
        if not executable:
            raise RuntimeError(
                "Navigateur introuvable (Edge ou Chrome). Utilisez --navigateur <chemin>."
            )
        self.dossier_profil.mkdir(parents=True, exist_ok=True)
        commande = commande_kiosque(executable, self.url_locale, self.dossier_profil)
        options = {}
        if os.name == "nt":
            options["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            options["start_new_session"] = True
        self._processus = self._lanceur(commande, **options)
        return self._processus

    def arreter(self) -> None:
        if self._processus is None:
            return
        arreter_processus(self._processus)
        self._processus = None


# ============================================================
#  Poste complet (serveur local + surveillance + navigateur)
# ============================================================

def journal(message: str) -> None:
    print(f"[poste-secours] {time.strftime('%H:%M:%S')} {message}", flush=True)


class PosteSecours:
    """Assemble le serveur local, la surveillance et le navigateur kiosque."""

    def __init__(self, app: str, url_app: str, *, intervalle: float = INTERVALLE_DEFAUT,
                 delai: float = DELAI_DEFAUT, port: int | None = None, url_locale: str | None = None,
                 navigateur=None, dossier_secours=None, verifier=None, etat: EtatLocal | None = None,
                 serveur: ServeurSecours | None = None, horloge=time.monotonic):
        infos = APPS[app]
        self.app = app
        self.url_app = valider_url(url_app)
        self.intervalle = max(0.2, float(intervalle))
        self.delai = max(0.2, float(delai))
        self.port = int(port if port is not None else infos["port_secours"])
        self.url_locale = url_locale or f"http://127.0.0.1:{self.port}/"
        self.etat = etat or EtatLocal(app, self.intervalle)
        self.surveillance = Surveillance(
            verifier or (lambda: verifier_serveur(self.url_app, timeout=self.delai)),
            intervalle=self.intervalle,
            horloge=horloge,
        )
        self.dossier_secours = Path(dossier_secours) if dossier_secours else None
        self.serveur = serveur or creer_serveur(
            app, self.url_app, self.port, self.etat, self.intervalle
        )
        self.navigateur = navigateur
        self.arret = threading.Event()
        self._navigateur_signale = False

    def preparer(self) -> None:
        if self.dossier_secours is not None:
            try:
                ecrire_page_locale(self.dossier_secours, self.app, self.intervalle, self.serveur.port)
            except OSError as erreur:
                journal(f"Copie locale de la page non ecrite ({erreur}) ; la page reste servie.")

    def traiter_evenement(self, evenement: str) -> str:
        self.etat.maj(self.surveillance.en_ligne is True, self.surveillance.essais)
        if self.navigateur is None:
            return "aucune"
        decision = action_navigateur(evenement, self.navigateur.actif())
        if decision == "lancer":
            self._lancer_navigateur()
        elif decision == "relancer":
            self.navigateur.arreter()
            self._lancer_navigateur()
        return decision

    def _lancer_navigateur(self) -> None:
        try:
            self.navigateur.lancer()
            self._navigateur_signale = False
        except Exception as erreur:
            if not self._navigateur_signale:
                journal(f"Navigateur kiosque non lance : {erreur}")
                self._navigateur_signale = True

    def journaliser(self, evenement: str) -> None:
        if evenement == "premier_hors_ligne":
            journal(
                "Serveur injoignable : page de secours locale affichee. "
                f"Nouvel essai toutes les {self.intervalle:g} s."
            )
        elif evenement == "premier_en_ligne":
            journal("Serveur joignable : ouverture de l'application.")
        elif evenement == "tombe":
            journal("Le serveur ne repond plus : retour a la page de secours locale.")
        elif evenement == "retour":
            journal("Le serveur repond de nouveau : retour automatique dans l'application.")

    def executer(self) -> None:
        self.preparer()
        self.etat.maj(False, 0)
        fil = threading.Thread(
            target=self.serveur.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True
        )
        fil.start()
        journal(
            f"{APPS[self.app]['nom']} : page de secours locale sur "
            f"http://127.0.0.1:{self.serveur.port}/ (serveur surveille : {self.url_app})"
        )
        try:
            while not self.arret.is_set():
                evenement = self.surveillance.sonder_maintenant()
                self.traiter_evenement(evenement)
                self.journaliser(evenement)
                self.surveillance.attendre(self.arret)
        finally:
            if self.navigateur is not None:
                self.navigateur.arreter()
            self.serveur.shutdown()
            self.serveur.server_close()
            fil.join(timeout=2)


# ============================================================
#  Ligne de commande
# ============================================================

def construire_parseur() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        description="Page de secours locale d'un poste kiosque FabLab Suite."
    )
    parseur.add_argument("--app", required=True, choices=sorted(APPS),
                         help="application du poste (fabboard, pretgo, ...)")
    parseur.add_argument("--url", default=None,
                         help="adresse de l'application sur le serveur "
                              "(defaut : http://localhost:<port de l'application>/)")
    parseur.add_argument("--port", type=int, default=None,
                         help="port local de la page de secours (127.0.0.1 uniquement)")
    parseur.add_argument("--intervalle", type=float, default=INTERVALLE_DEFAUT,
                         help="secondes entre deux essais vers le serveur (defaut : 5)")
    parseur.add_argument("--delai", type=float, default=DELAI_DEFAUT,
                         help="delai maximal d'un essai, en secondes (defaut : 3)")
    parseur.add_argument("--kiosque", action="store_true",
                         help="lancer et surveiller le navigateur plein ecran")
    parseur.add_argument("--navigateur", default="auto",
                         help="chemin de msedge/chrome (defaut : detection automatique)")
    parseur.add_argument("--dossier-secours", default=None,
                         help="dossier de la copie locale de la page "
                              "(defaut : %%LOCALAPPDATA%%\\FabSuite\\secours-poste)")
    parseur.add_argument("--sans-copie-locale", action="store_true",
                         help="ne pas ecrire la copie locale de la page")
    return parseur


def main(argv=None) -> int:
    args = construire_parseur().parse_args(argv)
    infos = APPS[args.app]
    url_app = args.url or f"http://localhost:{infos['port_serveur']}/"
    try:
        url_app = valider_url(url_app)
    except ValueError as erreur:
        print(f"[ERREUR] {erreur}", file=sys.stderr)
        return 2
    try:
        port = int(args.port if args.port is not None
                   else (os.environ.get("FABSUITE_SECOURS_PORT") or infos["port_secours"]))
    except ValueError:
        print("[ERREUR] port local invalide", file=sys.stderr)
        return 2
    if not 1 <= port <= 65535:
        print("[ERREUR] port local hors limites (1 a 65535)", file=sys.stderr)
        return 2

    navigateur = None
    if args.kiosque:
        navigateur = NavigateurKiosque(
            f"http://127.0.0.1:{port}/", args.app, navigateur=args.navigateur
        )
        if not navigateur.executable():
            print(
                "[ERREUR] Navigateur introuvable (Edge ou Chrome). "
                "Utilisez --navigateur <chemin>.",
                file=sys.stderr,
            )
            return 2

    dossier = None
    if not args.sans_copie_locale:
        dossier = args.dossier_secours or str(dossier_secours_par_defaut())

    try:
        poste = PosteSecours(
            args.app, url_app,
            intervalle=args.intervalle, delai=args.delai, port=port,
            navigateur=navigateur, dossier_secours=dossier,
        )
    except OSError as erreur:
        print(f"[ERREUR] Port local {port} indisponible ou serveur non demarre : {erreur}",
              file=sys.stderr)
        return 2
    except ValueError as erreur:
        print(f"[ERREUR] {erreur}", file=sys.stderr)
        return 2

    def arreter(*_args):
        poste.arret.set()

    for nom_signal in ("SIGINT", "SIGTERM"):
        signal_ = getattr(signal, nom_signal, None)
        if signal_ is not None:
            try:
                signal.signal(signal_, arreter)
            except (ValueError, OSError):
                pass

    try:
        poste.executer()
    except KeyboardInterrupt:
        poste.arret.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
