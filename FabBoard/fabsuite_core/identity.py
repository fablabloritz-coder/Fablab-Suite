"""fabsuite_core.identity — l'identité FabLab Suite, inerte par défaut.

Une seule notion pour toute la suite : la requête vient d'une personne
authentifiée ou non. Le module ne crée, ne vérifie et ne stocke aucun mot de
passe, n'appelle aucun fournisseur d'identité et n'importe jamais
``fabsuite_core.oidc`` : il se contente de LIRE la session Flask existante.

Deux portes remplissent la même session, avec la clé historique
``admin_logged_in`` conservée pour ne rien casser :

- le compte local (``admin_auth.json``, connexion ``/admin/login``) ;
- une future session SSO, qui ajoute ``oidc_sub`` et ``oidc_email``.

L'identité exposée porte le nom affiché, les initiales calculées, un avatar
facultatif, un identifiant stable et la source (``local``, ``sso`` ou
``anonyme``). L'identifiant est la clé des images d'avatar et de la couleur de
pastille : le ``sub`` de la session SSO, sinon ``admin`` pour l'unique compte
local. Il n'y a volontairement aucune hiérarchie de rôles : avec le SSO chacun
aura son compte et sera de fait administrateur de ces logiciels.

Règle de la suite : la lecture reste libre et anonyme ; toute modification
passe par :func:`require_authenticated`.

Le fichier ``admin_auth.json`` n'est jamais lu ici : ``auth.py`` en reste seul
propriétaire (hachage, verrou, rotation de session). Le compte local n'a qu'un
seul nom possible, ``admin``, donc la session suffit à le décrire ; aucune
lecture de fichier n'est faite à chaque requête.

Aucun branchement n'est fait dans les applications : tant que personne
n'importe ce module, le comportement est strictement identique à avant.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import wraps
from urllib.parse import quote

from flask import has_request_context, jsonify, redirect, request, session, url_for
from werkzeug.routing import BuildError

# Clés de session lues. ``admin_logged_in`` est l'ancien nom, conservé par les
# deux portes : le renommer casserait toutes les sessions et tous les tests.
SESSION_LOGGED_IN = "admin_logged_in"
SESSION_NAME = "admin_username"
SESSION_AVATAR = "identity_avatar"
SESSION_OIDC_SUB = "oidc_sub"
SESSION_OIDC_EMAIL = "oidc_email"

SOURCE_LOCAL = "local"
SOURCE_SSO = "sso"
SOURCE_ANONYMOUS = "anonyme"

NOM_PAR_DEFAUT = "admin"
LONGUEUR_MAX_INITIALES = 2
LOGIN_ENDPOINT = "fabsuite_admin.login"
LOGIN_PATH = "/admin/login"


@dataclass(frozen=True)
class Identity:
    """Qui agit : nom affiché, initiales, avatar éventuel et source."""

    nom: str
    initiales: str
    avatar: str | None
    source: str
    email: str = ""
    identifiant: str = ""

    @property
    def est_authentifie(self) -> bool:
        return self.source != SOURCE_ANONYMOUS

    def to_dict(self) -> dict:
        return {
            "nom": self.nom,
            "initiales": self.initiales,
            "avatar": self.avatar,
            "source": self.source,
            "email": self.email,
            "identifiant": self.identifiant,
            "authentifie": self.est_authentifie,
        }


ANONYME = Identity(
    nom="", initiales="", avatar=None, source=SOURCE_ANONYMOUS, email="",
    identifiant="",
)


def _texte(valeur) -> str:
    """Chaîne nettoyée, ou ``""`` pour tout le reste."""
    return valeur.strip() if isinstance(valeur, str) else ""


def initiales(nom: str, longueur: int = LONGUEUR_MAX_INITIALES) -> str:
    """Initiales d'un nom affiché : « Alice Fablab » → « AF ».

    Un seul mot donne sa première lettre (« admin » → « A »). Un nom vide ou
    fait d'espaces donne ``""`` : le repli (avatar, pastille) est décidé par
    l'interface, pas ici.
    """
    morceaux = [morceau for morceau in _texte(nom).split() if morceau]
    if not morceaux:
        return ""
    lettres = [morceaux[0][0]]
    if len(morceaux) > 1:
        lettres.append(morceaux[-1][0])
    return "".join(lettres)[: max(1, longueur)].upper()


def identity_from_session(session_data=None) -> Identity:
    """Construit l'identité à partir d'une session (Flask ou simple dict).

    Fonction pure, utilisable hors requête et dans les tests. Toute valeur
    absente ou inattendue retombe sur l'anonyme ou sur les replis documentés.
    """
    donnees = _session_courante() if session_data is None else session_data
    if not donnees or not donnees.get(SESSION_LOGGED_IN):
        return ANONYME

    source = SOURCE_SSO if _texte(donnees.get(SESSION_OIDC_SUB)) else SOURCE_LOCAL
    email = _texte(donnees.get(SESSION_OIDC_EMAIL))
    identifiant = _texte(donnees.get(SESSION_OIDC_SUB)) or NOM_PAR_DEFAUT
    nom = (
        _texte(donnees.get(SESSION_NAME))
        or (email if source == SOURCE_SSO else "")
        or NOM_PAR_DEFAUT
    )
    avatar = _texte(donnees.get(SESSION_AVATAR)) or None
    return Identity(
        nom=nom,
        initiales=initiales(nom),
        avatar=avatar,
        source=source,
        email=email,
        identifiant=identifiant,
    )


def current_identity() -> Identity:
    """Identité de la requête en cours ; anonyme hors requête."""
    donnees = _session_courante()
    if donnees is None:
        return ANONYME
    return identity_from_session(donnees)


def auteur_courant() -> tuple[str, str]:
    """Identifiant stable et nom affiché à figer dans une trace d'écriture.

    Contrat de ``docs/IDENTITY.md`` §3 : l'identifiant (le ``sub`` SSO, sinon
    ``admin``) est la clé de rapprochement, le nom affiché reste un instantané.
    Hors session, les deux chaînes sont vides : aucune écriture ne doit
    inventer un auteur.
    """
    identite = current_identity()
    return identite.identifiant, identite.nom


def is_authenticated() -> bool:
    """Vrai si la requête vient d'un compte local ou d'une session SSO."""
    return current_identity().est_authentifie


def require_authenticated(view):
    """Garde des écritures : page non connectée → connexion, API → 401 JSON.

    Équivalent fonctionnel de ``auth.admin_required``, mais appuyé sur l'état
    d'identité exposé ici. À poser sur les routes qui modifient quelque chose,
    jamais sur les pages consultables.
    """
    @wraps(view)
    def decorated(*args, **kwargs):
        if is_authenticated():
            return view(*args, **kwargs)
        if _wants_json():
            return jsonify(error="Authentification requise"), 401
        return redirect(_login_url())

    return decorated


# ─────────────────────────────────────────────────────────────────────────────
#  Aides internes
# ─────────────────────────────────────────────────────────────────────────────

def _session_courante():
    """Session Flask de la requête, ou ``None`` hors contexte applicatif."""
    if not has_request_context():
        return None
    try:
        return session
    except RuntimeError:  # pas de contexte applicatif : reste anonyme
        return None


def _requested_next() -> str:
    if request.method == "GET" and request.query_string:
        return request.full_path.rstrip("?")
    return request.path


def _wants_json() -> bool:
    if request.path == "/api" or request.path.startswith("/api/"):
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _login_url() -> str:
    try:
        return url_for(LOGIN_ENDPOINT, next=_requested_next())
    except BuildError:  # application sans le plan d'administration
        return f"{LOGIN_PATH}?next={quote(_requested_next(), safe='')}"
