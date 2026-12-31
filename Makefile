.DEFAULT_GOAL := help
PORT ?= 8766
ARGS ?=
.PHONY: help roboscenario run foreground stop setup check describe versions recordings routine generate vla replay lerobot test lint

help:
	@printf '%s\n' \
	    'make run         Open the task workspace on port $(PORT)' \
	    'make run REMOTE=user@host  Forward the remote workspace over SSH' \
	    'make foreground  Run the viewer in this terminal' \
	    'make stop        Stop the managed viewer for this checkout' \
	    'make setup       Prepare the workspace and sensor renderer' \
	    'make check       Check the scenario catalog without opening a browser' \
	    './roboscenario task lift mug    Simulate and score a mug lift' \
	    'make describe    List kitchen layouts and pickup targets' \
	    'make versions    Show installed and expected kitchen dependencies' \
	    'make recordings  Compare saved trials with the current kitchen release' \
	    'make routine     Check household recordings or set ARGS="make_coffee --continuous"' \
	    'make replay      Check a saved VLA with ARGS="runs/pairs/prepare_breakfast-3501.zip"' \
	    'make generate    Record three shuffled trials or set ARGS="--rounds 1 --seed 102"' \
	    'make vla         Record pickups and export eligible ZIPs with ARGS="--output runs/pairs"' \
	    'make lerobot     Export the saved kitchen collection with ARGS="--output runs/lerobot-v3"' \
	    'make test        Run the local test suite' \
	    'make lint        Check Python formatting and lint'

roboscenario run:
ifneq ($(strip $(REMOTE)),)
	@echo "Open http://localhost:$(PORT)/ after SSH connects. Keep this terminal open."
	@ssh -o ExitOnForwardFailure=yes -N -L "127.0.0.1:$(PORT):127.0.0.1:$(PORT)" -- "$(REMOTE)"
else
	@./roboscenario --background --port "$(PORT)" $(ARGS)
endif
foreground:
	@./roboscenario --port "$(PORT)" $(ARGS)
stop:
	@./roboscenario --stop --port "$(PORT)"
setup check:
	@./roboscenario --check --port "$(PORT)"
describe:
	@./roboscenario tasks $(ARGS)
generate vla:
	@./roboscenario collect $(ARGS)
versions recordings lerobot:
	@./roboscenario $@ $(ARGS)
routine:
	@./roboscenario routine $(or $(ARGS),all)
replay:
	@./roboscenario task replay $(ARGS)
test:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario test $(ARGS)
lint:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario lint
