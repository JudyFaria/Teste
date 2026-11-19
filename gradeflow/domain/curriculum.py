"""Contexto de estrutura curricular: cursos, grades, períodos e disciplinas.

Regras de domínio 3 a 5 e 7 a 10 (RN-02, RN-03, RN-05).
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional

from gradeflow.domain.shared import NotFoundError, ValidationError


class CourseLevel(str, Enum):
    GRADUACAO = "graduacao"
    POS = "pos"


@dataclass(frozen=True)
class Course:
    id: str
    name: str
    level: CourseLevel = CourseLevel.GRADUACAO


@dataclass(frozen=True)
class Discipline:
    """Disciplina com seus requisitos.

    ``prerequisites`` é uma lista de alternativas (OU); cada alternativa é
    um conjunto de disciplinas que precisam ter sido cursadas (E).
    ``corequisites`` lista disciplinas a cursar no mesmo período ou antes.
    """

    id: str
    name: str
    credits: int
    syllabus: str = ""
    prerequisites: tuple[tuple[str, ...], ...] = ()
    corequisites: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.credits < 0:
            raise ValidationError("Créditos da disciplina não podem ser "
                                  "negativos.")

    @property
    def code(self) -> str:
        return self.id

    def prerequisite_ids(self) -> set[str]:
        return {req for group in self.prerequisites for req in group}

    def depends_on(self, discipline_id: str) -> bool:
        return (discipline_id in self.prerequisite_ids()
                or discipline_id in self.corequisites)


class CodeKind(str, Enum):
    NORMAL = "normal"
    OPTATIVA = "optativa"
    ELETIVA = "eletiva"


@dataclass(frozen=True)
class CurricularCode:
    """Posição da grade a ser preenchida por disciplina.

    - normal: exatamente uma disciplina (``discipline_id``);
    - optativa: uma das disciplinas de ``options``;
    - eletiva: disciplinas que somem ``min_credits``; ``orientation_ids``
      marca as opções aprovadas como eletiva de orientação.
    """

    id: str
    code: str
    kind: CodeKind
    discipline_id: Optional[str] = None
    options: tuple[str, ...] = ()
    min_credits: int = 0
    credits: int = 4
    orientation_ids: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if self.kind is CodeKind.NORMAL and not self.discipline_id:
            raise ValidationError("Código normal exige uma disciplina.")
        if self.kind is CodeKind.OPTATIVA and not self.options:
            raise ValidationError("Código optativo exige ao menos uma "
                                  "disciplina.")
        if self.kind is CodeKind.ELETIVA and self.min_credits <= 0:
            raise ValidationError("Código eletivo exige quantidade de "
                                  "créditos.")


@dataclass(frozen=True)
class CurriculumPeriod:
    number: int
    codes: tuple[CurricularCode, ...]


@dataclass(frozen=True)
class Curriculum:
    """Grade curricular de um curso (um ano de vigência)."""

    id: str
    course_id: str
    year: int
    periods: tuple[CurriculumPeriod, ...]

    def all_codes(self) -> Iterable[tuple[int, CurricularCode]]:
        for period in self.periods:
            for code in period.codes:
                yield period.number, code

    def code(self, code_id: str) -> CurricularCode:
        for _, code in self.all_codes():
            if code.id == code_id:
                return code
        raise NotFoundError("Código curricular não encontrado na grade.")

    def discipline_ids(self) -> set[str]:
        """Disciplinas que fazem parte da grade (normais e optativas)."""
        ids: set[str] = set()
        for _, code in self.all_codes():
            if code.kind is CodeKind.NORMAL:
                ids.add(code.discipline_id)
            elif code.kind is CodeKind.OPTATIVA:
                ids.update(code.options)
        return ids


def latest_curriculum(curricula: Iterable[Curriculum]) -> Curriculum:
    """Grade mais atual (maior ano de vigência) — RN-02."""
    items = list(curricula)
    if not items:
        raise NotFoundError("O curso não possui grade curricular.")
    return max(items, key=lambda c: c.year)
