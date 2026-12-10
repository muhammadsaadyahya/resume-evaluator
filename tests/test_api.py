import asyncio
import json
import time

from conftest import JOB, RESUMES


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["api_key_configured"] is True


def test_frontend_is_served(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_parse_job(client):
    r = client.post("/api/job/parse", json={"text": "We are hiring a junior AI engineer with Python and SQL."})
    assert r.status_code == 200 and r.json()["role"] == JOB["role"]


def test_evaluate_each_sample_resume(client):
    for path in RESUMES:
        r = client.post("/api/evaluate", data={"job_json": json.dumps(JOB)},
                        files={"file": (path.name, path.read_bytes())})
        assert r.status_code == 200, r.text
        match = r.json()["match"]
        assert 0 <= match["score"] <= 100 and match["details"]["tier"]


def test_invalid_json_triggers_one_repair(client, fake_llm):
    fake_llm.broken_first_resume = True
    path = RESUMES[0]
    r = client.post("/api/evaluate", data={"job_json": json.dumps(JOB)}, files={"file": (path.name, path.read_bytes())})
    assert r.status_code == 200
    resume_calls = [c for c in fake_llm.calls if "resume parser" in c["messages"][0]["content"]]
    assert len(resume_calls) == 2
    assert "not valid" in resume_calls[1]["messages"][-1]["content"]


def test_unsupported_file_rejected(client):
    r = client.post("/api/evaluate", data={"job_json": json.dumps(JOB)}, files={"file": ("a.png", b"123")})
    assert r.status_code == 415


def test_bad_job_json_rejected(client):
    r = client.post("/api/evaluate", data={"job_json": "{not json"}, files={"file": ("a.txt", b"x" * 100)})
    assert r.status_code == 422


def test_batch_ranks_and_reports_errors(client):
    files = [("files", (p.name, p.read_bytes())) for p in RESUMES] + [("files", ("bad.exe", b"x"))]
    body = client.post("/api/evaluate/batch", data={"job_text": "Junior AI engineer, Python, SQL, Git."}, files=files).json()
    assert len(body["results"]) == len(RESUMES)
    scores = [r["match"]["score"] for r in body["results"]]
    assert scores == sorted(scores, reverse=True)
    assert body["errors"][0]["file"] == "bad.exe"


def test_reasoning_settings_sent_for_gpt_oss(client, fake_llm, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(type(settings), "model", "openai/gpt-oss-120b")
    client.post("/api/job/parse", json={"text": "We are hiring a junior AI engineer with Python and SQL."})
    call = fake_llm.calls[-1]
    assert call["reasoning_effort"] == "low" and call["include_reasoning"] is False
    assert call["response_format"] == {"type": "json_object"}


def test_throttle_spaces_calls(fake_llm, monkeypatch):
    from app import llm
    from app.config import settings
    from app.schemas import JobDescription

    monkeypatch.setattr(type(settings), "request_delay_seconds", 0.3)
    monkeypatch.setattr(llm, "_last_call", 0.0)

    async def run():
        start = time.monotonic()
        await asyncio.gather(*(llm.structured(llm.prompts.JOB_SYSTEM, "x", JobDescription) for _ in range(3)))
        return time.monotonic() - start

    fake_llm.calls.clear()
    assert asyncio.run(run()) >= 0.55  # 3 calls => at least 2 gaps of 0.3s


def test_batch_rejects_too_many_files_before_calling_groq(client, fake_llm, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(type(settings), "max_batch_files", 2)
    files = [("files", (f"cv{i}.txt", b"resume text " * 20)) for i in range(3)]
    r = client.post("/api/evaluate/batch", data={"job_text": "Junior AI engineer, Python, SQL, Git."}, files=files)
    assert r.status_code == 413
    assert fake_llm.calls == []  # no quota used


def test_cors_is_not_wildcard(client):
    r = client.options("/api/health", headers={"Origin": "https://evil.example",
                                                "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") != "*"


def test_samples_put_the_fresher_job_first(client):
    samples = client.get("/api/samples").json()
    assert samples[0]["id"] == "jd_junior_ai_engineer"
    assert {s["id"] for s in samples} >= {"jd_junior_ai_engineer", "jd_junior_fullstack", "jd_data_analyst", "jd_senior_backend"}
    assert all(s["title"] and len(s["text"]) > 100 for s in samples)
