"""
Deezer API integration for Deemon Remote application.
"""
import re
import random
import unicodedata
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from .constants import DEEZER_API

DEFAULT_CONNECT_TIMEOUT = 5
DEFAULT_READ_TIMEOUT = 10


def _build_retry_session(extra_headers=None):
    """Create a requests.Session with bounded retries for transient VPN/DNS/5xx errors."""
    sess = requests.Session()
    retry = Retry(
        total=2,
        connect=2,
        read=1,
        backoff_factor=0.35,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET", "POST"),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    sess.mount("https://", adapter)
    sess.mount("http://", adapter)
    sess.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Accept": "application/json",
    })
    if extra_headers:
        sess.headers.update(extra_headers)
    return sess

DEEZER_GW_API = "https://www.deezer.com/ajax/gw-light.php"
DEEZER_ARTIST_CDN = "https://e-cdns-images.dzcdn.net/images/artist"
DEEZER_COVER_CDN = "https://e-cdns-images.dzcdn.net/images/cover"

# Map UI language (Settings > General) to default ISO-3166-1 alpha-2 country code
LANGUAGE_TO_COUNTRY = {
    "fr": "FR",
    "en": "US",
    "es": "ES",
    "de": "DE",
    "it": "IT",
    "pt": "BR",
}

# Official Deezer Charts country playlists (VPN-IP independent)
COUNTRY_CHART_PLAYLISTS = {
    "FR": ("France", "1109890291"),
    "US": ("USA", "1313621735"),
    "GB": ("UK", "1111142221"),
    "DE": ("Germany", "1111143121"),
    "ES": ("Spain", "1116190041"),
    "IT": ("Italy", "1116187241"),
    "BR": ("Brazil", "1111141961"),
    "PT": ("Portugal", "1362520625"),
    "CA": ("Canada", "1652248171"),
    "BE": ("Belgium", "1266968331"),
    "CH": ("Switzerland", "1313618455"),
    "NL": ("Netherlands", "1266971851"),
    "MX": ("Mexico", "1111142361"),
    "AR": ("Argentina", "1279119721"),
    "AU": ("Australia", "1313616925"),
    "JP": ("Japan", "1362508955"),
    "KR": ("South Korea", "1362510315"),
    "PL": ("Poland", "1266972981"),
    "SE": ("Sweden", "1313620305"),
}

# Module-level session for connection pooling with bounded retries
SESSION = _build_retry_session({"Accept-Language": "en-US,en;q=0.9"})


def _normalize_timeout(timeout):
    if isinstance(timeout, (tuple, list)):
        return tuple(timeout)
    t = float(timeout or DEFAULT_READ_TIMEOUT)
    return (min(DEFAULT_CONNECT_TIMEOUT, t), t)


def deezer_get(path, params=None, timeout=10):
    """Make GET request to Deezer API with connect/read timeouts and retries."""
    try:
        r = SESSION.get(DEEZER_API + path, params=params or {}, timeout=_normalize_timeout(timeout))
        r.raise_for_status()
        return r.json()
    except requests.exceptions.HTTPError as e:
        if getattr(e.response, "status_code", None) == 403:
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


_EDITION_WORD_PATTERN = (
    r"(?:"
    r"super\s+deluxe|deluxe|edition|version|explicit|clean|edited|uncensored|"
    r"extended|expanded|bonus(?:\s+tracks?)?|with\s+bonus(?:\s+tracks?)?|"
    r"avec\s+(?:titres?\s+)?bonus|re-?edition|re-?issue|repackaged?|collector'?s?|"
    r"speciale?|limited|limitee|complete|standard|digital|original|album|single|"
    r"nouvelle|new|tour|international|french|platinum|gold|ultimate|definitive|"
    r"anniversary|remastered?|radio\s+edit|"
    r"(?:19|20)\d{2}|\d{1,2}(?:st|nd|rd|th|e|eme)"
    r")"
)
_EDITION_CONTENT_RE = re.compile(
    rf"^\s*{_EDITION_WORD_PATTERN}(?:[\s\-/:,&+]+{_EDITION_WORD_PATTERN})*\s*$",
    re.IGNORECASE,
)
_TRAILING_PAREN_RE = re.compile(r"\s*\(([^()]*)\)\s*$")
_BRACKET_RE = re.compile(r"\[[^\]]*\]")
_TRAILING_DASH_RE = re.compile(r"\s*[-–—:]\s*([^-–—:]+)\s*$")
_RELEASE_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_RELEASE_SPACE_RE = re.compile(r"\s+")


def _strip_accents_lower(text):
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return no_accents.lower()


def normalize_release_title(title):
    """
    Normalize a release title for deduplication by stripping accents, casing,
    punctuation, bracketed tags ([...]), and common edition/reissue suffixes.
    """
    raw_norm = _strip_accents_lower(title).strip()
    if not raw_norm:
        return ""

    cleaned = _BRACKET_RE.sub(" ", raw_norm).strip()

    # Iteratively strip trailing edition parentheticals and dash/colon suffixes
    while True:
        prev = cleaned

        m_paren = _TRAILING_PAREN_RE.search(cleaned)
        if m_paren and _EDITION_CONTENT_RE.match(m_paren.group(1)):
            cleaned = cleaned[:m_paren.start()].strip()
            continue

        m_dash = _TRAILING_DASH_RE.search(cleaned)
        if m_dash and _EDITION_CONTENT_RE.match(m_dash.group(1)):
            cleaned = cleaned[:m_dash.start()].strip()
            continue

        if cleaned == prev:
            break

    cleaned = _RELEASE_PUNCT_RE.sub(" ", cleaned)
    cleaned = _RELEASE_SPACE_RE.sub(" ", cleaned).strip()

    if not cleaned:
        fallback = _RELEASE_PUNCT_RE.sub(" ", raw_norm)
        return _RELEASE_SPACE_RE.sub(" ", fallback).strip()
    return cleaned


def _safe_int(val, default=0):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def deduplicate_releases(releases):
    """
    Group duplicate releases sharing the same (record_type, normalized_title)
    and keep a single best version per group.

    Selection priority within each duplicate group:
    1. Already present in the local library (`in_library == True`), unless a
       fuller edition with strictly more tracks exists in the group.
    2. Explicit edition (`explicit_lyrics == True`) over Clean.
    3. Highest track count (`nb_tracks`) to prefer deluxe/reissue editions.
    4. Most recent release date (`release_date`).
    5. Largest Deezer ID as final tiebreaker.
    """
    if not releases:
        return []

    groups = {}
    group_order = []

    for rel in releases:
        if not isinstance(rel, dict):
            continue
        rec_type = str(rel.get("record_type") or "album").strip().lower()
        norm_title = normalize_release_title(rel.get("title") or "")
        # If title is completely empty, key by ID so we never collapse untitled items
        key = (rec_type, norm_title) if norm_title else (rec_type, f"__id_{rel.get('id')}")
        if key not in groups:
            groups[key] = []
            group_order.append(key)
        groups[key].append(rel)

    deduped = []
    for key in group_order:
        candidates = groups[key]
        if len(candidates) == 1:
            deduped.append(candidates[0])
            continue

        max_tracks = max(_safe_int(r.get("nb_tracks"), 0) for r in candidates)

        def _score(r):
            nb_tracks = _safe_int(r.get("nb_tracks"), 0)
            in_lib = bool(r.get("in_library"))
            # Favor local library version unless a fuller reissue/deluxe exists
            in_lib_preferred = 1 if (in_lib and nb_tracks >= max_tracks) else 0
            explicit = 1 if bool(r.get("explicit_lyrics")) else 0
            release_date = str(r.get("release_date") or "").strip()
            rid = _safe_int(r.get("id"), 0)
            return (in_lib_preferred, explicit, nb_tracks, release_date, rid)

        best = max(candidates, key=_score)
        deduped.append(best)

    return deduped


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
    """Get chart artists (public GeoIP-based chart)."""
    j = deezer_get("/chart/0/artists", params={"limit": limit})
    return j.get("data", [])


def _normalize_artist_item(raw):
    """
    Normalize a public Deezer API or gw-light.php artist dict into the standard
    shape used by templates. Never translates artist names.
    """
    if not isinstance(raw, dict):
        return None

    aid = raw.get("id") if raw.get("id") is not None else raw.get("ART_ID")
    name = raw.get("name") if raw.get("name") is not None else raw.get("ART_NAME")
    if aid is None or not str(aid).strip() or not name or not str(name).strip():
        return None

    try:
        aid_int = int(aid)
        if aid_int <= 0:
            return None
    except (TypeError, ValueError):
        return None

    # Keep original artist name verbatim
    clean_name = str(name).strip()

    pic_hash = str(raw.get("ART_PICTURE") or "").strip()
    picture = raw.get("picture") or ""
    picture_small = raw.get("picture_small") or ""
    picture_medium = raw.get("picture_medium") or ""
    picture_big = raw.get("picture_big") or ""
    picture_xl = raw.get("picture_xl") or ""

    if pic_hash and not picture_medium:
        picture = f"{DEEZER_ARTIST_CDN}/{pic_hash}/250x250-000000-80-0-0.jpg"
        picture_small = f"{DEEZER_ARTIST_CDN}/{pic_hash}/56x56-000000-80-0-0.jpg"
        picture_medium = f"{DEEZER_ARTIST_CDN}/{pic_hash}/250x250-000000-80-0-0.jpg"
        picture_big = f"{DEEZER_ARTIST_CDN}/{pic_hash}/500x500-000000-80-0-0.jpg"
        picture_xl = f"{DEEZER_ARTIST_CDN}/{pic_hash}/1000x1000-000000-80-0-0.jpg"

    if not (picture_medium or picture or picture_small):
        fallback_img = f"{DEEZER_API}/artist/{aid_int}/image?size=medium"
        picture = fallback_img
        picture_medium = fallback_img

    item = {
        "id": aid_int,
        "name": clean_name,
        "picture": picture,
        "picture_small": picture_small or picture,
        "picture_medium": picture_medium or picture,
        "picture_big": picture_big or picture_medium or picture,
        "picture_xl": picture_xl or picture_big or picture_medium or picture,
    }
    nb_fan = raw.get("nb_fan") if raw.get("nb_fan") is not None else raw.get("NB_FAN")
    if nb_fan is not None:
        try:
            item["nb_fan"] = int(nb_fan)
        except (TypeError, ValueError):
            pass
    return item


def _extract_gw_artists(node, out, seen, limit):
    """Recursively extract artist objects from a Deezer gw-light.php payload."""
    if len(out) >= limit:
        return
    if isinstance(node, list):
        for entry in node:
            _extract_gw_artists(entry, out, seen, limit)
            if len(out) >= limit:
                return
    elif isinstance(node, dict):
        obj_type = str(node.get("__TYPE__") or node.get("type") or "").lower()
        if ("ART_ID" in node and "ART_NAME" in node) and (not obj_type or obj_type == "artist"):
            norm = _normalize_artist_item(node)
            if norm and norm["id"] not in seen:
                seen.add(norm["id"])
                out.append(norm)
                if len(out) >= limit:
                    return
        for val in node.values():
            if isinstance(val, (dict, list)):
                _extract_gw_artists(val, out, seen, limit)
                if len(out) >= limit:
                    return


def _deezer_gw_session(arl, timeout=10):
    """
    Open an authenticated Deezer gateway session using an ARL cookie.
    Returns (session, user_id, api_token, account_country) or None.
    """
    arl = (arl or "").strip()
    if not arl:
        return None

    sess = _build_retry_session()
    sess.cookies.set("arl", arl, domain=".deezer.com")

    try:
        resp = sess.post(
            DEEZER_GW_API,
            params={
                "method": "deezer.getUserData",
                "input": "3",
                "api_version": "1.0",
                "api_token": "",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception as e:
        print(f"[deezer] Authenticated getUserData failed: {e}")
        return None

    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, dict):
        return None

    user = results.get("USER") or {}
    try:
        user_id = int(user.get("USER_ID") or 0)
    except (TypeError, ValueError):
        user_id = 0

    if user_id <= 0:
        return None

    api_token = str(results.get("checkForm") or "").strip()

    # Prefer the account's own license_country/COUNTRY over GeoIP results.COUNTRY
    options = user.get("OPTIONS") or {}
    account_country = str(
        options.get("license_country")
        or user.get("COUNTRY")
        or ""
    ).strip().upper()

    if len(account_country) != 2:
        global_setting = ((user.get("SETTING") or {}).get("global") or {})
        account_lang = str(global_setting.get("language") or "").strip().lower()[:2]
        account_country = LANGUAGE_TO_COUNTRY.get(account_lang, "")

    return sess, user_id, api_token, account_country


def _find_country_chart_playlist_id(country_code):
    """Resolve official Deezer Top chart playlist ID for a 2-letter country code."""
    code = (country_code or "").strip().upper()
    entry = COUNTRY_CHART_PLAYLISTS.get(code)
    if entry:
        return entry[1], entry[0]

    # Dynamic search fallback for unlisted ISO country codes
    query = f"Top {code}"
    try:
        j = deezer_get("/search/playlist", params={"q": query, "limit": 10})
        playlists = j.get("data") or []
        for pl in playlists:
            creator = ((pl.get("user") or {}).get("name") or "").lower()
            if "deezer" in creator:
                return str(pl.get("id")), code
        if playlists:
            return str(playlists[0].get("id")), code
    except Exception:
        pass
    return None, code


def deezer_country_chart_artists(country_code, limit=24):
    """
    Fetch trending artists for a specific country using Deezer's official
    country chart playlist (independent of VPN/server IP geolocation).
    """
    code = (country_code or "US").strip().upper()
    playlist_id, country_name = _find_country_chart_playlist_id(code)

    tracks = []
    if playlist_id:
        try:
            j = deezer_get(f"/playlist/{playlist_id}/tracks", params={"limit": 100})
            tracks = j.get("data") or []
        except Exception as e:
            print(f"[deezer] Failed to fetch country chart playlist {playlist_id} ({code}): {e}")

    # If static playlist ID returned no tracks, try searching official "Top <Country>"
    if not tracks and country_name:
        try:
            j = deezer_get("/search/playlist", params={"q": f"Top {country_name}", "limit": 10})
            for pl in (j.get("data") or []):
                creator = ((pl.get("user") or {}).get("name") or "").lower()
                title = (pl.get("title") or "").lower()
                if "deezer" in creator and "top" in title:
                    pl_tracks = deezer_get(f"/playlist/{pl['id']}/tracks", params={"limit": 100})
                    tracks = pl_tracks.get("data") or []
                    if tracks:
                        break
        except Exception as e:
            print(f"[deezer] Dynamic country chart lookup failed for {country_name}: {e}")

    if not tracks:
        return []

    artists = []
    seen = set()
    for tr in tracks:
        raw_artist = tr.get("artist") if isinstance(tr, dict) else None
        if not isinstance(raw_artist, dict):
            continue
        aid = raw_artist.get("id")
        if aid is None or aid in seen:
            continue

        # Playlist track artist objects sometimes omit picture_medium; fetch artist metadata when missing
        has_pic = bool(raw_artist.get("picture_medium") or raw_artist.get("picture_big"))
        if not has_pic:
            try:
                full_artist = deezer_get(f"/artist/{aid}", timeout=6)
                if isinstance(full_artist, dict) and full_artist.get("id"):
                    raw_artist = full_artist
            except Exception:
                pass

        norm = _normalize_artist_item(raw_artist)
        if norm and norm["id"] not in seen:
            seen.add(norm["id"])
            artists.append(norm)
            if len(artists) >= limit:
                break

    return artists


def deezer_account_trending_artists(arl, limit=24, timeout=10):
    """
    Fetch artists aligned with the authenticated Deezer account (ARL):
      1. Account favorite artists (gw-light.php deezer.pageProfile, or public /user/{id}/artists)
      2. Personalized recommendations from Deezer home feed (gw-light.php deezer.pageHome)
      3. Account's registered country chart (license_country) if needed to fill up to limit
    Returns (artists_list, source_label).
    """
    gw = _deezer_gw_session(arl, timeout=timeout)
    if not gw:
        return [], "arl_invalid"

    sess, user_id, api_token, account_country = gw
    artists = []
    seen = set()

    # 1. Favorite artists from authenticated profile
    if api_token:
        try:
            resp = sess.post(
                DEEZER_GW_API,
                params={
                    "method": "deezer.pageProfile",
                    "input": "3",
                    "api_version": "1.0",
                    "api_token": api_token,
                },
                json={"user_id": user_id, "tab": "artists", "nb": max(24, limit)},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            tab_artists = (((data.get("results") or {}).get("TAB") or {}).get("artists") or {}).get("data") or []
            _extract_gw_artists(tab_artists, artists, seen, limit)
        except Exception as e:
            print(f"[deezer] Authenticated favorite artists fetch failed: {e}")

    # Public fallback for user's favorite artists if gw-light returned none
    if not artists:
        try:
            j = deezer_get(f"/user/{user_id}/artists", params={"limit": limit}, timeout=timeout)
            for raw in (j.get("data") or []):
                norm = _normalize_artist_item(raw)
                if norm and norm["id"] not in seen:
                    seen.add(norm["id"])
                    artists.append(norm)
                    if len(artists) >= limit:
                        break
        except Exception:
            pass

    # 2. Personalized recommendations from authenticated home feed if still short
    if len(artists) < limit and api_token:
        try:
            resp = sess.post(
                DEEZER_GW_API,
                params={
                    "method": "deezer.pageHome",
                    "input": "3",
                    "api_version": "1.0",
                    "api_token": api_token,
                },
                json={},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            _extract_gw_artists(data.get("results"), artists, seen, limit)
        except Exception as e:
            print(f"[deezer] Authenticated home recommendations fetch failed: {e}")

    source = "deezer_account"

    # 3. Top up or fallback with the Deezer account's registered country chart (not VPN IP)
    if len(artists) < limit and account_country:
        country_artists = deezer_country_chart_artists(account_country, limit=limit)
        if not artists and country_artists:
            source = f"deezer_account_country:{account_country}"
        for item in country_artists:
            if item["id"] not in seen:
                seen.add(item["id"])
                artists.append(item)
                if len(artists) >= limit:
                    break

    return artists[:limit], source


def deezer_trending_artists(cfg=None, limit=24):
    """
    Fetch trending artists for the dashboard without relying on VPN IP geolocation:
      1. If a valid Deezer ARL is available (env, UI config, or Deemix login.json),
         prioritize Deezer account artists / recommendations / account country chart.
      2. Otherwise (or if authenticated calls fail), use the public country chart
         matching the UI language in Settings > General (e.g. fr -> FR).
      3. Last-resort fallback: public /chart/0/artists.
    """
    from .config import get_effective_deezer_arl
    from .i18n import get_current_language

    arl = get_effective_deezer_arl(cfg)
    if arl:
        try:
            artists, source = deezer_account_trending_artists(arl, limit=limit)
            if artists:
                print(f"[deezer] Loaded {len(artists)} trending artists from {source}")
                return artists
        except Exception as e:
            print(f"[deezer] Account trending artists failed, falling back to locale chart: {e}")

    lang = get_current_language(cfg)
    country_code = LANGUAGE_TO_COUNTRY.get(lang, "US")
    try:
        artists = deezer_country_chart_artists(country_code, limit=limit)
        if artists:
            print(f"[deezer] Loaded {len(artists)} trending artists from locale chart ({lang} -> {country_code})")
            return artists
    except Exception as e:
        print(f"[deezer] Locale country chart ({country_code}) failed: {e}")

    print("[deezer] Falling back to default public /chart/0/artists")
    return deezer_chart_artists(limit=limit)


def _normalize_album_item(raw, fallback_artist=None):
    """
    Normalize a public Deezer API or gw-light.php album dict into the standard
    shape used by templates. Never translates album titles or artist names.
    """
    if not isinstance(raw, dict):
        return None

    aid = raw.get("id") if raw.get("id") is not None else raw.get("ALB_ID")
    title = raw.get("title") if raw.get("title") is not None else raw.get("ALB_TITLE")
    if aid is None or not str(aid).strip() or not title or not str(title).strip():
        return None

    try:
        aid_int = int(aid)
        if aid_int <= 0:
            return None
    except (TypeError, ValueError):
        return None

    clean_title = str(title).strip()

    pic_hash = str(raw.get("ALB_PICTURE") or "").strip()
    cover = raw.get("cover") or ""
    cover_small = raw.get("cover_small") or ""
    cover_medium = raw.get("cover_medium") or ""
    cover_big = raw.get("cover_big") or ""
    cover_xl = raw.get("cover_xl") or ""

    if pic_hash and not cover_big:
        cover = f"{DEEZER_COVER_CDN}/{pic_hash}/250x250-000000-80-0-0.jpg"
        cover_small = f"{DEEZER_COVER_CDN}/{pic_hash}/56x56-000000-80-0-0.jpg"
        cover_medium = f"{DEEZER_COVER_CDN}/{pic_hash}/250x250-000000-80-0-0.jpg"
        cover_big = f"{DEEZER_COVER_CDN}/{pic_hash}/500x500-000000-80-0-0.jpg"
        cover_xl = f"{DEEZER_COVER_CDN}/{pic_hash}/1000x1000-000000-80-0-0.jpg"

    if not (cover_big or cover_medium or cover):
        fallback_img = f"{DEEZER_API}/album/{aid_int}/image?size=big"
        cover = fallback_img
        cover_medium = fallback_img
        cover_big = fallback_img

    release_date = str(
        raw.get("release_date")
        or raw.get("PHYSICAL_RELEASE_DATE")
        or raw.get("DIGITAL_RELEASE_DATE")
        or ""
    ).strip()

    artist_obj = None
    raw_artist = raw.get("artist") if isinstance(raw.get("artist"), dict) else None
    if raw_artist and raw_artist.get("name"):
        artist_obj = {
            "id": raw_artist.get("id"),
            "name": str(raw_artist.get("name")).strip(),
        }
    elif raw.get("ART_NAME"):
        artist_obj = {
            "id": raw.get("ART_ID"),
            "name": str(raw.get("ART_NAME")).strip(),
        }
    elif isinstance(fallback_artist, dict) and fallback_artist.get("name"):
        artist_obj = {
            "id": fallback_artist.get("id"),
            "name": str(fallback_artist.get("name")).strip(),
        }

    item = {
        "id": aid_int,
        "title": clean_title,
        "cover": cover or cover_medium or cover_big,
        "cover_small": cover_small or cover or cover_medium,
        "cover_medium": cover_medium or cover_big or cover,
        "cover_big": cover_big or cover_medium or cover,
        "cover_xl": cover_xl or cover_big or cover_medium or cover,
    }
    if release_date:
        item["release_date"] = release_date
    if artist_obj:
        item["artist"] = artist_obj
    return item


def _extract_gw_albums(node, out, seen, limit):
    """Recursively extract album objects from a Deezer gw-light.php payload."""
    if len(out) >= limit:
        return
    if isinstance(node, list):
        for entry in node:
            _extract_gw_albums(entry, out, seen, limit)
            if len(out) >= limit:
                return
    elif isinstance(node, dict):
        obj_type = str(node.get("__TYPE__") or node.get("type") or "").lower()
        if ("ALB_ID" in node and "ALB_TITLE" in node) and (not obj_type or obj_type == "album"):
            norm = _normalize_album_item(node)
            if norm and norm["id"] not in seen:
                seen.add(norm["id"])
                out.append(norm)
                if len(out) >= limit:
                    return
        for val in node.values():
            if isinstance(val, (dict, list)):
                _extract_gw_albums(val, out, seen, limit)
                if len(out) >= limit:
                    return


def deezer_country_chart_albums(country_code, limit=30):
    """
    Fetch trending albums for a specific country using Deezer's official
    country chart playlist (independent of VPN/server IP geolocation).
    """
    code = (country_code or "US").strip().upper()
    playlist_id, country_name = _find_country_chart_playlist_id(code)

    tracks = []
    if playlist_id:
        try:
            j = deezer_get(f"/playlist/{playlist_id}/tracks", params={"limit": 100})
            tracks = j.get("data") or []
        except Exception as e:
            print(f"[deezer] Failed to fetch country chart playlist {playlist_id} ({code}) for albums: {e}")

    if not tracks and country_name:
        try:
            j = deezer_get("/search/playlist", params={"q": f"Top {country_name}", "limit": 10})
            for pl in (j.get("data") or []):
                creator = ((pl.get("user") or {}).get("name") or "").lower()
                title = (pl.get("title") or "").lower()
                if "deezer" in creator and "top" in title:
                    pl_tracks = deezer_get(f"/playlist/{pl['id']}/tracks", params={"limit": 100})
                    tracks = pl_tracks.get("data") or []
                    if tracks:
                        break
        except Exception as e:
            print(f"[deezer] Dynamic country chart album lookup failed for {country_name}: {e}")

    if not tracks:
        return []

    albums = []
    seen = set()
    for tr in tracks:
        if not isinstance(tr, dict):
            continue
        raw_album = tr.get("album")
        if not isinstance(raw_album, dict):
            continue
        norm = _normalize_album_item(raw_album, fallback_artist=tr.get("artist"))
        if norm and norm["id"] not in seen:
            seen.add(norm["id"])
            albums.append(norm)
            if len(albums) >= limit:
                break

    return albums


def deezer_account_trending_albums(arl, limit=30, timeout=10):
    """
    Fetch albums aligned with the authenticated Deezer account (ARL):
      1. Personalized album recommendations from Deezer home feed (gw-light.php deezer.pageHome)
      2. Favorite albums from authenticated profile (gw-light.php deezer.pageProfile / public /user/{id}/albums)
      3. Latest releases from the account's favorite artists
      4. Account's registered country chart (license_country) if needed to fill up to limit
    Returns (albums_list, source_label).
    """
    gw = _deezer_gw_session(arl, timeout=timeout)
    if not gw:
        return [], "arl_invalid"

    sess, user_id, api_token, account_country = gw
    albums = []
    seen = set()

    # 1. Personalized recommendations from authenticated home feed
    if api_token:
        try:
            resp = sess.post(
                DEEZER_GW_API,
                params={
                    "method": "deezer.pageHome",
                    "input": "3",
                    "api_version": "1.0",
                    "api_token": api_token,
                },
                json={},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            _extract_gw_albums(data.get("results"), albums, seen, limit)
        except Exception as e:
            print(f"[deezer] Authenticated home album recommendations failed: {e}")

    # 2. Favorite albums from authenticated profile
    if len(albums) < limit and api_token:
        try:
            resp = sess.post(
                DEEZER_GW_API,
                params={
                    "method": "deezer.pageProfile",
                    "input": "3",
                    "api_version": "1.0",
                    "api_token": api_token,
                },
                json={"user_id": user_id, "tab": "albums", "nb": max(24, limit)},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            tab_albums = (((data.get("results") or {}).get("TAB") or {}).get("albums") or {}).get("data") or []
            _extract_gw_albums(tab_albums, albums, seen, limit)
        except Exception as e:
            print(f"[deezer] Authenticated favorite albums fetch failed: {e}")

    if len(albums) < limit:
        try:
            j = deezer_get(f"/user/{user_id}/albums", params={"limit": limit}, timeout=timeout)
            for raw in (j.get("data") or []):
                norm = _normalize_album_item(raw)
                if norm and norm["id"] not in seen:
                    seen.add(norm["id"])
                    albums.append(norm)
                    if len(albums) >= limit:
                        break
        except Exception:
            pass

    # 3. Recent releases from the account's favorite artists if still short
    if len(albums) < limit and api_token:
        fav_artists = []
        fav_seen = set()
        try:
            resp = sess.post(
                DEEZER_GW_API,
                params={
                    "method": "deezer.pageProfile",
                    "input": "3",
                    "api_version": "1.0",
                    "api_token": api_token,
                },
                json={"user_id": user_id, "tab": "artists", "nb": 12},
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            tab_artists = (((data.get("results") or {}).get("TAB") or {}).get("artists") or {}).get("data") or []
            _extract_gw_artists(tab_artists, fav_artists, fav_seen, 10)
        except Exception:
            pass

        for art in fav_artists:
            if len(albums) >= limit:
                break
            try:
                aj = deezer_get(f"/artist/{art['id']}/albums", params={"limit": 5}, timeout=6)
                artist_albums = aj.get("data") or []
                artist_albums.sort(key=lambda x: str(x.get("release_date") or ""), reverse=True)
                for raw in artist_albums:
                    norm = _normalize_album_item(raw, fallback_artist=art)
                    if norm and norm["id"] not in seen:
                        seen.add(norm["id"])
                        albums.append(norm)
                        break
            except Exception:
                continue

    source = "deezer_account"

    # 4. Top up or fallback with the account's registered country chart (not VPN IP)
    if len(albums) < limit and account_country:
        country_albums = deezer_country_chart_albums(account_country, limit=limit)
        if not albums and country_albums:
            source = f"deezer_account_country:{account_country}"
        for item in country_albums:
            if item["id"] not in seen:
                seen.add(item["id"])
                albums.append(item)
                if len(albums) >= limit:
                    break

    return albums[:limit], source


def deezer_trending_albums(cfg=None, limit=30):
    """
    Fetch trending albums for the dashboard without relying on VPN IP geolocation:
      1. If a valid Deezer ARL is available (env, UI config, or Deemix login.json),
         prioritize Deezer account recommendations / favorite albums / followed artist
         releases / account country chart.
      2. Otherwise (or if authenticated calls fail), use the public country chart
         matching the UI language in Settings > General (e.g. fr -> FR).
      3. Last-resort fallback: public /chart/0/albums.
    """
    from .config import get_effective_deezer_arl
    from .i18n import get_current_language

    arl = get_effective_deezer_arl(cfg)
    if arl:
        try:
            albums, source = deezer_account_trending_albums(arl, limit=limit)
            if albums:
                print(f"[deezer] Loaded {len(albums)} trending albums from {source}")
                return albums
        except Exception as e:
            print(f"[deezer] Account trending albums failed, falling back to locale chart: {e}")

    lang = get_current_language(cfg)
    country_code = LANGUAGE_TO_COUNTRY.get(lang, "US")
    try:
        albums = deezer_country_chart_albums(country_code, limit=limit)
        if albums:
            print(f"[deezer] Loaded {len(albums)} trending albums from locale chart ({lang} -> {country_code})")
            return albums
    except Exception as e:
        print(f"[deezer] Locale country album chart ({country_code}) failed: {e}")

    print("[deezer] Falling back to default public /chart/0/albums")
    return deezer_chart_albums(limit=limit)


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
        j = deezer_get("/genre", timeout=10)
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


def deezer_discover_recommended_artists(cfg=None, limit=16):
    """
    Recommend artists similar to those already monitored or in the local library,
    excluding artists already owned or followed. Falls back cleanly to
    ARL/locale-aligned trending artists (or [] if Deezer is unreachable).
    """
    from .library_scanner import load_library_index, normalize_name
    from .monitoring import load_monitored, MONITOR_CACHE

    excluded_ids = set()
    excluded_norm_names = set()
    seed_ids = []

    try:
        mon_artists, _ = load_monitored()
        for aid in list(mon_artists or []) + list(MONITOR_CACHE.get("artists") or []):
            s = str(aid or "").strip()
            if s.isdigit():
                excluded_ids.add(s)
                if s not in seed_ids:
                    seed_ids.append(s)
    except Exception:
        pass

    try:
        lib_idx = load_library_index()
        for norm_name, entry in (lib_idx.get("artists") or {}).items():
            if norm_name:
                excluded_norm_names.add(norm_name)
            did = str((entry or {}).get("deezer_id") or "").strip()
            if did.isdigit():
                excluded_ids.add(did)
                if did not in seed_ids:
                    seed_ids.append(did)
    except Exception:
        pass

    picks = []
    seen_ids = set()

    def _try_add(raw_artist):
        norm = _normalize_artist_item(raw_artist)
        if not norm:
            return False
        sid = str(norm["id"])
        if sid in excluded_ids or sid in seen_ids:
            return False
        if normalize_name(norm["name"]) in excluded_norm_names:
            return False
        seen_ids.add(sid)
        picks.append(norm)
        return True

    # 1. Fetch related artists from up to 6 diverse seeds from monitored/library artists
    if seed_ids:
        sample_seeds = list(seed_ids)
        random.shuffle(sample_seeds)
        for sid in sample_seeds[:6]:
            if len(picks) >= limit:
                break
            try:
                rel = deezer_get(f"/artist/{sid}/related", params={"limit": 10}, timeout=6)
                for raw in (rel or {}).get("data") or []:
                    _try_add(raw)
                    if len(picks) >= limit:
                        break
            except Exception as e:
                print(f"[deezer] Related artists fetch failed for seed {sid}: {e}")
                continue

    # 2. Top up (or populate for fresh libraries) with ARL/locale trending artists
    if len(picks) < limit:
        try:
            trending = deezer_trending_artists(cfg=cfg, limit=max(24, limit * 2))
            for item in trending or []:
                _try_add(item)
                if len(picks) >= limit:
                    break
        except Exception as e:
            print(f"[deezer] Discover trending fallback failed: {e}")

    return picks[:limit]