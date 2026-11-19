"""Casos de uso do grafo de planejamento e da importação (4.2, 4.3)."""

import re
from typing import Optional

from gradeflow.application.context import Repositories
from gradeflow.application.ports import SpreadsheetReader
from gradeflow.application.text import normalize
from gradeflow.domain.accounts import User
from gradeflow.domain.curriculum import CodeKind, Curriculum
from gradeflow.domain.planning import (
    CREDIT_LIMIT, MAX_FREE_ELECTIVE, MAX_ORIENTATION_ELECTIVE, Plan,
    PlanningPolicy, build_plan,
)
from gradeflow.domain.shared import (
    NotFoundError, PermissionDenied, ValidationError, period_label,
)

TOKEN_RE = re.compile(r"^[A-Z]{3}\s?\d{4}$")


class PlanningService:
    def __init__(self, repos: Repositories,
                 reader: Optional[SpreadsheetReader] = None) -> None:
        self.repos = repos
        self.reader = reader

    # ------------------------------------------------------------ apoio
    def _curriculum(self, curriculum_id: str) -> Curriculum:
        curriculum = self.repos.curricula.get(curriculum_id)
        if curriculum is None:
            raise NotFoundError("Grade curricular não encontrada.")
        return curriculum

    def ensure_plan(self, user: User, course_id: str) -> Plan:
        if user.is_coordinator:
            raise PermissionDenied("O planejamento é exclusivo de alunos.")
        link = user.course_link(course_id)
        plan = self.repos.plans.get(user.id, course_id)
        if plan is None:
            plan = build_plan(user.id, self._curriculum(link.curriculum_id))
            self.repos.plans.save(plan)
        return plan

    def context(self, user: User,
                course_id: str) -> tuple[Plan, PlanningPolicy]:
        plan = self.ensure_plan(user, course_id)
        policy = PlanningPolicy(self._curriculum(plan.curriculum_id),
                                self.repos.disciplines.all())
        return plan, policy

    # --------------------------------------------------------- consultas
    def view(self, user: User, course_id: str) -> dict:
        """Dados do grafo: colunas, cartões e setas (RF-15, RF-23)."""
        plan, policy = self.context(user, course_id)
        return present_plan(plan, policy)

    def search_disciplines(self, query: str, limit: int = 30) -> list:
        """Busca em todas as disciplinas da universidade (RF-25)."""
        needle = normalize(query)
        if len(needle) < 2:
            return []
        found = [
            d for d in self.repos.disciplines.all().values()
            if needle in normalize(d.name) or needle in d.id.lower()
        ]
        found.sort(key=lambda d: d.name)
        return [{"id": d.id, "name": d.name, "credits": d.credits}
                for d in found[:limit]]

    # ---------------------------------------------------------- comandos
    def _save(self, plan: Plan) -> None:
        self.repos.plans.save(plan)

    def move(self, user: User, course_id: str, item_id: str,
             target: int) -> dict:
        plan, policy = self.context(user, course_id)
        policy.move(plan, item_id, target)
        self._save(plan)
        return present_plan(plan, policy)

    def choose_optative(self, user: User, course_id: str, item_id: str,
                        discipline_id: str) -> dict:
        plan, policy = self.context(user, course_id)
        policy.choose_optative(plan, item_id, discipline_id)
        self._save(plan)
        return present_plan(plan, policy)

    def add_elective(self, user: User, course_id: str, item_id: str,
                     discipline_id: str) -> dict:
        plan, policy = self.context(user, course_id)
        policy.add_elective(plan, item_id, discipline_id)
        self._save(plan)
        return present_plan(plan, policy)

    def remove_elective(self, user: User, course_id: str,
                        item_id: str) -> dict:
        plan, policy = self.context(user, course_id)
        policy.remove_elective(plan, item_id)
        self._save(plan)
        return present_plan(plan, policy)

    def import_pending(self, user: User, course_id: str, filename: str,
                       content: bytes) -> dict:
        """Importa o "falta cursar" (RF-10 a RF-12).

        Em caso de erro nada é alterado (RF-11).
        """
        if not (filename or "").lower().endswith(".xlsx"):
            raise ValidationError("Envie o arquivo .xlsx do \"falta "
                                  "cursar\" gerado pelo SAU.")
        if not content:
            raise ValidationError("O arquivo enviado está vazio.")
        plan, policy = self.context(user, course_id)
        tokens = {
            v.upper().replace(" ", "")
            for v in self.reader.cell_values(content)
            if TOKEN_RE.match(v.upper())
        }
        curriculum = policy.curriculum
        pending_codes = set()
        chosen = {}
        for _, code in curriculum.all_codes():
            if code.code.upper() in tokens:
                pending_codes.add(code.id)
            if code.kind is CodeKind.NORMAL and code.discipline_id in tokens:
                pending_codes.add(code.id)
            elif code.kind is CodeKind.OPTATIVA:
                hits = [o for o in code.options if o in tokens]
                if hits:
                    pending_codes.add(code.id)
                    if len(hits) == 1:
                        chosen[code.id] = hits[0]
        if not pending_codes:
            raise ValidationError(
                "Não encontramos disciplinas da sua grade no arquivo. "
                "Confira se é o \"falta cursar\" do curso selecionado.")
        new_plan = build_plan(user.id, curriculum, pending_codes)
        for item in new_plan.items:
            if item.code_id in chosen:
                item.discipline_id = chosen[item.code_id]
        with self.repos.atomic():
            self.repos.pending.save(user.id, course_id, tokens)
            self._save(new_plan)
        view = present_plan(new_plan, policy)
        view["imported_count"] = len(new_plan.items)
        return view


def present_plan(plan: Plan, policy: PlanningPolicy) -> dict:
    """Monta a visão do grafo para a interface."""
    curriculum = policy.curriculum
    items = []
    by_discipline = {}
    for item in plan.items:
        code = curriculum.code(item.code_id)
        data = {
            "id": item.id, "code_id": code.id, "code": code.code,
            "kind": item.kind.value, "period": item.period,
            "discipline_id": item.discipline_id,
            "credits": policy.item_credits(plan, item),
            "name": code.code,
            "placeholder": item.discipline_id is None,
        }
        if item.discipline_id:
            disc = policy.discipline(item.discipline_id)
            data["name"] = disc.name
            data["syllabus"] = disc.syllabus
            by_discipline[disc.id] = item.id
        if code.kind is CodeKind.OPTATIVA:
            data["options"] = [
                {"id": o, "name": policy.discipline(o).name,
                 "credits": policy.discipline(o).credits}
                for o in code.options if o in policy.disciplines
            ]
        if code.kind is CodeKind.ELETIVA:
            data["min_credits"] = code.min_credits
            data["added_credits"] = policy.elective_added(plan, code)
            data["orientation"] = item.discipline_id in code.orientation_ids
        items.append(data)

    edges = []
    for item in plan.items:
        if not item.discipline_id:
            continue
        disc = policy.discipline(item.discipline_id)
        for req in sorted(disc.prerequisite_ids()):
            if req in by_discipline:
                edges.append({"from": by_discipline[req], "to": item.id,
                              "type": "pre"})
        for co in disc.corequisites:
            if co in by_discipline:
                edges.append({"from": by_discipline[co], "to": item.id,
                              "type": "co"})

    columns = [
        {"period": p, "label": period_label(p),
         "credits": policy.period_credits(plan, p)}
        for p in range(plan.column_count())
    ]
    summary = policy.elective_summary(plan)
    return {
        "course_id": plan.course_id,
        "curriculum_year": curriculum.year,
        "imported": plan.imported,
        "credit_limit": CREDIT_LIMIT,
        "columns": columns,
        "items": items,
        "edges": edges,
        "electives": {
            "free": summary.free_credits,
            "orientation": summary.orientation_credits,
            "counted_free": summary.counted_free,
            "counted_orientation": summary.counted_orientation,
            "max_free": MAX_FREE_ELECTIVE,
            "max_orientation": MAX_ORIENTATION_ELECTIVE,
            "excess": summary.excess,
        },
    }
