from app.schemas import CandidateEvaluation, JobDescription, Resume
from app.scoring import experience_fit, final_score, keyword_coverage, tier
from conftest import EVALUATION, JOB, RESUME


def _models(**job_overrides):
    return (JobDescription(**{**JOB, **job_overrides}), Resume(**RESUME), CandidateEvaluation(**EVALUATION))


def test_aliases_and_containment_match():
    job, resume, _ = _models(required_skills=["PostgreSQL", "Git", "Machine Learning", "Kubernetes"])
    kw = keyword_coverage(job, resume)
    assert kw["required_matched"] == ["PostgreSQL", "Git", "Machine Learning"]  # Postgres alias, case, skills_used
    assert kw["required_coverage"] == 75.0


def test_experience_fit():
    job, resume, _ = _models(minimum_experience_years=2)
    fit = experience_fit(job, resume)
    assert fit["score"] == 25.0 and not fit["meets_minimum"]
    job0, _, _ = _models(minimum_experience_years=0)
    assert experience_fit(job0, resume)["score"] == 100.0


def test_final_score_blend_and_bounds():
    job, resume, ev = _models()
    m = final_score(job, resume, ev)
    assert 0 <= m.score <= 100
    llm_part = 0.4 * 80 + 0.25 * 85 + 0.2 * 70 + 0.15 * 100
    assert m.details["breakdown"]["llm_weighted"] == round(llm_part, 1)
    assert m.details["tier"] == tier(m.score)


def test_hard_gate_caps_score_when_most_required_skills_missing():
    job, resume, _ = _models()
    ev = CandidateEvaluation(**{**EVALUATION, "missing_required_skills": ["Python", "SQL", "Git"],
                                "scores": {"skills": 100, "experience": 100, "responsibilities": 100, "education": 100}})
    m = final_score(job, resume, ev)
    assert m.score <= 49.0
    assert any("capped" in f for f in m.details["flags"])


def test_null_lists_are_coerced():
    assert Resume(**{**RESUME, "projects": None}).projects == []
