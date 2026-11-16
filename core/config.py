"""Конфигурация приложения, читается из окружения (`.env`) и переменных среды.

TODO(T0.4, T4.4): реализовать загрузку настроек (pydantic-settings):
GigaChat-ключи, параметры чанкинга, путь Chroma, top-k и порог отсечения,
хост/порт API, уровень логирования. Значения по умолчанию — из `.env.example`.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    # GigaChat (обязательные primeiro — нет значения по умолчанию)
    credentials: str = ""

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # GigaChat (опциональные)
    chat_model: str = "GigaChat"
    timeout: float = 30.0
    max_retries: int = 3
    backoff_factor: float = 0.5
    scope: str = "GIGACHAT_API_PERS"
    base_url: str = "https://api.giga.chat/v1"
    model: str = "Embeddings"

    # ChromaDb
    chroma_persist_dir: str = "data/index"
    chroma_collection: str = "docwise"
    chunk_size: int = 500
    chunk_overlap: int = 50
    retriever_top_k: int = 5
    retriever_score_threshold: float = 0.3
    reranker_enabled: bool = False

    # Log
    log_level: str = "INFO"
    log_dir: str = "logs"
    request_log_file: str = "logs/requests.jsonl"

    @classmethod
    def from_env(cls, *, timeout: float | None = None) -> "Config":
        key = os.environ.get("GIGACHAT_API_KEY") or os.environ.get("GIGACHAT_CREDENTIALS")

        return cls(
            api_host=os.environ.get("API_HOST", "0.0.0.0"),
            api_port=os.environ.get("API_PORT", 8000),
            credentials=key,
            chat_model=os.environ.get("GIGACHAT_MODEL", "GigaChat"),
            timeout=timeout or float(os.environ.get("GIGACHAT_TIMEOUT_SEC", "30")),
            max_retries=int(os.environ.get("GIGACHAT_MAX_RETRIES", "3")),
            backoff_factor=float(os.environ.get("GIGACHAT_RETRY_BACKOFF_SEC", "0.5")),
            scope=os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            base_url=os.environ.get("GIGACHAT_BASE_URL", "https://api.giga.chat/v1"),
            model=os.environ.get("GIGACHAT_EMBEDDINGS_MODEL", "Embeddings"),
            chroma_persist_dir=os.environ.get("CHROMA_PERSIST_DIR", "data/index"),
            chroma_collection=os.environ.get("CHROMA_COLLECTION", "docwise"),
            chunk_size=os.environ.get("CHUNK_SIZE", 500),
            chunk_overlap=os.environ.get("CHUNK_OVERLAP", 50),
            retriever_top_k=os.environ.get("RETRIEVER_TOP_K", 5),
            retriever_score_threshold=os.environ.get("RETRIEVER_SCORE_THRESHOLD", 0.3),
            reranker_enabled=os.environ.get("RERANKER_ENABLED", False),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
            log_dir=os.environ.get("LOG_DIR", "logs"),
            request_log_file=os.environ.get("REQUEST_LOG_FILE", "logs/requests.jsonl"),
        )
