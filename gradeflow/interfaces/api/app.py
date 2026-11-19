"""Aplicação FastAPI: rotas da API e arquivos estáticos da interface web.

Execução: ``uvicorn gradeflow.interfaces.api.app:app``
"""

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from gradeflow.domain import shared
from gradeflow.interfaces.api.container import Container, Settings
from gradeflow.interfaces.api.routers import admin, auth, student

WEB_DIR = Path(__file__).resolve().parent.parent / "web" / "static"

STATUS = [
    (shared.AuthenticationError, 401),
    (shared.PermissionDenied, 403),
    (shared.NotFoundError, 404),
    (shared.ConfirmationRequired, 409),
    (shared.DomainError, 422),
]


class RevalidatedStaticFiles(StaticFiles):
    """Arquivos estáticos que o navegador sempre revalida (ETag).

    Sem ``Cache-Control`` o navegador usa cache heurístico e pode continuar
    executando JS/CSS antigos depois de uma atualização.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _status_for(error: shared.DomainError) -> int:
    for cls, status in STATUS:
        if isinstance(error, cls):
            return status
    return 422


def create_app(settings: Optional[Settings] = None,
               container: Optional[Container] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="GradeFlow", version="1.0",
                  description="Planejamento de períodos e matrícula.")
    app.state.container = container or Container(settings)
    if settings.https_redirect:
        app.add_middleware(HTTPSRedirectMiddleware)  # RNF-10

    @app.exception_handler(shared.DomainError)
    async def domain_error(_: Request, exc: shared.DomainError):
        return JSONResponse(status_code=_status_for(exc), content={
            "detail": exc.message, "code": exc.code,
            "details": exc.details})

    @app.exception_handler(RequestValidationError)
    async def request_error(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={
            "detail": "Dados enviados em formato inválido.",
            "code": "formato_invalido",
            "details": {"erros": [e.get("msg") for e in exc.errors()]}})

    app.include_router(auth.router)
    app.include_router(student.router)
    app.include_router(admin.router)
    app.mount("/static", RevalidatedStaticFiles(directory=WEB_DIR),
              name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB_DIR / "index.html",
                            headers={"Cache-Control": "no-cache"})

    return app


def __getattr__(name: str):
    """Cria ``app`` sob demanda, para não abrir o banco ao importar."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
