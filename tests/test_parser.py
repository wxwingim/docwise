"""Юнит-тесты парсера (T1.6).

Покрывает граничные случаи:
- пустой PDF (0 страниц / без текста);
- документ без заголовков;
- битый/нечитаемый файл;
- DOCX с абзацами и заголовками разных уровней;
- проверка, что в выводе есть `source` и номер страницы.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document as DocxDocument

from ingestion.parser import extract_file, extract_from_docx, extract_from_pdf


def test_extract_pdf_has_source_and_page(tmp_path: Path) -> None:
    """В выводе парсера есть source и номер страницы."""
    pdf_path = tmp_path / "test.pdf"
    from pypdf import PdfWriter

    pw = PdfWriter()
    pw.add_blank_page(width=72, height=72)
    pw.add_metadata({"/Title": "Test PDF"})
    with pdf_path.open("wb") as f:
        pw.write(f)

    doc = extract_from_pdf(pdf_path)
    assert doc.source == str(pdf_path)
    assert doc.format == "pdf"
    assert len(doc.pages) == 1
    assert doc.pages[0].number == 1
    assert doc.title == "Test PDF"


def test_extract_pdf_empty_text(tmp_path: Path) -> None:
    """PDF без текста не падает, страницы есть, но текст пустой."""
    pdf_path = tmp_path / "empty.pdf"
    from pypdf import PdfWriter

    pw = PdfWriter()
    pw.add_blank_page(width=72, height=72)
    pw.add_blank_page(width=72, height=72)
    with pdf_path.open("wb") as f:
        pw.write(f)

    doc = extract_from_pdf(pdf_path)
    assert doc.total_pages == 2
    # Страницы без текста — пустая строка, не падение
    assert all(p.text == "" for p in doc.pages)


def test_extract_docx_with_headings(tmp_path: Path) -> None:
    """DOCX с заголовками разных уровней и абзацами."""
    docx_path = tmp_path / "headings.docx"
    docx = DocxDocument()
    docx.add_heading("Глава 1", level=1)
    docx.add_paragraph("Текст под заголовком 1.")
    docx.add_heading("Подраздел 1.1", level=2)
    docx.add_paragraph("Текст подзаголовка 2.")
    docx.add_heading("Глава 2", level=1)
    docx.add_paragraph("Текст главы 2.")
    docx.save(str(docx_path))

    doc = extract_from_docx(docx_path)
    assert doc.source == str(docx_path)
    assert doc.format == "docx"
    assert len(doc.pages) == 1
    # Весь документ в одной Page (логическая страница для DOCX)
    page_text = doc.pages[0].text
    assert "Глава 1" in page_text
    assert "Подраздел 1.1" in page_text
    assert "Глава 2" in page_text


def test_extract_unsupported_format_raises(tmp_path: Path) -> None:
    """Неподдерживаемый формат → ValueError."""
    bad_path = tmp_path / "file.xyz"
    bad_path.write_text("not a document")
    with pytest.raises(ValueError, match="Unsupported format"):
        extract_file(bad_path)


def test_extract_nonexistent_file_raises(tmp_path: Path) -> None:
    """Несуществующий файл → ошибка."""
    missing = tmp_path / "does_not_exist.pdf"
    with pytest.raises(FileNotFoundError):
        extract_file(missing)


def test_extract_corrupted_pdf_raises(tmp_path: Path) -> None:
    """Битый PDF → ошибка при парсинге."""
    bad_pdf = tmp_path / "corrupted.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n garbage content")
    with pytest.raises(Exception):  # noqa: B017 — неизвестно, какой тип ошибки пypdf вызовет на битом файле
        extract_from_pdf(bad_pdf)


def test_extract_file_pdf_and_docx(tmp_path: Path) -> None:
    """extract_file корректно диспатчит по расширению."""
    from docx import Document as DocxDocument
    from pypdf import PdfWriter

    pdf_path = tmp_path / "a.pdf"
    pw = PdfWriter()
    pw.add_blank_page(width=72, height=72)
    pw.add_metadata({"/Title": "A"})
    with pdf_path.open("wb") as f:
        pw.write(f)

    docx_path = tmp_path / "b.docx"
    d = DocxDocument()
    d.add_paragraph("Hello DOCX")
    d.save(str(docx_path))

    pdf_doc = extract_file(pdf_path)
    assert pdf_doc.format == "pdf"
    assert pdf_doc.title == "A"

    docx_doc = extract_file(docx_path)
    assert docx_doc.format == "docx"
    assert "Hello DOCX" in docx_doc.pages[0].text
