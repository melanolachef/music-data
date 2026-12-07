-- =============================================================================
-- 02. Taxa de Descoberta vs. Repetição Mensal (Window Functions + Média Móvel)
-- =============================================================================
-- Pergunta de negócio:
--   Qual % da escuta mensal corresponde a faixas/artistas inéditos (descoberta)
--   versus repertório já conhecido (repetição), e como essa tendência evolui
--   na média móvel de 3 meses?
-- =============================================================================

with ranked_plays as (

    select
        t.ano_mes,
        f.scrobble_sk,
        f.musica_sk,
        f.artista_sk,
        row_number() over (
            partition by f.spotify_user_id, f.musica_sk
            order by f.played_at_utc
        ) as track_play_seq,
        row_number() over (
            partition by f.spotify_user_id, f.artista_sk
            order by f.played_at_utc
        ) as artist_play_seq
    from gold.fato_scrobbles f
    inner join gold.dim_tempo t on t.tempo_sk = f.tempo_sk

),

monthly_metrics as (

    select
        ano_mes,
        count(*) as total_scrobbles,
        count(*) filter (where track_play_seq = 1) as faixas_descobertas,
        count(*) filter (where track_play_seq > 1) as faixas_repetidas,
        count(*) filter (where artist_play_seq = 1) as novos_artistas,
        round(
            100.0 * count(*) filter (where track_play_seq = 1) / nullif(count(*), 0),
            2
        ) as taxa_descoberta_pct
    from ranked_plays
    group by ano_mes

)

select
    ano_mes,
    total_scrobbles,
    faixas_descobertas,
    faixas_repetidas,
    novos_artistas,
    taxa_descoberta_pct,
    round(
        avg(taxa_descoberta_pct) over (
            order by ano_mes
            rows between 2 preceding and current row
        ),
        2
    ) as media_movel_3m_descoberta_pct
from monthly_metrics
order by ano_mes desc;
