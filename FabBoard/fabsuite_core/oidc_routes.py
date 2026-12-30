"""fabsuite_core.oidc_routes — routes de connexion FabDesk (OIDC) partagées.

Une seule implémentation pour toutes les applications branchées sur Keycloak :
``/oidc/login``, ``/oidc/callback``, bouton sur la page de connexion et
déconnexion vers le fournisseur. Chaque application garde un fichier
``routes/oidc.py`` réduit à une enveloppe qui appelle :func:`init_oidc_sso`.

Règles communes :

- sans ``FABSUITE_OIDC_*`` complet, aucune route (404), aucun bouton et la
  déconnexion locale est inchangée ;
- l'ID token est vérifié par ``fabsuite_core.oidc`` ; Keycloak ne porte aucun
  rôle : tout compte valide du realm ouvre la session (mêmes clés historiques
  ``admin_logged_in`` que la connexion locale), mais ``admin_role`` vaut
  ``user`` par défaut : les droits réels viennent des profils de l'Annuaire
  FabHome, appliqués par ``fabsuite_core.droits`` à chaque requête (seul le
  compte admin partagé obtient ``admin``) ;
- la déconnexion ne renvoie vers le fournisseur qu'en état ``sso`` (sonde
  joignable) ; en mode ``secours`` elle reste locale ;
- un crochet facultatif ``on_login(identite, revendications)`` peut rattacher
  des données applicatives en lecture seule (par exemple la fiche Annuaire de
  FabHome) ; il renvoie un dictionnaire de clés de session ou ``None``.

Le fichier est copié à l'identique dans les cinq copies ``fabsuite_core`` et
vérifié par ``tests/contract_fabsuite.py``.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import time
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, current_app, g, redirect, request, session, url_for
from markupsafe import escape

from . import oidc

logger = logging.getLogger("fabsuite_core.oidc_routes")

_CLE_STATE = "oidc_state"
_CLE_NONCE = "oidc_nonce"
_CLE_VERIFIER = "oidc_code_verifier"
_CLE_NEXT = "oidc_next"
_CLE_ID_TOKEN = "oidc_id_token"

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


def _url_avec_parametres(url, parametres):
    """Ajoute des paramètres à l'URL d'autorisation renvoyée par le socle."""
    separateur = "&" if "?" in url else "?"
    return f"{url}{separateur}{urlencode(parametres)}"


def _refus(code, login_endpoint="fabsuite_admin.login"):
    """Retour à la page de connexion avec un message fixe et lisible.

    Un refus réel ouvre la fenêtre de connexion locale de secours : la
    personne n'est jamais bloquée sur la page d'échec.
    """
    try:
        from . import sso_mode

        sso_mode.signaler_echec_sso()
    except Exception:  # pragma: no cover - le refus ne doit jamais échouer
        pass
    return redirect(url_for(login_endpoint, sso_error=code))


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


def _ouvrir_session(identite, extras=None, id_token=None):
    """Ouvre la session existante pour tout compte Keycloak valide."""
    store = current_app.extensions.get("fabsuite_auth")
    version = store.session_version() if store is not None else 0

    # Nouvelle session : évite toute fixation et efface les marqueurs locaux.
    session.clear()
    session["admin_logged_in"] = True
    session.permanent = True
    # Keycloak identifie seulement : pas de rôle admin par défaut. Seul un
    # crochet on_login peut signaler le compte admin partagé ; sinon
    # fabsuite_core.droits recalcule les droits depuis FabHome.
    role_admin = bool(extras and extras.get("fabsuite_admin_partage"))
    if role_admin:
        session["admin_unlocked_at"] = time.time()
    session["admin_role"] = "admin" if role_admin else "user"
    session["admin_username"] = (
        identite["nom"]
        or identite.get("username")
        or identite.get("email")
        or identite["sub"]
    )
    session["session_version"] = version
    # Le mot de passe local n'a pas à être changé pour une session SSO.
    session["must_change_password"] = False
    session["oidc_sub"] = identite["sub"]
    session["oidc_email"] = identite["email"]
    if identite.get("username"):
        session["oidc_username"] = identite["username"]
    if extras:
        session.update(extras)
    # Jeton d'identité conservé pour l'id_token_hint de la déconnexion.
    if isinstance(id_token, str) and id_token.strip():
        session[_CLE_ID_TOKEN] = id_token.strip()
    _audit(
        "oidc_login_success",
        sub=identite["sub"],
        fiche=str((extras or {}).get("oidc_fiche_id") or ""),
    )


def create_oidc_blueprint(*, app_label="", on_login=None, login_endpoint="fabsuite_admin.login"):
    """Construit le plan OIDC commun pour une application.

    ``app_label`` ne sert qu'aux journaux. ``on_login`` reçoit l'identité
    mappée et les revendications vérifiées et renvoie un dictionnaire de clés
    de session à ajouter, ou ``None``.
    """
    bp = Blueprint("oidc_sso", __name__)
    label = (app_label or "application").strip()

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
            logger.error("OIDC %s : URL d'autorisation indisponible", label)
            return _refus("indisponible", login_endpoint)

        session[_CLE_STATE] = state
        session[_CLE_NONCE] = nonce
        session[_CLE_VERIFIER] = verifier
        session[_CLE_NEXT] = next_url or "/"
        parametres = {"nonce": nonce}
        # « Changer de profil » force la saisie d'un compte, même si une
        # session fournisseur est encore active dans le navigateur.
        if request.args.get("prompt") == "login":
            parametres["prompt"] = "login"
        return redirect(_url_avec_parametres(url, parametres))

    @bp.route("/oidc/callback", methods=["GET"])
    def callback():
        """Valide la réponse du fournisseur et ouvre la session."""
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
            logger.warning("OIDC %s : connexion refusée par le fournisseur", label)
            _audit("oidc_login_refused", reason="fournisseur")
            return _refus("refus", login_endpoint)

        fourni = request.args.get("state", "")
        if not state or not fourni or not hmac.compare_digest(str(state), str(fourni)):
            logger.warning("OIDC %s : state absent ou invalide", label)
            _audit("oidc_login_refused", reason="state")
            return _refus("state", login_endpoint)

        code = request.args.get("code", "")
        if not code or not verifier:
            logger.warning("OIDC %s : code d'autorisation manquant", label)
            _audit("oidc_login_refused", reason="code")
            return _refus("refus", login_endpoint)

        jetons = oidc.echanger_code(config, code, verifier)
        if jetons is None:
            _audit("oidc_login_refused", reason="echange")
            return _refus("indisponible", login_endpoint)

        revendications = oidc.verifier_id_token(config, jetons.id_token)
        if revendications is None:
            _audit("oidc_login_refused", reason="jeton")
            return _refus("jeton", login_endpoint)

        jeton_nonce = revendications.get("nonce")
        if (
            not nonce
            or not isinstance(jeton_nonce, str)
            or not hmac.compare_digest(str(nonce), jeton_nonce)
        ):
            logger.warning("OIDC %s : nonce absent ou invalide", label)
            _audit("oidc_login_refused", reason="nonce")
            return _refus("nonce", login_endpoint)

        identite = oidc.identite_depuis_revendications(revendications, config)
        if identite is None:
            _audit("oidc_login_refused", reason="identite")
            return _refus("jeton", login_endpoint)
        # Keycloak ne porte ni rôle ni droit : aucun groupe n'est exigé.
        identite["username"] = str(
            revendications.get("preferred_username") or ""
        ).strip()

        extras = None
        if on_login is not None:
            try:
                extras = on_login(identite, revendications)
            except Exception:
                logger.warning(
                    "OIDC %s : crochet de connexion indisponible", label,
                    exc_info=True,
                )
                extras = None
            if not isinstance(extras, dict):
                extras = None

        _ouvrir_session(identite, extras, id_token=jetons.id_token)
        return redirect(next_url)

    return bp


def _bloc_page_connexion():
    """Bouton FabDesk et éventuel message de refus, à injecter dans la page."""
    next_url = _chemin_interne(request.values.get("next"))
    parametres = {"next": next_url} if next_url else {}
    if request.values.get("changer") == "1":
        parametres["prompt"] = "login"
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
    if request.endpoint != current_app.config.get(
        "FABSUITE_OIDC_LOGIN_ENDPOINT", "fabsuite_admin.login"
    ) or request.method not in ("GET", "POST"):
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


def _url_retour_application(config):
    """Origine de l'application, cible déclarée après déconnexion fournisseur."""
    redirect_url = getattr(config, "redirect_url", "") or ""
    parties = urlsplit(redirect_url.strip())
    if parties.scheme not in ("http", "https") or not parties.netloc:
        return ""
    return f"{parties.scheme}://{parties.netloc}/"


def url_deconnexion_fournisseur(config=None, id_token=None):
    """URL de fin de session avec retour automatique dans l'application.

    ``id_token_hint`` est lu dans la session quand l'appelant ne le fournit
    pas (déconnexion JSON, avant que la session soit vidée). Ne journalise
    jamais le jeton.
    """
    if config is None:
        config = oidc.configuration_depuis_env()
    if config is None:
        return None
    jeton = id_token if isinstance(id_token, str) else session.get(_CLE_ID_TOKEN, "")
    return oidc.url_deconnexion(
        config,
        id_token_hint=str(jeton or "").strip() or None,
        post_logout_redirect_uri=_url_retour_application(config) or None,
    )


def _memoriser_jeton_deconnexion():
    """Garde l'id_token avant que la route de déconnexion vide la session."""
    if request.endpoint != current_app.config.get(
        "FABSUITE_OIDC_LOGOUT_ENDPOINT", "fabsuite_admin.logout"
    ):
        return
    jeton = session.get(_CLE_ID_TOKEN, "")
    if isinstance(jeton, str) and jeton:
        g.oidc_id_token_hint = jeton


def _deconnexion_vers_fournisseur(response):
    """En mode SSO (fournisseur joignable), la déconnexion ferme aussi FabDesk.

    En mode secours, le fournisseur ne répond pas : la déconnexion locale
    reste locale et ne renvoie pas vers une adresse injoignable.
    """
    if request.endpoint != current_app.config.get(
        "FABSUITE_OIDC_LOGOUT_ENDPOINT", "fabsuite_admin.logout"
    ):
        return response
    if response.status_code not in (301, 302, 303, 307, 308):
        return response

    config = oidc.configuration_depuis_env()
    if config is None:
        return response
    from . import sso_mode

    if sso_mode.etat_actuel() != sso_mode.STATE_SSO:
        return response
    url = url_deconnexion_fournisseur(
        config, id_token=getattr(g, "oidc_id_token_hint", "")
    )
    if url:
        response.headers["Location"] = url
    return response


def init_oidc_sso(
    app,
    *,
    app_label="",
    on_login=None,
    login_endpoint="fabsuite_admin.login",
    logout_endpoint="fabsuite_admin.logout",
):
    """Enregistre le SSO après ``init_admin_auth`` (page et logout connus).

    ``login_endpoint`` et ``logout_endpoint`` permettent à une application qui
    garde ses routes historiques (FabInventory) de réutiliser le même socle.
    """
    app.config["FABSUITE_OIDC_LOGIN_ENDPOINT"] = login_endpoint
    app.config["FABSUITE_OIDC_LOGOUT_ENDPOINT"] = logout_endpoint
    app.register_blueprint(
        create_oidc_blueprint(
            app_label=app_label,
            on_login=on_login,
            login_endpoint=login_endpoint,
        )
    )
    app.before_request(_memoriser_jeton_deconnexion)
    app.after_request(_personnaliser_page_connexion)
    app.after_request(_deconnexion_vers_fournisseur)
