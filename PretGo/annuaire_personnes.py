"""Emprunteur PretGo branché sur l'Annuaire FabHome.

La liste des emprunteurs suit la règle ``pretgo.emprunteur`` des champs liés
de la Suite (``fabsuite_core.annuaire_champs``), comme les référents FabTrack.
Quand FabHome répond, les fiches actives non génériques de l'Annuaire sont
proposées ; chaque fiche garde son identifiant stable ``h-XXXX`` et le nom
figé est recopié sur la personne PretGo et sur le prêt ou la réservation.
Quand FabHome est absent, la liste retombe sur les personnes locales actives
pour ne pas bloquer les postes de comptoir.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata
from urllib.parse import urlsplit

import correspondance_annuaire as corr
import database
from fabsuite_core import annuaire_champs as champs_lies

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.Lock()
_CACHE = {}
_CACHE_SECONDES = 30

_GENERIQUES = {
    "prof", "professeur", "professeurs", "eleve", "eleves",
    "preparateur", "preparateurs", "educateur sportif",
    "assistant education", "assistant d education", "education assistant",
    "fablab test", "test fablab", "test", "demo", "admin", "administrateur",
    "utilisateur", "compte", "agent", "technicien", "enseignant", "personnel",
}
_MOTIF_PREPARATEUR_LETTRE = re.compile(r"^preparateur [a-z]$")


def normaliser_texte(valeur) -> str:
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", texte.casefold()))


def est_generique(nom, prenom="", libelle="") -> bool:
    candidats = {
        normaliser_texte(libelle),
        normaliser_texte(f"{prenom or ''} {nom or ''}"),
        normaliser_texte(nom),
        normaliser_texte(prenom),
    }
    for cle in candidats:
        if not cle:
            continue
        if cle in _GENERIQUES or _MOTIF_PREPARATEUR_LETTRE.match(cle):
            return True
    return False


def reinitialiser_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def regle_emprunteur(env=None, forcer=False):
    """Règle ``pretgo.emprunteur`` lue dans FabHome, avec repli par défaut."""
    return champs_lies.regle_champ("pretgo.emprunteur", env=env, forcer=forcer)


def regle_comptoir(env=None, forcer=False):
    """Règle ``pretgo.comptoir_personne`` (barre « Je suis… »)."""
    return champs_lies.regle_champ(
        "pretgo.comptoir_personne", env=env, forcer=forcer
    )


def regle_liste_rouge(env=None, forcer=False):
    """Règle ``pretgo.liste_rouge.personne`` (signalements Annuaire)."""
    return champs_lies.regle_champ(
        "pretgo.liste_rouge.personne", env=env, forcer=forcer
    )


_HOTES_INTERNES = {"host.docker.internal", "localhost", "127.0.0.1", "::1"}


def _hote_public(url):
    """Vrai si l'URL est joignable depuis un navigateur du reseau local."""
    try:
        morceaux = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    hote = (morceaux.hostname or "").lower()
    return (
        morceaux.scheme in ("http", "https")
        and bool(hote)
        and hote not in _HOTES_INTERNES
    )


def _base_publique_fabhome(env):
    """Base FabHome utilisable par le navigateur, jamais host.docker.internal."""
    explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    port = str(env.get("FABHOME_PORT") or "").strip()
    schema = "http"
    if explicite:
        if _hote_public(explicite):
            return explicite
        try:
            morceaux = urlsplit(explicite)
            if morceaux.port:
                port = str(morceaux.port)
            if morceaux.scheme in ("http", "https"):
                schema = morceaux.scheme
        except ValueError:
            pass

    ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    if ip_locale and ip_locale.lower() not in _HOTES_INTERNES:
        if port:
            return f"{schema}://{ip_locale}:{port}"
        return f"{schema}://{ip_locale}"

    redirect = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect:
        try:
            morceaux = urlsplit(redirect)
            if _hote_public(f"{morceaux.scheme}://{morceaux.netloc}"):
                return f"{morceaux.scheme}://{morceaux.netloc}".rstrip("/")
        except ValueError:
            pass
    return ""


def url_ajout_fiche(env=None):
    """Adresse publique de l'ecran d'ajout FabHome, sans hote Docker."""
    env = os.environ if env is None else env
    base = _base_publique_fabhome(env)
    if not base:
        return ""
    return base.rstrip("/") + "/annuaire/ajouter"


def _libelle(nom, prenom) -> str:
    nom = str(nom or "").strip()
    prenom = str(prenom or "").strip()
    return " ".join(part for part in (prenom, nom) if part).strip()


def _lire_fiches(env=None):
    try:
        fiches, _ = corr.recuperer_annuaire_fabhome(env=env, timeout=4)
        if fiches:
            return fiches
    except Exception as exc:
        logger.debug("Annuaire FabHome indisponible pour l'emprunteur : %s", exc)
    try:
        snapshot = corr.lire_snapshot_complet(
            corr.chemin_snapshot(database.DATA_DIR)
        )
        if snapshot:
            return snapshot["fiches"]
    except Exception as exc:
        logger.debug("Snapshot Annuaire local indisponible : %s", exc)
    return None


def fiches_annuaire(env=None, forcer=False, humains=None):
    """Fiches actives non génériques de l'Annuaire, ou ``None`` si absent."""
    if humains is not None:
        fiches, _ = corr.normaliser_fiches(humains)
    else:
        cle = str(database.DATA_DIR)
        maintenant = time.monotonic()
        with _CACHE_LOCK:
            cache = _CACHE.get(cle)
            if not forcer and cache and maintenant - cache[0] < _CACHE_SECONDES:
                return cache[1]
        fiches = _lire_fiches(env=env)
        if fiches is None:
            return None
    if fiches is None:
        return None

    candidates = []
    for fiche in fiches or ():
        if not isinstance(fiche, dict):
            continue
        if str(fiche.get("statut") or "actif").strip().casefold() != "actif":
            continue
        nom = str(fiche.get("nom") or "").strip()
        prenom = str(fiche.get("prenom") or "").strip()
        if est_generique(nom, prenom, _libelle(nom, prenom)):
            continue
        candidates.append(fiche)
    candidates.sort(key=lambda f: normaliser_texte(_libelle(f.get("nom"), f.get("prenom"))))
    if humains is None:
        with _CACHE_LOCK:
            _CACHE[cle] = (maintenant, candidates)
    return candidates


def _locaux(conn):
    """Personnes PretGo avec leur éventuel lien Annuaire et la liste rouge."""
    try:
        rows = conn.execute(
            """
            SELECT pe.id, pe.nom, pe.prenom, pe.categorie, pe.classe, pe.email,
                   pe.actif, pe.annuaire_id, pe.annuaire_nom,
                   CASE WHEN lr.id IS NOT NULL THEN 1 ELSE 0 END AS liste_rouge
            FROM personnes pe
            LEFT JOIN liste_rouge lr ON lr.personne_id = pe.id
            ORDER BY pe.nom COLLATE NOCASE, pe.prenom COLLATE NOCASE, pe.id
            """
        ).fetchall()
    except Exception:
        rows = conn.execute(
            "SELECT id, nom, prenom, categorie, classe, email, actif, "
            "annuaire_id, annuaire_nom FROM personnes ORDER BY nom, prenom, id"
        ).fetchall()
    locaux = []
    for row in rows:
        item = dict(row)
        item.setdefault("liste_rouge", 0)
        item["id"] = int(item["id"])
        item["actif"] = bool(item.get("actif"))
        item["liste_rouge"] = bool(item.get("liste_rouge"))
        item["annuaire_id"] = str(item.get("annuaire_id") or "").strip()
        item["annuaire_nom"] = str(item.get("annuaire_nom") or "").strip()
        locaux.append(item)
    return locaux


def _identite(nom, prenom) -> str:
    return corr.normaliser_identite(nom) + "|" + corr.normaliser_identite(prenom)


def _identite_local(local) -> str:
    return _identite(local.get("nom"), local.get("prenom"))


def _indexer_locaux(locaux):
    """Indexe les locaux par identifiant Annuaire et identite normalisee."""
    par_id = {}
    par_identite = {}
    for local in locaux or ():
        fiche_id = str(local.get("annuaire_id") or "").strip()
        if fiche_id:
            par_id.setdefault(fiche_id, local)
        par_identite.setdefault(_identite_local(local), []).append(local)
    return par_id, par_identite


def _local_pour_fiche(fiche, locaux):
    fiche_id = str(fiche.get("fiche_id") or "").strip()
    for local in locaux:
        if fiche_id and local.get("annuaire_id") == fiche_id:
            return local
    cle = _identite(
        fiche.get("nom_famille") or fiche.get("nom"),
        fiche.get("prenom"),
    )
    candidats = [l for l in locaux if _identite_local(l) == cle]
    if len(candidats) == 1:
        return candidats[0]
    return None


def _local_pour_fiche_indexee(fiche, index):
    """Meme resolution que `_local_pour_fiche`, en O(1) via index."""
    par_id, par_identite = index
    fiche_id = str(fiche.get("fiche_id") or "").strip()
    if fiche_id and fiche_id in par_id:
        return par_id[fiche_id]
    cle = _identite(
        fiche.get("nom_famille") or fiche.get("nom"),
        fiche.get("prenom"),
    )
    candidats = par_identite.get(cle, ())
    if len(candidats) == 1:
        return candidats[0]
    return None


def _type_depuis_categorie(categorie) -> str:
    cle = normaliser_texte(categorie)
    if cle in ("professeur", "enseignant"):
        return "enseignant"
    if cle in ("agent technique", "administration", "preparateur", "agent"):
        return "personnel"
    if cle == "eleve":
        return "eleve"
    return ""


def _categorie_depuis_type(type_code) -> str:
    cle = normaliser_texte(type_code)
    if cle == "eleve":
        return "eleve"
    if cle == "enseignant":
        return "enseignant"
    return "non_enseignant"


def _presentation(fiche, local=None, source="annuaire"):
    fiche_id = str(fiche.get("fiche_id") or "").strip()
    personne_id = local["id"] if local else ""
    nom = str(fiche.get("nom") or "").strip()
    return {
        "key": f"fiche:{fiche_id}" if fiche_id else f"personne:{personne_id}",
        "fiche_id": fiche_id,
        "personne_id": personne_id,
        "nom": nom,
        "libelle": nom,
        "nom_famille": str(fiche.get("nom_famille") or "").strip(),
        "prenom": str(fiche.get("prenom") or "").strip(),
        "classe": str(fiche.get("classe") or "").strip(),
        "type_code": str(fiche.get("type_code") or "").strip(),
        "type_libelle": str(fiche.get("type_libelle") or "").strip(),
        "profil_code": str(fiche.get("profil_code") or "").strip(),
        "categorie_libelle": str(
            fiche.get("categorie_libelle") or fiche.get("type_libelle") or ""
        ).strip(),
        "liste_rouge": bool(local.get("liste_rouge")) if local else False,
        "source": source,
    }


def _marquer_liste_rouge(conn, entrees):
    """Marque les fiches déjà signalées, par fiche ou par personne liée."""
    try:
        lignes = conn.execute(
            "SELECT annuaire_id, personne_id FROM liste_rouge"
        ).fetchall()
    except Exception:
        return entrees
    fiches = {
        str(row["annuaire_id"] or "").strip()
        for row in lignes
        if str(row["annuaire_id"] or "").strip()
    }
    personnes = {
        int(row["personne_id"])
        for row in lignes
        if row["personne_id"] is not None
    }
    for entree in entrees:
        fiche_id = str(entree.get("fiche_id") or "").strip()
        pid = str(entree.get("personne_id") or "").strip()
        if fiche_id in fiches or (pid.isdigit() and int(pid) in personnes):
            entree["liste_rouge"] = True
    return entrees


def noms_courants(env=None, forcer=False, humains=None):
    """Noms Annuaire courants par identifiant de fiche (vivant ou snapshot)."""
    if humains is not None:
        fiches, _ = corr.normaliser_fiches(humains)
    else:
        fiches = _lire_fiches(env=env)
        if fiches:
            fiches, _ = corr.normaliser_fiches(fiches)
    noms = {}
    for fiche in fiches or ():
        if not isinstance(fiche, dict):
            continue
        fiche_id = str(fiche.get("id") or fiche.get("fiche_id") or "").strip()
        nom = str(fiche.get("nom") or "").strip()
        prenom = str(fiche.get("prenom") or "").strip()
        if fiche_id and (nom or prenom):
            noms[fiche_id] = {
                "nom": nom,
                "prenom": prenom,
                "nom_complet": _libelle(nom, prenom),
                "statut": str(fiche.get("statut") or "actif").strip(),
            }
    return noms


def rafraichir_annuaire_nom(conn, noms=None, env=None, forcer=False, humains=None):
    """Met à jour ``personnes.annuaire_nom`` pour les fiches liées connues."""
    noms = noms if noms is not None else noms_courants(
        env=env, forcer=forcer, humains=humains
    )
    if not noms:
        return 0
    rows = conn.execute(
        "SELECT id, annuaire_id, annuaire_nom FROM personnes "
        "WHERE IFNULL(annuaire_id, '') <> ''"
    ).fetchall()
    modifies = 0
    for row in rows:
        fiche = noms.get(str(row["annuaire_id"] or "").strip())
        libelle = str((fiche or {}).get("nom_complet") or "").strip()
        if libelle and libelle != str(row["annuaire_nom"] or "").strip():
            conn.execute(
                "UPDATE personnes SET annuaire_nom = ? WHERE id = ?",
                (libelle, row["id"]),
            )
            modifies += 1
    if modifies:
        conn.commit()
    return modifies


def _choix_depuis_fiches(fiches, locaux):
    index = _indexer_locaux(locaux)
    entrees = []
    for fiche in fiches or ():
        fiche_id = str(fiche.get("id") or "").strip()
        if not fiche_id:
            continue
        nom_famille = str(fiche.get("nom") or "").strip()
        prenom = str(fiche.get("prenom") or "").strip()
        base = {
            "fiche_id": fiche_id,
            "nom": _libelle(nom_famille, prenom),
            "nom_famille": nom_famille,
            "prenom": prenom,
            "classe": str(fiche.get("classe") or "").strip(),
            "type_code": str(fiche.get("type_code") or "").strip(),
            "type_libelle": str(fiche.get("type_libelle") or "").strip(),
            "profil_code": str(fiche.get("profil_code") or "").strip(),
        }
        local = _local_pour_fiche_indexee(base, index)
        entrees.append(_presentation(base, local=local, source="annuaire"))
    return entrees


def _choix_locaux(conn, locaux):
    categories = {}
    try:
        categories = {
            str(row["cle"]): str(row["libelle"])
            for row in conn.execute(
                "SELECT cle, libelle FROM categories_personnes"
            ).fetchall()
        }
    except Exception:
        categories = {}
    entrees = []
    for local in locaux:
        if not local.get("actif"):
            continue
        nom_famille = str(local.get("nom") or "").strip()
        prenom = str(local.get("prenom") or "").strip()
        if est_generique(nom_famille, prenom, f"{nom_famille} {prenom}".strip()):
            continue
        categorie = str(local.get("categorie") or "").strip()
        libelle_categorie = categories.get(categorie, categorie)
        fiche = {
            "fiche_id": local.get("annuaire_id") or "",
            "nom": " ".join(p for p in (nom_famille, prenom) if p).strip(),
            "nom_famille": nom_famille,
            "prenom": prenom,
            "classe": str(local.get("classe") or "").strip(),
            "type_code": _type_depuis_categorie(categorie),
            "type_libelle": libelle_categorie,
            "profil_code": "",
            "categorie_libelle": libelle_categorie,
        }
        entrees.append(_presentation(fiche, local=local, source="local"))
    entrees.sort(key=lambda item: normaliser_texte(item["nom"]))
    return entrees


def choix_emprunteurs(db=None, env=None, forcer=False, humains=None, regle=None):
    """Emprunteurs autorisés par la règle, ou repli local si FabHome absent."""
    regle = regle or regle_emprunteur(env=env, forcer=forcer)
    propre = db is None
    conn = database.get_db() if propre else db
    try:
        locaux = _locaux(conn)
        fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
        if fiches is not None:
            entrees = _choix_depuis_fiches(fiches, locaux)
            entrees = _marquer_liste_rouge(conn, entrees)
        else:
            entrees = _choix_locaux(conn, locaux)
    finally:
        if propre:
            conn.close()
    return champs_lies.filtrer_humains(regle, entrees)


def choix_comptoir(db=None, env=None, forcer=False, humains=None, regle=None):
    """Personnes proposées par la barre « Je suis… » du comptoir PretGo.

    La liste suit la règle ``pretgo.comptoir_personne`` (défaut : profil
    Administrateur de la suite) sur les fiches actives non génériques de
    l'Annuaire. Si FabHome et le snapshot local sont indisponibles, le repli
    local reste utilisable pour ne pas bloquer un poste.
    """
    regle = regle or regle_comptoir(env=env, forcer=forcer)
    propre = db is None
    conn = database.get_db() if propre else db
    try:
        locaux = _locaux(conn)
        fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
        if fiches is not None:
            entrees = _choix_depuis_fiches(fiches, locaux)
            entrees = _marquer_liste_rouge(conn, entrees)
            return champs_lies.filtrer_humains(regle, entrees)
        return _choix_locaux(conn, locaux)
    finally:
        if propre:
            conn.close()


def choix_liste_rouge(db=None, env=None, forcer=False, humains=None, regle=None):
    """Fiches de l'Annuaire autorisées par la règle liste rouge.

    La source de vérité est l'Annuaire de FabHome (vivant ou snapshot).
    Aucun repli sur les personnes locales n'est proposé : si l'Annuaire est
    indisponible, la sélection reste vide et les signalements existants
    restent lisibles dans l'écran d'administration.
    """
    regle = regle or regle_liste_rouge(env=env, forcer=forcer)
    propre = db is None
    conn = database.get_db() if propre else db
    try:
        fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
        if fiches is None:
            return []
        locaux = _locaux(conn)
        entrees = _choix_depuis_fiches(fiches, locaux)
        entrees = _marquer_liste_rouge(conn, entrees)
    finally:
        if propre:
            conn.close()
    return champs_lies.filtrer_humains(regle, entrees)


def rechercher_liste_rouge(conn, q, env=None, forcer=False, humains=None,
                           regle=None, limite=30):
    """Recherche une fiche autorisée par la règle liste rouge."""
    jetons = normaliser_texte(q).split()
    if not jetons:
        return []
    choix = choix_liste_rouge(
        db=conn, env=env, forcer=forcer, humains=humains, regle=regle
    )
    resultats = []
    for entree in choix:
        cle = normaliser_texte(
            " ".join(
                str(entree.get(champ) or "")
                for champ in (
                    "nom", "nom_famille", "prenom", "classe",
                    "type_libelle", "categorie_libelle", "fiche_id",
                )
            )
        )
        if all(jeton in cle for jeton in jetons):
            resultats.append(entree)
        if limite and len(resultats) >= limite:
            break
    return presentations_emprunteurs(resultats)


def fiche_liste_rouge(conn, fiche_id, env=None, forcer=False, humains=None,
                      regle=None):
    """Fiche autorisée pour un signalement, ou None si hors règle/inconnue."""
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return None
    for entree in choix_liste_rouge(
        db=conn, env=env, forcer=forcer, humains=humains, regle=regle
    ):
        if str(entree.get("fiche_id") or "") == fiche_id:
            return presentations_emprunteurs([entree])[0]
    return None


def resoudre_fiche(fiche_id, env=None, forcer=False, humains=None, regle=None):
    """Fiche autorisée par la règle du comptoir pour cet identifiant stable."""
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return None
    for fiche in choix_comptoir(
        env=env, forcer=forcer, humains=humains, regle=regle
    ):
        if str(fiche.get("fiche_id") or "") == fiche_id:
            return fiche
    return None


def presentations_emprunteurs(choix):
    """Forme légère exposée au gabarit et au JS, sans données sensibles."""
    return [
        {
            "key": p.get("key") or "",
            "fiche_id": p.get("fiche_id") or "",
            "personne_id": p.get("personne_id") or "",
            "nom": p.get("nom") or "",
            "nom_famille": p.get("nom_famille") or "",
            "prenom": p.get("prenom") or "",
            "classe": p.get("classe") or "",
            "type_code": p.get("type_code") or "",
            "type_libelle": p.get("type_libelle") or "",
            "profil_code": p.get("profil_code") or "",
            "categorie_libelle": p.get("categorie_libelle") or "",
            "liste_rouge": bool(p.get("liste_rouge")),
            "source": p.get("source") or "",
        }
        for p in choix or ()
    ]


def rechercher_emprunteurs(conn, q, env=None, forcer=False, humains=None,
                           regle=None, limite=30):
    """Recherche par nom, prénom, classe ou type dans la liste autorisée."""
    jetons = normaliser_texte(q).split()
    if not jetons:
        return []
    choix = choix_emprunteurs(
        db=conn, env=env, forcer=forcer, humains=humains, regle=regle
    )
    resultats = []
    for entree in choix:
        cle = normaliser_texte(
            " ".join(
                str(entree.get(champ) or "")
                for champ in (
                    "nom", "nom_famille", "prenom", "classe",
                    "type_libelle", "categorie_libelle",
                )
            )
        )
        if all(jeton in cle for jeton in jetons):
            resultats.append(entree)
        if limite and len(resultats) >= limite:
            break
    return presentations_emprunteurs(resultats)


def emprunteur_par_fiche(conn, fiche_id, env=None, forcer=False, humains=None,
                          regle=None):
    """Fiche d'emprunteur autorisée par sa clé stable, pour un brouillon rouvert."""
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return None
    choix = choix_emprunteurs(
        db=conn, env=env, forcer=forcer, humains=humains, regle=regle
    )
    for entree in choix:
        if str(entree.get("fiche_id") or "") == fiche_id:
            return presentations_emprunteurs([entree])[0]
    return None


def contexte_emprunteur(conn, env=None, forcer=False, regle=None):
    """Règle et adresse d'ajout FabHome pour l'écran emprunteur."""
    regle = regle or regle_emprunteur(env=env, forcer=forcer)
    return {
        "regle_emprunteur": {
            "cle": regle.get("cle") or "pretgo.emprunteur",
            "libelle": regle.get("libelle") or "Emprunteur",
            "source": regle.get("source") or {},
            "choix_multiple": False,
            "texte_libre": bool(regle.get("texte_libre")),
        },
        "annuaire_ajouter_url": url_ajout_fiche(env=env),
    }


def _creer_personne(conn, *, nom, prenom, categorie, classe="", email="",
                    annuaire_id="", annuaire_nom=""):
    cursor = conn.execute(
        """
        INSERT INTO personnes (nom, prenom, categorie, classe, email, actif,
                               annuaire_id, annuaire_nom,
                               nom_normalise, prenom_normalise)
        VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
        """,
        (
            str(nom or "").strip(),
            str(prenom or "").strip(),
            categorie or "non_enseignant",
            str(classe or "").strip(),
            str(email or "").strip(),
            str(annuaire_id or "").strip(),
            str(annuaire_nom or "").strip(),
            corr.normaliser_identite(nom),
            corr.normaliser_identite(prenom),
        ),
    )
    return int(cursor.lastrowid)


def resoudre_emprunteur(form, conn, env=None, forcer=False, regle=None,
                        humains=None):
    """Résout l'emprunteur posté et enregistre la fiche sur la personne.

    Renvoie ``None`` si aucun emprunteur n'est fourni. Lève ``ValueError`` si
    une fiche Annuaire hors règle ou inconnue est postée. Une personne locale
    existante n'est jamais renommée : seuls ``annuaire_id`` et le nom figé
    sont ajoutés, son historique reste intact.
    """
    regle = regle or regle_emprunteur(env=env, forcer=forcer)
    fiche_id = str(form.get("emprunteur_fiche_id") or "").strip()
    personne_brute = str(form.get("personne_id") or "").strip()
    libre = str(form.get("emprunteur_libre") or "").strip()

    if fiche_id:
        choix = choix_emprunteurs(
            db=conn, env=env, forcer=forcer, humains=humains, regle=regle
        )
        fiche = next(
            (c for c in choix if c.get("fiche_id") == fiche_id), None
        )
        if not fiche:
            raise ValueError(
                "Cette fiche de l'Annuaire n'est pas disponible pour "
                "le champ emprunteur."
            )
        locaux = _locaux(conn)
        local = next(
            (l for l in locaux if l.get("annuaire_id") == fiche_id), None
        )
        if local is None and personne_brute.isdigit():
            candidat = next(
                (l for l in locaux if l["id"] == int(personne_brute)), None
            )
            if candidat and (
                not candidat.get("annuaire_id")
                or candidat.get("annuaire_id") == fiche_id
            ):
                cle_fiche = _identite(
                    fiche.get("nom_famille") or fiche.get("nom"),
                    fiche.get("prenom"),
                )
                if _identite_local(candidat) == cle_fiche:
                    local = candidat
        if local is None:
            local = _local_pour_fiche(
                {
                    "fiche_id": fiche_id,
                    "nom_famille": fiche.get("nom_famille"),
                    "prenom": fiche.get("prenom"),
                },
                locaux,
            )
        if local and local.get("annuaire_id") and local.get("annuaire_id") != fiche_id:
            local = None

        if local:
            personne_id = local["id"]
            conn.execute(
                """
                UPDATE personnes
                SET annuaire_id = ?,
                    annuaire_nom = ?
                WHERE id = ?
                """,
                (fiche_id, fiche.get("nom") or "", personne_id),
            )
            conn.commit()
        else:
            personne_id = _creer_personne(
                conn,
                nom=fiche.get("nom_famille") or fiche.get("nom") or "",
                prenom=fiche.get("prenom") or "",
                categorie=_categorie_depuis_type(fiche.get("type_code")),
                classe=fiche.get("classe") or "",
                annuaire_id=fiche_id,
                annuaire_nom=fiche.get("nom") or "",
            )
            conn.commit()
        return {
            "personne_id": int(personne_id),
            "fiche_id": fiche_id,
            "nom": fiche.get("nom") or "",
        }

    if personne_brute.isdigit():
        row = conn.execute(
            "SELECT id, nom, prenom, annuaire_id, annuaire_nom "
            "FROM personnes WHERE id = ?",
            (int(personne_brute),),
        ).fetchone()
        if not row:
            raise ValueError("Personne introuvable.")
        nom_local = str(row["annuaire_nom"] or "").strip() or " ".join(
            p for p in (str(row["nom"] or "").strip(), str(row["prenom"] or "").strip()) if p
        )
        return {
            "personne_id": int(row["id"]),
            "fiche_id": str(row["annuaire_id"] or "").strip(),
            "nom": nom_local,
        }

    if libre and regle.get("texte_libre"):
        # Ne jamais créer de personne locale : la fiche se crée dans l'Annuaire.
        raise ValueError(
            "La saisie libre est réservée à une mention de prêt : créez la "
            "fiche dans l'Annuaire FabHome."
        )

    if fiche_id or libre:
        raise ValueError(
            "La saisie libre n'est pas autorisée pour le champ emprunteur."
        )
    return None


def synchroniser(conn=None, env=None, humains=None, forcer=True,
                 confirmer_surs=False):
    """Rejoue le moteur de correspondance sur les personnes PretGo.

    Le snapshot local est rafraîchi et les liens déjà confirmés (✅) sont
    recopiés sur ``personnes.annuaire_id``. Les cas 🟡 ne sont jamais
    confirmés ni modifiés, sauf demande explicite ``confirmer_surs=True``.
    """
    propre = conn is None
    conn = database.get_db() if propre else conn
    try:
        if humains is not None:
            fiches, _ = corr.normaliser_fiches(humains)
        else:
            fiches, _ = corr.recuperer_annuaire_fabhome(env=env, timeout=8)
        snapshot_path = corr.chemin_snapshot(database.DATA_DIR)
        corr.ecrire_snapshot(snapshot_path, fiches, source="fabhome")

        personnes = corr.lire_personnes_pretgo(conn)
        classements = corr.recuperer_classements_fabhome(env=env, forcer=forcer)
        table_path = corr.chemin_table(database.DATA_DIR)
        confirmes = 0
        if confirmer_surs:
            confirmes = corr.confirmer_liens_surs(
                table_path, fiches, personnes, classements=classements
            )
            table = corr.lire_table_chemin(table_path) or corr.table_vide()
        else:
            table = corr.lire_table_chemin(table_path) or corr.table_vide()

        etat = corr.construire_etat(
            fiches, personnes, table, classements=classements
        )
        fiches_par_id = {str(f.get("id")): f for f in fiches}
        for entree in etat["entrees"]:
            if entree.get("statut") != "relie" or not entree.get("actif"):
                continue
            aid = str(entree.get("annuaire_id") or "").strip()
            fiche = fiches_par_id.get(aid)
            if not fiche:
                continue
            nom_fige = _libelle(fiche.get("nom"), fiche.get("prenom"))
            conn.execute(
                """
                UPDATE personnes
                SET annuaire_id = ?,
                    annuaire_nom = CASE
                        WHEN IFNULL(annuaire_nom, '') = '' THEN ?
                        ELSE annuaire_nom
                    END
                WHERE id = ?
                """,
                (aid, nom_fige, int(entree["personne_id"])),
            )
        conn.commit()
        return {
            "compteurs": etat["compteurs"],
            "confirmes": confirmes,
            "fiches_actives": sum(
                1 for f in fiches if f.get("statut", "actif") == "actif"
            ),
            "snapshot_enregistre_le": corr.lire_snapshot_complet(
                snapshot_path
            ).get("enregistre_le", ""),
        }
    finally:
        if propre:
            conn.close()
