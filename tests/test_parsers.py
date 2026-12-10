import pytest

from app.parsers import UnsupportedFileError, read_resume
from conftest import RESUMES


@pytest.mark.parametrize("path", RESUMES, ids=lambda p: p.name)
def test_sample_resumes_extract_text(path):
    text = read_resume(path.name, path.read_bytes())
    assert len(text) > 500, "too little text extracted; layout content may be missing"
    assert "@" in text, "contact email should survive extraction"
    assert "�" not in text


def test_docx_nested_tables_are_read():
    # This template keeps most of its content in nested tables.
    path = next(p for p in RESUMES if p.name.startswith("anshit"))
    assert len(read_resume(path.name, path.read_bytes())) > 1000


def test_unsupported_extension():
    with pytest.raises(UnsupportedFileError):
        read_resume("photo.png", b"\x89PNG....")


def test_empty_text_is_rejected():
    with pytest.raises(UnsupportedFileError):
        read_resume("blank.txt", b"   ")
