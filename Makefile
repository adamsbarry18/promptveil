.PHONY: help setup setup-onnx dev-backend dev-ext test test-backend test-ext lint validate-rules sync-rules validate-agents sync-agents build-ext-chrome build-ext-edge build-ext-firefox docker-up docker-up-onnx docker-down

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-22s\033[0m %s\n", $$1, $$2}'

setup: ## Install dependencies for backend and extension
	cd apps/backend && uv sync --group dev
	@if command -v npm >/dev/null 2>&1; then cd apps/extension && npm install; else echo "npm not found; skip extension install"; fi

setup-onnx: ## Install backend including optional in-process ONNX runtime dependencies
	cd apps/backend && uv sync --group dev --extra onnx

dev-backend: ## Run unified FastAPI backend locally with reload
	cd apps/backend && uv run uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

dev-ext: ## Run browser extension in dev mode (Chrome)
	cd apps/extension && npm run dev

test: test-backend test-ext ## Run all test suites

test-backend: ## Run unified FastAPI backend tests
	cd apps/backend && uv run pytest

test-ext: ## Run extension unit tests
	cd apps/extension && npm test

lint: ## Run linters and type checks
	cd apps/backend && uv run ruff check api core domain/shield/engines tests && uv run mypy api core domain/shield/engines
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

build-ext-chrome: ## Build extension for Chrome (MV3)
	cd apps/extension && npm run build:chrome

build-ext-edge: ## Build extension for Edge (MV3)
	cd apps/extension && npm run build:edge

build-ext-firefox: ## Build extension for Firefox
	cd apps/extension && npm run build:firefox

docker-up: ## Start unified backend stack (Presidio + Builtin + Files OCR)
	docker compose up --build -d

docker-up-onnx: ## Start unified backend with in-process ONNX INT8 Privacy Filter enabled
	ENABLE_ONNX=true docker compose up --build -d

docker-down: ## Stop Docker Compose stack
	docker compose down
