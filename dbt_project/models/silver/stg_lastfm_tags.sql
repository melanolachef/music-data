with source as (

    select * from {{ source('bronze', 'lastfm_tags') }}
    where entity_type = 'artist'

),

exploded as (

    select
        regexp_replace(lower(trim(s.artist_name)), '\s+', ' ', 'g') as artist_norm,
        trim(s.artist_name) as artist_name,
        lower(trim(elem ->> 'name')) as tag_name,
        coalesce((elem ->> 'count')::integer, 0) as tag_count,
        s.fetched_at
    from source s
    left join lateral jsonb_array_elements(s.top_tags) as elem on true

),

filtered as (

    select
        artist_norm,
        artist_name,
        tag_name,
        tag_count,
        fetched_at,
        row_number() over (
            partition by artist_norm
            order by tag_count desc, tag_name asc
        ) as tag_rank
    from exploded
    where tag_name is not null
      and tag_name <> ''
      and tag_count > 0
      -- Remove tags comunitárias ruidosas do Last.fm que não representam gênero musical
      and tag_name not in (
          'seen live',
          'favorites',
          'favourites',
          'favorite',
          'favourite',
          'my music',
          'awesome',
          'spotify',
          'albums i own',
          'under 2000 listeners',
          'best',
          'love',
          'beautiful',
          'cool',
          'good',
          'all',
          '00s',
          '90s',
          '80s',
          '70s',
          '60s'
      )

),

base_artists as (

    select distinct
        regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g') as artist_norm,
        min(trim(artist_name)) over (
            partition by regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g')
        ) as artist_name,
        max(fetched_at) over (
            partition by regexp_replace(lower(trim(artist_name)), '\s+', ' ', 'g')
        ) as fetched_at
    from source

),

aggregated as (

    select
        artist_norm,
        max(case when tag_rank = 1 then tag_name end) as primary_lastfm_genre,
        array_agg(tag_name order by tag_rank) filter (where tag_rank <= 5) as lastfm_genres
    from filtered
    group by artist_norm

)

select
    b.artist_norm,
    b.artist_name,
    a.primary_lastfm_genre,
    coalesce(a.lastfm_genres, array[]::text[]) as lastfm_genres,
    b.fetched_at
from base_artists b
left join aggregated a
    on a.artist_norm = b.artist_norm
