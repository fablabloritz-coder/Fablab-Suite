"""Personnes proposées dans FabTrack : fiches de l'Annuaire, jamais de comptes génériques.

Les listes de personnes (utilisateur actif provisoire, préparateurs
supplémentaires, étape de mission, poste de comptoir) viennent de l'Annuaire
FabHome en lecture seule. Chaque personne garde son identifiant stable de
fiche (``h-XXXX``) et, quand la correspondance existante le permet, le
préparateur FabTrack relié.

Les comptes génériques non nominatifs (``Professeur``, ``Eleve``,
``EDUCATEUR SPORTIF``, ``FABLAB Test``…) restent dans les données et les
écrans de gestion, mais ne sont jamais proposés dans les listes de choix.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata

import correspondance_annuaire as corr
import models
import utilisateur_actif
from fabsuite_core import annuaire_champs as champs_lies
from fabsuite_core.identity import initiales
from fabsuite_core.profile import couleur_pastille

logger = logging.getLogger(__name__)

# Mots ou libellés entiers qui désignent un rôle ou un compte de test, pas une
# personne. La comparaison se fait sur le texte entier normalisé : un vrai nom
# qui contient « prof » (par exemple « LEFEVRE ») n'est jamais masqué.
_GENERIQUES = {
    "prof",
    "professeur",
    "professeurs",
    "eleve",
    "eleves",
    "preparateur",
    "preparateurs",
    "educateur sportif",
    "assistant education",
    "assistant d education",
    "education assistant",
    "fablab test",
    "test fablab",
    "test",
    "demo",
    "admin",
    "administrateur",
    "utilisateur",
    "compte",
    "agent",
    "technicien",
    "enseignant",
    "personnel",
}
_MOTIF_PREPARATEUR_LETTRE = re.compile(r"^preparateur [a-z]$")

_CACHE_LOCK = threading.Lock()
_CACHE = {}
_CACHE_SECONDES = 30


def normaliser_texte(valeur) -> str:
    texte = unicodedata.normalize("NFKD", str(valeur or ""))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", texte.casefold()))


def est_generique(nom, prenom="", libelle="") -> bool:
    """Vrai pour un compte générique non nominatif (rôle, test, démo)."""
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


def _libelle(nom, prenom) -> str:
    nom = str(nom or "").strip()
    prenom = str(prenom or "").strip()
    return " ".join(part for part in (prenom, nom) if part).strip()


def _referentiels_fabtrack():
    db = models.get_db()
    try:
        return corr.lire_referentiels_fabtrack(db)
    finally:
        db.close()


def _entree(fiche, preparateur_id="", preparateur_nom="") -> dict:
    fiche_id = str(fiche.get("id") or "").strip()
    nom = str(fiche.get("nom") or "").strip()
    prenom = str(fiche.get("prenom") or "").strip()
    libelle = _libelle(nom, prenom)
    return {
        "key": f"fiche:{fiche_id}",
        "fiche_id": fiche_id,
        "id": fiche_id,
        "nom": libelle,
        "libelle": libelle,
        "nom_famille": nom,
        "prenom": prenom,
        "type_code": str(fiche.get("type_code") or "").strip(),
        "type_libelle": str(fiche.get("type_libelle") or "").strip(),
        "profil_code": str(fiche.get("profil_code") or "").strip(),
        "classe": str(fiche.get("classe") or "").strip(),
        "preparateur_id": int(preparateur_id) if str(preparateur_id).isdigit() else "",
        "preparateur_nom": str(preparateur_nom or ""),
        "initiales": initiales(libelle),
        "couleur": couleur_pastille(fiche_id),
    }


def _construire_fiches(humains, env=None, forcer=False, tous_types=False):
    candidates = []
    for fiche in humains or ():
        if not isinstance(fiche, dict):
            continue
        fiche_id = str(fiche.get("id") or "").strip()
        if not fiche_id:
            continue
        statut = str(fiche.get("statut") or "actif").strip().casefold()
        if statut != "actif":
            continue
        type_code = str(fiche.get("type_code") or "").strip().casefold()
        if not tous_types and type_code not in ("preparateur", "préparateur"):
            continue
        nom = str(fiche.get("nom") or "").strip()
        prenom = str(fiche.get("prenom") or "").strip()
        if est_generique(nom, prenom):
            continue
        candidates.append(fiche)

    try:
        referentiels = _referentiels_fabtrack()
    except Exception:
        logger.exception("Lecture des préparateurs FabTrack impossible")
        referentiels = {"preparateurs": [], "referents": []}
    classements = corr.recuperer_classements_fabhome(env=env, forcer=forcer)
    try:
        liens_par_fiche = corr.preparateurs_par_fiche(
            referentiels, models.DATA_DIR,
            classements=classements, fiches_secours=humains,
        )
    except Exception:
        logger.exception("Calcul des liens préparateurs impossible")
        liens_par_fiche = {}
    entrees = []
    for fiche in candidates:
        fiche_id = str(fiche.get("id") or "").strip()
        prepares = liens_par_fiche.get(fiche_id, [])
        if len(prepares) == 1:
            prep = prepares[0]
            entrees.append(_entree(fiche, prep.get("id"), prep.get("nom")))
        else:
            entrees.append(_entree(fiche))
    entrees.sort(key=lambda item: normaliser_texte(item["libelle"]))
    return entrees


def fiches_preparateurs(env=None, forcer=False, humains=None):
    """Fiches actives de rôle Préparateur, hors comptes génériques.

    Renvoie ``None`` si l'Annuaire n'est pas configuré ou injoignable : les
    appelants retombent alors sur les préparateurs locaux non génériques.
    """
    if humains is not None:
        return _construire_fiches(humains, env=env, forcer=forcer)

    env = os.environ if env is None else env
    base = corr.adresse_fabhome(env)
    jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
    cle = ("preparateurs", str(models.DATA_DIR), base, jeton)
    maintenant = time.monotonic()
    with _CACHE_LOCK:
        cache = _CACHE.get(cle)
        if not forcer and cache and maintenant - cache[0] < _CACHE_SECONDES:
            return cache[1]

    humains = utilisateur_actif.lire_humains_fabhome(env=env, forcer=forcer)
    if humains is None:
        return None
    fiches = _construire_fiches(humains, env=env, forcer=forcer)
    with _CACHE_LOCK:
        _CACHE[cle] = (maintenant, fiches)
    return fiches


def fiches_annuaire(env=None, forcer=False, humains=None):
    """Toutes les fiches actives de l'Annuaire, hors comptes génériques.

    Sert à la liste « + ajouter un préparateur » : élèves, enseignants,
    personnels et préparateurs. Le lien local FabTrack est joint quand la
    correspondance existante le donne ; sinon la fiche reste utilisable avec
    son seul identifiant stable. Renvoie ``None`` si l'Annuaire est
    injoignable.
    """
    if humains is not None:
        return _construire_fiches(
            humains, env=env, forcer=forcer, tous_types=True
        )
    env = os.environ if env is None else env
    base = corr.adresse_fabhome(env)
    jeton = str(env.get("PRETGO_API_TOKEN") or "").strip()
    cle = ("annuaire", str(models.DATA_DIR), base, jeton)
    maintenant = time.monotonic()
    with _CACHE_LOCK:
        cache = _CACHE.get(cle)
        if not forcer and cache and maintenant - cache[0] < _CACHE_SECONDES:
            return cache[1]

    humains = utilisateur_actif.lire_humains_fabhome(env=env, forcer=forcer)
    if humains is None:
        return None
    fiches = _construire_fiches(
        humains, env=env, forcer=forcer, tous_types=True
    )
    with _CACHE_LOCK:
        _CACHE[cle] = (maintenant, fiches)
    return fiches


def rechercher(fiches, q, limite=40):
    """Filtre les fiches par nom, prénom ou classe (recherche simple)."""
    jetons = normaliser_texte(q).split()
    resultats = []
    for fiche in fiches or ():
        cle = normaliser_texte(
            " ".join(
                str(fiche.get(k) or "")
                for k in ("libelle", "nom", "classe")
            )
        )
        if all(jeton in cle for jeton in jetons):
            resultats.append(fiche)
        if limite and len(resultats) >= limite:
            break
    return resultats


def resoudre_fiche(fiche_id, env=None, forcer=False, humains=None):
    """Fiche active non générique pour cet identifiant stable, ou ``None``."""
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return None
    fiches = fiches_preparateurs(env=env, forcer=forcer, humains=humains)
    if not fiches:
        return None
    for fiche in fiches:
        if fiche.get("fiche_id") == fiche_id:
            return fiche
    return None


def _choix_local(preparateur_id, nom):
    nom = str(nom or "").strip()
    return {
        "key": f"preparateur:{preparateur_id}",
        "fiche_id": "",
        "id": "",
        "nom": nom,
        "libelle": nom,
        "nom_famille": nom,
        "prenom": "",
        "type_code": "preparateur",
        "type_libelle": "Préparateur",
        "classe": "",
        "preparateur_id": int(preparateur_id),
        "preparateur_nom": nom,
        "initiales": initiales(nom),
        "couleur": couleur_pastille(f"preparateur:{preparateur_id}"),
        "local": True,
    }


def annuaire_disponible(env=None, forcer=False, humains=None):
    """Vrai quand l'Annuaire FabHome répond (même sans aucune fiche active)."""
    return fiches_annuaire(env=env, forcer=forcer, humains=humains) is not None


def preparateurs_fiche_par_local(db=None):
    """Associe chaque préparateur local à sa fiche stable de l'Annuaire.

    Lit la table de correspondance validée/écrite par l'écran dédié. Les
    comptes sans fiche (génériques ou non rapprochés) restent absents.
    """
    try:
        table = corr.charger_table_chemin(corr.chemin_table(models.DATA_DIR))
    except Exception:
        return {}
    if not isinstance(table, dict):
        return {}
    mapping = {}
    for entree in table.get("entrees") or ():
        if entree.get("type_local") != "preparateur":
            continue
        fiche_id = str(entree.get("annuaire_id") or "").strip()
        if not fiche_id or entree.get("statut") != "rattache":
            continue
        try:
            mapping[int(entree.get("id_local"))] = fiche_id
        except (TypeError, ValueError):
            continue
    return mapping


def preparateurs_locaux_pour_fiche(fiche_id, db=None):
    """Identifiants locaux historiques rattachés à cette fiche stable."""
    fiche_id = str(fiche_id or "").strip()
    if not fiche_id:
        return []
    return sorted(
        local_id for local_id, fid in preparateurs_fiche_par_local(db).items()
        if fid == fiche_id
    )


def fiche_pour_preparateur_local(preparateur_id, db=None):
    """Fiche stable d'un préparateur local, ou chaîne vide."""
    try:
        return preparateurs_fiche_par_local(db).get(int(preparateur_id), "")
    except (TypeError, ValueError):
        return ""


def _choix_locaux(db=None):
    """Repli local historique, conservé seulement pour compatibilité interne."""
    propre = db is None
    conn = models.get_db() if propre else db
    try:
        lignes = conn.execute(
            "SELECT id, nom FROM preparateurs WHERE actif = 1 ORDER BY nom"
        ).fetchall()
    except Exception:
        logger.exception("Lecture des préparateurs locaux impossible")
        lignes = []
    finally:
        if propre:
            conn.close()
    choix = []
    for ligne in lignes:
        nom = ligne["nom"] if "nom" in ligne.keys() else ligne[1]
        identifiant = ligne["id"] if "id" in ligne.keys() else ligne[0]
        if est_generique(nom):
            continue
        choix.append(_choix_local(identifiant, nom))
    choix.sort(key=lambda item: normaliser_texte(item["libelle"]))
    return choix


def choix_personnes(db=None, env=None, forcer=False, humains=None):
    """Liste unifiée pour les sélecteurs de personne.

    Annuaire quand il répond (fiches de rôle Préparateur non génériques
    uniquement). Si l'Annuaire est indisponible, la liste est vide : aucun
    repli local silencieux ; l'interface affiche le mode dégradé.
    """
    fiches = fiches_preparateurs(env=env, forcer=forcer, humains=humains)
    if fiches is None:
        return []
    return fiches


def url_ajout_fiche(env=None):
    """Adresse FabHome de l'écran d'ajout d'une fiche Annuaire."""
    base = corr.adresse_fabhome(env)
    if not base:
        return ""
    return base.rstrip("/") + "/annuaire/ajouter"


def regle_referents(env=None, forcer=False):
    """Règle ``fabtrack.referents`` lue dans FabHome, avec repli par défaut."""
    return champs_lies.regle_champ(
        "fabtrack.referents", env=env, forcer=forcer
    )


def _type_annuaire_depuis_categorie(categorie):
    cle = normaliser_texte(categorie)
    if cle in ("professeur", "enseignant"):
        return "enseignant"
    if cle in ("agent technique", "administration", "preparateur"):
        return "personnel"
    return ""


def _choix_local_referent(referent_id, nom, categorie="", annuaire_id=""):
    nom = str(nom or "").strip()
    return {
        "key": f"referent:{referent_id}",
        "fiche_id": str(annuaire_id or "").strip(),
        "id": f"referent:{referent_id}",
        "referent_id": int(referent_id),
        "nom": nom,
        "libelle": nom,
        "nom_famille": nom,
        "prenom": "",
        "type_code": _type_annuaire_depuis_categorie(categorie),
        "type_libelle": str(categorie or ""),
        "classe": "",
        "preparateur_id": "",
        "preparateur_nom": "",
        "initiales": initiales(nom),
        "couleur": couleur_pastille(f"referent:{referent_id}"),
        "local": True,
    }


def _choix_locaux_referents(db=None, regle=None):
    """Repli : référents locaux actifs filtrés par la règle si possible."""
    propre = db is None
    conn = models.get_db() if propre else db
    try:
        lignes = conn.execute(
            "SELECT id, nom, categorie, annuaire_id FROM referents "
            "WHERE actif = 1 ORDER BY nom"
        ).fetchall()
    except Exception:
        logger.exception("Lecture des référents locaux impossible")
        lignes = []
    finally:
        if propre:
            conn.close()
    choix = []
    for ligne in lignes:
        nom = ligne["nom"] if "nom" in ligne.keys() else ligne[1]
        if est_generique(nom):
            continue
        categorie = ligne["categorie"] if "categorie" in ligne.keys() else ""
        if regle and not champs_lies.correspond(
            regle, {"type_code": _type_annuaire_depuis_categorie(categorie)}
        ):
            continue
        identifiant = ligne["id"] if "id" in ligne.keys() else ligne[0]
        annuaire_id = (
            ligne["annuaire_id"] if "annuaire_id" in ligne.keys() else ""
        )
        choix.append(_choix_local_referent(
            identifiant, nom, categorie, annuaire_id or ""
        ))
    choix.sort(key=lambda item: normaliser_texte(item["libelle"]))
    return choix


def choix_referents(db=None, env=None, forcer=False, humains=None,
                    regle=None):
    """Liste du champ Référent(s), lue dans la règle ``fabtrack.referents``.

    La source vient du tableau FabHome « Champs liés aux apps » (par défaut
    les enseignants actifs de l'Annuaire). Si l'Annuaire est indisponible,
    la liste est vide (mode dégradé explicite, pas de repli local silencieux).
    """
    regle = regle or regle_referents(env=env, forcer=forcer)
    fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
    if fiches is None:
        return []
    return champs_lies.filtrer_humains(regle, fiches)


def presentations_referents(personnes):
    """Forme légère des choix référents exposée au gabarit et au JS."""
    return [
        {
            "key": p.get("key") or "",
            "fiche_id": p.get("fiche_id") or "",
            "referent_id": p.get("referent_id") or "",
            "nom": p.get("libelle") or p.get("nom") or "",
            "initiales": p.get("initiales") or "",
            "couleur": p.get("couleur") or "",
            "classe": p.get("classe") or "",
            "type_code": p.get("type_code") or "",
            "type_libelle": p.get("type_libelle") or "",
            "local": bool(p.get("local")),
        }
        for p in personnes or ()
    ]


def contexte_referents(db=None, env=None, forcer=False, humains=None):
    """Choix + règle du champ Référent(s) pour l'interface."""
    regle = regle_referents(env=env, forcer=forcer)
    choix = choix_referents(
        db=db, env=env, forcer=forcer, humains=humains, regle=regle
    )
    return {
        "personnes_referents": presentations_referents(choix),
        "regle_referents": {
            "cle": regle.get("cle") or "fabtrack.referents",
            "libelle": regle.get("libelle") or "Référents",
            "source": regle.get("source") or {},
            "choix_multiple": bool(regle.get("choix_multiple")),
            "texte_libre": bool(regle.get("texte_libre")),
        },
    }


def extraire_choix_referents(valeurs):
    """Normalise les choix référents en clés stables, dans l'ordre.

    Clés : ``fiche:h-XXXX``, ``referent:<id>``, ``libre:<nom>``. Les anciens
    identifiants locaux nus restent acceptés (compatibilité).
    """
    if valeurs is None:
        return []
    if isinstance(valeurs, (str, int)):
        valeurs = [valeurs]
    if not isinstance(valeurs, (list, tuple)):
        return []
    cles = []
    vues = set()
    for valeur in valeurs:
        if isinstance(valeur, dict):
            brut = (
                valeur.get("key") or valeur.get("cle")
                or (f"fiche:{valeur.get('fiche_id')}" if valeur.get("fiche_id") else "")
                or (f"referent:{valeur.get('referent_id')}" if valeur.get("referent_id") else "")
                or (f"libre:{valeur.get('nom')}" if valeur.get("nom") and valeur.get("libre") else "")
                or ""
            )
            brut = str(brut or "").strip()
        else:
            brut = str(valeur or "").strip()
        if not brut:
            continue
        if brut.startswith("referent:fiche:"):
            brut = "fiche:" + brut[len("referent:fiche:"):]
        if brut.startswith("fiche:"):
            identifiant = brut[len("fiche:"):].strip()
            if not identifiant:
                continue
            cle = f"fiche:{identifiant}"
        elif brut.startswith("referent:"):
            identifiant = brut[len("referent:"):].strip()
            if not identifiant.isdigit() or int(identifiant) <= 0:
                continue
            cle = f"referent:{int(identifiant)}"
        elif brut.startswith("libre:"):
            nom = brut[len("libre:"):].strip()
            if not nom:
                continue
            cle = f"libre:{nom}"
        elif brut.isdigit():
            if int(brut) <= 0:
                continue
            cle = f"referent:{int(brut)}"
        elif re.match(r"^h-\d{4,}$", brut):
            cle = f"fiche:{brut}"
        else:
            cle = f"libre:{brut}"
        if cle in vues:
            continue
        vues.add(cle)
        cles.append(cle)
    return cles


def resoudre_referents(valeurs, db=None, env=None, forcer=False, humains=None,
                       liens_existants=None, regle=None):
    """Résout les choix référents vers les liens à stocker.

    Renvoie ``(liens, erreur)``. Chaque lien porte ``referent_id`` (ou None),
    ``fiche_id`` (ou chaîne vide) et ``nom`` figé au moment du choix. Aucune
    fiche n'est jamais créée dans l'Annuaire.
    """
    cles = extraire_choix_referents(valeurs)
    if not cles:
        return [], None
    regle = regle or regle_referents(env=env, forcer=forcer)
    if not regle.get("choix_multiple") and len(cles) > 1:
        return None, "Un seul référent est autorisé par la règle."

    fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
    par_fiche = {f["fiche_id"]: f for f in fiches or ()}
    autorisees = (
        {f["fiche_id"]: f for f in champs_lies.filtrer_humains(regle, fiches)}
        if fiches is not None else {}
    )
    existants = {}
    existants_ids = set()
    for lien in liens_existants or ():
        aid = str((lien or {}).get("fiche_id") or "").strip()
        if aid:
            existants[aid] = lien
        rid = (lien or {}).get("referent_id")
        if rid not in (None, ""):
            try:
                existants_ids.add(int(rid))
            except (TypeError, ValueError):
                pass

    propre = db is None
    conn = models.get_db() if propre else db
    liens = []
    try:
        for cle in cles:
            if cle.startswith("fiche:"):
                fid = cle[len("fiche:"):]
                fiche = autorisees.get(fid)
                if not fiche:
                    if fid in existants:
                        ancien = existants[fid]
                        liens.append({
                            "id": ancien.get("referent_id"),
                            "referent_id": ancien.get("referent_id"),
                            "fiche_id": fid,
                            "nom": str(ancien.get("nom") or ""),
                        })
                        continue
                    if fid in par_fiche:
                        return None, (
                            "Cette fiche de l'Annuaire n'est pas autorisée par "
                            "la règle du champ référent."
                        )
                    if fiches is None:
                        return None, (
                            "Annuaire indisponible : la sélection d'une fiche "
                            "est bloquée pour une nouvelle saisie. La "
                            "consultation et l'édition de l'historique restent "
                            "possibles."
                        )
                    return None, f"Fiche de l'Annuaire inconnue ou inactive : {fid}"
                nom = str(fiche.get("libelle") or fiche.get("nom") or "").strip()
                if not nom:
                    return None, f"Fiche de l'Annuaire sans nom : {fid}"
                ligne = conn.execute(
                    "SELECT id FROM referents WHERE annuaire_id = ? "
                    "AND actif = 1 ORDER BY id LIMIT 1",
                    (fid,),
                ).fetchone()
                referent_id = int(ligne["id"]) if ligne else None
                liens.append({
                    "id": referent_id,
                    "referent_id": referent_id,
                    "fiche_id": fid,
                    "nom": nom,
                })
            elif cle.startswith("referent:"):
                rid = int(cle[len("referent:"):])
                ligne = conn.execute(
                    "SELECT id, nom, annuaire_id FROM referents WHERE id=?",
                    (rid,),
                ).fetchone()
                if not ligne:
                    # Compatibilité avec l'ancien comportement : un identifiant
                    # local inconnu est ignoré, jamais inventé.
                    continue
                nom = str(ligne["nom"] or "").strip()
                if not nom:
                    continue
                fid = str(ligne["annuaire_id"] or "").strip()
                if rid in existants_ids:
                    # Édition d'une saisie historique : le lien local existant
                    # est conservé tel quel, sans contournement pour autant.
                    liens.append({
                        "id": rid,
                        "referent_id": rid,
                        "fiche_id": fid,
                        "nom": nom,
                    })
                    continue
                return None, (
                    "La clé locale referent:<id> n'est plus acceptée pour une "
                    "nouvelle sélection. Choisissez une fiche de l'Annuaire "
                    "(fiche:h-XXXX) ; pour un ancien référent, demandez son "
                    "rapprochement dans Correspondance."
                )
            elif cle.startswith("libre:"):
                if not regle.get("texte_libre"):
                    return None, (
                        "Le texte libre n'est pas autorisé pour le champ référent."
                    )
                nom = cle[len("libre:"):].strip()
                if not nom:
                    continue
                if fiches is None:
                    deja_present = any(
                        str((lien or {}).get("nom") or "").strip() == nom
                        and not str((lien or {}).get("fiche_id") or "").strip()
                        for lien in liens_existants or ()
                    )
                    if not deja_present:
                        return None, (
                            "Annuaire indisponible : le texte libre est bloqué "
                            "pour une nouvelle saisie."
                        )
                liens.append({
                    "id": None,
                    "referent_id": None,
                    "fiche_id": "",
                    "nom": nom,
                    "libre": True,
                })
    finally:
        if propre:
            conn.close()
    return liens, None


def choix_personnes_supplementaires(db=None, env=None, forcer=False,
                                   humains=None):
    """Liste du contrôle « + ajouter un préparateur » lue dans la règle.

    La source vient du tableau FabHome « Champs liés aux apps »
    (``fabtrack.preparateur_supplementaire``) via ``fabsuite_core`` : par
    défaut tout l'Annuaire actif non générique, ou les types/profils choisis.
    Si FabHome ne répond pas, le module partagé retombe sur les valeurs par
    défaut déclarées dans ``fabsuite_core/annuaire_champs.json``. Si
    l'Annuaire lui-même est indisponible, repli sur les préparateurs locaux.
    """
    fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
    if fiches is None:
        return []
    regle = champs_lies.regle_champ(
        "fabtrack.preparateur_supplementaire", env=env, forcer=forcer
    )
    return champs_lies.filtrer_humains(regle, fiches)


def preparateur_local_pour_fiche(fiche):
    """Préparateur FabTrack relié à une fiche déjà résolue, ou ``None``."""
    if not isinstance(fiche, dict):
        return None
    identifiant = fiche.get("preparateur_id")
    if str(identifiant or "").isdigit():
        return {"id": int(identifiant), "nom": str(fiche.get("preparateur_nom") or fiche.get("nom") or "")}
    return None


def _avec_fiche_locale(choix, db):
    """Complète un choix local avec sa fiche stable quand elle est connue."""
    if not choix:
        return choix
    fiche = fiche_pour_preparateur_local(choix.get("preparateur_id"), db)
    if not fiche:
        return choix
    complet = dict(choix)
    complet["fiche_id"] = fiche
    complet["id"] = fiche
    complet["key"] = f"fiche:{fiche}"
    return complet


def _local_par_id(db, preparateur_id):
    try:
        identifiant = int(preparateur_id)
    except (TypeError, ValueError):
        return None, "Préparateur invalide"
    if identifiant <= 0:
        return None, "Préparateur invalide"
    propre = db is None
    conn = models.get_db() if propre else db
    try:
        ligne = conn.execute(
            "SELECT id, nom FROM preparateurs WHERE id = ? AND actif = 1",
            (identifiant,),
        ).fetchone()
    except Exception:
        ligne = None
    finally:
        if propre:
            conn.close()
    if not ligne:
        # Compatibilité avec les appels historiques qui envoient un ancien
        # identifiant local sans ligne de référentiel correspondante.
        return _avec_fiche_locale(_choix_local(identifiant, ""), db), None
    nom = str(ligne["nom"] or "").strip()
    if est_generique(nom):
        return None, "Compte générique non autorisé"
    return _avec_fiche_locale(_choix_local(identifiant, nom), db), None


def resoudre_choix(db=None, fiche_id="", preparateur_id="", env=None,
                   forcer=False, humains=None):
    """Résout un préparateur depuis une fiche Annuaire (prioritaire) ou un id local."""
    brut_fiche = str(fiche_id or "").strip()
    if brut_fiche.startswith("fiche:"):
        brut_fiche = brut_fiche[len("fiche:"):]
    if brut_fiche:
        fiche = resoudre_fiche(brut_fiche, env=env, forcer=forcer, humains=humains)
        if not fiche:
            return None, "Fiche de l'Annuaire inconnue ou indisponible"
        return fiche, None
    if preparateur_id not in (None, "", 0, "0"):
        if fiches_preparateurs(env=env, forcer=forcer, humains=humains) is None:
            return None, (
                "Annuaire indisponible : la saisie avec un préparateur local "
                "est bloquée. La consultation reste possible ; réessayez quand "
                "FabHome répond."
            )
        return _local_par_id(db, preparateur_id)
    return None, None


def resoudre_supplementaires(valeurs, principal=None, db=None, env=None,
                             forcer=False, humains=None):
    """Valide une liste de fiches supplémentaires, sans doublon ni le principal.

    Accepte toutes les fiches actives de l'Annuaire hors comptes génériques.
    Une fiche sans préparateur FabTrack relié reste valide : son identifiant
    stable ``h-XXXX`` et son nom figé dans la ligne de lien suffisent, sans
    créer de fiche ni de préparateur local inventé.
    """
    ids = personnes_extraites(valeurs)
    if not ids:
        return [], None
    fiches = fiches_annuaire(env=env, forcer=forcer, humains=humains)
    if fiches is None:
        return None, "Annuaire indisponible pour vérifier les préparateurs"
    par_id = {f["fiche_id"]: f for f in fiches}
    principal = principal or {}
    vus_fiches = set()
    vus_preps = set()
    if principal.get("fiche_id"):
        vus_fiches.add(str(principal["fiche_id"]))
    if principal.get("preparateur_id"):
        vus_preps.add(str(principal["preparateur_id"]))
    resultat = []
    for fiche_id in ids:
        fiche = par_id.get(fiche_id)
        if not fiche:
            return None, f"Fiche de l'Annuaire inconnue : {fiche_id}"
        if fiche_id in vus_fiches:
            continue
        prep_id = fiche.get("preparateur_id")
        if prep_id and str(prep_id) in vus_preps:
            continue
        vus_fiches.add(fiche_id)
        if prep_id:
            vus_preps.add(str(prep_id))
        resultat.append(fiche)
    return resultat, None


def presentations_choix(personnes):
    """Forme légère exposée au gabarit et au JS (sans données sensibles)."""
    return [
        {
            "key": p.get("key") or "",
            "fiche_id": p.get("fiche_id") or "",
            "preparateur_id": p.get("preparateur_id") or "",
            "nom": p.get("libelle") or p.get("nom") or "",
            "initiales": p.get("initiales") or "",
            "couleur": p.get("couleur") or "",
            "classe": p.get("classe") or "",
            "type_code": p.get("type_code") or "",
            "type_libelle": p.get("type_libelle") or "",
        }
        for p in personnes or ()
    ]


def personnes_extraites(valeurs):
    """Normalise une liste de fiches supplémentaires : identifiants uniques."""
    if valeurs is None:
        return []
    if isinstance(valeurs, (str, int)):
        valeurs = [valeurs]
    if not isinstance(valeurs, (list, tuple)):
        return []
    ids = []
    vus = set()
    for valeur in valeurs:
        if isinstance(valeur, dict):
            brut = valeur.get("fiche_id") or valeur.get("id") or valeur.get("key") or ""
        else:
            brut = valeur
        brut = str(brut or "").strip()
        if brut.startswith("fiche:"):
            brut = brut[len("fiche:"):]
        if not brut or brut in vus:
            continue
        vus.add(brut)
        ids.append(brut)
    return ids
