"""fabsuite_core.sso_mode — mode SSO, mode local et mode secours.

Trois états, calculés à partir de la configuration OIDC (voir
:mod:`fabsuite_core.oidc`) et de la joignabilité du fournisseur :

- ``local`` : aucune configuration OIDC. Comportement historique, pages de
  connexion locales comprises ;
- ``sso`` : configuration complète **et** fournisseur joignable. La connexion
  locale est masquée au profit de ``/oidc/login`` ;
- ``secours`` : configuration présente mais fournisseur injoignable. Retour
  automatique au fonctionnement local, avec un bandeau discret.

La vérification réseau est courte (2 s), mise en cache une trentaine de
secondes et faite **hors de la requête** : une page ne bloque jamais sur le
fournisseur. Tant que le premier résultat n'est pas connu, l'état renvoyé est
``secours`` — le choix qui ne bloque personne. Toute erreur (réseau,
configuration, sonde de test) retombe sur ``secours`` ou ``local``, jamais sur
une exception : un échec du fournisseur ne peut pas produire une erreur 500.

Le bandeau vit dans ``templates/fabsuite_sso/bandeau.html`` et les applications
l'incluent une fois dans leur gabarit commun. Les copies de ``fabsuite_core``
doivent rester identiques octet pour octet (contrat de la suite).
"""

from __future__ import annotations

import logging
import os
import threading
import time
import urllib.request

from flask import (
    Blueprint,
    current_app,
    has_app_context,
    redirect,
    request,
    url_for,
)
from markupsafe import escape
from werkzeug.routing import BuildError

from . import oidc

logger = logging.getLogger("fabsuite_core.sso_mode")

STATE_LOCAL = "local"
STATE_SSO = "sso"
STATE_SECOURS = "secours"

LIBELLES = {
    STATE_LOCAL: "mode local",
    STATE_SSO: "SSO actif",
    STATE_SECOURS: "mode secours",
}

#: Délai maximal accordé au fournisseur : au-delà, il est considéré injoignable.
DELAI_SONDE = 2.0
#: Durée de validité d'un résultat, succès comme échec.
DUREE_CACHE = 30.0
#: Point de découverte OIDC standard, suffisant pour savoir si le service répond.
CHEMIN_DECOUVERTE = "/.well-known/openid-configuration"

_verrou = threading.RLock()
_cache = {"issuer": None, "etat": None, "expire": 0.0, "sonde_en_cours": False}
_sonde = None
_avertissement_journalise = False


# ═══════════════════════════════════════════════════════════════════════════════
#  SONDE ET CACHE
# ═══════════════════════════════════════════════════════════════════════════════

def configuration():
    """Configuration OIDC courante, ou ``None`` (mode local)."""
    try:
        return oidc.configuration_depuis_env()
    except Exception:  # pragma: no cover - configuration illisible
        logger.warning("SSO : configuration OIDC illisible, mode local", exc_info=True)
        return None


def fournisseur_joignable(config, delai=None):
    """Vrai si le fournisseur répond à la découverte OIDC, dans le délai imparti.

    Aucune exception ne remonte : réseau, DNS, TLS, délai dépassé ou statut
    inattendu valent « injoignable ».
    """
    if config is None or not getattr(config, "issuer", ""):
        return False
    url = f"{str(config.issuer).rstrip('/')}{CHEMIN_DECOUVERTE}"
    limite = DELAI_SONDE if delai is None else float(delai)
    try:
        with urllib.request.urlopen(url, timeout=limite) as reponse:
            statut = int(getattr(reponse, "status", 200))
            return 200 <= statut < 300
    except Exception:
        return False


def definir_sonde(sonde):
    """Remplace la sonde réseau (tests) ; ``None`` rétablit la sonde réelle."""
    global _sonde
    _sonde = sonde


def reinitialiser_cache():
    """Vide le cache d'état et la marque de vérification en cours."""
    with _verrou:
        _cache.update(issuer=None, etat=None, expire=0.0, sonde_en_cours=False)


def _sonder(config, sonde=None):
    """Exécute la sonde sans jamais lever : un échec vaut « injoignable »."""
    fonction = sonde if sonde is not None else _sonde
    try:
        if fonction is not None:
            return bool(fonction(config))
        return fournisseur_joignable(config)
    except Exception:
        logger.warning("SSO : vérification du fournisseur en échec", exc_info=True)
        return False


def _lire_cache(config, instant):
    with _verrou:
        if _cache["issuer"] != getattr(config, "issuer", None):
            return None
        if _cache["etat"] is None or instant >= _cache["expire"]:
            return None
        return _cache["etat"]


def _memoriser(config, etat, instant):
    with _verrou:
        _cache.update(
            issuer=getattr(config, "issuer", None),
            etat=etat,
            expire=instant + DUREE_CACHE,
        )


def _rafraichir_en_fond(config, sonde=None):
    """Lance au plus une vérification en arrière-plan ; ne bloque jamais."""
    with _verrou:
        if _cache["sonde_en_cours"]:
            return
        _cache["sonde_en_cours"] = True

    def tache():
        try:
            rafraichir(config, sonde=sonde)
        finally:
            with _verrou:
                _cache["sonde_en_cours"] = False

    threading.Thread(target=tache, name="fabsuite-sso-sonde", daemon=True).start()


def rafraichir(config=None, sonde=None):
    """Interroge le fournisseur maintenant et met le cache à jour.

    Réservé au fil de fond, aux tests et au démarrage : une page ordinaire
    passe par :func:`etat_actuel`, qui ne bloque pas.
    """
    config = configuration() if config is None else config
    if config is None:
        reinitialiser_cache()
        return STATE_LOCAL
    etat = STATE_SSO if _sonder(config, sonde) else STATE_SECOURS
    _memoriser(config, etat, time.monotonic())
    return etat


def etat_actuel(attendre=False, *, config=None, sonde=None, maintenant=None):
    """État courant : ``local``, ``sso`` ou ``secours``.

    Par défaut, aucun appel réseau n'est fait dans la requête : un résultat en
    cache est renvoyé, sinon ``secours`` est renvoyé immédiatement et une
    vérification démarre en arrière-plan. ``attendre=True`` force la
    vérification synchrone — réservé aux tests, avec une sonde injectée.
    """
    try:
        config = configuration() if config is None else config
    except Exception:  # pragma: no cover - ceinture et bretelles
        return STATE_LOCAL
    if config is None:
        return STATE_LOCAL

    instant = time.monotonic() if maintenant is None else float(maintenant)
    etat = _lire_cache(config, instant)
    if etat is not None:
        return etat
    if attendre:
        return rafraichir(config, sonde=sonde)

    with _verrou:
        dernier = _cache["etat"] if _cache["issuer"] == getattr(config, "issuer", None) else None
    _rafraichir_en_fond(config, sonde)
    return dernier or STATE_SECOURS


# ═══════════════════════════════════════════════════════════════════════════════
#  SANTÉ ET AVERTISSEMENT
# ═══════════════════════════════════════════════════════════════════════════════

def mot_de_passe_par_defaut():
    """Vrai si le compte admin local porte encore son mot de passe d'usine.

    Le vérificateur est fourni par l'application (``init_sso_mode``) ; à
    défaut, le drapeau ``must_change_password`` du socle d'authentification est
    utilisé. Aucune logique de mot de passe n'est modifiée ici.
    """
    if not has_app_context():
        return False
    info = current_app.extensions.get("fabsuite_sso") or {}
    verifier = info.get("mot_de_passe_par_defaut")
    if verifier is None:
        store = current_app.extensions.get("fabsuite_auth")
        verifier = getattr(store, "must_change_password", None)
    if verifier is None:
        return False
    try:
        return bool(verifier())
    except Exception:
        return False


def avertissement(etat=None, mot_de_passe_defaut=None):
    """Message lisible pour la santé et les journaux, ou ``""``."""
    etat = etat_actuel() if etat is None else etat
    if etat == STATE_SECOURS:
        return (
            "Fournisseur d'identité injoignable : mode secours, connexion locale "
            "utilisée jusqu'au prochain contrôle automatique."
        )
    if etat == STATE_SSO:
        defaut = mot_de_passe_par_defaut() if mot_de_passe_defaut is None else mot_de_passe_defaut
        if defaut:
            return (
                "SSO actif et mot de passe du compte local encore celui d'usine : "
                "la porte de secours fonctionne mais doit être renforcée dès que possible."
            )
    return ""


def etat_pour_sante():
    """Bloc JSON ajouté aux points de santé : état, secours et avertissement."""
    etat = etat_actuel()
    defaut = mot_de_passe_par_defaut()
    return {
        "etat": etat,
        "libelle": LIBELLES.get(etat, etat),
        "mode_secours": etat == STATE_SECOURS,
        "mot_de_passe_admin_par_defaut": defaut,
        "avertissement": avertissement(etat, defaut),
    }


def _journaliser_une_fois(etat):
    """Trace une fois par processus l'avertissement « SSO + mot de passe d'usine »."""
    global _avertissement_journalise
    if etat != STATE_SSO or _avertissement_journalise:
        return
    with _verrou:
        if _avertissement_journalise:
            return
        _avertissement_journalise = True
    if mot_de_passe_par_defaut():
        logger.warning(
            "SSO actif et mot de passe du compte local encore celui d'usine : "
            "la porte de secours reste utilisable, mais changez ce mot de passe."
        )


# ═══════════════════════════════════════════════════════════════════════════════
#  GABARIT ET BLUEPRINT
# ═══════════════════════════════════════════════════════════════════════════════

def _normaliser_chemin(chemin):
    valeur = (chemin or "").strip()
    if not valeur.startswith("/"):
        valeur = "/" + valeur
    return valeur.rstrip("/") or "/"


def _etat_sans_echec():
    try:
        return etat_actuel()
    except Exception:  # pragma: no cover - l'état ne doit jamais casser une page
        logger.warning("SSO : état indisponible, mode secours", exc_info=True)
        return STATE_SECOURS


def reponse_echec_sso(lien=None, message=None):
    """Page de reprise après un échec SSO : aucun champ de connexion locale.

    Utilisée par le masquage (:mod:`sso_mode`) et par les parcours OIDC des
    applications : le retour ne repasse donc jamais par ``/admin/login``, ce
    qui éviterait une boucle de redirection.
    """
    if lien is None:
        try:
            lien = url_for("oidc_sso.login")
        except BuildError:
            lien = "/"
    if not message:
        message = (
            "Le fournisseur d'identité n'a pas confirmé la connexion. "
            "Réessayez, ou attendez le retour automatique du mode secours."
        )
    html = _PAGE_ECHEC_SSO.replace("{lien}", escape(lien))
    return current_app.response_class(
        html.replace("{message}", escape(message)), mimetype="text/html"
    )


_PAGE_ECHEC_SSO = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connexion SSO — FabLab Suite</title><style>
:root{color-scheme:light}*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
padding:24px;background:#0f172a;color:#0f172a;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,Inter,sans-serif}
main{max-width:440px;background:#fff;border-radius:18px;padding:32px 28px;
box-shadow:0 24px 60px -20px #0009}
h1{font-size:20px;margin:0 0 10px}p{font-size:14px;line-height:1.55;color:#334155;margin:0 0 14px}
a{display:inline-block;padding:12px 16px;border-radius:10px;background:#2563eb;color:#fff;
text-decoration:none;font-weight:600;font-size:14px}
</style></head><body><main>
<h1>La connexion SSO n'a pas abouti</h1>
<p>{message}</p>
<p>Le formulaire local reste masqué tant que le fournisseur répond.</p>
<p><a href="{lien}">Réessayer avec FabDesk</a></p>
</main></body></html>"""


def _retour_interne():
    """Destination de retour : un chemin de cette application, jamais une URL."""
    candidat = request.args.get("next")
    if (
        isinstance(candidat, str)
        and candidat.startswith("/")
        and not candidat.startswith("//")
        and "\\" not in candidat
    ):
        return candidat
    return request.path


def _url_connexion_sso(endpoint):
    """URL du parcours SSO de l'application, ou ``None`` s'il n'existe pas.

    ``None`` signifie que l'application n'a pas encore de route SSO : dans ce
    cas la connexion locale reste ouverte (mieux vaut ne bloquer personne).
    """
    retour = _retour_interne()
    try:
        return url_for(endpoint, next=retour)
    except BuildError:
        return None


def _placer_en_tete(app, fonction):
    """Fait passer une garde `before_request` avant celles déjà enregistrées.

    Flask exécute les gardes dans leur ordre d'enregistrement. Une application
    qui enregistre son masquage après son propre contrôle CSRF verrait un POST
    sur la page de connexion refusé (403) au lieu d'être redirigé : ce
    déplacement garantit le même comportement partout.
    """
    if fonction is None:
        return
    fonctions = app.before_request_funcs.get(None) or []
    if fonction not in fonctions:
        return
    fonctions.remove(fonction)
    fonctions.insert(0, fonction)


def create_sso_mode_blueprint(
    *,
    login_paths=("/admin/login",),
    sso_login_endpoint="oidc_sso.login",
    mot_de_passe_par_defaut=None,
):
    """Blueprint : masquage de la connexion locale et données du bandeau."""
    bp = Blueprint("fabsuite_sso", __name__)
    chemins = frozenset(_normaliser_chemin(chemin) for chemin in login_paths)

    if mot_de_passe_par_defaut is not None:
        @bp.record_once
        def _enregistrer_verificateur(state):
            state.app.extensions.setdefault("fabsuite_sso", {})[
                "mot_de_passe_par_defaut"
            ] = mot_de_passe_par_defaut

    @bp.before_app_request
    def _masquer_connexion_locale():
        """En mode SSO, la page de connexion locale n'existe plus.

        GET comme POST : taper l'adresse à la main ou soumettre un ancien
        formulaire mène au parcours SSO, sans jamais afficher le formulaire.
        """
        if request.method not in ("GET", "POST"):
            return None
        if _normaliser_chemin(request.path) not in chemins:
            return None
        if _etat_sans_echec() != STATE_SSO:
            return None
        cible = _url_connexion_sso(sso_login_endpoint)
        if cible is None:
            return None
        if "sso_error" in request.args:
            # Retour d'un échec SSO : rediriger vers /oidc/login boucherait, et
            # afficher le formulaire local rouvrirait la porte masquée. On affiche
            # une page de reprise, sans aucun champ de connexion.
            return reponse_echec_sso(cible)
        return redirect(cible)

    # Référence gardée pour que `init_sso_mode` place le masquage en tête des
    # `before_request`, quel que soit l'ordre d'enregistrement dans l'app.
    bp.garde_connexion_locale = _masquer_connexion_locale

    @bp.app_context_processor
    def _injecter_mode():
        etat = _etat_sans_echec()
        _journaliser_une_fois(etat)
        return {
            "fs_sso": {
                "etat": etat,
                "local": etat == STATE_LOCAL,
                "sso": etat == STATE_SSO,
                "secours": etat == STATE_SECOURS,
            },
            # Canal beta : les applications de la branche beta affichent un
            # bandeau. Le stable n'a pas cette variable, donc aucun rendu ne
            # change pour lui.
            "fabsuite_canal": os.environ.get("FABSUITE_CHANNEL", "")
            .strip()
            .lower(),
        }

    return bp


def init_sso_mode(
    app,
    *,
    login_paths=("/admin/login",),
    sso_login_endpoint="oidc_sso.login",
    mot_de_passe_par_defaut=None,
):
    """Installe le mode SSO sur une application.

    À appeler **avant** ``init_admin_auth`` : le masquage de la connexion doit
    passer avant le contrôle CSRF pour qu'un POST sur ``/admin/login`` soit
    redirigé, et non refusé.
    """
    app.extensions["fabsuite_sso"] = {
        "mot_de_passe_par_defaut": mot_de_passe_par_defaut
    }
    blueprint = create_sso_mode_blueprint(
        login_paths=login_paths,
        sso_login_endpoint=sso_login_endpoint,
        mot_de_passe_par_defaut=mot_de_passe_par_defaut,
    )
    app.register_blueprint(blueprint)
    _placer_en_tete(app, getattr(blueprint, "garde_connexion_locale", None))
    config = configuration()
    if config is not None:
        # Premier contrôle hors requête : la première page trouve déjà un état.
        _rafraichir_en_fond(config)
    return app
