"""Bascule stable <-> bêta : contrôles de schéma, copie, retour arrière.

Tout se passe dans des dossiers temporaires avec des bases SQLite
synthétiques : aucune connexion SSH, aucun conteneur, aucune donnée réelle.
"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_bascule as bascule  # noqa: E402
import fabsuite_beta  # noqa: E402

SCHEMAS = {
    "fabhome": ("FabHome/models.py", "FABHOME_SCHEMA_VERSION"),
    "fabtrack": ("Fabtrack/models.py", "FABTRACK_SCHEMA_VERSION"),
    "pretgo": ("PretGo/database.py", "PRETGO_SCHEMA_VERSION"),
    "fabboard": ("FabBoard/models.py", "FABBOARD_SCHEMA_VERSION"),
    "fabinventory": ("FabInventory/FabInventory/app.py", "SCHEMA_VERSION"),
}
DATA_DIRS = {
    "fabhome": ("FabHome/data", "fabhome.db"),
    "fabtrack": ("Fabtrack/docker-data/data", "fabtrack.db"),
    "pretgo": ("PretGo/docker-data/data", "gestion_prets.db"),
    "fabboard": ("FabBoard/docker-data/data", "fabboard.db"),
    "fabinventory": ("FabInventory/docker-data/data", "fabinventory.db"),
}


def _ecrire_code(dossier, versions):
    for app, (relatif, constante) in SCHEMAS.items():
        chemin = Path(dossier) / relatif
        chemin.parent.mkdir(parents=True, exist_ok=True)
        if app == "fabinventory":
            chemin.write_text(f"{constante} = {versions[app]}\n", encoding="utf-8")
        else:
            chemin.write_text(f"{constante} = {versions[app]}\n", encoding="utf-8")
    Path(dossier, "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")


def _creer_base(chemin, lignes, schema, app):
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS fiches (id INTEGER PRIMARY KEY, nom TEXT)")
        conn.executemany("INSERT INTO fiches (nom) VALUES (?)", [(nom,) for nom in lignes])
        if app == "fabinventory":
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER)")
            conn.execute("DELETE FROM schema_version")
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (schema,))
        else:
            conn.execute(f"PRAGMA user_version = {int(schema)}")
        conn.commit()
    finally:
        conn.close()


class BasculeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stable = str(self.root / "fablab-suite")
        self.beta = str(self.root / "fablab-suite-beta")
        self.scripts = str(self.root / "fabsuite-installer")
        Path(self.scripts).mkdir(parents=True, exist_ok=True)
        self.env_stable = str(self.root / "stable.env")
        self.env_beta = str(self.root / "beta.env")
        _ecrire_code(self.stable, {app: 5 for app in SCHEMAS})
        _ecrire_code(self.beta, {app: 7 for app in SCHEMAS})
        Path(self.env_stable).write_text("FABSUITE_EXPOSITION='local'\n", encoding="utf-8")
        Path(self.env_beta).write_text("FABSUITE_EXPOSITION='local'\n", encoding="utf-8")
        for app, (rel, nom) in DATA_DIRS.items():
            _creer_base(Path(self.stable, rel, nom), ["a", "b", "c"], 5, app)
            _creer_base(Path(self.beta, rel, nom), ["x"], 7, app)
        self.config = {
            "source": "stable",
            "cible": "beta",
            "dossier_source": self.stable,
            "dossier_cible": self.beta,
            "env_source": {"FABSUITE_EXPOSITION": "local"},
            "env_cible": {"FABSUITE_EXPOSITION": "local"},
            "env_source_path": self.env_stable,
            "env_cible_path": self.env_beta,
            "scripts_dir": self.scripts,
            "marqueur": str(self.root / "fabsuite-active-channel"),
            "racine_etat": str(self.root / ".fabsuite-bascule"),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def _compteurs(self, dossier, app):
        rel, nom = DATA_DIRS[app]
        return bascule.compteurs_tables(os.path.join(dossier, rel, nom))


class PreflightTest(BasculeBase):
    def test_schemas_compatibles_acceptes(self):
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertEqual(etat["apps"]["fabhome"]["schema_source"], 5)
        self.assertEqual(etat["apps"]["fabhome"]["schema_cible"], 7)

    def test_source_plus_recente_acceptee_par_le_preflight(self):
        # La stable passe au schéma 9, la bêta ne comprend que 7 : le numéro
        # seul n'est plus un refus, la compatibilité réelle est vérifiée
        # après la copie et le démarrage.
        _ecrire_code(self.stable, {app: 9 for app in SCHEMAS})
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a"], 9, app)
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertEqual(etat["apps"]["fabhome"]["schema_source"], 9)
        self.assertEqual(etat["apps"]["fabhome"]["schema_cible"], 7)

    def test_dossier_source_absent_refuse(self):
        config = dict(self.config, dossier_source=str(self.root / "absent"))
        etat = bascule.preflight(config)
        self.assertFalse(etat["ok"])
        self.assertTrue(any("introuvable" in e for e in etat["errors"]))

    def test_source_inchangee_par_preflight(self):
        avant = self._compteurs(self.stable, "fabhome")
        bascule.preflight(self.config)
        self.assertEqual(self._compteurs(self.stable, "fabhome"), avant)


class CopieTest(BasculeBase):
    def test_copie_donnees_et_sauvegarde_cible(self):
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        # L'ancienne cible est gardée pour le retour arrière.
        ancienne = os.path.join(rollback, "FABHOME_DATA_PATH", "fabhome.db")
        self.assertEqual(bascule.compteurs_tables(ancienne), {"fiches": 1})

    def test_base_wal_copiee_avec_ses_donnees(self):
        db = Path(self.stable, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
        finally:
            conn.close()
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 4})

    def test_reecriture_des_urls_fabhome(self):
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        db = Path(self.beta, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("CREATE TABLE suite_apps (id INTEGER PRIMARY KEY, url TEXT)")
            conn.execute("INSERT INTO suite_apps (url) VALUES ('http://127.0.0.1:3001')")
            conn.execute("INSERT INTO suite_apps (url) VALUES ('http://127.0.0.1:5590')")
            conn.commit()
        finally:
            conn.close()
        modifies = bascule.reecrire_urls_fabhome(
            db, bascule.ports_de({"FABHOME_PORT": "3001", "FABINVENTORY_PORT": "5590"}),
            bascule.ports_de({"FABHOME_PORT": "3101", "FABINVENTORY_PORT": "5690"}),
        )
        self.assertEqual(modifies, 2)
        conn = sqlite3.connect(db)
        try:
            urls = sorted(r[0] for r in conn.execute("SELECT url FROM suite_apps"))
        finally:
            conn.close()
        self.assertEqual(urls, ["http://127.0.0.1:3101", "http://127.0.0.1:5690"])


class BasculerTest(BasculeBase):
    def _runner(self, journal, code=0):
        def runner(commande):
            journal.append(commande)
            return code, "ok"
        return runner

    def test_bascule_reussie(self):
        journal = []

        def verifieur(_dossier, _env):
            # Le démarrage des applications cibles applique leurs migrations.
            for app, (rel, nom) in DATA_DIRS.items():
                chemin = Path(self.beta, rel, nom)
                conn = sqlite3.connect(chemin)
                try:
                    if app == "fabinventory":
                        conn.execute("UPDATE schema_version SET version = 7")
                    else:
                        conn.execute("PRAGMA user_version = 7")
                    conn.commit()
                finally:
                    conn.close()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        self.assertTrue(Path(self.config["marqueur"]).is_file())
        self.assertEqual(
            Path(self.config["marqueur"]).read_text(encoding="utf-8").strip(), "beta"
        )
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("backup" in t for t in textes))
        self.assertTrue(any("stop" in t for t in textes))
        self.assertTrue(any("start" in t for t in textes))
        # La sauvegarde et l'arrêt de la source passent avant le démarrage cible.
        arret = next(i for i, t in enumerate(textes) if "fabsuite-ubuntu.sh stop" in t)
        demarrage = next(i for i, t in enumerate(textes) if "fabsuite_beta.sh start" in t)
        self.assertLess(arret, demarrage)

    def test_schema_plus_recent_mais_lisible_bascule_reussie(self):
        # La stable est au schéma 9 avec une colonne en plus (facultative) :
        # la bêta au schéma 7 ignore cette colonne et la bascule réussit.
        _ecrire_code(self.stable, {app: 9 for app in SCHEMAS})
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a", "b", "c"], 9, app)
            conn = sqlite3.connect(chemin)
            try:
                conn.execute("ALTER TABLE fiches ADD COLUMN note TEXT")
                conn.execute("CREATE TABLE journal_plus_recent (id INTEGER PRIMARY KEY)")
                conn.commit()
            finally:
                conn.close()
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        compteurs = self._compteurs(self.beta, "fabhome")
        self.assertEqual(compteurs["fiches"], 3)
        self.assertIn("journal_plus_recent", compteurs)
        # Le numéro plus récent est conservé : la cible ne bloque pas dessus.
        conn = sqlite3.connect(Path(self.beta, "FabHome/data/fabhome.db"))
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 9)
            noms = [r[1] for r in conn.execute("PRAGMA table_info(fiches)")]
        finally:
            conn.close()
        self.assertIn("note", noms)
        self.assertTrue(Path(self.config["marqueur"]).is_file())

    def test_structure_incompatible_avec_meme_numero_de_schema_rollback(self):
        # Même numéro de schéma (7 des deux côtés) mais colonne renommée :
        # le contrôle structurel n'est pas conditionné au numéro de schéma.
        _ecrire_code(self.stable, {app: 7 for app in SCHEMAS})
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a", "b", "c"], 7, app)
        db_fabhome = Path(self.stable, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db_fabhome)
        try:
            conn.execute("ALTER TABLE fiches RENAME COLUMN nom TO nom_complet")
            conn.commit()
        finally:
            conn.close()
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("FabHome", resultat["message"])
        self.assertIn("colonne", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertFalse(Path(self.config["marqueur"]).exists())

    def test_structure_incompatible_rollback_et_message_clair(self):
        # La stable (schéma 9) a renommé une colonne connue de la bêta :
        # l'ancienne version ne peut plus lire/écrire la base. La bascule
        # démarre la cible, le contrôle échoue, puis tout revient en arrière.
        _ecrire_code(self.stable, {app: 9 for app in SCHEMAS})
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a", "b", "c"], 9, app)
        db_fabhome = Path(self.stable, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db_fabhome)
        try:
            conn.execute("ALTER TABLE fiches RENAME COLUMN nom TO nom_complet")
            conn.commit()
        finally:
            conn.close()
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertIn("FabHome", resultat["message"])
        self.assertIn("colonne", resultat["message"])
        self.assertIn("nom", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        self.assertFalse(Path(self.config["marqueur"]).exists())
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite_beta.sh stop" in t for t in textes))
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))

    def test_echec_verification_restaure_et_relance_source(self):
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": False, "error": "application injoignable"} for app in bascule.APPS
            },
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        # Les données de la cible reviennent à leur état d'avant (1 fiche).
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        # La source est intacte et redémarrée.
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite_beta.sh stop" in t for t in textes))
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))
        self.assertFalse(Path(self.config["marqueur"]).exists())

    def test_echec_sauvegarde_abandonne_sans_arret(self):
        journal = []

        def runner(commande):
            journal.append(commande)
            return (1, "echec sauvegarde") if "backup" in commande else (0, "ok")

        resultat = bascule.basculer(self.config, runner=runner)
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "sauvegarde")
        self.assertFalse(any("stop" in " ".join(c) for c in journal))


class VerifierAppsTest(unittest.TestCase):
    """La sonde de sante de la bascule ne bloque pas FabInventory (401)."""

    def _verifier(self, reponses_attendues):
        appels = []

        class Reponse:
            def __init__(self, status, corps=b"{}"):
                self.status = status
                self._corps = corps

            def read(self):
                return self._corps

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def faux_urlopen(url, timeout=3):
            appels.append(url)
            for app, (statut, corps) in reponses_attendues.items():
                if f":{bascule.ports_de(env)[app]}" in url:
                    if app == "fabinventory":
                        if url.endswith("/api/fabsuite/manifest"):
                            raise AssertionError("FabInventory ne doit pas sonder le manifeste")
                        if url.endswith("/admin/login"):
                            return Reponse(statut, corps)
                    if url.endswith("/api/fabsuite/manifest"):
                        return Reponse(statut, corps)
            raise OSError("injoignable")

        env = {
            "FABHOME_PORT": "3001",
            "FABTRACK_PORT": "5555",
            "PRETGO_PORT": "5000",
            "FABBOARD_PORT": "5580",
            "FABINVENTORY_PORT": "5590",
        }
        origine = bascule.urllib.request.urlopen
        bascule.urllib.request.urlopen = faux_urlopen
        try:
            return bascule.verifier_apps(str(ROOT), env, attente_sec=1), appels
        finally:
            bascule.urllib.request.urlopen = origine

    def _corps_manifestes(self):
        corps = {}
        for app in bascule.APPS:
            version = bascule._version_apps(str(ROOT), app)
            corps[app] = (
                200,
                json.dumps({"version": version}).encode("utf-8"),
            )
        return corps

    def test_fabinventory_sonde_sur_admin_login(self):
        corps = self._corps_manifestes()
        corps["fabinventory"] = (200, b"<html>connexion</html>")
        reponses, appels = self._verifier(corps)
        self.assertTrue(reponses["fabinventory"]["ok"], reponses)
        self.assertEqual(reponses["fabinventory"]["version"], "")
        self.assertTrue(any(url.endswith(":5590/admin/login") for url in appels))
        self.assertTrue(
            all(
                "/api/fabsuite/manifest" not in url
                for url in appels
                if ":5590" in url
            )
        )
        for app in bascule.APPS:
            if app != "fabinventory":
                self.assertTrue(reponses[app]["ok"], reponses)

    def test_version_servie_differente_refusee(self):
        corps = self._corps_manifestes()
        corps["fabhome"] = (200, json.dumps({"version": "0.0.0"}).encode("utf-8"))
        reponses, _appels = self._verifier(corps)
        self.assertFalse(reponses["fabhome"]["ok"])
        self.assertIn("version", reponses["fabhome"]["error"])


class CompatibiliteStructureTest(unittest.TestCase):
    def _structure(self, table="fiches", colonnes=None):
        return {table: colonnes or {}}

    def test_colonne_et_table_en_plus_acceptees(self):
        cible = {"fiches": {"id": {"type": "INTEGER", "notnull": False, "defaut": None, "pk": True},
                               "nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}}}
        source = {"fiches": dict(cible["fiches"], note={"type": "TEXT", "notnull": False, "defaut": None, "pk": False}),
                  "journal": {"id": {"type": "INTEGER", "notnull": False, "defaut": None, "pk": True}}}
        self.assertEqual(bascule.compatibilite_structure(cible, source), [])

    def test_colonne_renommee_refusee(self):
        cible = {"fiches": {"id": {"type": "INTEGER", "notnull": False, "defaut": None, "pk": True},
                               "nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}}}
        source = {"fiches": {"id": cible["fiches"]["id"],
                               "nom_complet": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}}}
        erreurs = bascule.compatibilite_structure(cible, source)
        self.assertTrue(any("nom" in e and "absente" in e for e in erreurs), erreurs)

    def test_type_change_refuse(self):
        cible = self._structure(colonnes={"nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}})
        source = self._structure(colonnes={"nom": {"type": "INTEGER", "notnull": False, "defaut": None, "pk": False}})
        erreurs = bascule.compatibilite_structure(cible, source)
        self.assertTrue(any("type changé" in e for e in erreurs), erreurs)

    def test_colonne_existante_devenue_obligatoire_refusee(self):
        cible = self._structure(colonnes={"nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}})
        source = self._structure(colonnes={"nom": {"type": "TEXT", "notnull": True, "defaut": None, "pk": False}})
        erreurs = bascule.compatibilite_structure(cible, source)
        self.assertTrue(any("devenue obligatoire" in e for e in erreurs), erreurs)

    def test_champ_obligatoire_ajoute_refuse(self):
        cible = self._structure(colonnes={"nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}})
        source = self._structure(colonnes={
            "nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False},
            "code": {"type": "TEXT", "notnull": True, "defaut": None, "pk": False},
        })
        erreurs = bascule.compatibilite_structure(cible, source)
        self.assertTrue(any("code" in e and "obligatoire" in e for e in erreurs), erreurs)
        # Avec une valeur par défaut, l'ancienne version sait insérer : accepté.
        source["fiches"]["code"]["defaut"] = "''"
        self.assertEqual(bascule.compatibilite_structure(cible, source), [])

    def test_table_decoupee_refusee(self):
        cible = {"fiches": {"nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}}}
        source = {"fiches_v2": {"nom": {"type": "TEXT", "notnull": False, "defaut": None, "pk": False}}}
        erreurs = bascule.compatibilite_structure(cible, source)
        self.assertTrue(any("fiches" in e and "absente" in e for e in erreurs), erreurs)


class FusionEnvBetaTest(unittest.TestCase):
    def test_reglages_beta_conserves_et_ports_regeneres(self):
        genere = (
            "FABSUITE_EXPOSITION='local'\n"
            "FABSUITE_DOMAINE=''\n"
            "FABHOME_PORT=3101\n"
            "FABHOME_SESSION_SECRET='nouveau'\n"
        )
        existant = (
            "FABSUITE_EXPOSITION='domaine'\n"
            "FABSUITE_DOMAINE='beta.mawheart.fr'\n"
            "FABSUITE_LOCAL_IP='192.168.1.65'\n"
            "FABSUITE_OIDC_ENABLED='1'\n"
            "FABHOME_OIDC_CLIENT_SECRET='secret-beta'\n"
            "FABHOME_PORT=9999\n"
            "FABHOME_SESSION_SECRET='ancien'\n"
        )
        fusion = fabsuite_beta.fusionner_env_beta(genere, existant)
        self.assertIn("FABSUITE_DOMAINE=beta.mawheart.fr", fusion)
        self.assertIn("FABSUITE_EXPOSITION=domaine", fusion)
        self.assertIn("FABSUITE_LOCAL_IP=192.168.1.65", fusion)
        self.assertIn("FABSUITE_OIDC_ENABLED=1", fusion)
        self.assertIn("FABHOME_OIDC_CLIENT_SECRET=secret-beta", fusion)
        self.assertIn("FABHOME_PORT=3101", fusion)
        self.assertIn("nouveau", fusion)
        self.assertNotIn("9999", fusion)
        self.assertNotIn("ancien", fusion)


if __name__ == "__main__":
    unittest.main()
