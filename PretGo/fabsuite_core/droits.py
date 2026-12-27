"""fabsuite_core.droits — application des profils de droits de l'Annuaire.

Règle de la Suite :

- Keycloak gère seulement les comptes et les mots de passe (identité) ;
- FabHome garde les profils de droits (cases à cocher) rattachés aux fiches
  de l'Annuaire liées à un compte Keycloak (``keycloak_sub``) ;
- chaque application applique ces droits à chaque requête.

Conséquences, volontairement prudentes (fail-closed) :

- un compte sans fiche, sans profil, ou dont le profil ne coche pas l'action
  demandée n'a aucun droit sur cette action ;
- le compte d'administration partagé de la Suite garde tous les droits ;
- une session locale de secours (sans ``oidc_sub``, rôle ``admin`` ou
  marqueur d'admin partagé) garde tous les droits ; tout autre rôle local
  est refusé ;
- si FabHome ne répond pas, aucun droit n'est accordé (message clair) ;
- les changements de profil s'appliquent à la requête suivante, sans
  reconnexion, et les anciens cookies qui portaient ``admin_role=admin``
  sont recalculés.

Ce fichier est copié à l'identique dans les cinq copies ``fabsuite_core`` et
vérifié par ``tests/contract_fabsuite.py``.
"""

from __future__ import annotations

import html
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import wraps

from flask import Response, current_app, g, has_request_context, jsonify, request, session

logger = logging.getLogger("fabsuite_core.droits")

SESSION_DROITS = "fabsuite_droits"
SESSION_ADMIN_PARTAGE = "fabsuite_admin_partage"
SESSION_PROFIL_CODE = "fabsuite_profil_code"
SESSION_SOURCE = "fabsuite_droits_source"
SESSION_ERREUR = "fabsuite_droits_erreur"

SOURCE_LOCAL = "local"
SOURCE_ADMIN_PARTAGE = "admin_partage"
SOURCE_ANNUAIRE = "annuaire"
SOURCE_INDISPONIBLE = "indisponible"
SOURCE_ANONYME = "anonyme"

MESSAGE_INDISPONIBLE = (
    "Vos droits n'ont pas pu être vérifiés pour le moment. Réessayez dans "
    "un instant ; si le problème continue, contactez l'administrateur de "
    "la FabLab Suite."
)


def _resume(droits, *, admin_partage=False, profil_code="", profil_nom="",
            fiche_id="", source=SOURCE_ANNUAIRE, erreur=""):
    """Résultat normalisé, jamais levé vers l'appelant."""
    propres = []
    vus = set()
    if not admin_partage:
        for element in droits or []:
            action_id = str(element or "").strip()
            if action_id and len(action_id) <= 160 and action_id not in vus:
                vus.add(action_id)
                propres.append(action_id)
    return {
        "droits": propres,
        "admin_partage": bool(admin_partage),
        "profil_code": str(profil_code or "").strip(),
        "profil_nom": str(profil_nom or "").strip(),
        "fiche_id": str(fiche_id or "").strip(),
        "source": str(source or SOURCE_ANNUAIRE),
        "erreur": str(erreur or ""),
    }


def resultat_indisponible(message=""):
    """Aucun droit, source indisponible : l'utilisateur reçoit un message clair."""
    return _resume([], source=SOURCE_INDISPONIBLE,
                   erreur=message or MESSAGE_INDISPONIBLE)


def adresse_fabhome(env=None):
    """Base HTTP de FabHome pour l'appel serveur à serveur des droits.

    Ordre : ``FABHOME_URL`` explicite, origine de ``FABHOME_OIDC_REDIRECT_URL``,
    adresse publique déduite de ``FABSUITE_DOMAINE`` (même calcul que le
    lanceur et les autres applications), puis adresse locale IP/port.

    La redirection OIDC propre à l'application (``FABSUITE_OIDC_REDIRECT_URL``)
    n'est jamais utilisée : dans FabTrack ou PretGo elle désigne l'application
    elle-même, ce qui la ferait s'appeler elle-même au lieu de FabHome.
    """
    env = os.environ if env is None else env
    base = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    if base:
        return base
    redirect_url = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect_url:
        parties = urllib.parse.urlsplit(redirect_url)
        if parties.scheme in ("http", "https") and parties.netloc:
            return f"{parties.scheme}://{parties.netloc}"
    domaine = str(env.get("FABSUITE_DOMAINE") or "").strip()
    if domaine:
        try:
            from .adresses import url_app
        except Exception:
            url_app = None
        if url_app is not None:
            url = url_app("fabhome", domaine)
            if url:
                return str(url).rstrip("/")
    ip = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    if ip:
        port = str(env.get("FABHOME_PORT") or "3001").strip()
        return f"http://{ip}:{port}"
    return ""


def resoudre_droits_http(sub, username="", *, env=None, timeout=1.5,
                         transport=None, token=None, base=None):
    """Demande à FabHome les droits du compte Keycloak (sub + username).

    Ne lève jamais : toute erreur, réponse invalide ou absence de
    configuration renvoie un résultat sans droits (fail-closed).
    ``transport`` sert aux tests : ``transport(url, headers, timeout)``
    renvoie ``(status, corps)``.
    """
    sub = str(sub or "").strip()
    username = str(username or "").strip()
    if not sub:
        return resultat_indisponible()
    env = os.environ if env is None else env
    adresse = str(base or adresse_fabhome(env) or "").strip().rstrip("/")
    jeton = (
        str(token).strip()
        if token is not None
        else str(env.get("PRETGO_API_TOKEN") or "").strip()
    )
    if not jeton and has_request_context():
        try:
            jeton = str(current_app.config.get("PRETGO_API_TOKEN") or "").strip()
        except Exception:
            jeton = ""
    if not adresse:
        logger.warning(
            "Adresse de FabHome introuvable : renseignez FABHOME_URL ou "
            "FABSUITE_DOMAINE pour que les droits puissent être vérifiés."
        )
        return resultat_indisponible()
    if not jeton:
        return resultat_indisponible()
    url = (
        adresse
        + "/api/annuaire/comptes/"
        + urllib.parse.quote(sub, safe="")
        + "/droits"
    )
    if username:
        url += "?" + urllib.parse.urlencode({"username": username})
    headers = {
        "Accept": "application/json",
        "X-FabSuite-Token": jeton,
    }
    try:
        if callable(transport):
            reponse = transport(url, dict(headers), timeout)
            status, corps = reponse[0], reponse[1]
        else:
            requete = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(requete, timeout=timeout) as reponse:
                status = reponse.status
                corps = reponse.read()
    except Exception as exc:  # réseau, délai, HTTP, etc.
        logger.warning("Droits FabHome indisponibles : %s", exc)
        return resultat_indisponible()
    if status != 200:
        logger.warning("Droits FabHome : HTTP %s", status)
        return resultat_indisponible()
    try:
        if isinstance(corps, dict):
            donnees = corps
        else:
            if isinstance(corps, bytes):
                corps = corps.decode("utf-8", errors="replace")
            donnees = json.loads(corps)
    except (TypeError, ValueError):
        logger.warning("Droits FabHome : réponse JSON illisible")
        return resultat_indisponible()
    if not isinstance(donnees, dict):
        return resultat_indisponible()
    if "droits" not in donnees and "admin_partage" not in donnees:
        return resultat_indisponible()
    if donnees.get("admin_partage"):
        return _resume(
            [],
            admin_partage=True,
            profil_code=donnees.get("profil_code") or "",
            profil_nom=donnees.get("profil_nom") or "",
            fiche_id=donnees.get("fiche_id") or "",
            source=SOURCE_ADMIN_PARTAGE,
        )
    droits = donnees.get("droits")
    if not isinstance(droits, list):
        droits = []
    return _resume(
        droits,
        admin_partage=False,
        profil_code=donnees.get("profil_code") or "",
        profil_nom=donnees.get("profil_nom") or "",
        fiche_id=donnees.get("fiche_id") or "",
        source=SOURCE_ANNUAIRE,
    )


def resoudre_droits_local(sub, username="", *, est_admin_partage,
                          find_fiche, get_droits):
    """Résolution dans FabHome même, sans appel HTTP (source de vérité)."""
    try:
        if est_admin_partage(username):
            return _resume([], admin_partage=True, source=SOURCE_ADMIN_PARTAGE)
        fiche = find_fiche(str(sub or "").strip())
        if not fiche:
            return _resume([], source=SOURCE_ANNUAIRE)
        fiche_id = str(fiche.get("id") or "").strip()
        droits = get_droits(fiche_id) if fiche_id else []
        return _resume(
            droits,
            profil_code=fiche.get("profil_code") or "",
            profil_nom=fiche.get("profil_nom") or "",
            fiche_id=fiche_id,
            source=SOURCE_ANNUAIRE,
        )
    except Exception:
        logger.warning("Droits FabHome : résolution locale impossible", exc_info=True)
        return resultat_indisponible()


def _resoudre_session():
    """Interroge le résolveur installé pour la session SSO courante."""
    config = current_app.extensions.get("fabsuite_droits") or {}
    resolver = config.get("resolver") or resoudre_droits_http
    sub = str(session.get("oidc_sub") or "").strip()
    username = str(session.get("oidc_username") or "").strip()
    try:
        resultat = resolver(sub, username, session)
    except TypeError:
        try:
            resultat = resolver(sub, username)
        except Exception:
            logger.warning("Droits : résolveur en échec", exc_info=True)
            return resultat_indisponible()
    except Exception:
        logger.warning("Droits : résolveur en échec", exc_info=True)
        return resultat_indisponible()
    if not isinstance(resultat, dict):
        return resultat_indisponible()
    admin_partage = bool(resultat.get("admin_partage"))
    return _resume(
        resultat.get("droits") if not admin_partage else [],
        admin_partage=admin_partage,
        profil_code=resultat.get("profil_code") or "",
        profil_nom=resultat.get("profil_nom") or "",
        fiche_id=resultat.get("fiche_id") or "",
        source=resultat.get("source") or SOURCE_ANNUAIRE,
        erreur=resultat.get("erreur") or "",
    )


def _ecrire_session(cle, valeur):
    """N'écrit la session que si la valeur change (évite un cookie inutile)."""
    if session.get(cle) != valeur:
        session[cle] = valeur


def rafraichir_droits():
    """Recalcule les droits de la session pour cette requête.

    Appelé au début de chaque requête et, par sécurité, à la première
    lecture de droit si l'ordre des hooks Flask place une garde avant nous.
    """
    if not has_request_context():
        return
    if getattr(g, "_fabsuite_droits_charges", False):
        return
    g._fabsuite_droits_charges = True
    g.fabsuite_est_admin = False
    g.fabsuite_admin_partage = False
    g.fabsuite_droits = []
    g.fabsuite_droits_source = SOURCE_ANONYME
    g.fabsuite_droits_erreur = ""
    g.fabsuite_profil_code = ""
    g.fabsuite_profil_nom = ""
    g.fabsuite_fiche_id = ""

    if not session.get("admin_logged_in"):
        return

    sub = str(session.get("oidc_sub") or "").strip()
    if not sub:
        # Session locale de secours ou compte partagé local : tous les droits
        # seulement si le rôle local est explicitement ``admin`` ou si le
        # marqueur d'admin partagé de la Suite est présent. Une session sans
        # rôle, avec un rôle inconnu ou ``user``/``staff`` reste sans droit.
        role_local = str(session.get("admin_role") or "").strip().lower()
        g.fabsuite_droits_source = SOURCE_LOCAL
        config = current_app.extensions.get("fabsuite_droits") or {}
        role_requis = bool(config.get("local_role_requis"))
        if role_local == "admin" or (
            not role_local and session.get("fabsuite_shared_admin")
        ):
            g.fabsuite_est_admin = True
            g.fabsuite_admin_partage = True
            g.fabsuite_droits = None
        elif not role_requis and not role_local:
            # Applications où la connexion locale historique ne pose pas de
            # rôle : une session locale sans rôle reste le compte admin local.
            g.fabsuite_est_admin = True
            g.fabsuite_admin_partage = True
            g.fabsuite_droits = None
        else:
            g.fabsuite_droits = []
        return

    resultat = _resoudre_session()
    admin_partage = bool(resultat.get("admin_partage"))
    droits = list(resultat.get("droits") or [])
    source = resultat.get("source") or SOURCE_ANNUAIRE
    erreur = resultat.get("erreur") or ""
    g.fabsuite_est_admin = admin_partage
    g.fabsuite_admin_partage = admin_partage
    g.fabsuite_droits = None if admin_partage else droits
    g.fabsuite_droits_source = source
    g.fabsuite_droits_erreur = erreur
    g.fabsuite_profil_code = resultat.get("profil_code") or ""
    g.fabsuite_profil_nom = resultat.get("profil_nom") or ""
    g.fabsuite_fiche_id = resultat.get("fiche_id") or ""

    _ecrire_session(SESSION_DROITS, droits)
    _ecrire_session(SESSION_ADMIN_PARTAGE, admin_partage)
    _ecrire_session(SESSION_PROFIL_CODE, resultat.get("profil_code") or "")
    _ecrire_session(SESSION_SOURCE, source)
    _ecrire_session(SESSION_ERREUR, bool(erreur))
    _ecrire_session("admin_role", "admin" if admin_partage else "user")
    if admin_partage and not session.get("admin_unlocked_at"):
        session["admin_unlocked_at"] = time.time()


def est_admin_suite():
    """Vrai pour le compte admin partagé ou une session locale de secours."""
    if not session.get("admin_logged_in"):
        return False
    rafraichir_droits()
    return bool(getattr(g, "fabsuite_est_admin", False))


def a_droit(action):
    """Vrai si la session possède l'action demandée (jamais pour un anonyme)."""
    if not session.get("admin_logged_in"):
        return False
    action_id = str(action or "").strip()
    if not action_id:
        return False
    rafraichir_droits()
    if getattr(g, "fabsuite_est_admin", False):
        return True
    return action_id in (getattr(g, "fabsuite_droits", None) or [])


def a_un_droit(actions):
    """Vrai si au moins une des actions (chaîne ou liste) est accordée."""
    if not session.get("admin_logged_in"):
        return False
    rafraichir_droits()
    if getattr(g, "fabsuite_est_admin", False):
        return True
    if isinstance(actions, str):
        actions = [actions]
    disponibles = set(getattr(g, "fabsuite_droits", None) or [])
    return any(str(a or "").strip() in disponibles for a in (actions or []))


def droits_utilisateur():
    """Liste des droits de la session, ou ``None`` pour un accès complet."""
    if not session.get("admin_logged_in"):
        return []
    rafraichir_droits()
    if getattr(g, "fabsuite_est_admin", False):
        return None
    return list(getattr(g, "fabsuite_droits", None) or [])


def profil_code_courant():
    if not session.get("admin_logged_in"):
        return ""
    rafraichir_droits()
    return str(getattr(g, "fabsuite_profil_code", "") or "")


def droits_indisponibles():
    if not session.get("admin_logged_in"):
        return False
    rafraichir_droits()
    return getattr(g, "fabsuite_droits_source", "") == SOURCE_INDISPONIBLE


def _accepte_json_refus():
    if request.path == "/api" or request.path.startswith("/api/") or "/api/" in request.path:
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    mode = (request.headers.get("Sec-Fetch-Mode") or "").strip().lower()
    if mode and mode != "navigate":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _page_refus_html(app_label, message):
    label = html.escape(str(app_label or "FabLab Suite"))
    texte = html.escape(str(message or "Accès refusé."))
    return (
        "<!doctype html>\n"
        '<html lang="fr">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Accès refusé — {label}</title>\n"
        "<style>\n"
        "body{margin:0;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;"
        "background:#f8fafc;color:#0f172a;display:flex;min-height:100vh;"
        "align-items:center;justify-content:center;padding:24px;box-sizing:border-box}\n"
        ".carte{max-width:560px;background:#fff;border:1px solid #e2e8f0;"
        "border-radius:16px;padding:32px;box-shadow:0 10px 30px rgba(15,23,42,.08)}\n"
        ".badge{display:inline-block;font-size:12px;font-weight:700;letter-spacing:.06em;"
        "text-transform:uppercase;color:#b45309;background:#fef3c7;"
        "border-radius:999px;padding:4px 10px;margin-bottom:14px}\n"
        "h1{font-size:24px;margin:0 0 12px}\n"
        "p{line-height:1.55;margin:0 0 18px;color:#334155}\n"
        "a.btn{display:inline-block;background:#0f172a;color:#fff;text-decoration:none;"
        "font-weight:600;padding:10px 16px;border-radius:10px}\n"
        "a.btn:hover{background:#1e293b}\n"
        ".app{margin-top:18px;font-size:12px;color:#64748b}\n"
        "</style>\n</head>\n<body>\n"
        '<main class="carte">\n'
        '<span class="badge">Accès refusé</span>\n'
        "<h1>Vous n'avez pas accès à cette page</h1>\n"
        f"<p>{texte}</p>\n"
        '<a class="btn" href="/">Retour à l\'accueil</a>\n'
        f'<p class="app">{label} · FabLab Suite</p>\n'
        "</main>\n</body>\n</html>\n"
    )


def message_refus(action=None, message=None):
    """Message lisible expliquant le refus, sans détail technique."""
    if message:
        return str(message)
    if droits_indisponibles():
        return MESSAGE_INDISPONIBLE
    label = ""
    if action:
        try:
            from .access_policy import action as _action

            entree = _action(action)
            if entree:
                label = str(entree.get("label") or "").strip()
        except Exception:
            label = ""
    if label:
        return (
            "Vous n'avez pas les droits nécessaires pour cette action : "
            f"{label}. Demandez à l'administrateur de modifier votre profil "
            "dans l'Annuaire FabHome."
        )
    return (
        "Vous n'avez pas les droits nécessaires pour cette action. "
        "Demandez à l'administrateur de modifier votre profil dans "
        "l'Annuaire FabHome."
    )


def refus_droit(action=None, message=None, app_label=None, status=403):
    """Réponse de refus commune : JSON clair pour les API, page HTML sinon."""
    texte = message_refus(action, message)
    if _accepte_json_refus():
        return (
            jsonify(
                ok=False,
                code="droit_insuffisant",
                error=texte,
                action=str(action or ""),
            ),
            status,
        )
    label = app_label or current_app.config.get("FABSUITE_DROITS_LABEL") or "FabLab Suite"
    return Response(
        _page_refus_html(label, texte),
        status=status,
        mimetype="text/html; charset=utf-8",
    )


def exiger_droit(action):
    """Décorateur simple : laisse l'authentification anonyme répondre d'abord."""
    def decorateur(view):
        @wraps(view)
        def enveloppe(*args, **kwargs):
            if session.get("admin_logged_in") and not a_droit(action):
                return refus_droit(action)
            return view(*args, **kwargs)

        return enveloppe
    return decorateur


def installer_droits(app, *, app_label="", resolver=None, except_endpoints=(),
                     local_role_requis=False):
    """Branche le calcul des droits sur l'application Flask.

    - un hook ``before_request`` rafraîchit les droits avant les gardes ;
    - les globals Jinja ``a_droit``, ``a_un_droit``, ``est_admin_suite``,
      ``droits_utilisateur`` et ``profil_code_courant`` sont disponibles ;
    - ``resolver(sub, username, session)`` renvoie le dictionnaire normalisé
      (par défaut l'appel HTTP à FabHome).
    """
    app.config["FABSUITE_DROITS_LABEL"] = app_label or app.name
    app.extensions["fabsuite_droits"] = {
        "resolver": resolver or resoudre_droits_http,
        "label": app_label or app.name,
        "except_endpoints": frozenset(except_endpoints or ()),
        "local_role_requis": bool(local_role_requis),
    }
    globals_jinja = {
        "a_droit": a_droit,
        "a_un_droit": a_un_droit,
        "est_admin_suite": est_admin_suite,
        "droits_utilisateur": droits_utilisateur,
        "profil_code_courant": profil_code_courant,
        "droits_indisponibles": droits_indisponibles,
    }
    app.jinja_env.globals.update(globals_jinja)

    @app.context_processor
    def _injecter_droits():
        if session.get("admin_logged_in"):
            rafraichir_droits()
        return {
            **globals_jinja,
            "profil_droits": profil_code_courant() if session.get("admin_logged_in") else "",
            "source_droits": getattr(g, "fabsuite_droits_source", SOURCE_ANONYME)
            if has_request_context()
            else SOURCE_ANONYME,
            "droits_erreur": bool(getattr(g, "fabsuite_droits_erreur", ""))
            if has_request_context()
            else False,
        }

    @app.before_request
    def _rafraichir_droits_avant_requete():
        endpoint = request.endpoint or ""
        if endpoint == "static" or endpoint.endswith(".static"):
            return None
        exclus = (current_app.extensions.get("fabsuite_droits") or {}).get(
            "except_endpoints"
        ) or ()
        if endpoint in exclus:
            return None
        rafraichir_droits()
        return None

    return app
