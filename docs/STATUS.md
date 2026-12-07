# Status do Projeto — 2026-12-07 (Arquitetura 100% Spotify)

## Concluído (Refatoração Completa para 100% Spotify)
- **Motivo da mudança:** Last.fm passou a exigir assinatura paga (Last.fm Pro) para API keys em 01/12/2026.
- **Bronze (`01_init_bronze.sql`):** `spotify_plays`, `spotify_tracks`, `spotify_artists`, `pipeline_runs`.
- **Ingestão Python (`src/ingestion/`):**
  - `spotify_auth.py`: assistente OAuth 2.0 loopback (`make spotify-auth`) para gerar `SPOTIFY_REFRESH_TOKEN`.
  - `spotify_client.py`: OAuth 2.0 Refresh Token + retry 401/429/5xx + batch `/tracks` e `/artists` (50 IDs/request).
  - `spotify_plays.py`: ingestão incremental de `/me/player/recently-played` com watermark + overlap de 60s.
  - `spotify_history.py`: backfill histórico a partir de `Streaming_History_Audio_*.json`.
- **dbt Core (`dbt_project/`):** Silver (`stg_spotify_plays`, `stg_spotify_tracks`, `stg_spotify_artists`, `int_tracks_enriched`) e Gold Star Schema (`fato_scrobbles`, `dim_musicas`, `dim_artistas`, `dim_tempo`) + testes genéricos e 4 testes singulares.
- **GitHub Actions:** `ci.yml` + `daily_pipeline.yml` rodando a cada **3 horas** (`0 */3 * * *`) com apenas 4 secrets.
- **API & Frontend 3D (`src/api/` + `web/`):** 3D Vinyl Room lendo a camada Gold + importador client-side de JSON do Spotify para visitantes (zero OAuth).

## Próximos passos (com suas credenciais)
1. Seguir `docs/SETUP.md` (§1 e §2): criar o app no Spotify Developer Dashboard (`http://127.0.0.1:8888/callback`), preencher `.env` e rodar `make spotify-auth`.
2. Rodar `make up && make run-all && make dbt-build` para popular com suas músicas reais.
3. Abrir `make api` + `cd web && npm run dev` (`http://localhost:5173`) para testar o 3D Vinyl Room no navegador.
4. Configurar Neon + os 4 secrets no GitHub e fazer o primeiro commit/push.
