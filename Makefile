export TEST_CPU_LIMIT ?= 1.0
export DEV_DB_PORT ?= 45432
export DB_HOST ?= 127.0.0.1
export DB_PORT ?= $(DEV_DB_PORT)
export DB_NAME ?= design_vault
export DB_USER ?= design_vault
export DB_PASSWORD ?= local-only
UV ?= uv run --locked

.PHONY: check lint typecheck test db down run worker migrate

check: lint typecheck test

lint:
	$(UV) ruff check .
	$(UV) ruff format --check .

typecheck:
	$(UV) mypy

# CI 는 서비스 컨테이너의 DB 를 쓴다.
db:
	@if [ -z "$$CI" ]; then docker compose up -d --wait db; fi

test: db
	$(UV) pytest -q

down:
	docker compose down -v

# 로컬 실행: `.env` 값을 셸에 올린 뒤 부른다.
migrate: db
	$(UV) python manage.py migrate

run: db
	$(UV) python manage.py runserver 127.0.0.1:8000

worker:
	$(UV) python manage.py kit_worker
