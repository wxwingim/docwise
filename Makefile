# Частые команды проекта. `make help` — список целей.

.DEFAULT_GOAL := help
POETRY ?= poetry

.PHONY: help install install-dev index serve test test-cov lint fmt typecheck eval report clean docker-build docker-up docker-down

help:  ## Показать список целей
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install:  ## Установить runtime-зависимости
	$(POETRY) install --only main

install-dev:  ## Установить runtime + dev-зависимости
	$(POETRY) install

index:  ## Проиндексировать документы из data/docs
	$(POETRY) run python -m ingestion.build_index --path data/docs

serve:  ## Запустить API локально
	$(POETRY) run uvicorn api.main:app --reload --host 0.0.0.0 --port 8000

test:  ## Прогнать тесты
	$(POETRY) run pytest

test-cov:  ## Прогнать тесты с покрытием
	$(POETRY) run pytest --cov=core --cov=ingestion --cov=rag --cov=api --cov=eval --cov-report=term-missing

lint:  ## Проверить стиль (ruff)
	$(POETRY) run ruff check .

fmt:  ## Отформатировать код (ruff)
	$(POETRY) run ruff format .

typecheck:  ## Проверить типы (mypy)
	$(POETRY) run mypy core ingestion rag api eval

eval:  ## Прогнать Golden Dataset
	$(POETRY) run python -m eval.run_eval

report:  ## Пересобрать eval/report.md
	$(POETRY) run python -m eval.report

clean:  ## Удалить кэши и артефакты
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
	rm -f eval/results.json

docker-build:  ## Собрать Docker-образ
	docker compose build

docker-up:  ## Поднять API одной командой
	docker compose up -d

docker-down:  ## Остановить контейнеры
	docker compose down
