"""Tests dédiés à la tournée P28 : journée entière, pause, EPS, adultes.

Aucun réseau, aucun compte Pronote : la passerelle est injectée. Les tests
vérifient les règles demandées, pas seulement le rendu de la page.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import unittest
from types import SimpleNamespace

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tournee_lib import (  # noqa: E402
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    NO_KNOWN_PLACE,
    NO_ROOM_LABEL,
    Person,
    PronoteGateway,
    Student,
    build_report,
    normalize_day_range,
    report_to_dict,
)

DAY = dt.date(2026, 12, 7)


def lesson(
    start_h: int,
    start_m: int,
    end_h: int,
    end_m: int,
    *,
    subject: str = "Mathématiques",
    room: str = "L120",
    teacher: str = "M. MARTIN Eric",
    canceled: bool = False,
):
    return SimpleNamespace(
        start=dt.datetime.combine(DAY, dt.time(start_h, start_m)),
        end=dt.datetime.combine(DAY, dt.time(end_h, end_m)),
        subject=subject,
        teacher=teacher,
        room=room,
        group="",
        canceled=canceled,
    )


def summarize(lessons, at_dt):
    current = [
        item
        for item in lessons
        if not item.canceled and item.end is not None and item.start <= at_dt < item.end
    ]
    future = sorted(
        [
            item
            for item in lessons
            if not item.canceled and item.start >= at_dt
        ],
        key=lambda item: item.start,
    )
    canceled = [
        item
        for item in lessons
        if item.canceled and item.end is not None and item.start <= at_dt < item.end
    ]
    return current, (future[0] if future else None), canceled


CLASSES = [SimpleNamespace(id="1", name="506")]
ROSTER = [SimpleNamespace(student_id="s1", name="DUPONT Marie", class_name="506")]


def gateway(
    lessons,
    *,
    personnel=(),
    person_lessons=None,
    person_status="ok",
):
    def person_timetable(person, day):
        if person_status != "ok":
            return SimpleNamespace(
                status=person_status, lessons=[], attempts=[]
            )
        return SimpleNamespace(
            status="ok", lessons=list(person_lessons or []), attempts=[]
        )

    return PronoteGateway(
        classes=CLASSES,
        class_kinds={"1": 1},
        roster=lambda class_obj, kind: ROSTER,
        timetable=lambda hit, day: SimpleNamespace(
            status="ok", lessons=list(lessons), attempts=[]
        ),
        summarize=summarize,
        personnel=lambda: (list(personnel), 1),
        person_timetable=person_timetable,
    )


def student(nom="DUPONT", prenom="Marie", classe="506", key="x"):
    return Student(key=key, nom=nom, prenom=prenom, classe=classe)


def report_for(
    ctx,
    *,
    at=dt.time(10, 30),
    people=None,
    fallback="",
    start=None,
    end=None,
):
    return build_report(
        people or [student()],
        ctx,
        DAY,
        at,
        total_students=1,
        day_start=start,
        day_end=end,
        fallback_place=fallback,
    )


class DayRangeTests(unittest.TestCase):
    def test_default_range_is_the_whole_school_day(self):
        self.assertEqual(DEFAULT_DAY_START, dt.time(8, 0))
        self.assertEqual(DEFAULT_DAY_END, dt.time(18, 0))
        self.assertIsNone(normalize_day_range(None, None))
        self.assertIsNone(normalize_day_range(dt.time(18, 0), dt.time(8, 0)))

    def test_default_window_keeps_every_lesson_between_8_and_18(self):
        lessons = [
            lesson(7, 45, 8, 30),
            lesson(9, 0, 10, 0, room="L120"),
            lesson(17, 30, 18, 15, room="B2"),
            lesson(18, 5, 19, 0, room="C3"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(8, 0),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(
            [stop.start.strftime("%H:%M") for stop in report.stops],
            ["07:45", "09:00", "17:30"],
        )
        self.assertEqual(
            [stop.room for stop in report.stops], ["L120", "L120", "B2"]
        )
        self.assertEqual(report.day_start, dt.time(8, 0))
        self.assertEqual(report.day_end, dt.time(18, 0))

    def test_finished_lessons_do_not_clutter_the_route(self):
        lessons = [
            lesson(8, 5, 9, 0),
            lesson(10, 15, 11, 10, room="B2"),
            lesson(17, 15, 18, 0, room="L120"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(10, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(
            [stop.start.strftime("%H:%M") for stop in report.stops],
            ["10:15", "17:15"],
        )

    def test_instant_mode_is_still_available(self):
        lessons = [lesson(9, 0, 10, 0), lesson(14, 0, 15, 0, room="B2")]
        report = report_for(gateway(lessons), at=dt.time(9, 30))

        self.assertEqual(len(report.stops), 1)
        self.assertEqual(report.stops[0].room, "L120")
        self.assertEqual(report.stops[0].entries[0].status, "en_cours")
        self.assertIsNone(report.day_start)


class PauseTests(unittest.TestCase):
    def test_pause_without_room_proposes_the_next_known_classroom(self):
        lessons = [
            lesson(11, 0, 12, 0, room="L120"),
            lesson(12, 15, 13, 0, subject="PAUSE MERIDIENNE", room=""),
            lesson(13, 30, 15, 0, room="B2"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(12, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(len(report.off_pause), 1)
        entry = report.off_pause[0]
        self.assertTrue(entry.deduction)
        self.assertEqual(entry.recommended_room, "B2")
        self.assertIn("Déduction", entry.recommendation)
        self.assertIn("13:30", entry.recommendation)

    def test_pause_with_a_room_uses_that_room(self):
        lessons = [
            lesson(12, 15, 13, 0, subject="PAUSE MERIDIENNE", room="CANTINE"),
            lesson(13, 30, 15, 0, room="B2"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(12, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.off_pause[0]
        self.assertEqual(entry.recommended_room, "CANTINE")
        self.assertIn("CANTINE", entry.recommendation)
        self.assertNotIn("B2", entry.recommendation)

    def test_pause_in_a_gym_is_not_proposed_as_an_inside_place(self):
        lessons = [
            lesson(12, 15, 13, 0, subject="PAUSE MÉRIDIENNE", room="GYMNASE"),
            lesson(13, 30, 15, 0, room="B2"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(12, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.off_pause[0]
        self.assertEqual(entry.recommended_room, "B2")
        self.assertNotIn("GYMNASE", entry.recommendation)

    def test_pause_without_any_known_place_says_so(self):
        lessons = [
            lesson(12, 15, 13, 0, subject="PAUSE MERIDIENNE", room=""),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(12, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.off_pause[0]
        self.assertFalse(entry.deduction)
        self.assertEqual(entry.recommended_room, "")
        self.assertEqual(entry.recommendation, NO_KNOWN_PLACE)


class EpsTests(unittest.TestCase):
    def test_eps_never_sends_to_an_unqualified_gym_and_uses_the_next_class(self):
        lessons = [
            lesson(10, 0, 11, 0, subject="EPS", room="GYMNASE"),
            lesson(11, 30, 12, 30, room="L120"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(10, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.off_eps[0]
        self.assertTrue(entry.deduction)
        self.assertEqual(entry.recommended_room, "L120")
        self.assertNotIn("GYMNASE", entry.recommendation)

    def test_eps_without_a_next_class_has_no_invented_place(self):
        lessons = [lesson(10, 0, 11, 0, subject="EPS", room="GYMNASE")]
        report = report_for(
            gateway(lessons),
            at=dt.time(10, 30),
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.off_eps[0]
        self.assertFalse(entry.deduction)
        self.assertEqual(entry.recommended_room, "")
        self.assertEqual(entry.recommendation, NO_KNOWN_PLACE)


class AdultTests(unittest.TestCase):
    def _teacher(self, identifier="3"):
        return Person(
            name="M. MARTIN Eric",
            kind="professeur",
            category="professeur",
            label="Professeur",
            identifier=identifier,
        )

    def _staff(self, function="Proviseure adjointe", identifier="9"):
        return Person(
            name="Mme DURAND Sophie",
            kind="personnel",
            category="personnel_de_direction",
            label="Personnel de direction",
            function=function,
            identifier=identifier,
        )

    def test_teacher_current_staff_room_is_used_and_flagged(self):
        teacher = self._teacher()
        lessons = [
            lesson(9, 0, 10, 0, room="L120"),
            lesson(10, 0, 12, 0, subject="Disponibilité", room="Salle des professeurs"),
        ]
        report = report_for(
            gateway(lessons, personnel=[teacher], person_lessons=lessons),
            at=dt.time(10, 30),
            people=[student("MARTIN", "Eric", "", "prof")],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        staff_stops = [
            stop for stop in report.stops if stop.room == "Salle des professeurs"
        ]
        self.assertEqual(len(staff_stops), 1)
        self.assertTrue(staff_stops[0].entries[0].staff_room)
        self.assertEqual(staff_stops[0].entries[0].status, "en_cours")

    def test_free_teacher_gets_the_staff_room_first_as_a_deduction(self):
        teacher = self._teacher()
        lessons = [
            lesson(10, 0, 12, 0, subject="Disponibilité", room="Salle des professeurs"),
            lesson(14, 0, 16, 0, room="B2"),
        ]
        report = report_for(
            gateway(lessons, personnel=[teacher], person_lessons=lessons),
            at=dt.time(12, 30),
            people=[student("MARTIN", "Eric", "", "prof")],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(report.stops[0].room, "Salle des professeurs")
        entry = report.stops[0].entries[0]
        self.assertTrue(entry.deduction)
        self.assertTrue(entry.staff_room)
        self.assertEqual(entry.status, "deduction")
        self.assertEqual(entry.recommended_room, "Salle des professeurs")
        self.assertIn("B2", [stop.room for stop in report.stops])

    def test_personnel_without_room_uses_the_configured_fallback(self):
        staff = self._staff()
        report = report_for(
            gateway([], personnel=[staff]),
            at=dt.time(10, 0),
            people=[student("DURAND", "Sophie", "", "staff")],
            fallback="Vie scolaire",
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(len(report.personnel), 1)
        entry = report.personnel[0]
        self.assertTrue(entry.fallback)
        self.assertEqual(entry.recommended_room, "Vie scolaire")
        self.assertIn("Lieu de repli", entry.recommendation)
        self.assertEqual(report.stops, [])

    def test_personnel_without_fallback_says_sans_salle(self):
        staff = self._staff()
        report = report_for(
            gateway([], personnel=[staff]),
            at=dt.time(10, 0),
            people=[student("DURAND", "Sophie", "", "staff")],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.personnel[0]
        self.assertFalse(entry.fallback)
        self.assertEqual(entry.recommended_room, "")
        self.assertIn("Sans salle", entry.recommendation)
        self.assertIn("aucun lieu de repli configuré", entry.recommendation)

    def test_teacher_and_personnel_are_handled_differently(self):
        teacher = self._teacher()
        staff = self._staff()
        teacher_lessons = [lesson(10, 0, 11, 0, room="L120")]
        report = report_for(
            gateway(
                [],
                personnel=[teacher, staff],
                person_lessons=teacher_lessons,
            ),
            at=dt.time(10, 30),
            people=[
                student("MARTIN", "Eric", "", "prof"),
                student("DURAND", "Sophie", "", "staff"),
            ],
            fallback="Vie scolaire",
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual([stop.room for stop in report.stops], ["L120"])
        self.assertEqual(len(report.personnel), 1)
        self.assertEqual(report.personnel[0].student.name, "DURAND Sophie")
        self.assertEqual(report.personnel[0].recommended_room, "Vie scolaire")

    def test_teacher_without_an_identifier_is_never_sent_to_personnel_fallback(self):
        teacher = self._teacher(identifier="")
        report = report_for(
            gateway([], personnel=[teacher]),
            at=dt.time(10, 0),
            people=[student("MARTIN", "Eric", "", "prof")],
            fallback="Vie scolaire",
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.personnel[0]
        self.assertEqual(entry.recommended_room, "")
        self.assertFalse(entry.fallback)
        self.assertIn("Sans salle", entry.recommendation)
        self.assertNotIn("Vie scolaire", entry.recommendation)

    def test_teacher_deduction_does_not_jump_before_a_current_lesson(self):
        teacher = self._teacher()
        staff_lessons = [
            lesson(10, 0, 12, 0, subject="Disponibilité", room="Salle des professeurs")
        ]
        report = report_for(
            gateway(
                [lesson(12, 15, 13, 0, room="L120")],
                personnel=[teacher],
                person_lessons=staff_lessons,
            ),
            at=dt.time(12, 30),
            people=[
                student("MARTIN", "Eric", "", "prof"),
                student(),
            ],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(report.stops[0].start.strftime("%H:%M"), "12:15")
        self.assertTrue(report.stops[0].entries[0].status == "en_cours")
        staff = [stop for stop in report.stops if stop.room == "Salle des professeurs"]
        self.assertEqual(len(staff), 1)
        self.assertTrue(staff[0].entries[0].deduction)

    def test_teacher_without_a_usable_timetable_does_not_invent_a_room(self):
        teacher = self._teacher()
        report = report_for(
            gateway([], personnel=[teacher], person_status="refused"),
            at=dt.time(10, 0),
            people=[student("MARTIN", "Eric", "", "prof")],
            fallback="Vie scolaire",
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        entry = report.personnel[0]
        self.assertEqual(entry.recommended_room, "")
        self.assertFalse(entry.fallback)
        self.assertIn("emploi du temps du professeur indisponible", entry.recommendation)
        self.assertNotIn("Vie scolaire", entry.recommendation)

    def test_teacher_without_a_known_room_stays_visible_with_its_reason(self):
        teacher = self._teacher()
        report = report_for(
            gateway([], personnel=[teacher], person_lessons=[]),
            at=dt.time(10, 0),
            people=[student("MARTIN", "Eric", "", "prof")],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(report.stops, [])
        self.assertEqual(len(report.personnel), 1)
        self.assertEqual(len(report.sans_salle), 1)
        entry = report.sans_salle[0]
        self.assertEqual(entry.student.name, "MARTIN Eric")
        self.assertEqual(entry.recommended_room, "")
        line = report_to_dict(report)["sans_salle"][0]
        self.assertTrue(line["sans_salle"])
        self.assertIn(
            "aucun cours ni salle des professeurs", line["sans_salle_raison"]
        )

    def test_teacher_without_a_timetable_says_the_reason(self):
        teacher = self._teacher(identifier="")
        report = report_for(
            gateway([], personnel=[teacher]),
            at=dt.time(10, 0),
            people=[student("MARTIN", "Eric", "", "prof")],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        line = report_to_dict(report)["sans_salle"][0]
        self.assertIn("aucun emploi du temps de professeur", line["sans_salle_raison"])

    def test_duplicate_identifier_of_a_teacher_gives_one_visible_line(self):
        teacher = Person(
            name="M. DORN Daniel",
            kind="professeur",
            category="professeur",
            label="Professeur",
            identifier="7",
        )
        doublon = student("#DORN", "", "#DORN", "b")
        doublon.materiel = ["Badge"]
        complet = student("DORN", "Daniel", "", "a")
        complet.materiel = ["Calculatrice"]
        report = report_for(
            gateway([], personnel=[teacher], person_lessons=[]),
            at=dt.time(10, 0),
            people=[doublon, complet],
            start=DEFAULT_DAY_START,
            end=DEFAULT_DAY_END,
        )

        self.assertEqual(len(report.personnel), 1)
        self.assertEqual(len(report.sans_salle), 1)
        entry = report.sans_salle[0]
        self.assertEqual(entry.student.name, "DORN Daniel")
        self.assertEqual(sorted(entry.student.materiel), ["Badge", "Calculatrice"])
        self.assertIn("#DORN", entry.duplicate_note)
        line = report_to_dict(report)["sans_salle"][0]
        self.assertIn("#DORN", line["duplicate_note"])

    def test_duplicate_records_of_the_same_lesson_do_not_duplicate_a_stop(self):
        teacher = self._teacher()
        lessons = [lesson(10, 0, 11, 0, room="L120", teacher="M. MARTIN Eric")]
        report = report_for(
            gateway([], personnel=[teacher], person_lessons=lessons),
            at=dt.time(10, 30),
            people=[
                student("MARTIN", "Eric", "", "a"),
                student("#MARTIN", "", "#MARTIN", "b"),
            ],
        )

        self.assertEqual(len(report.stops), 1)
        self.assertEqual(len(report.stops[0].entries), 1)
        self.assertIn("#MARTIN", report.stops[0].entries[0].duplicate_note)

    def test_lesson_without_a_room_is_labelled_salle_inconnue(self):
        report = report_for(
            gateway([lesson(10, 0, 11, 0, room="")]), at=dt.time(10, 30)
        )

        self.assertEqual(report.stops[0].room, NO_ROOM_LABEL)
        self.assertIn(
            "salle non précisée", report.stops[0].entries[0].recommendation
        )


if __name__ == "__main__":
    unittest.main()
