.PHONY: install test lint evaluate smoke run

install:
	python -m pip install -e '.[dev]'

test:
	python -m pytest --cov=app --cov-report=term-missing

lint:
	python -m ruff check app tests scripts

evaluate:
	python -m app.evaluation --output artifacts/evaluation-report.json

smoke:
	python scripts/smoke_test.py

run:
	python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
