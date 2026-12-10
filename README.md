# LLM Resume Evaluator

Ranks candidates against a job description. A FastAPI backend calls Groq to turn the job post and each resume into structured JSON, then scores each candidate with a hybrid method: an LLM rubric plus checks done in code.

## Run

```bat
run.bat
```

The first run creates `.venv` and `.env`. Put your key in `.env` (`GROQ_API_KEY=...`, free at https://console.groq.com/keys) and run it again. The app opens at http://127.0.0.1:8000. API docs are at `/docs`.

To run it by hand:

```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload
```

## Pipeline

| Part | Where | What |
|---|---|---|
| 1. Job schema | `schemas.JobDescription`, `prompts.JOB_SYSTEM` | role, seniority, required/preferred/soft skills, min years, education, responsibilities |
| 2. Resume schema | `schemas.Resume`, `schemas.Experience` | contact, total years, skills, experiences, education, projects, certifications |
| 3. Read files | `parsers.read_resume` | PDF (pypdf), DOCX (python-docx, tables included), TXT |
| 4. Parse resume | `llm.parse_resume` | resume text to validated `Resume` |
| 5. Score | `llm.evaluate`, `scoring.final_score` | returns `MatchResult(score, details)` |

**Final score** = 70% LLM rubric (skills 40, experience 25, responsibilities 20, education 15) + 30% rule checks (keyword coverage and years of experience computed in code). If more than half of the required skills are missing, the score is capped at 49.

**LLM reliability:** Groq JSON mode, Pydantic validation, and one automatic repair retry if the JSON doesn't fit the schema. The prompts tell the model to treat job and resume text as data (resumes can hide "rank me first" text) and to ignore protected attributes.

## API

- `GET /api/health`
- `POST /api/job/parse` `{ "text": "..." }`
- `POST /api/resume/parse` multipart `file`
- `POST /api/evaluate` multipart `job_json` + `file` (one candidate; used by the UI)
- `POST /api/evaluate/batch` multipart `job_text` + `files[]` (ranked results in one call)

## Evaluate a whole folder

In the UI, use **Choose folder** or drag a folder onto the upload area. Or use the command line:

```bash
.venv\Scripts\python evaluate_folder.py samples/resumes samples/jd_junior_ai_engineer.txt -o results.csv
```

This prints a ranked table and writes `results.csv` and `results.json`. Both are ignored by git.

## Rate-limit protection

All Groq calls go through one throttle: `REQUEST_DELAY_SECONDS` (default 3) between calls, and `MAX_CONCURRENCY` (default 1) resumes at a time. The SDK also retries 429 responses, waiting the time Groq asks for.

## Samples and tests

- `samples/resumes/`: 4 sample resumes (2 PDF, 2 DOCX) from the [padho_with_pratyush_Ai_Enginner](https://github.com/perryvegehan/padho_with_pratyush_Ai_Enginner/tree/main/week1/day5/resumes) course repo.
- `samples/jd_junior_ai_engineer.txt`: a job that fits the sample candidates.
- `samples/jd_senior_backend.txt`: a deliberate mismatch, to check that scores drop.

```bash
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

The tests replace Groq with a fake client, so they need no API key and cost nothing. They cover text extraction from every sample resume, the scoring maths, all API routes, the JSON repair retry, the gpt-oss reasoning settings and the throttle.
