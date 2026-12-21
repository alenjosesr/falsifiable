.PHONY: test lint fmt e2e diagrams shots

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .

diagrams:
	uv run python scripts/diagrams.py

shots:
	uv run python scripts/board_shots.py
