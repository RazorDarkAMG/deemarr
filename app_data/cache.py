"""
Cache management for Deemon Remote application.
"""
import os
import json
import hashlib
from datetime import datetime, timedelta
from .constants import CACHE_PATH, HOME_TICKER_SUBJECTS

# Module-level cache variables
_home_cache = {"data": None, "ts": None, "key": None}


def home_cache_key(cfg=None):
    """Build a cache key reflecting active UI language and resolved Deezer ARL."""
    from .config import get_effective_deezer_arl
    from .i18n import get_current_language

    lang = get_current_language(cfg)
    arl = get_effective_deezer_arl(cfg)
    arl_fp = hashlib.sha256(arl.encode("utf-8")).hexdigest()[:12] if arl else "none"
    return f"{lang}:{arl_fp}"


def invalidate_home_cache():
    """Clear the in-memory homepage cache so next visit refreshes immediately."""
    global _home_cache
    _home_cache = {"data": None, "ts": None, "key": None}


def load_cache():
    """Load cache from JSON file"""
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "recent_albums": [],
        "featured_rows": [],
        "last_build": None,
        "genres": []
    }


def save_cache(cache):
    """Save cache to JSON file"""
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)


def build_featured_rows(cfg):
    """Build featured playlist rows from config"""
    from .deezer import deezer_get_playlist
    
    rows = []
    for raw in cfg.get("featured_playlists", []):
        try:
            meta, tracks = deezer_get_playlist(raw)
            items = []
            for tr in tracks[:cfg["cache"]["homepage_limit"]]:
                album = tr.get("album", {})
                items.append({
                    "title": tr.get("title"),
                    "subtitle": tr.get("artist", {}).get("name"),
                    "cover": album.get("cover_xl") or album.get("cover_big") or album.get("cover"),
                    "album_id": album.get("id"),
                    "track_id": tr.get("id")
                })
            rows.append({
                "title": meta.get("title", "Playlist"),
                "subtitle": (meta.get("creator") or {}).get("name", ""),
                "playlist_id": meta.get("id"),
                "items": items
            })
        except Exception:
            continue
    return rows


def cached_home_context(cfg, cache):
    """Rebuild homepage context synchronously and memoize for 30 minutes."""
    from .deezer import deezer_trending_albums, deezer_trending_artists, deezer_chart_playlists, deezer_get_playlist, deezer_get
    from .deemix import parse_recent_tracks
    from .log_parser import get_recent_downloads  # NEW: Import log parser
    
    global _home_cache
    now = datetime.now()
    cache_key = home_cache_key(cfg)
    
    # Return fresh cache if available (within 30 minutes) and matching locale/ARL
    if (
        _home_cache.get("data")
        and _home_cache.get("ts")
        and _home_cache.get("key") == cache_key
        and now - _home_cache["ts"] < timedelta(minutes=30)
    ):
        return _home_cache["data"]

    limit = int(cfg.get("cache", {}).get("homepage_limit", 12))

    subs = HOME_TICKER_SUBJECTS[:]
    import random as _rand
    _rand.shuffle(subs)
    quick_links = subs[:7]

    try:
        chart_albums = deezer_trending_albums(cfg=cfg, limit=30)
        print(f"[cache] Successfully fetched {len(chart_albums)} trending albums")
    except Exception as e:
        print(f"[cache] Failed to fetch trending albums: {e}")
        if (cache or {}).get("chart_albums_key") == cache_key:
            chart_albums = (cache or {}).get("chart_albums", [])
        else:
            chart_albums = []
        if chart_albums:
            print(f"[cache] Using cached trending albums: {len(chart_albums)} items")
    
    try:
        chart_artists = deezer_trending_artists(cfg=cfg, limit=24)
        print(f"[cache] Successfully fetched {len(chart_artists)} trending artists")
    except Exception as e:
        print(f"[cache] Failed to fetch trending artists: {e}")
        if (cache or {}).get("chart_artists_key") == cache_key:
            chart_artists = (cache or {}).get("chart_artists", [])
        else:
            chart_artists = []
        if chart_artists:
            print(f"[cache] Using cached trending artists: {len(chart_artists)} items")

    spotlight_album = chart_albums[0] if chart_albums else None
    spotlight_artist = chart_artists[0] if chart_artists else None

    trending_albums = (chart_albums or [])[:max(8, limit)]
    trending_artists = (chart_artists or [])[:min(12, len(chart_artists))] if chart_artists else []

    community_playlists = (cache or {}).get("community_playlists", [])
    if not community_playlists:
        try:
            print("[cache] Fetching community playlists from Deezer...")
            pls = deezer_chart_playlists(limit=60)
            import random as _rnd
            _rnd.shuffle(pls)
            community_playlists = pls[:20]
            print(f"[cache] Successfully fetched {len(community_playlists)} community playlists")
        except Exception as e:
            print(f"[cache] Failed to fetch community playlists: {e}")
            print("[cache] Community playlists will be empty (API may be blocked or rate limited)")
            community_playlists = []
    else:
        print(f"[cache] Using cached community playlists: {len(community_playlists)} items")
    community_playlists = community_playlists[:20]
    
    # NEW: Get recent downloads from Deemon logs instead of parse_recent_tracks
    recent_downloads = []
    log_path = cfg.get("paths", {}).get("deemon_log", None)
    
    try:
        print(f"[cache] Attempting to load recent downloads from log: {log_path}")
        recent_downloads = get_recent_downloads(
            log_path=log_path,
            deezer_get_func=deezer_get,
            days=2,
            limit=12
        )
        print(f"[cache] Successfully loaded {len(recent_downloads)} recent downloads from Deemon logs")
    except Exception as e:
        print(f"[cache] Failed to load from logs, falling back to parse_recent_tracks: {e}")
        # Fallback to old method if log parsing fails
        try:
            recent_downloads = parse_recent_tracks(days=2, limit=12)
        except Exception as e2:
            print(f"[cache] Fallback also failed: {e2}")
            recent_downloads = (cache or {}).get("recent_downloads", [])
    
    recent_downloads = recent_downloads[:12]
    
    featured_playlists = []
    featured_playlist_ids = (cfg.get("featured_playlists", []) or [])[:12]
    if featured_playlist_ids:
        print(f"[cache] Fetching {len(featured_playlist_ids)} featured playlists...")
    for raw in featured_playlist_ids:
        try:
            meta, _ = deezer_get_playlist(raw)
            if meta: 
                featured_playlists.append(meta)
        except Exception as e:
            print(f"[cache] Failed to fetch playlist {raw}: {e}")
            continue
    if featured_playlists:
        print(f"[cache] Successfully loaded {len(featured_playlists)} featured playlists")
    elif featured_playlist_ids:
        print("[cache] Warning: No featured playlists loaded (API may be blocked)")

    ctx = dict(
        quick_links=quick_links,
        spotlight_album=spotlight_album,
        spotlight_artist=spotlight_artist,
        trending_albums=trending_albums,
        trending_artists=trending_artists,
        community_playlists=community_playlists,
        recent_downloads=recent_downloads,
        featured_playlists=featured_playlists,
        theme=cfg.get("theme","dark"),
        limit=limit
    )

    _home_cache = {"data": ctx, "ts": now, "key": cache_key, "needs_refresh": False}

    try:
        disk = load_cache()
        disk["chart_albums"] = chart_albums
        disk["chart_albums_key"] = cache_key
        disk["chart_artists"] = chart_artists
        disk["chart_artists_key"] = cache_key
        disk["community_playlists"] = community_playlists
        disk["recent_downloads"] = recent_downloads
        disk["featured_playlists"] = featured_playlists
        disk["last_update"] = now.isoformat()
        save_cache(disk)
    except Exception as e:
        print(f"[cache] Failed to save disk cache: {e}")

    return ctx


def prewarm_cache(cfg):
    """Prewarm cache with recent albums and featured rows"""
    from .deemix import parse_recent_albums
    
    cache = load_cache()
    try:
        recent = parse_recent_albums(days=2, limit=cfg["cache"]["homepage_limit"])
        featured = build_featured_rows(cfg)
        cache["recent_albums"] = recent
        cache["featured_rows"] = featured
        cache["last_build"] = datetime.now().isoformat()
        save_cache(cache)
    except Exception:
        pass


def refresh_home_cache_background(cfg):
    """Background job to refresh homepage cache without blocking"""
    print("[cache] Background refresh started...")
    try:
        cache = load_cache()
        # This will populate the global _home_cache
        cached_home_context(cfg, cache)
        print("[cache] Background refresh completed successfully")
    except Exception as e:
        print(f"[cache] Background refresh failed: {e}")

