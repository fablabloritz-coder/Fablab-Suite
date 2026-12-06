import datetime as dt
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import PretGo.tournee_lib as tournee  # noqa: E402
import tournee as tournee_cli  # noqa: E402
import whereis  # noqa: E402


class FakeClass:
    def __init__(self, name: str):
        self.name = name
        self.id = name


def context(classes, client=None):
    return tournee.PronoteGateway(
        classes=[FakeClass(name) for name in classes],
        class_kinds={},
        roster=lambda class_obj, kind: whereis.fetch_roster(
            client, class_obj, None, kind=kind
        ),
        timetable=lambda hit, day: whereis.fetch_timetable(
            client, hit, day, window_days=1
        ),
        summarize=whereis.summarize_lessons,
        personnel=lambda: tournee.load_personnel(client),
    )


class FakePersonnelClient:
    """Client minimal : liste des professeurs + personnels G=34."""

    def __init__(self, teachers=None, staff=None):
        self.parametres_utilisateur = {
            "dataSec": {
                "data": {
                    "ressource": {
                        "listeProfesseurs": {"V": list(teachers or [])}
                    }
                }
            }
        }
        self.staff = list(staff or [])
        self.posts = []

    def post(self, function, tab, payload):
        self.posts.append((function, tab, payload))
        if function == "ListeRessourcesPourCommunication":
            return {
                "dataSec": {
                    "data": {
                        "listeRessourcesPourCommunication": {"V": self.staff}
                    }
                }
            }
        raise AssertionError(function)


def student(surname: str, first_name: str, class_name: str) -> tournee.Student:
    return tournee.Student(
        key="test:" + surname + ":" + first_name,
        nom=surname,
        prenom=first_name,
        classe=class_name,
        materiel=["Materiel"],
    )


def sheet(student_obj: tournee.Student, classes):
    return tournee.build_report(
        [student_obj],
        context(classes),
        dt.date(2026, 12, 5),
        dt.time(23, 21),
    )


class ExactClassTests(unittest.TestCase):
    def test_999_does_not_match_919a_or_any_fuzzy_class(self):
        """Le cas reel : 999 n'existe pas et ne doit jamais devenir 919A."""
        report = sheet(student("PETIT", "Hugo", "999"), ["919A", "999A", "999B"])

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.unresolved), 1)
        entry = report.unresolved[0]
        self.assertEqual(entry.status, "classe_introuvable")
        self.assertIn("999", entry.message)
        self.assertEqual(entry.suggestions, [])
        self.assertEqual(entry.candidates, [])

    def test_multiple_exact_classes_are_ambiguous_without_guessing(self):
        report = sheet(student("MARTIN", "Paul", "777"), ["777", "777", "919A"])

        entry = report.unresolved[0]
        self.assertEqual(entry.status, "classe_ambigue")
        self.assertIn("777", entry.message)
        self.assertEqual(entry.suggestions, [])
        self.assertEqual(report.stops, [])


class ExactStudentTests(unittest.TestCase):
    def setUp(self):
        self.roster = [
            whereis.StudentRef("DUPONT Marie", "1", "501"),
            whereis.StudentRef("DUPONT Paul", "2", "501"),
            whereis.StudentRef("MARTIN Paul", "3", "501"),
        ]
        self.state = tournee.ClassState(status="ok", roster=self.roster)

    def test_exact_full_name_is_selected(self):
        hit, exact, suggestions = tournee._student_match(
            student("DUPONT", "Marie", "501"), self.state
        )

        self.assertIsNotNone(hit)
        self.assertEqual(hit.student_id, "1")
        self.assertEqual(exact, [hit])
        self.assertEqual(suggestions, [])

    def test_same_surname_alone_never_selects_an_unknown_first_name(self):
        hit, exact, suggestions = tournee._student_match(
            student("DUPONT", "Jean", "501"), self.state
        )

        self.assertIsNone(hit)
        self.assertEqual(exact, [])
        self.assertEqual(
            {item.name for item in suggestions},
            {"DUPONT Marie", "DUPONT Paul"},
        )
        self.assertLessEqual(len(suggestions), 3)

    def test_duplicate_full_name_is_never_chosen_automatically(self):
        state = tournee.ClassState(
            status="ok",
            roster=[
                whereis.StudentRef("DUPONT Marie", "4", "501"),
                whereis.StudentRef("DUPONT Marie", "5", "501"),
            ],
        )

        hit, exact, suggestions = tournee._student_match(
            student("DUPONT", "Marie", "501"), state
        )

        self.assertIsNone(hit)
        self.assertEqual(len(exact), 2)
        self.assertEqual(suggestions, [])

    def test_suggestions_are_limited_to_three_and_same_surname(self):
        roster = [
            whereis.StudentRef(f"PETIT {first}", str(index), "501")
            for index, first in enumerate(("Hugo", "Lea", "Luc", "Emma"), start=10)
        ]
        roster.append(whereis.StudentRef("MARTIN Paul", "99", "501"))
        state = tournee.ClassState(status="ok", roster=roster)

        hit, exact, suggestions = tournee._student_match(
            student("PETIT", "Jean", "501"), state
        )

        self.assertIsNone(hit)
        self.assertEqual(exact, [])
        self.assertEqual(len(suggestions), 3)
        self.assertTrue(all(item.name.startswith("PETIT ") for item in suggestions))


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tournee-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source_db = self.root / "source.db"
        self._create_database(self.source_db)
        self.db_bytes = self.source_db.read_bytes()

    @staticmethod
    def _create_database(path: Path) -> None:
        conn = sqlite3.connect(path)
        try:
            conn.executescript(
                """
                CREATE TABLE personnes (
                    id INTEGER PRIMARY KEY,
                    nom TEXT,
                    prenom TEXT,
                    classe TEXT
                );
                CREATE TABLE prets (
                    id INTEGER PRIMARY KEY,
                    personne_id INTEGER,
                    descriptif_objets TEXT,
                    date_emprunt TEXT,
                    duree_pret_heures TEXT,
                    duree_pret_jours TEXT,
                    date_retour_prevue TEXT,
                    classe_snapshot TEXT,
                    retour_confirme INTEGER
                );
                CREATE TABLE pret_materiels (
                    id INTEGER PRIMARY KEY,
                    pret_id INTEGER,
                    description TEXT,
                    retour_confirme INTEGER
                );
                CREATE TABLE parametres (cle TEXT PRIMARY KEY, valeur TEXT);
                """
            )
            conn.commit()
        finally:
            conn.close()

    def _archive(self, entries: dict[str, bytes]) -> Path:
        path = self.root / "sauvegarde.pretgo"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, payload in entries.items():
                archive.writestr(name, payload)
        return path

    def _assert_no_temp_dirs(self) -> None:
        self.assertEqual(
            list(self.root.glob(tournee.BACKUP_TEMP_PREFIX + "*")), []
        )

    def test_valid_backup_extracts_only_database_and_cleans_temp(self):
        backup = self._archive(
            {
                "gestion_prets.db": self.db_bytes,
                "uploads/materiel/photo.jpg": b"photo",
                "documents/fiche.pdf": b"pdf",
                "../evil.txt": b"evil",
            }
        )
        original = backup.read_bytes()
        temp_path = None

        with tournee._open_pretgo_backup(
            backup, temp_parent=self.root
        ) as extracted:
            temp_path = extracted.parent
            self.assertEqual(extracted.name, "gestion_prets.db")
            self.assertEqual(extracted.read_bytes(), self.db_bytes)
            self.assertFalse((temp_path / "uploads").exists())
            self.assertFalse((temp_path / "documents").exists())
            self.assertFalse((self.root / "evil.txt").exists())
            loans = tournee.read_pretgo_loans(
                extracted, dt.datetime(2026, 12, 5, 23, 21)
            )
            self.assertEqual(loans, [])

        self.assertIsNotNone(temp_path)
        self.assertFalse(temp_path.exists())
        self.assertEqual(backup.read_bytes(), original)
        self._assert_no_temp_dirs()

    def test_archive_without_database_is_refused(self):
        backup = self._archive(
            {"uploads/materiel/photo.jpg": b"photo"}
        )

        with self.assertRaises(tournee.DataError) as caught:
            with tournee._open_pretgo_backup(backup, temp_parent=self.root):
                pass

        self.assertIn("gestion_prets.db", str(caught.exception))
        self.assertIn("absent", str(caught.exception))
        self._assert_no_temp_dirs()

    def test_corrupt_archive_is_refused(self):
        backup = self.root / "corrompue.pretgo"
        backup.write_bytes(b"ceci n'est pas un zip")

        with self.assertRaises(tournee.DataError) as caught:
            with tournee._open_pretgo_backup(backup, temp_parent=self.root):
                pass

        self.assertIn("corrompue", str(caught.exception))
        self._assert_no_temp_dirs()

    def test_archive_with_non_sqlite_database_is_refused(self):
        backup = self._archive({"gestion_prets.db": b"pas une base sqlite"})

        with self.assertRaises(tournee.DataError) as caught:
            with tournee._open_pretgo_backup(backup, temp_parent=self.root):
                pass

        self.assertIn("SQLite", str(caught.exception))
        self._assert_no_temp_dirs()

    def test_extraction_failure_cleans_temp_directory(self):
        backup = self._archive({"gestion_prets.db": self.db_bytes})

        with mock.patch.object(
            tournee.shutil,
            "copyfileobj",
            side_effect=OSError("panne simulee"),
        ):
            with self.assertRaises(tournee.DataError) as caught:
                with tournee._open_pretgo_backup(
                    backup, temp_parent=self.root
                ):
                    pass

        self.assertIn("Extraction", str(caught.exception))
        self._assert_no_temp_dirs()

    def test_reader_error_cleans_temp_directory(self):
        backup = self._archive({"gestion_prets.db": self.db_bytes})
        temp_path = None

        with self.assertRaises(tournee.DataError):
            with tournee._open_pretgo_backup(
                backup, temp_parent=self.root
            ) as extracted:
                temp_path = extracted.parent
                raise tournee.DataError("lecture simulee impossible")

        self.assertIsNotNone(temp_path)
        self.assertFalse(temp_path.exists())
        self._assert_no_temp_dirs()

    def test_load_students_uses_backup_source(self):
        backup = self._archive({"gestion_prets.db": self.db_bytes})
        students, source = tournee.load_students(
            backup,
            source_kind="backup",
            reference=dt.datetime(2026, 12, 5, 23, 21),
        )

        self.assertEqual(students, [])
        self.assertIn("Sauvegarde PretGo", source)


class TourneeClassificationTests(unittest.TestCase):
    def _report_with_lesson(
        self,
        subject: str,
        teacher: str,
        at: dt.time,
        start_hour: int,
        end_hour: int,
    ):
        lesson = whereis.Lesson(
            start=dt.datetime(2026, 12, 7, start_hour, 0),
            end=dt.datetime(2026, 12, 7, end_hour, 0),
            subject=subject,
            teacher=teacher,
            room="",
            group="",
            canceled=False,
        )
        result = whereis.TimetableResult(status="ok", tab=60, lessons=[lesson])
        roster = [whereis.StudentRef("DUPONT Marie", "1", "501")]
        with mock.patch.object(whereis, "fetch_roster", return_value=roster):
            with mock.patch.object(
                whereis, "fetch_timetable", return_value=result
            ):
                return tournee.build_report(
                    [student("DUPONT", "Marie", "501")],
                    context(["501"]),
                    dt.date(2026, 12, 7),
                    at,
                )

    def test_pause_is_not_in_tournee(self):
        report = self._report_with_lesson(
            "PAUSE MERIDIENNE", "", dt.time(12, 30), 12, 13
        )

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.off_pause), 1)
        self.assertEqual(report.off_pause[0].status, "pause")
        self.assertEqual(report.unresolved, [])

    def test_eps_is_not_in_tournee(self):
        report = self._report_with_lesson(
            "ED.PHYSIQUE & SPORT.", "M. PROF", dt.time(10, 15), 10, 11
        )

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.off_eps), 1)
        self.assertEqual(report.off_eps[0].status, "eps")
        self.assertEqual(report.off_eps[0].lesson.teacher, "M. PROF")
        self.assertEqual(report.unresolved, [])

    def test_known_teacher_without_class_is_professor(self):
        client = FakePersonnelClient(
            teachers=[{"L": "M. DORN D.", "N": "1", "G": 3}]
        )

        report = tournee.build_report(
            [student("DORN", "Daniel", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertEqual(entry.status, "personnel")
        self.assertIn("DORN", entry.matched_name)
        self.assertEqual(entry.matched_kind, "professeur")
        self.assertEqual(entry.matched_category, "professeur")
        self.assertEqual(entry.matched_label, "Professeur")
        self.assertEqual(entry.matched_function, "")
        compact = tournee_cli.format_report(report)
        self.assertIn("DORN Daniel (Professeur)", compact)
        self.assertNotIn("| Pronote :", compact)
        detailed = tournee_cli.format_report(report, verbose=True)
        self.assertIn("DORN Daniel (Professeur) | Pronote : M. DORN D.", detailed)
        payload = tournee.report_to_dict(report)["personnel"][0]
        self.assertEqual(payload["personnel_type"], "professeur")
        self.assertEqual(payload["personnel_label"], "Professeur")
        self.assertEqual(payload["personnel_kind"], "professeur")
        self.assertNotIn("personnel_fonction", payload)
        self.assertEqual(report.unresolved, [])
        self.assertEqual(report.pronote_requests, 1)

    def test_known_direction_staff_is_personnel_de_direction(self):
        client = FakePersonnelClient(
            staff=[
                {
                    "L": "Mme LELAQUAIS Johanna",
                    "N": "2",
                    "G": 34,
                    "fonction": {"V": {"L": "Chef d'établissement adjoint"}},
                }
            ]
        )

        report = tournee.build_report(
            [student("LELAQUAIS", "Johanna", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertEqual(entry.matched_kind, "personnel")
        self.assertEqual(entry.matched_category, "personnel_de_direction")
        self.assertEqual(entry.matched_label, "Personnel de direction")
        self.assertEqual(entry.matched_function, "Chef d'établissement adjoint")
        compact = tournee_cli.format_report(report)
        self.assertIn("LELAQUAIS Johanna (Personnel de direction)", compact)
        self.assertNotIn("Chef d'établissement adjoint", compact)
        self.assertNotIn("| Pronote :", compact)
        detailed = tournee_cli.format_report(report, verbose=True)
        self.assertIn(
            "LELAQUAIS Johanna (Personnel de direction — "
            "Chef d'établissement adjoint)",
            detailed,
        )
        self.assertIn("Pronote : Mme LELAQUAIS Johanna", detailed)
        payload = tournee.report_to_dict(report)["personnel"][0]
        self.assertEqual(payload["personnel_type"], "personnel_de_direction")
        self.assertEqual(payload["personnel_label"], "Personnel de direction")
        self.assertEqual(payload["personnel_kind"], "personnel")
        self.assertEqual(
            payload["personnel_fonction"], "Chef d'établissement adjoint"
        )
        self.assertEqual(report.unresolved, [])

    def test_missing_function_falls_back_to_personnel(self):
        client = FakePersonnelClient(
            staff=[{"L": "Mme SANSFONCTION Sofia", "N": "2", "G": 34}]
        )

        report = tournee.build_report(
            [student("SANSFONCTION", "Sofia", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertEqual(entry.matched_kind, "personnel")
        self.assertEqual(entry.matched_category, "personnel")
        self.assertEqual(entry.matched_label, "Personnel")
        self.assertEqual(entry.matched_function, "")
        self.assertIn("SANSFONCTION Sofia (Personnel)", tournee_cli.format_report(report))

    def test_same_person_in_teacher_and_staff_takes_direction(self):
        client = FakePersonnelClient(
            teachers=[{"L": "M. MARTIN E.", "N": "1", "G": 3}],
            staff=[
                {
                    "L": "M. MARTIN Eric",
                    "N": "2",
                    "G": 34,
                    "fonction": {"V": {"L": "Chef d'établissement adjoint"}},
                }
            ],
        )

        report = tournee.build_report(
            [student("MARTIN", "Eric", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertEqual(entry.matched_name, "M. MARTIN Eric")
        self.assertEqual(entry.matched_category, "personnel_de_direction")
        self.assertEqual(entry.matched_label, "Personnel de direction")

    def test_generic_staff_entry_does_not_override_teacher(self):
        client = FakePersonnelClient(
            teachers=[{"L": "M. DUPONT D.", "N": "1", "G": 3}],
            staff=[
                {
                    "L": "M. DUPONT Daniel",
                    "N": "2",
                    "G": 34,
                    "fonction": {"V": {"N": "0"}},
                }
            ],
        )

        report = tournee.build_report(
            [student("DUPONT", "Daniel", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertEqual(entry.matched_name, "M. DUPONT D.")
        self.assertEqual(entry.matched_category, "professeur")
        self.assertEqual(entry.matched_label, "Professeur")

    def test_teacher_initial_must_match_first_name(self):
        client = FakePersonnelClient(
            teachers=[{"L": "M. TOUSSAINT E.", "N": "3", "G": 3}],
            staff=[
                {"L": "Mme TOUSSAINT Florence", "N": "4", "G": 34}
            ],
        )

        report = tournee.build_report(
            [student("TOUSSAINT", "Eric", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(len(report.personnel), 1)
        self.assertEqual(report.personnel[0].matched_kind, "professeur")
        self.assertEqual(report.personnel[0].matched_category, "professeur")
        self.assertEqual(report.personnel[0].matched_label, "Professeur")
        self.assertEqual(report.unresolved, [])

    def test_unknown_name_without_class_is_a_real_anomaly(self):
        client = FakePersonnelClient(
            teachers=[{"L": "M. DORN D.", "N": "1", "G": 3}]
        )

        report = tournee.build_report(
            [student("INCONNU", "Xavier", "")],
            context([], client=client),
            dt.date(2026, 12, 7),
            dt.time(10, 0),
        )

        self.assertEqual(report.personnel, [])
        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.unresolved), 1)
        entry = report.unresolved[0]
        self.assertEqual(entry.status, "classe_inconnue")
        self.assertIn("aucun personnel", entry.message)


class SelectionTests(unittest.TestCase):
    """La coupe choisit les retards les plus anciens, l'affichage ne change pas."""

    @staticmethod
    def _student(
        surname: str,
        first_name: str = "Prenom",
        class_name: str = "501",
        *,
        overdue: float | None = None,
        date_pret: str = "2026-11-01",
    ) -> tournee.Student:
        item = student(surname, first_name, class_name)
        item.overdue_hours = overdue
        item.dates_pret = [date_pret]
        return item

    def test_cut_keeps_longest_overdue_not_smallest_names(self):
        students = [
            self._student("AAA", overdue=1.0),
            self._student("MMM", overdue=50.0),
            self._student("ZZZ", overdue=200.0),
        ]

        selected, total = tournee.select_students(students, 2)

        self.assertEqual(total, 3)
        self.assertEqual([item.nom for item in selected], ["ZZZ", "MMM"])

    def test_cut_without_overdue_hours_uses_the_oldest_loan(self):
        students = [
            self._student("AAA", date_pret="2026-11-20"),
            self._student("MMM", date_pret="2026-11-01"),
            self._student("ZZZ", date_pret="2026-11-10"),
        ]

        selected, _total = tournee.select_students(students, 2)

        self.assertEqual([item.nom for item in selected], ["MMM", "ZZZ"])

    def test_no_cut_keeps_every_student_in_display_order(self):
        students = [
            self._student("AAA", overdue=1.0),
            self._student("ZZZ", overdue=200.0),
        ]

        selected, total = tournee.select_students(students, 2)

        self.assertEqual(selected, students)
        self.assertEqual(total, 2)

    def test_default_cap_bounds_an_abnormal_database(self):
        count = tournee.SAFETY_LIMIT + 5
        students = [
            self._student(f"ELEVE{index:03d}", overdue=float(index))
            for index in range(count)
        ]

        selected, total = tournee.select_students(students)

        self.assertEqual(total, count)
        self.assertEqual(len(selected), tournee.SAFETY_LIMIT)
        self.assertEqual(selected[0].nom, f"ELEVE{count - 1:03d}")

    def test_explicit_zero_still_means_everyone_without_cap(self):
        count = tournee.SAFETY_LIMIT + 5
        students = [
            self._student(f"ELEVE{index:03d}", overdue=float(index))
            for index in range(count)
        ]

        selected, total = tournee.select_students(students, 0)

        self.assertEqual(len(selected), count)
        self.assertEqual(total, count)

    def _gateway(self):
        lessons = {
            "501": whereis.Lesson(
                start=dt.datetime(2026, 12, 7, 9, 0),
                end=dt.datetime(2026, 12, 7, 10, 0),
                subject="MATHEMATIQUES",
                teacher="",
                room="A1",
                group="",
                canceled=False,
            ),
            "502": whereis.Lesson(
                start=dt.datetime(2026, 12, 7, 14, 0),
                end=dt.datetime(2026, 12, 7, 15, 0),
                subject="FRANCAIS",
                teacher="",
                room="Z9",
                group="",
                canceled=False,
            ),
            "503": whereis.Lesson(
                start=dt.datetime(2026, 12, 7, 11, 0),
                end=dt.datetime(2026, 12, 7, 12, 0),
                subject="HISTOIRE",
                teacher="",
                room="B2",
                group="",
                canceled=False,
            ),
        }
        rosters = {
            "501": [
                whereis.StudentRef("ZZZ Zoe", "1", "501"),
                whereis.StudentRef("AAA Anna", "2", "501"),
            ],
            "502": [whereis.StudentRef("MMM Marc", "3", "502")],
            "503": [whereis.StudentRef("CCC Carl", "4", "503")],
        }
        return tournee.PronoteGateway(
            classes=[FakeClass(name) for name in lessons],
            class_kinds={},
            roster=lambda class_obj, kind: rosters[class_obj.name],
            timetable=lambda hit, day: whereis.TimetableResult(
                status="ok", tab=60, lessons=[lessons[hit.class_name]]
            ),
            summarize=whereis.summarize_lessons,
            personnel=lambda: ([], 0),
        )

    def test_display_keeps_slot_room_and_name_order_after_a_cut(self):
        zoe = self._student("ZZZ", "Zoe", "501", overdue=300.0)
        marc = self._student("MMM", "Marc", "502", overdue=200.0)
        anna = self._student("AAA", "Anna", "501", overdue=1.0)

        report = tournee.build_report(
            [zoe, marc, anna],
            self._gateway(),
            dt.date(2026, 12, 7),
            dt.time(8, 0),
        )

        self.assertEqual([stop.room for stop in report.stops], ["A1", "Z9"])
        self.assertEqual(
            [entry.student.name for entry in report.stops[0].entries],
            ["AAA Anna", "ZZZ Zoe"],
        )

    def test_truncated_counters_and_oldest_selection_in_json(self):
        csv_path = Path(tempfile.mkdtemp(prefix="tournee-selection-")) / "retards.csv"
        csv_path.write_text(
            "nom;prenom;classe;materiel;date_pret\n"
            "AAA;Anna;501;Calculatrice;2026-11-01\n"
            "BBB;Bob;502;Clé USB;2026-11-20\n"
            "CCC;Carl;503;Casque;2026-11-10\n",
            encoding="utf-8",
        )
        self.addCleanup(lambda: shutil.rmtree(csv_path.parent, ignore_errors=True))

        result = tournee.run_tournee(
            csv_path,
            day=dt.date(2026, 12, 7),
            at=dt.time(8, 0),
            limit=2,
            pronote=self._gateway(),
            source_kind="csv",
        )

        self.assertEqual(result["count"], 2)
        self.assertEqual(result["total"], 3)
        self.assertTrue(result["truncated"])
        names = {
            entry["name"]
            for stop in result["stops"]
            for entry in stop["students"]
        }
        self.assertEqual(names, {"AAA Anna", "CCC Carl"})

    def test_partial_selection_is_explicit_in_text_output(self):
        report = tournee.Report(
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            total_students=40,
            selected_students=25,
            stops=[],
            no_course=[],
            unresolved=[],
            pronote_requests=0,
        )

        text = tournee_cli.format_report(report)

        self.assertIn(
            "Sélection : 25 élèves sur 40 retards, les plus anciens d'abord.",
            text,
        )


class TourneeTextTests(unittest.TestCase):
    def _report(self) -> tournee.Report:
        lesson = whereis.Lesson(
            start=dt.datetime(2026, 12, 7, 10, 15),
            end=dt.datetime(2026, 12, 7, 11, 10),
            subject="FRANCAIS",
            teacher="M. PROF",
            room="L105",
            group="",
            canceled=False,
        )
        entry = tournee.RouteEntry(
            student=student("DUPONT", "Marie", "501"),
            status="en_cours",
            lesson=lesson,
        )
        stop = tournee.Stop(
            start=lesson.start, end=lesson.end, room="L105", entries=[entry]
        )
        return tournee.Report(
            day=dt.date(2026, 12, 7),
            at=dt.time(10, 30),
            total_students=1,
            selected_students=1,
            stops=[stop],
            no_course=[],
            unresolved=[],
            pronote_requests=3,
        )

    def test_compact_line_has_time_room_student_and_materiel_only(self):
        text = tournee_cli.format_report(self._report())

        self.assertIn(
            "10:15-11:10 | Salle : L105 | DUPONT Marie (501) | "
            "Matériel : Materiel",
            text,
        )
        self.assertNotIn("FRANCAIS", text)
        self.assertNotIn("M. PROF", text)
        self.assertNotIn("10:15-11:10  Salle : L105", text)

    def test_verbose_restores_group_header_subject_and_teacher(self):
        text = tournee_cli.format_report(self._report(), verbose=True)

        self.assertIn("10:15-11:10  Salle : L105", text)
        self.assertIn(
            "  - DUPONT Marie (501) | FRANCAIS | M. PROF | "
            "Matériel : Materiel",
            text,
        )

    def test_compact_no_course_does_not_repeat_the_section_message(self):
        report = self._report()
        report.stops = []
        report.no_course = [
            tournee.RouteEntry(
                student=student("MARTIN", "Paul", "502"),
                status="sans_cours",
                message="aucun cours aujourd'hui",
            )
        ]

        compact = tournee_cli.format_report(report)
        self.assertIn("Sans cours aujourd'hui (1)", compact)
        self.assertNotIn("aucun cours aujourd'hui", compact)

        detailed = tournee_cli.format_report(report, verbose=True)
        self.assertIn("aucun cours aujourd'hui", detailed)


class PersonnelCategoryTests(unittest.TestCase):
    def test_observed_functions_map_to_readable_categories(self):
        cases = {
            "Chef d'établissement": (
                "personnel_de_direction",
                "Personnel de direction",
            ),
            "Chef d'établissement adjoint": (
                "personnel_de_direction",
                "Personnel de direction",
            ),
            "CPE": ("vie_scolaire", "Vie scolaire"),
            "Assistant d'éducation": ("vie_scolaire", "Vie scolaire"),
            "AESH": ("aesh", "AESH"),
            "Service Général": ("agent", "Agent"),
            "Cuisinier": ("cuisine", "Cuisine"),
            "Technicien de Laboratoire": ("laboratoire", "Laboratoire"),
            "Intendant du Gondor": ("intendance", "Intendance"),
            "RUGBY": ("personnel", "Personnel"),
            "": ("personnel", "Personnel"),
        }

        for function, expected in cases.items():
            with self.subTest(function=function):
                category, label, _priority = tournee._staff_category(function)
                self.assertEqual((category, label), expected)


class TourneeLibContractTests(unittest.TestCase):
    """Tests directs du contrat public de PretGo/tournee_lib.py."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tournee-lib-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def _gateway(self):
        lessons = {
            "501": whereis.Lesson(
                start=dt.datetime(2026, 12, 5, 10, 15),
                end=dt.datetime(2026, 12, 5, 11, 10),
                subject="MATHEMATIQUES",
                teacher="DUPONT",
                room="L105",
                group="",
                canceled=False,
            ),
            "502": whereis.Lesson(
                start=dt.datetime(2026, 12, 5, 12, 5),
                end=dt.datetime(2026, 12, 5, 12, 55),
                subject="Pause meridienne",
                teacher="",
                room="Cantine",
                group="",
                canceled=False,
            ),
            "503": whereis.Lesson(
                start=dt.datetime(2026, 12, 5, 10, 15),
                end=dt.datetime(2026, 12, 5, 11, 10),
                subject="EPS",
                teacher="MARTIN",
                room="Gymnase",
                group="",
                canceled=False,
            ),
        }
        rosters = {
            "501": [whereis.StudentRef("DUPONT Marie", "1", "501")],
            "502": [whereis.StudentRef("MARTIN Paul", "2", "502")],
            "503": [whereis.StudentRef("BERNARD Luc", "3", "503")],
        }
        return tournee.PronoteGateway(
            classes=[FakeClass(name) for name in lessons],
            class_kinds={},
            roster=lambda class_obj, kind: rosters[class_obj.name],
            timetable=lambda hit, day: whereis.TimetableResult(
                status="ok", tab=60, lessons=[lessons[hit.class_name]]
            ),
            summarize=whereis.summarize_lessons,
            personnel=lambda: (
                [
                    tournee.Person(
                        name="DURAND Sophie",
                        kind="personnel",
                        function="Agent d'accueil",
                        category="personnel",
                        label="Personnel",
                        priority=1,
                        source="test",
                    )
                ],
                1,
            ),
        )

    def _csv(self) -> Path:
        path = self.root / "retards.csv"
        path.write_text(
            "nom;prenom;classe;materiel;date_pret\n"
            "DUPONT;Marie;501;Calculatrice;2026-11-24\n"
            "MARTIN;Paul;502;Clé USB;2026-11-24\n"
            "BERNARD;Luc;503;Casque;2026-11-24\n"
            "DURAND;Sophie;;Badge;2026-11-24\n",
            encoding="utf-8",
        )
        return path

    def test_structured_result_has_tournee_pause_eps_personnel_and_counters(self):
        result = tournee.run_tournee(
            self._csv(),
            day=dt.date(2026, 12, 5),
            at=dt.time(10, 30),
            limit=0,
            pronote=self._gateway(),
            source_kind="csv",
        )

        self.assertEqual(result["count"], 4)
        self.assertEqual(result["total"], 4)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["tournee_count"], 1)
        self.assertEqual(len(result["stops"]), 1)
        self.assertEqual(result["stops"][0]["room"], "L105")
        self.assertEqual(result["stops"][0]["students"][0]["name"], "DUPONT Marie")
        self.assertEqual(len(result["pause"]), 1)
        self.assertEqual(result["pause"][0]["status"], "pause")
        self.assertEqual(len(result["eps"]), 1)
        self.assertEqual(result["eps"][0]["status"], "eps")
        self.assertEqual(len(result["personnel"]), 1)
        self.assertEqual(result["personnel"][0]["status"], "personnel")
        self.assertEqual(result["unresolved"], [])
        self.assertEqual(result["pronote_requests"], 7)
        json.dumps(result)

    def test_run_tournee_prints_nothing(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            tournee.run_tournee(
                self._csv(),
                day=dt.date(2026, 12, 5),
                at=dt.time(10, 30),
                limit=0,
                pronote=self._gateway(),
                source_kind="csv",
            )

        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")

    def test_pretgo_database_is_opened_read_only_and_left_untouched(self):
        path = self.root / "gestion_prets.db"
        BackupTests._create_database(path)
        before = path.read_bytes()
        before_mtime = path.stat().st_mtime_ns

        self.assertIn("mode=ro", tournee._db_uri(path))
        students, source = tournee.load_students(
            path,
            source_kind="db",
            reference=dt.datetime(2026, 12, 5, 23, 21),
        )

        self.assertEqual(students, [])
        self.assertIn("PretGo", source)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(path.stat().st_mtime_ns, before_mtime)


def _lesson(room: str, hour: int, minute: int = 15) -> SimpleNamespace:
    start = dt.datetime(2026, 12, 7, hour, minute)
    return SimpleNamespace(
        start=start,
        end=start + dt.timedelta(minutes=55),
        subject="MATHEMATIQUES",
        teacher="",
        room=room,
        group="",
        canceled=False,
    )


def _build_report(entries, *, sort_mode=tournee.DEFAULT_SORT_MODE, layout=None):
    """entries : (classe, salle, heure, retard, nom complet)."""
    lessons = {}
    rosters = {}
    students = []
    for class_name, room, hour, overdue, full_name in entries:
        surname, first_name = full_name.split(" ", 1)
        lessons[class_name] = _lesson(room, hour)
        rosters[class_name] = [
            whereis.StudentRef(full_name, class_name, class_name)
        ]
        students.append(
            tournee.Student(
                key="test:" + full_name,
                nom=surname,
                prenom=first_name,
                classe=class_name,
                materiel=["Materiel"],
                overdue_hours=overdue,
            )
        )
    gateway = tournee.PronoteGateway(
        classes=[FakeClass(name) for name in lessons],
        class_kinds={},
        roster=lambda class_obj, kind: rosters[class_obj.name],
        timetable=lambda hit, day: SimpleNamespace(
            status="ok", lessons=[lessons[hit.class_name]], attempts=[]
        ),
        summarize=lambda items, instant: (items[:1], None, []),
        personnel=lambda: ([], 0),
    )
    return tournee.build_report(
        students,
        gateway,
        dt.date(2026, 12, 7),
        dt.time(10, 30),
        sort_mode=sort_mode,
        layout=layout,
    )


EXAMPLE_LAYOUT = {
    "version": 1,
    "etablissement": "Lycée Exemple",
    "zones": [
        {"id": "A1", "nom": "Bâtiment A — 1er étage", "ordre": 20},
        {"id": "B1", "nom": "Bâtiment B", "ordre": 10},
    ],
    "salles": [
        {"motif": "L1*", "zone": "A1"},
        {"motif": "B2", "zone": "B1"},
    ],
    "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
}


class SortModeTests(unittest.TestCase):
    def test_default_mode_is_still_creneau_then_room(self):
        report = _build_report(
            [
                ("501", "L120", 10, 10.0, "DUPONT Marie"),
                ("502", "A12", 10, 10.0, "MARTIN Paul"),
                ("503", "L110", 10, 10.0, "BERNARD Luc"),
            ]
        )

        self.assertEqual(
            [stop.room for stop in report.stops], ["A12", "L110", "L120"]
        )

    def test_salle_mode_groups_by_room_before_time(self):
        entries = [
            ("501", "Z1", 10, 10.0, "DUPONT Marie"),
            ("502", "A1", 12, 10.0, "MARTIN Paul"),
            ("503", "Z1", 14, 10.0, "BERNARD Luc"),
        ]

        default = _build_report(entries)
        by_room = _build_report(entries, sort_mode=tournee.SORT_SALLE)

        self.assertEqual(
            [(stop.room, stop.start.hour) for stop in default.stops],
            [("Z1", 10), ("A1", 12), ("Z1", 14)],
        )
        self.assertEqual(
            [(stop.room, stop.start.hour) for stop in by_room.stops],
            [("A1", 12), ("Z1", 10), ("Z1", 14)],
        )

    def test_urgence_puts_the_longest_overdue_first_inside_a_stop(self):
        entries = [
            ("501", "L120", 10, 10.0, "AAA Anna"),
            ("502", "L120", 10, 200.0, "ZZZ Zoe"),
        ]

        default = _build_report(entries)
        urgent = _build_report(entries, sort_mode=tournee.SORT_URGENCE)

        self.assertEqual(
            [entry.student.nom for entry in default.stops[0].entries],
            ["AAA", "ZZZ"],
        )
        self.assertEqual(
            [entry.student.nom for entry in urgent.stops[0].entries],
            ["ZZZ", "AAA"],
        )

    def test_unknown_mode_falls_back_to_the_default(self):
        self.assertEqual(
            tournee.normalize_sort_mode("inconnu"), tournee.DEFAULT_SORT_MODE
        )
        self.assertEqual(tournee.normalize_sort_mode(""), tournee.DEFAULT_SORT_MODE)

    def test_sort_payload_does_not_mutate_the_cached_result(self):
        data = {
            "stops": [
                {"start": "10:15", "end": "11:10", "room": "Z1", "students": []},
                {"start": "12:00", "end": "13:00", "room": "A1", "students": []},
            ]
        }

        ordered = tournee.sort_payload(data, tournee.SORT_SALLE)

        self.assertEqual([stop["room"] for stop in data["stops"]], ["Z1", "A1"])
        self.assertEqual([stop["room"] for stop in ordered["stops"]], ["A1", "Z1"])


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tournee-layout-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_schema_is_parsed_and_zone_lookup_is_normalized(self):
        layout = tournee.parse_layout(EXAMPLE_LAYOUT)

        self.assertEqual(layout.etablissement, "Lycée Exemple")
        self.assertEqual(set(layout.zones), {"a1", "b1"})
        self.assertEqual(tournee.zone_for_room("L120", layout).id, "A1")
        self.assertEqual(tournee.zone_for_room("l120", layout).id, "A1")
        self.assertEqual(tournee.zone_for_room("B2", layout).id, "B1")
        self.assertEqual(tournee.zone_for_room("B20", layout).id, "ZZ")

    def test_unknown_room_goes_last_inside_its_creneau(self):
        layout = tournee.parse_layout(EXAMPLE_LAYOUT)
        report = _build_report(
            [
                ("501", "AAA", 10, 10.0, "DUPONT Marie"),
                ("502", "L120", 10, 10.0, "MARTIN Paul"),
                ("503", "B2", 10, 10.0, "BERNARD Luc"),
            ],
            sort_mode=tournee.SORT_ETABLISSEMENT,
            layout=layout,
        )

        self.assertEqual(
            [stop.room for stop in report.stops], ["B2", "L120", "AAA"]
        )

    def test_etablissement_mode_without_layout_keeps_the_default_order(self):
        report = _build_report(
            [
                ("501", "Z1", 10, 10.0, "DUPONT Marie"),
                ("502", "A1", 12, 10.0, "MARTIN Paul"),
            ],
            sort_mode=tournee.SORT_ETABLISSEMENT,
        )

        self.assertEqual([stop.room for stop in report.stops], ["Z1", "A1"])

    def test_absent_and_empty_files_fall_back_silently(self):
        absent, absent_message = tournee.read_layout(self.root / "absent.json")
        empty_path = self.root / "vide.json"
        empty_path.write_text("   \n", encoding="utf-8")
        empty, empty_message = tournee.read_layout(empty_path)

        self.assertIsNone(absent)
        self.assertEqual(absent_message, "")
        self.assertIsNone(empty)
        self.assertEqual(empty_message, "")

    def test_invalid_json_returns_a_clear_message_and_falls_back(self):
        path = self.root / "invalide.json"
        path.write_text("{", encoding="utf-8")

        layout, message = tournee.read_layout(path)

        self.assertIsNone(layout)
        self.assertIn("Fichier de repli invalide", message)
        self.assertIn("JSON invalide", message)
        self.assertIn("Tri par défaut utilisé", message)

    def test_invalid_schema_is_refused_with_a_readable_reason(self):
        cases = [
            ({"version": 2}, "version"),
            ({"version": 1, "salles": [{"motif": "L?1", "zone": "A"}]}, "motif"),
            (
                {
                    "version": 1,
                    "zones": [{"id": "A"}],
                    "salles": [{"motif": "L1*", "zone": "B"}],
                },
                "non déclarée",
            ),
            (
                {"version": 1, "zones": [{"id": "ZZ"}]},
                "réutiliser",
            ),
        ]

        for payload, expected in cases:
            with self.subTest(payload=payload):
                with self.assertRaises(tournee.LayoutError) as caught:
                    tournee.parse_layout(payload)
                self.assertIn(expected, str(caught.exception))

    def test_write_and_read_layout_roundtrip_is_human_readable(self):
        layout = tournee.parse_layout(EXAMPLE_LAYOUT)
        path = tournee.write_layout(layout, self.root / "etablissement.json")

        raw = path.read_text(encoding="utf-8")
        self.assertIn('"version": 1', raw)
        self.assertIn("Bâtiment A", raw)
        loaded, message = tournee.read_layout(path)

        self.assertEqual(message, "")
        self.assertIsNotNone(loaded)
        self.assertEqual(tournee.layout_to_dict(loaded), tournee.layout_to_dict(layout))

    def test_form_operations_validate_and_delete(self):
        layout = tournee.new_layout()
        tournee.add_zone(layout, "A1", "Bâtiment A", "20")
        tournee.add_room(layout, "L1*", "A1")

        with self.assertRaises(tournee.LayoutError):
            tournee.add_zone(layout, "a1", "Doublon", 30)
        with self.assertRaises(tournee.LayoutError):
            tournee.add_room(layout, "M1*", "Inconnue")
        with self.assertRaises(tournee.LayoutError):
            tournee.remove_zone(layout, "A1")

        tournee.remove_room(layout, 0)
        tournee.remove_zone(layout, "A1")

        self.assertEqual(layout.zones, {})
        self.assertEqual(layout.rules, [])

    def test_layout_preview_lists_the_final_order(self):
        layout = tournee.parse_layout(EXAMPLE_LAYOUT)
        stops = [
            {"start": "10:15", "end": "11:10", "room": "AAA", "students": [{}]},
            {"start": "10:15", "end": "11:10", "room": "L120", "students": [{}, {}]},
            {"start": "10:15", "end": "11:10", "room": "B2", "students": []},
        ]

        rows = tournee.layout_preview(stops, layout)

        self.assertEqual([row["room"] for row in rows], ["B2", "L120", "AAA"])
        self.assertEqual([row["zone"] for row in rows], ["Bâtiment B", "Bâtiment A — 1er étage", "Salles non déclarées"])


class DbLayoutTests(unittest.TestCase):
    """La base PretGo est la source principale de la disposition."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tournee-layout-db-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "gestion_prets.db"
        self.file = self.root / "etablissement.json"
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "CREATE TABLE parametres ("
                "cle TEXT PRIMARY KEY, valeur TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT INTO parametres (cle, valeur) "
                "VALUES ('autre_reglage', 'garder')"
            )
            conn.commit()
        finally:
            conn.close()

    def _layout(self, zone_id="A1", name="Bâtiment A"):
        return tournee.parse_layout(
            {
                "version": 1,
                "etablissement": "Lycée base",
                "zones": [{"id": zone_id, "nom": name, "ordre": 10}],
                "salles": [{"motif": "L1*", "zone": zone_id}],
                "defaut": {"zone": "ZZ", "nom": "Salles non déclarées"},
            }
        )

    def _setting(self):
        conn = sqlite3.connect(self.db)
        try:
            row = conn.execute(
                "SELECT valeur FROM parametres WHERE cle = ?",
                (tournee.LAYOUT_DB_KEY,),
            ).fetchone()
        finally:
            conn.close()
        return row[0] if row is not None else None

    def test_save_then_read_from_database(self):
        tournee.save_layout(self._layout(), self.db)

        layout, message = tournee.read_layout(self.file, db_path=self.db)

        self.assertEqual(message, "")
        self.assertIsNotNone(layout)
        self.assertEqual(layout.origin, "base PretGo")
        self.assertEqual(layout.etablissement, "Lycée base")
        self.assertEqual(layout.zones["a1"].nom, "Bâtiment A")

    def test_database_wins_over_file(self):
        tournee.write_layout(self._layout("F1", "Fichier"), self.file)
        tournee.save_layout(self._layout("B1", "Base"), self.db)

        layout, message = tournee.read_layout(self.file, db_path=self.db)

        self.assertEqual(message, "")
        self.assertEqual(layout.zones["b1"].nom, "Base")
        self.assertNotIn("f1", layout.zones)

    def test_file_is_used_when_database_has_no_setting(self):
        tournee.write_layout(self._layout("F1", "Fichier"), self.file)

        layout, message = tournee.read_layout(self.file, db_path=self.db)

        self.assertEqual(message, "")
        self.assertEqual(layout.origin, str(self.file))
        self.assertEqual(layout.zones["f1"].nom, "Fichier")

    def test_invalid_database_falls_back_to_file(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) "
                "VALUES (?, ?)",
                (tournee.LAYOUT_DB_KEY, "{"),
            )
            conn.commit()
        finally:
            conn.close()
        tournee.write_layout(self._layout("F1", "Fichier"), self.file)

        layout, message = tournee.read_layout(self.file, db_path=self.db)

        self.assertIsNotNone(layout)
        self.assertEqual(layout.zones["f1"].nom, "Fichier")
        self.assertIn("Configuration en base invalide", message)
        self.assertIn("Fichier de repli utilisé", message)

    def test_invalid_database_and_file_fall_back_to_default(self):
        conn = sqlite3.connect(self.db)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO parametres (cle, valeur) "
                "VALUES (?, ?)",
                (tournee.LAYOUT_DB_KEY, "{"),
            )
            conn.commit()
        finally:
            conn.close()
        self.file.write_text("{", encoding="utf-8")

        layout, message = tournee.read_layout(self.file, db_path=self.db)

        self.assertIsNone(layout)
        self.assertIn("Configuration en base invalide", message)
        self.assertIn("Tri par défaut utilisé", message)

    def test_save_keeps_a_single_row_and_other_settings(self):
        tournee.save_layout(self._layout("A1"), self.db)
        tournee.save_layout(self._layout("B1"), self.db)

        conn = sqlite3.connect(self.db)
        try:
            rows = conn.execute(
                "SELECT cle, valeur FROM parametres ORDER BY cle"
            ).fetchall()
        finally:
            conn.close()

        self.assertEqual(
            [row[0] for row in rows],
            ["autre_reglage", tournee.LAYOUT_DB_KEY],
        )
        self.assertEqual(rows[0][1], "garder")
        self.assertIn("\"id\":\"B1\"", rows[1][1])

    def test_save_refuses_an_incoherent_layout_without_writing(self):
        incoherent = tournee.Layout(
            zones={tournee._normalize("ZZ"): tournee.Zone(id="ZZ")}
        )

        with self.assertRaises(tournee.LayoutError):
            tournee.save_layout(incoherent, self.db)

        self.assertIsNone(self._setting())

    def test_export_json_is_reloadable_and_uses_the_schema(self):
        layout = self._layout()

        text = tournee.layout_to_json(layout)
        reloaded = tournee.parse_layout_text(text)
        payload = json.loads(text)

        self.assertEqual(
            tournee.layout_to_dict(reloaded), tournee.layout_to_dict(layout)
        )
        self.assertEqual(
            list(payload),
            ["version", "etablissement", "zones", "salles", "defaut"],
        )
        self.assertEqual(payload["version"], 1)

    def test_parse_layout_text_rejects_invalid_json(self):
        with self.assertRaises(tournee.LayoutError) as caught:
            tournee.parse_layout_text("{")

        self.assertIn("JSON invalide", str(caught.exception))


class TourneeSortCliTests(unittest.TestCase):
    def test_cli_accepts_tri_and_layout(self):
        args = tournee_cli.parse_args(
            ["--tri", "etablissement", "--layout", "etablissement.json"]
        )

        self.assertEqual(args.tri, "etablissement")
        self.assertEqual(args.layout_file, "etablissement.json")

    def test_cli_defaults_to_heure_salle(self):
        args = tournee_cli.parse_args([])

        self.assertEqual(args.tri, tournee.DEFAULT_SORT_MODE)
        self.assertIsNone(args.layout_file)

    def test_cli_refuses_an_unknown_sort_mode(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                tournee_cli.parse_args(["--tri", "inconnu"])


if __name__ == "__main__":
    unittest.main()
