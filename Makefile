PYTHON := PYTHONPATH=. .venv/bin/python

setup:
	$(PYTHON) setup.py

seed:
	$(PYTHON) -c "from db.database import init_db; init_db()"
	$(PYTHON) db/seed.py
	$(PYTHON) generators/emails.py
	$(PYTHON) db/indexer.py

api:
	PYTHONPATH=. .venv/bin/uvicorn api.main:app --port 8000 --reload

test:
	PYTHONPATH=. .venv/bin/pytest tests/ -v

.PHONY: setup seed api test
