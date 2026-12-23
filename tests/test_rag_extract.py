import io
import zipfile

import pytest
from docx import Document as WordDocument
from fpdf import FPDF
from fpdf.enums import EncryptionMethod

from app.rag.extract import ExtractionError, detect_format, extract_pages


def pdf_bytes(pages, encrypt=False) -> bytes:
    pdf = FPDF()
    for text in pages:
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        if text:
            pdf.multi_cell(0, 8, text)
    if encrypt:
        pdf.set_encryption(owner_password="o", user_password="u", encryption_method=EncryptionMethod.RC4)
    return bytes(pdf.output())


def docx_bytes(paragraphs, table=None) -> bytes:
    document = WordDocument()
    for text in paragraphs:
        document.add_paragraph(text)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def texts(pages):
    return [(p.number, p.text) for p in pages]


# ---- detecting the format ----

@pytest.mark.parametrize(
    "name, data, expected",
    [
        ("Rules.PDF", pdf_bytes(["x"]), "pdf"),
        ("notes.docx", docx_bytes(["x"]), "docx"),
        ("readme.md", b"# Title", "md"),
        ("readme.markdown", b"# Title", "md"),
        ("notes.txt", b"plain", "txt"),
    ],
)
def test_the_format_comes_from_the_name_and_is_checked_against_the_content(name, data, expected):
    assert detect_format(name, data) == expected


@pytest.mark.parametrize(
    "name, data",
    [
        ("fake.pdf", b"this is not a pdf"),
        ("fake.docx", b"PK\x03\x04 but not a word file"),
        ("old.doc", b"\xd0\xcf\x11\xe0 old word"),
        ("program.exe", b"MZ"),
        ("noextension", b"text"),
        ("binary.txt", b"abc\x00\x01\x02def"),
        ("empty.txt", b""),
    ],
)
def test_files_that_do_not_match_their_name_are_refused(name, data):
    with pytest.raises(ExtractionError):
        detect_format(name, data)


def test_the_message_for_old_word_files_says_what_to_do():
    with pytest.raises(ExtractionError, match="docx"):
        detect_format("old.doc", b"\xd0\xcf\x11\xe0")


# ---- PDF ----

def test_a_pdf_gives_one_entry_per_page_with_page_numbers():
    pages = extract_pages("pdf", pdf_bytes(["Library opens at nine.", "", "Exams start in March."]))
    assert [p.number for p in pages] == [1, 3]  # the blank page is skipped, numbering is kept
    assert "Library opens at nine." in pages[0].text and "Exams start in March." in pages[1].text


def test_a_pdf_without_text_is_refused_as_a_scan():
    with pytest.raises(ExtractionError, match="scanned"):
        extract_pages("pdf", pdf_bytes(["", ""]))


def test_an_encrypted_pdf_is_refused():
    with pytest.raises(ExtractionError, match="password|damaged"):
        extract_pages("pdf", pdf_bytes(["secret"], encrypt=True))


def test_a_pdf_with_too_many_pages_is_refused():
    with pytest.raises(ExtractionError, match="pages"):
        extract_pages("pdf", pdf_bytes(["x"] * 301))


def test_a_damaged_pdf_is_refused_with_a_plain_message():
    with pytest.raises(ExtractionError, match="could not be read"):
        extract_pages("pdf", b"%PDF-1.4\nthis is garbage")


# ---- DOCX ----

def test_a_docx_gives_paragraphs_and_tables_in_order():
    pages = extract_pages("docx", docx_bytes(["Fee notice", "Pay before 10 January."], table=[["Item", "Amount"], ["Exam", "500"]]))
    assert len(pages) == 1 and pages[0].number is None
    text = pages[0].text
    assert text.index("Fee notice") < text.index("Pay before") < text.index("Exam | 500")


def test_a_docx_that_expands_hugely_is_refused_before_it_is_read():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "a" * (60 * 1024 * 1024))
    with pytest.raises(ExtractionError, match="too large"):
        extract_pages("docx", out.getvalue())


def test_an_empty_docx_is_refused():
    with pytest.raises(ExtractionError, match="no text"):
        extract_pages("docx", docx_bytes([]))


# ---- Markdown and text ----

def test_text_is_kept_as_written_with_clean_line_endings():
    pages = extract_pages("md", "# Rules\r\n\r\n1. Be kind.\r\n".encode())
    assert texts(pages) == [(None, "# Rules\n\n1. Be kind.")]


def test_a_utf8_byte_order_mark_and_non_english_text_survive():
    pages = extract_pages("txt", "\ufeffपुस्तकालय सुबह नौ बजे खुलता है".encode("utf-8"))
    assert pages[0].text == "पुस्तकालय सुबह नौ बजे खुलता है"


def test_text_that_is_not_utf8_is_refused():
    with pytest.raises(ExtractionError, match="UTF-8"):
        extract_pages("txt", "café".encode("latin-1") + b"\xff\xfe")


def test_whitespace_only_text_is_refused():
    with pytest.raises(ExtractionError, match="no text"):
        extract_pages("txt", b"  \n\t \n ")


def test_control_characters_are_dropped_but_tabs_and_newlines_stay():
    pages = extract_pages("txt", b"a\x07b\tc\nd")
    assert pages[0].text == "ab\tc\nd"


def test_text_longer_than_the_limit_is_refused():
    with pytest.raises(ExtractionError, match="too long"):
        extract_pages("txt", b"word " * 500_000)
