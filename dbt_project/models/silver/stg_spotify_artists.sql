with source as (

    select * from {{ source('bronze', 'spotify_artists') }}

)

select
    trim(spotify_artist_id) as spotify_artist_id,
    trim(artist_name) as artist_name,
    regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g') as artist_norm,
    popularity,
    followers,
    nullif(trim(artist_image_url), '') as artist_image_url,
    nullif(lower(trim(genres ->> 0)), '') as primary_spotify_genre,
    coalesce(
        array(
            select lower(trim(g))
            from jsonb_array_elements_text(genres) as g
            where trim(g) <> ''
        ),
        array[]::text[]
    ) as spotify_genres,
    enriched_at
from source
