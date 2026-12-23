# SyncBud developer commands. Run from WSL2 Ubuntu (CLAUDE.md). `make help` lists them.
SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE     := docker compose
COMPOSE_GPU := docker compose -f docker-compose.yml -f docker-compose.gpu.yml
COMPOSE_EVAL := docker compose -f docker-compose.yml -f docker-compose.eval.yml
COMPOSE_E2E  := docker compose -f docker-compose.yml -f docker-compose.e2e.yml
PNPM        := pnpm
UV          := uv
PLAYWRIGHT_IMAGE := mcr.microsoft.com/playwright:v1.66.1-noble

.PHONY: seed-aims eval-hosted help env model up up-gpu up-e2e up-lite down logs ps codegen lint typecheck test test-py test-web \
	test-e2e test-integration kernels-smoke gpu-check eval-smoke eval eval-record replay bench load seed prewarm

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

env:
	@test -f .env || { cp .env.example .env; echo "created .env from .env.example"; }

up: env ## Start the full stack, CPU only (default; production has no GPU)
	$(COMPOSE) up -d --build --wait

up-gpu: env ## LOCAL ONLY: start the stack with the NVIDIA GPU for Ollama and the worker (ADR-005)
	$(COMPOSE_GPU) up -d --build --wait
	@$(MAKE) --no-print-directory gpu-check

model: env ## Pull the configured local model into Ollama (SYNCBUD_LLM_LOCAL_MODEL, ADR-002)
	@m="$${SYNCBUD_LLM_LOCAL_MODEL:-$$(grep -E '^SYNCBUD_LLM_LOCAL_MODEL=' .env | cut -d= -f2-)}"; \
	m="$${m:-ollama_chat/qwen3:4b-instruct-2507-q4_K_M}"; m="$${m#ollama_chat/}"; \
	echo "pulling $$m"; $(COMPOSE) up -d --wait ollama && $(COMPOSE) exec ollama ollama pull "$$m"

up-e2e: env ## up-lite with recorded model/Wikipedia replies and the test answer key (CI e2e)
	$(COMPOSE_E2E) up -d --build --wait postgres redis api worker worker-retrieval kernels web

up-lite: env ## Start without Ollama (smaller footprint)
	$(COMPOSE) up -d --build --wait postgres redis api worker worker-retrieval kernels web

down: ## Stop the stack (volumes are kept)
	$(COMPOSE_GPU) down --remove-orphans

logs: ## Follow service logs
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

gpu-check: ## Show that Ollama can see the GPU
	$(COMPOSE) exec ollama nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv

codegen: ## Regenerate Pydantic and zod from packages/schemas/json
	packages/schemas/scripts/codegen-py.sh
	$(PNPM) --filter @syncbud/schemas codegen

lint: ## ruff + eslint
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	$(PNPM) -r --if-present lint

typecheck: ## mypy (strict) + tsc
	$(UV) run mypy
	$(PNPM) -r --if-present typecheck

test: test-py test-web ## All unit tests

test-py:
	$(UV) run pytest --cov --cov-report=term-missing:skip-covered

test-web:
	$(PNPM) -r --if-present test

test-integration: ## Python integration tests against the running Postgres (make up first)
	SYNCBUD_INTEGRATION_DATABASE_URL=postgresql+asyncpg://syncbud:syncbud@localhost:$${POSTGRES_HOST_PORT:-5432}/syncbud \
		$(UV) run pytest services/api/tests/integration -v

test-e2e: ## Playwright + axe against the running stack, in the official Playwright image
	docker run --rm --network host --ipc host -u "$$(id -u):$$(id -g)" -e HOME=/tmp \
		-e E2E_BASE_URL=$${E2E_BASE_URL:-http://localhost:3000} \
		-v "$(CURDIR)":/repo -w /repo/apps/web $(PLAYWRIGHT_IMAGE) \
		node /repo/node_modules/.pnpm/node_modules/@playwright/test/cli.js test

kernels-smoke: ## nsjail limits inside the kernels container
	$(COMPOSE) exec kernels python -m syncbud_kernels.smoke

eval-smoke: ## Golden sets from recorded cassettes (no model, no network; CI). DRAFT sets
	$(COMPOSE_EVAL) up -d --build --wait kernels
	$(UV) run python -m evals.harness --suite all --mode replay --out evals/reports/eval-smoke.json

eval: ## Golden sets against the live local model (make up first; slow on CPU)
	$(COMPOSE_EVAL) up -d --wait kernels ollama
	$(UV) run python -m evals.harness --suite all --mode live --out evals/reports/eval-live.json

eval-record: ## Re-record the eval cassettes with the local model (GPU allowed: quality only)
	$(COMPOSE_EVAL) up -d --wait kernels ollama
	$(UV) run python -m evals.harness --suite all --mode record --out evals/reports/eval-record.json

seed-aims: env ## Pre-compile the aim seeds into the shared cache now (ADR-009; ARGS="--only bayes --force")
	$(COMPOSE) up -d --wait postgres redis kernels ollama worker-retrieval
	$(COMPOSE) run --rm worker python -m syncbud_worker.seeds $(ARGS)

eval-hosted: env ## Golden aims with the free hosted tiers first (keys in .env: GROQ_API_KEY and/or CLOUDFLARE_*; ADR-002)
	$(COMPOSE_EVAL) up -d --wait kernels ollama
	@# The harness reads .env with python-dotenv, like compose: unquoted values with spaces or
	@# parentheses (a User-Agent) break both `. ./.env` and `uv run --env-file`.
	$(UV) run python -m evals.harness --env-file .env --suite aims --mode record --no-gate --hosted env --out evals/reports/eval-hosted.json

# ---- Stubs for later milestones. They fail so nobody mistakes them for passing. ----
prewarm: env ## Pre-warm the hobby cache for all seeds now (FR-HOB-10; ARGS="--budget-s 600")
	$(COMPOSE) up -d --wait postgres redis ollama
	$(COMPOSE) run --rm worker python -m syncbud_worker.prewarm $(ARGS)

replay seed:
	@echo "make $@: not implemented until a later milestone (see PROMPT.md)"; exit 1

# Benchmarks and load tests measure NFRs, so they must run CPU-only (ADR-005).
bench load:
	@if docker ps --format '{{.Names}}' | grep -q '^syncbud-ollama' && \
	    docker inspect syncbud-ollama-1 --format '{{json .HostConfig.DeviceRequests}}' | grep -q nvidia; then \
	  echo "make $@: refused, the GPU override is active. Run 'make down && make up' (CPU only) first."; exit 1; fi
	@echo "make $@: not implemented until a later milestone (see PROMPT.md)"; exit 1
