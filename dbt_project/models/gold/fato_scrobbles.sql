with scrobbles as (

    select * from {{ ref('stg_lastfm_scrobbles') }}

),

tracks as (

    select
        artist_norm,
        track_norm,
        musica_sk,
        artista_sk,
        duration_ms,
        is_enriched
    from {{ ref('int_tracks_enriched') }}

)

select
    s.scrobble_hash as scrobble_sk,
    to_char(s.played_date_local, 'YYYYMMDD')::integer as tempo_sk,
    t.musica_sk,
    t.artista_sk,
    s.lastfm_username,
    s.played_at_uts,
    s.played_at_utc,
    s.played_at_local,
    s.played_hour_local as played_hour,
    case
        when s.played_hour_local between 0 and 5 then 'Madrugada'
        when s.played_hour_local between 6 and 11 then 'Manhã'
        when s.played_hour_local between 12 and 17 then 'Tarde'
        else 'Noite'
    end as periodo_dia,
    t.duration_ms,
    case
        when t.duration_ms is not null
            then round(t.duration_ms / 60000.0, 2)
        else null
    end as duration_minutes,
    t.is_enriched,
    s.ingested_at
from scrobbles s
inner join tracks t
    on t.artist_norm = s.artist_norm
   and t.track_norm = s.track_norm
