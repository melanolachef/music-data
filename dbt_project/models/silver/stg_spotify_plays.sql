with source as (

    select * from {{ source('bronze', 'spotify_plays') }}

),

cleaned as (

    select
        play_hash,
        trim(spotify_user_id) as spotify_user_id,
        played_at_ms,
        played_at_utc,
        played_at_utc at time zone '{{ var("local_timezone") }}' as played_at_local,
        cast(played_at_utc at time zone '{{ var("local_timezone") }}' as date) as played_date_local,
        extract(hour from (played_at_utc at time zone '{{ var("local_timezone") }}'))::smallint as played_hour_local,
        trim(spotify_track_id) as spotify_track_id,
        ms_played,
        coalesce(nullif(lower(trim(context_type)), ''), 'unknown') as context_type,
        nullif(trim(context_uri), '') as context_uri,
        source,
        ingested_at,
        row_number() over (
            partition by play_hash
            order by ingested_at desc
        ) as row_num
    from source
    where trim(spotify_track_id) <> ''

)

select
    play_hash,
    spotify_user_id,
    played_at_ms,
    played_at_utc,
    played_at_local,
    played_date_local,
    played_hour_local,
    spotify_track_id,
    ms_played,
    context_type,
    context_uri,
    source,
    ingested_at
from cleaned
where row_num = 1
