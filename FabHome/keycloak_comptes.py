"""FabHome — lecture seule de la liste des comptes Keycloak (API Admin).

Le module lit ``keycloak/config.json`` (monté en lecture seule dans FabHome)
pour obtenir l'adresse du Keycloak, le realm et le compte de service déjà
utilisé par le helper Keycloak. Il ne fait que :
- demander un jeton au realm ``master`` (client ``admin-cli``) ;
- lire ``GET /admin/realms/<realm>/users`` par pages.

Aucune création, modification ou suppression de compte n'est faite ici, et
aucun mot de passe, jeton ou contenu brut de réponse n'est renvoyé, affiché ou
journalisé. Les appelants ne reçoivent que ``sub``, ``username``, nom, courriel
et état activé.

Modes :

- normal (défaut) : API Admin réelle, avec cache court pour ne pas bloquer les
  écrans quand Keycloak ne répond pas ;
- ``FABSUITE_KEYCLOAK_COMPTES_MODE=simule`` : liste fixe ou lue dans
  ``FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON`` / ``..._FICHIER``, sans réseau
  (tests et développement) ;
- toute panne ou configuration absente renvoie un état ``indisponible``
  lisible : l'Annuaire reste en lecture seule sans erreur 500.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

#: Nombre maximal de comptes demandés par page à l'API Admin.
MAX_PAR_PAGE = 500
#: Plafond de pages pour éviter une boucle sans fin sur un serveur anormal.
MAX_PAGES = 50

MESSAGE_INJOIGNABLE = (
    "Keycloak ne répond pas : la liste des comptes n'est pas disponible."
)
MESSAGE_NON_CONFIGURE = (
    "Keycloak n'est pas configuré pour FabHome : la liste des comptes "
    "n'est pas disponible."
)

_MODES_SIMULES = {
    "",
    "simule",
    "simulé",
    "simulation",
    "simulated",
    "simulate",
    "1",
    "true",
    "oui",
}
_MODES_SIMULES.discard("")

_COMPTES_SIMULES_DEFAUT = (
    {
        "sub": "simule-admin",
        "username": "admin",
        "nom": "Compte admin FabLab Suite",
        "email": "admin@fabsuite.local",
        "enabled": True,
    },
    {
        "sub": "simule-alice",
        "username": "alice",
        "nom": "Alice Fablab",
        "email": "alice@example.org",
        "enabled": True,
    },
    {
        "sub": "simule-bob",
        "username": "bob",
        "nom": "Bob Fablab",
        "email": "bob@example.org",
        "enabled": True,
    },
)

_CACHE = {"cle": None, "expire": 0.0, "resultat": None}
_VERROU = threading.RLock()


def reinitialiser_cache():
    """Vide le cache de lecture (utile dans les tests et après un changement)."""
    with _VERROU:
        _CACHE.update({"cle": None, "expire": 0.0, "resultat": None})


def _chemin_config():
    chemin = os.environ.get("FABSUITE_KEYCLOAK_CONFIG", "").strip()
    if chemin:
        return chemin
    dossier = os.environ.get("FABSUITE_KEYCLOAK_DIR", "").strip() or "/keycloak"
    return os.path.join(dossier, "config.json")


def identifiant_admin_partage():
    """Nom du compte Keycloak partagé de la Suite, hors Annuaire.

    Lu dans ``FABSUITE_ADMIN_PARTAGE_USERNAME`` (variable de configuration de
    la Suite), sinon dans ``shared_admin.username`` de ``keycloak/config.json``
    déjà écrit par le helper Keycloak. Aucune valeur par défaut n'est écrite
    dans le code : sans configuration, renvoie une chaîne vide.
    """
    valeur = os.environ.get("FABSUITE_ADMIN_PARTAGE_USERNAME", "").strip()
    if valeur:
        return valeur
    try:
        with open(_chemin_config(), encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError):
        return ""
    if not isinstance(config, dict):
        return ""
    shared = config.get("shared_admin") or {}
    if not isinstance(shared, dict):
        return ""
    return str(shared.get("username") or "").strip()


def est_admin_partage(identifiant):
    """Vrai si ``identifiant`` est le compte Keycloak partagé de la Suite."""
    attendu = identifiant_admin_partage()
    fourni = str(identifiant or "").strip()
    return bool(attendu and fourni and fourni.casefold() == attendu.casefold())


def est_admin_partage_session(donnees_session):
    """Vrai si la session SSO appartient au compte admin partagé de la Suite.

    Même contrôle que partout ailleurs : le nom vient de la configuration
    (``FABSUITE_ADMIN_PARTAGE_USERNAME``, sinon ``shared_admin.username``).
    Calculé à chaque rendu pour reconnaître aussi une session ouverte avant
    l'ajout du contrôle, sans marqueur de session séparé.
    """
    if not hasattr(donnees_session, "get"):
        return False
    # Seul le nom de compte Keycloak (preferred_username) compte : le nom
    # d'affichage (admin_username) ne doit jamais masquer un bandeau.
    return est_admin_partage(donnees_session.get("oidc_username"))


def _mtime(chemin):
    try:
        return os.path.getmtime(chemin)
    except OSError:
        return 0.0


def _duree_cache():
    try:
        valeur = float(
            os.environ.get("FABSUITE_KEYCLOAK_COMPTES_CACHE_SECONDS", "15")
        )
    except (TypeError, ValueError):
        valeur = 15.0
    return max(0.0, min(valeur, 300.0))


def _timeout():
    try:
        valeur = float(os.environ.get("FABSUITE_KEYCLOAK_TIMEOUT", "3"))
    except (TypeError, ValueError):
        valeur = 3.0
    return max(0.5, min(valeur, 15.0))


def _cle_cache():
    fichier_simule = os.environ.get(
        "FABSUITE_KEYCLOAK_COMPTES_SIMULES_FICHIER", ""
    ).strip()
    return (
        os.environ.get("FABSUITE_KEYCLOAK_COMPTES_MODE", "").strip().lower(),
        os.environ.get("FABSUITE_KEYCLOAK_CONFIG", "").strip(),
        os.environ.get("FABSUITE_KEYCLOAK_DIR", "").strip(),
        os.environ.get("FABSUITE_ADMIN_PARTAGE_USERNAME", "").strip(),
        _mtime(_chemin_config()),
        os.environ.get("FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON", ""),
        fichier_simule,
        _mtime(fichier_simule) if fichier_simule else 0.0,
        os.environ.get("FABSUITE_OIDC_ISSUER", "").strip(),
    )


def _copie(resultat):
    """Copie défensive pour qu'un appelant ne modifie pas le cache."""
    return copy.deepcopy(resultat)


def _indisponible(message):
    return {
        "etat": "indisponible",
        "comptes": [],
        "message": message,
        "modifiable": False,
        "source": "",
    }


def _nom_compte(brut):
    nom = str(brut.get("nom") or brut.get("name") or "").strip()
    if nom:
        return nom
    morceaux = []
    for cle in ("firstName", "first_name", "prenom"):
        valeur = str(brut.get(cle) or "").strip()
        if valeur:
            morceaux.append(valeur)
            break
    for cle in ("lastName", "last_name", "nom_famille"):
        valeur = str(brut.get(cle) or "").strip()
        if valeur:
            morceaux.append(valeur)
            break
    return " ".join(morceaux).strip()


def _compte_normalise(brut):
    """Ne conserve que les champs utiles à l'affichage et au rattachement."""
    if isinstance(brut, str):
        brut = {"username": brut}
    if not isinstance(brut, dict):
        return None
    sub = str(brut.get("sub") or brut.get("id") or "").strip()
    username = str(
        brut.get("username") or brut.get("preferred_username") or ""
    ).strip()
    if not username:
        username = sub
    if not sub:
        base = re.sub(r"[^a-z0-9._-]+", "-", username.casefold()).strip("-")
        sub = f"simule-{base}" if base else ""
    if not sub or not username:
        return None
    enabled = brut.get("enabled", True)
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() not in (
            "0", "false", "non", "no", "off",
        )
    return {
        "sub": sub[:255],
        "username": username[:255],
        "nom": _nom_compte(brut)[:255],
        "email": str(brut.get("email") or "").strip()[:254],
        "enabled": bool(enabled),
    }


def _normaliser_liste(brut):
    if isinstance(brut, dict):
        brut = brut.get("comptes") or brut.get("users") or []
    if not isinstance(brut, list):
        return []
    par_sub = {}
    for item in brut:
        compte = _compte_normalise(item)
        if compte:
            par_sub[compte["sub"]] = compte
    return sorted(
        par_sub.values(),
        key=lambda c: (c["username"].casefold(), c["sub"]),
    )


def _lire_simule():
    texte = os.environ.get(
        "FABSUITE_KEYCLOAK_COMPTES_SIMULES_JSON", ""
    ).strip()
    fichier = os.environ.get(
        "FABSUITE_KEYCLOAK_COMPTES_SIMULES_FICHIER", ""
    ).strip()
    if not texte and fichier:
        try:
            with open(fichier, encoding="utf-8") as handle:
                texte = handle.read()
        except OSError:
            logger.warning("Comptes Keycloak simulés : fichier illisible")
            return _indisponible(
                "Le fichier des comptes Keycloak simulés est illisible : "
                "la liste des comptes n'est pas disponible."
            )
    if not texte:
        return {
            "etat": "ok",
            "comptes": _normaliser_liste(_COMPTES_SIMULES_DEFAUT),
            "message": "",
            "modifiable": True,
            "source": "simule",
        }
    try:
        donnees = json.loads(texte)
    except ValueError:
        logger.warning("Comptes Keycloak simulés : JSON invalide")
        return _indisponible(
            "Les comptes Keycloak simulés sont mal configurés : "
            "la liste des comptes n'est pas disponible."
        )
    return {
        "etat": "ok",
        "comptes": _normaliser_liste(donnees),
        "message": "",
        "modifiable": True,
        "source": "simule",
    }


def _base_keycloak(config):
    base = str(config.get("issuer") or "").strip().rstrip("/")
    if not base:
        issuer = os.environ.get("FABSUITE_OIDC_ISSUER", "").strip().rstrip("/")
        if "/realms/" in issuer:
            base = issuer.split("/realms/", 1)[0].rstrip("/")
    if not base:
        externe = config.get("external") or {}
        if isinstance(externe, dict):
            base = str(externe.get("url") or "").strip().rstrip("/")
    if "/realms/" in base:
        base = base.split("/realms/", 1)[0].rstrip("/")
    if not base.startswith(("http://", "https://")):
        return ""
    return base


def url_console(config=None):
    """URL de la console Keycloak déduite de l'émetteur OIDC connu.

    L'issuer actif de l'application (``FABSUITE_OIDC_ISSUER``) est suivi en
    priorité, puis l'issuer ou l'URL externe de ``config.json``. La base
    ``schéma://hôte[:port]`` est rendue sans chemin ``/realms/...``. Chaîne
    vide si aucune configuration valide : aucun secret n'est lu ni exposé.
    """
    issuer = os.environ.get("FABSUITE_OIDC_ISSUER", "").strip().rstrip("/")
    base = issuer.split("/realms/", 1)[0].rstrip("/") if "/realms/" in issuer else ""
    if not base:
        donnees = config
        if donnees is None:
            try:
                with open(_chemin_config(), encoding="utf-8") as handle:
                    donnees = json.load(handle)
            except (OSError, ValueError):
                donnees = None
        if isinstance(donnees, dict):
            base = _base_keycloak(donnees)
    if not base or any(c.isspace() for c in base):
        return ""
    try:
        parties = urllib.parse.urlsplit(base)
    except ValueError:
        return ""
    if parties.scheme not in ("http", "https") or not parties.netloc:
        return ""
    return f"{parties.scheme}://{parties.netloc}"


def _realm_keycloak(config):
    realm = str(config.get("realm") or "").strip().strip("/")
    if realm:
        return realm
    issuer = os.environ.get("FABSUITE_OIDC_ISSUER", "").strip().rstrip("/")
    if "/realms/" in issuer:
        return issuer.split("/realms/", 1)[1].strip("/")
    return ""


def _requete_json(method, url, *, data=None, headers=None, timeout=3.0):
    """Appel HTTP minimal. Ne renvoie aucun corps d'erreur (donc aucun secret)."""
    corps = data.encode("utf-8") if isinstance(data, str) else data
    requete = urllib.request.Request(
        url,
        data=corps,
        method=method,
        headers=dict(headers or {}),
    )
    try:
        with urllib.request.urlopen(requete, timeout=timeout) as reponse:
            brut = reponse.read().decode("utf-8", "replace")
            try:
                contenu = json.loads(brut) if brut else {}
            except ValueError:
                contenu = {}
            return int(getattr(reponse, "status", 200)), contenu
    except urllib.error.HTTPError as exc:
        # Le corps d'une erreur d'authentification n'est jamais propagé.
        try:
            exc.read()
        except Exception:
            pass
        return int(exc.code), {}


def _lire_reel():
    chemin = _chemin_config()
    if not os.path.isfile(chemin):
        return _indisponible(MESSAGE_NON_CONFIGURE)
    try:
        with open(chemin, encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError):
        logger.warning("Comptes Keycloak : configuration illisible")
        return _indisponible(MESSAGE_NON_CONFIGURE)
    if not isinstance(config, dict):
        return _indisponible(MESSAGE_NON_CONFIGURE)

    console = config.get("console_admin") or {}
    if not isinstance(console, dict):
        console = {}
    utilisateur = str(console.get("username") or "").strip()
    mot_de_passe = str(console.get("password") or "")
    base = _base_keycloak(config)
    realm = _realm_keycloak(config)
    if (config.get("external") or {}) and not (utilisateur and mot_de_passe):
        return _indisponible(
            "Keycloak externe : la lecture des comptes n'est pas configurée "
            "pour FabHome."
        )
    if not (utilisateur and mot_de_passe and base and realm):
        return _indisponible(MESSAGE_NON_CONFIGURE)

    timeout = _timeout()
    try:
        code, reponse = _requete_json(
            "POST",
            f"{base}/realms/master/protocol/openid-connect/token",
            data=urllib.parse.urlencode(
                {
                    "grant_type": "password",
                    "client_id": "admin-cli",
                    "username": utilisateur,
                    "password": mot_de_passe,
                }
            ),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=timeout,
        )
        if (
            code != 200
            or not isinstance(reponse, dict)
            or not reponse.get("access_token")
        ):
            logger.info(
                "Comptes Keycloak indisponibles : jeton admin refusé (HTTP %s)",
                code,
            )
            return _indisponible(
                "Lecture des comptes Keycloak impossible : "
                f"connexion à l'API Admin refusée (HTTP {code})."
            )
        jeton = str(reponse["access_token"])

        comptes = []
        premier = 0
        for _page in range(MAX_PAGES):
            url = (
                f"{base}/admin/realms/"
                f"{urllib.parse.quote(realm, safe='')}/users"
                f"?first={premier}&max={MAX_PAR_PAGE}"
                "&briefRepresentation=true"
            )
            code, page = _requete_json(
                "GET",
                url,
                headers={"Authorization": f"Bearer {jeton}"},
                timeout=timeout,
            )
            if code != 200 or not isinstance(page, list):
                logger.info(
                    "Comptes Keycloak indisponibles : lecture refusée (HTTP %s)",
                    code,
                )
                return _indisponible(
                    "Lecture des comptes Keycloak impossible "
                    f"(HTTP {code})."
                )
            for brut in page:
                compte = _compte_normalise(brut)
                if compte:
                    comptes.append(compte)
            if len(page) < MAX_PAR_PAGE:
                break
            premier += len(page)
        else:
            logger.warning(
                "Comptes Keycloak : pagination arrêtée au plafond de %s pages",
                MAX_PAGES,
            )

        par_sub = {}
        for compte in comptes:
            par_sub[compte["sub"]] = compte
        return {
            "etat": "ok",
            "comptes": sorted(
                par_sub.values(),
                key=lambda c: (c["username"].casefold(), c["sub"]),
            ),
            "message": "",
            "modifiable": True,
            "source": "keycloak",
        }
    except Exception as exc:
        # Jamais de détail réseau, de jeton ou de mot de passe dans le journal.
        logger.info(
            "Comptes Keycloak indisponibles : %s", type(exc).__name__
        )
        return _indisponible(MESSAGE_INJOIGNABLE)


def _lire(cle):
    mode = cle[0]
    if mode in _MODES_SIMULES:
        return _lire_simule()
    return _lire_reel()


def lire_comptes(force=False):
    """Liste des comptes Keycloak, en lecture seule.

    Renvoie un dictionnaire stable : ``etat`` (``ok`` ou ``indisponible``),
    ``comptes`` (liste de ``sub``, ``username``, ``nom``, ``email``,
    ``enabled``), ``message`` et ``modifiable``. Ne lève jamais pour une panne
    réseau ou de configuration : l'écran Annuaire reste lisible.
    """
    with _VERROU:
        cle = _cle_cache()
        maintenant = time.monotonic()
        if (
            not force
            and _CACHE["cle"] == cle
            and _CACHE["resultat"] is not None
            and maintenant < _CACHE["expire"]
        ):
            return _copie(_CACHE["resultat"])
        resultat = _lire(cle)
        duree = _duree_cache()
        _CACHE["cle"] = cle
        _CACHE["resultat"] = resultat
        _CACHE["expire"] = maintenant + duree if duree > 0 else 0.0
        return _copie(resultat)
