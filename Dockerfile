FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_VERSION=2.1.1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_CACHE_DIR=/tmp/poetry-cache \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Устанавливаем Poetry
RUN pip install --no-cache-dir "poetry==$POETRY_VERSION"

# Зависимости отдельным слоем — переиспользуются при изменении кода.
COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root --no-cache

COPY . .

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
