# EVA — top-level convenience commands.
#
# Run `make` (no target) for help. The headline target is `make prefill` — it
# populates the SQLite store with events + AI place cards + image URLs for every
# preset city, so the next time the app opens there are no loading spinners.

# Use bash with strict flags so a failing step actually fails the target.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c

# All targets are phony — they don't produce files.
.PHONY: help prefill prefill-events demo backend frontend test lint

help: ## Show this help.
	@echo "EVA — common commands"
	@echo
	@echo "  make prefill         Populate the store with events + place cards + images"
	@echo "                       for every preset city (this is the one-command demo prep)."
	@echo "  make prefill-events  Faster: events only, no LLM card pass (legacy ingest)."
	@echo "  make demo            prefill + start backend (port 8000) + frontend (port 3000)."
	@echo "  make backend         Start the FastAPI backend on :8000 (auto-reload)."
	@echo "  make frontend        Start the Next.js dev server on :3000."
	@echo "  make test            Run the backend test suite."
	@echo "  make lint            Run ruff (backend) + next lint (frontend)."

prefill: ## Pre-warm events + place cards + images for every preset city.
	cd backend && uv run python scripts/prewarm.py

prefill-events: ## Events only (faster; skips the LLM place-card pass).
	cd backend && uv run python scripts/ingest.py

# `demo` runs prefill first, then launches both servers in the background.
# Quick sanity check that the prewarm completed before bringing servers up;
# logs go to /tmp/eva-{backend,frontend}.log so the terminal stays usable.
demo: prefill ## prefill + start backend + frontend (logs in /tmp/eva-*.log).
	@echo "Starting backend  -> http://localhost:8000  (log: /tmp/eva-backend.log)"
	@cd backend && nohup uv run uvicorn eva_api.main:app --port 8000 \
		>/tmp/eva-backend.log 2>&1 &
	@echo "Starting frontend -> http://localhost:3000  (log: /tmp/eva-frontend.log)"
	@cd frontend && nohup npm run dev >/tmp/eva-frontend.log 2>&1 &
	@echo "Open http://localhost:3000/en/places to see prewarmed cards."

backend: ## Start the FastAPI backend with auto-reload.
	cd backend && uv run uvicorn eva_api.main:app --reload --port 8000

frontend: ## Start the Next.js dev server.
	cd frontend && npm run dev

test: ## Run the backend test suite.
	cd backend && uv run pytest

lint: ## Lint both backend and frontend.
	cd backend && uv run ruff check .
	cd frontend && npm run lint
