"""Score every resume in a folder against a job description, from the command line.

Usage:
    .venv\\Scripts\\python evaluate_folder.py <resumes_folder> <job_description.txt> [-o results.csv]

Scans the folder (including subfolders) for PDF, DOCX and TXT files, prints a ranked
table, and writes a CSV and a JSON file with the full details.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

from app import llm  # noqa: E402
from app.config import settings  # noqa: E402
from app.parsers import UnsupportedFileError, read_resume  # noqa: E402
from app.pipeline import evaluate_cv_text  # noqa: E402

EXTS = {".pdf", ".docx", ".txt"}


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("job", type=Path, help="Text file containing the job description")
    ap.add_argument("-o", "--out", type=Path, default=Path("results.csv"))
    ap.add_argument("--max", type=int, default=settings.max_batch_files,
                    help="Maximum number of resumes to evaluate (protects your Groq quota)")
    args = ap.parse_args()

    files = sorted(p for p in args.folder.rglob("*") if p.suffix.lower() in EXTS)
    if len(files) > args.max:
        print(f"Found {len(files)} resumes; evaluating the first {args.max} (raise with --max).")
        files = files[: args.max]
    if not files:
        sys.exit(f"No PDF/DOCX/TXT files found in {args.folder}")
    print(f"Model: {settings.model} | {len(files)} resume(s) found\nAnalyzing job description…")
    job = await llm.parse_job(args.job.read_text(encoding="utf-8"))
    print(f"Job: {job.role} ({job.seniority}), {len(job.required_skills)} required skills\n")

    sem = asyncio.Semaphore(settings.max_concurrency)

    async def one(path: Path):
        try:
            text = read_resume(path.name, path.read_bytes())
            async with sem:
                resume, match = await evaluate_cv_text(job, text)
            print(f"  ✓ {path.name}: {match.score}")
            return {"file": path.name, "resume": resume, "match": match}
        except (UnsupportedFileError, llm.LLMError) as e:
            print(f"  ✕ {path.name}: {e}")
            return {"file": path.name, "error": str(e)}

    results = await asyncio.gather(*(one(p) for p in files))
    ok = sorted((r for r in results if "match" in r), key=lambda r: r["match"].score, reverse=True)

    print(f"\n{'#':>3}  {'Score':>5}  {'Tier':<14} {'Name':<28} File")
    for i, r in enumerate(ok, 1):
        d = r["match"].details
        print(f"{i:>3}  {r['match'].score:>5}  {d['tier']:<14} {d['name'][:28]:<28} {r['file']}")

    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rank", "name", "email", "file", "score", "tier", "recommendation",
                    "skills", "experience", "responsibilities", "education", "years",
                    "missing_required", "verdict"])
        for i, r in enumerate(ok, 1):
            d, res = r["match"].details, r["resume"]
            dm = d["breakdown"]["dimensions"]
            w.writerow([i, d["name"], res.email, r["file"], r["match"].score, d["tier"], d["recommendation"],
                        dm["skills"], dm["experience"], dm["responsibilities"], dm["education"],
                        res.total_experience_in_years, "; ".join(d["missing_required"]), d["short_final_verdict"]])
    json_path = args.out.with_suffix(".json")
    json_path.write_text(json.dumps({
        "job": job.model_dump(),
        "results": [{"file": r["file"], "resume": r["resume"].model_dump(), "match": r["match"].model_dump()} for r in ok],
        "errors": [r for r in results if "error" in r],
    }, indent=2), encoding="utf-8")
    print(f"\nSaved {args.out} and {json_path}")


if __name__ == "__main__":
    asyncio.run(main())
