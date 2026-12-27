"""Politique d'accès de la suite : quelles actions demandent le mot de passe.

Un catalogue unique décrit chaque action (identifiant, libellé lisible,
application, niveau par défaut). Les niveaux sont :

- ``free`` : aucun mot de passe pour cette action ;
- ``checked`` : mot de passe demandé avant l'action, l'administrateur peut
  décocher l'action ;
- ``locked`` : action non décochable, l'API refuse de la désactiver ; elle
  reste protégée par le déverrouillage admin comme les actions cochées.

Les choix de l'administrateur sont stockés dans un petit fichier JSON partagé
par les cinq applications (``/suite-admin/run/access_policy.json`` en
déploiement, déduit de ``FABSUITE_ADMIN_SOCKET``). Le fichier ne contient que
les écarts par rapport aux défauts du catalogue ; sans fichier, le comportement
est celui des défauts documentés.

Une confirmation réussie déverrouille l'accès admin pour
``FABSUITE_ADMIN_UNLOCK_MINUTES`` (30 minutes par défaut, 0 désactive le
verrou) : la garde, les exports et le préflight reconnaissent cet horodatage
``admin_unlocked_at`` sans redemander le mot de passe à chaque navigation ou
requête de fond. L'API délivre aussi un jeton court lié à l'action. Les copies
de ``fabsuite_core`` doivent rester identiques octet pour octet dans les cinq
applications.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    has_app_context,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .pronote import enabled as pronote_enabled

logger = logging.getLogger(__name__)

LEVEL_FREE = "free"
LEVEL_CHECKED = "checked"
LEVEL_LOCKED = "locked"
LEVELS = (LEVEL_FREE, LEVEL_CHECKED, LEVEL_LOCKED)
LEVEL_LABELS = {
    LEVEL_FREE: "Libre",
    LEVEL_CHECKED: "Coché",
    LEVEL_LOCKED: "Toujours protégé",
}

PRONOTE_ACTION_IDS = frozenset({
    "pretgo.tournee.refresh",
    "pretgo.annuaire.sync",
})

POLICY_ENV = "FABSUITE_ACCESS_POLICY_FILE"
POLICY_FILENAME = "access_policy.json"
POLICY_VERSION = 1

ACTION_TOKEN_HEADER = "X-FabSuite-Access-Token"
ACTION_FORM_FIELD = "_fabsuite_access_token"
ACTION_TOKEN_SALT = "fabsuite-access-action"
ACTION_TOKEN_MAX_AGE = 180
SESSION_UNLOCK_KEY = "admin_unlocked_at"
CONFIRM_PATH = "/acces-admin/api/confirmer"
PAGE_PATH = "/acces-admin"

APP_ORDER = (
    "fabtrack",
    "pretgo",
    "fabinventory",
    "fabboard",
    "fabhome",
    "suite",
)

APP_META = {
    "fabtrack": {
        "label": "FabTrack (atelier)",
        "name": "FabTrack",
        "accent": "#8FD9B6",
        "fort": "#0E7C5A",
    },
    "pretgo": {
        "label": "PretGo (comptoir prêts)",
        "name": "PretGo",
        "accent": "#75c4ed",
        "fort": "#0369a1",
    },
    "fabinventory": {
        "label": "FabInventory (masters et logiciels)",
        "name": "FabInventory",
        "accent": "#fea087",
        "fort": "#9a3412",
    },
    "fabboard": {
        "label": "FabBoard (écran d'affichage)",
        "name": "FabBoard",
        "accent": "#caade5",
        "fort": "#6b21a8",
        "free_note": "L'écran tourne seul, rien à faire au quotidien.",
    },
    "fabhome": {
        "label": "FabHome (accueil et lanceur)",
        "name": "FabHome",
        "accent": "#f9dd70",
        "fort": "#a16207",
    },
    "suite": {
        "label": "Partout dans la Suite",
        "name": "Partout dans la Suite",
        "accent": "#c9ccd1",
        "fort": "#292d30",
    },
}


def _action(action_id, app, label, default):
    return {
        "id": action_id,
        "app": app,
        "label": label,
        "default": default,
    }


ACTIONS = (
    # ── FabTrack (atelier) ────────────────────────────────────────────────
    _action(
        "fabtrack.mission.create",
        "fabtrack",
        "Créer une saisie de mission avec ses étapes",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.mission.edit",
        "fabtrack",
        "Modifier une saisie",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.mission.steps",
        "fabtrack",
        "Ajouter ou modifier une étape",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.consumption.create",
        "fabtrack",
        "Saisir une consommation (matière, surface, grammage)",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.stock.movement",
        "fabtrack",
        "Entrée ou sortie de stock (mouvement rapide)",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.machine.status",
        "fabtrack",
        "Mettre une machine en panne, disponible ou en maintenance",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.consult",
        "fabtrack",
        "Consulter, filtrer, trier, imprimer à l'écran",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.draft.referent_class",
        "fabtrack",
        "Changer de référent ou de classe sur une saisie en cours",
        LEVEL_FREE,
    ),
    _action(
        "fabtrack.mission.delete",
        "fabtrack",
        "Supprimer une mission ou une étape",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.consumption.edit",
        "fabtrack",
        "Supprimer ou corriger une consommation déjà enregistrée",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.stock.inventory.validate",
        "fabtrack",
        "Valider un inventaire de stock",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.ref.manage",
        "fabtrack",
        "Gérer les services, types d'activité, catégories et la correspondance Annuaire (classes, référents et préparateurs en lecture seule)",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.machine.material.manage",
        "fabtrack",
        "Gérer les machines, les matériaux, la matrice de compatibilité",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.stock.manage",
        "fabtrack",
        "Gérer les articles, fournisseurs et catégories de stock (ajouter, modifier, archiver)",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.custom.settings",
        "fabtrack",
        "Champs personnalisés, année scolaire, seuils des statistiques",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.import.csv",
        "fabtrack",
        "Importer un CSV",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.image.library",
        "fabtrack",
        "Ajouter ou supprimer une image de la bibliothèque",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.ref.bulk",
        "fabtrack",
        "Suppression de masse ou remplacement d'une valeur dans un référentiel",
        LEVEL_CHECKED,
    ),
    _action(
        "fabtrack.settings",
        "fabtrack",
        "Paramètres de l'app et mise en place initiale (setup)",
        LEVEL_LOCKED,
    ),
    _action(
        "fabtrack.backup",
        "fabtrack",
        "Sauvegardes (créer, importer, supprimer)",
        LEVEL_LOCKED,
    ),
    _action(
        "fabtrack.restore",
        "fabtrack",
        "Restaurer une sauvegarde",
        LEVEL_LOCKED,
    ),
    _action(
        "fabtrack.reset",
        "fabtrack",
        "Réinitialiser la base",
        LEVEL_LOCKED,
    ),
    _action(
        "fabtrack.demo",
        "fabtrack",
        "Générer des données de démonstration",
        LEVEL_LOCKED,
    ),
    # ── PretGo (comptoir prêts) ───────────────────────────────────────────
    _action("pretgo.loan.create", "pretgo", "Créer un prêt", LEVEL_FREE),
    _action(
        "pretgo.loan.return",
        "pretgo",
        "Enregistrer un retour, objet par objet ou retour de masse",
        LEVEL_FREE,
    ),
    _action("pretgo.loan.extend", "pretgo", "Prolonger un prêt", LEVEL_FREE),
    _action(
        "pretgo.loan.edit",
        "pretgo",
        "Corriger un prêt existant",
        LEVEL_FREE,
    ),
    _action(
        "pretgo.reservation.edit",
        "pretgo",
        "Créer, modifier ou annuler une réservation",
        LEVEL_FREE,
    ),
    _action(
        "pretgo.zebra.print",
        "pretgo",
        "Imprimer une étiquette Zebra",
        LEVEL_FREE,
    ),
    _action(
        "pretgo.tournee.refresh",
        "pretgo",
        "Rafraîchir la tournée du jour",
        LEVEL_FREE,
    ),
    _action("pretgo.loan.delete", "pretgo", "Supprimer un prêt", LEVEL_CHECKED),
    _action(
        "pretgo.reservation.delete",
        "pretgo",
        "Supprimer une réservation",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.people.manage",
        "pretgo",
        "Correspondance Annuaire de PretGo (rapprocher, importer, relancer)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.people.categories",
        "pretgo",
        "Catégories de personnes",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.inventory.manage",
        "pretgo",
        "Inventaire du matériel (ajouter, modifier, supprimer, catégories, lieux, photos, import)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.annuaire.sync",
        "pretgo",
        "Annuaire (lancer une synchronisation)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.redlist.manage",
        "pretgo",
        "Liste rouge (ajouter ou retirer une personne)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.loan.custom_fields",
        "pretgo",
        "Champs personnalisés des prêts",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.settings",
        "pretgo",
        "Réglages (Zebra, rappels par mail)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.rentree",
        "pretgo",
        "Rentrée (retour groupé)",
        LEVEL_CHECKED,
    ),
    _action(
        "pretgo.backup.restore",
        "pretgo",
        "Restaurer une sauvegarde",
        LEVEL_LOCKED,
    ),
    _action(
        "pretgo.reset",
        "pretgo",
        "Réinitialiser la base (totale ou partielle)",
        LEVEL_LOCKED,
    ),
    _action(
        "pretgo.demo",
        "pretgo",
        "Générer des données de démonstration",
        LEVEL_LOCKED,
    ),
    # ── FabInventory (masters et logiciels) ───────────────────────────────
    _action(
        "fabinventory.master.create_edit",
        "fabinventory",
        "Créer un master, le modifier, suivre son avancement",
        LEVEL_FREE,
    ),
    _action(
        "fabinventory.master.software",
        "fabinventory",
        "Ajouter un logiciel à un master, marquer présent ou absent",
        LEVEL_FREE,
    ),
    _action(
        "fabinventory.preparation",
        "fabinventory",
        "Cocher les importants, préparer une liste de préparation, appliquer un pack minimal",
        LEVEL_FREE,
    ),
    _action(
        "fabinventory.roadmap.edit",
        "fabinventory",
        "Ajouter ou modifier un élément de feuille de route",
        LEVEL_FREE,
    ),
    _action(
        "fabinventory.snapshot",
        "fabinventory",
        "Prendre un snapshot et le supprimer",
        LEVEL_FREE,
    ),
    _action(
        "fabinventory.master.delete",
        "fabinventory",
        "Supprimer un master",
        LEVEL_CHECKED,
    ),
    _action(
        "fabinventory.master.software.remove",
        "fabinventory",
        "Retirer un logiciel ajouté à la main dans un master",
        LEVEL_CHECKED,
    ),
    _action(
        "fabinventory.preparation.delete",
        "fabinventory",
        "Supprimer un élément de feuille de route, du pack minimal ou une liste de préparation",
        LEVEL_CHECKED,
    ),
    _action(
        "fabinventory.request.review",
        "fabinventory",
        "Valider ou refuser une demande d'installation",
        LEVEL_CHECKED,
    ),
    _action(
        "fabinventory.admin.catalog",
        "fabinventory",
        "Catalogue des logiciels (ajouter, modifier, supprimer, versions, plugins, alias)",
        LEVEL_LOCKED,
    ),
    _action(
        "fabinventory.admin.space",
        "fabinventory",
        "Wiki, paramètres, comptes, journal",
        LEVEL_LOCKED,
    ),
    _action(
        "fabinventory.admin.trash",
        "fabinventory",
        "Corbeille (restaurer ou purger)",
        LEVEL_LOCKED,
    ),
    _action(
        "fabinventory.admin.backup",
        "fabinventory",
        "Sauvegarde, restauration, réindexation",
        LEVEL_LOCKED,
    ),
    # ── FabBoard (écran d'affichage) ──────────────────────────────────────
    _action(
        "fabboard.slide.manage",
        "fabboard",
        "Créer, modifier, supprimer, réordonner une diapo",
        LEVEL_CHECKED,
    ),
    _action(
        "fabboard.media.manage",
        "fabboard",
        "Envoyer ou supprimer une image ou une vidéo",
        LEVEL_CHECKED,
    ),
    _action(
        "fabboard.source.manage",
        "fabboard",
        "Sources de données (ajouter, modifier, supprimer, tester, resynchroniser, vider le cache)",
        LEVEL_CHECKED,
    ),
    _action(
        "fabboard.settings",
        "fabboard",
        "Paramètres et thème de l'écran",
        LEVEL_CHECKED,
    ),
    _action(
        "fabboard.slides.delete_all",
        "fabboard",
        "Supprimer toutes les diapos",
        LEVEL_LOCKED,
    ),
    _action(
        "fabboard.demo",
        "fabboard",
        "Générer les diapos de démonstration",
        LEVEL_LOCKED,
    ),
    # ── FabHome (accueil et lanceur) ──────────────────────────────────────
    _action(
        "fabhome.dashboard.use",
        "fabhome",
        "Ouvrir le tableau de bord et les applis",
        LEVEL_FREE,
    ),
    _action(
        "fabhome.profile.display",
        "fabhome",
        "Changer d'ambiance",
        LEVEL_FREE,
    ),
    _action("fabhome.theme", "fabhome", "Choisir le thème", LEVEL_FREE),
    _action(
        "fabhome.shortcuts.manage",
        "fabhome",
        "Ajouter, modifier, supprimer ou déplacer un raccourci ou un groupe de raccourcis",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.dashboard.manage",
        "fabhome",
        "Ajouter, modifier, supprimer une page ou un widget du tableau de bord",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.suite_apps.manage",
        "fabhome",
        "Gérer les applis de la Suite affichées",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.services.manage",
        "fabhome",
        "Gérer les services (adresses, test de connexion)",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.profiles.manage",
        "fabhome",
        "Créer ou supprimer une ambiance",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.config.import_icon",
        "fabhome",
        "Importer la configuration, envoyer une icône",
        LEVEL_CHECKED,
    ),
    _action(
        "fabhome.secure_access",
        "fabhome",
        "Accès sécurisé (HTTPS, certificat)",
        LEVEL_LOCKED,
    ),
    # ── Partout dans la Suite ─────────────────────────────────────────────
    _action(
        "suite.accounts_postes",
        "suite",
        "Gérer les comptes et les postes",
        LEVEL_LOCKED,
    ),
    _action(
        "suite.all_data",
        "suite",
        "Sauvegarder, restaurer, exporter toutes les données",
        LEVEL_LOCKED,
    ),
    _action(
        "suite.screen_export",
        "suite",
        "Exporter les données depuis un écran (CSV, PDF)",
        LEVEL_CHECKED,
    ),
)

ACTIONS_BY_ID = {entry["id"]: entry for entry in ACTIONS}
_POLICY_LOCK = threading.RLock()


class PolitiqueErreur(ValueError):
    """Erreur lisible de la politique d'accès."""

    def __init__(self, message, code="invalid"):
        super().__init__(message)
        self.message = message
        self.code = code


# ─────────────────────────────────────────────────────────────────────────────
#  Catalogue et défauts
# ─────────────────────────────────────────────────────────────────────────────


def catalogue():
    """Copie du catalogue ordonné des actions."""
    return [dict(entry) for entry in ACTIONS]


def action(action_id):
    """Description d'une action, ou ``None`` si elle est inconnue."""
    entry = ACTIONS_BY_ID.get(str(action_id or ""))
    return dict(entry) if entry else None


def niveau_defaut(action_id):
    entry = ACTIONS_BY_ID.get(str(action_id or ""))
    return entry["default"] if entry else None


def app_meta(app_id):
    return dict(APP_META.get(app_id) or {"label": app_id, "name": app_id})


# ─────────────────────────────────────────────────────────────────────────────
#  Stockage partagé
# ─────────────────────────────────────────────────────────────────────────────


def chemin_politique(chemin=None):
    """Chemin du fichier partagé.

    Priorité : chemin explicite, configuration de l'application, variable
    d'environnement dédiée, dossier de la socket de l'agent des mots de passe
    (``/suite-admin/run`` en déploiement), puis repli local fourni par
    l'application.
    """
    if chemin:
        return Path(str(chemin)).expanduser()
    if has_app_context():
        configured = current_app.config.get(POLICY_ENV)
        if configured:
            return Path(str(configured)).expanduser()
    env_value = (os.environ.get(POLICY_ENV) or "").strip()
    if env_value:
        return Path(env_value).expanduser()
    socket_path = (os.environ.get("FABSUITE_ADMIN_SOCKET") or "").strip()
    if socket_path:
        return Path(socket_path).expanduser().parent / POLICY_FILENAME
    if has_app_context():
        fallback = current_app.config.get("FABSUITE_ACCESS_POLICY_FALLBACK")
        if fallback:
            return Path(str(fallback)).expanduser()
    return Path.cwd() / POLICY_FILENAME


def _lire_donnees(chemin):
    path = Path(chemin)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("Politique d'accès illisible : %s", path)
        return {}
    if not isinstance(data, dict):
        return {}
    raw = data.get("overrides")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        return {}
    overrides = {}
    for action_id, level in raw.items():
        entry = ACTIONS_BY_ID.get(str(action_id))
        if not entry or entry["default"] == LEVEL_LOCKED:
            continue
        if level not in (LEVEL_FREE, LEVEL_CHECKED):
            continue
        overrides[entry["id"]] = level
    return overrides


def lire_surcharges(chemin=None):
    """Surcharges valides enregistrées (``{id: free|checked}``)."""
    return _lire_donnees(chemin_politique(chemin))


def _ecrire_surcharges(surcharges, chemin=None):
    path = chemin_politique(chemin)
    payload = {
        "version": POLICY_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "overrides": dict(sorted(surcharges.items())),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=".access-policy-", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise PolitiqueErreur(
            "Impossible d'enregistrer la politique d'accès : dossier non accessible.",
            "write_failed",
        ) from exc


def niveau(action_id, surcharges=None, chemin=None):
    """Niveau effectif d'une action : défaut verrouillé ou surcharge valide."""
    entry = ACTIONS_BY_ID.get(str(action_id or ""))
    if not entry:
        return None
    if entry["default"] == LEVEL_LOCKED:
        return LEVEL_LOCKED
    if surcharges is None:
        surcharges = lire_surcharges(chemin)
    level = surcharges.get(entry["id"], entry["default"])
    if level not in (LEVEL_FREE, LEVEL_CHECKED):
        level = entry["default"]
    return level


def modifier_niveaux(changements, chemin=None):
    """Applique un ensemble de changements en une seule écriture atomique.

    ``changements`` est un dictionnaire ``{action_id: level}``. Tous les
    changements sont validés avant d'écrire : une action inconnue, un niveau
    invalide ou une tentative de désactiver une action toujours protégée
    n'écrit rien et lève :class:`PolitiqueErreur`.
    """
    if not isinstance(changements, dict) or not changements:
        raise PolitiqueErreur("Aucune action à enregistrer.", "empty")
    replaces = {}
    for raw_id, raw_level in changements.items():
        action_id = str(raw_id or "").strip()
        entry = ACTIONS_BY_ID.get(action_id)
        if not entry:
            raise PolitiqueErreur(f"Action inconnue : {action_id}.", "unknown_action")
        level = str(raw_level or "").strip()
        if level not in LEVELS:
            raise PolitiqueErreur(
                "Niveau invalide : utilisez libre ou coché.", "invalid_level"
            )
        if entry["default"] == LEVEL_LOCKED:
            if level == LEVEL_LOCKED:
                continue
            raise PolitiqueErreur(
                "Cette action est toujours protégée : elle ne peut pas être désactivée.",
                "action_locked",
            )
        if level == LEVEL_LOCKED:
            raise PolitiqueErreur(
                "Une action libre ou proposée ne peut pas devenir toujours protégée.",
                "invalid_level",
            )
        if level == entry["default"]:
            replaces[action_id] = None
        else:
            replaces[action_id] = level

    with _POLICY_LOCK:
        surcharges = lire_surcharges(chemin)
        for action_id, level in replaces.items():
            if level is None:
                surcharges.pop(action_id, None)
            else:
                surcharges[action_id] = level
        if replaces:
            _ecrire_surcharges(surcharges, chemin)
    return {
        action_id: niveau(action_id, surcharges)
        for action_id in changements
        if action_id in ACTIONS_BY_ID
    }


def enregistrer_niveau(action_id, level, chemin=None):
    result = modifier_niveaux({action_id: level}, chemin)
    return result[str(action_id)]


def reinitialiser(chemin=None):
    """Efface toutes les surcharges : retour aux défauts du catalogue."""
    with _POLICY_LOCK:
        _ecrire_surcharges({}, chemin)
    return {}


def politique_complete(chemin=None):
    """Politique prête pour l'API et la page de réglages."""
    surcharges = lire_surcharges(chemin)
    apps = []
    for app_id in APP_ORDER:
        meta = app_meta(app_id)
        rows = []
        for entry in ACTIONS:
            if entry["app"] != app_id:
                continue
            if entry["id"] in PRONOTE_ACTION_IDS and not pronote_enabled():
                continue
            level = (
                LEVEL_LOCKED
                if entry["default"] == LEVEL_LOCKED
                else surcharges.get(entry["id"], entry["default"])
            )
            rows.append(
                {
                    "id": entry["id"],
                    "app": app_id,
                    "label": entry["label"],
                    "default": entry["default"],
                    "defaut": entry["default"],
                    "level": level,
                    "niveau": level,
                    "locked": entry["default"] == LEVEL_LOCKED,
                    "verrouille": entry["default"] == LEVEL_LOCKED,
                    "overridden": entry["id"] in surcharges,
                    "modifie": entry["id"] in surcharges,
                }
            )
        apps.append(
            {
                "id": app_id,
                "label": meta["label"],
                "name": meta.get("name", app_id),
                "free_note": meta.get("free_note", ""),
                "actions": rows,
            }
        )
    return {"apps": apps, "overrides": surcharges, "levels": list(LEVELS)}


# ─────────────────────────────────────────────────────────────────────────────
#  Jeton court de confirmation
# ─────────────────────────────────────────────────────────────────────────────


def _serialiseur():
    secret = current_app.secret_key
    if isinstance(secret, bytes):
        secret = secret.decode("utf-8", errors="replace")
    return URLSafeTimedSerializer(str(secret), salt=ACTION_TOKEN_SALT)


def signer_jeton(action_id):
    return _serialiseur().dumps({"a": str(action_id)})


def verifier_jeton(action_id, token):
    if not token:
        return False
    try:
        payload = _serialiseur().loads(
            str(token), max_age=ACTION_TOKEN_MAX_AGE
        )
    except (BadSignature, SignatureExpired):
        return False
    except Exception:
        return False
    return isinstance(payload, dict) and str(payload.get("a")) == str(action_id)


def jeton_requete():
    token = request.headers.get(ACTION_TOKEN_HEADER)
    if token:
        return token.strip()
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        try:
            return (request.form.get(ACTION_FORM_FIELD) or "").strip()
        except Exception:
            return ""
    return ""


# ─────────────────────────────────────────────────────────────────────────────
#  Garde des routes
# ─────────────────────────────────────────────────────────────────────────────


def _est_admin_connecte():
    try:
        from .auth import _is_logged_in

        return bool(_is_logged_in())
    except Exception:
        return False


def _est_poste_valide():
    try:
        from .poste import poste_courant

        return bool(poste_courant())
    except Exception:
        return False


def _requete_authentifiee():
    return _est_admin_connecte() or _est_poste_valide()


def _deverrouillage_admin_encore_valide():
    """Vrai si le déverrouillage admin de la session n'a pas expiré.

    La connexion locale, OIDC, la session partagée et une confirmation
    réussie posent ``admin_unlocked_at``. La règle d'expiration est celle de
    ``fabsuite_core.auth`` (``FABSUITE_ADMIN_UNLOCK_MINUTES``, 30 minutes par
    défaut ; 0 désactive le verrou) : un seul endroit la définit.
    """
    try:
        from .auth import deverrouillage_admin_valide

        return bool(deverrouillage_admin_valide())
    except Exception:
        return False


def _accepte_json():
    if request.path == "/api" or "/api/" in request.path:
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    # Un fetch de page (même vers une URL HTML interceptée par acces.js) n'est
    # pas une navigation : il attend la réponse JSON pour ouvrir la fenêtre.
    mode = (request.headers.get("Sec-Fetch-Mode") or "").strip().lower()
    if mode and mode != "navigate":
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _retour_sur(valeur):
    from .security import chemin_interne

    return chemin_interne(valeur or "") or "/"


_WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def _resoudre_mapping(mapped, args=None):
    """Transforme un mapping d'endpoint en liste d'identifiants d'action."""
    if callable(mapped):
        if args is not None:
            try:
                mapped = mapped(args)
            except TypeError:
                mapped = mapped()
        else:
            mapped = mapped()
    if not mapped:
        return []
    if isinstance(mapped, str):
        return [mapped]
    return [str(item) for item in mapped if item]


def _routes_pour_requete(method):
    if method in _WRITE_METHODS:
        return current_app.config.get("FABSUITE_ACCESS_ROUTES") or {}, "write"
    if method == "GET":
        return (
            current_app.config.get("FABSUITE_ACCESS_EXPORT_ROUTES") or {},
            "export",
        )
    return {}, None


def _action_et_niveau(action_ids):
    action_id = None
    level = None
    for candidate in action_ids:
        candidate_level = niveau(candidate)
        if candidate_level and candidate_level != LEVEL_FREE:
            action_id = candidate
            level = candidate_level
            if candidate_level == LEVEL_LOCKED:
                break
    return action_id, level


def init_access_policy(
    app,
    *,
    app_name="",
    action_routes=None,
    export_routes=None,
    droit_routes=None,
    fallback_file=None,
    accent=None,
    confirm_password=None,
):
    """Installe la garde commune sur les routes d'écriture et les exports.

    ``action_routes`` associe un nom d'endpoint Flask à un identifiant
    d'action (ou à une fonction qui renvoie cet identifiant, ou ``None`` pour
    laisser passer une requête d'authentification). La garde s'applique aux
    méthodes d'écriture (POST, PUT, PATCH, DELETE) : niveau libre, elle laisse
    passer ; niveau coché ou verrouillé, elle exige un jeton de confirmation
    obtenu avec le mot de passe admin.

    ``export_routes`` fait la même chose pour les routes GET de téléchargement
    (CSV, PDF). Le jeton est envoyé dans l'en-tête ``X-FabSuite-Access-Token``
    par ``acces.js`` après la fenêtre de confirmation, et la route refuse sans
    jeton même en GET direct.

    ``droit_routes`` associe un endpoint (toutes méthodes, lectures
    comprises) à une action du profil Annuaire ou à une liste d'actions dont
    une suffit. Un compte Keycloak connecté sans ce droit reçoit un refus
    clair (page HTML ou JSON) au lieu de la page ou de l'action. La même
    vérification s'applique aux écritures et aux exports mappés, même quand
    l'action est de niveau libre : un compte sans profil ne peut plus rien
    écrire. Le compte admin partagé et la session locale gardent tous les
    droits.

    ``confirm_password`` remplace la vérification par défaut (fichier
    ``admin_auth.json`` du noyau) pour une application qui garde son propre
    compte admin, comme FabInventory.
    """
    app.config["FABSUITE_ACCESS_APP"] = app_name
    app.config["FABSUITE_ACCESS_ROUTES"] = dict(action_routes or {})
    app.config["FABSUITE_ACCESS_EXPORT_ROUTES"] = dict(export_routes or {})
    app.config["FABSUITE_DROITS_ROUTES"] = dict(droit_routes or {})
    if fallback_file:
        app.config["FABSUITE_ACCESS_POLICY_FALLBACK"] = str(fallback_file)
    if accent:
        app.config["FABSUITE_ACCESS_ACCENT"] = accent
    if confirm_password is not None:
        app.config["FABSUITE_ACCESS_CONFIRM_PASSWORD"] = confirm_password
    app.extensions["fabsuite_access_routes"] = dict(action_routes or {})
    app.extensions["fabsuite_access_export_routes"] = dict(export_routes or {})
    app.extensions["fabsuite_droit_routes"] = dict(droit_routes or {})

    @app.before_request
    def _appliquer_politique_acces():
        from .droits import a_droit, droits_utilisateur, est_admin_suite, refus_droit

        endpoint = request.endpoint or ""
        routes, mode = _routes_pour_requete(request.method)
        if mode is None:
            routes, mode = {}, None

        actions_droit = []
        # 1. Droits du profil Annuaire : pages, lectures et API comprises.
        if _est_admin_connecte():
            droits_routes = current_app.config.get("FABSUITE_DROITS_ROUTES") or {}
            mapped_droit = droits_routes.get(endpoint)
            if mapped_droit:
                actions_droit = _resoudre_mapping(mapped_droit, request.args)
                if actions_droit and not any(
                    a_droit(action) for action in actions_droit
                ):
                    return refus_droit(actions_droit[0])

        if mode is None:
            return None
        mapped = routes.get(endpoint)
        action_ids = _resoudre_mapping(
            mapped, request.args if mode == "export" else None
        )

        # Compte Keycloak ordinaire (hors admin partagé et session locale de
        # secours) : le profil de l'Annuaire fait foi. S'il couvre l'action,
        # l'action est ouverte sans demander le mot de passe administrateur
        # local ; les actions d'export restent soumises à leur propre droit
        # (suite.screen_export).
        profil_ordinaire = (
            _est_admin_connecte()
            and bool(session.get("oidc_sub"))
            and not est_admin_suite()
            and droits_utilisateur() is not None
        )
        if profil_ordinaire:
            if actions_droit:
                if action_ids:
                    couvertes = set(str(a) for a in actions_droit)
                    annuaire_ok = any(a.startswith("annuaire.") for a in couvertes)
                    manquantes = [
                        a for a in action_ids
                        if a not in couvertes
                        and not (annuaire_ok and str(a).startswith("fabhome."))
                    ]
                    if manquantes and not any(a_droit(a) for a in manquantes):
                        return refus_droit(manquantes[0])
                return None
            if action_ids:
                if not any(a_droit(action) for action in action_ids):
                    return refus_droit(action_ids[0])
                return None

        # 2. Actions mappées (écritures, exports) : un compte connecté sans
        # aucun des droits correspondants est refusé, même si l'action est
        # de niveau libre.
        if (
            mode in ("write", "export")
            and action_ids
            and _est_admin_connecte()
            and not any(a_droit(action) for action in action_ids)
        ):
            return refus_droit(action_ids[0])
        # Un même endpoint peut relever de plusieurs actions du document
        # (par exemple modifier une saisie ou changer son référent/classe).
        action_id, level = _action_et_niveau(action_ids)
        if not action_id or not level:
            return None
        view = current_app.view_functions.get(endpoint)
        if mode == "write" and not _requete_authentifiee():
            # Sans session admin ni poste valide, les contrôles
            # d'authentification existants gardent la main (401 JSON ou
            # redirection vers la connexion).
            return None
        if (
            _requete_authentifiee()
            and mode in ("write", "export")
            and getattr(view, "fabsuite_admin_required", False)
            and not _est_admin_connecte()
        ):
            # Un poste de comptoir n'a pas accès à cette action : laisser le
            # contrôle d'authentification existant répondre (401 ou redirection)
            # au lieu de demander un mot de passe qui ne l'ouvrirait pas.
            return None
        token = jeton_requete()
        if token:
            # Un jeton explicite doit être valide : un jeton étranger ou
            # expiré ne doit pas servir de prétexte pour contourner la garde.
            if verifier_jeton(action_id, token):
                return None
        elif _deverrouillage_admin_encore_valide():
            # Le déverrouillage admin (30 min par défaut) couvre toutes les
            # actions protégées, sans nouvelle fenêtre à chaque page ou
            # requête de fond.
            return None
        entry = ACTIONS_BY_ID.get(action_id) or {}
        message = (
            f"Mot de passe administrateur demandé pour : "
            f"{entry.get('label') or action_id}."
        )
        payload = {
            "ok": False,
            "code": "access_password_required",
            "password_required": True,
            "action_id": action_id,
            "action_label": entry.get("label") or action_id,
            "app": entry.get("app") or app_name,
            "level": level,
            "error": message,
            "confirm_url": url_for("fabsuite_acces.api_confirmer"),
        }
        if _accepte_json():
            return jsonify(payload), 403
        return (
            render_template(
                "fabsuite_acces/confirmation_requise.html",
                action_label=entry.get("label") or action_id,
                message=message,
                back_url=_retour_sur(request.referrer and "/"),
            ),
            403,
        )


# ─────────────────────────────────────────────────────────────────────────────
#  Blueprint : page de réglages et API
# ─────────────────────────────────────────────────────────────────────────────


def _confirmer_mot_de_passe(password):
    hook = current_app.config.get("FABSUITE_ACCESS_CONFIRM_PASSWORD")
    try:
        if callable(hook):
            result = hook(password)
            if isinstance(result, (tuple, list)) and len(result) == 2:
                return bool(result[0]), str(result[1] or "")
            return False, "La confirmation du mot de passe est indisponible."
        from .auth import confirmer_mot_de_passe_admin

        return confirmer_mot_de_passe_admin(password)
    except Exception:
        return False, "La confirmation du mot de passe est indisponible."


def create_access_blueprint():
    """Blueprint commun : page de réglages, API et confirmation ponctuelle."""
    from .auth import admin_required

    bp = Blueprint(
        "fabsuite_acces",
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/fabsuite/acces",
    )

    def _accent():
        return current_app.config.get("FABSUITE_ACCESS_ACCENT") or "#8FD9B6"

    def _droit_suite_requis(view):
        """Réglages de la politique d'accès : droit global réservé aux admins."""
        @wraps(view)
        def decorated(*args, **kwargs):
            from .droits import a_droit, refus_droit

            if _est_admin_connecte() and not a_droit("suite.all_data"):
                return refus_droit("suite.all_data")
            return view(*args, **kwargs)

        decorated.fabsuite_admin_required = True
        return decorated

    @bp.route(PAGE_PATH)
    @admin_required
    @_droit_suite_requis
    def page():
        retour = _retour_sur(request.args.get("retour"))
        data = politique_complete()
        for app in data["apps"]:
            app["sections"] = {
                LEVEL_FREE: [],
                LEVEL_CHECKED: [],
                LEVEL_LOCKED: [],
            }
            for row in app["actions"]:
                app["sections"][row["level"]].append(row)
        return render_template(
            "fabsuite_acces/page.html",
            apps=data["apps"],
            retour=retour,
            accent=_accent(),
            apps_meta=APP_META,
            message="Les réglages par défaut sont rétablis."
            if request.args.get("reinitialise")
            else "",
        )

    @bp.route("/acces-admin/api/verifier", methods=["GET"])
    def api_verifier():
        """Indique si une action demande un mot de passe.

        Le script des formulaires et des exports vérifie avant d'intercepter :
        une action libre ou exemptée garde le comportement natif. Un appel
        direct par ``action_id`` sert aux exports générés dans le navigateur.
        """
        from urllib.parse import parse_qsl, urlsplit

        from werkzeug.datastructures import MultiDict

        action_direct = (request.args.get("action_id") or "").strip()
        if action_direct:
            entry = ACTIONS_BY_ID.get(action_direct)
            if not entry:
                return jsonify(ok=True, requires_password=False)
            level = niveau(action_direct)
            if level == LEVEL_FREE:
                return jsonify(ok=True, requires_password=False)
            if _deverrouillage_admin_encore_valide():
                return jsonify(ok=True, requires_password=False)
            label = entry.get("label") or action_direct
            return jsonify(
                ok=True,
                requires_password=True,
                action_id=action_direct,
                action_label=label,
                app=entry.get("app")
                or current_app.config.get("FABSUITE_ACCESS_APP")
                or "",
                level=level,
                error=f"Mot de passe administrateur demandé pour : {label}.",
                confirm_url=url_for("fabsuite_acces.api_confirmer"),
            )

        if not _requete_authentifiee():
            return jsonify(ok=True, requires_password=False)
        method = (request.args.get("method") or "POST").upper()
        if method not in ("POST", "PUT", "PATCH", "DELETE", "GET"):
            return jsonify(ok=True, requires_password=False)
        split = urlsplit((request.args.get("path") or "").strip())
        path = split.path or "/"
        query_args = MultiDict(parse_qsl(split.query, keep_blank_values=True))
        try:
            environ = {
                "SERVER_NAME": "localhost",
                "SERVER_PORT": "80",
                "REQUEST_METHOD": method,
                "PATH_INFO": path,
                "QUERY_STRING": split.query,
                "SCRIPT_NAME": "",
                "wsgi.url_scheme": "http",
            }
            endpoint, _ = current_app.url_map.bind_to_environ(environ).match(
                path, method=method
            )
        except Exception:
            return jsonify(ok=True, requires_password=False)
        routes, mode = _routes_pour_requete(method)
        if mode is None:
            return jsonify(ok=True, requires_password=False)
        mapped = routes.get(endpoint or "")
        try:
            action_ids = _resoudre_mapping(
                mapped, query_args if method == "GET" else None
            )
        except Exception:
            action_ids = []
        if not action_ids:
            return jsonify(ok=True, requires_password=False)
        view = current_app.view_functions.get(endpoint or "")
        if (
            getattr(view, "fabsuite_admin_required", False)
            and not _est_admin_connecte()
        ):
            return jsonify(ok=True, requires_password=False)
        action_id, level = _action_et_niveau(action_ids)
        if not action_id or not level:
            return jsonify(ok=True, requires_password=False)
        if _deverrouillage_admin_encore_valide():
            return jsonify(ok=True, requires_password=False)
        entry = ACTIONS_BY_ID.get(action_id) or {}
        label = entry.get("label") or action_id
        return jsonify(
            ok=True,
            requires_password=True,
            action_id=action_id,
            action_label=label,
            app=entry.get("app")
            or current_app.config.get("FABSUITE_ACCESS_APP")
            or "",
            level=level,
            error=f"Mot de passe administrateur demandé pour : {label}.",
            confirm_url=url_for("fabsuite_acces.api_confirmer"),
        )

    @bp.route("/acces-admin/api/policy", methods=["GET"])
    @admin_required
    @_droit_suite_requis
    def api_policy_get():
        return jsonify(ok=True, **politique_complete())

    @bp.route("/acces-admin/api/policy", methods=["PUT"])
    @admin_required
    @_droit_suite_requis
    def api_policy_put():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(
                ok=False,
                code="invalid_body",
                error="Corps JSON invalide.",
            ), 400
        try:
            if isinstance(data.get("actions"), dict):
                niveaux = modifier_niveaux(data["actions"])
                return jsonify(ok=True, niveaux=niveaux)
            action_id = data.get("action_id")
            level = data.get("level", data.get("niveau"))
            if not action_id:
                return jsonify(
                    ok=False,
                    code="missing_action",
                    error="Identifiant d'action manquant.",
                ), 400
            niveau_action = enregistrer_niveau(action_id, level)
            return jsonify(
                ok=True,
                action_id=str(action_id),
                level=niveau_action,
                niveau=niveau_action,
            )
        except PolitiqueErreur as exc:
            return jsonify(
                ok=False,
                code=exc.code,
                error=exc.message,
            ), 400

    @bp.route("/acces-admin/reinitialiser", methods=["POST"])
    @admin_required
    @_droit_suite_requis
    def reinitialiser_page():
        retour = _retour_sur(request.form.get("retour") or request.args.get("retour"))
        try:
            reinitialiser()
        except PolitiqueErreur as exc:
            return render_template(
                "fabsuite_acces/confirmation_requise.html",
                action_label="",
                message=exc.message,
                back_url=retour,
            ), 400
        return redirect(
            url_for("fabsuite_acces.page", retour=retour, reinitialise=1)
        )

    @bp.route("/acces-admin/api/reinitialiser", methods=["POST"])
    @admin_required
    @_droit_suite_requis
    def api_reinitialiser():
        try:
            reinitialiser()
        except PolitiqueErreur as exc:
            return jsonify(ok=False, code=exc.code, error=exc.message), 400
        return jsonify(ok=True)

    @bp.route(CONFIRM_PATH, methods=["POST"])
    def api_confirmer():
        if not _requete_authentifiee():
            return jsonify(
                ok=False,
                code="authentication_required",
                error="Authentification requise.",
            ), 401
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            data = request.form
        action_id = str(data.get("action_id") or "").strip()
        entry = ACTIONS_BY_ID.get(action_id)
        if not entry:
            return jsonify(
                ok=False,
                code="unknown_action",
                error="Action inconnue.",
            ), 400
        level = niveau(action_id)
        if level == LEVEL_FREE:
            return jsonify(
                ok=False,
                code="password_not_needed",
                error="Cette action ne demande pas de mot de passe.",
            ), 400
        password = data.get("password")
        ok, message = _confirmer_mot_de_passe(password)
        if not ok:
            return jsonify(
                ok=False,
                code="access_password_invalid",
                error=message,
            ), 403
        session[SESSION_UNLOCK_KEY] = time.time()
        session["last_activity"] = time.time()
        return jsonify(
            ok=True,
            token=signer_jeton(action_id),
            action_id=action_id,
            expires_in=ACTION_TOKEN_MAX_AGE,
        )

    return bp
