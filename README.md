# Music Habits Data Warehouse & 3D Vinyl Room

[![CI](https://github.com/melanolachef/music-data/actions/workflows/ci.yml/badge.svg)](https://github.com/melanolachef/music-data/actions/workflows/ci.yml)
[![Daily Pipeline](https://github.com/melanolachef/music-data/actions/workflows/daily_pipeline.yml/badge.svg)](https://github.com/melanolachef/music-data/actions/workflows/daily_pipeline.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![dbt Core](https://img.shields.io/badge/dbt-Core-FF694B?logo=dbt&logoColor=white)](https://docs.getdbt.com/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React + Motion](https://img.shields.io/badge/React%2019-3D%20Vinyl%20Room-1a1613?logo=react&logoColor=white)](web/)
[![Ruff](https://img.shields.io/badge/code%20style-ruff-261230?logo=ruff&logoColor=white)](https://docs.astral.sh/ruff/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Projeto de portfólio end-to-end de **Engenharia de Dados e Analytics Engineering** que constrói um **Data Warehouse de Hábitos Musicais**, combinando o histórico de reprodução e tags comunitárias do **Last.fm** com metadados oficiais e capas em alta resolução (`640×640`) do **Spotify** em arquitetura **Medallion (Bronze → Silver → Gold em Star Schema)** — culminando em uma experiência interativa **3D Vinyl Room** onde seus álbuns mais ouvidos viram uma estante de vinis que tocam em um toca-discos articulado (com suporte ao modo visitante para qualquer `@` público do Last.fm).

---

## Arquitetura do Projeto

```mermaid
flowchart LR
    subgraph Sources["Fontes (APIs)"]
        LFM["Last.fm API\n(getRecentTracks + TopTags)"]
        SPT["Spotify Web API\n(Search + Batch Artists)"]
    end

    subgraph Ingestion["Ingestão Python (uv + httpx + psycopg)"]
        EXT["Extração Incremental\n& Rate Limiting"]
        MAT["Normalização & Matching\n(2 Estágios + Cache Negativo)"]
    end

    subgraph Warehouse["PostgreSQL 16 (Docker Local / Neon Prod)"]
        BRZ[("Bronze\nRaw + JSONB + Auditoria")]
        SLV[("Silver (dbt)\nLimpeza + Unificação")]
        GLD[("Gold (dbt)\nStar Schema + 72 Testes")]
    end

    subgraph Consumption["Automação, Analytics & Experiência 3D"]
        GHA["GitHub Actions\n(CI + Pipeline Diário)"]
        SQL["Queries Analíticas\n(Window Functions & Coortes)"]
        API["FastAPI\n(Gold DW + @Last.fm Live)"]
        WEB["3D Vinyl Room\n(Estante de Vinis + Toca-Discos)"]
    end

    LFM --> EXT --> BRZ
    BRZ --> MAT --> SPT --> BRZ
    BRZ --> SLV --> GLD
    GLD --> SQL
    GLD --> API --> WEB
    LFM -. modo visitante .-> API
    GHA -. orquestra diariamente .-> EXT
    GHA -. orquestra diariamente .-> MAT
    GHA -. orquestra diariamente .-> SLV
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
        varchar lastfm_username
        timestamptz played_at_utc
        smallint played_hour
        varchar periodo_dia
        int duration_ms
        boolean is_enriched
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

1. **Idempotência de ponta a ponta:** cada scrobble gera um `scrobble_hash` determinístico (SHA-256) carregado via `unnest(...) ON CONFLICT DO NOTHING`. Reexecuções no mesmo intervalo geram **0 duplicatas**.
2. **Paginação cronológica *crash-safe*:** a API do Last.fm devolve a página 1 com os eventos mais recentes. O extrator fixa `to_ts` no início da corrida (evitando deriva de página), descobre `totalPages` e persiste da página mais antiga para a mais recente — garantindo avanço monotônico do *watermark* (`MAX(played_at_uts)`) mesmo em backfills interrompidos.
3. **Matching em 2 estágios + Cache Negativo (Spotify):** normaliza acentos (NFKD), remove ruídos divergentes (`Remastered 2011`, `(feat. ...)`, `(Deluxe Edition)`, `- Radio Edit`), aplica busca `strict` → `relaxed`, score ponderado (`rapidfuzz`), bônus de desempate por álbum e guarda contra falsos positivos. Faixas `not_found`/`low_confidence` ficam registradas na Bronze para evitar desperdício diário de cota.
4. **Consolidação dimensional no dbt:** variantes de remaster que apontam para o mesmo `spotify_track_id` consolidam em uma única `musica_sk`, e faixas isoladas sem match herdam o `artista_sk` canônico do artista. Validado por **72 testes de qualidade** (incluindo reconciliação 1:1 Bronze → Gold).
5. **Visualização tátil (3D Vinyl Room):** interface inspirada em sala de audição audiófila (estante de madeira com lombadas verticais que deslizam e revelam a capa 640×640 no hover; clique coloca o disco no prato giratório com braço articulado e encarte analítico da camada Gold).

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

### Pré-requisitos
- [Docker & Docker Compose](https://docs.docker.com/get-docker/)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Node.js 20+](https://nodejs.org/) *(apenas para o frontend 3D Vinyl Room)*

### 1. Configurar ambiente e subir o banco

> 📘 Passo a passo de onde obter cada chave (Last.fm, Spotify, Neon e secrets do GitHub): **[docs/SETUP.md](docs/SETUP.md)**

```bash
cp .env.example .env
# Preencha LASTFM_API_KEY, LASTFM_USERNAME, SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET

make install    # Instala Python 3.12 + dependências + dbt + FastAPI via uv
make up         # Sobe PostgreSQL 16 local (porta 5433) já com schemas & tabelas Bronze
```

### 2. Executar o pipeline ELT (Bronze → Silver → Gold)
```bash
make run-all    # Last.fm scrobbles (incremental) -> Last.fm tags -> Spotify enrichment
make dbt-build  # Materializa Silver + Gold (Star Schema) e roda os 72 testes de qualidade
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
make lint       # Ruff check
make test       # Pytest (unitários de Last.fm, Spotify matching e API)
make dbt-test   # Testes de integridade referencial e regras de negócio
make web-build  # Typecheck + build de produção do frontend 3D
```

---

## Automação em Produção (GitHub Actions + Neon)

O workflow [daily_pipeline.yml](.github/workflows/daily_pipeline.yml) executa diariamente às **06:00 UTC (03:00 BRT)** contra o PostgreSQL serverless no **Neon**. Basta configurar 5 secrets em *Settings → Secrets and variables → Actions*:
- `DATABASE_URL` *(URI completa do Neon com `?sslmode=require`)*
- `LASTFM_API_KEY`
- `LASTFM_USERNAME`
- `SPOTIFY_CLIENT_ID`
- `SPOTIFY_CLIENT_SECRET`

---

## Roadmap Concluído

- [x] **Etapa 1:** Arquitetura Medallion, estrutura de pastas e modelagem da camada Bronze
- [x] **Etapa 2:** Infraestrutura Docker/PostgreSQL, DDL Bronze, ingestão incremental Last.fm (`scrobbles` + `tags`) e testes unitários
- [x] **Etapa 3:** Enriquecimento incremental via Spotify API (faixas + artistas em lote de 50), normalização/matching com cache negativo e capas `640×640`
- [x] **Etapa 4:** Projeto dbt Core (camadas Silver e Gold em Star Schema + 72 testes de qualidade)
- [x] **Etapa 5:** GitHub Actions (CI + pipeline diário no Neon), 5 queries analíticas avançadas, API FastAPI e **3D Vinyl Room** (estante de vinis + toca-discos + modo visitante `@last.fm`)
