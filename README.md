# Music Habits Data Warehouse & 3D Vinyl Room

[![Live Demo](https://img.shields.io/badge/Live%20Demo-3D%20Vinyl%20Room-d96b38?style=flat)](https://music-data-vinyl-room.onrender.com/)
[![CI](https://github.com/melanolachef/music-data/actions/workflows/ci.yml/badge.svg)](https://github.com/melanolachef/music-data/actions/workflows/ci.yml)
[![Scheduled Pipeline](https://github.com/melanolachef/music-data/actions/workflows/daily_pipeline.yml/badge.svg)](https://github.com/melanolachef/music-data/actions/workflows/daily_pipeline.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![dbt Core](https://img.shields.io/badge/dbt-Core-FF694B?logo=dbt&logoColor=white)](https://docs.getdbt.com/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React + Three.js](https://img.shields.io/badge/React%2019%20%2B%20Three.js-3D%20Vinyl%20Room-1a1613?logo=threedotjs&logoColor=white)](web/)
[![Ruff](https://img.shields.io/badge/code%20style-ruff-261230?logo=ruff&logoColor=white)](https://docs.astral.sh/ruff/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Projeto de portfólio end-to-end de **Engenharia de Dados e Analytics Engineering** que constrói um **Data Warehouse de Hábitos Musicais 100% Spotify** (micro-batch incremental via OAuth 2.0 + backfill de histórico completo em JSON) em arquitetura **Medallion (Bronze → Silver → Gold em Star Schema)** — culminando na experiência interativa **[3D Vinyl Room (ao vivo)](https://music-data-vinyl-room.onrender.com/)**, onde seus álbuns mais ouvidos viram uma estante de vinis com capas `640×640` que tocam em um toca-discos articulado.

[![3D Vinyl Room — Live Preview](docs/assets/vinyl-room-preview.jpg)](https://music-data-vinyl-room.onrender.com/)
> **Acesse ao vivo:** [music-data-vinyl-room.onrender.com](https://music-data-vinyl-room.onrender.com/) *(plano gratuito do Render pode levar ~30s para acordar na primeira visita; você também pode testar com o seu próprio JSON do Spotify direto no navegador).*

---

## Arquitetura do Projeto

```mermaid
flowchart LR
    subgraph Sources["Fontes (Spotify)"]
        API_RP["Spotify Web API\n(/me/player/recently-played)"]
        JSON_HIST["Extended Streaming History\n(Backfill JSON oficial)"]
        API_CAT["Spotify Catalog API\n(/tracks & /artists em lotes de 50)"]
    end

    subgraph Ingestion["Ingestão Python (uv + httpx + psycopg)"]
        INC["Micro-batch Incremental\n(OAuth Refresh Token + Watermark)"]
        IMP["Importador Histórico\n& Enriquecimento em Lote"]
    end

    subgraph Warehouse["PostgreSQL 16 (Docker Local / Neon Prod)"]
        BRZ[("Bronze\nRaw + JSONB + Auditoria")]
        SLV[("Silver (dbt)\nLimpeza + Normalização")]
        GLD[("Gold (dbt)\nStar Schema + Testes")]
    end

    subgraph Consumption["Automação, Analytics & Experiência 3D"]
        GHA["GitHub Actions\n(CI + Execução a cada 3h)"]
        SQL["Queries Analíticas\n(Window Functions & Coortes)"]
        API["FastAPI\n(Gold Star Schema)"]
        WEB["3D Vinyl Room\n(Estante de Vinis + Toca-Discos)"]
    end

    API_RP --> INC --> BRZ
    JSON_HIST --> IMP --> BRZ
    BRZ --> API_CAT --> BRZ
    BRZ --> SLV --> GLD
    GLD --> SQL
    GLD --> API --> WEB
    GHA -. orquestra a cada 3h .-> INC
    GHA -. orquestra a cada 3h .-> SLV
```

### Modelagem Dimensional — Camada Gold (Star Schema)

```mermaid
erDiagram
    fato_scrobbles }o--|| dim_tempo : "tempo_sk"
    fato_scrobbles }o--|| dim_musicas : "musica_sk"
    fato_scrobbles }o--|| dim_artistas : "artista_sk"
    dim_musicas }o--|| dim_artistas : "artista_sk"

    fato_scrobbles {
        varchar scrobble_sk PK
        int tempo_sk FK
        varchar musica_sk FK
        varchar artista_sk FK
        varchar spotify_user_id
        timestamptz played_at_utc
        smallint played_hour
        varchar periodo_dia
        varchar context_type
        varchar source
        int duration_ms
    }

    dim_musicas {
        varchar musica_sk PK
        varchar artista_sk FK
        text track_name
        text album_name
        text album_image_url
        date release_date
        smallint release_year
        int duration_ms
        smallint popularity
        boolean explicit
        text primary_genre
        varchar spotify_track_id
    }

    dim_artistas {
        varchar artista_sk PK
        text artist_name
        text primary_genre
        int followers
        smallint popularity
        text artist_image_url
        varchar spotify_artist_id
    }

    dim_tempo {
        int tempo_sk PK
        date data
        smallint ano
        smallint trimestre
        smallint mes
        smallint dia_semana_iso
        boolean is_fim_de_semana
    }
```

---

## Decisões de Arquitetura & Boas Práticas

1. **Micro-batch a cada 3 horas + Backfill Histórico (Batch + Incremental):** o endpoint `/me/player/recently-played` do Spotify expõe até 50 faixas recentes. O pipeline roda a cada **3 horas** no GitHub Actions (`after=<ultimo_played_at_ms>` com *overlap* de 60s), enquanto o comando `import-history` permite carregar **anos inteiros** do *Spotify Extended Streaming History* (`Streaming_History_Audio_*.json`) de uma vez.
2. **Idempotência garantida na origem:** cada reprodução gera um `play_hash` determinístico (SHA-256 de usuário + timestamp em ms + `spotify_track_id`) inserido via `unnest(...) ON CONFLICT DO NOTHING`. Reexecuções geram **0 duplicatas**.
3. **Enriquecimento eficiente em lotes de 50 IDs:** metadados de faixas pendentes (do backfill JSON) e de artistas inéditos (`genres`, `followers`, `popularity`, `artist_image_url`) são buscados em blocos de **50 IDs por request** com respeito ao cabeçalho `Retry-After` em HTTP `429`.
4. **Qualidade de dados no dbt:** normalização segura de datas parciais do Spotify (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`), testes genéricos de integridade referencial em todo o Star Schema e **4 testes singulares de regra de negócio** (incluindo reconciliação 1:1 Bronze → Gold).
5. **Visualização tátil (3D Vinyl Room):** sala de audição audiófila com estante de madeira cujas lombadas revelam a capa `640×640` no hover; o clique coloca o disco no prato giratório com braço articulado e encarte analítico da camada Gold. Qualquer visitante também pode clicar em **"Testar com seu JSON Spotify"** para visualizar a própria estante **100% no navegador** (sem OAuth e sem envio de dados ao servidor).

---

## Perguntas Analíticas Respondidas (`analytics/queries/`)

| Query | Técnica SQL Aplicada | Insight Respondido |
|---|---|---|
| [01_listening_sessions.sql](analytics/queries/01_listening_sessions.sql) | `LAG()` + gap de 30 min + `SUM() OVER` | Duração média de sessões, maior maratona e comparação dia útil vs. fim de semana |
| [02_discovery_vs_repetition.sql](analytics/queries/02_discovery_vs_repetition.sql) | `ROW_NUMBER()` + média móvel 3 meses | Taxa mensal de descoberta de novas faixas/artistas vs. repetição |
| [03_artist_retention_cohorts.sql](analytics/queries/03_artist_retention_cohorts.sql) | Coortes de retenção (`M0, M+1, M+3, M+6`) | % de artistas descobertos que permanecem na rotação meses depois |
| [04_temporal_patterns_and_streaks.sql](analytics/queries/04_temporal_patterns_and_streaks.sql) | Matriz Dia×Período + *Gaps & Islands* | Horários de pico de escuta e maior sequência consecutiva de dias (*streak*) |
| [05_vinyl_shelf_albums.sql](analytics/queries/05_vinyl_shelf_albums.sql) | Agregação `jsonb_agg` + `MODE()` | Ranking de álbuns, capas 640×640 e tracklist que alimentam a Estante 3D |

---

## Como Executar Localmente

> 📘 Guia passo a passo de onde pegar cada chave (Spotify App, OAuth Refresh Token, Neon e GitHub Secrets): **[docs/SETUP.md](docs/SETUP.md)**

### 1. Configurar ambiente e subir o banco
```bash
cp .env.example .env
# Preencha SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET no .env

make install       # Instala Python 3.12 + dependências + dbt + FastAPI via uv
make spotify-auth  # Abre o login OAuth uma única vez e imprime o SPOTIFY_REFRESH_TOKEN
make up            # Sobe PostgreSQL 16 local (porta 5433) já com schemas & tabelas Bronze
```

### 2. Executar o pipeline ELT (Bronze → Silver → Gold)
```bash
make run-all       # Ingestão incremental (/me/player/recently-played) + artistas em lote
make dbt-build     # Materializa Silver + Gold (Star Schema) e roda todos os testes de qualidade

# (Opcional) Backfill de anos de histórico usando o JSON oficial do Spotify:
uv run python -m src.main import-history ./data/Streaming_History_Audio_2025.json
```

### 3. Abrir o 3D Vinyl Room
```bash
# Terminal 1 — API FastAPI (http://localhost:8000)
make api

# Terminal 2 — Frontend 3D (http://localhost:5173)
cd web && npm install && npm run dev
```

### 4. Qualidade e Testes
```bash
make lint          # Ruff check
make test          # Pytest (unitários do cliente OAuth, ingestão, backfill JSON e API)
make dbt-test      # Testes de integridade referencial e regras de negócio
make web-build     # Typecheck + build de produção do frontend 3D
```

---

## Automação & Deploy em Produção (GitHub Actions + Neon + Render)

- **Pipeline agendado ([daily_pipeline.yml](.github/workflows/daily_pipeline.yml)):** executa automaticamente **a cada 3 horas** contra o PostgreSQL serverless no **Neon**. Configure apenas 4 secrets em *Settings → Secrets and variables → Actions*:
  - `DATABASE_URL` *(URI completa do Neon com `?sslmode=require`)*
  - `SPOTIFY_CLIENT_ID`
  - `SPOTIFY_CLIENT_SECRET`
  - `SPOTIFY_REFRESH_TOKEN`
- **3D Vinyl Room ao vivo ([Dockerfile](Dockerfile) + [render.yaml](render.yaml)):** build multi-stage unificado (Node 22 → `web/dist` + Python 3.12 Slim/FastAPI) pronto para deploy gratuito 1-clique via Render Blueprint conectado ao Neon (ou frontend na Vercel via `web/vercel.json`). Veja [docs/SETUP.md](docs/SETUP.md).
