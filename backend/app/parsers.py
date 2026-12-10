"""Part 3: turn uploaded resume files into plain text."""
from __future__ import annotations

import io
import re

from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader


class UnsupportedFileError(ValueError):
    pass


def read_pdf(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _paragraphs_text(root) -> list[str]:
    """Text of every paragraph under an XML element, in document order.

    Walking the raw XML (instead of doc.paragraphs / doc.tables) also reaches nested
    tables and text boxes, which many resume templates use for their layout.
    """
    out = []
    for p in root.iter(qn("w:p")):
        # Text boxes are stored twice (modern + legacy VML fallback); read only the modern copy.
        if any(a.tag == _FALLBACK for a in p.iterancestors()):
            continue
        text = "".join(t.text or "" for t in p.iter(qn("w:t"))).strip()
        if text:
            out.append(text)
    return out


def read_docx(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    parts: list[str] = []
    for section in doc.sections:  # contact details often live in the header
        parts += _paragraphs_text(section.header._element)
    parts += _paragraphs_text(doc.element.body)
    for section in doc.sections:
        parts += _paragraphs_text(section.footer._element)
    return "\n".join(dict.fromkeys(parts))  # drop exact repeats (e.g. same header on each section)


def _clean(text: str) -> str:
    text = text.replace("\x00", "").replace("�", "")  # icon-font glyphs extract as U+FFFD
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def read_resume(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        text = read_pdf(data)
    elif name.endswith(".docx"):
        text = read_docx(data)
    elif name.endswith(".txt") or name.endswith(".md"):
        text = data.decode("utf-8", errors="ignore")
    else:
        raise UnsupportedFileError("Only PDF, DOCX and TXT resumes are supported.")
    text = _clean(text)
    if len(text) < 50:
        raise UnsupportedFileError(
            "Could not extract text. The file may be a scanned image; export it as a text-based PDF."
        )
    return text
