PYTHON ?= python

# Known-good programs for the canonical chain (chain 2). Both verified PASS.
CHECK_FILES := coverage_all.qs demo_qsl_v3.qs

.PHONY: help verify check check-all ci

help:
	@echo "make verify     - hash + syntax + README-link gate (python verify.py)"
	@echo "make check      - compile gate on known-good programs (chain 2, writes nothing)"
	@echo "make check-all  - compile gate over every *.qs in the tree"
	@echo "make ci         - verify + check"

verify:
	$(PYTHON) verify.py

check:
	$(PYTHON) qsl_compiler_v2.py --check $(CHECK_FILES)

check-all:
	$(PYTHON) qsl_compiler_v2.py --check

ci: verify check
	@echo "ci: all checks passed"
