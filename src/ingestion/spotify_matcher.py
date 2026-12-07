"""Text normalization and fuzzy matching engine between Last.fm scrobbles and Spotify tracks."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from rapidfuzz import fuzz

# Parenthetical or bracketed edition/collaboration tags commonly diverging between Last.fm & Spotify
_BRACKET_NOISE_RE = re.compile(
    r"[\(\[\{]\s*(?:"
    r"(?:feat\.?|ft\.?|featuring|with|prod\.?)\b[^)\]\}]*|"
    r"(?:\d{4}\s+)?(?:digital\s+)?remaster(?:ed)?(?:\s+\d{4})?[^)\]\}]*|"
    r"(?:deluxe|super\s+deluxe|expanded|collector'?s|anniversary|special|standard)\s*(?:edition|version)?[^)\]\}]*|"
    r"(?:bonus|hidden)\s+track[^)\]\}]*|"
    r"(?:radio|single|album|original|extended|explicit|clean)\s*(?:edit|version|mix)?[^)\]\}]*|"
    r"(?:mono|stereo)(?:\s+version|\s+mix)?[^)\]\}]*"
    r")\s*[\)\]\}]",
    flags=re.IGNORECASE,
)

# Dash-separated trailing noise: " - Remastered 2011", " - 2009 Remaster", " - Radio Edit", etc.
_DASH_NOISE_RE = re.compile(
    r"\s+[-\u2013\u2014]\s*(?:"
    r"(?:\d{4}\s+)?(?:digital\s+)?remaster(?:ed)?(?:\s+\d{4})?.*|"
    r"(?:radio|single|album|original|explicit|clean)\s*(?:edit|version|mix).*|"
    r"(?:deluxe|anniversary|expanded)\s*(?:edition|version).*|"
    r"(?:bonus\s+track|mono|stereo)\b.*"
    r")$",
    flags=re.IGNORECASE,
)

# Inline featured artist suffixes outside parentheses: "Song Title feat. Guest"
_INLINE_FEAT_RE = re.compile(
    r"\s+(?:feat\.?|ft\.?|featuring)\s+.+$",
    flags=re.IGNORECASE,
)

# Punctuation cleanup (keep alphanumerics and spaces)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
_WHITESPACE_RE = re.compile(r"\s+")

# Hard minimum floors to prevent false positives (e.g., right song title, wrong artist)
MIN_ARTIST_SCORE_GUARD = 55.0
MIN_TRACK_SCORE_GUARD = 55.0


@dataclass(frozen=True, slots=True)
class MatchResult:
    """Outcome of matching a Last.fm track against Spotify search candidates."""

    match_status: str  # 'matched' | 'low_confidence' | 'not_found'
    match_score: float
    match_method: str | None  # 'exact' | 'normalized' | 'fuzzy' | None
    candidate: dict[str, Any] | None


def strip_accents(text: str) -> str:
    """Remove diacritics using Unicode NFKD decomposition (e.g. 'Águas' -> 'Aguas')."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_basic(text: str) -> str:
    """Basic deterministic normalization: trim, lowercase, collapse whitespace."""
    return _WHITESPACE_RE.sub(" ", text.strip().lower())


def normalize_for_comparison(text: str) -> str:
    """Normalize text for similarity comparison (accents, symbols, whitespace)."""
    text = strip_accents(text).lower()
    text = text.replace("&", " and ")
    text = text.replace("\u2019", "'").replace("`", "'")
    text = _NON_ALNUM_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def clean_track_title(title: str) -> str:
    """Strip remaster, edition, and feat noise from a track title while keeping core name."""
    cleaned = _BRACKET_NOISE_RE.sub(" ", title)
    cleaned = _DASH_NOISE_RE.sub("", cleaned)
    cleaned = _INLINE_FEAT_RE.sub("", cleaned)
    cleaned_norm = normalize_for_comparison(cleaned)
    # Fallback if stripping removed the entire title (e.g. a track literally called "Remastered")
    return cleaned_norm or normalize_for_comparison(title)


def clean_artist_name(artist: str) -> str:
    """Strip inline featured collaborators from an artist string and normalize."""
    cleaned = _INLINE_FEAT_RE.sub("", artist)
    cleaned_norm = normalize_for_comparison(cleaned)
    return cleaned_norm or normalize_for_comparison(artist)


def compute_lastfm_track_key(artist_name: str, track_name: str) -> str:
    """Deterministic SHA-256 key linking Last.fm scrobbles to bronze.spotify_tracks_enrichment."""
    canonical = f"{normalize_basic(artist_name)}|{normalize_basic(track_name)}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_search_queries(artist_name: str, track_name: str) -> tuple[str, str]:
    """Build two-stage Spotify search queries: (strict_field_query, relaxed_fallback_query)."""
    clean_artist = clean_artist_name(artist_name)
    clean_track = clean_track_title(track_name)
    strict_query = f'track:"{clean_track}" artist:"{clean_artist}"'
    relaxed_query = f"{clean_artist} {clean_track}".strip()
    return strict_query, relaxed_query


def _score_candidate(
    lastfm_artist: str,
    lastfm_track: str,
    lastfm_album: str | None,
    candidate: dict[str, Any],
) -> tuple[float, str, float, float]:
    """Compute composite similarity score (0-100), match method, artist_score, and track_score."""
    spt_track_raw = str(candidate.get("name") or "")
    spt_artists_raw = [
        str(a.get("name") or "") for a in (candidate.get("artists") or []) if a.get("name")
    ]
    spt_album_raw = str((candidate.get("album") or {}).get("name") or "")

    # Exact normalized match check (before stripping edition/remaster noise)
    lfm_track_norm = normalize_for_comparison(lastfm_track)
    lfm_artist_norm = normalize_for_comparison(lastfm_artist)
    spt_track_norm = normalize_for_comparison(spt_track_raw)
    spt_artists_norm = [normalize_for_comparison(a) for a in spt_artists_raw]

    # Cleaned forms (after removing remasters, feats, editions)
    lfm_track_clean = clean_track_title(lastfm_track)
    lfm_artist_clean = clean_artist_name(lastfm_artist)
    spt_track_clean = clean_track_title(spt_track_raw)
    spt_artists_clean = [clean_artist_name(a) for a in spt_artists_raw]

    # Track similarity: blend strict ratio and token_set_ratio (slightly penalized to avoid
    # matching very short substrings like "Love" to "Love Story" at 100%)
    track_ratio = float(fuzz.ratio(lfm_track_clean, spt_track_clean))
    track_token_sort = float(fuzz.token_sort_ratio(lfm_track_clean, spt_track_clean))
    track_token_set = float(fuzz.token_set_ratio(lfm_track_clean, spt_track_clean)) * 0.94
    track_score = max(track_ratio, track_token_sort, track_token_set)

    # Artist similarity: take best match across all credited Spotify artists (handles collabs)
    if spt_artists_clean:
        artist_score = max(
            max(
                float(fuzz.ratio(lfm_artist_clean, spt_a)),
                float(fuzz.token_sort_ratio(lfm_artist_clean, spt_a)),
            )
            for spt_a in spt_artists_clean
        )
    else:
        artist_score = 0.0

    # Album tie-breaker bonus (+5 max) to prefer studio album edition over compilations
    album_bonus = 0.0
    if lastfm_album and spt_album_raw:
        lfm_album_clean = clean_track_title(lastfm_album)
        spt_album_clean = clean_track_title(spt_album_raw)
        if lfm_album_clean and spt_album_clean:
            album_sim = float(fuzz.token_set_ratio(lfm_album_clean, spt_album_clean))
            if album_sim >= 80.0:
                album_bonus = 5.0 * (album_sim / 100.0)

    # Classify match method
    if lfm_track_norm == spt_track_norm and lfm_artist_norm in spt_artists_norm:
        method = "exact"
        score = min(100.0, 99.0 + (album_bonus / 5.0))
    elif lfm_track_clean == spt_track_clean and lfm_artist_clean in spt_artists_clean:
        method = "normalized"
        score = min(100.0, 95.0 + album_bonus)
    else:
        method = "fuzzy"
        score = min(100.0, (0.55 * track_score) + (0.45 * artist_score) + album_bonus)

    return round(score, 2), method, artist_score, track_score


def select_best_match(
    lastfm_artist: str,
    lastfm_track: str,
    lastfm_album: str | None,
    candidates: list[dict[str, Any]],
    *,
    min_match_score: float = 75.0,
) -> MatchResult:
    """Evaluate Spotify track candidates and pick the highest-scoring reliable match."""
    if not candidates:
        return MatchResult(
            match_status="not_found",
            match_score=0.0,
            match_method=None,
            candidate=None,
        )

    best_score = -1.0
    best_method: str | None = None
    best_candidate: dict[str, Any] | None = None
    best_passes_guards = False

    for candidate in candidates:
        score, method, artist_score, track_score = _score_candidate(
            lastfm_artist,
            lastfm_track,
            lastfm_album,
            candidate,
        )
        passes_guards = (
            artist_score >= MIN_ARTIST_SCORE_GUARD and track_score >= MIN_TRACK_SCORE_GUARD
        )

        # Prefer candidates that pass both guards; break ties by score then Spotify popularity
        candidate_pop = int(candidate.get("popularity") or 0)
        best_pop = int((best_candidate or {}).get("popularity") or 0)

        is_better = (passes_guards and not best_passes_guards) or (
            passes_guards == best_passes_guards
            and (score > best_score or (score == best_score and candidate_pop > best_pop))
        )
        if is_better:
            best_score = score
            best_method = method
            best_candidate = candidate
            best_passes_guards = passes_guards

    if best_candidate is not None and best_passes_guards and best_score >= min_match_score:
        return MatchResult(
            match_status="matched",
            match_score=best_score,
            match_method=best_method,
            candidate=best_candidate,
        )

    return MatchResult(
        match_status="low_confidence",
        match_score=max(0.0, best_score),
        match_method=best_method,
        candidate=best_candidate,
    )
