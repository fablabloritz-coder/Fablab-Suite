"""Moteur de verification et de reparation du mode simple.

Le module ne touche a rien : il lit des observations deja faites par le GUI et
rend la liste des problemes, du plus grave au moins grave. Le backend execute
ensuite les reparations marquees `auto`, une seule fois par probleme.

Vocabulaire : l'ecran parle du « moteur des applications ». Le mot « Docker »
n'apparait qu'une fois, entre parentheses, dans la cause du premier probleme.
"""

from __future__ import annotations

from typing import Any

APP_LABELS = {
    "fabhome": "FabHome",
    "fabtrack": "Fabtrack",
    "pretgo": "PretGo",
    "fabboard": "FabBoard",
    "fabinventory": "FabInventory",
}
APP_IDS = tuple(APP_LABELS)
DEFAULT_PORTS = {
    "fabhome": 3001,
    "fabtrack": 5555,
    "pretgo": 5000,
    "fabboard": 5580,
    "fabinventory": 5590,
}
SEVERITY_ORDER = {"blocked": 0, "attention": 1, "info": 2}
# Un disque est « presque plein » sous 10 % ou sous 2 Go libres. Le seuil le
# plus haut des deux evite d'alerter sur un petit disque deja presque vide.
DISK_MIN_FREE_BYTES = 2 * 1024**3
DISK_MIN_FREE_RATIO = 0.10
BOOT_UPTIME_DAYS = 30
RESTART_POLICIES = ("always", "unless-stopped")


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

    candidats = [c for c in (docker.get("candidates") or []) if c.get("reachable")]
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


def _port_problems(
    conflicts: list[dict[str, Any]], attempted: set[str]
) -> list[dict[str, Any]]:
    problemes: list[dict[str, Any]] = []
    for conflit in conflicts:
        app_id = str(conflit.get("app") or "")
        label = _app_label(app_id)
        port = str(conflit.get("port") or "")
        kind = str(conflit.get("kind") or "unknown")
        nom = str(conflit.get("name") or "").strip()
        projet = str(conflit.get("project") or "").strip()
        details = list(conflit.get("details") or [])
        if kind == "old-suite":
            ident = f"port-old-suite-{app_id}"
            deja = ident in attempted
            morceau = f"{nom} ({projet})" if projet else nom
            problemes.append(
                _problem(
                    ident,
                    "blocked",
                    85,
                    f"Le port {port} est déjà pris par une ancienne installation.",
                    f"Le conteneur {morceau} utilise le port {port}.",
                    f"{label} ne peut pas démarrer sur ce port.",
                    (
                        "L'arrêt a déjà été tenté. Ouvre le mode avancé pour voir l'ancienne installation."
                        if deja
                        else "Je peux arrêter proprement l'ancienne installation. Rien n'est arrêté sans ton accord."
                    ),
                    auto=False,
                    repair="stop-old-suite",
                    app=app_id,
                    container=nom,
                    confirm="" if deja else "Arrêter l'ancienne installation ? Ses données restent en place.",
                    details=details,
                    exhausted=deja,
                )
            )
            continue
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
    uptime = observations.get("uptime_days")
    try:
        uptime_days = float(uptime) if uptime is not None else None
    except (TypeError, ValueError):
        uptime_days = None

    problemes: list[dict[str, Any]] = []
    problemes.extend(_docker_problems(docker, deja))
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
        "counts": {
            "total": len(problemes),
            "blocked": bloques,
            "attention": attentions,
        },
    }
