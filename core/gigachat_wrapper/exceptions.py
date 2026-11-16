class GigaChatWrapperError(Exception):
    """Базовое исключение обёртки. Всё, что не должно утекать наружу — оборачивается в него."""


class GigaChatAuthError(GigaChatWrapperError):
    """Ошибка авторизации: неверный ключ, истёк токен, не тот scope."""


class GigaChatRateLimitError(GigaChatWrapperError):
    """429 Too Many Requests. Содержит retry_after, если сервер его прислал."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class GigaChatTimeoutError(GigaChatWrapperError):
    """Таймаут запроса (connect/read)."""


class GigaChatResponseError(GigaChatWrapperError):
    """Сервер вернул ошибку, которую нет смысла ретраить (400, 402, 403, 404, 413)."""


class GigaChatServerError(GigaChatWrapperError):
    """5xx — временная ошибка сервера, можно ретраить."""
