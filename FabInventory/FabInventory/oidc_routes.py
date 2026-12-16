"""FabInventory — connexion unique FabDesk (OIDC), même mécanique que les autres apps.

FabInventory n'avait pas de parcours OIDC (P57) : le mode SSO y laissait donc la
connexion locale ouverte. Ce module ajoute le parcours manquant, sans réécrire
la mécanique commune : tout le protocole vient de ``fabsuite_core.oidc``
(configuration, PKCE S256, échange du code, vérification de l'ID token, mapping
de l'identité), comme dans Fabtrack, FabHome, PretGo et FabBoard.

- ``/oidc/login`` : redirection vers le fournisseur, ``state``, ``nonce`` et
  ``code_verifier`` conservés en session ; ``next`` réduit à un chemin interne.
- ``/oidc/callback`` : échange, vérification, puis ouverture de la **même**
  session que la connexion locale (``admin_logged_in``, ``admin_role``,
  ``auth_epoch``) enrichie de ``oidc_sub`` / ``oidc_email`` — ce que
  ``fabsuite_core.identity.current_identity()`` lit déjà.
- Échec : page de reprise du socle, jamais de retour par ``/admin/login`` (qui
  est masqué en mode SSO) et donc jamais de boucle.
- Déconnexion : ``/admin/logout`` continue de vider la session ; en mode SSO
  actif, elle termine aussi la session du fournisseur, comme ailleurs.

Les rôles existants ne changent pas : une identité SSO doit être membre du
groupe admin pour ouvrir la session (comme dans les quatre autres apps) ; les
comptes locaux et le jeton professeur gardent leur comportement ; tout compte
local doit porter le rôle unique `admin`. Sans ``FABSUITE_OIDC_*``, les deux routes répondent 404 et rien
d'autre ne change.
"""

import hmac
import logging
import secrets
import time
from urllib.parse import urlencode, urlsplit

from flask import Blueprint, redirect, request, session, url_for

from fabsuite_core import oidc, sso_mode

logger = logging.getLogger(__name__)

bp = Blueprint("oidc_sso", __name__)

_CLE_STATE = "oidc_state"
_CLE_NONCE = "oidc_nonce"
_CLE_VERIFIER = "oidc_code_verifier"
_CLE_NEXT = "oidc_next"


def _chemin_interne(valeur):
    """N'accepte qu'un chemin interne (même règle que le socle d'authentification)."""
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


def _refus(message=None):
    """Page de reprise du socle : aucun champ de connexion locale, aucune boucle."""
    return sso_mode.reponse_echec_sso(message=message)


def _auditer(action, resume):
    """Journal d'audit FabInventory, sur la base courante."""
    from app import _audit, get_db

    db = get_db()
    _audit(db, action, "utilisateur", None, session.get("oidc_sub") or "", resume)
    db.commit()


def _ouvrir_session(identite):
    """Ouvre la session FabInventory existante pour une identité SSO admin."""
    from app import _auth_epoch, get_db

    # Nouvelle session : évite toute fixation et efface les marqueurs locaux.
    session.clear()
    session["admin_logged_in"] = True
    session.permanent = True
    session["admin_role"] = "admin"
    session["admin_username"] = identite["nom"] or identite["sub"]
    # Même clé que la connexion locale : la révocation par époque continue de
    # s'appliquer, sans quoi la garde `_revoke_stale_admin_session` viderait la
    # session juste après la connexion.
    session["auth_epoch"] = _auth_epoch(get_db())
    # Meme politique de session que la connexion locale : l'inactivite se
    # La connexion SSO vaut identification : les reglages s'ouvrent pour la
    # fenetre de 30 minutes, puis se reverrouillent.
    session["last_activity"] = time.time()
    session["admin_unlocked_at"] = time.time()
    session["oidc_sub"] = identite["sub"]
    session["oidc_email"] = identite["email"]
    _auditer("login_sso", "Connexion SSO FabDesk")


@bp.route("/oidc/login", methods=["GET"])
def login():
    """Démarre le parcours OIDC ; inactif (404) si le SSO n'est pas configuré."""
    config = oidc.configuration_depuis_env()
    if config is None:
        return "", 404

    if session.get("admin_logged_in"):
        # Déjà connecté : pas de destination issue de la requête.
        return redirect("/")

    next_url = _chemin_interne(request.args.get("next"))
    verifier, defi = oidc.creer_pkce()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)

    url = oidc.url_autorisation(config, state, defi)
    if not url:
        logger.error("OIDC FabInventory : URL d'autorisation indisponible")
        return _refus("Le service FabDesk est momentanément indisponible. Réessayez.")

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
        logger.warning("OIDC FabInventory : connexion refusée par le fournisseur")
        return _refus("La connexion FabDesk a été interrompue ou refusée.")

    fourni = request.args.get("state", "")
    if not state or not fourni or not hmac.compare_digest(str(state), str(fourni)):
        logger.warning("OIDC FabInventory : state absent ou invalide")
        return _refus("La demande de connexion FabDesk a expiré. Réessayez.")

    code = request.args.get("code", "")
    if not code or not verifier:
        logger.warning("OIDC FabInventory : code d'autorisation manquant")
        return _refus("La connexion FabDesk a été interrompue ou refusée.")

    jetons = oidc.echanger_code(config, code, verifier)
    if jetons is None:
        return _refus("Le service FabDesk est momentanément indisponible. Réessayez.")

    revendications = oidc.verifier_id_token(config, jetons.id_token)
    if revendications is None:
        return _refus("La réponse de FabDesk n'a pas pu être vérifiée. Réessayez.")

    jeton_nonce = revendications.get("nonce")
    if (
        not nonce
        or not isinstance(jeton_nonce, str)
        or not hmac.compare_digest(str(nonce), jeton_nonce)
    ):
        logger.warning("OIDC FabInventory : nonce absent ou invalide")
        return _refus("La réponse de FabDesk ne correspond pas à cette demande. Réessayez.")

    identite = oidc.identite_depuis_revendications(revendications, config)
    if identite is None:
        return _refus("La réponse de FabDesk n'a pas pu être vérifiée. Réessayez.")
    if not identite["est_admin"]:
        logger.warning("OIDC FabInventory : compte non administrateur refusé")
        return _refus("Ce compte FabDesk n'a pas les droits d'administration de FabInventory.")

    _ouvrir_session(identite)
    return redirect(next_url)


def _deconnexion_vers_fournisseur(response):
    """En mode SSO, la déconnexion termine aussi la session FabDesk.

    En mode secours, on ne redirige pas vers un fournisseur muet : la
    déconnexion locale reste locale, sinon personne ne pourrait sortir.
    """
    if request.endpoint != "admin_logout":
        return response
    if response.status_code not in (301, 302, 303, 307, 308):
        return response
    if sso_mode.etat_actuel() != sso_mode.STATE_SSO:
        return response

    config = oidc.configuration_depuis_env()
    if config is None:
        return response
    url = oidc.url_deconnexion(config)
    if url:
        response.headers["Location"] = url
    return response


def init_oidc_sso(app):
    """Enregistre le parcours OIDC ; à appeler avant ``init_sso_mode``."""
    app.register_blueprint(bp)
    app.after_request(_deconnexion_vers_fournisseur)
