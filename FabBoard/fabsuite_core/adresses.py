"""Adresses publiques de la suite, deduites d'une seule variable.

Une seule variable d'exposition, ``FABSUITE_DOMAINE`` (par exemple
``mawheart.fr``), donne l'adresse publique des cinq applications :

- ``https://fabhome.<domaine>``       (FabHome, portail d'entree) ;
- ``https://fabtrack.<domaine>`` ;
- ``https://pretgo.<domaine>`` ;
- ``https://fabboard.<domaine>`` ;
- ``https://fabinventory.<domaine>``.

FabHome garde son ancienne adresse ``https://fabsuite.<domaine>`` : les deux
adresses pointent vers FabHome, ``fabhome`` est la nouvelle, ``fabsuite`` reste
pour les liens deja partages. L'ancien nom n'est plus deduit, seulement reconnu ;
une valeur ``FABSUITE_DOMAINE`` deja prefixee par ``fabsuite.`` donne bien
``fabhome``.

Vide, aucune adresse n'est deduite : les appelants gardent leur adresse locale
(``IP:port``) et la suite se comporte comme avant. Une valeur deja prefixee par
le sous-domaine de l'application est gardee telle quelle.

Ce fichier est la source unique. Les cinq copies
``<app>/fabsuite_core/adresses.py`` doivent rester identiques octet pour octet
(``tests/test_adresses.py`` le verifie). Aucune dependance : le module est lu
aussi bien par le GUI SSH que par les applications dans leurs conteneurs.
"""

from __future__ import annotations

import os
import re

ENV_DOMAINE = "FABSUITE_DOMAINE"
ENV_APP_ID = "FABSUITE_APP_ID"

# Ordre d'affichage et nom public de chaque application. FabHome est le
# portail d'entree : son adresse porte son nom, pas celui de la suite.
SOUS_DOMAINES = (
    ("fabhome", "fabhome"),
    ("fabtrack", "fabtrack"),
    ("pretgo", "pretgo"),
    ("fabboard", "fabboard"),
    ("fabinventory", "fabinventory"),
)
APP_IDS = tuple(app_id for app_id, _sous_domaine in SOUS_DOMAINES)

# Anciens noms publics, gardes pour les liens deja partages. Ils ne sont
# jamais deduits par ``domaine_app`` ; ``ancienne_url_app`` les rend.
ANCIENS_SOUS_DOMAINES = {"fabhome": ("fabsuite",)}

SCHEMA = "https"
CHEMIN_RETOUR_OIDC = "/oidc/callback"

# Un libelle DNS : 1 a 63 caracteres, sans tiret au debut ni a la fin.
_LIBELLE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normaliser_domaine(valeur) -> str:
    """Rend ``valeur`` sous forme de domaine nu, ou chaine vide si invalide.

    Accepte ``https://MawHeart.fr/`` et ``mawheart.fr.`` ; refuse une adresse
    IP, un nom sans point (``localhost``), un espace et un libelle vide.
    """
    texte = str(valeur or "").strip().lower()
    if "://" in texte:
        texte = texte.split("://", 1)[1]
    for separateur in ("/", "?", "#"):
        texte = texte.split(separateur, 1)[0]
    if ":" in texte:
        texte = texte.split(":", 1)[0]
    texte = texte.rstrip(".")
    if not texte or len(texte) > 253:
        return ""
    libelles = texte.split(".")
    if len(libelles) < 2:
        return ""
    if all(libelle.isdigit() for libelle in libelles):
        return ""  # une adresse IP n'est pas un nom de domaine
    if not all(_LIBELLE.match(libelle) for libelle in libelles):
        return ""
    return texte


def erreur_domaine(valeur) -> str:
    """Raison du refus d'une valeur saisie, ou chaine vide si elle est acceptable.

    Le centre de controle accepte un nom nu, avec ou sans sous-domaines. Un
    schema, un chemin ou un espace sont refuses avec la correction a faire :
    la valeur est enregistree telle quelle dans l'environnement de la suite.
    """
    texte = str(valeur or "").strip()
    if not texte:
        return ""
    if "://" in texte:
        return (
            "Retire http:// ou https:// : écris seulement le nom de domaine, "
            "par exemple mawheart.fr."
        )
    if any(caractere.isspace() for caractere in texte):
        return "Retire les espaces : un nom de domaine n'en contient pas."
    if "/" in texte:
        return "Retire le / : écris seulement le nom de domaine, sans chemin."
    if ":" in texte:
        return "Retire le port : écris seulement le nom de domaine, sans « : »."
    if normaliser_domaine(texte) == "":
        return (
            "Nom de domaine invalide. Utilise des lettres, des chiffres et des "
            "traits d'union, avec au moins un point (par exemple mawheart.fr)."
        )
    return ""


def domaine_app(app_id, domaine=None) -> str:
    """Domaine public d'une application, ou chaine vide.

    ``domaine=None`` lit ``FABSUITE_DOMAINE`` ; une chaine vide explicite
    desactive la deduction. Un domaine deja prefixe par le sous-domaine de
    l'application est garde tel quel, jamais double. Une valeur prefixee par
    ``fabsuite.`` (ancien nom de FabHome) donne ``fabhome``.
    """
    if domaine is None:
        domaine = os.environ.get(ENV_DOMAINE, "")
    base = normaliser_domaine(domaine)
    cle = str(app_id or "").strip().lower()
    sous_domaine = dict(SOUS_DOMAINES).get(cle, "")
    if not base or not sous_domaine:
        return ""
    for ancien in ANCIENS_SOUS_DOMAINES.get(cle, ()):
        if base == ancien or base.startswith(ancien + "."):
            # fabsuite.mawheart.fr -> fabhome.mawheart.fr
            base = sous_domaine + base[len(ancien):]
            break
    if base == sous_domaine or base.startswith(sous_domaine + "."):
        return base
    return f"{sous_domaine}.{base}"


def url_app(app_id, domaine=None) -> str:
    """Adresse publique d'une application, ou chaine vide sans domaine."""
    nom = domaine_app(app_id, domaine)
    return f"{SCHEMA}://{nom}" if nom else ""


def ancienne_url_app(app_id, domaine=None) -> str:
    """Ancienne adresse publique encore acceptee, ou chaine vide.

    FabHome repond toujours sur ``https://fabsuite.<domaine>`` : les liens
    deja partages ne cassent pas. Les quatre autres applications n'ont pas
    d'ancien nom.
    """
    if domaine is None:
        domaine = os.environ.get(ENV_DOMAINE, "")
    base = normaliser_domaine(domaine)
    cle = str(app_id or "").strip().lower()
    anciens = ANCIENS_SOUS_DOMAINES.get(cle, ())
    if not base or not anciens:
        return ""
    ancien = anciens[0]
    hote = base if base == ancien or base.startswith(ancien + ".") else f"{ancien}.{base}"
    return f"{SCHEMA}://{hote}"


def urls_suite(domaine=None) -> dict[str, str]:
    """Adresses des cinq applications, dans l'ordre d'affichage.

    Chaque valeur est vide quand aucun domaine n'est deduit.
    """
    return {app_id: url_app(app_id, domaine) for app_id in APP_IDS}


def url_retour_oidc(app_id, domaine=None, chemin: str = CHEMIN_RETOUR_OIDC) -> str:
    """URL de retour SSO deduite, ou chaine vide sans domaine."""
    base = url_app(app_id, domaine)
    if not base:
        return ""
    return base + ("/" + str(chemin or "").lstrip("/") if chemin else "")
