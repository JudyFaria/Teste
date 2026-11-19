"""Regras do grafo de planejamento (RF-15 a RF-26, RN-04 a RN-06, RN-15)."""

import pytest

from gradeflow.domain.planning import (
    MoveRejected, PlanningPolicy, build_plan,
)
from gradeflow.domain.shared import DomainError
from tests.domain.builders import (
    curriculum, disc, elective, normal, optative,
)

DISCS = {d.id: d for d in [
    disc("CAL1"), disc("CAL2", pre=["CAL1"]), disc("CAL3", pre=["CAL2"]),
    disc("FIS1", co=["CAL1"]), disc("PRG1"), disc("ED", pre=["PRG1"]),
    disc("PF", pre=[["CAL3"], ["ED"]]),
    disc("OPA"), disc("OPB", pre=["CAL2"]),
    disc("LIV1", credits=6), disc("LIV2", credits=6), disc("LIV3", credits=6),
    disc("ORI1", credits=8), disc("ORI2", credits=10),
    disc("ADV", pre=["CAL3"]), disc("BIG", credits=10),
]}

CUR = curriculum(
    [normal("c1", "CAL1"), normal("c2", "PRG1"), normal("c3", "FIS1")],
    [normal("c4", "CAL2"), normal("c5", "ED"),
     optative("c6", "OPA", "OPB")],
    [normal("c7", "CAL3"), elective("c8", 12, orientation=["ORI1", "ORI2"])],
    [normal("c9", "PF")],
)


@pytest.fixture
def plan():
    return build_plan("aluno", CUR)


@pytest.fixture
def policy():
    return PlanningPolicy(CUR, DISCS)


def item_of(plan, discipline_id):
    return next(i for i in plan.items if i.discipline_id == discipline_id)


def placeholder(plan, code_id):
    return next(i for i in plan.items
                if i.code_id == code_id and i.discipline_id is None)


# ---------------------------------------------------------- posição inicial
def test_build_plan_uses_suggested_periods_first_is_current(plan):
    assert item_of(plan, "CAL1").period == 0
    assert item_of(plan, "CAL2").period == 1
    assert item_of(plan, "PF").period == 3
    assert plan.imported is False


def test_build_plan_with_pending_shifts_to_current_period():
    plan = build_plan("aluno", CUR, {"c4", "c7", "c9"})
    assert {i.discipline_id: i.period for i in plan.items} == {
        "CAL2": 0, "CAL3": 1, "PF": 2}
    assert plan.imported is True


def test_columns_have_spare_column(plan):
    assert plan.column_count() == 5


# ------------------------------------------------------------ movimentações
def test_valid_move_is_applied(plan, policy):
    item = item_of(plan, "CAL3")
    policy.move(plan, item.id, 3)
    assert item.period == 3


def test_move_before_prerequisite_is_rejected(plan, policy):
    item = item_of(plan, "CAL2")
    with pytest.raises(MoveRejected) as exc:
        policy.move(plan, item.id, 0)
    assert exc.value.details["tipo"] == "pre_requisito"
    assert "Disciplina CAL1" in exc.value.message
    assert "Período atual" in exc.value.message
    assert item.period == 1  # permanece na origem (RF-20)


def test_move_to_same_period_as_prerequisite_is_rejected(plan, policy):
    item = item_of(plan, "CAL3")
    with pytest.raises(MoveRejected) as exc:
        policy.move(plan, item.id, 1)  # CAL2 está no Período +1
    assert exc.value.details["tipo"] == "pre_requisito"


def test_move_prerequisite_after_dependent_is_rejected(plan, policy):
    item = item_of(plan, "PRG1")
    with pytest.raises(MoveRejected) as exc:
        policy.move(plan, item.id, 1)
    assert exc.value.details["tipo"] == "dependente"
    assert exc.value.details["relacionadas"] == ["ED"]
    assert "é pré-requisito de Disciplina ED" in exc.value.message


def test_corequisite_may_share_period(plan, policy):
    policy.move(plan, item_of(plan, "FIS1").id, 1)
    policy.move(plan, item_of(plan, "CAL1").id, 0)
    assert item_of(plan, "FIS1").period == 1


def test_move_before_corequisite_is_rejected():
    discs = {d.id: d for d in [disc("X", co=["Y"]), disc("Y")]}
    cur = curriculum([normal("z", "PRG1")], [normal("x", "X"),
                                             normal("y", "Y")])
    plan = build_plan("x", cur)
    pol = PlanningPolicy(cur, {**DISCS, **discs})
    with pytest.raises(MoveRejected) as exc:
        pol.move(plan, item_of(plan, "X").id, 0)
    assert exc.value.details["tipo"] == "co_requisito"
    assert "co-requisito Disciplina Y" in exc.value.message


def test_corequisite_cannot_go_after_dependent(plan, policy):
    cal1 = item_of(plan, "CAL1")
    # FIS1 (período atual) exige CAL1 no mesmo período ou antes.
    with pytest.raises(MoveRejected) as exc:
        policy.move(plan, cal1.id, 1)
    assert exc.value.details["tipo"] == "dependente"


def test_alternative_prerequisite_groups(plan, policy):
    pf = item_of(plan, "PF")
    policy.move(plan, item_of(plan, "CAL3").id, 4)
    policy.move(plan, pf.id, 2)  # ED (período +1) satisfaz a alternativa
    assert pf.period == 2


def test_credit_limit_blocks_exceeding_30():
    discs = dict(DISCS)
    cur = curriculum(
        [normal("a", "BIG"), normal("b", "LIV1"), normal("c", "LIV2"),
         normal("d", "PRG1")],
        [normal("e", "LIV3")])
    plan = build_plan("x", cur)
    pol = PlanningPolicy(cur, discs)
    assert pol.period_credits(plan, 0) == 26
    with pytest.raises(MoveRejected) as exc:
        pol.move(plan, item_of(plan, "LIV3").id, 0)  # 26 + 6 = 32
    assert exc.value.details["tipo"] == "creditos"
    assert "no máximo 30" in exc.value.message


def test_credit_limit_exactly_30_is_allowed_and_31_blocked():
    discs = {d.id: d for d in [disc("A", 25), disc("B", 5), disc("C", 6)]}
    cur = curriculum([normal("a", "A")], [normal("b", "B"), normal("c", "C")])
    plan = build_plan("x", cur)
    pol = PlanningPolicy(cur, discs)
    with pytest.raises(MoveRejected):
        pol.move(plan, item_of(plan, "C").id, 0)  # 31
    pol.move(plan, item_of(plan, "B").id, 0)  # 30
    assert pol.period_credits(plan, 0) == 30


def test_moves_are_reversible(plan, policy):
    item = item_of(plan, "CAL3")
    policy.move(plan, item.id, 3)
    policy.move(plan, item.id, 2)
    assert item.period == 2


def test_negative_period_is_rejected(plan, policy):
    with pytest.raises(MoveRejected):
        policy.move(plan, item_of(plan, "CAL1").id, -1)


# ---------------------------------------------------------------- optativas
def test_choose_optative(plan, policy):
    holder = placeholder(plan, "c6")
    policy.choose_optative(plan, holder.id, "OPA")
    assert holder.discipline_id == "OPA"
    policy.move(plan, holder.id, 2)
    policy.choose_optative(plan, holder.id, "OPB")  # CAL2 já vem antes
    assert holder.discipline_id == "OPB"


def test_optative_cannot_repeat_planned_discipline():
    cur = curriculum([normal("n", "OPA"), optative("o", "OPA", "PRG1")])
    plan = build_plan("x", cur)
    pol = PlanningPolicy(cur, DISCS)
    with pytest.raises(DomainError):
        pol.choose_optative(plan, placeholder(plan, "o").id, "OPA")


def test_optative_must_be_in_option_set(plan, policy):
    with pytest.raises(DomainError):
        policy.choose_optative(plan, placeholder(plan, "c6").id, "CAL3")


def test_optative_respects_prerequisites(plan, policy):
    holder = placeholder(plan, "c6")
    policy.move(plan, holder.id, 0)
    with pytest.raises(MoveRejected):
        policy.choose_optative(plan, holder.id, "OPB")  # exige CAL2
    assert holder.discipline_id is None


# ----------------------------------------------------------------- eletivas
def test_add_elective_reduces_remaining_credits(plan, policy):
    holder = placeholder(plan, "c8")
    assert policy.item_credits(plan, holder) == 12
    policy.add_elective(plan, holder.id, "LIV1")
    assert policy.item_credits(plan, holder) == 6
    assert item_of(plan, "LIV1").period == holder.period


def test_elective_cannot_be_discipline_of_the_curriculum(plan, policy):
    with pytest.raises(DomainError):
        policy.add_elective(plan, placeholder(plan, "c8").id, "CAL1")


def test_elective_respects_prerequisites(plan, policy):
    holder = placeholder(plan, "c8")
    with pytest.raises(MoveRejected):
        policy.add_elective(plan, holder.id, "ADV")  # CAL3 no mesmo período


def test_elective_stops_when_credits_complete(plan, policy):
    holder = placeholder(plan, "c8")
    policy.add_elective(plan, holder.id, "LIV1")
    policy.add_elective(plan, holder.id, "LIV2")
    with pytest.raises(DomainError):
        policy.add_elective(plan, holder.id, "LIV3")


def test_elective_summary_caps_free_and_orientation():
    cur = curriculum([elective("e1", 40, orientation=["ORI1", "ORI2"])])
    plan = build_plan("x", cur)
    pol = PlanningPolicy(cur, DISCS)
    holder = placeholder(plan, "e1")
    for code in ("LIV1", "LIV2", "LIV3", "ORI1", "ORI2"):
        pol.add_elective(plan, holder.id, code)
        pol.move(plan, item_of(plan, code).id, len(plan.items))
    summary = pol.elective_summary(plan)
    assert summary.free_credits == 18 and summary.counted_free == 12
    assert summary.orientation_credits == 18
    assert summary.counted_orientation == 16
    assert summary.excess == 8


def test_remove_elective_returns_credits(plan, policy):
    holder = placeholder(plan, "c8")
    policy.add_elective(plan, holder.id, "LIV1")
    policy.remove_elective(plan, item_of(plan, "LIV1").id)
    assert policy.item_credits(plan, holder) == 12
    assert not plan.contains("LIV1")


def test_prerequisite_alternative_outside_curriculum_is_ignored():
    """Alternativa só com disciplina de outro currículo (código antigo) não
    satisfaz o requisito sozinha."""
    discs = {d.id: d for d in [
        disc("OLD"), disc("PRG"), disc("ED", pre=[["OLD"], ["PRG"]]),
    ]}
    cur = curriculum([normal("a", "PRG")], [normal("b", "ED")])
    plan = build_plan("s", cur)
    with pytest.raises(MoveRejected) as err:
        PlanningPolicy(cur, discs).move(plan, plan.items[1].id, 0)
    assert err.value.details["relacionadas"] == ["PRG"]


def test_prerequisite_only_outside_curriculum_counts_as_done():
    discs = {d.id: d for d in [disc("OLD"), disc("X", pre=["OLD"])]}
    cur = curriculum([normal("a", "X")])
    plan = build_plan("s", cur)
    PlanningPolicy(cur, discs).move(plan, plan.items[0].id, 2)
    assert plan.items[0].period == 2
