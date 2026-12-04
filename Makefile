.DEFAULT_GOAL := help
PORT ?= 8766
ARGS ?=
TEST_PYTHON ?= .venv-launcher/bin/python
.PHONY: help roboscenario run setup check describe generate test lint
help:
	@printf '%s\n' 'make run        Open RoboScenario; first setup is automatic' 'make setup      Prepare the local app without starting it' 'make check      Show the local workspace' 'make describe   Show the supported programmed task' 'make generate   Generate a small batch directly (no browser)' 'make test lint  Development checks (install dev extras first)' 'PORT=8766 ARGS="--no-browser"'
roboscenario run:
	./roboscenario --port "$(PORT)" $(ARGS)
setup check:
	./roboscenario --check $(ARGS)
describe:
	./roboscenario describe
generate:
	./roboscenario generate --output runs/batch-$$(date -u +%Y%m%dT%H%M%S)-$$$$ --report $(ARGS)
test:
	$(TEST_PYTHON) -m pytest -q
lint:
	$(TEST_PYTHON) -m ruff check src tests scripts
	$(TEST_PYTHON) -m ruff format --check src tests scripts
