with enriched as (

    select * from {{ ref('int_tracks_enriched') }}

),

ranked as (

    select
        musica_sk,
        artista_sk,
        canonical_track_name as track_name,
        canonical_artist_name as artist_name,
        canonical_album_name as album_name,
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
        match_status,
        match_score,
        is_enriched,
        row_number() over (
            partition by musica_sk
            order by
                is_enriched desc,
                match_score desc nulls last,
                scrobble_count desc,
                canonical_track_name asc
        ) as row_num
    from enriched

)

select
    musica_sk,
    artista_sk,
    track_name,
    artist_name,
    album_name,
    spotify_album_id,
    album_image_url,
    release_date,
    release_year,
    release_decade,
    duration_ms,
    duration_seconds,
    popularity,
    explicit,
    primary_genre,
    isrc,
    spotify_track_id,
    match_status,
    match_score,
    is_enriched
from ranked
where row_num = 1
