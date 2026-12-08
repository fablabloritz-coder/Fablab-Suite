"""Copie hors-site tiree par le poste Windows.

Le serveur ne pousse rien : c'est le poste de l'operateur qui se connecte en
SFTP, choisit le dernier snapshot **valide** et le recopie chez lui (disque
USB, dossier OneDrive/Nextcloud synchronise, NAS monte). Ce module ne fait
aucune entree/sortie reseau : il ne contient que les regles verifiables hors
ligne (choix du snapshot, integrite de la copie, conservation locale,
fraicheur, fichiers d'etat). `fabsuite_ssh_gui.py` apporte le transport.

Invariants :

- le serveur n'est jamais modifie (lecture seule : manifeste, marqueur et
  archives) ;
- un snapshot invalide n'est jamais choisi, jamais copie ;
- seules les copies creees dans ``FabSuite-copies`` peuvent etre supprimees,
  et jamais la plus recente ;
- toute erreur porte un message francais actionnable, jamais une trace.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

# Dossier cree DANS le dossier choisi par l'operateur. Le prefixe rend les
# copies reconnaissables : la suppression ne porte que sur ce dossier.
DOSSIER_COPIES = "FabSuite-copies"
CONFIG_FILENAME = ".fabsuite_offsite.json"
ETAT_FILENAME = ".fabsuite_offsite_etat.json"

CONSERVATION_DEFAUT = 7
SEUIL_ATTENTION_JOURS = 7
SEUIL_CRITIQUE_JOURS = 30
# Marge de securite avant d'accepter une copie : 10 % + 16 Mo.
MARGE_OCTETS = 16 * 1024 * 1024

NOM_SNAPSHOT = re.compile(r"^suite-\d{4}-\d{2}-\d{2}-\d{6}$")


class OffsiteError(RuntimeError):
    """Echec deja explique en francais, affichable tel quel a l'operateur."""


NOMS_RESERVES = {"manifest.json", "snapshot.ok"}


def est_nom_snapshot(nom: str) -> bool:
    return bool(NOM_SNAPSHOT.match(str(nom or "")))


def nom_fichier_sur(nom: str) -> bool:
    """Nom de fichier simple, sans chemin ni lecteur Windows.

    Le manifeste vient du serveur : il ne doit jamais pouvoir ecrire ou lire
    hors du dossier du snapshot (`../evade.tgz`, `C:\\...`, `sous/repertoire`).
    """
    texte = str(nom or "")
    if not texte or texte in (".", ".."):
        return False
    if any(caractere in texte for caractere in ("/", "\\", ":", "\x00")):
        return False
    return texte == Path(texte).name


def taille_lisible(octets) -> str:
    valeur = float(octets or 0)
    unites = ("o", "Ko", "Mo", "Go", "To")
    rang = 0
    while valeur >= 1024 and rang < len(unites) - 1:
        valeur /= 1024
        rang += 1
    if rang == 0:
        return f"{int(valeur)} o"
    return f"{valeur:.1f} {unites[rang]}"


def texte_age(secondes) -> str:
    """Duree en francais, sans dependance au front."""
    if secondes is None:
        return "date inconnue"
    secondes = max(0, int(secondes))
    jours = secondes // 86400
    if jours >= 1:
        return f"il y a {jours} jour{'s' if jours > 1 else ''}"
    heures = secondes // 3600
    if heures >= 1:
        return f"il y a {heures} heure{'s' if heures > 1 else ''}"
    minutes = secondes // 60
    if minutes >= 1:
        return f"il y a {minutes} minute{'s' if minutes > 1 else ''}"
    return "il y a moins d'une minute"


# ─── Destination ───


def verifier_destination(destination, octets_requis: int = 0) -> Path:
    """Verifie et rend le dossier de destination, ou leve une erreur claire."""
    texte = str(destination or "").strip()
    if not texte:
        raise OffsiteError(
            "Aucun dossier de destination n'est enregistre.\n\n"
            "Clique sur « Choisir un dossier… » (disque USB, dossier "
            "OneDrive/Nextcloud synchronise ou NAS monte sous Windows)."
        )
    dossier = Path(texte).expanduser()
    if not dossier.exists():
        raise OffsiteError(
            f"Le dossier « {dossier} » n'existe pas.\n\n"
            "Branche le disque USB (ou ouvre le dossier synchronise), "
            "puis clique de nouveau sur « Récupérer la dernière sauvegarde ». "
            "Si le disque est deja branche, choisis un autre dossier."
        )
    if not dossier.is_dir():
        raise OffsiteError(
            f"« {dossier} » n'est pas un dossier.\n\n"
            "Choisis un dossier de destination avec « Choisir un dossier… »."
        )

    sonde = dossier / f".fabsuite-copie-sonde-{os.getpid()}"
    try:
        with sonde.open("wb") as fichier:
            fichier.write(b"ok")
        sonde.unlink()
    except OSError:
        raise OffsiteError(
            f"Le dossier « {dossier} » n'est pas inscriptible.\n\n"
            "Vérifie qu'il n'est pas en lecture seule (disque protégé, "
            "session réseau expirée) ou choisis un autre dossier."
        ) from None

    if octets_requis:
        try:
            libre = shutil.disk_usage(str(dossier)).free
        except OSError:
            libre = None
        if libre is not None:
            necessaire = int(octets_requis) + max(
                MARGE_OCTETS, int(octets_requis) // 10
            )
            if libre < necessaire:
                raise OffsiteError(
                    f"Il n'y a pas assez de place dans « {dossier} ».\n\n"
                    f"Il faut environ {taille_lisible(necessaire)} et il "
                    f"reste {taille_lisible(libre)}. Libère de la place ou "
                    "choisis un autre dossier."
                )
    return dossier


def dossier_copies(destination) -> Path:
    return Path(destination).expanduser() / DOSSIER_COPIES


# ─── Choix du snapshot distant ───


def lire_marqueur(texte) -> dict:
    """Lignes `cle=valeur` de `snapshot.ok`."""
    valeurs = {}
    for ligne in str(texte or "").splitlines():
        cle, separateur, valeur = ligne.strip().partition("=")
        if separateur and cle.strip():
            valeurs[cle.strip()] = valeur.strip()
    return valeurs


def _sha256_bytes(donnees: bytes) -> str:
    return hashlib.sha256(donnees).hexdigest()


def choisir_snapshot(noms, lire_manifeste, lire_marqueur_snapshot):
    """Dernier snapshot completement valide, du plus recent au plus ancien.

    `lire_manifeste(nom)` et `lire_marqueur_snapshot(nom)` rendent les octets
    bruts (ou None). Un snapshot sans manifeste sain, sans marqueur coherent,
    sans archive ou sans empreinte est ignore : jamais de repli silencieux sur
    un dossier `invalides/`, qui ne porte d'ailleurs pas un nom de snapshot.
    """
    candidats = sorted(
        {str(nom) for nom in noms or [] if est_nom_snapshot(nom)}, reverse=True
    )
    for nom in candidats:
        brut = lire_manifeste(nom)
        if not brut:
            continue
        try:
            manifeste = json.loads(brut.decode("utf-8"))
        except (AttributeError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(manifeste, dict) or manifeste.get("status") != "ok":
            continue
        marqueur_brut = lire_marqueur_snapshot(nom)
        if not marqueur_brut:
            continue
        marqueur = lire_marqueur(
            marqueur_brut.decode("utf-8", errors="replace")
        )
        if marqueur.get("manifest_sha256") != _sha256_bytes(brut):
            continue
        archives = []
        valide = True
        for source in manifeste.get("sources") or []:
            if not isinstance(source, dict):
                valide = False
                break
            nom_archive = str(source.get("archive") or "")
            if not nom_archive:
                # Source absente du serveur : rien a copier pour elle.
                if source.get("exists"):
                    valide = False
                    break
                continue
            if not nom_fichier_sur(nom_archive) or nom_archive in NOMS_RESERVES:
                # Manifeste douteux : jamais de chemin hors du snapshot, jamais
                # d'ecrasement du manifeste ou du marqueur.
                valide = False
                break
            empreinte = str(source.get("sha256") or "")
            taille = source.get("archive_bytes")
            if not re.fullmatch(r"[0-9a-f]{64}", empreinte) or not isinstance(
                taille, int
            ):
                valide = False
                break
            archives.append(
                {
                    "name": nom_archive,
                    "sha256": empreinte,
                    "bytes": taille,
                }
            )
        if not valide or not archives:
            continue
        return {
            "name": nom,
            "manifest": manifeste,
            "manifest_sha256": _sha256_bytes(brut),
            "marker_sha256": _sha256_bytes(marqueur_brut),
            "created_at": str(manifeste.get("created_at") or ""),
            "archives": archives,
            "bytes": sum(archive["bytes"] for archive in archives),
        }
    return None


def fichiers_snapshot(snapshot: dict) -> list[str]:
    """Fichiers a telecharger, manifeste et marqueur compris."""
    return ["manifest.json", "snapshot.ok"] + [
        archive["name"] for archive in snapshot["archives"]
    ]


def verifier_copie(snapshot: dict, dossier) -> dict:
    """Relit la copie telechargee : tailles et empreintes SHA-256."""
    dossier = Path(dossier)
    manifeste = dossier / "manifest.json"
    if not manifeste.is_file():
        raise OffsiteError(
            "La copie téléchargée est incomplète : manifest.json est absent.\n\n"
            "Relance « Récupérer la dernière sauvegarde »."
        )
    marqueur = dossier / "snapshot.ok"
    if not marqueur.is_file():
        raise OffsiteError(
            "La copie téléchargée est incomplète : snapshot.ok est absent.\n\n"
            "Relance « Récupérer la dernière sauvegarde »."
        )
    if snapshot.get("marker_sha256") and _sha256_fichier(marqueur) != snapshot[
        "marker_sha256"
    ]:
        raise OffsiteError(
            "La copie du marqueur snapshot.ok ne correspond pas au serveur.\n\n"
            "Relance la copie ; si le message revient, vérifie le disque de "
            "destination."
        )
    if _sha256_fichier(manifeste) != snapshot["manifest_sha256"]:
        raise OffsiteError(
            "La copie du manifeste ne correspond pas au serveur (empreinte "
            "différente).\n\n"
            "Relance la copie ; si le message revient, vérifie le disque de "
            "destination."
        )
    total = manifeste.stat().st_size
    for archive in snapshot["archives"]:
        if not nom_fichier_sur(archive["name"]) or archive["name"] in NOMS_RESERVES:
            raise OffsiteError(
                "Le manifeste du serveur contient un nom de fichier invalide : "
                "aucun fichier n'a ete lu ni copie."
            )
        chemin = dossier / archive["name"]
        if not chemin.is_file():
            raise OffsiteError(
                f"La copie est incomplète : « {archive['name']} » est absent.\n\n"
                "Relance « Récupérer la dernière sauvegarde »."
            )
        if chemin.stat().st_size != archive["bytes"]:
            raise OffsiteError(
                f"La copie de « {archive['name']} » n'a pas la bonne taille.\n\n"
                "Le transfert s'est interrompu : relance la copie."
            )
        if _sha256_fichier(chemin) != archive["sha256"]:
            raise OffsiteError(
                f"La copie de « {archive['name']} » est altérée (empreinte "
                "différente du serveur).\n\n"
                "Relance la copie ; si le message revient, change de disque "
                "ou de dossier de destination."
            )
        total += archive["bytes"]
    return {"files": len(snapshot["archives"]) + 2, "bytes": total}


def _sha256_fichier(chemin: Path) -> str:
    digest = hashlib.sha256()
    with Path(chemin).open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            digest.update(bloc)
    return digest.hexdigest()


# ─── Copies locales et conservation ───


def lister_copies(dossier, avec_taille: bool = True) -> list[dict]:
    """Copies creees par ce mecanisme, de la plus recente a la plus ancienne.

    `avec_taille=False` evite de parcourir tous les fichiers : le voyant est
    lu a chaque ouverture et sur un disque USB endormi chaque lecture coute.
    """
    racine = Path(dossier)
    if not racine.is_dir() or racine.is_symlink():
        return []
    copies = []
    try:
        entrees = list(racine.iterdir())
    except OSError:
        return []
    for entree in entrees:
        if entree.is_symlink() or not entree.is_dir():
            continue
        if not est_nom_snapshot(entree.name):
            continue
        octets = None
        if avec_taille:
            try:
                octets = sum(
                    fichier.stat().st_size
                    for fichier in entree.rglob("*")
                    if fichier.is_file()
                )
            except OSError:
                octets = None
        copies.append(
            {
                "name": entree.name,
                "path": str(entree),
                "bytes": octets,
                "created_at": _date_depuis_nom(entree.name),
            }
        )
    return sorted(copies, key=lambda copie: copie["name"], reverse=True)


def _date_depuis_nom(nom: str) -> str:
    try:
        moment = datetime.strptime(nom[6:], "%Y-%m-%d-%H%M%S")
    except ValueError:
        return ""
    return moment.astimezone().isoformat(timespec="seconds")


def appliquer_retention(
    dossier, conserver: int = CONSERVATION_DEFAUT, proteger: str = ""
) -> list[str]:
    """Supprime les plus anciennes copies, jamais la plus recente.

    Ne touche qu'aux dossiers dont le nom est celui d'un snapshot, dans le
    dossier de copies. Un fichier tiers, un lien symbolique ou un dossier
    renomme ne sont jamais supprimes.
    """
    conserver = max(1, int(conserver))
    copies = lister_copies(dossier)
    if not copies:
        return []
    gardees = {copie["name"] for copie in copies[:conserver]}
    if proteger:
        gardees.add(proteger)
    supprimees = []
    for copie in copies[conserver:]:
        if copie["name"] in gardees:
            continue
        if _supprimer_copie(Path(copie["path"]), Path(dossier)):
            supprimees.append(copie["name"])
    return supprimees


def supprimer_copie(dossier, nom: str) -> bool:
    """Supprime une copie locale precise, avec les memes garde-fous."""
    if not est_nom_snapshot(nom):
        return False
    return _supprimer_copie(Path(dossier) / nom, Path(dossier))


def _supprimer_copie(chemin: Path, racine: Path) -> bool:
    """Suppression locale gardee : dossier direct, nom de snapshot, sans lien."""
    try:
        if chemin.is_symlink() or not chemin.is_dir():
            return False
        if not est_nom_snapshot(chemin.name):
            return False
        if chemin.parent.resolve() != Path(racine).resolve():
            return False
        shutil.rmtree(chemin)
    except OSError:
        return False
    return True


# ─── Fraicheur du voyant ───


def fraicheur(at, maintenant=None, snapshot: str = "") -> dict:
    """Etat du voyant : vert < 7 j, jaune < 30 j, rouge au-dela.

    Sans aucune copie enregistree, l'etat est rouge : le serveur peut
    sauvegarder, mais rien n'a encore quitte le serveur.
    """
    texte = str(at or "").strip()
    if not texte:
        return {
            "state": "blocked",
            "jours": None,
            "age_seconds": None,
            "at": "",
            "snapshot": snapshot,
        }
    try:
        moment = datetime.fromisoformat(texte)
    except ValueError:
        return {
            "state": "blocked",
            "jours": None,
            "age_seconds": None,
            "at": texte,
            "snapshot": snapshot,
        }
    if moment.tzinfo is None:
        moment = moment.astimezone()
    reference = maintenant or datetime.now().astimezone()
    secondes = max(0, int((reference - moment).total_seconds()))
    jours = secondes // 86400
    if jours < SEUIL_ATTENTION_JOURS:
        etat = "ok"
    elif jours < SEUIL_CRITIQUE_JOURS:
        etat = "attention"
    else:
        etat = "blocked"
    return {
        "state": etat,
        "jours": jours,
        "age_seconds": secondes,
        "at": moment.isoformat(timespec="seconds"),
        "snapshot": snapshot,
    }


# ─── Fichiers locaux ───


def lire_json(chemin, defaut=None):
    try:
        donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if defaut is None else defaut
    return donnees if isinstance(donnees, dict) else ({} if defaut is None else defaut)


def ecrire_json(chemin, donnees) -> bool:
    """Ecriture atomique : un fichier a moitie ecrit ne doit pas etre lu."""
    chemin = Path(chemin)
    try:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        temporaire = chemin.with_name(chemin.name + ".tmp")
        temporaire.write_text(
            json.dumps(donnees, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temporaire, chemin)
    except OSError:
        return False
    return True


def lire_etat(chemin) -> dict:
    return lire_json(chemin)


def ecrire_etat(chemin, donnees) -> bool:
    return ecrire_json(chemin, donnees)


def noter_echec(chemin, message: str, maintenant=None) -> dict:
    """Conserve la derniere reussite et ajoute la derniere tentative en echec."""
    etat = lire_etat(chemin)
    moment = maintenant or datetime.now().astimezone()
    etat["last_attempt"] = moment.isoformat(timespec="seconds")
    etat["last_error"] = str(message or "").strip()[:1000]
    ecrire_etat(chemin, etat)
    return etat
