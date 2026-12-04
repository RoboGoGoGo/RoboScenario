PYTHON ?= python3
OUTPUT ?= runs/red-block
.PHONY: help describe generate test check
help:
	@echo 'make describe   Show the supported programmed task'
	@echo 'make generate   Generate three native episodes and an offline inspector'
	@echo 'make test check Run local tests and source checks'
	@echo 'PYTHON=/path/to/python OUTPUT=runs/new-job'
describe:
	$(PYTHON) -m roboscenario describe
generate:
	MUJOCO_GL=$${MUJOCO_GL:-egl} $(PYTHON) -m roboscenario generate --config examples/red-block.json --output "$(OUTPUT)" --report
test:
	$(PYTHON) -m pytest -q
check: test
	$(PYTHON) -m ruff check src tests
	$(PYTHON) -m ruff format --check src tests
