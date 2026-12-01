DC = docker compose
RUN = $(DC) run --rm api

up:
	$(DC) up -d

down:
	$(DC) down

seed:
	$(DC) exec api python -m scripts.seed_demo

test:
	$(RUN) pytest -q --junitxml=test-results/junit.xml --cov=app --cov-report=term --cov-report=xml:test-results/coverage.xml

eval:
	$(RUN) python -m eval.runner

recon-bench:
	$(RUN) python -m eval.reconciliation --payments 1000 --seed 11

bigpdf:
	$(RUN) python -m scripts.make_big_pdf

load:
	$(RUN) python -m eval.load --invoices 5000

lint:
	$(RUN) ruff check app tests
