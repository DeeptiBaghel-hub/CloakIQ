"""Turn an uploaded file (.pdf, .docx, .md, .txt) into plain text, defensively.

Files are untrusted input, so: the real file type is checked (not just the name), sizes and page counts are capped,
a DOCX is checked for zip bombs before it is opened, password-protected PDFs are refused, and a file that yields no
text (for example a scanned PDF, which would need OCR) is refused with a clear reason instead of becoming an
empty, silently unsearchable document. Only the extracted text is kept; the original file is never stored.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePath

MAX_TEXT_CHARS = 1_000_000          # the most text one document may hold (also the upload API's limit)
MAX_TEXT_FILE_BYTES = 1_000_000     # .md / .txt
MAX_BINARY_FILE_BYTES = 10_000_000  # .pdf / .docx
MAX_PDF_PAGES = 300
MAX_DOCX_UNCOMPRESSED_BYTES = 60_000_000  # guards against zip bombs
MAX_DOCX_ENTRIES = 2_000


class ExtractionError(ValueError):
    """A problem with the file itself that the uploader can fix. The message is safe to show to them."""


@dataclass(frozen=True)
class Extracted:
    text: str
    kind: str            # "pdf" | "docx" | "text"
    pages: int | None    # PDF page count (None for other kinds)
    title: str           # a suggested title taken from the file name

    @property
    def words(self) -> int:
        return len(self.text.split())


def suggest_title(filename: str) -> str:
    stem = PurePath(filename.replace("\\", "/")).stem
    title = re.sub(r"[\s_:\-]+", " ", stem)  # spaces, underscores, hyphens, colons and newlines all become one space
    return title.strip()[:120] or "Untitled document"


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)  # control characters (keeps \n and \t)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_pdf(data: bytes) -> tuple[str, int]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if not data.lstrip()[:5] == b"%PDF-":
        raise ExtractionError("That file is not a real PDF (its contents do not look like one).")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractionError("This PDF is password-protected. Remove the password and upload it again.")
        pages = len(reader.pages)
        if pages > MAX_PDF_PAGES:
            raise ExtractionError(f"This PDF has {pages} pages; the limit is {MAX_PDF_PAGES}. Split it into parts.")
        parts = [(page.extract_text() or "") for page in reader.pages]
    except ExtractionError:
        raise
    except (PyPdfError, ValueError, KeyError, OSError, RecursionError) as exc:
        raise ExtractionError("Could not read this PDF. It may be damaged; try re-exporting it.") from exc
    return "\n\n".join(parts), pages


def _extract_docx(data: bytes) -> str:
    if data[:4] != b"PK\x03\x04":
        raise ExtractionError("That file is not a real Word (.docx) document.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_DOCX_ENTRIES or sum(e.file_size for e in entries) > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ExtractionError("This Word file expands to an unreasonable size, so it was not opened.")
            if "word/document.xml" not in archive.namelist():
                raise ExtractionError("That file is not a Word (.docx) document. Older .doc files are not supported.")
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = Document(io.BytesIO(data))
        lines: list[str] = []
        for child in document.element.body.iterchildren():  # paragraphs and tables, in reading order
            if child.tag.endswith("}p"):
                paragraph = Paragraph(child, document)
                text = paragraph.text.strip()
                if not text:
                    continue
                style = (paragraph.style.name or "") if paragraph.style is not None else ""
                if style.startswith("Heading") or style == "Title":
                    text = f"# {text}"
                elif style.startswith("List"):
                    text = f"- {text}"
                lines.append(text)
            elif child.tag.endswith("}tbl"):
                for row in Table(child, document).rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        value = " ".join(cell.text.split())
                        if value and (not cells or cells[-1] != value):  # merged cells repeat their text
                            cells.append(value)
                    if cells:
                        lines.append(" | ".join(cells))
        return "\n\n".join(lines)
    except ExtractionError:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, RecursionError) as exc:
        raise ExtractionError("Could not read this Word file. It may be damaged or password-protected.") from exc
    except Exception as exc:  # python-docx / lxml raise assorted errors on malformed XML
        raise ExtractionError("Could not read this Word file. It may be damaged.") from exc


def extract_text(filename: str, data: bytes) -> Extracted:
    extension = PurePath(filename.replace("\\", "/")).suffix.lower()
    title = suggest_title(filename)
    pages = None

    if extension in {".md", ".txt"}:
        if len(data) > MAX_TEXT_FILE_BYTES:
            raise ExtractionError(f"Text files must be {MAX_TEXT_FILE_BYTES // 1_000_000} MB or smaller.")
        try:
            text, kind = data.decode("utf-8-sig"), "text"
        except UnicodeDecodeError as exc:
            raise ExtractionError("That text file is not UTF-8. Save it as UTF-8 and try again.") from exc
    elif extension in {".pdf", ".docx"}:
        if len(data) > MAX_BINARY_FILE_BYTES:
            raise ExtractionError(f"Files must be {MAX_BINARY_FILE_BYTES // 1_000_000} MB or smaller.")
        if extension == ".pdf":
            text, pages = _extract_pdf(data)
            kind = "pdf"
        else:
            text, kind = _extract_docx(data), "docx"
    else:
        raise ExtractionError("Supported files are PDF (.pdf), Word (.docx), Markdown (.md) and text (.txt).")

    text = _clean(text)
    if not text:
        hint = " It may be a scanned document (images of text); OCR is not supported." if kind == "pdf" else ""
        raise ExtractionError(f"No text could be extracted from this file.{hint}")
    if len(text) > MAX_TEXT_CHARS:
        raise ExtractionError(
            f"This document has {len(text):,} characters of text; the limit is {MAX_TEXT_CHARS:,}. Split it into parts."
        )
    return Extracted(text=text, kind=kind, pages=pages, title=title)
