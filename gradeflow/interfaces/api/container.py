"""Composição da aplicação: liga repositórios, serviços e configuração."""

import logging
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
from gradeflow.infrastructure.import_puc import CATALOG, load_puc_data
from gradeflow.infrastructure.json_db import JsonDatabase
from gradeflow.infrastructure.oferta_csv import (
    OFFERING_DIR, CsvSectionRepository,
)
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher
from gradeflow.infrastructure.seed import ensure_seeded
from gradeflow.infrastructure.xlsx_reader import OpenpyxlSpreadsheetReader

log = logging.getLogger(__name__)


def _flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes", "sim"}


@dataclass
class Settings:
    db_path: Optional[Path] = Path("data/gradeflow.json")
    term: str = "2026.2"
    secure_cookies: bool = False
    https_redirect: bool = False
    # Carga inicial: "puc" importa os data/grade_*.json reais; "demo" usa
    # os dados de exemplo de seed.py (testes); "none" não carrega nada.
    bootstrap: str = "puc"
    data_dir: Optional[Path] = None  # padrão: a pasta do banco

    @property
    def source_dir(self) -> Path:
        if self.data_dir:
            return self.data_dir
        return self.db_path.parent if self.db_path else Path("data")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=Path(os.environ.get("GRADEFLOW_DB",
                                        "data/gradeflow.json")),
            term=os.environ.get("GRADEFLOW_TERM", "2026.2"),
            secure_cookies=_flag("GRADEFLOW_SECURE_COOKIES"),
            https_redirect=_flag("GRADEFLOW_HTTPS_REDIRECT"),
            bootstrap=os.environ.get("GRADEFLOW_BOOTSTRAP", "puc"),
        )


class Container:
    def __init__(self, settings: Settings,
                 db: Optional[JsonDatabase] = None,
                 hasher: Optional[PasswordHasher] = None,
                 clock: Optional[Clock] = None) -> None:
        self.settings = settings
        puc = settings.bootstrap == "puc"
        self.db = db or JsonDatabase(settings.db_path,
                                     volatile=CATALOG if puc else ())
        self.hasher = hasher or Pbkdf2PasswordHasher()
        self.clock = clock or SystemClock()
        r.migrate_legacy_users(self.db)
        if puc:
            for course, warnings in load_puc_data(
                    self.db, settings.source_dir).items():
                log.info("Curso '%s' carregado (%d avisos).", course,
                         len(warnings))
        elif settings.bootstrap == "demo":
            ensure_seeded(self.db, self.hasher)
        self.db.save_pending()
        self.repos = Repositories(
            users=r.JsonUserRepository(self.db),
            sessions=r.JsonSessionRepository(self.db),
            courses=r.JsonCourseRepository(self.db),
            curricula=r.JsonCurriculumRepository(self.db),
            disciplines=r.JsonDisciplineRepository(self.db),
            plans=r.JsonPlanRepository(self.db),
            pending=r.JsonPendingRepository(self.db),
            saved_plans=r.JsonSavedPlanRepository(self.db),
            sections=self._sections_repo(puc),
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

    def _sections_repo(self, puc: bool):
        """Oferta de turmas: ``data/oferta_disciplinas/*.csv`` quando a
        pasta existe (dados reais); senão, o banco JSON."""
        folder = self.settings.source_dir / OFFERING_DIR
        if puc and folder.is_dir():
            repo = CsvSectionRepository(
                folder, self.db.collection("statuses"))
            log.info("Oferta carregada de %s (%d turmas ignoradas).",
                     folder, len(repo.warnings))
            return repo
        return r.JsonSectionRepository(self.db)
