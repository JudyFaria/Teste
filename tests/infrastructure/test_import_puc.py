"""Carga dos dados reais gerados pelos scrapers."""

from gradeflow.domain.curriculum import CodeKind
from gradeflow.infrastructure import repositories as r
from gradeflow.infrastructure.import_puc import import_course
from gradeflow.infrastructure.json_db import JsonDatabase

RAW = {
    "INF1037": {"nome": "PROGRAMACAO EM C", "ementa": "C.",
                "pre_requisitos": [], "co_requisitos": [],
                "grupo_disciplinas": [], "creditos": 4},
    "INF1010": {"nome": "ESTRUTURAS DE DADOS AVANCADAS", "ementa": None,
                "pre_requisitos": [["INF1006"], ["INF1037"]],
                "co_requisitos": ["INF1037", "INF1037"],
                "grupo_disciplinas": [], "creditos": 4},
    "INF1950": {"nome": "PROJETO FINAL I", "ementa": None,
                "pre_requisitos": [["120 créditos"]], "co_requisitos": [],
                "grupo_disciplinas": [], "creditos": 2},
    "MAT4162": {"nome": "CALCULO", "ementa": None,
                "pre_requisitos": [["CTC (nivel 2)", "MAT4161"]],
                "co_requisitos": [], "grupo_disciplinas": [],
                "creditos": 4},
    "CRE0712": {"nome": "OPTATIVAS DE CRISTIANISMO", "ementa": None,
                "pre_requisitos": [], "co_requisitos": [],
                "grupo_disciplinas": [{"codigo": "CRE1212", "nome": ""},
                                      {"codigo": "CRE9999", "nome": ""}],
                "creditos": None},
    "CRE1212": {"nome": "O CRIST", "ementa": None, "pre_requisitos": [],
                "co_requisitos": [], "grupo_disciplinas": [],
                "creditos": 4},
    "ELO0900": {"nome": "ELETIVAS DE ORIENTACAO", "ementa": None,
                "pre_requisitos": [], "co_requisitos": [],
                "grupo_disciplinas": [], "creditos": 0},
}

GRADE = {
    "curso": "Ciência da Computação", "ano": 2023,
    "periodos": [
        {"numero": 1, "codigos": [
            {"codigo": "INF1037", "nome": "Programação em C",
             "creditos": 4}]},
        {"numero": 2, "codigos": [
            {"codigo": "INF1010", "nome": "Estruturas de Dados Avançadas",
             "creditos": 4},
            {"codigo": "CRE0712", "nome": "Optativas", "creditos": 4},
            {"codigo": "ELO0900", "nome": "Eletivas de Orientação",
             "creditos": 8},
            {"codigo": "INF1999", "nome": "Sem Dados", "creditos": 2}]},
    ],
    "sem_periodo": [{"codigo": "ACP0900", "nome": "Atividades",
                     "creditos": 10}],
}


def _import(db=None):
    db = db or JsonDatabase()
    warnings = import_course(db, GRADE, RAW, "cc")
    return db, warnings


def test_disciplines_keep_only_discipline_requirements():
    db, _ = _import()
    discs = r.JsonDisciplineRepository(db).all()
    assert discs["INF1010"].prerequisites == (("INF1006",), ("INF1037",))
    assert discs["INF1010"].corequisites == ("INF1037",)
    assert discs["INF1010"].name == "Estruturas de Dados Avançadas"
    assert discs["INF1950"].prerequisites == ()
    assert discs["MAT4162"].prerequisites == (("MAT4161",),)
    assert "CRE0712" not in discs and "ELO0900" not in discs


def test_curriculum_codes_and_warnings():
    db, warnings = _import()
    cur = r.JsonCurriculumRepository(db).get("cc-2023")
    kinds = {c.code: c for _, c in cur.all_codes()}
    assert kinds["CRE0712"].kind is CodeKind.OPTATIVA
    assert kinds["CRE0712"].options == ("CRE1212",)
    assert kinds["ELO0900"].kind is CodeKind.ELETIVA
    assert kinds["ELO0900"].min_credits == 8
    assert "INF1037" in kinds["ELO0900"].orientation_ids
    assert kinds["INF1999"].kind is CodeKind.NORMAL
    assert any("CRE9999" in w for w in warnings)
    assert any("ACP0900" in w for w in warnings)


def test_reimport_replaces_course_curricula_and_plans(container):
    db = container.db
    student = container.repos.users.by_username("aluno")
    container.planning.ensure_plan(student, "cc")
    _import(db)
    assert [c.id for c in container.repos.curricula.for_course("cc")] == [
        "cc-2023"]
    student = container.repos.users.by_username("aluno")
    assert student.course_link("cc").curriculum_id == "cc-2023"
    view = container.planning.view(student, "cc")
    assert view["curriculum_year"] == 2023
