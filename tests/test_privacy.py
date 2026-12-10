import json

from app.privacy import PII_FIELDS, redact_text, resume_for_evaluation
from app.schemas import Resume
from conftest import CV_TEXT, JOB, RESUME, RESUMES


def test_resume_json_for_evaluation_has_no_personal_fields():
    data = json.loads(resume_for_evaluation(Resume(**{**RESUME, "location": "Pune"})))
    assert not PII_FIELDS & data.keys()
    assert data["skills"]  # the useful content is still there


def test_redact_text_removes_contact_details_but_keeps_dates():
    text = CV_TEXT + "\nWorked 2019 - 2023 in Pune."
    out = redact_text(text, Resume(**{**RESUME, "location": "Pune"}))
    for secret in ["Test Candidate", "t@example.com", "98765", "linkedin.com/in", "Pune"]:
        assert secret not in out
    assert "[CANDIDATE]" in out and "[EMAIL]" in out and "[PHONE]" in out
    assert "2019 - 2023" in out and "Jan 2024 - Jun 2024" in out


def test_name_parts_only_redacted_in_header():
    resume = Resume(**{**RESUME, "name": "Maria Swift"})
    out = redact_text("Maria Swift\nmaria@x.io\n\n\n\n\nBuilt iOS apps in Swift.", resume)
    assert out.startswith("[CANDIDATE]")
    assert out.endswith("Built iOS apps in Swift.")  # the skill in the body survives


def test_evaluation_request_contains_no_personal_details(client, fake_llm):
    path = RESUMES[0]
    r = client.post("/api/evaluate", data={"job_json": json.dumps(JOB)}, files={"file": (path.name, path.read_bytes())})
    assert r.status_code == 200
    eval_call = next(c for c in fake_llm.calls if "hiring manager" in c["messages"][0]["content"])
    sent = eval_call["messages"][1]["content"]
    assert RESUME["name"] not in sent and RESUME["email"] not in sent
    assert r.json()["match"]["details"]["name"] == RESUME["name"]  # added back in the response
