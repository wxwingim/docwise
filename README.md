# docwise

Внутренний RAG-ассистент по документации: GigaChat + ChromaDB. Отвечает
**только** по загруженным документам, указывает источники, отказывается
отвечать, если ответа в корпусе нет, и измеряет качество на Golden Dataset.

> Статус: структура проекта создана по [ТЗ](./docs/TZ.md), реализация — в процессе.

---

## 1. Что это и какую боль решает

Корпоративная документация (регламенты, инструкции по охране труда, описания
API) лежит в PDF и DOCX. Читать её целиком — дорого, а искать глазами по
десяткам страниц — медленно, причём вопрос «а что у нас написано про
перерыв?» требует точной цитаты, а не пересказа. `docwise` поднимает локальный
RAG-сервис: документы индексируются в векторную БД, а вопрос превращается в
ответ со ссылками на конкретные страницы. Если ответа в документах нет —
система прямо говорит об этом, а не додумывает.

## 2. Архитектура

```
data/docs/*.pdf|docx
        │
        ▼
  ingestion.parser ──▶ ingestion.chunker ──▶ ingestion.embedder ──▶ ingestion.store
                                                                            │
                                                                            ▼
                                                                    ChromaDB (data/index)
                                                                            │
   POST /ask ──▶ rag.retriever ──▶ rag.reranker ──▶ rag.generator (GigaChat) ──▶ ответ + источники
                        │                                        │
                        └──────────── rag.pipeline ─────────────┴──▶ logs/requests.jsonl
```

| Слой      | Пакет       | Ответственность                                             |
| --------- | ----------- | ----------------------------------------------------------- |
| Core      | `core/`     | Конфиг, логирование, клиент GigaChat, модели, ошибки, текст |
| Ingestion | `ingestion/`| PDF/DOCX → текст → чанки → эмбеддинги → ChromaDB             |
| RAG       | `rag/`      | Ретрайв, реранк, генерация ответа со ссылками, refusal       |
| Eval      | `eval/`     | Прогон Golden Dataset, метрики, LLM-as-a-judge, отчёт         |
| API       | `api/`      | FastAPI: `POST /ask`, `GET /health`, Swagger                 |

Подробнее — в [`docs/architecture.md`](./docs/architecture.md).

## 3. Быстрый старт

```bash
# 1. Зависимости и настройки
poetry install && cp .env.example .env   # вписать GIGACHAT_API_KEY или GIGACHAT_CREDENTIALS
# (опционально) использовать виртуальное окружение в корне проекта:
# poetry config virtualenvs.in-project true

# 2. Индексация документов (класть в data/docs/)
make index

# 3. Запуск API
make serve        # или: docker compose up -d
```

Swagger UI: <http://localhost:8000/docs> · Проверка: `curl localhost:8000/health`

```bash
curl -X POST localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question": "Какой срок хранения документов?"}'
```

## 4. Результаты Eval: «до/после»

> TODO(T3.3, T3.4): таблица появится после прогона Golden Dataset.
> Целевые значения зафиксированы в [`docs/metrics.md`](./docs/metrics.md).

| Метрика                   | Baseline | После улучшения | Цель |
| ------------------------- | -------- | ---------------- | ---- |
| Context Precision (top-3) | TODO     | TODO             | ≥ 0.80 |
| Faithfulness              | TODO     | TODO             | ≥ 0.85 |
| Refusal accuracy          | TODO     | TODO             | ≥ 0.80 |
| p95 latency (ms)          | TODO     | TODO             | ≤ 3000 |

Прогон: `make eval` → сырые результаты в `eval/results.json`, отчёт в
[`eval/report.md`](./eval/report.md).

## 5. Инженерные компромиссы

| Решение                        | Почему                                                       | Отвергнуто                             |
| ------------------------------ | ------------------------------------------------------------ | -------------------------------------- |
| ChromaDB, а не FAISS           | `pip install`, без отдельной инфраструктуры, персистентность  | Milvus/Qdrant — требуют сервиса       |
| GigaChat API                   | Бесплатно и легально доступен в РФ, единый LLM + эмбеддинги   | OpenAI/Anthropic — недоступны/платны   |
| Свой eval, а не Ragas/DeepEval | Минимум зависимостей, полный контроль над рубрикой            | Тяжёлые зависимости, свой LLM-as-a-judge |
| UI вне scope                   | Интерфейс — Swagger, фокус на качестве ответов                | React/Vue — расползание scope         |

TODO(T5.1): детализировать — почему такой chunk size, что не стали делать и почему.

## 6. Ограничения и roadmap

**Ограничения**

- Корпус — текстовые PDF/DOCX; сканы (OCR) вне scope.
- Ответы зависят от доступности GigaChat API; при недоступности — fallback.
- Векторный поиск один (dense); гибридный — в roadmap.

**Roadmap**

- [ ] Reranker и hybrid search, сравнение «до/после» (T2.2, T3.4).
- [ ] Кэширование ответов и эмбеддингов в SQLite (митигация риска по лимитам).
- [ ] Переоценка качества чанкинга на реальном корпусе.
- [ ] CI: `ruff` + `mypy` + `pytest` на каждый PR.

## Структура репозитория

```
docwise/
├── core/           # конфиг, логирование, GigaChat-клиент, модели, ошибки
├── ingestion/      # parser, chunker, embedder, store, build_index (CLI)
├── rag/            # retriever, reranker, generator, pipeline
├── api/            # FastAPI: main, schemas
├── eval/           # run_eval, metrics, judge, report
├── tests/          # pytest: parser, chunker, retriever, generator, api, metrics
├── data/
│   ├── docs/       # корпус (PDF/DOCX) — не коммитится
│   ├── index/      # ChromaDB — не коммитится
│   └── golden_dataset.json
├── docs/           # ТЗ, метрики, архитектура, ADR
├── logs/           # JSON-логи запросов — не коммитится
├── .env.example
├── Dockerfile / docker-compose.yml
├── Makefile
├── poetry.lock   # зафиксированные версии зависимостей
└── pyproject.toml
```

## Команды

| Команда                     | Действие                          |
| --------------------------- | --------------------------------- |
| `poetry install`            | Установить runtime-зависимости    |
| `make install-dev`          | Установить runtime + dev-зависимости (pytest, ruff, mypy) |
| `make index`                | Проиндексировать `data/docs/`      |
| `make serve`                | Запустить API (Swagger на `/docs`) |
| `make test`                 | Прогнать тесты                    |
| `make eval`                 | Прогнать Golden Dataset            |
| `make lint` / `make typecheck` | Ruff / mypy                    |

## Лицензия

[MIT](./LICENSE)

