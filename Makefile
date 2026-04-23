.PHONY: all venv run run-2p test test-only perf clean

# Pure-Python — no engine bootstrap step needed.

all: venv

venv: .venv/bin/python
.venv/bin/python:
	python3 -m venv .venv
	.venv/bin/pip install -e .

run: venv
	.venv/bin/python bomberman.py

run-2p: venv
	.venv/bin/python bomberman.py --mode 2p

test: venv
	.venv/bin/python -m tests.qa

# Scenario subset by name pattern. Usage:  make test-only PAT=bomb
test-only: venv
	.venv/bin/python -m tests.qa $(PAT)

perf: venv
	.venv/bin/python -m tests.perf

clean:
	rm -rf __pycache__ */__pycache__ tests/out/*.svg
