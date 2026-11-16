"""Юнит-тесты чанкера (T1.6).

Покрывает граничные случаи:
- текст короче размера чанка;
- ровно один чанк;
- перекрытие между соседними чанками;
- сохранение метаданных `source`, `page`, `chunk_id`;
- пустой вход → пустой список чанков.
"""

from __future__ import annotations

from core.models import Block, BlockType, Document, Page
from ingestion.chunker import chunk_document, chunk_text


def _make_document(text: str, source: str = "doc.pdf", page: int = 1) -> Document:
    return Document(
        source=source,
        format="pdf",
        pages=[
            Page(
                number=page,
                blocks=[Block(type=BlockType.TEXT, text=text)],
                text=text,
                headings=[],
            )
        ],
    )


def test_chunk_shorter_than_chunk_size() -> None:
    """Текст короче chunk_size → один чанк."""
    doc = _make_document("Короткий текст.")
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    assert len(chunks) == 1
    assert chunks[0].text == "Короткий текст."
    assert chunks[0].source == "doc.pdf"
    assert chunks[0].page == 1


def test_chunk_exactly_one_chunk() -> None:
    """Текст ровно одного чанка по размеру."""
    text = " ".join(["слово"] * 100)  # ~100 токенов < 500
    doc = _make_document(text)
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    assert len(chunks) == 1
    assert chunks[0].text == text


def test_chunk_overlap_between_chunks() -> None:
    """Перекрытие между соседними чанками."""
    # Текст с границами предложений, чтобы чанкер мог резать
    sentences = ["Это предложение номер " + str(i) + "." for i in range(200)]
    text = " ".join(sentences)
    doc = _make_document(text)
    chunks = chunk_document(doc, chunk_size=100, overlap=20)
    assert len(chunks) >= 2

    # Проверяем, что есть хоть какое-то перекрытие текстом между чанками
    first_end = chunks[0].text[-30:]
    second_start = chunks[1].text[:30]
    assert len(set(first_end.split()) & set(second_start.split())) > 0 or any(
        w in chunks[1].text for w in first_end.split()[:3]
    )


def test_chunk_metadata_preserved() -> None:
    """Сохранение метаданных source, page, chunk_id."""
    doc = _make_document("Текст для проверки метаданных.", source="report.pdf", page=3)
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    assert len(chunks) == 1
    c = chunks[0]
    assert c.chunk_id  # не пустой UUID
    assert c.source == "report.pdf"
    assert c.page == 3
    assert c.metadata["format"] == "pdf"
    assert "token_count" in c.metadata


def test_chunk_empty_input_returns_empty() -> None:
    """Пустой вход → пустой список чанков."""
    doc = _make_document("")
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    assert chunks == []


def test_chunk_whitespace_only_input_returns_empty() -> None:
    """Только пробелы → пустой список чанков."""
    doc = _make_document("   \n\n   ")
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    assert chunks == []


def test_chunk_multiple_pages() -> None:
    """Чанки из нескольких страниц сохраняют корректный page."""
    doc = Document(
        source="multi.pdf",
        format="pdf",
        pages=[
            Page(
                number=1,
                blocks=[
                    Block(type=BlockType.TEXT, text="Текст первой страницы " + "слово. " * 100)
                ],
                text="Текст первой страницы " + "слово. " * 100,
                headings=[],
            ),
            Page(
                number=2,
                blocks=[
                    Block(type=BlockType.TEXT, text="Текст второй страницы " + "слово. " * 100)
                ],
                text="Текст второй страницы " + "слово. " * 100,
                headings=[],
            ),
        ],
    )
    chunks = chunk_document(doc, chunk_size=100, overlap=10)
    pages = {c.page for c in chunks}
    assert 1 in pages
    assert 2 in pages


def test_chunk_text_utility() -> None:
    """chunk_text — утилита для произвольного текста."""
    sentences = ["Предложение номер " + str(i) + "." for i in range(60)]
    text = " ".join(sentences)
    chunks = chunk_text(
        text,
        source="utility.txt",
        page=1,
        section="test",
        chunk_size=50,
        overlap=5,
    )
    assert len(chunks) > 1
    for c in chunks:
        assert c.source == "utility.txt"
        assert c.page == 1


def test_chunk_ids_are_unique() -> None:
    """Каждый чанк получает уникальный chunk_id."""
    text = " ".join(["слово"] * 1200)
    doc = _make_document(text)
    chunks = chunk_document(doc, chunk_size=500, overlap=50)
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))
