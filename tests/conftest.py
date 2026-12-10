"""Shared fixtures. Tests never call Groq: the LLM client is replaced with a fake."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

SAMPLES = ROOT / "samples"
RESUMES = sorted((SAMPLES / "resumes").iterdir())

JOB = {
    "role": "Junior AI Engineer", "seniority": "junior",
    "required_skills": ["Python", "SQL", "Git", "Machine Learning"],
    "preferred_skills": ["LangChain", "FastAPI", "Docker"], "soft_skills": [],
    "minimum_experience_years": 0, "education_required": "B.Tech/BCA/MCA in CS",
    "responsibilities": ["Build Python services that call LLM APIs"],
}
RESUME = {
    "name": "Test Candidate", "email": "t@example.com", "phone": None, "location": None, "headline": None,
    "total_experience_in_years": 0.5, "skills": ["Python", "Postgres", "git", "scikit-learn"],
    "experiences": [{"role": "Intern", "company": "Acme", "description": "Built ML models in Python", "duration": "2024",
                     "duration_months": 6, "skills_used": ["Machine Learning"]}],
    "education": [{"degree": "B.Tech", "field": "CS", "institution": "U", "year": "2025"}],
    "projects": None, "certifications": [],
}
EVALUATION = {
    "matching_skills": [{"skill": "Python", "quote": "Built ML models in Python", "location": "Intern at Acme"}],
    "missing_required_skills": [], "missing_preferred_skills": ["LangChain", "Docker"],
    "scores": {"skills": 80, "experience": 85, "responsibilities": 70, "education": 100},
    "overall_percentage": 82, "experience_assessment": "ok", "education_assessment": "ok",
    "strengths": ["a"], "concerns": ["b"], "interview_questions": ["q"],
    "recommendation": "hire", "short_final_verdict": "Good junior fit.",
}


class _Completions:
    def __init__(self):
        self.calls = []
        self.broken_first_resume = False

    async def create(self, **kw):
        self.calls.append(kw)
        system = kw["messages"][0]["content"]
        if "job-analysis" in system:
            payload = JOB
        elif "resume parser" in system:
            resume_calls = [c for c in self.calls if "resume parser" in c["messages"][0]["content"]]
            if self.broken_first_resume and len(resume_calls) == 1:
                return _resp('{"name": 5, "skills": "oops"}')
            payload = RESUME
        else:
            payload = EVALUATION
        return _resp(json.dumps(payload))


def _resp(content, finish="stop"):
    msg = type("Msg", (), {"content": content})()
    choice = type("Choice", (), {"message": msg, "finish_reason": finish})()
    return type("Resp", (), {"choices": [choice]})()


@pytest.fixture
def fake_llm(monkeypatch):
    from app import llm
    from app.config import settings

    completions = _Completions()
    fake = type("Groq", (), {"chat": type("Chat", (), {"completions": completions})()})()
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_client", fake)
    monkeypatch.setattr(type(settings), "request_delay_seconds", 0.0)
    return completions


@pytest.fixture
def client(fake_llm):
    from fastapi.testclient import TestClient
    from app.main import app

    return TestClient(app)

CV_TEXT = """Test Candidate
t@example.com | +91 98765 43210 | linkedin.com/in/test-candidate
Intern, Acme (Jan 2024 - Jun 2024)
- Built ML models in Python with scikit-learn; stored features in PostgreSQL.
Skills: Python, git, SQL
"""
