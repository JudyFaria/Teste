"""Casos de uso de cadastro, grafo e importação (UC01, UC02, UC03)."""

import pytest

from gradeflow.domain.shared import (
    AuthenticationError, DomainError, PermissionDenied, ValidationError,
)


def register(container, email="nova@puc.br", username="nova",
             course="cc"):
    return container.accounts.register(email, username, "segredo1", course)


# ------------------------------------------------------------- cadastro
def test_register_creates_account_course_and_suggested_plan(container):
    user, token = register(container)
    assert token
    assert [c.course_id for c in user.courses] == ["cc"]
    assert user.registration and len(user.registration) == 7
    view = container.planning.view(user, "cc")
    assert view["imported"] is False
    names = {i["name"] for i in view["items"] if i["period"] == 0}
    assert "Cálculo 1" in names


def test_password_is_stored_hashed_with_salt(container):
    user, _ = register(container)
    other, _ = register(container, "outra@puc.br", "outra")
    assert "segredo1" not in user.password_hash
    assert user.password_hash != other.password_hash
    assert user.password_hash.startswith("pbkdf2_sha256$")


@pytest.mark.parametrize("email,username", [
    ("ALUNO@gradeflow.local", "qualquer"), ("x@y.com", "aluno")])
def test_register_rejects_existing_email_or_username(container, email,
                                                     username):
    with pytest.raises(ValidationError):
        register(container, email, username)


def test_register_requires_course(container):
    with pytest.raises(ValidationError) as exc:
        register(container, course="")
    assert "course_id" in exc.value.details


def test_login_by_email_or_username(container):
    register(container)
    user, _ = container.accounts.login("nova", "segredo1")
    assert user.username == "nova"
    user, token = container.accounts.login("NOVA@puc.br", "segredo1")
    assert container.accounts.authenticate(token).id == user.id
    with pytest.raises(AuthenticationError):
        container.accounts.login("nova", "errada")


def test_logout_invalidates_session(container):
    _, token = register(container)
    container.accounts.logout(token)
    with pytest.raises(AuthenticationError):
        container.accounts.authenticate(token)


def test_link_additional_course(container, student):
    user = container.accounts.link_course(student, "mestrado-inf")
    assert [c.course_id for c in user.courses] == ["cc", "mestrado-inf"]
    view = container.planning.view(user, "mestrado-inf")
    assert any(i["name"] == "Metodologia de Pesquisa" for i in view["items"])
    with pytest.raises(DomainError):
        container.accounts.link_course(user, "cc")


def test_course_search_ignores_accents(container):
    found = container.courses.search("computacao")
    assert {c.name for c in found} == {"Ciência da Computação",
                                       "Engenharia de Computação"}


def test_coordinator_has_no_plan(container, coordinator):
    with pytest.raises((PermissionDenied, DomainError)):
        container.planning.view(coordinator, "cc")


# ------------------------------------------------------------------ grafo
def _item(view, name):
    return next(i for i in view["items"] if i["name"] == name)


def test_move_is_persisted(container, student):
    view = container.planning.view(student, "cc")
    ia = _item(view, "Inteligência Artificial")
    container.planning.move(student, "cc", ia["id"], 4)
    view = container.planning.view(student, "cc")
    assert _item(view, "Inteligência Artificial")["period"] == 4


def test_invalid_move_is_not_persisted(container, student):
    view = container.planning.view(student, "cc")
    calc2 = _item(view, "Cálculo 2")
    with pytest.raises(DomainError) as exc:
        container.planning.move(student, "cc", calc2["id"], 0)
    assert "Cálculo 1" in exc.value.message
    view = container.planning.view(student, "cc")
    assert _item(view, "Cálculo 2")["period"] == 1


def test_plan_view_has_edges_and_column_credits(container, student):
    view = container.planning.view(student, "cc")
    calc1, calc2 = _item(view, "Cálculo 1"), _item(view, "Cálculo 2")
    assert {"from": calc1["id"], "to": calc2["id"], "type": "pre"} \
        in view["edges"]
    assert any(e["type"] == "co" for e in view["edges"])
    assert view["columns"][0]["label"] == "Período atual"
    assert view["columns"][0]["credits"] == 18


def test_plan_is_isolated_per_student(container, student):
    other, _ = register(container)
    view = container.planning.view(student, "cc")
    container.planning.move(student, "cc",
                            _item(view, "Inteligência Artificial")["id"], 4)
    other_view = container.planning.view(other, "cc")
    assert _item(other_view, "Inteligência Artificial")["period"] == 3


# -------------------------------------------------------------- importação
def test_import_pending_places_disciplines(container, student, xlsx):
    content = xlsx([["Código", "Disciplina"],
                    ["MAT1163", "Cálculo 3"], ["INF1021", "Algoritmos"],
                    ["INF1301", "Eng. de Software"],
                    ["INF 1771", "IA"], ["MAT1320", "Discreta"]])
    view = container.planning.import_pending(
        student, "cc", "falta_cursar.xlsx", content)
    assert view["imported"] is True
    periods = {i["name"]: i["period"] for i in view["items"]}
    assert periods["Cálculo 3"] == 0
    assert periods["Eng. de Software"] == 1
    assert periods["Inteligência Artificial"] == 1
    assert periods["Matemática Discreta"] == 0  # optativa pré-escolhida
    assert "Cálculo 1" not in periods
    # pré-requisitos fora do falta cursar contam como cursados
    container.planning.move(student, "cc", next(
        i["id"] for i in view["items"] if i["name"] == "Cálculo 3"), 1)


@pytest.mark.parametrize("filename,content", [
    ("falta.pdf", b"PK\x03\x04qualquer"),
    ("falta.xlsx", b"isto nao e planilha"),
    ("falta.xlsx", b"PK\x03\x04corrompido"),
    ("falta.xlsx", b""),
])
def test_invalid_import_keeps_existing_data(container, student, filename,
                                            content):
    before = container.planning.view(student, "cc")
    with pytest.raises(ValidationError):
        container.planning.import_pending(student, "cc", filename, content)
    assert container.planning.view(student, "cc") == before


def test_import_without_known_codes_is_rejected(container, student, xlsx):
    content = xlsx([["Código"], ["XYZ9999"], ["texto"]])
    with pytest.raises(ValidationError) as exc:
        container.planning.import_pending(student, "cc", "f.xlsx", content)
    assert "Não encontramos" in exc.value.message


# ---------------------------------------------------------------- eletivas
def test_add_elective_from_any_course(container, student):
    view = container.planning.view(student, "cc")
    holder = next(i for i in view["items"]
                  if i["kind"] == "eletiva" and i["placeholder"])
    view = container.planning.add_elective(student, "cc", holder["id"],
                                           "ADM1001")
    added = _item(view, "Empreendedorismo")
    assert added["kind"] == "eletiva" and added["period"] == holder["period"]
    assert view["electives"]["counted_free"] == 4
    found = container.planning.search_disciplines("empreend")
    assert found[0]["id"] == "ADM1001"
