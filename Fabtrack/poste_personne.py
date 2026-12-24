"""Barre « Je suis… » des postes de comptoir FabTrack.

Sur un poste déclaré, le navigateur n'a pas de compte nominatif. La personne
qui agit choisit une fiche de l'Annuaire en un clic (habitués du poste ou
recherche). Le choix est gardé dans un cookie durable signé, lié au poste :
il reste actif jusqu'au clic suivant, sans mot de passe ni session admin.

Le cookie compatible du socle (``fabsuite_poste_personne_fabtrack``) est aussi
posé/rafraîchi pour que le sélecteur de profil partagé et les traces du socle
voient la même personne. Aucune donnée existante n'est modifiée.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

from flask import after_this_request, current_app, g, redirect, request
from itsdangerous import BadSignature, URLSafeTimedSerializer

import annuaire_personnes
import models
from fabsuite_core.identity import initiales
from fabsuite_core.poste import (
    SEL_PERSONNE,
    auteur_trace as auteur_trace_socle,
    nom_cookie_personne,
    personne_declaree,
    poste_courant,
)
from fabsuite_core.profile import couleur_pastille
from fabsuite_core.security import chemin_interne

logger = logging.getLogger(__name__)

COOKIE_DURABLE = "ft_poste_personne"
SEL_DURABLE = "fabtrack-poste-personne"
DUREE_DURABLE = 365 * 24 * 3600
NB_HABITUES = 5
CHEMIN_JE_SUIS = "/comptoir/je-suis"

def _serialiseur(salt):
    return URLSafeTimedSerializer(current_app.secret_key, salt=salt)


def _lire_durable():
    if not request.cookies.get(COOKIE_DURABLE):
        return None
    try:
        donnees = _serialiseur(SEL_DURABLE).loads(request.cookies[COOKIE_DURABLE])
    except (BadSignature, ValueError, TypeError):
        return None
    return donnees if isinstance(donnees, dict) else None


def _personne_publique(fiche_id, nom, preparateur_id="", cle=""):
    fiche_id = str(fiche_id or "").strip()
    nom = str(nom or "").strip()
    if not fiche_id or not nom:
        return None
    try:
        prep_id = int(preparateur_id) if str(preparateur_id or "").isdigit() else ""
    except (TypeError, ValueError):
        prep_id = ""
    return {
        "fiche_id": fiche_id,
        "preparateur_id": prep_id,
        "nom": nom,
        "libelle": nom,
        "cle": cle or f"fiche:{fiche_id}",
        "initiales": initiales(nom),
        "couleur": couleur_pastille(fiche_id),
    }


def _depuis_fiche(fiche):
    if not isinstance(fiche, dict):
        return None
    return _personne_publique(
        fiche.get("fiche_id") or fiche.get("id"),
        fiche.get("libelle") or fiche.get("nom"),
        fiche.get("preparateur_id", ""),
    )


def _resoudre_cle(cle, nom=""):
    """Reconnaît une déclaration du sélecteur partagé (``fiche:`` / ``preparateur:``)."""
    cle = str(cle or "").strip()
    nom = str(nom or "").strip()
    if cle.startswith("fiche:"):
        fiche_id = cle[len("fiche:"):].strip()
        fiche = annuaire_personnes.resoudre_fiche(fiche_id)
        if fiche:
            return _depuis_fiche(fiche)
        if fiche_id and nom:
            return _personne_publique(fiche_id, nom, "")
        return None
    if cle.startswith("preparateur:"):
        identifiant = cle.split(":", 1)[1].strip()
        if not identifiant.isdigit():
            return None
        try:
            db = models.get_db()
            try:
                ligne = db.execute(
                    "SELECT id, nom FROM preparateurs WHERE id = ? AND actif = 1",
                    (int(identifiant),),
                ).fetchone()
            finally:
                db.close()
        except Exception:
            ligne = None
        if not ligne:
            return None
        vrai_nom = str(ligne["nom"] or nom).strip()
        if annuaire_personnes.est_generique(vrai_nom):
            return None
        return {
            "fiche_id": "",
            "preparateur_id": int(ligne["id"]),
            "nom": vrai_nom,
            "libelle": vrai_nom,
            "cle": cle,
            "initiales": initiales(vrai_nom),
            "couleur": couleur_pastille(cle),
        }
    if cle.startswith("local:"):
        return None
    return None


def personne_active():
    """Personne déclarée sur le poste courant (cookie durable puis socle)."""
    poste = poste_courant()
    if not poste:
        return None
    donnees = _lire_durable()
    if donnees and str(donnees.get("p") or "") == str(poste.get("id") or ""):
        fiche_id = str(donnees.get("f") or "").strip()
        nom = str(donnees.get("n") or "").strip()
        if fiche_id and nom:
            fiche = annuaire_personnes.resoudre_fiche(fiche_id)
            if fiche:
                fraiche = _depuis_fiche(fiche)
                if fraiche and fraiche.get("nom") and fraiche["nom"] != nom:
                    # Le nom du cookie est un instantané : dès que la fiche
                    # répond, on le rafraîchit sans changer de personne.
                    try:
                        @after_this_request
                        def _rafraichir_nom_cookie(reponse, _p=poste, _personne=fraiche):
                            _ecrire_cookies(reponse, _p, _personne)
                            return reponse
                    except RuntimeError:
                        pass
                return fraiche
            return _personne_publique(fiche_id, nom, donnees.get("i", ""))
    socle = personne_declaree()
    if socle:
        return _resoudre_cle(socle.get("cle"), socle.get("nom"))
    return None


def _ecrire_cookie_socle(reponse, poste, personne):
    donnees = {
        "p": poste["id"],
        "c": personne.get("cle") or f"fiche:{personne['fiche_id']}",
        "n": personne.get("nom") or "",
        "j": date.today().isoformat(),
    }
    reponse.set_cookie(
        nom_cookie_personne(),
        _serialiseur(SEL_PERSONNE).dumps(donnees),
        max_age=DUREE_DURABLE,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure,
        path="/",
    )


def _ecrire_cookies(reponse, poste, personne):
    donnees = {
        "p": poste["id"],
        "f": personne.get("fiche_id") or "",
        "i": personne.get("preparateur_id") or "",
        "n": personne.get("nom") or "",
        "t": int(datetime.now().timestamp()),
    }
    reponse.set_cookie(
        COOKIE_DURABLE,
        _serialiseur(SEL_DURABLE).dumps(donnees),
        max_age=DUREE_DURABLE,
        httponly=True,
        samesite="Lax",
        secure=request.is_secure,
        path="/",
    )
    _ecrire_cookie_socle(reponse, poste, personne)


def enregistrer_habitude(poste_id, personne):
    """Mémorise les personnes déjà choisies sur ce poste (5 dernières max)."""
    poste_id = str(poste_id or "").strip()
    fiche_id = str((personne or {}).get("fiche_id") or "").strip()
    if not poste_id or not fiche_id:
        return
    maintenant = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    try:
        db = models.get_db()
        try:
            db.execute(
                """
                INSERT INTO poste_personnes_recentes
                    (poste_id, fiche_id, preparateur_id, nom, nb_choix, derniere_fois)
                VALUES (?, ?, ?, ?, 1, ?)
                ON CONFLICT(poste_id, fiche_id) DO UPDATE SET
                    preparateur_id = excluded.preparateur_id,
                    nom = excluded.nom,
                    nb_choix = poste_personnes_recentes.nb_choix + 1,
                    derniere_fois = excluded.derniere_fois
                """,
                (
                    poste_id,
                    fiche_id,
                    personne.get("preparateur_id") or None,
                    personne.get("nom") or "",
                    maintenant,
                ),
            )
            db.commit()
        finally:
            db.close()
    except Exception:
        logger.exception("Enregistrement de l'habitude de poste impossible")


def habitudes(poste_id, limite=NB_HABITUES):
    poste_id = str(poste_id or "").strip()
    if not poste_id:
        return []
    try:
        db = models.get_db()
        try:
            lignes = db.execute(
                """
                SELECT fiche_id, preparateur_id, nom
                FROM poste_personnes_recentes
                WHERE poste_id = ?
                ORDER BY derniere_fois DESC, nb_choix DESC
                LIMIT ?
                """,
                (poste_id, int(limite)),
            ).fetchall()
        finally:
            db.close()
    except Exception:
        logger.exception("Lecture des habitués du poste impossible")
        return []
    resultat = []
    for ligne in lignes:
        nom = str(ligne["nom"] or "").strip()
        if not nom or annuaire_personnes.est_generique(nom):
            continue
        entree = _personne_publique(
            ligne["fiche_id"], nom, ligne["preparateur_id"] or ""
        )
        if entree:
            resultat.append(entree)
    return resultat


def contexte_comptoir():
    """Données de la barre « Je suis… » pour le gabarit et le JS."""
    poste = poste_courant()
    if not poste:
        return {}
    fiches = annuaire_personnes.choix_personnes()
    personne = personne_active()
    return {
        "poste": {"id": poste["id"], "nom": poste["nom"]},
        "personne": personne,
        "habitues": habitudes(poste["id"]),
        "fiches": [
            {
                "fiche_id": f["fiche_id"],
                "preparateur_id": f["preparateur_id"],
                "nom": f["libelle"],
                "initiales": f["initiales"],
                "couleur": f["couleur"],
                "classe": f.get("classe") or "",
            }
            for f in fiches
            if f.get("fiche_id")
        ],
        "url_action": CHEMIN_JE_SUIS,
    }


def auteur_trace_comptoir():
    """Trace à figer : personne du poste (cookie durable) sinon socle."""
    poste = poste_courant()
    personne = personne_active() if poste else None
    if personne:
        return {
            "cle": personne.get("cle") or f"fiche:{personne.get('fiche_id', '')}",
            "nom": personne.get("nom") or "",
            "poste_id": poste.get("id") or "",
            "poste_nom": poste.get("nom") or "",
        }
    return auteur_trace_socle()


def je_suis():
    poste = poste_courant()
    if not poste:
        return "Ce poste n'est pas reconnu.", 403
    fiche_id = str(request.form.get("fiche_id") or "").strip()
    fiche = annuaire_personnes.resoudre_fiche(fiche_id)
    if not fiche:
        return "Personne inconnue ou annuaire indisponible.", 400
    personne = _depuis_fiche(fiche)
    if not personne:
        return "Personne inconnue.", 400
    enregistrer_habitude(poste["id"], personne)
    g.ft_personne_poste = personne
    cible = chemin_interne(request.form.get("next") or request.referrer or "/") or "/"
    reponse = redirect(cible)
    _ecrire_cookies(reponse, poste, personne)
    return reponse


def init_poste_personne(app):
    """Branche la synchronisation des cookies du poste et la route « Je suis… »."""
    # Endpoint sous le préfixe public ``fabsuite_poste.`` : comme la
    # déclaration du poste, cette écriture ne pose qu'un cookie, jamais une
    # session. Le contrôle CSRF et l'accès au poste restent appliqués.
    app.add_url_rule(
        CHEMIN_JE_SUIS,
        endpoint="fabsuite_poste.je_suis",
        view_func=je_suis,
        methods=["POST"],
    )

    @app.before_request
    def _preparer_personne_poste():
        g.ft_personne_poste = None
        if not poste_courant():
            return None
        try:
            g.ft_personne_poste = personne_active()
        except Exception:
            logger.exception("Lecture de la personne du poste impossible")
        return None

    @app.after_request
    def _rafraichir_cookie_socle(reponse):
        poste = poste_courant()
        personne = getattr(g, "ft_personne_poste", None)
        if not poste or not personne or not personne.get("fiche_id"):
            return reponse
        # Le socle vérifie la date du jour : on rafraîchit son cookie pour que
        # le sélecteur partagé et les traces voient la même personne.
        socle = personne_declaree()
        if not socle or socle.get("cle") != personne.get("cle"):
            _ecrire_cookie_socle(reponse, poste, personne)
        return reponse
