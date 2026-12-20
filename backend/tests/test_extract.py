"""Uploaded PDF / Word / text files: extraction works, and hostile or useless files are refused with a clear reason."""
import pytest

from app.extract import MAX_PDF_PAGES, ExtractionError, extract_text, suggest_title
from tests.files import blank_pdf, encrypted_pdf, make_docx, make_pdf, zip_bomb_docx


def test_pdf_text_is_extracted_page_by_page():
    result = extract_text("Student Handbook.pdf", make_pdf(["Attendance must be 75 percent.", "Exams start in May."]))
    assert result.kind == "pdf" and result.pages == 2
    assert "Attendance must be 75 percent." in result.text and "Exams start in May." in result.text
    assert result.title == "Student Handbook" and result.words >= 8


def test_docx_headings_paragraphs_and_tables_are_extracted_in_order():
    data = make_docx(headings=["Leave Policy"], paragraphs=["Casual leave is 12 days."],
                     table=[["Type", "Days"], ["Sick", "10"]])
    result = extract_text("leave_policy.docx", data)
    assert result.kind == "docx" and result.pages is None
    lines = result.text.split("\n\n")
    assert lines[0] == "# Leave Policy" and lines[1] == "Casual leave is 12 days."
    assert "Type | Days" in lines and "Sick | 10" in lines


@pytest.mark.parametrize("name,raw", [("notes.txt", b"plain text here"), ("notes.md", b"# Title\n\nbody text")])
def test_text_and_markdown_still_work(name, raw):
    assert extract_text(name, raw).kind == "text"


def test_a_byte_order_mark_is_dropped():
    assert extract_text("a.txt", b"\xef\xbb\xbfhello").text == "hello"


def test_titles_come_from_the_file_name_without_characters_the_server_rejects():
    assert suggest_title("C:\\docs\\Hostel_Rules: 2026-final.pdf") == "Hostel Rules 2026 final"
    assert suggest_title("../../etc/passwd.txt") == "passwd"
    assert suggest_title("---.pdf") == "Untitled document"
    assert len(suggest_title("a" * 500 + ".pdf")) == 120


@pytest.mark.parametrize("name,raw,message", [
    ("notes.txt", b"\xff\xfe\x00bad", "not UTF-8"),
    ("fake.pdf", b"MZ\x90\x00 definitely not a pdf", "not a real PDF"),
    ("fake.docx", b"%PDF-1.4 actually a pdf", "not a real Word"),
    ("fake.docx", b"PK\x03\x04 but not a zip at all", "Could not read"),
    ("run.exe", b"MZ", "Supported files"),
    ("noextension", b"text", "Supported files"),
    ("old.doc", b"\xd0\xcf\x11\xe0", "Supported files"),
    ("empty.txt", b"   \n  ", "No text could be extracted"),
])
def test_wrong_or_damaged_files_are_refused_with_a_reason(name, raw, message):
    with pytest.raises(ExtractionError, match=message):
        extract_text(name, raw)


def test_a_zip_file_that_is_not_a_word_document_is_refused():
    import io, zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hello.txt", "hi")
    with pytest.raises(ExtractionError, match="not a Word"):
        extract_text("sneaky.docx", buffer.getvalue())


def test_a_zip_bomb_is_refused_before_it_is_opened():
    bomb = zip_bomb_docx()
    assert len(bomb) < 1_000_000  # tiny on disk...
    with pytest.raises(ExtractionError, match="unreasonable size"):
        extract_text("bomb.docx", bomb)  # ...but never expanded


def test_scanned_pdfs_are_refused_not_silently_indexed_as_empty():
    with pytest.raises(ExtractionError, match="scanned"):
        extract_text("scan.pdf", blank_pdf())


def test_password_protected_pdfs_are_refused():
    with pytest.raises(ExtractionError, match="password"):
        extract_text("locked.pdf", encrypted_pdf())


def test_pdfs_with_too_many_pages_are_refused():
    with pytest.raises(ExtractionError, match="pages"):
        extract_text("huge.pdf", blank_pdf(MAX_PDF_PAGES + 1))


def test_size_limits_apply_per_kind():
    with pytest.raises(ExtractionError, match="1 MB"):
        extract_text("big.txt", b"a" * 1_000_001)
    with pytest.raises(ExtractionError, match="10 MB"):
        extract_text("big.pdf", b"%PDF-" + b"a" * 10_000_001)
    # a small file can still hold a lot of text once unpacked: the text itself is capped too
    with pytest.raises(ExtractionError, match="limit is 1,000,000"):
        extract_text("long.docx", make_docx(paragraphs=["a" * 600_000, "b" * 600_000]))


def test_control_characters_are_stripped():
    assert extract_text("a.txt", b"fine\x00 text\x07 here\n\n\n\n\nnext").text == "fine text here\n\nnext"


def test_convert_writes_documents_ingestion_accepts_and_will_not_overwrite(tmp_path):
    from app.convert import convert
    from app.ingest import load_documents

    source = tmp_path / "Staff Pay Scales.docx"
    source.write_bytes(make_docx(paragraphs=["The head of the department earns 180000 per month."]))
    out = tmp_path / "docs"
    path = convert(source, out, "acme", "hr", ["hr"], None)
    assert path == out / "acme" / "staff-pay-scales.md"
    chunk = load_documents(out)[0]
    assert chunk.metadata["title"] == "Staff Pay Scales" and chunk.metadata["tenant"] == "acme"
    assert chunk.metadata["department"] == "hr" and chunk.metadata["role_hr"] is True and "180000" in chunk.page_content
    with pytest.raises(FileExistsError):
        convert(source, out, "acme", "hr", ["hr"], None)
    assert convert(source, out, "acme", "hr", [], "Pay: scales", force=True).name == "pay-scales.md"  # colon removed
    with pytest.raises(ValueError, match="no effect"):
        convert(source, out, "acme", "finance", ["employee"], "x")  # an employee cannot read finance anyway
