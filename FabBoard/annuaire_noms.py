"""Noms courants de l'Annuaire FabHome pour les widgets FabBoard.

FabBoard lit l'Annuaire en lecture seule (``GET /api/annuaire/humains`` avec le
jeton partagé ``PRETGO_API_TOKEN``) et garde un cache mémoire très court. Les
widgets ne réécrivent jamais les noms figés dans les sources : ils reçoivent un
champ calculé ``preparateur_nom_courant`` / ``nom_courant`` et retombent sur le
nom d'origine si l'Annuaire ne répond pas.
"""

from __future__ import annotations

import os
import threading
import time
from urllib.parse import urlsplit

import requests as http_requests

_TIMEOUT_DEFAUT = 1.5
_TTL_DEFAUT = 60.0
_ECHEC_TTL = 5.0

_CACHE_LOCK = threading.Lock()
_CACHE = {}
_ECHECS = {}


def _config_value(nom, env=None):
    """Valeur de configuration Flask (tests) puis variable d'environnement."""
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            valeur = current_app.config.get(nom)
            if valeur is not None:
                return str(valeur).strip()
    except Exception:
        pass
    source = os.environ if env is None else env
    return str(source.get(nom) or "").strip()


def _dans_docker():
    return os.path.exists("/.dockerenv")


def _adresse_fabhome(env=None):
    explicite = _config_value("FABHOME_URL", env).rstrip("/")
    if explicite:
        return explicite
    redirect = _config_value("FABHOME_OIDC_REDIRECT_URL", env)
    if redirect:
        try:
            morceaux = urlsplit(redirect)
            if morceaux.scheme in ("http", "https") and morceaux.netloc:
                return f"{morceaux.scheme}://{morceaux.netloc}".rstrip("/")
        except ValueError:
            pass
    ip_locale = _config_value("FABSUITE_LOCAL_IP", env)
    port = _config_value("FABHOME_PORT", env)
    if ip_locale and ip_locale.lower() not in ("localhost", "127.0.0.1", "::1"):
        return f"http://{ip_locale}:{port}" if port else f"http://{ip_locale}"
    if port:
        hote = "host.docker.internal" if _dans_docker() else "127.0.0.1"
        return f"http://{hote}:{port}"
    try:
        from fabsuite_core import adresses as fs_adresses

        url = fs_adresses.url_app("fabhome")
        if url:
            return str(url).rstrip("/")
    except Exception:
        pass
    return ""


def _ttl():
    try:
        valeur = float(_config_value("FABBOARD_ANNUAIRE_NAMES_TTL") or _TTL_DEFAUT)
    except ValueError:
        valeur = _TTL_DEFAUT
    return max(0.0, min(valeur, 3600.0))


def reinitialiser_cache():
    """Vide le cache des noms (tests et diagnostic)."""
    with _CACHE_LOCK:
        _CACHE.clear()
        _ECHECS.clear()


clear_cache = reinitialiser_cache


def _transport(url, headers, timeout):
    """Requête HTTP brute, remplaçable dans les tests."""
    reponse = http_requests.get(url, headers=headers, timeout=timeout)
    reponse.raise_for_status()
    return reponse.json()


def _nom_complet(humain):
    prenom = str(humain.get("prenom") or "").strip()
    nom = str(humain.get("nom") or "").strip()
    return " ".join(part for part in (prenom, nom) if part).strip()


def _lire_noms(payload):
    """Transforme la réponse /api/annuaire/humains en {fiche_id: nom complet}."""
    humains = payload.get("humains") if isinstance(payload, dict) else payload
    if not isinstance(humains, list):
        return {}
    noms = {}
    for humain in humains:
        if not isinstance(humain, dict):
            continue
        fiche_id = str(humain.get("id") or humain.get("fiche_id") or "").strip()
        nom = _nom_complet(humain)
        if fiche_id and nom:
            noms[fiche_id] = nom
    return noms


def noms_courants(*, forcer=False, env=None, transport=None, timeout=None):
    """Noms Annuaire courants par identifiant stable, ou ``{}`` si indisponible."""
    base = _adresse_fabhome(env)
    jeton = _config_value("PRETGO_API_TOKEN", env)
    if not base or not jeton:
        return {}

    cle = (base, jeton)
    maintenant = time.monotonic()
    if not forcer:
        with _CACHE_LOCK:
            entree = _CACHE.get(cle)
            if entree and maintenant - entree[0] < _ttl():
                return dict(entree[1])
            echec = _ECHECS.get(cle)
            if echec and maintenant - echec < _ECHEC_TTL:
                return {}

    try:
        duree = timeout if timeout is not None else _TIMEOUT_DEFAUT
        payload = (transport or _transport)(
            base + "/api/annuaire/humains",
            {"Accept": "application/json", "X-FabSuite-Token": jeton},
            duree,
        )
        noms = _lire_noms(payload)
        if not isinstance(payload, (dict, list)):
            raise ValueError("Réponse Annuaire illisible")
    except Exception:
        with _CACHE_LOCK:
            _ECHECS[cle] = maintenant
        return {}

    with _CACHE_LOCK:
        _ECHECS.pop(cle, None)
        _CACHE[cle] = (maintenant, noms)
    return dict(noms)


def _fiche_id(item, cles):
    if not isinstance(item, dict):
        return ""
    for cle in cles:
        valeur = str(item.get(cle) or "").strip()
        if valeur:
            return valeur
    return ""


def _nom_courant_pour(item, noms, cles_fiche, champ):
    fiche_id = _fiche_id(item, cles_fiche)
    if fiche_id and noms.get(fiche_id):
        return noms[fiche_id]
    return str(item.get(champ) or "").strip() if isinstance(item, dict) else ""


def enrichir_consommations(items, noms=None):
    """Copie les consommations en ajoutant les noms courants calculés."""
    if not isinstance(items, list):
        return []
    noms = noms_courants() if noms is None else noms
    resultat = []
    for item in items:
        if not isinstance(item, dict):
            continue
        copie = dict(item)
        copie["preparateur_nom_courant"] = _nom_courant_pour(
            item,
            noms,
            ("preparateur_fiche_id", "preparateur_annuaire_id"),
            "preparateur_nom_courant",
        )
        copie["referent_nom_courant"] = _nom_courant_pour(
            item,
            noms,
            ("referent_fiche_id", "referent_annuaire_id"),
            "referent_nom_courant",
        )
        resultat.append(copie)
    return resultat


def enrichir_tournee(data, noms=None):
    """Copie la tournée en ajoutant ``nom_courant`` à chaque élève lié."""
    if not isinstance(data, dict):
        return data
    noms = noms_courants() if noms is None else noms
    copie = dict(data)
    stops = data.get("stops")
    if not isinstance(stops, list):
        return copie
    stops_copies = []
    for stop in stops:
        if not isinstance(stop, dict):
            stops_copies.append(stop)
            continue
        stop_copie = dict(stop)
        eleves = stop.get("students")
        if isinstance(eleves, list):
            eleves_copies = []
            for eleve in eleves:
                if not isinstance(eleve, dict):
                    eleves_copies.append(eleve)
                    continue
                eleve_copie = dict(eleve)
                eleve_copie["nom_courant"] = _nom_courant_pour(
                    eleve,
                    noms,
                    ("fiche_id", "annuaire_id"),
                    "nom_courant",
                )
                eleves_copies.append(eleve_copie)
            stop_copie["students"] = eleves_copies
        stops_copies.append(stop_copie)
    copie["stops"] = stops_copies
    return copie
