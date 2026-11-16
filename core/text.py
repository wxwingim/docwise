"""Нормализация «грязного» текста из PDF/DOCX.

TODO(T1.1): реализовать чистку: склейка переносов строк по дефису,
удаление колонтитулов/нумерации страниц, нормализация пробелов и
неразрывных пробелов, дедупликация повторяющихся строк.
"""

import re
import unicodedata


_HYPHEN_BREAK_RE = re.compile(r"(\w)-\s*\n\s*(\w)", re.UNICODE)

# Все виды «пробельных» символов, которые стоит привести к обычному пробелу
_SPACE_CHARS = re.compile(
    r"[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]",  # NBSP, en/em spaces, thin spaces и т.д.
)

# Мягкий перенос (soft hyphen) — удаляем полностью, он невидим
_SOFT_HYPHEN = re.compile(r"\u00ad")

# Множественные пробелы/табы (но не переводы строк — их обрабатываем отдельно)
_HORIZONTAL_WS = re.compile(r"[ \t]{2,}")

# Пробелы вокруг переводов строк
_WS_AROUND_NL = re.compile(r"[ \t]*\n[ \t]*")

# Пустые строки (2+ переводов строки подряд)
_BLANK_LINES = re.compile(r"\n{3,}")

def clean(text: str) -> str:
    '''
    очистку «грязного» текста
    '''
    return normalize_whitespace(
        clean_headers_footers(
            join_hyphenated_lines(
                text
            )
        )
    )


def normalize_whitespace(text: str, *, keep_blank_lines: bool = False) -> str:
    """
    Нормализует пробелы в тексте, извлечённом из PDF/DOCX.
    
    - Все виды неразрывных/узких пробелов -> обычный пробел.
    - Мягкий перенос (soft hyphen) -> удаляется.
    - Множественные горизонтальные пробелы -> один.
    - Пробелы вокруг переводов строк -> убираются.
    - 3+ переводов строки подряд -> 1 пустая строка (или 1 перевод, если keep_blank_lines=False).
    - Начало/конец текста -> без пробелов.
    """
    if not text:
        return ""

    # 1. Unicode-нормализация (NFKC схлопывает некоторые экзотические формы)
    #    Внимание: NFKC меняет некоторые символы (например, лигатуры), 
    #    если это нежелательно — используй NFC.
    text = unicodedata.normalize("NFKC", text)

    # 2. Неразрывные и экзотические пробелы -> обычный пробел
    text = _SPACE_CHARS.sub(" ", text)

    # 3. Мягкий перенос — удалить
    text = _SOFT_HYPHEN.sub("", text)

    # 4. Множественные горизонтальные пробелы -> один
    text = _HORIZONTAL_WS.sub(" ", text)

    # 5. Пробелы вокруг переводов строк убрать
    text = _WS_AROUND_NL.sub("\n", text)

    # 6. Схлопнуть пустые строки
    if keep_blank_lines:
        text = _BLANK_LINES.sub("\n\n", text)
    else:
        text = _BLANK_LINES.sub("\n", text)

    # 7. Обрезать края
    return text.strip()


def clean_headers_footers(
    text: str,
    *,
    header_patterns: list[str] | None = None,
    footer_patterns: list[str] | None = None,
    page_num_patterns: list[str] | None = None,
    min_line_len: int = 3,
) -> str:
    """
    Удаляет строки, похожие на колонтитулы и номера страниц.
    
    Эвристики:
    - Номер страницы: строка состоит только из цифр (опционально с дефисами/точками).
    - Колонтитул: совпадение с заданными regex-паттернами.
    - Слишком короткие строки в начале/конце страницы — потенциальные артефакты.
    """
    # Дефолтные паттерны для номеров страниц
    if page_num_patterns is None:
        page_num_patterns = [
            r"^\s*\d+\s*$",           # "5", " 12 "
            r"^\s*[–-]\s*\d+\s*[–-]\s*$",  # "- 5 -"
            r"^\s*\d+\s*/\s*\d+\s*$",  # "5 / 100"
            r"^\s*Page\s+\d+(\s+of\s+\d+)?\s*$",  # "Page 5 of 100"
            r"^\s*Стр\.?\s*\d+\s*$",   # "Стр. 5"
        ]
    
    patterns = page_num_patterns + (header_patterns or []) + (footer_patterns or [])
    compiled = [re.compile(p, re.IGNORECASE) for p in patterns]
    
    lines = text.splitlines()
    cleaned: list[str] = []
    
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        
        # Проверка на совпадение с паттернами
        if any(pat.fullmatch(stripped) for pat in compiled):
            continue
        
        # Эвристика: очень короткая строка (< min_line_len) в начале/конце
        # может быть артефактом — но это рискованно, пропускаем только если она изолирована
        cleaned.append(stripped)
    
    return "\n".join(cleaned)


def join_hyphenated_lines(text: str) -> str:
    """
    Склеивает слова, разорванные переносом по дефису:
        'инфор-\nматика' -> 'информатика'
    Легитимные дефисы внутри строки ('из-за') не затрагиваются,
    т.к. требуем перевод строки сразу после дефиса.
    """
    return _HYPHEN_BREAK_RE.sub(r"\1\2", text)