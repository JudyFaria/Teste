"""Casos de uso de cadastro, login e vínculo de cursos (UC01, 4.1)."""

import hashlib
import secrets
from datetime import timedelta

from gradeflow.application.context import Repositories
from gradeflow.application.ports import Clock, PasswordHasher
from gradeflow.application.planning import PlanningService
from gradeflow.application.text import normalize
from gradeflow.domain.accounts import (
    CourseLink, Role, User, validate_registration_data,
)
from gradeflow.domain.curriculum import Course, latest_curriculum
from gradeflow.domain.shared import (
    AuthenticationError, NotFoundError, ValidationError, new_id,
)

SESSION_HOURS = 12


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    """Só o hash do token de sessão é guardado no banco."""
    return hashlib.sha256(token.encode()).hexdigest()


class CourseService:
    def __init__(self, repos: Repositories) -> None:
        self.repos = repos

    def search(self, query: str = "") -> list[Course]:
        """Lista de cursos com busca por nome (RF-03)."""
        needle = normalize(query)
        return [c for c in self.repos.courses.list()
                if needle in normalize(c.name)]

    def get(self, course_id: str) -> Course:
        course = self.repos.courses.get(course_id)
        if course is None:
            raise NotFoundError("Curso não encontrado.")
        return course


class AccountService:
    def __init__(self, repos: Repositories, hasher: PasswordHasher,
                 clock: Clock, planning: PlanningService) -> None:
        self.repos = repos
        self.hasher = hasher
        self.clock = clock
        self.planning = planning

    def _course_link(self, course_id: str) -> CourseLink:
        if not course_id:
            raise ValidationError("Selecione o seu curso.",
                                  {"course_id": "Selecione o seu curso."})
        CourseService(self.repos).get(course_id)
        curriculum = latest_curriculum(
            self.repos.curricula.for_course(course_id))
        return CourseLink(course_id, curriculum.id)

    def _new_registration(self) -> str:
        used = self.repos.users.registrations()
        prefix = self.clock.now().strftime("%y")
        while True:
            value = prefix + f"{secrets.randbelow(10 ** 5):05d}"
            if value not in used:
                return value

    def create_account(self, email: str, username: str, password: str,
                       role: Role = Role.ALUNO,
                       course_id: str = "") -> User:
        """Cria a conta com a senha em hash; alunos vinculam um curso e
        recebem matrícula e planejamento (RF-01 a 06)."""
        email = (email or "").strip().lower()
        username = (username or "").strip()
        validate_registration_data(email, username, password)
        errors = {}
        if self.repos.users.by_email(email):
            errors["email"] = "Este e-mail já está cadastrado."
        if self.repos.users.by_username(username):
            errors["username"] = "Este usuário já existe."
        if errors:
            raise ValidationError("Não foi possível criar a conta.", errors)
        student = role is Role.ALUNO
        link = self._course_link(course_id) if student else None
        with self.repos.atomic():
            user = User(new_id(), email, username,
                        self.hasher.hash(password), role,
                        registration=(self._new_registration()
                                      if student else None),
                        courses=[link] if link else [])
            self.repos.users.add(user)
            if link:
                self.planning.ensure_plan(user, course_id)
        return user

    def register(self, email: str, username: str, password: str,
                 course_id: str) -> tuple[User, str]:
        """Cadastro público do aluno, já com sessão aberta (UC01)."""
        with self.repos.atomic():
            user = self.create_account(email, username, password,
                                       Role.ALUNO, course_id)
            token = self._open_session(user)
        return user, token

    def change_password(self, login: str, new_password: str) -> User:
        """Redefine a senha (gravando só o novo hash)."""
        login = (login or "").strip()
        user = (self.repos.users.by_email(login)
                or self.repos.users.by_username(login))
        if user is None:
            raise NotFoundError("Usuário não encontrado.")
        validate_registration_data(user.email, user.username, new_password)
        user.password_hash = self.hasher.hash(new_password)
        with self.repos.atomic():
            self.repos.users.update(user)
            self.repos.sessions.delete_for_user(user.id)  # derruba logins
        return user

    def link_course(self, user: User, course_id: str) -> User:
        """Vincula um curso adicional (RF-07)."""
        link = self._course_link(course_id)
        with self.repos.atomic():
            user.link_course(link)
            self.repos.users.update(user)
            self.planning.ensure_plan(user, course_id)
        return user

    def login(self, login: str, password: str) -> tuple[User, str]:
        """Login por e-mail ou usuário (RF-09, RF-48)."""
        login = (login or "").strip()
        user = (self.repos.users.by_email(login)
                or self.repos.users.by_username(login))
        if user is None or not self.hasher.verify(password or "",
                                                  user.password_hash):
            raise AuthenticationError("Usuário ou senha incorretos.")
        return user, self._open_session(user)

    def _open_session(self, user: User) -> str:
        token = new_token()
        expires = self.clock.now() + timedelta(hours=SESSION_HOURS)
        self.repos.sessions.create(token_digest(token), user.id,
                                   expires.isoformat())
        return token

    def authenticate(self, token: str) -> User:
        if not token:
            raise AuthenticationError()
        session = self.repos.sessions.get(token_digest(token))
        if session is None:
            raise AuthenticationError()
        if session["expires_at"] < self.clock.now().isoformat():
            self.repos.sessions.delete(token_digest(token))
            raise AuthenticationError("Sua sessão expirou. Entre "
                                      "novamente.")
        user = self.repos.users.get(session["user_id"])
        if user is None:
            raise AuthenticationError()
        return user

    def logout(self, token: str) -> None:
        if token:
            self.repos.sessions.delete(token_digest(token))
