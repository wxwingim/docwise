"""Общие модели данных, проходящие через все слои пайплайна.

TODO(T1.2, T2.3, T4.2): описать доменные сущности:
`Document` (source, pages), `Chunk` (chunk_id, text, source, page, metadata),
`SearchResult` (chunk, score), `Answer` (answer, sources, tokens_used, latency_ms),
`Refusal`/флаг отказа отвечать.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
import uuid


class BlockType(str, Enum):
    '''Иерархия блоков'''
    TEXT = "text"
    HEADING = "heading"
    LIST_ITEM = "list_item"
    TABLE = "table"
    IMAGE = "image"
    HEADER = "header"        # колонтитул
    FOOTER = "footer"        # колонтитул
    PAGE_BREAK = "page_break"


@dataclass
class Block:
    '''Атомарный элемент страницы.'''
    block_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    type: BlockType = BlockType.TEXT
    text: str = ""
    level: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Page:
    """Страница документа (физическая для PDF, логическая для DOCX)."""
    number: int
    # page_type: 
    blocks: list[Block] = field(default_factory=list)
    text: str = "" # склейка всех block.text через "\n"
    headings: list[Block] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Парсинг
    parsing_warnings: list[str] = field(default_factory=list)
    extraction_time_ms: int | None = None


@dataclass
class Document:
    """Документ: источник и номера его страниц."""
    source: str
    format: str  # "pdf" | "docx"
    pages: list[Page] = field(default_factory=list)
    title: str | None = None
    author: str | None = None
    created_at: datetime | None = None
    file_size_bytes: int | None = None
    total_pages: int | None = None
    parsing_errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Chunk:
    """Текстовый фрагмент с привязкой к источнику и странице."""
    chunk_id: str
    text: str
    source: str
    page: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    """Результат поиска: чанк и числовой скор релевантности."""
    chunk: Chunk
    score: float


@dataclass
class Answer:
    """Ответ генерации со списком источников и метриками."""
    answer: str
    sources: list[str]
    tokens_used: int
    latency_ms: int


@dataclass
class Refusal:
    """Флаг отказа отвечать с опциональной причиной."""
    reason: str | None = None