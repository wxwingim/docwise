import os
from dataclasses import dataclass

from core.gigachat_wrapper.exceptions import GigaChatAuthError


@dataclass(frozen=True)
class GigaChatConfig:
    credentials: str
    chat_model: str = "GigaChat"
    timeout: float = 30.0
    max_retries: int = 3
    backoff_factor: float = 0.5
    scope: str = "GIGACHAT_API_PERS"
    base_url: str = "https://api.giga.chat/v1"
    model: str = "Embeddings"

    @classmethod
    def from_env(cls, *, timeout: float | None = None) -> "GigaChatConfig":
        key = os.environ.get("GIGACHAT_API_KEY") or os.environ.get("GIGACHAT_CREDENTIALS")
        if not key:
            raise GigaChatAuthError(
                "GIGACHAT_CREDENTIALS не задан в переменных окружения"
            )
        return cls(
            credentials=key,
            chat_model=os.environ.get("GIGACHAT_MODEL", "GigaChat"),
            timeout=timeout or float(os.environ.get("GIGACHAT_TIMEOUT_SEC", "30")),
            max_retries=int(os.environ.get("GIGACHAT_MAX_RETRIES", "3")),
            backoff_factor=float(os.environ.get("GIGACHAT_RETRY_BACKOFF_SEC", "0.5")),
            scope=os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS"),
            base_url=os.environ.get("GIGACHAT_BASE_URL", "https://api.giga.chat/v1"),
            model=os.environ.get("GIGACHAT_EMBEDDINGS_MODEL", "Embeddings"),
        )