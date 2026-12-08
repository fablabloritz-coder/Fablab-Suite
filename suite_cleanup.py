"""Inventaire et suppression prudente des restes d'installation FabLab Suite.

Le module ne supprime jamais un dossier de données, un volume Docker ou un
chemin fourni par l'interface : l'inventaire décide seul de ce qui est
supprimable, puis une seconde vérification est faite avant chaque action.

Les suppressions de fichiers locaux se font fichier par fichier et dossier vide
par dossier vide, sans `rm -rf` ni `shutil.rmtree`. Un lien symbolique est
toujours refusé. Chaque suppression est écrite dans un journal texte avant et
après l'action.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

LEGACY_CONTAINER_NAME = "fabstock"
LEGACY_DOCKER_PROJECT = "fabsuite"
LOCAL_CACHE_PREFIX = "ssh-gui"
LOCAL_CACHE_MIN_AGE_DAYS = 7
DOWNLOADED_RELEASE_MIN_AGE_DAYS = 30
LOCAL_CACHE_NAME_RE = re.compile(r"^ssh-gui-(?:v)?\d+$")
DOWNLOADED_RELEASE_RE = re.compile(
    r"^(?:fablab-suite-(?:main|[0-9a-f]{7,40})|fabsuite-(?:gui-)?v?\d+\.\d+(?:\.\d+)?)"
    r"\.(?:zip|tgz|tar\.gz)$"
)
CONTAINER_ID_RE = re.compile(r"^[0-9a-f]{12,64}$")

CLEANUP_LOG_NAME = "nettoyage.log"


class CleanupRefused(RuntimeError):
    """Action refusée par les règles de sécurité, avec une cause lisible."""


def _int_or_none(value: Any) -> int | None:
    if value in (None, "", "-"):
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


def _iso_from_timestamp(value: Any) -> str:
    """Date lisible depuis un epoch, une date ISO ou une valeur absente."""
    if value in (None, "", "-", "0001-01-01T00:00:00Z"):
        return ""
    texte = str(value).strip()
    if texte.isdigit():
        try:
            return datetime.fromtimestamp(int(texte), tz=timezone.utc).astimezone().isoformat(timespec="seconds")
        except (OverflowError, OSError, ValueError):
            return ""
    return texte


def _item(
    item_id: str,
    label: str,
    type_label: str,
    *,
    path: str = "",
    size_bytes: int | None = None,
    last_used_at: str = "",
    reason: str = "",
    recommendation: str = "",
    state: str = "a_verifier",
    deletable: bool = False,
    delete: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "id": item_id,
        "label": label,
        "type": type_label,
        "path": path,
        "size_bytes": size_bytes,
        "last_used_at": last_used_at,
        "reason": reason,
        "recommendation": recommendation,
        "state": state,
        "deletable": bool(deletable),
        "delete": delete or {},
    }


def _add_if_missing_directories(items: list[dict[str, Any]], remote: dict[str, Any]) -> None:
    home = str(remote.get("home") or "").rstrip("/")
    install_dir = str(remote.get("install_dir") or "").rstrip("/")
    script_dir = str(remote.get("script_dir") or "").rstrip("/")
    backup_dir = str(remote.get("backup_dir") or "").rstrip("/")
    dirs = remote.get("dirs") or {}

    if home:
        legacy = f"{home}/fabsuite"
        facts = dirs.get(legacy) or {}
        if facts.get("exists"):
            items.append(
                _item(
                    f"dir:{legacy}",
                    "Ancien dossier fabsuite",
                    "Dossier legacy",
                    path=legacy,
                    size_bytes=_int_or_none(facts.get("size_bytes")),
                    last_used_at=_iso_from_timestamp(facts.get("mtime")),
                    reason=(
                        "Ancien chemin d'installation. Il peut encore contenir des données, "
                        "des sauvegardes ou des fichiers modifiés à la main."
                    ),
                    recommendation=(
                        "Ne pas supprimer depuis Nettoyage. Compare son contenu puis archive-le "
                        "depuis « Maintenance dossiers » si tu es certain qu'il est inutile."
                    ),
                    state="a_verifier",
                )
            )
        else:
            items.append(
                _item(
                    f"dir:{legacy}",
                    "Ancien dossier fabsuite",
                    "Dossier legacy",
                    path=legacy,
                    last_used_at="",
                    reason="Déjà absent : aucun reste à retirer.",
                    recommendation="Aucune action.",
                    state="sain",
                )
            )

    if install_dir:
        facts = dirs.get(install_dir) or {}
        items.append(
            _item(
                f"dir:{install_dir}",
                "Dossier applicatif actuel",
                "Source de vérité",
                path=install_dir,
                size_bytes=_int_or_none(facts.get("size_bytes")),
                last_used_at=_iso_from_timestamp(facts.get("mtime")),
                reason=(
                    "Dossier INSTALL_DIR : code, données des applications et unités systemd "
                    "s'appuient sur ce chemin."
                ),
                recommendation="Conserver. C'est le seul dossier de référence pour les données.",
                state="sain" if facts.get("exists") else "a_verifier",
            )
        )

    if script_dir:
        facts = dirs.get(script_dir) or {}
        items.append(
            _item(
                f"dir:{script_dir}",
                "Dossier de l'installeur",
                "Dossier de travail",
                path=script_dir,
                size_bytes=_int_or_none(facts.get("size_bytes")),
                last_used_at=_iso_from_timestamp(facts.get("mtime")),
                reason="Le GUI y envoie le helper et suite_backup.py avant de lancer les opérations.",
                recommendation="Conserver : ce n'est pas un dossier de données.",
                state="sain" if facts.get("exists") else "a_verifier",
            )
        )

    if backup_dir:
        facts = dirs.get(backup_dir) or {}
        items.append(
            _item(
                f"dir:{backup_dir}",
                "Dossier des sauvegardes",
                "Données protégées",
                path=backup_dir,
                size_bytes=_int_or_none(facts.get("size_bytes")),
                last_used_at=_iso_from_timestamp(facts.get("mtime")),
                reason="Snapshots et marqueurs de sauvegarde : jamais proposé à la suppression.",
                recommendation="Conserver et vérifier depuis la carte Sauvegarde.",
                state="a_conserver",
            )
        )


def _add_file_copies(items: list[dict[str, Any]], remote: dict[str, Any]) -> None:
    install_dir = str(remote.get("install_dir") or "").rstrip("/")
    script_dir = str(remote.get("script_dir") or "").rstrip("/")
    files = remote.get("files") or {}
    units = remote.get("units") or []

    helper_install = f"{install_dir}/fabsuite-ubuntu.sh" if install_dir else ""
    helper_script = f"{script_dir}/fabsuite-ubuntu.sh" if script_dir else ""
    module_install = f"{install_dir}/suite_backup.py" if install_dir else ""
    module_script = f"{script_dir}/suite_backup.py" if script_dir else ""

    def fact(path: str) -> dict[str, Any]:
        return files.get(path) or {}

    def add_copy(path: str, label: str, role: str, used: bool) -> None:
        if not path:
            return
        info = fact(path)
        if not info.get("exists"):
            items.append(
                _item(
                    f"file:{path}",
                    label,
                    "Copie de fichier",
                    path=path,
                    last_used_at="",
                    reason="Fichier absent : rien à retirer.",
                    recommendation="Aucune action.",
                    state="sain",
                )
            )
            return
        items.append(
            _item(
                f"file:{path}",
                label,
                "Copie utilisée" if used else "Copie de secours",
                path=path,
                size_bytes=_int_or_none(info.get("size_bytes")),
                last_used_at=_iso_from_timestamp(info.get("mtime")),
                reason=role,
                recommendation=(
                    "Conserver cette copie : un service ou le GUI l'utilise."
                    if used
                    else "Conserver cette copie de secours : elle permet de réparer un fichier manquant."
                ),
                state="sain" if used else "a_conserver",
            )
        )

    helper_used_by_units = any(
        install_dir and any(install_dir in line for line in unit.get("lines", []))
        for unit in units
    )
    add_copy(
        helper_install,
        "Helper dans le dossier applicatif",
        (
            "Utilisé par les timers systemd (WorkingDirectory=INSTALL_DIR et ./fabsuite-ubuntu.sh)."
            if helper_used_by_units
            else "Copie présente, mais aucune unité lue ne la référence encore."
        ),
        helper_used_by_units,
    )
    add_copy(
        helper_script,
        "Helper dans le dossier de l'installeur",
        "Utilisé par le GUI pour envoyer les fichiers et lancer les actions SSH.",
        True,
    )
    add_copy(
        module_install,
        "Module de sauvegarde dans le dossier applicatif",
        "Copie prioritaire lue par resolve_suite_backup_module ; c'est elle que les timers exécutent.",
        True,
    )
    module_script_used = bool(script_dir and not fact(module_install).get("exists"))
    add_copy(
        module_script,
        "Module de sauvegarde dans le dossier de l'installeur",
        (
            "Utilisé en secours quand la copie du dossier applicatif manque."
            if module_script_used
            else "Copie de secours maintenue par « Upload fichiers » ; la copie applicative reste prioritaire."
        ),
        module_script_used,
    )

    if helper_install and helper_script:
        hash_install = fact(helper_install).get("sha256")
        hash_script = fact(helper_script).get("sha256")
        if hash_install and hash_script and hash_install != hash_script:
            items.append(
                _item(
                    "duplicate:helper-content",
                    "Les deux copies du helper diffèrent",
                    "À vérifier",
                    path=f"{helper_install} / {helper_script}",
                    reason=(
                        "Le GUI utilise la copie de l'installeur, les timers la copie du dossier "
                        "applicatif. Deux contenus différents peuvent exécuter deux versions."
                    ),
                    recommendation=(
                        "Ne supprimer aucune des deux. Relance « Upload fichiers » puis vérifie "
                        "l'état des timers ; si l'écart persiste, compare les deux fichiers avant de continuer."
                    ),
                    state="a_verifier",
                )
            )


def _unit_line_uses_old_path(line: str, old_path: str) -> bool:
    """Vrai si une ligne d'unité référence exactement l'ancien dossier."""
    if not old_path:
        return False
    separateurs = set(' \t="\'`;:,()[]{}')
    jeton = ""
    jetons: list[str] = []
    for caractere in line:
        if caractere in separateurs:
            if jeton:
                jetons.append(jeton)
                jeton = ""
        else:
            jeton += caractere
    if jeton:
        jetons.append(jeton)
    prefixe = old_path + "/"
    return any(jeton == old_path or jeton.startswith(prefixe) for jeton in jetons)


def _add_systemd_items(items: list[dict[str, Any]], remote: dict[str, Any]) -> None:
    home = str(remote.get("home") or "").rstrip("/")
    old_path = f"{home}/fabsuite" if home else ""
    units = remote.get("units") or []
    references: dict[str, list[str]] = {}
    for unit in units:
        path = str(unit.get("path") or "")
        for line in unit.get("lines") or []:
            if _unit_line_uses_old_path(str(line), old_path):
                references.setdefault(path, []).append(str(line).strip())

    for path, lignes in sorted(references.items()):
        items.append(
            _item(
                f"systemd:{path}",
                "Service ou timer encore lié à l'ancien dossier",
                "Configuration systemd",
                path=path,
                last_used_at="",
                reason="L'unité contient encore « " + old_path + " » : elle peut relancer l'ancienne installation.",
                recommendation=(
                    "Ne pas supprimer l'unité à la main. Réinstalle les timers depuis la carte "
                    "Sauvegarde, puis relance l'analyse pour confirmer que l'ancien chemin a disparu."
                ),
                state="a_verifier",
            )
        )
        for index, ligne in enumerate(lignes[:3]):
            if ligne:
                items.append(
                    _item(
                        f"systemd-line:{path}:{index}",
                        "Ligne concernée",
                        "Détail",
                        path=path,
                        reason=ligne[:300],
                        recommendation="À corriger en réinstallant les timers, pas en supprimant le fichier.",
                        state="a_verifier",
                    )
                )

    if not references:
        items.append(
            _item(
                "systemd:aucune-reference",
                "Aucun service ni timer ne pointe vers l'ancien dossier",
                "Configuration systemd",
                path="",
                last_used_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                reason="Les unités FabSuite lues ne contiennent pas l'ancien chemin.",
                recommendation="Aucune action.",
                state="sain",
            )
        )


def _add_container_and_volumes(items: list[dict[str, Any]], remote: dict[str, Any]) -> None:
    container = remote.get("container")
    volumes = remote.get("volumes") or []
    docker_error = str(remote.get("docker_error") or "")

    if docker_error:
        items.append(
            _item(
                "docker:indisponible",
                "Docker n'a pas pu être lu",
                "À vérifier",
                reason=docker_error,
                recommendation="Vérifie que Docker tourne sur le serveur, puis relance l'analyse.",
                state="a_verifier",
            )
        )
    elif not container:
        items.append(
            _item(
                "container:absent",
                "Conteneur legacy fabstock",
                "Conteneur Docker",
                reason="Déjà absent : aucun conteneur à retirer.",
                recommendation="Aucune action.",
                state="sain",
            )
        )
    else:
        nom = str(container.get("name") or "")
        identifiant = str(container.get("id") or "")
        statut = str(container.get("status") or "")
        projet = str(container.get("project") or "")
        home = str(remote.get("home") or "").rstrip("/")
        dossier_legacy = f"{home}/fabsuite" if home else ""
        dossier_projet = str(container.get("working_dir") or "").rstrip("/")
        code = container.get("exit_code")
        volumes_lies = container.get("volumes") or []
        sur = (
            nom == LEGACY_CONTAINER_NAME
            and projet == LEGACY_DOCKER_PROJECT
            and bool(dossier_legacy)
            and dossier_projet == dossier_legacy
            and CONTAINER_ID_RE.match(identifiant)
            and statut not in ("running", "restarting", "paused")
        )
        items.append(
            _item(
                f"container:{nom or LEGACY_CONTAINER_NAME}",
                f"Conteneur legacy {nom or LEGACY_CONTAINER_NAME}",
                "Conteneur Docker",
                path=nom,
                last_used_at=_iso_from_timestamp(container.get("finished_at")),
                reason=(
                    f"Projet Docker « {projet or 'inconnu'} », dossier de projet "
                    f"« {dossier_projet or 'inconnu'} », état « {statut or 'inconnu'} »"
                    + (f", code de sortie {code}" if code not in (None, "") else "")
                    + f", {len(volumes_lies)} volume(s) associé(s)."
                ),
                recommendation=(
                    "Cocher puis « Supprimer la sélection » retire uniquement le conteneur. "
                    "Ses volumes et ses données restent intacts."
                    if sur
                    else "Ne pas supprimer depuis Nettoyage : le conteneur ne correspond pas au reste legacy arrêté attendu."
                ),
                state="legacy" if sur else "a_verifier",
                deletable=sur,
                delete={"kind": "docker_container", "name": nom, "id": identifiant}
                if sur
                else None,
            )
        )

    if not volumes:
        items.append(
            _item(
                "volumes:aucun",
                "Aucun volume Docker associé",
                "Volumes protégés",
                reason="Aucun volume du projet fabsuite n'a été trouvé.",
                recommendation="Aucune action.",
                state="sain",
            )
        )
    for volume in volumes:
        nom = str(volume.get("name") or "")
        if not nom:
            continue
        items.append(
            _item(
                f"volume:{nom}",
                f"Volume Docker {nom}",
                "Données protégées",
                path=str(volume.get("mountpoint") or nom),
                size_bytes=_int_or_none(volume.get("size_bytes")),
                last_used_at=_iso_from_timestamp(volume.get("mtime")),
                reason=(
                    "Volume du projet Docker fabsuite ou monté par le conteneur legacy : "
                    "il peut contenir des données persistantes."
                ),
                recommendation="Jamais supprimé par Nettoyage. Conserve-le tant qu'une sauvegarde vérifiée n'a pas été restaurée.",
                state="a_conserver",
            )
        )


def _local_tree_size(path: Path) -> int:
    total = 0
    try:
        for racine, dossiers, fichiers in os.walk(path, followlinks=False):
            dossiers[:] = [nom for nom in dossiers if not (Path(racine) / nom).is_symlink()]
            for nom in fichiers:
                try:
                    total += (Path(racine) / nom).stat().st_size
                except OSError:
                    continue
    except OSError:
        return total
    return total


def _local_fact(path: Path) -> dict[str, Any]:
    try:
        info = path.lstat()
    except OSError:
        return {"exists": False}
    return {
        "exists": True,
        "is_symlink": path.is_symlink(),
        "size_bytes": _local_tree_size(path) if path.is_dir() and not path.is_symlink() else info.st_size,
        "mtime": info.st_mtime,
    }


def collect_local_facts(
    *,
    local_appdata: str | None = None,
    home: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Lit les caches et téléchargements du poste Windows, sans rien modifier."""
    instant = now or datetime.now(timezone.utc)
    appdata = Path(local_appdata or os.environ.get("LOCALAPPDATA", "") or Path.home())
    app_root = appdata / "FabSuite"
    active_cache = app_root / LOCAL_CACHE_PREFIX
    telechargements = Path(home) / "Downloads" if home else Path.home() / "Downloads"

    caches: list[dict[str, Any]] = []
    if app_root.is_dir():
        for candidate in sorted(app_root.iterdir(), key=lambda p: p.name.lower()):
            if candidate == active_cache or not candidate.is_dir():
                continue
            if not LOCAL_CACHE_NAME_RE.match(candidate.name.lower()):
                continue
            age = max(0.0, (instant.timestamp() - candidate.stat().st_mtime) / 86400)
            caches.append({**_local_fact(candidate), "path": str(candidate), "age_days": round(age, 1)})

    releases: list[dict[str, Any]] = []
    if telechargements.is_dir():
        for candidate in sorted(telechargements.iterdir(), key=lambda p: p.name.lower()):
            if not candidate.is_file() or candidate.is_symlink():
                continue
            nom = candidate.name.lower()
            if not DOWNLOADED_RELEASE_RE.match(nom):
                continue
            age = max(0.0, (instant.timestamp() - candidate.stat().st_mtime) / 86400)
            releases.append({**_local_fact(candidate), "path": str(candidate), "age_days": round(age, 1)})

    return {
        "app_root": str(app_root),
        "active_cache": {**_local_fact(active_cache), "path": str(active_cache)},
        "old_caches": caches,
        "downloads_dir": str(telechargements),
        "releases": releases,
        "log_path": str(app_root / CLEANUP_LOG_NAME),
    }


def _add_local_items(items: list[dict[str, Any]], local: dict[str, Any]) -> None:
    active = local.get("active_cache") or {}
    if active.get("exists"):
        items.append(
            _item(
                f"local-cache:{active.get('path')}",
                "Cache actif du lanceur Windows",
                "Cache utilisé",
                path=str(active.get("path") or ""),
                size_bytes=_int_or_none(active.get("size_bytes")),
                last_used_at=_iso_from_timestamp(active.get("mtime")),
                reason="Cache courant : le lanceur y télécharge le GUI et ses modules.",
                recommendation="Conserver. Utilise « -Update » au lancement pour le rafraîchir.",
                state="a_conserver",
            )
        )

    old_caches = local.get("old_caches") or []
    if not old_caches:
        items.append(
            _item(
                "local-cache:aucun",
                "Vieux caches du lanceur Windows",
                "Cache",
                reason="Aucun ancien dossier de cache trouvé.",
                recommendation="Aucune action.",
                state="sain",
            )
        )
    for cache in old_caches:
        path = str(cache.get("path") or "")
        age = float(cache.get("age_days") or 0)
        sur = not cache.get("is_symlink") and age >= LOCAL_CACHE_MIN_AGE_DAYS
        items.append(
            _item(
                f"local-cache:{path}",
                f"Ancien cache {Path(path).name}",
                "Cache du lanceur",
                path=path,
                size_bytes=_int_or_none(cache.get("size_bytes")),
                last_used_at=_iso_from_timestamp(cache.get("mtime")),
                reason=(
                    f"Dossier de cache {LOCAL_CACHE_PREFIX}-<nombre> qui n'est pas le cache actif ; "
                    f"dernière modification il y a {age:g} jour(s)."
                ),
                recommendation=(
                    "Cocher puis « Supprimer la sélection » : le lanceur recrée son cache au besoin."
                    if sur
                    else "Trop récent ou lien symbolique : à conserver pour l'instant."
                ),
                state="legacy" if sur else "a_conserver",
                deletable=sur,
                delete={"kind": "local_cache", "path": path, "root": str(local.get("app_root") or "")} if sur else None,
            )
        )

    releases = local.get("releases") or []
    if not releases:
        items.append(
            _item(
                "release:aucune",
                "Anciennes releases téléchargées",
                "Archive",
                reason="Aucune archive FabLab Suite trouvée dans Téléchargements.",
                recommendation="Aucune action.",
                state="sain",
            )
        )
    for release in releases:
        path = str(release.get("path") or "")
        age = float(release.get("age_days") or 0)
        sur = not release.get("is_symlink") and age >= DOWNLOADED_RELEASE_MIN_AGE_DAYS
        items.append(
            _item(
                f"release:{path}",
                f"Archive {Path(path).name}",
                "Release téléchargée",
                path=path,
                size_bytes=_int_or_none(release.get("size_bytes")),
                last_used_at=_iso_from_timestamp(release.get("mtime")),
                reason=f"Archive FabLab Suite dans Téléchargements, non modifiée depuis {age:g} jour(s).",
                recommendation=(
                    "Cocher puis « Supprimer la sélection » retire seulement cette archive."
                    if sur
                    else "Archive récente : à conserver."
                ),
                state="legacy" if sur else "a_conserver",
                deletable=sur,
                delete={"kind": "local_release", "path": path, "root": str(local.get("downloads_dir") or "")}
                if sur
                else None,
            )
        )


def parse_remote_facts(text: str) -> dict[str, Any]:
    """Lit la sortie structurée de la lecture distante, sans exécuter de code."""
    facts: dict[str, Any] = {
        "home": "",
        "install_dir": "",
        "script_dir": "",
        "backup_dir": "",
        "dirs": {},
        "files": {},
        "container": None,
        "volumes": [],
        "units": [],
        "errors": [],
        "docker_error": "",
    }
    for brute in str(text or "").splitlines():
        ligne = brute.strip()
        if not ligne or "|" not in ligne:
            continue
        marqueur, _, reste = ligne.partition("|")
        if marqueur == "BASE":
            morceaux = reste.split("|", 3)
            if len(morceaux) == 4:
                facts["home"], facts["install_dir"], facts["script_dir"], facts["backup_dir"] = morceaux
        elif marqueur == "DIR":
            morceaux = reste.split("|", 3)
            if len(morceaux) == 4:
                chemin, taille, mtime, lien = morceaux
                facts["dirs"][chemin] = {
                    "exists": True,
                    "size_bytes": _int_or_none(taille),
                    "mtime": mtime,
                    "is_symlink": lien == "1",
                }
        elif marqueur == "FILE":
            morceaux = reste.split("|", 4)
            if len(morceaux) == 5:
                chemin, taille, mtime, empreinte, lien = morceaux
                facts["files"][chemin] = {
                    "exists": True,
                    "size_bytes": _int_or_none(taille),
                    "mtime": mtime,
                    "sha256": empreinte,
                    "is_symlink": lien == "1",
                }
        elif marqueur == "CONTAINER":
            morceaux = reste.split("|", 7)
            if len(morceaux) == 8:
                identifiant, nom, statut, code, projet, dossier, cree, termine = morceaux
                facts["container"] = {
                    "id": identifiant,
                    "name": nom.lstrip("/"),
                    "status": statut,
                    "exit_code": code,
                    "project": projet,
                    "working_dir": dossier,
                    "created_at": cree,
                    "finished_at": termine,
                    "volumes": [],
                }
        elif marqueur == "VOLUME":
            morceaux = reste.split("|", 4)
            if len(morceaux) == 5:
                nom, taille, mtime, point_montage, utilise = morceaux
                facts["volumes"].append(
                    {
                        "name": nom,
                        "size_bytes": _int_or_none(taille),
                        "mtime": mtime,
                        "mountpoint": point_montage,
                        "in_use": utilise == "1",
                    }
                )
                if utilise == "1" and facts["container"] is not None:
                    facts["container"]["volumes"].append(nom)
        elif marqueur == "UNIT":
            chemin, _, ligne = reste.partition("|")
            facts["units"].append({"path": chemin, "lines": [ligne]})
        elif marqueur == "ERROR":
            facts["errors"].append(reste)
        elif marqueur == "DOCKER":
            if reste in ("absent", "indisponible"):
                facts["docker_error"] = "Docker n'est pas disponible sur le serveur."
            else:
                facts["docker_error"] = reste

    if not facts["home"]:
        facts["errors"].append("Réponse du serveur incomplète : HOME n'a pas été lu.")
    return facts


def build_inventory(
    remote: dict[str, Any] | None,
    local: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Construit l'inventaire complet à partir de faits déjà lus."""
    remote = remote or {}
    local = local or {}
    items: list[dict[str, Any]] = []
    errors = list(remote.get("errors") or [])

    # Le conteneur legacy et ses volumes d'abord : c'est l'action principale
    # de la page, les dossiers et copies viennent ensuite comme contexte.
    _add_container_and_volumes(items, remote)
    _add_if_missing_directories(items, remote)
    _add_file_copies(items, remote)
    _add_systemd_items(items, remote)
    _add_local_items(items, local)

    # Un doublon d'identifiant rendrait la sélection ambiguë : on refuse de
    # proposer l'inventaire plutôt que de laisser le front choisir au hasard.
    identifiants = [item["id"] for item in items]
    doublons = sorted({identifiant for identifiant in identifiants if identifiants.count(identifiant) > 1})
    if doublons:
        errors.append("Inventaire ambigu, identifiants en double : " + ", ".join(doublons))

    supprimables = [item for item in items if item["deletable"]]
    return {
        "generated_at": (now or datetime.now(timezone.utc)).astimezone().isoformat(timespec="seconds"),
        "source_of_truth": {
            "install_dir": str(remote.get("install_dir") or ""),
            "backup_dir": str(remote.get("backup_dir") or ""),
            "script_dir": str(remote.get("script_dir") or ""),
        },
        "items": items,
        "deletable_count": len(supprimables),
        "protected_count": sum(1 for item in items if item["state"] in ("a_conserver", "a_verifier")),
        "errors": errors,
        "log_path": str(local.get("log_path") or ""),
    }


def selection(
    inventory: dict[str, Any], ids: Iterable[str], *, accept_absent: bool = False
) -> tuple[list[dict[str, Any]], list[str]]:
    """Sépare les éléments trouvés des éléments déjà absents.

    Un identifiant qui n'était pas dans l'inventaire de référence est refusé :
    seule une disparition entre l'inventaire et l'action est un « déjà absent ».
    """
    demandes = list(
        dict.fromkeys(str(identifiant) for identifiant in ids or [] if str(identifiant).strip())
    )
    par_id = {item["id"]: item for item in inventory.get("items") or []}
    trouves: list[dict[str, Any]] = []
    absents: list[str] = []
    for identifiant in demandes:
        item = par_id.get(identifiant)
        if item is None:
            if not accept_absent:
                raise CleanupRefused(
                    f"Élément inconnu de l'inventaire : {identifiant}. Relancez l'analyse."
                )
            absents.append(identifiant)
            continue
        if not item.get("deletable"):
            raise CleanupRefused(
                f"« {item.get('label') or identifiant} » n'est pas proposé à la suppression : "
                f"{item.get('recommendation') or 'élément protégé.'}"
            )
        trouves.append(item)
    return trouves, absents


def _chemin_sous(path: Path, root: Path) -> Path:
    """Résout un chemin et vérifie qu'il reste strictement sous `root`."""
    cible = Path(path)
    if cible.is_symlink():
        raise CleanupRefused(f"Lien symbolique refusé : {cible}")
    racine = Path(root).resolve(strict=False)
    resolue = cible.resolve(strict=False)
    if resolue == racine or racine not in resolue.parents:
        raise CleanupRefused(f"Chemin hors de la racine autorisée : {cible}")
    return cible


def _age_days(path: Path) -> float:
    """Âge du dernier changement, pour revalider juste avant suppression."""
    try:
        return (datetime.now(timezone.utc).timestamp() - path.stat().st_mtime) / 86400.0
    except OSError:
        return 0.0


def _scan_cache_tree(path: Path) -> tuple[list[Path], list[Path]]:
    """Liste fichiers et dossiers après avoir refusé tout lien symbolique."""
    fichiers: list[Path] = []
    dossiers: list[Path] = []
    for racine, noms_dossiers, noms_fichiers in os.walk(path, followlinks=False):
        base = Path(racine)
        for nom in list(noms_dossiers):
            candidat = base / nom
            if candidat.is_symlink():
                raise CleanupRefused(f"Lien symbolique refusé dans le cache : {candidat}")
            dossiers.append(candidat)
        for nom in noms_fichiers:
            candidat = base / nom
            if candidat.is_symlink():
                raise CleanupRefused(f"Lien symbolique refusé dans le cache : {candidat}")
            if not candidat.is_file():
                raise CleanupRefused(f"Type de fichier refusé dans le cache : {candidat}")
            fichiers.append(candidat)
    return fichiers, dossiers


def append_cleanup_log(
    log_path: str | Path,
    action: str,
    target: str,
    detail: str = "",
    *,
    when: datetime | None = None,
) -> None:
    """Ajoute une ligne au journal, en créant son dossier si nécessaire."""
    chemin = Path(log_path)
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        horodatage = (when or datetime.now(timezone.utc)).astimezone().isoformat(timespec="seconds")
        ligne = " | ".join(
            [horodatage, str(action).replace("|", "/"), str(target).replace("|", "/"), str(detail).replace("|", "/")]
        )
        with chemin.open("a", encoding="utf-8") as flux:
            flux.write(ligne + "\n")
    except OSError as exc:
        raise CleanupRefused(f"Journal de nettoyage inaccessible ({chemin}) : {exc}") from exc


def remove_local_item(item: dict[str, Any], *, log_path: str | Path) -> dict[str, Any]:
    """Supprime un cache ou une archive locale, jamais un dossier de données."""
    action = item.get("delete") or {}
    kind = str(action.get("kind") or "")
    path = Path(str(action.get("path") or item.get("path") or ""))
    root = Path(str(action.get("root") or ""))

    if kind not in ("local_cache", "local_release"):
        raise CleanupRefused("Ce type d'élément local n'est pas supprimable par Nettoyage.")
    if not str(path) or not str(root):
        raise CleanupRefused("Chemin ou racine manquante : suppression refusée.")
    if not path.exists():
        append_cleanup_log(log_path, "deja-absent", path, kind)
        return {"id": item["id"], "resultat": "deja_absent", "message": "Déjà absent."}

    cible = _chemin_sous(path, root)
    if kind == "local_release":
        if not cible.is_file():
            raise CleanupRefused(f"Une release doit être un fichier simple : {cible}")
        if not DOWNLOADED_RELEASE_RE.match(cible.name.lower()):
            raise CleanupRefused(f"Nom d'archive inattendu : {cible.name}")
        if _age_days(cible) < DOWNLOADED_RELEASE_MIN_AGE_DAYS:
            raise CleanupRefused("Cette archive a été modifiée depuis l'analyse ; suppression refusée.")
    else:
        if not cible.is_dir():
            raise CleanupRefused(f"Un cache doit être un dossier : {cible}")
        if not LOCAL_CACHE_NAME_RE.match(cible.name.lower()):
            raise CleanupRefused(f"Nom de cache inattendu : {cible.name}")
        if _age_days(cible) < LOCAL_CACHE_MIN_AGE_DAYS:
            raise CleanupRefused("Ce cache a été modifié depuis l'analyse ; suppression refusée.")

    append_cleanup_log(log_path, "debut-suppression", cible, kind)
    try:
        if kind == "local_release":
            cible.unlink()
            message = "Archive supprimée."
        else:
            fichiers, dossiers = _scan_cache_tree(cible)
            for fichier in fichiers:
                fichier.unlink()
            for dossier in sorted(dossiers, key=lambda p: len(p.parts), reverse=True):
                dossier.rmdir()
            cible.rmdir()
            message = "Ancien cache supprimé (fichiers puis dossiers vides)."
    except OSError as exc:
        append_cleanup_log(log_path, "echec-suppression", cible, str(exc))
        raise CleanupRefused(f"Suppression impossible ({cible}) : {exc}") from exc

    append_cleanup_log(log_path, "supprime", cible, kind)
    return {"id": item["id"], "resultat": "supprime", "message": message}


def cleanup_log_path(local: dict[str, Any] | None = None) -> str:
    """Journal local du GUI, à côté du cache du lanceur quand il existe."""
    local = local or {}
    app_root = str(local.get("app_root") or "")
    base = Path(app_root) if app_root else Path(os.environ.get("LOCALAPPDATA", "") or Path.home()) / "FabSuite"
    return str(base / CLEANUP_LOG_NAME)


def container_delete_allowed(item: dict[str, Any]) -> bool:
    """Vérifie la forme d'une action conteneur avant d'appeler Docker."""
    action = item.get("delete") or {}
    return (
        item.get("deletable") is True
        and item.get("state") == "legacy"
        and action.get("kind") == "docker_container"
        and action.get("name") == LEGACY_CONTAINER_NAME
        and bool(CONTAINER_ID_RE.match(str(action.get("id") or "")))
    )
