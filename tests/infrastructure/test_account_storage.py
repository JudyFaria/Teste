"""Contas em arquivos separados: data/login e data/usuarios."""

import json

import pytest

from gradeflow.domain.accounts import Role
from gradeflow.domain.shared import AuthenticationError
from gradeflow.infrastructure import contas
from gradeflow.infrastructure.json_db import JsonDatabase
from gradeflow.infrastructure.repositories import migrate_legacy_users
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher
from gradeflow.interfaces.api.container import Container, Settings


def make_container(tmp_path):
    db = JsonDatabase(tmp_path / "gradeflow.json")
    return Container(Settings(db_path=db.path, bootstrap="demo"), db=db,
                     hasher=Pbkdf2PasswordHasher(iterations=1000))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_login_and_user_data_are_saved_in_separate_folders(tmp_path):
    container = make_container(tmp_path)
    user, _ = container.accounts.register("ana@puc.br", "ana", "segredo1",
                                          "cc")

    main = read(tmp_path / "gradeflow.json")
    assert {"users", "credentials", "sessions", "plans"}.isdisjoint(main)

    credentials = read(tmp_path / "login" / "credenciais.json")[user.id]
    assert credentials["username"] == "ana"
    assert credentials["password_hash"].startswith("pbkdf2_sha256$")
    assert "segredo1" not in json.dumps(credentials)
    assert read(tmp_path / "login" / "sessoes.json")

    own = read(tmp_path / "usuarios" / f"{user.id}.json")
    profile = own["users"][user.id]
    assert profile["courses"][0]["course_id"] == "cc"
    assert "password_hash" not in profile and "email" not in profile
    assert list(own["plans"].values())[0]["student_id"] == user.id


def test_user_data_survives_restart(tmp_path):
    container = make_container(tmp_path)
    user, _ = container.accounts.register("ana@puc.br", "ana", "segredo1",
                                          "cc")
    container.saved_plans.save(user, "cc", "Meu plano")
    item = next(i for i in container.planning.view(user, "cc")["items"]
                if i["name"] == "Cálculo 3")
    container.planning.move(user, "cc", item["id"], 2)
    plan_before = container.repos.plans.get(user.id, "cc")

    again = make_container(tmp_path)
    logged, _ = again.accounts.login("ana", "segredo1")
    assert logged.email == "ana@puc.br"
    assert [s["name"] for s in again.saved_plans.list(logged, "cc")] == [
        "Meu plano"]
    assert again.repos.plans.get(user.id, "cc") == plan_before
    moved = next(i for i in again.planning.view(logged, "cc")["items"]
                 if i["id"] == item["id"])
    assert moved["period"] == 2


def test_each_user_has_own_file(tmp_path):
    container = make_container(tmp_path)
    ana, _ = container.accounts.register("ana@puc.br", "ana", "segredo1",
                                         "cc")
    bia, _ = container.accounts.register("bia@puc.br", "bia", "segredo1",
                                         "cc")
    for user in (ana, bia):
        own = read(tmp_path / "usuarios" / f"{user.id}.json")
        assert set(own["users"]) == {user.id}
        assert {d["student_id"] for d in own["plans"].values()} == {
            user.id}


def test_legacy_database_is_split_on_load(tmp_path):
    legacy = {
        "users": {"u1": {
            "id": "u1", "email": "a@b.co", "username": "velho",
            "password_hash": "pbkdf2_sha256$1$c2FsdA==$eA==",
            "role": "aluno", "registration": "2610009", "cr": None,
            "courses": []}},
        "sessions": {"h": {"user_id": "u1", "expires_at": "x"}},
        "saved_plans": {"s1": {"id": "s1", "student_id": "u1",
                               "course_id": "cc", "name": "x",
                               "created_at": "t", "items": []}},
        "sections": {},
    }
    (tmp_path / "gradeflow.json").write_text(json.dumps(legacy))

    db = JsonDatabase(tmp_path / "gradeflow.json")
    assert migrate_legacy_users(db) == 1
    db.save_pending()

    assert read(tmp_path / "gradeflow.json") == {"sections": {}}
    own = read(tmp_path / "usuarios" / "u1.json")
    assert "password_hash" not in own["users"]["u1"]
    assert "s1" in own["saved_plans"]
    assert read(tmp_path / "login" / "credenciais.json")["u1"][
        "username"] == "velho"
    assert "h" in read(tmp_path / "login" / "sessoes.json")


def test_single_users_file_is_split_per_user(tmp_path):
    (tmp_path / "usuarios").mkdir()
    (tmp_path / "usuarios" / "usuarios.json").write_text(json.dumps({
        "u1": {"id": "u1", "role": "aluno", "courses": []}}))
    db = JsonDatabase(tmp_path / "gradeflow.json")
    db.save_pending()
    assert not (tmp_path / "usuarios" / "usuarios.json").exists()
    assert read(tmp_path / "usuarios" / "u1.json")["users"]["u1"]


def test_catalog_is_not_copied_to_disk(tmp_path):
    db = JsonDatabase(tmp_path / "gradeflow.json", volatile={"courses"})
    with db.transaction():
        db.collection("courses")["cc"] = {"id": "cc"}
        db.collection("sections")["s"] = {"id": "s"}
    assert read(tmp_path / "gradeflow.json") == {"sections": {"s": {
        "id": "s"}}}


def test_create_coordinator_account(container):
    user = container.accounts.create_account(
        "coord2@puc.br", "coord2", "segredo1", Role.COORDENACAO)
    assert user.is_coordinator and user.courses == []
    assert user.registration is None
    logged, _ = container.accounts.login("coord2@puc.br", "segredo1")
    assert logged.id == user.id


def test_change_password_revokes_sessions(container):
    user, token = container.accounts.register("ana@puc.br", "ana",
                                              "segredo1", "cc")
    container.accounts.change_password("ana", "novasenha")
    with pytest.raises(AuthenticationError):
        container.accounts.authenticate(token)
    with pytest.raises(AuthenticationError):
        container.accounts.login("ana", "segredo1")
    container.accounts.login("ana", "novasenha")


def test_cli_creates_account(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(contas.getpass, "getpass", lambda _: "segredo1")
    db = str(tmp_path / "gradeflow.json")
    contas.main(["--db", db, "criar", "--perfil", "coordenacao",
                 "--email", "c@puc.br", "--usuario", "chefe"])
    contas.main(["--db", db, "listar"])
    out = capsys.readouterr().out
    assert "Conta criada: chefe" in out and "c@puc.br" in out
    assert "segredo1" not in (tmp_path / "login" /
                              "credenciais.json").read_text()
