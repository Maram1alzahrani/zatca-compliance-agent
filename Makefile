PY ?= .venv/bin/python

.PHONY: install catalog test evaluate samples coverage app

install:
	python3 -m venv .venv
	$(PY) -m pip install -r requirements.txt -r requirements-build.txt

catalog:            ## rebuild kb/catalog from the official ZATCA PDF/XLSX
	$(PY) scripts/build_official_catalog.py

test:
	$(PY) -m unittest discover -s tests -t .

evaluate:
	$(PY) scripts/run_evaluation.py

samples:
	$(PY) scripts/generate_samples.py

coverage:
	$(PY) scripts/build_coverage_report.py

app:
	$(PY) -m streamlit run app/streamlit_app.py
