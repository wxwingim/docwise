"""Эмбеддер: обёртка над embeddings GigaChat с retry и таймаутами.

Реализует:
- батчевый вызов эмбеддингов с ограничением размера батча;
- retry с экспоненциальной задержкой на 429/5xx;
- таймаут из конфига GigaChat;
- кэширование эмбеддингов в SQLite для повторных eval-прогонов.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
from collections.abc import Iterable, Sequence

from core.gigachat_wrapper.client import GigaChatWrapper
from core.gigachat_wrapper.exceptions import (
    GigaChatAuthError,
    GigaChatRateLimitError,
    GigaChatResponseError,
    GigaChatServerError,
    GigaChatTimeoutError,
)
from core.models import Chunk

logger = logging.getLogger(__name__)

DEFAULT_BATCH_SIZE = 32
DEFAULT_CACHE_PATH = ".cache/embeddings.sqlite"


def _text_hash(text: str, model: str) -> str:
    """Стабильный хеш текста + имени модели для ключа кэша."""
    return hashlib.sha256(f"{model}:{text}".encode()).hexdigest()


class Embedder:
    """Обёртка над GigaChat эмбеддингами с батчингом, retry и кэшем."""

    def __init__(
        self,
        wrapper: GigaChatWrapper,
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        cache_path: str | None = None,
        model: str | None = None,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
    ) -> None:
        self.wrapper = wrapper
        self.batch_size = batch_size
        # По умолчанию берём модель эмбеддингов из конфига wrapper'а
        self.model = model or wrapper.config.model
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.cache_path = cache_path or DEFAULT_CACHE_PATH
        self._conn: sqlite3.Connection | None = None
        self._ensure_cache_dir()
        self._init_db()

    # ------------------------------------------------------------------ #
    # SQLite кэш
    # ------------------------------------------------------------------ #
    def _ensure_cache_dir(self) -> None:
        directory = os.path.dirname(self.cache_path)
        if directory:
            os.makedirs(directory, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(self.cache_path)
            self._conn.execute("PRAGMA journal_mode=WAL")
        return self._conn

    def _init_db(self) -> None:
        conn = self._connect()
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS embeddings (
                text_hash TEXT NOT NULL,
                model TEXT NOT NULL,
                embedding TEXT NOT NULL,   -- JSON-список float
                created_at REAL NOT NULL,
                PRIMARY KEY (text_hash, model)
            )
            """
        )
        conn.commit()

    def _lookup_cache(self, text: str) -> list[float] | None:
        conn = self._connect()
        row = conn.execute(
            "SELECT embedding FROM embeddings WHERE text_hash = ? AND model = ?",
            (_text_hash(text, self.model), self.model),
        ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def _store_cache(self, text: str, embedding: Sequence[float]) -> None:
        conn = self._connect()
        conn.execute(
            """
            INSERT OR REPLACE INTO embeddings (text_hash, model, embedding, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                _text_hash(text, self.model),
                self.model,
                json.dumps(list(embedding)),
                time.time(),
            ),
        )
        conn.commit()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.commit()
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Embedder:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # ------------------------------------------------------------------ #
    # Retry-логика
    # ------------------------------------------------------------------ #
    def _embed_with_retry(self, texts: list[str]) -> list[list[float]]:
        """Вызов wrapper.embed с ретраями на 429 (rate limit) и 5xx (server error)."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self.wrapper.embed(texts, model=self.model)
            except GigaChatRateLimitError as exc:
                last_exc = exc
                retry_after = exc.retry_after or self.backoff_factor * (2**attempt)
                logger.warning(
                    "embed rate limit (429), attempt %d/%d, sleep %.2fs",
                    attempt + 1,
                    self.max_retries + 1,
                    retry_after,
                )
                time.sleep(retry_after)
            except GigaChatServerError as exc:
                last_exc = exc
                delay = self.backoff_factor * (2**attempt)
                logger.warning(
                    "embed server error (5xx), attempt %d/%d, sleep %.2fs",
                    attempt + 1,
                    self.max_retries + 1,
                    delay,
                )
                time.sleep(delay)
            except (GigaChatAuthError, GigaChatResponseError, GigaChatTimeoutError):
                # 4xx, таймаут, ошибка авторизации — не ретраим
                raise

        assert last_exc is not None
        raise last_exc

    # ------------------------------------------------------------------ #
    # Публичный API
    # ------------------------------------------------------------------ #
    def embed_texts(self, texts: Iterable[str]) -> list[list[float]]:
        """Возвращает эмбеддинги для списка текстов.

        Уже закэшированные тексты берутся из SQLite, остальные отправляются
        в GigaChat батчами с ретраями. Порядок результатов соответствует
        порядку входных текстов.
        """
        texts = list(texts)
        if not texts:
            return []

        results: list[list[float] | None] = [None] * len(texts)
        to_fetch: list[tuple[int, str]] = []

        # 1. Проверяем кэш
        for idx, text in enumerate(texts):
            cached = self._lookup_cache(text)
            if cached is not None:
                results[idx] = cached
            else:
                to_fetch.append((idx, text))

        if not to_fetch:
            return [r for r in results if r is not None]  # type: ignore[return-value]

        # 2. Батчим剩余щие запросы к API
        for start in range(0, len(to_fetch), self.batch_size):
            batch = to_fetch[start : start + self.batch_size]
            batch_texts = [text for _, text in batch]

            vectors = self._embed_with_retry(batch_texts)

            for (idx, _), vector in zip(batch, vectors, strict=False):
                results[idx] = vector
                text_for_cache = next(t for i, t in to_fetch if i == idx)
                self._store_cache(text_for_cache, vector)

        return [r for r in results if r is not None]  # type: ignore[return-value]

    def embed_chunk(self, chunk: Chunk) -> list[float]:
        """Эмбеддинг одного чанка (удобно при индексации)."""
        vectors = self.embed_texts([chunk.text])
        return vectors[0]
