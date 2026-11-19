"""Controle de oferta de turmas pela coordenação (UC04, 4.7)."""

from dataclasses import dataclass
from typing import Optional

from gradeflow.application.context import Repositories
from gradeflow.application.enrollment import present_section
from gradeflow.application.text import normalize
from gradeflow.domain.accounts import User
from gradeflow.domain.offering import (
    ClassSection, TimeSlot, Weekday, find_clashes,
)
from gradeflow.domain.shared import (
    ConfirmationRequired, NotFoundError, PermissionDenied, ValidationError,
    new_id,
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

    def disciplines(self, user: User) -> list[dict]:
        self.ensure_coordinator(user)
        items = sorted(self.repos.disciplines.all().values(),
                       key=lambda d: d.name)
        return [{"id": d.id, "name": d.name, "credits": d.credits}
                for d in items]

    def list(self, user: User, term: str, query: str = "") -> list[dict]:
        """Turmas do período letivo, com busca por disciplina (RF-49)."""
        self.ensure_coordinator(user)
        disciplines = self.repos.disciplines.all()
        needle = normalize(query)
        rows = []
        for section in self.repos.sections.for_term(term):
            disc = disciplines.get(section.discipline_id)
            name = disc.name if disc else section.discipline_id
            if needle and needle not in normalize(name) \
                    and needle not in section.discipline_id.lower():
                continue
            data = present_section(
                section, self.repos.enrollments.count_for_section(section.id))
            data["discipline_name"] = name
            rows.append(data)
        return sorted(rows, key=lambda r: (r["discipline_name"], r["code"]))

    def _build(self, section_id: str, data: SectionData) -> ClassSection:
        if self.repos.disciplines.get(data.discipline_id) is None:
            raise ValidationError("Selecione uma disciplina válida.",
                                  {"discipline_id": "Disciplina inválida."})
        try:
            slots = tuple(TimeSlot(Weekday(s["day"]), s["start"], s["end"])
                          for s in data.slots)
        except (KeyError, ValueError, TypeError):
            raise ValidationError("Dia ou horário inválido.",
                                  {"slots": "Dia ou horário inválido."})
        return ClassSection(section_id, data.discipline_id,
                            (data.code or "").strip().upper(),
                            (data.term or "").strip(), data.capacity, slots)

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
        section = self._build(new_id(), data)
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

    def demand(self, user: User, term: Optional[str] = None) -> dict:
        """Matrículas agregadas por turma e disciplina (RF-54, RN-13).

        O aluno é identificado apenas pelo número de matrícula.
        """
        self.ensure_coordinator(user)
        term = term or self.default_term
        disciplines = self.repos.disciplines.all()
        sections = {s.id: s for s in self.repos.sections.for_term(term)}
        per_section: dict[str, list[str]] = {sid: [] for sid in sections}
        for enr in self.repos.enrollments.for_term(term):
            student = self.repos.users.get(enr.student_id)
            per_section.setdefault(enr.section_id, []).append(
                student.registration if student else "—")
        by_section, by_discipline = [], {}
        for sid, regs in per_section.items():
            section = sections.get(sid)
            if section is None:
                continue
            disc = disciplines.get(section.discipline_id)
            name = disc.name if disc else section.discipline_id
            by_section.append({
                "section_id": sid, "code": section.code,
                "discipline_id": section.discipline_id,
                "discipline_name": name, "capacity": section.capacity,
                "enrolled": len(regs), "registrations": sorted(regs),
            })
            agg = by_discipline.setdefault(section.discipline_id, {
                "discipline_id": section.discipline_id,
                "discipline_name": name, "sections": 0, "enrolled": 0,
                "capacity": 0})
            agg["sections"] += 1
            agg["enrolled"] += len(regs)
            agg["capacity"] += section.capacity
        by_section.sort(key=lambda r: (r["discipline_name"], r["code"]))
        return {"term": term, "by_section": by_section,
                "by_discipline": sorted(by_discipline.values(),
                                        key=lambda r: r["discipline_name"])}
