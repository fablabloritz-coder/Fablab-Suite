"""fabsuite_core.annuaire_champs — Champs des apps liés à l'Annuaire.

Les règles « quelle liste de l'Annuaire alimente tel champ d'une app » vivent
dans la base de l'Annuaire (FabHome). Ce module partagé les lit via l'API
inter-apps ``GET /api/annuaire/champs-lies`` avec le jeton partagé
``PRETGO_API_TOKEN``. Si FabHome est absent ou répond mal, il retombe sur les
valeurs par défaut déclarées à UN seul endroit : ``annuaire_champs.json``,
posé à côté de ce module et copié à l'identique dans chaque application.

Format exact d'une règle ::

    {
      "cle": "fabtrack.preparateur_supplementaire",
      "app": "fabtrack",
      "libelle": "Préparateur supplémentaire",
      "description": "...",
      "source": {"mode": "tout" | "types" | "profils", "valeurs": ["..."]},
      "choix_multiple": true,
      "texte_libre": false,
      "modifiable": true
    }

Usage dans une application ::

    from fabsuite_core import annuaire_champs

    regle = annuaire_champs.regle_champ("fabtrack.preparateur_supplementaire")
    fiches = annuaire_champs.filtrer_humains(regle, fiches_annuaire)

``transport`` (optionnel) reçoit ``(url, headers, timeout)`` et retourne
``(status, payload_json, erreur)`` : il permet de tester sans réseau.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

_CHEMIN_DEFAUTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "annuaire_champs.json"
)
_TAILLE_MAX_REPONSE = 512 * 1024
_TIMEOUT_SECONDES = 1.5
_ECHEC_CACHE_SECONDES = 5
_CACHE_LOCK = threading.Lock()
_CACHE_ECHEC = {}
_DEFAUTS_CACHE = None


def normaliser_regle(brut):
    """Forme canonique d'une règle, ou ``None`` si elle est inutilisable."""
    if not isinstance(brut, dict):
        return None
    cle = str(brut.get("cle") or "").strip()
    app = str(brut.get("app") or "").strip()
    if not cle or not app:
        return None
    source = brut.get("source")
    if not isinstance(source, dict):
        return None
    mode = str(source.get("mode") or "").strip().casefold()
    if mode not in ("tout", "types", "profils"):
        return None
    valeurs = []
    if mode != "tout":
        for valeur in source.get("valeurs") or []:
            texte = str(valeur or "").strip()
            if texte and texte not in valeurs:
                valeurs.append(texte)
        if not valeurs:
            return None
    return {
        "cle": cle,
        "app": app,
        "libelle": str(brut.get("libelle") or cle).strip() or cle,
        "description": str(brut.get("description") or "").strip(),
        "source": {"mode": mode, "valeurs": valeurs},
        "choix_multiple": bool(brut.get("choix_multiple")),
        "texte_libre": bool(brut.get("texte_libre")),
        "modifiable": bool(brut.get("modifiable", True)),
    }


def charger_defaults():
    """Liste des règles par défaut lues dans ``annuaire_champs.json``."""
    global _DEFAUTS_CACHE
    if _DEFAUTS_CACHE is not None:
        return copy.deepcopy(_DEFAUTS_CACHE)
    with open(_CHEMIN_DEFAUTS, encoding="utf-8") as fichier:
        data = json.load(fichier)
    regles = []
    for brut in data.get("champs") or []:
        regle = normaliser_regle(brut)
        if regle:
            regles.append(regle)
    _DEFAUTS_CACHE = regles
    return copy.deepcopy(regles)


def reinitialiser_cache():
    """Vide le cache des échecs réseau (tests et diagnostic)."""
    with _CACHE_LOCK:
        _CACHE_ECHEC.clear()


def _adresse_fabhome(env):
    explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    if explicite:
        return explicite
    redirect = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect:
        try:
            from urllib.parse import urlsplit
            morceaux = urlsplit(redirect)
            if morceaux.scheme in ("http", "https") and morceaux.netloc:
                return f"{morceaux.scheme}://{morceaux.netloc}"
        except Exception:
            pass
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
    ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    port = str(env.get("FABHOME_PORT") or "").strip()
    if ip_locale and port:
        return f"http://{ip_locale}:{port}"
    if port:
        hote = "host.docker.internal" if os.path.exists("/.dockerenv") else "127.0.0.1"
        return f"http://{hote}:{port}"
    try:
        from . import adresses as fs_adresses
        url = fs_adresses.url_app("fabhome")
        if url:
            return url.rstrip("/")
    except Exception:
        pass
    return ""


def _transport_defaut(url, headers, timeout):
    requete = Request(url, headers=headers)
    try:
        with urlopen(requete, timeout=timeout) as reponse:
            status = getattr(reponse, "status", 200)
            brut = reponse.read(_TAILLE_MAX_REPONSE + 1)
    except HTTPError as exc:
        return exc.code, None, f"HTTP {exc.code}"
    except Exception as exc:
        return None, None, str(exc) or "FabHome injoignable"
    if len(brut) > _TAILLE_MAX_REPONSE:
        return status, None, "Réponse trop grande"
    try:
        payload = json.loads(brut.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return status, None, "Réponse illisible"
    return status, payload, ""


def _lire_distantes(env, transport=None, timeout=_TIMEOUT_SECONDES,
                    forcer=False):
    base = _adresse_fabhome(env)
    jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
    if not base or not jeton:
        return None
    cle_cache = (base, jeton)
    maintenant = time.monotonic()
    if not forcer:
        with _CACHE_LOCK:
            echec = _CACHE_ECHEC.get(cle_cache)
            if echec and maintenant - echec < _ECHEC_CACHE_SECONDES:
                return None
    url = base + "/api/annuaire/champs-lies"
    headers = {"Accept": "application/json", "X-FabSuite-Token": jeton}
    fonction = transport or _transport_defaut
    try:
        status, payload, erreur = fonction(url, headers, timeout)
    except Exception as exc:
        status, payload, erreur = None, None, str(exc)
    regles = None
    if status == 200 and isinstance(payload, dict) and isinstance(payload.get("champs"), list):
        regles = {}
        for brut in payload["champs"]:
            regle = normaliser_regle(brut)
            if regle:
                regles[regle["cle"]] = regle
    if regles:
        with _CACHE_LOCK:
            _CACHE_ECHEC.pop(cle_cache, None)
        return regles
    with _CACHE_LOCK:
        _CACHE_ECHEC[cle_cache] = maintenant
    return None


def regles_champs_lies(env=None, transport=None, timeout=_TIMEOUT_SECONDES,
                       forcer=False):
    """Toutes les règles par clé : FabHome si joignable, sinon défauts.

    Les règles distantes complètent les défauts : un champ connu du code mais
    pas encore présent dans la base garde sa valeur par défaut.
    """
    env = os.environ if env is None else env
    resultat = {regle["cle"]: regle for regle in charger_defaults()}
    distantes = _lire_distantes(
        env, transport=transport, timeout=timeout, forcer=forcer
    )
    if distantes:
        resultat.update(distantes)
    return copy.deepcopy(resultat)


def regle_champ(cle, env=None, transport=None, timeout=_TIMEOUT_SECONDES,
                forcer=False):
    """Règle d'un champ par sa clé stable ; repli « tout l'Annuaire »."""
    cle = str(cle or "").strip()
    regles = regles_champs_lies(
        env=env, transport=transport, timeout=timeout, forcer=forcer
    )
    if cle in regles:
        return regles[cle]
    return {
        "cle": cle,
        "app": cle.split(".", 1)[0] if "." in cle else "",
        "libelle": cle,
        "description": "",
        "source": {"mode": "tout", "valeurs": []},
        "choix_multiple": False,
        "texte_libre": False,
        "modifiable": False,
    }


def correspond(regle, humain):
    """Vrai si une fiche de l'Annuaire entre dans la source de la règle."""
    if not isinstance(humain, dict):
        return False
    source = (regle or {}).get("source") or {}
    mode = str(source.get("mode") or "tout").strip().casefold()
    if mode == "tout":
        return True
    valeurs = {
        str(v or "").strip().casefold()
        for v in source.get("valeurs") or []
        if str(v or "").strip()
    }
    if not valeurs:
        return False
    if mode == "types":
        return str(humain.get("type_code") or "").strip().casefold() in valeurs
    if mode == "profils":
        return str(humain.get("profil_code") or "").strip().casefold() in valeurs
    return True


def filtrer_humains(regle, humains):
    """Fiches (ou entrées FabTrack) qui correspondent à la règle."""
    return [
        humain for humain in humains or ()
        if correspond(regle, humain)
    ]


def resume_regle(regle, libelles_types=None, libelles_profils=None):
    """Résumé lisible d'une règle pour l'écran et la documentation."""
    source = (regle or {}).get("source") or {}
    mode = str(source.get("mode") or "tout").strip().casefold()
    libelles_types = libelles_types or {}
    libelles_profils = libelles_profils or {}
    if mode == "tout":
        source_texte = "Tout l'Annuaire"
    elif mode == "types":
        valeurs = [str(v) for v in source.get("valeurs") or []]
        noms = [libelles_types.get(v, v) for v in valeurs]
        prefixe = "Type" if len(valeurs) <= 1 else "Types"
        source_texte = f"{prefixe} : {', '.join(noms)}" if noms else "Types : aucun"
    elif mode == "profils":
        valeurs = [str(v) for v in source.get("valeurs") or []]
        noms = [libelles_profils.get(v, v) for v in valeurs]
        prefixe = "Profil" if len(valeurs) <= 1 else "Profils"
        source_texte = f"{prefixe} : {', '.join(noms)}" if noms else "Profils : aucun"
    else:
        source_texte = str(mode)
    choix = "Choix multiple" if (regle or {}).get("choix_multiple") else "Choix simple"
    texte = "Texte libre : oui" if (regle or {}).get("texte_libre") else "Texte libre : non"
    return f"{source_texte} · {choix} · {texte}"
