"""Salvar e visualizar planejamentos (4.5)."""

from gradeflow.application.context import Repositories
from gradeflow.application.planning import PlanningService, present_plan
from gradeflow.application.ports import Clock
from gradeflow.domain.accounts import User
from gradeflow.domain.planning import Plan
from gradeflow.domain.saved_plans import SavedPlan, clean_plan_name
from gradeflow.domain.shared import NotFoundError, new_id


def summarize(saved: SavedPlan) -> dict:
    return {"id": saved.id, "name": saved.name,
            "course_id": saved.course_id, "created_at": saved.created_at,
            "period_count": saved.period_count,
            "discipline_count": saved.discipline_count}


class SavedPlanService:
    def __init__(self, repos: Repositories, planning: PlanningService,
                 clock: Clock) -> None:
        self.repos = repos
        self.planning = planning
        self.clock = clock

    def _owned(self, user: User, saved_id: str) -> SavedPlan:
        saved = self.repos.saved_plans.get(saved_id)
        if saved is None:
            raise NotFoundError("Planejamento não encontrado.")
        saved.ensure_owner(user.id)
        return saved

    def save(self, user: User, course_id: str, name: str) -> dict:
        """Salva o planejamento atual com um nome (RF-34, RF-35)."""
        name = clean_plan_name(name)
        plan, _ = self.planning.context(user, course_id)
        saved = SavedPlan(new_id(), user.id, course_id, name,
                          self.clock.now().isoformat(), plan.snapshot())
        self.repos.saved_plans.add(saved)
        return summarize(saved)

    def list(self, user: User, course_id: str) -> list[dict]:
        """Somente os planejamentos do próprio aluno (RF-36, RF-39)."""
        return [summarize(s) for s in
                self.repos.saved_plans.for_student(user.id, course_id)]

    def preview(self, user: User, saved_id: str) -> dict:
        saved = self._owned(user, saved_id)
        current, policy = self.planning.context(user, saved.course_id)
        preview = Plan(user.id, saved.course_id, current.curriculum_id,
                       items=saved.items)
        data = present_plan(preview, policy)
        data["saved"] = summarize(saved)
        return data

    def rename(self, user: User, saved_id: str, name: str) -> dict:
        saved = self._owned(user, saved_id)
        saved.rename(name)
        self.repos.saved_plans.update(saved)
        return summarize(saved)

    def delete(self, user: User, saved_id: str) -> None:
        self._owned(user, saved_id)
        self.repos.saved_plans.delete(saved_id)

    def restore(self, user: User, saved_id: str) -> dict:
        """Restaura como planejamento atual do grafo (RF-37)."""
        saved = self._owned(user, saved_id)
        plan, policy = self.planning.context(user, saved.course_id)
        plan.restore(saved.items)
        self.repos.plans.save(plan)
        return present_plan(plan, policy)
