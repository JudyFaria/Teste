"""Controle de oferta de turmas pela coordenação (UC04, 4.7)."""

from dataclasses import dataclass
from typing import Iterable, Optional

from gradeflow.application.context import Repositories
from gradeflow.application.enrollment import present_section
from gradeflow.application.text import normalize
from gradeflow.domain.accounts import User
from gradeflow.domain.offering import (
    ClassSection, TimeSlot, Weekday, find_clashes,
)
from gradeflow.domain.shared import (
    ConfirmationRequired, NotFoundError, PermissionDenied, ValidationError,
)


@dataclass
class SectionData:
    """Dados de entrada de uma turma (formulário da tela 11)."""

    discipline_id: str
    code: str
    term: str
    capacity: int
    slots: list[dict]


class OfferingService:
    def __init__(self, repos: Repositories, default_term: str) -> None:
        self.repos = repos
        self.default_term = default_term

    @staticmethod
    def ensure_coordinator(user: User) -> None:
        """Acesso restrito ao perfil de coordenação (RF-48, RN-09)."""
        if not user.is_coordinator:
            raise PermissionDenied("Área restrita à coordenação.")

    def terms(self, user: User) -> list[str]:
        self.ensure_coordinator(user)
        terms = set(self.repos.sections.terms()) | {self.default_term}
        return sorted(terms, reverse=True)

    def _discipline_info(self) -> dict[str, dict]:
        """Catálogo (grades) + disciplinas presentes na oferta."""
        info = {code: dict(data) for code, data in
                self.repos.sections.offered_disciplines().items()}
        for disc in self.repos.disciplines.all().values():
            entry = info.setdefault(disc.id, {})
            entry.update(name=disc.name, credits=disc.credits)
        for code, entry in info.items():
            entry.setdefault("department", code[:3])
            entry.setdefault("name", code)
            entry.setdefault("credits", 0)
        return info

    def disciplines(self, user: User) -> list[dict]:
        self.ensure_coordinator(user)
        items = [{"id": code, **data}
                 for code, data in self._discipline_info().items()]
        return sorted(items, key=lambda d: (normalize(d["name"]), d["id"]))

    def departments(self, user: User, term: Optional[str] = None
                    ) -> list[dict]:
        """Departamentos com turmas (no período, se informado)."""
        self.ensure_coordinator(user)
        counts: dict[str, int] = {}
        sections = (self.repos.sections.for_term(term) if term else
                    [s for t in self.repos.sections.terms()
                     for s in self.repos.sections.for_term(t)])
        info = self._discipline_info()
        for section in sections:
            dept = self._department(section, info)
            counts[dept] = counts.get(dept, 0) + 1
        return [{"code": d, "sections": n} for d, n in sorted(counts.items())]

    def _department(self, section: ClassSection, info: dict) -> str:
        return (self.repos.sections.details(section.id).get("department")
                or info.get(section.discipline_id, {}).get("department")
                or section.discipline_id[:3])

    def list(self, user: User, term: str, query: str = "",
             departments: Iterable[str] = (), day: str = "") -> list[dict]:
        """Turmas do período letivo (RF-49), filtradas por nome ou código
        da disciplina, código da turma, departamentos e dia da semana."""
        self.ensure_coordinator(user)
        info = self._discipline_info()
        needle = normalize(query)
        depts = {d.strip().upper() for d in departments if d.strip()}
        day = (day or "").strip().upper()
        rows = []
        for section in self.repos.sections.for_term(term):
            disc = info.get(section.discipline_id, {})
            name = disc.get("name") or section.discipline_id
            extra = self.repos.sections.details(section.id)
            dept = self._department(section, info)
            if depts and dept not in depts:
                continue
            if day and all(s.day.value != day for s in section.slots):
                continue
            if needle and not any(needle in normalize(text) for text in (
                    name, extra.get("short_name", ""),
                    section.discipline_id, section.code)):
                continue
            data = present_section(
                section, self.repos.enrollments.count_for_section(section.id))
            data.update(discipline_name=name, department=dept,
                        credits=extra.get("credits", disc.get("credits", 0)),
                        professors=extra.get("professors", []),
                        rooms=extra.get("rooms", []))
            rows.append(data)
        return sorted(rows, key=lambda r: (normalize(r["discipline_name"]),
                                           r["discipline_id"], r["code"]))

    def _build(self, section_id: Optional[str],
               data: SectionData) -> ClassSection:
        if data.discipline_id not in self._discipline_info():
            raise ValidationError("Selecione uma disciplina válida.",
                                  {"discipline_id": "Disciplina inválida."})
        if data.capacity is None or data.capacity <= 0:
            raise ValidationError(
                "Corrija os dados da turma.",
                {"capacity": "A capacidade de vagas deve ser maior que "
                             "zero."})
        try:
            slots = tuple(TimeSlot(Weekday(s["day"]), s["start"], s["end"])
                          for s in data.slots)
        except (KeyError, ValueError, TypeError):
            raise ValidationError("Dia ou horário inválido.",
                                  {"slots": "Dia ou horário inválido."})
        code = (data.code or "").strip().upper()
        term = (data.term or "").strip()
        if section_id is None:
            section_id = self.repos.sections.next_id(
                data.discipline_id, code, term)
        return ClassSection(section_id, data.discipline_id, code, term,
                            data.capacity, slots)

    def _check_conflicts(self, section: ClassSection) -> list[str]:
        siblings = [s for s in self.repos.sections.for_term(section.term)
                    if s.discipline_id == section.discipline_id
                    and s.id != section.id]
        if any(s.code == section.code for s in siblings):
            raise ValidationError(
                f"Já existe a turma {section.code} desta disciplina no "
                "período.", {"code": "Código de turma repetido."})
        return [
            "Conflito de horário com outra turma da mesma disciplina: "
            + clash.describe() + "."
            for clash in find_clashes(section, siblings)
        ]

    def create(self, user: User, data: SectionData,
               confirm: bool = False) -> dict:
        """Cadastra uma turma (RF-50 a RF-52, RF-55)."""
        self.ensure_coordinator(user)
        section = self._build(None, data)
        warnings = self._check_conflicts(section)
        if warnings and not confirm:
            raise ConfirmationRequired(" ".join(warnings),
                                       {"avisos": warnings})
        self.repos.sections.add(section)
        return present_section(section, 0)

    def update(self, user: User, section_id: str, data: SectionData,
               confirm: bool = False) -> dict:
        """Edita uma turma, alertando impactos (RF-52, RF-53)."""
        self.ensure_coordinator(user)
        current = self._get(section_id)
        section = self._build(section_id, data)
        warnings = self._check_conflicts(section)
        enrolled = self.repos.enrollments.count_for_section(section_id)
        if enrolled and section != current:
            msg = (f"A turma tem {enrolled} matrícula(s) registrada(s); "
                   "os alunos serão afetados pela alteração.")
            if section.capacity < enrolled:
                msg += (f" A nova capacidade ({section.capacity}) é menor "
                        "que o número de matriculados.")
            warnings.append(msg)
        if warnings and not confirm:
            raise ConfirmationRequired(" ".join(warnings),
                                       {"avisos": warnings})
        self.repos.sections.update(section)
        return present_section(section, enrolled)

    def _get(self, section_id: str) -> ClassSection:
        section = self.repos.sections.get(section_id)
        if section is None:
            raise NotFoundError("Turma não encontrada.")
        return section

    def get(self, user: User, section_id: str) -> dict:
        self.ensure_coordinator(user)
        section = self._get(section_id)
        return present_section(
            section, self.repos.enrollments.count_for_section(section_id))

    def demand(self, user: User, term: Optional[str] = None,
               query: str = "", departments: Iterable[str] = ()) -> dict:
        """Matrículas agregadas por turma e disciplina (RF-54, RN-13),
        filtradas por nome/código e departamentos.

        O aluno é identificado apenas pelo número de matrícula.
        """
        self.ensure_coordinator(user)
        term = term or self.default_term
        info = self._discipline_info()
        needle = normalize(query)
        depts = {d.strip().upper() for d in departments if d.strip()}
        sections = {}
        for s in self.repos.sections.for_term(term):
            name = info.get(s.discipline_id, {}).get("name", s.discipline_id)
            dept = self._department(s, info)
            if depts and dept not in depts:
                continue
            if needle and not any(needle in normalize(text) for text in (
                    name, s.discipline_id, s.code)):
                continue
            sections[s.id] = (s, name, dept)
        per_section: dict[str, list[str]] = {sid: [] for sid in sections}
        for enr in self.repos.enrollments.for_term(term):
            if enr.section_id not in sections:
                continue
            student = self.repos.users.get(enr.student_id)
            per_section[enr.section_id].append(
                student.registration if student else "—")
        by_section, by_discipline = [], {}
        for sid, regs in per_section.items():
            section, name, dept = sections[sid]
            by_section.append({
                "section_id": sid, "code": section.code,
                "discipline_id": section.discipline_id,
                "discipline_name": name, "department": dept,
                "capacity": section.capacity, "enrolled": len(regs),
                "available": max(0, section.capacity - len(regs)),
                "occupancy": _occupancy(len(regs), section.capacity),
                "registrations": sorted(regs),
            })
            agg = by_discipline.setdefault(section.discipline_id, {
                "discipline_id": section.discipline_id,
                "discipline_name": name, "department": dept,
                "sections": 0, "enrolled": 0, "capacity": 0})
            agg["sections"] += 1
            agg["enrolled"] += len(regs)
            agg["capacity"] += section.capacity
        for agg in by_discipline.values():
            agg["available"] = max(0, agg["capacity"] - agg["enrolled"])
            agg["occupancy"] = _occupancy(agg["enrolled"], agg["capacity"])
        by_section.sort(key=lambda r: (normalize(r["discipline_name"]),
                                       r["code"]))
        enrolled = sum(r["enrolled"] for r in by_section)
        capacity = sum(r["capacity"] for r in by_section)
        return {
            "term": term,
            "summary": {
                "sections": len(by_section),
                "disciplines": len(by_discipline),
                "enrolled": enrolled, "capacity": capacity,
                "occupancy": _occupancy(enrolled, capacity),
                "full_sections": sum(1 for r in by_section
                                     if r["capacity"]
                                     and r["enrolled"] >= r["capacity"]),
            },
            "by_section": by_section,
            "by_discipline": sorted(
                by_discipline.values(),
                key=lambda r: normalize(r["discipline_name"])),
        }


def _occupancy(enrolled: int, capacity: int) -> Optional[float]:
    """Fração das vagas ocupada (None quando a turma não tem vagas)."""
    return round(enrolled / capacity, 4) if capacity else None
