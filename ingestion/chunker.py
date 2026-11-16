"""Чанкер: нарезка текста на перекрывающиеся фрагменты с метаданными.

TODO(T1.2): реализовать чанкинг по токенам (~500) с перекрытием (~50),
сохраняя в каждом чанке `source`, `page`, `chunk_id`, заголовок раздела
и позицию в документе. Учитывать границы абзацев, чтобы не резать
предложения посередине.
"""

import re
import uuid

from core.models import Block, BlockType, Chunk, Document, Page


DEFAULT_CHUNK_SIZE = 500   # целевой размер чанка в токенах
DEFAULT_OVERLAP = 50       # перекрытие между соседними чанками в токенах

def count_tokens(text: str):
    """Приближённый подсчёт токенов.

    Без внешней библиотеки tiktoken считаем токен как слово или отдельный
    знак препинания. Достаточно для ориентировочного размера чанка.
    Позже можно заменить на реальный токенизатор GigaChat/tiktoken.
    """
    if not text or not text.strip():
        return 0
    tokens = re.findall(r"\w+|[^\w\s]", text, re.UNICODE)
    return len(tokens)


def _split_sentences(text: str) -> list[str]:
    """Разбивает текст на предложения по знакам . ! ? с пробелом после."""
    if not text.strip():
        return []
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _emit_chunk(
    chunks: list[Chunk],
    document: Document,
    page: Page,
    texts: list[str],
    section: str,
    char_start: int,
) -> None:
    """Создаёт один Chunk из накопленных абзацев и добавляет в список."""
    if not texts:
        return
    full_text = "\n".join(texts).strip()
    if not full_text:
        return
    chunks.append(
        Chunk(
            chunk_id=str(uuid.uuid4()),
            text=full_text,
            source=document.source,
            page=page.number,
            metadata={
                "section": section,
                "char_start": char_start,
                "char_end": char_start + len(full_text),
                "format": document.format,
                "token_count": count_tokens(full_text),
            },
        )
    )


def _take_overlap(texts: list[str], overlap_tokens: int) -> list[str]:
    """Возвращает хвост списка текстов суммарно ~overlap_tokens токенов.

    Используется для перекрытия: конец предыдущего чанка становится
    началом следующего.
    """
    if overlap_tokens <= 0 or not texts:
        return []
    result: list[str] = []
    acc = 0
    for text in reversed(texts):
        t = count_tokens(text)
        if acc + t > overlap_tokens and result:
            break
        result.insert(0, text)
        acc += t
    return result


def chunk_document(
    document: Document,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """Нарезает Document на чанки с перекрытием.

    Args:
        document: Документ из парсера (Document со страницами и блоками).
        chunk_size: Целевой размер чанка в токенах (по умолчанию 500).
        overlap: Перекрытие между соседними чанками в токенах (по умолчанию 50).

    Returns:
        Список Chunk. metadata содержит:
        - section — заголовок раздела, действующий на этот фрагмент
        - char_start / char_end — позиция символов в тексте страницы
        - format — pdf или docx
        - token_count — сколько токенов в чанке
    """
    chunks: list[Chunk] = []

    for page in document.pages:
        current_section = ""          # заголовок раздела, действующий сейчас
        buffer_texts: list[str] = []  # накопленные абзацы для текущего чанка
        buffer_tokens = 0             # суммарные токены в буфере
        char_cursor = 0               # смещение символа в тексте страницы

        for block in page.blocks:
            if block.type == BlockType.HEADING and block.text.strip():
                current_section = block.text.strip()

            if block.type != BlockType.TEXT or not block.text.strip():
                continue

            text = block.text.strip()
            text_tokens = count_tokens(text)

            # Variant 1: один абзац больше всего чанка
            if text_tokens > chunk_size:
                if buffer_texts:
                    _emit_chunk(
                        chunks=chunks,
                        document=document,
                        page=page,
                        texts=buffer_texts,
                        section=current_section,
                        char_start=char_cursor
                    )
                    buffer_texts = []
                    buffer_tokens = 0

                sentences = _split_sentences(text)
                group: list[str] = []
                group_tokens = 0

                for sentence in sentences:
                    sentence_tokens = count_tokens(sentence)
                    if group_tokens + sentence_tokens > chunk_size and group:
                        group_text = " ".join(group)
                        chunks.append(
                            Chunk(
                                chunk_id=str(uuid.uuid4()),
                                text=group_text,
                                source=document.source,
                                page=page.number,
                                metadata={
                                    "section": current_section,
                                    "char_start": char_cursor,
                                    "char_end": char_cursor + len(group_text),
                                    "format": document.format,
                                    "token_count": group_tokens,
                                    "split_from_long_paragraph": True,
                                },
                            )
                        )
                        # Перекрытие: конец предыдущей группы + новое предложение
                        overlap_texts = _take_overlap(group, overlap)
                        group = overlap_texts + [sentence]
                        group_tokens = count_tokens(" ".join(group))
                    else:
                        group.append(sentence)
                        group_tokens += sentence_tokens

                    char_cursor += len(sentence) + 1

                # Остаток группы
                if group:
                    group_text = " ".join(group)
                    chunks.append(
                        Chunk(
                            chunk_id=str(uuid.uuid4()),
                            text=group_text,
                            source=document.source,
                            page=page.number,
                            metadata={
                                "section": current_section,
                                "char_start": char_cursor,
                                "char_end": char_cursor + len(group_text),
                                "format": document.format,
                                "token_count": group_tokens,
                                "split_from_long_paragraph": True,
                            },
                        )
                    )
                continue

            # Variant 2: добавление абзаца превышает лимит
            if buffer_tokens + text_tokens > chunk_size and buffer_texts:
                _emit_chunk(
                    chunks, document, page, buffer_texts, current_section, char_cursor
                )
                # Новый буфер с перекрытием от предыдущего чанка
                overlap_texts = _take_overlap(buffer_texts, overlap)
                buffer_texts = overlap_texts + [text]
                buffer_tokens = count_tokens("\n".join(buffer_texts))
                char_cursor += len(text) + 1
            else:
                buffer_texts.append(text)
                buffer_tokens += text_tokens
                char_cursor += len(text) + 1

        # --- Конец страницы: сбросим остаток буфера ---
        if buffer_texts:
            _emit_chunk(
                chunks=chunks,
                document=document,
                page=page,
                texts=buffer_texts,
                section=current_section,
                char_start=char_cursor
            )
    
    return chunks



def chunk_text(
    text: str,
    *,
    source: str,
    page: int = 1,
    section: str = "",
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """Утилита: нарезать произвольный текст без Document/parser.

    Удобно для быстрой проверки или если текст пришёл не из PDF/DOCX.
    """
    doc = Document(
        source=source,
        format="txt",
        pages=[
            Page(
                number=page,
                blocks=[
                    Block(
                        type=BlockType.TEXT,
                        text=text,
                        metadata={"section": section},
                    )
                ],
                text=text,
            )
        ],
    )
    return chunk_document(doc, chunk_size=chunk_size, overlap=overlap)