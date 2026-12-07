{{ config(materialized='table') }}

with played_tracks as (

    select
        spotify_track_id,
        count(*) as play_count,
        min(played_at_utc) as first_play_at_utc,
        max(played_at_utc) as last_play_at_utc
    from {{ ref('stg_spotify_plays') }}
    group by spotify_track_id

),

spotify_tracks as (

    select * from {{ ref('stg_spotify_tracks') }}

),

spotify_artists as (

    select * from {{ ref('stg_spotify_artists') }}

)

select
    pt.spotify_track_id,
    pt.play_count,
    pt.first_play_at_utc,
    pt.last_play_at_utc,

    md5('spotify:' || pt.spotify_track_id) as musica_sk,
    md5(
        coalesce(
            'spotify:' || st.spotify_artist_id,
            'unknown:' || pt.spotify_track_id
        )
    ) as artista_sk,

    (st.spotify_track_id is not null) as is_enriched,
    st.spotify_artist_id,
    st.spotify_album_id,

    coalesce(st.track_name, 'Faixa Pendente (' || pt.spotify_track_id || ')') as track_name,
    coalesce(sa.artist_name, st.artist_name, 'Artista Desconhecido') as artist_name,
    coalesce(
        sa.artist_norm,
        st.artist_norm,
        'artista desconhecido'
    ) as artist_norm,
    coalesce(st.album_name, 'Single / Desconhecido') as album_name,
    coalesce(st.album_type, 'album') as album_type,
    st.album_image_url,
    st.release_date,
    st.release_year,
    st.duration_ms,
    st.popularity as track_popularity,
    st.explicit,
    st.isrc,

    sa.followers as artist_followers,
    sa.popularity as artist_popularity,
    sa.artist_image_url,
    initcap(coalesce(sa.primary_spotify_genre, 'unknown')) as primary_genre,
    coalesce(sa.spotify_genres, array[]::text[]) as genres
from played_tracks pt
left join spotify_tracks st
    on st.spotify_track_id = pt.spotify_track_id
left join spotify_artists sa
    on sa.spotify_artist_id = st.spotify_artist_id
