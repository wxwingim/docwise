"""Юнит-тесты ChromaDbWrapper (T1.4).

Покрывает:
- идемпотентную запись add_chunks (без дублей при повторном запуске);
- upsert_chunks (перезапись существующих);
- query: top-k, фильтр where, порог score_threshold;
- delete_by_source, delete_by_ids;
- recreate, count.
"""

from __future__ import annotations

import pytest

from core.models import Chunk
from ingestion.store import ChromaDbError, ChromaDbWrapper


class FakeConfig:
    persist_dir = "/tmp/docwise-test-chroma"
    collection_name = "test_collection"


def test_add_chunks_and_count(fake_chroma: ChromaDbWrapper) -> None:
    """Добавление чанков увеличивает count."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id="c1", text="текст один", source="a.pdf", page=1),
        Chunk(chunk_id="c2", text="текст два", source="a.pdf", page=2),
    ]
    embeddings = [[0.1, 0.0, 0.0], [0.0, 0.1, 0.0]]

    added = store.add_chunks(chunks, embeddings)
    assert added == 2
    assert store.count() == 2


def test_add_chunks_idempotent(fake_chroma: ChromaDbWrapper) -> None:
    """Повторное добавление тех же chunk_id не создаёт дублей."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id="c1", text="текст один", source="a.pdf", page=1),
    ]
    embeddings = [[0.1, 0.0, 0.0]]

    first = store.add_chunks(chunks, embeddings)
    second = store.add_chunks(chunks, embeddings)
    assert first == 1
    assert second == 0
    assert store.count() == 1


def test_add_chunks_mismatched_lengths_raises(fake_chroma: ChromaDbWrapper) -> None:
    """Разная длина chunks и embeddings → ChromaDbError."""
    store = fake_chroma
    chunks = [Chunk(chunk_id="c1", text="x", source="a.pdf", page=1)]
    with pytest.raises(ChromaDbError):
        store.add_chunks(chunks, [[0.1, 0.0], [0.0, 0.1]])


def test_upsert_chunks_overwrites(fake_chroma: ChromaDbWrapper) -> None:
    """upsert перезаписывает существующий чанк по chunk_id."""
    store = fake_chroma
    chunks = [Chunk(chunk_id="c1", text="старое", source="a.pdf", page=1)]
    embeddings = [[0.1, 0.0, 0.0]]

    store.add_chunks(chunks, embeddings)
    assert store.count() == 1

    updated = [Chunk(chunk_id="c1", text="новое", source="a.pdf", page=1)]
    store.upsert_chunks(updated, [[0.2, 0.0, 0.0]])
    assert store.count() == 1

    results = store.query([0.2, 0.0, 0.0], top_k=1)
    assert len(results) == 1
    assert results[0].chunk.text == "новое"


def test_query_top_k(fake_chroma: ChromaDbWrapper) -> None:
    """Возвращает не более top_k результатов."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id=f"c{i}", text=f"документ {i}", source="a.pdf", page=1) for i in range(5)
    ]
    embeddings = [[float(i), 0.0, 0.0] for i in range(5)]
    store.add_chunks(chunks, embeddings)

    results = store.query([0.0, 0.0, 0.0], top_k=2)
    assert len(results) == 2


def test_query_with_where_filter(fake_chroma: ChromaDbWrapper) -> None:
    """Фильтр по метаданным source."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id="c1", text="текст а", source="a.pdf", page=1),
        Chunk(chunk_id="c2", text="текст б", source="b.pdf", page=1),
    ]
    embeddings = [[0.1, 0.0, 0.0], [0.1, 0.0, 0.0]]
    store.add_chunks(chunks, embeddings)

    results = store.query([0.1, 0.0, 0.0], top_k=5, where={"source": "a.pdf"})
    assert len(results) == 1
    assert results[0].chunk.source == "a.pdf"


def test_query_score_threshold(fake_chroma: ChromaDbWrapper) -> None:
    """Результаты ниже порога отбрасываются."""
    store = fake_chroma
    chunks = [Chunk(chunk_id="c1", text="текст", source="a.pdf", page=1)]
    store.add_chunks(chunks, [[0.1, 0.0, 0.0]])

    # Запрашиваем ортогональный вектор → дистанция большая → скор низкий
    results = store.query([0.0, 1.0, 0.0], top_k=5, score_threshold=0.9)
    assert len(results) == 0

    # Без порога — есть результат
    results = store.query([0.1, 0.0, 0.0], top_k=5)
    assert len(results) == 1


def test_query_empty_collection(fake_chroma: ChromaDbWrapper) -> None:
    """Запрос к пустой kolekciс → пустой список."""
    store = fake_chroma
    results = store.query([0.1, 0.0, 0.0], top_k=5)
    assert results == []


def test_delete_by_source(fake_chroma: ChromaDbWrapper) -> None:
    """Удаление всех чанков источника."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id="c1", text="а", source="a.pdf", page=1),
        Chunk(chunk_id="c2", text="б", source="a.pdf", page=2),
        Chunk(chunk_id="c3", text="в", source="b.pdf", page=1),
    ]
    store.add_chunks(chunks, [[0.1, 0, 0]] * 3)
    assert store.count() == 3

    store.delete_by_source("a.pdf")
    assert store.count() == 1
    # Остался только b.pdf
    results = store.query([0.1, 0, 0], top_k=5)
    assert results[0].chunk.source == "b.pdf"


def test_delete_by_ids(fake_chroma: ChromaDbWrapper) -> None:
    """Удаление по chunk_id."""
    store = fake_chroma
    chunks = [
        Chunk(chunk_id="c1", text="а", source="a.pdf", page=1),
        Chunk(chunk_id="c2", text="б", source="a.pdf", page=1),
        Chunk(chunk_id="c3", text="в", source="a.pdf", page=1),
    ]
    store.add_chunks(chunks, [[0.1, 0, 0]] * 3)
    assert store.count() == 3

    deleted = store.delete_by_ids(["c1", "c3"])
    assert deleted == 2
    assert store.count() == 1


def test_delete_by_ids_empty(fake_chroma: ChromaDbWrapper) -> None:
    """Пустой список ids → 0 удалено, без ошибок."""
    store = fake_chroma
    assert store.delete_by_ids([]) == 0


def test_recreate(fake_chroma: ChromaDbWrapper) -> None:
    """recreate очищает kolekciс и создаёт заново."""
    store = fake_chroma
    store.add_chunks(
        [Chunk(chunk_id="c1", text="старое", source="a.pdf", page=1)],
        [[0.1, 0, 0]],
    )
    assert store.count() == 1

    store.recreate()
    assert store.count() == 0


def test_add_chunks_empty(fake_chroma: ChromaDbWrapper) -> None:
    """Пустой список чанков → 0 добавлено."""
    store = fake_chroma
    assert store.add_chunks([], []) == 0
    assert store.count() == 0
