"""Carga inicial do banco JSON com dados de exemplo.

Os nomes de disciplinas, códigos, horários e vagas são ilustrativos, como
no mapa de telas do SRS. Grades, disciplinas e oferta ficam no banco, e não
no código da aplicação (RNF-17): este módulo apenas popula o banco vazio.

Uso: ``python -m gradeflow.infrastructure.seed [--reset] [caminho.json]``
"""

import argparse
from pathlib import Path

from gradeflow.application.ports import PasswordHasher
from gradeflow.domain.accounts import CourseLink, Role, User
from gradeflow.domain.curriculum import (
    CodeKind, Course, CourseLevel, CurricularCode, Curriculum,
    CurriculumPeriod, Discipline,
)
from gradeflow.domain.enrollment import Enrollment
from gradeflow.domain.offering import ClassSection, TimeSlot, Weekday
from gradeflow.domain.planning import build_plan
from gradeflow.infrastructure import repositories as r
from gradeflow.infrastructure.json_db import (
    USERS_DIR, JsonDatabase, account_files,
)
from gradeflow.infrastructure.security import Pbkdf2PasswordHasher

TERM = "2026.2"

# código: (nome, créditos, pré-requisitos (alternativas), co-requisitos)
DISCIPLINES = {
    "MAT1161": ("Cálculo 1", 4, [], []),
    "MAT1162": ("Cálculo 2", 4, [["MAT1161"]], []),
    "MAT1163": ("Cálculo 3", 4, [["MAT1162"]], []),
    "MAT1200": ("Álgebra Linear 1", 4, [], []),
    "MAT1310": ("Probabilidade e Estatística", 4, [["MAT1161"]], []),
    "MAT1320": ("Matemática Discreta", 4, [], []),
    "MAT1610": ("Otimização", 4, [["MAT1200"]], []),
    "INF1005": ("Programação 1", 4, [], []),
    "INF1007": ("Introdução à Computação", 4, [], []),
    "INF1010": ("Estruturas de Dados", 4, [["INF1005"]], []),
    "INF1012": ("Lógica para Computação", 4, [], []),
    "INF1021": ("Algoritmos Avançados", 4, [["INF1010"]], []),
    "INF1022": ("Analisadores Léxicos e Sintáticos", 4, [["INF1010"]], []),
    "INF1301": ("Eng. de Software", 4, [["INF1383"]], []),
    "INF1316": ("Sistemas Operacionais", 4, [["INF1010"]], []),
    "INF1383": ("Banco de Dados", 4, [["INF1010"]], []),
    "INF1403": ("IHC", 4, [["INF1301"]], []),
    "INF1407": ("Redes", 4, [["INF1316"]], []),
    "INF1612": ("Compiladores", 4, [["INF1022"]], []),
    "INF1640": ("Teoria da Computação", 4, [["INF1012"]], []),
    "INF1761": ("Computação Gráfica", 4, [["INF1021", "MAT1200"]], []),
    "INF1771": ("Inteligência Artificial", 4, [["INF1021"]], []),
    "INF1608": ("Análise Numérica", 4, [["MAT1162", "INF1005"]], []),
    "INF1629": ("Segurança da Informação", 4, [["INF1407"]], []),
    "INF2101": ("Projeto Final", 4, [["INF1403"], ["INF1407"]], []),
    "INF2102": ("Trabalho de Conclusão", 4, [["INF2101"]], []),
    "FIS1033": ("Física 1", 4, [], ["MAT1161"]),
    "FIS1034": ("Laboratório de Física 1", 2, [], ["FIS1033"]),
    "FIS1041": ("Física 2", 4, [["FIS1033"]], ["MAT1163"]),
    "LET1040": ("Comunicação e Expressão", 2, [], []),
    "ENG1040": ("Circuitos Elétricos", 4, [["FIS1041"]], []),
    "ENG1400": ("Sistemas Digitais", 4, [["INF1007"]], []),
    "ENG1450": ("Arquitetura de Computadores", 4, [["ENG1400"]], []),
    "ADM1001": ("Empreendedorismo", 4, [], []),
    "ART1101": ("História da Arte", 4, [], []),
    "ECO1101": ("Introdução à Economia", 4, [], []),
    "FIL1001": ("Ética", 2, [], []),
    "LET1501": ("Inglês Técnico", 2, [], []),
    "DSG1001": ("Fundamentos do Design", 4, [], []),
    "DSG1002": ("Desenho de Observação", 4, [], []),
    "DSG1101": ("Tipografia", 4, [["DSG1001"]], []),
    "DSG1102": ("Design de Interação", 4, [["DSG1001"]], []),
    "DSG1201": ("Projeto de Design 1", 4, [["DSG1101"]], ["DSG1102"]),
    "DSG1202": ("Projeto de Design 2", 4, [["DSG1201"]], []),
    "INF2900": ("Metodologia de Pesquisa", 4, [], []),
    "INF2901": ("Tópicos em Engenharia de Software", 4, [], []),
    "INF2902": ("Aprendizado de Máquina", 4, [], []),
    "INF2903": ("Seminários de Dissertação", 2, [["INF2900"]], []),
}

ELECTIVE_POOL = ["ADM1001", "ART1101", "ECO1101", "FIL1001", "LET1501",
                 "ENG1040", "MAT1610", "DSG1001"]
ORIENTATION = {"ENG1040", "MAT1610"}


def _n(code):
    return ("N", code)


def _o(code, *options):
    return ("O", code, options)


def _e(code, credits):
    return ("E", code, credits)


CURRICULA = {
    "cc": ("Ciência da Computação", CourseLevel.GRADUACAO, 2024, [
        [_n("MAT1161"), _n("INF1005"), _n("MAT1200"), _n("INF1007"),
         _n("LET1040")],
        [_n("MAT1162"), _n("INF1010"), _n("FIS1033"), _n("INF1012"),
         _n("FIS1034")],
        [_n("MAT1163"), _n("INF1021"), _n("FIS1041"), _n("INF1383"),
         _o("OPT1001", "MAT1310", "MAT1320")],
        [_n("INF1301"), _n("INF1316"), _n("INF1761"), _n("INF1771"),
         _n("INF1022")],
        [_n("INF1403"), _n("INF1407"), _n("INF1640"), _e("ELE1001", 8)],
        [_n("INF1612"), _o("OPT1002", "INF1608", "INF1629"),
         _e("ELE1002", 8)],
        [_n("INF2101"), _e("ELE1003", 8)],
        [_n("INF2102"), _e("ELE1004", 4)],
    ]),
    "ec": ("Engenharia de Computação", CourseLevel.GRADUACAO, 2025, [
        [_n("MAT1161"), _n("INF1005"), _n("FIS1033"), _n("INF1007")],
        [_n("MAT1162"), _n("INF1010"), _n("FIS1034"), _n("ENG1400")],
        [_n("MAT1163"), _n("FIS1041"), _n("ENG1450"), _n("INF1316")],
        [_n("ENG1040"), _n("INF1407"), _e("ELE2001", 8)],
    ]),
    "design": ("Design", CourseLevel.GRADUACAO, 2023, [
        [_n("DSG1001"), _n("DSG1002"), _n("ART1101")],
        [_n("DSG1101"), _n("DSG1102"), _n("LET1040")],
        [_n("DSG1201"), _e("ELE3001", 8)],
        [_n("DSG1202")],
    ]),
    "mestrado-inf": ("Mestrado em Informática", CourseLevel.POS, 2025, [
        [_n("INF2900"), _o("OPT9001", "INF2901", "INF2902")],
        [_n("INF2903"), _e("ELE9001", 4)],
    ]),
}

# disciplina: [(turma, [(dia, início, fim)], capacidade)]
SECTIONS = {
    "MAT1161": [("3VA", [("SEG", "08:00", "10:00"),
                         ("QUA", "08:00", "10:00")], 40),
                ("3VB", [("TER", "10:00", "12:00"),
                         ("QUI", "10:00", "12:00")], 40)],
    "INF1005": [("3WA", [("TER", "08:00", "10:00"),
                         ("QUI", "08:00", "10:00")], 40),
                ("3WB", [("SEG", "13:00", "15:00"),
                         ("QUA", "13:00", "15:00")], 40)],
    "MAT1200": [("3XA", [("SEG", "10:00", "12:00"),
                         ("QUA", "10:00", "12:00")], 50)],
    "INF1007": [("3YA", [("TER", "13:00", "15:00"),
                         ("QUI", "13:00", "15:00")], 1),
                ("3YB", [("SEX", "08:00", "12:00")], 30)],
    "LET1040": [("3ZA", [("SEX", "13:00", "15:00")], 30)],
    "MAT1162": [("3WA", [("SEG", "10:00", "12:00"),
                         ("QUA", "10:00", "12:00")], 40),
                ("3WB", [("TER", "10:00", "12:00"),
                         ("QUI", "10:00", "12:00")], 40)],
    "INF1010": [("3XA", [("TER", "08:00", "10:00"),
                         ("QUI", "08:00", "10:00")], 40),
                ("3XB", [("SEG", "08:00", "10:00"),
                         ("QUA", "08:00", "10:00")], 40)],
    "FIS1033": [("3YA", [("SEG", "13:00", "15:00"),
                         ("QUA", "13:00", "15:00")], 50),
                ("3YB", [("TER", "13:00", "15:00"),
                         ("QUI", "13:00", "15:00")], 50)],
    "INF1383": [("3ZA", [("TER", "15:00", "17:00"),
                         ("QUI", "15:00", "17:00")], 40),
                ("3ZB", [("TER", "09:00", "11:00"),
                         ("QUI", "09:00", "11:00")], 40)],
    "INF1012": [("3LA", [("SEX", "10:00", "12:00"),
                         ("SEX", "13:00", "15:00")], 40)],
    "FIS1034": [("3LB", [("SEG", "15:00", "17:00")], 20)],
    "DSG1001": [("1DA", [("SEG", "09:00", "12:00")], 25)],
    "DSG1002": [("1DB", [("TER", "09:00", "12:00")], 25)],
    "ART1101": [("1AA", [("QUA", "15:00", "17:00"),
                         ("SEX", "15:00", "17:00")], 60)],
    "INF2900": [("1MA", [("QUI", "18:00", "21:00")], 20)],
    "INF2901": [("1MB", [("TER", "18:00", "21:00")], 20)],
    "INF2902": [("1MC", [("SEG", "18:00", "21:00")], 20)],
}

STATUSES = [
    ("AP", "AP"), ("CP", "CP"), ("CL", "CL"), ("EA", "EA"),
    ("LT", "LT"), ("RF", "RF"), ("RM", "RM"),
]


def _build_code(course_key: str, entry, index: int) -> CurricularCode:
    code_id = f"{course_key}-{index}"
    if entry[0] == "N":
        return CurricularCode(code_id, entry[1], CodeKind.NORMAL,
                              discipline_id=entry[1],
                              credits=DISCIPLINES[entry[1]][1])
    if entry[0] == "O":
        return CurricularCode(code_id, entry[1], CodeKind.OPTATIVA,
                              options=tuple(entry[2]),
                              credits=DISCIPLINES[entry[2][0]][1])
    return CurricularCode(code_id, entry[1], CodeKind.ELETIVA,
                          options=tuple(ELECTIVE_POOL),
                          min_credits=entry[2], credits=entry[2],
                          orientation_ids=frozenset(ORIENTATION))


def seed(db: JsonDatabase, hasher: PasswordHasher) -> None:
    """Popula o banco (supõe banco vazio)."""
    with db.transaction():
        discs = r.JsonDisciplineRepository(db)
        for code, (name, credits, pre, co) in DISCIPLINES.items():
            discs.add(Discipline(
                code, name, credits,
                syllabus=f"Ementa ilustrativa de {name}.",
                prerequisites=tuple(tuple(g) for g in pre),
                corequisites=tuple(co)))

        courses = r.JsonCourseRepository(db)
        curricula = r.JsonCurriculumRepository(db)
        for key, (name, level, year, periods) in CURRICULA.items():
            courses.add(Course(key, name, level))
            counter = 0
            built = []
            for number, entries in enumerate(periods, start=1):
                codes = []
                for entry in entries:
                    counter += 1
                    codes.append(_build_code(key, entry, counter))
                built.append(CurriculumPeriod(number, tuple(codes)))
            curricula.add(Curriculum(f"{key}-{year}", key, year,
                                     tuple(built)))

        sections = r.JsonSectionRepository(db)
        section_ids = {}
        for disc, offers in SECTIONS.items():
            for code, slots, capacity in offers:
                sid = f"{TERM}-{disc}-{code}"
                section_ids[(disc, code)] = sid
                sections.add(ClassSection(
                    sid, disc, code, TERM, capacity,
                    tuple(TimeSlot(Weekday(d), s, e)
                          for d, s, e in slots)))

        statuses = db.collection("statuses")
        for sigla, descricao in STATUSES:
            statuses[sigla] = {"sigla": sigla, "descricao": descricao}

        users = r.JsonUserRepository(db)
        plans = r.JsonPlanRepository(db)
        users.add(User("coord", "coordenacao@gradeflow.local",
                       "coordenacao", hasher.hash("coord123"),
                       Role.COORDENACAO))
        cc = curricula.get("cc-2024")
        for uid, username, registration in (
                ("demo", "aluno", "2610001"),
                ("colega", "colega", "2610002")):
            users.add(User(uid, f"{username}@gradeflow.local", username,
                           hasher.hash("aluno123"), Role.ALUNO,
                           registration=registration,
                           courses=[CourseLink("cc", cc.id)]))
            plans.save(build_plan(uid, cc))
        r.JsonEnrollmentRepository(db).add(Enrollment(
            "seed-enr-1", "colega", section_ids[("INF1007", "3YA")],
            "INF1007", TERM, "2026-11-01T10:00:00-03:00"))


def ensure_seeded(db: JsonDatabase, hasher: PasswordHasher) -> None:
    if db.is_empty:
        seed(db, hasher)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default="data/gradeflow.json")
    parser.add_argument("--reset", action="store_true",
                        help="apaga o banco existente antes de popular")
    args = parser.parse_args()
    path = Path(args.path)
    if args.reset:
        users_dir = path.parent / USERS_DIR
        for file in (path, *account_files(path.parent).values(),
                     *users_dir.glob("*.json")):
            if file.exists():
                file.unlink()
    db = JsonDatabase(path)
    ensure_seeded(db, Pbkdf2PasswordHasher())
    print(f"Banco pronto em {path}")


if __name__ == "__main__":
    main()
