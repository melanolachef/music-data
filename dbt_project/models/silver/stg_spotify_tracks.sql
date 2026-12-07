with source as (

    select * from {{ source('bronze', 'spotify_tracks') }}

)

select
    trim(spotify_track_id) as spotify_track_id,
    trim(track_name) as track_name,
    trim(spotify_artist_id) as spotify_artist_id,
    trim(artist_name) as artist_name,
    regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g') as artist_norm,
    nullif(trim(spotify_album_id), '') as spotify_album_id,
    coalesce(nullif(trim(album_name), ''), 'Single / Desconhecido') as album_name,
    coalesce(nullif(lower(trim(album_type)), ''), 'album') as album_type,
    nullif(trim(album_image_url), '') as album_image_url,
    album_release_date as album_release_date_raw,
    album_release_date_precision,
    -- Normaliza datas parciais do Spotify (YYYY, YYYY-MM, YYYY-MM-DD) protegendo anos inválidos
    case
        when album_release_date ~ '^\d{4}-\d{2}-\d{2}$'
             and left(album_release_date, 4)::integer between 1900 and 2100
             and substring(album_release_date from 6 for 2)::integer between 1 and 12
             and substring(album_release_date from 9 for 2)::integer between 1 and 31
            then album_release_date::date
        when album_release_date ~ '^\d{4}-\d{2}$'
             and left(album_release_date, 4)::integer between 1900 and 2100
             and substring(album_release_date from 6 for 2)::integer between 1 and 12
            then (album_release_date || '-01')::date
        when album_release_date ~ '^\d{4}$'
             and album_release_date::integer between 1900 and 2100
            then (album_release_date || '-01-01')::date
        else null
    end as release_date,
    case
        when album_release_date ~ '^\d{4}'
             and left(album_release_date, 4)::integer between 1900 and 2100
            then left(album_release_date, 4)::smallint
        else null
    end as release_year,
    duration_ms,
    popularity,
    explicit,
    nullif(trim(isrc), '') as isrc,
    track_number,
    disc_number,
    enriched_at
from source
