"""Turmas, choque de horário e verificações de matrícula (RF-41, RN-08)."""

import pytest

from gradeflow.domain.enrollment import Choice, EnrollmentPolicy
from gradeflow.domain.offering import (
    ClassSection, TimeSlot, Weekday, find_clashes,
)
from gradeflow.domain.shared import ValidationError
from tests.domain.builders import disc


def section(sid, discipline="D1", slots=(("SEG", "10:00", "12:00"),),
            capacity=40, code=None):
    return ClassSection(sid, discipline, code or sid.upper(), "2026.2",
                        capacity,
                        tuple(TimeSlot(Weekday(d), s, e)
                              for d, s, e in slots))


def test_overlapping_slots():
    a = TimeSlot(Weekday.SEG, "10:00", "12:00")
    assert a.overlaps(TimeSlot(Weekday.SEG, "11:00", "13:00"))
    assert not a.overlaps(TimeSlot(Weekday.SEG, "12:00", "14:00"))
    assert not a.overlaps(TimeSlot(Weekday.TER, "10:00", "12:00"))


@pytest.mark.parametrize("start,end", [("12:00", "10:00"), ("25:00", "26:00"),
                                       ("10h", "12h")])
def test_invalid_time_slot(start, end):
    with pytest.raises(ValidationError):
        TimeSlot(Weekday.SEG, start, end)


def test_capacity_cannot_be_negative():
    with pytest.raises(ValidationError):
        section("s1", capacity=-5)
    assert section("s2", capacity=0).capacity == 0  # turma sem vagas


def test_section_needs_slot_and_code():
    with pytest.raises(ValidationError):
        section("s1", slots=())
    with pytest.raises(ValidationError):
        section("s1", code=" ")


def test_find_clashes():
    a = section("a")
    b = section("b", slots=(("SEG", "11:00", "13:00"),))
    c = section("c", slots=(("TER", "10:00", "12:00"),))
    clashes = find_clashes(a, [b, c])
    assert [x.other.id for x in clashes] == ["b"]
    assert "Seg 10:00–12:00" in clashes[0].describe()


NAMES = {"D1": "Disc 1", "D2": "Disc 2", "PRE": "Base", "CO": "Junto"}


def test_enrollment_without_seats_is_blocked():
    choice = Choice(disc("D1"), section("a", capacity=1), enrolled=1)
    [result] = EnrollmentPolicy(NAMES).evaluate([choice], set(), [])
    assert not result.ok
    assert "sem vagas" in result.problems[0]


def test_full_section_ok_when_already_enrolled():
    choice = Choice(disc("D1"), section("a", capacity=1), enrolled=1,
                    already_mine=True)
    [result] = EnrollmentPolicy(NAMES).evaluate([choice], set(), [])
    assert result.ok


def test_enrollment_clash_between_choices():
    c1 = Choice(disc("D1"), section("a"), 0)
    c2 = Choice(disc("D2"), section("b", "D2"), 0)
    results = EnrollmentPolicy(NAMES).evaluate([c1, c2], set(), [])
    assert all("Choque de horário" in r.problems[0] for r in results)


def test_enrollment_clash_with_existing_enrollment():
    c1 = Choice(disc("D1"), section("a"), 0)
    [result] = EnrollmentPolicy(NAMES).evaluate(
        [c1], set(), [section("x", "D9")])
    assert not result.ok


def test_enrollment_requires_completed_prerequisite():
    choice = Choice(disc("D1", pre=["PRE"]), section("a"), 0)
    [result] = EnrollmentPolicy(NAMES).evaluate([choice], {"PRE"}, [])
    assert "Pré-requisito" in result.problems[0]
    [result] = EnrollmentPolicy(NAMES).evaluate([choice], set(), [])
    assert result.ok


def test_corequisite_satisfied_by_concurrent_choice():
    main = Choice(disc("D1", co=["CO"]), section("a"), 0)
    [alone] = EnrollmentPolicy(NAMES).evaluate([main], {"CO"}, [])
    assert not alone.ok
    co = Choice(disc("CO"), section("b", "CO", (("TER", "08:00", "10:00"),)),
                0)
    results = EnrollmentPolicy(NAMES).evaluate([main, co], {"CO"}, [])
    assert all(r.ok for r in results)
