"""Contas e planejamentos salvos (RF-02, RF-07, RF-39)."""

import pytest

from gradeflow.domain.accounts import (
    CourseLink, User, validate_registration_data,
)
from gradeflow.domain.saved_plans import SavedPlan, clean_plan_name
from gradeflow.domain.shared import (
    DomainError, PermissionDenied, ValidationError,
)


@pytest.mark.parametrize("email,username,password,field", [
    ("sem-arroba", "aluna", "segredo1", "email"),
    ("a@b.com", "ab", "segredo1", "username"),
    ("a@b.com", "aluna", "123", "password"),
])
def test_invalid_registration_data(email, username, password, field):
    with pytest.raises(ValidationError) as exc:
        validate_registration_data(email, username, password)
    assert field in exc.value.details


def test_link_additional_course_keeps_previous():
    user = User("u", "a@b.com", "aluna", "h",
                courses=[CourseLink("cc", "cc-1")])
    user.link_course(CourseLink("mestrado", "m-1"))
    assert [c.course_id for c in user.courses] == ["cc", "mestrado"]
    with pytest.raises(DomainError):
        user.link_course(CourseLink("cc", "cc-1"))


def test_plan_name_validation():
    assert clean_plan_name("  Plano A ") == "Plano A"
    with pytest.raises(ValidationError):
        clean_plan_name("   ")
    with pytest.raises(ValidationError):
        clean_plan_name("x" * 81)


def test_saved_plan_belongs_to_creator():
    saved = SavedPlan("s", "dono", "cc", "Plano", "2026-01-01")
    saved.ensure_owner("dono")
    with pytest.raises(PermissionDenied):
        saved.ensure_owner("outro")
