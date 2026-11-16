"""Юнит-тесты эмбеддера (T1.3).

Покрывает:
- батчевый вызов с ограничением размера батча;
- retry при ошибке/429 и экспоненциальную задержку;
- таймаут и корректный проброс доменной ошибки;
- кэширование одинаковых текстов.
"""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.gigachat_wrapper.exceptions import (
    GigaChatAuthError,
    GigaChatRateLimitError,
    GigaChatServerError,
    GigaChatTimeoutError,
)
from ingestion.embedder import Embedder


def _make_embedder(wrapper: MagicMock, tmp_path: Path | None = None, **kwargs) -> Embedder:
    wrapper.config.model = kwargs.pop("model", "test-embedding-model")
    if tmp_path is not None and "cache_path" not in kwargs:
        kwargs["cache_path"] = str(tmp_path / "embed_cache.sqlite")
    return Embedder(wrapper=wrapper, **kwargs)


def test_embed_texts_batching_respects_batch_size(tmp_path: Path) -> None:
    """Батчи не превышают batch_size."""
    wrapper = MagicMock()
    wrapper.embed.return_value = [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]
    embedder = _make_embedder(wrapper, tmp_path, batch_size=2)

    texts = ["a", "b", "c"]
    result = embedder.embed_texts(texts)

    assert len(result) == 3
    # Вызван 2 раза: батч из 2 + батч из 1
    assert wrapper.embed.call_count == 2
    first_call_args = wrapper.embed.call_args_list[0][0][0]
    second_call_args = wrapper.embed.call_args_list[1][0][0]
    assert len(first_call_args) == 2
    assert len(second_call_args) == 1


def test_embed_texts_single_batch_when_small(tmp_path: Path) -> None:
    """Малое число текстов → один вызов."""
    wrapper = MagicMock()
    wrapper.embed.return_value = [[0.1, 0.2]]
    embedder = _make_embedder(wrapper, tmp_path, batch_size=10)

    result = embedder.embed_texts(["solo"])
    assert len(result) == 1
    assert wrapper.embed.call_count == 1


def test_embed_texts_empty_returns_empty(tmp_path: Path) -> None:
    """Пустой список → пустой результат без вызовов к API."""
    wrapper = MagicMock()
    embedder = _make_embedder(wrapper, tmp_path)

    assert embedder.embed_texts([]) == []
    wrapper.embed.assert_not_called()


def test_embed_texts_retry_on_rate_limit(tmp_path: Path) -> None:
    """429 → ретраи с экспоненциальной задержкой, затем успех."""
    wrapper = MagicMock()
    wrapper.embed.side_effect = [
        GigaChatRateLimitError("rate limited", retry_after=0.01),
        [[0.1, 0.2]],
    ]
    embedder = _make_embedder(wrapper, tmp_path, max_retries=3, backoff_factor=0.01)

    start = time.time()
    result = embedder.embed_texts(["text"])
    elapsed = time.time() - start

    assert result == [[0.1, 0.2]]
    assert wrapper.embed.call_count == 2
    assert elapsed >= 0.01  # была задержка retry_after


def test_embed_texts_retry_on_server_error(tmp_path: Path) -> None:
    """5xx → ретраи с экспоненциальной задержкой."""
    wrapper = MagicMock()
    wrapper.embed.side_effect = [
        GigaChatServerError("internal error"),
        [[0.1, 0.2]],
    ]
    embedder = _make_embedder(wrapper, tmp_path, max_retries=3, backoff_factor=0.01)

    result = embedder.embed_texts(["text"])
    assert result == [[0.1, 0.2]]
    assert wrapper.embed.call_count == 2


def test_embed_texts_auth_error_not_retried(tmp_path: Path) -> None:
    """4xx auth → не ретраится, пробрасывается как есть."""
    wrapper = MagicMock()
    wrapper.embed.side_effect = GigaChatAuthError("bad key")
    embedder = _make_embedder(wrapper, tmp_path, max_retries=3)

    with pytest.raises(GigaChatAuthError):
        embedder.embed_texts(["text"])
    assert wrapper.embed.call_count == 1  # без ретраев


def test_embed_texts_timeout_not_retried(tmp_path: Path) -> None:
    """Таймаут → не ретраится, пробрасывается как есть."""
    wrapper = MagicMock()
    wrapper.embed.side_effect = GigaChatTimeoutError("timeout")
    embedder = _make_embedder(wrapper, tmp_path, max_retries=3)

    with pytest.raises(GigaChatTimeoutError):
        embedder.embed_texts(["text"])
    assert wrapper.embed.call_count == 1


def test_embed_texts_exhausts_retries_then_raises(tmp_path: Path) -> None:
    """Все ретраи исчерпаны → последнее исключение пробрасывается."""
    wrapper = MagicMock()
    wrapper.embed.side_effect = GigaChatServerError("always fails")
    embedder = _make_embedder(wrapper, tmp_path, max_retries=2, backoff_factor=0.01)

    with pytest.raises(GigaChatServerError):
        embedder.embed_texts(["text"])
    assert wrapper.embed.call_count == 3  # 1 первичный + 2 ретрая


def test_embed_texts_caching(tmp_path: Path) -> None:
    """Кэширование: при повторном вызове с теми же текстами API не вызывается."""
    wrapper = MagicMock()
    wrapper.embed.return_value = [[0.1, 0.2, 0.3]] * 3
    cache_path = str(tmp_path / "embed_cache.sqlite")
    embedder = _make_embedder(wrapper, cache_path=cache_path)

    # Первый вызов: 3 уникальных текста → 3 вектора, 1 вызов API
    result = embedder.embed_texts(["a", "b", "c"])
    assert len(result) == 3
    assert wrapper.embed.call_count == 1

    # Второй вызов с теми же текстами → всё из кэша, API не вызывается
    result2 = embedder.embed_texts(["a", "b", "c"])
    assert len(result2) == 3
    assert wrapper.embed.call_count == 1  # не увеличилось


def test_embed_chunk_delegates_to_embed_texts(tmp_path: Path) -> None:
    """embed_chunk вызывает embed_texts с одним текстом."""
    wrapper = MagicMock()
    wrapper.embed.return_value = [[0.5, 0.5]]
    embedder = _make_embedder(wrapper, tmp_path)

    from core.models import Chunk

    chunk = Chunk(chunk_id="c1", text="hello", source="x.pdf", page=1)
    vector = embedder.embed_chunk(chunk)

    assert vector == [0.5, 0.5]
    wrapper.embed.assert_called_once_with(["hello"], model=embedder.model)
