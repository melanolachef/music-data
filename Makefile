.PHONY: help install up down logs init-db ingest-lastfm ingest-tags enrich-spotify run-all dbt-build dbt-test dbt-docs api web-dev web-build lint format test

help: ## Mostra os comandos disponíveis
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Instala dependências Python via uv
	uv sync

up: ## Sobe o PostgreSQL local via Docker Compose
	docker compose up -d

down: ## Para o PostgreSQL local
	docker compose down

logs: ## Acompanha logs do PostgreSQL local
	docker compose logs -f postgres

init-db: ## Aplica DDL da camada Bronze (compatível com Docker e Neon)
	uv run python -m src.main init-db

ingest-lastfm: ## Executa ingestão incremental de scrobbles do Last.fm
	uv run python -m src.main ingest-lastfm

ingest-tags: ## Coleta tags de gênero do Last.fm para artistas novos
	uv run python -m src.main ingest-tags

enrich-spotify: ## Enriquece faixas e artistas novos via API do Spotify
	uv run python -m src.main enrich-spotify

run-all: ## Executa pipeline completo Bronze (Last.fm -> Tags -> Spotify)
	uv run python -m src.main run-all

dbt-build: ## Executa modelos Silver + Gold e todos os testes de qualidade no dbt
	@test -f dbt_project/profiles.yml || cp dbt_project/profiles.yml.example dbt_project/profiles.yml
	uv run dbt build --project-dir dbt_project --profiles-dir dbt_project

dbt-test: ## Roda apenas os testes de qualidade do dbt
	@test -f dbt_project/profiles.yml || cp dbt_project/profiles.yml.example dbt_project/profiles.yml
	uv run dbt test --project-dir dbt_project --profiles-dir dbt_project

dbt-docs: ## Gera e serve a documentação e linhagem interativa do dbt
	@test -f dbt_project/profiles.yml || cp dbt_project/profiles.yml.example dbt_project/profiles.yml
	uv run dbt docs generate --project-dir dbt_project --profiles-dir dbt_project
	uv run dbt docs serve --project-dir dbt_project --profiles-dir dbt_project

api: ## Sobe a API FastAPI (Gold DW + modo @last.fm ao vivo) em http://localhost:8000
	uv run uvicorn src.api.app:app --reload --port 8000

web-dev: ## Sobe o frontend 3D Vinyl Room em modo dev (http://localhost:5173)
	cd web && npm run dev

web-build: ## Gera o build de produção do frontend 3D Vinyl Room
	cd web && npm run build

lint: ## Executa linter (ruff)
	uv run ruff check src tests

format: ## Formata código Python (ruff)
	uv run ruff format src tests

test: ## Executa testes unitários (pytest)
	uv run pytest
