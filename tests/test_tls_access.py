"""Tests de l'accès HTTPS optionnel et de la contrainte Docker snap.

Sans Docker dans la CI, ces tests lisent les fichiers qui décrivent le
déploiement (Compose, Caddyfile, Dockerfile, installateur) et exécutent la
détection du snap avec un faux binaire `docker`.
"""

import importlib.util
import io
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILES = (
    ROOT / "docker-compose.yml",
    ROOT / "FabHome/docker-compose.yml",
    ROOT / "Fabtrack/docker-compose.yml",
    ROOT / "PretGo/docker-compose.yml",
    ROOT / "FabBoard/docker-compose.yml",
    ROOT / "FabInventory/docker-compose.yml",
    ROOT / "FabInventory/FabInventory/docker-compose.yml",
)
APP_COMPOSE = COMPOSE_FILES[1:]
DOCKERFILES = (
    ROOT / "FabHome/Dockerfile",
    ROOT / "Fabtrack/Dockerfile",
    ROOT / "PretGo/Dockerfile",
    ROOT / "FabBoard/Dockerfile",
    ROOT / "FabInventory/FabInventory/Dockerfile",
)
ACME_OVERRIDE = ROOT / "docker-compose.tls-acme.yml"
INTERNAL_OVERRIDE = ROOT / "docker-compose.tls-interne.yml"
PORTS_SCRIPT = ROOT / "scripts/tls_ports_check.py"


def _ports_module():
    spec = importlib.util.spec_from_file_location("tls_ports_check", PORTS_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ComposeTlsTests(unittest.TestCase):
    def test_caddy_est_dans_un_profil_optionnel(self):
        text = COMPOSE_FILES[0].read_text(encoding="utf-8")
        self.assertIn("\n  caddy:\n", text)
        section = text.split("\n  caddy:\n", 1)[1]
        self.assertIn('profiles: ["tls"]', section)
        self.assertIn("image: caddy:2.11.9-alpine", section)
        self.assertIn("./deploy/caddy:/etc/caddy:ro", section)
        self.assertIn("Caddyfile.interne", section)
        self.assertIn("caddy_data", text)

    def test_les_ports_du_niveau_2_sont_reglables(self):
        text = INTERNAL_OVERRIDE.read_text(encoding="utf-8")
        for var, port in (("TLS_PORT_FABHOME", 3443), ("TLS_PORT_FABTRACK", 3444),
                          ("TLS_PORT_PRETGO", 3445),
                          ("TLS_PORT_FABBOARD", 3446),
                          ("TLS_PORT_FABINVENTORY", 3447)):
            with self.subTest(variable=var):
                self.assertIn('"${%s:-%d}:%d"' % (var, port, port), text)
        self.assertIn("Caddyfile.interne", text)

    def test_aucun_port_n_est_publie_par_le_fichier_principal(self):
        section = COMPOSE_FILES[0].read_text(encoding="utf-8").split(
            "\n  caddy:\n", 1)[1]
        self.assertNotIn("\n    ports:\n", section)
        self.assertNotIn(":80\"", section)
        self.assertNotIn(":443\"", section)
        self.assertNotIn(":3443\"", section)
        self.assertNotIn("TLS_CADDYFILE", section)

    def test_le_niveau_3_a_son_propre_fichier(self):
        text = ACME_OVERRIDE.read_text(encoding="utf-8")
        self.assertIn('"${TLS_HTTP_PORT:-80}:80"', text)
        self.assertIn('"${TLS_HTTPS_PORT:-443}:443"', text)
        self.assertIn("Caddyfile.acme", text)
        self.assertIn("services:\n  caddy:\n", text)
        self.assertNotIn("3443", text)

    def test_chaque_niveau_publie_seulement_ses_ports(self):
        interne = INTERNAL_OVERRIDE.read_text(encoding="utf-8")
        acme = ACME_OVERRIDE.read_text(encoding="utf-8")
        self.assertNotIn(":80\"", interne)
        self.assertNotIn(":443\"", interne)
        self.assertNotIn("3443", acme)

    def test_securite_du_service_caddy(self):
        text = COMPOSE_FILES[0].read_text(encoding="utf-8")
        section = text.split("\n  caddy:\n", 1)[1]
        self.assertIn("no-new-privileges:${FABSUITE_NO_NEW_PRIVILEGES:-true}",
                      section)
        self.assertIn("cap_drop:\n      - ALL", section)
        self.assertIn("NET_BIND_SERVICE", section)
        self.assertIn("read_only: true", section)

    def test_no_new_privileges_reglable_dans_tous_les_compose(self):
        for path in COMPOSE_FILES:
            with self.subTest(fichier=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn(
                    "no-new-privileges:${FABSUITE_NO_NEW_PRIVILEGES:-true}",
                    text,
                )
                self.assertNotIn("- no-new-privileges:true\n", text)

    def test_trusted_proxies_transmis_aux_cinq_applications(self):
        for path in APP_COMPOSE:
            with self.subTest(fichier=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertIn("TRUSTED_PROXIES", text)
                # Le proxy est cru par défaut : sans cela, le cookie de session
                # ne sort jamais en Secure derrière Caddy.
                self.assertIn("10.83.", text)
        self.assertEqual(
            COMPOSE_FILES[0].read_text(encoding="utf-8").count(
                "${TRUSTED_PROXIES:-10.83.0.0/16}"),
            5,
        )

    def test_le_reseau_est_fixe_et_couvert_par_trusted_proxies(self):
        """La confiance couvre nos sous-réseaux, stable comme bêta."""
        import ipaddress

        confiance = ipaddress.ip_network("10.83.0.0/16")
        for path in COMPOSE_FILES:
            with self.subTest(fichier=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertIn("ipam:", text)
                self.assertIn("subnet:", text)
                self.assertIn("TRUSTED_PROXIES:-10.83.0.0/16", text)
                reglable = re.search(
                    r'subnet: \$\{FABSUITE_SUBNET:-([^}]+)\}', text)
                if reglable:
                    reseau = reglable.group(1)
                else:
                    fixe = re.search(r'subnet: ([0-9.]+/[0-9]+)', text)
                    self.assertIsNotNone(fixe, path)
                    reseau = fixe.group(1)
                sous_reseau = ipaddress.ip_network(reseau)
                self.assertTrue(sous_reseau.subnet_of(confiance), reseau)
                for passerelle in ("10.83.0.1", "10.83.5.1"):
                    self.assertIn(ipaddress.ip_address(passerelle), confiance)

    def test_le_fichier_principal_nomme_le_reseau(self):
        text = COMPOSE_FILES[0].read_text(encoding="utf-8")
        self.assertIn("\n  default:\n    name: fabsuite\n", text)


class WaitressProxyTests(unittest.TestCase):
    """waitress 3 efface les X-Forwarded-* : les images doivent le désactiver."""

    def test_les_cinq_images_conservent_les_en_tetes_du_proxy(self):
        for path in DOCKERFILES:
            with self.subTest(image=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertIn("--no-clear-untrusted-proxy-headers", text)
                self.assertIn("TRUSTED_PROXIES=10.83.0.0/16", text)

    def test_pas_de_confiance_aveugle_dans_les_images(self):
        for path in DOCKERFILES:
            with self.subTest(image=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("--trusted-proxy=*", text)
                self.assertNotIn("--trusted-proxy=172.16.0.0/12", text)


class CaddyFilesTests(unittest.TestCase):
    def test_niveau_interne_utilise_le_certificat_du_serveur(self):
        text = (ROOT / "deploy/caddy/Caddyfile.interne").read_text(encoding="utf-8")
        self.assertNotIn("tls internal", text)
        self.assertIn("tls {$TLS_CERT_FILE:", text)
        self.assertIn("{$TLS_KEY_FILE:", text)
        for port in ("3443", "3444", "3445", "3446", "3447"):
            self.assertIn("https://:%s {" % port, text)
        self.assertEqual(text.count("reverse_proxy {$CADDY_APP_HOST:host.docker.internal}:"), 5)
        self.assertIn("admin localhost:2019", text)

    def test_niveau_interne_presente_un_nom_sans_sni(self):
        text = (ROOT / "deploy/caddy/Caddyfile.interne").read_text(encoding="utf-8")
        self.assertIn("default_sni {$TLS_HOST:localhost}", text)

    def test_http3_est_coupe_pour_eviter_l_avertissement_quic(self):
        for name in ("Caddyfile.interne", "Caddyfile.acme"):
            with self.subTest(fichier=name):
                text = (ROOT / "deploy/caddy" / name).read_text(encoding="utf-8")
                self.assertIn("servers {", text)
                self.assertIn("protocols h1 h2", text)
                self.assertNotIn("protocols h1 h2 h3", text)

    def test_niveau_domaine_utilise_acme(self):
        text = (ROOT / "deploy/caddy/Caddyfile.acme").read_text(encoding="utf-8")
        self.assertIn("email {$TLS_EMAIL}", text)
        for prefix in ("fabhome", "fabtrack", "pretgo", "fabboard",
                       "fabinventory"):
            self.assertIn("%s.{$TLS_DOMAIN}" % prefix, text)
        self.assertEqual(text.count("reverse_proxy {$CADDY_APP_HOST:host.docker.internal}:"), 5)
        self.assertNotIn("tls internal", text)
        self.assertNotIn("default_sni", text)

    def test_documentation_des_trois_niveaux(self):
        text = (ROOT / "docs/ACCES_TLS.md").read_text(encoding="utf-8")
        for titre in ("Niveau 1 — Simple", "Niveau 2 — Chiffré sans domaine",
                      "Niveau 3 — Domaine + certificat public"):
            self.assertIn(titre, text)
        self.assertIn("--profile tls up -d caddy", text)
        self.assertIn("docker-compose.tls-interne.yml", text)
        self.assertIn("docker-compose.tls-acme.yml", text)
        self.assertIn("FABSUITE_NO_NEW_PRIVILEGES=false", text)
        self.assertIn("dépôt apt", text)
        self.assertIn("TRUSTED_PROXIES", text)
        self.assertIn("alert internal error", text)
        self.assertIn("TLS_HTTP_PORT", text)
        self.assertNotIn("TLS_CADDYFILE", text)


class TlsPortsScriptTests(unittest.TestCase):
    def test_un_port_occupe_est_signale(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
            # Port ephemere tenu pour le test, sur le modele de Docker
            # (0.0.0.0). Sonde seule, aucun service ni donnee.
            # codeql[py/bind-socket-all-network-interfaces]
            taken.bind(("", 0))
            taken.listen(1)
            port = taken.getsockname()[1]
            result = subprocess.run(
                [sys.executable, str(PORTS_SCRIPT), str(port)],
                capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("occupé", result.stdout)
        self.assertIn("TLS_HTTP_PORT", result.stdout)

    def test_un_port_libre_passe(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            # Port ephemere libre, sur le modele de Docker (0.0.0.0).
            # codeql[py/bind-socket-all-network-interfaces]
            probe.bind(("", 0))
            port = probe.getsockname()[1]
        result = subprocess.run(
            [sys.executable, str(PORTS_SCRIPT), str(port)],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("libre", result.stdout)

    def test_port_illisible_refuse(self):
        result = subprocess.run(
            [sys.executable, str(PORTS_SCRIPT), "abc"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 2)

    def test_un_port_occupe_hors_droits_n_est_pas_libre(self):
        module = _ports_module()
        with tempfile.TemporaryDirectory() as tmp:
            tcp = Path(tmp) / "tcp"
            tcp.write_text(
                "  sl  local_address rem_address   st\n"
                "   0: 00000000:0050 00000000:0000 0A 00000000:00000000\n",
                encoding="ascii",
            )
            bound = module.bound_ports([str(tcp), str(Path(tmp) / "tcp6")])
        self.assertIn(80, bound)
        module.bind_state = lambda port: "libre"
        self.assertEqual(module.port_state(80, bound), "occupe")

    def test_un_port_non_verifiable_rend_le_controle_incomplet(self):
        module = _ports_module()
        with mock.patch.object(module, "bound_ports", return_value=set()), \
                mock.patch.object(module, "bind_state", return_value="inconnu"), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as sortie:
            code = module.main(["80"])
        text = sortie.getvalue()
        self.assertEqual(code, 3)
        self.assertIn("incomplet", text)
        self.assertIn("sudoers", text)
        self.assertIn("sudo -n ss", text)
        self.assertNotIn("Tous les ports contrôlés sont libres", text)


class DockerSnapDetectionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="snap-detector-")
        self.addCleanup(shutil.rmtree, self._tmp, True)
        self.script = ROOT / "scripts/docker_snap_check.sh"

    def _run_with_docker(self, body):
        fake = Path(self._tmp) / "docker"
        fake.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        env = dict(os.environ)
        env["PATH"] = self._tmp + os.pathsep + env.get("PATH", "")
        return subprocess.run(
            ["sh", str(self.script)], env=env, capture_output=True,
            text=True, timeout=30,
        )

    def test_docker_snap_est_detecte(self):
        result = self._run_with_docker("echo 'Snap Docker version'\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "snap")

    def test_docker_apt_est_reconnu(self):
        result = self._run_with_docker("echo 'Server Version: 27.0.3'\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "apt")

    def test_installateur_appelle_la_detection(self):
        text = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        self.assertIn("ensure_docker_security_profile() {", text)
        self.assertIn("scripts/docker_snap_check.sh", text)
        self.assertIn('set_env_var FABSUITE_NO_NEW_PRIVILEGES "false"', text)
        self.assertIn("ensure_docker_security_profile\n", text)

    def test_l_installateur_migre_l_ancien_trusted_proxies(self):
        text = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        self.assertIn("ensure_trusted_proxies_network() {", text)
        self.assertIn("ensure_trusted_proxies_network || exit 2", text)
        self.assertIn("MIGRATION TRUSTED_PROXIES", text)
        self.assertIn("192.168.0.0/16", text)
        self.assertIn("check_fixed_network() {", text)
        self.assertIn("docker network rm fabsuite", text)

    def test_variable_documentee_dans_les_exemples(self):
        for name in (".env.example", "fabsuite-ubuntu.env.example"):
            with self.subTest(fichier=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("FABSUITE_NO_NEW_PRIVILEGES", text)
                self.assertIn("TRUSTED_PROXIES", text)
                self.assertIn("TLS_PORT_FABHOME", text)
                self.assertIn("TLS_HTTP_PORT", text)
                self.assertNotIn("TLS_CADDYFILE", text)


if __name__ == "__main__":
    unittest.main()
