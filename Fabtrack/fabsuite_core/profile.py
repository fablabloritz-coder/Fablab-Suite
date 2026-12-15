"""fabsuite_core.profile — sélecteur de profil partagé (pièce 3 du plan SSO).

Le composant affiche, en haut à gauche, une pastille d'avatar, le nom affiché
et un menu : « Se connecter » sans session, le nom et « Quitter le poste » avec
une session. Il s'appuie entièrement sur :mod:`fabsuite_core.identity` et ne
crée ni ne vérifie aucun mot de passe.

Avatar : aucun envoi d'image et aucune table pour l'instant. Une image déposée
à la main dans ``static/avatars/<identifiant>.png|jpg|jpeg|webp`` de
l'application est utilisée si elle existe ; sinon la pastille affiche les
initiales calculées, dans une couleur stable dérivée de l'identifiant (même
personne = même couleur partout). Les initiales restent donc le repli normal.

Le bouton « Se connecter avec FabDesk » n'apparaît que si le SSO est configuré
(:func:`fabsuite_core.oidc.configuration_depuis_env` non nul). Le module n'est
jamais importé au chargement : sans configuration, rien n'est contacté.

Le gabarit, le CSS et le JS vivent dans ``templates/…`` et ``static/…`` de ce
paquet, servis par le Blueprint. Les copies de ``fabsuite_core`` doivent rester
identiques octet pour octet.
"""

from __future__ import annotations

import hashlib
import os
import re
from urllib.parse import quote

from flask import (
    Blueprint,
    current_app,
    has_app_context,
    redirect,
    request,
    session,
    url_for,
)
from werkzeug.routing import BuildError

from .identity import SOURCE_LOCAL, SOURCE_SSO, current_identity, initiales as identity_initiales

AVATAR_DIR = "avatars"
AVATAR_EXTENSIONS = ("png", "jpg", "jpeg", "webp")
LONGUEUR_MAX_NOM_FICHIER = 64
SSO_ENDPOINT = "oidc_sso.login"
LOGIN_ENDPOINT = "fabsuite_admin.login"
LOGOUT_ENDPOINT = "fabsuite_admin.logout"
LOGIN_PATH = "/admin/login"

_SOURCE_LABELS = {
    SOURCE_LOCAL: "Compte local",
    SOURCE_SSO: "Compte FabDesk",
}


def create_profile_blueprint() -> Blueprint:
    """Blueprint du sélecteur : gabarit, fichiers statiques, changement de profil.

    Les URL sont stables (``fabsuite_profil.static``, ``fabsuite_profil.changer_profil``)
    pour que les applications puissent les inclure sans configuration.
    """
    bp = Blueprint(
        "fabsuite_profil",
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/fabsuite/profil",
    )

    # ``app_context_processor`` (et non ``context_processor``) : le gabarit est
    # inclus par les pages de l'application, pas par une vue du blueprint.
    @bp.app_context_processor
    def _injecter_profil():
        return {"fs_profil": construire_profil()}

    @bp.route("/fabsuite/profil/changer")
    def changer_profil():
        """Ferme la session et revient au formulaire de connexion.

        Même geste que la déconnexion existante (qui reste la seule à être
        proposée comme « Quitter le poste »), mais atterrit sur la connexion
        pour choisir un autre profil.
        """
        session.clear()
        return redirect(_login_url("/"))

    return bp


def construire_profil(identite=None) -> dict:
    """Données du gabarit : rien n'est calculé dans Jinja.

    Sur un poste de comptoir, le sélecteur devient la déclaration de la
    personne qui agit : la pastille et le nom suivent la personne déclarée,
    et la liste vient de l'application (préparateurs de Fabtrack, noms tapés
    de PretGo). Sur un poste sans personne, le bouton demande « Qui
    êtes-vous ? ». Hors poste, la sortie est identique à avant.
    """
    identite = identite or current_identity()
    connecte = identite.est_authentifie
    retour = _retour()
    sso = sso_disponible()
    poste, personne, personnes, mode = _etat_poste()

    nom = identite.nom or "Se connecter"
    initiales = identite.initiales
    couleur = couleur_pastille(identite.identifiant or "anonyme")
    if poste and personne:
        nom = personne["nom"]
        initiales = identity_initiales(personne["nom"])
        couleur = couleur_pastille(personne["cle"])
    elif poste:
        nom = "Qui êtes-vous ?"

    return {
        "nom": nom,
        "initiales": initiales,
        "identifiant": identite.identifiant,
        "avatar": url_avatar(identite.identifiant) if connecte else None,
        "couleur": couleur,
        "authentifie": connecte,
        "source": identite.source,
        "source_libelle": _SOURCE_LABELS.get(identite.source, ""),
        "login_url": _login_url(retour),
        "deconnexion_url": _logout_url(),
        "changer_url": url_for("fabsuite_profil.changer_profil"),
        "sso": sso,
        "sso_url": _url_sso(retour) if sso else None,
        "poste": poste,
        "personne": personne,
        "personnes": personnes,
        "mode_personne": mode,
        "retour": retour,
        "declarer_url": _declarer_url(),
        "csrf_token": _jeton_csrf() if poste else "",
    }


def nom_fichier_avatar(identifiant) -> str:
    """Nom de fichier sûr pour un identifiant : ``admin``, un ``sub``, etc.

    On ne garde que minuscules, chiffres, point, tiret et souligné ; tout le
    reste devient un tiret. Un identifiant vide ne peut pas nommer un fichier.
    """
    base = re.sub(r"[^a-z0-9._-]+", "-", str(identifiant or "").strip().lower())
    return base.strip("-.")[:LONGUEUR_MAX_NOM_FICHIER]


def url_avatar(identifiant):
    """URL de l'avatar déposé à la main, ou ``None`` s'il n'y en a pas.

    Aucune écriture, aucune base : on regarde simplement si le fichier existe
    dans ``static/avatars`` de l'application hôte.
    """
    base = nom_fichier_avatar(identifiant)
    if not base:
        return None
    dossier = current_app.static_folder if has_app_context() else None
    if not dossier:
        return None
    for extension in AVATAR_EXTENSIONS:
        nom = f"{base}.{extension}"
        if os.path.isfile(os.path.join(dossier, AVATAR_DIR, nom)):
            return url_for("static", filename=f"{AVATAR_DIR}/{nom}")
    return None


def couleur_pastille(identifiant) -> str:
    """Couleur stable et lisible dérivée de l'identifiant.

    Même identifiant = même couleur dans toutes les applications, sans table
    ni stockage : SHA-256 puis une teinte. La saturation et la luminosité sont
    fixes pour garder un contraste correct avec le texte blanc.
    """
    graine = str(identifiant or "anonyme").strip().lower()
    empreinte = hashlib.sha256(graine.encode("utf-8")).digest()
    teinte = empreinte[0] * 360 // 256
    return f"hsl({teinte} 58% 38%)"


def _etat_poste():
    """Poste courant, personne déclarée et personnes proposées.

    Import tardif et silencieux : sans ``fabsuite_core.poste`` (autre
    application de la suite) ou sans ``init_poste()``, le sélecteur reste
    exactement celui d'avant.
    """
    try:
        from . import poste as module
    except Exception:  # pragma: no cover - copie sans poste
        return None, None, [], "liste"
    try:
        courant = module.poste_courant()
        if not courant:
            return None, None, [], "liste"
        return (
            courant,
            module.personne_declaree(),
            module.personnes_proposees(limite=300),
            module.mode_personne(),
        )
    except Exception:  # pragma: no cover - requête sans contexte
        return None, None, [], "liste"


def _declarer_url() -> str:
    try:
        return url_for("fabsuite_poste.declarer_personne")
    except BuildError:
        return "/fabsuite/poste/personne"


def _jeton_csrf() -> str:
    """Jeton commun de la suite, pour le formulaire de déclaration."""
    try:
        from .auth import _csrf_value

        return _csrf_value()
    except Exception:  # pragma: no cover - application sans compte commun
        return ""


def sso_disponible() -> bool:
    """Vrai seulement si le SSO est activé ET complet, sans requête réseau."""
    try:  # import tardif : le socle reste inerte tant que rien n'est configuré
        from . import oidc
    except Exception:  # pragma: no cover - copie sans oidc
        return False
    try:
        return oidc.configuration_depuis_env() is not None
    except Exception:  # pragma: no cover - configuration illisible
        return False


# ─────────────────────────────────────────────────────────────────────────────
#  Aides internes
# ─────────────────────────────────────────────────────────────────────────────

def _retour() -> str:
    if request.method == "GET" and request.query_string:
        return request.full_path.rstrip("?")
    return request.path


def _login_url(retour: str) -> str:
    try:
        return url_for(LOGIN_ENDPOINT, next=retour)
    except BuildError:
        return f"{LOGIN_PATH}?next={quote(retour, safe='')}"


def _logout_url() -> str:
    """Déconnexion existante de l'application (elle ne prend pas de ``next``)."""
    try:
        return url_for(LOGOUT_ENDPOINT)
    except BuildError:
        return LOGIN_PATH


def _url_sso(retour: str) -> str:
    try:
        return url_for(SSO_ENDPOINT, next=retour)
    except BuildError:
        return "/oidc/login"
