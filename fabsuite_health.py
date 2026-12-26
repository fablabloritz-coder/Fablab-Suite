"""Centre de controle FabSuite : construit le journal de sante et ses actions.

Chaque controle rend un etat lisible (`ok`, `attention`, `blocked`, `info`),
une cause en clair, l'action exacte a faire et les boutons qui la declenchent
depuis le GUI. Le module est pur : il ne lit rien lui-meme, ce qui permet de
tester chaque cas de blocage sans serveur.

Regle de redaction : la cause dit ce qui empeche d'avancer, l'action dit
exactement quoi faire et ou. Un refus ne renvoie jamais l'operateur vers une
ligne de commande : les boutons du GUI executent l'action cote serveur.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit
import unicodedata
from datetime import datetime
from typing import Any, Iterable

import fabsuite_adresses as adresses
import fabsuite_modes as modes


def pronote_enabled(env=None) -> bool:
    """Intégration Pronote coupée par défaut.

    ``env`` permet de lire le fichier d'environnement du serveur (dict de
    ``parse_env`` ou texte brut) ; sans argument, la variable locale sert de
    repli pour les appels hors GUI.
    """
    if env is None:
        value = os.environ.get("FABSUITE_PRONOTE_ENABLED", "")
    else:
        if isinstance(env, str):
            env = parse_env(env)
        value = env.get("FABSUITE_PRONOTE_ENABLED", "")
    return str(value).strip().lower() in {"1", "true", "yes", "on", "oui"}

# Conteneurs attendus, dans l'ordre d'affichage. Le nom Docker peut etre
# prefixe par le projet compose (`fabsuite-fabhome-1`) : on cherche le motif.
APP_CONTAINERS = tuple((app["id"], app["label"]) for app in modes.APPS)

# Les cinq applications sont branchées sur Keycloak. Keycloak ne porte aucun
# rôle : aucun groupe administrateur n'est requis.
OIDC_REQUIRED = ("FABSUITE_OIDC_ISSUER",) + tuple(
    f"{app['env_prefix']}_OIDC_{suffixe}"
    for app in modes.APPS
    for suffixe in ("CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URL")
)

NOTIFY_KEYS = ("FABSUITE_NOTIFY_WEBHOOK_URL", "FABSUITE_NOTIFY_EMAIL")
NOTIFY_EXTRA_KEYS = (
    "FABSUITE_NOTIFY_FORMAT",
    "FABSUITE_NOTIFY_PREFIX",
    "FABSUITE_NOTIFY_SUFFIX",
    "FABSUITE_NOTIFY_MENTION",
)
TIMER_KEYS = ("FABSUITE_BACKUP_ON_CALENDAR", "FABSUITE_VERIFY_ON_CALENDAR")
# Reglages de l'entretien hebdomadaire, enregistres par la carte Entretien de
# l'onglet Sante (meme mecanisme health_save_env que les autres cartes).
MAINTENANCE_KEYS = (
    "FABSUITE_MAINTENANCE_INVALID_AGE_DAYS",
    "FABSUITE_MAINTENANCE_JOURNAL_MAX",
    "FABSUITE_MAINTENANCE_ON_CALENDAR",
)
NOTIFY_FORMATS = ("generic", "discord", "slack")
NOTIFY_MENTIONS = ("none", "everyone", "here")
NOTIFY_FORMAT_LABELS = {
    "generic": "JSON générique",
    "discord": "Discord",
    "slack": "Slack",
}
NOTIFY_LIMIT = 200

# Mode d'exposition choisi dans le centre de controle. Une installation
# anterieure n'a pas cette cle : le mode est alors deduit de FABSUITE_DOMAINE,
# sans erreur et sans ecriture.
EXPOSITION_KEY = modes.EXPOSITION_KEY
EXPOSITION_MODES = modes.EXPOSITIONS
EXPOSITION_LABELS = dict(modes.EXPOSITION_LABELS)


def bind_ip_for_exposition(exposition: str) -> str:
    """Adresse d'ecoute des ports publies, calculee par ``fabsuite_modes``."""
    return modes.bind_ip_for_exposition(exposition)

# Valeurs d'environnement que le GUI peut ecrire depuis le centre de controle.
# Toute autre cle est refusee : ce formulaire ne doit pas devenir un editeur
# d'environnement libre.
EDITABLE_ENV_KEYS = (
    OIDC_REQUIRED
    + ("FABSUITE_OIDC_ENABLED", "FABSUITE_OIDC_CLIENT_SECRET")
    + NOTIFY_KEYS
    + NOTIFY_EXTRA_KEYS
    + TIMER_KEYS
    + MAINTENANCE_KEYS
    + (
        adresses.ENV_DOMAINE,
        EXPOSITION_KEY,
        "TLS_HOST",
        "TLS_CERT_FILE",
        "TLS_KEY_FILE",
        # Adresse locale du serveur, ecrite par le mode simple (jamais un
        # domaine public : controle ci-dessous).
        "FABSUITE_LOCAL_IP",
    )
)


def validate_maintenance_setting(cle: str, texte: str) -> str:
    """Regles des trois reglages de l'entretien, partagees par l'ecriture.

    Le fichier d'environnement est source par bash et le calendrier est ecrit
    tel quel dans l'unite systemd : chaque valeur est refusee si elle sort du
    format attendu, jamais nettoyee en silence.
    """
    valeur = str(texte or "").strip()
    if cle == "FABSUITE_MAINTENANCE_INVALID_AGE_DAYS":
        if not valeur.isdigit() or not 0 <= int(valeur) <= 3650:
            return (
                "L'âge des sauvegardes invalides doit être un nombre de jours "
                "entre 0 et 3650."
            )
    elif cle == "FABSUITE_MAINTENANCE_JOURNAL_MAX":
        if not re.fullmatch(r"[0-9]+[KMG]", valeur):
            return (
                "La taille maximale des journaux doit être un nombre suivi de "
                "K, M ou G (par exemple 300M)."
            )
    elif cle == "FABSUITE_MAINTENANCE_ON_CALENDAR":
        if not re.fullmatch(
            r"Sun \*-\*-\* (?:[01][0-9]|2[0-3]):[0-5][0-9]:00", valeur
        ):
            return (
                "L'heure du dimanche doit être au format « Sun *-*-* HH:MM:00 »."
            )
    return ""


def validate_domain_setting(valeur: str) -> str:
    """Message de refus du domaine public, ou chaine vide si le nom convient.

    Partage avec le formulaire : l'apercu et l'ecriture doivent refuser
    exactement la meme chose.
    """
    return adresses.erreur_domaine(valeur)


def validate_exposition_setting(valeur: str) -> str:
    """Message de refus du mode d'exposition, ou chaine vide s'il convient."""
    return modes.valider_exposition(valeur)


def validate_tls_host_setting(valeur: str) -> str:
    """Nom ou adresse du serveur pour le certificat local, sans port ni schema.

    ``TLS_HOST`` sert de nom par defaut quand un client n'envoie pas de SNI.
    Il ne doit jamais contenir ``http://``, un port ou un chemin : ces valeurs
    finiraient dans un Caddyfile.
    """
    texte = str(valeur or "").strip()
    if not texte:
        return ""
    if "://" in texte:
        return "Retire http:// ou https:// : écris seulement le nom ou l'adresse IP."
    if any(caractere.isspace() for caractere in texte):
        return "Retire les espaces : un nom d'hôte n'en contient pas."
    if "/" in texte or "\\" in texte:
        return "Retire le chemin : écris seulement le nom ou l'adresse IP."
    if ":" in texte and "." in texte and texte.count(":") == 1:
        return "Retire le port : écris seulement le nom ou l'adresse IP."
    if len(texte) > 253:
        return "Le nom d'hôte est trop long."
    if ":" in texte:
        # Une adresse IPv6 valide contient plusieurs deux-points.
        try:
            import ipaddress

            ipaddress.ip_address(texte)
            return ""
        except ValueError:
            return "Adresse IPv6 invalide."
    if texte.lower() == "localhost":
        return ""
    try:
        import ipaddress

        ipaddress.ip_address(texte)
        return ""
    except ValueError:
        pass
    libelles = texte.rstrip(".").lower().split(".")
    if not libelles or any(not libelle for libelle in libelles):
        return "Nom d'hôte invalide."
    for libelle in libelles:
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", libelle):
            return "Nom d'hôte invalide : utilise des lettres, des chiffres et des traits d'union."
    return ""


def validate_tls_path_setting(valeur: str) -> str:
    """Chemin absolu d'un certificat ou d'une cle, ou chaine vide."""
    texte = str(valeur or "").strip()
    if not texte:
        return ""
    if any(ord(caractere) < 32 for caractere in texte):
        return "Le chemin contient un caractère de contrôle."
    if not texte.startswith("/"):
        return "Le chemin doit être absolu, par exemple /etc/caddy/custom/cert.pem."
    if ".." in texte.split("/"):
        return "Le chemin ne doit pas contenir « .. »."
    return ""


def deduce_exposition(env: dict[str, str]) -> tuple[str, bool]:
    """Mode d'exposition d'un fichier lu, calcule par ``fabsuite_modes``."""
    return modes.deduce_exposition(env)


BACKUP_STALE_DAYS = 7

STATE_LABELS = {
    "ok": "OK",
    "attention": "Attention",
    "blocked": "Bloqué",
    "info": "Information",
}

# Applications que FabHome doit connaitre comme sources. Une source absente
# est nommee, au lieu d'etre cachee par un simple comptage.
# FabHome heberge les sources mais ne s'enregistre pas lui-meme :
# autoregister_suite_apps() ne declare que ces quatre applications.
EXPECTED_SOURCES = {
    app_id: nom for app_id, nom in APP_CONTAINERS if app_id != "fabhome"
}


def parse_env(text: str) -> dict[str, str]:
    """Lit un fichier `KEY=valeur` sans interpreter les commentaires."""
    valeurs: dict[str, str] = {}
    for ligne in (text or "").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        cle = cle.strip()
        if not cle:
            continue
        valeur = valeur.strip()
        if len(valeur) >= 2 and valeur[0] == valeur[-1] and valeur[0] in "\"'":
            valeur = valeur[1:-1]
        valeurs[cle] = valeur
    return valeurs


def _button(
    ident: str,
    label: str,
    *,
    danger: bool = False,
    confirm: str = "",
    arg: str = "",
) -> dict[str, Any]:
    return {
        "id": ident,
        "label": label,
        "danger": bool(danger),
        "confirm": confirm,
        "arg": arg,
    }


def _check(
    ident: str,
    label: str,
    state: str,
    *,
    cause: str = "",
    action: str = "",
    detail: str = "",
    buttons: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    return {
        "id": ident,
        "label": label,
        "state": state,
        "label_state": STATE_LABELS.get(state, state),
        "cause": cause,
        "action": action,
        "detail": detail,
        "buttons": list(buttons),
    }


def _env_enabled(valeur: str) -> bool:
    return (valeur or "").strip().lower() in ("1", "true", "yes", "on", "oui")


def _format_age(age_days: float | None) -> str:
    if age_days is None:
        return "age inconnu"
    if age_days >= 1:
        return f"{age_days:.1f} jour(s)"
    heures = age_days * 24
    if heures >= 1:
        return f"{heures:.0f} heure(s)"
    return "moins d'une heure"


def container_pattern(app_id: str) -> re.Pattern[str]:
    """Motif d'un conteneur FabSuite : `fabhome`, `fabsuite-fabhome-1`…

    Les bornes evitent qu'un conteneur nomme `notfabhome` soit pris pour FabHome.
    """
    return re.compile(rf"(^|[-_]){re.escape(app_id.lower())}([-_]|$)")


def _find_container(
    containers: list[dict[str, Any]],
    app_id: str,
    fiche: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if isinstance(fiche, dict):
        entree = (fiche.get("apps") or {}).get(app_id) or {}
        attendu = str(entree.get("container") or "").strip().lower()
        if attendu:
            motif = re.compile(rf"(^|[-_]){re.escape(attendu)}(-[0-9]+)?$")
            for conteneur in containers or []:
                nom = str(conteneur.get("name", "")).lower().lstrip("/")
                if nom == attendu or motif.search(nom):
                    return conteneur
            return None
    motif = container_pattern(app_id)
    for conteneur in containers or []:
        if motif.search(str(conteneur.get("name", "")).lower()):
            return conteneur
    return None


def _check_backup(backup: dict[str, Any] | None) -> dict[str, Any]:
    backup = backup or {}
    erreur = str(backup.get("error", "") or "").strip()
    if erreur:
        return _check(
            "backup",
            "Sauvegarde vérifiée",
            "blocked",
            cause=f"Le rapport de sauvegarde n'a pas pu être lu : {erreur}",
            action=(
                "Clique sur « Verifier les snapshots ». Si le message persiste, "
                "clique sur « Mettre a jour » pour remettre le helper a niveau."
            ),
            buttons=[
                _button("verify", "Vérifier les snapshots"),
                _button("refresh", "Rafraîchir l'état"),
            ],
        )

    valid = int(backup.get("valid") or 0)
    invalid = int(backup.get("invalid") or 0)
    quarantined = int(backup.get("quarantined") or 0)
    stale = str(backup.get("stale") or "").strip()
    age = backup.get("age_days")
    dernier = str(backup.get("last") or "").strip()

    if valid == 0:
        return _check(
            "backup",
            "Sauvegarde vérifiée",
            "blocked",
            cause=(
                "Aucun snapshot valide n'existe : la mise a jour s'arrete, car "
                "les donnees ne seraient pas sauvegardees."
            ),
            action=(
                "Clique sur « Relancer la sauvegarde ». Une fois le snapshot "
                "valide, relance « Mettre a jour ». Si tu choisis de continuer "
                "sans sauvegarde vérifiée, utilise le bouton dedie : il demande "
                "une confirmation explicite et n'est jamais choisi par defaut."
            ),
            buttons=[
                _button("backup", "Relancer la sauvegarde"),
                _button(
                    "update-no-backup",
                    "Mettre à jour sans sauvegarde vérifiée",
                    danger=True,
                    confirm=(
                        "Aucun snapshot valide n'existe. Continuer la mise a jour "
                        "sans sauvegarde vérifiée expose les donnees : une erreur "
                        "pendant la mise a jour ne pourra pas etre annulee par une "
                        "restauration. Cette derogation demande cette confirmation "
                        "explicite, ne vaut que pour cette mise a jour et n'est "
                        "jamais automatique.\n\nContinuer ?"
                    ),
                ),
            ],
        )

    cassees = bool(str(backup.get("broken_since") or "").strip())
    if cassees:
        return _check(
            "backup",
            "Sauvegarde vérifiée",
            "blocked",
            cause=(
                "Les sauvegardes échouent depuis "
                f"{backup.get('broken_since')} : le prochain snapshot a de "
                "grandes chances d'echouer et la mise a jour s'arretera."
            ),
            action=(
                "Corrige la cause dans le journal [backup] (base illisible, "
                "espace disque, permission), puis clique sur « Relancer la "
                "sauvegarde ». La derogation « Mettre a jour sans sauvegarde "
                "verifiee » reste disponible si tu l'assumes explicitement."
            ),
            buttons=[
                _button("backup", "Relancer la sauvegarde"),
                _button("verify", "Vérifier les snapshots"),
                _button(
                    "update-no-backup",
                    "Mettre à jour sans sauvegarde vérifiée",
                    danger=True,
                    confirm=(
                        "Les sauvegardes échouent : continuer la mise a jour "
                        "sans sauvegarde vérifiée expose les donnees. Cette "
                        "derogation demande cette confirmation explicite et ne "
                        "vaut que pour cette mise a jour.\n\nContinuer ?"
                    ),
                ),
            ],
        )

    if invalid > 0:
        # Un ancien snapshot invalide n'empeche pas une nouvelle sauvegarde de
        # reussir : attention, pas blocage permanent. Les deux issues restent
        # proposees, car la mise a jour peut encore s'arreter.
        return _check(
            "backup",
            "Sauvegarde vérifiée",
            "attention",
            cause=(
                f"{invalid} snapshot(s) sur {valid + invalid} sont invalides : "
                "ils ne peuvent pas servir a restaurer."
            ),
            action=(
                "Clique sur « Mettre de côté les snapshots invalides » : « Verifier "
                "les snapshots » les a identifiés, et cette action les déplace "
                "dans <racine>/invalides sans rien supprimer. Relance ensuite la "
                "vérification pour retirer le marqueur."
            ),
            detail=(
                f"Dernier snapshot valide : {dernier or 'aucun'}."
                + (
                    f" {quarantined} snapshot(s) déjà mis de côté."
                    if quarantined
                    else ""
                )
            ),
            buttons=[
                _button(
                    "quarantine",
                    "Mettre de côté les snapshots invalides",
                ),
                _button("verify", "Vérifier les snapshots"),
                _button("backup", "Relancer la sauvegarde"),
                _button(
                    "update-no-backup",
                    "Mettre à jour sans sauvegarde vérifiée",
                    danger=True,
                    confirm=(
                        "Un snapshot est invalide : continuer sans sauvegarde "
                        "verifiee expose les donnees. Cette derogation demande "
                        "cette confirmation explicite et ne vaut que pour cette "
                        "mise a jour.\n\nContinuer ?"
                    ),
                ),
            ],
        )

    perime = False
    if isinstance(age, (int, float)):
        perime = age > BACKUP_STALE_DAYS
    elif stale and stale not in ("0", "aucun"):
        perime = True

    if perime:
        return _check(
            "backup",
            "Sauvegarde vérifiée",
            "attention",
            cause=(
                "Le dernier snapshot valide est trop ancien "
                f"({_format_age(age if isinstance(age, (int, float)) else None)})."
            ),
            action=(
                "Clique sur « Relancer la sauvegarde ». La mise a jour reste "
                "possible, mais un snapshot recent limite le risque."
            ),
            detail=f"Dernier snapshot valide : {dernier or 'aucun'}.",
            buttons=[_button("backup", "Relancer la sauvegarde")],
        )

    return _check(
        "backup",
        "Sauvegarde vérifiée",
        "ok",
        detail=(
            f"{valid} snapshot(s) valide(s), dernier {dernier or 'inconnu'} "
            f"({_format_age(age if isinstance(age, (int, float)) else None)})."
            + (
                f" {quarantined} snapshot(s) invalide(s) mis de côté, "
                "sans effet sur la santé actuelle."
                if quarantined
                else ""
            )
        ),
    )


def _check_offsite(offsite: dict[str, Any] | None) -> dict[str, Any]:
    """Copie hors-site : distincte de « le serveur sauvegarde ».

    Le serveur peut produire des snapshots valides sans qu'aucune copie
    n'existe hors de lui. Ce controle le dit explicitement : vert moins de
    7 jours, orange au-dela ou sans aucune copie. Il n'est jamais bloquant :
    une copie absente ou en echec avertit, mais n'empeche ni la mise a jour
    ni l'installation (seule la securite des donnees bloque).
    """
    etat = offsite if isinstance(offsite, dict) else {}
    fraicheur = etat.get("freshness") or {}
    state = str(fraicheur.get("state") or "blocked")
    jours = fraicheur.get("jours")
    snapshot = str(fraicheur.get("snapshot") or etat.get("snapshot") or "")
    destination = str(etat.get("dest") or "")
    age = (
        f"il y a {jours} jour(s)"
        if isinstance(jours, int)
        else "date inconnue"
    )
    detail_copie = (
        f"Dernière copie hors-site : {snapshot} ({age})"
        if snapshot
        else "Dernière copie hors-site : aucune"
    )
    if destination:
        detail_copie += f", dans {destination}."
    boutons = [
        _button("pull-offsite", "Récupérer la dernière sauvegarde"),
        _button("choose-offsite-dir", "Choisir un dossier…"),
        _button("disable-offsite-task", "Désactiver la copie automatique"),
    ]
    rappel = (
        " Cet avertissement n'empêche ni la mise à jour ni l'installation : "
        "seule la sécurité des données peut les bloquer."
    )

    if state == "ok":
        return _check(
            "offsite",
            "Copie hors-site",
            "ok",
            detail=detail_copie,
        )

    if state == "attention":
        return _check(
            "offsite",
            "Copie hors-site",
            "attention",
            cause=(
                "Le serveur sauvegarde, mais la dernière copie hors du "
                f"serveur date de {jours} jours ({snapshot or 'snapshot inconnu'})"
                "."
            ),
            action=(
                "Clique sur « Récupérer la dernière sauvegarde » pour "
                "recopier le dernier snapshot valide sur ce poste. Vérifie "
                "aussi que la copie automatique est active." + rappel
            ),
            detail=detail_copie,
            buttons=boutons,
        )

    if not fraicheur.get("at"):
        cause = (
            "Aucune copie hors-site n'est enregistrée : le serveur "
            "sauvegarde peut-être, mais rien n'a encore quitté le serveur."
        )
    else:
        cause = (
            "La dernière copie hors-site est trop ancienne "
            f"({age}) : une panne du serveur ferait perdre ces donnees."
        )
    return _check(
        "offsite",
        "Copie hors-site",
        "attention",
        cause=cause,
        action=(
            "Choisis un dossier (disque USB ou dossier synchronise) dans la "
            "carte « Copie hors-site », clique sur « Récupérer la dernière "
            "sauvegarde », puis sur « Activer la copie automatique »." + rappel
        ),
        detail=detail_copie,
        buttons=boutons,
    )


def _check_timer(
    ident: str,
    label: str,
    timer: dict[str, Any] | None,
    install_button: str,
    install_label: str,
    consequence: str,
) -> dict[str, Any]:
    timer = timer or {}
    erreur = str(timer.get("error", "") or "").strip()
    if erreur:
        return _check(
            ident,
            label,
            "attention",
            cause=f"L'état du timer n'a pas pu être lu : {erreur}",
            action="Clique sur « Rafraîchir l'état ». Si l'erreur persiste, mets le helper à jour.",
            buttons=[_button("refresh", "Rafraîchir l'état")],
        )

    if not timer.get("installed"):
        return _check(
            ident,
            label,
            "attention",
            cause=f"Aucun timer installé : {consequence}",
            action=(
                f"Clique sur « {install_label} ». L'installation demande sudo "
                "et met l'unité systemd à jour."
            ),
            buttons=[_button(install_button, install_label)],
        )

    if timer.get("marker"):
        return _check(
            ident,
            label,
            "attention",
            cause=(
                "Le dernier passage a laissé le marqueur "
                f"« {timer.get('marker')} » : {consequence}"
            ),
            action=(
                "Traite d'abord le blocage Sauvegarde ci-dessus : mets de côté "
                "les snapshots invalides, puis relance « Vérifier les "
                "snapshots ». Le marqueur disparaît après une vérification "
                "complète saine."
            ),
            detail=str(timer.get("hint") or ""),
            buttons=(
                [
                    _button(
                        "quarantine",
                        "Mettre de côté les snapshots invalides",
                    ),
                    _button("verify", "Vérifier les snapshots"),
                ]
                if ident == "timer-verify"
                else [_button(install_button, "Réactiver le timer")]
            ),
        )

    if str(timer.get("enabled", "")).lower() == "disabled":
        return _check(
            ident,
            label,
            "attention",
            cause=(
                "Le timer est installé mais désactivé au démarrage : "
                f"{consequence}"
            ),
            action=f"Clique sur « {install_label} » pour le réactiver.",
            buttons=[_button(install_button, "Réactiver le timer")],
        )

    # Un timer `enabled` mais `inactive (dead)` ne planifie rien : sans ce
    # contrôle, un service arrêté s'affichait « OK ».
    actif = str(timer.get("active", "")).strip().lower()
    if not actif.startswith("active"):
        return _check(
            ident,
            label,
            "attention",
            cause=(
                f"Le timer est installé mais inactif ({timer.get('active') or 'état inconnu'}) : "
                f"{consequence}"
            ),
            action=f"Clique sur « {install_label} » pour le réactiver.",
            buttons=[_button(install_button, "Réactiver le timer")],
        )

    prochain = str(timer.get("next") or "").strip()
    calendrier = describe_calendar(str(timer.get("calendar") or ""))
    delai = str(timer.get("randomized") or "").strip()
    detail = "Timer actif"
    if calendrier:
        detail += f", {calendrier}"
        if delai:
            detail += f" (délai aléatoire jusqu'à {delai})"
    if prochain:
        detail += f", prochaine exécution : {describe_next_run(prochain)}"
    return _check(ident, label, "ok", detail=detail + ".")


def _check_notify(notify: dict[str, Any] | None, env_file: str) -> dict[str, Any]:
    notify = notify or {}
    erreur = str(notify.get("error", "") or "").strip()
    if erreur:
        return _check(
            "notify",
            "Canaux d'alerte",
            "attention",
            cause=f"L'état des notifications n'a pas pu être lu : {erreur}",
            action="Clique sur « Rafraîchir l'état ». Si l'erreur persiste, mets le helper à jour.",
            buttons=[_button("refresh", "Rafraîchir l'état")],
        )

    webhook = bool(notify.get("webhook"))
    email = bool(notify.get("email"))
    if not webhook and not email:
        return _check(
            "notify",
            "Canaux d'alerte",
            "attention",
            cause=(
                "Aucun canal d'alerte n'est configuré : ni webhook ni e-mail. "
                "Un échec de sauvegarde ou de vérification resterait silencieux."
            ),
            action=(
                "Clique sur « Configurer les notifications » et renseigne au "
                "moins un webhook ou une adresse e-mail. Les valeurs sont "
                "écrites dans "
                f"{env_file} (FABSUITE_NOTIFY_WEBHOOK_URL ou FABSUITE_NOTIFY_EMAIL)."
            ),
            buttons=[_button("configure-notify", "Configurer les notifications")],
        )

    canaux = []
    if webhook:
        canaux.append("webhook")
    if email:
        canaux.append("e-mail")
    format_value = normalize_notify_format(notify.get("format", ""))
    mention = normalize_notify_mention(notify.get("mention", ""))
    detail = (
        "Canal(aux) configuré(s) : "
        + " et ".join(canaux)
        + f". Format du webhook : {notify_format_label(format_value)}."
    )
    if webhook:
        detail += (
            " Mention à l'heure de la panne : "
            + ("aucune." if mention == "none" else f"@{mention}.")
        )
    test_at = str(notify.get("test_at") or "").strip()
    test_ok = bool(notify.get("test_ok"))
    test_detail = str(notify.get("test_detail") or "").strip()
    test_code = str(notify.get("test_code") or "").strip()
    if test_at:
        if test_ok:
            detail += f" Dernier test réussi ({test_at}"
            detail += f", HTTP {test_code})." if test_code else ")."
        else:
            detail += f" Dernier test en échec ({test_at}"
            detail += f", HTTP {test_code})." if test_code else ")."

    boutons = [
        _button("notify-test", "Envoyer une alerte de test"),
        _button("configure-notify", "Configurer les notifications"),
    ]

    # Discord refuse le JSON générique (« Cannot send an empty message ») :
    # le dire avant que Steven ne croie ses alertes opérationnelles.
    if webhook and notify.get("webhook_kind") == "discord" and format_value == "generic":
        return _check(
            "notify",
            "Canaux d'alerte",
            "attention",
            cause=(
                "L'URL est un webhook Discord mais le format est « JSON "
                "générique » : Discord refuse ce corps (400 « Cannot send an "
                "empty message »), donc aucune alerte ne partirait."
            ),
            action=(
                "Clique sur « Configurer les notifications », choisis le "
                "format Discord, puis « Envoyer une alerte de test » pour "
                "vérifier le canal avant de te fier aux alertes."
            ),
            detail=detail,
            buttons=boutons,
        )

    if webhook and test_at and not test_ok:
        return _check(
            "notify",
            "Canaux d'alerte",
            "attention",
            cause=(
                "Le dernier test du canal a échoué"
                + (f" (HTTP {test_code})" if test_code else "")
                + (f" : {test_detail}" if test_detail else "")
                + ". Le canal est configuré mais il ne prévient personne."
            ),
            action=(
                "Clique sur « Configurer les notifications », vérifie l'URL et "
                "le format, puis relance « Envoyer une alerte de test »."
            ),
            detail=detail,
            buttons=boutons,
        )

    return _check(
        "notify",
        "Canaux d'alerte",
        "ok",
        detail=detail,
        buttons=boutons,
    )


TRUSTED_PROXIES_DEFAULT = "10.83.0.0/16"
# Anciennes valeurs que la suite a écrites elle-même : elles ne couvrent pas
# les passerelles de la bêta (10.83.1.1 à 10.83.5.1).
TRUSTED_PROXIES_ANCIENS = {
    "10.83.0.0/24", "10.83.1.0/24", "10.83.2.0/24", "10.83.3.0/24",
    "10.83.4.0/24", "10.83.5.0/24", "172.16.0.0/12", "192.168.0.0/16",
}


def _check_trusted_proxies(
    env: dict[str, str], env_file: str
) -> dict[str, Any] | None:
    """Signale une valeur TRUSTED_PROXIES trop étroite, avec l'action.

    Une valeur choisie par l'administrateur reste seulement signalée : le
    centre de contrôle ne l'écrase jamais.
    """
    valeur = str(env.get("TRUSTED_PROXIES") or "").strip()
    if not valeur:
        return None

    reseaux = [
        morceau.strip()
        for morceau in valeur.replace(";", ",").split(",")
        if morceau.strip()
    ]
    inconnus = [
        reseau for reseau in reseaux
        if reseau not in TRUSTED_PROXIES_ANCIENS and reseau != TRUSTED_PROXIES_DEFAULT
    ]
    if inconnus:
        return _check(
            "trusted-proxies",
            "Confiance du proxy TLS",
            "attention",
            cause=(
                f"TRUSTED_PROXIES={valeur} contient une valeur choisie "
                f"({', '.join(inconnus)}). Le centre de contrôle ne l'écrase "
                "pas. Si elle ne couvre pas les passerelles de la suite et de "
                "la bêta, le cookie de session sortira sans Secure."
            ),
            action=(
                "Vérifie la valeur dans "
                f"{env_file}. Pour revenir au réglage de la suite, remplace la "
                f"ligne par TRUSTED_PROXIES={TRUSTED_PROXIES_DEFAULT}, puis "
                "relance la mise à jour."
            ),
        )

    if any(reseau in TRUSTED_PROXIES_ANCIENS for reseau in reseaux):
        return _check(
            "trusted-proxies",
            "Confiance du proxy TLS",
            "blocked",
            cause=(
                f"TRUSTED_PROXIES={valeur} est trop étroite : elle ne couvre "
                "pas les passerelles de la bêta (10.83.1.1 à 10.83.5.1), qui "
                "vit dans son propre projet Docker. Le cookie de session y "
                "sort sans Secure."
            ),
            action=(
                "Clique sur « Réparer l'environnement » : repair-env remplace "
                f"cette ancienne valeur par {TRUSTED_PROXIES_DEFAULT}, "
                "affiche MIGRATION TRUSTED_PROXIES et redémarre les "
                "conteneurs en marche pour appliquer le réglage. La bêta se "
                f"corrige avec {modes.SCRIPT_BETA} repair-env."
            ),
            buttons=[_button("repair-env", "Réparer l'environnement")],
        )

    return _check(
        "trusted-proxies",
        "Confiance du proxy TLS",
        "ok",
        detail=(
            f"TRUSTED_PROXIES={valeur} couvre le stable et la bêta. Ce contrôle "
            "lit le fichier : après une modification manuelle, un redémarrage "
            "des conteneurs est nécessaire pour l'appliquer."
        ),
    )


# Port local de chaque application quand aucun domaine n'est renseigne.
PORTS_APP = dict(modes.PORTS_PAR_APP)

# Variable Compose qui règle la mémoire de chaque application.
MEMORY_LIMIT_VARS = dict(modes.APP_MEMORY_KEYS)


def _check_demarrage(
    rapport: dict[str, Any] | None, erreur: str = ""
) -> dict[str, Any] | None:
    """Contrôle de démarrage : ports/moteur/versions des cinq applications.

    `rapport` vient de `fabsuite_demarrage.py` (ou du contrôle distant). `None`
    sans erreur signifie que l'appelant ne fournit pas ce contrôle : aucun
    ligne n'est ajoutée, pour ne pas casser les anciens appels.
    """
    if rapport is None and not erreur:
        return None
    libelle = "Démarrage (ports, moteur, versions)"
    if erreur or not isinstance(rapport, dict):
        return _check(
            "demarrage",
            libelle,
            "attention",
            cause=(
                "Le contrôle de démarrage n'a pas pu être lu : "
                f"{erreur or 'réponse illisible'}."
            ),
            action=(
                "Clique sur « Rafraîchir l'état ». Si le message revient, "
                "clique sur « ↑ Upload fichiers » puis relance le contrôle."
            ),
        )
    etat = str(rapport.get("state") or "ok")
    resume = str(rapport.get("summary") or "").strip()
    if etat == "ok":
        return _check(
            "demarrage",
            libelle,
            "ok",
            detail=resume or "Les applications répondent avec la bonne version sur le bon moteur.",
        )

    causes: list[str] = []
    details: list[str] = []
    for canal in rapport.get("channels") or []:
        if not isinstance(canal, dict):
            continue
        nom = str(canal.get("name") or "")
        for app in canal.get("apps") or []:
            if not isinstance(app, dict):
                continue
            if str(app.get("state") or "") not in ("blocked", "attention"):
                continue
            cause_app = str(app.get("cause") or "").strip()
            if cause_app and cause_app not in causes:
                causes.append(cause_app)
            detail_app = str(app.get("detail") or "").strip()
            if detail_app:
                prefixe = f"[{nom}] " if nom == "beta" else ""
                ligne = f"{prefixe}{app.get('label')} : {detail_app}"
                if ligne not in details:
                    details.append(ligne)
    cause = resume or (causes[0] if causes else "Le contrôle de démarrage a signalé un problème.")
    detail = "\n".join(details) or "\n".join(causes[1:])
    if etat == "attention":
        return _check(
            "demarrage",
            libelle,
            "attention",
            cause=cause,
            action=(
                "Clique sur « Installer la suite » pour retirer un doublon ou "
                "relancer les applications sur le bon moteur."
            ),
            detail=detail,
            buttons=[
                _button("install", "Installer la suite"),
                _button("audit", "Audit serveur"),
            ],
        )
    return _check(
        "demarrage",
        libelle,
        "blocked",
        cause=cause,
        action=(
            "Une application ne répond pas avec la bonne version sur le bon "
            "moteur. Clique sur « Installer la suite » : le garde-fou retire "
            "l'ancien conteneur de l'autre moteur et relance les applications."
        ),
        detail=detail,
        buttons=[
            _button("install", "Installer la suite"),
            _button("audit", "Audit serveur"),
        ],
    )


def _restart_check(ident, label, nom, *, cause, action):
    """Controle bloquant d'un conteneur arrete, avec le bouton Redémarrer."""
    return _check(
        ident,
        f"Conteneur {label}",
        "blocked",
        cause=cause,
        action=action,
        buttons=[
            _button(
                "restart-container",
                f"Redémarrer {label}",
                confirm=f"Redémarrer le conteneur {nom} ?",
                arg=nom,
            )
        ],
    )


def _check_containers(
    containers: list[dict[str, Any]],
    containers_error: str = "",
    fiche: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Un conteneur tué (code 137) ou qui redémarre en boucle est expliqué."""
    if containers_error:
        return [
            _check(
                "containers",
                "Conteneurs Docker",
                "blocked",
                cause=f"L'etat des conteneurs n'a pas pu être lu : {containers_error}",
                action=(
                    "Clique sur « Rafraîchir l'état ». Si le message persiste, "
                    "verifie que Docker repond sur le serveur (bouton Audit serveur)."
                ),
                buttons=[
                    _button("refresh", "Rafraîchir l'état"),
                    _button("audit", "Audit serveur"),
                ],
            )
        ]

    checks: list[dict[str, Any]] = []
    for app_id, label in APP_CONTAINERS:
        if isinstance(fiche, dict):
            entree = (fiche.get("apps") or {}).get(app_id) or {}
            label = str(entree.get("label") or label)
        conteneur = _find_container(containers, app_id, fiche)
        ident = f"container-{app_id}"
        if not conteneur:
            checks.append(
                _check(
                    ident,
                    f"Conteneur {label}",
                    "attention",
                    cause=(
                        f"Le conteneur {label} est absent : l'application ne "
                        "tourne pas sur ce serveur."
                    ),
                    action=(
                        "Si l'application doit tourner ici, clique sur « Installer "
                        "la suite ». Si elle est volontairement hors service, "
                        "ignore cette ligne : elle n'est pas bloquante."
                    ),
                    buttons=[_button("install", "Installer la suite")],
                )
            )
            continue

        nom = str(conteneur.get("name") or label)
        etat = str(conteneur.get("state") or "").lower()
        statut = str(conteneur.get("status") or "")
        if re.search(r"\(137\)", statut):
            variable = MEMORY_LIMIT_VARS.get(app_id, "la limite mémoire")
            checks.append(
                _restart_check(
                    ident,
                    label,
                    nom,
                    cause=(
                        f"Le conteneur {nom} a été arrêté avec le code 137 "
                        f"({statut}). Ce code signifie un arrêt forcé, le plus "
                        "souvent un manque de mémoire : la limite du conteneur "
                        "peut être atteinte."
                    ),
                    action=(
                        f"Clique sur « Redémarrer {label} ». Si le code 137 "
                        f"revient, augmente {variable} dans {modes.FICHIER_ENV} "
                        "(par exemple 1024m), puis clique sur « Mettre a jour » "
                        "et « Relancer la suite »."
                    ),
                )
            )
            continue

        if etat in ("restarting", "dead") or "restarting" in statut.lower():
            checks.append(
                _restart_check(
                    ident,
                    label,
                    nom,
                    cause=(
                        f"Le conteneur {nom} redémarre en boucle ({statut or etat}). "
                        "Docker le relance, mais l'application ne reste pas "
                        "démarrée."
                    ),
                    action=(
                        "Ouvre « Espace & maintenance » pour lire ses journaux. "
                        "Si la dernière sortie indique le code 137, augmente la "
                        f"limite mémoire ({MEMORY_LIMIT_VARS.get(app_id, 'MEM_LIMIT')}) "
                        f"dans {modes.FICHIER_ENV}, puis « Mettre a jour »."
                    ),
                )
            )
            continue

        if etat == "running" and "unhealthy" in statut.lower():
            checks.append(
                _check(
                    ident,
                    f"Conteneur {label}",
                    "blocked",
                    cause=f"Le conteneur {nom} tourne mais Docker le signale « unhealthy » ({statut}).",
                    action=f"Clique sur « Redémarrer » : Docker redémarre {nom} sans reconstruire l'image.",
                    buttons=[
                        _button(
                            "restart-container",
                            f"Redémarrer {label}",
                            confirm=f"Redémarrer le conteneur {nom} ? Il sera brièvement indisponible.",
                            arg=nom,
                        )
                    ],
                )
            )
            continue

        if etat == "running":
            checks.append(
                _check(
                    ident,
                    f"Conteneur {label}",
                    "ok",
                    detail=f"{nom} tourne ({statut or 'running'}).",
                )
            )
            continue

        checks.append(
            _check(
                ident,
                f"Conteneur {label}",
                "blocked",
                cause=f"Le conteneur {nom} n'est pas démarré (état « {etat or 'inconnu'} », {statut or 'sans détail'}).",
                action=(
                    f"Clique sur « Redémarrer {label} » : le conteneur repart avec "
                    "sa configuration actuelle. S'il ne redémarre pas, consulte "
                    "ses journaux dans « Espace & maintenance »."
                ),
                buttons=[
                    _button(
                        "restart-container",
                        f"Redémarrer {label}",
                        confirm=f"Redémarrer le conteneur {nom} ?",
                        arg=nom,
                    )
                ],
            )
        )
    return checks


def _adresse_locale(env: dict[str, str], app_id: str, hote: str) -> str:
    """Adresse de repli d'une application : hôte:port, sans domaine."""
    return modes.url_app_locale(env, app_id, hote)


def _check_adresses(
    env: dict[str, str], hote: str = "", env_error: str = ""
) -> dict[str, Any]:
    """Adresses des cinq applications, deduites de FABSUITE_DOMAINE.

    Domaine renseigne : une ligne verte liste les cinq adresses publiques.
    Domaine vide : une information liste les adresses locales (repli). Un
    domaine invalide demande une correction, sans rien bloquer. Fichier
    d'environnement illisible : les adresses ne sont pas connues, donc
    attention au lieu d'une fausse information.
    """
    noms = dict(APP_CONTAINERS)
    if env_error:
        return _check(
            "adresses",
            "Adresses des applications",
            "attention",
            cause=(
                "Le fichier d'environnement n'a pas pu être lu "
                f"({env_error}) : les adresses publiques ne sont pas connues."
            ),
            action=(
                "Clique sur « Rafraîchir l'état ». Si le message persiste, "
                f"vérifie le fichier {modes.FICHIER_ENV} sur le serveur."
            ),
        )
    valeur = str(env.get(adresses.ENV_DOMAINE) or "").strip()
    domaine = adresses.normaliser_domaine(valeur)
    if domaine:
        liste = ", ".join(
            f"{noms[app_id]} {url}"
            for app_id, url in adresses.urls_suite(domaine).items()
        )
        return _check(
            "adresses",
            "Adresses des applications",
            "ok",
            detail=f"Domaine {domaine} : {liste}.",
        )
    if valeur:
        return _check(
            "adresses",
            "Adresses des applications",
            "attention",
            cause=(
                f"FABSUITE_DOMAINE={valeur} n'est pas un nom de domaine "
                "valide : les adresses locales restent utilisees."
            ),
            action=(
                "Clique sur « Renseigner le SSO » et corrige le champ "
                "« Domaine public des applications » (par exemple "
                "mawheart.fr). Les adresses locales restent utilisees en "
                "attendant."
            ),
            buttons=[_button("configure-oidc", "Renseigner le SSO")],
        )
    locales = ", ".join(
        f"{noms[app_id]} {_adresse_locale(env, app_id, hote)}"
        for app_id in adresses.APP_IDS
    )
    return _check(
        "adresses",
        "Adresses des applications",
        "info",
        detail=(
            "FABSUITE_DOMAINE est vide : adresses locales " + locales + ". "
            "Renseigne le champ « Domaine public des applications » (par "
            "exemple mawheart.fr) dans le centre de controle, puis redemarre "
            "la suite pour passer en https."
        ),
    )


def _check_oidc(env: dict[str, str], env_file: str, env_error: str = "") -> dict[str, Any]:
    if env_error:
        return _check(
            "config-oidc",
            "Configuration SSO (OIDC)",
            "attention",
            cause=f"Le fichier de configuration n'a pas pu être lu : {env_error}",
            action=(
                "Clique sur « Reparer l'environnement » : le fichier "
                f"{env_file} sera recree s'il manque, sans ecraser une valeur existante."
            ),
            buttons=[
                _button("repair-env", "Reparer l'environnement"),
                _button("refresh", "Rafraîchir l'état"),
            ],
        )
    if not _env_enabled(env.get("FABSUITE_OIDC_ENABLED", "")):
        return _check(
            "config-oidc",
            "Configuration SSO (OIDC)",
            "info",
            detail=(
                "SSO désactivé : aucune variable OIDC n'est requise. "
                "Pour l'activer, renseigne la section SSO de "
                f"{env_file}."
            ),
        )

    manquantes = [cle for cle in OIDC_REQUIRED if not env.get(cle, "").strip()]
    if manquantes:
        return _check(
            "config-oidc",
            "Configuration SSO (OIDC)",
            "blocked",
            cause=(
                "Le SSO est activé mais il manque : "
                + ", ".join(manquantes)
                + "."
            ),
            action=(
                f"Clique sur « Renseigner le SSO » et complete les valeurs "
                f"demandees. Elles sont ecrites dans {env_file}, section SSO ; "
                "redémarre ensuite la suite pour les appliquer."
            ),
            buttons=[_button("configure-oidc", "Renseigner le SSO")],
        )

    return _check(
        "config-oidc",
        "Configuration SSO (OIDC)",
        "ok",
        detail="Toutes les variables OIDC requises sont renseignées.",
    )


def _check_sources(
    apps: list[dict[str, Any]] | None,
    apps_error: str,
    fiche: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if apps_error:
        return _check(
            "sources",
            "Sources FabHome",
            "blocked",
            cause=f"Les sources enregistrées dans FabHome n'ont pas pu être lues : {apps_error}",
            action=(
                "Ouvre FabHome et vérifie que les applications sont listées. "
                "Si FabHome ne répond pas, relance son conteneur ci-dessus, puis "
                "clique sur « Réenregistrer les sources »."
            ),
            buttons=[
                _button("open-fabhome", "Ouvrir FabHome"),
                _button("register-apps", "Réenregistrer les sources"),
                _button("refresh", "Rafraîchir l'état"),
            ],
        )

    apps = apps or []
    presents = {
        str(app.get("app_id") or "").strip().lower()
        for app in apps
        if isinstance(app, dict)
    }
    attendues = dict(EXPECTED_SOURCES)
    if isinstance(fiche, dict):
        attendues = {
            app_id: str(
                entree.get("label") or EXPECTED_SOURCES.get(app_id) or app_id
            )
            for app_id, entree in (fiche.get("apps") or {}).items()
            if app_id != "fabhome" and isinstance(entree, dict)
        }
    manquantes = [
        nom for app_id, nom in attendues.items() if app_id not in presents
    ]
    if manquantes:
        return _check(
            "sources",
            "Sources FabHome",
            "blocked",
            cause=(
                "Source(s) absente(s) de FabHome : "
                + ", ".join(manquantes)
                + "."
            ),
            action=(
                "Clique sur « Réenregistrer les sources » : le helper redéclare "
                "les applications auprès de FabHome. Si l'application doit être "
                "arrêtée, ignore cette ligne."
            ),
            buttons=[
                _button("register-apps", "Réenregistrer les sources"),
                _button("open-fabhome", "Ouvrir FabHome"),
            ],
        )

    injoignables = []
    noms_affiches = dict(APP_CONTAINERS)
    if isinstance(fiche, dict):
        for app_id, entree in (fiche.get("apps") or {}).items():
            if isinstance(entree, dict) and entree.get("label"):
                noms_affiches[app_id] = str(entree["label"])
    for app in apps:
        app_id = str(app.get("app_id") or "").strip().lower()
        nom = noms_affiches.get(app_id) or str(
            app.get("name") or app_id or "source"
        )
        etat = str(app.get("status") or "").lower()
        # `unknown` n'est pas une panne : FabHome n'a simplement pas encore
        # teste la source. Seuls les etats d'echec explicites sont nommes.
        if etat in ("error", "offline", "unreachable", "stopped"):
            injoignables.append(nom)

    if injoignables:
        return _check(
            "sources",
            "Sources FabHome",
            "attention",
            cause="Source(s) enregistrée(s) mais injoignable(s) : " + ", ".join(injoignables) + ".",
            action=(
                "Ouvre FabHome, vérifie l'adresse de chaque source dans "
                "« Réglages des outils », puis relance-la. Une source absente "
                "du réseau ne bloque pas les autres."
            ),
            buttons=[_button("open-fabhome", "Ouvrir FabHome")],
        )

    return _check(
        "sources",
        "Sources FabHome",
        "ok",
        detail=f"{len(apps)} source(s) enregistrée(s), toutes déclarées.",
    )


def normalize_notify_format(valeur: str) -> str:
    """Format de webhook retenu. Toute valeur inconnue retombe sur générique."""
    texte = (valeur or "").strip().lower()
    return texte if texte in NOTIFY_FORMATS else "generic"


def notify_format_label(valeur: str) -> str:
    return NOTIFY_FORMAT_LABELS[normalize_notify_format(valeur)]


def suggest_notify_format(url: str) -> str:
    """Format conseillé d'après l'hôte exact de l'URL (jamais une sous-chaîne)."""
    try:
        adresse = urlsplit((url or "").strip())
    except ValueError:
        return "generic"
    hote = (adresse.hostname or "").lower()
    chemin = adresse.path or ""
    if hote in ("discord.com", "discordapp.com") and chemin.startswith("/api/webhooks"):
        return "discord"
    if hote == "hooks.slack.com":
        return "slack"
    return "generic"


def normalize_notify_mention(valeur: str) -> str:
    texte = (valeur or "").strip().lower().lstrip("@")
    return texte if texte in NOTIFY_MENTIONS else "none"


def notify_text_error(prefix: str, suffix: str) -> str:
    """Valide le préfixe et le suffixe libres (une ligne, 200 caractères)."""
    for nom, valeur in (("préfixe", prefix), ("suffixe", suffix)):
        texte = valeur or ""
        if len(texte) > NOTIFY_LIMIT:
            return f"Le {nom} dépasse {NOTIFY_LIMIT} caractères."
        if "\n" in texte or "\r" in texte:
            return f"Le {nom} doit tenir sur une seule ligne."
        if any(ord(caractere) < 32 for caractere in texte):
            return f"Le {nom} contient un caractère interdit."
    return ""


def calendar_for_time(heure: str) -> tuple[str, str]:
    """Convertit « HH:MM » en calendrier systemd quotidien, ou explique le refus."""
    texte = (heure or "").strip()
    trouve = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", texte)
    if not trouve:
        return "", (
            "Heure invalide : utilise le format 24 h HH:MM (par exemple 03:30). "
            "Les heures vont de 00:00 à 23:59."
        )
    calendrier = f"*-*-* {int(trouve.group(1)):02d}:{int(trouve.group(2)):02d}:00"
    return calendrier, ""


def time_from_calendar(calendrier: str) -> str:
    """Extrait « HH:MM » d'un calendrier systemd quotidien, sinon chaîne vide."""
    trouve = re.search(r"\b([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?\b", calendrier or "")
    if not trouve:
        return ""
    return f"{trouve.group(1)}:{trouve.group(2)}"


def describe_next_run(valeur: str) -> str:
    """Rend lisible l'heure brute de systemd (« Wed 2026-12-09 08:50:54 CET »)."""
    texte = (valeur or "").strip()
    if not texte:
        return ""
    trouve = re.search(
        r"(?:[A-Za-z]{3,9}\s+)?(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})"
        r"(?::\d{2})?(?:\s+([A-Za-z]{2,5}|[+-]\d{2}:?\d{2}))?",
        texte,
    )
    if not trouve:
        return texte
    annee, mois, jour, heure, minute, fuseau = trouve.groups()
    rendu = f"{jour}/{mois}/{annee} à {heure}:{minute}"
    if fuseau:
        rendu += f" ({fuseau})"
    return rendu


def describe_calendar(calendrier: str) -> str:
    """Rend un calendrier systemd lisible : « tous les jours à 03:30 »."""
    texte = (calendrier or "").strip()
    if not texte:
        return ""
    if texte in ("daily", "*-*-*"):
        return "tous les jours"
    heure = time_from_calendar(texte)
    if heure:
        return f"tous les jours à {heure}"
    return texte


def _sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", (texte or "").lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


def _check_rights(pretgo_logs: str, pretgo_running: bool) -> dict[str, Any]:
    logs = _sans_accents(pretgo_logs)
    # Motifs specifiques a PretGo/Pronote : un 403 generique d'une autre source
    # ne doit pas etre attribue a Pronote.
    refus = (
        "pronote n'a pas autorise la lecture",
        "pronote n'a renvoye aucune classe",
    )
    # Logs reels de PretGo : « Annuaire Pronote : lecture des classes/eleves
    # refusee : HTTP 403 ». Le message d'interface seul n'est jamais logge.
    annuaire_refuse = "annuaire pronote" in logs and "refusee" in logs
    if annuaire_refuse or any(motif in logs for motif in refus):
        return _check(
            "rights",
            "Droits d'accès Pronote",
            "blocked",
            cause=(
                "PretGo n'a pas le droit de consulter les élèves dans Pronote : "
                "le serveur Pronote a refusé la lecture (droit « consultation des "
                "élèves et de leurs classes » manquant)."
            ),
            action=(
                "Fais accorder ce droit au compte Pronote par l'administrateur "
                "Pronote (vie scolaire), puis réessaie dans PretGo > Réglages > "
                "Connexion Pronote. Aucune action serveur ne peut l'accorder à ta place."
            ),
            buttons=[_button("open-pretgo", "Ouvrir la connexion Pronote")],
        )

    if "pronote n'est pas configure" in logs:
        return _check(
            "rights",
            "Droits d'accès Pronote",
            "blocked",
            cause="Pronote n'est pas configuré dans PretGo : les synchros sont indisponibles.",
            action=(
                "Clique sur « Ouvrir la connexion Pronote » et renseigne l'URL, "
                "l'identifiant et le mot de passe du compte Pronote."
            ),
            buttons=[_button("open-pretgo", "Ouvrir la connexion Pronote")],
        )

    if not pretgo_running:
        return _check(
            "rights",
            "Droits d'accès Pronote",
            "attention",
            cause="PretGo ne tourne pas : les droits Pronote ne peuvent pas être vérifiés.",
            action="Relance le conteneur PretGo ci-dessus, puis rafraîchis l'état.",
            buttons=[_button("refresh", "Rafraîchir l'état")],
        )

    return _check(
        "rights",
        "Droits d'accès Pronote",
        "ok",
        detail="Aucun refus de droits Pronote dans les journaux des dernières 24 h.",
    )


def _check_resources(icons_count: int | None, icon_error: str) -> dict[str, Any]:
    if icon_error:
        return _check(
            "resources",
            "Icônes et ressources",
            "info",
            detail=f"Le dossier d'icônes n'a pas pu être lu ({icon_error}). Ce n'est pas une panne.",
        )
    if icons_count is not None and icons_count <= 0:
        return _check(
            "resources",
            "Icônes et ressources",
            "info",
            detail=(
                "Aucune icône personnalisée n'est installée. Les applications "
                "utilisent leurs icônes par défaut : ce n'est pas une panne."
            ),
        )
    return _check(
        "resources",
        "Icônes et ressources",
        "ok",
        detail=f"{icons_count} icône(s) disponible(s)." if icons_count else "Ressources presentes.",
    )


def _check_fiche(
    fiche: dict[str, Any] | None, fiche_note: str = ""
) -> dict[str, Any] | None:
    """Signale clairement une fiche absente, régénérée ou illisible."""
    note = str(fiche_note or "").strip()
    if not isinstance(fiche, dict) and not note:
        return None
    if isinstance(fiche, dict) and not note:
        return _check(
            "etat-installation",
            "Fiche d'état de l'installation",
            "ok",
            detail=(
                f"Canal actif : {fiche.get('channel') or 'stable'} ; "
                f"moteur : {fiche.get('docker_host') or 'inconnu'}."
            ),
        )
    if isinstance(fiche, dict):
        return _check(
            "etat-installation",
            "Fiche d'état de l'installation",
            "attention",
            cause=note,
            detail=f"Canal actif : {fiche.get('channel') or 'stable'}.",
            action="Clique sur « Rafraîchir l'état » : la fiche suit l'état réel du serveur.",
        )
    return _check(
        "etat-installation",
        "Fiche d'état de l'installation",
        "blocked",
        cause=(
            note
            or "État inconnu : la fiche d'état de l'installation est absente ou illisible."
        ),
        action=(
            "Clique sur « Rafraîchir l'état » pour régénérer la fiche depuis "
            "l'état réel du serveur."
        ),
        buttons=[_button("refresh", "Rafraîchir l'état")],
    )


def build_health_report(
    *,
    env_text: str = "",
    env_file: str = modes.FICHIER_ENV,
    env_error: str = "",
    fiche: dict[str, Any] | None = None,
    fiche_note: str = "",
    containers: list[dict[str, Any]] | None = None,
    containers_error: str = "",
    demarrage: dict[str, Any] | None = None,
    demarrage_error: str = "",
    backup: dict[str, Any] | None = None,
    offsite: dict[str, Any] | None = None,
    backup_timer: dict[str, Any] | None = None,
    verify_timer: dict[str, Any] | None = None,
    notify: dict[str, Any] | None = None,
    apps: list[dict[str, Any]] | None = None,
    apps_error: str = "",
    pretgo_logs: str = "",
    icons_count: int | None = None,
    icon_error: str = "",
    hote: str = "",
    generated_at: str = "",
) -> dict[str, Any]:
    """Assemble le journal de sante complet.

    Chaque lecture est deja faite par l'appelant : une erreur de lecture reste
    un `attention` lisible, jamais une exception qui vide l'ecran.
    """
    env = parse_env(env_text)
    containers = containers or []
    exposition, exposition_explicite = deduce_exposition(env)

    checks: list[dict[str, Any]] = [_check_backup(backup)]
    controle_fiche = _check_fiche(fiche, fiche_note)
    if controle_fiche is not None:
        checks.append(controle_fiche)
    # `offsite=None` : appelant ancien (tests, usages sans poste Windows). Le
    # controle n'est ajoute que lorsque l'etat local est effectivement lu.
    if offsite is not None:
        checks.append(_check_offsite(offsite))
    checks.append(
        _check_timer(
            "timer-backup",
            "Sauvegarde planifiée",
            backup_timer,
            "install-backup-timer",
            "Installer le timer de sauvegarde",
            "aucune sauvegarde automatique ne sera lancée.",
        )
    )
    checks.append(
        _check_timer(
            "timer-verify",
            "Vérification planifiée",
            verify_timer,
            "install-verify-timer",
            "Installer le timer de vérification",
            "aucune vérification automatique des snapshots ne sera lancée.",
        )
    )
    checks.append(_check_notify(notify, env_file))
    checks.extend(_check_containers(containers, containers_error, fiche))
    controle_demarrage = _check_demarrage(demarrage, demarrage_error)
    if controle_demarrage is not None:
        checks.append(controle_demarrage)

    # Si Docker n'a pas repondu, ne pas ajouter « PretGo ne tourne pas » : le
    # vrai probleme est deja affiche par le contrôle Conteneurs.
    pretgo = _find_container(containers, "pretgo")
    pretgo_running = bool(containers_error) or bool(
        pretgo and str(pretgo.get("state", "")).lower() == "running"
    )
    checks.append(_check_oidc(env, env_file, env_error))
    checks.append(_check_adresses(env, hote, env_error))
    controle_proxies = _check_trusted_proxies(env, env_file)
    if controle_proxies is not None:
        checks.append(controle_proxies)
    checks.append(_check_sources(apps, apps_error, fiche))
    if pronote_enabled(env):
        checks.append(_check_rights(pretgo_logs, pretgo_running))
    checks.append(_check_resources(icons_count, icon_error))

    bloques = sum(1 for c in checks if c["state"] == "blocked")
    attentions = sum(1 for c in checks if c["state"] == "attention")
    # Une information (icones par defaut, SSO désactivé) ne degrade jamais
    # l'etat global : seuls un blocage et une attention comptent.
    etat = "blocked" if bloques else "attention" if attentions else "ok"
    if etat == "blocked":
        resume = f"Bloqué : {bloques} contrôle(s) à corriger avant de continuer."
    elif etat == "attention":
        resume = f"Attention : {attentions} point(s) à surveiller, aucun blocage."
    else:
        resume = "OK : tous les contrôles sont au vert."

    return {
        "state": etat,
        "label_state": STATE_LABELS[etat],
        "summary": resume,
        "checks": checks,
        "counts": {
            "total": len(checks),
            "blocked": bloques,
            "attention": attentions,
            "ok": sum(1 for c in checks if c["state"] in ("ok", "info")),
        },
        "generated_at": generated_at or datetime.now().astimezone().isoformat(timespec="seconds"),
        # Valeur affichee dans le formulaire SSO. Une valeur enregistree est
        # rendue telle quelle, meme invalide : l'operateur doit pouvoir la
        # corriger au lieu de la voir disparaitre.
        "domaine": env.get(adresses.ENV_DOMAINE, "").strip(),
        # Mode d'exposition du formulaire : la cle quand elle existe, sinon la
        # deduction. `exposition_explicite` evite d'ecrire une cle que
        # l'operateur n'a pas choisie lui-meme.
        "exposition": exposition,
        "exposition_explicite": exposition_explicite,
        "oidc_enabled": _env_enabled(env.get("FABSUITE_OIDC_ENABLED", "")),
        "env_error": env_error,
        "channel": str((fiche or {}).get("channel") or ""),
    }
