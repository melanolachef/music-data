with plays as (

    select * from {{ ref('stg_spotify_plays') }}

),

tracks as (

    select
        spotify_track_id,
        musica_sk,
        artista_sk,
        duration_ms,
        is_enriched
    from {{ ref('int_tracks_enriched') }}

)

select
    p.play_hash as scrobble_sk,
    to_char(p.played_date_local, 'YYYYMMDD')::integer as tempo_sk,
    t.musica_sk,
    t.artista_sk,
    p.spotify_user_id,
    p.played_at_ms,
    p.played_at_utc,
    p.played_at_local,
    p.played_hour_local as played_hour,
    case
        when p.played_hour_local between 0 and 5 then 'Madrugada'
        when p.played_hour_local between 6 and 11 then 'Manhã'
        when p.played_hour_local between 12 and 17 then 'Tarde'
        else 'Noite'
    end as periodo_dia,
    p.context_type,
    p.source,
    coalesce(p.ms_played, t.duration_ms) as ms_played,
    t.duration_ms,
    case
        when coalesce(p.ms_played, t.duration_ms) is not null
            then round(coalesce(p.ms_played, t.duration_ms) / 60000.0, 2)
        else null
    end as duration_minutes,
    t.is_enriched,
    p.ingested_at
from plays p
inner join tracks t
    on t.spotify_track_id = p.spotify_track_id
