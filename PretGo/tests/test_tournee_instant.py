"""Tests de la tournee a l'heure de depart (P30).

Le mode principal est un instant : une seule salle par personne. La duree ne
cree aucun arret, elle signale seulement un changement de salle ou une fin de
cours pendant le parcours. La journee complete reste reservee a l'impression.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from tournee_lib import (  # noqa: E402
    DEFAULT_TOURNEE_MINUTES,
    MODE_INSTANT,
    MODE_WINDOW,
    Person,
    PronoteGateway,
    Student,
    build_report,
    normalize_tournee_minutes,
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
        [item for item in lessons if not item.canceled and item.start >= at_dt],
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


def gateway(lessons, *, personnel=(), person_lessons=None, person_status="ok"):
    def person_timetable(person, day):
        if person_status != "ok":
            return SimpleNamespace(status=person_status, lessons=[], attempts=[])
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


def report_for(ctx, *, at=dt.time(10, 30), students=None, minutes=45, start=None, end=None):
    return build_report(
        students or [student()],
        ctx,
        DAY,
        at,
        total_students=len(students or [student()]),
        day_start=start,
        day_end=end,
        tournee_minutes=minutes,
    )


class InstantModeTests(unittest.TestCase):
    def test_one_entry_per_student_across_several_lessons(self):
        lessons = [
            lesson(9, 0, 10, 0, room="L120"),
            lesson(10, 10, 11, 0, room="B2"),
            lesson(14, 0, 15, 0, room="C3"),
        ]
        report = report_for(gateway(lessons), at=dt.time(10, 15))

        names = [
            entry.student.name
            for stop in report.stops
            for entry in stop.entries
        ]
        self.assertEqual(names, ["DUPONT Marie"])
        self.assertEqual(len(report.stops), 1)
        self.assertEqual(report.stops[0].room, "B2")
        self.assertEqual(report.mode, MODE_INSTANT)
        self.assertIsNone(report.day_start)

    def test_room_change_is_signalled_without_adding_a_stop(self):
        lessons = [
            lesson(10, 0, 11, 5, room="L120"),
            lesson(10, 30, 11, 30, room="B2"),
        ]
        report = report_for(gateway(lessons), at=dt.time(10, 10), minutes=45)

        self.assertEqual(len(report.stops), 1)
        entry = report.stops[0].entries[0]
        self.assertEqual(entry.room_change, {"at": "10:30", "room": "B2"})
        payload = report_to_dict(report)["stops"][0]["students"][0]
        self.assertEqual(payload["room_change"], {"at": "10:30", "room": "B2"})

    def test_no_room_change_when_the_room_stays_the_same(self):
        lessons = [
            lesson(10, 0, 11, 5, room="L120"),
            lesson(10, 30, 11, 30, room="L120"),
        ]
        report = report_for(gateway(lessons), at=dt.time(10, 10), minutes=45)

        self.assertIsNone(report.stops[0].entries[0].room_change)

    def test_outside_room_is_never_a_room_change(self):
        lessons = [
            lesson(10, 0, 11, 5, room="L120"),
            lesson(10, 30, 11, 30, room="GYMNASE"),
        ]
        report = report_for(gateway(lessons), at=dt.time(10, 10), minutes=45)

        self.assertIsNone(report.stops[0].entries[0].room_change)

    def test_course_ending_before_the_tour_ends_is_signalled(self):
        lessons = [lesson(10, 0, 10, 20, room="L120")]
        report = report_for(gateway(lessons), at=dt.time(10, 10), minutes=45)

        entry = report.stops[0].entries[0]
        self.assertEqual(entry.ends_before_tour, "10:20")
        payload = report_to_dict(report)["stops"][0]["students"][0]
        self.assertEqual(payload["ends_before_tour"], "10:20")

    def test_course_ending_after_the_tour_is_not_signalled(self):
        lessons = [lesson(10, 0, 11, 30, room="L120")]
        report = report_for(gateway(lessons), at=dt.time(10, 10), minutes=45)

        self.assertEqual(report.stops[0].entries[0].ends_before_tour, "")

    def test_duration_is_limited_to_the_three_choices(self):
        self.assertEqual(normalize_tournee_minutes(30), 30)
        self.assertEqual(normalize_tournee_minutes("60"), 60)
        self.assertEqual(normalize_tournee_minutes(20), DEFAULT_TOURNEE_MINUTES)
        self.assertEqual(normalize_tournee_minutes(None), DEFAULT_TOURNEE_MINUTES)
        self.assertEqual(DEFAULT_TOURNEE_MINUTES, 45)

    def test_payload_exposes_the_instant_mode_and_duration(self):
        report = report_for(gateway([lesson(10, 0, 11, 0)]), at=dt.time(10, 10))
        payload = report_to_dict(report)

        self.assertEqual(payload["mode"], MODE_INSTANT)
        self.assertEqual(payload["tournee_minutes"], 45)
        self.assertNotIn("day_start", payload)
        self.assertIn("pause_notice", payload)


class PauseNoticeTests(unittest.TestCase):
    PAUSE_LESSONS = [
        lesson(11, 0, 12, 0, room="L120"),
        lesson(12, 15, 13, 0, subject="PAUSE MERIDIENNE", room=""),
        lesson(13, 30, 15, 0, room="B2"),
    ]

    def test_pause_banner_proposes_the_resume_time(self):
        report = report_for(gateway(self.PAUSE_LESSONS), at=dt.time(12, 30))

        notice = report.pause_notice
        self.assertTrue(notice["active"])
        self.assertEqual(notice["resume_at"], "13:00")
        self.assertIn("Reprendre à 13:00", notice["message"])
        payload = report_to_dict(report)
        self.assertTrue(payload["pause_notice"]["active"])

    def test_personnel_is_not_counted_in_the_pause_denominator(self):
        person = Person(
            name="DURAND Sophie",
            kind="personnel",
            function="Proviseure adjointe",
            category="personnel_de_direction",
            label="Personnel de direction",
            identifier="9",
        )
        ctx = gateway(self.PAUSE_LESSONS, personnel=[person])
        report = build_report(
            [student(), student(nom="DURAND", prenom="Sophie", classe="")],
            ctx,
            DAY,
            dt.time(12, 30),
            total_students=2,
            tournee_minutes=45,
        )

        notice = report.pause_notice
        self.assertEqual(notice["total"], 1)
        self.assertEqual(notice["count"], 1)
        self.assertTrue(notice["active"])

    def test_no_banner_outside_the_pause(self):
        report = report_for(gateway([lesson(10, 0, 11, 0)]), at=dt.time(10, 10))

        self.assertFalse(report.pause_notice["active"])

    def test_window_mode_has_no_pause_banner(self):
        report = report_for(
            gateway(self.PAUSE_LESSONS),
            at=dt.time(12, 30),
            start=dt.time(8, 0),
            end=dt.time(18, 0),
        )

        self.assertEqual(report.mode, MODE_WINDOW)
        self.assertFalse(report.pause_notice["active"])
        self.assertEqual(report.pause_notice["at"], "")
        self.assertEqual(report.pause_notice["resume_at"], "")
        self.assertNotIn("tournee_minutes", report_to_dict(report))


class WindowModeTests(unittest.TestCase):
    def test_planning_keeps_every_lesson_and_no_tour_signals(self):
        lessons = [
            lesson(9, 0, 10, 0, room="L120"),
            lesson(10, 15, 11, 10, room="B2"),
        ]
        report = report_for(
            gateway(lessons),
            at=dt.time(9, 30),
            start=dt.time(8, 0),
            end=dt.time(18, 0),
        )

        self.assertEqual([stop.room for stop in report.stops], ["L120", "B2"])
        self.assertTrue(all(entry.room_change is None for stop in report.stops for entry in stop.entries))
        payload = report_to_dict(report)
        self.assertEqual(payload["mode"], MODE_WINDOW)
        self.assertEqual(payload["day_start"], "08:00")
        self.assertEqual(payload["day_end"], "18:00")


class ServiceDefaultTests(unittest.TestCase):
    def test_service_forwards_the_instant_and_the_duration(self):
        import tournee_service

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                tournee_service, "run_tournee", return_value={"stops": []}
            ) as run:
                tournee_service.clear_cache()
                tournee_service.get_tournee(
                    Path(tmp) / "service.db",
                    DAY,
                    dt.time(10, 30),
                    gateway_factory=lambda day: object(),
                    tournee_minutes=60,
                )

        _args, kwargs = run.call_args
        self.assertIsNone(kwargs["day_start"])
        self.assertIsNone(kwargs["day_end"])
        self.assertEqual(kwargs["tournee_minutes"], 60)


class PersonInstantTests(unittest.TestCase):
    def test_coteaching_keeps_a_single_entry_per_teacher(self):
        person_lessons = [
            lesson(10, 0, 11, 0, room="L120"),
            lesson(10, 0, 11, 0, room="B2"),
        ]
        people = [
            Person(
                name="DUPONT Marie",
                kind="professeur",
                function="Professeur de mathematiques",
                category="professeur",
                label="Professeur",
                identifier="T1",
            )
        ]
        ctx = gateway([], personnel=people, person_lessons=person_lessons)
        report = build_report(
            [student(classe="")],
            ctx,
            DAY,
            dt.time(10, 30),
            total_students=1,
            tournee_minutes=45,
        )

        entries = [entry for stop in report.stops for entry in stop.entries]
        self.assertEqual(len(entries), 1)

    def test_teacher_staff_room_is_still_prioritary(self):
        person_lessons = [
            lesson(9, 0, 10, 0, room="SALLE DES PROFESSEURS"),
        ]
        people = [
            Person(
                name="DUPONT Marie",
                kind="professeur",
                function="Professeur de mathematiques",
                category="professeur",
                label="Professeur",
                identifier="T1",
            )
        ]
        ctx = gateway([], personnel=people, person_lessons=person_lessons)
        report = build_report(
            [student(classe="")],
            ctx,
            DAY,
            dt.time(10, 30),
            total_students=1,
            tournee_minutes=45,
        )

        entries = [
            entry
            for stop in report.stops
            for entry in stop.entries
        ]
        self.assertEqual(len(entries), 1)
        self.assertTrue(entries[0].staff_room)
        self.assertEqual(entries[0].recommended_room, "SALLE DES PROFESSEURS")


if __name__ == "__main__":
    unittest.main()
