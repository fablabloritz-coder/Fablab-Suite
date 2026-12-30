"""Certificat HTTPS local de FabLab Suite, sans nom de domaine.

Le certificat est fabrique par le serveur avec ``openssl``. Il porte sur une
seule base plusieurs noms : ``localhost``, les adresses IP du serveur et son
nom d'hote. Il n'est pas reconnu d'avance par les navigateurs : c'est normal
pour un reseau local sans autorite publique.

Regles de securite :

- la cle privee ne quitte jamais le serveur et n'est jamais imprimee ;
- ``status`` ne lit que le certificat public et dit seulement si la cle existe ;
- une regeneration ecrit dans des fichiers temporaires puis les remplace, donc
  un echec d'``openssl`` laisse l'ancien certificat en place ;
- aucun nom saisi n'est passe brut a ``openssl`` : chaque nom est valide.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

CERT_FILE = "cert.pem"
KEY_FILE = "key.pem"
META_FILE = "names.json"
DEFAULT_DAYS = 365
DEFAULT_RENEW_BEFORE_DAYS = 30
CN = "FabLab Suite (local)"
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\."
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
)


class TlsError(RuntimeError):
    """Erreur lisible, sans contenu de cle privee."""


def _openssl() -> str:
    chemin = shutil.which("openssl")
    if not chemin:
        raise TlsError(
            "La commande openssl est absente du serveur. Installe le paquet "
            "openssl, puis réessaie."
        )
    return chemin


def normaliser_nom(valeur: str) -> str:
    """Nom DNS valide, en minuscules, sans point final."""
    nom = str(valeur or "").strip().lower().rstrip(".")
    if not nom or not HOSTNAME_RE.fullmatch(nom):
        raise TlsError(f"Nom d'hôte invalide : {valeur!r}.")
    return nom


def normaliser_ip(valeur: str) -> str:
    """Adresse IP v4 ou v6 valide, sans zone."""
    try:
        return str(ipaddress.ip_address(str(valeur or "").strip()))
    except ValueError as exc:
        raise TlsError(f"Adresse IP invalide : {valeur!r}.") from exc


def noms_pour_certificat(
    noms: Iterable[str] = (), ips: Iterable[str] = ()
) -> list[str]:
    """Noms couverts, dans un ordre stable et sans doublon.

    ``localhost`` et la boucle locale sont toujours inclus : le serveur peut
    toujours se joindre lui-meme, meme si son adresse reseau change.
    """
    valeurs = ["localhost", "127.0.0.1", "::1"]
    for nom in noms:
        valeurs.append(normaliser_nom(nom))
    for ip in ips:
        valeurs.append(normaliser_ip(ip))
    vus: set[str] = set()
    resultat: list[str] = []
    for valeur in valeurs:
        cle = valeur.lower()
        if cle in vus:
            continue
        vus.add(cle)
        resultat.append(valeur)
    return resultat


def _san(valeurs: Iterable[str]) -> str:
    morceaux = []
    for valeur in valeurs:
        try:
            ipaddress.ip_address(valeur)
        except ValueError:
            morceaux.append(f"DNS:{valeur}")
        else:
            morceaux.append(f"IP:{valeur}")
    return "subjectAltName=" + ",".join(morceaux)


def _lire_date(texte: str) -> datetime:
    valeur = texte.strip()
    for format_date in ("%b %d %H:%M:%S %Y %Z", "%b %d %H:%M:%S %Y"):
        try:
            date = datetime.strptime(valeur, format_date)
        except ValueError:
            continue
        return date.replace(tzinfo=timezone.utc)
    raise TlsError("La date du certificat n'a pas pu être lue.")


def _jours_restants(expiration: datetime, maintenant: datetime) -> int:
    secondes = (expiration - maintenant).total_seconds()
    if secondes <= 0:
        return 0
    return max(1, int(math.ceil(secondes / 86400)))


def lire_certificat(chemin: Path) -> dict[str, Any]:
    """Lit le certificat public : empreinte, noms, expiration, aucune cle."""
    chemin = Path(chemin)
    if not chemin.is_file():
        return {"configured": False}
    commande = [
        _openssl(),
        "x509",
        "-in",
        str(chemin),
        "-noout",
        "-fingerprint",
        "-sha256",
        "-enddate",
        "-ext",
        "subjectAltName",
    ]
    resultat = subprocess.run(
        commande,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        check=False,
    )
    if resultat.returncode != 0:
        return {
            "configured": True,
            "error": "Le certificat local n'a pas pu être lu.",
        }
    empreinte = ""
    expiration_texte = ""
    noms: list[str] = []
    for ligne in resultat.stdout.splitlines():
        texte = ligne.strip()
        if "Fingerprint=" in texte:
            empreinte = texte.split("Fingerprint=", 1)[1].strip().upper()
        elif texte.startswith("notAfter="):
            expiration_texte = texte.split("notAfter=", 1)[1].strip()
        elif texte.startswith("DNS:") or texte.startswith("IP Address:"):
            for morceau in texte.split(","):
                morceau = morceau.strip()
                if morceau.startswith("DNS:"):
                    noms.append(morceau[len("DNS:"):].strip())
                elif morceau.startswith("IP Address:"):
                    valeur_ip = morceau[len("IP Address:"):].strip()
                    try:
                        noms.append(str(ipaddress.ip_address(valeur_ip)))
                    except ValueError:
                        noms.append(valeur_ip)
    if not empreinte or not expiration_texte:
        return {
            "configured": True,
            "error": "Le certificat local est incomplet ou illisible.",
        }
    try:
        expiration = _lire_date(expiration_texte)
    except TlsError as exc:
        return {"configured": True, "error": str(exc)}
    maintenant = datetime.now(timezone.utc)
    jours = _jours_restants(expiration, maintenant)
    return {
        "configured": True,
        "fingerprint_sha256": empreinte,
        "fingerprint": empreinte,
        "names": noms,
        "not_after": expiration.isoformat(),
        "end_date_label": expiration.strftime("%d/%m/%Y"),
        "days_left": jours,
        "expired": jours <= 0,
    }


def statut(
    dossier: str | Path, *, renew_before_days: int = DEFAULT_RENEW_BEFORE_DAYS
) -> dict[str, Any]:
    """Etat du certificat local, sans jamais lire le contenu de la cle."""
    dossier = Path(dossier)
    cert = dossier / CERT_FILE
    key = dossier / KEY_FILE
    etat = lire_certificat(cert)
    etat["cert_path"] = str(cert)
    etat["key_present"] = key.is_file()
    etat["renew_before_days"] = max(0, int(renew_before_days))
    etat["auto_renew"] = True
    if etat.get("expired"):
        etat["renew_now"] = True
    elif etat.get("configured") and not etat.get("error"):
        etat["renew_now"] = int(etat.get("days_left") or 0) <= int(
            etat["renew_before_days"]
        )
    else:
        etat["renew_now"] = True
    return etat


def _ecrire_meta(dossier: Path, noms: list[str], jours: int) -> None:
    contenu = {
        "names": noms,
        "validity_days": int(jours),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    temporaire = dossier / (META_FILE + ".tmp")
    temporaire.write_text(
        json.dumps(contenu, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.chmod(temporaire, 0o600)
    os.replace(temporaire, dossier / META_FILE)


def _generer(
    dossier: Path, noms: list[str], jours: int, openssl: str
) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    os.chmod(dossier, 0o700)
    fd_cert, chemin_cert = tempfile.mkstemp(
        prefix=".cert-", suffix=".pem", dir=dossier
    )
    os.close(fd_cert)
    fd_key, chemin_key = tempfile.mkstemp(
        prefix=".key-", suffix=".pem", dir=dossier
    )
    os.close(fd_key)
    temporaire_cert = Path(chemin_cert)
    temporaire_key = Path(chemin_key)
    try:
        os.chmod(temporaire_key, 0o600)
        commande = [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-sha256",
            "-nodes",
            "-days",
            str(int(jours)),
            "-subj",
            f"/CN={CN}",
            "-addext",
            _san(noms),
            "-keyout",
            str(temporaire_key),
            "-out",
            str(temporaire_cert),
        ]
        resultat = subprocess.run(
            commande,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if resultat.returncode != 0:
            raise TlsError(
                "Le certificat local n'a pas pu être fabriqué. Vérifie que "
                "le paquet openssl est complet, puis réessaie."
            )
        os.chmod(temporaire_cert, 0o600)
        os.chmod(temporaire_key, 0o600)
        os.replace(temporaire_cert, dossier / CERT_FILE)
        os.replace(temporaire_key, dossier / KEY_FILE)
        _ecrire_meta(dossier, noms, jours)
    finally:
        for chemin in (temporaire_cert, temporaire_key):
            try:
                chemin.unlink()
            except FileNotFoundError:
                pass


def assurer(
    dossier: str | Path,
    *,
    noms: Iterable[str] = (),
    ips: Iterable[str] = (),
    jours: int = DEFAULT_DAYS,
    renew_before_days: int = DEFAULT_RENEW_BEFORE_DAYS,
) -> dict[str, Any]:
    """Fabrique le certificat s'il manque, s'il est vieux ou si les noms changent."""
    dossier = Path(dossier)
    voulus = noms_pour_certificat(noms, ips)
    avant = statut(dossier, renew_before_days=renew_before_days)
    def _cle_nom(valeur: str) -> str:
        texte = str(valeur or "").strip().lower()
        try:
            return str(ipaddress.ip_address(texte))
        except ValueError:
            return texte.rstrip(".")

    memes_noms = (
        avant.get("configured")
        and not avant.get("error")
        and {_cle_nom(nom) for nom in avant.get("names") or []}
        == {_cle_nom(nom) for nom in voulus}
    )
    if (
        memes_noms
        and avant.get("key_present")
        and not avant.get("renew_now")
    ):
        avant["changed"] = False
        return avant

    openssl = _openssl()
    _generer(dossier, voulus, max(1, int(jours)), openssl)
    apres = statut(dossier, renew_before_days=renew_before_days)
    apres["changed"] = True
    return apres


def _arguments() -> argparse.ArgumentParser:
    analyseur = argparse.ArgumentParser(
        description="Certificat HTTPS local FabLab Suite (sans domaine)."
    )
    sous = analyseur.add_subparsers(dest="commande", required=True)
    for commande in ("ensure", "status"):
        p = sous.add_parser(commande)
        p.add_argument("--dir", required=True)
        p.add_argument("--name", action="append", default=[])
        p.add_argument("--ip", action="append", default=[])
        p.add_argument("--days", type=int, default=DEFAULT_DAYS)
        p.add_argument(
            "--renew-before", type=int, default=DEFAULT_RENEW_BEFORE_DAYS
        )
    return analyseur


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments().parse_args(argv)
    try:
        if arguments.commande == "ensure":
            resultat = assurer(
                arguments.dir,
                noms=arguments.name,
                ips=arguments.ip,
                jours=arguments.days,
                renew_before_days=arguments.renew_before,
            )
        else:
            resultat = statut(
                arguments.dir, renew_before_days=arguments.renew_before
            )
    except TlsError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    resultat["ok"] = True
    print(json.dumps(resultat, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
