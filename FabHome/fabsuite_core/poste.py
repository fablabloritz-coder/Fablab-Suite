"""fabsuite_core.poste — postes de comptoir de la FabLab Suite.

Un poste de comptoir est un ordinateur partagé (comptoir des prêts, poste
atelier) déclaré une fois par un administrateur depuis le centre de contrôle.
Il ouvre ensuite les applications sans mot de passe. La personne qui agit se
déclare en un clic ou en tapant son nom ; cette déclaration n'est **pas** une
preuve.

Trois pièces, et rien de plus :

- un registre partagé, ``<comptoir>/postes.json``, écrit par
  ``comptoir_admin.py`` et lu ici en lecture seule ;
- un cookie de poste durable (id + secret du poste), qui survit à la
  fermeture du navigateur et s'arrête à la révocation ;
- un cookie de personne, cookie de session, effacé à la fermeture du
  navigateur ou au changement de jour.

Le module ne crée ni ne prolonge jamais de session administrateur : il ne
touche pas à ``admin_logged_in`` et ne modifie pas la politique d'inactivité
(``FABSUITE_SESSION_IDLE_MINUTES``). Sur un poste, seules les écritures
réversibles passent, par :func:`require_poste_ou_admin`. Le panneau admin et
les actions irréversibles continuent d'exiger une connexion.

Les cookies portent le nom de l'application (``fabsuite_poste_fabtrack``) :
deux applications du même hôte signent avec des clés différentes, et un
cookie partagé de nom identique s'écraserait d'un port à l'autre.

Comme les autres modules de ``fabsuite_core``, ce fichier est copié à
l'identique dans les cinq applications. Il reste inerte tant que
:func:`init_poste` n'est pas appelé.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import threading
import unicodedata
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    g,
    has_app_context,
    has_request_context,
    jsonify,
    redirect,
    request,
)
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import identity
from .security import cible_redirection, chemin_interne

# ─────────────────────────────────────────────────────────────────────────────
#  Constantes publiques
# ─────────────────────────────────────────────────────────────────────────────

ENV_COMPTOIR = "FABSUITE_COMPTOIR_DIR"
FICHIER_REGISTRE = "postes.json"
DOSSIER_DEFAUT = "comptoir"

PREFIXE_COOKIE = "fabsuite_poste"
DUREE_COOKIE_POSTE = 365 * 24 * 3600
SEL_POSTE = "fabsuite-poste"
SEL_PERSONNE = "fabsuite-poste-personne"

CHEMIN_ACTIVATION = "/fabsuite/poste/activer"
CHEMIN_PERSONNE = "/fabsuite/poste/personne"
LOGIN_PATH = "/admin/login"

MODE_LISTE = "liste"
MODE_LIBRE = "libre"

NOM_POSTE_MAX = 60
NOM_PERSONNE_MAX = 80

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[int, int, int, tuple]] = {}


# ─────────────────────────────────────────────────────────────────────────────
#  Registre partagé
# ─────────────────────────────────────────────────────────────────────────────

def dossier_comptoir() -> Path:
    """Dossier du registre : configuration de l'application, sinon défaut."""
    if has_app_context():
        configure = current_app.config.get(ENV_COMPTOIR)
        if configure:
            return Path(str(configure))
    return Path(os.environ.get(ENV_COMPTOIR) or DOSSIER_DEFAUT)


def chemin_registre(dossier=None) -> Path:
    base = Path(dossier).expanduser() if dossier else dossier_comptoir()
    return base / FICHIER_REGISTRE


def charger_registre(dossier=None) -> tuple[dict, ...]:
    """Postes déclarés, relus dès que le fichier change.

    Une vérification de ``mtime`` par requête suffit : révoquer un poste coupe
    son accès à la requête suivante, sans redémarrage ni cache à vider. Un
    fichier absent ou illisible donne une liste vide, jamais une erreur 500.
    """
    chemin = chemin_registre(dossier)
    try:
        etat = chemin.stat()
    except OSError:
        return ()

    cle = str(chemin)
    with _CACHE_LOCK:
        cache = _CACHE.get(cle)
        if cache and cache[:3] == (etat.st_mtime_ns, etat.st_size, etat.st_ino):
            return cache[3]

    postes = _lire_registre(chemin)
    if postes is None:  # fichier en cours d'écriture ou corrompu : pas de cache
        return ()
    with _CACHE_LOCK:
        _CACHE[cle] = (etat.st_mtime_ns, etat.st_size, etat.st_ino, postes)
    return postes


def _lire_registre(chemin: Path):
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(donnees, dict):
        return None
    if donnees.get("format") not in (None, 1):
        return None
    brutes = donnees.get("postes")
    if not isinstance(brutes, list):
        return None
    postes = []
    for brute in brutes:
        poste = _poste_normalise(brute)
        if poste is not None:
            postes.append(poste)
    return tuple(postes)


def _poste_normalise(brute) -> dict | None:
    if not isinstance(brute, dict):
        return None
    identifiant = _texte(brute.get("id"))
    nom = _texte(brute.get("nom"))
    secret = _texte(brute.get("secret"))
    if not identifiant or not nom or not secret:
        return None
    if len(nom) > NOM_POSTE_MAX:
        return None
    return {
        "id": identifiant,
        "nom": nom,
        "secret": secret,
        "cree_le": _texte(brute.get("cree_le")),
        "cree_par": _texte(brute.get("cree_par")),
        "revoque_le": _texte(brute.get("revoque_le")),
    }


def poste_du_registre(poste_id, secret, dossier=None) -> dict | None:
    """Poste valide pour ce couple id/secret, ou ``None``.

    Un poste révoqué est refusé ici, à chaque requête : c'est ce qui rend la
    révocation immédiate.
    """
    identifiant = _texte(poste_id)
    jeton = _texte(secret)
    if not identifiant or not jeton:
        return None
    for poste in charger_registre(dossier):
        if poste["revoque_le"]:
            continue
        if hmac.compare_digest(poste["id"], identifiant) and hmac.compare_digest(
            poste["secret"], jeton
        ):
            return poste
    return None


# ─────────────────────────────────────────────────────────────────────────────
#  Cookies et état de la requête
# ─────────────────────────────────────────────────────────────────────────────

def nom_cookie_poste() -> str:
    return f"{PREFIXE_COOKIE}_{_nom_application()}"


def nom_cookie_personne() -> str:
    return f"{PREFIXE_COOKIE}_personne_{_nom_application()}"


def _nom_application() -> str:
    if has_app_context():
        return str(current_app.config.get("FABSUITE_POSTE_APP") or "suite")
    return "suite"


def _serialiseur(salt: str):
    return URLSafeTimedSerializer(current_app.secret_key, salt=salt)


def _lire_cookie(nom: str, salt: str):
    if not has_request_context():
        return None
    valeur = request.cookies.get(nom)
    if not valeur:
        return None
    try:
        donnees = _serialiseur(salt).loads(valeur)
    except (BadSignature, ValueError, TypeError):
        return None
    return donnees if isinstance(donnees, dict) else None


def _ecrire_cookie(reponse, nom: str, salt: str, donnees: dict, max_age=None):
    valeur = _serialiseur(salt).dumps(donnees)
    reponse.set_cookie(
        nom,
        valeur,
        max_age=max_age,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure,
        path="/",
    )
    return reponse


def date_du_jour() -> str:
    return date.today().isoformat()


def poste_courant() -> dict | None:
    """Poste de comptoir valide de la requête, ou ``None``."""
    if not has_request_context():
        return None
    if "fs_poste" in g:
        return g.get("fs_poste")
    poste = _charger_poste()
    g.fs_poste = poste
    return poste


def _charger_poste():
    donnees = _lire_cookie(nom_cookie_poste(), SEL_POSTE)
    if not donnees:
        return None
    return poste_du_registre(donnees.get("p"), donnees.get("s"))


def personne_declaree() -> dict | None:
    """Personne déclarée sur ce poste, pour aujourd'hui, ou ``None``."""
    poste = poste_courant()
    if not poste:
        return None
    donnees = _lire_cookie(nom_cookie_personne(), SEL_PERSONNE)
    if not donnees:
        return None
    if _texte(donnees.get("p")) != poste["id"]:
        return None
    if _texte(donnees.get("j")) != date_du_jour():
        return None
    cle = _texte(donnees.get("c"))
    nom = _texte(donnees.get("n"))
    if not cle or not nom:
        return None
    return {"cle": cle, "nom": nom}


def auteur_trace() -> dict:
    """Identité à figer dans une trace : clé stable, nom, poste.

    Sur un poste, la personne déclarée est l'auteur ; sinon c'est la session
    (compte local ou SSO). Les deux chaînes restent vides hors session, comme
    ``identity.auteur_courant()`` : aucune écriture n'invente un auteur.
    """
    poste = poste_courant()
    personne = personne_declaree()
    if personne:
        return {
            "cle": personne["cle"],
            "nom": personne["nom"],
            "poste_id": poste["id"] if poste else "",
            "poste_nom": poste["nom"] if poste else "",
        }
    cle, nom = identity.auteur_courant()
    return {
        "cle": cle,
        "nom": nom,
        "poste_id": poste["id"] if poste else "",
        "poste_nom": poste["nom"] if poste else "",
    }


def normaliser_nom(nom) -> str:
    """Clé stable d'un nom tapé : minuscules, accents retirés, espaces réduits."""
    texte = unicodedata.normalize("NFKD", _texte(nom))
    texte = "".join(caractere for caractere in texte if not unicodedata.combining(caractere))
    texte = re.sub(r"[^a-z0-9]+", " ", texte.lower())
    return " ".join(texte.split())[:NOM_PERSONNE_MAX]


# ─────────────────────────────────────────────────────────────────────────────
#  Garde des écritures réversibles
# ─────────────────────────────────────────────────────────────────────────────

def require_poste_ou_admin(view):
    """Laisse passer un poste de comptoir valide ou une session authentifiée.

    À poser uniquement sur les écritures qu'on peut défaire. Le panneau admin,
    les suppressions, les réglages et les exports protégés gardent
    ``admin_required``.
    """
    @wraps(view)
    def decorated(*args, **kwargs):
        if poste_courant() or identity.is_authenticated():
            return view(*args, **kwargs)
        if _veut_json():
            return jsonify(error="Authentification requise"), 401
        return redirect(_url_connexion())

    return decorated


# ─────────────────────────────────────────────────────────────────────────────
#  Installation dans une application
# ─────────────────────────────────────────────────────────────────────────────

def init_poste(app, *, app_name: str, data_dir=None):
    """Branche les postes de comptoir sur une application Flask.

    ``data_dir`` sert seulement à trouver le registre par défaut :
    ``<parent du data>/comptoir``, ce qui donne ``/app/comptoir`` en Docker.
    """
    base = os.environ.get(ENV_COMPTOIR)
    if not base and data_dir:
        base = os.path.join(os.path.dirname(os.path.abspath(str(data_dir))), DOSSIER_DEFAUT)
    app.config.setdefault(ENV_COMPTOIR, base or DOSSIER_DEFAUT)
    app.config["FABSUITE_POSTE_APP"] = str(app_name or "suite")

    @app.before_request
    def _poser_poste():
        g.fs_poste = _charger_poste()
        g.fs_poste_cookie_invalide = bool(request.cookies.get(nom_cookie_poste())) and (
            g.fs_poste is None
        )

    @app.after_request
    def _nettoyer_cookies(reponse):
        if g.get("fs_poste_cookie_invalide"):
            reponse.delete_cookie(nom_cookie_poste(), path="/")
            reponse.delete_cookie(nom_cookie_personne(), path="/")
        return reponse

    app.register_blueprint(create_poste_blueprint())


def declarer_personnes(app, provider):
    """Déclare la source des personnes proposées par le sélecteur.

    ``provider`` est un dictionnaire : ``mode`` (``liste`` ou ``libre``),
    ``liste`` (appelable renvoyant ``[{"cle", "nom"}]``) et, en mode libre,
    ``enregistrer`` (appelable appelé avec le nom tapé).
    """
    app.extensions["fabsuite_poste_personnes"] = dict(provider or {})


def provider_personnes() -> dict:
    if not has_app_context():
        return {}
    return current_app.extensions.get("fabsuite_poste_personnes") or {}


def personnes_proposees(limite: int = 200) -> list:
    provider = provider_personnes()
    source = provider.get("liste")
    if not callable(source):
        return []
    try:
        personnes = source() or []
    except Exception:  # une source cassée ne doit pas casser la page
        return []
    resultat = []
    for personne in personnes:
        if not isinstance(personne, dict):
            continue
        cle = _texte(personne.get("cle"))
        nom = _texte(personne.get("nom"))
        if cle and nom:
            resultat.append({"cle": cle, "nom": nom})
        if limite and len(resultat) >= limite:
            break
    return resultat


def mode_personne() -> str:
    return MODE_LIBRE if provider_personnes().get("mode") == MODE_LIBRE else MODE_LISTE


# ─────────────────────────────────────────────────────────────────────────────
#  Routes : activation du poste, déclaration de la personne
# ─────────────────────────────────────────────────────────────────────────────

def create_poste_blueprint() -> Blueprint:
    bp = Blueprint("fabsuite_poste", __name__)

    @bp.route(CHEMIN_ACTIVATION)
    def activer():
        """Active ce navigateur comme poste déclaré, puis revient à l'app."""
        poste = poste_du_registre(request.args.get("poste"), request.args.get("code"))
        if not poste:
            return _page_refus(), 403
        reponse = redirect(cible_redirection(request.args.get("next")))
        _ecrire_cookie(
            reponse,
            nom_cookie_poste(),
            SEL_POSTE,
            {"p": poste["id"], "s": poste["secret"]},
            max_age=DUREE_COOKIE_POSTE,
        )
        reponse.delete_cookie(nom_cookie_personne(), path="/")
        return reponse

    @bp.route(CHEMIN_PERSONNE, methods=["POST"])
    def declarer_personne():
        """Déclare la personne qui agit, pour la journée et ce navigateur."""
        poste = poste_courant()
        if not poste:
            return _page_refus(), 403
        provider = provider_personnes()
        if mode_personne() == MODE_LIBRE:
            nom = _texte(request.form.get("nom"))[:NOM_PERSONNE_MAX]
            cle = normaliser_nom(nom)
            if not cle:
                return _page_refus(
                    "Indiquez votre nom pour continuer.", titre="Nom requis"
                ), 400
            enregistrer = provider.get("enregistrer")
            if callable(enregistrer):
                try:
                    enregistrer(nom)
                except Exception:  # la suggestion est un confort, pas une garantie
                    pass
        else:
            cle = _texte(request.form.get("cle"))
            personne = next(
                (item for item in personnes_proposees(limite=0) if item["cle"] == cle),
                None,
            )
            if personne is None:
                return _page_refus(
                    "Cette personne n'est pas dans la liste.", titre="Personne inconnue"
                ), 400
            nom = personne["nom"]

        reponse = redirect(
            cible_redirection(request.form.get("next") or request.referrer)
        )
        _ecrire_cookie(
            reponse,
            nom_cookie_personne(),
            SEL_PERSONNE,
            {"p": poste["id"], "c": cle, "n": nom, "j": date_du_jour()},
        )
        return reponse

    return bp


def _page_refus(message="Ce poste n'est pas déclaré, ou il a été révoqué. "
                          "Demandez un nouveau lien au centre de contrôle.",
                titre="Poste non reconnu"):
    return (
        "<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">"
        f"<title>{titre}</title>"
        "<body style=\"font-family:system-ui;padding:2rem\">"
        f"<h1>{titre}</h1>"
        f"<p>{message}</p>"
        "</body></html>"
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Aides internes
# ─────────────────────────────────────────────────────────────────────────────

def _texte(valeur) -> str:
    return valeur.strip() if isinstance(valeur, str) else ""


def _veut_json() -> bool:
    if request.path == "/api" or request.path.startswith("/api/"):
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _url_connexion() -> str:
    """Page de connexion, avec le retour vers la page demandée.

    Le retour est un chemin interne validé par ``chemin_interne`` : la
    redirection ne suit jamais une valeur fournie par le client.
    """
    from urllib.parse import quote

    brut = request.full_path.rstrip("?") if request.method == "GET" else request.path
    cible = chemin_interne(brut) or ""
    if not cible:
        return LOGIN_PATH
    try:
        from flask import url_for

        adresse = url_for("fabsuite_admin.login", next=cible)
    except Exception:
        adresse = f"{LOGIN_PATH}?next={quote(cible, safe='')}"
    return chemin_interne(adresse) or LOGIN_PATH
