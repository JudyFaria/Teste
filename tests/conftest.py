import io

import pytest
from fastapi.testclient import TestClient

from gradeflow.infrastructure.json_db import JsonDatabase
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher
from gradeflow.interfaces.api.app import create_app
from gradeflow.interfaces.api.container import Container, Settings


@pytest.fixture
def container():
    """Aplicação completa sobre banco em memória com os dados de exemplo."""
    settings = Settings(db_path=None, term="2026.2", bootstrap="demo")
    return Container(settings, db=JsonDatabase(),
                     hasher=Pbkdf2PasswordHasher(iterations=1000))


@pytest.fixture
def client(container):
    app = create_app(container.settings, container)
    return TestClient(app)


@pytest.fixture
def student(container):
    return container.repos.users.by_username("aluno")


@pytest.fixture
def coordinator(container):
    return container.repos.users.by_username("coordenacao")


def make_xlsx(rows):
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def xlsx():
    return make_xlsx
