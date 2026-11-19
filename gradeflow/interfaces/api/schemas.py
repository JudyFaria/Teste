"""Modelos de entrada da API (validação de formato pelo Pydantic)."""

from typing import Optional

from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    email: str = ""
    username: str = ""
    password: str = ""
    course_id: str = ""


class LoginIn(BaseModel):
    login: str = ""
    password: str = ""


class CourseIn(BaseModel):
    course_id: str


class MoveIn(BaseModel):
    course_id: str
    item_id: str
    target_period: int


class DisciplineChoiceIn(BaseModel):
    course_id: str
    discipline_id: str


class SelectionIn(BaseModel):
    course_id: str
    discipline_id: str
    section_id: Optional[str] = None


class SavePlanIn(BaseModel):
    course_id: str
    name: str = ""


class RenameIn(BaseModel):
    name: str = ""


class SlotIn(BaseModel):
    day: str
    start: str
    end: str


class SectionIn(BaseModel):
    discipline_id: str = ""
    code: str = ""
    term: str = ""
    capacity: int = 0
    slots: list[SlotIn] = Field(default_factory=list)
    confirm: bool = False
