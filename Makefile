.DEFAULT_GOAL := setup

.PHONY: help setup setup-env install-backend setup-onnx install-ext create-aliases remove-aliases \
	dev-backend dev-ext build-ext build-ext-chrome build-ext-edge build-ext-firefox \
	test test-backend test-ext lint validate-rules sync-rules validate-agents sync-agents \
	check openapi health docker-up docker-up-onnx docker-dev docker-logs docker-down clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-22s\033[0m %s\n", $$1, $$2}'

setup: setup-env install-backend install-ext sync-rules sync-agents create-aliases ## Full one-command bootstrap (.env, deps, sync, shell aliases)
	@echo ""
	@echo "PrivaPrompt setup complete."
	@echo "Next steps:"
	@echo "  1. Reload shell shortcuts : source ~/.zshrc   (or ~/.bashrc)"
	@echo "  2. Start analysis server  : make dev-backend  (or make docker-up / pv-up)"
	@echo "  3. Build extension        : make build-ext    (or pv-build)"

setup-env: ## Create apps/backend/.env from .env.example if missing
	@if [ ! -f apps/backend/.env ]; then \
		cp apps/backend/.env.example apps/backend/.env; \
		echo "Created apps/backend/.env from apps/backend/.env.example"; \
	else \
		echo "apps/backend/.env already exists (kept as-is)"; \
	fi

install-backend: ## Install backend Python dependencies (uv)
	cd apps/backend && uv sync --group dev

setup-onnx: ## Install backend including optional in-process ONNX dependencies
	cd apps/backend && uv sync --group dev --extra onnx

install-ext: ## Install browser extension dependencies (npm)
	@if command -v npm >/dev/null 2>&1; then \
		cd apps/extension && npm install; \
	else \
		echo "npm not found; skip extension install (requires Node >= 24, npm >= 11)"; \
	fi

create-aliases: ## Install managed pv-* shell shortcuts
	./scripts/create_aliases.sh

remove-aliases: ## Remove managed pv-* shell shortcuts
	./scripts/create_aliases.sh --uninstall

dev-backend: setup-env ## Run unified analysis backend locally with reload
	cd apps/backend && uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload

dev-ext: ## Run browser extension in dev mode (Chrome)
	cd apps/extension && npm run dev

build-ext: build-ext-chrome build-ext-edge build-ext-firefox ## Build extension for Chrome, Edge, and Firefox

build-ext-chrome: ## Build extension for Chrome (MV3)
	cd apps/extension && npm run build:chrome

build-ext-edge: ## Build extension for Edge (MV3)
	cd apps/extension && npm run build:edge

build-ext-firefox: ## Build extension for Firefox
	cd apps/extension && npm run build:firefox

test: test-backend test-ext ## Run all test suites

test-backend: ## Run backend tests
	cd apps/backend && uv run pytest

test-ext: ## Run extension unit tests
	cd apps/extension && npm test

lint: ## Run linters, type checks, and backend security scan
	cd apps/backend && uv run ruff check api core domain/shield/engines tests && uv run mypy api core domain/shield/engines && uv run bandit -c pyproject.toml -r api core domain/shield/engines -ll
	@if command -v npm >/dev/null 2>&1; then cd apps/extension && npm run lint && npm run typecheck; else echo "npm not found; skip extension lint"; fi

validate-rules: ## Validate and check sync of provider and policy JSON catalogs
	python3 scripts/validate_rules.py
	python3 scripts/sync_provider_rules.py --check

sync-rules: ## Sync packages/provider-rules into apps/extension/src/data
	python3 scripts/sync_provider_rules.py

validate-agents: ## Validate AGENTS.md, .agents/skills, .cursor rules/agents, and skill sync
	python3 scripts/sync_agent_skills.py --check

sync-agents: ## Sync .agents/skills into .cursor/skills
	python3 scripts/sync_agent_skills.py

check: validate-rules validate-agents lint test ## Run full local pre-PR verification suite

openapi: ## Regenerate apps/backend/openapi.json
	cd apps/backend && uv run python scripts/export_openapi.py

health: ## Check running analysis backend health endpoint
	curl -sf http://localhost:8000/health | python3 -m json.tool

docker-up: ## Start unified backend container (Presidio + Builtin + Files OCR)
	docker compose up --build -d

docker-up-onnx: ## Start unified backend container with in-process ONNX INT8 enabled
	ENABLE_ONNX=true docker compose up --build -d

docker-dev: ## Start backend container in live-reload dev mode
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

docker-logs: ## Stream backend container logs
	docker compose logs -f backend

docker-down: ## Stop Docker Compose stack
	docker compose down

clean: ## Remove local build outputs and caches
	rm -rf apps/extension/.output apps/extension/.wxt apps/extension/tsconfig.tsbuildinfo
	rm -rf apps/backend/.pytest_cache apps/backend/.mypy_cache apps/backend/.ruff_cache
