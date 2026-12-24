"""Correspondance PretGo -> Annuaire FabHome.

Propose, pour chaque personne PretGo, une fiche active ou archivée de
l'Annuaire FabHome.
Rien n'est jamais confirmé automatiquement : l'utilisateur confirme une
proposition, tranche une homonymie ou laisse une personne sans fiche. Les liens
confirmés et les décisions sont conservés dans un fichier JSON du dossier de
données PretGo.

Le module ne modifie jamais la base de l'Annuaire ni les tables métier de
PretGo. Le snapshot Annuaire local contient les fiches actives et archivées
chargées depuis
l'export JSON/CSV de FabHome ; il n'est jamais versionné.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

TABLE_SCHEMA_VERSION = 1
TABLE_TYPE = "correspondance_annuaire_pretgo"
SNAPSHOT_TYPE = "annuaire_snapshot_pretgo"
TABLE_FILENAME = "correspondance_annuaire.json"
SNAPSHOT_FILENAME = "annuaire_snapshot.json"

_ID_ANNUAIRE_RE = re.compile(r"^h-\d{4,}$")
_TYPES_LIBELLES = {
    "eleve": "Élève",
    "enseignant": "Enseignant",
    "personnel": "Personnel",
    "externe": "Externe",
    "responsable": "Responsable",
    "preparateur": "Préparateur",
}
_ALIAS_TYPES = {"parent": "responsable", "fabmanager": "preparateur"}

# Catégories PretGo par défaut -> types Annuaire considérés cohérents.
# Une catégorie personnalisée n'est pas bloquée : la divergence est signalée
# mais l'utilisateur reste juge.
_TYPES_PAR_CATEGORIE = {
    "eleve": {"eleve"},
    "enseignant": {"enseignant"},
    "agent": {"personnel", "preparateur"},
    "non enseignant": {"personnel", "preparateur"},
}

STATUTS_LIBELLES = {
    "relie": "Reliée",
    "a_confirmer": "À confirmer",
    "ambigu": "Ambiguë",
    "sans_fiche": "Sans fiche",
    "ignore": "Ignoré",
    "technique": "Classé à part",
}
MOTIFS_LIBELLES = {
    "lien_confirme": "Lien confirmé dans PretGo",
    "pronote_id": "Identifiant Pronote identique",
    "nom_unique": "Nom et prénom uniques dans l'Annuaire",
    "nom_et_date": "Nom, prénom et date de naissance identiques",
    "homonymie": "Plusieurs fiches portent ce nom : à trancher",
    "date_divergente": "Date de naissance différente : à vérifier",
    "identifiant_divergent": "Identifiant Pronote différent : à vérifier",
    "identifiant_multiple": "Plusieurs fiches partagent cet identifiant Pronote",
    "fiche_disparue": "La fiche liée n'est plus dans l'Annuaire chargé",
    "absent_annuaire": "Absente de l'Annuaire chargé",
    "nom_incomplet": "Nom ou prénom incomplet",
    "laisse_tel_quel": "Laissée telle quelle (aucune fiche)",
    "regle_ignorer": "Ignoré par une règle de tri",
    "regle_classer_a_part": "Classé à part par une règle de tri (test / service)",
    "regle_proposer_a_confirmer": "Proposé à confirmer par une règle de tri",
    "regle_interdire_lien_auto": "Lien automatique interdit par une règle de tri",
    "regle_a_rattacher": "À rattacher (règle de tri)",
}
_ORDRE_STATUTS = {
    "ambigu": 0, "a_confirmer": 1, "sans_fiche": 2, "relie": 3,
    "ignore": 4, "technique": 5,
}
ACTIONS_SANS_LIEN_AUTO = (
    "ignorer", "classer_a_part", "copie_secondaire",
    "interdire_lien_auto", "a_rattacher",
)
# Seuls les rapprochements par nom + prénom (sans homonymie) sont « sûrs ».
MOTIFS_SURS = ("nom_unique", "nom_et_date")

_ECRITURE_LOCK = threading.Lock()
logger = logging.getLogger(__name__)


class CorrespondanceErreur(ValueError):
    """Erreur lisible, sans donnée nominative."""


# ── Normalisation et empreintes ───────────────────────────────

def normaliser_identite(valeur):
    """Forme comparable : sans accents, casse ni ponctuation."""
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = texte.casefold().replace("’", "'").replace("_", " ").replace("-", " ")
    return " ".join(re.findall(r"[a-z0-9]+", texte))


def tokens_identite(valeur):
    """Jetons alphabétiques d'un nom ou prénom, sans caractères spéciaux.

    Les accents, la casse, les chiffres et tout caractère non alphabétique
    (``*``, ``_``, ``@``, ``#``, ponctuation) sont ignorés pour le
    rapprochement des noms et prénoms.
    """
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.findall(r"[a-z]+", texte.casefold())


def _cle_compacte(valeur):
    return "".join(tokens_identite(valeur))


def _date_iso(valeur):
    """Date ISO AAAA-MM-JJ depuis une date, un datetime ou une chaîne."""
    if valeur in (None, ""):
        return ""
    if isinstance(valeur, datetime):
        return valeur.date().isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    texte = str(valeur).strip()
    if not texte:
        return ""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(texte[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return texte[:10]


def est_identifiant_annuaire(valeur):
    return bool(_ID_ANNUAIRE_RE.match(str(valeur or "").strip()))


def nom_complet(nom, prenom):
    return " ".join(part for part in (str(prenom or "").strip(), str(nom or "").strip()) if part)


def empreinte_annuaire(fiches):
    """Empreinte stable des fiches actives et archivées (sans les exposer)."""
    canonique = []
    for fiche in sorted(
        (fiches or ()),
        key=lambda f: str(f.get("id") or ""),
    ):
        canonique.append([
            fiche.get("id") or "",
            str(fiche.get("statut") or "actif"),
            normaliser_identite(fiche.get("nom")),
            normaliser_identite(fiche.get("prenom")),
            fiche.get("type_code") or "",
            normaliser_identite(fiche.get("classe")),
            fiche.get("annee_naissance") or "",
            bool(fiche.get("date_renseignee")),
            str(fiche.get("pronote_id") or ""),
            str(fiche.get("tri_action") or ""),
            str(fiche.get("tri_regle_nom") or ""),
        ])
    charge = json.dumps(canonique, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


# ── Lecture d'un snapshot Annuaire (JSON ou CSV) ──────────────

def _resoudre_type(valeur):
    brut = str(valeur or "").strip()
    if not brut:
        return ""
    if brut.casefold() in _TYPES_LIBELLES:
        return brut.casefold()
    cle = normaliser_identite(brut)
    for code, libelle in _TYPES_LIBELLES.items():
        if normaliser_identite(libelle) == cle:
            return code
    if cle in _ALIAS_TYPES:
        return _ALIAS_TYPES[cle]
    return brut


def _normaliser_fiche(brute):
    if not isinstance(brute, dict):
        return None
    identifiant = str(
        brute.get("id") or brute.get("human_id") or brute.get("identifiant") or ""
    ).strip()
    if not _ID_ANNUAIRE_RE.match(identifiant):
        return None
    type_brut = str(brute.get("type_code") or brute.get("type") or "").strip()
    type_code = _resoudre_type(type_brut)
    type_libelle = str(
        brute.get("type_libelle")
        or _TYPES_LIBELLES.get(type_code.casefold(), type_code)
    ).strip()
    date_naissance = _date_iso(brute.get("date_naissance"))
    annee = ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", date_naissance):
        annee = date_naissance[:4]
    elif str(brute.get("annee_naissance") or "").strip().isdigit():
        annee = str(brute.get("annee_naissance")).strip()
    date_renseignee = bool(date_naissance) or bool(brute.get("date_renseignee"))
    statut = str(brute.get("statut") or "actif").strip().casefold() or "actif"
    return {
        "id": identifiant,
        "nom": str(brute.get("nom") or "").strip(),
        "prenom": str(brute.get("prenom") or "").strip(),
        "type_code": type_code,
        "type_libelle": type_libelle,
        "profil_code": str(
            brute.get("profil_code") or brute.get("profil") or ""
        ).strip(),
        "classe": str(brute.get("classe") or "").strip(),
        "date_naissance": date_naissance,
        "annee_naissance": annee,
        "date_renseignee": date_renseignee,
        "pronote_id": str(brute.get("pronote_id") or "").strip(),
        "statut": statut,
        "tri_action": str(brute.get("tri_action") or "").strip(),
        "tri_action_libelle": str(brute.get("tri_action_libelle") or "").strip(),
        "tri_regle_id": brute.get("tri_regle_id"),
        "tri_regle_nom": str(brute.get("tri_regle_nom") or "").strip(),
    }


def normaliser_fiches(brutes):
    """Normalise une liste brute et garde les fiches actives et archivées.

    Les fiches archivées restent des personnes de l'Annuaire pour le
    rapprochement ; seul leur statut est conservé pour l'affichage et pour la
    règle « la fiche active est prioritaire sur sa copie archivée ».
    """
    par_id = {}
    ignorees = 0
    for brute in brutes or ():
        fiche = _normaliser_fiche(brute)
        if not fiche:
            ignorees += 1
            continue
        if fiche["statut"] not in ("actif", "archive"):
            ignorees += 1
            continue
        par_id[fiche["id"]] = fiche
    return [par_id[k] for k in sorted(par_id)], ignorees


def lire_annuaire_texte(texte):
    """Lit un JSON (format API Annuaire) ou un CSV d'import Annuaire."""
    contenu = str(texte or "").lstrip("\ufeff").strip()
    if not contenu:
        raise CorrespondanceErreur("Le fichier Annuaire est vide.")
    brutes = None
    est_csv = False
    a_des_identifiants = False
    if contenu[:1] in ("{", "["):
        try:
            data = json.loads(contenu)
        except (TypeError, ValueError):
            raise CorrespondanceErreur("Le JSON de l'Annuaire est illisible.") from None
        if isinstance(data, dict):
            brutes = data.get("humains")
            if brutes is None:
                brutes = data.get("fiches", [])
        elif isinstance(data, list):
            brutes = data
        else:
            brutes = []
        if not isinstance(brutes, list):
            raise CorrespondanceErreur(
                "Le JSON de l'Annuaire ne contient pas de liste de fiches."
            )
    else:
        est_csv = True
        premiere = contenu.splitlines()[0]
        delimiteur = ";" if ";" in premiere else ","
        try:
            lecteur = csv.DictReader(io.StringIO(contenu), delimiter=delimiteur)
            brutes = list(lecteur)
        except csv.Error:
            raise CorrespondanceErreur("Le CSV de l'Annuaire est illisible.") from None
        if not brutes or not lecteur.fieldnames:
            raise CorrespondanceErreur("Le CSV de l'Annuaire ne contient aucune ligne.")
        if not any(
            (c or "").strip() in ("id", "nom", "type", "type_code")
            for c in lecteur.fieldnames
        ):
            raise CorrespondanceErreur(
                "Colonnes Annuaire attendues absentes (id, nom, prenom, type, classe)."
            )
        a_des_identifiants = any(
            str(
                row.get("id") or row.get("human_id") or row.get("identifiant") or ""
            ).strip()
            for row in brutes
            if isinstance(row, dict)
        )
    fiches, ignorees = normaliser_fiches(brutes)
    if not fiches:
        if est_csv and not a_des_identifiants:
            raise CorrespondanceErreur(
                "Ce fichier CSV est un fichier d'import FabHome : il ne contient pas "
                "les identifiants internes des fiches de l'Annuaire. Cliquez sur "
                "« Mettre à jour depuis l'Annuaire » : PretGo lit directement FabHome, "
                "sans fichier à télécharger."
            )
        raise CorrespondanceErreur(
            "Aucune fiche Annuaire avec un identifiant interne valide dans "
            "ce fichier. Cliquez sur « Mettre à jour depuis l'Annuaire » pour lire "
            "FabHome directement, sans fichier à télécharger."
        )
    return fiches, ignorees


def _ecrire_texte_atomique(chemin, texte):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, temporaire = tempfile.mkstemp(
        prefix=f".{chemin.name}.", suffix=".tmp", dir=str(chemin.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fichier:
            fichier.write(texte)
        try:
            os.chmod(temporaire, 0o600)
        except OSError:
            pass
        os.replace(temporaire, chemin)
    finally:
        if os.path.exists(temporaire):
            try:
                os.unlink(temporaire)
            except OSError:
                pass


def ecrire_snapshot(chemin, fiches, nom_fichier="", source=""):
    chemin = Path(chemin)
    charge = {
        "schema": 1,
        "type": SNAPSHOT_TYPE,
        "empreinte": empreinte_annuaire(fiches),
        "actifs": sum(1 for f in fiches if f.get("statut", "actif") == "actif"),
        "archivees": sum(1 for f in fiches if f.get("statut") == "archive"),
        "enregistre_le": datetime.now().isoformat(timespec="seconds"),
        "nom_fichier": Path(str(nom_fichier or "")).name[:120],
        "source": str(source or "").strip()[:40],
        "fiches": [
            {
                key: f.get(key)
                for key in (
                    "id", "nom", "prenom", "type_code", "type_libelle",
                    "profil_code", "classe",
                    "date_naissance", "annee_naissance", "date_renseignee",
                    "pronote_id", "statut",
                    "tri_action", "tri_action_libelle", "tri_regle_id",
                    "tri_regle_nom",
                )
            }
            for f in sorted(fiches, key=lambda x: str(x.get("id") or ""))
        ],
    }
    _ecrire_texte_atomique(
        chemin, json.dumps(charge, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


def lire_snapshot_complet(chemin):
    """Lit le snapshot local : fiches normalisées + métadonnées d'affichage."""
    chemin = Path(chemin)
    if not chemin.exists():
        return None
    try:
        data = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError):
        raise CorrespondanceErreur("Snapshot Annuaire local illisible.") from None
    brutes = data
    if isinstance(data, dict):
        brutes = data.get("fiches")
        if brutes is None:
            brutes = data.get("humains", [])
    fiches, _ = normaliser_fiches(brutes)
    if not fiches:
        raise CorrespondanceErreur("Snapshot Annuaire local sans fiche.")
    return {
        "fiches": fiches,
        "actifs": sum(1 for f in fiches if f.get("statut", "actif") == "actif"),
        "archivees": sum(1 for f in fiches if f.get("statut") == "archive"),
        "empreinte": empreinte_annuaire(fiches),
        "enregistre_le": str(data.get("enregistre_le") or "") if isinstance(data, dict) else "",
        "nom_fichier": str(data.get("nom_fichier") or "") if isinstance(data, dict) else "",
        "source": str(data.get("source") or "") if isinstance(data, dict) else "",
    }


def lire_snapshot_chemin(chemin):
    snapshot = lire_snapshot_complet(chemin)
    return snapshot["fiches"] if snapshot else None


def chemin_table(data_dir):
    return Path(data_dir) / TABLE_FILENAME


def chemin_snapshot(data_dir):
    return Path(data_dir) / SNAPSHOT_FILENAME


# ── Mise à jour directe depuis FabHome ────────────────────────

def adresses_fabhome(env=None, dans_docker=None):
    """Adresses FabHome candidates, déduites des variables de la Suite.

    ``FABHOME_URL`` a priorité. Sinon l'adresse vient du retour OIDC ou de
    ``FABSUITE_LOCAL_IP`` + ``FABHOME_PORT`` ; en Docker, l'hôte passé par
    ``FABHOME_PORT`` est aussi tenté via ``host.docker.internal``. Aucune
    adresse ni aucun port par défaut n'est écrit ici.
    """
    env = os.environ if env is None else env
    if dans_docker is None:
        dans_docker = os.path.exists("/.dockerenv")
    explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    if explicite:
        return [explicite]
    candidats = []

    def ajouter(url):
        url = str(url or "").strip().rstrip("/")
        if url and url not in candidats:
            candidats.append(url)

    redirect = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect:
        morceaux = urlsplit(redirect)
        if morceaux.scheme in ("http", "https") and morceaux.netloc:
            ajouter(f"{morceaux.scheme}://{morceaux.netloc}")
    port = str(env.get("FABHOME_PORT") or "").strip()
    ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    if ip_locale and port:
        ajouter(f"http://{ip_locale}:{port}")
    if port:
        hote = "host.docker.internal" if dans_docker else "127.0.0.1"
        ajouter(f"http://{hote}:{port}")
    return candidats


def jeton_fabhome(env=None):
    """Jeton inter-apps partagé entre FabHome et PretGo."""
    env = os.environ if env is None else env
    return str(env.get("PRETGO_API_TOKEN") or "").strip()


def _lire_annuaire_fabhome_url(base_url, jeton, timeout):
    """Appelle ``GET /api/annuaire/humains`` et renvoie le JSON décodé."""
    url = base_url.rstrip("/") + "/api/annuaire/humains"
    requete = Request(
        url,
        headers={
            "Accept": "application/json",
            "X-FabSuite-Token": jeton,
        },
    )
    with urlopen(requete, timeout=timeout) as reponse:
        brut = reponse.read(16 * 1024 * 1024 + 1)
    if len(brut) > 16 * 1024 * 1024:
        raise CorrespondanceErreur(
            "Réponse de FabHome trop volumineuse (max 16 Mo). "
            "Le snapshot précédent est conservé."
        )
    try:
        return json.loads(brut.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise CorrespondanceErreur(
            "Réponse illisible de FabHome pour l'Annuaire. "
            "Le snapshot précédent est conservé."
        ) from None


def recuperer_annuaire_fabhome(base_url=None, jeton=None, timeout=4, env=None):
    """Lit l'Annuaire FabHome et renvoie les fiches actives et archivées normalisées.

    Le snapshot local n'est écrit qu'après une réponse valide. En cas
    d'échec, une erreur claire est levée et rien n'est modifié.
    """
    env = os.environ if env is None else env
    jeton = str(jeton if jeton is not None else jeton_fabhome(env) or "").strip()
    if not jeton:
        raise CorrespondanceErreur(
            "Jeton partagé de la Suite absent (PRETGO_API_TOKEN). "
            "La mise à jour depuis FabHome est impossible ; "
            "le snapshot précédent est conservé."
        )
    if base_url:
        candidats = [str(base_url).strip().rstrip("/")]
    else:
        candidats = adresses_fabhome(env)
    if not candidats:
        raise CorrespondanceErreur(
            "Adresse de FabHome introuvable dans la configuration de la Suite. "
            "Le snapshot précédent est conservé."
        )

    derniere_erreur_reseau = None
    erreurs_http = []
    for adresse in candidats:
        try:
            data = _lire_annuaire_fabhome_url(adresse, jeton, timeout)
        except HTTPError as erreur:
            erreurs_http.append(erreur.code)
            logger.warning(
                "FabHome a répondu HTTP %s à %s pour l'Annuaire",
                erreur.code, adresse,
            )
            continue
        except (URLError, TimeoutError, OSError) as erreur:
            derniere_erreur_reseau = erreur
            logger.warning(
                "FabHome injoignable à %s pour l'Annuaire : %s",
                adresse, erreur,
            )
            continue
        if not isinstance(data, dict) or not isinstance(data.get("humains"), list):
            raise CorrespondanceErreur(
                "La réponse de FabHome ne contient pas la liste des fiches "
                "de l'Annuaire. Le snapshot précédent est conservé."
            )
        fiches, ignorees = normaliser_fiches(data["humains"])
        if not fiches:
            raise CorrespondanceErreur(
                "Aucune fiche dans l'Annuaire FabHome. "
                "Le snapshot précédent est conservé."
            )
        return fiches, ignorees

    if erreurs_http:
        if any(code in (401, 403) for code in erreurs_http):
            raise CorrespondanceErreur(
                "FabHome a refusé l'accès à l'Annuaire (jeton partagé "
                "absent ou différent). Le snapshot précédent est conservé."
            )
        if 404 in erreurs_http:
            raise CorrespondanceErreur(
                "La route Annuaire de FabHome est introuvable. "
                "Mettez FabHome à jour ; le snapshot précédent est conservé."
            )
        raise CorrespondanceErreur(
            f"FabHome a répondu par une erreur (HTTP {erreurs_http[-1]}). "
            "Le snapshot précédent est conservé."
        ) from None
    logger.warning(
        "FabHome injoignable pour l'Annuaire, adresses essayées : %s",
        ", ".join(candidats),
    )
    raise CorrespondanceErreur(
        "FabHome ne répond pas. Vérifiez que FabHome est démarré ; "
        "le snapshot précédent est conservé."
    ) from derniere_erreur_reseau


_CLASSEMENTS_CACHE = {}
_CLASSEMENTS_ECHEC_CACHE = {}
_CACHE_CLASSEMENTS_SECONDES = 2
_CACHE_ECHEC_CLASSEMENTS_SECONDES = 5


def reinitialiser_cache_classements():
    _CLASSEMENTS_CACHE.clear()
    _CLASSEMENTS_ECHEC_CACHE.clear()


def indexer_classements(liste):
    """Indexe les classements FabHome par ``fiche:h-XXXX`` / ``pretgo:id``."""
    out = {}
    for item in liste or []:
        if not isinstance(item, dict):
            continue
        cible_type = str(item.get("cible_type") or "").strip()
        cible_id = str(item.get("cible_id") or "").strip()
        if cible_type not in ("fiche", "pretgo") or not cible_id:
            continue
        out[f"{cible_type}:{cible_id}"] = {
            "regle_id": item.get("regle_id"),
            "regle_nom": str(item.get("regle_nom") or "").strip(),
            "action": str(item.get("action") or "").strip(),
            "action_libelle": str(
                item.get("action_libelle") or item.get("action_court") or ""
            ).strip(),
            "applique_le": str(item.get("applique_le") or "").strip(),
        }
    return out


def _lire_classements_fabhome_url(base_url, jeton, timeout):
    url = base_url.rstrip("/") + "/api/annuaire/regles-tri/classements"
    requete = Request(
        url,
        headers={
            "Accept": "application/json",
            "X-FabSuite-Token": jeton,
        },
    )
    with urlopen(requete, timeout=timeout) as reponse:
        brut = reponse.read(4 * 1024 * 1024 + 1)
    if len(brut) > 4 * 1024 * 1024:
        return {}
    try:
        data = json.loads(brut.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("classements"), list):
        return {}
    return indexer_classements(data["classements"])


def lire_classements_fabhome(base_url=None, jeton=None, timeout=1,
                              env=None, forcer=False):
    """Lit les classements FabHome et dit si la lecture est fiable.

    Renvoie ``(classements, disponible)``. Sans jeton ni adresse configurée,
    le moteur est considéré comme non branché : ``({}, True)``. Si FabHome
    est configuré mais injoignable, ``({}, False)`` : les appelants qui font
    une écriture automatique (confirmation en lot) doivent refuser.
    ``forcer=True`` ignore le cache court et le cache d'échec.
    """
    env = os.environ if env is None else env
    jeton = str(
        jeton if jeton is not None else jeton_fabhome(env) or ""
    ).strip()
    if not jeton:
        return {}, True
    candidats = (
        [str(base_url).strip().rstrip("/")] if base_url
        else adresses_fabhome(env)
    )
    if not candidats:
        return {}, True
    cle_cache = (tuple(candidats), jeton)
    maintenant = time.monotonic()
    cache = _CLASSEMENTS_CACHE.get(cle_cache)
    if not forcer and cache and maintenant - cache[0] < _CACHE_CLASSEMENTS_SECONDES:
        return dict(cache[1]), True
    echec = _CLASSEMENTS_ECHEC_CACHE.get(cle_cache)
    if not forcer and echec and maintenant - echec < _CACHE_ECHEC_CLASSEMENTS_SECONDES:
        return {}, False
    for adresse in candidats:
        try:
            classements = _lire_classements_fabhome_url(adresse, jeton, timeout)
        except Exception:
            continue
        _CLASSEMENTS_CACHE[cle_cache] = (maintenant, classements)
        _CLASSEMENTS_ECHEC_CACHE.pop(cle_cache, None)
        return classements, True
    _CLASSEMENTS_ECHEC_CACHE[cle_cache] = maintenant
    return {}, False


def recuperer_classements_fabhome(base_url=None, jeton=None, timeout=1,
                                  env=None, forcer=False):
    """Lit les classements appliqués par les règles de tri (lecture seule).

    En cas d'absence de configuration ou d'erreur, renvoie un dictionnaire vide
    sans jamais bloquer les écrans de correspondance ou les pastilles.
    ``forcer=True`` ignore le cache court (bilan juste après application).
    """
    return lire_classements_fabhome(
        base_url=base_url, jeton=jeton, timeout=timeout, env=env,
        forcer=forcer,
    )[0]


def mettre_a_jour_depuis_fabhome(chemin_snapshot, base_url=None, jeton=None,
                                 timeout=4, env=None):
    """Récupère l'Annuaire depuis FabHome et remplace le snapshot local."""
    fiches, ignorees = recuperer_annuaire_fabhome(
        base_url=base_url, jeton=jeton, timeout=timeout, env=env
    )
    ecrire_snapshot(
        chemin_snapshot, fiches, nom_fichier="FabHome (API)", source="fabhome"
    )
    return {
        "actifs": len(fiches),
        "ignorees": ignorees,
        "source": "fabhome",
    }


# ── Personnes PretGo (lecture seule) ──────────────────────────

def lire_personnes_pretgo(conn, ids=None):
    """Lit les personnes PretGo avec le libellé courant de leur catégorie."""
    categories = {}
    try:
        categories = {
            str(row["cle"]): str(row["libelle"])
            for row in conn.execute(
                "SELECT cle, libelle FROM categories_personnes"
            ).fetchall()
        }
    except Exception:  # table absente sur une base très ancienne
        categories = {}
    clause = ""
    params = []
    if ids is not None:
        ids_propres = sorted({int(valeur) for valeur in ids})
        if not ids_propres:
            return []
        clause = "WHERE id IN (" + ",".join("?" for _ in ids_propres) + ") "
        params = ids_propres
    rows = conn.execute(
        "SELECT id, nom, prenom, categorie, classe, actif, pronote_id, date_naissance "
        "FROM personnes " + clause +
        "ORDER BY actif DESC, nom COLLATE NOCASE, prenom COLLATE NOCASE, id",
        params,
    ).fetchall()
    personnes = []
    for row in rows:
        personne = dict(row)
        personne["id"] = int(personne["id"])
        personne["nom"] = str(personne.get("nom") or "").strip()
        personne["prenom"] = str(personne.get("prenom") or "").strip()
        personne["categorie"] = str(personne.get("categorie") or "").strip()
        personne["categorie_libelle"] = categories.get(
            personne["categorie"], personne["categorie"] or "Sans catégorie"
        )
        personne["classe"] = str(personne.get("classe") or "").strip()
        personne["actif"] = bool(personne.get("actif"))
        personne["nom_complet"] = nom_complet(personne["nom"], personne["prenom"])
        personnes.append(personne)
    return personnes


def _date_activite(valeur):
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    texte = str(valeur or "").strip()
    if len(texte) < 10:
        return None
    try:
        return date.fromisoformat(texte[:10])
    except ValueError:
        return None


def lire_activite_personnes(conn):
    """Activité de chaque personne PretGo, pour le critère « ancien compte ».

    Lecture seule. Renvoie ``{personne_id: {'pret_en_cours': bool,
    'derniere_activite': 'AAAA-MM-JJ'}}`` :

    - prêt en cours : au moins un prêt avec ``retour_confirme = 0`` ;
    - dernière activité : date la plus récente entre la création de la fiche,
      le dernier prêt (``date_emprunt``) et le dernier retour (``date_retour``).

    Aucune donnée nominative n'est renvoyée.
    """
    activites = {}
    try:
        rows = conn.execute(
            """
            SELECT p.id, p.date_creation,
                   EXISTS(
                       SELECT 1 FROM prets pr
                       WHERE pr.personne_id = p.id AND pr.retour_confirme = 0
                   ) AS pret_en_cours,
                   (SELECT MAX(pr.date_emprunt) FROM prets pr
                    WHERE pr.personne_id = p.id) AS dernier_emprunt,
                   (SELECT MAX(pr.date_retour) FROM prets pr
                    WHERE pr.personne_id = p.id) AS dernier_retour
            FROM personnes p
            """
        ).fetchall()
    except Exception:
        return activites
    for row in rows:
        dates = [
            _date_activite(row["date_creation"]),
            _date_activite(row["dernier_emprunt"]),
            _date_activite(row["dernier_retour"]),
        ]
        dates = [jour for jour in dates if jour is not None]
        activites[int(row["id"])] = {
            "pret_en_cours": bool(row["pret_en_cours"]),
            "derniere_activite": max(dates).isoformat() if dates else "",
        }
    return activites


# ── Rapprochement et propositions ─────────────────────────────

def categorie_compatible(categorie_local, fiche):
    """True/False si la catégorie est connue, None sinon (aucun blocage)."""
    attendus = _TYPES_PAR_CATEGORIE.get(normaliser_identite(categorie_local))
    if not attendus:
        return None
    return str(fiche.get("type_code") or "") in attendus


def noms_divergents(nom_local, fiche):
    tokens_local = sorted(tokens_identite(nom_local))
    tokens_fiche = sorted(tokens_identite(
        f"{fiche.get('nom') or ''} {fiche.get('prenom') or ''}"
    ))
    return tokens_local != tokens_fiche


def decrire_candidat(fiche):
    morceaux = [
        str(fiche.get("type_libelle") or fiche.get("type_code") or "Type inconnu"),
    ]
    if str(fiche.get("statut") or "actif") == "archive":
        morceaux.append("archivée")
    if fiche.get("classe"):
        morceaux.append(f"classe {fiche['classe']}")
    if fiche.get("annee_naissance"):
        morceaux.append(f"né(e) en {fiche['annee_naissance']}")
    elif fiche.get("date_renseignee"):
        morceaux.append("date de naissance renseignée")
    else:
        morceaux.append("date non renseignée")
    return " · ".join(morceaux)


def detail_fiche(fiche, categorie_local="", nom_local="", date_locale=""):
    date_fiche = fiche.get("date_naissance") or ""
    statut = str(fiche.get("statut") or "actif").strip().casefold()
    return {
        "id": fiche.get("id") or "",
        "nom": fiche.get("nom") or "",
        "prenom": fiche.get("prenom") or "",
        "nom_complet": nom_complet(fiche.get("nom"), fiche.get("prenom")),
        "type_code": fiche.get("type_code") or "",
        "type_libelle": fiche.get("type_libelle") or fiche.get("type_code") or "",
        "statut": statut,
        "est_archive": statut == "archive",
        "classe": fiche.get("classe") or "",
        "annee_naissance": fiche.get("annee_naissance") or "",
        "date_renseignee": bool(fiche.get("date_renseignee")),
        "libelle": decrire_candidat(fiche),
        "compatible_categorie": categorie_compatible(categorie_local, fiche),
        "nom_divergent": noms_divergents(nom_local, fiche) if nom_local else False,
        "date_divergente": bool(date_locale and date_fiche and date_locale != date_fiche),
        "tri_action": fiche.get("tri_action") or "",
        "tri_action_libelle": fiche.get("tri_action_libelle") or "",
        "tri_regle_id": fiche.get("tri_regle_id"),
        "tri_regle_nom": fiche.get("tri_regle_nom") or "",
    }


def _signature_identite(fiche):
    return " ".join(sorted(tokens_identite(
        f"{fiche.get('nom') or ''} {fiche.get('prenom') or ''}"
    )))


def indexer_fiches(fiches):
    """Indexe les fiches actives et archivées.

    Une copie archivée qui porte la même identité normalisée qu'une fiche
    active (par exemple ``_LAMBERT`` et ``LAMBERT``) n'est ajoutée ni aux
    index de candidats ni à ``index["fiches"]`` : la fiche active est
    prioritaire pour éviter un faux doublon ou une fausse homonymie, y compris
    pour une décision manuelle.
    """
    index = {
        "fiches": {},
        "by_sig": defaultdict(list),
        "by_concat": defaultdict(list),
        "by_nom": defaultdict(list),
        "by_prenom": defaultdict(list),
        "by_pronote": defaultdict(list),
    }
    valides = []
    for fiche in fiches or ():
        statut = str(fiche.get("statut") or "actif").strip().casefold()
        if statut not in ("actif", "archive"):
            continue
        identifiant = str(fiche.get("id") or "").strip()
        if not _ID_ANNUAIRE_RE.match(identifiant):
            continue
        valides.append((fiche, statut, identifiant))
    signatures_actives = {
        _signature_identite(fiche)
        for fiche, statut, _ in valides if statut == "actif"
    }
    for fiche, statut, identifiant in valides:
        if statut == "archive" and _signature_identite(fiche) in signatures_actives:
            continue
        index["fiches"][identifiant] = fiche
        toks_nom = tokens_identite(fiche.get("nom"))
        toks_prenom = tokens_identite(fiche.get("prenom"))
        signature = " ".join(sorted(toks_nom + toks_prenom))
        if signature:
            index["by_sig"][signature].append(fiche)
        if toks_nom and toks_prenom:
            nom_c = _cle_compacte(fiche.get("nom"))
            prenom_c = _cle_compacte(fiche.get("prenom"))
            index["by_concat"][nom_c + prenom_c].append(fiche)
            index["by_concat"][prenom_c + nom_c].append(fiche)
        nom_c = _cle_compacte(fiche.get("nom"))
        prenom_c = _cle_compacte(fiche.get("prenom"))
        if nom_c:
            index["by_nom"][nom_c].append(fiche)
        if prenom_c:
            index["by_prenom"][prenom_c].append(fiche)
        pronote_id = str(fiche.get("pronote_id") or "").strip()
        if pronote_id:
            index["by_pronote"][pronote_id].append(fiche)
    for cle in ("by_sig", "by_concat", "by_nom", "by_prenom", "by_pronote"):
        for items in index[cle].values():
            items.sort(key=lambda f: f["id"])
    return index


def _dedupe_par_id(fiches):
    par_id = {f["id"]: f for f in fiches or ()}
    return [par_id[k] for k in sorted(par_id)]


def candidats_par_nom(nom_local, index):
    """Candidats Annuaire pour un nom local (ordre, casse, accents et
    caractères spéciaux ignorés)."""
    toks = tokens_identite(nom_local)
    if not toks:
        return [], "vide"
    signature = " ".join(sorted(toks))
    candidats = index["by_sig"].get(signature, [])
    if candidats:
        return _dedupe_par_id(candidats), "exact"
    compact = _cle_compacte(nom_local)
    candidats = index["by_concat"].get(compact, [])
    if candidats:
        return _dedupe_par_id(candidats), "compact"
    if len(toks) == 1:
        candidats = index["by_nom"].get(compact, [])
        if candidats:
            return _dedupe_par_id(candidats), "nom_seul"
        candidats = index["by_prenom"].get(compact, [])
        if candidats:
            return _dedupe_par_id(candidats), "prenom_seul"
    return [], "aucun"


def rechercher_fiches(fiches, requete, limite=25):
    """Recherche des fiches actives ou archivées par identifiant ou par nom."""
    brut = str(requete or "").strip()
    if not brut:
        return []
    q_compact = _cle_compacte(brut)
    q_tokens = tokens_identite(brut)
    q_id = brut.casefold()
    resultats = []
    recherche_id = bool(_ID_ANNUAIRE_RE.match(q_id))
    for fiche in sorted(fiches or (), key=lambda f: str(f.get("id") or "")):
        identifiant = str(fiche.get("id") or "")
        if recherche_id:
            if identifiant.casefold().startswith(q_id):
                resultats.append(fiche)
        else:
            nom = fiche.get("nom") or ""
            prenom = fiche.get("prenom") or ""
            tokens = set(tokens_identite(nom) + tokens_identite(prenom))
            compacts = (_cle_compacte(nom + prenom), _cle_compacte(prenom + nom))
            if (q_tokens and all(t in tokens for t in q_tokens)) or (
                q_compact and any(q_compact in compact for compact in compacts)
            ):
                resultats.append(fiche)
        if len(resultats) >= limite:
            break
    return resultats


def _resultat(statut, motif, candidats_fiches, categorie, nom_personne, date_locale,
              methode="", annuaire_id=""):
    return {
        "statut": statut,
        "motif": motif,
        "methode": methode,
        "annuaire_id": annuaire_id,
        "candidats": [
            detail_fiche(fiche, categorie, nom_personne, date_locale)
            for fiche in candidats_fiches
        ],
    }


def classifier_personne(personne, index):
    """Classe une personne sans décision enregistrée.

    Règles, dans l'ordre : identifiant Pronote identique (si présent des deux
    côtés), puis nom + prénom normalisés, avec la date de naissance quand les
    deux côtés en ont une. Un nom unique produit une proposition à confirmer ;
    plusieurs candidats restent une ambiguïté à trancher. Aucun rattachement
    n'est jamais confirmé automatiquement.
    """
    nom_personne = personne.get("nom_complet") or nom_complet(
        personne.get("nom"), personne.get("prenom")
    )
    categorie = str(personne.get("categorie") or "")
    local_pid = str(personne.get("pronote_id") or "").strip()
    local_dob = _date_iso(personne.get("date_naissance"))

    if local_pid:
        fiches = _dedupe_par_id(index["by_pronote"].get(local_pid, []))
        if len(fiches) == 1:
            return _resultat(
                "a_confirmer", "pronote_id", fiches, categorie, nom_personne,
                local_dob, methode="propose", annuaire_id=fiches[0]["id"],
            )
        if len(fiches) > 1:
            return _resultat(
                "ambigu", "identifiant_multiple", fiches, categorie, nom_personne,
                local_dob,
            )

    toks = tokens_identite(nom_personne)
    if len(toks) < 2:
        return _resultat(
            "sans_fiche", "nom_incomplet", [], categorie, nom_personne, local_dob,
        )

    fiches, _methode_nom = candidats_par_nom(nom_personne, index)
    # Une fiche archivée n'est retenue que si sa catégorie est compatible :
    # un élève homonyme d'un ancien enseignant archivé reste sans fiche.
    fiches = [
        f for f in fiches
        if not (
            str(f.get("statut") or "actif") == "archive"
            and categorie_compatible(categorie, f) is False
        )
    ]
    if not fiches:
        return _resultat(
            "sans_fiche", "absent_annuaire", [], categorie, nom_personne, local_dob,
        )

    if local_pid:
        conflit = [
            f for f in fiches
            if str(f.get("pronote_id") or "").strip()
            and str(f.get("pronote_id") or "").strip() != local_pid
        ]
        if conflit:
            return _resultat(
                "ambigu", "identifiant_divergent", fiches, categorie, nom_personne,
                local_dob,
            )

    if local_dob:
        compatibles = [
            f for f in fiches
            if not f.get("date_naissance") or f.get("date_naissance") == local_dob
        ]
        if not compatibles:
            return _resultat(
                "ambigu", "date_divergente", fiches, categorie, nom_personne,
                local_dob,
            )
        fiches = compatibles

    if len(fiches) > 1:
        return _resultat(
            "ambigu", "homonymie", fiches, categorie, nom_personne, local_dob,
        )

    fiche = fiches[0]
    motif = (
        "nom_et_date"
        if local_dob and fiche.get("date_naissance") == local_dob
        else "nom_unique"
    )
    return _resultat(
        "a_confirmer", motif, [fiche], categorie, nom_personne, local_dob,
        methode="propose", annuaire_id=fiche["id"],
    )


# ── Décisions locales (fichier JSON de PretGo) ────────────────

def table_vide():
    return {
        "schema": TABLE_SCHEMA_VERSION,
        "type": TABLE_TYPE,
        "liens": {},
        "laisses": {},
        "historique": [],
        "mis_a_jour_le": "",
    }


def serialiser_table(table):
    return json.dumps(table, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def ecrire_table(chemin, table):
    chemin = Path(chemin)
    _ecrire_texte_atomique(chemin, serialiser_table(table))


def lire_table_chemin(chemin):
    chemin = Path(chemin)
    if not chemin.exists():
        return None
    try:
        table = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError):
        raise CorrespondanceErreur("Table de correspondance locale illisible.") from None
    if not isinstance(table, dict) or table.get("type") != TABLE_TYPE:
        raise CorrespondanceErreur("Table de correspondance locale au format inconnu.")
    if not isinstance(table.get("liens"), dict) or not isinstance(table.get("laisses"), dict):
        raise CorrespondanceErreur("Table de correspondance locale incomplète.")
    table.setdefault("historique", [])
    if not isinstance(table.get("historique"), list):
        raise CorrespondanceErreur("Historique de correspondance local illisible.")
    return table


def _ajouter_evenement(table, evenement):
    table.setdefault("historique", []).append(evenement)
    if len(table["historique"]) > 1000:
        del table["historique"][:-1000]


def _appliquer_rattachement(table, personne_id, aid, nom_local, categorie, maintenant,
                            ancien_id=""):
    """Crée ou remplace le lien local d'une personne et renvoie son événement."""
    evenement = {
        "date": maintenant,
        "personne_id": int(personne_id),
        "action": "changer" if ancien_id else "rattacher",
        "ancien_annuaire_id": ancien_id,
        "nouvel_annuaire_id": aid,
        "nom_local": nom_local,
    }
    lien = dict(table["liens"].get(personne_id) or {})
    lien["annuaire_id"] = aid
    lien["confirme_le"] = maintenant
    lien["nom_local_au_lien"] = nom_local
    lien["categorie_locale_au_lien"] = str(categorie or "")
    lien.setdefault("historique", []).append(evenement)
    table["liens"][personne_id] = lien
    table["laisses"].pop(personne_id, None)
    return evenement


def enregistrer_decision(chemin, personne, action, annuaire_id="", maintenant=None):
    """Applique et enregistre une décision locale pour une personne PretGo."""
    personne_id = str(personne.get("id") or "").strip()
    if not personne_id:
        raise CorrespondanceErreur("Personne PretGo sans identifiant.")
    nom_local = personne.get("nom_complet") or nom_complet(
        personne.get("nom"), personne.get("prenom")
    )
    maintenant = maintenant or datetime.now().isoformat(timespec="seconds")
    action = str(action or "").strip()
    aid = str(annuaire_id or "").strip()

    with _ECRITURE_LOCK:
        table = lire_table_chemin(chemin) or table_vide()
        liens = table["liens"]
        laisses = table["laisses"]
        existant = liens.get(personne_id)
        ancien_id = str(existant.get("annuaire_id") or "") if existant else ""

        if action == "rattacher":
            if not est_identifiant_annuaire(aid):
                raise CorrespondanceErreur("Identifiant Annuaire attendu au format h-XXXX.")
            if ancien_id == aid:
                return table
            evenement = _appliquer_rattachement(
                table, personne_id, aid, nom_local,
                personne.get("categorie"), maintenant, ancien_id,
            )
            _ajouter_evenement(table, evenement)
        elif action == "detacher":
            if not existant:
                raise CorrespondanceErreur("Aucun lien à détacher pour cette personne.")
            liens.pop(personne_id, None)
            evenement = {
                "date": maintenant,
                "personne_id": int(personne_id),
                "action": "detacher",
                "ancien_annuaire_id": ancien_id,
                "nouvel_annuaire_id": "",
                "nom_local": nom_local,
            }
            _ajouter_evenement(table, evenement)
        elif action == "laisser_tel_quel":
            if existant:
                raise CorrespondanceErreur(
                    "Cette personne est reliée à une fiche : détachez le lien d'abord."
                )
            laisses[personne_id] = {
                "laisse_le": maintenant,
                "nom_local": nom_local,
            }
            _ajouter_evenement(table, {
                "date": maintenant,
                "personne_id": int(personne_id),
                "action": "laisser_tel_quel",
                "ancien_annuaire_id": "",
                "nouvel_annuaire_id": "",
                "nom_local": nom_local,
            })
        elif action == "retablir":
            if personne_id not in laisses:
                raise CorrespondanceErreur(
                    "Cette personne n'est pas marquée comme laissée telle quelle."
                )
            laisses.pop(personne_id, None)
            _ajouter_evenement(table, {
                "date": maintenant,
                "personne_id": int(personne_id),
                "action": "retablir",
                "ancien_annuaire_id": "",
                "nouvel_annuaire_id": "",
                "nom_local": nom_local,
            })
        else:
            raise CorrespondanceErreur("Action de correspondance inconnue.")
        table["mis_a_jour_le"] = maintenant
        ecrire_table(chemin, table)
        return table


def est_lien_sur(entree):
    """True pour une proposition sans ambiguïté : nom + prénom uniques.

    Seuls les cas « À confirmer » par nom et prénom, avec une seule fiche
    candidate (active ou archivée) et sans ancien lien, sont retenus. Les
    ambiguïtés, les personnes sans fiche, les laissées telles quelles, les
    copies secondaires et les fiches disparues sont écartées. Une règle de
    tri qui interdit le lien automatique n'est jamais confirmée en lot.
    """
    if not isinstance(entree, dict) or entree.get("statut") != "a_confirmer":
        return False
    if entree.get("copie_secondaire") or entree.get("a_rattacher_regle"):
        return False
    if entree.get("classe_par_regle") in ACTIONS_SANS_LIEN_AUTO:
        return False
    if entree.get("motif") not in MOTIFS_SURS:
        return False
    if entree.get("ancien_annuaire_id"):
        return False
    candidats = entree.get("candidats") or []
    if len(candidats) != 1:
        return False
    aid = str(entree.get("annuaire_id") or "")
    return bool(aid) and str(candidats[0].get("id") or "") == aid


def liens_surs(fiches, personnes, table=None, classements=None):
    """Entrées « À confirmer » non ambiguës, sans rien écrire."""
    etat = construire_etat(fiches or [], personnes or [], table,
                           classements=classements)
    return [entree for entree in etat["entrees"] if est_lien_sur(entree)]


def confirmer_liens_surs(chemin, fiches, personnes, maintenant=None,
                         classements=None):
    """Confirme en une fois tous les liens sûrs (nom + prénom uniques).

    Chaque lien est enregistré dans le fichier local PretGo comme une
    confirmation individuelle (donc détachable un par un) et l'historique
    global reçoit un seul événement de bilan. Rien n'est écrit dans
    l'Annuaire. Renvoie le nombre de liens confirmés.
    """
    maintenant = maintenant or datetime.now().isoformat(timespec="seconds")
    with _ECRITURE_LOCK:
        table = lire_table_chemin(chemin) or table_vide()
        a_confirmer = liens_surs(fiches, personnes, table,
                                 classements=classements)
        if not a_confirmer:
            return 0
        par_id = {str(p.get("id")): p for p in (personnes or ())}
        for entree in a_confirmer:
            personne_id = str(entree["personne_id"])
            aid = str(entree["annuaire_id"])
            personne = par_id.get(personne_id) or {}
            nom_local = entree.get("nom_complet") or nom_complet(
                personne.get("nom"), personne.get("prenom")
            )
            _appliquer_rattachement(
                table, personne_id, aid, nom_local,
                entree.get("categorie"), maintenant,
            )
        _ajouter_evenement(table, {
            "date": maintenant,
            "personne_id": 0,
            "action": "confirmer_liens_surs",
            "ancien_annuaire_id": "",
            "nouvel_annuaire_id": "",
            "nom_local": "",
            "nombre": len(a_confirmer),
        })
        table["mis_a_jour_le"] = maintenant
        ecrire_table(chemin, table)
        return len(a_confirmer)


# ── État consolidé pour l'écran et les badges ─────────────────

def compteurs_vides(total=0, actifs=0):
    return {
        "total": int(total),
        "actifs": int(actifs),
        "inactifs": max(0, int(total) - int(actifs)),
        "reliees": 0,
        "a_confirmer": 0,
        "ambigues": 0,
        "sans_fiche": 0,
        "sans_fiche_a_rattacher": 0,
        "sans_fiche_laisses": 0,
        "actifs_reliees": 0,
        "actifs_a_confirmer": 0,
        "actifs_ambigues": 0,
        "actifs_sans_fiche": 0,
        "ignores": 0,
        "techniques": 0,
        "actifs_ignores": 0,
        "actifs_techniques": 0,
        "sans_fiche_actifs": 0,
    }


def indicateur_rattachement(entree):
    """Pastille unique de rattachement pour une entrée de correspondance.

    États de base, toujours emoji + couleur :
    - ``relie`` (✅ vert) : lien confirmé vers une fiche active sans divergence ;
    - ``a_confirmer`` (🟡 ambre) : candidat, homonymie, divergence ou archive ;
    - ``sans_fiche`` (❌ rouge sobre) : aucun rattachement possible.
    États ajoutés par les règles de tri : ⏭️ ``ignore``, 🧪 ``technique``,
    👥 copie secondaire, 🟠 ``ambigu`` (lien automatique interdit), 🏷️ à
    rattacher. Une décision manuelle reste toujours prioritaire.
    """
    statut = str(entree.get("statut") or "")
    fiche = entree.get("fiche") or {}
    annuaire_id = str(entree.get("annuaire_id") or "")
    actif = bool(entree.get("actif", True))
    classement = entree.get("classement") or {}
    manuel = bool(entree.get("decision_manuelle")) or bool(
        classement.get("prioritaire_manuel")
    )
    action = "" if manuel else str(classement.get("action") or "")
    base = {
        "actif": actif,
        "annuaire_id": annuaire_id,
        "est_archive": False,
    }
    if statut == "ignore":
        return dict(base, etat="ignore", emoji="⏭️", libelle="Ignoré",
                    detail="Ignoré par une règle de tri — hors compteurs",
                    titre="Ignoré par une règle de tri — trace conservée")
    if statut == "technique":
        return dict(base, etat="technique", emoji="🧪", libelle="Classé à part",
                    detail="Compte technique / test — hors compteurs personnes",
                    titre="Classé à part (compte technique / test)")
    if entree.get("a_rattacher_regle"):
        return dict(base, etat="sans_fiche", emoji="🏷️", libelle="À rattacher",
                    detail="À rattacher — aucune fiche créée",
                    titre="À rattacher — aucune fiche créée")
    if entree.get("copie_secondaire"):
        return dict(base, etat="a_confirmer", emoji="👥",
                    libelle="Copie secondaire",
                    detail="Copie secondaire — lien automatique interdit",
                    titre="Copie secondaire — lien automatique interdit")
    if action == "interdire_lien_auto":
        return dict(base, etat="ambigu", emoji="🟠", libelle="Ambiguë",
                    detail="Lien automatique interdit — à confirmer manuellement",
                    titre="Lien automatique interdit — à confirmer manuellement")
    if statut == "relie" and fiche:
        est_archive = str(fiche.get("statut") or "actif") == "archive"
        base["est_archive"] = est_archive
        divergences = []
        if entree.get("divergence_nom"):
            divergences.append("nom")
        if entree.get("divergence_categorie"):
            divergences.append("catégorie")
        if entree.get("divergence_date"):
            divergences.append("date")
        if est_archive:
            return dict(base, etat="a_confirmer", emoji="🟡", libelle="À confirmer",
                        detail="Fiche archivée — à confirmer",
                        titre="Fiche archivée : lien à confirmer")
        if divergences:
            detail = "Lien à vérifier : divergence de " + ", ".join(divergences)
            return dict(base, etat="a_confirmer", emoji="🟡", libelle="À confirmer",
                        detail=detail, titre=detail)
        return dict(base, etat="relie", emoji="✅", libelle="Relié",
                    detail=f"Fiche active {annuaire_id}",
                    titre=f"Relié à la fiche active {annuaire_id}")
    if statut in ("a_confirmer", "ambigu"):
        candidats = entree.get("candidats") or []
        est_archive = any(c.get("est_archive") for c in candidats)
        base["est_archive"] = est_archive
        divergences = []
        if entree.get("divergence_nom"):
            divergences.append("nom")
        if entree.get("divergence_categorie"):
            divergences.append("catégorie")
        if entree.get("divergence_date"):
            divergences.append("date")
        if statut == "ambigu":
            detail = "Plusieurs candidats — à confirmer"
        elif est_archive:
            detail = "Fiche archivée — à confirmer"
        elif divergences:
            detail = "Lien à vérifier : divergence de " + ", ".join(divergences)
        else:
            detail = "Candidat trouvé — à confirmer"
        return dict(base, etat="a_confirmer", emoji="🟡", libelle="À confirmer",
                    detail=detail, titre=detail)
    return dict(base, etat="sans_fiche", emoji="❌", libelle="Sans fiche",
                detail="Aucun rattachement possible",
                titre="Aucun rattachement possible — à rattacher")


def _classement_entree(entree, classements):
    if not classements:
        return None
    pid = str(entree.get("personne_id") or "")
    cl = classements.get("pretgo:" + pid)
    if not cl:
        fiche = entree.get("fiche")
        if not fiche and len(entree.get("candidats") or []) == 1:
            fiche = entree["candidats"][0]
        aid = str((fiche or {}).get("id") or entree.get("annuaire_id") or "")
        if aid:
            cl = classements.get("fiche:" + aid)
    if not cl:
        return None
    return {
        "regle_id": cl.get("regle_id"),
        "regle_nom": cl.get("regle_nom") or "",
        "action": cl.get("action") or "",
        "action_libelle": cl.get("action_libelle") or cl.get("action_court") or "",
    }


def _appliquer_classement_indicateur(indicateur, classement):
    if not indicateur or not classement:
        return indicateur
    ind = dict(indicateur)
    nom = str(classement.get("regle_nom") or "").strip()
    if not nom:
        return ind
    ind["regle_id"] = classement.get("regle_id")
    ind["regle_nom"] = nom
    ind["regle_action"] = classement.get("action") or ""
    ind["regle_action_libelle"] = classement.get("action_libelle") or ""
    suffixe = " — Règle : " + nom
    ind["titre"] = (ind.get("titre") or "") + suffixe
    ind["detail"] = (ind.get("detail") or "") + suffixe
    return ind


def construire_etat(fiches, personnes, table=None, classements=None):
    """Construit les lignes et les compteurs, sans jamais écrire."""
    index = indexer_fiches(fiches or [])
    table = table or table_vide()
    liens = table.get("liens") or {}
    laisses = table.get("laisses") or {}
    entrees = []

    for personne in personnes or ():
        personne_id = str(personne.get("id"))
        nom_personne = personne.get("nom_complet") or nom_complet(
            personne.get("nom"), personne.get("prenom")
        )
        categorie = str(personne.get("categorie") or "")
        actif = bool(personne.get("actif"))
        lien = liens.get(personne_id)
        lien_aid = str(lien.get("annuaire_id") or "").strip() if lien else ""
        fiche_liee = index["fiches"].get(lien_aid) if lien_aid else None

        entree = {
            "personne_id": int(personne_id),
            "cle": personne_id,
            "nom": personne.get("nom") or "",
            "prenom": personne.get("prenom") or "",
            "nom_complet": nom_personne,
            "categorie": categorie,
            "categorie_libelle": personne.get("categorie_libelle") or categorie,
            "classe": personne.get("classe") or "",
            "actif": actif,
            "laisse_tel_quel": False,
            "laisse_le": "",
            "lien_annuaire_id": lien_aid,
            "ancien_annuaire_id": "",
            "nom_local_au_lien": "",
            "confirme_le": "",
            "historique_lien": [],
            "fiche": None,
        }

        if fiche_liee is not None:
            detail = detail_fiche(
                fiche_liee, categorie, nom_personne,
                _date_iso(personne.get("date_naissance")),
            )
            entree.update({
                "statut": "relie",
                "motif": "lien_confirme",
                "methode": "confirme",
                "annuaire_id": lien_aid,
                "fiche": detail,
                "candidats": [],
                "nom_local_au_lien": lien.get("nom_local_au_lien") or nom_personne,
                "categorie_locale_au_lien": (
                    lien.get("categorie_locale_au_lien") or categorie
                ),
                "confirme_le": lien.get("confirme_le") or "",
                "historique_lien": list(lien.get("historique") or [])[-5:],
            })
        elif lien_aid:
            base = classifier_personne(personne, index)
            entrees_candidats = base.get("candidats") or []
            entree.update({
                "statut": "a_confirmer",
                "motif": "fiche_disparue",
                "methode": "propose" if entrees_candidats else "",
                "annuaire_id": "",
                "ancien_annuaire_id": lien_aid,
                "candidats": entrees_candidats,
            })
        elif personne_id in laisses:
            # L'utilisateur a écarté la proposition, l'ambiguïté ou l'absence :
            # la personne reste sans fiche, sans alerte « à rattacher ».
            entree.update({
                "statut": "sans_fiche",
                "motif": "laisse_tel_quel",
                "methode": "",
                "annuaire_id": "",
                "candidats": [],
                "laisse_tel_quel": True,
                "laisse_le": str(
                    (laisses.get(personne_id) or {}).get("laisse_le") or ""
                ),
            })
        else:
            base = classifier_personne(personne, index)
            entree.update({
                "statut": base["statut"],
                "motif": base["motif"],
                "methode": base.get("methode") or "",
                "annuaire_id": base.get("annuaire_id") or "",
                "candidats": base.get("candidats") or [],
            })

        _finaliser_divergences(entree)
        entree["classement"] = _classement_entree(entree, classements)
        decision_manuelle = bool(lien) or (personne_id in laisses)
        entree["decision_manuelle"] = decision_manuelle
        _appliquer_classement_effectif(entree, entree["classement"],
                                       decision_manuelle)
        entree["libelle_statut"] = STATUTS_LIBELLES.get(entree["statut"], entree["statut"])
        entree["libelle_motif"] = MOTIFS_LIBELLES.get(entree["motif"], entree["motif"])
        entree["indicateur"] = _appliquer_classement_indicateur(
            indicateur_rattachement(entree), entree["classement"]
        )
        entrees.append(entree)

    entrees.sort(key=lambda e: (
        _ORDRE_STATUTS.get(e["statut"], 9),
        0 if e["actif"] else 1,
        normaliser_identite(e["nom"]),
        normaliser_identite(e["prenom"]),
        e["personne_id"],
    ))
    return {"entrees": entrees, "compteurs": _compter(entrees, personnes or [])}


def _appliquer_classement_effectif(entree, classement, decision_manuelle):
    """Applique l'action d'une règle de tri, sauf si une décision manuelle
    existe (un lien confirmé ou « laissée telle quelle » reste prioritaire)."""
    entree["statut_base"] = entree.get("statut")
    entree["motif_base"] = entree.get("motif")
    entree["classe_par_regle"] = ""
    entree["copie_secondaire"] = False
    entree["a_rattacher_regle"] = False
    if not classement:
        return
    if decision_manuelle:
        classement = dict(classement)
        classement["prioritaire_manuel"] = True
        entree["classement"] = classement
        return
    action = str(classement.get("action") or "")
    entree["classe_par_regle"] = action
    if action == "ignorer":
        entree["statut"] = "ignore"
        entree["motif"] = "regle_ignorer"
    elif action == "classer_a_part":
        entree["statut"] = "technique"
        entree["motif"] = "regle_classer_a_part"
    elif action == "copie_secondaire":
        entree["copie_secondaire"] = True
    elif action == "proposer_a_confirmer":
        if entree.get("statut") != "a_confirmer":
            entree["statut"] = "a_confirmer"
            if entree.get("motif") not in MOTIFS_SURS:
                entree["motif"] = "regle_proposer_a_confirmer"
    elif action == "interdire_lien_auto":
        entree["statut"] = "ambigu"
        entree["motif"] = "regle_interdire_lien_auto"
    elif action == "a_rattacher":
        entree["statut"] = "sans_fiche"
        entree["motif"] = "regle_a_rattacher"
        entree["annuaire_id"] = ""
        entree["candidats"] = []
        entree["laisse_tel_quel"] = False
        entree["a_rattacher_regle"] = True


def _finaliser_divergences(entree):
    fiche = entree.get("fiche")
    candidats = entree.get("candidats") or []
    if fiche:
        entree["divergence_nom"] = bool(fiche.get("nom_divergent"))
        entree["divergence_categorie"] = fiche.get("compatible_categorie") is False
        entree["divergence_date"] = bool(fiche.get("date_divergente"))
    elif len(candidats) == 1:
        c = candidats[0]
        entree["divergence_nom"] = bool(c.get("nom_divergent"))
        entree["divergence_categorie"] = c.get("compatible_categorie") is False
        entree["divergence_date"] = bool(c.get("date_divergente"))
    else:
        entree["divergence_nom"] = any(c.get("nom_divergent") for c in candidats)
        entree["divergence_categorie"] = any(
            c.get("compatible_categorie") is False for c in candidats
        )
        entree["divergence_date"] = any(c.get("date_divergente") for c in candidats)


def _compter(entrees, personnes):
    exclus = sum(
        1 for e in entrees if e.get("statut") in ("ignore", "technique")
    )
    actifs_exclus = sum(
        1 for e in entrees
        if e.get("statut") in ("ignore", "technique") and e.get("actif")
    )
    compteurs = compteurs_vides(
        len(personnes) - exclus,
        sum(1 for p in personnes if p.get("actif")) - actifs_exclus,
    )
    for entree in entrees:
        statut = entree["statut"]
        if statut in ("ignore", "technique"):
            cle = "ignores" if statut == "ignore" else "techniques"
            compteurs[cle] += 1
            if entree.get("actif"):
                compteurs["actifs_" + cle] += 1
            continue
        cle = {
            "relie": "reliees",
            "a_confirmer": "a_confirmer",
            "ambigu": "ambigues",
            "sans_fiche": "sans_fiche",
        }.get(statut)
        if not cle:
            continue
        compteurs[cle] += 1
        if entree.get("actif"):
            compteurs["actifs_" + cle] += 1
        if statut == "sans_fiche":
            if entree.get("laisse_tel_quel"):
                compteurs["sans_fiche_laisses"] += 1
            else:
                compteurs["sans_fiche_a_rattacher"] += 1
    # PT-8 : personnes actives sans fiche Annuaire (toutes confondues :
    # à confirmer, ambiguës, sans fiche, techniques) pour la liste filtrée.
    compteurs["sans_fiche_actifs"] = sum(
        1 for e in entrees
        if e.get("actif") and e.get("statut") != "relie"
    )
    return compteurs


def personnes_a_rattacher(conn, data_dir, personne_ids=None):
    """Identifiants PretGo sans fiche et non marqués « laissée telle quelle »."""
    try:
        snapshot = lire_snapshot_complet(chemin_snapshot(data_dir))
        if not snapshot:
            return set()
        table = lire_table_chemin(chemin_table(data_dir))
        personnes = lire_personnes_pretgo(conn, ids=personne_ids)
        try:
            classements = recuperer_classements_fabhome()
        except Exception:
            classements = {}
        etat = construire_etat(snapshot["fiches"], personnes, table,
                               classements=classements)
        return {
            entree["personne_id"]
            for entree in etat["entrees"]
            if entree["statut"] == "sans_fiche" and not entree.get("laisse_tel_quel")
        }
    except Exception:
        logger.exception("Lecture des personnes à rattacher impossible")
        return set()


def indicateurs_rattachement(conn, data_dir, personne_ids=None, classements=None):
    """Pastilles de rattachement par identifiant de personne PretGo.

    Lecture seule : aucun fichier ni aucune base n'est modifié. Sans snapshot
    Annuaire, chaque personne demandée reçoit l'état ``sans_fiche``.
    """
    try:
        personnes = lire_personnes_pretgo(conn, ids=personne_ids)
    except Exception:
        logger.exception("Lecture des personnes pour les pastilles impossible")
        return {}
    if not personnes:
        return {}
    try:
        snapshot = lire_snapshot_complet(chemin_snapshot(data_dir))
        try:
            table = lire_table_chemin(chemin_table(data_dir))
        except Exception:
            logger.exception("Lecture de la table de correspondance impossible")
            table = None
        fiches = snapshot["fiches"] if snapshot else []
        etat = construire_etat(fiches, personnes, table, classements=classements)
        return {
            int(entree["personne_id"]): entree["indicateur"]
            for entree in etat["entrees"]
        }
    except Exception:
        logger.exception("Calcul des pastilles de rattachement impossible")
        return {
            int(personne["id"]): indicateur_rattachement({
                "statut": "sans_fiche", "actif": bool(personne.get("actif")),
            })
            for personne in personnes
        }


def reinitialiser_table(chemin, maintenant=None):
    """Vide les liens et décisions locales sans toucher aux snapshots ni aux bases."""
    with _ECRITURE_LOCK:
        table = table_vide()
        table["mis_a_jour_le"] = maintenant or datetime.now().isoformat(timespec="seconds")
        ecrire_table(chemin, table)
        return table


def ajouter_fichiers_a_archive(zf, data_dir):
    """Ajoute les fichiers locaux de correspondance à une archive .pretgo."""
    dossier = Path(data_dir)
    for nom in (TABLE_FILENAME, SNAPSHOT_FILENAME):
        chemin = dossier / nom
        if chemin.is_file():
            zf.write(chemin, f"correspondance/{nom}")


def restaurer_fichiers_depuis_archive(zf, data_dir):
    """Restaure les fichiers locaux de l'archive, ou les retire s'ils sont absents.

    Un ancien fichier de liens ne doit jamais rester en place après la
    restauration d'une base plus ancienne : il pourrait relier les mauvaises
    personnes. Seuls les deux noms attendus sont acceptés (pas de chemin libre).
    """
    dossier = Path(data_dir)
    dossier.mkdir(parents=True, exist_ok=True)
    noms = set(zf.namelist())
    for nom in (TABLE_FILENAME, SNAPSHOT_FILENAME):
        destination = dossier / nom
        archive_nom = f"correspondance/{nom}"
        if archive_nom in noms:
            contenu = zf.read(archive_nom)
            fd, temporaire = tempfile.mkstemp(
                prefix=f".{nom}.", suffix=".tmp", dir=str(dossier)
            )
            try:
                with os.fdopen(fd, "wb") as fichier:
                    fichier.write(contenu)
                try:
                    os.chmod(temporaire, 0o600)
                except OSError:
                    pass
                os.replace(temporaire, destination)
            finally:
                if os.path.exists(temporaire):
                    try:
                        os.unlink(temporaire)
                    except OSError:
                        pass
        elif destination.exists():
            destination.unlink()
