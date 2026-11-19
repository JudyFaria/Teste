"""Construtores de grades pequenas para testes de domínio."""

from gradeflow.domain.curriculum import (
    CodeKind, CurricularCode, Curriculum, CurriculumPeriod, Discipline,
)


def disc(code, credits=4, pre=(), co=()):
    """``pre`` aceita lista simples (E) ou lista de listas (OU de E)."""
    pre = list(pre)
    groups = pre if pre and isinstance(pre[0], (list, tuple)) else (
        [pre] if pre else [])
    return Discipline(code, f"Disciplina {code}", credits,
                      prerequisites=tuple(tuple(g) for g in groups),
                      corequisites=tuple(co))


def normal(code_id, discipline_id):
    return CurricularCode(code_id, discipline_id, CodeKind.NORMAL,
                          discipline_id=discipline_id)


def optative(code_id, *options):
    return CurricularCode(code_id, code_id, CodeKind.OPTATIVA,
                          options=tuple(options))


def elective(code_id, min_credits, options=(), orientation=()):
    return CurricularCode(code_id, code_id, CodeKind.ELETIVA,
                          options=tuple(options), min_credits=min_credits,
                          credits=min_credits,
                          orientation_ids=frozenset(orientation))


def curriculum(*periods):
    return Curriculum("cur", "curso", 2025, tuple(
        CurriculumPeriod(n, tuple(codes))
        for n, codes in enumerate(periods, start=1)))
