"""Rotas da coordenação: controle de oferta de turmas (4.7)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from gradeflow.application.offering import SectionData
from gradeflow.domain.accounts import User
from gradeflow.interfaces.api.container import Container
from gradeflow.interfaces.api.deps import current_user, get_container
from gradeflow.interfaces.api.schemas import SectionIn

router = APIRouter(prefix="/api/admin", tags=["coordenação"])


def _data(body: SectionIn) -> SectionData:
    return SectionData(body.discipline_id, body.code, body.term,
                       body.capacity, [s.model_dump() for s in body.slots])


@router.get("/terms")
def terms(user: User = Depends(current_user),
          c: Container = Depends(get_container)):
    return c.offering.terms(user)


@router.get("/disciplines")
def disciplines(user: User = Depends(current_user),
                c: Container = Depends(get_container)):
    return c.offering.disciplines(user)


@router.get("/departments")
def departments(term: Optional[str] = None,
                user: User = Depends(current_user),
                c: Container = Depends(get_container)):
    return c.offering.departments(user, term)


@router.get("/sections")
def list_sections(term: str, q: str = "",
                  dept: list[str] = Query(default=[]), day: str = "",
                  user: User = Depends(current_user),
                  c: Container = Depends(get_container)):
    """``dept`` pode ser repetido (``?dept=INF&dept=MAT``) ou separado
    por vírgulas (``?dept=INF,MAT``)."""
    depts = [d for item in dept for d in item.split(",")]
    return c.offering.list(user, term, q, depts, day)


@router.get("/sections/{section_id}")
def get_section(section_id: str, user: User = Depends(current_user),
                c: Container = Depends(get_container)):
    return c.offering.get(user, section_id)


@router.post("/sections", status_code=201)
def create_section(body: SectionIn, user: User = Depends(current_user),
                   c: Container = Depends(get_container)):
    return c.offering.create(user, _data(body), body.confirm)


@router.put("/sections/{section_id}")
def update_section(section_id: str, body: SectionIn,
                   user: User = Depends(current_user),
                   c: Container = Depends(get_container)):
    return c.offering.update(user, section_id, _data(body), body.confirm)


@router.get("/demand")
def demand(term: Optional[str] = None, q: str = "",
           dept: list[str] = Query(default=[]),
           user: User = Depends(current_user),
           c: Container = Depends(get_container)):
    depts = [d for item in dept for d in item.split(",")]
    return c.offering.demand(user, term, q, depts)
