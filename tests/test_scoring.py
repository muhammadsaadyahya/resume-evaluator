import pytest

from app.schemas import CandidateEvaluation, JobDescription, Resume
from app.scoring import (_norm, evidence_text, experience_fit, final_score, keyword_coverage, quote_in_text,
                         skill_in_text, tier)
from conftest import CV_TEXT, EVALUATION, JOB, RESUME


def _models(job_overrides=None, eval_overrides=None):
    return (JobDescription(**{**JOB, **(job_overrides or {})}), Resume(**RESUME),
            CandidateEvaluation(**{**EVALUATION, **(eval_overrides or {})}))


# ------------------------------------------------------------ _norm
@pytest.mark.parametrize("raw, expected", [
    ("Postgres", "postgresql"), ("JS", "javascript"), ("React.js", "react"), ("  k8s ", "kubernetes"),
    ("Python (pandas)", "python"), ("Machine Learning", "machine learning"),
])
def test_norm(raw, expected):
    assert _norm(raw) == expected


# ------------------------------------------------------------ skill_in_text
@pytest.mark.parametrize("skill, text, expected", [
    ("SQL", "Built reports on PostgreSQL", True),               # implied by a more specific skill
    ("SQL", "Wrote MySQL queries", True),
    ("PostgreSQL", "Data stored in Postgres", True),             # alias
    ("Kubernetes", "deployed with k8s", True),
    ("C++", "Wrote a renderer in C++ and C#", True),            # symbols in the skill name
    ("Java", "Built frontends in JavaScript", False),           # no partial-word matches
    ("Go", "Strong at Google Sheets", False),
    ("FastAPI or Django", "Built services with Django", True),  # alternatives
    ("CI/CD", "Pipelines in GitHub Actions", True),
    ("Machine Learning", "Trained models with scikit-learn", True),
    ("Docker", "No containers here", False),
    ("data structures and algorithms", "Solved 300+ DSA problems", True),
    ("data structures and algorithms", "Active on LeetCode", True),
    ("Git", "Projects on GitHub", True),
    ("LLM APIs", "Built a chatbot with the OpenAI API", True),
    ("Express", "REST APIs in Express.js", True),
])
def test_skill_in_text(skill, text, expected):
    assert skill_in_text(skill, text) is expected


def test_keyword_coverage_uses_raw_text_not_llm_skill_list():
    job, _, _ = _models({"required_skills": ["Python", "SQL", "Git", "Kubernetes"]})
    naive = keyword_coverage(job, CV_TEXT, evidence_only=False)
    assert naive["required_matched"] == ["Python", "SQL", "Git"] and naive["source"] == "raw CV text"
    # Git appears only in the "Skills:" line, so it doesn't count as evidenced.
    assert keyword_coverage(job, CV_TEXT)["required_matched"] == ["Python", "SQL"]


def test_evidence_text_drops_skills_sections_and_keyword_lists():
    cv = """SUMMARY
Eager to work with Python, FastAPI, Docker, Kubernetes, AWS and Kafka.
EXPERIENCE
Support agent; answered customer calls.
SKILLS
Python, FastAPI, Docker
EDUCATION
B.Com"""
    out = evidence_text(cv)
    for skill in ["Python", "FastAPI", "Docker", "Kubernetes"]:
        assert not skill_in_text(skill, out)
    assert "answered customer calls" in out and "B.Com" in out


def test_evidence_text_keeps_prose():
    prose = "ABOUT\nI built the payout API on FastAPI, stored data in Postgres, and ran it on k8s in AWS."
    out = evidence_text(prose)
    assert all(skill_in_text(s, out) for s in ["FastAPI", "PostgreSQL", "Kubernetes", "AWS"])


# ------------------------------------------------------------ quotes
@pytest.mark.parametrize("quote, expected", [
    ("Built ML models in Python with scikit-learn", True),
    ("built ml models   in python, with scikit-learn", True),   # case, spacing, punctuation ignored
    ("Built ML models ... stored features in PostgreSQL", True),  # shortened with ...
    ("Led a team of 12 engineers", False),                        # made up
    ("", False),
])
def test_quote_in_text(quote, expected):
    assert quote_in_text(quote, CV_TEXT) is expected


def test_unverified_matches_are_removed_and_flagged():
    job, resume, ev = _models(eval_overrides={"matching_skills": [
        {"skill": "Python", "quote": "Built ML models in Python", "location": "Acme"},
        {"skill": "Docker", "quote": "Containerised 20 services with Docker", "location": "Acme"},
    ]})
    m = final_score(job, resume, ev, CV_TEXT)
    assert [x["skill"] for x in m.details["matching"]] == ["Python"]
    assert [x["skill"] for x in m.details["unverified_matches"]] == ["Docker"]
    assert m.details["evidence_verified_rate"] == 50.0
    assert any("quote not found" in f for f in m.details["flags"])


def test_false_quote_for_required_skill_counts_as_missing_and_costs_points():
    job, resume, honest = _models({"required_skills": ["Python", "Kubernetes"]})
    _, _, lying = _models({"required_skills": ["Python", "Kubernetes"]}, {"matching_skills": [
        {"skill": "Kubernetes", "quote": "Ran Kubernetes clusters in production", "location": "Acme"}]})
    m = final_score(job, resume, lying, CV_TEXT)
    assert "Kubernetes" in m.details["missing_required"]
    assert m.details["breakdown"]["dimensions"]["skills"] < EVALUATION["scores"]["skills"]
    assert m.score < final_score(job, resume, honest, CV_TEXT).score


# ------------------------------------------------------------ experience & blend
def test_experience_fit():
    job, resume, _ = _models({"minimum_experience_years": 2})
    fit = experience_fit(job, resume)
    assert fit["score"] == 25.0 and not fit["meets_minimum"]
    assert experience_fit(_models({"minimum_experience_years": 0})[0], resume)["score"] == 100.0


def test_final_score_blend_and_bounds():
    job, resume, ev = _models()
    m = final_score(job, resume, ev, CV_TEXT)
    assert 0 <= m.score <= 100
    assert m.details["breakdown"]["llm_weighted"] == round(0.4 * 80 + 0.25 * 85 + 0.2 * 70 + 0.15 * 100, 1)
    assert m.details["tier"] == tier(m.score)
    assert m.details["name"] == RESUME["name"]   # added back after the anonymous evaluation


# ------------------------------------------------------------ hard cap
def test_hard_cap_when_most_required_skills_missing():
    job, resume, ev = _models(eval_overrides={
        "missing_required_skills": ["Python", "SQL", "Git"],
        "scores": {"skills": 100, "experience": 100, "responsibilities": 100, "education": 100}})
    m = final_score(job, resume, ev, CV_TEXT)
    assert m.score <= 49.0 and any("capped" in f for f in m.details["flags"])


def test_hard_cap_ignores_missing_skills_that_are_not_in_the_job():
    # The LLM lists 3 "missing" skills, but none are in the job's required list.
    job, resume, ev = _models(eval_overrides={"missing_required_skills": ["Rust", "Haskell", "COBOL"]})
    m = final_score(job, resume, ev, CV_TEXT)
    assert m.details["missing_required"] == []
    assert not any("capped" in f for f in m.details["flags"])


def test_null_lists_are_coerced():
    assert Resume(**{**RESUME, "projects": None}).projects == []
