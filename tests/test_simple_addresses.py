"""Adresses des cinq applications et mode local (serveur seulement).

Controles :

- les cinq adresses suivent le mode : local-only (127.0.0.1), reseau (IP du
  serveur), HTTPS local (ports TLS) et domaine (sous-domaines) ;
- le bouton « Ouvrir » passe par le navigateur du poste, jamais par la fenetre
  du centre de controle, et refuse tout ce qui n'est pas http(s) ;
- le mode local-only ecrit `FABSUITE_BIND_IP=127.0.0.1`, et le compose publie
  les cinq ports sur cette adresse. C'est la preuve que les autres postes ne
  joignent plus les applications.

Aucune connexion SSH ni Docker reelle : les lectures distantes sont simulees.
"""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_health  # noqa: E402
import fabsuite_ssh_gui  # noqa: E402

COMPOSE = ROOT / "docker-compose.yml"


class AdressesTest(unittest.TestCase):
    def _backend(self, host="192.168.1.50"):
        backend = object.__new__(fabsuite_ssh_gui.FabSuiteBackend)
        backend.state = {"host": host, "run_mode": "ssh"}
        return backend

    def test_local_seulement_ecoute_sur_la_boucle_locale(self):
        lignes = self._backend().simple_addresses(
            {"FABSUITE_EXPOSITION": "local-only"}
        )
        self.assertEqual(
            [ligne["nom"] for ligne in lignes],
            ["FabHome", "FabTrack", "PretGo", "FabBoard", "FabInventory"],
        )
        self.assertEqual(lignes[0]["url"], "http://127.0.0.1:3001")
        self.assertEqual(lignes[1]["url"], "http://127.0.0.1:5555")
        self.assertEqual(lignes[4]["url"], "http://127.0.0.1:5590")

    def test_reseau_utilise_l_adresse_du_serveur(self):
        lignes = self._backend().simple_addresses({"FABSUITE_EXPOSITION": "local"})
        self.assertEqual(lignes[0]["url"], "http://192.168.1.50:3001")
        self.assertEqual(lignes[3]["url"], "http://192.168.1.50:5580")

    def test_domaine_utilise_les_sous_domaines(self):
        lignes = self._backend().simple_addresses(
            {
                "FABSUITE_EXPOSITION": "domaine",
                "FABSUITE_DOMAINE": "fablab.example",
            }
        )
        self.assertEqual(lignes[0]["url"], "https://fabhome.fablab.example")
        self.assertEqual(lignes[2]["url"], "https://pretgo.fablab.example")
        self.assertEqual(lignes[4]["url"], "https://fabinventory.fablab.example")

    def test_https_local_utilise_les_ports_tls(self):
        lignes = self._backend().simple_addresses(
            {"FABSUITE_EXPOSITION": "https-local"}
        )
        self.assertEqual(lignes[0]["url"], "https://192.168.1.50:3443")
        self.assertEqual(lignes[4]["url"], "https://192.168.1.50:3447")

    def test_les_ports_enregistres_gagnent(self):
        lignes = self._backend().simple_addresses(
            {"FABSUITE_EXPOSITION": "local", "FABHOME_PORT": "8080"}
        )
        self.assertEqual(lignes[0]["url"], "http://192.168.1.50:8080")

    def test_ouvrir_refuse_ce_qui_n_est_pas_http(self):
        for adresse in ("javascript:alert(1)", "file:///etc/passwd", "pas une url"):
            with self.subTest(adresse=adresse):
                resultat = fabsuite_ssh_gui.FabSuiteBackend.simple_open_url(adresse)
                self.assertFalse(resultat["ok"])

    def test_ouvrir_utilise_le_navigateur_du_poste(self):
        with mock.patch.object(
            fabsuite_ssh_gui.webbrowser, "open"
        ) as ouvert:
            resultat = fabsuite_ssh_gui.FabSuiteBackend.simple_open_url(
                "http://192.168.1.50:3001"
            )
        self.assertTrue(resultat["ok"])
        ouvert.assert_called_once_with("http://192.168.1.50:3001")


class ModeLocalTest(unittest.TestCase):
    def test_bind_ip_derive_du_mode(self):
        self.assertEqual(
            fabsuite_health.bind_ip_for_exposition("local-only"), "127.0.0.1"
        )
        for mode in ("local", "https-local", "domaine"):
            with self.subTest(mode=mode):
                self.assertEqual(
                    fabsuite_health.bind_ip_for_exposition(mode), "0.0.0.0"
                )

    def test_le_compose_publie_les_cinq_ports_sur_bind_ip(self):
        texte = COMPOSE.read_text(encoding="utf-8")
        lignes = [
            ligne.strip()
            for ligne in texte.splitlines()
            if "FABSUITE_BIND_IP" in ligne
        ]
        self.assertEqual(len(lignes), 5)
        for ligne in lignes:
            self.assertIn("${FABSUITE_BIND_IP:-0.0.0.0}", ligne)

    def test_l_enregistrement_ecrit_bind_ip(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend.state["remote_dir"] = "/opt/fabsuite"
        backend._require_connection = lambda: None
        backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "fabsuite-ubuntu.env"
            chemin.write_text("FABSUITE_EXPOSITION='local'\n", encoding="utf-8")
            backend._health_env_path = lambda remote_dir: str(chemin)
            backend._read_remote_text = lambda path: Path(path).read_text(
                encoding="utf-8"
            )
            backend._write_remote_env = lambda path, texte: Path(path).write_text(
                texte, encoding="utf-8"
            )
            resultat = backend.health_save_env(
                {"FABSUITE_EXPOSITION": "local-only"}
            )
            self.assertNotIn("error", resultat)
            contenu = chemin.read_text(encoding="utf-8")
        self.assertIn("FABSUITE_EXPOSITION='local-only'", contenu)
        self.assertIn("FABSUITE_BIND_IP='127.0.0.1'", contenu)

    def test_revenir_au_reseau_rouvre_les_ports(self):
        backend = fabsuite_ssh_gui.FabSuiteBackend()
        backend.state["remote_dir"] = "/opt/fabsuite"
        backend._require_connection = lambda: None
        backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "fabsuite-ubuntu.env"
            chemin.write_text(
                "FABSUITE_EXPOSITION='local-only'\nFABSUITE_BIND_IP='127.0.0.1'\n",
                encoding="utf-8",
            )
            backend._health_env_path = lambda remote_dir: str(chemin)
            backend._read_remote_text = lambda path: Path(path).read_text(
                encoding="utf-8"
            )
            backend._write_remote_env = lambda path, texte: Path(path).write_text(
                texte, encoding="utf-8"
            )
            backend.health_save_env({"FABSUITE_EXPOSITION": "local"})
            contenu = chemin.read_text(encoding="utf-8")
        self.assertIn("FABSUITE_BIND_IP='0.0.0.0'", contenu)


if __name__ == "__main__":
    unittest.main()
