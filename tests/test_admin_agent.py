"""Sante de l'agent des mots de passe et redemarrage sans CAP_FOWNER.

Le conteneur `suite-admin` n'a aucun reseau : le HEALTHCHECK herite de l'image
FabHome (HTTP `localhost:3000`) restait donc en echec permanent. Ces tests
verifient le controle de sante propre a l'agent (`--check`, ping sur la socket
Unix) et le fait qu'un redemarrage ne echoue plus quand le dossier de la socket
et le jeton ont deja les bons droits mais appartiennent a l'utilisateur des
applications (cas ou `chmod` renvoie EPERM sans CAP_FOWNER).
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

import fabsuite_admin_agent as agent_mod  # noqa: E402


class _Serveur:
    """Agent en cours d'ecoute sur une socket temporaire."""

    def __init__(self, racine: Path):
        donnees = racine / "suite-data"
        for app in agent_mod.APP_NAMES:
            (donnees / app).mkdir(parents=True)
        self.socket_path = racine / "run" / "admin.sock"
        self.token_file = racine / "run" / "token"
        args = argparse.Namespace(
            socket=str(self.socket_path),
            token_file=str(self.token_file),
            suite_admin=str(RACINE / "suite_admin.py"),
            data_root=str(donnees),
            app_uid=None,
            app_gid=None,
        )
        self.agent = agent_mod.Agent(args)
        self.thread = threading.Thread(target=self.agent.serve, daemon=True)
        self.thread.start()
        # Le fichier de socket existe des bind() : il faut aussi attendre
        # listen(), sinon _check peut se connecter avant l'ecoute et echouer
        # au hasard selon la charge du runner.
        limite = time.time() + 5
        en_ecoute = False
        while time.time() < limite and not en_ecoute:
            if self.socket_path.exists():
                essai = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                essai.settimeout(0.2)
                try:
                    essai.connect(str(self.socket_path))
                    en_ecoute = True
                except OSError:
                    time.sleep(0.02)
                finally:
                    essai.close()
            else:
                time.sleep(0.02)
        if not en_ecoute:
            raise RuntimeError("la socket de test n'ecoute pas")


@unittest.skipIf(
    not hasattr(socket, "AF_UNIX"),
    "socket AF_UNIX absente de ce Python (Windows) : test joue sous Linux",
)
class ControleDeSante(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="fabsuite-sante-"))
        self.serveur = _Serveur(self.dossier)
        # Windows n'expose pas SO_PEERCRED : on fixe l'uid du pair pour que le
        # test porte sur la sante, pas sur le controle de pair (teste ailleurs).
        self._patch = mock.patch.object(
            agent_mod, "_peer_uid", lambda connection: self.serveur.agent.owner[0]
        )
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        try:
            self.serveur.socket_path.unlink()
        except OSError:
            pass

    def test_check_repond_ok(self):
        code = agent_mod._check(self.serveur.socket_path, self.serveur.token_file)
        self.assertEqual(code, 0)

    def test_check_refuse_un_mauvais_jeton(self):
        faux = self.dossier / "faux-token"
        faux.write_text("jeton-inexistant\n", encoding="utf-8")
        code = agent_mod._check(self.serveur.socket_path, faux)
        self.assertEqual(code, 1)

    def test_check_echoue_sans_socket(self):
        code = agent_mod._check(self.dossier / "absente.sock", self.serveur.token_file)
        self.assertEqual(code, 1)

    def test_check_echoue_sans_jeton(self):
        code = agent_mod._check(self.serveur.socket_path, self.dossier / "sans-jeton")
        self.assertEqual(code, 1)


@unittest.skipIf(os.name == "nt", "droits POSIX : chmod partiel sous Windows")
class RedemarrageSansFowner(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="fabsuite-droits-"))
        self.dossier_run = self.dossier / "run"
        self.dossier_run.mkdir()
        os.chmod(self.dossier_run, 0o700)

    def test_droits_deja_bons_sans_appel_a_chmod(self):
        with mock.patch.object(
            agent_mod.os, "chmod", side_effect=AssertionError("chmod inutile")
        ):
            agent_mod._assurer_droits(self.dossier_run, 0o700, "le dossier")
        self.assertEqual(self.dossier_run.stat().st_mode & 0o777, 0o700)

    def test_refus_de_chmod_explique_le_cap_fowner(self):
        # Droits courants 0755 simules : le disque de test reste en 0700, aucun
        # chmod permissif n'est ecrit par le test lui-meme.
        faux = mock.Mock(st_mode=0o755)
        with mock.patch.object(Path, "stat", return_value=faux), mock.patch.object(
            agent_mod.os, "chmod", side_effect=PermissionError(1, "Operation not permitted")
        ):
            with self.assertRaises(agent_mod.AgentError) as contexte:
                agent_mod._assurer_droits(self.dossier_run, 0o700, "le dossier")
        self.assertIn("CAP_FOWNER", str(contexte.exception))


class ComposeAgent(unittest.TestCase):
    def test_controle_de_sante_sur_la_socket(self):
        compose = (RACINE / "docker-compose.yml").read_text(encoding="utf-8")
        debut = compose.index("  suite-admin:")
        bloc = compose[debut : compose.index("\nnetworks:", debut)]
        self.assertIn("healthcheck:", bloc)
        controle = bloc[bloc.index("healthcheck:") :]
        self.assertIn("/suite/fabsuite_admin_agent.py", controle)
        self.assertIn('"--check"', controle)
        # Le controle herite de l'image FabHome visait un port sans reseau.
        self.assertNotIn("localhost:3000", controle)

    def test_nom_de_conteneur_surchargeable_pour_la_beta(self):
        compose = (RACINE / "docker-compose.yml").read_text(encoding="utf-8")
        debut = compose.index("  suite-admin:")
        bloc = compose[debut : compose.index("\nnetworks:", debut)]
        self.assertIn(
            "container_name: ${FABSUITE_ADMIN_AGENT_CONTAINER_NAME:-fabsuite-admin-agent}",
            bloc,
        )


if __name__ == "__main__":
    unittest.main()
