.DEFAULT_GOAL := help
PORT ?= 8766
ARGS ?=
ROOM ?= studio_apartment
PAYLOAD_KG ?= 0.5
TEST_PYTHON ?= python3
.PHONY: help roboscenario run foreground stop setup check describe generate test lint

help:
	@printf '%s\n' \
	    'make run         Start the local RoboPhysics task viewer on port $(PORT)' \
	    'make foreground  Run the viewer in this terminal' \
	    'make stop        Stop the managed viewer for this checkout' \
	    'make setup       Prepare the CPU runtime and check the drawer task' \
	    'make check       Check the simulation without opening a browser' \
	    'make describe    List tasks in ROOM=$(ROOM) with PAYLOAD_KG=$(PAYLOAD_KG)' \
	    'make generate    Record a CPU task batch and replay it' \
	    'make test        Run the local test suite' \
	    'make lint        Check Python formatting and lint'

roboscenario run:
	@./roboscenario --background --port "$(PORT)" $(ARGS)
foreground:
	@./roboscenario --port "$(PORT)" $(ARGS)
stop:
	@./roboscenario --stop --port "$(PORT)"
setup check:
	@./roboscenario --check --port "$(PORT)"
describe:
	@./roboscenario room "$(ROOM)" --payload-kg "$(PAYLOAD_KG)" $(ARGS)
generate:
	@set -e; out=runs/batch-$$(date -u +%Y%m%dT%H%M%S)-$$$$; \
	    ./roboscenario physics collect "$$out" $(ARGS); \
	    ./roboscenario physics replay "$$out"; \
	    printf 'Saved %s\n' "$$out"
test:
	$(TEST_PYTHON) -m pytest -q
lint:
	$(TEST_PYTHON) -m ruff check src tests scripts
	$(TEST_PYTHON) -m ruff format --check src tests scripts
