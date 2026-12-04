r"""Support d'environnement des tests racine qui pilotent des scripts POSIX.

Sous Windows, `shutil.which("bash")` trouve souvent `C:\Windows\System32\bash.exe`,
le relais WSL : sans distribution installee, il echoue avec
`execvpe(/bin/bash) failed`. Un simple `which` ne prouve donc pas que bash
s'execute. Les modules concernes appellent `exiger_bash_posix()` et renvoient
vers le lanceur Docker quand ce n'est pas le cas.
"""

import os
import shutil
import subprocess
import unittest

BASH = shutil.which("bash")
_SONDE = "printf ok"


def bash_posix_disponible():
    """Vrai si `bash` s'execute vraiment, pas seulement s'il est dans le PATH."""
    if not BASH:
        return False
    if os.name != "nt":
        return True
    try:
        processus = subprocess.run(
            [BASH, "-c", _SONDE],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return processus.returncode == 0 and "ok" in processus.stdout


def exiger_bash_posix():
    """Saute le test ou le module quand aucun bash POSIX utilisable n'existe."""
    if bash_posix_disponible():
        return
    raise unittest.SkipTest(
        "bash POSIX inutilisable ici (relais WSL sans distribution ?) : "
        "lancer la suite racine avec `python tests/run_root_tests_docker.py`."
    )


def exiger_shell_posix():
    """Saute les tests qui pilotent les helpers Linux (chemins, python3).

    `fabsuite-ubuntu.sh` cible Ubuntu : sous Windows, les chemins perdent leurs
    separateurs et `python3` est le raccourci Microsoft Store. Le lanceur Docker
    reproduit l'environnement de la CI.
    """
    if os.name == "nt":
        raise unittest.SkipTest(
            "helpers POSIX non portables sous Windows (chemins, python3) : "
            "lancer la suite racine avec `python tests/run_root_tests_docker.py`."
        )
    exiger_bash_posix()
