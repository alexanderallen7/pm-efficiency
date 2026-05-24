# pm-efficiency — reproducible pipeline.
# Override the interpreter if you aren't using the bundled venv:
#   make all PYTHON=python
PYTHON ?= ./.venv/Scripts/python.exe
WINDOW ?= 40

.PHONY: setup probe match rematch audit prices prices-min phase1 phase2 test clean clean-cache data all

setup:
	$(PYTHON) -m pip install -r requirements.txt

# --- data + matching --------------------------------------------------------
# Ingest market metadata for both platforms and build the matched-pairs set.
match:
	$(PYTHON) scripts/build_matches.py --window $(WINDOW)

# Re-run matching from the cached DB without hitting the network.
rematch:
	$(PYTHON) scripts/build_matches.py --no-ingest

# Independent cross-check of every matched pair (re-derives game identity).
audit:
	$(PYTHON) scripts/audit_matches.py

# --- price history ----------------------------------------------------------
prices:           # hourly series for liquid pairs (Phase 1)
	$(PYTHON) scripts/fetch_prices.py
prices-min:       # 1-min series for liquid moneyline pairs (Phase 2)
	$(PYTHON) scripts/fetch_prices_minute.py

# --- analysis ---------------------------------------------------------------
phase1:
	$(PYTHON) scripts/analyze_phase1.py
phase2:
	$(PYTHON) scripts/analyze_phase2.py
phase4:
	$(PYTHON) scripts/analyze_phase4.py
robustness:
	$(PYTHON) scripts/analyze_robustness.py
backtest:
	$(PYTHON) scripts/analyze_backtest.py

# --- misc -------------------------------------------------------------------
# One-time data-availability validation against the live APIs.
probe:
	$(PYTHON) exploratory/probe.py
	$(PYTHON) exploratory/probe5.py

test:
	$(PYTHON) -m pytest -q

clean:            # drop the regenerable DB (keeps the raw cache)
	rm -f data/pm.db data/pm.db-wal data/pm.db-shm
clean-cache:      # also drop the raw API cache (forces a fresh online pull)
	rm -rf data/cache

# Full online run from scratch: pull + match + price + analyze + test.
data: match prices prices-min
all: data phase1 phase2 phase4 robustness backtest audit test
