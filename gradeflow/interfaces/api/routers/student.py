"""Rotas do aluno: grafo, importação, catálogo, matrícula e salvos."""

from fastapi import APIRouter, Depends, File, Form, UploadFile

from gradeflow.domain.accounts import User
from gradeflow.interfaces.api.container import Container
from gradeflow.interfaces.api.deps import current_user, get_container
from gradeflow.interfaces.api.schemas import (
    CourseIn, DisciplineChoiceIn, MoveIn, RenameIn, SavePlanIn, SelectionIn,
)

router = APIRouter(prefix="/api", tags=["aluno"])


# ------------------------------------------------------------- grafo (4.3)
@router.get("/plan")
def get_plan(course_id: str, user: User = Depends(current_user),
             c: Container = Depends(get_container)):
    return c.planning.view(user, course_id)


@router.post("/plan/moves")
def move(data: MoveIn, user: User = Depends(current_user),
         c: Container = Depends(get_container)):
    return c.planning.move(user, data.course_id, data.item_id,
                           data.target_period)


@router.post("/plan/items/{item_id}/optative")
def choose_optative(item_id: str, data: DisciplineChoiceIn,
                    user: User = Depends(current_user),
                    c: Container = Depends(get_container)):
    return c.planning.choose_optative(user, data.course_id, item_id,
                                      data.discipline_id)


@router.post("/plan/items/{item_id}/electives")
def add_elective(item_id: str, data: DisciplineChoiceIn,
                 user: User = Depends(current_user),
                 c: Container = Depends(get_container)):
    return c.planning.add_elective(user, data.course_id, item_id,
                                   data.discipline_id)


@router.delete("/plan/items/{item_id}")
def remove_elective(item_id: str, course_id: str,
                    user: User = Depends(current_user),
                    c: Container = Depends(get_container)):
    return c.planning.remove_elective(user, course_id, item_id)


@router.get("/disciplines")
def search_disciplines(q: str = "", user: User = Depends(current_user),
                       c: Container = Depends(get_container)):
    return c.planning.search_disciplines(q)


# --------------------------------------------------------- importação (4.2)
@router.post("/plan/import")
async def import_pending(course_id: str = Form(...),
                         file: UploadFile = File(...),
                         user: User = Depends(current_user),
                         c: Container = Depends(get_container)):
    content = await file.read()
    return c.planning.import_pending(user, course_id, file.filename,
                                     content)


# ------------------------------------------------------------ catálogo (4.4)
@router.get("/catalog")
def catalog(course_id: str, user: User = Depends(current_user),
            c: Container = Depends(get_container)):
    return c.catalog.view(user, course_id)


@router.put("/catalog/selections")
def select_section(data: SelectionIn, user: User = Depends(current_user),
                   c: Container = Depends(get_container)):
    return c.catalog.select(user, data.course_id, data.discipline_id,
                            data.section_id)


# ----------------------------------------------------------- matrícula (4.6)
@router.get("/enrollment/review")
def review(course_id: str, user: User = Depends(current_user),
           c: Container = Depends(get_container)):
    return c.enrollment.review(user, course_id)


@router.post("/enrollment/confirm")
def confirm(data: CourseIn, user: User = Depends(current_user),
            c: Container = Depends(get_container)):
    return c.enrollment.confirm(user, data.course_id)


@router.get("/enrollments")
def my_enrollments(user: User = Depends(current_user),
                   c: Container = Depends(get_container)):
    return c.enrollment.mine(user)


@router.delete("/enrollments/{enrollment_id}")
def cancel_enrollment(enrollment_id: str,
                      user: User = Depends(current_user),
                      c: Container = Depends(get_container)):
    return c.enrollment.cancel(user, enrollment_id)


# ---------------------------------------------------- planejamentos (4.5)
@router.get("/saved-plans")
def list_saved(course_id: str, user: User = Depends(current_user),
               c: Container = Depends(get_container)):
    return c.saved_plans.list(user, course_id)


@router.post("/saved-plans", status_code=201)
def save_plan(data: SavePlanIn, user: User = Depends(current_user),
              c: Container = Depends(get_container)):
    return c.saved_plans.save(user, data.course_id, data.name)


@router.get("/saved-plans/{saved_id}")
def preview_saved(saved_id: str, user: User = Depends(current_user),
                  c: Container = Depends(get_container)):
    return c.saved_plans.preview(user, saved_id)


@router.patch("/saved-plans/{saved_id}")
def rename_saved(saved_id: str, data: RenameIn,
                 user: User = Depends(current_user),
                 c: Container = Depends(get_container)):
    return c.saved_plans.rename(user, saved_id, data.name)


@router.delete("/saved-plans/{saved_id}", status_code=204)
def delete_saved(saved_id: str, user: User = Depends(current_user),
                 c: Container = Depends(get_container)):
    c.saved_plans.delete(user, saved_id)


@router.post("/saved-plans/{saved_id}/restore")
def restore_saved(saved_id: str, user: User = Depends(current_user),
                  c: Container = Depends(get_container)):
    return c.saved_plans.restore(user, saved_id)
