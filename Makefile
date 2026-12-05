PY ?= python3
VENV ?= .venv

.PHONY: run run-local setup test bench sample clean

# ONE COMMAND: build the container and run the engine end-to-end on the sample data (< 1 minute).
run:
	docker build -t yubi-bond-engine .
	mkdir -p out
	docker run --rm -v "$(CURDIR)/out:/app/out" yubi-bond-engine

# Same pipeline without Docker (uses the active interpreter; `make setup` first for a pinned venv).
run-local:
	mkdir -p out
	PYTHONPATH=src $(PY) -m yubi_bond price --input data/sample_trades.csv --output out/sample_results.csv

setup:
	$(PY) -m venv $(VENV)
	$(VENV)/bin/pip install --no-deps -r requirements.txt

test:
	PYTHONPATH=src $(PY) -m pytest -q

bench:
	PYTHONPATH=src $(PY) benchmarks/run_benchmarks.py

sample:
	PYTHONPATH=src $(PY) -m yubi_bond generate --output data/sample_trades.csv --n 50000 --seed 2026
	PYTHONPATH=src $(PY) -m yubi_bond generate --output data/stress_adversarial.csv --n 20000 --seed 4242 --adversarial

clean:
	rm -rf out .pytest_cache $(VENV)
