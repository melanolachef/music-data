with source as (

    select * from {{ source('bronze', 'spotify_tracks_enrichment') }}

),

cleaned as (

    select
        lastfm_track_key,
        regexp_replace(lower(trim(lastfm_artist_name)), '\s+', ' ', 'g') as artist_norm,
        regexp_replace(lower(trim(lastfm_track_name)), '\s+', ' ', 'g') as track_norm,
        trim(lastfm_artist_name) as lastfm_artist_name,
        trim(lastfm_track_name) as lastfm_track_name,
        nullif(trim(lastfm_album_name), '') as lastfm_album_name,
        match_status,
        match_score,
        match_method,
        nullif(trim(spotify_track_id), '') as spotify_track_id,
        nullif(trim(spotify_track_name), '') as spotify_track_name,
        nullif(trim(spotify_artist_id), '') as spotify_artist_id,
        nullif(trim(spotify_artist_name), '') as spotify_artist_name,
        nullif(trim(spotify_album_id), '') as spotify_album_id,
        nullif(trim(spotify_album_name), '') as spotify_album_name,
        nullif(trim(album_image_url), '') as album_image_url,
        album_release_date as album_release_date_raw,
        album_release_date_precision,
        -- Normaliza datas parciais do Spotify (YYYY, YYYY-MM, YYYY-MM-DD) protegendo anos inválidos (ex: 0000)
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
        enriched_at,
        row_number() over (
            partition by
                regexp_replace(lower(trim(lastfm_artist_name)), '\s+', ' ', 'g'),
                regexp_replace(lower(trim(lastfm_track_name)), '\s+', ' ', 'g')
            order by
                (match_status = 'matched') desc,
                match_score desc nulls last,
                enriched_at desc
        ) as row_num
    from source

)

select
    lastfm_track_key,
    artist_norm,
    track_norm,
    lastfm_artist_name,
    lastfm_track_name,
    lastfm_album_name,
    match_status,
    match_score,
    match_method,
    spotify_track_id,
    spotify_track_name,
    spotify_artist_id,
    spotify_artist_name,
    spotify_album_id,
    spotify_album_name,
    album_image_url,
    album_release_date_raw,
    album_release_date_precision,
    release_date,
    release_year,
    duration_ms,
    popularity,
    explicit,
    isrc,
    enriched_at
from cleaned
where row_num = 1
