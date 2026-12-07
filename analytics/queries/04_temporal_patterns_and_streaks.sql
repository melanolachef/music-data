-- =============================================================================
-- 04. Padrões Temporais (Mapa de Calor Dia x Período) & Maior Streak Consecutivo
-- =============================================================================
-- Pergunta de negócio:
--   Em quais dias da semana e períodos do dia você mais ouve música, e qual
--   foi a maior sequência ininterrupta de dias ouvindo música (Gaps & Islands)?
-- =============================================================================

-- Parte A: Matriz Dia da Semana x Período do Dia
select
    t.dia_semana_iso,
    t.nome_dia_semana,
    f.periodo_dia,
    count(*) as total_scrobbles,
    round(coalesce(sum(f.duration_minutes), 0) / 60.0, 2) as total_horas,
    round(
        100.0 * count(*) / nullif(sum(count(*)) over (partition by t.dia_semana_iso), 0),
        1
    ) as pct_no_dia
from gold.fato_scrobbles f
inner join gold.dim_tempo t on t.tempo_sk = f.tempo_sk
group by t.dia_semana_iso, t.nome_dia_semana, f.periodo_dia
order by t.dia_semana_iso, f.periodo_dia;

-- Parte B: Maior sequência consecutiva de dias com escuta (Gaps & Islands)
with listening_days as (

    select distinct t.data
    from gold.fato_scrobbles f
    inner join gold.dim_tempo t on t.tempo_sk = f.tempo_sk

),

islands as (

    select
        data,
        data - (row_number() over (order by data))::integer as island_group
    from listening_days

),

streaks as (

    select
        min(data) as streak_inicio,
        max(data) as streak_fim,
        count(*) as dias_consecutivos
    from islands
    group by island_group

)

select
    streak_inicio,
    streak_fim,
    dias_consecutivos
from streaks
order by dias_consecutivos desc, streak_fim desc
limit 5;
