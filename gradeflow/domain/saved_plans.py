"""Planejamentos salvos (funcionalidade 4.5, RN-12)."""

from dataclasses import dataclass, field

from gradeflow.domain.planning import PlanItem
from gradeflow.domain.shared import PermissionDenied, ValidationError

MAX_NAME = 80


def clean_plan_name(name: str) -> str:
    value = (name or "").strip()
    if not value:
        raise ValidationError("Informe um nome para o planejamento.")
    if len(value) > MAX_NAME:
        raise ValidationError(
            f"O nome deve ter no máximo {MAX_NAME} caracteres.")
    return value


@dataclass
class SavedPlan:
    id: str
    student_id: str
    course_id: str
    name: str
    created_at: str
    items: list[PlanItem] = field(default_factory=list)

    def ensure_owner(self, student_id: str) -> None:
        """Cada planejamento só é visível ao aluno que o criou (RF-39)."""
        if self.student_id != student_id:
            raise PermissionDenied("Planejamento não encontrado.")

    def rename(self, name: str) -> None:
        self.name = clean_plan_name(name)

    @property
    def period_count(self) -> int:
        return len({i.period for i in self.items})

    @property
    def discipline_count(self) -> int:
        return len(self.items)
