"""
Deezer API integration for Deemon Remote application.
"""
import re
import random
import requests
from .constants import DEEZER_API

# Module-level session for connection pooling
SESSION = requests.Session()
SESSION.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
    'Accept': 'application/json',
    'Accept-Language': 'en-US,en;q=0.9'
})

# Last.fm cache
_LASTFM_BIO_CACHE = {}
_LASTFM_KEY_CACHE = {"value": None}


def deezer_get(path, params=None, timeout=10):
    """Make GET request to Deezer API"""
    try:
        r = SESSION.get(DEEZER_API + path, params=params or {}, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 403:
            # Don't print for every 403 - cache.py will handle logging
            pass
        raise
    except Exception:
        raise


def deezer_search_tracks(query):
    """Search for tracks on Deezer"""
    j = deezer_get("/search/track", params={"q": query, "limit": 1})
    if j.get("data"): 
        return j["data"][0]
    return None


def deezer_get_playlist(playlist_id):
    """Get playlist metadata and tracks"""
    pid = str(playlist_id).strip()
    if pid.startswith("http"):
        m = re.search(r"/playlist/(\d+)", pid)
        if m: 
            pid = m.group(1)
    meta = deezer_get(f"/playlist/{pid}")
    tracks = deezer_get(f"/playlist/{pid}/tracks", params={"limit": 200})
    return meta, tracks.get("data", [])


def deezer_get_album(album_id):
    """Get album metadata"""
    aid = str(album_id).strip()
    if aid.startswith("http"):
        m = re.search(r"/album/(\d+)", aid)
        if m: 
            aid = m.group(1)
    return deezer_get(f"/album/{aid}")


def deezer_get_album_tracks(album_id, limit=5):
    """Get tracks from an album"""
    j = deezer_get(f"/album/{album_id}/tracks", params={"limit": limit})
    return j.get("data", [])


def deezer_get_artist(artist_id):
    """Get artist metadata, albums, top tracks, and similar artists"""
    aid = str(artist_id).strip()
    if aid.startswith("http"):
        m = re.search(r"/artist/(\d+)", aid)
        if m: 
            aid = m.group(1)
    meta = deezer_get(f"/artist/{aid}")
    albums = deezer_get(f"/artist/{aid}/albums", params={"limit": 200})
    top = deezer_get(f"/artist/{aid}/top", params={"limit": 10})
    
    similar = []
    try:
        related = deezer_get(f"/artist/{aid}/related", params={"limit": 12})
        similar = related.get("data", [])
    except Exception:
        pass
    
    return meta, albums.get("data", []), top.get("data", []), similar


def get_similar_albums_for_album(meta, max_items=12):
    """Return diversified albums similar to the current album."""
    try:
        album_id = str(meta.get("id"))
        main_artist = meta.get("artist") or {}
        main_artist_id = str(main_artist.get("id") or "").strip()

        picks = []
        seen_album_ids = set()
        seen_artist_ids = set([main_artist_id])

        if main_artist_id:
            rel = deezer_get(f"/artist/{main_artist_id}/related", params={"limit": 30})
            related = rel.get("data") or []

            random.shuffle(related)
            for ra in related:
                ra_id = str(ra.get("id") or "")
                if not ra_id or ra_id in seen_artist_ids:
                    continue
                j = deezer_get(f"/artist/{ra_id}/albums", params={"limit": 25})
                albums = j.get("data") or []

                best = None
                best_fans = -1
                for a in albums:
                    aid = a.get("id")
                    if not aid or aid in seen_album_ids:
                        continue
                    a_artist = (a.get("artist") or {}).get("id")
                    if str(a_artist) == main_artist_id:
                        continue
                    fans = a.get("fans") or 0
                    if fans > best_fans:
                        best_fans = fans
                        best = a
                if best:
                    seen_album_ids.add(best.get("id"))
                    seen_artist_ids.add(ra_id)
                    picks.append(best)
                if len(picks) >= max_items:
                    break

        if not picks:
            chart = deezer_chart_albums(limit=max_items*3)
            for a in chart:
                a_artist = (a.get("artist") or {}).get("id")
                aid = a.get("id")
                if str(a_artist) == main_artist_id or aid in seen_album_ids:
                    continue
                if a_artist in seen_artist_ids:
                    continue
                seen_album_ids.add(aid)
                seen_artist_ids.add(a_artist)
                picks.append(a)
                if len(picks) >= max_items:
                    break

        random.shuffle(picks)
        return picks[:max_items]
    except Exception:
        return []


def deezer_chart_albums(limit=30):
    """Get chart albums"""
    j = deezer_get("/chart/0/albums", params={"limit": limit})
    return j.get("data", [])


def deezer_chart_artists(limit=30):
    """Get chart artists"""
    j = deezer_get("/chart/0/artists", params={"limit": limit})
    return j.get("data", [])


def deezer_chart_playlists(limit=60):
    """Get chart playlists"""
    j = deezer_get("/chart/0/playlists", params={"limit": limit})
    return j.get("data", [])


def deezer_genres():
    """Fetch and cache Deezer genres list, splitting combined genres."""
    from .cache import load_cache, save_cache
    
    cache = load_cache()
    if cache.get("processed_genres"):
        return cache["processed_genres"]
    
    try:
        j = requests.get("https://api.deezer.com/genre", timeout=10).json()
        raw_genres = [g for g in j.get("data", []) if g.get("id")]
        
        processed_genres = []
        seen_names = set()
        
        for genre in raw_genres:
            original_name = genre.get("name", "")
            if not original_name:
                continue
                
            split_names = []
            for delimiter in ['/', '.']:
                if delimiter in original_name:
                    split_names = original_name.split(delimiter)
                    break
            else:
                split_names = [original_name]
            
            for name in split_names:
                clean_name = name.strip()
                if clean_name and clean_name.lower() not in seen_names:
                    seen_names.add(clean_name.lower())
                    processed_genres.append({
                        "id": genre["id"],
                        "name": clean_name,
                        "picture": genre.get("picture", ""),
                        "picture_small": genre.get("picture_small", ""),
                        "picture_medium": genre.get("picture_medium", ""),
                        "picture_big": genre.get("picture_big", ""),
                        "picture_xl": genre.get("picture_xl", "")
                    })
        
        processed_genres.sort(key=lambda x: x["name"].lower())
        
    except Exception as e:
        print(f"[deezer_genres] Error: {e}")
        processed_genres = []
    
    cache["processed_genres"] = processed_genres
    save_cache(cache)
    return processed_genres


def find_genre_by_name(name):
    """Case-insensitive exact match on Deezer genre name."""
    nm = (name or "").strip().lower()
    for g in deezer_genres():
        if (g.get("name") or "").strip().lower() == nm:
            return g
    return None


def _get_lastfm_api_key_from_cfg():
    """Get Last.fm API key from config"""
    from .config import load_cfg
    try:
        c = load_cfg()
        return ((c.get("integrations") or {}).get("lastfm_api_key") or "").strip()
    except Exception:
        return ""


def lastfm_get_artist_bio(artist_name):
    """Fetch artist bio from Last.fm via config.json key."""
    try:
        if not artist_name:
            return ""
        key = _LASTFM_KEY_CACHE.get("value")
        if not key:
            key = _get_lastfm_api_key_from_cfg()
            _LASTFM_KEY_CACHE["value"] = key
        if not key:
            return ""

        url = "http://ws.audioscrobbler.com/2.0/"
        params = {
            "method": "artist.getinfo",
            "artist": artist_name,
            "api_key": key,
            "format": "json",
            "autocorrect": 1,
        }
        cache_key = (artist_name.lower(),)
        if cache_key in _LASTFM_BIO_CACHE:
            return _LASTFM_BIO_CACHE[cache_key]

        resp = requests.get(url, params=params, timeout=8)
        if not resp.ok:
            return ""
        data = resp.json() or {}
        bio = ((((data.get("artist") or {}).get("bio")) or {}))
        text = bio.get("content") or bio.get("summary") or ""
        if "<" in text and ">" in text:
            text = re.sub(r"<[^>]+>", "", text)
        text = text.strip()
        _LASTFM_BIO_CACHE[cache_key] = text
        return text
    except Exception:
        return ""