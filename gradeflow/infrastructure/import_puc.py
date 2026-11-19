"""Carga de dados reais da PUC-Rio a partir dos arquivos dos scrapers.

Lê ``grade_<curso>.json`` (``scrapers/grade_curso.py``) e
``dados_materias.json`` (``scrapers/info_disciplina.py``) e grava no banco:

- as disciplinas, com pré-requisitos (OU de E), co-requisitos e ementa;
- o curso e sua grade (períodos, optativas e eletivas).

Se o curso já existe, a grade importada substitui as anteriores: os vínculos
dos alunos passam para a nova grade e os planejamentos e planejamentos
salvos desse curso são descartados (referenciam códigos da grade antiga) e
são recriados a partir da nova grade no próximo acesso.

Uso::

    python -m gradeflow.infrastructure.import_puc \\
        data/grade_ciencia_computacao.json --curso cc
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


def import_course(db: JsonDatabase, grade: dict, raw: dict, course_id: str,
                  course_name: Optional[str] = None,
                  level: CourseLevel = CourseLevel.GRADUACAO) -> list[str]:
    """Grava disciplinas, curso e grade. Retorna os avisos da carga."""
    warnings: list[str] = []
    disciplines = build_disciplines(raw)
    curriculum = build_curriculum(course_id, grade, raw, disciplines,
                                  warnings)
    course = Course(course_id, course_name or grade.get("curso")
                    or course_id, level)

    with db.transaction():
        col = db.collection("disciplines")
        for disc in disciplines.values():
            col[disc.id] = m.discipline_to_doc(disc)
        db.collection("courses")[course.id] = m.course_to_doc(course)

        curricula = db.collection("curricula")
        for key in [k for k, d in curricula.items()
                    if d["course_id"] == course_id]:
            del curricula[key]
        curricula[curriculum.id] = m.curriculum_to_doc(curriculum)

        for user in db.collection("users").values():
            for link in user.get("courses", []):
                if link["course_id"] == course_id:
                    link["curriculum_id"] = curriculum.id
        for name in ("plans", "saved_plans"):
            items = db.collection(name)
            for key in [k for k, d in items.items()
                        if d["course_id"] == course_id]:
                del items[key]
    return warnings


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Importa a grade e as disciplinas reais da PUC-Rio.")
    parser.add_argument("grade", type=Path,
                        help="grade_<curso>.json gerado por grade_curso.py")
    parser.add_argument("--disciplinas", type=Path,
                        default=Path("data/dados_materias.json"),
                        help="dados_materias.json de info_disciplina.py")
    parser.add_argument("--curso", help="id do curso no GradeFlow (padrão: "
                        "o nome do arquivo, ex. ciencia_computacao); use "
                        "um id existente para substituir a grade dele")
    parser.add_argument("--nome", help="nome do curso (padrão: o da página)")
    parser.add_argument("--pos", action="store_true",
                        help="curso de pós-graduação")
    parser.add_argument("--db", type=Path,
                        default=Path("data/gradeflow.json"))
    args = parser.parse_args()

    grade = json.loads(args.grade.read_text(encoding="utf-8"))
    raw = json.loads(args.disciplinas.read_text(encoding="utf-8"))
    course_id = args.curso or args.grade.stem.removeprefix("grade_")
    level = CourseLevel.POS if args.pos else CourseLevel.GRADUACAO

    db = JsonDatabase(args.db)
    warnings = import_course(db, grade, raw, course_id, args.nome, level)
    curriculum = db.collection("curricula")[f"{course_id}-{grade['ano']}"]
    total = sum(len(p["codes"]) for p in curriculum["periods"])
    print(f"Curso '{course_id}' importado: grade {grade['ano']}, "
          f"{len(curriculum['periods'])} períodos, {total} códigos.")
    for warning in dict.fromkeys(warnings):
        print(f"  aviso: {warning}")


if __name__ == "__main__":
    main()
