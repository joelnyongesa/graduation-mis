# Graduation MIS developer commands. Run "make" or "make help" to list them.
# Works with GNU Make on Linux and on Windows (Git Bash): one plain command per recipe line.

DOCKER ?= docker
COMPOSE ?= docker compose
RUN ?= uv run

.DEFAULT_GOAL := help

.PHONY: help up down logs db migrate superuser seed shell test cov lint fmt type migrations-check lock-check check check-docker export

help:
	@echo Usage: make TARGET
	@echo   up                Build and start the app and Postgres with Docker Compose
	@echo   down              Stop Docker Compose
	@echo   logs              Follow the app container logs
	@echo   db                Start only Postgres, for running tests on the host
	@echo   migrate           Apply migrations inside the app container
	@echo   superuser         Create an admin user inside the app container
	@echo   seed              Load the demo programmes; ARGS=--reset wipes demo data first
	@echo   export            Run the lakehouse export; DATE=YYYY-MM-DD (default yesterday), ARGS=--full
	@echo   shell             Open a Django shell inside the app container
	@echo   test              Run the test suite
	@echo   cov               Run the tests with a coverage report
	@echo   lint              Check linting and formatting with ruff
	@echo   fmt               Format code and apply safe lint fixes
	@echo   type              Type-check with mypy
	@echo   migrations-check  Fail if model changes have no migration
	@echo   check             lint + type + migrations-check + test, run before every commit
	@echo   check-docker      Same as check, inside a Linux container, for hosts without Python

up:
	$(DOCKER) build -t graduation-mis:dev .
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f app

db:
	$(COMPOSE) up -d db

migrate:
	$(COMPOSE) exec app python manage.py migrate

superuser:
	$(COMPOSE) exec app python manage.py createsuperuser

seed:
	$(COMPOSE) exec app python manage.py seed_demo $(ARGS)

export:
	$(COMPOSE) exec app python manage.py export_lakehouse $(if $(DATE),--date $(DATE),) $(ARGS)

shell:
	$(COMPOSE) exec app python manage.py shell

test:
	$(RUN) pytest

cov:
	$(RUN) pytest --cov --cov-report=term-missing

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

fmt:
	$(RUN) ruff format .
	$(RUN) ruff check --fix .

type:
	$(RUN) mypy .

migrations-check:
	$(RUN) python manage.py makemigrations --check --dry-run --settings=config.settings.test

# Fails if uv.lock is out of date with pyproject.toml. UV_FROZEN=0 because the tools image sets
# UV_FROZEN=1, which would otherwise turn this into a syntax-only check that always passes.
lock-check:
	UV_FROZEN=0 uv lock --check

check: lock-check lint type migrations-check test

# The tools container sets RUN to empty, so the same recipes call the tools directly.
check-docker:
	$(DOCKER) build --target devtools -t graduation-mis-tools .
	$(COMPOSE) --profile tools run --rm tools make check
