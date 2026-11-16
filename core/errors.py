"""Иерархия исключений приложения.

TODO(T2.4): завести доменные ошибки, чтобы API и пайплайн могли отличать
ожидаемые ситуации (нет ответа в документах, недоступен LLM, таймаут)
от программных сбоев: `DocwiseError` (базовый), `LLMError`, `LLMTimeout`,
`LLMRateLimit`, `IndexNotReadyError`, `EmbeddingError`.
"""


class DocwiseError(Exception):
    """"""


class LLMError(DocwiseError):
    """"""


class LLMTimeout(DocwiseError):
    """"""


class LLMRateLimit(DocwiseError):
    """"""


class IndexNotReadyError(DocwiseError):
    """"""


class EmbeddingError(DocwiseError):
    """"""
