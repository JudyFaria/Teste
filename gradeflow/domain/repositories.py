"""Interfaces dos repositórios (portas). A infraestrutura as implementa."""

from abc import ABC, abstractmethod
from typing import Iterable, Optional

from gradeflow.domain.accounts import User
from gradeflow.domain.curriculum import Course, Curriculum, Discipline
from gradeflow.domain.enrollment import Enrollment
from gradeflow.domain.offering import ClassSection, SectionStatus
from gradeflow.domain.planning import Plan
from gradeflow.domain.saved_plans import SavedPlan
from gradeflow.domain.shared import new_id


class UserRepository(ABC):
    @abstractmethod
    def add(self, user: User) -> None: ...

    @abstractmethod
    def update(self, user: User) -> None: ...

    @abstractmethod
    def get(self, user_id: str) -> Optional[User]: ...

    @abstractmethod
    def by_email(self, email: str) -> Optional[User]: ...

    @abstractmethod
    def by_username(self, username: str) -> Optional[User]: ...

    @abstractmethod
    def list(self) -> list[User]: ...

    @abstractmethod
    def registrations(self) -> set[str]: ...


class SessionRepository(ABC):
    @abstractmethod
    def create(self, token_hash: str, user_id: str,
               expires_at: str) -> None: ...

    @abstractmethod
    def get(self, token_hash: str) -> Optional[dict]: ...

    @abstractmethod
    def delete(self, token_hash: str) -> None: ...

    @abstractmethod
    def delete_for_user(self, user_id: str) -> None: ...


class CourseRepository(ABC):
    @abstractmethod
    def list(self) -> list[Course]: ...

    @abstractmethod
    def get(self, course_id: str) -> Optional[Course]: ...


class CurriculumRepository(ABC):
    @abstractmethod
    def get(self, curriculum_id: str) -> Optional[Curriculum]: ...

    @abstractmethod
    def for_course(self, course_id: str) -> list[Curriculum]: ...


class DisciplineRepository(ABC):
    @abstractmethod
    def get(self, discipline_id: str) -> Optional[Discipline]: ...

    @abstractmethod
    def all(self) -> dict[str, Discipline]: ...


class PlanRepository(ABC):
    @abstractmethod
    def get(self, student_id: str, course_id: str) -> Optional[Plan]: ...

    @abstractmethod
    def save(self, plan: Plan) -> None: ...


class PendingRepository(ABC):
    """Disciplinas do "falta cursar" importado (FALTA_CURSAR)."""

    @abstractmethod
    def get(self, student_id: str, course_id: str) -> Optional[set[str]]: ...

    @abstractmethod
    def save(self, student_id: str, course_id: str,
             discipline_ids: Iterable[str]) -> None: ...


class SavedPlanRepository(ABC):
    @abstractmethod
    def add(self, saved: SavedPlan) -> None: ...

    @abstractmethod
    def update(self, saved: SavedPlan) -> None: ...

    @abstractmethod
    def get(self, saved_id: str) -> Optional[SavedPlan]: ...

    @abstractmethod
    def for_student(self, student_id: str,
                    course_id: Optional[str] = None) -> list[SavedPlan]: ...

    @abstractmethod
    def delete(self, saved_id: str) -> None: ...


class SectionRepository(ABC):
    @abstractmethod
    def add(self, section: ClassSection) -> None: ...

    @abstractmethod
    def update(self, section: ClassSection) -> None: ...

    @abstractmethod
    def get(self, section_id: str) -> Optional[ClassSection]: ...

    @abstractmethod
    def for_term(self, term: str) -> list[ClassSection]: ...

    @abstractmethod
    def terms(self) -> list[str]: ...

    @abstractmethod
    def statuses(self) -> list[SectionStatus]: ...

    def next_id(self, discipline_id: str, code: str, term: str) -> str:
        """Id para uma turma nova."""
        return new_id()

    def details(self, section_id: str) -> dict:
        """Dados extras da turma na fonte (departamento, professores,
        salas...)."""
        return {}

    def offered_disciplines(self) -> dict[str, dict]:
        """Disciplinas que aparecem na oferta e talvez não estejam no
        catálogo: código -> {name, credits, department}."""
        return {}


class EnrollmentRepository(ABC):
    @abstractmethod
    def add(self, enrollment: Enrollment) -> None: ...

    @abstractmethod
    def get(self, enrollment_id: str) -> Optional[Enrollment]: ...

    @abstractmethod
    def delete(self, enrollment_id: str) -> None: ...

    @abstractmethod
    def for_student(self, student_id: str,
                    term: str) -> list[Enrollment]: ...

    @abstractmethod
    def for_term(self, term: str) -> list[Enrollment]: ...

    @abstractmethod
    def count_for_section(self, section_id: str) -> int: ...
