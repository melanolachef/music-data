-- =============================================================================
-- 01. Análise de Sessões de Escuta (Sessionization com Window Functions)
-- =============================================================================
-- Pergunta de negócio:
--   Quantas sessões de escuta acontecem por semana, qual a duração média e o
--   tamanho das maratonas musicais (considerando quebra de sessão após 30 min
--   de inatividade)?
-- =============================================================================

with ordered_scrobbles as (

    select
        f.scrobble_sk,
        f.spotify_user_id,
        f.played_at_utc,
        f.played_at_local,
        f.periodo_dia,
        f.duration_minutes,
        t.is_fim_de_semana,
        m.primary_genre,
        lag(f.played_at_utc) over (
            partition by f.spotify_user_id
            order by f.played_at_utc
        ) as prev_played_at_utc
    from gold.fato_scrobbles f
    inner join gold.dim_tempo t on t.tempo_sk = f.tempo_sk
    inner join gold.dim_musicas m on m.musica_sk = f.musica_sk

),

session_flags as (

    select
        *,
        case
            when prev_played_at_utc is null
                 or extract(epoch from (played_at_utc - prev_played_at_utc)) > 1800
                then 1
            else 0
        end as is_new_session
    from ordered_scrobbles

),

sessionized as (

    select
        *,
        sum(is_new_session) over (
            partition by spotify_user_id
            order by played_at_utc
            rows between unbounded preceding and current row
        ) as session_number
    from session_flags

),

sessions as (

    select
        spotify_user_id,
        session_number,
        min(played_at_local) as session_start_local,
        max(played_at_local) as session_end_local,
        bool_or(is_fim_de_semana) as is_fim_de_semana,
        count(*) as tracks_in_session,
        round(
            greatest(
                extract(epoch from (max(played_at_utc) - min(played_at_utc))) / 60.0,
                coalesce(sum(duration_minutes), 0)
            )::numeric,
            2
        ) as session_duration_minutes,
        mode() within group (order by primary_genre) as dominant_genre
    from sessionized
    group by spotify_user_id, session_number

)

select
    case when is_fim_de_semana then 'Fim de Semana' else 'Dia Útil' end as tipo_dia,
    count(*) as total_sessoes,
    round(avg(tracks_in_session), 1) as media_faixas_por_sessao,
    round(avg(session_duration_minutes), 1) as duracao_media_min,
    max(tracks_in_session) as maior_maratona_faixas,
    max(session_duration_minutes) as maior_sessao_min,
    mode() within group (order by dominant_genre) as genero_dominante
from sessions
group by is_fim_de_semana
order by is_fim_de_semana;
