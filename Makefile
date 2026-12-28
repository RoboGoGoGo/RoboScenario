.DEFAULT_GOAL := help
PORT ?= 8766
BATCH ?= $(if $(filter kitchen-qualify,$(VLA_TASK)),runs/kitchen-choice-01,runs/kitchen-catalog-01)
OUTPUT ?= $(BATCH)-pairs
ARGS ?=
VLA_TASK ?= scenes
.PHONY: help roboscenario run foreground stop setup check describe generate vla test lint

help:
	@printf '%s\n' \
	    'make run         Open the task workspace on port $(PORT)' \
	    'make run REMOTE=user@host  Forward the remote workspace over SSH' \
	    'make foreground  Run the viewer in this terminal' \
	    'make stop        Stop the managed viewer for this checkout' \
	    'make setup       Prepare the workspace and sensor renderer' \
	    'make check       Check the scenario catalog without opening a browser' \
	    './roboscenario task lift mug    Simulate and score a mug lift' \
	    'make describe    List Home Kitchen tasks' \
	    'make generate    Collect a Home Kitchen batch and verify it' \
	    'make vla         Record and verify Home Kitchen manipulation examples' \
	    'make vla VLA_TASK=activity-index  Label verified multi-trip demonstrations by skill and item in runs/activity-index.json' \
	    'make vla VLA_TASK=activities BATCH=runs/activities  Collect the 131-command multi-trip suite. Use ARGS=--status for progress' \
	    'make vla VLA_TASK=home-inventory  Count distinct local Home demonstrations and splits. Pass ARGS=--verify to check files' \
	    'make vla VLA_TASK=home BATCH=runs/vla4100  Collect matched Home kitchen starts. Pass ARGS=--status to inspect progress' \
	    'make vla VLA_TASK=kitchen  Record kitchen trials with cameras, using ARGS="--ingredients tomato egg" for the bowl or add --board, --counter or --island. Use --fridge alone for grocery delivery' \
	    'make vla VLA_TASK=kitchen-qualify  Check alternate goals for matched storage, fruit sorting or the two-cup pilot' \
	    'make vla VLA_TASK=kitchen-hd  Render 1080p review cameras for a kitchen batch' \
	    'make vla VLA_TASK=kitchen-export  Export successful manipulations to OUTPUT=$(OUTPUT)' \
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
	@./roboscenario tasks --scene home_kitchen $(ARGS)
generate:
	@$(MAKE) vla VLA_TASK=kitchen BATCH="$(BATCH)"
ifeq ($(VLA_TASK),scenes)
vla:
	@./roboscenario --background --no-browser --port "$(PORT)"
	@./roboscenario check-workspace --port "$(PORT)" --populate $(ARGS)
else ifeq ($(VLA_TASK),home-inventory)
vla:
	@./roboscenario python -m roboscenario.kitchen.inventory $(ARGS)
else ifeq ($(VLA_TASK),home)
vla:
	@./roboscenario python scripts/collect_home.py "$(BATCH)" $(ARGS)
else ifeq ($(VLA_TASK),activity-index)
vla:
	@./roboscenario python -m roboscenario.kitchen.stages $(ARGS)
else ifeq ($(VLA_TASK),activities)
vla:
	@./roboscenario python -m roboscenario.kitchen.activities "$(BATCH)" $(ARGS)
else ifeq ($(VLA_TASK),kitchen)
vla:
	@./roboscenario kitchen batch "$(BATCH)" --first-seed 7 --train 1 --validation 0 --test 0 --workers 2 $(ARGS)
else ifeq ($(VLA_TASK),kitchen-qualify)
vla:
	@./roboscenario kitchen qualify "$(BATCH)"
else ifeq ($(VLA_TASK),kitchen-hd)
vla:
	@./roboscenario kitchen hd "$(BATCH)"
else ifeq ($(VLA_TASK),kitchen-export)
vla:
	@./roboscenario kitchen export "$(BATCH)" "$(OUTPUT)" $(ARGS)
else
vla:
	@echo 'Choose VLA_TASK=scenes, home, home-inventory, activities, activity-index, kitchen, kitchen-qualify, kitchen-hd or kitchen-export.' >&2
	@exit 2
endif
test:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario test $(ARGS)
lint:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario lint
