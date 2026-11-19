"""Catálogo/micro-horário (4.4) e matrícula em turmas (4.6)."""

from typing import Optional

from gradeflow.application.context import Repositories
from gradeflow.application.planning import PlanningService
from gradeflow.application.ports import Clock
from gradeflow.domain.accounts import User
from gradeflow.domain.enrollment import Choice, Enrollment, EnrollmentPolicy
from gradeflow.domain.offering import (
    ClassSection, available_seats, find_clashes,
)
from gradeflow.domain.planning import Plan
from gradeflow.domain.shared import (
    DomainError, NotFoundError, PermissionDenied, new_id,
)


def present_section(section: ClassSection, enrolled: int) -> dict:
    return {
        "id": section.id, "code": section.code,
        "discipline_id": section.discipline_id, "term": section.term,
        "capacity": section.capacity, "enrolled": enrolled,
        "available": available_seats(section, enrolled),
        "schedule": section.describe_schedule(),
        "slots": [{"day": s.day.value, "start": s.start, "end": s.end}
                  for s in section.slots],
    }


class CatalogService:
    """Consulta de turmas do período atual; não altera o grafo (RF-33)."""

    def __init__(self, repos: Repositories, planning: PlanningService,
                 term: str) -> None:
        self.repos = repos
        self.planning = planning
        self.term = term

    def _current_disciplines(self, plan: Plan) -> list[str]:
        return plan.disciplines_in(0)

    def _sections_by_discipline(self) -> dict[str, list[ClassSection]]:
        grouped: dict[str, list[ClassSection]] = {}
        for section in self.repos.sections.for_term(self.term):
            grouped.setdefault(section.discipline_id, []).append(section)
        for sections in grouped.values():
            sections.sort(key=lambda s: s.code)
        return grouped

    def _my_sections(self, user: User) -> dict[str, str]:
        """Disciplina -> turma em que o aluno já está matriculado."""
        return {e.discipline_id: e.section_id for e in
                self.repos.enrollments.for_student(user.id, self.term)}

    def _clean_selections(self, plan: Plan, user: User) -> None:
        current = set(self._current_disciplines(plan))
        plan.selections = {d: s for d, s in plan.selections.items()
                           if d in current}
        for disc, section in self._my_sections(user).items():
            if disc in current:
                plan.selections.setdefault(disc, section)

    def view(self, user: User, course_id: str) -> dict:
        """Catálogo e micro-horário (RF-27 a RF-32)."""
        plan, policy = self.planning.context(user, course_id)
        self._clean_selections(plan, user)
        grouped = self._sections_by_discipline()
        mine = self._my_sections(user)
        rows, credits = [], 0
        for disc_id in self._current_disciplines(plan):
            disc = policy.discipline(disc_id)
            credits += disc.credits
            sections = []
            for section in grouped.get(disc_id, []):
                data = present_section(
                    section,
                    self.repos.enrollments.count_for_section(section.id))
                data["selected"] = plan.selections.get(disc_id) == section.id
                data["enrolled_by_me"] = mine.get(disc_id) == section.id
                sections.append(data)
            rows.append({"discipline_id": disc.id, "name": disc.name,
                         "credits": disc.credits, "sections": sections,
                         "no_sections": not sections})
        return {"term": self.term, "disciplines": rows,
                "total_disciplines": len(rows), "total_credits": credits,
                "clashes": self._selected_clashes(plan)}

    def _selected_clashes(self, plan: Plan) -> list[dict]:
        sections = [self.repos.sections.get(s)
                    for s in plan.selections.values()]
        sections = [s for s in sections if s]
        seen, result = set(), []
        for section in sections:
            for clash in find_clashes(section, sections):
                key = frozenset((clash.section.id, clash.other.id))
                if key not in seen:
                    seen.add(key)
                    result.append({"sections": sorted(key),
                                   "message": clash.describe()})
        return result

    def select(self, user: User, course_id: str, discipline_id: str,
               section_id: Optional[str]) -> dict:
        """Escolhe (ou limpa) a turma de uma disciplina (RF-40, RF-42)."""
        plan, policy = self.planning.context(user, course_id)
        self._clean_selections(plan, user)
        if discipline_id not in self._current_disciplines(plan):
            raise DomainError("A disciplina não está no período atual do "
                              "seu planejamento.")
        if section_id is None:
            plan.selections.pop(discipline_id, None)
            self.repos.plans.save(plan)
            return self.view(user, course_id)
        section = self.repos.sections.get(section_id)
        if (section is None or section.discipline_id != discipline_id
                or section.term != self.term):
            raise NotFoundError("Turma não encontrada para esta "
                                "disciplina.")
        mine = self._my_sections(user).get(discipline_id) == section.id
        enrolled = self.repos.enrollments.count_for_section(section.id)
        if not mine and available_seats(section, enrolled) == 0:
            raise DomainError(
                f"A turma {section.code} está sem vagas. Escolha outra "
                "turma.", "sem_vagas")
        others = [self.repos.sections.get(s)
                  for d, s in plan.selections.items() if d != discipline_id]
        clashes = find_clashes(section, [o for o in others if o])
        if clashes:
            names = {c.other.id: policy.discipline(
                c.other.discipline_id).name for c in clashes}
            raise DomainError(
                "Choque de horário: " + "; ".join(
                    f"{policy.discipline(discipline_id).name} "
                    f"{c.describe()} ({names[c.other.id]})"
                    for c in clashes) + ".",
                "choque_horario",
                {"conflitos": [{
                    "turma": c.section.code,
                    "outra_turma": c.other.code,
                    "outra_disciplina": names[c.other.id],
                    "horario": c.slot.describe(),
                    "outro_horario": c.other_slot.describe(),
                } for c in clashes]})
        plan.selections[discipline_id] = section.id
        self.repos.plans.save(plan)
        return self.view(user, course_id)


class EnrollmentService:
    def __init__(self, repos: Repositories, planning: PlanningService,
                 catalog: CatalogService, clock: Clock, term: str) -> None:
        self.repos = repos
        self.planning = planning
        self.catalog = catalog
        self.clock = clock
        self.term = term

    def _evaluate(self, user: User, course_id: str):
        plan, policy = self.planning.context(user, course_id)
        self.catalog._clean_selections(plan, user)
        mine = {e.discipline_id: e for e in
                self.repos.enrollments.for_student(user.id, self.term)}
        choices, missing = [], []
        for disc_id in plan.disciplines_in(0):
            section_id = plan.selections.get(disc_id)
            section = (self.repos.sections.get(section_id)
                       if section_id else None)
            if section is None:
                missing.append(disc_id)
                continue
            choices.append(Choice(
                policy.discipline(disc_id), section,
                self.repos.enrollments.count_for_section(section.id),
                already_mine=(disc_id in mine
                              and mine[disc_id].section_id == section.id)))
        chosen = {c.discipline.id for c in choices}
        other_enrolled = [
            self.repos.sections.get(e.section_id) for d, e in mine.items()
            if d not in chosen
        ]
        names = {k: d.name for k, d in policy.disciplines.items()}
        results = EnrollmentPolicy(names).evaluate(
            choices, set(plan.positions()),
            [s for s in other_enrolled if s])
        return plan, policy, results, missing

    def review(self, user: User, course_id: str) -> dict:
        """Tela de revisão da matrícula (RF-43, RNF-05)."""
        _, policy, results, missing = self._evaluate(user, course_id)
        rows = []
        for res in results:
            c = res.choice
            rows.append({
                "discipline_id": c.discipline.id,
                "name": c.discipline.name, "credits": c.discipline.credits,
                "section": present_section(c.section, c.enrolled),
                "already_enrolled": c.already_mine,
                "ok": res.ok, "problems": res.problems,
            })
        for disc_id in missing:
            disc = policy.discipline(disc_id)
            rows.append({"discipline_id": disc_id, "name": disc.name,
                         "credits": disc.credits, "section": None,
                         "already_enrolled": False, "ok": None,
                         "problems": ["Nenhuma turma escolhida; a "
                                      "disciplina não será matriculada."]})
        return {
            "term": self.term, "rows": rows,
            "total_disciplines": len(results),
            "total_credits": sum(r.choice.discipline.credits
                                 for r in results),
            "can_confirm": bool(results) and all(r.ok for r in results),
        }

    def confirm(self, user: User, course_id: str) -> dict:
        """Registra a matrícula por ação explícita do aluno (RF-44)."""
        with self.repos.atomic():
            _, _, results, _ = self._evaluate(user, course_id)
            if not results:
                raise DomainError("Escolha ao menos uma turma no catálogo "
                                  "antes de confirmar.")
            problems = [p for r in results for p in r.problems]
            if problems:
                raise DomainError(
                    "A matrícula não foi registrada: " + " ".join(problems),
                    "matricula_bloqueada", {"problemas": problems})
            mine = {e.discipline_id: e for e in
                    self.repos.enrollments.for_student(user.id, self.term)}
            created = 0
            for res in results:
                c = res.choice
                if c.already_mine:
                    continue
                previous = mine.get(c.discipline.id)
                if previous:
                    self.repos.enrollments.delete(previous.id)
                self.repos.enrollments.add(Enrollment(
                    new_id(), user.id, c.section.id, c.discipline.id,
                    self.term, self.clock.now().isoformat()))
                created += 1
        return {"created": created, "enrollments": self.mine(user)}

    def mine(self, user: User) -> list[dict]:
        disciplines = self.repos.disciplines.all()
        rows = []
        for enr in self.repos.enrollments.for_student(user.id, self.term):
            section = self.repos.sections.get(enr.section_id)
            disc = disciplines.get(enr.discipline_id)
            rows.append({
                "id": enr.id, "discipline_id": enr.discipline_id,
                "name": disc.name if disc else enr.discipline_id,
                "credits": disc.credits if disc else 0,
                "section": present_section(
                    section,
                    self.repos.enrollments.count_for_section(section.id))
                if section else None,
                "created_at": enr.created_at,
            })
        return sorted(rows, key=lambda r: r["name"])

    def cancel(self, user: User, enrollment_id: str) -> list[dict]:
        """Cancela a matrícula e libera a vaga (RF-47, RN-14)."""
        enr = self.repos.enrollments.get(enrollment_id)
        if enr is None:
            raise NotFoundError("Matrícula não encontrada.")
        if enr.student_id != user.id:
            raise PermissionDenied("Matrícula não encontrada.")
        self.repos.enrollments.delete(enrollment_id)
        return self.mine(user)
