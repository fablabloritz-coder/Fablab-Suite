"""Lecture tolérante des sorties de commandes (Windows et serveur).

Python 3.15 décode les sous-processus en UTF-8 strict par défaut. Or Docker,
PowerShell et les commandes Windows localisées peuvent renvoyer du cp1252 ou
du cp850 (0x82 = « é » en cp850). Ce module capture les octets et choisit le
décodage le plus lisible, sans jamais lever d'exception ni perdre la sortie.
"""

from __future__ import annotations

import subprocess
from typing import Any

SORTIE_API_VERSION = 1
_ACCENTS_FRANCAIS = set("éèêëàâäçîïôöùûüÿÉÈÊËÀÂÄÇÎÏÔÖÙÛÜŸœŒ")
_CARACTERES_SUSPECTS = set("‚„†‡‰‹‘•˜™š›žŸ")


def _score(texte: str) -> int:
    """Note la lisibilité d'un décodage : accents français oui, symboles non."""
    score = 0
    for index, caractere in enumerate(texte):
        if caractere in _ACCENTS_FRANCAIS:
            score += 3
        elif caractere in _CARACTERES_SUSPECTS:
            score -= 2
        elif (caractere.isalpha() and not caractere.isascii()
              and caractere not in _ACCENTS_FRANCAIS):
            # Lettre étrangère typique d'un cp850 mal décodé (Ú, Æ...).
            score -= 3
        elif ord(caractere) < 32 and caractere not in "\n\r\t":
            score -= 5
        elif 0x7F <= ord(caractere) <= 0x9F:
            # Contrôles C1 de latin-1 : jamais lisibles à l'écran.
            score -= 5
        elif caractere.isalpha() or caractere.isdigit():
            score += 1
        if (
            caractere.isupper()
            and 0 < index < len(texte) - 1
            and texte[index - 1].isalpha()
            and texte[index + 1].islower()
        ):
            # Majuscule isolée au milieu d'un mot (« SÚrie » en cp850).
            score -= 3
    return score


def decoder_octets(donnees: Any) -> str:
    """Décode une sortie : UTF-8 strict, puis cp1252, cp850, latin-1.

    On garde le décodage le plus lisible ; en dernier recours seulement,
    UTF-8 avec remplacement. Ne lève jamais d'exception.
    """
    if donnees is None:
        return ""
    if isinstance(donnees, str):
        return donnees
    if not isinstance(donnees, (bytes, bytearray)):
        return str(donnees)
    brut = bytes(donnees)
    try:
        return brut.decode("utf-8")
    except UnicodeDecodeError:
        pass
    candidats: list[str] = []
    for encodage in ("cp1252", "cp850"):
        try:
            candidats.append(brut.decode(encodage))
        except UnicodeDecodeError:
            continue
    if not candidats:
        return brut.decode("latin-1", errors="replace")
    return max(candidats, key=_score)


def executer_capture(commande, **options) -> subprocess.CompletedProcess:
    """Comme subprocess.run, mais capture en octets et décode sans planter.

    Les options text/encoding/errors sont retirées : la sortie rendue est
    toujours du texte lisible. Une entrée texte est encodée en UTF-8.
    """
    options = dict(options)
    for cle in ("text", "universal_newlines", "encoding", "errors"):
        options.pop(cle, None)
    entree = options.get("input")
    if isinstance(entree, str):
        options["input"] = entree.encode("utf-8")
    resultat = subprocess.run(commande, **options)
    return subprocess.CompletedProcess(
        getattr(resultat, "args", commande),
        getattr(resultat, "returncode", 0),
        decoder_octets(getattr(resultat, "stdout", None)),
        decoder_octets(getattr(resultat, "stderr", None)),
    )
