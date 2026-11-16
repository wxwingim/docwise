"""Хранилище векторов: идемпотентная индексация в ChromaDB.

Реализует (T1.4):
- kolekciс с метаданными (`source`, `page`, `chunk_id`);
- загрузку чанков без дублей при повторном запуске;
- поиск top-k по косинусному сходству с фильтром и порогом отсечения;
- удаление чанков по источнику и полную пересборку индекса.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from chromadb import PersistentClient

from core.models import Chunk, SearchResult

# chromadb не shipping-ит полные типы — Any для клиента и kolekciс

logger = logging.getLogger(__name__)

DEFAULT_COLLECTION_NAME = "docwise"
DEFAULT_BATCH_SIZE = 100


class ChromaDbError(Exception):
    """Базовая ошибка ChromaDbWrapper."""


class ChromaDbWrapper:
    """Обёртка над PersistentClient ChromaDB с идемпотентной записью и поиском."""

    def __init__(
        self,
        config,
        *,
        collection_name: str | None = None,
        persist_dir: str | None = None,
    ) -> None:
        self.config = config
        self.persist_dir = persist_dir or getattr(config, "persist_dir", "data/index")
        self.collection_name = (
            collection_name or getattr(config, "collection_name", None) or DEFAULT_COLLECTION_NAME
        )
        self._client: Any = None
        self._collection: Any = None

    @property
    def client(self) -> Any:
        """Ленивое создание PersistentClient."""
        if self._client is None:
            self._client = PersistentClient(path=self.persist_dir)  # type: ignore[arg-type]
        return self._client

    @property
    def collection(self) -> Any:
        """Получение или создание kolekciс с косинусным пространством (cosine)."""
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(  # type: ignore[attr-defined]
                name=self.collection_name,
                metadata={
                    "hnsw:space": "cosine",
                    "description": "docwise RAG index",
                },
            )
        return self._collection

    def __enter__(self) -> ChromaDbWrapper:
        _ = self.client
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        """Закрытие клиента и сброс кэша kolekciс."""
        if self._client is not None:
            self._client.close()
            self._client = None
        self._collection = None

    # ------------------------------------------------------------------ #
    # Внутренние helpers
    # ------------------------------------------------------------------ #

    def _existing_ids(self, ids: Sequence[str]) -> set[str]:
        """Возвращает подмножество ids, которые уже есть в kolekciс."""
        if not ids:
            return set()
        try:
            result = self.collection.get(ids=list(ids))
            return set(result.get("ids", []) or [])
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Не удалось проверить существующие ids, будем считать все новые: %s",
                exc,
            )
            return set()

    # ------------------------------------------------------------------ #
    # Запись / upsert
    # ------------------------------------------------------------------ #

    def add_chunks(
        self,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> int:
        """Добавляет чанки с эмбеддингами, пропуская уже существующие (по chunk_id).

        Идемпотентно: при повторном вызове с теми же chunk_id ничего не дублируется.

        Args:
            chunks: чанки из чанкера.
            embeddings: эмбеддинги тех же чанков (в том же порядке).
            batch_size: размер батча для записи в Chroma.

        Returns:
            Количество реально добавленных чанков.
        """
        if len(chunks) != len(embeddings):
            raise ChromaDbError(
                f"chunks ({len(chunks)}) и embeddings ({len(embeddings)}) должны совпадать по длине"
            )
        if not chunks:
            return 0

        ids = [c.chunk_id for c in chunks]
        existing = self._existing_ids(ids)

        to_add: list[Chunk] = []
        to_add_embeddings: list[list[float]] = []
        for chunk, emb in zip(chunks, embeddings, strict=False):
            if chunk.chunk_id in existing:
                continue
            to_add.append(chunk)
            to_add_embeddings.append([float(x) for x in emb])

        if not to_add:
            logger.info(
                "Все %d чанков уже присутствуют в kolekciс %s",
                len(chunks),
                self.collection_name,
            )
            return 0

        added = 0
        for start in range(0, len(to_add), batch_size):
            batch_chunks = to_add[start : start + batch_size]
            batch_embs = to_add_embeddings[start : start + batch_size]

            self.collection.add(  # type: ignore[arg-type]
                ids=[c.chunk_id for c in batch_chunks],
                embeddings=batch_embs,
                documents=[c.text for c in batch_chunks],
                metadatas=[
                    {
                        "source": c.source,
                        "page": c.page,
                        "chunk_id": c.chunk_id,
                        **c.metadata,
                    }
                    for c in batch_chunks
                ],
            )
            added += len(batch_chunks)

        logger.info(
            "Добавлено %d чанков в kolekciс %s (из %d всего)",
            added,
            self.collection_name,
            len(chunks),
        )
        return added

    def upsert_chunks(
        self,
        chunks: Sequence[Chunk],
        embeddings: Sequence[Sequence[float]],
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> int:
        """Добавляет или обновляет чанки (upsert по chunk_id).

        В отличие от :meth:`add_chunks`, существующие чанки перезаписываются,
        а не пропускаются.
        """
        if len(chunks) != len(embeddings):
            raise ChromaDbError(
                f"chunks ({len(chunks)}) и embeddings ({len(embeddings)}) должны совпадать по длине"
            )
        if not chunks:
            return 0

        upserted = 0
        for start in range(0, len(chunks), batch_size):
            batch_chunks = chunks[start : start + batch_size]
            batch_embs = embeddings[start : start + batch_size]

            self.collection.upsert(  # type: ignore[arg-type]
                ids=[c.chunk_id for c in batch_chunks],
                embeddings=[[float(x) for x in emb] for emb in batch_embs],
                documents=[c.text for c in batch_chunks],
                metadatas=[
                    {
                        "source": c.source,
                        "page": c.page,
                        "chunk_id": c.chunk_id,
                        **c.metadata,
                    }
                    for c in batch_chunks
                ],
            )
            upserted += len(batch_chunks)

        logger.info(
            "Upsert %d чанков в kolekciс %s",
            upserted,
            self.collection_name,
        )
        return upserted

    # ------------------------------------------------------------------ #
    # Поиск
    # ------------------------------------------------------------------ #

    def query(
        self,
        query_embedding: Sequence[float],
        *,
        top_k: int = 5,
        where: dict[str, Any] | None = None,
        score_threshold: float | None = None,
    ) -> list[SearchResult]:
        """Top-k поиск по косинусному сходству.

        Args:
            query_embedding: эмбеддинг вопроса.
            top_k: сколько чанков вернуть.
            where: фильтр по метаданным Chroma (например, ``{"source": "..."}``).
            score_threshold: минимальный скор (1 - distance). Ниже — отбрасываем.

        Returns:
            Список SearchResult, отсортированный по убыванию релевантности.
        """
        results = self.collection.query(  # type: ignore[arg-type]
            query_embeddings=[[float(x) for x in query_embedding]],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        raw_ids = results.get("ids") or [[]]
        raw_docs = results.get("documents") or [[]]
        raw_metas = results.get("metadatas") or [[]]
        raw_dists = results.get("distances") or [[]]
        ids = raw_ids[0] if raw_ids else []
        documents = raw_docs[0] if raw_docs else []
        metadatas = raw_metas[0] if raw_metas else []
        distances = raw_dists[0] if raw_dists else []

        search_results: list[SearchResult] = []
        for chunk_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=False
        ):
            score = 1.0 - float(distance) if distance is not None else 0.0
            if score_threshold is not None and score < score_threshold:
                continue
            chunk = Chunk(
                chunk_id=chunk_id,
                text=text or "",
                source=str(metadata.get("source", "") or ""),
                page=int(metadata.get("page", 0) or 0),
                metadata={
                    k: v
                    for k, v in (metadata or {}).items()
                    if k not in ("source", "page", "chunk_id")
                },
            )
            search_results.append(SearchResult(chunk=chunk, score=score))

        return search_results

    # ------------------------------------------------------------------ #
    # Удаление / пересборка
    # ------------------------------------------------------------------ #

    def delete_by_source(self, source: str) -> int:
        """Удаляет все чанки данного источника из kolekciс."""
        self.collection.delete(where={"source": source})
        logger.info(
            "Удалены чанки источника %s из kolekciс %s",
            source,
            self.collection_name,
        )
        return 0

    def delete_by_ids(self, ids: Sequence[str]) -> int:
        """Удаляет чанки по chunk_id."""
        if not ids:
            return 0
        self.collection.delete(ids=list(ids))
        logger.info(
            "Удалено %d чанков по ids из kolekciс %s",
            len(ids),
            self.collection_name,
        )
        return len(ids)

    def recreate(self) -> None:
        """Удаляет и создаёт kolekciс заново (полная пересборка индекса)."""
        self.client.delete_collection(name=self.collection_name)
        self._collection = None
        _ = self.collection  # создаём новую
        logger.info("Kolekciс %s пересоздана", self.collection_name)

    def count(self) -> int:
        """Возвращает количество чанков в kolekciс."""
        return self.collection.count()
