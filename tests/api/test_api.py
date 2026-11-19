"""Testes ponta a ponta da API HTTP (autenticação, perfis e fluxos)."""

import pytest


def login(client, user="aluno", password="aluno123"):
    res = client.post("/api/auth/login",
                      json={"login": user, "password": password})
    assert res.status_code == 200, res.text
    return res.json()


def test_index_and_static_are_served(client):
    assert "GradeFlow" in client.get("/").text
    assert client.get("/static/js/app.js").status_code == 200


def test_course_list_is_public(client):
    res = client.get("/api/courses", params={"q": "design"})
    assert [c["name"] for c in res.json()] == ["Design"]


@pytest.mark.parametrize("method,url", [
    ("get", "/api/plan?course_id=cc"),
    ("get", "/api/catalog?course_id=cc"),
    ("get", "/api/saved-plans?course_id=cc"),
    ("get", "/api/enrollments"),
    ("get", "/api/admin/sections?term=2026.2"),
])
def test_authentication_required(client, method, url):
    res = getattr(client, method)(url)
    assert res.status_code == 401
    assert res.json()["code"] == "nao_autenticado"


def test_register_flow_sets_session_cookie(client):
    res = client.post("/api/auth/register", json={
        "email": "nova@puc.br", "username": "nova",
        "password": "segredo1", "course_id": "design"})
    assert res.status_code == 201
    assert "gradeflow_session" in res.cookies
    me = client.get("/api/auth/me").json()
    assert me["courses"][0]["name"] == "Design"
    assert "password_hash" not in me
    plan = client.get("/api/plan", params={"course_id": "design"}).json()
    assert plan["columns"][0]["label"] == "Período atual"


def test_register_validation_errors(client):
    res = client.post("/api/auth/register", json={
        "email": "x", "username": "a", "password": "1", "course_id": ""})
    assert res.status_code == 422
    assert set(res.json()["details"]) == {"email", "username", "password"}


def test_wrong_password(client):
    res = client.post("/api/auth/login",
                      json={"login": "aluno", "password": "errada"})
    assert res.status_code == 401


def test_rejected_move_returns_explanation(client):
    login(client)
    plan = client.get("/api/plan", params={"course_id": "cc"}).json()
    calc2 = next(i for i in plan["items"] if i["name"] == "Cálculo 2")
    res = client.post("/api/plan/moves", json={
        "course_id": "cc", "item_id": calc2["id"], "target_period": 0})
    assert res.status_code == 422
    body = res.json()
    assert body["code"] == "movimentacao_invalida"
    assert body["details"]["tipo"] == "pre_requisito"
    assert "Cálculo 1" in body["detail"]


def test_import_upload(client, xlsx):
    login(client)
    content = xlsx([["MAT1163"], ["INF1021"]])
    res = client.post(
        "/api/plan/import", data={"course_id": "cc"},
        files={"file": ("falta_cursar.xlsx", content,
                        "application/vnd.openxmlformats-officedocument."
                        "spreadsheetml.sheet")})
    assert res.status_code == 200, res.text
    assert res.json()["imported_count"] == 2
    bad = client.post("/api/plan/import", data={"course_id": "cc"},
                      files={"file": ("a.xlsx", b"nada", "text/plain")})
    assert bad.status_code == 422


def test_student_cannot_access_admin(client):
    login(client)
    res = client.get("/api/admin/sections", params={"term": "2026.2"})
    assert res.status_code == 403


def test_coordinator_creates_section_with_confirmation(client):
    login(client, "coordenacao", "coord123")
    body = {"discipline_id": "INF1010", "code": "3XZ", "term": "2026.2",
            "capacity": 25,
            "slots": [{"day": "TER", "start": "08:00", "end": "10:00"}]}
    res = client.post("/api/admin/sections", json=body)
    assert res.status_code == 409
    assert res.json()["details"]["avisos"]
    res = client.post("/api/admin/sections", json={**body, "confirm": True})
    assert res.status_code == 201
    zero = client.post("/api/admin/sections",
                       json={**body, "code": "3XY", "capacity": 0})
    assert zero.status_code == 422


def test_full_enrollment_flow(client):
    login(client)
    choices = [("MAT1161", "3VA"), ("INF1005", "3WA"), ("MAT1200", "3XA"),
               ("INF1007", "3YB"), ("LET1040", "3ZA")]
    for disc, code in choices:
        res = client.put("/api/catalog/selections", json={
            "course_id": "cc", "discipline_id": disc,
            "section_id": f"2026.2-{disc}-{code}"})
        assert res.status_code == 200, res.text
    review = client.get("/api/enrollment/review",
                        params={"course_id": "cc"}).json()
    assert review["can_confirm"]
    res = client.post("/api/enrollment/confirm", json={"course_id": "cc"})
    assert res.json()["created"] == 5
    mine = client.get("/api/enrollments").json()
    res = client.delete(f"/api/enrollments/{mine[0]['id']}")
    assert len(res.json()) == 4


def test_saved_plan_endpoints(client):
    login(client)
    res = client.post("/api/saved-plans",
                      json={"course_id": "cc", "name": "Plano"})
    assert res.status_code == 201
    sid = res.json()["id"]
    renamed = client.patch(f"/api/saved-plans/{sid}", json={"name": "Novo"})
    assert renamed.json()["name"] == "Novo"
    assert client.post(f"/api/saved-plans/{sid}/restore").status_code == 200
    assert client.delete(f"/api/saved-plans/{sid}").status_code == 204
    assert client.get(f"/api/saved-plans/{sid}").status_code == 404


def test_logout(client):
    login(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401
