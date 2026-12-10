"""Migration de TRUSTED_PROXIES sur une installation existante.

Un `.env` déjà écrit garde l'ancienne valeur `/24` : les valeurs par défaut
élargies ne suffisent pas. Ces tests exécutent les migrations des deux scripts
sur de vrais fichiers, y compris les commentaires et les CRLF. Ils couvrent
aussi la clé `FABSUITE_NO_NEW_PRIVILEGES`, que Docker snap oblige à passer à
`false` (profil AppArmor du snap).
"""

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANCIEN = "10.83.0.0/24"
JUSTE = "10.83.0.0/16"
# Chemin absolu : sous Windows, `bash` seul tombe sur le relais WSL de
# System32, qui echoue sans distribution installee.
BASH = shutil.which("bash") or "bash"


def fonction(script, nom):
    debut = script.index("%s() {" % nom)
    fin = script.index("\n}\n", debut) + 2
    return script[debut:fin]


class _Base(unittest.TestCase):
    def _fichier(self, base, contenu):
        chemin = Path(base) / ".env"
        chemin.write_bytes(contenu if isinstance(contenu, bytes)
                           else contenu.encode("utf-8"))
        return chemin


class MigrationStableTest(_Base):
    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")

    def _migrer(self, chemin, valeur):
        corps = "\n".join(
            fonction(self.script, nom)
            for nom in ("valeur_trusted_proxies_fichier",
                        "set_env_var", "ensure_trusted_proxies_network")
        )
        commande = (
            'ENV_FILE=%s\nTRUSTED_PROXIES=%s\n'
            'TRUSTED_PROXIES_DEFAULT="10.83.0.0/16"\n'
            'TRUSTED_PROXIES_ANCIENS="10.83.0.0/24 10.83.1.0/24 10.83.2.0/24 '
            '10.83.3.0/24 10.83.4.0/24 10.83.5.0/24 172.16.0.0/12 192.168.0.0/16"\n'
            "%s\nensure_trusted_proxies_network\n"
            % (chemin, valeur, corps)
        )
        return subprocess.run(
            ["bash", "-c", commande], capture_output=True, text=True, timeout=30
        )

    def test_ancienne_valeur_24_est_migree(self):
        with tempfile.TemporaryDirectory() as base:
            env = self._fichier(base, "TRUSTED_PROXIES=%s\n" % ANCIEN)
            resultat = self._migrer(env, ANCIEN)
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("MIGRATION TRUSTED_PROXIES", resultat.stdout)
            self.assertIn("TRUSTED_PROXIES=%s" % JUSTE, env.read_text())
            self.assertNotIn(ANCIEN, env.read_text())

    def test_valeur_inconnue_est_seulement_signalee(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = "TRUSTED_PROXIES=10.99.0.0/16\n"
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, "10.99.0.0/16")
            self.assertEqual(resultat.returncode, 0)
            self.assertNotIn("MIGRATION", resultat.stdout)
            self.assertIn("ATTENTION", resultat.stdout)
            self.assertEqual(env.read_text(), contenu)

    def test_valeur_absente_ne_cree_rien(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = "INSTALL_DIR=/srv/suite\n"
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, "")
            self.assertEqual(resultat.returncode, 0)
            self.assertEqual(env.read_text(), contenu)

    def test_valeur_deja_juste_ne_change_pas(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = "TRUSTED_PROXIES=%s\n" % JUSTE
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, JUSTE)
            self.assertEqual(resultat.returncode, 0)
            self.assertIn("deja correct", resultat.stdout)
            self.assertEqual(env.read_text(), contenu)

    def test_espaces_et_commentaire_de_fin_de_ligne(self):
        with tempfile.TemporaryDirectory() as base:
            env = self._fichier(
                base, "TRUSTED_PROXIES = %s  # ancienne valeur\n" % ANCIEN
            )
            resultat = self._migrer(env, "")
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("MIGRATION TRUSTED_PROXIES", resultat.stdout)
            self.assertIn("TRUSTED_PROXIES=%s" % JUSTE, env.read_text())

    def test_commentaires_preserves_et_crlf(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = (
                "# TRUSTED_PROXIES=%s (ancien commentaire)\r\n"
                "TRUSTED_PROXIES=%s\r\n"
                "INSTALL_DIR=/srv/suite\r\n" % (ANCIEN, ANCIEN)
            )
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, ANCIEN)
            self.assertEqual(resultat.returncode, 0)
            texte = env.read_text(encoding="utf-8")
            self.assertIn("# TRUSTED_PROXIES=%s (ancien commentaire)" % ANCIEN, texte)
            self.assertIn("TRUSTED_PROXIES=%s\n" % JUSTE, texte)
            self.assertNotIn("%s\r" % JUSTE, texte)
            self.assertIn("INSTALL_DIR=/srv/suite", texte)


class MigrationBetaTest(_Base):
    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")

    def _migrer(self, chemin, valeur):
        corps = "\n".join(
            fonction(self.script, nom)
            for nom in ("env_value", "log", "valeur_trusted_proxies",
                        "migrer_trusted_proxies")
        )
        commande = (
            'TRUSTED_PROXIES_DEFAULT="10.83.0.0/16"\n'
            'TRUSTED_PROXIES_ANCIENS="10.83.0.0/24 10.83.1.0/24 10.83.2.0/24 '
            '10.83.3.0/24 10.83.4.0/24 10.83.5.0/24 172.16.0.0/12 192.168.0.0/16"\n'
            "%s\nmigrer_trusted_proxies %s\n" % (corps, chemin)
        )
        return subprocess.run(
            ["bash", "-c", commande], capture_output=True, text=True, timeout=30
        )

    def test_ancienne_valeur_24_est_migree(self):
        with tempfile.TemporaryDirectory() as base:
            env = self._fichier(base, "TRUSTED_PROXIES=%s\n" % ANCIEN)
            resultat = self._migrer(env, ANCIEN)
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("MIGRATION TRUSTED_PROXIES", resultat.stdout)
            self.assertIn("TRUSTED_PROXIES=%s" % JUSTE, env.read_text())

    def test_valeur_inconnue_est_seulement_signalee(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = "TRUSTED_PROXIES=10.99.0.0/16\n"
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, "10.99.0.0/16")
            self.assertNotIn("MIGRATION", resultat.stdout)
            self.assertIn("non modifiee", resultat.stdout)
            self.assertEqual(env.read_text(), contenu)

    def test_valeur_absente_et_deja_juste(self):
        with tempfile.TemporaryDirectory() as base:
            env = self._fichier(base, "INSTALL_DIR=/srv/beta\n")
            resultat = self._migrer(env, "")
            self.assertIn("absent", resultat.stdout)
            self.assertEqual(env.read_text(), "INSTALL_DIR=/srv/beta\n")
        with tempfile.TemporaryDirectory() as base:
            contenu = "TRUSTED_PROXIES=%s\n" % JUSTE
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, JUSTE)
            self.assertIn("deja correct", resultat.stdout)
            self.assertEqual(env.read_text(), contenu)

    def test_espaces_et_commentaire_de_fin_de_ligne(self):
        with tempfile.TemporaryDirectory() as base:
            env = self._fichier(
                base, "TRUSTED_PROXIES = %s # ancienne\n" % ANCIEN
            )
            resultat = self._migrer(env, "")
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertIn("MIGRATION TRUSTED_PROXIES", resultat.stdout)
            self.assertIn("TRUSTED_PROXIES=%s" % JUSTE, env.read_text())

    def test_commentaires_preserves_et_crlf(self):
        with tempfile.TemporaryDirectory() as base:
            contenu = (
                "# TRUSTED_PROXIES=%s\r\nTRUSTED_PROXIES=%s\r\n" % (ANCIEN, ANCIEN)
            )
            env = self._fichier(base, contenu)
            resultat = self._migrer(env, ANCIEN)
            self.assertEqual(resultat.returncode, 0)
            texte = env.read_text(encoding="utf-8")
            self.assertIn("# TRUSTED_PROXIES=%s" % ANCIEN, texte)
            self.assertIn("TRUSTED_PROXIES=%s\n" % JUSTE, texte)
            self.assertNotIn("%s\r" % JUSTE, texte)

    def test_action_repair_env_sur_une_beta_existante(self):
        """La bêta se corrige sans le helper stable et sans édition manuelle."""
        with tempfile.TemporaryDirectory() as base:
            beta = Path(base) / "fablab-suite-beta"
            beta.mkdir()
            (beta / ".env").write_text(
                "INSTALL_DIR=%s\nFABSUITE_CHANNEL=beta\nTRUSTED_PROXIES=%s\n"
                % (beta, ANCIEN),
                encoding="utf-8",
            )
            env = dict(os.environ)
            env["FABSUITE_BETA_DIR"] = str(beta)
            env["HOME"] = base
            resultat = subprocess.run(
                ["bash", str(ROOT / "fabsuite_beta.sh"), "repair-env"],
                capture_output=True, text=True, env=env, timeout=60,
            )
            self.assertEqual(resultat.returncode, 0,
                             resultat.stdout + resultat.stderr)
            self.assertIn("MIGRATION TRUSTED_PROXIES", resultat.stdout)
            self.assertIn("TRUSTED_PROXIES=%s" % JUSTE,
                          (beta / ".env").read_text(encoding="utf-8"))


    def test_repair_env_redemarre_les_conteneurs_en_marche(self):
        """Le fichier corrigé ne suffit pas : un conteneur lancé redémarre."""
        with tempfile.TemporaryDirectory() as base:
            beta = Path(base) / "fablab-suite-beta"
            (beta / "FabHome").mkdir(parents=True)
            (beta / "FabHome" / "docker-compose.yml").write_text(
                "services: {}\n", encoding="utf-8")
            (beta / ".env").write_text(
                "INSTALL_DIR=%s\nFABSUITE_CHANNEL=beta\nTRUSTED_PROXIES=%s\n"
                % (beta, ANCIEN), encoding="utf-8")
            faux_bin = Path(base) / "bin"
            faux_bin.mkdir()
            journal = Path(base) / "docker.log"
            docker = faux_bin / "docker"
            docker.write_text(
                "#!/bin/sh\necho \"$@\" >> %s\n"
                "if [ \"$1\" = ps ]; then echo fabhome-beta; fi\nexit 0\n"
                % journal, encoding="utf-8")
            docker.chmod(0o755)
            env = dict(os.environ)
            env.update({
                "FABSUITE_BETA_DIR": str(beta), "HOME": base,
                "PATH": "%s:%s" % (faux_bin, env.get("PATH", "")),
            })
            resultat = subprocess.run(
                ["bash", str(ROOT / "fabsuite_beta.sh"), "repair-env"],
                capture_output=True, text=True, env=env, timeout=60,
            )
            self.assertEqual(resultat.returncode, 0,
                             resultat.stdout + resultat.stderr)
            self.assertIn("redemarrage pour appliquer", resultat.stdout)
            self.assertIn("up -d", journal.read_text(encoding="utf-8"))


class ProfilSecuriteDockerTest(unittest.TestCase):
    """Docker snap refuse `no-new-privileges` : les conteneurs bouclent alors
    sur `exec /entrypoint.sh: operation not permitted` (AppArmor du snap).

    Les deux scripts lisent le meme detecteur (`scripts/docker_snap_check.sh`)
    et ecrivent la meme cle. Le detecteur est remplace par un faux dans un
    dossier temporaire : aucun test ne depend de l'hote qui execute la suite.
    """

    ENTETE = (
        'log() { echo "[beta] $*"; }\n'
        'echec() { echo "[beta] ECHEC: $*"; return 1; }\n'
    )

    @classmethod
    def setUpClass(cls):
        cls.script = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        cls.stable = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")

    def _jouer(self, contenu, genre):
        """Rejoue `profil_securite_docker` avec un detecteur qui repond `genre`."""
        corps = "\n".join(
            fonction(self.script, nom) for nom in ("env_value", "profil_securite_docker")
        )
        with tempfile.TemporaryDirectory() as base:
            beta = Path(base) / "fablab-suite-beta"
            (beta / "scripts").mkdir(parents=True)
            env = beta / ".env"
            env.write_text(contenu, encoding="utf-8")
            detecteur = beta / "scripts" / "docker_snap_check.sh"
            detecteur.write_text("#!/bin/sh\necho %s\n" % genre, encoding="utf-8")
            commande = "%sBETA_ENV=%s\nSCRIPT_DIR=%s\n%s\nprofil_securite_docker\n" % (
                self.ENTETE,
                shlex.quote(env.as_posix()),
                shlex.quote(beta.as_posix()),
                corps,
            )
            resultat = subprocess.run(
                [BASH, "-c", commande], capture_output=True, text=True, timeout=30
            )
            return resultat, env.read_text(encoding="utf-8")

    def test_docker_snap_ajoute_la_cle_absente(self):
        resultat, texte = self._jouer("INSTALL_DIR=/srv/beta\n", "snap")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("Docker snap detecte", resultat.stdout)
        self.assertIn("FABSUITE_NO_NEW_PRIVILEGES=false", texte)
        self.assertIn("INSTALL_DIR=/srv/beta", texte)

    def test_docker_snap_remplace_true_sans_dupliquer(self):
        resultat, texte = self._jouer("FABSUITE_NO_NEW_PRIVILEGES=true\n", "snap")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertEqual(texte.count("FABSUITE_NO_NEW_PRIVILEGES="), 1)
        self.assertIn("FABSUITE_NO_NEW_PRIVILEGES=false", texte)

    def test_docker_snap_deja_false_ne_reecrit_pas(self):
        resultat, texte = self._jouer("FABSUITE_NO_NEW_PRIVILEGES=false\n", "snap")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("deja false", resultat.stdout)
        self.assertEqual(texte, "FABSUITE_NO_NEW_PRIVILEGES=false\n")

    def test_docker_apt_laisse_la_cle_tranquille(self):
        for contenu in ("INSTALL_DIR=/srv/beta\n",
                        "FABSUITE_NO_NEW_PRIVILEGES=true\n"):
            resultat, texte = self._jouer(contenu, "apt")
            self.assertEqual(resultat.returncode, 0, resultat.stderr)
            self.assertEqual(texte, contenu)
            self.assertNotIn("Docker snap", resultat.stdout)

    def test_espaces_autour_du_egal(self):
        resultat, texte = self._jouer("  FABSUITE_NO_NEW_PRIVILEGES = true\n", "snap")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        self.assertIn("  FABSUITE_NO_NEW_PRIVILEGES=false", texte)

    def test_les_deux_scripts_partagent_detecteur_et_cle(self):
        for texte in (self.script, self.stable):
            self.assertIn("scripts/docker_snap_check.sh", texte)
            self.assertIn("FABSUITE_NO_NEW_PRIVILEGES", texte)
        self.assertIn("profil_securite_docker", fonction(self.script, "cmd_repair_env"))
        self.assertIn("profil_securite_docker", fonction(self.script, "cmd_install"))
        self.assertIn("ensure_docker_security_profile", self.stable)


class CentreControleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fabsuite_health

        cls.health = fabsuite_health

    def _check(self, env_text):
        rapport = self.health.build_health_report(env_text=env_text)
        return next(
            (c for c in rapport["checks"] if c["id"] == "trusted-proxies"), None
        )

    def test_valeur_etroite_est_bloquante_avec_action(self):
        check = self._check("TRUSTED_PROXIES=%s\r\n" % ANCIEN)
        self.assertIsNotNone(check)
        self.assertEqual(check["state"], "blocked")
        self.assertIn("trop étroite", check["cause"])
        self.assertIn("10.83.1.1", check["cause"])
        self.assertEqual(check["buttons"][0]["id"], "repair-env")

    def test_valeur_inconnue_seulement_signalee(self):
        check = self._check("TRUSTED_PROXIES=10.99.0.0/16\n")
        self.assertEqual(check["state"], "attention")
        self.assertIn("ne l'écrase pas", check["cause"])
        self.assertNotIn("repair-env", [b["id"] for b in check["buttons"]])

    def test_valeur_juste_et_absente(self):
        check = self._check("TRUSTED_PROXIES=%s\n" % JUSTE)
        self.assertEqual(check["state"], "ok")
        self.assertIsNone(self._check("INSTALL_DIR=/srv/suite\n"))


class ModeExecutableTest(unittest.TestCase):
    def test_le_depot_porte_le_bit_executable(self):
        resultat = subprocess.run(
            ["git", "ls-files", "-s", "fabsuite-ubuntu.sh", "fabsuite_beta.sh"],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        for ligne in resultat.stdout.splitlines():
            self.assertTrue(ligne.startswith("100755 "), ligne)
        for nom in ("fabsuite-ubuntu.sh", "fabsuite_beta.sh"):
            self.assertTrue(os.access(ROOT / nom, os.X_OK), nom)

    def test_repair_env_redemarre_apres_migration(self):
        stable = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        corps = fonction(stable, "run_repair_env")
        self.assertIn("redemarrer_apres_migration_proxies", corps)
        redemarrage = fonction(stable, "redemarrer_apres_migration_proxies")
        self.assertIn("docker ps", redemarrage)
        self.assertIn("up -d", redemarrage)
        beta = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        correction = fonction(beta, "cmd_repair_env")
        self.assertIn("beta_tourne_app", correction)
        self.assertIn("compose_app", correction)
        self.assertIn("MIGRATION_BETA", correction)

    def test_rattrapage_apres_merge_et_clone(self):
        texte = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        bootstrap = fonction(texte, "bootstrap_repo")
        self.assertIn("chmod +x \"$target/fabsuite-ubuntu.sh\"", bootstrap)
        self.assertIn("chmod +x \"$target/fabsuite_beta.sh\"", bootstrap)
        beta = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        self.assertIn("chmod +x \"$BETA_DIR/fabsuite_beta.sh\"", beta)


if __name__ == "__main__":
    unittest.main()
