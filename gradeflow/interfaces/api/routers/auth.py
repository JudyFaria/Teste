"""Cadastro, login e cursos (funcionalidade 4.1)."""

from fastapi import APIRouter, Depends, Request, Response

from gradeflow.domain.accounts import User
from gradeflow.interfaces.api.container import Container
from gradeflow.interfaces.api.deps import (
    SESSION_COOKIE, current_user, get_container, session_token,
)
from gradeflow.interfaces.api.schemas import CourseIn, LoginIn, RegisterIn

router = APIRouter(prefix="/api", tags=["contas"])


def present_user(user: User, container: Container) -> dict:
    courses = []
    for link in user.courses:
        course = container.repos.courses.get(link.course_id)
        if course:
            courses.append({"id": course.id, "name": course.name,
                            "level": course.level.value})
    return {"id": user.id, "email": user.email, "username": user.username,
            "role": user.role.value, "registration": user.registration,
            "courses": courses}


def _set_cookie(response: Response, token: str,
                container: Container) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, samesite="lax",
        secure=container.settings.secure_cookies, max_age=12 * 3600)


@router.get("/courses")
def list_courses(q: str = "",
                 container: Container = Depends(get_container)):
    """Lista pública de cursos para o cadastro (RF-03)."""
    return [{"id": c.id, "name": c.name, "level": c.level.value}
            for c in container.courses.search(q)]


@router.post("/auth/register", status_code=201)
def register(data: RegisterIn, response: Response,
             container: Container = Depends(get_container)):
    user, token = container.accounts.register(
        data.email, data.username, data.password, data.course_id)
    _set_cookie(response, token, container)
    return present_user(user, container)


@router.post("/auth/login")
def login(data: LoginIn, response: Response,
          container: Container = Depends(get_container)):
    user, token = container.accounts.login(data.login, data.password)
    _set_cookie(response, token, container)
    return present_user(user, container)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response,
           container: Container = Depends(get_container)):
    container.accounts.logout(session_token(request))
    response.delete_cookie(SESSION_COOKIE)


@router.get("/auth/me")
def me(user: User = Depends(current_user),
       container: Container = Depends(get_container)):
    return present_user(user, container)


@router.post("/me/courses", status_code=201)
def link_course(data: CourseIn, user: User = Depends(current_user),
                container: Container = Depends(get_container)):
    """Vincula curso adicional (RF-07)."""
    user = container.accounts.link_course(user, data.course_id)
    return present_user(user, container)
