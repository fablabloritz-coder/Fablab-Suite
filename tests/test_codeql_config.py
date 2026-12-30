"""Garde-fou CodeQL : l'ecoute sur toutes les interfaces reste une sonde.

La regle `py/bind-socket-all-network-interfaces` est exclue de l'analyse
parce que les seules occurrences du depot sont des sondes de port (lier un
socket, constater qu'il est libre, le fermer aussitot). Une exclusion
globale pourrait masquer un vrai service : ces tests la bornent en refusant
tout `bind` hors d'une liste relue.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / ".github" / "codeql" / "codeql-config.yml"

# Fichiers autorises a lier un socket. Les quatre premiers sont des sondes de
# disponibilite ; les deux derniers prennent un port local pour les tests.
SONDES = (
    "FabHome/routes/tls_access.py",
    "scripts/tls_ports_check.py",
    "tests/test_tls_access.py",
    "FabHome/tests/test_tls_access.py",
)
# tests/test_beta_channel.py et tests/test_audit_docker_socket.py lient des
# sockets UNIX temporaires (pas d'ecoute reseau) pour verifier le choix du
# demon Docker et le repli de l'audit.
AUTRES_BINDS = (
    "tests/e2e/support.py",
    "tests/test_beta_channel.py",
    "tests/test_audit_docker_socket.py",
    # fabsuite_admin_agent.py lie une socket UNIX locale (AF_UNIX) :
    # aucune adresse reseau, aucune ecoute sur une interface.
    "fabsuite_admin_agent.py",
    # tools/gui_capture/capture_gui.py prend un port libre sur 127.0.0.1
    # pour servir web/ au navigateur des captures Playwright.
    "tools/gui_capture/capture_gui.py",
    # tests/test_poste_secours.py et la capture Playwright de la page de
    # secours prennent un port libre sur 127.0.0.1 (jamais toutes interfaces)
    # pour le petit serveur local du poste kiosque.
    "tests/test_poste_secours.py",
    "tools/gui_capture/capture_poste_secours.py",
    # tools/gui_capture/capture_rafraichissement_fabhome.py prend un port libre
    # sur 127.0.0.1 pour servir FabHome aux captures Playwright.
    "tools/gui_capture/capture_rafraichissement_fabhome.py",
)

DOSSIERS_IGNORES = {".git", ".venv", "node_modules", "__pycache__",
                    ".mission", "artifacts", "captures"}

# Toute liaison de socket, quelle que soit l'adresse : une adresse variable
# ou IPv6 passerait sous un motif limite aux formes litterales.
LIER = re.compile(r"\.bind\(")
TOUTES_INTERFACES = re.compile(
    r"\.bind\(\s*\(\s*(?:''|\"\"|None|'0\.0\.0\.0'|\"0\.0\.0\.0\"|'::'|\"::\")\s*,"
)
MARQUEUR = "codeql[py/bind-socket-all-network-interfaces]"


def fichiers_python():
    for chemin in ROOT.rglob("*.py"):
        if DOSSIERS_IGNORES.intersection(chemin.parts):
            continue
        yield chemin, chemin.relative_to(ROOT).as_posix()


class CodeqlConfigTest(unittest.TestCase):
    def test_la_regle_de_sonde_est_exclue(self):
        texte = CONFIG.read_text(encoding="utf-8")
        self.assertIn("query-filters:", texte)
        self.assertIn("id: py/bind-socket-all-network-interfaces", texte)
        self.assertIn("tests/test_codeql_config.py", texte)

    def test_aucune_liaison_de_socket_hors_liste(self):
        fautifs = []
        for chemin, relatif in fichiers_python():
            if relatif in SONDES or relatif in AUTRES_BINDS:
                continue
            for numero, ligne in enumerate(
                chemin.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
            ):
                if LIER.search(ligne):
                    fautifs.append(f"{relatif}:{numero}")
        self.assertEqual(
            fautifs,
            [],
            "Liaison de socket hors liste relue : " + ", ".join(fautifs)
            + ". Verifie l'adresse liee, puis ajoute le fichier a SONDES "
            "(sonde) ou AUTRES_BINDS (test local) avec sa justification.",
        )

    def test_chaque_sonde_porte_sa_justification(self):
        for relatif in SONDES:
            texte = (ROOT / relatif).read_text(encoding="utf-8")
            occurrences = len(TOUTES_INTERFACES.findall(texte))
            self.assertGreater(occurrences, 0, f"sonde introuvable : {relatif}")
            self.assertEqual(
                texte.count(MARQUEUR),
                occurrences,
                f"{relatif} : chaque bind sur toutes les interfaces doit "
                f"porter le commentaire `# {MARQUEUR}`.",
            )

    def test_les_fichiers_listes_existent_et_lient_un_socket(self):
        for relatif in SONDES + AUTRES_BINDS:
            texte = (ROOT / relatif).read_text(encoding="utf-8")
            self.assertRegex(texte, LIER, f"{relatif} ne lie plus de socket : "
                                          "mettre la liste a jour")


if __name__ == "__main__":
    unittest.main()
