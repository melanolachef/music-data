# Status do Projeto — 2026-12-07

## Concluído (todas as 5 etapas)
- **Etapas 1–3:** DDL Bronze, ingestão incremental do Last.fm (scrobbles + tags), enriquecimento via Spotify (matching em 2 estágios + cache negativo + capas 640px).
- **Etapa 4:** dbt Silver + Gold (Star Schema), 72 testes. `dbt build` passa limpo.
- **Etapa 5:** GitHub Actions (`ci.yml`, `daily_pipeline.yml`), 5 queries analíticas (`analytics/queries/`), API FastAPI (`src/api/`), frontend 3D Vinyl Room (`web/`), `docs/SETUP.md`.

## Última validação
- `ruff check`: limpo · `pytest`: 34/34 · `dbt build`: 81/81 PASS · `npm run build`: OK
- SQL da API testada contra dados reais na Gold (modo `warehouse`); os dados de teste foram removidos depois.
- PostgreSQL local roda no Docker na porta **5433** (a 5432 já estava ocupada na máquina).

## Pendente (depende do usuário)
1. Preencher o `.env` seguindo `docs/SETUP.md` (Last.fm, Spotify). Ainda não existe nenhum `.env`.
2. Rodar com dados reais: `make run-all && make dbt-build`, depois `make api` + `cd web && npm run dev`.
3. **Nada foi commitado ainda**: todos os arquivos estão sem rastreamento (untracked) no git. Revisar e então `git add . && git commit` (o `.env` e o `web/node_modules` já estão no `.gitignore`).
4. Criar o projeto no Neon, rodar `init-db` nele e cadastrar os 5 secrets do GitHub (ver `docs/SETUP.md` §3–4).

## Ideias para depois
- Revisão visual do Vinyl Room com dados reais (ainda não foi vista no navegador; só o build foi validado).
- Fazer o deploy da API + frontend (o FastAPI já serve o `web/dist` se ele existir).
- Testar o modo visitante `@` com uma API key real (hoje só tem teste unitário com mocks).
