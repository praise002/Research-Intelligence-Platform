.PHONY: up up_build up_d down logs serv venv reqn mmig mig tests lint format smoke random_s ngrok

up:
	docker compose up

up_build:
	docker compose up --build

up_d:
	docker compose up --build -d

watch:
	docker compose watch

down:
	docker compose down

logs:
	docker compose logs -f api

serv:
	uvicorn src.main:app --reload

venv:
	python3.12 -m venv venv

reqn:
	pip install -r requirements/dev.txt

mmig:
	alembic revision --autogenerate -m "$(message)"

mig:
	alembic upgrade head

tests:
	pytest

lint:
	bash scripts/lint.sh

format:
	bash scripts/format.sh

# Needs the app running and SMOKE_TOKEN set (see scripts/smoke_token.py)
smoke:
	python scripts/smoke.py

random_s:
	python3 -c "import secrets; print(secrets.token_urlsafe(32))"

ngrok:
	ngrok http 8020
