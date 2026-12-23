"""Utilisateur actif FabTrack : la personne réellement connectée.

L'ancien sélecteur « Utilisateur actif » laissait choisir n'importe quel
préparateur, même connecté avec un compte Keycloak ou le compte admin local.
Ici, l'utilisateur actif vient de la session :

- compte Keycloak (SSO) : la fiche active de l'Annuaire reliée à son
  identifiant stable (``keycloak_sub``) est retrouvée dans l'Annuaire, puis le
  préparateur FabTrack relié à cette fiche par la correspondance (le même lien
  que les pastilles ✅🟡❌) est imposé ;
- compte admin local partagé : il n'a pas de fiche dans l'Annuaire (décision
  de produit), donc aucun préparateur n'est imposé ;
- compte SSO sans fiche, ou fiche sans préparateur FabTrack : aucun lien
  n'est inventé ;
- visiteur non connecté : ancien comportement, choix manuel libre.

Dans les cas sans lien, l'interface garde le choix manuel en secours, marqué
comme provisoire, et affiche un bandeau vers la page Correspondance. Ce module
ne crée ni ne modifie aucune fiche, aucun lien et aucune donnée existante.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from urllib.request import Request, urlopen

from fabsuite_core.identity import (
    SOURCE_ANONYMOUS,
    SOURCE_LOCAL,
    SOURCE_SSO,
    current_identity,
)

import correspondance_annuaire as corr
import models

logger = logging.getLogger(__name__)

BANNIERE_NON_RATTACHE = "🏷️ compte non rattaché à une fiche"
URL_CORRESPONDANCE = "/correspondance-annuaire"

_TAILLE_MAX_REPONSE = 8 * 1024 * 1024
_CACHE_HUMAINS_SECONDES = 30
_CACHE_ECHEC_SECONDES = 10
_CACHE_LOCK = threading.Lock()
_HUMAINS_CACHE = {}
_HUMAINS_ECHEC_CACHE = {}


def reinitialiser_cache():
    """Vide le cache de lecture de l'Annuaire (tests et rafraîchissement)."""
    with _CACHE_LOCK:
        _HUMAINS_CACHE.clear()
        _HUMAINS_ECHEC_CACHE.clear()


def _lire_humains_url(base_url, jeton, timeout):
    url = base_url.rstrip("/") + "/api/annuaire/humains"
    requete = Request(
        url,
        headers={"Accept": "application/json", "X-FabSuite-Token": jeton},
    )
    with urlopen(requete, timeout=timeout) as reponse:
        brut = reponse.read(_TAILLE_MAX_REPONSE + 1)
    if len(brut) > _TAILLE_MAX_REPONSE:
        return None
    try:
        data = json.loads(brut.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None
    humains = data.get("humains") if isinstance(data, dict) else data
    if not isinstance(humains, list):
        return None
    return [h for h in humains if isinstance(h, dict)]


def lire_humains_fabhome(base_url=None, jeton=None, timeout=2, env=None,
                         forcer=False):
    """Lit les fiches de l'Annuaire FabHome (lecture seule, jeton partagé).

    Renvoie la liste des fiches ou ``None`` si FabHome n'est pas configuré,
    injoignable ou répond mal. Les échecs sont mis en cache quelques secondes
    pour ne pas ralentir les pages.
    """
    env = os.environ if env is None else env
    jeton = str(
        jeton if jeton is not None else env.get("PRETGO_API_TOKEN") or ""
    ).strip()
    if not jeton:
        return None
    if base_url:
        base = str(base_url).strip().rstrip("/")
    else:
        base = corr.adresse_fabhome(env)
    if not base:
        return None
    cle_cache = (base, jeton)
    maintenant = time.monotonic()
    with _CACHE_LOCK:
        cache = _HUMAINS_CACHE.get(cle_cache)
        if not forcer and cache and maintenant - cache[0] < _CACHE_HUMAINS_SECONDES:
            return cache[1]
        echec = _HUMAINS_ECHEC_CACHE.get(cle_cache)
        if not forcer and echec and maintenant - echec < _CACHE_ECHEC_SECONDES:
            return None
    try:
        humains = _lire_humains_url(base, jeton, timeout)
    except Exception:
        humains = None
    with _CACHE_LOCK:
        if humains is None:
            _HUMAINS_ECHEC_CACHE[cle_cache] = maintenant
            return None
        _HUMAINS_CACHE[cle_cache] = (maintenant, humains)
        _HUMAINS_ECHEC_CACHE.pop(cle_cache, None)
        return humains


def _fiche_active_pour_sub(humains, sub):
    """Fiche active dont le ``keycloak_sub`` correspond exactement au compte."""
    sub = str(sub or "").strip()
    if not sub or not humains:
        return None
    trouvees = [
        h for h in humains
        if str(h.get("keycloak_sub") or "").strip() == sub
        and str(h.get("statut") or "actif").strip().casefold() == "actif"
    ]
    if len(trouvees) != 1:
        return None
    return trouvees[0]


def _fiche_publique(fiche):
    nom = str(fiche.get("nom") or "").strip()
    prenom = str(fiche.get("prenom") or "").strip()
    libelle = " ".join(part for part in (prenom, nom) if part).strip()
    return {
        "id": str(fiche.get("id") or "").strip(),
        "nom": nom,
        "prenom": prenom,
        "libelle": libelle,
        "type_code": str(fiche.get("type_code") or "").strip(),
        "type_libelle": str(fiche.get("type_libelle") or "").strip(),
    }


def _referentiels_fabtrack():
    db = models.get_db()
    try:
        return corr.lire_referentiels_fabtrack(db)
    finally:
        db.close()


def _contexte(identite, etat, fiche=None, preparateur=None, detail="",
              raison="", env=None):
    impose = bool(etat == "relie" and preparateur)
    fiche_info = _fiche_publique(fiche) if fiche else None
    base_fabhome = corr.adresse_fabhome(env) if fiche_info else ""
    url_fiche = (
        base_fabhome.rstrip("/") + "/annuaire/personne/" + fiche_info["id"]
        if base_fabhome and fiche_info and fiche_info.get("id") else ""
    )
    return {
        "etat": etat,
        "source": getattr(identite, "source", SOURCE_ANONYMOUS),
        "compte": {
            "identifiant": getattr(identite, "identifiant", "") or "",
            "nom": getattr(identite, "nom", "") or "",
            "email": getattr(identite, "email", "") or "",
            "source": getattr(identite, "source", SOURCE_ANONYMOUS),
        },
        "fiche": fiche_info,
        "preparateur": (
            {"id": preparateur.get("id"), "nom": str(preparateur.get("nom") or "")}
            if preparateur else None
        ),
        "impose": impose,
        "banniere": BANNIERE_NON_RATTACHE if etat == "non_rattache" else "",
        "detail": detail if etat == "non_rattache" else "",
        "raison": raison,
        "url_correspondance": URL_CORRESPONDANCE,
        "url_fiche": url_fiche,
    }


def contexte_utilisateur_actif(identite=None, data_dir=None, env=None,
                               forcer=False, humains=None):
    """Contexte complet pour l'interface et les API.

    Fixe le préparateur imposé quand le compte connecté est relié à une fiche
    de l'Annuaire elle-même reliée à un préparateur FabTrack actif. Sinon
    renvoie l'état ``non_rattache`` (bandeau + secours manuel) ou ``anonyme``
    (ancien comportement). Aucun nom n'est utilisé comme preuve de lien.
    """
    identite = identite or current_identity()
    data_dir = data_dir if data_dir is not None else models.DATA_DIR
    if not getattr(identite, "est_authentifie", False):
        # Poste de comptoir : la personne choisie dans « Je suis… » tient lieu
        # de préparateur imposé, jusqu'au clic suivant.
        try:
            from poste_personne import personne_active
            personne = personne_active()
        except Exception:
            personne = None
        if personne and personne.get("fiche_id"):
            contexte = _contexte(
                identite, "relie",
                fiche={
                    "id": personne["fiche_id"],
                    "nom": personne.get("nom", ""),
                    "prenom": "",
                    "libelle": personne.get("nom", ""),
                    "type_code": "preparateur",
                    "type_libelle": "Préparateur",
                },
                preparateur=(
                    {"id": personne.get("preparateur_id"), "nom": personne.get("nom", "")}
                    if personne.get("preparateur_id") else None
                ),
                env=env,
            )
            contexte["impose"] = True
            contexte["source"] = "poste"
            contexte["compte"] = {
                "identifiant": "poste:" + personne["fiche_id"],
                "nom": personne.get("nom", ""),
                "email": "",
                "source": "poste",
            }
            return contexte
        return _contexte(identite, "anonyme", env=env)

    if identite.source == SOURCE_LOCAL:
        return _contexte(
            identite, "non_rattache",
            detail=(
                "Compte administrateur local partagé : il n'a pas de fiche "
                "dans l'Annuaire."
            ),
            raison="admin_partage",
            env=env,
        )

    sub = getattr(identite, "identifiant", "") or ""
    if humains is None:
        humains = lire_humains_fabhome(env=env, forcer=forcer)
    if humains is None:
        return _contexte(
            identite, "non_rattache",
            detail=(
                "La fiche de ce compte n'a pas pu être cherchée dans "
                "l'Annuaire."
            ),
            raison="annuaire_indisponible",
            env=env,
        )

    fiche = _fiche_active_pour_sub(humains, sub)
    if fiche is None:
        return _contexte(
            identite, "non_rattache",
            detail=(
                "Aucune fiche active de l'Annuaire n'est reliée à ce compte "
                "Keycloak."
            ),
            raison="sans_fiche",
            env=env,
        )

    fiche_id = str(fiche.get("id") or "").strip()
    try:
        referentiels = _referentiels_fabtrack()
    except Exception:
        logger.exception("Lecture des préparateurs FabTrack impossible")
        referentiels = {"preparateurs": [], "referents": []}
    classements = corr.recuperer_classements_fabhome(env=env, forcer=forcer)
    try:
        fiches_secours, _ = corr.normaliser_fiches(humains)
    except Exception:
        fiches_secours = None
    try:
        preparateurs = corr.preparateurs_pour_fiche(
            fiche_id, referentiels, data_dir,
            classements=classements, fiches_secours=fiches_secours,
        )
    except Exception:
        logger.exception("Rattachement du compte à un préparateur impossible")
        preparateurs = []

    if len(preparateurs) == 1:
        return _contexte(
            identite, "relie", fiche=fiche,
            preparateur=preparateurs[0], env=env,
        )
    if not preparateurs:
        detail = (
            f"Fiche {fiche_id} reliée au compte, mais aucun préparateur "
            "FabTrack ne correspond. Reliez-le dans Correspondance."
        )
        raison = "sans_preparateur"
    else:
        detail = (
            f"Plusieurs préparateurs FabTrack sont reliés à la fiche "
            f"{fiche_id}. Gardez un seul lien dans Correspondance."
        )
        raison = "plusieurs_preparateurs"
    return _contexte(
        identite, "non_rattache", fiche=fiche, detail=detail,
        raison=raison, env=env,
    )
