.DEFAULT_GOAL := help
PORT ?= 8766
ARGS ?=
TEST_PYTHON ?= .venv-launcher/bin/python
ROOM ?= all
.PHONY: help roboscenario run foreground stop setup check describe generate test lint kitchen-view kitchen-preview household-robots
.PHONY: room-observations
.PHONY: room-reconstructions

room-reconstructions:
	bash scripts/reconstruct-room.sh all --output runs/room-reconstruction-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
help:
	@printf '%s\n' 'make run             Open RoboScenario in the background' 'make foreground      Run with live server logs and Ctrl+C to stop' 'make stop            Stop the managed background server' 'make kitchen-view    Open the stocked kitchen in a desktop MuJoCo window' 'make kitchen-preview Render the stocked kitchen to PNGs' 'make setup           Prepare the local app without starting it' 'make check           Show the local workspace' 'make describe        Show the supported programmed task' 'make generate        Generate a small batch directly (no browser)' 'make test lint       Development checks (install dev extras first)' 'PORT=8766 ARGS="--no-browser"'
roboscenario run:
	./roboscenario --background --port "$(PORT)" $(ARGS)
foreground:
	./roboscenario --port "$(PORT)" $(ARGS)
stop:
	./roboscenario --stop --port "$(PORT)" $(ARGS)
kitchen-view:
	bash scripts/open-stocked-kitchen.sh desktop $(ARGS)
kitchen-preview:
	bash scripts/open-stocked-kitchen.sh render --output runs/stocked-kitchen-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
household-robots:
	MUJOCO_GL=disable bash scripts/check-household-assets.sh audit --output runs/household-robots-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
room-observations:
	bash scripts/capture-room-observations.sh "$(ROOM)" --output runs/room-observations-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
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
