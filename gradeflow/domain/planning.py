"""Contexto de planejamento: o grafo de períodos (funcionalidade 4.3).

O agregado ``Plan`` guarda a distribuição dos códigos curriculares por
período (0 = período atual). A ``PlanningPolicy`` concentra as regras de
posicionamento: pré e co-requisitos (RN-04), limite de créditos (RN-06) e
contagem de eletivas (RN-15). Toda verificação é feita por simulação, de
modo que nenhuma movimentação inválida seja aceita (RNF-15).

Convenção: uma disciplina exigida como requisito e ausente do planejamento
é considerada já cursada (não faz parte do "falta cursar").
"""

import copy
from dataclasses import dataclass, field
from typing import Mapping, Optional

from gradeflow.domain.curriculum import (
    CodeKind, CurricularCode, Curriculum, Discipline,
)
from gradeflow.domain.shared import (
    DomainError, NotFoundError, new_id, period_label,
)

CREDIT_LIMIT = 30          # máximo de créditos por período, inclusive (RN-06)
MAX_FREE_ELECTIVE = 12     # RN-15
MAX_ORIENTATION_ELECTIVE = 16
MIN_COLUMNS = 5
MAX_PERIOD = 20


@dataclass
class PlanItem:
    """Cartão do grafo.

    ``discipline_id`` é ``None`` para optativa ainda não escolhida e para o
    marcador de créditos de um código eletivo.
    """

    id: str
    code_id: str
    kind: CodeKind
    period: int
    discipline_id: Optional[str] = None

    @property
    def is_elective_placeholder(self) -> bool:
        return self.kind is CodeKind.ELETIVA and self.discipline_id is None


@dataclass
class Plan:
    """Planejamento atual do aluno em um curso (agregado)."""

    student_id: str
    course_id: str
    curriculum_id: str
    items: list[PlanItem] = field(default_factory=list)
    selections: dict[str, str] = field(default_factory=dict)
    imported: bool = False

    def item(self, item_id: str) -> PlanItem:
        for item in self.items:
            if item.id == item_id:
                return item
        raise NotFoundError("Disciplina não encontrada no planejamento.")

    def positions(self, ignore: Optional[str] = None) -> dict[str, int]:
        """Disciplina -> período, opcionalmente ignorando um cartão."""
        return {
            i.discipline_id: i.period for i in self.items
            if i.discipline_id and i.id != ignore
        }

    def contains(self, discipline_id: str) -> bool:
        return any(i.discipline_id == discipline_id for i in self.items)

    def disciplines_in(self, period: int) -> list[str]:
        return [i.discipline_id for i in self.items
                if i.period == period and i.discipline_id]

    def column_count(self) -> int:
        last = max((i.period for i in self.items), default=0)
        return max(MIN_COLUMNS, last + 2)

    def snapshot(self) -> list[PlanItem]:
        return copy.deepcopy(self.items)

    def restore(self, items: list[PlanItem]) -> None:
        """Substitui o planejamento atual (Restaurar como atual)."""
        self.items = copy.deepcopy(items)
        self.selections = {}


class MoveRejected(DomainError):
    """Movimentação recusada; ``details`` traz o tipo e as disciplinas."""

    def __init__(self, message: str, kind: str, related=None,
                 period: Optional[int] = None) -> None:
        super().__init__(message, "movimentacao_invalida", {
            "tipo": kind,
            "relacionadas": list(related or []),
            "periodo_destino": period,
        })


@dataclass(frozen=True)
class ElectiveSummary:
    free_credits: int
    orientation_credits: int

    @property
    def counted_free(self) -> int:
        return min(self.free_credits, MAX_FREE_ELECTIVE)

    @property
    def counted_orientation(self) -> int:
        return min(self.orientation_credits, MAX_ORIENTATION_ELECTIVE)

    @property
    def excess(self) -> int:
        return (self.free_credits - self.counted_free
                + self.orientation_credits - self.counted_orientation)


def build_plan(student_id: str, curriculum: Curriculum,
               pending_code_ids: Optional[set[str]] = None) -> Plan:
    """Cria o planejamento a partir da grade sugerida (RF-06, RF-16).

    Sem "falta cursar", o 1º período da grade é o período atual. Com ele,
    só os códigos pendentes entram, e o menor período pendente vira o atual,
    mantendo os períodos indicados pela universidade (RF-12).
    """
    entries = [
        (number, code) for number, code in curriculum.all_codes()
        if pending_code_ids is None or code.id in pending_code_ids
    ]
    first = min((n for n, _ in entries), default=1)
    plan = Plan(student_id, curriculum.course_id, curriculum.id,
                imported=pending_code_ids is not None)
    for number, code in entries:
        plan.items.append(PlanItem(
            id=new_id(), code_id=code.id, kind=code.kind,
            period=number - first,
            discipline_id=(code.discipline_id
                           if code.kind is CodeKind.NORMAL else None),
        ))
    return plan


class PlanningPolicy:
    """Regras de posicionamento de disciplinas no grafo."""

    def __init__(self, curriculum: Curriculum,
                 disciplines: Mapping[str, Discipline]) -> None:
        self.curriculum = curriculum
        self.disciplines = disciplines
        self._curriculum_ids = curriculum.discipline_ids()

    # ----------------------------------------------------------- consultas
    def discipline(self, discipline_id: str) -> Discipline:
        try:
            return self.disciplines[discipline_id]
        except KeyError:
            raise NotFoundError(
                f"Disciplina {discipline_id} não encontrada.") from None

    def _name(self, discipline_id: str) -> str:
        disc = self.disciplines.get(discipline_id)
        return disc.name if disc else discipline_id

    def item_credits(self, plan: Plan, item: PlanItem) -> int:
        if item.discipline_id:
            return self.discipline(item.discipline_id).credits
        code = self.curriculum.code(item.code_id)
        if code.kind is CodeKind.ELETIVA:
            return self.elective_remaining(plan, code)
        return code.credits

    def elective_added(self, plan: Plan, code: CurricularCode) -> int:
        return sum(
            self.discipline(i.discipline_id).credits for i in plan.items
            if i.code_id == code.id and i.discipline_id
        )

    def elective_remaining(self, plan: Plan, code: CurricularCode) -> int:
        return max(0, code.min_credits - self.elective_added(plan, code))

    def period_credits(self, plan: Plan, period: int) -> int:
        return sum(self.item_credits(plan, i) for i in plan.items
                   if i.period == period)

    def elective_summary(self, plan: Plan) -> ElectiveSummary:
        """Créditos de eletiva livre e de orientação (RF-26)."""
        free = orientation = 0
        for item in plan.items:
            if item.kind is not CodeKind.ELETIVA or not item.discipline_id:
                continue
            code = self.curriculum.code(item.code_id)
            credits = self.discipline(item.discipline_id).credits
            if item.discipline_id in code.orientation_ids:
                orientation += credits
            else:
                free += credits
        return ElectiveSummary(free, orientation)

    # --------------------------------------------------------- verificação
    @staticmethod
    def _group_ok(group, period: int, pos: Mapping[str, int]) -> bool:
        return all(r not in pos or pos[r] < period for r in group)

    def relevant_prerequisites(self, disc: Discipline,
                               pos: Mapping[str, int]) -> list:
        """Alternativas de pré-requisito que valem para esta grade.

        Uma alternativa só conta se todas as suas disciplinas são da grade
        do aluno ou estão no planejamento. Alternativas com disciplinas de
        outros currículos (códigos antigos, outros cursos) não seriam
        cursadas pelo aluno e, pela convenção "fora do planejamento =
        cursada", satisfariam o requisito sozinhas.
        """
        return [g for g in disc.prerequisites
                if all(r in self._curriculum_ids or r in pos for r in g)]

    def _prereq_violation(self, disc: Discipline, period: int,
                          pos: Mapping[str, int]) -> Optional[str]:
        """Primeiro pré-requisito não atendido, ou None."""
        groups = self.relevant_prerequisites(disc, pos)
        if not groups:
            return None
        if any(self._group_ok(g, period, pos) for g in groups):
            return None
        for req in groups[0]:
            if req in pos and pos[req] >= period:
                return req
        return groups[0][0]

    def placement_violations(self, plan: Plan, discipline_id: str,
                             period: int,
                             ignore_item: Optional[str] = None) -> list:
        """Lista de ``MoveRejected`` para a disciplina no período dado."""
        disc = self.discipline(discipline_id)
        pos = plan.positions(ignore=ignore_item)
        pos.pop(discipline_id, None)
        problems = []

        req = self._prereq_violation(disc, period, pos)
        if req:
            problems.append(MoveRejected(
                f"{disc.name} tem como pré-requisito {self._name(req)}, "
                f"que está no {period_label(pos[req])}. Coloque "
                f"{disc.name} em um período depois dele.",
                "pre_requisito", [req], period))

        for co in disc.corequisites:
            if co in pos and pos[co] > period:
                problems.append(MoveRejected(
                    f"{disc.name} tem como co-requisito {self._name(co)}, "
                    f"que está no {period_label(pos[co])}. As duas devem "
                    f"ficar no mesmo período, ou {self._name(co)} antes.",
                    "co_requisito", [co], period))

        new_pos = dict(pos)
        new_pos[discipline_id] = period
        for other_id, other_period in pos.items():
            other = self.disciplines.get(other_id)
            if other is None or not other.depends_on(discipline_id):
                continue
            if (discipline_id in other.prerequisite_ids()
                    and self._prereq_violation(other, other_period,
                                               new_pos)):
                problems.append(MoveRejected(
                    f"{disc.name} é pré-requisito de {other.name}, que "
                    f"está no {period_label(other_period)}. {disc.name} "
                    "precisa ficar em um período antes dela.",
                    "dependente", [other_id], period))
            if (discipline_id in other.corequisites
                    and other_period < period):
                problems.append(MoveRejected(
                    f"{disc.name} é co-requisito de {other.name}, que "
                    f"está no {period_label(other_period)}. {disc.name} "
                    "não pode ficar depois dela.",
                    "dependente", [other_id], period))
        return problems

    def _check_credits(self, original: Plan, simulated: Plan,
                       period: int) -> None:
        """Bloqueia a ação que leve o período a mais de 30 créditos.

        Ações que não aumentam os créditos do período não são bloqueadas.
        """
        total = self.period_credits(simulated, period)
        if (total > CREDIT_LIMIT
                and total > self.period_credits(original, period)):
            raise MoveRejected(
                f"O {period_label(period)} ficaria com {total} créditos. "
                f"Cada período pode ter no máximo {CREDIT_LIMIT} créditos; "
                "mova outra disciplina antes.",
                "creditos", [], period)

    def _check_period(self, period: int) -> None:
        if not 0 <= period <= MAX_PERIOD:
            raise MoveRejected("Período de destino inválido.", "periodo",
                               [], period)

    # ------------------------------------------------------------ comandos
    def move(self, plan: Plan, item_id: str, target: int) -> None:
        """Move um cartão para outro período (RF-18 a RF-21)."""
        self._check_period(target)
        item = plan.item(item_id)
        if item.period == target:
            return
        if item.discipline_id:
            problems = self.placement_violations(
                plan, item.discipline_id, target, ignore_item=item.id)
            if problems:
                raise problems[0]
        simulated = copy.deepcopy(plan)
        simulated.item(item_id).period = target
        self._check_credits(plan, simulated, target)
        item.period = target

    def choose_optative(self, plan: Plan, item_id: str,
                        discipline_id: str) -> None:
        """Escolhe a disciplina de um código optativo (RF-24)."""
        item = plan.item(item_id)
        code = self.curriculum.code(item.code_id)
        if code.kind is not CodeKind.OPTATIVA:
            raise DomainError("Este cartão não é de um código optativo.")
        if discipline_id not in code.options:
            raise DomainError("A disciplina não faz parte do conjunto de "
                              "optativas deste código.")
        if (discipline_id != item.discipline_id
                and plan.contains(discipline_id)):
            raise DomainError(f"{self._name(discipline_id)} já está no "
                              "seu planejamento.")
        self._apply_with_checks(plan, item.period, discipline_id,
                                lambda p: setattr(p.item(item_id),
                                                  "discipline_id",
                                                  discipline_id),
                                ignore_item=item.id)

    def add_elective(self, plan: Plan, placeholder_id: str,
                     discipline_id: str) -> PlanItem:
        """Adiciona disciplina a um código eletivo (RF-25)."""
        holder = plan.item(placeholder_id)
        if not holder.is_elective_placeholder:
            raise DomainError("Este cartão não é de um código eletivo.")
        code = self.curriculum.code(holder.code_id)
        self.discipline(discipline_id)
        if discipline_id in self.curriculum.discipline_ids():
            raise DomainError(
                f"{self._name(discipline_id)} já faz parte da sua grade e "
                "não pode ser usada como eletiva.")
        if plan.contains(discipline_id):
            raise DomainError(f"{self._name(discipline_id)} já está no "
                              "seu planejamento.")
        if self.elective_remaining(plan, code) == 0:
            raise DomainError("Os créditos exigidos por este código já "
                              "foram completados.")
        new_item = PlanItem(new_id(), code.id, CodeKind.ELETIVA,
                            holder.period, discipline_id)
        self._apply_with_checks(plan, holder.period, discipline_id,
                                lambda p: p.items.append(
                                    copy.deepcopy(new_item)))
        return plan.item(new_item.id)

    def remove_elective(self, plan: Plan, item_id: str) -> None:
        item = plan.item(item_id)
        if item.kind is not CodeKind.ELETIVA or not item.discipline_id:
            raise DomainError("Só disciplinas adicionadas a eletivas podem "
                              "ser removidas.")
        # Ao remover, os créditos voltam ao marcador do código eletivo,
        # que não pode estourar o limite do seu período.
        simulated = copy.deepcopy(plan)
        simulated.items = [i for i in simulated.items if i.id != item_id]
        holder = next((i for i in simulated.items
                       if i.code_id == item.code_id
                       and i.is_elective_placeholder), None)
        if holder is not None:
            self._check_credits(plan, simulated, holder.period)
        plan.items = [i for i in plan.items if i.id != item_id]

    def _apply_with_checks(self, plan: Plan, period: int,
                           discipline_id: str, mutate,
                           ignore_item: Optional[str] = None) -> None:
        problems = self.placement_violations(plan, discipline_id, period,
                                             ignore_item=ignore_item)
        if problems:
            raise problems[0]
        simulated = copy.deepcopy(plan)
        mutate(simulated)
        self._check_credits(plan, simulated, period)
        mutate(plan)
