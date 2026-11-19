"""Carga de dados reais da PUC-Rio a partir dos arquivos dos scrapers.

Lê ``grade_<curso>.json`` (``scrapers/grade_curso.py``) e
``dados_materias.json`` (``scrapers/info_disciplina.py``) e grava no banco:

- as disciplinas, com pré-requisitos (OU de E), co-requisitos e ementa;
- o curso e sua grade (períodos, optativas e eletivas).

Se o curso já existe, a grade importada substitui as anteriores: os vínculos
dos alunos passam para a nova grade e os planejamentos e planejamentos
salvos desse curso são descartados (referenciam códigos da grade antiga) e
são recriados a partir da nova grade no próximo acesso.

Na inicialização da aplicação, ``load_puc_data`` lê todos os
``data/grade_<curso>.json`` direto dos arquivos (o catálogo fica só em
memória, sem cópia no banco). Para conferir a carga e os avisos::

    python -m gradeflow.infrastructure.import_puc [data]
"""

import argparse
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Optional

from gradeflow.domain.curriculum import (
    CodeKind, Course, CourseLevel, CurricularCode, Curriculum,
    CurriculumPeriod, Discipline,
)
from gradeflow.infrastructure import mappers as m
from gradeflow.infrastructure.json_db import JsonDatabase

CODE_RE = re.compile(r"^[A-Z]{3}\d{4}$")


def is_slot(code: str, data: Optional[dict] = None) -> bool:
    """Códigos de vaga da grade (optativas, eletivas, atividades).

    Na PUC eles têm número iniciado por 0 (CRE0712, ELL0900, ACP0900...) e
    não são disciplinas cursáveis.
    """
    return code[3] == "0" or bool(data and data.get("grupo_disciplinas"))


def _clean_prerequisites(groups) -> tuple[tuple[str, ...], ...]:
    """Mantém só códigos de disciplina em cada alternativa.

    Requisitos que não são disciplinas ("118 créditos", "CTC (nivel 2)")
    não são modelados; se uma alternativa fica vazia, ela não exige
    nenhuma disciplina e portanto a disciplina não tem pré-requisito.
    """
    cleaned = []
    for group in groups or []:
        codes = tuple(dict.fromkeys(
            c.strip().upper() for c in group if CODE_RE.match(c.strip())))
        if not codes:
            return ()
        if codes not in cleaned:
            cleaned.append(codes)
    return tuple(cleaned)


def build_disciplines(raw: dict) -> dict[str, Discipline]:
    disciplines = {}
    for code, data in raw.items():
        if not data or not CODE_RE.match(code) or is_slot(code, data):
            continue
        if data.get("creditos") is None:
            continue
        disciplines[code] = Discipline(
            id=code,
            name=" ".join((data.get("nome") or code).split()),
            credits=int(data["creditos"]),
            syllabus=data.get("ementa") or "",
            prerequisites=_clean_prerequisites(data.get("pre_requisitos")),
            corequisites=tuple(dict.fromkeys(
                c for c in data.get("co_requisitos") or []
                if CODE_RE.match(c) and c != code)),
        )
    return disciplines


def build_curriculum(course_id: str, grade: dict, raw: dict,
                     disciplines: dict[str, Discipline],
                     warnings: list[str]) -> Curriculum:
    """Monta a grade; acrescenta a ``disciplines`` as que faltarem."""
    year = grade.get("ano") or 0
    counter = 0
    periods = []
    for period in grade["periodos"]:
        codes = []
        for row in period["codigos"]:
            code = row["codigo"]
            credits = row.get("creditos")
            data = raw.get(code) or {}
            counter += 1
            code_id = f"{course_id}-{year}-{counter}"
            name = (row.get("nome") or "").upper()

            if not is_slot(code, data):
                if code not in disciplines:
                    warnings.append(
                        f"{code}: sem dados em dados_materias.json; "
                        "importada sem requisitos.")
                    disciplines[code] = Discipline(
                        code, row.get("nome") or code, credits or 0)
                elif row.get("nome"):
                    # nome por extenso da página da grade, em vez do
                    # abreviado em maiúsculas da ementa
                    disciplines[code] = replace(disciplines[code],
                                                name=row["nome"])
                codes.append(CurricularCode(
                    code_id, code, CodeKind.NORMAL, discipline_id=code,
                    credits=disciplines[code].credits))
            elif data.get("grupo_disciplinas"):
                options = tuple(dict.fromkeys(
                    o["codigo"].strip().upper()
                    for o in data["grupo_disciplinas"]))
                missing = [o for o in options if o not in disciplines]
                options = tuple(o for o in options if o in disciplines)
                if missing:
                    warnings.append(
                        f"{code}: opções sem dados ignoradas: "
                        f"{', '.join(missing)}.")
                if not options:
                    warnings.append(f"{code}: nenhuma opção com dados; "
                                    "código não importado.")
                    continue
                codes.append(CurricularCode(
                    code_id, code, CodeKind.OPTATIVA, options=options,
                    credits=credits or disciplines[options[0]].credits))
            elif "ELET" in name and credits:
                orientation = (frozenset(disciplines) if "ORIENT" in name
                               else frozenset())
                codes.append(CurricularCode(
                    code_id, code, CodeKind.ELETIVA, min_credits=credits,
                    credits=credits, orientation_ids=orientation))
            else:
                warnings.append(f"{code} ({row.get('nome')}): sem dados "
                                "das opções; código não importado.")
        periods.append(CurriculumPeriod(period["numero"], tuple(codes)))

    for row in grade.get("sem_periodo", []):
        warnings.append(f"{row['codigo']} ({row.get('nome')}): sem período "
                        "definido na grade; não entra no planejamento.")
    return Curriculum(f"{course_id}-{year}", course_id, year, tuple(periods))


def build_course(grade: dict, raw: dict, course_id: str,
                 course_name: Optional[str] = None,
                 level: CourseLevel = CourseLevel.GRADUACAO):
    """Monta disciplinas, curso e grade, sem gravar nada."""
    warnings: list[str] = []
    disciplines = build_disciplines(raw)
    curriculum = build_curriculum(course_id, grade, raw, disciplines,
                                  warnings)
    course = Course(course_id, course_name or grade.get("curso")
                    or course_id, level)
    return disciplines, course, curriculum, warnings


def _store_catalog(db: JsonDatabase, disciplines, course,
                   curriculum) -> None:
    col = db.collection("disciplines")
    for disc in disciplines.values():
        col[disc.id] = m.discipline_to_doc(disc)
    db.collection("courses")[course.id] = m.course_to_doc(course)
    curricula = db.collection("curricula")
    for key in [k for k, d in curricula.items()
                if d["course_id"] == course.id]:
        del curricula[key]
    curricula[curriculum.id] = m.curriculum_to_doc(curriculum)


def _relink_students(db: JsonDatabase, course_id: str, curriculum_id: str,
                     only_stale: bool) -> None:
    """Passa os alunos do curso para a grade nova e descarta os
    planejamentos (e salvos) deles nesse curso, que apontam para códigos
    da grade antiga; o planejamento é recriado no próximo acesso.

    ``only_stale``: mexe só em quem ainda está numa grade que mudou.
    """
    affected = set()
    for user in db.collection("users").values():
        for link in user.get("courses", []):
            if link["course_id"] != course_id:
                continue
            if only_stale and link["curriculum_id"] == curriculum_id:
                continue
            link["curriculum_id"] = curriculum_id
            affected.add(user["id"])
    for name in ("plans", "saved_plans"):
        items = db.collection(name)
        for key in [k for k, d in items.items()
                    if d["course_id"] == course_id
                    and (not only_stale or d["student_id"] in affected)]:
            del items[key]


def import_course(db: JsonDatabase, grade: dict, raw: dict, course_id: str,
                  course_name: Optional[str] = None,
                  level: CourseLevel = CourseLevel.GRADUACAO) -> list[str]:
    """Grava disciplinas, curso e grade, substituindo a grade anterior do
    curso (com os planejamentos dela). Retorna os avisos da carga."""
    disciplines, course, curriculum, warnings = build_course(
        grade, raw, course_id, course_name, level)
    with db.transaction():
        _store_catalog(db, disciplines, course, curriculum)
        _relink_students(db, course_id, curriculum.id, only_stale=False)
    return warnings


GRADE_PREFIX = "grade_"
RAW_FILE = "dados_materias.json"
STATUSES = ["AP", "CP", "CL", "EA", "LT", "RF", "RM"]
CATALOG = ("courses", "curricula", "disciplines", "statuses")


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_puc_data(db: JsonDatabase,
                  data_dir: Path) -> dict[str, list[str]]:
    """Carrega o catálogo real de ``data_dir`` a cada inicialização: cada
    ``grade_<curso>.json`` vira o curso ``<curso>``, com as disciplinas de
    ``dados_materias.json``. Os arquivos dos scrapers são a fonte; o banco
    deve tratar ``CATALOG`` como coleções voláteis (não as grava).

    Alunos de um curso cuja grade mudou de ano passam para a nova e perdem
    só o planejamento desse curso. Retorna os avisos de cada curso.
    """
    data_dir = Path(data_dir)
    raw_path = data_dir / RAW_FILE
    raw = _read_json(raw_path) if raw_path.exists() else {}
    report: dict[str, list[str]] = {}
    with db.transaction():
        for name in CATALOG:
            db.collection(name).clear()
        statuses = db.collection("statuses")
        for sigla in STATUSES:
            statuses[sigla] = {"sigla": sigla, "descricao": sigla}
        for path in sorted(data_dir.glob(f"{GRADE_PREFIX}*.json")):
            course_id = path.stem.removeprefix(GRADE_PREFIX)
            disciplines, course, curriculum, warnings = build_course(
                _read_json(path), raw, course_id)
            _store_catalog(db, disciplines, course, curriculum)
            _relink_students(db, course_id, curriculum.id, only_stale=True)
            report[course_id] = warnings
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Confere a carga dos dados reais da PUC-Rio (a "
                    "aplicação carrega os arquivos sozinha ao iniciar).")
    parser.add_argument("data_dir", type=Path, nargs="?",
                        default=Path("data"))
    args = parser.parse_args()

    db = JsonDatabase()
    report = load_puc_data(db, args.data_dir)
    if not report:
        print(f"Nenhum grade_*.json em {args.data_dir}.")
    for course_id, warnings in report.items():
        cur = next(d for d in db.collection("curricula").values()
                   if d["course_id"] == course_id)
        total = sum(len(p["codes"]) for p in cur["periods"])
        print(f"Curso '{course_id}': grade {cur['year']}, "
              f"{len(cur['periods'])} períodos, {total} códigos.")
        for warning in dict.fromkeys(warnings):
            print(f"  aviso: {warning}")


if __name__ == "__main__":
    main()
