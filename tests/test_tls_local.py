"""Certificat HTTPS local : noms, renouvellement, import et absence de clé.

Aucun Docker ni SSH réel. Les tests exécutent le vrai module openssl dans un
dossier temporaire, puis lisent les sorties comme le fait le centre de
contrôle. La clé privée ne doit apparaître ni dans une réponse, ni dans le
journal, ni dans une ligne de commande.
"""

import json
import os
import stat
import types
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "eel" not in sys.modules:
    _eel_stub = types.ModuleType("eel")
    _eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = _eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_health  # noqa: E402
import fabsuite_tls  # noqa: E402

CADDY = ROOT / "deploy" / "caddy" / "Caddyfile.interne"
HELPER = ROOT / "fabsuite-ubuntu.sh"


class CertificatLocalTest(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.dir = Path(self.dossier.name)

    def tearDown(self):
        self.dossier.cleanup()

    def _generer(self, **options):
        return fabsuite_tls.assurer(self.dir, **options)

    def test_une_seule_base_couvre_tous_les_noms(self):
        etat = self._generer(
            noms=["serveur-local", "serveur.local"],
            ips=["192.168.1.50"],
        )
        self.assertTrue(etat["configured"])
        noms = set(etat["names"])
        self.assertIn("localhost", noms)
        self.assertIn("127.0.0.1", noms)
        self.assertIn("serveur-local", noms)
        self.assertIn("serveur.local", noms)
        self.assertIn("192.168.1.50", noms)
        self.assertTrue(any(nom in ("::1", "0:0:0:0:0:0:0:1") for nom in noms))
        self.assertEqual(sum(1 for nom in noms if nom in ("::1", "0:0:0:0:0:0:0:1")), 1)
        self.assertGreaterEqual(etat["days_left"], 360)

    def test_permissions_et_fichiers(self):
        self._generer(noms=["serveur-local"])
        self.assertEqual(stat.S_IMODE((self.dir / "key.pem").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((self.dir / "cert.pem").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o700)
        self.assertTrue((self.dir / "names.json").is_file())

    def test_le_second_passage_ne_regenere_pas(self):
        premier = self._generer(noms=["serveur-local"], ips=["192.168.1.50"])
        second = self._generer(noms=["serveur-local"], ips=["192.168.1.50"])
        self.assertTrue(premier["changed"])
        self.assertFalse(second["changed"])
        self.assertEqual(
            premier["fingerprint_sha256"], second["fingerprint_sha256"]
        )

    def test_le_renouvellement_remplace_un_certificat_proche_de_la_fin(self):
        court = self._generer(noms=["serveur-local"], jours=1)
        self.assertTrue(court["renew_now"])
        ancienne = court["fingerprint_sha256"]
        renouvele = self._generer(noms=["serveur-local"], jours=365)
        self.assertTrue(renouvele["changed"])
        self.assertNotEqual(ancienne, renouvele["fingerprint_sha256"])
        self.assertGreater(renouvele["days_left"], 300)

    def test_aucune_cle_dans_le_statut_json(self):
        self._generer(noms=["serveur-local"])
        resultat = subprocess.run(
            [
                sys.executable,
                str(ROOT / "fabsuite_tls.py"),
                "status",
                "--dir",
                str(self.dir),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertNotIn("PRIVATE KEY", resultat.stdout)
        self.assertNotIn("PRIVATE KEY", resultat.stderr)
        donnees = json.loads(resultat.stdout)
        self.assertTrue(donnees["configured"])
        self.assertTrue(donnees["key_present"])
        self.assertTrue(donnees["fingerprint_sha256"])
        self.assertNotIn("private_key", donnees)
        self.assertNotIn("BEGIN", resultat.stdout)

    def test_noms_invalides_refuses(self):
        for nom in ("", "a b", "-serveur", "serveur\nX", "a" * 64 + ".local"):
            with self.subTest(nom=nom):
                with self.assertRaises(fabsuite_tls.TlsError):
                    fabsuite_tls.normaliser_nom(nom)
        with self.assertRaises(fabsuite_tls.TlsError):
            fabsuite_tls.normaliser_ip("300.1.1.1")


class ValidationGuiTest(unittest.TestCase):
    def test_tls_host_accepte_nom_et_ip(self):
        for valeur in ("serveur", "serveur.local", "localhost", "192.168.1.50", "::1"):
            with self.subTest(valeur=valeur):
                self.assertEqual(
                    fabsuite_health.validate_tls_host_setting(valeur), ""
                )

    def test_tls_host_refuse_schema_port_et_chemin(self):
        for valeur in (
            "http://serveur",
            "serveur:3443",
            "serveur.local/x",
            "a b",
            "serveuré.local",
        ):
            with self.subTest(valeur=valeur):
                self.assertTrue(fabsuite_health.validate_tls_host_setting(valeur))

    def test_chemins_certificat_absolus(self):
        self.assertEqual(
            fabsuite_health.validate_tls_path_setting("/etc/caddy/custom/cert.pem"),
            "",
        )
        for valeur in ("cert.pem", "/etc/caddy/../secret.pem", "/etc/caddy/\x00"):
            with self.subTest(valeur=valeur):
                self.assertTrue(fabsuite_health.validate_tls_path_setting(valeur))

    def test_lecture_de_la_sortie_helper(self):
        sortie = "\n".join(
            [
                "[https-local] configured=1",
                "[https-local] error=",
                "[https-local] mode=auto",
                "[https-local] enabled=1",
                "[https-local] timer=1",
                "[https-local] fingerprint=AA:BB",
                "[https-local] names=localhost,serveur.local,192.168.1.50",
                "[https-local] end_date=13/12/2027",
                "[https-local] days_left=365",
                "[https-local] renew_before=30",
                "[https-local] renew_now=0",
                "[https-local] key_present=1",
            ]
        )
        import fabsuite_ssh_gui

        etat = fabsuite_ssh_gui.FabSuiteBackend._parse_https_local_status(sortie)
        self.assertTrue(etat["available"])
        self.assertTrue(etat["configured"])
        self.assertTrue(etat["enabled"])
        self.assertTrue(etat["timer"])
        self.assertEqual(etat["fingerprint"], "AA:BB")
        self.assertEqual(
            etat["names"], ["localhost", "serveur.local", "192.168.1.50"]
        )
        self.assertEqual(etat["days_left"], 365)
        self.assertFalse(etat["renew_now"])


class InterfaceLocaleTest(unittest.TestCase):
    def test_le_mode_simple_explique_et_affiche_l_empreinte(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="simpleHttpsPanel"', html)
        self.assertIn('id="simpleHttpsFingerprint"', html)
        self.assertIn('id="simpleHttpsToHttp"', html)
        self.assertIn("Le navigateur affiche un avertissement", html)
        self.assertIn("Continuer vers l'adresse", html)
        self.assertIn("renderSimpleHttpsLocal", js)
        self.assertIn("revenirHttpLocal", js)
        self.assertNotIn("PRIVATE KEY", html + js)

    def test_le_mode_avance_importe_les_deux_fichiers(self):
        js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("appendCustomTlsField", js)
        self.assertIn("healthConfigTlsCustom", js)
        self.assertIn("import_tls_certificate", js)
        self.assertIn("choose_tls_file", js)


class CaddyLocalTest(unittest.TestCase):
    def test_blocs_catch_all_et_certificat_manuel(self):
        texte = CADDY.read_text(encoding="utf-8")
        self.assertNotIn("tls internal", texte)
        self.assertIn("admin localhost:2019", texte)
        self.assertIn("tls {$TLS_CERT_FILE:", texte)
        self.assertIn("{$TLS_KEY_FILE:", texte)
        self.assertIn("default_sni {$TLS_HOST:localhost}", texte)
        for port in (3443, 3444, 3445, 3446, 3447):
            self.assertIn(f"https://:{port} {{", texte)
        self.assertEqual(
            texte.count(
                "reverse_proxy {$CADDY_APP_HOST:host.docker.internal}:"
            ),
            5,
        )
        self.assertNotIn("https://{$TLS_HOST}", texte)

    def test_le_renouvellement_recharge_sans_redemarrer(self):
        helper = HELPER.read_text(encoding="utf-8")
        self.assertIn("renew-https-local", helper)
        self.assertIn("caddy reload", helper)
        self.assertIn("fabsuite-tls.timer", helper)
        self.assertIn("exec -T caddy caddy reload", helper)


class ImportHelperTest(unittest.TestCase):
    def _env_file(self, dossier, install_dir):
        chemin = dossier / "fabsuite-ubuntu.env"
        chemin.write_text(
            f"INSTALL_DIR='{install_dir}'\n"
            "FABSUITE_EXPOSITION='https-local'\n",
            encoding="utf-8",
        )
        return chemin

    def _install_factice(self, dossier):
        install = dossier / "install"
        (install / "deploy" / "caddy" / "custom").mkdir(parents=True)
        (install / "deploy" / "caddy" / "local").mkdir(parents=True)
        (install / "fabsuite_tls.py").write_text(
            (ROOT / "fabsuite_tls.py").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        return install

    def test_import_installe_sans_afficher_la_cle(self):
        with tempfile.TemporaryDirectory() as brut:
            dossier = Path(brut)
            install = self._install_factice(dossier)
            source = dossier / "source"
            fabsuite_tls.assurer(source, noms=["serveur-local"])
            env = self._env_file(dossier, install)
            resultat = subprocess.run(
                [
                    "bash",
                    str(HELPER),
                    "import-tls-certificate",
                    "--cert-source",
                    str(source / "cert.pem"),
                    "--key-source",
                    str(source / "key.pem"),
                    "--env-file",
                    str(env),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "NON_INTERACTIVE": "1"},
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertNotIn("PRIVATE KEY", resultat.stdout)
            self.assertNotIn("PRIVATE KEY", resultat.stderr)
            self.assertIn("[https-local] imported=1", resultat.stdout)
            self.assertIn("[https-local] fingerprint=", resultat.stdout)
            cert = install / "deploy" / "caddy" / "custom" / "cert.pem"
            key = install / "deploy" / "caddy" / "custom" / "key.pem"
            self.assertTrue(cert.is_file())
            self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(cert.stat().st_mode), 0o600)
            self.assertTrue((source / "cert.pem").is_file())

    def test_statut_du_helper_ne_rend_pas_la_cle(self):
        with tempfile.TemporaryDirectory() as brut:
            dossier = Path(brut)
            install = self._install_factice(dossier)
            fabsuite_tls.assurer(
                install / "deploy" / "caddy" / "local",
                noms=["serveur-local"],
                ips=["192.168.1.50"],
            )
            env = self._env_file(dossier, install)
            resultat = subprocess.run(
                [
                    "bash",
                    str(HELPER),
                    "https-local-status",
                    "--env-file",
                    str(env),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "NON_INTERACTIVE": "1"},
            )
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("[https-local] configured=1", resultat.stdout)
            self.assertIn("[https-local] fingerprint=", resultat.stdout)
            self.assertIn("serveur-local", resultat.stdout)
            self.assertNotIn("PRIVATE KEY", resultat.stdout + resultat.stderr)
            self.assertNotIn("BEGIN", resultat.stdout + resultat.stderr)

    def test_import_refuse_une_cle_qui_ne_correspond_pas(self):
        with tempfile.TemporaryDirectory() as brut:
            dossier = Path(brut)
            install = self._install_factice(dossier)
            source = dossier / "source"
            autre = dossier / "autre"
            fabsuite_tls.assurer(source, noms=["serveur-local"])
            fabsuite_tls.assurer(autre, noms=["autre-serveur"])
            env = self._env_file(dossier, install)
            resultat = subprocess.run(
                [
                    "bash",
                    str(HELPER),
                    "import-tls-certificate",
                    "--cert-source",
                    str(source / "cert.pem"),
                    "--key-source",
                    str(autre / "key.pem"),
                    "--env-file",
                    str(env),
                ],
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "NON_INTERACTIVE": "1"},
            )
            self.assertEqual(resultat.returncode, 1)
            self.assertIn("ne correspond pas", resultat.stdout + resultat.stderr)
            self.assertNotIn("PRIVATE KEY", resultat.stdout + resultat.stderr)
            self.assertFalse(
                (install / "deploy" / "caddy" / "custom" / "cert.pem").exists()
            )


if __name__ == "__main__":
    unittest.main()
