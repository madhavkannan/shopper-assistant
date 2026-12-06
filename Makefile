PY ?= .venv/bin/python

.PHONY: setup data index seed run evals

setup:            ## venv + deps + data + vector store + demand history
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	@test -f .env || (cp .env.example .env && echo "Created .env - fill in your key and models, then re-run make setup" && exit 1)
	$(PY) scripts/generate_data.py
	$(PY) scripts/index_specs.py
	$(PY) scripts/seed_history.py

data:
	$(PY) scripts/generate_data.py
index:
	$(PY) scripts/index_specs.py
seed:
	$(PY) scripts/seed_history.py

run:
	$(PY) -m uvicorn app.main:app --port 8000

evals:
	$(PY) scripts/run_evals.py
