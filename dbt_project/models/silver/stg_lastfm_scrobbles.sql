with source as (

    select * from {{ source('bronze', 'lastfm_scrobbles') }}

),

cleaned as (

    select
        scrobble_hash,
        trim(lastfm_username) as lastfm_username,
        played_at_uts,
        played_at_utc,
        played_at_utc at time zone '{{ var("local_timezone") }}' as played_at_local,
        cast(played_at_utc at time zone '{{ var("local_timezone") }}' as date) as played_date_local,
        extract(hour from (played_at_utc at time zone '{{ var("local_timezone") }}'))::smallint as played_hour_local,
        trim(track_name) as track_name,
        nullif(trim(track_mbid), '') as track_mbid,
        trim(artist_name) as artist_name,
        nullif(trim(artist_mbid), '') as artist_mbid,
        nullif(trim(album_name), '') as album_name,
        nullif(trim(album_mbid), '') as album_mbid,
        nullif(trim(track_url), '') as track_url,
        regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g') as artist_norm,
        regexp_replace(lower(trim(track_name)), '\s+', ' ', 'g') as track_norm,
        ingested_at,
        row_number() over (
            partition by scrobble_hash
            order by ingested_at desc
        ) as row_num
    from source
    where trim(track_name) <> ''
      and trim(artist_name) <> ''

)

select
    scrobble_hash,
    lastfm_username,
    played_at_uts,
    played_at_utc,
    played_at_local,
    played_date_local,
    played_hour_local,
    track_name,
    track_mbid,
    artist_name,
    artist_mbid,
    album_name,
    album_mbid,
    track_url,
    artist_norm,
    track_norm,
    ingested_at
from cleaned
where row_num = 1
