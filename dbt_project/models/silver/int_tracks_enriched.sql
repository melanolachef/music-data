{{ config(materialized='table') }}

with distinct_scrobble_tracks as (

    select
        artist_norm,
        track_norm,
        min(artist_name) as lastfm_artist_name,
        min(track_name) as lastfm_track_name,
        mode() within group (order by album_name)
            filter (where album_name is not null) as lastfm_album_name,
        count(*) as scrobble_count,
        min(played_at_utc) as first_scrobble_at_utc,
        max(played_at_utc) as last_scrobble_at_utc
    from {{ ref('stg_lastfm_scrobbles') }}
    group by artist_norm, track_norm

),

spotify_tracks as (

    select * from {{ ref('stg_spotify_tracks') }}

),

-- Propaga o spotify_artist_id mais frequente para o mesmo artist_norm, evitando duplicar
-- um artista em dim_artistas quando uma faixa isolada (ex: B-side) não tem match no Spotify.
artist_spotify_resolution as (

    select
        artist_norm,
        mode() within group (order by spotify_artist_id) as resolved_spotify_artist_id
    from spotify_tracks
    where match_status = 'matched'
      and spotify_artist_id is not null
    group by artist_norm

),

spotify_artists as (

    select * from {{ ref('stg_spotify_artists') }}

),

lastfm_tags as (

    select * from {{ ref('stg_lastfm_tags') }}

),

joined as (

    select
        dt.artist_norm,
        dt.track_norm,
        dt.lastfm_artist_name,
        dt.lastfm_track_name,
        dt.lastfm_album_name,
        dt.scrobble_count,
        dt.first_scrobble_at_utc,
        dt.last_scrobble_at_utc,

        coalesce(st.match_status, 'pending') as match_status,
        st.match_score,
        st.match_method,
        coalesce(st.match_status = 'matched', false) as is_enriched,

        case when st.match_status = 'matched' then st.spotify_track_id end as spotify_track_id,
        coalesce(
            case when st.match_status = 'matched' then st.spotify_artist_id end,
            asr.resolved_spotify_artist_id
        ) as spotify_artist_id,
        case when st.match_status = 'matched' then st.spotify_album_id end as spotify_album_id,

        -- Chaves substitutas determinísticas (consolidam variantes de remaster que apontam pro mesmo Spotify ID)
        md5(
            coalesce(
                case when st.match_status = 'matched' and st.spotify_track_id is not null
                    then 'spotify:' || st.spotify_track_id
                end,
                'lastfm:' || dt.artist_norm || '|' || dt.track_norm
            )
        ) as musica_sk,
        md5(
            coalesce(
                'spotify:' || coalesce(
                    case when st.match_status = 'matched' then st.spotify_artist_id end,
                    asr.resolved_spotify_artist_id
                ),
                'lastfm:' || dt.artist_norm
            )
        ) as artista_sk,

        -- Nomes canônicos: prefere metadado oficial do Spotify quando matched, senão fallback Last.fm
        coalesce(
            case when st.match_status = 'matched' then st.spotify_track_name end,
            dt.lastfm_track_name
        ) as canonical_track_name,
        coalesce(
            sa.artist_name,
            case when st.match_status = 'matched' then st.spotify_artist_name end,
            dt.lastfm_artist_name
        ) as canonical_artist_name,
        coalesce(
            case when st.match_status = 'matched' then st.spotify_album_name end,
            dt.lastfm_album_name,
            'Single / Desconhecido'
        ) as canonical_album_name,

        case when st.match_status = 'matched' then st.album_image_url end as album_image_url,
        case when st.match_status = 'matched' then st.release_date end as release_date,
        case when st.match_status = 'matched' then st.release_year end as release_year,
        case when st.match_status = 'matched' then st.duration_ms end as duration_ms,
        case when st.match_status = 'matched' then st.popularity end as track_popularity,
        case when st.match_status = 'matched' then st.explicit end as explicit,
        case when st.match_status = 'matched' then st.isrc end as isrc,

        -- Atributos do artista + gênero unificado (Spotify primário, fallback Last.fm tags)
        sa.followers as artist_followers,
        sa.popularity as artist_popularity,
        sa.artist_image_url,
        initcap(
            coalesce(
                sa.primary_spotify_genre,
                lt.primary_lastfm_genre,
                'unknown'
            )
        ) as primary_genre,
        case
            when coalesce(array_length(sa.spotify_genres, 1), 0) > 0 then sa.spotify_genres
            when coalesce(array_length(lt.lastfm_genres, 1), 0) > 0 then lt.lastfm_genres
            else array[]::text[]
        end as genres
    from distinct_scrobble_tracks dt
    left join spotify_tracks st
        on st.artist_norm = dt.artist_norm
       and st.track_norm = dt.track_norm
    left join artist_spotify_resolution asr
        on asr.artist_norm = dt.artist_norm
    left join spotify_artists sa
        on sa.spotify_artist_id = coalesce(
            case when st.match_status = 'matched' then st.spotify_artist_id end,
            asr.resolved_spotify_artist_id
        )
    left join lastfm_tags lt
        on lt.artist_norm = dt.artist_norm

)

select * from joined
