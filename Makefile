.PHONY: setup sync check check-changed test coverage hooks detect packs

setup: hooks sync check

hooks:
	bash scripts/install-hooks.sh

sync:
	python3 tools/workflow.py sync

check:
	python3 tools/checks/runner.py --mode full

check-changed:
	python3 tools/checks/runner.py --mode changed

test:
	python3 -m unittest discover -s tests -t . -v

coverage:
	python3 tools/checks/coverage_gate.py

detect:
	python3 tools/checks/runner.py --mode detect

packs:
	python3 tools/workflow.py pack list
