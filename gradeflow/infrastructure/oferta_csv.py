"""Oferta de turmas em arquivos CSV, um por departamento.

``data/oferta_disciplinas/<DEP>.csv`` (``DEP`` = código do departamento que
oferece a turma, coluna ``cod_departamento``) tem uma linha por horário de
cada turma::

    periodo,turma_id,cod_disciplina,turma,disciplina_abrev,dia_semana,
    hora_inicio,hora_fim,sala_id,vagas,creditos,professor_id,
    cod_departamento

- ``periodo``: ``20261`` (= período letivo ``2026.1``);
- ``dia_semana``: ``Segunda`` ... ``Sabado``;
- ``vagas``: capacidade da turma (repetida em cada horário);
- ``professor_id``: um ou mais professores separados por ``|``.

Esses arquivos são a fonte da oferta: são lidos na inicialização e as
turmas criadas/editadas pela coordenação são gravadas de volta no arquivo
do departamento. Para (re)gerar a pasta a partir do arquivo único de
exemplo e completar com as disciplinas de ``lista_materias.json``::

    python -m gradeflow.infrastructure.oferta_csv dividir \\
        data/turmas_horarios.csv --lista data/lista_materias.json
"""

import argparse
import csv
import json
import logging
import os
import re
import tempfile
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from gradeflow.domain.offering import (
    ClassSection, SectionStatus, TimeSlot, Weekday,
)
from gradeflow.domain.repositories import SectionRepository
from gradeflow.domain.shared import ValidationError

log = logging.getLogger(__name__)

OFFERING_DIR = "oferta_disciplinas"
COLUMNS = ["periodo", "turma_id", "cod_disciplina", "turma",
           "disciplina_abrev", "dia_semana", "hora_inicio", "hora_fim",
           "sala_id", "vagas", "creditos", "professor_id",
           "cod_departamento"]
DAY_NAMES = {"Segunda": Weekday.SEG, "Terca": Weekday.TER,
             "Quarta": Weekday.QUA, "Quinta": Weekday.QUI,
             "Sexta": Weekday.SEX, "Sabado": Weekday.SAB}
DAY_TO_NAME = {v: k for k, v in DAY_NAMES.items()}
DAY_ORDER = {d: i for i, d in enumerate(Weekday)}
PROF_SEP = "|"
ROMAN_RE = re.compile(r"^[IVX]+$", re.I)


def term_from_periodo(periodo: str) -> str:
    """``20261`` -> ``2026.1``."""
    return f"{periodo[:4]}.{periodo[4:]}"


def periodo_from_term(term: str) -> str:
    """``2026.1`` -> ``20261``."""
    return term.replace(".", "")


def department_of(code: str) -> str:
    """Departamento padrão de uma disciplina: o prefixo do código."""
    return code[:3].upper()


# ------------------------------------------------------------------ turma
@dataclass
class SectionRecord:
    """Uma turma como está no CSV (inclusive as inválidas para o domínio,
    que são preservadas ao regravar o arquivo)."""

    periodo: str
    turma_id: str
    discipline: str
    code: str
    name: str
    credits: int
    capacity: int
    department: str
    professors: list[str] = field(default_factory=list)
    # (dia, início, fim, sala)
    slots: list[tuple[str, str, str, str]] = field(default_factory=list)

    @property
    def id(self) -> str:
        return f"{self.periodo}-{self.turma_id}"

    def to_section(self) -> ClassSection:
        slots = tuple(TimeSlot(DAY_NAMES[d], s, e)
                      for d, s, e, _ in self.slots)
        return ClassSection(self.id, self.discipline, self.code,
                            term_from_periodo(self.periodo), self.capacity,
                            slots)

    def rows(self) -> list[dict]:
        slots = sorted(self.slots, key=lambda x: (
            DAY_ORDER[DAY_NAMES[x[0]]], x[1], x[2]))
        return [{
            "periodo": self.periodo, "turma_id": self.turma_id,
            "cod_disciplina": self.discipline, "turma": self.code,
            "disciplina_abrev": self.name, "dia_semana": day,
            "hora_inicio": start, "hora_fim": end, "sala_id": room,
            "vagas": self.capacity, "creditos": self.credits,
            "professor_id": PROF_SEP.join(self.professors),
            "cod_departamento": self.department,
        } for day, start, end, room in slots]

    def sort_key(self) -> tuple:
        return (self.periodo, self.discipline, self.code)


def _most_common(values: Iterable[str], default: str = "") -> str:
    counts = Counter(v for v in values if v)
    return counts.most_common(1)[0][0] if counts else default


def group_rows(rows: Iterable[dict]) -> list[SectionRecord]:
    """Agrupa as linhas por turma, eliminando as repetidas.

    O arquivo de exemplo repete cada horário várias vezes, com vagas e
    salas diferentes; fica a maior quantidade de vagas e, por horário, a
    sala mais frequente.
    """
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row["periodo"].strip(), row["turma_id"].strip())].append(
            row)
    records = []
    for (periodo, turma_id), items in grouped.items():
        first = items[0]
        rooms: dict[tuple[str, str, str], list[str]] = defaultdict(list)
        for row in items:
            key = (row["dia_semana"].strip(), row["hora_inicio"].strip(),
                   row["hora_fim"].strip())
            rooms[key].append(row.get("sala_id", "").strip())
        professors = []
        for row in items:
            for prof in (row.get("professor_id") or "").split(PROF_SEP):
                if prof.strip() and prof.strip() not in professors:
                    professors.append(prof.strip())
        records.append(SectionRecord(
            periodo=periodo, turma_id=turma_id,
            discipline=first["cod_disciplina"].strip().upper(),
            code=first["turma"].strip().upper(),
            name=_most_common(r["disciplina_abrev"].strip() for r in items),
            credits=int(first.get("creditos") or 0),
            capacity=max(int(r.get("vagas") or 0) for r in items),
            department=_most_common(
                r["cod_departamento"].strip().upper() for r in items)
            or department_of(first["cod_disciplina"]),
            professors=professors,
            slots=[(d, s, e, _most_common(r)) for (d, s, e), r
                   in rooms.items()],
        ))
    return sorted(records, key=SectionRecord.sort_key)


def _write_csv(path: Path, records: Iterable[SectionRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            for record in sorted(records, key=SectionRecord.sort_key):
                writer.writerows(record.rows())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_departments(out_dir: Path,
                      records: Iterable[SectionRecord]) -> dict[str, int]:
    """Grava um CSV por departamento; retorna turmas por departamento."""
    by_dept: dict[str, list[SectionRecord]] = defaultdict(list)
    for record in records:
        by_dept[record.department].append(record)
    for dept, items in by_dept.items():
        _write_csv(Path(out_dir) / f"{dept}.csv", items)
    return {d: len(v) for d, v in sorted(by_dept.items())}


# ------------------------------------------------ disciplinas que faltam
PLACEHOLDER_SLOT = ("Sexta", "13:00", "15:00", "")
PLACEHOLDER_CODE = "3WA"
PLACEHOLDER_CAPACITY = 30


def is_slot_code(code: str, data: Optional[dict] = None) -> bool:
    """Códigos da grade que não são disciplinas (optativas, eletivas,
    atividades: número iniciado por 0) — não têm turma própria."""
    return code[3] == "0" or bool(data and data.get("grupo_disciplinas"))


def complete_with(records: list[SectionRecord], codes: Iterable[str],
                  raw: dict) -> tuple[list[SectionRecord], list[str]]:
    """Acrescenta uma turma provisória (3WA, sexta 13h–15h, 30 vagas) em
    cada período para as disciplinas de ``codes`` sem nenhuma turma.

    Códigos de vaga da grade (optativas/eletivas) não ganham turma: são
    cursados por meio das disciplinas que os compõem. Retorna as turmas
    novas e avisos.
    """
    offered = {r.discipline for r in records}
    periodos = sorted({r.periodo for r in records})
    dept_of = {r.discipline: r.department for r in records}
    added, notes = [], []
    for code in codes:
        code = code.strip().upper()
        data = raw.get(code) or {}
        if code in offered:
            continue
        if is_slot_code(code, data):
            options = [o["codigo"] for o in data.get("grupo_disciplinas")
                       or []]
            with_sections = [o for o in options if o in offered]
            notes.append(
                f"{code} ({data.get('nome') or '?'}): código de grade, "
                "sem turma própria"
                + (f"; {len(with_sections)}/{len(options)} opções têm turma"
                   if options else "") + ".")
            continue
        name = " ".join(
            w.upper() if ROMAN_RE.match(w) else w.capitalize()
            for w in (data.get("nome") or code).split())
        for periodo in periodos:
            added.append(SectionRecord(
                periodo=periodo, turma_id=f"{code}-{PLACEHOLDER_CODE}",
                discipline=code, code=PLACEHOLDER_CODE, name=name,
                credits=int(data.get("creditos") or 0),
                capacity=PLACEHOLDER_CAPACITY,
                department=dept_of.get(code, department_of(code)),
                slots=[PLACEHOLDER_SLOT]))
        notes.append(f"{code} ({name}): turma provisória "
                     f"{PLACEHOLDER_CODE} criada em {len(periodos)} "
                     "período(s); ajuste horário, sala e professor.")
    return added, notes


# ------------------------------------------------------------ repositório
class CsvSectionRepository(SectionRepository):
    """Turmas lidas de ``<dir>/*.csv``; alterações regravam o arquivo do
    departamento da turma."""

    def __init__(self, directory: Path,
                 statuses: Optional[dict] = None) -> None:
        self.directory = Path(directory)
        self._statuses = statuses if statuses is not None else {}
        self._lock = threading.RLock()
        self._records: dict[str, SectionRecord] = {}
        self._sections: dict[str, ClassSection] = {}
        self.warnings: list[str] = []
        self._load()

    def _load(self) -> None:
        for path in sorted(self.directory.glob("*.csv")):
            for record in group_rows(_read_csv(path)):
                # o arquivo manda no departamento da turma
                record.department = path.stem.upper()
                self._records[record.id] = record
                try:
                    self._sections[record.id] = record.to_section()
                except (ValidationError, KeyError, ValueError) as exc:
                    msg = getattr(exc, "message", None) or str(exc)
                    self.warnings.append(
                        f"{path.name}: turma {record.turma_id} "
                        f"({record.periodo}) ignorada: {msg}")
        for warning in self.warnings:
            log.warning(warning)

    # ---------------------------------------------------------- leitura
    def get(self, section_id: str) -> Optional[ClassSection]:
        return self._sections.get(section_id)

    def for_term(self, term: str) -> list[ClassSection]:
        return [s for s in self._sections.values() if s.term == term]

    def terms(self) -> list[str]:
        return sorted({s.term for s in self._sections.values()},
                      reverse=True)

    def statuses(self) -> list[SectionStatus]:
        return [SectionStatus(d["sigla"], d["descricao"])
                for d in self._statuses.values()]

    def details(self, section_id: str) -> dict:
        record = self._records.get(section_id)
        if record is None:
            return {}
        return {
            "department": record.department, "credits": record.credits,
            "short_name": record.name, "professors": list(record.professors),
            "rooms": sorted({r for *_, r in record.slots if r}),
        }

    def offered_disciplines(self) -> dict[str, dict]:
        info: dict[str, dict] = {}
        for record in self._records.values():
            info.setdefault(record.discipline, {
                "name": record.name, "credits": record.credits,
                "department": record.department})
        return info

    # ---------------------------------------------------------- escrita
    def _department_for(self, discipline: str) -> str:
        known = Counter(r.department for r in self._records.values()
                        if r.discipline == discipline)
        return known.most_common(1)[0][0] if known \
            else department_of(discipline)

    def _save(self, section: ClassSection, record: SectionRecord) -> None:
        rooms = {(d, s, e): r for d, s, e, r in record.slots}
        record.code = section.code
        record.capacity = section.capacity
        record.slots = [
            (DAY_TO_NAME[s.day], s.start, s.end,
             rooms.get((DAY_TO_NAME[s.day], s.start, s.end), ""))
            for s in section.slots]
        self._records[record.id] = record
        self._sections[record.id] = section
        _write_csv(self.directory / f"{record.department}.csv",
                   [r for r in self._records.values()
                    if r.department == record.department])

    def next_id(self, discipline_id: str, code: str, term: str) -> str:
        """Id da turma nova: ``<periodo>-<turma_id>``, com o ``turma_id``
        no formato do arquivo (``INF1010-3WA``)."""
        periodo = periodo_from_term(term)
        base = f"{discipline_id}-{code}"
        turma_id, n = base, 1
        while f"{periodo}-{turma_id}" in self._records:
            n += 1
            turma_id = f"{base}.{n}"
        return f"{periodo}-{turma_id}"

    def add(self, section: ClassSection) -> None:
        with self._lock:
            periodo = periodo_from_term(section.term)
            prefix = f"{periodo}-"
            if not section.id.startswith(prefix) \
                    or section.id in self._records:
                raise ValueError(f"Id de turma inválido: {section.id}")
            info = self.offered_disciplines().get(section.discipline_id, {})
            record = SectionRecord(
                periodo=periodo, turma_id=section.id[len(prefix):],
                discipline=section.discipline_id, code=section.code,
                name=info.get("name") or section.discipline_id,
                credits=info.get("credits", 0), capacity=section.capacity,
                department=self._department_for(section.discipline_id))
            self._save(section, record)

    def update(self, section: ClassSection) -> None:
        with self._lock:
            record = self._records.get(section.id)
            if record is None:
                self.add(section)
                return
            # o período letivo faz parte do id da turma: não muda aqui
            self._save(section, record)


# -------------------------------------------------------------------- CLI
def split(source: Path, out_dir: Path, lista: Optional[Path] = None,
          raw_path: Optional[Path] = None) -> list[str]:
    """Divide ``source`` em um CSV por departamento em ``out_dir``."""
    records = group_rows(_read_csv(source))
    notes = []
    if lista:
        raw = json.loads(raw_path.read_text(encoding="utf-8")) \
            if raw_path and raw_path.exists() else {}
        codes = json.loads(lista.read_text(encoding="utf-8"))
        added, notes = complete_with(records, codes, raw)
        records += added
    counts = write_departments(out_dir, records)
    notes.insert(0, f"{sum(counts.values())} turmas em {len(counts)} "
                    f"arquivos: " + ", ".join(
                        f"{d} ({n})" for d, n in counts.items()))
    return notes


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Gera data/oferta_disciplinas/<DEP>.csv a partir de "
                    "um CSV único de turmas e horários.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cmd = sub.add_parser("dividir", help="divide o CSV por departamento")
    cmd.add_argument("origem", type=Path)
    cmd.add_argument("--destino", type=Path,
                     default=Path("data") / OFFERING_DIR)
    cmd.add_argument("--lista", type=Path,
                     help="lista_materias.json: cria turma provisória "
                          "para as disciplinas sem turma")
    cmd.add_argument("--materias", type=Path,
                     default=Path("data") / "dados_materias.json")
    args = parser.parse_args()
    for note in split(args.origem, args.destino, args.lista, args.materias):
        print(note)


if __name__ == "__main__":
    main()
