"""Correspondance FabTrack -> Annuaire FabHome.

Produit une table versionnable et rejouable qui associe chaque référent et
chaque préparateur FabTrack à une fiche stable de l'Annuaire (``h-XXXX``).
Seuls les cas uniques, complets et cohérents avec le rôle sont rattachés
automatiquement. Les homonymies, les rôles divergents et les noms incomplets
restent explicitement « à vérifier » ou « non rattachés ».

La table ne contient aucun nom : uniquement les identifiants locaux, les
identifiants Annuaire, les statuts, les motifs et les empreintes. Le snapshot
Annuaire local nécessaire au rapprochement reste dans le dossier de données de
l'application et n'est jamais versionné.

Le module ne modifie jamais la base FabTrack ni les données de l'Annuaire.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

TABLE_SCHEMA_VERSION = 1
TABLE_TYPE = "correspondance_annuaire_fabtrack"
logger = logging.getLogger(__name__)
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
_TYPES_PAR_ROLE = {
    "professeur": {"enseignant"},
    "enseignant": {"enseignant"},
    "agent technique": {"personnel", "preparateur"},
    "administration": {"personnel", "preparateur"},
    "preparateur": {"personnel", "preparateur"},
}
_ORDRE_TYPES_LOCAUX = {"referent": 0, "preparateur": 1}

_CACHE = {}
_CACHE_LOCK = threading.Lock()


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
            str(fiche.get("tri_action") or ""),
            str(fiche.get("tri_regle_nom") or ""),
        ])
    charge = json.dumps(canonique, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


# ── Lecture d'un snapshot Annuaire (JSON ou CSV) ──────────────

_ALIAS_TYPES = {"parent": "responsable", "fabmanager": "preparateur"}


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
    date_naissance = str(brute.get("date_naissance") or "").strip()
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
        "classe": str(brute.get("classe") or "").strip(),
        "annee_naissance": annee,
        "date_renseignee": date_renseignee,
        "statut": statut,
        "tri_action": str(brute.get("tri_action") or "").strip(),
        "tri_action_libelle": str(brute.get("tri_action_libelle") or "").strip(),
        "tri_regle_id": brute.get("tri_regle_id"),
        "tri_regle_nom": str(brute.get("tri_regle_nom") or "").strip(),
    }


def normaliser_fiches(brutes):
    """Normalise une liste brute et garde les fiches actives et archivées.

    Les fiches archivées restent des personnes de l'Annuaire pour le
    rapprochement ; leur statut est conservé pour l'affichage et pour la règle
    « la fiche active est prioritaire sur sa copie archivée ».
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
            raise CorrespondanceErreur("Le JSON de l'Annuaire ne contient pas de liste de fiches.")
    else:
        premiere = contenu.splitlines()[0]
        delimiteur = ";" if ";" in premiere else ","
        try:
            lecteur = csv.DictReader(io.StringIO(contenu), delimiter=delimiteur)
            brutes = list(lecteur)
        except csv.Error:
            raise CorrespondanceErreur("Le CSV de l'Annuaire est illisible.") from None
        if not brutes or not lecteur.fieldnames:
            raise CorrespondanceErreur("Le CSV de l'Annuaire ne contient aucune ligne.")
        if not any((c or "").strip() in ("id", "nom", "type", "type_code") for c in lecteur.fieldnames):
            raise CorrespondanceErreur(
                "Colonnes Annuaire attendues absentes (id, nom, prenom, type, classe)."
            )
    fiches, ignorees = normaliser_fiches(brutes)
    if not fiches:
        raise CorrespondanceErreur(
            "Aucune fiche Annuaire valide (identifiants h-XXXX requis)."
        )
    return fiches, ignorees


def lire_annuaire_fichier(chemin):
    try:
        texte = Path(chemin).read_text(encoding="utf-8-sig")
    except OSError:
        raise CorrespondanceErreur("Fichier Annuaire illisible ou introuvable.") from None
    return lire_annuaire_texte(texte)


def lire_annuaire_depuis_db(chemin):
    """Lecture seule d'une copie de la base FabHome (pour la CLI)."""
    try:
        conn = sqlite3.connect(f"file:{Path(chemin)}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        lignes = conn.execute(
            "SELECT h.id, h.nom, h.prenom, h.type_code, "
            "COALESCE(t.libelle, h.type_code) AS type_libelle, h.classe, "
            "h.date_naissance, h.statut "
            "FROM annuaire_humains h "
            "LEFT JOIN annuaire_types t ON t.code = h.type_code "
            "ORDER BY h.id"
        ).fetchall()
    except sqlite3.Error:
        raise CorrespondanceErreur("Base Annuaire FabHome illisible ou introuvable.") from None
    finally:
        if "conn" in locals():
            conn.close()
    brutes = [dict(ligne) for ligne in lignes]
    fiches, ignorees = normaliser_fiches(brutes)
    if not fiches:
        raise CorrespondanceErreur("Aucune fiche Annuaire dans cette base.")
    return fiches, ignorees


def vider_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def ecrire_snapshot(chemin, fiches):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    charge = {
        "schema": 1,
        "type": "annuaire_snapshot_fabtrack",
        "empreinte": empreinte_annuaire(fiches),
        "actifs": sum(1 for f in fiches if f.get("statut", "actif") == "actif"),
        "archivees": sum(1 for f in fiches if f.get("statut") == "archive"),
        "fiches": [
            {k: f.get(k) for k in (
                "id", "nom", "prenom", "type_code", "type_libelle", "classe",
                "annee_naissance", "date_renseignee", "statut",
                "tri_action", "tri_action_libelle", "tri_regle_id",
                "tri_regle_nom",
            )}
            for f in sorted(fiches, key=lambda x: str(x.get("id") or ""))
        ],
    }
    _ecrire_texte_atomique(
        chemin, json.dumps(charge, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    vider_cache()


def lire_snapshot_chemin(chemin):
    """Lit le snapshot JSON local et renvoie les fiches actives et archivées."""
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
    return fiches


# ── Référentiels FabTrack (lecture seule) ─────────────────────

def lire_referentiels_fabtrack(conn):
    """Lit référents et préparateurs sur une connexion SQLite existante."""
    referents = [
        dict(r) for r in conn.execute(
            "SELECT id, nom, categorie, actif FROM referents ORDER BY id"
        ).fetchall()
    ]
    preparateurs = [
        dict(r) for r in conn.execute(
            "SELECT id, nom, actif FROM preparateurs ORDER BY id"
        ).fetchall()
    ]
    return {"referents": referents, "preparateurs": preparateurs}


def lire_referentiels_depuis_db(chemin):
    """Lecture seule d'une copie de la base FabTrack (pour la CLI)."""
    try:
        conn = sqlite3.connect(f"file:{Path(chemin)}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            return lire_referentiels_fabtrack(conn)
        finally:
            conn.close()
    except sqlite3.Error:
        raise CorrespondanceErreur("Base FabTrack illisible ou introuvable.") from None


# ── Rapprochement ─────────────────────────────────────────────

def _cle_compacte(valeur):
    return "".join(tokens_identite(valeur))


def types_pour_role(role_local):
    """Types Annuaire acceptés pour un rôle FabTrack. Un rôle inconnu
    n'autorise aucun type : il reste à vérifier."""
    return set(_TYPES_PAR_ROLE.get(normaliser_identite(role_local), set()))


def role_compatible(role_local, fiche):
    return (fiche.get("type_code") or "") in types_pour_role(role_local)


def _signature_identite(fiche):
    return " ".join(sorted(tokens_identite(
        f"{fiche.get('nom') or ''} {fiche.get('prenom') or ''}"
    )))


def indexer_fiches(fiches):
    """Indexe les fiches actives et archivées pour le rapprochement.

    Une copie archivée de même identité normalisée qu'une fiche active (par
    exemple ``_LAMBERT`` et ``LAMBERT``) est ignorée dans les index de
    candidats et dans ``index["fiches"]`` : la fiche active est prioritaire
    pour éviter un faux doublon, y compris pour une décision manuelle.
    """
    index = {
        "fiches": {},
        "by_sig": defaultdict(list),
        "by_concat": defaultdict(list),
        "by_nom": defaultdict(list),
        "by_prenom": defaultdict(list),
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
        sig = " ".join(sorted(toks_nom + toks_prenom))
        if sig:
            index["by_sig"][sig].append(fiche)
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
    for cle in ("by_sig", "by_concat", "by_nom", "by_prenom"):
        for items in index[cle].values():
            items.sort(key=lambda f: f["id"])
    return index


def _dedupe_par_id(fiches):
    par_id = {f["id"]: f for f in fiches or ()}
    return [par_id[k] for k in sorted(par_id)]


def candidats_par_nom(nom_local, index):
    """Candidats Annuaire pour un nom local, sans jamais utiliser le nom seul
    comme preuve de rattachement automatique."""
    toks = tokens_identite(nom_local)
    if not toks:
        return [], "vide"
    sig = " ".join(sorted(toks))
    candidats = index["by_sig"].get(sig, [])
    if candidats:
        return _dedupe_par_id(candidats), "exact"
    comp = _cle_compacte(nom_local)
    candidats = index["by_concat"].get(comp, [])
    if candidats:
        return _dedupe_par_id(candidats), "compact"
    if len(toks) == 1:
        candidats = index["by_nom"].get(comp, [])
        if candidats:
            return _dedupe_par_id(candidats), "nom_seul"
        candidats = index["by_prenom"].get(comp, [])
        if candidats:
            return _dedupe_par_id(candidats), "prenom_seul"
    return [], "aucun"


def _id_local_trie(valeur):
    try:
        return (0, int(valeur))
    except (TypeError, ValueError):
        return (1, str(valeur))


def empreinte_referentiels(referentiels):
    """Empreinte stable des référents et préparateurs locaux (sans exposer
    les noms) pour détecter une table devenue périmée."""
    canonique = []
    for cle, items, role in (
        ("referent", referentiels.get("referents", []), None),
        ("preparateur", referentiels.get("preparateurs", []), "preparateur"),
    ):
        for personne in sorted(items, key=lambda p: _id_local_trie(p.get("id"))):
            canonique.append([
                cle,
                str(personne.get("id")),
                normaliser_identite(personne.get("nom")),
                normaliser_identite(role or personne.get("categorie")),
                bool(personne.get("actif", 1)),
            ])
    charge = json.dumps(canonique, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def compteurs_vides():
    def bloc():
        return {
            "total": 0, "rattaches": 0, "rattaches_auto": 0,
            "rattaches_manuel": 0, "a_verifier": 0, "non_rattaches": 0,
            "ignores": 0, "techniques": 0,
        }
    return {"total": bloc(), "referents": bloc(), "preparateurs": bloc()}


def _action_tri_fiche(fiche):
    """Action de règle de tri portée par une fiche (vide si aucune)."""
    if not isinstance(fiche, dict):
        return ""
    if not str(fiche.get("tri_regle_nom") or "").strip():
        return ""
    return str(fiche.get("tri_action") or "").strip()


def _classement_depuis_fiche(fiche, annuaire_id=""):
    if not fiche:
        return None
    nom = str(fiche.get("tri_regle_nom") or "").strip()
    if not nom:
        return None
    return {
        "regle_id": fiche.get("tri_regle_id"),
        "regle_nom": nom,
        "action": str(fiche.get("tri_action") or ""),
        "action_libelle": str(fiche.get("tri_action_libelle") or ""),
        "annuaire_id": str(annuaire_id or fiche.get("id") or ""),
    }


def _classer_par_nom(nom_local, role_local, index):
    """Règle unique de classement par nom, partagée par la construction de
    la table et le repli de lecture."""
    toks = tokens_identite(nom_local)
    candidats, methode_nom = candidats_par_nom(nom_local, index)
    ids = [fiche["id"] for fiche in candidats]
    if not toks:
        return "non_rattache", "absent_annuaire", "aucune", "", ids, methode_nom
    if len(toks) < 2:
        motif = "nom_incomplet" if candidats else "absent_annuaire"
        return "non_rattache", motif, "aucune", "", ids, methode_nom
    if len(candidats) > 1:
        return "a_verifier", "homonymie", "aucune", "", ids, methode_nom
    if not candidats:
        return "non_rattache", "absent_annuaire", "aucune", "", ids, methode_nom
    if not role_compatible(role_local, candidats[0]):
        return "a_verifier", "role_divergent", "aucune", "", ids, methode_nom
    return "rattache", "nom_unique", "auto", candidats[0]["id"], ids, methode_nom


def nettoyer_decisions(decisions, referentiels, index_annuaire):
    """Garde seulement les décisions portant sur une personne locale et une
    fiche Annuaire existante (active ou archivée non doublon)."""
    cles_valides = set()
    for ref in referentiels.get("referents", []):
        cles_valides.add(f"referent:{ref['id']}")
    for prep in referentiels.get("preparateurs", []):
        cles_valides.add(f"preparateur:{prep['id']}")
    propres = {}
    for cle, annuaire_id in (decisions or {}).items():
        if cle not in cles_valides:
            continue
        aid = str(annuaire_id or "").strip()
        if aid in index_annuaire["fiches"]:
            propres[str(cle)] = aid
    return dict(sorted(propres.items()))


def construire_table(fiches, referentiels, decisions=None, validee=False):
    """Construit la table complète, déterministe, sans aucun nom."""
    index = indexer_fiches(fiches or [])
    decisions_propres = nettoyer_decisions(decisions, referentiels, index)
    entrees = []
    personnes = []
    for ref in referentiels.get("referents", []):
        personnes.append(("referent", ref, str(ref.get("categorie") or "")))
    for prep in referentiels.get("preparateurs", []):
        personnes.append(("preparateur", prep, "Préparateur"))
    personnes.sort(key=lambda item: (
        _ORDRE_TYPES_LOCAUX[item[0]],
        _id_local_trie(item[1].get("id")),
    ))

    fiches_par_id = index["fiches"]
    for type_local, personne, role in personnes:
        id_local = personne.get("id")
        cle = f"{type_local}:{id_local}"
        nom_local = personne.get("nom") or ""
        decision = decisions_propres.get(cle)
        classement = None
        copie_secondaire = False
        a_rattacher_regle = False
        if decision:
            statut, motif, methode, annuaire_id = (
                "rattache", "decision_manuelle", "manuel", decision
            )
            _, _, _, _, ids_candidats, methode_nom = _classer_par_nom(
                nom_local, role, index
            )
            fiche_liee = fiches_par_id.get(decision)
            classement = _classement_depuis_fiche(fiche_liee, decision)
            if classement:
                classement = dict(classement)
                classement["prioritaire_manuel"] = True
            statut_base = statut
        else:
            statut, motif, methode, annuaire_id, ids_candidats, methode_nom = (
                _classer_par_nom(nom_local, role, index)
            )
            statut_base = statut
            fiche_controle = None
            if annuaire_id:
                fiche_controle = fiches_par_id.get(annuaire_id)
            elif len(ids_candidats) == 1:
                fiche_controle = fiches_par_id.get(ids_candidats[0])
            action = _action_tri_fiche(fiche_controle)
            if action:
                classement = _classement_depuis_fiche(
                    fiche_controle, annuaire_id or ids_candidats[0]
                )
                # La première règle qui correspond a déjà gagné côté FabHome.
                # Ici on applique l'action effective sans jamais relier.
                if action == "ignorer":
                    statut, motif, methode, annuaire_id = (
                        "ignore", "regle_ignorer", "aucune", ""
                    )
                elif action == "classer_a_part":
                    statut, motif, methode, annuaire_id = (
                        "technique", "regle_classer_a_part", "aucune", ""
                    )
                elif action == "copie_secondaire":
                    statut, motif, methode, annuaire_id = (
                        "non_rattache", "copie_secondaire", "aucune", ""
                    )
                    copie_secondaire = True
                elif action == "proposer_a_confirmer":
                    statut, motif, methode, annuaire_id = (
                        "a_verifier", "regle_a_confirmer", "aucune", ""
                    )
                elif action == "interdire_lien_auto":
                    statut, motif, methode, annuaire_id = (
                        "a_verifier", "lien_auto_interdit", "aucune", ""
                    )
                elif action == "a_rattacher":
                    statut, motif, methode, annuaire_id = (
                        "non_rattache", "a_rattacher_regle", "aucune", ""
                    )
                    a_rattacher_regle = True
        entrees.append({
            "cle": cle,
            "type_local": type_local,
            "id_local": id_local,
            "role": role,
            "actif": bool(personne.get("actif", 1)),
            "statut": statut,
            "statut_base": statut_base,
            "motif": motif,
            "methode": methode,
            "annuaire_id": annuaire_id,
            "nb_candidats": len(ids_candidats),
            "candidats": ids_candidats,
            "source_nom": methode_nom,
            "classement": classement,
            "classe_par_regle": (classement or {}).get("action") if classement and not decision else "",
            "copie_secondaire": copie_secondaire,
            "a_rattacher_regle": a_rattacher_regle,
        })
    return {
        "schema": TABLE_SCHEMA_VERSION,
        "type": TABLE_TYPE,
        "annuaire_empreinte": empreinte_annuaire(fiches or []),
        "referentiels_empreinte": empreinte_referentiels(referentiels),
        "annuaire_actifs": sum(
            1 for f in fiches or [] if str(f.get("statut") or "actif") == "actif"
        ),
        "annuaire_archivees": sum(
            1 for f in fiches or [] if str(f.get("statut") or "") == "archive"
        ),
        "validee": bool(validee),
        "decisions_manuelles": decisions_propres,
        "compteurs": _compteurs(entrees),
        "entrees": entrees,
    }


def _bloc_compteurs(entrees):
    ignores = sum(1 for e in entrees if e["statut"] == "ignore")
    techniques = sum(1 for e in entrees if e["statut"] == "technique")
    bloc = {
        "total": len(entrees) - ignores - techniques,
        "rattaches": sum(1 for e in entrees if e["statut"] == "rattache"),
        "rattaches_auto": sum(
            1 for e in entrees
            if e["statut"] == "rattache" and e.get("methode") == "auto"
        ),
        "rattaches_manuel": sum(
            1 for e in entrees
            if e["statut"] == "rattache" and e.get("methode") == "manuel"
        ),
        "a_verifier": sum(1 for e in entrees if e["statut"] == "a_verifier"),
        "non_rattaches": sum(1 for e in entrees if e["statut"] == "non_rattache"),
    }
    if ignores:
        bloc["ignores"] = ignores
    if techniques:
        bloc["techniques"] = techniques
    return bloc


def _compteurs(entrees):
    referents = [e for e in entrees if e["type_local"] == "referent"]
    preparateurs = [e for e in entrees if e["type_local"] == "preparateur"]
    return {
        "total": _bloc_compteurs(entrees),
        "referents": _bloc_compteurs(referents),
        "preparateurs": _bloc_compteurs(preparateurs),
    }


def _contenu_stable(table):
    return {
        "schema": table.get("schema"),
        "type": table.get("type"),
        "annuaire_empreinte": table.get("annuaire_empreinte"),
        "referentiels_empreinte": table.get("referentiels_empreinte"),
        "decisions_manuelles": table.get("decisions_manuelles") or {},
        "entrees": table.get("entrees") or [],
    }


def regenerer_table(fiches, referentiels, table_existante=None, decisions=None):
    """Rejoue la table en conservant les décisions et la validation si le
    contenu produit reste strictement identique."""
    if decisions is None:
        decisions = (
            table_existante.get("decisions_manuelles") or {}
            if table_existante else {}
        )
    validee_avant = bool(table_existante and table_existante.get("validee"))
    nouvelle = construire_table(
        fiches, referentiels, decisions=decisions, validee=validee_avant
    )
    if table_existante is not None:
        identique = _contenu_stable(nouvelle) == _contenu_stable(table_existante)
        nouvelle["validee"] = bool(validee_avant and identique)
    return nouvelle


def definir_validation(table, validee, fiches=None, referentiels=None):
    """Active ou coupe le drapeau de validation sans toucher aux entrées."""
    if not isinstance(table, dict) or not isinstance(table.get("entrees"), list):
        raise CorrespondanceErreur("Table de correspondance absente ou invalide.")
    if validee:
        a_verifier = sum(
            1 for entree in table.get("entrees") or []
            if entree.get("statut") == "a_verifier"
        )
        if a_verifier:
            raise CorrespondanceErreur(
                f"Validation impossible : {a_verifier} cas restent à vérifier."
            )
        if fiches is None:
            raise CorrespondanceErreur(
                "Validation impossible : snapshot Annuaire absent. Chargez l'Annuaire d'abord."
            )
        if table.get("annuaire_empreinte") != empreinte_annuaire(fiches):
            raise CorrespondanceErreur(
                "Validation impossible : l'Annuaire a changé depuis la génération de la table. Régénérez-la d'abord."
            )
        if referentiels is not None:
            if table.get("referentiels_empreinte") != empreinte_referentiels(referentiels):
                raise CorrespondanceErreur(
                    "Validation impossible : les référentiels FabTrack ont changé depuis la génération de la table. Régénérez-la d'abord."
                )
    table["validee"] = bool(validee)
    return table


def serialiser_table(table):
    return json.dumps(table, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def ecrire_table(chemin, table):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    _ecrire_texte_atomique(chemin, serialiser_table(table))
    vider_cache()


def lire_table_chemin(chemin):
    chemin = Path(chemin)
    if not chemin.exists():
        return None
    try:
        table = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (OSError, TypeError, ValueError):
        raise CorrespondanceErreur("Table de correspondance illisible.") from None
    if not isinstance(table, dict) or table.get("type") != TABLE_TYPE:
        raise CorrespondanceErreur("Table de correspondance au format inconnu.")
    if not isinstance(table.get("entrees"), list):
        raise CorrespondanceErreur("Table de correspondance sans entrées.")
    return table


def _ecrire_texte_atomique(chemin, texte):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, temporaire = tempfile.mkstemp(
        prefix=f".{chemin.name}.", suffix=".tmp", dir=str(chemin.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fichier:
            fichier.write(texte)
        os.replace(temporaire, chemin)
    finally:
        if os.path.exists(temporaire):
            try:
                os.unlink(temporaire)
            except OSError:
                pass


def chemin_table(data_dir):
    return Path(data_dir) / TABLE_FILENAME


def chemin_snapshot(data_dir):
    return Path(data_dir) / SNAPSHOT_FILENAME


def _lire_cache_chemin(chemin, lecteur):
    chemin = Path(chemin)
    try:
        stat = chemin.stat()
    except OSError:
        return None
    cle = (str(chemin), stat.st_mtime_ns, stat.st_size)
    with _CACHE_LOCK:
        entree = _CACHE.get(str(chemin))
        if entree and entree[0] == cle:
            return entree[1]
    valeur = lecteur(chemin)
    with _CACHE_LOCK:
        # Une seule entrée par chemin : la mémoire reste bornée aux deux
        # fichiers locaux (table et snapshot).
        _CACHE[str(chemin)] = (cle, valeur)
    return valeur


def charger_table_chemin(chemin):
    return _lire_cache_chemin(chemin, lire_table_chemin)


def charger_snapshot_chemin(chemin):
    return _lire_cache_chemin(chemin, lire_snapshot_chemin)


def noms_courants(data_dir):
    """Noms Annuaire courants par identifiant de fiche (snapshot local)."""
    if not data_dir:
        return {}
    try:
        fiches = charger_snapshot_chemin(chemin_snapshot(data_dir)) or []
    except CorrespondanceErreur:
        return {}
    noms = {}
    for fiche in fiches:
        if not isinstance(fiche, dict):
            continue
        identifiant = str(fiche.get("id") or "").strip()
        if not identifiant:
            continue
        libelle = " ".join(
            partie for partie in (
                str(fiche.get("prenom") or "").strip(),
                str(fiche.get("nom") or "").strip(),
            ) if partie
        )
        if libelle:
            noms[identifiant] = libelle
    return noms


def ajouter_fichiers_a_archive(zf, data_dir):
    """Ajoute les fichiers locaux de correspondance à une archive .fabtrack."""
    dossier = Path(data_dir)
    for nom in (TABLE_FILENAME, SNAPSHOT_FILENAME):
        chemin = dossier / nom
        if chemin.is_file():
            zf.write(chemin, f"correspondance/{nom}")


def restaurer_fichiers_depuis_archive(zf, data_dir):
    """Restaure la correspondance de l'archive, ou retire l'ancienne si absente."""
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
    vider_cache()


# ── Résolution pour l'affichage et les consommations ──────────

def resoudre_personne(type_local, id_local, nom_local, role_local, fiches, table,
                      index=None):
    """Résout une personne locale vers ``h-XXXX``.

    Table validée : seule la table fait foi, jamais le nom.
    Table absente ou non validée : la table sert d'abord, puis un rattachement
    unique par nom reste le repli. Un cas à vérifier n'est jamais rattaché.
    """
    if id_local in (None, ""):
        return {"annuaire_id": None, "source": "aucune", "statut": "sans_identifiant"}
    cle = f"{type_local}:{id_local}"
    entree = None
    if isinstance(table, dict):
        for candidate in table.get("entrees") or []:
            if candidate.get("cle") == cle:
                entree = candidate
                break
    if entree and entree.get("statut") == "rattache" and entree.get("annuaire_id"):
        return {
            "annuaire_id": entree["annuaire_id"],
            "source": "table",
            "statut": "rattache",
            "motif": entree.get("motif") or "",
        }
    if table and table.get("validee"):
        return {
            "annuaire_id": None,
            "source": "table",
            "statut": entree.get("statut") if entree else "absent_table",
            "motif": entree.get("motif") if entree else "",
        }
    # Repli par nom uniquement tant que la table n'est pas validée.
    if not fiches or not str(nom_local or "").strip():
        return {
            "annuaire_id": None,
            "source": "aucune",
            "statut": entree.get("statut") if entree else "non_resolu",
            "motif": entree.get("motif") if entree else "",
        }
    if index is None:
        index = indexer_fiches(fiches)
    statut, motif, _, annuaire_id, _, _ = _classer_par_nom(
        nom_local, role_local, index
    )
    return {
        "annuaire_id": annuaire_id or None,
        "source": "nom",
        "statut": statut,
        "motif": motif,
    }


def _charger_etat_fichiers(data_dir):
    if not data_dir:
        return None, None
    try:
        table = charger_table_chemin(chemin_table(data_dir))
    except CorrespondanceErreur:
        # Une table locale corrompue ne doit jamais casser l'affichage des
        # consommations : on retombe sur le snapshot (repli par nom).
        logger.warning("Table de correspondance Annuaire illisible : repli sans table")
        table = None
    try:
        fiches = charger_snapshot_chemin(chemin_snapshot(data_dir))
    except CorrespondanceErreur:
        logger.warning("Snapshot Annuaire local illisible : enrichissement ignoré")
        fiches = None
    return table, fiches


def _noms_referents(ids, referent_nom):
    """Associe un nom à chaque identifiant, y compris pour le repli par nom
    des consommations multi-référents (``nom1 | nom2``)."""
    ids = list(ids or [])
    texte = str(referent_nom or "")
    if " | " in texte:
        morceaux = texte.split(" | ")
        if len(morceaux) == len(ids):
            return morceaux
        if len(ids) == 1:
            return [morceaux[0]]
        return [""] * len(ids)
    if len(ids) == 1:
        return [texte]
    return [""] * len(ids)


def enrichir_consommations(lignes, data_dir=None, detail=False):
    """Ajoute les identifiants Annuaire résolus aux lignes de consommation.

    Sans table ni snapshot local, la réponse reste strictement inchangée.
    Une table illisible est ignorée (repli par nom si un snapshot existe).
    """
    table, fiches = _charger_etat_fichiers(data_dir)
    if table is None and fiches is None:
        return lignes
    fiches = fiches or []
    index = indexer_fiches(fiches) if fiches else None
    for ligne in lignes:
        if not isinstance(ligne, dict):
            continue
        prep_nom = ligne.get("preparateur_nom") or ligne.get("nom_preparateur") or ""
        prep = resoudre_personne(
            "preparateur", ligne.get("preparateur_id"), prep_nom, "Préparateur",
            fiches, table, index=index,
        )
        ligne["preparateur_annuaire_id"] = prep.get("annuaire_id")
        ids = ligne.get("referent_ids")
        ids_explicites = ids is not None
        if not ids:
            ids = [ligne.get("referent_id")] if ligne.get("referent_id") not in (None, "") else []
        ref_nom = ligne.get("referent_nom") or ligne.get("nom_referent") or ""
        noms = _noms_referents(ids, ref_nom)
        humains = []
        for position, rid in enumerate(ids):
            res = resoudre_personne(
                "referent", rid, noms[position] if position < len(noms) else "",
                ligne.get("referent_categorie") or "", fiches, table, index=index,
            )
            humains.append(res.get("annuaire_id"))
        if detail:
            ligne["referent_annuaire_ids"] = humains
        if detail or ids_explicites:
            identifiant_principal = ligne.get("referent_id")
            if identifiant_principal in ids:
                position = ids.index(identifiant_principal)
                ligne["referent_annuaire_id"] = humains[position] if position < len(humains) else None
            else:
                ligne["referent_annuaire_id"] = humains[0] if humains else None
        else:
            ligne["referent_annuaire_id"] = humains[0] if humains else None
        if not ligne.get("referent_annuaire_id"):
            fiche_stable = str(ligne.get("referent_fiche_id") or "").strip()
            if not fiche_stable:
                fiches_ligne = ligne.get("referent_fiches")
                if isinstance(fiches_ligne, list):
                    fiche_stable = next(
                        (str(f or "").strip() for f in fiches_ligne if str(f or "").strip()),
                        "",
                    )
            if fiche_stable:
                ligne["referent_annuaire_id"] = fiche_stable
    return lignes


def rechercher_fiches(fiches, requete, limite=25):
    """Recherche des fiches par identifiant ou par nom local, sans jamais
    renvoyer le nom dans le résultat."""
    brut = str(requete or "").strip()
    if not brut:
        return []
    q_compact = _cle_compacte(brut)
    q_tokens = tokens_identite(brut)
    q_id = brut.casefold()
    resultats = []
    recherche_id = bool(_ID_ANNUAIRE_RE.match(q_id))
    for fiche in sorted(fiches or (), key=lambda f: str(f.get("id") or "")):
        if recherche_id:
            if fiche["id"].casefold().startswith(q_id):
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


# ── Libellés dépersonnalisés et rapport ───────────────────────

def decrire_candidat(fiche):
    morceaux = [
        str(fiche.get("id") or ""),
        str(fiche.get("type_libelle") or fiche.get("type_code") or "Type inconnu"),
    ]
    if str(fiche.get("statut") or "actif") == "archive":
        morceaux.append("archivée")
    if fiche.get("classe"):
        morceaux.append(f"classe {fiche['classe']}")
    if fiche.get("annee_naissance"):
        morceaux.append(f"année de naissance {fiche['annee_naissance']}")
    else:
        morceaux.append("date non renseignée")
    return " · ".join(morceaux)


def decrire_cas(entree, fiches_par_id):
    motif = entree.get("motif") or ""
    candidats = [
        fiches_par_id[aid] for aid in entree.get("candidats") or []
        if aid in fiches_par_id
    ]
    if motif == "homonymie":
        details = []
        types = {f.get("type_code") or "" for f in candidats}
        if len(types) > 1:
            details.append("types différents")
        classes = {normaliser_identite(f.get("classe")) for f in candidats if f.get("classe")}
        if len(classes) > 1:
            details.append("classes différentes")
        annees = {f.get("annee_naissance") for f in candidats if f.get("annee_naissance")}
        if len(annees) > 1:
            details.append("dates différentes")
        if not details:
            if any(not f.get("annee_naissance") or not f.get("classe") for f in candidats):
                details.append("attributs incomplets")
            else:
                details.append("aucun attribut distinctif")
        return (
            f"{len(candidats)} fiches Annuaire possibles "
            f"(même nom, {', '.join(details)})"
        )
    if motif == "role_divergent":
        fiche = candidats[0] if candidats else {}
        return (
            f"1 fiche Annuaire possible (rôle divergent : "
            f"{entree.get('role') or 'rôle inconnu'} → "
            f"{fiche.get('type_code') or 'type inconnu'})"
        )
    if motif == "nom_incomplet":
        return "Nom incomplet : rattachement automatique impossible"
    if motif == "absent_annuaire":
        return "Aucune fiche Annuaire avec ce nom"
    if motif == "nom_unique":
        return "Fiche unique"
    if motif == "decision_manuelle":
        return "Décision manuelle"
    if motif == "copie_secondaire":
        return "Copie secondaire — pas de lien automatique"
    if motif == "a_rattacher_regle":
        return "À rattacher (règle de tri)"
    if motif == "regle_a_confirmer":
        return "Candidat à confirmer (règle de tri)"
    if motif == "lien_auto_interdit":
        return "Lien automatique interdit par une règle de tri"
    if motif == "regle_ignorer":
        return "Ignoré par une règle de tri"
    if motif == "regle_classer_a_part":
        return "Classé à part (compte technique / test)"
    return motif or "Cas inconnu"


def generer_rapport_cas(table, fiches):
    """Rapport Markdown dépersonnalisé des cas restant à trancher."""
    fiches_par_id = {f["id"]: f for f in fiches or ()}
    compteurs = table.get("compteurs") or {}
    total = compteurs.get("total") or {}
    cas = [
        e for e in table.get("entrees") or []
        if e.get("statut") == "a_verifier"
    ]
    cas.sort(key=lambda e: (
        _ORDRE_TYPES_LOCAUX.get(e.get("type_local"), 9),
        _id_local_trie(e.get("id_local")),
    ))
    lignes = [
        "# Correspondance FabTrack → Annuaire : cas à trancher",
        "",
        "Document dépersonnalisé : aucun nom réel. Les identifiants `h-XXXX`",
        "renvoient aux fiches de l'Annuaire FabHome ; les identifiants locaux",
        "renvoient aux référents et préparateurs FabTrack.",
        "",
        "## Résumé",
        "",
        f"- Total : {total.get('total', 0)} personnes locales — "
        f"{total.get('rattaches', 0)} rattachées, "
        f"{total.get('a_verifier', 0)} à vérifier, "
        f"{total.get('non_rattaches', 0)} non rattachées.",
        f"- Référents : {compteurs.get('referents', {}).get('rattaches', 0)} rattachés, "
        f"{compteurs.get('referents', {}).get('a_verifier', 0)} à vérifier, "
        f"{compteurs.get('referents', {}).get('non_rattaches', 0)} non rattachés.",
        f"- Préparateurs : {compteurs.get('preparateurs', {}).get('rattaches', 0)} rattachés, "
        f"{compteurs.get('preparateurs', {}).get('a_verifier', 0)} à vérifier, "
        f"{compteurs.get('preparateurs', {}).get('non_rattaches', 0)} non rattachés.",
        "",
        "## Cas à vérifier",
        "",
    ]
    if not cas:
        lignes.append("Aucun cas à vérifier.")
    else:
        lignes.extend([
            "| Cas | Rôle | Nb candidats | Libellé court | Fiches Annuaire possibles (sans nom) |",
            "|---|---|---:|---|---|",
        ])
        for entree in cas:
            type_local = "Référent" if entree.get("type_local") == "referent" else "Préparateur"
            cle_lisible = f"{type_local} #{entree.get('id_local')}"
            candidats = [
                fiches_par_id[aid] for aid in entree.get("candidats") or []
                if aid in fiches_par_id
            ]
            libelles = " ; ".join(decrire_candidat(f) for f in candidats) or "—"
            lignes.append(
                f"| {cle_lisible} | {entree.get('role') or ''} | "
                f"{entree.get('nb_candidats', len(candidats))} | "
                f"{decrire_cas(entree, fiches_par_id)} | {libelles} |"
            )
    non_rattaches = [
        e for e in table.get("entrees") or []
        if e.get("statut") == "non_rattache"
    ]
    motifs = Counter(e.get("motif") or "inconnu" for e in non_rattaches)
    lignes.extend([
        "",
        "## Non rattachés (hors décisions)",
        "",
        f"- Total : {len(non_rattaches)} personnes locales.",
        f"- Absentes de l'Annuaire : {motifs.get('absent_annuaire', 0)}.",
        f"- Nom incomplet : {motifs.get('nom_incomplet', 0)}.",
        "",
        "## Utilisation",
        "",
        "1. Ouvrir FabTrack > Correspondance.",
        "2. Charger le snapshot Annuaire si ce n'est pas déjà fait.",
        "3. Pour chaque cas ci-dessus, choisir la fiche `h-XXXX` puis enregistrer la décision.",
        "4. Régénérer la table, puis la valider quand il ne reste aucun cas à vérifier.",
        "",
        "Tant que la table n'est pas validée, le rapprochement par nom reste le repli.",
        "Une fois validée, seule la table fait foi.",
        "",
    ])
    return "\n".join(lignes)


def _classement_fiche(fiche, annuaire_id=""):
    return _classement_depuis_fiche(fiche, annuaire_id)


def indicateur_rattachement(statut, annuaire_id="", fiche=None, motif="",
                            fiche_connue=True, classement=None):
    """Pastille unique de rattachement (mêmes états et mots que PretGo).

    ✅ ``relie`` : lien vers une fiche active.
    🟡 ``a_confirmer`` : candidat, homonymie, rôle divergent, archive ou
       fiche non vérifiable.
    ❌ ``sans_fiche`` : aucun rattachement possible.
    États ajoutés par les règles de tri : ⏭️ ``ignore``, 🧪 ``technique``,
    👥 copie secondaire, 🟠 ``ambigu`` (lien auto interdit), 🏷️ à rattacher.
    """
    aid = str(annuaire_id or "")
    if classement is None:
        classement = _classement_fiche(fiche, aid)
    base = {
        "annuaire_id": aid,
        "est_archive": False,
    }
    if classement:
        base.update({
            "regle_id": classement.get("regle_id"),
            "regle_nom": classement.get("regle_nom"),
            "regle_action": classement.get("action"),
            "regle_action_libelle": classement.get("action_libelle"),
        })

    def sortie(**kwargs):
        ind = dict(base, **kwargs)
        if classement and classement.get("regle_nom"):
            suffixe = " — Règle : " + classement["regle_nom"]
            ind["titre"] = (ind.get("titre") or "") + suffixe
            ind["detail"] = (ind.get("detail") or "") + suffixe
        return ind

    if statut == "ignore":
        detail = "Ignoré par une règle de tri — hors compteurs"
        return sortie(etat="ignore", emoji="⏭️", libelle="Ignoré",
                      detail=detail, titre=detail)
    if statut == "technique":
        detail = "Compte technique / test — hors compteurs personnes"
        return sortie(etat="technique", emoji="🧪", libelle="Classé à part",
                      detail=detail, titre=detail)
    if motif == "a_rattacher_regle":
        detail = "À rattacher — aucune fiche créée"
        return sortie(etat="sans_fiche", emoji="🏷️", libelle="À rattacher",
                      detail=detail, titre=detail)
    if motif == "copie_secondaire":
        detail = "Copie secondaire — lien automatique interdit"
        return sortie(etat="a_confirmer", emoji="👥",
                      libelle="Copie secondaire", detail=detail, titre=detail)
    if motif == "lien_auto_interdit":
        detail = "Lien automatique interdit — à confirmer manuellement"
        return sortie(etat="ambigu", emoji="🟠", libelle="Ambiguë",
                      detail=detail, titre=detail)
    if motif == "regle_a_confirmer":
        detail = "Candidat trouvé — à confirmer (règle de tri)"
        return sortie(etat="a_confirmer", emoji="🟡", libelle="À confirmer",
                      detail=detail, titre=detail)
    if statut == "rattache" and aid:
        if fiche is None:
            detail = "Lien à confirmer — Annuaire non chargé"
            return sortie(etat="a_confirmer", emoji="🟡",
                          libelle="À confirmer", detail=detail, titre=detail)
        est_archive = str(fiche.get("statut") or "actif") == "archive"
        base["est_archive"] = est_archive
        if est_archive:
            detail = "Fiche archivée — à confirmer"
            return sortie(etat="a_confirmer", emoji="🟡",
                          libelle="À confirmer", detail=detail, titre=detail)
        return sortie(etat="relie", emoji="✅", libelle="Relié",
                      detail=f"Fiche active {aid}",
                      titre=f"Relié à la fiche active {aid}")
    if statut == "a_verifier":
        if motif == "homonymie":
            detail = "Plusieurs candidats — à confirmer"
        elif motif == "role_divergent":
            detail = "Rôle divergent — à confirmer"
        else:
            detail = "Candidat trouvé — à confirmer"
        return sortie(etat="a_confirmer", emoji="🟡",
                      libelle="À confirmer", detail=detail, titre=detail)
    if not fiche_connue:
        detail = "Annuaire non chargé — aucun rattachement"
    else:
        detail = "Aucun rattachement possible"
    return sortie(etat="sans_fiche", emoji="❌", libelle="Sans fiche",
                  detail=detail, titre=detail + " — à rattacher")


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
        headers={"Accept": "application/json", "X-FabSuite-Token": jeton},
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


def recuperer_classements_fabhome(base_url=None, jeton=None, timeout=1,
                                  env=None, forcer=False):
    """Lit les classements appliqués côté FabHome (lecture seule).

    Renvoie un dict (éventuellement vide quand aucune règle n'est appliquée)
    si la lecture a réussi, ou ``None`` si FabHome n'est pas configuré ou
    injoignable : l'appelant conserve alors les champs tri du snapshot. Un
    échec réseau est mis en cache 5 s pour ne pas ralentir les pastilles ni
    le healthcheck ; ``forcer=True`` réessaie immédiatement.
    """
    env = os.environ if env is None else env
    jeton = str(jeton if jeton is not None else env.get("PRETGO_API_TOKEN") or "").strip()
    if not jeton:
        return None
    if base_url:
        candidats = [str(base_url).strip().rstrip("/")]
    else:
        candidats = []
        explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
        if explicite:
            candidats.append(explicite)
        port = str(env.get("FABHOME_PORT") or "").strip()
        dans_docker = os.path.exists("/.dockerenv")
        if port and dans_docker:
            candidats.append(f"http://host.docker.internal:{port}")
            candidats.append(f"http://127.0.0.1:{port}")
        ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
        if ip_locale and port:
            candidats.append(f"http://{ip_locale}:{port}")
        if port and not dans_docker:
            candidats.append(f"http://127.0.0.1:{port}")
        fallback = adresse_fabhome(env)
        if fallback:
            candidats.append(fallback)
        # Garde l'ordre et supprime les doublons.
        vus = set()
        propres = []
        for c in candidats:
            if c and c not in vus:
                vus.add(c)
                propres.append(c)
        candidats = propres
    if not candidats:
        return None
    cle_cache = (tuple(candidats), jeton)
    maintenant = time.monotonic()
    cache = _CLASSEMENTS_CACHE.get(cle_cache)
    if not forcer and cache and maintenant - cache[0] < _CACHE_CLASSEMENTS_SECONDES:
        return cache[1]
    echec = _CLASSEMENTS_ECHEC_CACHE.get(cle_cache)
    if not forcer and echec and maintenant - echec < _CACHE_ECHEC_CLASSEMENTS_SECONDES:
        return None
    for adresse in candidats:
        try:
            classements = _lire_classements_fabhome_url(adresse, jeton, timeout)
        except Exception:
            continue
        _CLASSEMENTS_CACHE[cle_cache] = (maintenant, classements)
        _CLASSEMENTS_ECHEC_CACHE.pop(cle_cache, None)
        return classements
    _CLASSEMENTS_ECHEC_CACHE[cle_cache] = maintenant
    return None


def appliquer_classements_aux_fiches(fiches, classements):
    """Copie les fiches avec les seuls classements FabHome fournis.

    Les anciens champs ``tri_*`` du snapshot sont remplacés : quand une règle
    est désactivée ou supprimée, le classement disparaît donc immédiatement.
    """
    if classements is None:
        return [dict(f) for f in fiches or ()]
    out = []
    for fiche in fiches or ():
        copie = dict(fiche)
        copie["tri_action"] = ""
        copie["tri_action_libelle"] = ""
        copie["tri_regle_id"] = None
        copie["tri_regle_nom"] = ""
        cl = classements.get("fiche:" + str(fiche.get("id") or ""))
        if cl:
            copie["tri_action"] = cl.get("action") or ""
            copie["tri_action_libelle"] = cl.get("action_libelle") or ""
            copie["tri_regle_id"] = cl.get("regle_id")
            copie["tri_regle_nom"] = cl.get("regle_nom") or ""
        out.append(copie)
    return out


def preparateurs_pour_fiche(fiche_id, referentiels, data_dir, classements=None,
                             fiches_secours=None):
    """Préparateurs actifs reliés à une fiche Annuaire (même lien que la pastille).

    Utilise la table de correspondance et le snapshot locaux quand ils existent.
    Sans table ni snapshot, les fiches fournies par ``fiches_secours`` (lues dans
    l'Annuaire) servent au calcul en mémoire avec les mêmes règles de
    rapprochement que les pastilles. Ne modifie ni les fichiers ni la base.
    """
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return []
    referentiels = referentiels or {}
    try:
        table, fiches = _charger_etat_fichiers(data_dir)
    except Exception:
        logger.exception("Lecture des fichiers de correspondance impossible")
        table, fiches = None, None
    if fiches is None and fiches_secours:
        try:
            fiches, _ = normaliser_fiches(fiches_secours)
        except Exception:
            fiches = None
    fiches_eff = fiches
    if fiches_eff and classements is not None:
        fiches_eff = appliquer_classements_aux_fiches(fiches_eff, classements)
    entrees_par_cle = {}
    if isinstance(table, dict) and table.get("entrees"):
        if fiches_eff:
            try:
                table_eff = construire_table(
                    fiches_eff, referentiels,
                    decisions=table.get("decisions_manuelles") or {},
                    validee=bool(table.get("validee")),
                )
                entrees_par_cle = {
                    e.get("cle"): e
                    for e in table_eff.get("entrees") or []
                    if isinstance(e, dict)
                }
            except Exception:
                logger.exception("Calcul mémoire des liens de correspondance impossible")
        if not entrees_par_cle:
            entrees_par_cle = {
                e.get("cle"): e
                for e in table.get("entrees") or []
                if isinstance(e, dict)
            }
    elif fiches_eff:
        try:
            calculee = construire_table(fiches_eff, referentiels)
            entrees_par_cle = {
                e.get("cle"): e
                for e in calculee.get("entrees") or []
                if isinstance(e, dict)
            }
        except Exception:
            logger.exception("Calcul mémoire des liens de correspondance impossible")
    resultats = []
    for personne in referentiels.get("preparateurs") or []:
        if not bool(personne.get("actif", 1)):
            continue
        entree = entrees_par_cle.get(f"preparateur:{personne.get('id')}") or {}
        if (
            entree.get("statut") == "rattache"
            and str(entree.get("annuaire_id") or "") == fiche_id
        ):
            resultats.append({
                "id": personne.get("id"),
                "nom": str(personne.get("nom") or ""),
            })
    return resultats


def preparateurs_par_fiche(referentiels, data_dir, classements=None,
                           fiches_secours=None):
    """Préparateurs actifs reliés à chaque fiche, calculés une seule fois.

    Même logique que ``preparateurs_pour_fiche``, mais la table de
    correspondance n'est construite qu'une fois pour toutes les fiches :
    indispensable quand la liste couvre tout l'Annuaire. Lecture seule.
    """
    referentiels = referentiels or {}
    try:
        table, fiches = _charger_etat_fichiers(data_dir)
    except Exception:
        logger.exception("Lecture des fichiers de correspondance impossible")
        table, fiches = None, None
    if fiches is None and fiches_secours:
        try:
            fiches, _ = normaliser_fiches(fiches_secours)
        except Exception:
            fiches = None
    fiches_eff = fiches
    if fiches_eff and classements is not None:
        fiches_eff = appliquer_classements_aux_fiches(fiches_eff, classements)
    entrees_par_cle = {}
    if isinstance(table, dict) and table.get("entrees"):
        if fiches_eff:
            try:
                table_eff = construire_table(
                    fiches_eff, referentiels,
                    decisions=table.get("decisions_manuelles") or {},
                    validee=bool(table.get("validee")),
                )
                entrees_par_cle = {
                    e.get("cle"): e
                    for e in table_eff.get("entrees") or []
                    if isinstance(e, dict)
                }
            except Exception:
                logger.exception(
                    "Calcul mémoire des liens de correspondance impossible"
                )
        if not entrees_par_cle:
            entrees_par_cle = {
                e.get("cle"): e
                for e in table.get("entrees") or []
                if isinstance(e, dict)
            }
    elif fiches_eff:
        try:
            calculee = construire_table(fiches_eff, referentiels)
            entrees_par_cle = {
                e.get("cle"): e
                for e in calculee.get("entrees") or []
                if isinstance(e, dict)
            }
        except Exception:
            logger.exception("Calcul mémoire des liens de correspondance impossible")
    resultats = {}
    for personne in referentiels.get("preparateurs") or []:
        if not bool(personne.get("actif", 1)):
            continue
        entree = entrees_par_cle.get(f"preparateur:{personne.get('id')}") or {}
        if entree.get("statut") == "rattache":
            fiche_id = str(entree.get("annuaire_id") or "").strip()
            if fiche_id:
                resultats.setdefault(fiche_id, []).append({
                    "id": personne.get("id"),
                    "nom": str(personne.get("nom") or ""),
                })
    return resultats


def indicateurs_rattachement(referentiels, data_dir, classements=None):
    """Pastilles de rattachement pour les référents et préparateurs actifs.

    Lecture seule. Utilise la table locale si elle existe ; sinon calcule le
    rattachement en mémoire depuis le snapshot, sans rien écrire. Applique
    les classements des règles actives quand ils sont disponibles.
    """
    referentiels = referentiels or {}
    try:
        table, fiches = _charger_etat_fichiers(data_dir)
    except Exception:
        logger.exception("Lecture des fichiers de correspondance impossible")
        table, fiches = None, None
    if classements is None:
        classements = recuperer_classements_fabhome()
    fiches_eff = fiches
    if fiches and classements is not None:
        fiches_eff = appliquer_classements_aux_fiches(fiches, classements)
    fiches_par_id = {f["id"]: f for f in fiches_eff or [] if f.get("id")}
    index = indexer_fiches(fiches_eff) if fiches_eff else None
    entrees_par_cle = {}
    if isinstance(table, dict) and table.get("entrees"):
        if fiches and classements is not None:
            try:
                table = construire_table(
                    fiches_eff, referentiels,
                    decisions=table.get("decisions_manuelles") or {},
                    validee=bool(table.get("validee")),
                )
            except Exception:
                logger.exception("Calcul mémoire des pastilles impossible")
        entrees_par_cle = {
            e.get("cle"): e for e in table["entrees"] if isinstance(e, dict)
        }
    elif fiches_eff:
        try:
            calculee = construire_table(fiches_eff, referentiels)
            entrees_par_cle = {
                e.get("cle"): e for e in calculee["entrees"]
            }
        except Exception:
            logger.exception("Calcul mémoire des pastilles de rattachement impossible")
            entrees_par_cle = {}
    resultat = {}
    for type_local, items in (
        ("referent", referentiels.get("referents") or []),
        ("preparateur", referentiels.get("preparateurs") or []),
    ):
        for personne in items:
            identifiant = personne.get("id")
            if identifiant is None:
                continue
            cle = f"{type_local}:{identifiant}"
            entree = entrees_par_cle.get(cle)
            if entree:
                statut = str(entree.get("statut") or "")
                aid = str(entree.get("annuaire_id") or "")
                fiche = fiches_par_id.get(aid) if aid else None
                ind = indicateur_rattachement(
                    statut, aid, fiche=fiche,
                    motif=str(entree.get("motif") or ""),
                    fiche_connue=fiches is not None,
                    classement=entree.get("classement"),
                )
            else:
                statut, aid, motif = "non_rattache", "", ""
                fiche = None
                table_non_validee = not (
                    isinstance(table, dict) and table.get("validee")
                )
                if fiches_eff and table_non_validee:
                    role = (
                        "Préparateur" if type_local == "preparateur"
                        else str(personne.get("categorie") or "")
                    )
                    try:
                        res = resoudre_personne(
                            type_local, identifiant,
                            str(personne.get("nom") or ""), role,
                            fiches_eff, table, index=index,
                        )
                        statut = str(res.get("statut") or "")
                        aid = str(res.get("annuaire_id") or "")
                        motif = str(res.get("motif") or "")
                        if statut == "sans_identifiant":
                            statut = "non_rattache"
                        fiche = fiches_par_id.get(aid) if aid else None
                    except Exception:
                        logger.exception(
                            "Repli par nom impossible pour la pastille %s", cle
                        )
                ind = indicateur_rattachement(
                    statut, aid, fiche=fiche, motif=motif,
                    fiche_connue=fiches is not None,
                )
            ind = dict(ind)
            ind["cle"] = cle
            ind["actif"] = bool(personne.get("actif", 1))
            resultat[cle] = ind
    return resultat


def adresse_fabhome(env=None, dans_docker=None):
    """Adresse de FabHome pour ouvrir une fiche de l'Annuaire depuis FabTrack."""
    env = os.environ if env is None else env
    if dans_docker is None:
        dans_docker = os.path.exists("/.dockerenv")
    explicite = str(env.get("FABHOME_URL") or "").strip().rstrip("/")
    if explicite:
        return explicite
    redirect = str(env.get("FABHOME_OIDC_REDIRECT_URL") or "").strip()
    if redirect:
        morceaux = urlsplit(redirect)
        if morceaux.scheme in ("http", "https") and morceaux.netloc:
            return f"{morceaux.scheme}://{morceaux.netloc}"
    ip_locale = str(env.get("FABSUITE_LOCAL_IP") or "").strip()
    port = str(env.get("FABHOME_PORT") or "").strip()
    if ip_locale and port:
        return f"http://{ip_locale}:{port}"
    if port:
        hote = "host.docker.internal" if dans_docker else "127.0.0.1"
        return f"http://{hote}:{port}"
    try:
        from fabsuite_core import adresses as fs_adresses
        url = fs_adresses.url_app("fabhome")
        if url:
            return url.rstrip("/")
    except Exception:
        pass
    return ""


# ── CLI (production de la table et du rapport, sans écriture en base) ──

def _resume_console(table):
    compteurs = table.get("compteurs") or {}
    blocs = []
    for nom in ("total", "referents", "preparateurs"):
        bloc = compteurs.get(nom) or {}
        blocs.append(
            f"{nom}={bloc.get('total', 0)} "
            f"rattaches={bloc.get('rattaches', 0)} "
            f"a_verifier={bloc.get('a_verifier', 0)} "
            f"non_rattaches={bloc.get('non_rattaches', 0)}"
        )
    return " | ".join(blocs)


def main(argv=None):
    parseur = argparse.ArgumentParser(
        description="Construit la table de correspondance FabTrack → Annuaire sans modifier les bases."
    )
    parseur.add_argument("--fabtrack-db", required=True, help="Copie SQLite FabTrack (lecture seule)")
    source = parseur.add_mutually_exclusive_group(required=True)
    source.add_argument("--annuaire", help="Fichier Annuaire JSON ou CSV")
    source.add_argument("--annuaire-db", help="Copie SQLite FabHome (lecture seule)")
    parseur.add_argument("--table", required=True, help="Fichier JSON de correspondance à écrire")
    parseur.add_argument("--rapport", help="Rapport Markdown des cas à trancher")
    parseur.add_argument("--snapshot", help="Enregistre le snapshot Annuaire local (facultatif)")
    args = parseur.parse_args(argv)

    try:
        if args.annuaire_db:
            fiches, _ = lire_annuaire_depuis_db(args.annuaire_db)
        else:
            fiches, _ = lire_annuaire_fichier(args.annuaire)
        referentiels = lire_referentiels_depuis_db(args.fabtrack_db)
        table_p = Path(args.table)
        existante = lire_table_chemin(table_p)
        table = regenerer_table(fiches, referentiels, existante)
        if args.snapshot:
            ecrire_snapshot(args.snapshot, fiches)
        ecrire_table(table_p, table)
        if args.rapport:
            Path(args.rapport).write_text(
                generer_rapport_cas(table, fiches), encoding="utf-8"
            )
    except CorrespondanceErreur as erreur:
        print(f"Erreur : {erreur}", file=sys.stderr)
        return 1
    print(_resume_console(table))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
