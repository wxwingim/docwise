"""Парсер документов: PDF/DOCX → текст со структурой (заголовки, страницы).

TODO(T1.1): реализовать на `pypdf` и `python-docx`:
- извлечение текста по страницам PDF, абзацев и заголовков DOCX;
- определение уровня заголовков;
- очистку «грязного» текста (переносы, колонтитулы) через `core.text`;
- корректную обработку пустых и битых файлов.
"""

from pathlib import Path

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

import core.text
from core.models import Block, BlockType, Page
from core.models import Document as MyDocument
from ingestion.chunker import chunk_document

MAX_CONTENT_STREAM_BYTES = 50 * 1024 * 1024  # 50 MB


def iter_pdf_pages_text(reader: PdfReader, max_stream_bytes=MAX_CONTENT_STREAM_BYTES):
    """
    Итерирует страницы PDF и извлекает текст с каждой страницы.

    Args:
        reader: PdfReader.
        max_stream_bytes: Максимальный размер потока содержимого страницы
            в байтах. Если размер превышает лимит, страница пропускается
            и возвращается пустая строка. По умолчанию
            MAX_CONTENT_STREAM_BYTES (50 МБ).

    Yields:
        Tuple[int, str]: Кортеж из номера страницы (начиная с 1) и
        извлечённого текста. Для слишком больших страниц возвращается
        пустая строка.

    Note:
        Использует pypdf.PdfReader. Страницы без содержимого
        (contents is None) передаются в extract_text() как обычно.
    """
    for page_num, page in enumerate(reader.pages, start=1):
        contents = page.get_contents()
        if contents is not None:
            data = contents.get_data()
            if len(data) > max_stream_bytes:
                yield page_num, ""
                continue
        text = page.extract_text() or ""
        yield page_num, text


def iter_block_items(doc):
    """Итерирует Paragraph и Table в порядке документа."""
    parent_elm = doc.element.body
    for child in parent_elm.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


def extract_from_pdf(path: Path) -> MyDocument:
    """
    текст по страницам PDF
    """
    reader = PdfReader(path)
    info = reader.metadata or {}
    pages = []

    for page_num, text in iter_pdf_pages_text(reader):
        pages.append(
            Page(
                number=page_num,
                blocks=[Block(type=BlockType.TEXT, text=core.text.clean(text))],
                text=core.text.clean(text),
            )
        )

    return MyDocument(
        source=str(path),
        format="pdf",
        pages=pages,
        title=info.title or None,
        author=info.author or None,
        created_at=info.creation_date or None,
        total_pages=len(reader.pages),
        metadata={k.lstrip("/"): str(v) for k, v in info.items()},
    )


def extract_from_docx(path: str | Path) -> MyDocument:
    """
    Извлекает абзацы и заголовки из .docx (Word 2007+).
    Возвращает MyDocument, где весь документ представлен одной Page.
    """
    doc = Document(path)
    props = doc.core_properties
    blocks: list[Block] = []
    warnings: list[str] = []

    for item in iter_block_items(doc):
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if not text:
                continue

            text = core.text.clean(text)
            level = detect_header_level(item)
            if level is not None:
                blocks.append(Block(type=BlockType.HEADING, text=text, level=level))
            else:
                blocks.append(Block(type=BlockType.TEXT, text=text))

        elif isinstance(item, Table):
            # Таблица — это отдельный блок. Внутри можно хранить текст как markdown-таблицу
            # или просто плоский текст с разделителями.
            table_text = "\n".join(
                " | ".join(cell.text.strip() for cell in row.cells) for row in item.rows
            )
            blocks.append(
                Block(
                    type=BlockType.TABLE,
                    text=table_text,
                    metadata={"rows": len(item.rows), "cols": len(item.columns)},
                )
            )

    page = Page(
        number=1,
        blocks=blocks,
        text="\n".join(b.text for b in blocks),
        headings=[b for b in blocks if b.type == BlockType.HEADING],
        metadata={"paragraph_count": sum(1 for b in blocks if b.type == BlockType.TEXT)},
        parsing_warnings=warnings,
    )

    return MyDocument(
        source=str(path),
        format="docx",
        pages=[page],
        title=props.title or None,
        author=props.author or None,
        created_at=props.created or None,
        file_size_bytes=path.stat().st_size,
        total_pages=1,
        metadata={
            "last_modified_by": props.last_modified_by,
            "modified": props.modified.isoformat() if props.modified else None,
            "revision": props.revision,
            "subject": props.subject,
            "keywords": props.keywords,
        },
    )


def detect_header_level(paragraph):
    """
    Возвращает уровень заголовка (1..9) или None, если это не заголовок.
    Сначала проверяет style_id (locale-independent),
    затем style.name с локализованными паттернами.
    """
    style = paragraph.style
    if style is None:
        return None

    # 1. Внутренний идентификатор стиля: 'Heading1', 'Heading2', ... 'Title'
    style_id = (style.style_id or "").strip()
    if style_id.lower().startswith("heading"):
        digits = "".join(ch for ch in style_id if ch.isdigit())
        if digits:
            return min(int(digits), 9)
        return 1
    if style_id.lower() == "title":
        return 1

    # 2. Fallback: отображаемое имя (локализованное)
    style_name = (style.name or "").strip().lower()

    # Английские
    if style_name.startswith("heading"):
        parts = style_name.split()
        if len(parts) > 1 and parts[1].isdigit():
            return min(int(parts[1]), 9)
        return 1
    if style_name == "title":
        return 1

    # Русские и другие локали
    localized_headings = {
        "заголовок": None,
        "заголовок 1": 1,
        "заголовок 2": 2,
        "заголовок 3": 3,
        "заголовок 4": 4,
        "заголовок 5": 5,
        "заголовок 6": 6,
        "заголовок 7": 7,
        "заголовок 8": 8,
        "заголовок 9": 9,
        "заглавие": 1,  # Title
    }

    for ru_name, level in localized_headings.items():
        if style_name == ru_name:
            return level or 1

    # Общий паттерн: любое слово + цифра в конце (на случай редких локалей)
    import re

    m = re.search(r"(\d)\s*$", style_name)
    if m and any(
        kw in style_name for kw in ("heading", "заголовок", "überschrift", "titre", "título")
    ):
        return min(int(m.group(1)), 9)

    return None


EXTRACTORS = {
    "pdf": extract_from_pdf,
    "docx": extract_from_docx,
}


def extract_file(path: Path) -> MyDocument:
    """
    Единая точка «получить документ»
    Оркестратор: файл → структура
    возвращает документ со страницами
    """
    extractor = EXTRACTORS.get(path.suffix.lstrip("."))
    if extractor is None:
        raise ValueError(f"Unsupported format: {path.suffix}")
    return extractor(path)


if __name__ == "__main__":
    src = Path("/Users/admin/workspace/personal/docwise/tmp_data/test.docx")
    document = extract_file(path=src)
    # test chunk
    chunks = chunk_document(document)

    for chunk in chunks[:3]:
        print(f"[{chunk.page}] {chunk.metadata['section']}: {chunk.text[:80]}...")
        print(f"   chunk_id={chunk.chunk_id}, tokens={chunk.metadata['token_count']}")
        print()
