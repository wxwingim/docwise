# Архитектура docwise

> Заглушка. TODO(T5.1): описать архитектуру и вставить ASCII-схему
> `документы → ingestion → Chroma → retriever → GigaChat → API`.

## Слои

| Слой      | Пакет      | Ответственность                                              |
| --------- | ---------- | ------------------------------------------------------------ |
| Core      | `core/`    | Конфиг, логирование, клиент GigaChat, модели, ошибки, текст   |
| Ingestion | `ingestion/` | PDF/DOCX → текст → чанки → эмбеддинги → ChromaDB           |
| RAG       | `rag/`     | Ретрайв, реранк, генерация ответа со ссылками, refusal         |
| Eval      | `eval/`    | Прогон Golden Dataset, метрики, LLM-as-a-judge, отчёт           |
| API       | `api/`     | FastAPI: `POST /ask`, `GET /health`, Swagger                   |

## Поток данных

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

## Ключевые решения

См. [`adr/`](./adr) — Architecture Decision Records.
