"""Moteur de verification et de reparation du mode simple.

Le module ne touche a rien : il lit des observations deja faites par le GUI et
rend la liste des problemes, du plus grave au moins grave. Le backend execute
ensuite les reparations marquees `auto`, une seule fois par probleme.

Vocabulaire : l'ecran parle du « moteur des applications ». Le mot « Docker »
n'apparait qu'une fois, entre parentheses, dans la cause du premier probleme.
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import fabsuite_modes as modes
from fabsuite_health import pronote_enabled

APP_LABELS = dict(modes.APP_LABELS)
APP_IDS = modes.APP_IDS
DEFAULT_PORTS = {
    app_id: defaut for app_id, (_cle, defaut) in modes.PORTS_PAR_APP.items()
}
SEVERITY_ORDER = {"blocked": 0, "attention": 1, "info": 2}
# Un disque est « presque plein » sous 10 % ou sous 2 Go libres. Le seuil le
# plus haut des deux evite d'alerter sur un petit disque deja presque vide.
DISK_MIN_FREE_BYTES = 2 * 1024**3
DISK_MIN_FREE_RATIO = 0.10
BOOT_UPTIME_DAYS = 30
RESTART_POLICIES = ("always", "unless-stopped")
# Meme seuil que `FABSUITE_BACKUP_MAX_AGE_DAYS` et `BACKUP_STALE_DAYS`.
# Le backend transmet la valeur configuree ; ce repli ne sert qu'aux tests.
BACKUP_STALE_DAYS = 7


def format_bytes(octets: int | float | None) -> str:
    """Taille lisible, sans decimales inutiles."""
    try:
        valeur = float(octets or 0)
    except (TypeError, ValueError):
        return "0 Go"
    unites = (("To", 1024**4), ("Go", 1024**3), ("Mo", 1024**2), ("Ko", 1024))
    for nom, taille in unites:
        if valeur >= taille:
            nombre = valeur / taille
            texte = f"{nombre:.1f}".replace(".", ",")
            return f"{texte} {nom}".replace(",0 ", " ")
    return f"{int(valeur)} octets"


def _app_label(app_id: str) -> str:
    return APP_LABELS.get(app_id, app_id)


def _find_container(containers: list[dict[str, Any]], app_id: str) -> dict[str, Any] | None:
    for conteneur in containers:
        if str(conteneur.get("app") or "") == app_id:
            return conteneur
        nom = str(conteneur.get("name") or "").lower()
        if app_id in nom:
            return conteneur
    return None


def _problem(
    ident: str,
    severity: str,
    priority: int,
    title: str,
    cause: str,
    consequence: str,
    action: str,
    *,
    auto: bool = False,
    repair: str = "",
    app: str = "",
    container: str = "",
    confirm: str = "",
    details: list[str] | None = None,
    exhausted: bool = False,
    command: str = "",
) -> dict[str, Any]:
    return {
        "id": ident,
        "severity": severity,
        "priority": priority,
        "title": title,
        "cause": cause,
        "consequence": consequence,
        "action": action,
        "auto": bool(auto),
        "repair": repair,
        "app": app,
        "container": container,
        "confirm": confirm,
        "details": list(details or []),
        "exhausted": bool(exhausted),
        "command": str(command or ""),
    }


def _candidate(docker: dict[str, Any], hote: str) -> dict[str, Any] | None:
    for candidat in docker.get("candidates") or []:
        if str(candidat.get("host") or "") == hote:
            return candidat
    return None


def _docker_problems(
    docker: dict[str, Any], attempted: set[str]
) -> list[dict[str, Any]]:
    if docker.get("installed") is False:
        deja = "docker-missing" in attempted
        return [
            _problem(
                "docker-missing",
                "blocked",
                99,
                "Le moteur des applications n'est pas installé.",
                "Le moteur des applications (Docker) n'est pas présent sur ce serveur.",
                "Les applications ne peuvent pas tourner.",
                (
                    "L'installation a déjà été tentée. Demande à une personne qui a les droits "
                    "d'administrateur de lancer la ligne affichée, puis reviens vérifier."
                    if deja
                    else "On installe le moteur des applications, ça prend deux minutes. Puis je revérifie."
                ),
                auto=not deja,
                repair="install-docker",
                exhausted=deja,
                command=str(docker.get("install_command") or ""),
            )
        ]

    bruts = docker.get("candidates") or []
    candidats = [c for c in bruts if c.get("reachable")]
    if not bruts and (docker.get("error") or docker.get("installed") is None):
        # Lecture impossible (SSH, droits, reponse vide) : ne jamais annoncer
        # que le moteur est arrete sans preuve.
        detail = str(docker.get("error") or "aucune réponse du moteur").strip()
        return [
            _problem(
                "docker-unknown",
                "blocked",
                100,
                "Je ne peux pas verifier le moteur des applications.",
                "L'état du moteur des applications n'a pas pu être lu : "
                f"{detail}.",
                "Les applications ne peuvent pas etre verifiees pour l'instant.",
                "Revérifie dans un instant. Si le message persiste, ouvre le mode avancé.",
                auto=False,
                repair="",
            )
        ]
    if not candidats:
        deja = "docker-engine" in attempted
        return [
            _problem(
                "docker-engine",
                "blocked",
                100,
                "Le moteur des applications est arrêté.",
                "Le moteur des applications (Docker) ne répond pas. Les applications ne peuvent donc pas tourner.",
                "Les cinq applications sont arrêtées pour tout le monde.",
                (
                    "La relance a déjà été tentée. Ouvre le mode avancé pour voir pourquoi le moteur ne démarre pas."
                    if deja
                    else "Je le relance tout seul, puis je revérifie."
                ),
                auto=not deja,
                repair="start-docker",
                exhausted=deja,
            )
        ]

    courant = str(docker.get("current") or "")
    actuel = _candidate(docker, courant)
    meilleur = max(candidats, key=lambda c: int(c.get("suite_count") or 0))
    suite_visible = int(meilleur.get("suite_count") or 0) > 0
    actuel_ok = bool(actuel and actuel.get("reachable") and int(actuel.get("suite_count") or 0) > 0)
    if suite_visible and not actuel_ok:
        deja = "docker-engine-wrong" in attempted
        return [
            _problem(
                "docker-engine-wrong",
                "blocked",
                95,
                "Le moteur des applications n'est pas le bon.",
                (
                    "Deux moteurs sont installés sur ce serveur. Celui qui répond ne voit pas la suite ; "
                    "l'autre la fait tourner."
                ),
                "Les applications semblent arrêtées alors qu'elles tournent sur l'autre moteur.",
                (
                    "Le changement a déjà été tenté. Ouvre le mode avancé pour choisir le moteur à la main."
                    if deja
                    else "Je passe à l'autre adresse et je garde celle qui répond."
                ),
                auto=not deja,
                repair="switch-docker",
                details=[
                    f"Adresse essayée : {courant or 'celle par défaut'}.",
                    f"Adresse retenue : {meilleur.get('host')}.",
                ],
                exhausted=deja,
            )
        ]
    return []


def _app_problems(
    containers: list[dict[str, Any]],
    apps: list[dict[str, Any]],
    attempted: set[str],
    blocked_apps: set[str] | None = None,
) -> list[dict[str, Any]]:
    sante = {str(app.get("id") or ""): app for app in apps}
    problemes: list[dict[str, Any]] = []
    for app_id in APP_IDS:
        if app_id in (blocked_apps or set()):
            # Le port est deja explique par un probleme plus precis : ne pas
            # doubler avec « l'application est arretee ».
            continue
        conteneur = _find_container(containers, app_id)
        if not conteneur:
            continue
        label = _app_label(app_id)
        nom = str(conteneur.get("name") or label)
        etat = str(conteneur.get("state") or "").lower()
        statut = str(conteneur.get("status") or "").strip()
        ident = f"app-stopped-{app_id}"
        if etat != "running":
            deja = ident in attempted
            problemes.append(
                _problem(
                    ident,
                    "blocked",
                    80,
                    f"L'application {label} est arrêtée.",
                    f"Le conteneur {nom} n'est pas démarré (état « {etat or 'inconnu'} »{f', {statut}' if statut else ''}).",
                    f"Les utilisateurs ne peuvent pas ouvrir {label}.",
                    (
                        "Le redémarrage a déjà été tenté. Elle ne repart pas. Ouvre le mode avancé pour lire ses journaux."
                        if deja
                        else "Je la redémarre une fois, puis je revérifie."
                    ),
                    auto=not deja,
                    repair="restart-app",
                    app=app_id,
                    container=nom,
                    exhausted=deja,
                )
            )
            continue

        info = sante.get(app_id)
        repond = bool(info.get("ok")) if info is not None else True
        sain = str(conteneur.get("health") or "").lower() not in ("unhealthy", "starting")
        if repond and sain:
            continue
        ident = f"app-unresponsive-{app_id}"
        deja = ident in attempted
        cause = (
            f"Le conteneur {nom} tourne, mais l'application ne répond pas sur son adresse locale."
            if not repond
            else f"Le conteneur {nom} tourne, mais le moteur le signale comme pas sain."
        )
        problemes.append(
            _problem(
                ident,
                "blocked",
                75,
                f"L'application {label} ne répond plus.",
                cause,
                f"Les utilisateurs voient une erreur quand ils ouvrent {label}.",
                (
                    "Le redémarrage a déjà été tenté. Elle ne répond toujours pas. Ouvre le mode avancé pour lire ses journaux."
                    if deja
                    else "Redémarrer les applications ? Ça prend une minute."
                ),
                auto=False,
                repair="restart-app",
                app=app_id,
                container=nom,
                confirm="" if deja else "Redémarrer les applications ? Ça prend une minute.",
                exhausted=deja,
            )
        )
    return problemes


def _date_fr(valeur: str, avec_heure: bool = False) -> str:
    """Date lisible en francais, sans recopier une date ISO brute."""
    texte = str(valeur or "").strip()
    if not texte:
        return ""
    try:
        date = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if avec_heure and ("T" in texte or " " in texte):
        return date.strftime("%d/%m/%Y à %H:%M")
    return date.strftime("%d/%m/%Y")


def _backup_date(backup: dict[str, Any]) -> str:
    """Date du dernier snapshot valide, lue dans son nom si besoin."""
    label = _date_fr(str(backup.get("last") or ""))
    if label:
        return label
    nom = str(backup.get("last_name") or "")
    if nom.startswith("suite-") and len(nom) >= 16:
        return _date_fr(nom[6:16])
    return ""


def _backup_reason(detail: str) -> str:
    """Traduit le detail technique du marqueur en une phrase simple."""
    texte = str(detail or "").strip()
    bas = texte.lower()
    if "dossier de sauvegarde" in bas:
        return "le dossier de sauvegarde n'est pas accessible."
    if "precheck" in bas or "data safety" in bas:
        return "le contrôle de sécurité des données a échoué."
    if modes.SCRIPT_BACKUP in bas or "introuvable" in bas:
        return "le programme de sauvegarde est introuvable sur le serveur."
    if "snapshot invalide" in bas or "invalide" in bas:
        return "la sauvegarde créée n'a pas pu être vérifiée."
    if "espace" in bas or "disque" in bas or "no space" in bas:
        return "le disque du serveur n'a plus assez de place."
    if "permission" in bas or "droits" in bas:
        return "le serveur n'a pas les droits d'écrire la sauvegarde."
    if texte:
        return "la sauvegarde n'a pas abouti."
    return "la sauvegarde n'a pas abouti."


def _backup_problems(backup: dict[str, Any]) -> list[dict[str, Any]]:
    """Une seule alerte de sauvegarde, la plus utile, jamais une boucle."""
    if not backup or backup.get("error") or backup.get("acknowledged"):
        return []
    try:
        snapshots = int(backup.get("snapshots") or 0)
        invalid = int(backup.get("invalid") or 0)
    except (TypeError, ValueError):
        return []

    if snapshots <= 0:
        return [
            _problem(
                "backup-none",
                "info",
                20,
                "Aucune sauvegarde n'a encore été faite.",
                "Ce serveur est nouveau : il n'a pas encore de sauvegarde.",
                (
                    "Une panne ou une erreur ne pourrait pas être annulée. "
                    "Ce n'est pas une panne du serveur."
                ),
                (
                    "Je peux lancer une première sauvegarde maintenant. "
                    "Rien n'est supprimé et aucun horaire n'est changé."
                ),
                repair="run-backup",
                confirm="Lancer une première sauvegarde maintenant ?",
            )
        ]

    failed = dict(backup.get("failed") or {})
    broken_since = str(backup.get("broken_since") or "").strip()
    if failed or broken_since:
        date = _date_fr(str(failed.get("date") or broken_since), avec_heure=True)
        raison = _backup_reason(str(failed.get("detail") or ""))
        cause = f"Le {date} : {raison}" if date else raison.capitalize()
        return [
            _problem(
                "backup-failed",
                "blocked",
                80,
                "La dernière sauvegarde a échoué.",
                cause,
                (
                    "Sans sauvegarde récente, une panne ou une erreur ne peut pas "
                    "être annulée."
                ),
                (
                    "Je peux relancer une sauvegarde maintenant. Le mode avancé "
                    "montre le journal complet. Je ne supprime ni ne restaure rien."
                ),
                repair="run-backup",
                confirm="Relancer une sauvegarde maintenant ?",
                details=["Le mode avancé, onglet Sauvegardes, donne le détail."],
            )
        ]

    if invalid > 0:
        return [
            _problem(
                "backup-broken",
                "attention",
                66,
                "Une sauvegarde est cassée.",
                (
                    f"{invalid} sauvegarde{'s' if invalid > 1 else ''} ne peu"
                    f"{'vent' if invalid > 1 else 't'} pas être lue{'s' if invalid > 1 else ''}."
                ),
                "Elle ne pourrait pas être utilisée pour remettre le serveur en état.",
                (
                    "Ouvre le mode avancé, onglet Sauvegardes, pour vérifier ou "
                    "mettre de côté. Je ne supprime rien tout seul."
                ),
            )
        ]

    try:
        age = float(backup.get("age_days"))
    except (TypeError, ValueError):
        age = None
    try:
        seuil = int(backup.get("max_age_days") or BACKUP_STALE_DAYS)
    except (TypeError, ValueError):
        seuil = BACKUP_STALE_DAYS
    if age is not None and age > seuil:
        jours = int(age)
        date = _backup_date(backup)
        cause = (
            f"La dernière sauvegarde date du {date} : {jours} jours."
            if date
            else f"La dernière sauvegarde date de {jours} jours."
        )
        return [
            _problem(
                "backup-stale",
                "attention",
                64,
                "La dernière sauvegarde est trop vieille.",
                cause,
                (
                    "Une panne récente ne pourrait pas être annulée. Le seuil est "
                    f"de {seuil} jours."
                ),
                (
                    "Je peux lancer une sauvegarde maintenant. Rien n'est supprimé "
                    "et aucun horaire n'est changé."
                ),
                repair="run-backup",
                confirm="Lancer une sauvegarde maintenant ?",
            )
        ]
    return []


def _disk_problem(disk: dict[str, Any]) -> list[dict[str, Any]]:
    if not disk or disk.get("error"):
        return []
    try:
        libre = int(disk.get("free_bytes") or 0)
        total = int(disk.get("total_bytes") or 0)
    except (TypeError, ValueError):
        return []
    if total <= 0:
        return []
    seuil = max(DISK_MIN_FREE_BYTES, int(total * DISK_MIN_FREE_RATIO))
    if libre > seuil:
        return []
    pourcentage = int(round(libre * 100 / total))
    return [
        _problem(
            "disk-full",
            "blocked",
            70,
            "Le disque du serveur est presque plein.",
            f"Il reste {format_bytes(libre)} libres sur {format_bytes(total)} ({pourcentage} %).",
            "Les sauvegardes et les mises à jour peuvent échouer.",
            (
                "Ouvre le mode avancé, onglet Nettoyage, pour supprimer les anciennes images et les "
                "conteneurs arrêtés. Je ne supprime rien tout seul."
            ),
        )
    ]


def _boot_problem(
    containers: list[dict[str, Any]], uptime_days: float | None, attempted: set[str]
) -> list[dict[str, Any]]:
    a_corriger = [
        str(c.get("name") or "")
        for c in containers
        if str(c.get("restart_policy") or "").lower() not in RESTART_POLICIES
    ]
    if not a_corriger:
        return []
    deja = "boot-restart" in attempted
    if uptime_days is not None and uptime_days >= BOOT_UPTIME_DAYS:
        cause = f"Le serveur n'a pas redémarré depuis {int(uptime_days)} jours."
    else:
        cause = "Les applications ne sont pas réglées pour redémarrer après un redémarrage du serveur."
    return [
        _problem(
            "boot-restart",
            "attention",
            60,
            "Les applications ne redémarrent pas après un redémarrage du serveur.",
            cause,
            "Après une coupure ou un redémarrage, les applications restent arrêtées.",
            (
                "Le réglage a déjà été tenté. Ouvre le mode avancé pour le vérifier."
                if deja
                else "Je règle les applications pour qu'elles redémarrent au démarrage. Aucune application n'est redémarrée maintenant."
            ),
            auto=not deja,
            repair="fix-restart-policy",
            details=[f"À régler : {', '.join(a_corriger)}."],
            exhausted=deja,
        )
    ]


def _liste_ports(ports: list[str]) -> str:
    uniques: list[str] = []
    for port in ports:
        texte = str(port or "").strip()
        if texte and texte not in uniques:
            uniques.append(texte)
    if len(uniques) <= 1:
        return "".join(uniques)
    return ", ".join(uniques[:-1]) + " et " + uniques[-1]


def _port_problems(
    conflicts: list[dict[str, Any]], attempted: set[str]
) -> list[dict[str, Any]]:
    problemes: list[dict[str, Any]] = []
    # Une installation FabLab Suite qui tourne sur nos ports n'est pas une
    # panne : une seule information, avec la mise a jour comme action.
    en_marche = [
        c
        for c in conflicts
        if str(c.get("kind") or "") in ("running-suite", "old-suite")
    ]
    if en_marche:
        liste = _liste_ports([str(c.get("port") or "") for c in en_marche])
        nombre = len({str(c.get("port") or "") for c in en_marche})
        meme = all(bool(c.get("same_installation")) for c in en_marche)
        dossiers: list[str] = []
        for conflit in en_marche:
            dossier = str(conflit.get("working_dir") or "").strip()
            if dossier and dossier not in dossiers:
                dossiers.append(dossier)
        details: list[str] = []
        for conflit in en_marche:
            ligne = f"{_app_label(str(conflit.get('app') or ''))} : port {conflit.get('port')}."
            if ligne not in details:
                details.append(ligne)
            for texte in conflit.get("details") or []:
                if texte not in details:
                    details.append(texte)
        cause = "C'est la même installation que celle que je regarde."
        if not meme:
            cause = "Une installation FabLab Suite tourne déjà sur ce serveur."
            if dossiers:
                cause = (
                    "Une installation FabLab Suite tourne déjà sur ce serveur, "
                    "dans le dossier " + ", ".join(dossiers) + "."
                )
        problemes.append(
            _problem(
                "port-suite-running",
                "info",
                20,
                (
                    f"FabLab Suite est déjà en marche sur le port {liste}."
                    if nombre == 1
                    else f"FabLab Suite est déjà en marche sur les ports {liste}."
                ),
                cause,
                "Rien n'est à réparer : les applications ont déjà leur place.",
                (
                    "Pour passer à la dernière version, ouvre « Mettre à jour la suite » "
                    "ci-dessous. Rien n'est arrêté."
                ),
                auto=False,
                repair="update-suite",
                command=f"{modes.SCRIPT_LANCEUR} -Update",
                details=details,
            )
        )
    for conflit in conflicts:
        if str(conflit.get("kind") or "") in ("running-suite", "old-suite"):
            continue
        app_id = str(conflit.get("app") or "")
        label = _app_label(app_id)
        port = str(conflit.get("port") or "")
        kind = str(conflit.get("kind") or "unknown")
        nom = str(conflit.get("name") or "").strip()
        projet = str(conflit.get("project") or "").strip()
        details = list(conflit.get("details") or [])
        if kind == "other":
            ident = f"port-other-{app_id}"
            deja = ident in attempted
            libre = conflit.get("free_port")
            action = (
                "Le changement a déjà été tenté. Ouvre le mode avancé pour voir ce qui tient le port."
                if deja
                else (
                    f"Je peux choisir le port libre {libre} et mettre à jour les adresses. "
                    "Rien n'est supprimé."
                    if libre
                    else "Ouvre le mode avancé pour choisir un port libre. Je ne touche à rien."
                )
            )
            problemes.append(
                _problem(
                    ident,
                    "blocked",
                    78,
                    f"Le port {port} est utilisé par {nom or 'un autre logiciel'}.",
                    f"Le port {port} est déjà pris par {nom or 'un autre logiciel'}.",
                    f"{label} ne peut pas démarrer sur ce port.",
                    action,
                    auto=False,
                    repair="change-port" if libre and not deja else "",
                    app=app_id,
                    container=str(conflit.get("container") or ""),
                    confirm=(
                        ""
                        if deja or not libre
                        else f"Changer le port de {label} ? Les adresses changeront."
                    ),
                    details=details,
                    exhausted=deja,
                )
            )
            continue
        ident = f"port-unknown-{app_id}"
        deja = ident in attempted
        cause = f"Le port {port} est occupé, mais le programme qui le tient n'est pas connu."
        if nom:
            cause = f"Le port {port} est occupé par {nom}, mais son rôle n'est pas connu."
        problemes.append(
            _problem(
                ident,
                "attention",
                55,
                f"Le port {port} est déjà pris.",
                cause,
                f"{label} ne peut pas démarrer sur ce port.",
                (
                    "L'arrêt a déjà été tenté. Ouvre le mode avancé pour voir ce qui tient le port."
                    if deja
                    else "Ouvre le mode avancé pour voir ce qui tient le port. Je ne touche à rien."
                ),
                auto=False,
                app=app_id,
                details=details,
                exhausted=deja,
            )
        )
    return problemes


def _domain_problems(
    domain: dict[str, Any], attempted: set[str]
) -> list[dict[str, Any]]:
    if not domain.get("configured"):
        return [
            _problem(
                "domain-not-set",
                "attention",
                45,
                "Le domaine n'est pas réglé.",
                "Aucun nom de domaine n'est enregistré dans le centre de contrôle.",
                "Le site n'est joignable que par l'adresse IP du serveur.",
                "Renseigne le domaine dans le centre de contrôle, onglet Accès. Je ne touche à rien.",
                auto=False,
            ),
            _problem(
                "cert-none",
                "info",
                20,
                "Pas de certificat à surveiller.",
                "Pas de domaine réglé, donc pas de certificat à surveiller.",
                "Le HTTPS public n'est pas actif.",
                "Renseigne le domaine si tu veux HTTPS.",
                auto=False,
            ),
        ]

    nom = str(domain.get("domain") or "").strip()
    resolved = [str(a) for a in (domain.get("resolved") or []) if str(a).strip()]
    serveur = str(domain.get("server_ip") or "").strip()
    if not resolved:
        return [
            _problem(
                "domain-no-resolution",
                "blocked",
                93,
                "Le domaine ne répond pas.",
                f"Le domaine {nom} ne résout vers aucune adresse.",
                "Le site ne s'ouvre pas.",
                "Vérifie le domaine chez l'hébergeur. Je ne touche à rien.",
                auto=False,
                details=[
                    "Vérifie que le domaine existe et que son adresse est bien publiée."
                ],
            )
        ]
    # Le domaine peut passer par la box : dans ce cas il résout vers l'adresse
    # publique du serveur, pas vers son adresse locale. Les deux sont normales.
    public = str(domain.get("public_ip") or "").strip()
    public_connue = bool(domain.get("public_ip_known")) or bool(public)
    if "reaches_server" in domain:
        # None = adresse publique non lisible : on ne conclut pas.
        atteint_le_serveur = domain.get("reaches_server")
    else:
        # Rapport d'une version précédente : on garde l'ancien critère.
        atteint_le_serveur = domain.get("resolves_here")
    sous_domaine = str(
        domain.get("subdomain")
        or (modes.sous_domaine_public("fabhome", nom) if nom else "")
    ).strip()
    sous_resolu = [
        str(a) for a in (domain.get("subdomain_resolved") or []) if str(a).strip()
    ]
    details = [
        f"Adresse locale du serveur : {serveur or 'inconnue'}.",
        (
            f"Adresse publique du serveur : {public}."
            if public_connue
            else "Adresse publique du serveur : pas lue (le serveur n'a pas "
            "répondu sur Internet)."
        ),
        f"Adresse du domaine {nom} : {', '.join(resolved)}.",
    ]
    if sous_resolu:
        details.append(
            f"Adresse du sous-domaine {sous_domaine} : {', '.join(sous_resolu)}."
        )

    if not atteint_le_serveur:
        if not public_connue:
            # Sans adresse publique, rien ne prouve que le domaine est ailleurs.
            return [
                _problem(
                    "domain-address-unknown",
                    "info",
                    35,
                    "Je ne peux pas confirmer l'adresse du domaine.",
                    (
                        f"Le domaine {nom} répond avec {', '.join(resolved)}. "
                        "Le serveur n'a pas répondu sur Internet, donc je ne peux "
                        "pas dire si c'est bien lui."
                    ),
                    "Rien ne bloque si le site s'ouvre.",
                    "Rien à faire ici. Ouvre le mode avancé si le site ne s'ouvre pas.",
                    auto=False,
                    details=details,
                )
            ]
        return [
            _problem(
                "domain-other-address",
                "blocked",
                94,
                "Le domaine pointe vers une autre adresse.",
                (
                    f"Le domaine {nom} répond avec {', '.join(resolved)}, pas "
                    f"avec l'adresse publique de ce serveur ({public})."
                ),
                "Le site ne s'ouvre pas sur ce serveur.",
                (
                    "Vérifie l'adresse chez l'hébergeur : l'enregistrement A doit "
                    "pointer vers l'adresse publique du serveur."
                ),
                auto=False,
                details=details,
            )
        ]

    problemes: list[dict[str, Any]] = []
    if (
        public_connue
        and sous_resolu
        and domain.get("subdomain_reaches_server") is False
    ):
        problemes.append(
            _problem(
                "subdomain-other-address",
                "attention",
                60,
                "Le sous-domaine des applications mène ailleurs.",
                (
                    f"Le sous-domaine {sous_domaine} répond avec "
                    f"{', '.join(sous_resolu)}, pas avec l'adresse publique de ce "
                    f"serveur ({public})."
                ),
                "Les applications passent par ce sous-domaine : elles risquent de "
                "ne pas s'ouvrir.",
                "Vérifie l'adresse de ce sous-domaine chez l'hébergeur.",
                auto=False,
                details=[
                    f"Adresse locale du serveur : {serveur or 'inconnue'}.",
                    f"Adresse publique du serveur : {public}.",
                    f"Adresse du sous-domaine {sous_domaine} : "
                    f"{', '.join(sous_resolu)}.",
                ],
            )
        )
    if not domain.get("router_running"):
        deja = "router-stopped" in attempted
        problemes.append(
            _problem(
                "router-stopped",
                "blocked",
                90,
                "Le routeur du domaine est arrêté.",
                f"Le routeur du domaine (NPM, port {domain.get('router_port') or modes.PORT_ADMIN_NPM}) ne répond pas.",
                "Le site ne s'ouvre pas, même si la suite tourne.",
                (
                    "La relance a déjà été tentée. Ouvre le mode avancé pour voir le routeur."
                    if deja
                    else "Je peux relancer le routeur. Rien n'est relancé sans ton accord."
                ),
                auto=False,
                repair="restart-router",
                confirm="" if deja else "Relancer le routeur du domaine ? Ça prend une minute.",
                details=[
                    "Le routeur est le programme qui reçoit le domaine et dirige vers la suite."
                ],
                exhausted=deja,
            )
        )
    elif not domain.get("suite_ok"):
        problemes.append(
            _problem(
                "router-suite-missing",
                "blocked",
                88,
                "Le routeur ne voit plus la suite.",
                (
                    "Le routeur répond, mais la suite ne répond pas sur son "
                    f"port {domain.get('suite_port') or '?'}."
                ),
                "Le site ne s'ouvre pas.",
                "Ouvre le mode avancé pour vérifier la suite. Je ne touche à rien.",
                auto=False,
                details=[
                    "Le routeur tourne : le problème est entre le routeur et la suite."
                ],
            )
        )
    return problemes


def _certificate_problems(
    cert: dict[str, Any], attempted: set[str]
) -> list[dict[str, Any]]:
    if not cert.get("configured") or cert.get("skipped"):
        return []
    if cert.get("error"):
        return [
            _problem(
                "cert-unknown",
                "attention",
                50,
                "Le certificat n'a pas pu être vérifié.",
                str(cert.get("error")),
                "Le navigateur peut afficher un avertissement.",
                "Ouvre le mode avancé pour vérifier le certificat. Je ne touche à rien.",
                auto=False,
            )
        ]
    try:
        jours = int(cert.get("days_left"))
    except (TypeError, ValueError):
        return []
    date = str(cert.get("end_date_label") or "")
    local = bool(cert.get("local"))
    renouvellement = (
        "Le serveur le renouvelle seul. Je peux lancer le renouvellement maintenant."
        if local
        else "Le routeur le renouvelle seul. Je peux lancer le renouvellement maintenant."
    )
    confirmation = (
        "Renouveler le certificat local ? Caddy le rechargera sans redémarrer."
        if local
        else "Renouveler le certificat ? Le routeur peut redémarrer une minute."
    )
    ouvert = (
        "Ouvre le mode avancé pour voir Caddy."
        if local
        else "Ouvre le mode avancé pour le routeur."
    )
    if jours <= 0:
        deja = "cert-expired" in attempted
        return [
            _problem(
                "cert-expired",
                "blocked",
                86,
                "Le certificat HTTPS a expiré.",
                f"Le certificat a expiré le {date}." if date else "Le certificat a expiré.",
                (
                    "Le navigateur affiche un avertissement. Ce n'est pas une attaque : "
                    "le certificat doit être renouvelé."
                ),
                (
                    f"Le renouvellement a déjà été tenté. {ouvert}"
                    if deja
                    else "Je peux lancer le renouvellement. Rien n'est touché sans ton accord."
                ),
                auto=False,
                repair="renew-cert",
                confirm="" if deja else confirmation,
                details=["Aucune clé privée n'est lue ni affichée."],
                exhausted=deja,
            )
        ]
    if jours <= 14:
        deja = "cert-soon" in attempted
        return [
            _problem(
                "cert-soon",
                "attention",
                84,
                "Le certificat HTTPS expire bientôt.",
                f"Il expire dans {jours} jour{'s' if jours > 1 else ''}, le {date}." if date else f"Il expire dans {jours} jour{'s' if jours > 1 else ''}.",
                "Le navigateur affichera un avertissement après cette date.",
                (
                    f"Le renouvellement a déjà été tenté. {ouvert}"
                    if deja
                    else renouvellement
                ),
                auto=False,
                repair="renew-cert",
                confirm="" if deja else confirmation,
                details=["Aucune clé privée n'est lue ni affichée."],
                exhausted=deja,
            )
        ]
    return []


def _time_problems(
    temps: dict[str, Any], attempted: set[str]
) -> list[dict[str, Any]]:
    offset = temps.get("offset_seconds")
    synchronise = temps.get("synchronized")
    try:
        secondes = float(offset) if offset is not None else None
    except (TypeError, ValueError):
        secondes = None
    if secondes is not None and abs(secondes) > 60:
        deja = "time-drift" in attempted
        minutes = max(1, round(abs(secondes) / 60))
        sens = "en avance" if secondes > 0 else "en retard"
        return [
            _problem(
                "time-drift",
                "attention",
                76,
                "L'heure du serveur est décalée.",
                (
                    f"Le serveur est {sens} de {minutes} minute{'s' if minutes > 1 else ''} "
                    f"par rapport à l'heure de référence ({abs(secondes):.0f} secondes)."
                ),
                (
                    "Les certificats et les connexions peuvent refuser une machine "
                    "dont l'heure est fausse."
                ),
                (
                    "La resynchronisation a déjà été tentée. Ouvre le mode avancé pour l'heure."
                    if deja
                    else "Je peux resynchroniser l'heure. Rien n'est changé sans ton accord."
                ),
                auto=False,
                repair="resync-time",
                confirm="" if deja else "Resynchroniser l'heure du serveur ?",
                details=["C'est le problème le plus souvent invisible."],
                exhausted=deja,
            )
        ]
    if synchronise is False and secondes is None:
        deja = "time-unsynced" in attempted
        return [
            _problem(
                "time-unsynced",
                "attention",
                74,
                "L'heure du serveur n'est pas synchronisée.",
                "Le serveur ne suit pas une horloge de référence.",
                (
                    "Les certificats et les connexions peuvent refuser une machine "
                    "dont l'heure est fausse."
                ),
                (
                    "La resynchronisation a déjà été tentée. Ouvre le mode avancé pour l'heure."
                    if deja
                    else "Je peux resynchroniser l'heure. Rien n'est changé sans ton accord."
                ),
                auto=False,
                repair="resync-time",
                confirm="" if deja else "Resynchroniser l'heure du serveur ?",
                exhausted=deja,
            )
        ]
    return []


def _pronote_problems(
    pronote: dict[str, Any], attempted: set[str], env=None
) -> list[dict[str, Any]]:
    if not pronote_enabled(env) or not pronote.get("unreachable"):
        return []
    return [
        _problem(
            "pronote-unreachable",
            "info",
            10,
            "Pronote ne répond pas en ce moment.",
            "Pronote ne répond pas en ce moment, ce n'est pas votre installation.",
            "Les synchros Pronote de PretGo sont en attente.",
            "Rien à faire sur le serveur. Réessaie plus tard dans PretGo.",
            auto=False,
            details=[
                "Dernier état connu : injoignable (journal des dernières 24 h)."
            ],
        )
    ]


def build_repair_report(
    observations: dict[str, Any],
    *,
    attempted: set[str] | None = None,
    repaired: list[dict[str, Any]] | None = None,
    journal: list[str] | None = None,
) -> dict[str, Any]:
    """Rend les problemes tries, le premier etant celui a montrer en grand."""
    deja = set(attempted or ())
    containers = list(observations.get("containers") or [])
    apps = list(observations.get("apps") or [])
    docker = dict(observations.get("docker") or {})
    disk = dict(observations.get("disk") or {})
    port_conflicts = list(observations.get("port_conflicts") or [])
    domain = dict(observations.get("domain") or {})
    cert = dict(observations.get("certificate") or {})
    temps = dict(observations.get("time") or {})
    pronote = dict(observations.get("pronote") or {})
    backup = dict(observations.get("backup") or {})
    uptime = observations.get("uptime_days")
    try:
        uptime_days = float(uptime) if uptime is not None else None
    except (TypeError, ValueError):
        uptime_days = None

    problemes: list[dict[str, Any]] = []
    problemes.extend(_docker_problems(docker, deja))
    problemes.extend(_domain_problems(domain, deja))
    problemes.extend(_certificate_problems(cert, deja))
    problemes.extend(_time_problems(temps, deja))
    problemes.extend(_pronote_problems(pronote, deja, observations.get("env")))
    problemes.extend(_backup_problems(backup))
    problemes.extend(_disk_problem(disk))
    port_problemes = _port_problems(port_conflicts, deja)
    problemes.extend(port_problemes)
    blocked_apps = {
        str(p.get("app") or "") for p in port_problemes if p.get("app")
    }
    problemes.extend(_app_problems(containers, apps, deja, blocked_apps))
    problemes.extend(_boot_problem(containers, uptime_days, deja))
    problemes.sort(key=lambda p: (SEVERITY_ORDER.get(p["severity"], 9), -p["priority"], p["id"]))

    bloques = sum(1 for p in problemes if p["severity"] == "blocked")
    attentions = sum(1 for p in problemes if p["severity"] == "attention")
    etat = "blocked" if bloques else "attention" if attentions else "ok"
    main = problemes[0] if problemes else None
    return {
        "ok": True,
        "state": etat,
        "problems": problemes,
        "main": main,
        "others": problemes[1:],
        "auto_actions": [
            {
                "problem_id": p["id"],
                "action": p["repair"],
                "app": p.get("app", ""),
                "container": p.get("container", ""),
                "title": p["title"],
            }
            for p in problemes
            if p.get("auto") and p.get("repair")
        ],
        "needs_confirmation": [p for p in problemes if p.get("confirm")],
        "repaired": list(repaired or []),
        "journal": list(journal or []),
        "fiche_note": str(observations.get("fiche_note") or ""),
        "counts": {
            "total": len(problemes),
            "blocked": bloques,
            "attention": attentions,
        },
    }
