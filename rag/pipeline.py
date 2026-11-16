"""Пайплайн RAG: вопрос → retrieval → генерация → ответ со ссылками.

TODO(T2.4, T2.5): реализовать склейку шагов, обработку ошибок (таймаут,
rate limit, retry с экспоненциальной задержкой, fallback-ответ при
недоступности API) и JSON-логирование каждого запроса с полями
`question`, `retrieved_chunks`, `answer`, `tokens_used`, `latency_ms`.
"""
