import datetime as dt
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tournee
import whereis


class FakeClass:
    def __init__(self, name: str):
        self.name = name
        self.id = name


def context(classes):
    return SimpleNamespace(
        classes=[FakeClass(name) for name in classes],
        client=None,
        period=None,
        class_kinds={},
    )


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


if __name__ == "__main__":
    unittest.main()
