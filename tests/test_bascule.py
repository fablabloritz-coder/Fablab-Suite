"""Bascule stable <-> bêta : contrôles de schéma, copie, retour arrière.

Tout se passe dans des dossiers temporaires avec des bases SQLite
synthétiques : aucune connexion SSH, aucun conteneur, aucune donnée réelle.
"""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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


def _executeur_conteneur_local(plan):
    """Execute le script de copie du conteneur sur les chemins du test.

    Traduit chaque chemin monte (/bascule/src/..., /bascule/dst/..., /bascule/rb)
    vers son dossier hote, puis lance le vrai script `_SCRIPT_COPIE_CONTENEUR`.
    """
    montages = sorted(
        ((m["conteneur"], m["hote"]) for m in plan["montages"]),
        key=lambda paire: len(paire[0]),
        reverse=True,
    )

    def traduire(chemin):
        for conteneur, hote in montages:
            if chemin == conteneur:
                return hote
            if chemin.startswith(conteneur.rstrip("/") + "/"):
                relatif = chemin[len(conteneur.rstrip("/")) + 1 :]
                return os.path.join(hote, relatif)
        raise AssertionError(f"chemin non monte : {chemin}")

    actions = []
    for action in plan["actions"]:
        copie = dict(action)
        for cle in ("src", "dst", "path", "db", "dossier"):
            if cle in copie:
                copie[cle] = traduire(copie[cle])
        actions.append(copie)
    resultat = subprocess.run(
        [
            sys.executable,
            "-c",
            bascule._SCRIPT_COPIE_CONTENEUR,
            json.dumps({"actions": actions}),
        ],
        capture_output=True,
        text=True,
    )
    if resultat.returncode != 0:
        raise RuntimeError(resultat.stderr.strip() or resultat.stdout.strip())


class ChoixDemonBasculeTest(unittest.TestCase):
    """La bascule vise d'abord le demon qui heberge Keycloak."""

    def _choisir(self, sorties, env=None, config=None):
        config = config or {"env_source": {}, "env_cible": {}}
        with mock.patch.object(
            bascule.modes, "SOCKETS_DOCKER", ("unix:///snap.sock", "unix:///apt.sock")
        ), mock.patch.object(
            bascule.os.path, "exists", return_value=True
        ), mock.patch.object(
            bascule,
            "_executer_docker",
            side_effect=lambda _args, hote, timeout=20: sorties.get(hote),
        ), mock.patch.dict(os.environ, env or {}, clear=True):
            return bascule._hote_docker(config)

    def test_demon_de_keycloak_prefere_a_un_demon_qui_montre_la_suite(self):
        suite = "\n".join(bascule.APPS) + "\n"
        hote = self._choisir(
            {
                "unix:///snap.sock": "fabsuite-keycloak\n",
                "unix:///apt.sock": suite,
            }
        )
        self.assertEqual(hote, "unix:///snap.sock")

    def test_sans_keycloak_le_demon_de_la_suite_est_retenu(self):
        suite = "\n".join(bascule.APPS) + "\n"
        hote = self._choisir(
            {"unix:///snap.sock": "", "unix:///apt.sock": suite}
        )
        self.assertEqual(hote, "unix:///apt.sock")

    def test_aucun_conteneur_visible_utilise_le_docker_host_du_fichier_env(self):
        config = {
            "env_source": {"DOCKER_HOST": "unix:///fichier.sock"},
            "env_cible": {},
        }
        hote = self._choisir(
            {"unix:///snap.sock": "", "unix:///apt.sock": ""}, config=config
        )
        self.assertEqual(hote, "unix:///fichier.sock")

    def test_fabsuite_docker_host_de_l_operateur_est_prioritaire(self):
        hote = self._choisir(
            {
                "unix:///snap.sock": "fabsuite-keycloak\n",
                "unix:///apt.sock": "",
            },
            env={"FABSUITE_DOCKER_HOST": "unix:///force.sock"},
        )
        self.assertEqual(hote, "unix:///force.sock")


class BasculeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.stable = str(self.root / "fablab-suite")
        self.beta = str(self.root / "fablab-suite-beta")
        self.scripts = str(self.root / "fabsuite-installer")
        Path(self.scripts).mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            ROOT / "scripts" / "empreintes_bases.py",
            Path(self.scripts) / "empreintes_bases.py",
        )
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
            # Les tests unitaires n'ont pas de Docker : les deux versions sont
            # considerees en marche, et la copie hote sans metadonnees sert de
            # repli. Les tests dedies remplacent ces deux fonctions.
            "etat_conteneurs": lambda _config, _canal: True,
            "executeur_copie": None,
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

    def test_dossier_donnees_illisible_erreur_claire(self):
        # Dossier de donnees en 0700 uid 100 : l'operateur ne peut pas le
        # lister. Le preflight doit le dire clairement, sans trace Python.
        dossier = os.path.abspath(str(Path(self.stable, "FabHome/data")))
        reel = bascule.os.listdir

        def listdir(chemin):
            if os.path.abspath(os.fspath(chemin)) == dossier:
                raise PermissionError(13, "Permission denied", str(chemin))
            return reel(chemin)

        with mock.patch.object(bascule.os, "listdir", side_effect=listdir):
            etat = bascule.preflight(self.config)
        self.assertFalse(etat["ok"])
        self.assertTrue(
            any(
                "FabHome" in e and "illisible" in e
                for e in etat["errors"]
            ),
            etat["errors"],
        )


class PreflightChangementsTest(BasculeBase):
    """Avant la bascule : versions, structure des bases, droits d'écriture."""

    def _ecrire_versions(self, dossier, version):
        for app, (sous_dossier, relatif) in bascule.VERSION_FICHIER.items():
            chemin = Path(dossier, relatif)
            chemin.parent.mkdir(parents=True, exist_ok=True)
            contenu = chemin.read_text(encoding="utf-8") if chemin.exists() else ""
            chemin.write_text(
                contenu + f'APP_VERSION = "{version}"\n', encoding="utf-8"
            )

    def test_versions_structure_et_sauvegarde_annoncees(self):
        self._ecrire_versions(self.stable, "1.2.0")
        self._ecrire_versions(self.beta, "1.3.0")
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        changements = etat["changements"]
        self.assertEqual(
            changements["versions"]["fabhome"]["source"], "1.2.0"
        )
        self.assertEqual(
            changements["versions"]["fabhome"]["cible"], "1.3.0"
        )
        self.assertEqual(changements["versions"]["fabinventory"]["cible"], "1.3.0")
        self.assertEqual(changements["bases"]["fabhome"]["etat"], "mise_a_jour")
        self.assertTrue(changements["bases"]["fabhome"]["compatible"])
        self.assertIn(
            "mise à jour",
            " ".join(changements["bases"]["fabhome"]["changements"]).lower(),
        )
        self.assertTrue(changements["sauvegarde"]["prevue"])
        self.assertIn("sauvegard", changements["sauvegarde"]["message"].lower())
        self.assertEqual(changements["bases"]["fabhome"]["ecriture"], "hote")
        self.assertEqual(etat["apps"]["fabhome"]["version_source"], "1.2.0")

    def test_structure_incompatible_detectee_avant_toute_action(self):
        _ecrire_code(self.stable, {app: 7 for app in SCHEMAS})
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a", "b", "c"], 7, app)
        rel, nom = DATA_DIRS["fabhome"]
        conn = sqlite3.connect(Path(self.beta, rel, nom))
        try:
            conn.execute(
                "CREATE TABLE widgets_disponibles (id INTEGER PRIMARY KEY, code TEXT)"
            )
            conn.commit()
        finally:
            conn.close()
        etat = bascule.preflight(self.config)
        self.assertFalse(etat["ok"], etat)
        self.assertTrue(
            any(
                "FabHome" in e
                and "widgets_disponibles" in e
                and "pas compatible" in e
                for e in etat["errors"]
            ),
            etat["errors"],
        )
        self.assertFalse(etat["changements"]["compatible"])
        self.assertEqual(
            etat["changements"]["bases"]["fabhome"]["etat"], "incompatible"
        )
        journal = []

        def runner(commande):
            journal.append(commande)
            return 0, "ok"

        resultat = bascule.basculer(self.config, runner=runner)
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "preflight")
        self.assertEqual(journal, [])
        self.assertEqual(
            self._compteurs(self.beta, "fabhome"),
            {"fiches": 1, "widgets_disponibles": 0},
        )

    def test_base_cible_non_inscriptible_detectee(self):
        cible_base = os.path.abspath(
            str(Path(self.beta, "FabHome/data/fabhome.db"))
        )
        reel = bascule._acces_ecriture

        def acces(chemin):
            if os.path.abspath(os.fspath(chemin)) == cible_base:
                return False
            return reel(chemin)

        with mock.patch.object(bascule, "_acces_ecriture", side_effect=acces):
            etat = bascule.preflight(self.config)
        self.assertFalse(etat["ok"], etat)
        self.assertTrue(
            any(
                "FabHome" in e
                and "fabhome.db" in e
                and "lecture seule" in e
                for e in etat["errors"]
            ),
            etat["errors"],
        )
        self.assertEqual(
            etat["changements"]["bases"]["fabhome"]["ecriture"], "bloquee"
        )
        # Le préflight de lecture n'a rien modifié.
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})

    def test_base_non_inscriptible_par_hote_acceptee_si_conteneur_disponible(self):
        self.config["executeur_copie"] = lambda plan: None
        reel = bascule._acces_ecriture

        def acces(chemin):
            if os.path.abspath(os.fspath(chemin)).startswith(
                os.path.abspath(self.beta) + os.sep
            ):
                return False
            return reel(chemin)

        with mock.patch.object(bascule, "_acces_ecriture", side_effect=acces):
            etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertEqual(
            etat["changements"]["bases"]["fabhome"]["ecriture"], "conteneur"
        )


class PreflightDonneesTest(BasculeBase):
    """Les écarts de données décrivent la fusion proposée, sans refus."""

    def _remplir(self, dossier, app, noms):
        rel, nom = DATA_DIRS[app]
        schema = 5 if dossier == self.stable else 7
        chemin = Path(dossier, rel, nom)
        if chemin.exists():
            chemin.unlink()
        _creer_base(chemin, noms, schema, app)

    def _ajouter_table(self, dossier, app, table, nombre):
        rel, nom = DATA_DIRS[app]
        conn = sqlite3.connect(Path(dossier, rel, nom))
        try:
            conn.execute(
                f'CREATE TABLE IF NOT EXISTS "{table}" (id INTEGER PRIMARY KEY)'
            )
            conn.executemany(
                f'INSERT INTO "{table}" (id) VALUES (?)',
                [(i,) for i in range(1, nombre + 1)],
            )
            conn.commit()
        finally:
            conn.close()

    def test_cible_plus_fournie_propose_fusion_sans_refus(self):
        # Cas réel : la bêta (cible) a 1 humain et 6 paramètres FabBoard de
        # plus que la stable (source). Le préflight le décrit et propose la
        # fusion au lieu de refuser.
        self._remplir(self.stable, "fabhome", ["a"])
        self._remplir(self.beta, "fabhome", ["x"])
        self._ajouter_table(self.stable, "fabhome", "annuaire_humains", 3029)
        self._ajouter_table(self.beta, "fabhome", "annuaire_humains", 3030)
        self._remplir(self.stable, "fabboard", ["a"])
        self._remplir(self.beta, "fabboard", ["x"])
        self._ajouter_table(self.stable, "fabboard", "parametres", 24)
        self._ajouter_table(self.beta, "fabboard", "parametres", 30)
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertEqual(etat["errors"], [])
        donnees = etat["changements"]["donnees"]
        self.assertFalse(donnees["bascule_refusee"])
        self.assertTrue(donnees["fusion_proposee"])
        self.assertTrue(etat["changements"]["compatible"])
        messages = " ".join(donnees["messages"])
        self.assertIn("1 humain de plus dans la bêta (annuaire, Annuaire).", messages)
        self.assertIn(
            "6 paramètres de plus dans la bêta (tableau de bord, FabBoard).",
            messages,
        )
        self.assertNotIn("annuaire_humains", messages)
        self.assertNotIn("parametres", messages)
        self.assertEqual(donnees["apps"]["fabhome"]["etat"], "fusion_proposee")
        self.assertEqual(donnees["apps"]["fabboard"]["etat"], "fusion_proposee")
        ecart = donnees["apps"]["fabboard"]["ecarts"][0]
        self.assertEqual(ecart["table"], "parametres")
        self.assertEqual(ecart["source"], 24)
        self.assertEqual(ecart["cible"], 30)
        self.assertEqual(ecart["cible_seul"], 6)
        self.assertEqual(ecart["endroit"], "tableau de bord")
        self.assertEqual(ecart["application"], "FabBoard")

    def test_libelles_et_phrases_exactes_des_exemples(self):
        cas = (
            (
                "fabhome",
                "annuaire_humains",
                1,
                "1 humain de plus dans la stable (annuaire, Annuaire)",
            ),
            (
                "fabboard",
                "parametres",
                6,
                "6 paramètres de plus dans la stable (tableau de bord, FabBoard)",
            ),
            (
                "fabinventory",
                "logiciels",
                425,
                "425 fiches de logiciels de plus dans la stable "
                "(inventaire, FabInventory)",
            ),
        )
        for app, table, nombre, attendu in cas:
            ecart = {
                "table": table,
                "source": nombre + 1,
                "cible": 1,
                "source_seul": nombre,
                "cible_seul": 0,
            }
            phrases = bascule.phrases_ecart_donnees(
                app, ecart, "la stable", "la bêta"
            )
            self.assertEqual(phrases, [attendu], (app, table))
        self.assertEqual(
            bascule.libelle_table("fabinventory", "logiciels")["application"],
            "FabInventory",
        )

    def test_source_plus_fournie_propose_aussi_fusion(self):
        # Fixture par défaut : la stable a 3 fiches, la bêta 1.
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        donnees = etat["changements"]["donnees"]
        self.assertFalse(donnees["bascule_refusee"])
        self.assertTrue(donnees["fusion_proposee"])
        self.assertEqual(donnees["apps"]["fabhome"]["etat"], "fusion_proposee")
        self.assertIn(
            "2 fiches de plus dans la stable (fiches, FabHome).",
            " ".join(donnees["messages"]),
        )

    def test_donnees_egales_autorisees(self):
        for app, (rel, nom) in DATA_DIRS.items():
            self._remplir(self.beta, app, ["x", "y", "z"])
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        donnees = etat["changements"]["donnees"]
        self.assertFalse(donnees["bascule_refusee"])
        self.assertEqual(donnees["apps"]["fabhome"]["etat"], "egales")
        self.assertEqual(donnees["messages"], [])


class FusionDonneesTest(BasculeBase):
    """Fusion réelle de deux bases SQLite : union, protection, rollback."""

    def _hash(self, chemin):
        return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()

    def _base(self, chemin, sql, lignes):
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(chemin)
        try:
            conn.executescript(sql)
            for table, valeurs in lignes.items():
                if not valeurs:
                    continue
                marqueurs = ",".join("?" for _ in valeurs[0])
                conn.executemany(
                    f'INSERT INTO {table} VALUES ({marqueurs})', valeurs
                )
            conn.commit()
        finally:
            conn.close()

    def _lignes(self, chemin, table, colonnes="*"):
        conn = sqlite3.connect(chemin)
        try:
            return conn.execute(
                f"SELECT {colonnes} FROM {table} ORDER BY 1"
            ).fetchall()
        finally:
            conn.close()

    def _bases_fusion(self):
        dossier = self.root / "fusion-test"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        sql = """
            CREATE TABLE fiches (
                id INTEGER PRIMARY KEY,
                nom TEXT NOT NULL,
                code TEXT UNIQUE
            );
            CREATE TABLE logiciels (
                id INTEGER PRIMARY KEY,
                nom TEXT UNIQUE
            );
            CREATE TABLE app_meta (cle TEXT PRIMARY KEY, valeur TEXT);
            CREATE TABLE schema_version (version INTEGER);
        """
        self._base(
            source,
            sql,
            {
                "fiches": [
                    (1, "commune", "C1"),
                    (2, "source-seule", "S2"),
                    (3, "source-conflit", "C3"),
                ],
                "logiciels": [(1, "A"), (2, "B")],
                "app_meta": [("source", "oui")],
                "schema_version": [(5,)],
            },
        )
        self._base(
            ancienne,
            sql,
            {
                "fiches": [
                    (1, "commune", "C1"),
                    (3, "cible-conflit", "C3"),
                    (4, "cible-seule", "X4"),
                    (5, "cible-extra", "X5"),
                ],
                "logiciels": [(1, "A"), (3, "C")],
                "app_meta": [("cible", "oui")],
                "schema_version": [(7,)],
            },
        )
        shutil.copyfile(source, cible)
        return source, ancienne, cible

    def test_fusion_donnees_reelles_union_exacte_et_source_intacte(self):
        source, ancienne, cible = self._bases_fusion()
        hash_source = self._hash(source)
        hash_ancienne = self._hash(ancienne)
        journal = []
        texte_journal = []
        resultat = bascule.fusionner_base(
            str(cible),
            str(source),
            str(ancienne),
            config=self.config,
            app="fabhome",
            journal=journal,
            log=texte_journal.append,
        )
        # La cible d'avant (3 fiches, dont un conflit de clé) est la plus fournie.
        self.assertEqual(resultat["base_choisie"], "ancienne_cible")
        self.assertGreaterEqual(resultat["ajoutees"], 2)
        self.assertGreaterEqual(resultat["ignorees"], 2)
        self.assertEqual(resultat["conflits"], 1)
        self.assertIn("conflit", resultat["message"])
        self.assertIn("fiches", resultat["message"])
        self.assertTrue(
            any(
                "fiches" in ligne and "1 conflit(s)" in ligne
                for ligne in resultat["journal"]
            ),
            resultat["journal"],
        )
        fiches = self._lignes(cible, "fiches")
        self.assertEqual(
            fiches,
            [
                (1, "commune", "C1"),
                (2, "source-seule", "S2"),
                (3, "cible-conflit", "C3"),
                (4, "cible-seule", "X4"),
                (5, "cible-extra", "X5"),
            ],
        )
        # Rien n'est supprimé ni modifié : la ligne cible en conflit reste.
        self.assertNotIn((3, "source-conflit", "C3"), fiches)
        logiciels = self._lignes(cible, "logiciels")
        self.assertEqual(logiciels, [(1, "A"), (2, "B"), (3, "C")])
        # Tables techniques : pas de doublon, celles de la base gardée restent.
        self.assertEqual(
            self._lignes(cible, "app_meta"), [("cible", "oui")]
        )
        self.assertEqual(
            self._lignes(cible, "schema_version"), [(7,)]
        )
        # La source et la sauvegarde d'avant bascule sont intactes.
        self.assertEqual(self._hash(source), hash_source)
        self.assertEqual(self._hash(ancienne), hash_ancienne)
        self.assertEqual(
            self._lignes(source, "fiches"),
            [
                (1, "commune", "C1"),
                (2, "source-seule", "S2"),
                (3, "source-conflit", "C3"),
            ],
        )
        self.assertEqual(journal, [resultat])
        self.assertTrue(
            any("fiches" in ligne and "ajoutée" in ligne for ligne in resultat["journal"])
        )
        self.assertTrue(any("ligne(s) ajoutée(s)" in t for t in texte_journal))

    def test_fusion_choisit_la_source_quand_elle_est_plus_fournie(self):
        source, ancienne, cible = self._bases_fusion()
        # Rendre la source nettement plus fournie.
        conn = sqlite3.connect(source)
        try:
            conn.executemany(
                "INSERT INTO fiches (id, nom, code) VALUES (?, ?, ?)",
                [(10, "s10", "S10"), (11, "s11", "S11"), (12, "s12", "S12")],
            )
            conn.commit()
        finally:
            conn.close()
        hash_source = self._hash(source)
        resultat = bascule.fusionner_base(
            str(cible), str(source), str(ancienne), config=self.config, app="fabhome"
        )
        self.assertEqual(resultat["base_choisie"], "source")
        fiches = self._lignes(cible, "fiches")
        # L'union des clés : 8 lignes ; en conflit, la version de la cible
        # d'avant la bascule est conservée, même quand la source est la base.
        self.assertEqual(
            [ligne[0] for ligne in fiches], [1, 2, 3, 4, 5, 10, 11, 12]
        )
        self.assertIn((3, "cible-conflit", "C3"), fiches)
        self.assertNotIn((3, "source-conflit", "C3"), fiches)
        self.assertIn((4, "cible-seule", "X4"), fiches)
        self.assertIn((5, "cible-extra", "X5"), fiches)
        self.assertEqual(resultat["conflits"], 1)
        self.assertEqual(self._hash(source), hash_source)
        self.assertEqual(self._lignes(cible, "schema_version"), [(5,)])

    def test_fusion_echec_annule_toutes_les_insertions(self):
        dossier = self.root / "fusion-echec"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        sql = """
            CREATE TABLE table_a (id INTEGER PRIMARY KEY, nom TEXT);
            CREATE TABLE table_b (id INTEGER PRIMARY KEY, nom TEXT);
        """
        self._base(
            source,
            sql,
            {"table_a": [(1, "source-a")], "table_b": [(1, "source-b")]},
        )
        self._base(
            ancienne,
            sql,
            {"table_a": [(2, "cible-a")], "table_b": [(2, "cible-b")]},
        )
        # Trigger dans la base gardée (la source, à égalité de lignes) qui
        # fait échouer l'insertion dans table_b après celle de table_a.
        conn = sqlite3.connect(source)
        try:
            conn.execute(
                "CREATE TRIGGER refus_b BEFORE INSERT ON table_b "
                "BEGIN SELECT RAISE(ABORT, 'insertion refusee'); END"
            )
            conn.commit()
        finally:
            conn.close()
        shutil.copyfile(source, cible)
        hash_avant = self._hash(cible)
        with self.assertRaises(RuntimeError) as ctx:
            bascule.fusionner_base(
                str(cible),
                str(source),
                str(ancienne),
                config=self.config,
                app="fabhome",
            )
        self.assertIn("Fusion des données de cible.db annulée", str(ctx.exception))
        # Rollback complet : aucune ligne de table_a n'a été ajoutée.
        self.assertEqual(self._hash(cible), hash_avant)
        self.assertEqual(self._lignes(cible, "table_a"), [(1, "source-a")])
        self.assertEqual(self._lignes(cible, "table_b"), [(1, "source-b")])

    def test_fusion_par_conteneur_utilise_dossier_travail_et_pas_tmp(self):
        source, ancienne, cible = self._bases_fusion()
        hash_source = self._hash(source)
        hash_ancienne = self._hash(ancienne)
        plans = []
        dossiers = []
        reel = bascule.tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            dossier = reel(*args, **kwargs)
            dossiers.append(dossier)
            return dossier

        racine = os.path.abspath(self.config["racine_etat"]) + os.sep

        def executeur(plan):
            plans.append(plan)
            # Docker snap ne voit pas /tmp : le dossier monte pour la fusion
            # doit etre dans le dossier de travail, sinon le conteneur le voit vide.
            for montage in plan["montages"]:
                if montage["conteneur"] == "/bascule/fusion":
                    hote = os.path.abspath(montage["hote"])
                    self.assertTrue(hote.startswith(racine), hote)
            _executeur_conteneur_local(plan)

        self.config["executeur_copie"] = executeur
        with mock.patch.object(bascule.tempfile, "mkdtemp", side_effect=mkdtemp):
            resultat = bascule.fusionner_base(
                str(cible),
                str(source),
                str(ancienne),
                config=self.config,
                app="fabhome",
            )
        self.assertEqual(resultat["base_choisie"], "ancienne_cible")
        self.assertEqual(
            self._lignes(cible, "fiches"),
            [
                (1, "commune", "C1"),
                (2, "source-seule", "S2"),
                (3, "cible-conflit", "C3"),
                (4, "cible-seule", "X4"),
                (5, "cible-extra", "X5"),
            ],
        )
        self.assertEqual(
            self._lignes(cible, "logiciels"), [(1, "A"), (2, "B"), (3, "C")]
        )
        # La source et la sauvegarde d'avant bascule restent intactes.
        self.assertEqual(self._hash(source), hash_source)
        self.assertEqual(self._hash(ancienne), hash_ancienne)
        # Tous les dossiers temporaires sont dans le dossier de travail et liberes.
        self.assertTrue(plans)
        self.assertTrue(dossiers)
        for dossier in dossiers:
            self.assertTrue(os.path.abspath(dossier).startswith(racine), dossier)
            self.assertFalse(os.path.exists(dossier), dossier)

    def test_echec_fusion_bascule_restaure_et_relance_les_deux_canaux(self):
        beta = self._preparer_bascule_avec_ecart()
        stable_db = Path(self.stable, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(stable_db)
        try:
            conn.execute(
                "CREATE TRIGGER refus_fusion BEFORE INSERT ON fiches "
                "WHEN NEW.nom = 'beta-only' "
                "BEGIN SELECT RAISE(ABORT, 'fusion impossible'); END"
            )
            conn.commit()
        finally:
            conn.close()
        lignes_beta_avant = self._lignes(beta, "fiches")
        lignes_stable_avant = self._lignes(stable_db, "fiches")
        etats = {"stable": True, "beta": True}
        journal = []

        def runner(commande):
            journal.append(commande)
            script, action = commande[1], commande[2]
            canal = (
                "beta"
                if os.path.basename(script) == bascule.modes.SCRIPT_BETA
                else "stable"
            )
            if action in ("start", "stop"):
                etats[canal] = action == "start"
            return 0, "ok"

        config = dict(
            self.config,
            fusion_donnees=True,
            etat_conteneurs=lambda _config, canal: etats[canal],
            executeur_copie=_executeur_conteneur_local,
        )
        resultat = bascule.basculer(config, runner=runner)
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "fusion")
        self.assertIn("Fusion des données", resultat["detail"])
        # Retour arriere complet : la cible retrouve ses lignes d'avant,
        # la source n'a pas ete modifiee.
        self.assertEqual(self._lignes(beta, "fiches"), lignes_beta_avant)
        self.assertEqual(self._lignes(stable_db, "fiches"), lignes_stable_avant)
        # Les deux canaux etaient en marche : ils le sont encore apres le retour.
        self.assertTrue(etats["stable"])
        self.assertTrue(etats["beta"])
        # Aucun dossier temporaire de fusion ne reste dans le dossier de travail.
        racine = self.config["racine_etat"]
        restes = [
            nom
            for nom in os.listdir(racine)
            if nom.startswith("fabsuite-bascule-fusion-")
        ]
        self.assertEqual(restes, [])
        self.assertTrue(journal)

    def _preparer_bascule_avec_ecart(self):
        rel, nom = DATA_DIRS["fabhome"]
        beta = Path(self.beta, rel, nom)
        conn = sqlite3.connect(beta)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO fiches (id, nom) VALUES (4, 'beta-only')"
            )
            conn.commit()
        finally:
            conn.close()
        return beta

    def _verifieur_migration(self):
        def verifieur(_dossier, _env):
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
        return verifieur

    def test_basculer_fusion_compteurs_fin_union_et_journal(self):
        beta = self._preparer_bascule_avec_ecart()
        etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertTrue(etat["changements"]["donnees"]["fusion_proposee"])
        config = dict(self.config, fusion_donnees=True)
        journal = []
        resultat = bascule.basculer(
            config,
            runner=lambda commande: (journal.append(commande), (0, "ok"))[1],
            verifieur=self._verifieur_migration(),
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        # Conflit sur id 1 : la version de la bêta (cible d'avant) est gardée.
        self.assertEqual(
            [nom for (_id, nom) in self._lignes(beta, "fiches")],
            ["x", "b", "c", "beta-only"],
        )
        texte_journal = "\n".join(resultat["journal"])
        self.assertIn("fusion des donnees terminee", texte_journal)
        self.assertIn("1 conflit(s)", texte_journal)
        self.assertIn("fiches", texte_journal)
        self.assertIn("ajoutée(s)", texte_journal)
        self.assertIn("conflit", resultat["message"])
        self.assertIn("fiches", resultat["message"])
        # Sans l'option fusion, le comportement actuel reste : la source seule.
        beta2 = self._preparer_bascule_avec_ecart()
        resultat_sans = bascule.basculer(
            self.config,
            runner=self._runner_vide(),
            verifieur=self._verifieur_migration(),
        )
        self.assertTrue(resultat_sans["ok"], resultat_sans)
        self.assertEqual(
            [nom for (_id, nom) in self._lignes(beta2, "fiches")],
            ["a", "b", "c"],
        )

    def _runner_vide(self):
        return lambda commande: (0, "ok")

    def test_basculer_fusion_refuse_si_une_table_perd_une_ligne(self):
        beta = self._preparer_bascule_avec_ecart()
        lignes_avant = self._lignes(beta, "fiches")

        def verifieur(_dossier, _env):
            # Simule une migration qui supprime une ligne fusionnée.
            conn = sqlite3.connect(beta)
            try:
                conn.execute("DELETE FROM fiches WHERE nom = 'beta-only'")
                conn.commit()
            finally:
                conn.close()
            return {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            }

        config = dict(self.config, fusion_donnees=True)
        resultat = bascule.basculer(
            config, runner=self._runner_vide(), verifieur=verifieur
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        message = resultat["message"]
        self.assertIn("fiches", message)
        self.assertIn("au lieu de 4", message)
        self.assertIn("total attendu après fusion", message)
        # Retour arrière : la cible retrouve exactement ses lignes d'avant.
        self.assertEqual(self._lignes(beta, "fiches"), lignes_avant)

    def test_conflits_identique_different_et_cle_absente(self):
        dossier = self.root / "fusion-conflits"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        sql = """
            CREATE TABLE articles (
                id INTEGER PRIMARY KEY,
                nom TEXT NOT NULL,
                valeur TEXT
            );
        """
        self._base(
            source,
            sql,
            {
                "articles": [
                    (1, "identique", "v1"),
                    (2, "source", "s2"),
                    (3, "source-seul", "s3"),
                    (4, "source-extra", "s4"),
                ]
            },
        )
        self._base(
            ancienne,
            sql,
            {
                "articles": [
                    (1, "identique", "v1"),
                    (2, "cible", "c2"),
                    (5, "cible-seule", "t5"),
                ]
            },
        )
        shutil.copyfile(source, cible)
        resultat = bascule.fusionner_base(
            str(cible),
            str(source),
            str(ancienne),
            config=self.config,
            app="fabhome",
        )
        # La source est la base (4 lignes contre 3) : le conflit id 2 doit
        # pourtant garder le contenu de la cible d'avant la bascule.
        self.assertEqual(resultat["base_choisie"], "source")
        self.assertEqual(resultat["ajoutees"], 1)
        self.assertEqual(resultat["ignorees"], 1)
        self.assertEqual(resultat["conflits"], 1)
        self.assertEqual(
            self._lignes(cible, "articles"),
            [
                (1, "identique", "v1"),
                (2, "cible", "c2"),
                (3, "source-seul", "s3"),
                (4, "source-extra", "s4"),
                (5, "cible-seule", "t5"),
            ],
        )
        self.assertEqual(resultat["attendus"]["articles"], 5)
        self.assertIn("articles (1)", resultat["message"])
        self.assertIn("conflit", resultat["message"])
        self.assertIn("version de la cible conservée", resultat["message"])
        self.assertTrue(
            any(
                "articles" in ligne and "1 conflit(s)" in ligne
                for ligne in resultat["journal"]
            ),
            resultat["journal"],
        )

    def test_fusion_autoincrement_et_index_unique_avec_conflits(self):
        dossier = self.root / "fusion-unique"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        sql = """
            CREATE TABLE slides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                actif INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE layouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                nom TEXT NOT NULL
            );
        """
        self._base(
            source,
            sql,
            {
                "slides": [(1, "source-1", 1), (2, "source-2", 1)],
                "layouts": [(1, "small", "Source small"), (2, "medium", "Source medium")],
            },
        )
        self._base(
            ancienne,
            sql,
            {
                "slides": [(1, "cible-1", 0)],
                # id 5 absent de la source mais code 'medium' déjà pris par id 2.
                "layouts": [(1, "small", "Cible small"), (5, "medium", "Cible medium")],
            },
        )
        shutil.copyfile(source, cible)
        resultat = bascule.fusionner_base(
            str(cible),
            str(source),
            str(ancienne),
            config=self.config,
            app="fabboard",
        )
        self.assertEqual(resultat["base_choisie"], "source")
        self.assertEqual(resultat["conflits"], 3)
        self.assertEqual(resultat["ajoutees"], 0)
        self.assertEqual(
            self._lignes(cible, "slides"),
            [(1, "cible-1", 0), (2, "source-2", 1)],
        )
        self.assertEqual(
            self._lignes(cible, "layouts"),
            [(1, "small", "Cible small"), (5, "medium", "Cible medium")],
        )
        self.assertNotIn((2, "medium", "Source medium"), self._lignes(cible, "layouts"))
        self.assertEqual(resultat["attendus"]["slides"], 2)
        self.assertEqual(resultat["attendus"]["layouts"], 2)
        conn = sqlite3.connect(cible)
        try:
            conn.execute("INSERT INTO slides (nom) VALUES ('nouvelle')")
            conn.execute("INSERT INTO layouts (code, nom) VALUES ('nouveau', 'Nouveau')")
            conn.commit()
        finally:
            conn.close()
        self.assertIn((3, "nouvelle", 1), self._lignes(cible, "slides"))
        self.assertIn((6, "nouveau", "Nouveau"), self._lignes(cible, "layouts"))

    def test_fusion_remplace_parent_et_remappe_les_cles_etrangeres(self):
        dossier = self.root / "fusion-fk"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"

        def creer(chemin, schema, layouts, slides):
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(chemin)
            try:
                conn.executescript(self._schema_fabboard())
                conn.executemany(
                    "INSERT INTO layouts (id, code, nom, colonnes, lignes, "
                    "grille_json) VALUES (?, ?, ?, ?, ?, ?)",
                    layouts,
                )
                conn.executemany(
                    "INSERT INTO slides (id, nom, layout_id, ordre) "
                    "VALUES (?, ?, ?, ?)",
                    slides,
                )
                conn.execute(f"PRAGMA user_version = {int(schema)}")
                conn.commit()
            finally:
                conn.close()

        creer(
            source,
            5,
            [(1, "small", "Small", 1, 1, "[]"), (2, "medium", "Medium", 2, 1, "[]")],
            [(1, "Slide 1", 1, 1), (2, "Slide 2", 2, 2)],
        )
        creer(
            ancienne,
            7,
            [(1, "small", "Small", 1, 1, "[]"), (5, "medium", "Cible medium", 2, 1, "[]")],
            [],
        )
        shutil.copyfile(source, cible)
        resultat = bascule.fusionner_base(
            str(cible),
            str(source),
            str(ancienne),
            config=self.config,
            app="fabboard",
        )
        self.assertEqual(resultat["base_choisie"], "source")
        self.assertEqual(resultat["conflits"], 1)
        self.assertEqual(
            self._lignes(cible, "layouts", "id, code, nom"),
            [
                (1, "small", "Small"),
                (5, "medium", "Cible medium"),
            ],
        )
        # Le slide qui pointait vers layout id 2 pointe maintenant vers id 5.
        self.assertEqual(
            self._lignes(cible, "slides", "id, layout_id"), [(1, 1), (2, 5)]
        )
        conn = sqlite3.connect(cible)
        try:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        finally:
            conn.close()

    def test_fusion_compte_les_suppressions_colaterales_multi_index(self):
        dossier = self.root / "fusion-multi-index"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        sql = """
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY,
                email TEXT UNIQUE,
                code TEXT UNIQUE
            );
        """
        self._base(
            source,
            sql,
            {"contacts": [(1, "a@x", "X"), (2, "b@x", "Y")]},
        )
        self._base(
            ancienne,
            sql,
            # Même clé 1, mais email déjà porté par id 2 et code déjà porté par id 1.
            {"contacts": [(1, "b@x", "X")]},
        )
        shutil.copyfile(source, cible)
        resultat = bascule.fusionner_base(
            str(cible), str(source), str(ancienne), config=self.config, app="fabhome"
        )
        self.assertEqual(resultat["conflits"], 2)
        self.assertEqual(resultat["attendus"]["contacts"], 1)
        self.assertEqual(
            self._lignes(cible, "contacts"), [(1, "b@x", "X")]
        )

    def _schema_fabboard(self):
        return """
            CREATE TABLE sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                type TEXT NOT NULL,
                url TEXT NOT NULL,
                credentials_json TEXT DEFAULT '{}',
                sync_interval_sec INTEGER DEFAULT 60,
                actif INTEGER DEFAULT 1,
                derniere_sync TEXT DEFAULT '',
                derniere_erreur TEXT DEFAULT ''
            );
            CREATE TABLE sources_cache (
                source_id INTEGER PRIMARY KEY,
                data_json TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                fetched_at TEXT DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
            );
            CREATE TABLE parametres (
                cle TEXT PRIMARY KEY,
                valeur TEXT NOT NULL
            );
            CREATE INDEX idx_sources_cache_expires ON sources_cache(expires_at);
            CREATE TABLE layouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                nom TEXT NOT NULL,
                description TEXT DEFAULT '',
                colonnes INTEGER NOT NULL,
                lignes INTEGER NOT NULL,
                grille_json TEXT NOT NULL
            );
            CREATE TABLE slides (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                layout_id INTEGER NOT NULL,
                ordre INTEGER NOT NULL,
                temps_affichage INTEGER DEFAULT 30,
                actif INTEGER DEFAULT 1,
                ecran INTEGER NOT NULL DEFAULT 1,
                fond_type TEXT DEFAULT 'defaut',
                fond_valeur TEXT DEFAULT '',
                layout_ratio INTEGER DEFAULT 60,
                layout_config_json TEXT DEFAULT '{}',
                planning_json TEXT DEFAULT '{}',
                created_at TEXT DEFAULT (datetime('now','localtime')),
                updated_at TEXT DEFAULT (datetime('now','localtime')),
                FOREIGN KEY(layout_id) REFERENCES layouts(id) ON DELETE RESTRICT
            );
            CREATE TABLE widgets_disponibles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                nom TEXT NOT NULL,
                description TEXT DEFAULT '',
                icone TEXT DEFAULT '📊',
                categorie TEXT DEFAULT 'general'
            );
            CREATE TABLE slide_widgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slide_id INTEGER NOT NULL,
                widget_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                config_json TEXT DEFAULT '{}',
                FOREIGN KEY(slide_id) REFERENCES slides(id) ON DELETE CASCADE,
                FOREIGN KEY(widget_id) REFERENCES widgets_disponibles(id) ON DELETE RESTRICT,
                UNIQUE(slide_id, position)
            );
            CREATE TABLE theme (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mode TEXT DEFAULT 'light',
                style TEXT DEFAULT 'pundus',
                couleur_primaire TEXT DEFAULT '#ff6b35',
                couleur_secondaire TEXT DEFAULT '#004e89',
                couleur_succes TEXT DEFAULT '#28a745',
                couleur_danger TEXT DEFAULT '#dc3545',
                couleur_warning TEXT DEFAULT '#ffc107',
                couleur_info TEXT DEFAULT '#17a2b8',
                transition_speed INTEGER DEFAULT 1000
            );
            CREATE INDEX idx_slides_ordre ON slides(ordre);
            CREATE INDEX idx_slides_actif ON slides(actif);
            CREATE INDEX idx_slide_widgets_slide ON slide_widgets(slide_id);
            CREATE INDEX idx_sources_cache_source ON sources_cache(source_id);
            CREATE TABLE idempotence_soumissions (
                cle TEXT PRIMARY KEY,
                cible TEXT NOT NULL DEFAULT 'slide',
                ressource_id INTEGER,
                cree_le TEXT DEFAULT (datetime('now','localtime'))
            );
        """

    def _ecrire_base_fabboard(self, chemin, schema, beta):
        """Base FabBoard au schéma réel : stable (12 widgets) ou bêta (8)."""
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(chemin)
        try:
            conn.executescript(self._schema_fabboard())
            sources = [
                (i, f"Source {i}", "fabtrack", f"http://127.0.0.1/source/{i}")
                for i in range(1, 6)
            ]
            conn.executemany(
                "INSERT INTO sources (id, nom, type, url) VALUES (?, ?, ?, ?)",
                sources,
            )
            parametres = [
                (f"p{i}", f"valeur-{i}")
                for i in range(1, 31 if not beta else 25)
            ]
            conn.executemany(
                "INSERT INTO parametres (cle, valeur) VALUES (?, ?)",
                parametres,
            )
            layouts = [
                (i, f"layout_{i}", f"Layout {i}", "", 1, 1, "[]")
                for i in range(1, 11 if beta else 5)
            ]
            conn.executemany(
                "INSERT INTO layouts (id, code, nom, description, colonnes, "
                "lignes, grille_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                layouts,
            )
            slides = [
                (i, f"Slide {i}", 1, i)
                for i in range(1, 13 if beta else 7)
            ]
            conn.executemany(
                "INSERT INTO slides (id, nom, layout_id, ordre) "
                "VALUES (?, ?, ?, ?)",
                slides,
            )
            widgets = [
                (i, f"widget_{i}", f"Widget {i}")
                for i in range(1, 11 if beta else 5)
            ]
            conn.executemany(
                "INSERT INTO widgets_disponibles (id, code, nom) "
                "VALUES (?, ?, ?)",
                widgets,
            )
            base_widgets = [
                (1, 1, 1, 0, '{"b":1}'),
                (2, 1, 2, 1, '{"b":2}'),
                (3, 1, 3, 2, '{"b":3}'),
                (4, 1, 4, 3, '{"b":4}'),
                (5, 2, 1, 0, '{"b":5}'),
                (6, 2, 2, 1, '{"b":6}'),
                (7, 3, 1, 0, '{"b":7}'),
                (8, 3, 2, 1, '{"b":8}'),
            ]
            if beta:
                slide_widgets = list(base_widgets)
            else:
                # Stable : les lignes 1 à 4 sont identiques à la bêta ; les
                # lignes 5 à 8 ont la même clé mais un autre emplacement ; les
                # 4 lignes propres à la stable (9 à 12) reprennent les
                # (slide_id, position) des lignes 5 à 8 de la bêta : collision
                # d'index unique, en plus des conflits de clé 5 à 8.
                slide_widgets = [
                    (1, 1, 1, 0, '{"b":1}'),
                    (2, 1, 2, 1, '{"b":2}'),
                    (3, 1, 3, 2, '{"b":3}'),
                    (4, 1, 4, 3, '{"b":4}'),
                    (5, 4, 1, 0, '{"s":5}'),
                    (6, 4, 2, 1, '{"s":6}'),
                    (7, 4, 3, 2, '{"s":7}'),
                    (8, 4, 4, 3, '{"s":8}'),
                    (9, 2, 3, 0, '{"s":9}'),
                    (10, 2, 4, 1, '{"s":10}'),
                    (11, 3, 3, 0, '{"s":11}'),
                    (12, 3, 4, 1, '{"s":12}'),
                ]
            conn.executemany(
                "INSERT INTO slide_widgets (id, slide_id, widget_id, "
                "position, config_json) VALUES (?, ?, ?, ?, ?)",
                slide_widgets,
            )
            conn.execute(
                "INSERT INTO theme (id, mode, style) VALUES (1, 'light', 'pundus')"
            )
            if not beta:
                conn.execute(
                    "INSERT INTO sources_cache (source_id, data_json, expires_at) "
                    "VALUES (1, '{\"stable\": true}', '2099-01-01 00:00:00')"
                )
                conn.execute(
                    "INSERT INTO idempotence_soumissions "
                    "(cle, cible, ressource_id, cree_le) "
                    "VALUES ('jeton-stable', 'slide', 42, '2027-01-02 13:00:00')"
                )
            conn.execute(f"PRAGMA user_version = {int(schema)}")
            conn.commit()
        finally:
            conn.close()

    def _bases_fabboard(self):
        dossier = self.root / "fusion-fabboard"
        source = dossier / "source.db"
        ancienne = dossier / "ancienne.db"
        cible = dossier / "cible.db"
        self._ecrire_base_fabboard(source, 5, beta=False)
        self._ecrire_base_fabboard(ancienne, 7, beta=True)
        shutil.copyfile(source, cible)
        return source, ancienne, cible

    def test_fusion_fabboard_quatre_slide_widgets_et_idempotence(self):
        source, ancienne, cible = self._bases_fabboard()
        resultat = bascule.fusionner_base(
            str(cible),
            str(source),
            str(ancienne),
            config=self.config,
            app="fabboard",
        )
        self.assertEqual(resultat["base_choisie"], "ancienne_cible")
        # 4 conflits de clé (lignes 5 à 8) + 4 conflits d'index unique (les
        # 4 lignes propres à la stable, 9 à 12).
        self.assertEqual(resultat["conflits"], 8)
        slide_widgets = self._lignes(cible, "slide_widgets")
        self.assertEqual([ligne[0] for ligne in slide_widgets], list(range(1, 9)))
        # La cible (bêta) garde ses lignes 5 à 8 ; les 4 lignes stable en
        # collision d'index unique sont des conflits, pas des ajouts.
        self.assertIn((5, 2, 1, 0, '{"b":5}'), slide_widgets)
        self.assertNotIn(9, [ligne[0] for ligne in slide_widgets])
        detail = {
            d["table"]: d for d in resultat["details"]
        }["slide_widgets"]
        self.assertEqual(detail["ajoutees"], 0)
        self.assertEqual(detail["ignorees"], 4)
        self.assertEqual(detail["conflits"], 8)
        self.assertEqual(resultat["attendus"]["slide_widgets"], 8)
        self.assertEqual(resultat["attendus"]["parametres"], 30)
        self.assertEqual(len(self._lignes(cible, "parametres")), 30)
        self.assertEqual(resultat["attendus"]["sources_cache"], 1)
        self.assertEqual(len(self._lignes(cible, "sources_cache")), 1)
        self.assertEqual(resultat["attendus"]["idempotence_soumissions"], 1)
        self.assertEqual(
            self._lignes(cible, "idempotence_soumissions"),
            [("jeton-stable", "slide", 42, "2027-01-02 13:00:00")],
        )
        self.assertIn("slide_widgets (8)", resultat["message"])
        self.assertIn("version de la cible conservée", resultat["message"])
        self.assertTrue(
            any(
                "slide_widgets" in ligne and "8 conflit(s)" in ligne
                for ligne in resultat["journal"]
            ),
            resultat["journal"],
        )

    def test_bascule_fabboard_conflits_union_moins_conflits_sans_rollback(self):
        rel, nom = DATA_DIRS["fabboard"]
        stable_db = Path(self.stable, rel, nom)
        beta_db = Path(self.beta, rel, nom)
        stable_db.unlink()
        beta_db.unlink()
        self._ecrire_base_fabboard(str(stable_db), 5, beta=False)
        self._ecrire_base_fabboard(str(beta_db), 7, beta=True)
        verification = self._verifieur_migration()

        def verifieur(dossier, env):
            # Simule le démarrage FabBoard qui vide le cache volatil.
            reponses = verification(dossier, env)
            conn = sqlite3.connect(beta_db)
            try:
                conn.execute("DELETE FROM sources_cache")
                conn.commit()
            finally:
                conn.close()
            return reponses

        config = dict(
            self.config,
            fusion_donnees=True,
            executeur_copie=_executeur_conteneur_local,
        )
        resultat = bascule.basculer(
            config,
            runner=self._runner_vide(),
            verifieur=verifieur,
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        # Le contrôle final attend 8 lignes (union 12 moins les conflits) et
        # n'annule plus la bascule.
        self.assertEqual(
            [ligne[0] for ligne in self._lignes(beta_db, "slide_widgets")],
            list(range(1, 9)),
        )
        self.assertEqual(len(self._lignes(beta_db, "parametres")), 30)
        self.assertEqual(
            self._lignes(beta_db, "idempotence_soumissions"),
            [("jeton-stable", "slide", 42, "2027-01-02 13:00:00")],
        )
        self.assertEqual(self._lignes(beta_db, "sources_cache"), [])
        self.assertIn("slide_widgets (8)", resultat["message"])
        self.assertIn("conflit(s)", resultat["message"])
        self.assertIn("sources_cache", resultat["message"])
        self.assertIn("cache volatil", resultat["message"])
        self.assertIn("slide_widgets : 0 ajoutée(s), 4 ignorée(s), 8 conflit(s)", "\n".join(resultat["journal"]))

    def test_worker_gui_transmet_l_option_fusion(self):
        self.assertTrue(
            "--fusion-donnees" in Path(ROOT / "fabsuite_ssh_gui.py").read_text(
                encoding="utf-8"
            )
        )
        self.assertTrue(
            "--fusion-donnees" in Path(ROOT / "fabsuite_bascule.py").read_text(
                encoding="utf-8"
            )
        )


class CopieTest(BasculeBase):
    def test_copie_donnees_et_sauvegarde_cible(self):
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        # L'ancienne cible est gardée pour le retour arrière.
        ancienne = os.path.join(rollback, "FABHOME_DATA_PATH", "fabhome.db")
        self.assertEqual(bascule.compteurs_tables(ancienne), {"fiches": 1})

    def test_copie_sqlite_hote_utilise_dossier_travail_et_nettoie(self):
        dossiers = []
        reel = bascule.tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            dossier = reel(*args, **kwargs)
            dossiers.append(dossier)
            return dossier

        with mock.patch.object(bascule.tempfile, "mkdtemp", side_effect=mkdtemp):
            bascule.copier_donnees(self.config, str(self.root / "rollback"))
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        self.assertTrue(dossiers)
        racine = os.path.abspath(self.config["racine_etat"]) + os.sep
        for dossier in dossiers:
            self.assertTrue(os.path.abspath(dossier).startswith(racine), dossier)
            self.assertFalse(os.path.exists(dossier), dossier)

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

    def test_reecriture_urls_base_cible_en_lecture_seule_passe_par_conteneur(self):
        # Cas reel : la base cible copiee appartient a l'utilisateur app (0600)
        # et SQLite repond `attempt to write a readonly database` a l'operateur.
        # L'ecriture doit passer par le conteneur root de la bascule.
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
        plans = []

        def executeur(plan):
            plans.append(plan)
            _executeur_conteneur_local(plan)

        self.config["executeur_copie"] = executeur
        with mock.patch.object(
            bascule,
            "_executer_sql_direct",
            side_effect=sqlite3.OperationalError("attempt to write a readonly database"),
        ):
            modifies = bascule.reecrire_urls_fabhome(
                str(db),
                bascule.ports_de({"FABHOME_PORT": "3001", "FABINVENTORY_PORT": "5590"}),
                bascule.ports_de({"FABHOME_PORT": "3101", "FABINVENTORY_PORT": "5690"}),
                config=self.config,
                app="fabhome",
            )
        self.assertEqual(modifies, 2)
        actions = [action for plan in plans for action in plan["actions"]]
        self.assertIn("executer_sql", [action["op"] for action in actions])
        conn = sqlite3.connect(db)
        try:
            urls = sorted(r[0] for r in conn.execute("SELECT url FROM suite_apps"))
        finally:
            conn.close()
        self.assertEqual(urls, ["http://127.0.0.1:3101", "http://127.0.0.1:5690"])
        self.assertEqual(os.stat(db).st_mode & 0o777, 0o600)
        for suffixe in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(db) + suffixe).exists())

    def test_reecriture_urls_base_lecture_seule_sans_conteneur_erreur_claire(self):
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        db = Path(self.beta, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("CREATE TABLE suite_apps (id INTEGER PRIMARY KEY, url TEXT)")
            conn.execute("INSERT INTO suite_apps (url) VALUES ('http://127.0.0.1:3001')")
            conn.commit()
        finally:
            conn.close()
        self.config["executeur_copie"] = None
        with mock.patch.object(
            bascule,
            "_executer_sql_direct",
            side_effect=sqlite3.OperationalError("attempt to write a readonly database"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                bascule.reecrire_urls_fabhome(
                    str(db),
                    {"fabhome": 3001},
                    {"fabhome": 3101},
                    config=self.config,
                    app="fabhome",
                )
        self.assertIn("conteneur", str(ctx.exception))

    def test_copie_hote_sans_copystat_et_ecrase_un_fichier_en_lecture_seule(self):
        source = Path(self.stable, "FabHome/data/notes.txt")
        source.write_text("nouveau", encoding="utf-8")
        cible = Path(self.beta, "FabHome/data/notes.txt")
        cible.write_text("ancien", encoding="utf-8")
        if os.name == "posix":
            # Sous Windows un fichier en lecture seule ne se supprime pas ;
            # le cas reel (serveur Ubuntu) est un fichier 0600 de l'app.
            os.chmod(cible, 0o400)
        rollback = str(self.root / "rollback")
        # Cas reel : copystat echouait sur les fichiers de l'utilisateur app.
        with mock.patch.object(
            bascule.shutil, "copystat", side_effect=OSError("Operation not permitted")
        ):
            bascule.copier_donnees(self.config, rollback)
        self.assertEqual(cible.read_text(encoding="utf-8"), "nouveau")
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        if os.name == "posix":
            self.assertEqual(cible.stat().st_mode & 0o777, 0o600)

    def test_source_intacte_et_wal_inclus_dans_la_copie(self):
        dossier = Path(self.stable, "FabHome/data")
        db = dossier / "fabhome.db"
        conn = sqlite3.connect(db)
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
        finally:
            conn.close()
        avant = sorted(os.listdir(dossier))
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        # La source n'est jamais ouverte : aucun compagnon -wal/-shm cree.
        self.assertEqual(sorted(os.listdir(dossier)), avant)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 4})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 4})

    def test_copie_par_conteneur_montages_et_script(self):
        source_uploads = Path(self.stable, "Fabtrack/docker-data/uploads")
        source_uploads.mkdir(parents=True, exist_ok=True)
        (source_uploads / "photo.png").write_bytes(b"beta")
        cible_uploads = Path(self.beta, "Fabtrack/docker-data/uploads")
        cible_uploads.mkdir(parents=True, exist_ok=True)
        (cible_uploads / "ancienne.png").write_bytes(b"stable")
        plans = []

        def executeur(plan):
            plans.append(plan)
            _executeur_conteneur_local(plan)

        self.config["executeur_copie"] = executeur
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        self.assertEqual(len(plans), 1)
        plan = plans[0]
        sources = [
            m for m in plan["montages"] if m["conteneur"].startswith("/bascule/src/")
        ]
        self.assertTrue(sources)
        self.assertTrue(all(m["mode"] == "ro" for m in sources))
        rb = next(m for m in plan["montages"] if m["conteneur"] == "/bascule/rb")
        self.assertEqual(rb["mode"], "rw")
        parents = [
            m for m in plan["montages"] if m["conteneur"].startswith("/bascule/dst/")
        ]
        self.assertTrue(parents)
        self.assertTrue(all(m["mode"] == "rw" for m in parents))
        operations = [action["op"] for action in plan["actions"]]
        self.assertEqual(operations.count("copier_donnees"), len(sources))
        self.assertIn("copier_arbre", operations)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        self.assertEqual((cible_uploads / "photo.png").read_bytes(), b"beta")
        self.assertEqual((cible_uploads / "ancienne.png").read_bytes(), b"stable")
        self.assertEqual((source_uploads / "photo.png").read_bytes(), b"beta")
        ancienne = os.path.join(rollback, "FABHOME_DATA_PATH", "fabhome.db")
        self.assertEqual(bascule.compteurs_tables(ancienne), {"fiches": 1})

    def test_restauration_par_conteneur(self):
        plans = []

        def executeur(plan):
            plans.append(plan)
            _executeur_conteneur_local(plan)

        self.config["executeur_copie"] = executeur
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        db = Path(self.beta, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("INSERT INTO fiches (nom) VALUES ('apres-copie')")
            conn.commit()
        finally:
            conn.close()
        bascule.restaurer_cible(self.config, rollback)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertEqual(len(plans), 2)
        plan = plans[1]
        operations = [action["op"] for action in plan["actions"]]
        self.assertIn("copier_arbre", operations)
        rb = next(m for m in plan["montages"] if m["conteneur"] == "/bascule/rb")
        self.assertEqual(rb["mode"], "ro")

    def test_executeur_docker_supprime_le_conteneur_apres_timeout(self):
        config = {k: v for k, v in self.config.items() if k != "executeur_copie"}
        with mock.patch.object(
            bascule, "_hote_docker", return_value="unix:///snap.sock"
        ), mock.patch.object(
            bascule,
            "_executer_docker",
            return_value="fabhome-fabhome:latest\n",
        ):
            executeur = bascule._executeur_docker(config)
            with mock.patch.object(
                bascule.subprocess,
                "run",
                side_effect=subprocess.TimeoutExpired("docker", 600),
            ) as run:
                with self.assertRaises(RuntimeError) as contexte:
                    executeur({"actions": [], "montages": []})
        self.assertIn("copie par conteneur impossible", str(contexte.exception))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[1].args[0][:3], ["docker", "rm", "-f"])

    def test_executeur_docker_construit_le_montage_et_l_image(self):
        config = {k: v for k, v in self.config.items() if k != "executeur_copie"}
        with mock.patch.object(
            bascule, "_hote_docker", return_value="unix:///snap.sock"
        ), mock.patch.object(
            bascule,
            "_executer_docker",
            return_value="postgres:16-alpine\nfabhome-fabhome:latest\n",
        ):
            executeur = bascule._executeur_docker(config)
            self.assertTrue(callable(executeur))
            with mock.patch.object(bascule.subprocess, "run") as run:
                run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
                executeur(
                    {
                        "actions": [
                            {"op": "supprimer", "path": "/bascule/dst/0/data"}
                        ],
                        "montages": [
                            {
                                "hote": "/data/src",
                                "conteneur": "/bascule/src/0",
                                "mode": "ro",
                            },
                            {
                                "hote": "/data/dst",
                                "conteneur": "/bascule/dst/0",
                                "mode": "rw",
                            },
                        ],
                    }
                )
        commande = run.call_args.args[0]
        self.assertEqual(commande[:3], ["docker", "run", "--rm"])
        self.assertIn("0:0", commande)
        self.assertIn("/data/src:/bascule/src/0:ro", commande)
        self.assertIn("/data/dst:/bascule/dst/0", commande)
        self.assertEqual(commande[-3], "fabhome-fabhome:latest")
        self.assertEqual(run.call_args.kwargs["input"], bascule._SCRIPT_COPIE_CONTENEUR)

    def test_executeur_docker_prefere_l_image_de_lapp_demandee(self):
        with mock.patch.object(
            bascule, "_hote_docker", return_value="unix:///snap.sock"
        ), mock.patch.object(
            bascule,
            "_executer_docker",
            return_value="fabhome-fabhome:latest\npretgo-pretgo:latest\n",
        ):
            executeur = bascule._executeur_docker(self.config, app="pretgo")
            self.assertTrue(callable(executeur))
            with mock.patch.object(bascule.subprocess, "run") as run:
                run.return_value = mock.Mock(returncode=0, stdout="", stderr="")
                executeur({"actions": [], "montages": []})
        self.assertEqual(run.call_args.args[0][-3], "pretgo-pretgo:latest")

    def test_sans_image_de_la_suite_pas_de_copie_conteneur(self):
        with mock.patch.object(bascule, "_hote_docker", return_value=""), \
                mock.patch.object(
                    bascule, "_executer_docker", return_value="postgres:16-alpine\n"
                ):
            executeur = bascule._executeur_docker(self.config)
        self.assertIsNone(executeur)


class LectureSqliteHoteTest(BasculeBase):
    """Une lecture hote d'une base WAL ne laisse pas de -wal/-shm bloquants.

    Ouverte `mode=ro` par l'operateur, une base WAL cree un `-wal` vide et un
    `-shm` a son uid : le conteneur `app` ne peut plus y ecrire et SQLite
    repond `attempt to write a readonly database`.
    """

    def _base_wal(self, app="fabinventory"):
        rel, nom = DATA_DIRS[app]
        chemin = Path(self.stable, rel, nom)
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
        finally:
            conn.close()
        for suffixe in ("-wal", "-shm"):
            Path(str(chemin) + suffixe).unlink(missing_ok=True)
        return chemin

    def test_lectures_hote_sans_sidecar_et_ecriture_possible_apres(self):
        chemin = self._base_wal()
        self.assertEqual(bascule.compteurs_tables(str(chemin)), {"fiches": 4})
        for suffixe in ("-wal", "-shm"):
            self.assertFalse(Path(str(chemin) + suffixe).exists())
        self.assertIn("fiches", bascule.structure_base(str(chemin)))
        self.assertEqual(bascule.integrite(str(chemin)), (True, ""))
        self.assertEqual(bascule.lire_schema(str(chemin), "fabinventory"), 5)
        for suffixe in ("-wal", "-shm"):
            self.assertFalse(Path(str(chemin) + suffixe).exists())
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("INSERT INTO fiches (nom) VALUES ('apres')")
            conn.commit()
        finally:
            conn.close()

    def test_base_wal_dossier_non_inscriptible_lisible_sans_sidecar(self):
        chemin = self._base_wal()
        dossier = chemin.parent
        dossier.chmod(0o555)
        try:
            self.assertEqual(bascule.compteurs_tables(str(chemin)), {"fiches": 4})
            self.assertIn("fiches", bascule.structure_base(str(chemin)))
            self.assertEqual(bascule.integrite(str(chemin)), (True, ""))
            self.assertEqual(bascule.lire_schema(str(chemin), "fabinventory"), 5)
            for suffixe in ("-wal", "-shm", "-journal"):
                self.assertFalse(Path(str(chemin) + suffixe).exists())
        finally:
            dossier.chmod(0o755)

    def test_base_autre_utilisateur_sans_sidecar_cree(self):
        # L'operateur (uid simule different du proprietaire de la base) ne peut
        # pas ecrire a cote de la base creee par les conteneurs : la lecture
        # doit passer par une copie temporaire et ne rien laisser sur place.
        chemin = self._base_wal()
        proprietaire = os.stat(chemin).st_uid
        with mock.patch.object(
            bascule.os, "geteuid", return_value=proprietaire + 1
        ):
            self.assertEqual(bascule.compteurs_tables(str(chemin)), {"fiches": 4})
            self.assertIn("fiches", bascule.structure_base(str(chemin)))
        for suffixe in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(chemin) + suffixe).exists())

    def test_lecture_ne_cree_aucun_compagnon_dans_le_dossier_donnees(self):
        chemin = self._base_wal()
        vus = []

        def operation(conn):
            vus.append(sorted(os.listdir(chemin.parent)))
            return conn.execute("SELECT COUNT(*) FROM fiches").fetchone()[0]

        self.assertEqual(bascule._lire_base_sqlite(str(chemin), operation), 4)
        self.assertEqual(len(vus), 1)
        self.assertFalse(
            any(nom.endswith(("-wal", "-shm", "-journal")) for nom in vus[0]),
            vus[0],
        )
        for suffixe in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(chemin) + suffixe).exists())

    def test_sidecars_operateur_vides_sont_reparables(self):
        self.assertEqual(
            bascule._sidecars_operateur_bloquants(
                100, 1000, {"-wal": (1000, 0), "-shm": (1000, 32768)}
            ),
            {"-wal", "-shm"},
        )
        # Un WAL non vide garde ses pages : jamais supprime.
        self.assertEqual(
            bascule._sidecars_operateur_bloquants(
                100, 1000, {"-wal": (1000, 4096), "-shm": (1000, 32768)}
            ),
            set(),
        )
        # Base et sidecars du meme utilisateur : etat normal, rien a faire.
        self.assertEqual(
            bascule._sidecars_operateur_bloquants(
                1000, 1000, {"-wal": (1000, 0), "-shm": (1000, 32768)}
            ),
            set(),
        )
        # SHM orphelin de l'operateur sans WAL.
        self.assertEqual(
            bascule._sidecars_operateur_bloquants(
                100, 1000, {"-shm": (1000, 32768)}
            ),
            {"-shm"},
        )

    def test_sidecars_existants_ne_sont_pas_supprimes(self):
        chemin = self._base_wal()
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal-actif')")
            conn.commit()
            self.assertTrue(Path(str(chemin) + "-wal").exists())
            self.assertTrue(Path(str(chemin) + "-shm").exists())
            self.assertEqual(bascule.compteurs_tables(str(chemin)), {"fiches": 5})
            self.assertTrue(Path(str(chemin) + "-wal").exists())
            self.assertTrue(Path(str(chemin) + "-shm").exists())
        finally:
            conn.close()


class LectureBaseConteneurTest(BasculeBase):
    """Base 0600 d'un conteneur (autre uid) lisible via un conteneur Docker.

    Les conteneurs recreent leurs bases en uid 100 / mode 600 : l'operateur
    (uid 1000) ne peut pas les lire directement. La lecture passe alors par
    une copie conteneur root dans un dossier temporaire, sans aucun sidecar
    ni changement de proprietaire dans le dossier de donnees.
    """

    def _config_lecture(self, plans):
        def executeur(plan):
            plans.append(plan)
            _executeur_conteneur_local(plan)

        self.config["executeur_lecture"] = executeur

    def _simuler_autre_proprietaire(self, dossier_protege):
        # Simule un fichier 0600 possede par un autre uid : la copie directe
        # par l'operateur echoue, comme sous un compte non root.
        reel = bascule._copier_fichiers_lecture_hote
        racine = os.path.abspath(dossier_protege) + os.sep

        def copie(db_path, cible):
            if os.path.abspath(os.fspath(db_path)).startswith(racine):
                raise PermissionError(13, "Permission denied", os.fspath(db_path))
            return reel(db_path, cible)

        return mock.patch.object(
            bascule, "_copier_fichiers_lecture_hote", side_effect=copie
        )

    def _suivre_dossiers_temporaires(self):
        dossiers = []
        reel = bascule.tempfile.mkdtemp

        def mkdtemp(*args, **kwargs):
            dossier = reel(*args, **kwargs)
            dossiers.append(dossier)
            return dossier

        return dossiers, mock.patch.object(
            bascule.tempfile, "mkdtemp", side_effect=mkdtemp
        )

    def _base_wal_sans_sidecar(self, app="fabhome"):
        rel, nom = DATA_DIRS[app]
        chemin = Path(self.stable, rel, nom)
        conn = sqlite3.connect(chemin)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
        finally:
            conn.close()
        for suffixe in ("-wal", "-shm"):
            Path(str(chemin) + suffixe).unlink(missing_ok=True)
        os.chmod(chemin, 0o600)
        return chemin

    def _base_wal_persistante(self, app="fabhome"):
        rel, nom = DATA_DIRS[app]
        chemin = Path(self.stable, rel, nom)
        tmp = self.root / "wal-source"
        tmp.mkdir(exist_ok=True)
        source = tmp / "source.db"
        _creer_base(source, ["a", "b", "c"], 5, app)
        conn = sqlite3.connect(source)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA wal_autocheckpoint=0")
            conn.execute("INSERT INTO fiches (nom) VALUES ('wal')")
            conn.commit()
            shutil.copyfile(source, chemin)
            wal = Path(str(source) + "-wal")
            self.assertTrue(wal.is_file() and wal.stat().st_size > 0)
            shutil.copyfile(wal, str(chemin) + "-wal")
        finally:
            conn.close()
        Path(str(chemin) + "-shm").unlink(missing_ok=True)
        os.chmod(chemin, 0o600)
        os.chmod(str(chemin) + "-wal", 0o600)
        return chemin

    def test_base_0600_autre_uid_lue_par_conteneur_sans_sidecar(self):
        chemin = self._base_wal_sans_sidecar()
        dossier = chemin.parent
        avant = sorted(os.listdir(dossier))
        plans = []
        self._config_lecture(plans)
        dossiers, patch_tmp = self._suivre_dossiers_temporaires()
        with patch_tmp, self._simuler_autre_proprietaire(self.stable):
            self.assertEqual(
                bascule.compteurs_tables(
                    str(chemin), config=self.config, app="fabhome"
                ),
                {"fiches": 4},
            )
            self.assertIn(
                "fiches",
                bascule.structure_base(str(chemin), config=self.config, app="fabhome"),
            )
            self.assertEqual(
                bascule.integrite(str(chemin), config=self.config, app="fabhome"),
                (True, ""),
            )
            self.assertEqual(
                bascule.lire_schema(str(chemin), "fabhome", config=self.config), 5
            )
            etat = bascule.preflight(self.config)
        self.assertTrue(etat["ok"], etat)
        self.assertEqual(etat["apps"]["fabhome"]["schema_source"], 5)
        self.assertTrue(plans)
        action = plans[0]["actions"][0]
        self.assertEqual(action["op"], "copier_lecture")
        self.assertEqual(action["src"], "/bascule/src/fabhome.db")
        self.assertEqual(action["dst"], "/bascule/lecture/fabhome.db")
        source = next(
            m for m in plans[0]["montages"] if m["conteneur"] == "/bascule/src"
        )
        self.assertEqual(source["mode"], "ro")
        self.assertEqual(source["hote"], str(dossier))
        # Copie temporaire sous le dossier de travail (visible du demon
        # Docker snap), nettoyee apres chaque lecture.
        self.assertTrue(dossiers)
        racine_etat = os.path.abspath(self.config["racine_etat"]) + os.sep
        for d in dossiers:
            self.assertTrue(os.path.abspath(d).startswith(racine_etat), d)
            self.assertFalse(os.path.exists(d))
        # Aucun sidecar ni fichier nouveau dans le dossier de donnees.
        self.assertEqual(sorted(os.listdir(dossier)), avant)
        self.assertEqual(os.stat(chemin).st_mode & 0o777, 0o600)

    def test_base_0600_avec_wal_lue_par_conteneur(self):
        chemin = self._base_wal_persistante()
        dossier = chemin.parent
        avant = sorted(os.listdir(dossier))
        self.assertEqual(avant, ["fabhome.db", "fabhome.db-wal"])
        plans = []
        self._config_lecture(plans)
        dossiers, patch_tmp = self._suivre_dossiers_temporaires()
        with patch_tmp, self._simuler_autre_proprietaire(self.stable):
            self.assertEqual(
                bascule.compteurs_tables(
                    str(chemin), config=self.config, app="fabhome"
                ),
                {"fiches": 4},
            )
            self.assertIn(
                "fiches",
                bascule.structure_base(str(chemin), config=self.config, app="fabhome"),
            )
        self.assertTrue(plans)
        for d in dossiers:
            self.assertFalse(os.path.exists(d))
        self.assertEqual(sorted(os.listdir(dossier)), avant)
        self.assertEqual(os.stat(chemin).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(str(chemin) + "-wal").st_mode & 0o777, 0o600)

    def test_sans_docker_message_clair_et_copie_nettoyee(self):
        chemin = self._base_wal_sans_sidecar()
        self.config["executeur_lecture"] = None
        dossiers, patch_tmp = self._suivre_dossiers_temporaires()
        with patch_tmp, self._simuler_autre_proprietaire(self.stable):
            with self.assertRaises(RuntimeError) as ctx:
                bascule.compteurs_tables(
                    str(chemin), config=self.config, app="fabhome"
                )
        message = str(ctx.exception)
        self.assertIn("conteneur", message)
        self.assertIn("Docker", message)
        self.assertTrue(dossiers)
        for d in dossiers:
            self.assertFalse(os.path.exists(d))
        for suffixe in ("-wal", "-shm", "-journal"):
            self.assertFalse(Path(str(chemin) + suffixe).exists())

    def test_preflight_sans_docker_message_clair(self):
        self._base_wal_sans_sidecar()
        self.config["executeur_lecture"] = None
        with self._simuler_autre_proprietaire(self.stable):
            etat = bascule.preflight(self.config)
        self.assertFalse(etat["ok"])
        self.assertTrue(
            any(
                "lecture de la base source impossible" in e and "Docker" in e
                for e in etat["errors"]
            ),
            etat["errors"],
        )
        self.assertFalse(
            any("abîmée" in e for e in etat["errors"]), etat["errors"]
        )

    def test_executeur_lecture_mis_en_cache_par_app(self):
        config = {"_executeurs_lecture": {}}
        appels = []

        def faux(_config, app=None):
            appels.append(app)
            return object()

        with mock.patch.object(bascule, "_executeur_docker", side_effect=faux):
            premier = bascule._executeur_lecture(config, "fabhome")
            second = bascule._executeur_lecture(config, "fabhome")
            autre = bascule._executeur_lecture(config, "pretgo")
        self.assertIs(premier, second)
        self.assertIsNot(premier, autre)
        self.assertEqual(appels, ["fabhome", "pretgo"])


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

    def test_widgets_ajoutes_par_migration_cible_acceptes(self):
        # La stable a 18 widgets FabBoard ; la beta 3.50.0 en ajoute un au
        # demarrage (19). La verification compare source et cible : un ajout
        # est signale sans annuler la bascule, une perte reste refusee.
        rel, nom = DATA_DIRS["fabboard"]
        for dossier, nombre in ((self.stable, 18), (self.beta, 18)):
            conn = sqlite3.connect(Path(dossier, rel, nom))
            try:
                conn.execute(
                    "CREATE TABLE widgets_disponibles "
                    "(id INTEGER PRIMARY KEY, code TEXT)"
                )
                conn.executemany(
                    "INSERT INTO widgets_disponibles (code) VALUES (?)",
                    [(f"widget-{i}",) for i in range(nombre)],
                )
                conn.commit()
            finally:
                conn.close()

        def verifieur(_dossier, _env):
            for app, (rel_app, nom_app) in DATA_DIRS.items():
                chemin = Path(self.beta, rel_app, nom_app)
                conn = sqlite3.connect(chemin)
                try:
                    if app == "fabinventory":
                        conn.execute("UPDATE schema_version SET version = 7")
                    else:
                        conn.execute("PRAGMA user_version = 7")
                    conn.commit()
                finally:
                    conn.close()
            conn = sqlite3.connect(Path(self.beta, rel, nom))
            try:
                conn.execute(
                    "INSERT INTO widgets_disponibles (code) VALUES ('nouveau')"
                )
                conn.commit()
            finally:
                conn.close()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        journal = []
        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        self.assertEqual(
            self._compteurs(self.beta, "fabboard")["widgets_disponibles"], 19
        )
        avertissements = " ".join(resultat.get("avertissements", []))
        self.assertIn("widgets_disponibles", avertissements)
        self.assertIn("19", avertissements)

    def test_retour_arriere_remet_les_deux_canaux_en_marche(self):
        etats = {"stable": True, "beta": True}

        def runner(commande):
            script, action = commande[1], commande[2]
            canal = (
                "beta"
                if os.path.basename(script) == bascule.modes.SCRIPT_BETA
                else "stable"
            )
            if action in ("start", "stop"):
                etats[canal] = action == "start"
            return 0, "ok"

        config = dict(
            self.config,
            etat_conteneurs=lambda _config, canal: etats[canal],
        )
        resultat = bascule.basculer(
            config,
            runner=runner,
            verifieur=lambda _d, _e: {
                app: {"ok": False, "error": "application injoignable"}
                for app in bascule.APPS
            },
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertTrue(etats["stable"], etats)
        self.assertTrue(etats["beta"], etats)

    def test_retour_arriere_garde_la_cible_arretee_si_elle_l_etait(self):
        etats = {"stable": True, "beta": False}

        def runner(commande):
            script, action = commande[1], commande[2]
            canal = (
                "beta"
                if os.path.basename(script) == bascule.modes.SCRIPT_BETA
                else "stable"
            )
            if action in ("start", "stop"):
                etats[canal] = action == "start"
            return 0, "ok"

        config = dict(
            self.config,
            etat_conteneurs=lambda _config, canal: etats[canal],
        )
        resultat = bascule.basculer(
            config,
            runner=runner,
            verifieur=lambda _d, _e: {
                app: {"ok": False, "error": "application injoignable"}
                for app in bascule.APPS
            },
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertTrue(etats["stable"], etats)
        self.assertFalse(etats["beta"], etats)

    def test_ligne_perdue_apres_bascule_rollback(self):
        # Une table qui perd des lignes dans la cible reste refusee.
        rel, nom = DATA_DIRS["fabboard"]
        conn = sqlite3.connect(Path(self.stable, rel, nom))
        try:
            conn.execute(
                "CREATE TABLE widgets_disponibles (id INTEGER PRIMARY KEY, code TEXT)"
            )
            conn.executemany(
                "INSERT INTO widgets_disponibles (code) VALUES (?)",
                [(f"widget-{i}",) for i in range(18)],
            )
            conn.commit()
        finally:
            conn.close()

        def verifieur(_dossier, _env):
            conn = sqlite3.connect(Path(self.beta, rel, nom))
            try:
                conn.execute("DELETE FROM widgets_disponibles WHERE id = 1")
                conn.commit()
            finally:
                conn.close()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        journal = []
        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("widgets_disponibles", resultat["message"])
        self.assertIn("17 lignes au lieu de 18", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabboard").get("widgets_disponibles"), None)

    def _verifieur_migration_basculer(self):
        def verifieur(_dossier, _env):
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

        return verifieur

    def test_bascule_refuse_base_source_absente_avec_message_clair(self):
        # Base attendue supprimee avant la bascule : le preflight doit refuser
        # avant toute action, en disant quelle base, ou, et quoi faire.
        db = Path(self.stable, "FabHome/data/fabhome.db")
        db.unlink()
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=self._verifieur_migration_basculer(),
        )
        self.assertFalse(resultat["ok"], resultat)
        self.assertEqual(resultat["etape"], "preflight")
        texte = " ".join(
            str(resultat.get(cle) or "")
            for cle in ("message", "detail", "errors")
        )
        self.assertIn("fabhome.db", texte)
        self.assertIn("FabHome", texte)
        self.assertIn("absente", texte)
        self.assertIn("relance la bascule", texte)
        self.assertEqual(journal, [])

    def test_bascule_refuse_base_source_non_copiable_et_relance(self):
        # Base reelle lisible par le preflight, mais refusee en copie directe
        # et copie conteneur vide : la bascule doit echouer clairement, pas
        # continuer avec un simple avertissement.
        module = bascule._charger_module_empreintes(self.config)

        def refus(*args, **kwargs):
            raise PermissionError(13, "Permission denied", str(args[0]))

        journal = []
        with mock.patch.object(
            module, "_copier_fichiers_lecture", side_effect=refus
        ), mock.patch.object(
            module, "_copier_arbre_par_conteneur", return_value=None
        ), mock.patch.object(
            bascule, "_charger_module_empreintes", return_value=module
        ):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner(journal),
                verifieur=self._verifieur_migration_basculer(),
            )
        self.assertFalse(resultat["ok"], resultat)
        self.assertEqual(resultat["etape"], "empreintes")
        texte = str(resultat.get("message") or "") + " " + str(
            resultat.get("detail") or ""
        )
        self.assertIn("fabhome.db", texte)
        self.assertIn("FabHome/data", texte)
        self.assertIn("copie par conteneur", texte)
        self.assertIn("Docker", texte)
        self.assertIn("relance la bascule", texte)
        # Les deux canaux sont remis dans leur etat d'avant (source relancee).
        commandes = [" ".join(c) for c in journal]
        self.assertTrue(
            any("fabsuite-ubuntu.sh start" in c for c in commandes), commandes
        )

    def test_relever_empreintes_force_le_dossier_travail_visible(self):
        vus = {}

        class Module:
            def relever(self, dossier, env_file, sources):
                vus["env"] = os.environ.get("FABSUITE_EMPLACEMENT_TEMPORAIRE")
                return {"bases": {}}

        with mock.patch.dict(
            os.environ, {"FABSUITE_EMPLACEMENT_TEMPORAIRE": "/tmp"}
        ):
            bascule._relever_empreintes(
                self.config, Module(), self.stable, self.config["env_source"]
            )
            # L'environnement precedent est restaure apres le releve.
            self.assertEqual(
                os.environ.get("FABSUITE_EMPLACEMENT_TEMPORAIRE"), "/tmp"
            )
        self.assertEqual(
            Path(vus["env"]).resolve(),
            Path(self.config["racine_etat"]).resolve(),
        )

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_bascule_bases_des_deux_canaux_lisibles_et_inscriptibles(self):
        config = dict(
            self.config,
            executeur_copie=_executeur_conteneur_local,
        )
        journal = []
        resultat = bascule.basculer(
            config,
            runner=self._runner(journal),
            verifieur=self._verifieur_migration_basculer(),
        )
        self.assertTrue(resultat["ok"], resultat)
        gid = os.getgid()
        for canal, dossier in (("source", self.stable), ("cible", self.beta)):
            for app, (rel, nom) in DATA_DIRS.items():
                chemin = os.path.join(dossier, rel, nom)
                with self.subTest(canal=canal, app=app):
                    dossier_info = os.stat(os.path.dirname(chemin))
                    self.assertEqual(dossier_info.st_mode & 0o777, 0o755)
                    self.assertEqual(dossier_info.st_gid, gid)
                    info = os.stat(chemin)
                    # Lisible par le groupe commun de l'operateur.
                    self.assertEqual(info.st_mode & 0o777, 0o640)
                    self.assertEqual(info.st_gid, gid)
                    self.assertTrue(os.access(chemin, os.R_OK))
                    # Proprietaire inchange : l'application peut toujours ecrire.
                    self.assertTrue(info.st_mode & 0o200)
                    self.assertEqual(
                        bascule.compteurs_tables(chemin).get("fiches"), 3
                    )
                    conn = sqlite3.connect(chemin)
                    try:
                        conn.execute(
                            "INSERT INTO fiches (nom) VALUES ('ecriture-conteneur')"
                        )
                        conn.execute(
                            "DELETE FROM fiches WHERE nom = 'ecriture-conteneur'"
                        )
                        conn.commit()
                    finally:
                        conn.close()
        # Le canal arrete (stable) reste recomptable par l'operateur.
        rel, nom = DATA_DIRS["fabhome"]
        self.assertEqual(
            bascule.compteurs_tables(os.path.join(self.stable, rel, nom)),
            {"fiches": 3},
        )

    @unittest.skipIf(os.name != "posix", "droits POSIX seulement")
    def test_rollback_fracasse_garde_les_bases_des_deux_canaux_lisibles(self):
        config = dict(
            self.config,
            executeur_copie=_executeur_conteneur_local,
        )

        def verifieur(_dossier, _env):
            # Simule les entrypoints qui remettent app:app et 0600.
            for dossier in (self.stable, self.beta):
                for rel, nom in DATA_DIRS.values():
                    os.chmod(os.path.join(dossier, rel, nom), 0o600)
            return {
                app: {"ok": False, "error": "application injoignable"}
                for app in bascule.APPS
            }

        journal = []
        resultat = bascule.basculer(
            config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        gid = os.getgid()
        for dossier in (self.stable, self.beta):
            for app, (rel, nom) in DATA_DIRS.items():
                chemin = os.path.join(dossier, rel, nom)
                with self.subTest(dossier=dossier, app=app):
                    info = os.stat(chemin)
                    self.assertEqual(info.st_mode & 0o777, 0o640)
                    self.assertEqual(info.st_gid, gid)

    def test_bascule_reussie_bases_cibles_du_conteneur_non_lisibles(self):
        # Apres demarrage, les conteneurs recreent leurs bases en uid 100 /
        # mode 600 : la verification hote echoue en PermissionError et doit
        # passer par la copie conteneur sans annuler la bascule.
        plans = []
        self.config["executeur_lecture"] = lambda plan: (
            plans.append(plan),
            _executeur_conteneur_local(plan),
        )

        def verifieur(_dossier, _env):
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
                os.chmod(chemin, 0o600)
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        reel = bascule._copier_fichiers_lecture_hote
        racine = os.path.abspath(self.beta) + os.sep

        def copie(db_path, cible):
            if os.path.abspath(os.fspath(db_path)).startswith(racine):
                raise PermissionError(13, "Permission denied", os.fspath(db_path))
            return reel(db_path, cible)

        journal = []
        with mock.patch.object(
            bascule, "_copier_fichiers_lecture_hote", side_effect=copie
        ):
            resultat = bascule.basculer(
                self.config, runner=self._runner(journal), verifieur=verifieur
            )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "beta")
        self.assertTrue(plans)
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.beta, rel, nom)
            with self.subTest(app=app):
                for suffixe in ("-wal", "-shm", "-journal"):
                    self.assertFalse(Path(str(chemin) + suffixe).exists())

    def test_bascule_conserve_les_outils_declares(self):
        outils = [
            {
                "id": "glitchtip",
                "label": "GlitchTip",
                "containers": ["glitchtip-web"],
                "port": 5800,
                "local_url": "http://127.0.0.1:5800",
                "health_url": "http://127.0.0.1:5800/_health/",
                "health_kind": "http",
            }
        ]
        Path(self.scripts, "outils.json").write_text(
            json.dumps(outils), encoding="utf-8"
        )

        def verifieur(_dossier, _env):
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

        journal = []
        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertTrue(resultat["ok"], resultat)
        fiche_path = self.root / "fabsuite-install-state.json"
        fiche = json.loads(fiche_path.read_text(encoding="utf-8"))
        self.assertEqual(fiche.get("outils"), outils)

    def test_bascule_laisse_bases_wal_ecrivables_apres_demarrage_cible(self):
        # Les applications passent leurs bases en WAL au demarrage : les
        # controles hote qui suivent ne doivent pas laisser de -wal/-shm a
        # l'operateur, sinon les ecritures des apps echouent en lecture seule.
        def verifieur(_dossier, _env):
            for app, (rel, nom) in DATA_DIRS.items():
                chemin = Path(self.beta, rel, nom)
                conn = sqlite3.connect(chemin)
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.commit()
                finally:
                    conn.close()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        journal = []
        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertTrue(resultat["ok"], resultat)
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.beta, rel, nom)
            with self.subTest(app=app):
                self.assertFalse(Path(str(chemin) + "-wal").exists())
                self.assertFalse(Path(str(chemin) + "-shm").exists())
                conn = sqlite3.connect(chemin)
                try:
                    conn.execute(
                        "INSERT INTO fiches (nom) VALUES (?)", (f"apres-{app}",)
                    )
                    conn.commit()
                finally:
                    conn.close()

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

    def test_structure_incompatible_refusee_avant_bascule_et_message_clair(self):
        # La stable (schéma 9) a renommé une colonne connue de la bêta :
        # l'ancienne version ne peut plus lire/écrire la base. Le contrôle
        # avant bascule refuse maintenant avant toute sauvegarde ou copie.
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
        self.assertEqual(resultat["etape"], "preflight")
        self.assertIn("FabHome", resultat["message"])
        self.assertIn("colonne", resultat["message"])
        self.assertIn("nom", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        self.assertFalse(Path(self.config["marqueur"]).exists())
        self.assertEqual(journal, [])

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

    def test_exception_structure_pendant_verification_declenche_rollback(self):
        journal = []
        with mock.patch.object(
            bascule,
            "structure_base",
            side_effect=sqlite3.OperationalError("unable to open database file"),
        ):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner(journal),
                verifieur=lambda _d, _e: {
                    app: {"ok": True, "version": "1"} for app in bascule.APPS
                },
            )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertIn("La bascule a été annulée", resultat["message"])
        self.assertIn("unable to open database file", resultat["message"])
        self.assertTrue(
            any("impossible" in e for e in resultat["errors"]), resultat["errors"]
        )
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite_beta.sh stop" in t for t in textes))
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))
        self.assertFalse(Path(self.config["marqueur"]).exists())

    def test_exception_compteurs_pendant_verification_declenche_rollback(self):
        original = bascule.compteurs_tables
        cible = os.path.abspath(self.beta) + os.sep

        def faux_compteurs(chemin, config=None, app=None):
            if os.path.abspath(chemin).startswith(cible):
                raise PermissionError("Permission denied")
            return original(chemin, config=config, app=app)

        journal = []
        with mock.patch.object(
            bascule, "compteurs_tables", side_effect=faux_compteurs
        ):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner(journal),
                verifieur=lambda _d, _e: {
                    app: {"ok": True, "version": "1"} for app in bascule.APPS
                },
            )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertIn("Permission denied", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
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

    def _config_beta_vers_stable(self):
        return dict(
            self.config,
            source="beta",
            cible="stable",
            dossier_source=self.beta,
            dossier_cible=self.stable,
            env_source={"FABSUITE_EXPOSITION": "local"},
            env_cible={"FABSUITE_EXPOSITION": "local"},
            env_source_path=self.env_beta,
            env_cible_path=self.env_stable,
        )

    def test_stable_arretee_demarree_pour_sauvegarde_puis_bascule(self):
        # Cas reel : la beta tourne, la stable est arretee. La sauvegarde
        # automatique de la stable exige ses conteneurs : la bascule la demarre
        # juste pour la sauvegarde, puis l'arrete avant la copie.
        # Les deux canaux ont les memes compteurs : le controle des donnees
        # autorise la copie beta -> stable (la cible n'est pas plus fournie).
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.stable, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["a"], 5, app)
        config = self._config_beta_vers_stable()
        config["etat_conteneurs"] = lambda _config, canal: canal == "beta"
        journal = []
        resultat = bascule.basculer(
            config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["canal"], "stable")
        textes = [" ".join(c) for c in journal]
        demarrages = [
            i for i, t in enumerate(textes) if "fabsuite-ubuntu.sh start" in t
        ]
        arrets = [
            i for i, t in enumerate(textes) if "fabsuite-ubuntu.sh stop" in t
        ]
        sauvegarde = next(
            i for i, t in enumerate(textes) if "fabsuite-ubuntu.sh backup" in t
        )
        self.assertEqual(len(demarrages), 2)
        self.assertLess(demarrages[0], sauvegarde)
        self.assertLess(sauvegarde, arrets[0])
        self.assertLess(arrets[0], demarrages[1])
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 1})
        marqueur = Path(config["marqueur"])
        self.assertEqual(marqueur.read_text(encoding="utf-8").strip(), "stable")

    def test_beta_cible_arretee_demarree_pour_sauvegarde(self):
        self.config["etat_conteneurs"] = lambda _config, canal: canal == "stable"
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertTrue(resultat["ok"], resultat)
        textes = [" ".join(c) for c in journal]
        demarrages = [
            i for i, t in enumerate(textes) if "fabsuite_beta.sh start" in t
        ]
        sauvegarde = next(
            i for i, t in enumerate(textes) if "fabsuite_beta.sh backup" in t
        )
        arrets = [
            i for i, t in enumerate(textes) if "fabsuite_beta.sh stop" in t
        ]
        self.assertEqual(len(demarrages), 2)
        self.assertEqual(len(arrets), 1)
        self.assertLess(demarrages[0], sauvegarde)
        self.assertLess(sauvegarde, arrets[0])
        self.assertLess(arrets[0], demarrages[1])

    def test_echec_demarrage_pour_sauvegarde_abandonne_sans_rien_modifier(self):
        self.config["etat_conteneurs"] = lambda _config, canal: canal != "stable"
        journal = []

        def runner(commande):
            journal.append(commande)
            if "fabsuite-ubuntu.sh start" in " ".join(commande):
                return 1, "moteur Docker injoignable"
            return 0, "ok"

        resultat = bascule.basculer(self.config, runner=runner)
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "sauvegarde")
        self.assertIn("n'a pas pu être faite", resultat["message"])
        self.assertIn("Rien n'a été modifié", resultat["message"])
        textes = [" ".join(c) for c in journal]
        self.assertFalse(any("backup" in t for t in textes))
        self.assertFalse(any("stop" in t for t in textes))
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})

    def test_echec_sauvegarde_apres_demarrage_arrete_la_version_demarree(self):
        self.config["etat_conteneurs"] = lambda _config, canal: canal != "beta"
        journal = []

        def runner(commande):
            journal.append(commande)
            if "fabsuite_beta.sh backup" in " ".join(commande):
                return 1, "echec sauvegarde"
            return 0, "ok"

        resultat = bascule.basculer(self.config, runner=runner)
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "sauvegarde")
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite_beta.sh start" in t for t in textes))
        self.assertTrue(any("fabsuite_beta.sh stop" in t for t in textes))
        # Rien n'a ete copie : la cible garde ses donnees d'avant.
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertFalse(Path(self.config["marqueur"]).exists())

    def test_fichiers_en_plus_dans_la_cible_signales_sans_annuler(self):
        source_uploads = Path(self.stable, "Fabtrack/docker-data/uploads")
        source_uploads.mkdir(parents=True, exist_ok=True)
        (source_uploads / "photo.png").write_bytes(b"source")
        (source_uploads / "album").mkdir(parents=True, exist_ok=True)
        (source_uploads / "album" / "photo.png").write_bytes(b"source")
        cible_uploads = Path(self.beta, "Fabtrack/docker-data/uploads")
        (cible_uploads / "album").mkdir(parents=True, exist_ok=True)
        (cible_uploads / "ancienne.png").write_bytes(b"cible")
        (cible_uploads / "album" / "ancienne-nichee.png").write_bytes(b"cible-nichee")
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=lambda _d, _e: {
                app: {"ok": True, "version": "1"} for app in bascule.APPS
            },
        )
        self.assertTrue(resultat["ok"], resultat)
        avertissements = resultat.get("avertissements") or []
        self.assertTrue(
            any(
                "FABTRACK_UPLOADS_PATH" in note and "ancienne.png" in note
                for note in avertissements
            ),
            avertissements,
        )
        self.assertIn("Remarque", resultat["message"])
        self.assertTrue(
            any("ancienne-nichee.png" in note for note in avertissements),
            avertissements,
        )
        self.assertEqual((cible_uploads / "photo.png").read_bytes(), b"source")
        self.assertEqual((cible_uploads / "album" / "photo.png").read_bytes(), b"source")
        self.assertEqual((cible_uploads / "ancienne.png").read_bytes(), b"cible")
        self.assertEqual(
            (cible_uploads / "album" / "ancienne-nichee.png").read_bytes(),
            b"cible-nichee",
        )

    def test_fichier_attendu_absent_apres_copie_annule_et_restaure(self):
        source_uploads = Path(self.stable, "Fabtrack/docker-data/uploads")
        source_uploads.mkdir(parents=True, exist_ok=True)
        (source_uploads / "photo.png").write_bytes(b"source")
        cible_uploads = Path(self.beta, "Fabtrack/docker-data/uploads")
        cible_uploads.mkdir(parents=True, exist_ok=True)
        (cible_uploads / "ancienne.png").write_bytes(b"cible")

        def verifieur(_dossier, _env):
            # Simule une perte : le fichier copie disparait de la cible.
            (cible_uploads / "photo.png").unlink()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        journal = []
        resultat = bascule.basculer(
            self.config, runner=self._runner(journal), verifieur=verifieur
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertTrue(
            any("absent" in e and "photo.png" in e for e in resultat["errors"]),
            resultat["errors"],
        )
        self.assertEqual((cible_uploads / "ancienne.png").read_bytes(), b"cible")
        self.assertFalse((cible_uploads / "photo.png").exists())
        self.assertTrue((source_uploads / "photo.png").is_file())
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))
        self.assertFalse(Path(self.config["marqueur"]).exists())


class ControlesPreflightTest(BasculeBase):
    """Premier lot de contrôles ajoutés au préflight de la bascule."""

    def test_secrets_vides_et_defauts_signales_sans_valeur(self):
        messages = bascule.controler_secrets_env(
            {
                "FLASK_SECRET_KEY": "",
                "ADMIN_PASSWORD": "1234",
                "KEYCLOAK_DB_PASSWORD": "keycloak",
                "FABSUITE_EXPOSITION": "local",
            },
            "stable.env",
        )
        self.assertEqual(len(messages), 3, messages)
        self.assertTrue(any("FLASK_SECRET_KEY" in m and "vide" in m for m in messages))
        self.assertTrue(any("ADMIN_PASSWORD" in m and "défaut" in m for m in messages))
        self.assertTrue(any("KEYCLOAK_DB_PASSWORD" in m for m in messages))
        self.assertFalse(any("1234" in m for m in messages))
        self.assertFalse(any("keycloak" in m.lower() and "KEYCLOAK_DB_PASSWORD" not in m for m in messages))

    def test_preflight_signale_secret_et_affiche_espace_disque_chiffre(self):
        Path(self.env_stable).write_text(
            "FABSUITE_EXPOSITION='local'\nFLASK_SECRET_KEY=\nADMIN_PASSWORD=1234\n",
            encoding="utf-8",
        )
        config = dict(
            self.config,
            env_source={
                "FABSUITE_EXPOSITION": "local",
                "FLASK_SECRET_KEY": "",
                "ADMIN_PASSWORD": "1234",
            },
        )
        etat = bascule.preflight(config)
        self.assertTrue(etat["ok"], etat)
        avertissements = " ".join(etat["avertissements"])
        self.assertIn("FLASK_SECRET_KEY est vide", avertissements)
        self.assertIn("ADMIN_PASSWORD utilise encore une valeur par défaut", avertissements)
        self.assertEqual(len(etat["changements"]["secrets"]), 2)
        espace = etat["changements"]["espace_disque"]
        self.assertGreater(espace["besoin_octets"], 0)
        self.assertTrue(espace["suffisant"])
        self.assertIn("à copier", espace["message"])
        self.assertIn("libres sur le serveur", espace["message"])

    def test_espace_disque_insuffisant_refuse_avec_les_chiffres(self):
        usage = mock.Mock(total=500 * 1024 * 1024, used=450 * 1024 * 1024, free=50 * 1024 * 1024)
        with mock.patch.object(bascule.shutil, "disk_usage", return_value=usage):
            etat = bascule.preflight(self.config)
        self.assertFalse(etat["ok"])
        erreur = " ".join(etat["errors"])
        self.assertIn("Espace disque", erreur)
        self.assertIn("à copier", erreur)
        self.assertIn("50,0 Mo libres", erreur)
        self.assertFalse(etat["changements"]["espace_disque"]["suffisant"])

    def test_droits_donnees_regle_dhcpcd_lxd(self):
        dossier = self.root / "droits"
        dossier.mkdir(mode=0o700)
        fichier = dossier / "base.db"
        fichier.write_bytes(b"x")
        os.chmod(dossier, 0o700)
        os.chmod(fichier, 0o600)
        self.assertEqual(bascule.MODE_DOSSIER_DONNEES_ATTENDU, 0o755)
        self.assertEqual(bascule.MODE_FICHIER_DONNEES_ATTENDU, 0o600)
        import grp
        import pwd
        proprietaire = f"{pwd.getpwuid(os.getuid()).pw_name}:{grp.getgrgid(os.getgid()).gr_name}"
        attendu = tuple(proprietaire.split(":"))
        resultat = bascule.controler_droits_donnees(
            dossier,
            proprietaire_attendu=attendu,
            mode_dossier=0o700,
            mode_fichier=0o600,
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["elements"], 1)
        resultat = bascule.controler_droits_donnees(
            dossier,
            proprietaire_attendu=attendu,
            mode_dossier=0o700,
            mode_fichier=0o640,
        )
        self.assertFalse(resultat["ok"])
        self.assertIn("600 au lieu de 640", " ".join(resultat["details"]))
        etat = bascule.preflight(self.config)
        self.assertTrue(
            any("dhcpcd:lxd" in m and "755 / 600" in m for m in etat["avertissements"]),
            etat["avertissements"],
        )
        # Un 0640 avec un groupe autre que celui de l'operateur reste refuse.
        os.chmod(fichier, 0o640)
        with mock.patch.object(bascule.os, "getgid", return_value=os.getgid() + 1):
            resultat = bascule.controler_droits_donnees(
                dossier,
                proprietaire_attendu=attendu,
                mode_dossier=0o700,
                mode_fichier=0o600,
                accepter_lecture_operateur=True,
            )
        self.assertFalse(resultat["ok"])
        self.assertIn("640 au lieu de 600", " ".join(resultat["details"]))

    def _conteneurs_complets(self, ports_source, ports_cible):
        conteneurs = []
        for app in bascule.APPS:
            conteneurs.append(
                {
                    "name": app,
                    "state": "running",
                    "ports": f"0.0.0.0:{ports_source[app]}->3000/tcp",
                }
            )
            conteneurs.append(
                {
                    "name": app + "-beta",
                    "state": "running",
                    "ports": f"0.0.0.0:{ports_cible[app]}->3000/tcp",
                }
            )
        return conteneurs

    def test_conteneurs_bien_presents_et_ports_bien_tenus(self):
        ports_source = bascule.modes.ports_apps({}, version="stable")
        ports_cible = bascule.modes.ports_apps({}, version="beta")
        config = dict(self.config, env_source={}, env_cible={})
        conteneurs = self._conteneurs_complets(ports_source, ports_cible)
        resultat = bascule.analyser_conteneurs_bascule(config, conteneurs)
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(resultat["errors"], [])
        self.assertEqual(resultat["warnings"], [])

    def test_conflit_de_ports_entre_canaux_refuse(self):
        config = dict(
            self.config,
            env_source={"FABHOME_PORT": "3001"},
            env_cible={"FABHOME_PORT": "3001"},
        )
        resultat = bascule.analyser_conteneurs_bascule(config, [])
        self.assertFalse(resultat["ok"])
        self.assertTrue(
            any("Conflit de ports" in e and "3001" in e and "FabHome" in e for e in resultat["errors"]),
            resultat["errors"],
        )

    def test_port_tenu_par_le_mauvais_conteneur_refuse(self):
        config = dict(
            self.config,
            env_source={},
            env_cible={},
        )
        conteneurs = [
            {"name": "intrus", "state": "running", "ports": "0.0.0.0:3001->3000/tcp"}
        ]
        resultat = bascule.analyser_conteneurs_bascule(config, conteneurs)
        self.assertFalse(resultat["ok"])
        self.assertTrue(
            any("tenu" in e and "intrus" in e and "fabhome" in e for e in resultat["errors"]),
            resultat["errors"],
        )

    def test_versions_images_incoherentes_refuse(self):
        ports_source = bascule.modes.ports_apps({}, version="stable")
        ports_cible = bascule.modes.ports_apps({}, version="beta")
        config = dict(self.config, env_source={}, env_cible={})
        conteneurs = self._conteneurs_complets(ports_source, ports_cible)
        versions_source = {app: "1.0.0" for app in bascule.APPS}
        resultat = bascule.analyser_versions_images(
            config,
            conteneurs,
            lambda _port, _app: ("2.0.0", ""),
            versions_source=versions_source,
            versions_cible=versions_source,
        )
        self.assertFalse(resultat["ok"])
        self.assertTrue(
            any("incohérente" in e and "2.0.0" in e and "1.0.0" in e for e in resultat["errors"]),
            resultat["errors"],
        )
        resultat_ok = bascule.analyser_versions_images(
            config,
            conteneurs,
            lambda _port, _app: ("1.0.0", ""),
            versions_source=versions_source,
            versions_cible=versions_source,
        )
        self.assertTrue(resultat_ok["ok"], resultat_ok)

    def test_docker_muet_avertit_sans_refuser(self):
        config = dict(self.config, conteneurs_bascule=None)
        with mock.patch.object(bascule, "_conteneurs_bascule", return_value=None):
            etat = bascule.preflight(config)
        self.assertTrue(etat["ok"], etat)
        self.assertTrue(
            any("Docker n'a pas répondu" in m for m in etat["avertissements"]),
            etat["avertissements"],
        )


class EmpreintesVerificationTest(BasculeBase):
    def _runner(self, journal):
        def runner(commande):
            journal.append(commande)
            return 0, "ok"
        return runner

    def test_empreintes_refusent_une_base_retrecie_de_facon_inattendue(self):
        avant = {
            "bases": {
                "FabHome/fabhome.db": {
                    "integrite": "ok",
                    "octets": 2_000_000,
                    "tables": {"fiches": {"lignes": 2, "colonnes": {"nom": "abc"}}},
                }
            }
        }
        apres = {
            "bases": {
                "FabHome/fabhome.db": {
                    "integrite": "ok",
                    "octets": 50_000,
                    "tables": {"fiches": {"lignes": 2, "colonnes": {"nom": "abc"}}},
                }
            }
        }
        erreurs, _avert = bascule.comparer_empreintes_bascule(avant, apres)
        self.assertTrue(
            any("rétréci de façon inattendue" in e and "FabHome/fabhome.db" in e for e in erreurs),
            erreurs,
        )

    def test_contenu_modifie_a_nombre_de_lignes_egal_annule_et_restaure(self):
        rel, nom = DATA_DIRS["fabhome"]

        def verifieur(_dossier, _env):
            conn = sqlite3.connect(Path(self.beta, rel, nom))
            try:
                conn.execute("UPDATE fiches SET nom = 'modifie' WHERE id = 1")
                conn.commit()
            finally:
                conn.close()
            return {app: {"ok": True, "version": "1"} for app in bascule.APPS}

        resultat = bascule.basculer(
            self.config, runner=self._runner([]), verifieur=verifieur
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verification")
        self.assertTrue(
            any("Empreintes" in e and "contenu modifié" in e for e in resultat["errors"]),
            resultat["errors"],
        )
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        conn = sqlite3.connect(Path(self.beta, rel, nom))
        try:
            valeurs = [r[0] for r in conn.execute("SELECT nom FROM fiches").fetchall()]
        finally:
            conn.close()
        self.assertEqual(valeurs, ["x"])
        self.assertFalse(Path(self.config["marqueur"]).exists())


class BasculeInterrompueTest(BasculeBase):
    def _runner(self, journal, code=0):
        def runner(commande):
            journal.append(commande)
            return code, "ok"
        return runner

    def _chemin_etat(self):
        return Path(self.config["racine_etat"]) / bascule.ETAT_BASCULE_NOM

    def _verifieur_ok(self):
        return lambda _d, _e: {
            app: {"ok": True, "version": "1"} for app in bascule.APPS
        }

    def test_etat_ecrit_pendant_bascule_et_efface_apres_succes(self):
        vus = []
        chemin = self._chemin_etat()

        def runner(commande):
            if chemin.exists():
                vus.append(json.loads(chemin.read_text(encoding="utf-8")))
            return 0, "ok"

        resultat = bascule.basculer(
            self.config, runner=runner, verifieur=self._verifieur_ok()
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(vus)
        self.assertIn("arret", [e.get("etape") for e in vus])
        self.assertFalse(chemin.exists())

    def test_verrou_bascule_occupe_refuse_sans_modifier(self):
        import fcntl

        racine = Path(self.config["racine_etat"])
        racine.mkdir(parents=True, exist_ok=True)
        verrou = open(racine / bascule.VERROU_BASCULE_NOM, "a+")
        fcntl.flock(verrou.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            resultat = bascule.basculer(
                self.config,
                runner=self._runner([]),
                verifieur=self._verifieur_ok(),
            )
        finally:
            fcntl.flock(verrou.fileno(), fcntl.LOCK_UN)
            verrou.close()
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "verrou")
        self.assertIn("déjà en cours", resultat["message"])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertFalse(self._chemin_etat().exists())

    def test_interruption_brutale_puis_reparer_restaure_et_relance_source(self):
        original = bascule.copier_donnees

        def copie_puis_coupe(config, rollback_dir):
            original(config, rollback_dir)
            raise KeyboardInterrupt("GUI ferme pendant la copie")

        with self.assertRaises(KeyboardInterrupt):
            with mock.patch.object(
                bascule, "copier_donnees", side_effect=copie_puis_coupe
            ):
                bascule.basculer(
                    self.config,
                    runner=self._runner([]),
                    verifieur=self._verifieur_ok(),
                )
        self.assertTrue(self._chemin_etat().is_file())
        # La cible a ete ecrasee avant la coupure : la reparation doit la
        # remettre dans son etat d'avant et relancer la source.
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 3})
        journal = []
        with mock.patch.object(bascule, "_nettoyer_conteneurs_bascule"):
            resultat = bascule.reparer(
                self.config, runner=self._runner(journal)
            )
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(resultat.get("repaired"))
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        self.assertFalse(self._chemin_etat().exists())
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite_beta.sh stop" in t for t in textes))
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))
        self.assertFalse(Path(self.config["marqueur"]).exists())

    def test_reparer_sans_etat_ne_fait_rien(self):
        journal = []
        resultat = bascule.reparer(self.config, runner=self._runner(journal))
        self.assertTrue(resultat["ok"], resultat)
        self.assertFalse(resultat.get("repaired"))
        self.assertEqual(journal, [])

    def test_reparer_si_marqueur_deja_cible_efface_seulement_etat(self):
        etat = {
            "source": "stable",
            "cible": "beta",
            "dossier_source": self.stable,
            "dossier_cible": self.beta,
            "scripts_dir": self.scripts,
            "marqueur": self.config["marqueur"],
            "fiche": "",
            "rollback_dir": str(self.root / "rollback"),
            "etape": "finalisation",
        }
        bascule._ecrire_etat_bascule(str(self._chemin_etat()), etat)
        Path(self.config["marqueur"]).write_text("beta\n", encoding="utf-8")
        journal = []
        resultat = bascule.reparer(self.config, runner=self._runner(journal))
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(resultat.get("repaired"))
        self.assertEqual(journal, [])
        self.assertFalse(self._chemin_etat().exists())

    def test_basculer_repare_un_etat_residuel_avant_de_continuer(self):
        etat = {
            "source": "stable",
            "cible": "beta",
            "dossier_source": self.stable,
            "dossier_cible": self.beta,
            "scripts_dir": self.scripts,
            "marqueur": self.config["marqueur"],
            "fiche": "",
            "rollback_dir": str(self.root / "rollback"),
            "etape": "copie",
        }
        bascule._ecrire_etat_bascule(str(self._chemin_etat()), etat)
        journal = []
        with mock.patch.object(bascule, "_nettoyer_conteneurs_bascule"):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner(journal),
                verifieur=self._verifieur_ok(),
            )
        self.assertTrue(resultat["ok"], resultat)
        textes = [" ".join(c) for c in journal]
        # La reparation a relance la source avant la nouvelle bascule.
        self.assertTrue(any("fabsuite-ubuntu.sh start" in t for t in textes))
        self.assertGreaterEqual(
            sum("fabsuite_beta.sh stop" in t for t in textes), 2
        )
        self.assertFalse(self._chemin_etat().exists())

    def test_etat_residuel_deja_sur_cible_ne_relance_pas_de_copie(self):
        etat = {
            "source": "stable",
            "cible": "beta",
            "dossier_source": self.stable,
            "dossier_cible": self.beta,
            "scripts_dir": self.scripts,
            "marqueur": self.config["marqueur"],
            "fiche": "",
            "rollback_dir": str(self.root / "rollback"),
            "etape": "finalisation",
        }
        bascule._ecrire_etat_bascule(str(self._chemin_etat()), etat)
        Path(self.config["marqueur"]).write_text("beta\n", encoding="utf-8")
        db = Path(self.beta, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("INSERT INTO fiches (nom) VALUES ('recente')")
            conn.commit()
        finally:
            conn.close()
        journal = []
        resultat = bascule.basculer(
            self.config,
            runner=self._runner(journal),
            verifieur=self._verifieur_ok(),
        )
        self.assertTrue(resultat["ok"], resultat)
        self.assertTrue(resultat.get("repaired"))
        self.assertEqual(journal, [])
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 2})
        self.assertFalse(self._chemin_etat().exists())

    def test_interruption_beta_vers_stable_restaure_la_stable(self):
        # La beta source a plus de lignes que la stable cible (5 contre 3) :
        # le controle des donnees autorise le passage beta -> stable.
        for app, (rel, nom) in DATA_DIRS.items():
            chemin = Path(self.beta, rel, nom)
            if chemin.exists():
                chemin.unlink()
            _creer_base(chemin, ["x", "y", "z", "u", "v"], 7, app)
        config = dict(
            self.config,
            source="beta",
            cible="stable",
            dossier_source=self.beta,
            dossier_cible=self.stable,
            env_source={"FABSUITE_EXPOSITION": "local"},
            env_cible={"FABSUITE_EXPOSITION": "local"},
            env_source_path=self.env_beta,
            env_cible_path=self.env_stable,
        )
        original = bascule.copier_donnees

        def copie_puis_coupe(cfg, rollback_dir):
            original(cfg, rollback_dir)
            raise KeyboardInterrupt("GUI ferme pendant la copie")

        with self.assertRaises(KeyboardInterrupt):
            with mock.patch.object(
                bascule, "copier_donnees", side_effect=copie_puis_coupe
            ):
                bascule.basculer(
                    config,
                    runner=self._runner([]),
                    verifieur=self._verifieur_ok(),
                )
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 5})
        journal = []
        with mock.patch.object(bascule, "_nettoyer_conteneurs_bascule"):
            resultat = bascule.reparer(config, runner=self._runner(journal))
        self.assertTrue(resultat["ok"], resultat)
        self.assertEqual(self._compteurs(self.stable, "fabhome"), {"fiches": 3})
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 5})
        textes = [" ".join(c) for c in journal]
        self.assertTrue(any("fabsuite-ubuntu.sh stop" in t for t in textes))
        self.assertTrue(any("fabsuite_beta.sh start" in t for t in textes))
        self.assertFalse(self._chemin_etat().exists())

    def test_echec_copie_nettrie_avant_de_restaurer(self):
        ordre = []
        with mock.patch.object(
            bascule, "copier_donnees", side_effect=RuntimeError("copie bloquee")
        ), mock.patch.object(
            bascule,
            "_nettoyer_conteneurs_bascule",
            side_effect=lambda _cfg: ordre.append("nettoyage"),
        ), mock.patch.object(
            bascule,
            "restaurer_cible",
            side_effect=lambda _cfg, _rb: ordre.append("restauration"),
        ):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner([]),
                verifieur=self._verifieur_ok(),
            )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "copie")
        self.assertEqual(ordre, ["nettoyage", "restauration"])

    def test_reparer_garde_etat_si_arret_cible_echoue(self):
        etat = {
            "source": "stable",
            "cible": "beta",
            "dossier_source": self.stable,
            "dossier_cible": self.beta,
            "scripts_dir": self.scripts,
            "marqueur": self.config["marqueur"],
            "fiche": "",
            "rollback_dir": str(self.root / "rollback"),
            "etape": "copie",
        }
        bascule._ecrire_etat_bascule(str(self._chemin_etat()), etat)
        resultat = bascule.reparer(
            self.config, runner=lambda _c: (1, "docker indisponible")
        )
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["etape"], "reparer")
        self.assertTrue(self._chemin_etat().is_file())

    def test_sauvegarde_cible_incomplete_non_restauree(self):
        rollback = str(self.root / "rollback")
        bascule.copier_donnees(self.config, rollback)
        self.assertTrue(
            Path(rollback, "FABHOME_DATA_PATH.ok").is_file()
        )
        # Une sauvegarde sans marqueur de fin (interrompue) ne doit jamais
        # ecraser la cible lors d'un retour arriere.
        Path(rollback, "FABHOME_DATA_PATH.ok").unlink()
        db = Path(self.beta, "FabHome/data/fabhome.db")
        conn = sqlite3.connect(db)
        try:
            conn.execute("DELETE FROM fiches")
            conn.execute("INSERT INTO fiches (nom) VALUES ('apres')")
            conn.commit()
        finally:
            conn.close()
        bascule.restaurer_cible(self.config, rollback)
        self.assertEqual(self._compteurs(self.beta, "fabhome"), {"fiches": 1})
        conn = sqlite3.connect(db)
        try:
            nom = conn.execute("SELECT nom FROM fiches").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(nom, "apres")

    def test_marqueur_de_progression_emis_pendant_bascule(self):
        import io
        from contextlib import redirect_stdout

        flux = io.StringIO()
        with redirect_stdout(flux):
            resultat = bascule.basculer(
                self.config,
                runner=self._runner([]),
                verifieur=self._verifieur_ok(),
            )
        self.assertTrue(resultat["ok"], resultat)
        sortie = flux.getvalue()
        self.assertIn("[bascule] progression: 55|copie|", sortie)
        self.assertIn("[bascule] progression: 95|finalisation|", sortie)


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
