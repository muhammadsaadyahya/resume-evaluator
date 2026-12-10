"""Part 5: final_score(job, resume, evaluation, cv_text) -> MatchResult.

Two signals are blended:
- LLM rubric (70%): the evaluator's four dimension scores.
- Rule checks (30%): keyword coverage of the job's skills in the RAW CV text (so it
  does not depend on the LLM's resume parse), plus years of experience.

Caveat: years of experience still come from the LLM's resume parse, so that part of
the rule score shares an input with the LLM. Keyword coverage does not.

The LLM's evidence is also checked: every matched skill must come with a quote that
appears in the CV text. Matches whose quote isn't found are removed and flagged.
"""
from __future__ import annotations

import re

from .schemas import CandidateEvaluation, JobDescription, MatchResult, Resume

DIMENSION_WEIGHTS = {"skills": 0.40, "experience": 0.25, "responsibilities": 0.20, "education": 0.15}
LLM_WEIGHT, RULES_WEIGHT = 0.70, 0.30
UNVERIFIED_SKILL_PENALTY = 0.5  # share of a required skill's weight lost when its only evidence is a false quote

# Spelling variants mapped to one canonical name.
ALIASES = {
    "js": "javascript", "ts": "typescript", "k8s": "kubernetes", "postgres": "postgresql",
    "ml": "machine learning", "dl": "deep learning", "nlp": "natural language processing",
    "reactjs": "react", "react.js": "react", "nodejs": "node", "node.js": "node", "vuejs": "vue",
    "vue.js": "vue", "golang": "go", "gcp": "google cloud", "amazon web services": "aws",
    "sklearn": "scikit-learn", "llms": "llm", "large language models": "llm", "ci cd": "ci/cd",
    "mongo": "mongodb", "ms excel": "excel", "microsoft excel": "excel", "powerbi": "power bi",
    "dsa": "data structures and algorithms", "data structures & algorithms": "data structures and algorithms",
    "data structures and algorithm": "data structures and algorithms", "llm apis": "llm", "llm api": "llm",
    "express.js": "express", "expressjs": "express",
}
# A job skill is also satisfied by any of these more specific skills.
IMPLIED_BY = {
    "sql": ["postgresql", "postgres", "mysql", "sqlite", "sql server", "t-sql", "mariadb", "oracle"],
    "ci/cd": ["github actions", "gitlab ci", "jenkins", "circleci"],
    "aws": ["ec2", "s3", "aws lambda", "eks", "dynamodb"],
    "machine learning": ["scikit-learn", "sklearn", "xgboost", "pytorch", "tensorflow", "keras"],
    "deep learning": ["pytorch", "tensorflow", "keras"],
    "llm": ["openai", "langchain", "llama", "gpt-4", "gpt-3.5", "groq", "hugging face transformers"],
    "data structures and algorithms": ["data structures", "algorithms", "dsa", "leetcode", "codeforces",
                                       "codechef", "hackerrank", "competitive programming"],
    "git": ["github", "gitlab", "bitbucket"],
    "rest api design": ["rest api", "restful"],
}


def _norm(skill: str) -> str:
    s = re.sub(r"\(.*?\)", " ", skill.lower())      # "Python (pandas)" -> "python"
    s = re.sub(r"\s+", " ", s).strip(" .,;:")
    return ALIASES.get(s, s)


def _variants(skill: str) -> set[str]:
    """Strings that count as this skill: itself, its spellings, and skills that imply it."""
    out: set[str] = set()
    for part in re.split(r"\s+or\s+|/(?!cd)", skill.lower()):   # "FastAPI or Django", "React/Redux"
        n = _norm(part)
        if not n:
            continue
        out.add(n)
        out |= {v for v, c in ALIASES.items() if c == n}
        out |= set(IMPLIED_BY.get(n, []))
    return out


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def _term_in(term: str, text: str) -> bool:
    # Custom boundaries instead of \b, so terms like "c++", "c#" and ".net" work.
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def skill_in_text(skill: str, text: str) -> bool:
    """True if the skill, a spelling variant, or a skill that implies it appears in text."""
    t = _normalize_text(text)
    return any(_term_in(v, t) for v in _variants(skill))


_LIST_HEADER = re.compile(
    r"^\W*(technical\s+|key\s+|core\s+)?(skills?|competencies|tools|technologies|tech\s+stack|"
    r"keywords|interests)\b\W*$", re.I)
_ANY_HEADER = re.compile(r"^[A-Z][A-Za-z &/]{2,40}:?$")   # e.g. "EXPERIENCE", "Work History"
_INLINE_LIST = re.compile(r"^\W*(technical\s+)?(skills|tools|technologies|tech\s+stack)\s*:", re.I)


def _is_keyword_list(sentence: str) -> bool:
    """Sentences like 'eager to work with Python, FastAPI, Docker, AWS, Kafka and SQL'."""
    items = [i.strip() for i in re.split(r"[,|•·;]", sentence) if i.strip()]
    if len(items) < 5:
        return False
    short = sum(len(i.split()) <= 3 for i in items)
    return short / len(items) >= 0.7


def evidence_text(cv_text: str) -> str:
    """The CV without skills lists and keyword-list sentences.

    A skill counts as evidenced only where the candidate describes work: experience,
    projects, training or prose. This stops keyword stuffing from scoring, while a
    strong CV written entirely in prose keeps all its evidence.
    """
    kept, skipping = [], False
    for line in cv_text.splitlines():
        s = line.strip()
        if len(s) <= 40 and _LIST_HEADER.match(s):
            skipping = True
            continue
        if skipping and _ANY_HEADER.match(s):
            skipping = False
        if skipping or _INLINE_LIST.match(s):
            continue
        sentences = re.split(r"(?<=[.!?])\s+", line)
        kept.append(" ".join(x for x in sentences if not _is_keyword_list(x)))
    return "\n".join(kept)


def keyword_coverage(job: JobDescription, cv_text: str, *, evidence_only: bool = True) -> dict:
    """Share of the job's skills found in the raw CV text.

    evidence_only=True (used for the score) ignores skills lists and summaries;
    evidence_only=False is the naive keyword matcher, kept as the eval baseline.
    """
    if evidence_only:
        cv_text = evidence_text(cv_text)
    req_hit = [s for s in job.required_skills if skill_in_text(s, cv_text)]
    pref_hit = [s for s in job.preferred_skills if skill_in_text(s, cv_text)]
    req_cov = len(req_hit) / len(job.required_skills) if job.required_skills else 1.0
    pref_cov = len(pref_hit) / len(job.preferred_skills) if job.preferred_skills else None
    score = req_cov * 100 if pref_cov is None else (0.75 * req_cov + 0.25 * pref_cov) * 100
    return {
        "score": round(score, 1),
        "source": "raw CV text, excluding skills lists and summaries" if evidence_only else "raw CV text",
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


# ------------------------------------------------------------ evidence checks
def _canon(s: str) -> str:
    """Lowercase, keep letters/digits/+/#, collapse everything else to single spaces."""
    return re.sub(r"[^a-z0-9+#]+", " ", s.lower()).strip()


def quote_in_text(quote: str, text: str) -> bool:
    """The quote, ignoring case, punctuation and line breaks, appears in the text.

    A quote shortened with "..." passes if every fragment appears.
    """
    fragments = [_canon(f) for f in re.split(r"\.\.\.|…", quote)]
    fragments = [f for f in fragments if f]
    if not fragments or sum(len(f) for f in fragments) < 3:
        return False
    canon_text = _canon(text)
    return all(f in canon_text for f in fragments)


def verify_evidence(evaluation: CandidateEvaluation, *texts: str) -> tuple[list, list]:
    verified, unverified = [], []
    for m in evaluation.matching_skills:
        (verified if any(quote_in_text(m.quote, t) for t in texts if t) else unverified).append(m)
    return verified, unverified


# ------------------------------------------------------------ final score
def tier(score: float) -> str:
    if score >= 80:
        return "Strong match"
    if score >= 65:
        return "Good match"
    if score >= 50:
        return "Partial match"
    return "Weak match"


def final_score(job: JobDescription, resume: Resume, evaluation: CandidateEvaluation,
                cv_text: str, redacted_text: str | None = None) -> MatchResult:
    verified, unverified = verify_evidence(evaluation, cv_text, redacted_text or "")
    kw = keyword_coverage(job, cv_text)
    exp = experience_fit(job, resume)

    req_norm = {_norm(s): s for s in job.required_skills}
    verified_req = {_norm(m.skill) for m in verified} & req_norm.keys()
    kw_req = {_norm(s) for s in kw["required_matched"]}
    # Required skills the LLM claimed with a false quote and that the raw text doesn't support either.
    hallucinated = sorted({req_norm[n] for n in ({_norm(m.skill) for m in unverified} & req_norm.keys())
                           if n not in verified_req and n not in kw_req})

    dims = evaluation.scores.model_dump()
    if hallucinated and job.required_skills:
        per_skill = 100 / len(job.required_skills)
        dims["skills"] = max(0, round(dims["skills"] - UNVERIFIED_SKILL_PENALTY * per_skill * len(hallucinated)))
    llm_score = sum(dims[k] * w for k, w in DIMENSION_WEIGHTS.items())
    rules_score = 0.6 * kw["score"] + 0.4 * exp["score"]
    score = LLM_WEIGHT * llm_score + RULES_WEIGHT * rules_score

    # Only count "missing" skills that really are in the job's required list.
    missing_required = sorted({req_norm[n] for n in {_norm(s) for s in evaluation.missing_required_skills}
                               if n in req_norm} | set(hallucinated))

    flags = []
    if not exp["meets_minimum"]:
        flags.append(f"Below minimum experience ({exp['candidate_years']} of {exp['required_years']} yrs)")
    if missing_required:
        flags.append(f"Missing {len(missing_required)} required skill(s)")
    if unverified:
        flags.append(f"{len(unverified)} claimed match(es) had a quote not found in the CV and were removed")
    if job.required_skills and len(missing_required) > len(job.required_skills) / 2:
        score = min(score, 49.0)
        flags.append("Score capped: more than half of the required skills are missing")

    score = round(max(0.0, min(100.0, score)), 1)
    return MatchResult(
        score=score,
        details={
            "name": resume.name,  # added back here; the evaluator never saw it
            "tier": tier(score),
            "recommendation": evaluation.recommendation,
            "llm_overall_percentage": evaluation.overall_percentage,
            "breakdown": {
                "llm_weighted": round(llm_score, 1),
                "rules_weighted": round(rules_score, 1),
                "dimensions": dims,
                "llm_dimensions_raw": evaluation.scores.model_dump(),
                "keyword_coverage": kw,
                "experience_fit": exp,
                "weights": {"llm": LLM_WEIGHT, "rules": RULES_WEIGHT, "dimensions": DIMENSION_WEIGHTS},
            },
            "matching": [m.model_dump() for m in verified],
            "unverified_matches": [m.model_dump() for m in unverified],
            "evidence_verified_rate": round(len(verified) / len(evaluation.matching_skills) * 100, 1)
            if evaluation.matching_skills else None,
            "missing_required": missing_required,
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
