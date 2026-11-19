"""Dependências do FastAPI: container e usuário autenticado."""

from typing import Optional

from fastapi import Depends, Request

from gradeflow.domain.accounts import User
from gradeflow.interfaces.api.container import Container

SESSION_COOKIE = "gradeflow_session"


def get_container(request: Request) -> Container:
    return request.app.state.container


def session_token(request: Request) -> Optional[str]:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(SESSION_COOKIE)


def current_user(request: Request,
                 container: Container = Depends(get_container)) -> User:
    """Exige autenticação (RF-09, RNF-07)."""
    return container.accounts.authenticate(session_token(request))
