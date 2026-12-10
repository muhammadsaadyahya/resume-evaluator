"""The full per-candidate pipeline, shared by the API, evaluate_folder.py and the evals."""
from __future__ import annotations

from . import llm
from .privacy import redact_text
from .schemas import JobDescription, MatchResult, Resume
from .scoring import final_score


async def evaluate_cv_text(job: JobDescription, cv_text: str,
                           resume: Resume | None = None) -> tuple[Resume, MatchResult]:
    """CV text -> parsed resume -> redacted evaluation -> verified, blended score."""
    if resume is None:
        resume = await llm.parse_resume(cv_text)
    redacted = redact_text(cv_text, resume)
    evaluation = await llm.evaluate(job, resume, redacted)
    return resume, final_score(job, resume, evaluation, cv_text, redacted)
