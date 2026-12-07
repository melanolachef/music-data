with enriched as (

    select * from {{ ref('int_tracks_enriched') }}

),

ranked as (

    select
        artista_sk,
        canonical_artist_name as artist_name,
        artist_norm,
        spotify_artist_id,
        primary_genre,
        genres,
        artist_followers as followers,
        artist_popularity as popularity,
        artist_image_url,
        (spotify_artist_id is not null) as is_enriched,
        min(first_scrobble_at_utc) over (partition by artista_sk) as first_scrobble_at_utc,
        max(last_scrobble_at_utc) over (partition by artista_sk) as last_scrobble_at_utc,
        row_number() over (
            partition by artista_sk
            order by
                (artist_followers is not null) desc,
                (primary_genre <> 'Unknown') desc,
                scrobble_count desc,
                canonical_artist_name asc
        ) as row_num
    from enriched

)

select
    artista_sk,
    artist_name,
    artist_norm,
    spotify_artist_id,
    primary_genre,
    genres,
    followers,
    popularity,
    artist_image_url,
    is_enriched,
    first_scrobble_at_utc,
    last_scrobble_at_utc
from ranked
where row_num = 1
