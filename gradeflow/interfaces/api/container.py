"""Composição da aplicação: liga repositórios, serviços e configuração."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from gradeflow.application.accounts import AccountService, CourseService
from gradeflow.application.context import Repositories
from gradeflow.application.enrollment import (
    CatalogService, EnrollmentService,
)
from gradeflow.application.offering import OfferingService
from gradeflow.application.planning import PlanningService
from gradeflow.application.ports import Clock, PasswordHasher, SystemClock
from gradeflow.application.saved_plans import SavedPlanService
from gradeflow.infrastructure import repositories as r
from gradeflow.infrastructure.json_db import JsonDatabase
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher
from gradeflow.infrastructure.seed import ensure_seeded
from gradeflow.infrastructure.xlsx_reader import OpenpyxlSpreadsheetReader


def _flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes", "sim"}


@dataclass
class Settings:
    db_path: Optional[Path] = Path("data/gradeflow.json")
    term: str = "2026.2"
    secure_cookies: bool = False
    https_redirect: bool = False
    seed: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=Path(os.environ.get("GRADEFLOW_DB",
                                        "data/gradeflow.json")),
            term=os.environ.get("GRADEFLOW_TERM", "2026.2"),
            secure_cookies=_flag("GRADEFLOW_SECURE_COOKIES"),
            https_redirect=_flag("GRADEFLOW_HTTPS_REDIRECT"),
        )


class Container:
    def __init__(self, settings: Settings,
                 db: Optional[JsonDatabase] = None,
                 hasher: Optional[PasswordHasher] = None,
                 clock: Optional[Clock] = None) -> None:
        self.settings = settings
        self.db = db or JsonDatabase(settings.db_path)
        self.hasher = hasher or Pbkdf2PasswordHasher()
        self.clock = clock or SystemClock()
        if settings.seed:
            ensure_seeded(self.db, self.hasher)
        self.repos = Repositories(
            users=r.JsonUserRepository(self.db),
            sessions=r.JsonSessionRepository(self.db),
            courses=r.JsonCourseRepository(self.db),
            curricula=r.JsonCurriculumRepository(self.db),
            disciplines=r.JsonDisciplineRepository(self.db),
            plans=r.JsonPlanRepository(self.db),
            pending=r.JsonPendingRepository(self.db),
            saved_plans=r.JsonSavedPlanRepository(self.db),
            sections=r.JsonSectionRepository(self.db),
            enrollments=r.JsonEnrollmentRepository(self.db),
            atomic=self.db.transaction,
        )
        term = settings.term
        self.planning = PlanningService(self.repos,
                                        OpenpyxlSpreadsheetReader())
        self.courses = CourseService(self.repos)
        self.accounts = AccountService(self.repos, self.hasher, self.clock,
                                       self.planning)
        self.catalog = CatalogService(self.repos, self.planning, term)
        self.enrollment = EnrollmentService(self.repos, self.planning,
                                            self.catalog, self.clock, term)
        self.saved_plans = SavedPlanService(self.repos, self.planning,
                                            self.clock)
        self.offering = OfferingService(self.repos, term)
