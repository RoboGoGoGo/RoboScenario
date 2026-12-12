.DEFAULT_GOAL := help
PORT ?= 8766
WEB ?= 1
.PHONY: web web-stop
ARGS ?=
TEST_PYTHON ?= .venv-launcher/bin/python
ROOM ?= all
.PHONY: help roboscenario run foreground stop setup check describe generate test lint kitchen-view kitchen-preview household-robots
.PHONY: room-observations
.PHONY: room-reconstructions

room-reconstructions:
	bash scripts/reconstruct-room.sh all --output runs/room-reconstruction-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
.PHONY: isaac-build isaac-validate
help:
	@printf '%s\n' 'make run [ROOM=living-room|bedroom|laundry]   Start Isaac Sim' 'Append -robot to a room name to start with the rover.' 'make web            Attach browser viewer to running Docker room' 'make foreground     Stream Isaac Sim with logs' 'make stop           Stop the managed room server' 'make setup          Pull Isaac Sim 6.0.1' 'make check          Check the stages, GPU and Docker image' 'make isaac-validate Check all six stages offline' 'make isaac-build    Rebuild stages from the archived source assets'
roboscenario run:
	@./isaac/run.sh run
	@if [ "$(WEB)" = 1 ] && [ "$${ISAAC_RUNTIME:-docker}" = docker ]; then \
	    $(MAKE) web || { echo 'Isaac was launched. Retry make web to start the browser viewer.' >&2; exit 1; }; \
	fi
web:
	@PORT="$(PORT)" bash isaac/web.sh
web-stop:
	@bash isaac/web.sh stop
foreground:
	@./isaac/run.sh foreground
stop:
	@PORT="$(PORT)" ./isaac/run.sh stop
isaac-build:
	@./isaac/build.sh
isaac-validate:
	runs/usd-build/bin/python isaac/check.py
kitchen-view:
	bash scripts/open-stocked-kitchen.sh desktop $(ARGS)
kitchen-preview:
	bash scripts/open-stocked-kitchen.sh render --output runs/stocked-kitchen-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
household-robots:
	MUJOCO_GL=disable bash scripts/check-household-assets.sh audit --output runs/household-robots-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
room-observations:
	bash scripts/capture-room-observations.sh "$(ROOM)" --output runs/room-observations-$$(date -u +%Y%m%dT%H%M%S)-$$$$ $(ARGS)
setup:
	@./isaac/run.sh setup
check:
	@./isaac/run.sh check
describe:
	./roboscenario describe
generate:
	./roboscenario generate --output runs/batch-$$(date -u +%Y%m%dT%H%M%S)-$$$$ --report $(ARGS)
test:
	$(TEST_PYTHON) -m pytest -q
lint:
	$(TEST_PYTHON) -m ruff check src tests scripts
	$(TEST_PYTHON) -m ruff format --check src tests scripts
