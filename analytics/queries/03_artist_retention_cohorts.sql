-- =============================================================================
-- 03. Retenção de Artistas por Coorte de Descoberta (M0, M+1, M+3, M+6)
-- =============================================================================
-- Pergunta de negócio:
--   Dos artistas descobertos em um determinado mês (M0), quantos % continuam
--   sendo ouvidos 1, 3 e 6 meses depois?
-- =============================================================================

with artist_monthly_activity as (

    select distinct
        f.artista_sk,
        date_trunc('month', t.data)::date as activity_month
    from gold.fato_scrobbles f
    inner join gold.dim_tempo t on t.tempo_sk = f.tempo_sk

),

artist_cohorts as (

    select
        artista_sk,
        min(activity_month) as cohort_month
    from artist_monthly_activity
    group by artista_sk

),

cohort_offsets as (

    select
        c.cohort_month,
        c.artista_sk,
        (
            (extract(year from age(a.activity_month, c.cohort_month))::int * 12)
            + extract(month from age(a.activity_month, c.cohort_month))::int
        ) as months_since_discovery
    from artist_cohorts c
    inner join artist_monthly_activity a
        on a.artista_sk = c.artista_sk

),

cohort_summary as (

    select
        to_char(cohort_month, 'YYYY-MM') as coorte_descoberta,
        count(distinct artista_sk) filter (where months_since_discovery = 0) as artistas_m0,
        count(distinct artista_sk) filter (where months_since_discovery = 1) as retidos_m1,
        count(distinct artista_sk) filter (where months_since_discovery = 3) as retidos_m3,
        count(distinct artista_sk) filter (where months_since_discovery = 6) as retidos_m6
    from cohort_offsets
    group by cohort_month

)

select
    coorte_descoberta,
    artistas_m0,
    retidos_m1,
    round(100.0 * retidos_m1 / nullif(artistas_m0, 0), 1) as retencao_m1_pct,
    retidos_m3,
    round(100.0 * retidos_m3 / nullif(artistas_m0, 0), 1) as retencao_m3_pct,
    retidos_m6,
    round(100.0 * retidos_m6 / nullif(artistas_m0, 0), 1) as retencao_m6_pct
from cohort_summary
order by coorte_descoberta desc;
