.PHONY: help up down logs build ps seed reindex mail migrate test test-unit test-integration lint samples load-test-data eval clean

COMPOSE ?= docker compose

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

.env:
	cp .env.example .env

up: .env ## Build and start the full stack
	$(COMPOSE) up --build -d

down: ## Stop the stack
	$(COMPOSE) down

logs: ## Tail logs
	$(COMPOSE) logs -f --tail=100

ps: ## Service status
	$(COMPOSE) ps

build: ## Build images
	$(COMPOSE) build

migrate: ## Run Alembic migrations
	$(COMPOSE) exec backend alembic upgrade head

mail: ## Show the newest development emails (password-reset links)
	@$(COMPOSE) exec backend python -c "import email, email.policy, glob, os; \
	files = sorted(glob.glob('/data/mail/*.eml'), key=os.path.getmtime, reverse=True)[:3]; \
	print('No emails in the outbox yet.' if not files else ''); \
	[print('=' * 60, '\nTo:', m['To'], '\nSubject:', m['Subject'], '\n\n' + m.get_body().get_content()) \
	 for m in (email.message_from_bytes(open(f, 'rb').read(), policy=email.policy.default) for f in files)]"

reindex: ## Re-embed all chunks with the configured embedding provider (after switching OpenAI <-> Bedrock)
	$(COMPOSE) exec backend python -m app.scripts.reindex_embeddings

seed: ## Create demo user (demo@techcorp.com / DemoPassw0rd) and ingest sample documents
	$(COMPOSE) exec backend python -m app.scripts.seed_demo

samples: ## Regenerate the sample corpus
	cd backend && python -m app.scripts.generate_samples

load-test-data: ## Generate larger PDFs + CSVs for scale testing into backend/data/load_test (ROWS=120000)
	$(COMPOSE) run --rm --no-deps -T --entrypoint python \
	  -v "$(CURDIR)/backend/app/scripts/generate_load_test_data.py:/app/app/scripts/generate_load_test_data.py:ro" \
	  -v "$(CURDIR)/backend/data/load_test:/out" celery-worker \
	  -m app.scripts.generate_load_test_data /out --rows $(or $(ROWS),120000)

test: ## Run the full test suite (unit + integration when services are reachable)
	cd backend && python -m pytest

test-unit: ## Unit + agent tests only (no external services)
	cd backend && python -m pytest tests/unit tests/evaluation -m "not integration"

test-integration: ## Integration tests against running PostgreSQL / Neo4j / Redis
	cd backend && python -m pytest tests/integration

test-docker: ## Run tests inside the backend container against the compose services
	$(COMPOSE) exec backend python -m pytest

lint: ## Ruff lint (backend, frontend, tests)
	ruff check backend frontend tests

eval: ## Trigger an evaluation run via the API (requires TOKEN env var)
	curl -s -X POST http://localhost:8000/api/v1/evaluation/run -H "Authorization: Bearer $$TOKEN" -H 'Content-Type: application/json' -d '{}'

clean: ## Stop the stack and delete volumes
	$(COMPOSE) down -v
