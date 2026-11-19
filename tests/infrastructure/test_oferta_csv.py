"""Oferta de turmas em CSV por departamento (data/oferta_disciplinas)."""

import csv

import pytest

from gradeflow.application.offering import SectionData
from gradeflow.infrastructure.json_db import JsonDatabase
from gradeflow.infrastructure.oferta_csv import (
    COLUMNS, CsvSectionRepository, split,
)
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher
from gradeflow.interfaces.api.container import Container, Settings

ROWS = [
    # linhas repetidas, com vagas e sala variando (como no arquivo real)
    ("20261", "INF1010-3WA", "INF1010", "3WA", "Estruturas De Dados",
     "Terca", "13:00", "15:00", "SALA_1", "0", "4", "PROF_A", "INF"),
    ("20261", "INF1010-3WA", "INF1010", "3WA", "Estruturas De Dados",
     "Terca", "13:00", "15:00", "SALA_1", "40", "4", "PROF_B", "INF"),
    ("20261", "INF1010-3WA", "INF1010", "3WA", "Estruturas De Dados",
     "Quinta", "13:00", "15:00", "", "40", "4", "PROF_A", "INF"),
    ("20261", "MAT4161-3VA", "MAT4161", "3VA", "Algebra Linear",
     "Segunda", "09:00", "11:00", "SALA_2", "30", "4", "PROF_C", "MAT"),
    ("20252", "ADM1010-2WA", "ADM1010", "2WA", "Analise Empresarial",
     "Sexta", "07:00", "09:00", "", "0", "4", "PROF_D", "INF"),
    # horários sobrepostos: inválida, mas preservada no arquivo
    ("20261", "ENG4922-3VA", "ENG4922", "3VA", "Projeto", "Segunda",
     "12:00", "15:00", "", "10", "4", "PROF_E", "CPE"),
    ("20261", "ENG4922-3VA", "ENG4922", "3VA", "Projeto", "Segunda",
     "13:00", "16:00", "", "10", "4", "PROF_E", "CPE"),
]


def _rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture
def folder(tmp_path):
    source = tmp_path / "turmas_horarios.csv"
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        writer.writerows(ROWS)
    lista = tmp_path / "lista.json"
    lista.write_text('["INF1010", "INF1950", "CRE0712"]', encoding="utf-8")
    raw = tmp_path / "dados_materias.json"
    raw.write_text('{"INF1950": {"nome": "PROJETO FINAL I", "creditos": 2,'
                   ' "grupo_disciplinas": []},'
                   ' "CRE0712": {"nome": "OPTATIVAS", "grupo_disciplinas":'
                   ' [{"codigo": "CRE1100"}]}}', encoding="utf-8")
    out = tmp_path / "oferta_disciplinas"
    notes = split(source, out, lista, raw)
    assert any("CRE0712" in n and "sem turma própria" in n for n in notes)
    return out


def test_split_creates_one_deduplicated_file_per_department(folder):
    assert sorted(p.name for p in folder.glob("*.csv")) == [
        "CPE.csv", "INF.csv", "MAT.csv"]
    inf = _rows(folder / "INF.csv")
    turma = [r for r in inf if r["turma_id"] == "INF1010-3WA"]
    assert [(r["dia_semana"], r["sala_id"], r["vagas"]) for r in turma] == [
        ("Terca", "SALA_1", "40"), ("Quinta", "", "40")]
    assert turma[0]["professor_id"] == "PROF_A|PROF_B"
    # disciplina da lista sem turma ganha uma provisória em cada período
    assert {r["periodo"] for r in inf if r["cod_disciplina"] == "INF1950"} \
        == {"20252", "20261"}


def test_repository_loads_and_writes_back(folder):
    repo = CsvSectionRepository(folder)
    assert repo.terms() == ["2026.1", "2025.2"]
    section = repo.get("20261-INF1010-3WA")
    assert section.capacity == 40 and len(section.slots) == 2
    assert repo.get("20252-ADM1010-2WA").capacity == 0  # turma sem vagas
    assert repo.get("20261-ENG4922-3VA") is None
    assert repo.warnings and "ENG4922" in repo.warnings[0]
    assert repo.details("20261-INF1010-3WA")["department"] == "INF"

    new_id = repo.next_id("MAT4161", "3VB", "2026.1")
    assert new_id == "20261-MAT4161-3VB"
    from dataclasses import replace
    repo.add(replace(repo.get("20261-MAT4161-3VA"), id=new_id, code="3VB"))
    reloaded = CsvSectionRepository(folder)
    assert reloaded.get(new_id).code == "3VB"
    assert reloaded.details(new_id)["department"] == "MAT"
    # a turma inválida continua no arquivo do departamento
    assert any(r["turma_id"] == "ENG4922-3VA"
               for r in _rows(folder / "CPE.csv"))


@pytest.fixture
def coord_container(folder):
    settings = Settings(db_path=None, bootstrap="demo",
                        data_dir=folder.parent)
    container = Container(settings, db=JsonDatabase(),
                          hasher=Pbkdf2PasswordHasher(iterations=1000))
    container.repos.sections = CsvSectionRepository(folder)
    container.offering.repos = container.repos
    return container


def test_coordinator_filters_by_name_department_and_day(coord_container):
    c = coord_container
    coord = c.repos.users.by_username("coordenacao")
    term = "2026.1"
    codes = lambda **kw: [r["discipline_id"]  # noqa: E731
                          for r in c.offering.list(coord, term, **kw)]
    assert codes(query="algebra") == ["MAT4161"]
    assert codes(query="inf1010") == ["INF1010"]
    assert set(codes(departments=["MAT", "inf"])) == {
        "INF1010", "INF1950", "MAT4161"}
    assert codes(departments=["MAT"], day="TER") == []
    assert codes(day="QUI") == ["INF1010"]
    depts = c.offering.departments(coord, term)
    assert {d["code"] for d in depts} == {"INF", "MAT"}

    created = c.offering.create(coord, SectionData(
        "ADM1010", "2WB", "2025.2", 15,
        [{"day": "SEG", "start": "07:00", "end": "09:00"}]))
    assert created["id"] == "20252-ADM1010-2WB"
    rows = _rows(c.repos.sections.directory / "INF.csv")
    assert any(r["turma_id"] == "ADM1010-2WB" and r["vagas"] == "15"
               for r in rows)
