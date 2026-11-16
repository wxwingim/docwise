"""Pydantic-схемы API: запрос, ответ, источники.

TODO(T4.2): описать и провалидировать схемы:
`AskRequest` (вопрос, опционально `top_k`), `AskResponse` (ответ, список
`Source` с `source`/`page`, флаги отказа, `latency_ms`, `tokens_used`),
`HealthResponse`. Ограничить длину вопроса, вопрос не должен быть пустым.
"""
