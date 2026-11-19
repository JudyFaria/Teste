"""Conversão entre entidades do domínio e documentos JSON."""

from gradeflow.domain.accounts import CourseLink, Role, User
from gradeflow.domain.curriculum import (
    CodeKind, Course, CourseLevel, CurricularCode, Curriculum,
    CurriculumPeriod, Discipline,
)
from gradeflow.domain.enrollment import Enrollment
from gradeflow.domain.offering import ClassSection, TimeSlot, Weekday
from gradeflow.domain.planning import Plan, PlanItem
from gradeflow.domain.saved_plans import SavedPlan


def user_profile_to_doc(user: User) -> dict:
    """Dados do usuário (``data/usuarios``), sem nada de login."""
    return {
        "id": user.id, "role": user.role.value,
        "registration": user.registration, "cr": user.cr,
        "courses": [{"course_id": c.course_id,
                     "curriculum_id": c.curriculum_id}
                    for c in user.courses],
    }


def user_credentials_to_doc(user: User) -> dict:
    """Dados de login (``data/login``): identificadores e hash da senha."""
    return {"user_id": user.id, "email": user.email,
            "username": user.username,
            "password_hash": user.password_hash}


def user_from_docs(profile: dict, credentials: dict) -> User:
    return User(
        id=profile["id"], email=credentials["email"],
        username=credentials["username"],
        password_hash=credentials["password_hash"],
        role=Role(profile["role"]),
        registration=profile.get("registration"), cr=profile.get("cr"),
        courses=[CourseLink(**c) for c in profile.get("courses", [])],
    )


def course_to_doc(course: Course) -> dict:
    return {"id": course.id, "name": course.name,
            "level": course.level.value}


def course_from_doc(doc: dict) -> Course:
    return Course(doc["id"], doc["name"], CourseLevel(doc["level"]))


def discipline_to_doc(disc: Discipline) -> dict:
    return {
        "id": disc.id, "name": disc.name, "credits": disc.credits,
        "syllabus": disc.syllabus,
        "prerequisites": [list(g) for g in disc.prerequisites],
        "corequisites": list(disc.corequisites),
    }


def discipline_from_doc(doc: dict) -> Discipline:
    return Discipline(
        id=doc["id"], name=doc["name"], credits=doc["credits"],
        syllabus=doc.get("syllabus", ""),
        prerequisites=tuple(tuple(g) for g in doc.get("prerequisites", [])),
        corequisites=tuple(doc.get("corequisites", [])),
    )


def code_to_doc(code: CurricularCode) -> dict:
    return {
        "id": code.id, "code": code.code, "kind": code.kind.value,
        "discipline_id": code.discipline_id, "options": list(code.options),
        "min_credits": code.min_credits, "credits": code.credits,
        "orientation_ids": sorted(code.orientation_ids),
    }


def code_from_doc(doc: dict) -> CurricularCode:
    return CurricularCode(
        id=doc["id"], code=doc["code"], kind=CodeKind(doc["kind"]),
        discipline_id=doc.get("discipline_id"),
        options=tuple(doc.get("options", [])),
        min_credits=doc.get("min_credits", 0),
        credits=doc.get("credits", 4),
        orientation_ids=frozenset(doc.get("orientation_ids", [])),
    )


def curriculum_to_doc(cur: Curriculum) -> dict:
    return {
        "id": cur.id, "course_id": cur.course_id, "year": cur.year,
        "periods": [{"number": p.number,
                     "codes": [code_to_doc(c) for c in p.codes]}
                    for p in cur.periods],
    }


def curriculum_from_doc(doc: dict) -> Curriculum:
    return Curriculum(
        id=doc["id"], course_id=doc["course_id"], year=doc["year"],
        periods=tuple(
            CurriculumPeriod(p["number"],
                             tuple(code_from_doc(c) for c in p["codes"]))
            for p in doc["periods"]),
    )


def item_to_doc(item: PlanItem) -> dict:
    return {"id": item.id, "code_id": item.code_id,
            "kind": item.kind.value, "period": item.period,
            "discipline_id": item.discipline_id}


def item_from_doc(doc: dict) -> PlanItem:
    return PlanItem(doc["id"], doc["code_id"], CodeKind(doc["kind"]),
                    doc["period"], doc.get("discipline_id"))


def plan_to_doc(plan: Plan) -> dict:
    return {
        "student_id": plan.student_id, "course_id": plan.course_id,
        "curriculum_id": plan.curriculum_id, "imported": plan.imported,
        "items": [item_to_doc(i) for i in plan.items],
        "selections": dict(plan.selections),
    }


def plan_from_doc(doc: dict) -> Plan:
    return Plan(
        student_id=doc["student_id"], course_id=doc["course_id"],
        curriculum_id=doc["curriculum_id"],
        items=[item_from_doc(i) for i in doc["items"]],
        selections=dict(doc.get("selections", {})),
        imported=doc.get("imported", False),
    )


def saved_to_doc(saved: SavedPlan) -> dict:
    return {"id": saved.id, "student_id": saved.student_id,
            "course_id": saved.course_id, "name": saved.name,
            "created_at": saved.created_at,
            "items": [item_to_doc(i) for i in saved.items]}


def saved_from_doc(doc: dict) -> SavedPlan:
    return SavedPlan(doc["id"], doc["student_id"], doc["course_id"],
                     doc["name"], doc["created_at"],
                     [item_from_doc(i) for i in doc["items"]])


def section_to_doc(section: ClassSection) -> dict:
    return {
        "id": section.id, "discipline_id": section.discipline_id,
        "code": section.code, "term": section.term,
        "capacity": section.capacity, "status": section.status,
        "slots": [{"day": s.day.value, "start": s.start, "end": s.end}
                  for s in section.slots],
    }


def section_from_doc(doc: dict) -> ClassSection:
    return ClassSection(
        id=doc["id"], discipline_id=doc["discipline_id"], code=doc["code"],
        term=doc["term"], capacity=doc["capacity"],
        status=doc.get("status"),
        slots=tuple(TimeSlot(Weekday(s["day"]), s["start"], s["end"])
                    for s in doc["slots"]),
    )


def enrollment_to_doc(enr: Enrollment) -> dict:
    return {"id": enr.id, "student_id": enr.student_id,
            "section_id": enr.section_id,
            "discipline_id": enr.discipline_id, "term": enr.term,
            "created_at": enr.created_at}


def enrollment_from_doc(doc: dict) -> Enrollment:
    return Enrollment(**doc)
