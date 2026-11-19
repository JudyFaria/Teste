"""Agrupa os repositórios usados pelos casos de uso."""

from dataclasses import dataclass
from typing import Callable, ContextManager

from gradeflow.domain import repositories as r


@dataclass
class Repositories:
    users: r.UserRepository
    sessions: r.SessionRepository
    courses: r.CourseRepository
    curricula: r.CurriculumRepository
    disciplines: r.DisciplineRepository
    plans: r.PlanRepository
    pending: r.PendingRepository
    saved_plans: r.SavedPlanRepository
    sections: r.SectionRepository
    enrollments: r.EnrollmentRepository
    atomic: Callable[[], ContextManager]
