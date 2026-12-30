"""Tests de la lecture tolérante des sorties de commandes.

Python 3.15 décode les sous-processus en UTF-8 strict : une sortie Windows
en cp1252 ou cp850 (0x82 = « é ») ne doit jamais lever dans le thread de
lecture ni perdre la sortie. Ces tests couvrent le décodeur, l'exécuteur
local de deploy_core et un appel PowerShell du GUI.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui as gui  # noqa: E402
from deploy_core.adapters.local import LocalCommandExecutor  # noqa: E402
from deploy_core.models import StepSpec  # noqa: E402
from fabsuite_sortie import decoder_octets, executer_capture  # noqa: E402

_PYTHON_BYTES = "import sys; sys.stdout.buffer.write({octets!r})"


def _commande_octets(octets: bytes) -> str:
    script = _PYTHON_BYTES.format(octets=octets)
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"


class DecoderOctetsTest(unittest.TestCase):
    def test_utf8_strict_garde_les_accents(self):
        self.assertEqual(decoder_octets("Série activé\n".encode("utf-8")), "Série activé\n")

    def test_cp1252_est_lisible(self):
        self.assertEqual(decoder_octets(b"S\xe9rie"), "Série")

    def test_cp850_est_lisible(self):
        self.assertEqual(decoder_octets(b"activ\x82"), "activé")

    def test_ponctuation_cp1252_reste_lisible(self):
        brut = b"L\x92utilisateur a \xe9t\xe9 cr\xe9\xe9 \x97 s\xe9rie\x85"
        self.assertEqual(
            decoder_octets(brut), "L’utilisateur a été créé — série…"
        )

    def test_octets_invalides_ne_levent_pas(self):
        texte = decoder_octets(b"\xff\xfe\x81\x00abc")
        self.assertIsInstance(texte, str)
        self.assertIn("abc", texte)

    def test_texte_et_none(self):
        self.assertEqual(decoder_octets(None), "")
        self.assertEqual(decoder_octets("déjà texte"), "déjà texte")


class ExecuterCaptureTest(unittest.TestCase):
    def test_capture_reelle_cp1252_et_cp850(self):
        for octets, attendu in ((b"S\xe9rie", "Série"), (b"activ\x82", "activé")):
            resultat = executer_capture(
                [sys.executable, "-c", _PYTHON_BYTES.format(octets=octets)],
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertEqual(resultat.stdout, attendu)

    def test_entree_texte_est_encodee_en_octets(self):
        resultat = executer_capture(
            [
                sys.executable,
                "-c",
                "import sys; data = sys.stdin.buffer.read().decode('utf-8'); "
                "sys.stdout.buffer.write(data.upper().encode('utf-8'))",
            ],
            input="série",
            capture_output=True,
            timeout=20,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(resultat.stdout, "SÉRIE")

    def test_local_command_executor_decode_cp850(self):
        executeur = LocalCommandExecutor(working_dir=str(ROOT))
        etape = StepSpec(
            step_id="echo",
            label="Echo accents",
            command=_commande_octets(b"activ\x82"),
        )
        resultat = executeur.run(etape)
        self.assertEqual(resultat.exit_code, 0, resultat.stderr)
        self.assertEqual(resultat.stdout, "activé")


class PowerShellGuiTest(unittest.TestCase):
    def test_lire_raccourci_decode_cp1252_et_cp850(self):
        for encodage, dossier in (("cp1252", "Série"), ("cp850", "activé")):
            with self.subTest(encodage=encodage):
                donnees = {
                    "TargetPath": f"C:\\{dossier}\\run_fabsuite_ssh.ps1",
                    "Arguments": "-Branch beta -Update",
                    "WorkingDirectory": f"C:\\{dossier}",
                }
                sortie = json.dumps(donnees, ensure_ascii=False).encode(encodage)

                def faux_run(commande, **kwargs):
                    self.assertNotIn("text", kwargs)
                    self.assertNotIn("encoding", kwargs)
                    return subprocess.CompletedProcess([], 0, stdout=sortie, stderr=b"")

                with mock.patch.object(gui.platform, "system", return_value="Windows"), \
                        mock.patch.object(gui.subprocess, "run", side_effect=faux_run):
                    proprietes = gui.FabSuiteBackend._lire_raccourci_windows(
                        Path(f"C:/{dossier}/FabLab Suite.lnk")
                    )

                self.assertIsNotNone(proprietes)
                self.assertEqual(proprietes["WorkingDirectory"], donnees["WorkingDirectory"])


if __name__ == "__main__":
    unittest.main()
