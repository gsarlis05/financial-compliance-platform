# Local configuration (.env is git-ignored; create it with `make dev-env`).
-include .env
export

.PHONY: help install dev-env dev dev-down dev-reset migrate run-backend run-frontend \
	services synthetic iac-check restore-drill e2e-login e2e-ui e2e-walkthrough demo images container-smoke openapi openapi-check review-list ops-checks validation test lint backend-test frontend-test backend-lint frontend-lint security prove-gates

.PHONY: invoicepay-migrate invoicepay-backend invoicepay-frontend invoicepay-test invoicepay-install

help:
	@echo "make dev           start local services (creates .env, installs deps, migrates)"
	@echo "make run-backend   Django dev server on http://localhost:8000"
	@echo "make run-frontend  Vite dev server on http://localhost:5173"
	@echo "make demo          load the Demo Trading workspace via the API (SHARE_WITH=email to see it in the UI)"
	@echo "make e2e-walkthrough  walk the demo year in a real browser and check the figures agree (V1-4)"
	@echo "make images        build the API and web container images (local only, never pushed)"
	@echo "make container-smoke  run the images production-like (TLS DB, migration task, read-only)"
	@echo "make openapi       regenerate docs/api/openapi.json"
	@echo "make restore-drill back up the local database, restore it to a scratch copy and verify it"
	@echo "make synthetic     generate synthetic business + household datasets into var/"
	@echo "make local-install EMAIL=you@example.com   version 1 on your computer (also local-start,"
	@echo "                   local-stop, local-backup, local-restore FILE=..., local-upgrade)"
	@echo "make invoicepay-install EMAIL=you@example.com   the Invoicing & Payroll app on your computer"
	@echo "make invoicepay-migrate | invoicepay-backend | invoicepay-frontend | invoicepay-test"
	@echo "                   develop that app (http://localhost:5174; docs/adr/0092)"
	@echo "make test | lint | security | prove-gates"
	@echo "make dev-down      stop services (data kept); make dev-reset deletes local data"

install:
	cd backend && uv sync --frozen
	cd frontend && pnpm install --frozen-lockfile

dev-env:
	python3 scripts/dev/init_env.py

# `$(MAKE)` re-reads .env after dev-env may have created it.
dev: dev-env install
	$(MAKE) services migrate
	cd backend && uv run python manage.py documents_dev_bucket

services:
	docker compose up -d --wait

dev-down:
	docker compose down

dev-reset:
	docker compose down --volumes

# Synthetic datasets for development (git-ignored var/ directory). ADR-0010: no real data.
synthetic:
	cd backend && uv run python -m fcp.devtools.synthetic business --seed 42 --out ../var/synthetic/business
	cd backend && uv run python -m fcp.devtools.synthetic household --seed 7 --out ../var/synthetic/household

migrate:
	cd backend && DB_ROLE=owner uv run python manage.py migrate --noinput

run-backend:
	cd backend && uv run python manage.py runserver 127.0.0.1:8000

run-frontend:
	cd frontend && pnpm dev

test: backend-test frontend-test

lint: backend-lint frontend-lint

backend-test:
	cd backend && uv run pytest --cov && uv run coverage report --include='*/fcp/core/money/*' --fail-under=100 >/dev/null

frontend-test:
	cd frontend && pnpm test

backend-lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy \
		&& uv run lint-imports && uv run python -m tools.fcp_lint.no_float

frontend-lint:
	cd frontend && pnpm lint && pnpm typecheck

security:
	docker run --rm -v "$$PWD:/src" -w /src semgrep/semgrep:1.183.0 semgrep scan --config .semgrep/ --error --metrics=off backend/src backend/tools
	docker run --rm -v "$$PWD:/repo" zricethezav/gitleaks:v8.30.1 git /repo --no-banner -c /repo/.gitleaks.toml --redact

prove-gates:
	scripts/ci/prove-gates.sh

# Static checks only. Needs Docker and access to the Terraform registry (or TF_CLI_CONFIG_FILE
# pointing at a provider mirror). Nothing is ever planned against or applied to an account.
iac-check:
	docker run --rm -v "$$PWD:/repo" hashicorp/terraform:1.17.1 -chdir=/repo/infra/terraform fmt -check -recursive
	for env in staging pilot; do \
		docker run --rm -v "$$PWD:/repo" hashicorp/terraform:1.17.1 -chdir=/repo/infra/terraform/envs/$$env init -backend=false -input=false -lockfile=readonly && \
		docker run --rm -v "$$PWD:/repo" hashicorp/terraform:1.17.1 -chdir=/repo/infra/terraform/envs/$$env validate || exit 1; \
	done
	docker run --rm -v "$$PWD/infra/terraform:/tf" bridgecrew/checkov:3.4.3 -d /tf --framework terraform --quiet --compact --skip-path .terraform

# Backup and restore drill against the local stack (needs make services; changes nothing).
restore-drill:
	scripts/ops/restore-drill.sh

# Live MFA sign-in check against the local stack (needs `make dev` and `make run-backend`).
e2e-login:
	scripts/e2e/keycloak-mfa-login.sh

# Browser smoke test of the web UI (needs make services, run-backend and run-frontend; resets nothing).
e2e-ui:
	node scripts/e2e/ui-smoke.js

# V1-4: the full demo year walked in a real browser, figures checked from screen to screen
# (needs make services, run-backend and run-frontend; loads a new demo workspace).
e2e-walkthrough:
	scripts/e2e/walkthrough.sh

# AC-G5 demo: a new "Demo Trading" workspace with one synthetic year (local dev only).
demo:
	cd backend && uv run python -m fcp.devtools.demo $(if $(SHARE_WITH),--share-with $(SHARE_WITH),)

# Container images. Behind a TLS-inspecting proxy, BUILD_CA=/path/ca.pem passes its CA as a build
# secret (never stored in the image).
comma := ,
BUILD_FLAGS = $(if $(BUILD_CA),--network host --secret id=extra_ca$(comma)src=$(BUILD_CA) --build-arg HTTPS_PROXY --build-arg https_proxy,)
images:
	docker build $(BUILD_FLAGS) -t fcp-backend:dev backend/
	docker build $(BUILD_FLAGS) -t fcp-web:dev frontend/

# Version 1 on your own computer (V1-3): docs/user-guide/install-on-your-computer.md
local-install:
	scripts/local/fcp.sh install --email $(EMAIL)
local-start:
	scripts/local/fcp.sh start
local-stop:
	scripts/local/fcp.sh stop
local-backup:
	scripts/local/fcp.sh backup
local-restore:
	scripts/local/fcp.sh restore $(FILE)
local-upgrade:
	scripts/local/fcp.sh upgrade

container-smoke: images
	scripts/ci/container-smoke.sh fcp-backend:dev fcp-web:dev

openapi:
	cd backend && uv run python -m fcp.openapi ../docs/api/openapi.json

rule-cases: ## Run every rule test case against the rule version it names (M9-2)
	cd backend && DJANGO_SETTINGS_MODULE=fcp.settings.test uv run python manage.py run_rule_cases

review-list: ## Regenerate the professional review list (docs/review/professional-review-list.md)
	cd backend && uv run python -m fcp.devtools.review_list

validation: ## Regenerate the projection engine's validation package (docs/validation/results)
	cd backend && uv run python -m fcp.devtools.validation

openapi-check:
	cd backend && uv run python -m fcp.openapi --check ../docs/api/openapi.json

# Nightly operational checks (audit chains and ledger integrity for every workspace).
ops-checks:
	cd backend && DB_ROLE=owner uv run python manage.py audit_verify
	cd backend && DB_ROLE=owner uv run python manage.py ledger_integrity_check
	cd backend && DB_ROLE=owner uv run python manage.py actuals_verify

# The Invoicing & Payroll app (ADR-0092). Its database is created beside the platform's.
INVOICEPAY_DEV = DJANGO_SETTINGS_MODULE=fcp.invoicepay.settings.dev
invoicepay-migrate:
	printf '%s\n' "SELECT 'CREATE DATABASE fcp_invoicepay OWNER fcp_owner' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'fcp_invoicepay') \gexec" \
		| docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d postgres'
	cd backend && $(INVOICEPAY_DEV) DB_ROLE=owner uv run python manage.py migrate --noinput
invoicepay-backend:
	cd backend && $(INVOICEPAY_DEV) uv run python manage.py runserver 127.0.0.1:8001
invoicepay-frontend:
	cd frontend && pnpm dev:invoicepay
invoicepay-test:
	cd backend && DJANGO_SETTINGS_MODULE=fcp.invoicepay.settings.test uv run pytest tests_invoicepay
invoicepay-install:
	scripts/local/invoicepay.sh install --email $(EMAIL)
