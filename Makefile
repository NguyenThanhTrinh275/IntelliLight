.PHONY: sync test lint format contracts

sync:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

contracts:
	uv run python -m intellilight_core.contracts --write
