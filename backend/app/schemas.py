"""Pydantic schemas shared by the LLM layer, scoring engine and API."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class _Lenient(BaseModel):
    """LLMs sometimes send null for an empty list; coerce it instead of failing."""

    @field_validator("*", mode="before")
    @classmethod
    def _none_to_empty_list(cls, v, info):
        field = cls.model_fields.get(info.field_name)
        if v is None and field is not None and "list" in str(field.annotation).lower():
            return []
        return v


# ---------------------------------------------------------------- Part 1: Job
Seniority = Literal["intern", "junior", "mid", "senior", "lead", "principal", "unspecified"]


class JobDescription(_Lenient):
    role: str = Field(description="Job title, normalized")
    seniority: Seniority = "unspecified"
    required_skills: list[str] = []
    preferred_skills: list[str] = []
    soft_skills: list[str] = []
    minimum_experience_years: float = 0
    education_required: Optional[str] = None
    responsibilities: list[str] = []


# ------------------------------------------------------------- Part 2: Resume
class Experience(_Lenient):
    role: str = ""
    company: Optional[str] = None
    description: str = ""
    duration: str = ""
    duration_months: Optional[int] = None
    skills_used: list[str] = []


class Education(_Lenient):
    degree: str = ""
    field: Optional[str] = None
    institution: Optional[str] = None
    year: Optional[str] = None


class Resume(_Lenient):
    name: str = "Unknown"
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    headline: Optional[str] = None
    total_experience_in_years: float = 0
    skills: list[str] = []
    experiences: list[Experience] = []
    education: list[Education] = []
    projects: list[str] = []
    certifications: list[str] = []


# --------------------------------------------------------- Part 5: Evaluation
class SkillEvidence(BaseModel):
    skill: str
    quote: str = ""       # verbatim excerpt from the CV text; checked in code
    location: str = ""    # where in the CV, e.g. "Backend Engineer at Acme" or "Projects"


class DimensionScores(BaseModel):
    skills: int = Field(ge=0, le=100)
    experience: int = Field(ge=0, le=100)
    responsibilities: int = Field(ge=0, le=100)
    education: int = Field(ge=0, le=100)


Recommendation = Literal["strong_hire", "hire", "maybe", "no_hire"]


class CandidateEvaluation(_Lenient):
    # No candidate_name: the evaluator never sees the name (see privacy.py).
    matching_skills: list[SkillEvidence] = []
    missing_required_skills: list[str] = []
    missing_preferred_skills: list[str] = []
    scores: DimensionScores
    overall_percentage: int = Field(ge=0, le=100)
    experience_assessment: str = ""
    education_assessment: str = ""
    strengths: list[str] = []
    concerns: list[str] = []
    interview_questions: list[str] = []
    recommendation: Recommendation = "maybe"
    short_final_verdict: str = ""


class MatchResult(BaseModel):
    score: float
    details: dict[str, Any]


# ------------------------------------------------------------- API payloads
class JobTextIn(BaseModel):
    text: str = Field(min_length=30, description="Raw job description text")
