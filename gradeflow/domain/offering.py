"""Contexto de oferta de turmas (funcionalidades 4.4 e 4.7)."""

import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional

from gradeflow.domain.shared import ValidationError

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
TERM_RE = re.compile(r"^\d{4}\.[12]$")


class Weekday(str, Enum):
    SEG = "SEG"
    TER = "TER"
    QUA = "QUA"
    QUI = "QUI"
    SEX = "SEX"
    SAB = "SAB"

    @property
    def label(self) -> str:
        return self.value.capitalize()


def _minutes(value: str) -> int:
    match = TIME_RE.match(value or "")
    if not match:
        raise ValidationError(f"Horário inválido: '{value}'. Use HH:MM.")
    return int(match.group(1)) * 60 + int(match.group(2))


@dataclass(frozen=True)
class TimeSlot:
    """Dia da semana e intervalo de horário (TURMA_HORARIO)."""

    day: Weekday
    start: str
    end: str

    def __post_init__(self) -> None:
        if _minutes(self.start) >= _minutes(self.end):
            raise ValidationError("O horário de início deve ser anterior "
                                  "ao de fim.")

    def overlaps(self, other: "TimeSlot") -> bool:
        return (self.day == other.day
                and _minutes(self.start) < _minutes(other.end)
                and _minutes(other.start) < _minutes(self.end))

    def describe(self) -> str:
        return f"{self.day.label} {self.start}–{self.end}"


@dataclass(frozen=True)
class SectionStatus:
    """Status da turma, entidade própria no modelo de domínio."""

    sigla: str
    descricao: str


@dataclass(frozen=True)
class ClassSection:
    """Turma: oferta de uma disciplina em um período letivo."""

    id: str
    discipline_id: str
    code: str
    term: str
    capacity: int
    slots: tuple[TimeSlot, ...]
    status: Optional[str] = None

    def __post_init__(self) -> None:
        errors = {}
        if not (self.code or "").strip():
            errors["code"] = "Informe o código da turma."
        if not TERM_RE.match(self.term or ""):
            errors["term"] = "Período letivo inválido (ex.: 2026.2)."
        # 0 é aceito (turma sem vagas, como vem da oferta oficial); a
        # coordenação só cadastra turmas com vagas (OfferingService).
        if self.capacity is None or self.capacity < 0:
            errors["capacity"] = ("A capacidade de vagas não pode ser "
                                  "negativa.")
        if not self.slots:
            errors["slots"] = "Informe ao menos um dia e horário."
        if errors:
            raise ValidationError("Corrija os dados da turma.", errors)
        for i, slot in enumerate(self.slots):
            for other in self.slots[i + 1:]:
                if slot.overlaps(other):
                    raise ValidationError(
                        "Os horários da turma se sobrepõem: "
                        f"{slot.describe()} e {other.describe()}.")

    def describe_schedule(self) -> str:
        return ", ".join(s.describe() for s in self.slots)


@dataclass(frozen=True)
class Clash:
    section: ClassSection
    other: ClassSection
    slot: TimeSlot
    other_slot: TimeSlot

    def describe(self) -> str:
        return (f"turma {self.section.code} ({self.slot.describe()}) e "
                f"turma {self.other.code} ({self.other_slot.describe()})")


def find_clashes(section: ClassSection,
                 others: Iterable[ClassSection]) -> list[Clash]:
    """Choques de horário entre uma turma e outras (RF-30, RF-52)."""
    clashes = []
    for other in others:
        if other.id == section.id:
            continue
        for slot in section.slots:
            for other_slot in other.slots:
                if slot.overlaps(other_slot):
                    clashes.append(Clash(section, other, slot, other_slot))
    return clashes


def available_seats(section: ClassSection, enrolled: int) -> int:
    return max(0, section.capacity - enrolled)
