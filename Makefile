.DEFAULT_GOAL := help
PORT ?= 8766
ARGS ?=
ROOM ?= studio_apartment
PAYLOAD_KG ?= 0.5
VLA_WORKERS ?= 2
VLA_TASK ?= scenes
VLA_ASSET ?=
VLA_RIG ?=
.PHONY: help roboscenario run foreground stop setup check describe generate vla test lint

help:
	@printf '%s\n' \
	    'make run         Open the RoboScenario workspace on port $(PORT)' \
	    'make foreground  Run the viewer in this terminal' \
	    'make stop        Stop the managed viewer for this checkout' \
	    'make setup       Prepare the workspace and sensor renderer' \
	    'make check       Check the scenario catalog without opening a browser' \
	    'make describe    List tasks in ROOM=$(ROOM) with PAYLOAD_KG=$(PAYLOAD_KG)' \
	    'make generate    Record a CPU task batch and replay it' \
	    'make vla         Record missing scene examples and check replay and VLA exports' \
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
ifeq ($(VLA_TASK),scenes)
vla:
	@./roboscenario --background --no-browser --port "$(PORT)"
	@./roboscenario check-workspace --port "$(PORT)" --populate $(ARGS)
else
vla:
	@set -e; export OPENBLAS_NUM_THREADS=1; task="$(VLA_TASK)"; \
	    case "$$task" in \
	        package) label=panda ;; \
	        mug|drawer) label=$$task; test -n "$(VLA_ASSET)" || { echo 'Set VLA_ASSET to the turbosquid_objects directory or white_cabinet.xml' >&2; exit 2; } ;; \
	        *) echo 'Choose VLA_TASK=package, mug or drawer' >&2; exit 2 ;; \
	    esac; \
	    name=$$label-$$(date -u +%Y%m%dT%H%M%S)-$$$$; \
	    raw=runs/vla-source/$$name; out=runs/workspace/vla/$$name; \
	    printf 'Collecting Panda trials in %s\n' "$$raw"; \
	    set -- "$$raw" "$$out" --workers "$(VLA_WORKERS)"; \
	    if test "$$task" = package; then \
	        ./roboscenario panda collect "$$raw" --two-packages --compliant-pads \
	            --seed 9250 --train 1 --development 1 --test 1 --size 128 \
	            --reserve-goal green-orange --workers "$(VLA_WORKERS)" $(ARGS); \
	    else \
	        ./roboscenario "panda-$$task" "$(VLA_ASSET)" "$$raw" --train 1 --test 1 \
	            --workers "$(VLA_WORKERS)" $(ARGS); \
	        set -- "$$@" --asset "$(VLA_ASSET)"; \
	    fi; \
	    ./roboscenario vla export "$$@" $(if $(VLA_RIG),--rig "$(VLA_RIG)"); \
	    ./roboscenario vla audit "$$@"; \
	    printf 'Verified VLA dataset in %s\n' "$$out"
endif
test:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario test $(ARGS)
lint:
	@PYTHON="$(or $(TEST_PYTHON),$(PYTHON))" ./roboscenario lint
