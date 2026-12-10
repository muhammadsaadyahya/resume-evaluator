"""Part 5: final_score(job, parsed_resume) -> MatchResult.

The final score blends two signals so neither can dominate unchecked:
- LLM judgment (70%): rubric-based dimension scores from the evaluator prompt.
- Deterministic checks (30%): keyword skill coverage and years of experience
  computed in code, which keeps the model honest and makes the score explainable.
"""
from __future__ import annotations

import re

from .schemas import CandidateEvaluation, JobDescription, MatchResult, Resume

DIMENSION_WEIGHTS = {"skills": 0.40, "experience": 0.25, "responsibilities": 0.20, "education": 0.15}
LLM_WEIGHT, RULES_WEIGHT = 0.70, 0.30

ALIASES = {
    "js": "javascript", "ts": "typescript", "k8s": "kubernetes", "postgres": "postgresql",
    "ml": "machine learning", "dl": "deep learning", "nlp": "natural language processing",
    "reactjs": "react", "nodejs": "node", "node.js": "node", "vuejs": "vue", "golang": "go",
    "gcp": "google cloud", "amazon web services": "aws", "sklearn": "scikit-learn",
    "llms": "llm", "large language models": "llm", "ci cd": "ci/cd", "mongo": "mongodb",
}


def _norm(skill: str) -> str:
    s = skill.lower().strip()
    s = re.sub(r"\.js$", "", s)
    s = re.sub(r"[^a-z0-9+#/ .-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return ALIASES.get(s, s)


def _has(skill: str, pool: set[str]) -> bool:
    n = _norm(skill)
    if n in pool:
        return True
    # Containment either way ("aws" vs "aws lambda"), only for tokens long enough to be meaningful.
    return any((len(n) > 2 and re.search(rf"\b{re.escape(n)}\b", p)) or
               (len(p) > 2 and re.search(rf"\b{re.escape(p)}\b", n)) for p in pool)


def keyword_coverage(job: JobDescription, resume: Resume) -> dict:
    pool = {_norm(s) for s in resume.skills}
    for exp in resume.experiences:
        pool |= {_norm(s) for s in exp.skills_used}

    req_hit = [s for s in job.required_skills if _has(s, pool)]
    pref_hit = [s for s in job.preferred_skills if _has(s, pool)]
    req_cov = len(req_hit) / len(job.required_skills) if job.required_skills else 1.0
    pref_cov = len(pref_hit) / len(job.preferred_skills) if job.preferred_skills else None
    score = req_cov * 100 if pref_cov is None else (0.75 * req_cov + 0.25 * pref_cov) * 100
    return {
        "score": round(score, 1),
        "required_matched": req_hit,
        "required_coverage": round(req_cov * 100, 1),
        "preferred_matched": pref_hit,
        "preferred_coverage": None if pref_cov is None else round(pref_cov * 100, 1),
    }


def experience_fit(job: JobDescription, resume: Resume) -> dict:
    need, have = job.minimum_experience_years or 0, resume.total_experience_in_years or 0
    score = 100.0 if need <= 0 else min(100.0, have / need * 100)
    return {"score": round(score, 1), "required_years": need, "candidate_years": have,
            "meets_minimum": have >= need}


def tier(score: float) -> str:
    if score >= 80:
        return "Strong match"
    if score >= 65:
        return "Good match"
    if score >= 50:
        return "Partial match"
    return "Weak match"


def final_score(job: JobDescription, resume: Resume, evaluation: CandidateEvaluation) -> MatchResult:
    dims = evaluation.scores.model_dump()
    llm_score = sum(dims[k] * w for k, w in DIMENSION_WEIGHTS.items())

    kw = keyword_coverage(job, resume)
    exp = experience_fit(job, resume)
    rules_score = 0.6 * kw["score"] + 0.4 * exp["score"]

    score = LLM_WEIGHT * llm_score + RULES_WEIGHT * rules_score

    flags = []
    if not exp["meets_minimum"]:
        flags.append(f"Below minimum experience ({exp['candidate_years']} of {exp['required_years']} yrs)")
    if evaluation.missing_required_skills:
        flags.append(f"Missing {len(evaluation.missing_required_skills)} required skill(s)")
    # Hard gate: more than half of the required skills missing caps the score.
    if job.required_skills and len(evaluation.missing_required_skills) > len(job.required_skills) / 2:
        score = min(score, 49.0)
        flags.append("Score capped: more than half of the required skills are missing")

    score = round(max(0.0, min(100.0, score)), 1)
    return MatchResult(
        score=score,
        details={
            "name": evaluation.candidate_name or resume.name,
            "tier": tier(score),
            "recommendation": evaluation.recommendation,
            "llm_overall_percentage": evaluation.overall_percentage,
            "breakdown": {
                "llm_weighted": round(llm_score, 1),
                "rules_weighted": round(rules_score, 1),
                "dimensions": dims,
                "keyword_coverage": kw,
                "experience_fit": exp,
                "weights": {"llm": LLM_WEIGHT, "rules": RULES_WEIGHT, "dimensions": DIMENSION_WEIGHTS},
            },
            "matching": [m.model_dump() for m in evaluation.matching_skills],
            "missing_required": evaluation.missing_required_skills,
            "missing_preferred": evaluation.missing_preferred_skills,
            "experience_assessment": evaluation.experience_assessment,
            "education_assessment": evaluation.education_assessment,
            "strengths": evaluation.strengths,
            "concerns": evaluation.concerns,
            "interview_questions": evaluation.interview_questions,
            "short_final_verdict": evaluation.short_final_verdict,
            "flags": flags,
        },
    )
