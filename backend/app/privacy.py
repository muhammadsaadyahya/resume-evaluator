"""Remove personal details before the evaluation step.

The evaluator prompt says to ignore names and contact details. This module enforces
it in code: the evaluation call only ever sees the resume without those fields, and
the raw CV text with them replaced by placeholders. The name is added back afterwards.
"""
from __future__ import annotations

import re

from .schemas import Resume

PII_FIELDS = {"name", "email", "phone", "location"}

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin|github)\.com/\S+", re.I)
# Phone-like runs: digits with spaces, dots, dashes, brackets or a leading +.
_PHONE_CANDIDATE = re.compile(r"\+?\(?\d[\d\s().-]{7,}\d")
_HEADER_LINES = 5


def _redact_phones(text: str) -> str:
    # Need 10+ digits, so date ranges like "2019 - 2023" (8 digits) are left alone.
    return _PHONE_CANDIDATE.sub(
        lambda m: "[PHONE]" if sum(c.isdigit() for c in m.group()) >= 10 else m.group(), text)


def _replace_word(text: str, word: str, placeholder: str) -> str:
    return re.sub(rf"(?<![\w]){re.escape(word)}(?![\w])", placeholder, text, flags=re.I)


def redact_text(text: str, resume: Resume) -> str:
    out = _EMAIL.sub("[EMAIL]", text)
    out = _URL.sub("[LINK]", out)
    out = _redact_phones(out)
    if resume.location:
        out = _replace_word(out, resume.location, "[LOCATION]")
    name = (resume.name or "").strip()
    if name and name.lower() != "unknown":
        out = _replace_word(out, name, "[CANDIDATE]")
        # Single name parts ("Priya", "SHARMA") are replaced only in the header lines, so a
        # surname that is also a skill or tool (e.g. "Swift") isn't removed from the body.
        lines = out.split("\n")
        for i in range(min(_HEADER_LINES, len(lines))):
            for part in name.split():
                if len(part) >= 3:
                    lines[i] = _replace_word(lines[i], part, "[CANDIDATE]")
        out = "\n".join(lines)
    return out


def resume_for_evaluation(resume: Resume) -> str:
    """Resume JSON without name, email, phone and location."""
    return resume.model_dump_json(exclude=PII_FIELDS, indent=1)
