"""CLI индексации: `python -m ingestion.build_index --path data/docs`.

Реализует (T1.5):
- обход каталога с PDF/DOCX, пропуск уже проиндексированных файлов;
- прогон parser → chunker → embedder → store;
- сводка в stdout: файлов, чанков, времени, стоимости токенов;
- флаги --path, --force, --collection.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from core.config import Config
from core.gigachat_wrapper.client import GigaChatWrapper
from core.gigachat_wrapper.config import GigaChatConfig
from ingestion.chunker import DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP, chunk_document
from ingestion.embedder import Embedder
from ingestion.parser import extract_file
from ingestion.store import ChromaDbWrapper

SUPPORTED_SUFFIXES = {".pdf", ".docx"}

logger = logging.getLogger(__name__)


def discover_files(path: Path) -> list[Path]:
    """Рекурсивно находит все PDF и DOCX файлы в каталоге."""
    files: list[Path] = []
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES:
            files.append(p)
    return files


def _is_indexed(store: ChromaDbWrapper, source: str) -> bool:
    """Проверяет, есть ли в kolekciс хотя бы один чанк данного источника."""
    try:
        result = store.collection.get(where={"source": source}, limit=1)
        ids = result.get("ids", []) or []
        return len(ids) > 0
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось проверить индексацию %s: %s", source, exc)
        return False


def build_index(
    path: Path,
    *,
    force: bool = False,
    collection: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_OVERLAP,
) -> dict:

    config = Config.from_env()
    persist_dir = config.chroma_persist_dir
    collection_name = collection or config.chroma_collection

    gw = GigaChatWrapper(config=GigaChatConfig.from_env())
    embedder = Embedder(gw)
    store = ChromaDbWrapper(
        config,
        collection_name=collection_name,
        persist_dir=persist_dir,
    )

    files = discover_files(path)
    total_files = len(files)
    skipped_files = 0
    processed_files = 0
    chunks_added = 0
    total_tokens = 0
    errors: list[str] = []

    start_time = time.time()

    with gw, store:
        for file_path in files:
            source = str(file_path)

            if not force and _is_indexed(store, source):
                skipped_files += 1
                logger.info("Пропуск (уже в индексе): %s", source)
                continue

            try:
                # 1. Парсинг: PDF/DOCX → Document
                document = extract_file(file_path)

                # 2. Чанкинг: Document → Chunk[]
                chunks = chunk_document(document, chunk_size=chunk_size, overlap=chunk_overlap)
                if not chunks:
                    logger.warning("Нет чанков для индексации: %s", source)
                    continue

                # 3. Эмбеддинги: тексты → векторы
                texts = [c.text for c in chunks]
                embeddings = embedder.embed_texts(texts)

                # 4. Запись в Chroma
                if force:
                    store.delete_by_source(source)
                added = store.add_chunks(chunks, embeddings)

                processed_files += 1
                chunks_added += added
                total_tokens += sum(int(c.metadata.get("token_count", 0)) for c in chunks)

                logger.info(
                    "Проиндексирован: %s (всего чанков: %d, новых: %d)",
                    source,
                    len(chunks),
                    added,
                )

            except Exception as exc:  # noqa: BLE001
                msg = f"{source}: {exc}"
                errors.append(msg)
                logger.error("Ошибка индексации %s", msg, exc_info=True)

    elapsed = time.time() - start_time

    summary = {
        "files_found": total_files,
        "files_processed": processed_files,
        "files_skipped": skipped_files,
        "chunks_added": chunks_added,
        "total_tokens": total_tokens,
        "elapsed_sec": round(elapsed, 2),
        "errors": errors,
    }

    # ------------------------------------------------------------------ #
    # Сводка в stdout
    # ------------------------------------------------------------------ #
    print()
    print("=" * 54)
    print("ИНДЕКСАЦИЯ ЗАВЕРШЕНА")
    print("=" * 54)
    print(f"Файлов найдено:     {total_files}")
    print(f"Обработано:         {processed_files}")
    print(f"Пропущено (в индексе): {skipped_files}")
    print(f"Чанков добавлено:   {chunks_added}")
    print(f"Всего токенов:      {total_tokens}")
    print(f"Время:              {elapsed:.2f} сек")
    print("Стоимость эмбеддингов: 0 (GigaChat Embeddings бесплатно)")
    if errors:
        print(f"Ошибок:              {len(errors)}")
        for err in errors:
            print(f"  - {err}")
    print("=" * 54)
    print()

    return summary


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    arg_parser = argparse.ArgumentParser(description="Индексация документов в ChromaDB (T1.5)")
    arg_parser.add_argument(
        "--path",
        type=Path,
        default=Path("data/docs"),
        help="Путь к каталогу с документами (по умолчанию: data/docs)",
    )
    arg_parser.add_argument(
        "--force",
        action="store_true",
        help="Переиндексировать все файлы, даже если уже в Chroma",
    )
    arg_parser.add_argument(
        "--collection",
        type=str,
        default=None,
        help="Имя kolekciс Chroma (по умолчанию из CHROMA_COLLECTION / .env)",
    )
    arg_parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"Размер чанка в токенах (по умолчанию: {DEFAULT_CHUNK_SIZE})",
    )
    arg_parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=DEFAULT_OVERLAP,
        help=f"Перекрытие чанков в токенах (по умолчанию: {DEFAULT_OVERLAP})",
    )

    args = arg_parser.parse_args()

    if not args.path.exists():
        print(f"Ошибка: путь не существует: {args.path}", file=sys.stderr)
        sys.exit(1)
    if not args.path.is_dir():
        print(f"Ошибка: путь не является каталогом: {args.path}", file=sys.stderr)
        sys.exit(1)

    build_index(
        args.path,
        force=args.force,
        collection=args.collection,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
    )


if __name__ == "__main__":
    main()
