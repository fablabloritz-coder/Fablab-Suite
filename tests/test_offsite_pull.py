"""Tests de la copie hors-site tiree par le poste (P44).

Ce que ces tests prouvent, sans serveur ni poste Windows :

- le dernier snapshot VALIDE est choisi, jamais un snapshot invalide ni un
  dossier de ``invalides/`` ;
- la copie telechargee est recontrolee (taille et SHA-256) ;
- la conservation locale garde 7 copies et ne supprime jamais la plus recente,
  ni un fichier qu'elle n'a pas cree ;
- un dossier absent, un fichier ou un disque plein donnent un message clair ;
- une connexion SSH impossible sort proprement (code 3, aucun traceback) ;
- l'etat du voyant se lit sans aucune connexion SSH.

Le transport paramiko n'est jamais utilise : un faux SFTP lit un dossier
temporaire. C'est la limite de ces tests, elle est documentee dans la session.
"""

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fabsuite_offsite as offsite

if "eel" not in sys.modules:
    eel_stub = types.ModuleType("eel")
    eel_stub.expose = lambda fonction: fonction
    sys.modules["eel"] = eel_stub
if "paramiko" not in sys.modules:
    sys.modules["paramiko"] = types.ModuleType("paramiko")

import fabsuite_ssh_gui


def _sha256(donnees):
    return hashlib.sha256(donnees).hexdigest()


def ecrire_snapshot(
    racine,
    nom,
    *,
    archives=None,
    status="ok",
    marqueur_altere=False,
    archive_alteree=False,
):
    """Fabrique un vrai dossier de snapshot (manifeste + marqueur + archives)."""
    dossier = Path(racine) / nom
    dossier.mkdir(parents=True)
    sources = []
    for nom_archive, contenu in (archives or {"Fabtrack-data.tgz": b"archive"}).items():
        chemin = dossier / nom_archive
        chemin.write_bytes(contenu)
        sources.append(
            {
                "app": "Fabtrack",
                "role": "data",
                "path": "/srv/fablab-suite/Fabtrack/docker-data/data",
                "exists": True,
                "archive": nom_archive,
                "sha256": _sha256(contenu),
                "archive_bytes": len(contenu),
            }
        )
    manifeste = {
        "format": 3,
        "snapshot": nom,
        "created_at": "2026-12-07T21:12:38+01:00",
        "hostname": "servlefchr",
        "status": status,
        "sources": sources,
        "errors": [],
        "warnings": [],
    }
    chemin_manifeste = dossier / "manifest.json"
    chemin_manifeste.write_text(json.dumps(manifeste), encoding="utf-8")
    empreinte = _sha256(chemin_manifeste.read_bytes())
    if marqueur_altere:
        empreinte = "0" * 64
    (dossier / "snapshot.ok").write_text(
        f"snapshot={nom}\nmanifest_sha256={empreinte}\n", encoding="utf-8"
    )
    if archive_alteree:
        premier = next(iter((archives or {"Fabtrack-data.tgz": b"archive"})))
        avec = bytearray((dossier / premier).read_bytes())
        avec[-1] = (avec[-1] + 1) % 256
        (dossier / premier).write_bytes(bytes(avec))
    return dossier


def reecrire_manifeste(dossier, muter):
    """Modifie un manifeste puis remet le marqueur coherent (serveur reel)."""
    dossier = Path(dossier)
    chemin = dossier / "manifest.json"
    manifeste = json.loads(chemin.read_text(encoding="utf-8"))
    muter(manifeste)
    chemin.write_text(json.dumps(manifeste), encoding="utf-8")
    (dossier / "snapshot.ok").write_text(
        f"snapshot={dossier.name}\n"
        f"manifest_sha256={_sha256(chemin.read_bytes())}\n",
        encoding="utf-8",
    )


def lecteurs(racine):
    racine = Path(racine)

    def lire(nom, fichier):
        chemin = racine / nom / fichier
        return chemin.read_bytes() if chemin.is_file() else None

    return (
        lambda nom: lire(nom, "manifest.json"),
        lambda nom: lire(nom, "snapshot.ok"),
    )


class FauxSFTP:
    """SFTP minimal adosse a un dossier local (lecture seule)."""

    def __init__(self, racine):
        self.racine = Path(racine)
        self.gets = []
        self.ferme = False

    def listdir_attr(self, chemin):
        base = Path(chemin)
        return [
            types.SimpleNamespace(
                filename=entree.name, st_mode=entree.stat().st_mode
            )
            for entree in base.iterdir()
        ]

    def open(self, chemin, mode="rb"):
        return Path(chemin).open("rb")

    def get(self, distant, local):
        self.gets.append((distant, local))
        shutil.copyfile(distant, local)

    def close(self):
        self.ferme = True


class FauxClient:
    def __init__(self, sftp):
        self.sftp = sftp

    def open_sftp(self):
        return self.sftp


class BaseOffsiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fabsuite-offsite-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.backend = fabsuite_ssh_gui.FabSuiteBackend()
        self.backend.state["remote_dir"] = "/opt/fabsuite"
        self.backend.state["repo_url"] = fabsuite_ssh_gui.DEFAULT_MONOREPO_URL
        self.alertes = []
        self.backend._log = lambda message: None
        self.backend._show_alert = lambda titre, message: self.alertes.append(
            (titre, message)
        )
        self.backend._request_front_refresh = lambda fonction: None
        self.backend._offsite_config_path = lambda: self.tmp / "config.json"
        self.backend._offsite_state_path = lambda: self.tmp / "etat.json"
        self.backend._offsite_windows = lambda: False


class FraicheurTest(unittest.TestCase):
    def test_bornes_sept_et_trente_jours(self):
        reference = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)

        def date(jours):
            return (reference - timedelta(days=jours)).isoformat()

        attentions = {
            0: "ok",
            6: "ok",
            7: "attention",
            29: "attention",
            30: "blocked",
            45: "blocked",
        }
        for jours, attendu in attentions.items():
            with self.subTest(jours=jours):
                self.assertEqual(
                    offsite.fraicheur(date(jours), maintenant=reference)["state"],
                    attendu,
                )

    def test_sans_copie_est_rouge(self):
        voyant = offsite.fraicheur("")
        self.assertEqual(voyant["state"], "blocked")
        self.assertIsNone(voyant["jours"])

    def test_age_seconds_et_snapshot_conserves(self):
        reference = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        voyant = offsite.fraicheur(
            (reference - timedelta(days=3, hours=2)).isoformat(),
            maintenant=reference,
            snapshot="suite-2026-12-05-100000",
        )
        self.assertEqual(voyant["jours"], 3)
        self.assertEqual(voyant["snapshot"], "suite-2026-12-05-100000")
        self.assertEqual(voyant["state"], "ok")


class ChoixSnapshotTest(BaseOffsiteTest):
    def test_dernier_snapshot_valide_choisi(self):
        ecrire_snapshot(self.tmp, "suite-2026-12-07-211238")
        ecrire_snapshot(self.tmp, "suite-2026-12-05-154848")
        manifeste, marqueur = lecteurs(self.tmp)
        snapshot = offsite.choisir_snapshot(
            ["suite-2026-12-07-211238", "suite-2026-12-05-154848"],
            manifeste,
            marqueur,
        )
        self.assertEqual(snapshot["name"], "suite-2026-12-07-211238")

    def test_snapshot_invalide_ignore_au_profit_du_precedent(self):
        ecrire_snapshot(
            self.tmp, "suite-2026-12-07-211238", marqueur_altere=True
        )
        ecrire_snapshot(self.tmp, "suite-2026-12-05-154848")
        manifeste, marqueur = lecteurs(self.tmp)
        snapshot = offsite.choisir_snapshot(
            ["suite-2026-12-07-211238", "suite-2026-12-05-154848"],
            manifeste,
            marqueur,
        )
        self.assertEqual(snapshot["name"], "suite-2026-12-05-154848")

    def test_dossier_invalides_jamais_choisi(self):
        racine = self.tmp / "invalides"
        ecrire_snapshot(racine, "suite-2026-12-07-211238")
        manifeste, marqueur = lecteurs(racine)
        self.assertIsNone(
            offsite.choisir_snapshot(["invalides"], manifeste, marqueur)
        )

    def test_nom_archive_hors_dossier_refuse(self):
        for mauvais in (
            "../evade.tgz",
            "sous/archive.tgz",
            "C:\\Users\\steven\\evade.tgz",
            "manifest.json",
            "snapshot.ok",
        ):
            with self.subTest(nom=mauvais):
                racine = self.tmp / mauvais.replace("/", "_").replace("\\", "_")
                dossier = ecrire_snapshot(racine, "suite-2026-12-07-211238")
                reecrire_manifeste(
                    dossier,
                    lambda manifeste: manifeste["sources"][0].update(
                        {"archive": mauvais}
                    ),
                )
                manifeste, marqueur = lecteurs(racine)
                self.assertIsNone(
                    offsite.choisir_snapshot(
                        ["suite-2026-12-07-211238"], manifeste, marqueur
                    )
                )

    def test_archive_alteree_apres_marqueur_est_refusee_par_la_copie(self):
        dossier = ecrire_snapshot(
            self.tmp, "suite-2026-12-07-211238", archive_alteree=True
        )
        manifeste, marqueur = lecteurs(self.tmp)
        snapshot = offsite.choisir_snapshot(
            ["suite-2026-12-07-211238"], manifeste, marqueur
        )
        self.assertIsNotNone(snapshot)
        with self.assertRaises(offsite.OffsiteError) as capture:
            offsite.verifier_copie(snapshot, dossier)
        self.assertIn("altérée", str(capture.exception))


class CopieControleTest(BaseOffsiteTest):
    def test_copie_correcte_acceptee(self):
        dossier = ecrire_snapshot(
            self.tmp, "suite-2026-12-07-211238", archives={"a.tgz": b"abc"}
        )
        manifeste, marqueur = lecteurs(self.tmp)
        snapshot = offsite.choisir_snapshot(
            ["suite-2026-12-07-211238"], manifeste, marqueur
        )
        resultat = offsite.verifier_copie(snapshot, dossier)
        self.assertEqual(resultat["files"], 3)
        self.assertEqual(
            resultat["bytes"],
            len(b"abc") + (dossier / "manifest.json").stat().st_size,
        )


class DestinationTest(BaseOffsiteTest):
    def test_dossier_absent_message_clair(self):
        with self.assertRaises(offsite.OffsiteError) as capture:
            offsite.verifier_destination(self.tmp / "absent")
        self.assertIn("n'existe pas", str(capture.exception))
        self.assertIn("Branche le disque USB", str(capture.exception))

    def test_fichier_au_lieu_d_un_dossier(self):
        fichier = self.tmp / "note.txt"
        fichier.write_text("x", encoding="utf-8")
        with self.assertRaises(offsite.OffsiteError) as capture:
            offsite.verifier_destination(fichier)
        self.assertIn("n'est pas un dossier", str(capture.exception))

    @unittest.skipIf(
        hasattr(os, "geteuid") and os.geteuid() == 0,
        "root ignore les droits en lecture seule",
    )
    def test_dossier_non_inscriptible(self):
        dossier = self.tmp / "protege"
        dossier.mkdir()
        dossier.chmod(0o500)
        self.addCleanup(dossier.chmod, 0o700)
        with self.assertRaises(offsite.OffsiteError) as capture:
            offsite.verifier_destination(dossier)
        self.assertIn("n'est pas inscriptible", str(capture.exception))

    def test_disque_plein(self):
        dossier = self.tmp / "plein"
        dossier.mkdir()
        usage = types.SimpleNamespace(total=1000, used=900, free=100)
        with mock.patch(
            "fabsuite_offsite.shutil.disk_usage", return_value=usage
        ):
            with self.assertRaises(offsite.OffsiteError) as capture:
                offsite.verifier_destination(dossier, 10 * 1024 * 1024)
        self.assertIn("pas assez de place", str(capture.exception))


class ConservationTest(BaseOffsiteTest):
    def _copies(self, nombre):
        dossier = self.tmp / offsite.DOSSIER_COPIES
        dossier.mkdir()
        for index in range(1, nombre + 1):
            (dossier / f"suite-2026-01-{index:02d}-000000").mkdir()
        return dossier

    def test_garde_sept_copies_et_jamais_la_plus_recente(self):
        dossier = self._copies(9)
        supprimees = offsite.appliquer_retention(dossier, 7)
        restantes = sorted(entree.name for entree in dossier.iterdir())
        self.assertEqual(len(restantes), 7)
        self.assertEqual(len(supprimees), 2)
        self.assertIn("suite-2026-01-09-000000", restantes)
        self.assertNotIn("suite-2026-01-01-000000", restantes)

    def test_la_copie_protegee_n_est_jamais_supprimee(self):
        dossier = self._copies(9)
        offsite.appliquer_retention(
            dossier, 7, proteger="suite-2026-01-01-000000"
        )
        self.assertTrue((dossier / "suite-2026-01-01-000000").is_dir())
        self.assertEqual(len(list(dossier.iterdir())), 8)

    def test_fichiers_etrangers_intacts(self):
        dossier = self._copies(8)
        (dossier / "Documents").mkdir()
        (dossier / "notes.txt").write_text("a garder", encoding="utf-8")
        offsite.appliquer_retention(dossier, 7)
        self.assertTrue((dossier / "Documents").is_dir())
        self.assertTrue((dossier / "notes.txt").is_file())
        self.assertEqual(
            len([entree for entree in dossier.iterdir() if entree.is_dir()]),
            8,
        )

    def test_supprimer_copie_refuse_un_nom_etranger(self):
        dossier = self._copies(2)
        self.assertFalse(offsite.supprimer_copie(dossier, "Documents"))
        self.assertTrue((dossier / "suite-2026-01-01-000000").is_dir())


class EtatLocalTest(BaseOffsiteTest):
    def test_etat_lu_sans_connexion_ssh(self):
        self.backend.client = None
        ecrire_snapshot(self.tmp / "serveur", "suite-2026-12-07-211238")
        destination = self.tmp / "destination"
        destination.mkdir()
        offsite.ecrire_json(
            self.tmp / "config.json", {"dest_dir": str(destination)}
        )
        maintenant = datetime.now().astimezone()
        offsite.ecrire_etat(
            self.tmp / "etat.json",
            {
                "ok": True,
                "at": (maintenant - timedelta(days=3)).isoformat(
                    timespec="seconds"
                ),
                "snapshot": "suite-2026-12-05-100000",
            },
        )
        etat = self.backend.offsite_status()
        self.assertEqual(etat["dest"], str(destination))
        self.assertEqual(etat["freshness"]["state"], "ok")
        self.assertEqual(etat["snapshot"], "suite-2026-12-05-100000")
        self.assertNotIn("task", etat)
        self.assertFalse(self.backend.offsite_task_status()["available"])

    def test_echec_recent_rend_le_voyant_jaune(self):
        destination = self.tmp / "destination"
        destination.mkdir()
        offsite.ecrire_json(
            self.tmp / "config.json", {"dest_dir": str(destination)}
        )
        maintenant = datetime.now().astimezone()
        offsite.ecrire_etat(
            self.tmp / "etat.json",
            {
                "ok": True,
                "at": (maintenant - timedelta(days=1)).isoformat(
                    timespec="seconds"
                ),
                "snapshot": "suite-2026-12-05-100000",
                "last_attempt": maintenant.isoformat(timespec="seconds"),
                "last_error": "Connexion au serveur impossible.",
            },
        )
        etat = self.backend.offsite_status()
        self.assertEqual(etat["freshness"]["state"], "attention")
        self.assertTrue(etat["freshness"].get("echec"))

    def test_fichier_etat_illisible_ne_leve_pas(self):
        self.backend._offsite_state_path = lambda: self.tmp / "absent.json"
        etat = self.backend.offsite_status()
        self.assertEqual(etat["freshness"]["state"], "blocked")
        self.assertFalse(etat["last_ok"])


class MessageTacheOffsiteTest(BaseOffsiteTest):
    """Affichage de l'etat de la tache planifiee : texte clair, sans code brut."""

    def _etat(self, donnees):
        self.backend._offsite_windows = lambda: True
        self.backend._offsite_commande = lambda args, timeout=60: (
            0,
            json.dumps(donnees),
        )
        return self.backend._offsite_task_state()

    def test_jamais_executee_date_zero_et_code_267011(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "11/30/1999 00:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 267011,
        })
        message = etat["message"]
        self.assertEqual(
            message,
            "Copie automatique : Prête — jamais exécutée pour l'instant, "
            "prochaine exécution 31/12/2026 05:00.",
        )
        self.assertEqual(etat["niveau"], "ok")
        self.assertEqual(etat["next_label"], "31/12/2026 05:00")
        for brut in ("Ready", "1999", "11/30", "267011"):
            self.assertNotIn(brut, message)

    def test_date_zero_suffit_pour_jamais_executee(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "11/30/1999 00:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 0,
        })
        self.assertIn("jamais exécutée pour l'instant", etat["message"])
        self.assertNotIn("1999", etat["message"])
        self.assertNotIn("réussie", etat["message"])

    def test_date_zero_avec_vrai_code_erreur_garde_le_code(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "1999-11-30T00:00:00",
            "next": "2026-12-31T05:00:00",
            "result": 1,
        })
        self.assertIn("jamais exécutée pour l'instant : a échoué (code 1)", etat["message"])
        self.assertEqual(etat["niveau"], "erreur")

    def test_reussie_date_a_la_francaise(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "12/30/2026 05:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 0,
        })
        self.assertEqual(
            etat["message"],
            "Copie automatique : Prête — dernière exécution 30/12/2026 05:00 "
            "(réussie), prochaine exécution 31/12/2026 05:00.",
        )
        self.assertEqual(etat["niveau"], "ok")
        self.assertNotIn("résultat 0", etat["message"])

    def test_echec_garde_le_code_entre_parentheses(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "12/30/2026 05:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 1,
        })
        self.assertIn("a échoué (code 1)", etat["message"])
        self.assertEqual(etat["niveau"], "erreur")
        self.assertNotIn("résultat 1", etat["message"])

    def test_code_inconnu_jamais_seul(self):
        etat = self._etat({
            "installed": True,
            "state": "Ready",
            "last": "12/30/2026 05:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 42,
        })
        self.assertIn("a échoué (code 42)", etat["message"])
        self.assertEqual(etat["niveau"], "erreur")

    def test_statuts_traduits_et_codes_en_cours_arretee(self):
        en_cours = self._etat({
            "installed": True,
            "state": "Running",
            "last": "12/30/2026 05:00:00",
            "next": "12/31/2026 05:00:00",
            "result": 267009,
        })
        self.assertIn("Copie automatique : En cours", en_cours["message"])
        self.assertIn("(en cours)", en_cours["message"])
        self.assertEqual(en_cours["niveau"], "ok")

        arretee = self._etat({
            "installed": True,
            "state": "Disabled",
            "last": "12/30/2026 05:00:00",
            "next": "",
            "result": 267014,
        })
        self.assertIn("Copie automatique : Désactivée", arretee["message"])
        self.assertIn("(arrêtée)", arretee["message"])
        self.assertIn("prochaine exécution inconnue", arretee["message"])
        self.assertEqual(arretee["niveau"], "attention")

    def test_lecture_etat_demande_des_dates_iso_invariantes(self):
        self.backend._offsite_windows = lambda: True
        captures = {}

        def fausse(args, timeout=60):
            captures["args"] = list(args)
            return 0, '{"installed": false}'

        self.backend._offsite_commande = fausse
        self.backend._offsite_task_state()
        script = captures["args"][-1]
        self.assertIn("yyyy-MM-ddTHH:mm:ss", script)
        self.assertIn("InvariantCulture", script)

    def test_champs_absents_ne_plantent_pas(self):
        etat = self._etat({"installed": True})
        self.assertTrue(etat["available"])
        self.assertIn("Copie automatique : Inconnue", etat["message"])
        self.assertIn("inconnue", etat["message"])
        self.assertNotIn("None", etat["message"])
        self.assertNotIn("undefined", etat["message"])

    def test_tache_absente_et_sortie_illisible(self):
        self.backend._offsite_windows = lambda: True
        self.backend._offsite_commande = lambda args, timeout=60: (
            0,
            '{"installed": false}',
        )
        absente = self.backend._offsite_task_state()
        self.assertFalse(absente["installed"])
        self.assertIn("inactive", absente["message"])

        self.backend._offsite_commande = lambda args, timeout=60: (0, "sortie illisible")
        illisible = self.backend._offsite_task_state()
        self.assertFalse(illisible["available"])
        self.assertIn("Copie automatique :", illisible["message"])

        self.backend._offsite_commande = lambda args, timeout=60: (
            1,
            "Windows a echoue",
        )
        vide = self.backend._offsite_task_state()
        self.assertFalse(vide["available"])
        self.assertIn("Copie automatique :", vide["message"])

    def test_dates_francaises_iso_et_zero(self):
        self.assertEqual(
            fabsuite_ssh_gui._offsite_date_lisible("31/12/2026 05:00:00"),
            "31/12/2026 05:00",
        )
        self.assertEqual(
            fabsuite_ssh_gui._offsite_date_lisible("2026-12-31T05:00:00"),
            "31/12/2026 05:00",
        )
        self.assertEqual(
            fabsuite_ssh_gui._offsite_date_lisible("2026-12-31T05:00:00+01:00"),
            "31/12/2026 05:00",
        )
        self.assertEqual(
            fabsuite_ssh_gui._offsite_date_lisible("11/30/1999 00:00:00"), ""
        )
        self.assertEqual(
            fabsuite_ssh_gui._offsite_date_lisible("1999-11-30T00:00:00"), ""
        )

    def test_resultat_en_chaine_et_etat_inconnu(self):
        etat = self._etat({
            "installed": True,
            "state": "Bizarre",
            "last": "2026-12-30T05:00:00",
            "next": "2026-12-31T05:00:00",
            "result": "267011",
        })
        self.assertIn("Copie automatique : Inconnue", etat["message"])
        self.assertIn("jamais exécutée pour l'instant", etat["message"])
        self.assertNotIn("Bizarre", etat["message"])
        hexa = fabsuite_ssh_gui._offsite_resultat_libelle("0x41303")
        self.assertEqual(hexa, ("jamais exécutée pour l'instant", "ok"))


class CopieCompleteTest(BaseOffsiteTest):
    def setUp(self):
        super().setUp()
        self.racine = self.tmp / "serveur"
        self.racine.mkdir()
        self.destination = self.tmp / "destination"
        self.destination.mkdir()
        self.backend._require_connection = lambda: None
        self.backend._remote_backup_root = lambda: str(self.racine)

    def _brancher(self):
        sftp = FauxSFTP(self.racine)
        self.backend.client = FauxClient(sftp)
        return sftp

    def _empreinte_serveur(self):
        digest = hashlib.sha256()
        for chemin in sorted(self.racine.rglob("*")):
            if chemin.is_file():
                digest.update(chemin.name.encode("utf-8"))
                digest.update(chemin.read_bytes())
        return digest.hexdigest()

    def test_telecharge_verifie_conserve_et_ne_touche_pas_au_serveur(self):
        ecrire_snapshot(self.racine, "suite-2026-12-07-211238")
        ecrire_snapshot(self.racine, "suite-2026-12-05-154848")
        avant = self._empreinte_serveur()
        copies = self.destination / offsite.DOSSIER_COPIES
        copies.mkdir()
        for index in range(1, 9):
            (copies / f"suite-2026-01-{index:02d}-000000").mkdir()

        sftp = self._brancher()
        resultat = self.backend._pull_backup_run(self.destination)

        self.assertEqual(resultat["snapshot"], "suite-2026-12-07-211238")
        self.assertFalse(resultat["reused"])
        self.assertTrue(
            (copies / "suite-2026-12-07-211238" / "manifest.json").is_file()
        )
        self.assertEqual(len(sftp.gets), 3)  # manifeste, marqueur, archive
        restantes = sorted(entree.name for entree in copies.iterdir())
        self.assertEqual(len(restantes), 7)
        self.assertIn("suite-2026-12-07-211238", restantes)
        self.assertTrue(sftp.ferme)
        self.assertEqual(self._empreinte_serveur(), avant)

        etat = offsite.lire_etat(self.tmp / "etat.json")
        self.assertTrue(etat["ok"])
        self.assertEqual(etat["snapshot"], "suite-2026-12-07-211238")
        self.assertEqual(etat["verified"], "sha256")

        # Deuxieme passage : la copie est deja intacte, rien n'est retelecharge.
        sftp2 = self._brancher()
        resultat2 = self.backend._pull_backup_run(self.destination)
        self.assertTrue(resultat2["reused"])
        self.assertEqual(sftp2.gets, [])

    def test_nettoie_un_restant_partiel(self):
        ecrire_snapshot(self.racine, "suite-2026-12-07-211238")
        copies = self.destination / offsite.DOSSIER_COPIES
        copies.mkdir()
        reste = copies / ".suite-2026-12-07-211238.partiel-999"
        reste.mkdir()
        (reste / "manifest.json").write_text("{}", encoding="utf-8")
        self._brancher()
        self.backend._pull_backup_run(self.destination)
        self.assertFalse(reste.exists())

    def test_racine_lue_dans_le_rapport_sans_pathlib(self):
        del self.backend._remote_backup_root  # rend la vraie methode du backend
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        sortie = (
            "[report] racine: /home/steven/backup-fabsuite\n"
            "[report] dernier valide: /home/steven/backup-fabsuite/"
            "suite-2026-12-07-211238\n"
        )
        self.backend._exec_remote_capture = (
            lambda commande, timeout_sec=60: (0, sortie)
        )
        self.assertEqual(
            self.backend._remote_backup_root(), "/home/steven/backup-fabsuite"
        )

    def test_racine_repli_sur_le_parent_du_dernier_valide(self):
        del self.backend._remote_backup_root
        self.backend._resolve_remote_dir = lambda: "/opt/fabsuite"
        self.backend._exec_remote_capture = lambda commande, timeout_sec=60: (
            0,
            "[report] dernier valide: /home/steven/backup-fabsuite/"
            "suite-2026-12-07-211238\n",
        )
        self.assertEqual(
            self.backend._remote_backup_root(), "/home/steven/backup-fabsuite"
        )
        # Le chemin distant reste du texte POSIX, meme sous Windows.
        self.assertEqual(
            fabsuite_ssh_gui._dossier_parent_distant(
                "/home/steven/backup-fabsuite/suite-2026-12-07-211238"
            ),
            "/home/steven/backup-fabsuite",
        )

    def test_aucun_snapshot_valide(self):
        ecrire_snapshot(
            self.racine, "suite-2026-12-07-211238", marqueur_altere=True
        )
        self._brancher()
        with self.assertRaises(offsite.OffsiteError) as capture:
            self.backend._pull_backup_run(self.destination)
        self.assertIn("Aucun snapshot valide", str(capture.exception))

    def test_echec_affiche_un_message_et_ecrit_l_etat(self):
        self.backend._pull_backup_run = lambda destination: (_ for _ in ()).throw(
            offsite.OffsiteError("Le dossier « E:\\ » n'existe pas.")
        )
        with self.assertRaises(RuntimeError):
            self.backend._pull_backup_worker()
        self.assertEqual(self.alertes[-1][0], "Copie hors-site impossible")
        etat = offsite.lire_etat(self.tmp / "etat.json")
        self.assertIn("n'existe pas", etat["last_error"])


class ActionCopieTest(BaseOffsiteTest):
    def test_sans_dossier_aucun_worker_et_message_utile(self):
        self.backend._is_local_mode = lambda: False
        self.backend._offsite_config = lambda: {}
        appels = []
        self.backend._run_async = lambda label, cible: appels.append(label)

        self.backend.action_pull_backup()

        self.assertEqual(appels, [])
        titre, message = self.alertes[-1]
        self.assertIn("Dossier de destination", titre)
        self.assertIn("Choisir un dossier", message)

    def test_dossier_enregistre_et_normalise(self):
        resultat = self.backend.set_offsite_dir(str(self.tmp))
        self.assertEqual(resultat["dir"], str(self.tmp))
        self.assertEqual(
            offsite.lire_json(self.tmp / "config.json")["dest_dir"],
            str(self.tmp),
        )


class CliTest(BaseOffsiteTest):
    def test_sans_configuration_code_deux(self):
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = self.backend.pull_backup_cli()
        self.assertEqual(code, 2)
        self.assertIn("[offsite] ECHEC", tampon.getvalue())
        self.assertNotIn("Traceback", tampon.getvalue())

    def test_ssh_injoignable_sortie_propre(self):
        offsite.ecrire_json(
            self.tmp / "config.json",
            {
                "dest_dir": str(self.tmp),
                "server": {"host": "servlefchr", "user": "steven", "port": 22},
            },
        )

        def echouer(serveur):
            raise offsite.OffsiteError(
                "Connexion au serveur impossible (steven@servlefchr:22) : "
                "le serveur ne repond pas."
            )

        self.backend._offsite_connecter = echouer
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = self.backend.pull_backup_cli()
        sortie = tampon.getvalue()
        self.assertEqual(code, 3)
        self.assertIn("[offsite] ECHEC", sortie)
        self.assertIn("ne repond pas", sortie)
        self.assertNotIn("Traceback", sortie)
        etat = offsite.lire_etat(self.tmp / "etat.json")
        self.assertIn("ne repond pas", etat["last_error"])

    def test_erreur_inattendue_jamais_a_l_ecran(self):
        offsite.ecrire_json(
            self.tmp / "config.json",
            {
                "dest_dir": str(self.tmp),
                "server": {"host": "servlefchr", "user": "steven"},
            },
        )
        self.backend._offsite_connecter = lambda serveur: (_ for _ in ()).throw(
            RuntimeError("boom interne")
        )
        self.backend._journaliser_traceback = lambda label: None
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = self.backend.pull_backup_cli()
        sortie = tampon.getvalue()
        self.assertEqual(code, 3)
        self.assertNotIn("Traceback", sortie)
        self.assertNotIn("boom interne", sortie)
        self.assertIn("traceback.log", sortie)


class TachePlanifieeTest(BaseOffsiteTest):
    def test_tache_vise_le_secours_persistant_quand_il_existe(self):
        self.backend._offsite_windows = lambda: True
        localappdata = self.tmp / "localappdata"
        secours = (
            localappdata / "FabSuite" / "secours-hors-ligne" / "fabsuite_ssh_gui.py"
        )
        secours.parent.mkdir(parents=True)
        secours.write_text("# secours\n", encoding="utf-8")
        captures = {}

        def fausse(args, timeout=60):
            chemin = Path(args[args.index("/XML") + 1])
            captures["xml"] = chemin.read_text(encoding="utf-16")
            return 0, ""

        self.backend._offsite_commande = fausse
        with mock.patch.dict(
            os.environ, {"LOCALAPPDATA": str(localappdata)}, clear=False
        ):
            self.assertTrue(self.backend._offsite_creer_tache("12:30"))
        xml = captures["xml"]
        self.assertIn("secours-hors-ligne", xml)
        self.assertIn("fabsuite_ssh_gui.py", xml)
        self.assertNotIn("ssh-gui", xml)

    def test_tache_se_replie_sur_le_script_courant_sans_secours(self):
        self.backend._offsite_windows = lambda: True
        localappdata = self.tmp / "localappdata-vide"
        localappdata.mkdir()
        captures = {}

        def fausse(args, timeout=60):
            chemin = Path(args[args.index("/XML") + 1])
            captures["xml"] = chemin.read_text(encoding="utf-16")
            return 0, ""

        self.backend._offsite_commande = fausse
        with mock.patch.dict(
            os.environ, {"LOCALAPPDATA": str(localappdata)}, clear=False
        ):
            self.assertTrue(self.backend._offsite_creer_tache("12:30"))
        self.assertIn("fabsuite_ssh_gui.py", captures["xml"])
        self.assertNotIn("secours-hors-ligne", captures["xml"])

    def test_creation_appelle_schtasks_avec_un_xml_complet(self):
        self.backend._offsite_windows = lambda: True
        captures = {}

        def fausse(args, timeout=60):
            captures["args"] = list(args)
            chemin = Path(args[args.index("/XML") + 1])
            captures["xml"] = chemin.read_text(encoding="utf-16")
            return 0, ""

        self.backend._offsite_commande = fausse
        self.assertTrue(self.backend._offsite_creer_tache("12:30"))
        args = captures["args"]
        self.assertEqual(args[:2], ["schtasks", "/Create"])
        self.assertIn(fabsuite_ssh_gui.OFFSITE_TACHE_NOM, args)
        self.assertIn("/F", args)
        self.assertIn("--pull-backup", captures["xml"])
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", captures["xml"])

    def test_echec_schtasks_message_actionnable(self):
        self.backend._offsite_windows = lambda: True
        self.backend._offsite_commande = lambda args, timeout=60: (
            5,
            "Erreur : le fichier specifie est introuvable.",
        )
        with self.assertRaises(offsite.OffsiteError) as capture:
            self.backend._offsite_creer_tache("12:30")
        message = str(capture.exception)
        self.assertIn("code 5", message)
        self.assertIn("le fichier specifie est introuvable", message)
        self.assertIn("strategie du lycee", message)

    def test_echec_schtasks_acces_refuse_explique_les_droits(self):
        self.backend._offsite_windows = lambda: True
        self.backend._offsite_commande = lambda args, timeout=60: (
            1,
            "Erreur : Acc\u00e8s refus\u00e9.",
        )
        with self.assertRaises(offsite.OffsiteError) as capture:
            self.backend._offsite_creer_tache("12:30")
        message = str(capture.exception)
        self.assertIn("code 1", message)
        self.assertIn("refuse l'acces", message)
        self.assertNotIn("strategie du lycee", message)

    def test_echec_schtasks_acces_refuse_sortie_mal_decodee(self):
        # schtasks ecrit en page de code OEM : le texte peut arriver en
        # mojibake ("Acc\u0160s refus\u201a"), la detection doit tenir.
        self.assertTrue(fabsuite_ssh_gui._offsite_acces_refuse("Erreur : Acc\u0160s refus\u201a."))
        self.assertTrue(
            fabsuite_ssh_gui._offsite_acces_refuse("ERROR: Access is denied.")
        )
        self.assertFalse(
            fabsuite_ssh_gui._offsite_acces_refuse(
                "Erreur : le fichier specifie est introuvable."
            )
        )

    @unittest.skipIf(os.name == "nt", "DPAPI disponible sous Windows")
    def test_protection_indisponible_message_clair(self):
        with self.assertRaises(offsite.OffsiteError) as capture:
            self.backend._offsite_proteger("mot-de-passe")
        self.assertIn("Windows n'a pas pu proteger", str(capture.exception))


    def test_xml_quotidien_avec_rattrapage(self):
        xml = fabsuite_ssh_gui._offsite_xml_tache(
            r"C:\R&D\pythonw.exe",
            r"C:\Users\steven\AppData\Local\FabSuite\secours-hors-ligne\fabsuite_ssh_gui.py",
            "12:30",
            "2026-12-08",
        )
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", xml)
        self.assertIn("<DaysInterval>1</DaysInterval>", xml)
        self.assertIn("<StartBoundary>2026-12-08T12:30:00</StartBoundary>", xml)
        self.assertIn("--pull-backup", xml)
        self.assertIn("pythonw.exe", xml)
        self.assertIn("<LogonType>InteractiveToken</LogonType>", xml)
        self.assertIn("&quot;", xml)
        # Le chemin Windows est echappe pour XML, jamais interpole dans un shell.
        self.assertIn("R&amp;D", xml)
        self.assertIn("<Command>C:\\R&amp;D\\pythonw.exe</Command>", xml)
        # XML reellement parsable par le Planificateur de taches.
        import xml.etree.ElementTree as ElementTree

        racine = ElementTree.fromstring(xml)
        self.assertTrue(racine.tag.endswith("Task"))


if __name__ == "__main__":
    unittest.main()
