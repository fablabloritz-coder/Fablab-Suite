"""Lecture des noms courants de l'Annuaire FabHome pour les demandes historiques.

Les demandes gardent leur nom figé (`prof_tokens.nom`) ; ce module permet
seulement d'afficher aussi le nom courant d'une fiche retrouvée par courriel.
Aucune écriture n'est faite dans l'Annuaire ni dans les tables historiques.
"""

from __future__ import annotations

import json
import os
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

_TAILLE_MAX_REPONSE = 8 * 1024 * 1024
_TIMEOUT_SECONDES = 1.5
_HOTES_INTERNES = {"host.docker.internal", "localhost", "127.0.0.1", "::1"}


def _base_fabhome(env):
    explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    if explicite:
        return explicite
    redirect = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect:
        try:
            morceaux = urlsplit(redirect)
            if morceaux.scheme in ("http", "https") and morceaux.netloc:
                return f"{morceaux.scheme}://{morceaux.netloc}"
        except ValueError:
            pass
    port = str(env.get("FABHOME_PORT") or "").strip()
    if port:
        ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
        if ip_locale and ip_locale.lower() not in _HOTES_INTERNES:
            return f"http://{ip_locale}:{port}"
        hote = "host.docker.internal" if os.path.exists("/.dockerenv") else "127.0.0.1"
        return f"http://{hote}:{port}"
    try:
        from fabsuite_core import adresses as fs_adresses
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


def noms_courants_par_email(emails, env=None, transport=None,
                            timeout=_TIMEOUT_SECONDES):
    """Retourne ``{email minuscule: nom courant}`` depuis l'Annuaire FabHome."""
    env = os.environ if env is None else env
    voulus = {
        str(email or "").strip().casefold()
        for email in emails or ()
        if str(email or "").strip()
    }
    if not voulus:
        return {}
    base = _base_fabhome(env)
    jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
    if not base or not jeton:
        return {}
    url = base + "/api/annuaire/humains"
    headers = {"Accept": "application/json", "X-FabSuite-Token": jeton}
    fonction = transport or _transport_defaut
    try:
        status, payload, _erreur = fonction(url, headers, timeout)
    except Exception:
        return {}
    if status != 200 or not isinstance(payload, dict):
        return {}
    noms = {}
    for humain in payload.get("humains") or ():
        if not isinstance(humain, dict):
            continue
        email = str(
            humain.get("courriel") or humain.get("email") or ""
        ).strip().casefold()
        if not email or email not in voulus or email in noms:
            continue
        nom = " ".join(
            partie for partie in (
                str(humain.get("prenom") or "").strip(),
                str(humain.get("nom") or "").strip(),
            ) if partie
        ).strip()
        if not nom:
            nom = str(humain.get("libelle") or "").strip()
        if nom:
            noms[email] = nom
    return noms
