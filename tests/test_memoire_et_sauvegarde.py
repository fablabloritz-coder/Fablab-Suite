"""Tests des limites memoire par application et du dossier de sauvegarde.

Aucun Docker ici : ces tests lisent les fichiers qui decrivent le
deploiement et executent les petites fonctions shell concernées.
"""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMPOSE_APPS = {
    ROOT / "docker-compose.yml": {
        "fabhome": ("FABHOME_MEM_LIMIT", "640m"),
        "fabtrack": ("FABTRACK_MEM_LIMIT", "768m"),
        "pretgo": ("PRETGO_MEM_LIMIT", "768m"),
        "fabboard": ("FABBOARD_MEM_LIMIT", "768m"),
        "fabinventory": ("FABINVENTORY_MEM_LIMIT", "768m"),
    },
    ROOT / "FabHome/docker-compose.yml": {"fabhome": ("FABHOME_MEM_LIMIT", "640m")},
    ROOT / "Fabtrack/docker-compose.yml": {"fabtrack": ("FABTRACK_MEM_LIMIT", "768m")},
    ROOT / "PretGo/docker-compose.yml": {"pretgo": ("PRETGO_MEM_LIMIT", "768m")},
    ROOT / "FabBoard/docker-compose.yml": {"fabboard": ("FABBOARD_MEM_LIMIT", "768m")},
    ROOT / "FabInventory/docker-compose.yml": {
        "fabinventory": ("FABINVENTORY_MEM_LIMIT", "768m")
    },
    ROOT / "FabInventory/FabInventory/docker-compose.yml": {
        "fabinventory": ("FABINVENTORY_MEM_LIMIT", "768m")
    },
}


def _function(script, nom):
    """Texte d'une fonction shell `nom() { ... }` d'un script."""
    lignes = script.splitlines()
    debut = None
    for index, ligne in enumerate(lignes):
        if ligne.startswith("%s() {" % nom):
            debut = index
            break
    if debut is None:
        return ""
    for fin in range(debut, len(lignes)):
        if lignes[fin] == "}":
            return "\n".join(lignes[debut:fin + 1])
    return ""


class ComposeMemoryTests(unittest.TestCase):
    def test_chaque_application_a_sa_limite_reglable(self):
        for chemin, services in COMPOSE_APPS.items():
            with self.subTest(fichier=str(chemin.relative_to(ROOT))):
                texte = chemin.read_text(encoding="utf-8")
                for _service, (variable, valeur) in services.items():
                    self.assertIn(
                        'mem_limit: "${%s:-%s}"' % (variable, valeur), texte
                    )

    def test_l_ancienne_limite_uniforme_a_disparu(self):
        for chemin in COMPOSE_APPS:
            with self.subTest(fichier=str(chemin.relative_to(ROOT))):
                texte = chemin.read_text(encoding="utf-8")
                # Seul Caddy garde 512 Mo : il ne charge ni base ni modele.
                attendu = 1 if chemin == ROOT / "docker-compose.yml" else 0
                self.assertEqual(texte.count("mem_limit: 512m"), attendu)

    def test_le_calcul_est_dans_le_compose_et_la_doc(self):
        texte = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("497,6 Mo", texte)
        self.assertIn("FABHOME_MEM_LIMIT", texte)
        doc = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("### Mémoire des conteneurs", doc)
        self.assertIn("497,6 Mo", doc)
        self.assertIn("FABHOME_MEM_LIMIT=640m", doc)
        self.assertIn("pids_limit: 256", doc)

    def test_le_tmpfs_est_borne(self):
        for chemin in COMPOSE_APPS:
            with self.subTest(fichier=str(chemin.relative_to(ROOT))):
                texte = chemin.read_text(encoding="utf-8")
                self.assertIn("- /tmp:size=128m", texte)

    def test_les_variables_sont_documentees(self):
        for nom in (".env.example", "fabsuite-ubuntu.env.example"):
            with self.subTest(fichier=nom):
                texte = (ROOT / nom).read_text(encoding="utf-8")
                for variable in ("FABHOME_MEM_LIMIT", "FABTRACK_MEM_LIMIT",
                                 "PRETGO_MEM_LIMIT", "FABBOARD_MEM_LIMIT",
                                 "FABINVENTORY_MEM_LIMIT"):
                    self.assertIn(variable, texte)


class BackupDirTests(unittest.TestCase):
    def test_l_installateur_cree_le_dossier_de_sauvegarde(self):
        texte = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        self.assertIn("ensure_backup_dir() {", texte)
        self.assertIn("dossier pret:", texte)
        self.assertIn("destination non inscriptible", texte)
        self.assertIn("ensure_backup_dir || return 2", texte)
        self.assertIn("ensure_backup_dir || echo", texte)

    def test_le_dossier_est_cree_et_un_echec_est_dit(self):
        script = (ROOT / "fabsuite-ubuntu.sh").read_text(encoding="utf-8")
        fonction = _function(script, "ensure_backup_dir")
        self.assertTrue(fonction)
        with tempfile.TemporaryDirectory() as tmp:
            racine = Path(tmp)
            ok = subprocess.run(
                ["bash", "-c", '%s\nFABSUITE_BACKUP_DIR=%s ensure_backup_dir'
                 % (fonction, str(racine / "a" / "b"))],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertTrue((racine / "a" / "b").is_dir())
            self.assertIn("dossier pret", ok.stdout)

            # Un parent qui est un fichier : mkdir echoue, meme en root.
            (racine / "fichier").write_text("x", encoding="utf-8")
            echec = subprocess.run(
                ["bash", "-c", '%s\nFABSUITE_BACKUP_DIR=%s ensure_backup_dir'
                 % (fonction, str(racine / "fichier" / "sauvegardes"))],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(echec.returncode, 2)
            self.assertIn("destination non inscriptible", echec.stderr)
            self.assertIn("FABSUITE_BACKUP_DIR", echec.stderr)

    def test_la_beta_cree_le_dossier_annonce(self):
        texte = (ROOT / "fabsuite_beta.sh").read_text(encoding="utf-8")
        self.assertIn("dossier_sauvegarde_beta() {", texte)
        self.assertIn('mkdir -p "$sauvegarde"', texte)
        self.assertIn("dossier de sauvegarde beta impossible a creer", texte)
        self.assertIn("sauvegarde: dossier pret", texte)
        self.assertIn('dossier="${dossier//\\$HOME/$HOME}"', texte)

    def test_la_doc_beta_ne_promet_pas_de_timer(self):
        texte = (ROOT / "docs/CANAL_BETA.md").read_text(encoding="utf-8")
        self.assertIn("crée le dossier de sauvegarde", texte)
        self.assertIn("Pas de timer beta", texte)
        self.assertIn("fabsuite-ubuntu.sh backup --env-file", texte)


class ContainerMemoryHealthTests(unittest.TestCase):
    def test_un_conteneur_tue_par_memoire_est_explique(self):
        import fabsuite_health

        checks = fabsuite_health._check_containers([{
            "name": "pretgo",
            "state": "exited",
            "status": "Exited (137) 3 minutes ago",
        }])
        ligne = next(c for c in checks if c["id"] == "container-pretgo")
        self.assertEqual(ligne["state"], "blocked")
        self.assertIn("manque de mémoire", ligne["cause"])
        self.assertIn("PRETGO_MEM_LIMIT", ligne["action"])

    def test_un_conteneur_qui_redemarre_en_boucle_est_explique(self):
        import fabsuite_health

        checks = fabsuite_health._check_containers([{
            "name": "fabtrack",
            "state": "restarting",
            "status": "Restarting (1) 5 seconds ago",
        }])
        ligne = next(c for c in checks if c["id"] == "container-fabtrack")
        self.assertEqual(ligne["state"], "blocked")
        self.assertIn("redémarre en boucle", ligne["cause"])
        self.assertIn("FABTRACK_MEM_LIMIT", ligne["action"])


if __name__ == "__main__":
    unittest.main()
