"""Catálogo, matrícula, salvos e oferta (4.4 a 4.7)."""

import pytest

from gradeflow.application.offering import SectionData
from gradeflow.domain.shared import (
    ConfirmationRequired, DomainError, NotFoundError, PermissionDenied,
    ValidationError,
)

TERM = "2026.2"


def section_id(disc, code):
    return f"{TERM}-{disc}-{code}"


def _disc(view, discipline_id):
    return next(d for d in view["disciplines"]
                if d["discipline_id"] == discipline_id)


# ----------------------------------------------------------------- catálogo
def test_catalog_lists_current_period_disciplines(container, student):
    view = container.catalog.view(student, "cc")
    ids = [d["discipline_id"] for d in view["disciplines"]]
    assert set(ids) == {"MAT1161", "INF1005", "MAT1200", "INF1007",
                        "LET1040"}
    assert view["total_credits"] == 18
    full = next(s for s in _disc(view, "INF1007")["sections"]
                if s["code"] == "3YA")
    assert full["available"] == 0  # ocupada pela matrícula do colega


def test_select_section_without_seats_is_blocked(container, student):
    with pytest.raises(DomainError) as exc:
        container.catalog.select(student, "cc", "INF1007",
                                 section_id("INF1007", "3YA"))
    assert exc.value.code == "sem_vagas"


def _add_section(container, disc, code, day, start, end, capacity=30):
    from gradeflow.domain.offering import ClassSection, TimeSlot, Weekday
    section = ClassSection(section_id(disc, code), disc, code, TERM,
                           capacity, (TimeSlot(Weekday(day), start, end),))
    container.repos.sections.add(section)
    return section.id


def test_select_clashing_section_reports_conflict(container, student):
    container.catalog.select(student, "cc", "MAT1161",
                             section_id("MAT1161", "3VA"))  # Seg/Qua 8-10
    clashing = _add_section(container, "LET1040", "3ZB", "SEG",
                            "09:00", "11:00")
    with pytest.raises(DomainError) as exc:
        container.catalog.select(student, "cc", "LET1040", clashing)
    assert exc.value.code == "choque_horario"
    [conflict] = exc.value.details["conflitos"]
    assert conflict["outra_turma"] == "3VA"
    assert conflict["outra_disciplina"] == "Cálculo 1"
    assert conflict["horario"] == "Seg 09:00–11:00"
    view = container.catalog.view(student, "cc")
    assert not any(s["selected"]
                   for s in _disc(view, "LET1040")["sections"])


def test_discipline_without_sections_is_flagged(container, student):
    view = container.planning.view(student, "cc")
    item = next(i for i in view["items"] if i["name"] == "Cálculo 3")
    container.planning.move(student, "cc", item["id"], 2)
    container.repos.sections.db.collection("sections").pop(
        section_id("LET1040", "3ZA"))
    catalog = container.catalog.view(student, "cc")
    assert _disc(catalog, "LET1040")["no_sections"] is True


def test_catalog_does_not_change_graph(container, student):
    before = container.planning.view(student, "cc")
    container.catalog.view(student, "cc")
    container.catalog.select(student, "cc", "MAT1161",
                             section_id("MAT1161", "3VA"))
    after = container.planning.view(student, "cc")
    assert before["items"] == after["items"]


# ---------------------------------------------------------------- matrícula
def _choose_all(container, student):
    for disc, code in [("MAT1161", "3VA"), ("INF1005", "3WA"),
                       ("MAT1200", "3XA"), ("INF1007", "3YB"),
                       ("LET1040", "3ZA")]:
        container.catalog.select(student, "cc", disc, section_id(disc, code))


def test_review_then_confirm_consumes_seats(container, student):
    _choose_all(container, student)
    review = container.enrollment.review(student, "cc")
    assert review["can_confirm"] is True
    assert review["total_disciplines"] == 5
    assert container.repos.enrollments.for_student(student.id, TERM) == []

    result = container.enrollment.confirm(student, "cc")
    assert result["created"] == 5
    assert container.repos.enrollments.count_for_section(
        section_id("MAT1161", "3VA")) == 1
    again = container.enrollment.confirm(student, "cc")
    assert again["created"] == 0


def test_review_without_selection_cannot_confirm(container, student):
    review = container.enrollment.review(student, "cc")
    assert review["can_confirm"] is False
    with pytest.raises(DomainError):
        container.enrollment.confirm(student, "cc")


def test_confirm_blocked_by_missing_corequisite(container, student):
    view = container.planning.view(student, "cc")
    fis = next(i for i in view["items"] if i["name"] == "Física 1")
    container.planning.move(student, "cc", fis["id"], 0)
    # Física 1 tem Cálculo 1 como co-requisito; sem turma de Cálculo 1
    # escolhida no mesmo período, a verificação acusa.
    container.catalog.select(student, "cc", "FIS1033",
                             section_id("FIS1033", "3YA"))
    review = container.enrollment.review(student, "cc")
    row = next(r for r in review["rows"] if r["discipline_id"] == "FIS1033")
    assert any("Cálculo 1" in p for p in row["problems"])
    assert review["can_confirm"] is False
    with pytest.raises(DomainError):
        container.enrollment.confirm(student, "cc")
    assert container.repos.enrollments.for_student(student.id, TERM) == []


def test_confirm_blocked_by_pending_prerequisite(container, student):
    _add_section(container, "MAT1162", "XX1", "SEX", "16:00", "18:00")
    # força Cálculo 2 no período atual direto no agregado (simula dado
    # inconsistente) para checar a verificação da matrícula
    plan = container.repos.plans.get(student.id, "cc")
    for item in plan.items:
        if item.discipline_id == "MAT1162":
            item.period = 0
    container.repos.plans.save(plan)
    container.catalog.select(student, "cc", "MAT1162",
                             section_id("MAT1162", "XX1"))
    review = container.enrollment.review(student, "cc")
    row = next(r for r in review["rows"] if r["discipline_id"] == "MAT1162")
    assert any("Pré-requisito" in p for p in row["problems"])


def test_seats_race_is_rechecked_on_confirm(container, student):
    container.catalog.select(student, "cc", "LET1040",
                             section_id("LET1040", "3ZA"))
    section = container.repos.sections.get(section_id("LET1040", "3ZA"))
    from gradeflow.domain.enrollment import Enrollment
    for n in range(section.capacity):
        container.repos.enrollments.add(Enrollment(
            f"x{n}", f"outro{n}", section.id, "LET1040", TERM, "t"))
    with pytest.raises(DomainError) as exc:
        container.enrollment.confirm(student, "cc")
    assert "sem vagas" in exc.value.message


def test_cancel_enrollment_frees_seat(container, student):
    _choose_all(container, student)
    container.enrollment.confirm(student, "cc")
    mine = container.enrollment.mine(student)
    target = next(m for m in mine if m["discipline_id"] == "MAT1161")
    container.enrollment.cancel(student, target["id"])
    assert container.repos.enrollments.count_for_section(
        section_id("MAT1161", "3VA")) == 0


def test_cannot_cancel_other_students_enrollment(container, student):
    with pytest.raises(PermissionDenied):
        container.enrollment.cancel(student, "seed-enr-1")
    with pytest.raises(NotFoundError):
        container.enrollment.cancel(student, "inexistente")


# ------------------------------------------------------------------- salvos
def test_saved_plans_lifecycle(container, student):
    saved = container.saved_plans.save(student, "cc", "Plano A")
    assert saved["period_count"] == 8
    view = container.planning.view(student, "cc")
    ia = next(i for i in view["items"]
              if i["name"] == "Inteligência Artificial")
    container.planning.move(student, "cc", ia["id"], 5)

    listing = container.saved_plans.list(student, "cc")
    assert [s["name"] for s in listing] == ["Plano A"]
    preview = container.saved_plans.preview(student, saved["id"])
    assert next(i for i in preview["items"]
                if i["name"] == "Inteligência Artificial")["period"] == 3

    container.saved_plans.rename(student, saved["id"], "Plano B")
    restored = container.saved_plans.restore(student, saved["id"])
    assert next(i for i in restored["items"]
                if i["name"] == "Inteligência Artificial")["period"] == 3
    container.saved_plans.delete(student, saved["id"])
    assert container.saved_plans.list(student, "cc") == []


def test_saved_plan_requires_name(container, student):
    with pytest.raises(ValidationError):
        container.saved_plans.save(student, "cc", "  ")


def test_saved_plans_visible_only_to_owner(container, student):
    saved = container.saved_plans.save(student, "cc", "Meu")
    other = container.repos.users.by_username("colega")
    assert container.saved_plans.list(other, "cc") == []
    with pytest.raises(PermissionDenied):
        container.saved_plans.preview(other, saved["id"])
    with pytest.raises(PermissionDenied):
        container.saved_plans.delete(other, saved["id"])


# -------------------------------------------------------------------- oferta
def data(**kw):
    base = dict(discipline_id="INF1010", code="3XC", term=TERM, capacity=30,
                slots=[{"day": "SEX", "start": "08:00", "end": "10:00"}])
    base.update(kw)
    return SectionData(**base)


def test_student_cannot_manage_offer(container, student):
    with pytest.raises(PermissionDenied):
        container.offering.list(student, TERM)
    with pytest.raises(PermissionDenied):
        container.offering.create(student, data())


def test_create_section_is_available_to_students(container, coordinator):
    created = container.offering.create(coordinator, data())
    assert created["available"] == 30
    rows = container.offering.list(coordinator, TERM, "estruturas")
    assert "3XC" in {r["code"] for r in rows}


@pytest.mark.parametrize("kw", [
    {"capacity": 0}, {"slots": []}, {"code": ""}, {"discipline_id": "X"},
    {"slots": [{"day": "DOM", "start": "08:00", "end": "10:00"}]},
    {"code": "3XA"},  # repetida na mesma disciplina e período
])
def test_invalid_section_is_rejected(container, coordinator, kw):
    with pytest.raises(ValidationError):
        container.offering.create(coordinator, data(**kw))


def test_conflict_with_same_discipline_requires_confirmation(container,
                                                             coordinator):
    clash = data(slots=[{"day": "TER", "start": "09:00", "end": "11:00"}])
    with pytest.raises(ConfirmationRequired):
        container.offering.create(coordinator, clash)
    container.offering.create(coordinator, clash, confirm=True)


def test_edit_with_enrollments_warns(container, coordinator):
    sid = section_id("INF1007", "3YA")
    with pytest.raises(ConfirmationRequired) as exc:
        container.offering.update(coordinator, sid, data(
            discipline_id="INF1007", code="3YA", capacity=5,
            slots=[{"day": "TER", "start": "13:00", "end": "15:00"}]))
    assert "1 matrícula" in exc.value.message
    updated = container.offering.update(coordinator, sid, data(
        discipline_id="INF1007", code="3YA", capacity=5,
        slots=[{"day": "TER", "start": "13:00", "end": "15:00"}]),
        confirm=True)
    assert updated["available"] == 4


def test_demand_identifies_students_only_by_registration(container,
                                                         coordinator):
    demand = container.offering.demand(coordinator, TERM)
    row = next(r for r in demand["by_section"] if r["code"] == "3YA"
               and r["discipline_id"] == "INF1007")
    assert row["enrolled"] == 1
    assert row["registrations"] == ["2610002"]
    assert "colega" not in str(demand)
    disc = next(r for r in demand["by_discipline"]
                if r["discipline_id"] == "INF1007")
    assert disc["enrolled"] == 1 and disc["sections"] == 2


def test_demand_filters_by_department_and_name(container, coordinator):
    demand = container.offering.demand(coordinator, TERM, departments=["inf"])
    assert demand["by_section"]
    assert {r["department"] for r in demand["by_section"]} == {"INF"}
    row = next(r for r in demand["by_section"] if r["code"] == "3YA"
               and r["discipline_id"] == "INF1007")
    assert row["available"] == row["capacity"] - 1
    assert row["occupancy"] == round(1 / row["capacity"], 4)
    summary = demand["summary"]
    assert summary["sections"] == len(demand["by_section"])
    assert summary["enrolled"] == sum(r["enrolled"]
                                      for r in demand["by_section"])

    by_name = container.offering.demand(coordinator, TERM, query="inf1007")
    assert {r["discipline_id"] for r in by_name["by_discipline"]} \
        == {"INF1007"}
    assert container.offering.demand(
        coordinator, TERM, departments=["XYZ"])["by_section"] == []
