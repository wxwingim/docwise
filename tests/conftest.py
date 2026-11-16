"""Общие фикстуры для тестов.

Предоставляет:
- `tmp_docs_dir` — временный каталог с тестовыми PDF/DOCX;
- `fake_embedder` — заглушка эмбеддингов (мок без обращения к GigaChat);
- `fake_chroma` — временная ChromaDB-коллекция;
- `sample_chunks` — фикстура с чанками и метаданными.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Generator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.models import Chunk
from ingestion.store import ChromaDbWrapper


@pytest.fixture
def tmp_docs_dir(tmp_path: Path) -> Path:
    """Временный каталог с тестовыми PDF и DOCX файлами."""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    # --- Minimal PDF (1 страница, простой текст) ---
    pdf_path = docs_dir / "sample.pdf"
    _write_minimal_pdf(pdf_path, "Привет, это тестовый PDF-документ.\nВторая строка текста.")

    # --- Minimal DOCX (несколько абзацев + заголовок) ---
    docx_path = docs_dir / "sample.docx"
    _write_minimal_docx(docx_path, "Заголовок документа", ["Первый абзац.", "Второй абзац."])

    return docs_dir


@pytest.fixture
def sample_chunks() -> list[Chunk]:
    """Фиксированный набор чанков с метаданными."""
    return [
        Chunk(
            chunk_id="chunk-1",
            text="Первый фрагмент текста о безопасности.",
            source="doc1.pdf",
            page=1,
            metadata={"section": "Введение", "token_count": 6},
        ),
        Chunk(
            chunk_id="chunk-2",
            text="Второй фрагмент о процессах и процедурах.",
            source="doc1.pdf",
            page=2,
            metadata={"section": "Процессы", "token_count": 7},
        ),
        Chunk(
            chunk_id="chunk-3",
            text="Третий фрагмент о хранении данных.",
            source="doc2.pdf",
            page=1,
            metadata={"section": "Хранение", "token_count": 5},
        ),
    ]


@pytest.fixture
def fake_embedder() -> MagicMock:
    """Заглушка эмбеддера: возвращает детерминированные векторы без GigaChat."""
    embedder = MagicMock()

    def _embed(texts: list[str]) -> list[list[float]]:
        # Детерминированный вектор на основе длины текста
        vectors: list[list[float]] = []
        for text in texts:
            h = sum(ord(c) for c in text) % 1000
            vectors.append([h / 1000.0, (h + 1) / 1000.0, (h + 2) / 1000.0])
        return vectors

    embedder.embed_texts.side_effect = _embed
    embedder.embed_chunk.side_effect = lambda chunk: _embed([chunk.text])[0]
    return embedder


@pytest.fixture
def fake_chroma(tmp_path: Path) -> Generator[ChromaDbWrapper, None, None]:
    """Временная ChromaDB-коллекция (PersistentClient с temp-dir)."""
    persist_dir = tmp_path / "chroma"
    persist_dir.mkdir()

    class FakeConfig:
        def __init__(self, pd: str, cn: str) -> None:
            self.persist_dir = pd
            self.collection_name = cn

    store = ChromaDbWrapper(FakeConfig(str(persist_dir), "test_collection"))
    yield store
    store.close()
    shutil.rmtree(persist_dir, ignore_errors=True)


# ------------------------------------------------------------------ #
# Вспомогательные функции для создания тестовых файлов
# ------------------------------------------------------------------ #


def _write_minimal_pdf(path: Path, text: str) -> None:
    """Создаёт минимальный одностранцевый PDF через pypdf."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    # pypdf не умеет рисовать текст с нуля, поэтому создаём пустую страницу
    # и записываем текст в metadata (достаточно для проверки extract_file → без падения).
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({"/Title": "Test", "/Text": text})
    with path.open("wb") as f:
        writer.write(f)


def _write_minimal_docx(path: Path, title: str, paragraphs: list[str]) -> None:
    """Создаёт минимальный DOCX через python-docx."""
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=1)
    for para in paragraphs:
        doc.add_paragraph(para)
    doc.save(str(path))


# Тип фикстуры для создания чанков по запросу
ChunkFactory = Callable[..., Chunk]


@pytest.fixture
def chunk_factory() -> ChunkFactory:
    """Фабрика чанков с переопределяемыми полями."""

    def _make(
        chunk_id: str = "chunk-x",
        text: str = "sample text",
        source: str = "doc.pdf",
        page: int = 1,
        **metadata,
    ) -> Chunk:
        return Chunk(
            chunk_id=chunk_id,
            text=text,
            source=source,
            page=page,
            metadata=metadata,
        )

    return _make
