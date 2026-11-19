"""Contexto de matrícula em turmas (funcionalidade 4.6, RN-10, RN-14)."""

from dataclasses import dataclass, field
from typing import Mapping

from gradeflow.domain.curriculum import Discipline
from gradeflow.domain.offering import ClassSection, find_clashes


@dataclass(frozen=True)
class Enrollment:
    """Matrícula registrada (ALUNO_TURMA). Consome uma vaga da turma."""

    id: str
    student_id: str
    section_id: str
    discipline_id: str
    term: str
    created_at: str


@dataclass(frozen=True)
class Choice:
    """Turma escolhida para uma disciplina do período atual."""

    discipline: Discipline
    section: ClassSection
    enrolled: int
    already_mine: bool = False

    @property
    def seats_left(self) -> int:
        return max(0, self.section.capacity - self.enrolled)


@dataclass
class CheckResult:
    """Resultado das verificações de uma turma escolhida (RF-43)."""

    choice: Choice
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


class EnrollmentPolicy:
    """Verifica vagas, choque de horário e requisitos (RF-41, RN-10).

    ``pending`` são as disciplinas ainda no planejamento (não cursadas); um
    pré-requisito pendente não está atendido. Um co-requisito está atendido
    se já foi cursado ou se é escolhido/cursado no mesmo período.
    """

    def __init__(self, names: Mapping[str, str]) -> None:
        self.names = names

    def _name(self, discipline_id: str) -> str:
        return self.names.get(discipline_id, discipline_id)

    def evaluate(self, choices: list[Choice], pending: set[str],
                 other_enrolled: list[ClassSection]) -> list[CheckResult]:
        chosen_ids = {c.discipline.id for c in choices}
        concurrent = chosen_ids | {s.discipline_id for s in other_enrolled}
        results = []
        for choice in choices:
            result = CheckResult(choice)
            disc = choice.discipline
            if not choice.already_mine and choice.seats_left == 0:
                result.problems.append(
                    f"A turma {choice.section.code} de {disc.name} está "
                    "sem vagas. Escolha outra turma.")
            others = [c.section for c in choices if c is not choice]
            others += [s for s in other_enrolled
                       if s.discipline_id != disc.id]
            for clash in find_clashes(choice.section, others):
                result.problems.append(
                    "Choque de horário entre " + clash.describe() + ".")
            if disc.prerequisites and not any(
                    all(r not in pending for r in group)
                    for group in disc.prerequisites):
                missing = [r for r in disc.prerequisites[0]
                           if r in pending]
                result.problems.append(
                    f"Pré-requisito não cursado para {disc.name}: "
                    + ", ".join(self._name(r) for r in missing) + ".")
            for co in disc.corequisites:
                if co in pending and co not in concurrent:
                    result.problems.append(
                        f"{disc.name} exige cursar {self._name(co)} no "
                        "mesmo período; escolha também uma turma dela.")
            results.append(result)
        return results
