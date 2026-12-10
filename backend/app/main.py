"""FastAPI entry point: JSON API under /api, static frontend at /."""
from __future__ import annotations

import asyncio
import json
import time

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import llm
from .config import settings
from .parsers import UnsupportedFileError, read_resume
from .schemas import JobDescription, JobTextIn
from .scoring import final_score

app = FastAPI(title="LLM Resume Evaluator", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

_sem = asyncio.Semaphore(settings.max_concurrency)


@app.exception_handler(llm.LLMError)
async def _llm_error(_, exc: llm.LLMError):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


async def _read_upload(file: UploadFile) -> str:
    data = await file.read()
    if len(data) > settings.max_file_mb * 1024 * 1024:
        raise HTTPException(413, f"{file.filename}: file is larger than {settings.max_file_mb} MB.")
    try:
        text = read_resume(file.filename or "", data)
    except UnsupportedFileError as e:
        raise HTTPException(415, f"{file.filename}: {e}") from e
    except Exception as e:  # corrupt PDF/DOCX
        raise HTTPException(422, f"{file.filename}: could not read file ({e.__class__.__name__}).") from e
    if len(text) > settings.max_resume_chars:
        raise HTTPException(413, f"{file.filename}: resume text is unusually long; is this really a resume?")
    return text


def _parse_job_json(job_json: str) -> JobDescription:
    try:
        return JobDescription.model_validate(json.loads(job_json))
    except (json.JSONDecodeError, ValidationError) as e:
        raise HTTPException(422, f"Invalid job JSON: {e}") from e


# ---------------------------------------------------------------- routes
@app.get("/api/health")
async def health():
    return {"status": "ok", "model": settings.model, "api_key_configured": bool(settings.groq_api_key),
            "max_concurrency": settings.max_concurrency, "request_delay_seconds": settings.request_delay_seconds}


@app.post("/api/job/parse", response_model=JobDescription)
async def parse_job(body: JobTextIn):
    return await llm.parse_job(body.text)


@app.post("/api/resume/parse")
async def parse_resume(file: UploadFile = File(...)):
    text = await _read_upload(file)
    resume = await llm.parse_resume(text)
    return {"file": file.filename, "characters": len(text), "resume": resume}


@app.post("/api/evaluate")
async def evaluate(job_json: str = Form(...), file: UploadFile = File(...)):
    """Evaluate one resume against an already-parsed job. The frontend calls this once per file."""
    job = _parse_job_json(job_json)
    text = await _read_upload(file)
    started = time.perf_counter()
    async with _sem:
        resume = await llm.parse_resume(text)
        evaluation = await llm.evaluate(job, resume)
    match = final_score(job, resume, evaluation)
    return {
        "file": file.filename,
        "resume": resume,
        "match": match,
        "elapsed_seconds": round(time.perf_counter() - started, 2),
    }


@app.post("/api/evaluate/batch")
async def evaluate_batch(job_text: str = Form(...), files: list[UploadFile] = File(...)):
    """One-shot endpoint for scripts: raw job text plus several resumes, results ranked."""
    job = await llm.parse_job(job_text)

    async def one(f: UploadFile):
        try:
            text = await _read_upload(f)
            async with _sem:
                resume = await llm.parse_resume(text)
                evaluation = await llm.evaluate(job, resume)
            return {"file": f.filename, "resume": resume, "match": final_score(job, resume, evaluation)}
        except (HTTPException, llm.LLMError) as e:
            return {"file": f.filename, "error": getattr(e, "detail", None) or str(e)}

    results = await asyncio.gather(*(one(f) for f in files))
    ok = sorted((r for r in results if "match" in r), key=lambda r: r["match"].score, reverse=True)
    return {"job": job, "results": ok, "errors": [r for r in results if "error" in r]}


# ---------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=settings.frontend_dir), name="static")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(settings.frontend_dir / "index.html")
