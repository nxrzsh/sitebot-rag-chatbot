"""Turns an uploaded document into plain text, page by page.

Everything that goes wrong here is an ExtractionError whose message is written for the person who
uploaded the file, so it can be shown as it is. Nothing is ever executed or rendered: PDFs are read
for their text layer only, DOCX is read through python-docx after a size check on the unpacked
contents, and text files are decoded strictly as UTF-8.
"""
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

import pdfplumber
from docx import Document as WordDocument
from docx.table import Table

MAX_PDF_PAGES = 300
MAX_TEXT_CHARS = 2_000_000
MAX_DOCX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_DOCX_MEMBERS = 2000

EXTENSIONS = {"pdf": "pdf", "docx": "docx", "md": "md", "markdown": "md", "txt": "txt"}


class ExtractionError(Exception):
    """The file cannot be used. str(error) is safe to show to the uploader."""


@dataclass(frozen=True)
class Page:
    number: int | None  # None for formats that have no pages
    text: str


def detect_format(file_name: str, data: bytes) -> str:
    """Names the format ("pdf", "docx", "md", "txt") and checks the content really is that."""
    if not data:
        raise ExtractionError("The file is empty.")
    extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if extension == "doc":
        raise ExtractionError("Old Word files (.doc) are not supported. Save it as .docx and upload it again.")
    file_format = EXTENSIONS.get(extension)
    if file_format is None:
        raise ExtractionError("Upload a PDF, a Word document (.docx), a Markdown file (.md) or a text file (.txt).")
    if file_format == "pdf" and b"%PDF-" not in data[:1024]:
        raise ExtractionError("This file does not look like a PDF.")
    if file_format == "docx" and not _looks_like_docx(data):
        raise ExtractionError("This file does not look like a Word (.docx) document.")
    if file_format in ("md", "txt") and b"\x00" in data:
        raise ExtractionError("This file does not look like a text file.")
    return file_format


def _looks_like_docx(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return "word/document.xml" in archive.namelist()
    except zipfile.BadZipFile:
        return False


def extract_pages(file_format: str, data: bytes) -> list[Page]:
    if file_format == "pdf":
        pages = _pdf_pages(data)
    elif file_format == "docx":
        pages = _docx_pages(data)
    elif file_format in ("md", "txt"):
        pages = _text_pages(data)
    else:
        raise ExtractionError("This file type is not supported.")
    if sum(len(p.text) for p in pages) > MAX_TEXT_CHARS:
        raise ExtractionError(f"The text is too long to search (the limit is {MAX_TEXT_CHARS:,} characters).")
    return pages


def _pdf_pages(data: bytes) -> list[Page]:
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > MAX_PDF_PAGES:
                raise ExtractionError(f"The PDF has more than {MAX_PDF_PAGES} pages. Split it into smaller documents.")
            pages = []
            for number, page in enumerate(pdf.pages, start=1):
                text = _clean(page.extract_text() or "")
                if text:
                    pages.append(Page(number, text))
    except ExtractionError:
        raise
    except Exception as error:
        raise ExtractionError("The PDF could not be read. It may be damaged or password-protected.") from error
    if not pages:
        raise ExtractionError(
            "No text was found in the PDF. A scanned or photographed document cannot be read; "
            "upload a PDF that has selectable text, or a Word document."
        )
    return pages


def _docx_pages(data: bytes) -> list[Page]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
            if len(members) > MAX_DOCX_MEMBERS or sum(m.file_size for m in members) > MAX_DOCX_UNPACKED_BYTES:
                raise ExtractionError("The document is too large once unpacked.")
        document = WordDocument(io.BytesIO(data))
        blocks = []
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    blocks.append(" | ".join(cells))
            else:
                blocks.append(block.text)
    except ExtractionError:
        raise
    except Exception as error:
        raise ExtractionError("The Word document could not be read. It may be damaged.") from error
    text = _clean("\n".join(blocks))
    if not text:
        raise ExtractionError("The document contains no text.")
    return [Page(None, text)]


def _text_pages(data: bytes) -> list[Page]:
    try:
        raw = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ExtractionError("The file is not valid UTF-8 text. Save it as UTF-8 and upload it again.") from error
    text = _clean(raw)
    if not text:
        raise ExtractionError("The file contains no text.")
    return [Page(None, text)]


def _clean(text: str) -> str:
    """Even line endings; no control characters (tabs and new lines stay); odd spaces become spaces."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    kept = []
    for char in text:
        if char in "\n\t":
            kept.append(char)
        elif unicodedata.category(char) == "Cc":
            continue
        elif unicodedata.category(char) == "Zs":
            kept.append(" ")
        else:
            kept.append(char)
    return re.sub(r"[ ]+\n", "\n", "".join(kept)).strip()
