from contextlib import contextmanager
from logging import getLogger
from typing import Mapping, Sequence

from gigachat import AuthenticationError, BadRequestError, Chat, ForbiddenError, GigaChat, LengthFinishReasonError, Messages, ModelNotSpecifiedError, NotFoundError, RateLimitError, RequestEntityTooLargeError, ServerError
from gigachat.exceptions import UnprocessableEntityError
import httpx

from core.gigachat_wrapper.config import GigaChatConfig
from core.gigachat_wrapper.exceptions import (
    GigaChatAuthError,
    GigaChatRateLimitError,
    GigaChatTimeoutError,
    GigaChatResponseError,
    GigaChatServerError,
    GigaChatWrapperError,
)

logger = getLogger(__name__)


class GigaChatWrapper:
    def __init__(
        self,
        config: GigaChatConfig
    ):
        self.config = config
        self._client: GigaChat | None = None

    @property
    def client(self) -> GigaChat:
        if self._client is None:
            self._client = GigaChat(
                credentials=self.config.credentials,
                scope=self.config.scope,
                base_url=self.config.base_url,
                timeout=self.config.timeout,
                max_retries=self.config.max_retries,
                retry_backoff_factor=self.config.max_retries,
            )
        return self._client

    def __enter__(self) -> "GigaChatWrapper":
        _ = self.client
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    @contextmanager
    def _translate_errors(self):
        """Перебрасывает исключения gigachat SDK в доменные исключения обёртки."""
        try:
            yield
        except AuthenticationError as exc:
            raise GigaChatAuthError(str(exc)) from exc
        except RateLimitError as exc:
            raise GigaChatRateLimitError(str(exc), retry_after=exc.retry_after) from exc
        except ServerError as exc:
            raise GigaChatServerError(str(exc)) from exc
        except (
            BadRequestError,
            ForbiddenError,
            NotFoundError,
            RequestEntityTooLargeError,
            UnprocessableEntityError,
        ) as exc:
            raise GigaChatResponseError(str(exc)) from exc
        except LengthFinishReasonError as exc:
            raise GigaChatResponseError(
                "ответ обрезан по лимиту длины (finish_reason=length)"
            ) from exc
        except ModelNotSpecifiedError as exc:
            raise GigaChatResponseError(str(exc)) from exc
        except httpx.TimeoutException as exc:
            raise GigaChatTimeoutError(str(exc)) from exc

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
    ) -> tuple[str, dict]:
        """Возвращает текст ответа + usage"""
        chat_request = Chat(
            model=model or self.config.chat_model,
            messages=[Messages(**m) for m in messages],
            temperature=temperature,
        )
        with self._translate_errors():
            completion = self.client.chat(chat_request)

        choice = completion.choices[0]
        text = choice.message.content or ""
        usage = completion.usage
        usage_dict = (
            {
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "total_tokens": usage.total_tokens,
            }
            if usage is not None
            else {}
        )

        logger.debug(
            "gigachat.complete model=%s prompt_tokens=%s completion_tokens=%s total_tokens=%s",
            completion.model,
            usage.prompt_tokens if usage else None,
            usage.completion_tokens if usage else None,
            usage.total_tokens if usage else None,
        )
        return text, usage_dict

    def embed(
        self,
        texts: Sequence[str],
        *,
        model: str | None = None
    ) -> list[list[float]]:
        """Возвращает эмбеддинги для списка текстов."""
        with self._translate_errors():
            result = self.client.embeddings(
                texts=list(texts),
                model=model or self.config.model
            )
        return [item.embedding for item in result.data]