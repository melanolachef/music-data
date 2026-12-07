with enriched as (

    select * from {{ ref('int_tracks_enriched') }}

)

select
    musica_sk,
    artista_sk,
    track_name,
    artist_name,
    album_name,
    album_type,
    spotify_album_id,
    album_image_url,
    release_date,
    release_year,
    case
        when release_year is not null
            then ((release_year / 10) * 10)::text || 's'
        else null
    end as release_decade,
    duration_ms,
    case
        when duration_ms is not null
            then round(duration_ms / 1000.0, 2)
        else null
    end as duration_seconds,
    track_popularity as popularity,
    explicit,
    primary_genre,
    isrc,
    spotify_track_id,
    is_enriched
from enriched
