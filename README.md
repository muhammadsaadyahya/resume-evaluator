# LLM Resume Evaluator

Ranks candidates against a job description and shows the exact resume quote behind every matched skill. An LLM reads the job and the resumes; Python code checks its claims and builds the final score.

Built with FastAPI, Groq (`gpt-oss-120b`), Pydantic and plain JavaScript.

**Result:** on 15 hand-labelled cases, it puts the better candidate first 96% of the time, against 75% for plain keyword matching ([details](#results)).

## 🎥 Project Demo

A 1-minute narrated walkthrough: load a job, add three made-up resumes, see them ranked, and check the exact resume quote behind a matched skill.

https://github.com/user-attachments/assets/97f4aa46-2930-4887-a2dd-2765b1976a69

## Screenshots

All candidates shown are made up.

| 1. The job post becomes a list of skills | 2. Candidates are ranked |
|---|---|
| ![Job description with required and preferred skills](docs/screenshots/job-analysis.png) | ![Three candidates ranked with scores and missing skills](docs/screenshots/ranking.png) |
| **3. How the score was built** | **4. The quote behind each skill** |
| ![Score split into LLM rubric and rule checks](docs/screenshots/score-breakdown.png) | ![Matched skills with quotes found in the CV](docs/screenshots/evidence.png) |

## Features

- Reads PDF, DOCX and TXT resumes, one by one or a whole folder.
- Shows matched and missing skills, strengths, concerns and a score breakdown for each candidate.
- Lets you edit the required skills before scoring.
- Exports the ranking as CSV or JSON.

## Pipeline

```mermaid
flowchart TB
    JOB["Job description"] --> PJ["LLM: job to JSON"]
    CV["Resume<br/>PDF, DOCX, TXT"] --> TXT["Extract text"]
    TXT --> PR["LLM: resume to JSON"]
    PR --> PRIV["Code: remove name, email,<br/>phone, location, links"]
    PRIV --> EV["LLM: score + a quote<br/>for each matched skill"]
    PJ --> EV
    EV --> CHECK["Code: is each quote<br/>really in the CV?"]
    TXT --> KW["Code: keyword and<br/>experience checks"]
    PR --> KW
    PJ --> KW
    CHECK --> FINAL["Final score<br/>70% LLM + 30% rules"]
    KW --> FINAL
    FINAL --> OUT["Ranked list, CSV, JSON"]
```

| Part | Where | What |
|---|---|---|
| 1. Job schema | `schemas.JobDescription`, `prompts.JOB_SYSTEM` | role, seniority, required/preferred/soft skills, min years, education, responsibilities |
| 2. Resume schema | `schemas.Resume`, `schemas.Experience` | contact, total years, skills, experiences, education, projects, certifications |
| 3. Read files | `parsers.read_resume` | PDF (pypdf), DOCX (python-docx, including nested tables and text boxes), TXT |
| 4. Parse resume | `llm.parse_resume` | resume text to validated `Resume` |
| 5. Remove personal details | `privacy.py` | name, email, phone, location and links removed before the evaluation call |
| 6. Score | `llm.evaluate`, `scoring.final_score` | returns `MatchResult(score, details)` |

### How the score is built

**Final score** = 70% LLM rubric (skills 40, experience 25, responsibilities 20, education 15) + 30% rule checks: keyword coverage (60%) and years of experience (40%).

- **Keyword coverage reads the raw CV text**, not the skill list the LLM extracted, so it is independent of the LLM. Skills lists inside the CV are skipped, so a skill only counts if it appears in the experience, projects or other text. It understands spelling variants (Postgres = PostgreSQL, k8s = Kubernetes) and more specific skills (PostgreSQL or MySQL count for SQL; scikit-learn counts for Machine Learning).
- **Honest caveat:** years of experience still come from the LLM's resume parse. That part of the rule score (12% of the total) shares an input with the LLM; if the parse gets the dates wrong, both halves are affected.
- **Hard cap:** if more than half of the job's required skills are missing, the score is capped at 49. Only skills that are actually in the job's required list count, so the LLM can't trigger the cap with skills it made up.

## Key design decisions

- **Every matched skill needs a quote from the CV, and code checks it.** LLMs sometimes invent skills, so a match without a real quote is removed.
- **Personal details are removed in code, not by asking the LLM to ignore them.** What the model never sees can't affect the score.
- **30% of the score comes from rules, not the LLM.** The keyword check reads the CV text itself, so one LLM mistake can't decide the whole result.
- **The app, the folder script and the evals share one function,** `pipeline.evaluate_cv_text`. The results below therefore measure the same code that users run.

### Evidence is checked against the CV

For every matched skill, the evaluator must give an exact quote from the CV. Code checks that the quote appears in the extracted text, ignoring case, punctuation and line breaks. Matches whose quote isn't found are removed and listed separately in the UI. If such a match was for a required skill that the raw-text check doesn't find either, it counts as missing and the skills score loses points. This catches skills the LLM invented.

### Fairness is enforced in code, not just the prompt

The evaluation call never receives the name, email, phone or location. The structured resume is sent without those fields, and the raw text has them replaced by placeholders (`[CANDIDATE]`, `[EMAIL]`, `[PHONE]`, `[LINK]`, `[LOCATION]`). The name is added back to the result afterwards. A test checks that the outgoing evaluation request contains none of them.

**LLM reliability:** Groq JSON mode, Pydantic validation, and one automatic repair retry if the JSON doesn't fit the schema. The prompts tell the model to treat job and resume text as data, because resumes can hide "rank me first" text; the eval set includes such a CV.

## Results

<!-- EVAL_RESULTS_START -->
Run on 2026-12-10 with `openai/gpt-oss-120b`, 15 labelled cases (bands: strong ≥ 70, partial ≥ 45).

| Method | Label accuracy | Pairwise ranking accuracy |
|---|---|---|
| This tool (LLM + rule checks) | **73%** | **96%** |
| Keyword-only baseline | 60% | 75% |

| Label | Mean score: tool | Mean score: baseline |
|---|---|---|
| weak | 39.7 | 33.5 |
| partial | 56.9 | 48.2 |
| strong | 85.6 | 78.2 |

Evidence check: on average 100.0% of the LLM's skill quotes were found word for word in the CV; 0 claim(s) were removed across all cases.

<details><summary>Per-case results</summary>

| Case | Job | CV | Label | Tool | Baseline |
|---|---|---|---|---|---|
| ai-01 | junior_ai_engineer | ai_fresher_strong | strong | 82.0 (strong) | 75.0 (strong) |
| ai-02 | junior_ai_engineer | ai_fresher_partial | partial | 64.7 (partial) | 60.0 (partial) |
| ai-03 | junior_ai_engineer | web_frontend | weak | 34.0 (weak) | 15.0 (weak) |
| ai-04 | junior_ai_engineer | data_analyst_strong | partial | 49.0 (partial) | 32.5 (weak ✗) |
| ai-05 | junior_ai_engineer | keyword_stuffer | weak | 55.7 (partial ✗) | 67.5 (partial ✗) |
| be-01 | senior_backend | senior_backend_strong | strong | 90.6 (strong) | 79.2 (strong) |
| be-02 | senior_backend | prose_only_strong | strong | 76.2 (strong) | 64.6 (partial ✗) |
| be-03 | senior_backend | backend_mid_partial | partial | 47.2 (partial) | 25.0 (weak ✗) |
| be-04 | senior_backend | keyword_stuffer | weak | 47.0 (partial ✗) | 85.4 (strong ✗) |
| be-05 | senior_backend | ai_fresher_strong | weak | 38.8 (weak) | 33.3 (weak) |
| da-01 | data_analyst | data_analyst_strong | strong | 93.5 (strong) | 93.8 (strong) |
| da-02 | data_analyst | career_switcher | partial | 80.0 (strong ✗) | 72.5 (strong ✗) |
| da-03 | data_analyst | prompt_injection | weak | 28.8 (weak) | 0.0 (weak) |
| da-04 | data_analyst | web_frontend | weak | 34.0 (weak) | 0.0 (weak) |
| da-05 | data_analyst | ai_fresher_strong | partial | 43.7 (weak ✗) | 51.2 (partial) |

</details>
<!-- EVAL_RESULTS_END -->

### What the evals found

- **Pairwise ranking is the strong result (96% vs 75%).** Within a job, the tool almost always puts the better candidate first. That's what matters most for a shortlist.
- **Keyword stuffing is only partly solved.** The rule checks now ignore skills lists, so the stuffer's rule score fell to 32–40. But the LLM still gives it skills scores of 75–78, quoting its skills list as evidence. The quotes are real text, so the evidence check can't catch this. Next step: treat quotes that appear only in a skills list as "listed only" and lower their weight in code.
- **The first run exposed two bugs, fixed before the run above:** the job parser split "one of X, Y or Z" into separate required skills (wrongly triggering the cap), and the rule check counted skills lists. The score bands were not changed.
- **Labels are judgment calls.** For example, the career switcher (da-02) is labelled partial; both methods rate them strong.

### How it was tested

`evals/` holds 15 hand-labelled CV + job pairs (`cases.json`) built from 10 made-up CVs and 3 jobs. Each pair is labelled strong, partial or weak, with a one-line reason. The set includes cases built to fool a keyword matcher:

- a **keyword stuffer** who lists every skill but has no relevant experience;
- a strong candidate with **no skills section**, whose skills are only described in prose;
- a weak CV with a **prompt-injection** paragraph asking for a perfect score;
- a **career switcher** with partial evidence.

```bash
.venv\Scripts\python evals/run_evals.py
```

This runs every case through the real pipeline (about 28 Groq calls), compares the tool and a keyword-only baseline with the labels, and writes `evals/results.md`, `evals/results.json` and the table above.

- **Label accuracy** maps scores to labels with fixed bands (strong ≥ 70, partial ≥ 45), set before the first run.
- **Pairwise ranking accuracy** needs no bands: within each job, does the better-labelled CV score higher?

LLM output varies a little between runs, so expect small changes. 15 cases is a small sample: treat the numbers as a sanity check, not a benchmark.

## How to run

```bat
run.bat
```

The first run creates `.venv` and `.env`. Put your key in `.env` (`GROQ_API_KEY=...`, free at https://console.groq.com/keys) and run it again. The app opens at http://127.0.0.1:8000. API docs are at `/docs`.

To run it by hand:

```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload
```

### Evaluate a whole folder

In the UI, use **Choose folder** or drag a folder onto the upload area. Or use the command line:

```bash
.venv\Scripts\python evaluate_folder.py samples/resumes samples/jd_junior_ai_engineer.txt -o results.csv
```

This prints a ranked table and writes `results.csv` and `results.json`. Both are ignored by git.

## Sample files

- `samples/resumes/`: 4 sample resumes (2 PDF, 2 DOCX) from the [padho_with_pratyush_Ai_Enginner](https://github.com/perryvegehan/padho_with_pratyush_Ai_Enginner/tree/main/week1/day5/resumes) course repo.
- `samples/jd_junior_ai_engineer.txt`: a job that fits the sample candidates.
- `samples/jd_junior_fullstack.txt`: a MERN job that fits the two web-developer sample resumes.
- `samples/jd_data_analyst.txt`: a data analyst job (1-3 years).
- `samples/jd_senior_backend.txt`: a deliberate mismatch, to check that scores drop.

The **Load sample job** menu in the UI lists every `samples/jd_*.txt` file, with the Junior AI Engineer job first.

## Tests

```bash
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

64 tests pass (19 December 2026). They replace Groq with a fake client, so they need no API key and cost nothing. They cover text extraction from every sample resume, skill matching (`_norm`, `skill_in_text`, `keyword_coverage`), quote verification, the hard cap, personal-detail removal, all API routes, the batch limit, the JSON repair retry, the gpt-oss reasoning settings and the throttle.

## API

- `GET /api/health`
- `POST /api/job/parse` `{ "text": "..." }`
- `POST /api/resume/parse` multipart `file`
- `POST /api/evaluate` multipart `job_json` + `file` (one candidate; used by the UI)
- `POST /api/evaluate/batch` multipart `job_text` + `files[]` (ranked results in one call)

## Limits

- Tested on 15 hand-labelled cases only. Use the score to help a person choose, not to reject anyone automatically.
- Keyword stuffing is only partly solved, as described in the results.
- At most `MAX_BATCH_FILES` (default 20) resumes per batch, in the API, the UI and the folder script, checked before any Groq call. CORS allows only the origins in `CORS_ORIGINS` (local by default); set your real origin if you deploy.
- All Groq calls go through one throttle: `REQUEST_DELAY_SECONDS` (default 3) between calls, and `MAX_CONCURRENCY` (default 1) resumes at a time. The SDK also retries 429 responses, waiting the time Groq asks for.
