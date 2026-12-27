"""Envoi minimal des erreurs non gérées des applications vers GlitchTip.

Chaque application fournit sa DSN par la variable d'environnement
``GLITCHTIP_DSN_<APP>`` (par exemple ``GLITCHTIP_DSN_FABHOME``). Une DSN
absente, vide ou invalide désactive complètement l'envoi : aucun journal,
aucune erreur, aucun fil réseau.

L'envoi utilise uniquement la bibliothèque standard (API Sentry « store » de
GlitchTip) et le signal Flask ``got_request_exception``. Il ne remplace pas les
gestionnaires d'erreurs des applications. Un thread daemon consomme une file
bornée, sans nouvelle tentative : une panne ou une lenteur de GlitchTip ne
bloque jamais une requête et ne crée pas de boucle.

Aucune donnée de formulaire, aucun en-tête, cookie, paramètre de requête ni
variable locale n'est envoyé. Le message d'exception est filtré (mots de passe,
jetons, cookies, adresses de courriel, contenus entre guillemets) et tronqué.
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import traceback
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import uuid4

from flask.signals import got_request_exception

from . import __version__

__all__ = ["analyser_dsn", "construire_evenement", "filtrer_donnees", "init_glitchtip"]

_PREFIXE_DSN = "GLITCHTIP_DSN_"
_TIMEOUT_DEFAUT = 2.5
_FILE_MAX_DEFAUT = 32
_TAILLE_MESSAGE_MAX = 2000
_FILTRE = "[filtré]"

_CLE_SENSIBLE = re.compile(
    r"(pass(?:word|wd)?|pwd|mot[_ ]de[_ ]passe|secret|token|jeton|"
    r"auth(?:orization)?|cookie|session|api[_-]?key|private[_-]?key|"
    r"credit|email|mail|eleve|etudiant|student|prenom|"
    r"(?:^|[_-])nom(?:$|[_-])|username|formulaire|form|body|payload|files)",
    re.IGNORECASE,
)
_AFFECTATION_SENSIBLE = re.compile(
    r"(?i)\b(password|passwd|pwd|mot de passe|mot_de_passe|secret|token|jeton|"
    r"cookie|authorization|session|api[_-]?key|private[_-]?key|"
    r"élève|eleve|étudiant|etudiant|personne|utilisateur|nom|prénom|prenom)"
    r"(\s*[:=]\s*)([^\s,;\"']+)"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_ENTRE_GUILLEMETS = re.compile(r'"[^"\n]*(?:"|$)|\'[^\'\n]*(?:\'|$)')
_IDENTITE = re.compile(
    r"(?i)\b(?:élève|eleve|étudiant|etudiant|personne|utilisateur|nom|prénom|prenom)\b"
)


@dataclass(frozen=True)
class DsnGlitchtip:
    """DSN validée : URL d'envoi et clé publique (jamais journalisée)."""

    endpoint: str
    cle: str = field(repr=False)

    @property
    def entete_auth(self) -> str:
        return (
            "Sentry sentry_version=7, "
            f"sentry_client=fabsuite-core/{__version__}, "
            f"sentry_key={self.cle}"
        )


def _nettoyer_texte(texte: Any, limite: int = _TAILLE_MESSAGE_MAX) -> str:
    """Retire les motifs sensibles d'un texte technique avant envoi."""
    try:
        valeur = str(texte)[: limite * 2]
    except Exception:
        return _FILTRE
    valeur = _BEARER.sub(lambda m: f"{m.group(1)} {_FILTRE}", valeur)
    valeur = _AFFECTATION_SENSIBLE.sub(
        lambda m: f"{m.group(1)}{m.group(2)}{_FILTRE}", valeur
    )
    valeur = _EMAIL.sub(_FILTRE, valeur)
    valeur = _ENTRE_GUILLEMETS.sub(_FILTRE, valeur)
    identite = _IDENTITE.search(valeur)
    if identite is not None:
        valeur = valeur[: identite.end()] + " " + _FILTRE
    if len(valeur) > limite:
        valeur = valeur[:limite] + "…"
    return valeur


def filtrer_donnees(valeur: Any) -> Any:
    """Copie filtrée d'une structure : clés sensibles et textes nettoyés."""
    if isinstance(valeur, dict):
        resultat: dict[str, Any] = {}
        for cle, contenu in valeur.items():
            if _CLE_SENSIBLE.search(str(cle)):
                resultat[str(cle)] = _FILTRE
            else:
                resultat[str(cle)] = filtrer_donnees(contenu)
        return resultat
    if isinstance(valeur, (list, tuple)):
        return [filtrer_donnees(element) for element in valeur]
    if isinstance(valeur, str):
        return _nettoyer_texte(valeur)
    if valeur is None or isinstance(valeur, (bool, int, float)):
        return valeur
    return _nettoyer_texte(valeur)


def analyser_dsn(dsn: Any) -> DsnGlitchtip | None:
    """Valide une DSN GlitchTip/Sentry et construit l'URL du endpoint store.

    Retourne ``None`` sans exception pour toute DSN absente ou invalide.
    """
    try:
        if not isinstance(dsn, str):
            return None
        brut = dsn.strip()
        if not brut or any(
            ord(caractere) < 32 or ord(caractere) == 127 or caractere.isspace()
            for caractere in brut
        ):
            return None
        morceaux = urllib.parse.urlsplit(brut)
        if morceaux.scheme not in ("http", "https"):
            return None
        if not morceaux.hostname or morceaux.query or morceaux.fragment:
            return None
        if morceaux.password is not None:
            return None
        cle = morceaux.username or ""
        if not re.fullmatch(r"[0-9a-fA-F]{32}", cle):
            return None
        port = morceaux.port  # lève ValueError si le port est invalide
        hote = morceaux.hostname
        if ":" in hote and not hote.startswith("["):
            hote = f"[{hote}]"
        if port is not None:
            hote = f"{hote}:{port}"
        segments = [segment for segment in morceaux.path.split("/") if segment]
        if not segments:
            return None
        identifiant = segments[-1]
        if not re.fullmatch(r"[0-9]+", identifiant) or identifiant == "0":
            return None
        prefixe = "/" + "/".join(segments[:-1]) if len(segments) > 1 else ""
        endpoint = f"{morceaux.scheme}://{hote}{prefixe}/api/{identifiant}/store/"
        return DsnGlitchtip(endpoint=endpoint, cle=cle.lower())
    except (TypeError, ValueError):
        return None


def _resume_requete() -> dict[str, str] | None:
    """Méthode et URL sans paramètres, sans corps ni en-têtes ni cookies."""
    try:
        from flask import has_request_context, request

        if not has_request_context():
            return None
        morceaux = urllib.parse.urlsplit(request.base_url)
        url = f"{morceaux.scheme}://{morceaux.netloc}{morceaux.path}"
        return {"method": request.method, "url": url}
    except Exception:
        return None


def _cadres(exception: BaseException) -> list[dict[str, Any]]:
    cadres: list[dict[str, Any]] = []
    trace = getattr(exception, "__traceback__", None)
    if trace is None:
        return cadres
    try:
        for frame in traceback.extract_tb(trace):
            cadres.append(
                {
                    "filename": frame.filename,
                    "function": frame.name,
                    "lineno": frame.lineno,
                    "in_app": True,
                }
            )
    except Exception:
        return []
    return cadres


def construire_evenement(
    exception: BaseException,
    app_name: str,
    requete: dict[str, Any] | None = None,
    horodatage: float | None = None,
) -> dict[str, Any]:
    """Construit un événement Sentry/GlitchTip sans données personnelles."""
    nom_app = re.sub(r"[^a-z0-9_-]+", "", str(app_name or "app").lower()) or "app"
    type_exception = type(exception).__name__ if exception is not None else "Exception"
    try:
        message = _nettoyer_texte(exception)
    except Exception:
        message = ""
    valeur_exception: dict[str, Any] = {
        "type": type_exception,
        "value": message,
        "mechanism": {"type": "generic", "handled": False, "synthetic": False},
    }
    cadres = _cadres(exception) if exception is not None else []
    if cadres:
        valeur_exception["stacktrace"] = {"frames": cadres}
    evenement: dict[str, Any] = {
        "event_id": uuid4().hex,
        "timestamp": time.time() if horodatage is None else float(horodatage),
        "platform": "python",
        "level": "error",
        "logger": "fabsuite",
        "sdk": {"name": "fabsuite-core", "version": __version__},
        "tags": {"app": nom_app, "suite": "fabsuite"},
        "exception": {"values": [valeur_exception]},
    }
    if isinstance(requete, dict) and requete:
        evenement["request"] = filtrer_donnees(requete)
    return evenement


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Refuse les redirections pour ne jamais renvoyer l'événement en boucle."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


_OUVREUR = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), _SansRedirection()
)


def _envoyer_http(
    evenement: dict[str, Any],
    dsn: DsnGlitchtip,
    timeout: float = _TIMEOUT_DEFAUT,
) -> bool:
    """Envoi HTTP direct à l'API store de GlitchTip, une seule tentative."""
    try:
        charge = json.dumps(
            evenement, ensure_ascii=False, separators=(",", ":"), default=str
        ).encode("utf-8")
        requete = urllib.request.Request(
            dsn.endpoint,
            data=charge,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Sentry-Auth": dsn.entete_auth,
                "User-Agent": f"fabsuite-core/{__version__}",
            },
        )
        with _OUVREUR.open(requete, timeout=timeout) as reponse:
            reponse.read(512)
        return True
    except Exception:
        return False


class _ClientGlitchtip:
    """File bornée + thread daemon, sans journalisation ni nouvelle tentative."""

    def __init__(
        self,
        app_name: str,
        dsn: DsnGlitchtip,
        sender: Callable[[dict[str, Any], DsnGlitchtip], Any] | None = None,
        timeout: float = _TIMEOUT_DEFAUT,
        max_queue: int = _FILE_MAX_DEFAUT,
    ):
        self.app_name = app_name
        self._dsn = dsn
        self._sender = sender or (
            lambda evenement, cible: _envoyer_http(evenement, cible, timeout=timeout)
        )
        self._file: queue.Queue[dict[str, Any]] = queue.Queue(
            maxsize=max(1, int(max_queue))
        )
        self._fil = threading.Thread(
            target=self._boucle,
            name=f"glitchtip-{re.sub(r'[^a-z0-9_-]+', '-', app_name.lower())}",
            daemon=True,
        )
        self._fil.start()

    def enfiler(self, evenement: dict[str, Any]) -> bool:
        try:
            self._file.put_nowait(evenement)
            return True
        except queue.Full:
            return False
        except Exception:
            return False

    def _boucle(self) -> None:
        while True:
            evenement = self._file.get()
            try:
                try:
                    self._sender(evenement, self._dsn)
                except Exception:
                    pass
            finally:
                self._file.task_done()

    def vider(self, timeout: float = 2.0) -> bool:
        """Attend la fin des envois en cours (utile aux tests)."""
        fin = time.monotonic() + max(0.0, float(timeout))
        while time.monotonic() < fin:
            if self._file.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return self._file.unfinished_tasks == 0


def init_glitchtip(
    app: Any,
    app_name: str,
    *,
    environ: dict[str, str] | None = None,
    sender: Callable[[dict[str, Any], DsnGlitchtip], Any] | None = None,
    timeout: float = _TIMEOUT_DEFAUT,
    max_queue: int = _FILE_MAX_DEFAUT,
) -> bool:
    """Branche l'envoi des erreurs non gérées de ``app`` vers GlitchTip.

    La variable lue est ``GLITCHTIP_DSN_<APP>`` (nom d'application en
    majuscules). Retourne ``True`` seulement si la DSN est présente et valide ;
    sinon l'application n'est pas modifiée et aucun envoi n'a lieu.
    """
    deja = app.extensions.get("glitchtip")
    if isinstance(deja, _ClientGlitchtip):
        return True
    if "glitchtip" in app.extensions:
        return False

    nom = re.sub(r"[^A-Za-z0-9]+", "_", str(app_name or "")).strip("_").upper()
    if not nom:
        return False
    source = os.environ if environ is None else environ
    dsn_brute = str(source.get(f"{_PREFIXE_DSN}{nom}", "") or "").strip()
    if not dsn_brute:
        return False
    dsn = analyser_dsn(dsn_brute)
    if dsn is None:
        return False

    nom_app = str(app_name).strip().lower()
    client = _ClientGlitchtip(
        nom_app, dsn, sender=sender, timeout=timeout, max_queue=max_queue
    )
    app.extensions["glitchtip"] = client

    def _sur_exception(_sender: Any, exception: BaseException | None = None, **_extra: Any) -> None:
        try:
            if exception is None:
                return
            evenement = construire_evenement(exception, nom_app, _resume_requete())
            client.enfiler(evenement)
        except Exception:
            pass

    got_request_exception.connect(_sur_exception, app, weak=False)
    return True
