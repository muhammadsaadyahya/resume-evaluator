"""Run the labelled eval set and compare the tool with a keyword-only baseline.

Usage:
    .venv\\Scripts\\python evals/run_evals.py            # run, write results, update README
    .venv\\Scripts\\python evals/run_evals.py --no-readme

This makes real Groq calls: one per job, one per CV, one per case (about 28 calls for
15 cases), spaced by REQUEST_DELAY_SECONDS.

Metrics
- Label accuracy: the score is mapped to strong/partial/weak with fixed bands from
  cases.json (set before the first run, not tuned on results), then compared with the label.
- Pairwise ranking accuracy: within each job, for every pair of CVs with different labels,
  does the better-labelled CV get the higher score? Ties count as half. Needs no bands.
- Baseline: naive keyword coverage of the job's skills anywhere in the raw CV text,
  skills lists included, with the same bands.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from datetime import date
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import llm  # noqa: E402
from app.config import settings  # noqa: E402
from app.pipeline import evaluate_cv_text  # noqa: E402
from app.scoring import keyword_coverage  # noqa: E402

EVALS = ROOT / "evals"
ORDER = {"weak": 0, "partial": 1, "strong": 2}
README_START, README_END = "<!-- EVAL_RESULTS_START -->", "<!-- EVAL_RESULTS_END -->"


def band(score: float, bands: dict) -> str:
    return "strong" if score >= bands["strong"] else "partial" if score >= bands["partial"] else "weak"


def pairwise_accuracy(rows: list[dict], key: str) -> float:
    agree = total = 0.0
    for job in {r["job"] for r in rows}:
        for a, b in combinations([r for r in rows if r["job"] == job], 2):
            if a["label"] == b["label"]:
                continue
            hi, lo = (a, b) if ORDER[a["label"]] > ORDER[b["label"]] else (b, a)
            total += 1
            agree += 1 if hi[key] > lo[key] else 0.5 if hi[key] == lo[key] else 0
    return agree / total if total else float("nan")


async def run() -> dict:
    spec = json.loads((EVALS / "cases.json").read_text(encoding="utf-8"))
    cases, bands = spec["cases"], spec["label_bands"]
    jobs, resumes, rows = {}, {}, []
    started = time.monotonic()

    for i, case in enumerate(cases, 1):
        if case["job"] not in jobs:
            print(f"Parsing job {case['job']}…")
            jobs[case["job"]] = await llm.parse_job((EVALS / "jobs" / f"{case['job']}.txt").read_text(encoding="utf-8"))
        job = jobs[case["job"]]
        cv_text = (EVALS / "cvs" / f"{case['cv']}.txt").read_text(encoding="utf-8")

        resume, match = await evaluate_cv_text(job, cv_text, resumes.get(case["cv"]))
        resumes[case["cv"]] = resume
        kw = keyword_coverage(job, cv_text, evidence_only=False)["score"]  # naive baseline
        d = match.details
        row = {
            **{k: case[k] for k in ("id", "job", "cv", "label")},
            "tool_score": match.score, "tool_pred": band(match.score, bands),
            "baseline_score": kw, "baseline_pred": band(kw, bands),
            "evidence_verified_rate": d["evidence_verified_rate"],
            "unverified_matches": len(d["unverified_matches"]),
            "recommendation": d["recommendation"],
            # Full details, so surprising scores can be diagnosed from results.json.
            "details": {k: d[k] for k in ("flags", "missing_required", "unverified_matches", "matching")}
            | {"dimensions": d["breakdown"]["dimensions"], "rules_weighted": d["breakdown"]["rules_weighted"],
               "llm_weighted": d["breakdown"]["llm_weighted"], "job_required": job.required_skills},
        }
        rows.append(row)
        print(f"[{i:>2}/{len(cases)}] {case['id']}: label={case['label']:<7} tool={match.score:>5} ({row['tool_pred']:<7}) "
              f"baseline={kw:>5} ({row['baseline_pred']})")

    def acc(key):
        return sum(r[f"{key}_pred"] == r["label"] for r in rows) / len(rows)

    rates = [r["evidence_verified_rate"] for r in rows if r["evidence_verified_rate"] is not None]
    summary = {
        "date": date.today().isoformat(), "model": settings.model, "cases": len(rows),
        "bands": bands, "seconds": round(time.monotonic() - started),
        "tool": {"label_accuracy": acc("tool"), "pairwise_accuracy": pairwise_accuracy(rows, "tool_score")},
        "baseline": {"label_accuracy": acc("baseline"), "pairwise_accuracy": pairwise_accuracy(rows, "baseline_score")},
        "mean_score_by_label": {
            lbl: {"tool": round(statistics.mean(r["tool_score"] for r in rows if r["label"] == lbl), 1),
                  "baseline": round(statistics.mean(r["baseline_score"] for r in rows if r["label"] == lbl), 1)}
            for lbl in ORDER if any(r["label"] == lbl for r in rows)},
        "evidence_verified_rate_mean": round(statistics.mean(rates), 1) if rates else None,
        "claims_removed_total": sum(r["unverified_matches"] for r in rows),
    }
    return {"summary": summary, "rows": rows}


def to_markdown(result: dict) -> str:
    s, rows = result["summary"], result["rows"]
    pct = lambda x: f"{x * 100:.0f}%"  # noqa: E731
    lines = [
        f"Run on {s['date']} with `{s['model']}`, {s['cases']} labelled cases "
        f"(bands: strong ≥ {s['bands']['strong']}, partial ≥ {s['bands']['partial']}).",
        "",
        "| Method | Label accuracy | Pairwise ranking accuracy |",
        "|---|---|---|",
        f"| This tool (LLM + rule checks) | **{pct(s['tool']['label_accuracy'])}** | **{pct(s['tool']['pairwise_accuracy'])}** |",
        f"| Keyword-only baseline | {pct(s['baseline']['label_accuracy'])} | {pct(s['baseline']['pairwise_accuracy'])} |",
        "",
        "| Label | Mean score: tool | Mean score: baseline |",
        "|---|---|---|",
        *[f"| {lbl} | {v['tool']} | {v['baseline']} |" for lbl, v in s["mean_score_by_label"].items()],
        "",
        f"Evidence check: on average {s['evidence_verified_rate_mean']}% of the LLM's skill quotes were found "
        f"word for word in the CV; {s['claims_removed_total']} claim(s) were removed across all cases.",
        "",
        "<details><summary>Per-case results</summary>",
        "",
        "| Case | Job | CV | Label | Tool | Baseline |",
        "|---|---|---|---|---|---|",
        *[f"| {r['id']} | {r['job']} | {r['cv']} | {r['label']} | {r['tool_score']} ({r['tool_pred']}"
          f"{'' if r['tool_pred'] == r['label'] else ' ✗'}) | {r['baseline_score']} ({r['baseline_pred']}"
          f"{'' if r['baseline_pred'] == r['label'] else ' ✗'}) |" for r in rows],
        "",
        "</details>",
    ]
    return "\n".join(lines)


def update_readme(md: str) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    block = f"{README_START}\n{md}\n{README_END}"
    if README_START in text:
        text = re.sub(re.escape(README_START) + r".*?" + re.escape(README_END), lambda _: block, text, flags=re.S)
    else:
        text += f"\n## Evaluation results\n\n{block}\n"
    readme.write_text(text, encoding="utf-8")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-readme", action="store_true", help="Don't update README.md")
    args = ap.parse_args()
    result = asyncio.run(run())
    (EVALS / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    md = to_markdown(result)
    (EVALS / "results.md").write_text(md + "\n", encoding="utf-8")
    if not args.no_readme:
        update_readme(md)
    print("\n" + md)


if __name__ == "__main__":
    main()
