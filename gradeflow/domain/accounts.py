"""Contexto de contas: aluno e coordenação (RF-01 a RF-09, RF-48)."""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from gradeflow.domain.shared import DomainError, ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
MIN_PASSWORD = 6


class Role(str, Enum):
    ALUNO = "aluno"
    COORDENACAO = "coordenacao"


@dataclass(frozen=True)
class CourseLink:
    """Vínculo do aluno com um curso, na grade carregada (ALUNO_CURSO)."""

    course_id: str
    curriculum_id: str


@dataclass
class User:
    id: str
    email: str
    username: str
    password_hash: str
    role: Role = Role.ALUNO
    registration: Optional[str] = None
    cr: Optional[float] = None
    courses: list[CourseLink] = field(default_factory=list)

    @property
    def is_coordinator(self) -> bool:
        return self.role is Role.COORDENACAO

    def link_course(self, link: CourseLink) -> None:
        """Vincula um curso, mantendo os já vinculados (RF-05, RF-07)."""
        if self.has_course(link.course_id):
            raise DomainError("Você já está vinculado a este curso.",
                              "curso_ja_vinculado")
        self.courses.append(link)

    def has_course(self, course_id: str) -> bool:
        return any(c.course_id == course_id for c in self.courses)

    def course_link(self, course_id: str) -> CourseLink:
        for link in self.courses:
            if link.course_id == course_id:
                return link
        raise DomainError("Você não está vinculado a este curso.",
                          "curso_nao_vinculado")


def validate_registration_data(email: str, username: str,
                               password: str) -> None:
    """Valida os dados de cadastro (RF-02)."""
    errors = {}
    if not EMAIL_RE.match(email or ""):
        errors["email"] = "Informe um e-mail válido."
    if not USERNAME_RE.match(username or ""):
        errors["username"] = ("O usuário deve ter de 3 a 30 caracteres: "
                              "letras, números, ponto, hífen ou _.")
    if len(password or "") < MIN_PASSWORD:
        errors["password"] = (f"A senha deve ter ao menos {MIN_PASSWORD} "
                              "caracteres.")
    if errors:
        raise ValidationError("Corrija os campos destacados.", errors)
