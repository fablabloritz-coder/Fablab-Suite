"""Tests : pages d'administration du catalogue logiciels (suite 10).

`/admin/logiciels` et `/admin/profs` affichent des compteurs (versions,
plugins, demandes). Ces compteurs etaient lus avec une requete par ligne ;
le cout doit rester constant quand le catalogue grossit, et les valeurs
affichees doivent rester justes.

Ce module s'execute dans son propre processus via `tests/run_all.py` : `app.py`
fige son chemin de base a l'import.
"""
import os
import re
import sqlite3
import sys
import tempfile
import unittest

_MODULE_TMP = tempfile.mkdtemp(prefix="fabinventory-admin-catalogue-")
os.environ["DB_PATH"] = os.path.join(_MODULE_TMP, "test.db")
os.environ["UPLOAD_FOLDER"] = os.path.join(_MODULE_TMP, "uploads")
os.environ["SECRET_KEY"] = "admin-catalogue-tests"
os.environ["ADMIN_PASSWORD"] = "admin-catalogue-password"

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tests.support import login_admin, reset_temp_db  # noqa: E402
from app import app, get_db, init_db  # noqa: E402

CARTE_MARQUEUR = 'class="accordion-item border-0 shadow-sm mb-2"'

# Budget absolu : marge large au-dessus de la mesure de reference (9 et 3).
BUDGET_LOGICIELS = 20
BUDGET_PROFS = 10


def _versions(db):
    return [
        row["version"]
        for row in db.execute(
            "SELECT version FROM schema_version ORDER BY version"
        ).fetchall()
    ]


def _index_noms(db, table):
    return {
        row["name"] for row in db.execute(f"PRAGMA index_list({table})").fetchall()
    }


def _bloc(html, marqueur, nom):
    """Portion de page qui contient `nom` (une carte ou une ligne de tableau)."""
    for morceau in html.split(marqueur):
        if nom in morceau:
            return morceau
    raise AssertionError(f"aucun bloc ne contient {nom}")


class AdminCatalogueTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        cls.client = app.test_client()

    def setUp(self):
        with app.app_context():
            reset_temp_db(init_db)
            db = get_db()
            self._seed(db)
            db.commit()
        login_admin(self.client)

    @staticmethod
    def _seed(db):
        """Catalogues volontairement irreguliers.

        Les demandes sont les memes des deux cotes : 5 au total, soit
        3 / 0 / 2 par logiciel et 0 / 1 / 4 par professeur (un total identique
        ne peut pas produire 0 / 1 / 3 et 0 / 1 / 4 a la fois).
        """
        logiciels = {}
        for nom in ("AlphaTest", "BetaTest", "GammaTest"):
            logiciels[nom] = db.execute(
                "INSERT INTO logiciels (nom, categorie) VALUES (?, 'Bureautique')",
                (nom,),
            ).lastrowid

        # Versions inserees de la plus ancienne a la plus recente : la page
        # doit afficher le plus recent en premier (id DESC).
        for numero in ("Alpha-1", "Alpha-2", "Alpha-3"):
            db.execute(
                "INSERT INTO logiciel_versions (logiciel_id, numero_version)"
                " VALUES (?, ?)",
                (logiciels["AlphaTest"], numero),
            )
        db.execute(
            "INSERT INTO logiciel_versions (logiciel_id, numero_version)"
            " VALUES (?, 'Gamma-1')",
            (logiciels["GammaTest"],),
        )

        # Plugins inseres dans le desordre : la page trie par nom.
        for nom_plugin in ("AlphaPlugin-B", "AlphaPlugin-A"):
            db.execute(
                "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, ?)",
                (logiciels["AlphaTest"], nom_plugin),
            )
        db.execute(
            "INSERT INTO logiciel_plugins (logiciel_id, nom) VALUES (?, 'GammaPlugin')",
            (logiciels["GammaTest"],),
        )

        profs = {}
        for nom, email in (
            ("ProfZero", "zero@example.test"),
            ("ProfUn", "un@example.test"),
            ("ProfQuatre", "quatre@example.test"),
        ):
            profs[nom] = db.execute(
                "INSERT INTO prof_tokens (email, nom, token) VALUES (?, ?, ?)",
                (email, nom, f"token-{nom.lower()}"),
            ).lastrowid

        # 5 demandes : AlphaTest 3, BetaTest 0, GammaTest 2
        #               ProfZero 0, ProfUn 1, ProfQuatre 4
        demandes = [
            (profs["ProfQuatre"], logiciels["AlphaTest"]),
            (profs["ProfQuatre"], logiciels["AlphaTest"]),
            (profs["ProfQuatre"], logiciels["AlphaTest"]),
            (profs["ProfQuatre"], logiciels["GammaTest"]),
            (profs["ProfUn"], logiciels["GammaTest"]),
        ]
        for prof_id, logiciel_id in demandes:
            db.execute(
                "INSERT INTO demandes (prof_token_id, logiciel_id, statut)"
                " VALUES (?, ?, 'Demandé')",
                (prof_id, logiciel_id),
            )

    def _page(self, chemin):
        reponse = self.client.get(chemin)
        self.assertEqual(reponse.status_code, 200, chemin)
        return reponse.get_data(as_text=True)

    def _compter_sql(self, chemin):
        """Instructions SQL d'un GET, PRAGMA exclus (connexions comprises)."""
        compteur = {"n": 0}
        vrai_connect = sqlite3.connect

        def connect_compte(*args, **kwargs):
            conn = vrai_connect(*args, **kwargs)

            def trace(sql):
                if sql.lstrip().upper().startswith("PRAGMA"):
                    return
                compteur["n"] += 1

            conn.set_trace_callback(trace)
            return conn

        sqlite3.connect = connect_compte
        try:
            self.client.get(chemin)  # premier appel : caches et schema chauds
            compteur["n"] = 0
            reponse = self.client.get(chemin)
        finally:
            sqlite3.connect = vrai_connect

        self.assertEqual(reponse.status_code, 200, chemin)
        return compteur["n"]

    # ── Contenu affiche ───────────────────────────────────

    def test_catalogue_affiche_les_versions_les_plus_recentes_d_abord(self):
        html = self._page("/admin/logiciels")
        carte = _bloc(html, CARTE_MARQUEUR, "AlphaTest")
        self.assertIn("Alpha-3", carte)
        self.assertLess(carte.index("Alpha-3"), carte.index("Alpha-2"))
        self.assertLess(carte.index("Alpha-2"), carte.index("Alpha-1"))

    def test_catalogue_affiche_les_plugins_tries_par_nom(self):
        html = self._page("/admin/logiciels")
        carte = _bloc(html, CARTE_MARQUEUR, "AlphaTest")
        self.assertIn("AlphaPlugin-A", carte)
        self.assertIn("AlphaPlugin-B", carte)
        self.assertLess(
            carte.index("AlphaPlugin-A"), carte.index("AlphaPlugin-B"),
            "les plugins doivent etre tries par nom, pas par ordre d'insertion",
        )

    def test_catalogue_affiche_le_nombre_de_demandes_par_logiciel(self):
        html = self._page("/admin/logiciels")
        self.assertIn("3 demandes", _bloc(html, CARTE_MARQUEUR, "AlphaTest"))
        self.assertIn("0 demandes", _bloc(html, CARTE_MARQUEUR, "BetaTest"))
        self.assertIn(
            "2 demandes</span>", _bloc(html, CARTE_MARQUEUR, "GammaTest")
        )

    def test_catalogue_signale_un_logiciel_sans_version_ni_plugin(self):
        html = self._page("/admin/logiciels")
        carte = _bloc(html, CARTE_MARQUEUR, "BetaTest")
        self.assertIn("Aucune version.", carte)
        self.assertIn("Aucun plugin.", carte)

    def test_profs_affichent_le_nombre_de_demandes(self):
        html = self._page("/admin/profs")
        attendus = {"ProfZero": "0", "ProfUn": "1", "ProfQuatre": "4"}
        for nom, attendu in attendus.items():
            ligne = _bloc(html, "<tr>", nom)
            compteur = re.search(
                r'badge bg-light text-dark border">(\d+)</span>', ligne
            )
            self.assertIsNotNone(
                compteur, f"compteur de demandes introuvable pour {nom}"
            )
            self.assertEqual(compteur.group(1), attendu, nom)

    # ── Cout constant ─────────────────────────────────────

    def test_cout_sql_du_catalogue_reste_dans_son_budget(self):
        requetes = self._compter_sql("/admin/logiciels")
        self.assertLessEqual(
            requetes, BUDGET_LOGICIELS,
            f"{requetes} requetes SQL pour /admin/logiciels",
        )

    def test_cout_sql_des_profs_reste_dans_son_budget(self):
        requetes = self._compter_sql("/admin/profs")
        self.assertLessEqual(
            requetes, BUDGET_PROFS,
            f"{requetes} requetes SQL pour /admin/profs",
        )

    def test_ajouter_20_logiciels_ne_change_pas_le_nombre_de_requetes(self):
        avant = self._compter_sql("/admin/logiciels")
        with app.app_context():
            db = get_db()
            for index in range(20):
                logiciel_id = db.execute(
                    "INSERT INTO logiciels (nom) VALUES (?)", (f"VolumeL{index}",)
                ).lastrowid
                db.execute(
                    "INSERT INTO logiciel_versions (logiciel_id, numero_version)"
                    " VALUES (?, '1.0')",
                    (logiciel_id,),
                )
                db.execute(
                    "INSERT INTO logiciel_plugins (logiciel_id, nom)"
                    " VALUES (?, 'Plugin')",
                    (logiciel_id,),
                )
            db.commit()
        apres = self._compter_sql("/admin/logiciels")
        self.assertLessEqual(
            apres, avant + 2,
            f"{avant} requetes puis {apres} apres 20 logiciels de plus",
        )

    def test_ajouter_20_professeurs_ne_change_pas_le_nombre_de_requetes(self):
        avant = self._compter_sql("/admin/profs")
        with app.app_context():
            db = get_db()
            for index in range(20):
                db.execute(
                    "INSERT INTO prof_tokens (email, nom, token)"
                    " VALUES (?, ?, ?)",
                    (f"volume{index}@example.test", f"VolumeP{index}",
                     f"token-volume-{index}"),
                )
            db.commit()
        apres = self._compter_sql("/admin/profs")
        self.assertLessEqual(
            apres, avant + 2,
            f"{avant} requetes puis {apres} apres 20 professeurs de plus",
        )

    # ── Index des demandes (migration 16) ─────────────────

    def test_les_index_des_demandes_existent(self):
        with app.app_context():
            db = get_db()
            noms = _index_noms(db, "demandes")
            self.assertLessEqual(
                {"idx_demandes_logiciel", "idx_demandes_prof", "idx_demandes_statut"},
                noms,
                f"index presents : {sorted(noms)}",
            )

    def test_une_base_a_jour_recoit_les_index_au_demarrage(self):
        with app.app_context():
            db = get_db()
            for nom in ("idx_demandes_logiciel", "idx_demandes_prof",
                        "idx_demandes_statut"):
                db.execute(f"DROP INDEX IF EXISTS {nom}")
            db.execute("DELETE FROM schema_version WHERE version = 16")
            db.commit()
            self.assertFalse(
                {"idx_demandes_logiciel", "idx_demandes_prof",
                 "idx_demandes_statut"} & _index_noms(db, "demandes")
            )

            init_db()

            noms = _index_noms(db, "demandes")
            self.assertLessEqual(
                {"idx_demandes_logiciel", "idx_demandes_prof", "idx_demandes_statut"},
                noms,
                f"index presents apres redemarrage : {sorted(noms)}",
            )
            self.assertIn(16, _versions(db))
            self.assertEqual(_versions(db), list(range(1, max(_versions(db)) + 1)))


if __name__ == "__main__":
    unittest.main()
