# One command per component. Set DATABASE_URL to use your own Postgres instead of Docker.

PY := backend/.venv/bin/python
# A public demo secret for local use. The app has no built-in secret: with AUTH_ENABLED=true it
# refuses to start unless JWT_SECRET is set. The UI's tokens (frontend/src/tokens.js) are signed
# with this value, so after setting your own, run `make tokens`.
export JWT_SECRET ?= demo-only-secret-change-before-real-use-0123456789
FLASK := cd backend && .venv/bin/flask --app app
PYTHON ?= $(shell command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3.10 || command -v python3)
START_DB := $(if $(DATABASE_URL),,db)
START_TEST_DB := $(if $(TEST_DATABASE_URL),,db)

.PHONY: db backend frontend seed reset tokens token test test-ui lint stop

db:  ## Postgres in Docker on 127.0.0.1:5433
	docker compose up -d --wait db

backend: seed  ## API on http://127.0.0.1:8000
	cd backend && .venv/bin/gunicorn --workers 2 --threads 8 --bind 127.0.0.1:8000 'app:create_app()'

frontend:  ## UI on http://127.0.0.1:5173 (needs the backend)
	cd frontend && npm ci && npm run build && npm run preview

seed: backend/.venv $(START_DB)  ## Create missing tables; load seed data only into an empty database
	$(FLASK) init-db

reset: backend/.venv $(START_DB)  ## Delete ALL store data and seed again
	$(FLASK) reset-db --yes

tokens: seed  ## Regenerate the demo tokens hardcoded in the UI
	$(FLASK) dev-tokens

token: backend/.venv  ## Print one user's demo token: make -s token ID=5
	@$(FLASK) dev-token $(ID)

test: backend/.venv $(START_TEST_DB)  ## Run the tests (uses a separate *_test database)
	cd backend && .venv/bin/python -m pytest

test-ui:  ## Run the UI tests
	cd frontend && npm ci && npm test

lint: backend/.venv  ## Check style and common mistakes (ruff)
	cd backend && .venv/bin/ruff check app tests

stop:  ## Stop the Docker database, keeping its data
	docker compose down

backend/.venv: backend/requirements.txt
	$(PYTHON) -m venv backend/.venv
	$(PY) -m pip install --quiet -r backend/requirements.txt
	touch backend/.venv
