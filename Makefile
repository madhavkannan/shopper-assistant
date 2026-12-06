# Needs Python 3.11+ (the openai SDK 3.x needs >= 3.10; the code uses 3.10+ syntax).
# macOS's built-in python3 is 3.9, so look for a newer one first.
PYTHON ?= $(shell for p in python3.13 python3.12 python3.11 python3; do \
	command -v $$p >/dev/null 2>&1 && $$p -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null \
	&& echo $$p && break; done)
PY ?= .venv/bin/python

.PHONY: setup venv data index seed run evals

setup: venv          ## venv + deps + data + vector store + demand history
	@test -f .env || (cp .env.example .env && echo "Created .env - add your OPENAI_API_KEY and models, then run make setup again" && exit 1)
	$(PY) scripts/generate_data.py
	$(PY) scripts/index_specs.py
	$(PY) scripts/seed_history.py

venv:
	@test -n "$(PYTHON)" || (echo "Python 3.11+ not found. Install it (macOS: brew install python@3.12, or python.org), then run make setup again." && exit 1)
	@if ! $(PY) -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then \
		echo "Creating .venv with $(PYTHON) ($$($(PYTHON) --version))"; rm -rf .venv; $(PYTHON) -m venv .venv; fi
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r requirements.txt

data:
	$(PY) scripts/generate_data.py
index:
	$(PY) scripts/index_specs.py
seed:
	$(PY) scripts/seed_history.py

run:
	@test -f data/index_state.json || (echo "Setup isn't finished: no vector store index yet. Run make setup (it should end with 'files indexed: 200/200')." && exit 1)
	$(PY) -m uvicorn app.main:app --port 8000

evals:
	$(PY) scripts/run_evals.py
