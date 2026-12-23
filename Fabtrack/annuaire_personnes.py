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


def _choix_locaux(db=None):
    """Repli : préparateurs locaux actifs non génériques."""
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
    uniquement), sinon repli sur les préparateurs locaux actifs non
    génériques. La barre « Je suis… » et le préparateur principal utilisent
    cette liste.
    """
    fiches = fiches_preparateurs(env=env, forcer=forcer, humains=humains)
    if fiches is not None:
        return fiches
    return _choix_locaux(db)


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
        return _choix_locaux(db)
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
        return _choix_local(identifiant, ""), None
    nom = str(ligne["nom"] or "").strip()
    if est_generique(nom):
        return None, "Compte générique non autorisé"
    return _choix_local(identifiant, nom), None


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
