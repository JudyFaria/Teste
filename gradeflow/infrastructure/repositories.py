"""Implementações dos repositórios sobre o ``JsonDatabase``."""

from typing import Iterable, Optional

from gradeflow.domain import repositories as ports
from gradeflow.domain.accounts import CourseLink, Role, User
from gradeflow.domain.curriculum import Course, Curriculum, Discipline
from gradeflow.domain.enrollment import Enrollment
from gradeflow.domain.offering import ClassSection, SectionStatus
from gradeflow.domain.planning import Plan
from gradeflow.domain.saved_plans import SavedPlan
from gradeflow.infrastructure import mappers as m
from gradeflow.infrastructure.json_db import JsonDatabase


class _JsonRepo:
    collection_name = ""

    def __init__(self, db: JsonDatabase) -> None:
        self.db = db

    @property
    def _col(self) -> dict:
        return self.db.collection(self.collection_name)

    def _put(self, key: str, doc: dict) -> None:
        with self.db.transaction():
            self._col[key] = doc

    def _remove(self, key: str) -> None:
        with self.db.transaction():
            self._col.pop(key, None)


class JsonUserRepository(_JsonRepo, ports.UserRepository):
    """Usuários em duas coleções: perfil (``users``, em ``data/usuarios``)
    e credenciais (``credentials``, em ``data/login``)."""

    collection_name = "users"

    @property
    def _credentials(self) -> dict:
        return self.db.collection("credentials")

    def add(self, user: User) -> None:
        with self.db.transaction():
            self._col[user.id] = m.user_profile_to_doc(user)
            self._credentials[user.id] = m.user_credentials_to_doc(user)

    update = add

    def get(self, user_id: str) -> Optional[User]:
        profile = self._col.get(user_id)
        credentials = self._credentials.get(user_id)
        if not profile or not credentials:
            return None
        return m.user_from_docs(profile, credentials)

    def _find(self, field: str, value: str) -> Optional[User]:
        value = (value or "").strip().lower()
        for user_id, doc in self._credentials.items():
            if doc[field].lower() == value:
                return self.get(user_id)
        return None

    def by_email(self, email: str) -> Optional[User]:
        return self._find("email", email)

    def by_username(self, username: str) -> Optional[User]:
        return self._find("username", username)

    def list(self) -> list[User]:
        users = [self.get(user_id) for user_id in self._col]
        return sorted((u for u in users if u), key=lambda u: u.username)

    def registrations(self) -> set[str]:
        return {d["registration"] for d in self._col.values()
                if d.get("registration")}


def migrate_legacy_users(db: JsonDatabase) -> int:
    """Separa login e perfil de usuários gravados no formato antigo
    (tudo em ``users``). Retorna quantos usuários foram migrados."""
    legacy = [d for d in db.collection("users").values()
              if "password_hash" in d]
    if not legacy:
        return 0
    repo = JsonUserRepository(db)
    with db.transaction():
        for doc in legacy:
            repo.add(User(
                id=doc["id"], email=doc["email"], username=doc["username"],
                password_hash=doc["password_hash"], role=Role(doc["role"]),
                registration=doc.get("registration"), cr=doc.get("cr"),
                courses=[CourseLink(**c) for c in doc.get("courses", [])]))
    return len(legacy)


class JsonSessionRepository(_JsonRepo, ports.SessionRepository):
    collection_name = "sessions"

    def create(self, token_hash: str, user_id: str,
               expires_at: str) -> None:
        self._put(token_hash, {"user_id": user_id,
                               "expires_at": expires_at})

    def get(self, token_hash: str) -> Optional[dict]:
        return self._col.get(token_hash)

    def delete(self, token_hash: str) -> None:
        self._remove(token_hash)

    def delete_for_user(self, user_id: str) -> None:
        with self.db.transaction():
            for key in [k for k, d in self._col.items()
                        if d["user_id"] == user_id]:
                del self._col[key]


class JsonCourseRepository(_JsonRepo, ports.CourseRepository):
    collection_name = "courses"

    def add(self, course: Course) -> None:
        self._put(course.id, m.course_to_doc(course))

    def list(self) -> list[Course]:
        courses = [m.course_from_doc(d) for d in self._col.values()]
        return sorted(courses, key=lambda c: c.name)

    def get(self, course_id: str) -> Optional[Course]:
        doc = self._col.get(course_id)
        return m.course_from_doc(doc) if doc else None


class JsonCurriculumRepository(_JsonRepo, ports.CurriculumRepository):
    collection_name = "curricula"

    def add(self, curriculum: Curriculum) -> None:
        self._put(curriculum.id, m.curriculum_to_doc(curriculum))

    def get(self, curriculum_id: str) -> Optional[Curriculum]:
        doc = self._col.get(curriculum_id)
        return m.curriculum_from_doc(doc) if doc else None

    def for_course(self, course_id: str) -> list[Curriculum]:
        return [m.curriculum_from_doc(d) for d in self._col.values()
                if d["course_id"] == course_id]


class JsonDisciplineRepository(_JsonRepo, ports.DisciplineRepository):
    collection_name = "disciplines"

    def __init__(self, db: JsonDatabase) -> None:
        super().__init__(db)
        self._cache: Optional[dict[str, Discipline]] = None
        self._cache_key: Optional[int] = None

    def add(self, disc: Discipline) -> None:
        self._put(disc.id, m.discipline_to_doc(disc))
        self._cache = None

    def get(self, discipline_id: str) -> Optional[Discipline]:
        return self.all().get(discipline_id)

    def all(self) -> dict[str, Discipline]:
        col = self._col
        key = id(col) ^ len(col)
        if self._cache is None or self._cache_key != key:
            self._cache = {k: m.discipline_from_doc(d)
                           for k, d in col.items()}
            self._cache_key = key
        return self._cache


class JsonPlanRepository(_JsonRepo, ports.PlanRepository):
    collection_name = "plans"

    @staticmethod
    def _key(student_id: str, course_id: str) -> str:
        return f"{student_id}:{course_id}"

    def get(self, student_id: str, course_id: str) -> Optional[Plan]:
        doc = self._col.get(self._key(student_id, course_id))
        return m.plan_from_doc(doc) if doc else None

    def save(self, plan: Plan) -> None:
        self._put(self._key(plan.student_id, plan.course_id),
                  m.plan_to_doc(plan))


class JsonPendingRepository(_JsonRepo, ports.PendingRepository):
    collection_name = "falta_cursar"

    def get(self, student_id: str, course_id: str) -> Optional[set[str]]:
        doc = self._col.get(f"{student_id}:{course_id}")
        return set(doc["codes"]) if doc else None

    def save(self, student_id: str, course_id: str,
             discipline_ids: Iterable[str]) -> None:
        self._put(f"{student_id}:{course_id}",
                  {"student_id": student_id, "course_id": course_id,
                   "codes": sorted(discipline_ids)})


class JsonSavedPlanRepository(_JsonRepo, ports.SavedPlanRepository):
    collection_name = "saved_plans"

    def add(self, saved: SavedPlan) -> None:
        self._put(saved.id, m.saved_to_doc(saved))

    update = add

    def get(self, saved_id: str) -> Optional[SavedPlan]:
        doc = self._col.get(saved_id)
        return m.saved_from_doc(doc) if doc else None

    def for_student(self, student_id: str,
                    course_id: Optional[str] = None) -> list[SavedPlan]:
        items = [
            m.saved_from_doc(d) for d in self._col.values()
            if d["student_id"] == student_id
            and (course_id is None or d["course_id"] == course_id)
        ]
        return sorted(items, key=lambda s: s.created_at, reverse=True)

    def delete(self, saved_id: str) -> None:
        self._remove(saved_id)


class JsonSectionRepository(_JsonRepo, ports.SectionRepository):
    collection_name = "sections"

    def add(self, section: ClassSection) -> None:
        self._put(section.id, m.section_to_doc(section))

    update = add

    def get(self, section_id: str) -> Optional[ClassSection]:
        doc = self._col.get(section_id)
        return m.section_from_doc(doc) if doc else None

    def for_term(self, term: str) -> list[ClassSection]:
        return [m.section_from_doc(d) for d in self._col.values()
                if d["term"] == term]

    def terms(self) -> list[str]:
        return sorted({d["term"] for d in self._col.values()},
                      reverse=True)

    def statuses(self) -> list[SectionStatus]:
        return [SectionStatus(d["sigla"], d["descricao"])
                for d in self.db.collection("statuses").values()]


class JsonEnrollmentRepository(_JsonRepo, ports.EnrollmentRepository):
    collection_name = "enrollments"

    def add(self, enrollment: Enrollment) -> None:
        self._put(enrollment.id, m.enrollment_to_doc(enrollment))

    def get(self, enrollment_id: str) -> Optional[Enrollment]:
        doc = self._col.get(enrollment_id)
        return m.enrollment_from_doc(doc) if doc else None

    def delete(self, enrollment_id: str) -> None:
        self._remove(enrollment_id)

    def for_student(self, student_id: str, term: str) -> list[Enrollment]:
        return [m.enrollment_from_doc(d) for d in self._col.values()
                if d["student_id"] == student_id and d["term"] == term]

    def for_term(self, term: str) -> list[Enrollment]:
        return [m.enrollment_from_doc(d) for d in self._col.values()
                if d["term"] == term]

    def count_for_section(self, section_id: str) -> int:
        return sum(1 for d in self._col.values()
                   if d["section_id"] == section_id)
