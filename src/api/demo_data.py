"""Curated audiophile demo collection shown when the Gold Data Warehouse has 0 rows yet."""

from __future__ import annotations

from typing import Any

# Warm, tactile vinyl spine palette (audiophile editorial tones — never generic neon)
SPINE_PALETTE = [
    "#8E3B2E",  # terracotta oxide
    "#2F4858",  # deep slate petrol
    "#5B6B4F",  # olive moss
    "#9E6B3B",  # toasted ochre
    "#4A3B52",  # plum charcoal
    "#354F52",  # cedar pine
    "#7A4E3B",  # walnut sienna
    "#2E3A47",  # midnight ink
    "#8A5A44",  # warm copper
    "#555B45",  # archival sage
    "#6B3A3A",  # oxblood sleeve
    "#3E4A59",  # steel navy
]


def deterministic_spine_color(seed: str) -> str:
    """Pick a consistent audiophile spine color from a deterministic string seed."""
    idx = sum(ord(ch) * (i + 1) for i, ch in enumerate(seed)) % len(SPINE_PALETTE)
    return SPINE_PALETTE[idx]


def get_demo_shelf_payload(period: str = "all") -> dict[str, Any]:
    """Return a rich showcase vinyl shelf payload modeled after the Gold Star Schema."""
    albums = [
        {
            "id": "demo-in-rainbows",
            "shelf_rank": 1,
            "album_name": "In Rainbows",
            "artist_name": "Radiohead",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/1/14/Inrainbowscover.png",
            "spine_color": "#9E3A2B",
            "release_year": 2007,
            "release_decade": "2000s",
            "primary_genre": "Art Rock",
            "total_scrobbles": 148,
            "total_minutes": 592.4,
            "unique_tracks_played": 10,
            "avg_popularity": 76,
            "first_played_at": "2024-02-11T22:14:00Z",
            "last_played_at": "2026-12-06T23:41:00Z",
            "tracks": [
                {"track_name": "Weird Fishes/Arpeggi", "scrobbles": 31, "duration_ms": 318186},
                {"track_name": "Nude", "scrobbles": 27, "duration_ms": 255386},
                {"track_name": "Reckoner", "scrobbles": 24, "duration_ms": 290213},
                {"track_name": "All I Need", "scrobbles": 19, "duration_ms": 228760},
                {"track_name": "Jigsaw Falling Into Place", "scrobbles": 17, "duration_ms": 248893},
            ],
        },
        {
            "id": "demo-elis-e-tom",
            "shelf_rank": 2,
            "album_name": "Elis & Tom",
            "artist_name": "Elis Regina & Antônio Carlos Jobim",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/0/0a/Elis_e_Tom.jpg",
            "spine_color": "#5B6B4F",
            "release_year": 1974,
            "release_decade": "1970s",
            "primary_genre": "Bossa Nova",
            "total_scrobbles": 119,
            "total_minutes": 398.2,
            "unique_tracks_played": 12,
            "avg_popularity": 69,
            "first_played_at": "2024-03-04T19:02:00Z",
            "last_played_at": "2026-12-05T18:10:00Z",
            "tracks": [
                {"track_name": "Águas de Março", "scrobbles": 34, "duration_ms": 212400},
                {"track_name": "Só Tinha de Ser com Você", "scrobbles": 22, "duration_ms": 229000},
                {"track_name": "Triste", "scrobbles": 18, "duration_ms": 159000},
                {"track_name": "Corcovado", "scrobbles": 15, "duration_ms": 236000},
            ],
        },
        {
            "id": "demo-ram",
            "shelf_rank": 3,
            "album_name": "Random Access Memories",
            "artist_name": "Daft Punk",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/a/a7/Random_Access_Memories.jpg",
            "spine_color": "#262523",
            "release_year": 2013,
            "release_decade": "2010s",
            "primary_genre": "French Touch",
            "total_scrobbles": 112,
            "total_minutes": 618.5,
            "unique_tracks_played": 11,
            "avg_popularity": 81,
            "first_played_at": "2024-01-19T21:30:00Z",
            "last_played_at": "2026-12-04T22:05:00Z",
            "tracks": [
                {"track_name": "Instant Crush", "scrobbles": 29, "duration_ms": 337560},
                {"track_name": "Giorgio by Moroder", "scrobbles": 21, "duration_ms": 544626},
                {"track_name": "Touch", "scrobbles": 19, "duration_ms": 498960},
                {"track_name": "Get Lucky", "scrobbles": 16, "duration_ms": 369626},
            ],
        },
        {
            "id": "demo-blonde",
            "shelf_rank": 4,
            "album_name": "Blonde",
            "artist_name": "Frank Ocean",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/a/a0/Blonde_-_Frank_Ocean.jpeg",
            "spine_color": "#6E7F6B",
            "release_year": 2016,
            "release_decade": "2010s",
            "primary_genre": "Alternative R&B",
            "total_scrobbles": 97,
            "total_minutes": 389.0,
            "unique_tracks_played": 14,
            "avg_popularity": 84,
            "first_played_at": "2024-05-09T01:12:00Z",
            "last_played_at": "2026-12-03T00:44:00Z",
            "tracks": [
                {"track_name": "Nights", "scrobbles": 28, "duration_ms": 307151},
                {"track_name": "Self Control", "scrobbles": 23, "duration_ms": 249667},
                {"track_name": "Pink + White", "scrobbles": 18, "duration_ms": 184516},
                {"track_name": "Ivy", "scrobbles": 14, "duration_ms": 249191},
            ],
        },
        {
            "id": "demo-clube-da-esquina",
            "shelf_rank": 5,
            "album_name": "Clube da Esquina",
            "artist_name": "Milton Nascimento & Lô Borges",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/4/45/Clubedaesquina.jpg",
            "spine_color": "#8A5A44",
            "release_year": 1972,
            "release_decade": "1970s",
            "primary_genre": "MPB",
            "total_scrobbles": 91,
            "total_minutes": 344.8,
            "unique_tracks_played": 13,
            "avg_popularity": 66,
            "first_played_at": "2024-04-12T16:40:00Z",
            "last_played_at": "2026-12-02T19:12:00Z",
            "tracks": [
                {"track_name": "Tudo Que Você Podia Ser", "scrobbles": 24, "duration_ms": 176500},
                {
                    "track_name": "Um Girassol da Cor de Seu Cabelo",
                    "scrobbles": 20,
                    "duration_ms": 252000,
                },
                {"track_name": "Cais", "scrobbles": 17, "duration_ms": 165000},
                {"track_name": "O Trem Azul", "scrobbles": 14, "duration_ms": 244000},
            ],
        },
        {
            "id": "demo-kind-of-blue",
            "shelf_rank": 6,
            "album_name": "Kind of Blue",
            "artist_name": "Miles Davis",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/9/9c/MilesDavisKindofBlue.jpg",
            "spine_color": "#2F4858",
            "release_year": 1959,
            "release_decade": "1950s",
            "primary_genre": "Modal Jazz",
            "total_scrobbles": 84,
            "total_minutes": 728.0,
            "unique_tracks_played": 5,
            "avg_popularity": 71,
            "first_played_at": "2024-01-28T23:50:00Z",
            "last_played_at": "2026-12-01T23:18:00Z",
            "tracks": [
                {"track_name": "So What", "scrobbles": 26, "duration_ms": 562466},
                {"track_name": "Blue in Green", "scrobbles": 22, "duration_ms": 337533},
                {"track_name": "Flamenco Sketches", "scrobbles": 19, "duration_ms": 566266},
                {"track_name": "Freddie Freeloader", "scrobbles": 17, "duration_ms": 589266},
            ],
        },
        {
            "id": "demo-currents",
            "shelf_rank": 7,
            "album_name": "Currents",
            "artist_name": "Tame Impala",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/9/9b/Tame_Impala_-_Currents.png",
            "spine_color": "#4A3B52",
            "release_year": 2015,
            "release_decade": "2010s",
            "primary_genre": "Psychedelic Pop",
            "total_scrobbles": 79,
            "total_minutes": 362.1,
            "unique_tracks_played": 10,
            "avg_popularity": 83,
            "first_played_at": "2024-06-03T14:20:00Z",
            "last_played_at": "2026-11-29T20:15:00Z",
            "tracks": [
                {"track_name": "Let It Happen", "scrobbles": 25, "duration_ms": 467586},
                {
                    "track_name": "The Less I Know the Better",
                    "scrobbles": 19,
                    "duration_ms": 216320,
                },
                {
                    "track_name": "New Person, Same Old Mistakes",
                    "scrobbles": 16,
                    "duration_ms": 363240,
                },
            ],
        },
        {
            "id": "demo-tpab",
            "shelf_rank": 8,
            "album_name": "To Pimp a Butterfly",
            "artist_name": "Kendrick Lamar",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/f/f6/Kendrick_Lamar_-_To_Pimp_a_Butterfly.png",
            "spine_color": "#3A3734",
            "release_year": 2015,
            "release_decade": "2010s",
            "primary_genre": "Jazz Rap",
            "total_scrobbles": 74,
            "total_minutes": 371.6,
            "unique_tracks_played": 12,
            "avg_popularity": 78,
            "first_played_at": "2024-07-15T18:11:00Z",
            "last_played_at": "2026-11-27T17:45:00Z",
            "tracks": [
                {"track_name": "Wesley's Theory", "scrobbles": 19, "duration_ms": 287360},
                {"track_name": "Alright", "scrobbles": 17, "duration_ms": 219333},
                {"track_name": "King Kunta", "scrobbles": 15, "duration_ms": 234693},
            ],
        },
        {
            "id": "demo-rumours",
            "shelf_rank": 9,
            "album_name": "Rumours",
            "artist_name": "Fleetwood Mac",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/f/fb/FMacRumours.PNG",
            "spine_color": "#9E6B3B",
            "release_year": 1977,
            "release_decade": "1970s",
            "primary_genre": "Classic Rock",
            "total_scrobbles": 68,
            "total_minutes": 251.4,
            "unique_tracks_played": 9,
            "avg_popularity": 85,
            "first_played_at": "2024-08-20T11:05:00Z",
            "last_played_at": "2026-11-25T15:32:00Z",
            "tracks": [
                {"track_name": "Dreams", "scrobbles": 21, "duration_ms": 257800},
                {"track_name": "The Chain", "scrobbles": 18, "duration_ms": 270213},
                {"track_name": "Silver Springs", "scrobbles": 14, "duration_ms": 288000},
            ],
        },
        {
            "id": "demo-construcao",
            "shelf_rank": 10,
            "album_name": "Construção",
            "artist_name": "Chico Buarque",
            "cover_url": "https://upload.wikimedia.org/wikipedia/en/0/0a/Chico_Buarque_-_Constru%C3%A7%C3%A3o.jpg",
            "spine_color": "#354F52",
            "release_year": 1971,
            "release_decade": "1970s",
            "primary_genre": "MPB",
            "total_scrobbles": 61,
            "total_minutes": 228.7,
            "unique_tracks_played": 8,
            "avg_popularity": 64,
            "first_played_at": "2024-09-02T20:40:00Z",
            "last_played_at": "2026-11-22T21:11:00Z",
            "tracks": [
                {"track_name": "Construção", "scrobbles": 23, "duration_ms": 384000},
                {"track_name": "Deus Lhe Pague", "scrobbles": 16, "duration_ms": 198000},
                {"track_name": "Cotidiano", "scrobbles": 12, "duration_ms": 169000},
            ],
        },
    ]

    return {
        "mode": "demo",
        "notice": (
            "Modo demonstração ativo (camada Gold sem dados reais ainda). "
            "Configure .env + make run-all && make dbt-build "
            "ou digite qualquer @ público do Last.fm."
        ),
        "username": "vinyl-showcase",
        "period": period,
        "stats": {
            "total_scrobbles": 933,
            "total_hours": 71.4,
            "unique_artists": 10,
            "unique_tracks": 104,
            "discovery_rate_pct": 34.2,
            "avg_session_minutes": 42.5,
            "longest_streak_days": 29,
            "peak_period": "Noite",
            "top_genre": "Art Rock",
            "listener_archetype": "Curador de Álbuns",
        },
        "albums": albums,
    }
