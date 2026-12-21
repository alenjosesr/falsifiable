.PHONY: test lint fmt diagrams shots bump

test:
	uv run pytest -n auto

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

# make bump VERSION=0.2.0: the same version in every file that holds one
bump:
	uv run python scripts/release.py bump $(VERSION)
