-- =============================================================================
-- 05. Consulta da Estante de Vinis 3D (Top Álbuns com Capas & Telemetria Gold)
-- =============================================================================
-- Alimenta diretamente a estante de vinis e o toca-discos interativo com
-- estatísticas consolidadas por álbum diretamente da camada Gold.
-- =============================================================================

with track_plays as (

    select
        m.album_name,
        a.artist_name,
        m.spotify_album_id,
        m.album_image_url,
        m.release_year,
        m.release_decade,
        m.primary_genre,
        m.track_name,
        m.duration_ms,
        m.popularity,
        count(*) as track_scrobbles,
        min(f.played_at_utc) as first_played_at,
        max(f.played_at_utc) as last_played_at
    from gold.fato_scrobbles f
    inner join gold.dim_musicas m on m.musica_sk = f.musica_sk
    inner join gold.dim_artistas a on a.artista_sk = f.artista_sk
    where m.album_name <> 'Single / Desconhecido'
    group by
        m.album_name,
        a.artist_name,
        m.spotify_album_id,
        m.album_image_url,
        m.release_year,
        m.release_decade,
        m.primary_genre,
        m.track_name,
        m.duration_ms,
        m.popularity

),

album_summary as (

    select
        album_name,
        artist_name,
        max(spotify_album_id) as spotify_album_id,
        max(album_image_url) as album_image_url,
        max(release_year) as release_year,
        max(release_decade) as release_decade,
        mode() within group (order by primary_genre) as primary_genre,
        sum(track_scrobbles) as total_scrobbles,
        count(distinct track_name) as unique_tracks_played,
        round(
            coalesce(sum(track_scrobbles * coalesce(duration_ms, 210000)), 0) / 60000.0,
            1
        ) as total_minutes,
        round(avg(popularity)::numeric, 0) as avg_popularity,
        min(first_played_at) as first_played_at,
        max(last_played_at) as last_played_at,
        jsonb_agg(
            jsonb_build_object(
                'track_name', track_name,
                'scrobbles', track_scrobbles,
                'duration_ms', duration_ms
            )
            order by track_scrobbles desc, track_name asc
        ) as tracks
    from track_plays
    group by album_name, artist_name

)

select
    row_number() over (order by total_scrobbles desc, total_minutes desc) as shelf_rank,
    *
from album_summary
order by total_scrobbles desc, total_minutes desc
limit 24;
