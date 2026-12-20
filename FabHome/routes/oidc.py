"""FabHome — connexion unique FabDesk (OIDC), optionnelle et désactivée par défaut.

FabHome sert d'application pilote : la connexion locale du socle
``fabsuite_core.auth`` reste la référence, et le SSO ne s'active que si
``FABSUITE_OIDC_ENABLED=1`` avec une configuration complète.

Points d'intégration :

- ``/oidc/login`` et ``/oidc/callback`` : parcours authorization_code + PKCE
  S256 ; ``state``, ``nonce`` et ``code_verifier`` restent en session ;
- l'ID token est vérifié par ``fabsuite_core.oidc`` puis l'identité est mappée ;
  Keycloak ne porte aucun rôle : tout compte valide ouvre la session FabHome.
  La fiche de l'Annuaire rattachée par son courriel est lue en lecture seule
  (identifiant, profil) ; les profils à cases restent seuls maîtres des droits ;
- quand le SSO est configuré, un bouton apparaît sur la page de connexion et la
  déconnexion renvoie d'abord vers le fournisseur ;
- sans ``FABSUITE_OIDC_*``, aucun bouton, aucune route (404) et la déconnexion
  locale est strictement inchangée.

La page de connexion est rendue par le module vendored ``fabsuite_core.auth``,
identique dans les quatre applications : FabHome ne peut pas la remplacer sans
diverger du noyau. Le bouton est donc ajouté après coup, dans la réponse HTML,
uniquement pour l'endpoint de connexion.
"""

import hmac
import logging
import secrets
import time
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, current_app, redirect, request, session, url_for
from markupsafe import escape

from fabsuite_core import oidc

logger = logging.getLogger(__name__)

bp = Blueprint("oidc_sso", __name__)


_CLE_STATE = "oidc_state"
_CLE_NONCE = "oidc_nonce"
_CLE_VERIFIER = "oidc_code_verifier"
_CLE_NEXT = "oidc_next"

#: Message affiché sur la page de connexion pour chaque refus. Les codes sont
#: internes : aucun texte fourni par le fournisseur n'est réaffiché.
_MESSAGES_SSO = {
    "state": "La demande de connexion FabDesk a expiré ou ne correspond pas. Réessayez.",
    "nonce": "La réponse de FabDesk ne correspond pas à cette demande. Réessayez.",
    "jeton": "La réponse de FabDesk n'a pas pu être vérifiée. Réessayez ou utilisez la connexion locale.",
    "indisponible": "Le service FabDesk est momentanément indisponible. Réessayez ou utilisez la connexion locale.",
    "refus": "La connexion FabDesk a été interrompue ou refusée.",
}

_MARQUEUR_SSO = "data-fabsuite-sso"

_STYLE_SSO = (
    "<style>"
    ".sso-sep{display:flex;align-items:center;gap:10px;margin:18px 0 12px;"
    "color:#94a3b8;font-size:12px;text-transform:uppercase;letter-spacing:.08em}"
    ".sso-sep::before,.sso-sep::after{content:\"\";flex:1;height:1px;background:#e2e8f0}"
    ".sso{display:block;text-align:center;padding:12px 14px;border:1px solid #cbd5e1;"
    "border-radius:10px;color:#0f172a;font-weight:600;font-size:14px;"
    "text-decoration:none;background:#fff}"
    ".sso:hover{border-color:#2563eb;color:#1d4ed8}"
    "</style>"
)


def _chemin_interne(valeur):
    """N'accepte qu'un chemin interne (même règle que le noyau d'authentification)."""
    candidat = (valeur or "").strip()
    if not candidat or "\\" in candidat:
        return None
    if not candidat.startswith("/") or candidat.startswith("//"):
        return None
    parties = urlsplit(candidat)
    if parties.scheme or parties.netloc:
        return None
    return candidat


def _url_avec_nonce(url, nonce):
    """Ajoute le nonce à l'URL d'autorisation renvoyée par le socle."""
    separateur = "&" if "?" in url else "?"
    return f"{url}{separateur}{urlencode({'nonce': nonce})}"


def _refus(code):
    """Retour à la page de connexion avec un message fixe et lisible."""
    return redirect(url_for("fabsuite_admin.login", sso_error=code))


def _audit(event, **champs):
    journal = current_app.extensions.get("fabsuite_audit")
    if journal is None:
        return
    payload = {
        "ip": request.remote_addr or "0.0.0.0",
        "method": request.method,
        "path": request.path,
    }
    payload.update(champs)
    journal.record(event, **payload)


def _ouvrir_session(identite, humain=None):
    """Ouvre la session FabHome pour un compte Keycloak valide."""
    store = current_app.extensions.get("fabsuite_auth")
    version = store.session_version() if store is not None else 0

    # Nouvelle session : évite toute fixation et efface les marqueurs locaux.
    session.clear()
    session["admin_logged_in"] = True
    session.permanent = True
    # La connexion SSO vaut identification : les réglages s'ouvrent pour la
    # fenêtre de 30 minutes, puis se reverrouillent.
    session["admin_unlocked_at"] = time.time()
    session["admin_role"] = "admin"
    session["admin_username"] = (
        identite["nom"] or identite.get("username") or identite["sub"]
    )
    session["session_version"] = version
    # Le mot de passe local n'a pas à être changé pour une session SSO.
    session["must_change_password"] = False
    session["oidc_sub"] = identite["sub"]
    session["oidc_email"] = identite["email"]
    if identite.get("username"):
        session["oidc_username"] = identite["username"]
    # Rattachement en lecture seule à l'Annuaire : identifiant de fiche et
    # profil, lus depuis la fiche dont le courriel correspond. Aucun droit
    # n'est écrit ni modifié ici.
    if humain:
        session["oidc_fiche_id"] = humain["id"]
        session["oidc_profil"] = humain.get("profil_code") or ""
        session["oidc_profil_nom"] = humain.get("profil_nom") or ""
    _audit(
        "oidc_login_success",
        sub=identite["sub"],
        fiche=(humain or {}).get("id", ""),
    )


@bp.route("/oidc/login", methods=["GET"])
def login():
    """Démarre le parcours OIDC ; inactif (404) si le SSO n'est pas configuré."""
    config = oidc.configuration_depuis_env()
    if config is None:
        return "", 404

    if session.get("admin_logged_in"):
        # Déjà connecté : pas de destination issue de la requête (redirection sûre).
        return redirect("/")

    next_url = _chemin_interne(request.args.get("next"))
    verifier, defi = oidc.creer_pkce()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)

    url = oidc.url_autorisation(config, state, defi)
    if not url:
        logger.error("OIDC FabHome : URL d'autorisation indisponible")
        return _refus("indisponible")

    session[_CLE_STATE] = state
    session[_CLE_NONCE] = nonce
    session[_CLE_VERIFIER] = verifier
    session[_CLE_NEXT] = next_url or "/"
    return redirect(_url_avec_nonce(url, nonce))


@bp.route("/oidc/callback", methods=["GET"])
def callback():
    """Valide la réponse du fournisseur et ouvre la session admin si autorisé."""
    config = oidc.configuration_depuis_env()
    if config is None:
        return "", 404

    # Ces valeurs sont à usage unique, qu'il y ait succès ou refus.
    state = session.pop(_CLE_STATE, None)
    nonce = session.pop(_CLE_NONCE, None)
    verifier = session.pop(_CLE_VERIFIER, None)
    next_url = session.pop(_CLE_NEXT, None) or "/"
    if not _chemin_interne(next_url):
        next_url = "/"

    if request.args.get("error"):
        logger.warning("OIDC FabHome : connexion refusée par le fournisseur")
        _audit("oidc_login_refused", reason="fournisseur")
        return _refus("refus")

    fourni = request.args.get("state", "")
    if not state or not fourni or not hmac.compare_digest(str(state), str(fourni)):
        logger.warning("OIDC FabHome : state absent ou invalide")
        _audit("oidc_login_refused", reason="state")
        return _refus("state")

    code = request.args.get("code", "")
    if not code or not verifier:
        logger.warning("OIDC FabHome : code d'autorisation manquant")
        _audit("oidc_login_refused", reason="code")
        return _refus("refus")

    jetons = oidc.echanger_code(config, code, verifier)
    if jetons is None:
        _audit("oidc_login_refused", reason="echange")
        return _refus("indisponible")

    revendications = oidc.verifier_id_token(config, jetons.id_token)
    if revendications is None:
        _audit("oidc_login_refused", reason="jeton")
        return _refus("jeton")

    jeton_nonce = revendications.get("nonce")
    if (
        not nonce
        or not isinstance(jeton_nonce, str)
        or not hmac.compare_digest(str(nonce), jeton_nonce)
    ):
        logger.warning("OIDC FabHome : nonce absent ou invalide")
        _audit("oidc_login_refused", reason="nonce")
        return _refus("nonce")

    identite = oidc.identite_depuis_revendications(revendications, config)
    if identite is None:
        _audit("oidc_login_refused", reason="identite")
        return _refus("jeton")
    # Keycloak ne porte ni rôle ni droit : aucun groupe n'est exigé. Le lien
    # avec l'Annuaire (fiche et profil) est lu en lecture seule par courriel.
    identite["username"] = str(revendications.get("preferred_username") or "").strip()
    fiche = None
    try:
        import annuaire

        fiche = annuaire.find_humain_pour_compte_keycloak(identite.get("email"))
    except Exception:
        logger.warning("OIDC FabHome : rattachement Annuaire indisponible", exc_info=True)

    _ouvrir_session(identite, fiche)
    return redirect(next_url)


def _bloc_page_connexion():
    """Bouton FabDesk et éventuel message de refus, à injecter dans la page."""
    next_url = _chemin_interne(request.values.get("next"))
    parametres = {"next": next_url} if next_url else {}
    href = url_for("oidc_sso.login", **parametres)
    erreur = _MESSAGES_SSO.get(request.values.get("sso_error", ""))
    alerte = (
        f'<div class="alert error" {_MARQUEUR_SSO}="erreur">{escape(erreur)}</div>'
        if erreur
        else ""
    )
    bouton = (
        f"{_STYLE_SSO}"
        '<div class="sso-sep">ou</div>'
        f'<a class="sso" {_MARQUEUR_SSO}="bouton" href="{escape(href)}">'
        "Se connecter avec FabDesk</a>"
    )
    return alerte, bouton


def _personnaliser_page_connexion(response):
    """Ajoute le bouton FabDesk à la page de connexion, SSO configuré seulement."""
    # GET et réaffichage après un échec de connexion locale (POST, statut 200).
    if request.endpoint != "fabsuite_admin.login" or request.method not in ("GET", "POST"):
        return response
    if response.status_code != 200 or response.direct_passthrough:
        return response
    if response.mimetype != "text/html":
        return response
    if oidc.configuration_depuis_env() is None:
        return response

    page = response.get_data(as_text=True)
    if _MARQUEUR_SSO in page:
        return response

    alerte, bouton = _bloc_page_connexion()
    if alerte:
        page = page.replace('<form method="post"', alerte + '<form method="post"', 1)
    page = page.replace("</form>", "</form>" + bouton, 1)
    response.set_data(page)
    return response


def _deconnexion_vers_fournisseur(response):
    """En mode SSO (fournisseur joignable), la déconnexion ferme aussi FabDesk.

    En mode secours, le fournisseur ne répond pas : la déconnexion locale
    reste locale et ne renvoie pas vers une adresse injoignable.
    """
    if request.endpoint != "fabsuite_admin.logout":
        return response
    if response.status_code not in (301, 302, 303, 307, 308):
        return response

    config = oidc.configuration_depuis_env()
    if config is None:
        return response
    from fabsuite_core import sso_mode

    if sso_mode.etat_actuel() != sso_mode.STATE_SSO:
        return response
    url = oidc.url_deconnexion(config)
    if url:
        response.headers["Location"] = url
    return response


def init_oidc_sso(app):
    """Enregistre le SSO FabHome après ``init_admin_auth`` (page et logout connus)."""
    app.register_blueprint(bp)
    app.after_request(_personnaliser_page_connexion)
    app.after_request(_deconnexion_vers_fournisseur)
