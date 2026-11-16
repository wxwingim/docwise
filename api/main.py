"""FastAPI-приложение docwise.

TODO(T4.1, T4.3): реализовать:
- `POST /ask` — вопрос → ответ + источники;
- `GET /health` — статус сервиса и готовности индекса;
- Swagger UI на `/docs`;
- CORS, обработка ошибок в JSON-виде, lifespan-инициализация индекса.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from core.gigachat_wrapper.client import GigaChatWrapper
from core.gigachat_wrapper.config import GigaChatConfig

gw: GigaChatWrapper | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global gw
    config = GigaChatConfig.from_env()
    gw = GigaChatWrapper(config=config)
    _ = gw.client
    yield
    gw.close()


# TODO(T4.1): подключить роутеры /ask и /health.
app = FastAPI(
    title="docwise",
    description="RAG-ассистент по внутренней документации (GigaChat + ChromaDB)",
    version="0.1.0",
    lifespan=lifespan,
)
