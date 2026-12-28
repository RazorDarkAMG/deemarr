"""
Lightweight read-only music library scanner using mutagen.
Indexes local artists and albums in /music into /data/library_index.json
to avoid duplicate downloads, with live background progress tracking.
"""
import json
import os
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone

from mutagen import File as MutagenFile

from .constants import DEFAULT_MUSIC_DIR, LIBRARY_INDEX_PATH, ARTIST_OVERRIDES_PATH

AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".wav"}

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"(\d{4})")
_LEADING_TRACK_NUM_RE = re.compile(r"^\s*\d{1,3}\s*[-._)]\s*")

_SCAN_LOCK = threading.Lock()
_SCAN_STATE = {
    "running": False,
    "total_files": 0,
    "scanned_files": 0,
    "artists_count": 0,
    "albums_count": 0,
    "current_file": "",
    "percent": 0,
    "error": None,
    "finished_at": None,
    "started_at": None,
    "music_dir": DEFAULT_MUSIC_DIR,
}


def normalize_name(text):
    """Normalize artist/album names: lowercase, strip accents & superfluous punctuation."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = no_accents.lower()
    cleaned = _PUNCT_RE.sub(" ", lowered)
    return _SPACE_RE.sub(" ", cleaned).strip()


def _first_tag(tags, *keys):
    """Extract first non-empty string value from mutagen easy tags."""
    if not tags:
        return ""
    for key in keys:
        val = tags.get(key)
        if not val:
            continue
        if isinstance(val, (list, tuple)):
            for item in val:
                s = str(item).strip()
                if s:
                    return s
        else:
            s = str(val).strip()
            if s:
                return s
    return ""


def _read_audio_tags(filepath, music_dir):
    """Read local tags in read-only mode, falling back to folder/file names if missing."""
    artist = ""
    album = ""
    year = ""
    title = ""

    try:
        audio = MutagenFile(filepath, easy=True)
        if audio is not None and getattr(audio, "tags", None):
            tags = audio.tags
            artist = _first_tag(tags, "albumartist", "artist")
            album = _first_tag(tags, "album")
            title = _first_tag(tags, "title")
            raw_date = _first_tag(tags, "date", "year", "originaldate")
            if raw_date:
                m = _YEAR_RE.search(raw_date)
                if m:
                    year = m.group(1)
    except Exception:
        pass

    # Fallback to Artist / Album directory names if tags are missing
    if not artist or not album:
        try:
            rel = os.path.relpath(filepath, music_dir)
            parts = [p for p in rel.split(os.sep) if p and p != "."]
            if len(parts) >= 3:
                if not artist:
                    artist = parts[0]
                if not album:
                    album = parts[1]
            elif len(parts) == 2 and not artist:
                artist = parts[0]
        except Exception:
            pass

    if not title:
        stem = os.path.splitext(os.path.basename(filepath))[0]
        title = _LEADING_TRACK_NUM_RE.sub("", stem).strip()

    return artist.strip(), album.strip(), year, title.strip()


def _empty_index(music_dir=DEFAULT_MUSIC_DIR):
    return {
        "last_scan": None,
        "music_dir": music_dir,
        "duration_ms": 0,
        "counts": {"artists": 0, "albums": 0, "tracks": 0, "size_bytes": 0},
        "artists": {},
    }


def _collect_audio_files(target_dir):
    """Fast pre-scan to collect all audio files under target_dir."""
    audio_files = []
    if not os.path.isdir(target_dir):
        return audio_files
    for root, dirs, files in os.walk(target_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for filename in files:
            if filename.startswith("."):
                continue
            ext = os.path.splitext(filename)[1].lower()
            if ext in AUDIO_EXTENSIONS:
                audio_files.append(os.path.join(root, filename))
    return audio_files


def _short_rel_path(filepath, target_dir):
    try:
        rel = os.path.relpath(filepath, target_dir)
        parts = rel.split(os.sep)
        if len(parts) > 3:
            return os.path.join(*parts[-3:])
        return rel
    except Exception:
        return os.path.basename(filepath)


def scan_library(music_dir=None, index_path=LIBRARY_INDEX_PATH, update_live_state=True):
    """
    Walk music_dir read-only, extract tags via mutagen, normalize names,
    and persist the index atomically to library_index.json.
    """
    target_dir = (music_dir or DEFAULT_MUSIC_DIR).strip() or DEFAULT_MUSIC_DIR
    started = time.monotonic()

    audio_files = _collect_audio_files(target_dir)
    total_files = len(audio_files)

    if update_live_state:
        with _SCAN_LOCK:
            _SCAN_STATE["total_files"] = total_files
            _SCAN_STATE["scanned_files"] = 0
            _SCAN_STATE["artists_count"] = 0
            _SCAN_STATE["albums_count"] = 0
            _SCAN_STATE["current_file"] = ""
            _SCAN_STATE["percent"] = 0 if total_files > 0 else 100
            _SCAN_STATE["music_dir"] = target_dir

    artists_map = {}
    album_count = 0
    track_count = 0
    total_size_bytes = 0

    for idx, filepath in enumerate(audio_files, start=1):
        try:
            file_size = os.path.getsize(filepath)
        except OSError:
            file_size = 0
        total_size_bytes += file_size

        artist_raw, album_raw, year, title_raw = _read_audio_tags(filepath, target_dir)
        norm_artist = normalize_name(artist_raw)
        norm_album = normalize_name(album_raw)
        norm_title = normalize_name(title_raw)
        if norm_artist:
            track_count += 1
            artist_entry = artists_map.setdefault(
                norm_artist,
                {"name": artist_raw, "albums": {}, "tracks_count": 0, "size_bytes": 0},
            )
            artist_entry["tracks_count"] += 1
            artist_entry["size_bytes"] += file_size

            if norm_album:
                album_entry = artist_entry["albums"].get(norm_album)
                if album_entry is None:
                    artist_entry["albums"][norm_album] = {
                        "title": album_raw,
                        "year": year,
                        "tracks": 1,
                        "size_bytes": file_size,
                        "track_titles": [norm_title] if norm_title else [],
                    }
                    album_count += 1
                else:
                    album_entry["tracks"] += 1
                    album_entry["size_bytes"] = int(album_entry.get("size_bytes", 0)) + file_size
                    if year and not album_entry.get("year"):
                        album_entry["year"] = year
                    if norm_title and norm_title not in album_entry["track_titles"]:
                        album_entry["track_titles"].append(norm_title)

        if update_live_state:
            pct = int((idx / total_files) * 100) if total_files else 100
            with _SCAN_LOCK:
                _SCAN_STATE["scanned_files"] = idx
                _SCAN_STATE["artists_count"] = len(artists_map)
                _SCAN_STATE["albums_count"] = album_count
                _SCAN_STATE["current_file"] = _short_rel_path(filepath, target_dir)
                _SCAN_STATE["percent"] = pct

    # Preserve previously cached deezer_id values and always prioritize manual overrides
    existing_index = load_library_index(index_path)
    existing_artists = existing_index.get("artists") or {}
    overrides = load_artist_overrides()
    for norm_artist, entry in artists_map.items():
        if norm_artist in overrides:
            entry["deezer_id"] = str(overrides[norm_artist])
        elif norm_artist in existing_artists and existing_artists[norm_artist].get("deezer_id"):
            entry["deezer_id"] = str(existing_artists[norm_artist]["deezer_id"])

    duration_ms = int((time.monotonic() - started) * 1000)
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    index_data = {
        "last_scan": finished_at,
        "music_dir": target_dir,
        "duration_ms": duration_ms,
        "counts": {
            "artists": len(artists_map),
            "albums": album_count,
            "tracks": track_count,
            "size_bytes": total_size_bytes,
        },
        "artists": artists_map,
    }

    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    tmp_path = f"{index_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(index_data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, index_path)

    if update_live_state:
        with _SCAN_LOCK:
            _SCAN_STATE["total_files"] = total_files
            _SCAN_STATE["scanned_files"] = total_files
            _SCAN_STATE["artists_count"] = len(artists_map)
            _SCAN_STATE["albums_count"] = album_count
            _SCAN_STATE["current_file"] = ""
            _SCAN_STATE["percent"] = 100
            _SCAN_STATE["error"] = None
            _SCAN_STATE["finished_at"] = finished_at

    return index_data


def _scan_worker(target_dir, index_path):
    try:
        scan_library(music_dir=target_dir, index_path=index_path, update_live_state=True)
    except Exception as e:
        print(f"[library_scanner] Background scan error: {e}")
        with _SCAN_LOCK:
            _SCAN_STATE["error"] = str(e)
            _SCAN_STATE["finished_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    finally:
        with _SCAN_LOCK:
            _SCAN_STATE["running"] = False
            _SCAN_STATE["current_file"] = ""


def start_library_scan(music_dir=None, index_path=LIBRARY_INDEX_PATH):
    """Start a background library scan thread. Returns (started: bool, status: dict)."""
    target_dir = (music_dir or DEFAULT_MUSIC_DIR).strip() or DEFAULT_MUSIC_DIR
    with _SCAN_LOCK:
        if _SCAN_STATE["running"]:
            return False, get_library_status(index_path)
        _SCAN_STATE.update({
            "running": True,
            "total_files": 0,
            "scanned_files": 0,
            "artists_count": 0,
            "albums_count": 0,
            "current_file": "Counting audio files…",
            "percent": 0,
            "error": None,
            "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "music_dir": target_dir,
        })

    thread = threading.Thread(
        target=_scan_worker,
        args=(target_dir, index_path),
        name="library-scanner",
        daemon=True,
    )
    thread.start()
    return True, get_library_status(index_path)


def load_library_index(index_path=LIBRARY_INDEX_PATH):
    """Load the persisted library index, returning an empty structure if absent."""
    if not os.path.exists(index_path):
        return _empty_index()
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "artists" in data:
            return data
    except Exception:
        pass
    return _empty_index()


def get_library_status(index_path=LIBRARY_INDEX_PATH):
    """Return live progress state merged with persisted scan summary."""
    with _SCAN_LOCK:
        live = dict(_SCAN_STATE)

    if live["running"]:
        return {
            "running": True,
            "scanned": False,
            "last_scan": live["finished_at"],
            "finished_at": live["finished_at"],
            "music_dir": live["music_dir"],
            "duration_ms": 0,
            "total_files": live["total_files"],
            "scanned_files": live["scanned_files"],
            "artists_count": live["artists_count"],
            "albums_count": live["albums_count"],
            "current_file": live["current_file"],
            "percent": live["percent"],
            "error": live["error"],
            "counts": {
                "artists": live["artists_count"],
                "albums": live["albums_count"],
                "tracks": live["scanned_files"],
            },
        }

    data = load_library_index(index_path)
    counts = data.get("counts") or {}
    artists_c = int(counts.get("artists", 0))
    albums_c = int(counts.get("albums", 0))
    tracks_c = int(counts.get("tracks", 0))
    last_scan = data.get("last_scan")

    return {
        "running": False,
        "scanned": bool(last_scan),
        "last_scan": last_scan,
        "finished_at": live["finished_at"] or last_scan,
        "music_dir": data.get("music_dir") or live["music_dir"] or DEFAULT_MUSIC_DIR,
        "duration_ms": data.get("duration_ms", 0),
        "total_files": live["total_files"] or tracks_c,
        "scanned_files": live["scanned_files"] or tracks_c,
        "artists_count": artists_c,
        "albums_count": albums_c,
        "current_file": "",
        "percent": 100 if last_scan and not live["error"] else live["percent"],
        "error": live["error"],
        "counts": {
            "artists": artists_c,
            "albums": albums_c,
            "tracks": tracks_c,
        },
    }


def format_bytes(num_bytes, lang="en"):
    """Format a byte count cleanly into Mo/Go/To (fr) or MB/GB/TB."""
    try:
        val = float(num_bytes or 0)
    except (TypeError, ValueError):
        val = 0.0
    if val < 0:
        val = 0.0

    is_fr = str(lang or "en").strip().lower().startswith("fr")
    tb_unit = "To" if is_fr else "TB"
    gb_unit = "Go" if is_fr else "GB"
    mb_unit = "Mo" if is_fr else "MB"

    tb = 1024 ** 4
    gb = 1024 ** 3
    mb = 1024 ** 2

    if val >= tb:
        return f"{val / tb:.2f} {tb_unit}"
    if val >= gb:
        return f"{val / gb:.1f} {gb_unit}"
    if val >= mb:
        return f"{val / mb:.0f} {mb_unit}"
    return f"0 {gb_unit}"


def compute_directory_size_bytes(target_dir):
    """Lightweight read-only sum of audio file sizes in target_dir (never raises)."""
    total = 0
    if not target_dir or not os.path.isdir(target_dir):
        return 0
    try:
        for root, dirs, files in os.walk(target_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fn in files:
                if fn.startswith("."):
                    continue
                if os.path.splitext(fn)[1].lower() in AUDIO_EXTENSIONS:
                    try:
                        total += os.path.getsize(os.path.join(root, fn))
                    except OSError:
                        pass
    except Exception:
        return 0
    return total


def _find_artist_entry(idx, artist_name="", artist_id=None):
    """Locate an artist entry in library_index by normalized name or cached deezer_id."""
    artists = (idx or {}).get("artists") or {}
    norm_artist = normalize_name(artist_name)
    if norm_artist and norm_artist in artists:
        return artists[norm_artist]
    if artist_id is not None and str(artist_id).strip():
        sid = str(artist_id).strip()
        for entry in artists.values():
            if str(entry.get("deezer_id") or "").strip() == sid:
                return entry
    return None


def is_album_in_library(artist_name, album_title, index=None, artist_id=None):
    """Check whether (artist_name, album_title) exists in the local library index."""
    norm_album = normalize_name(album_title)
    if not norm_album:
        return False

    idx = index if index is not None else load_library_index()
    artist_entry = _find_artist_entry(idx, artist_name=artist_name, artist_id=artist_id)
    if not artist_entry:
        return False

    return norm_album in (artist_entry.get("albums") or {})


def is_track_in_library(artist_name, track_title, album_title=None, index=None, artist_id=None):
    """Check whether a track exists in the local library index."""
    idx = index if index is not None else load_library_index()
    artist_entry = _find_artist_entry(idx, artist_name=artist_name, artist_id=artist_id)
    if not artist_entry:
        return False

    albums = artist_entry.get("albums") or {}
    norm_track = normalize_name(track_title)
    norm_album = normalize_name(album_title) if album_title else ""

    if norm_album and norm_album in albums:
        alb_entry = albums[norm_album]
        titles = alb_entry.get("track_titles")
        if titles:
            if norm_track and any(norm_track == t or norm_track in t or t in norm_track for t in titles if t):
                return True
            return False
        # Legacy scan index (album exists locally, per-track titles weren't stored yet)
        return True

    if norm_track:
        for alb_entry in albums.values():
            titles = alb_entry.get("track_titles") or []
            if any(norm_track == t or norm_track in t or t in norm_track for t in titles if t):
                return True
    return False


def annotate_albums_with_library(artist_name, albums, index=None, artist_id=None):
    """Mark each Deezer album dict with 'in_library': True/False."""
    if not albums:
        return albums
    idx = index if index is not None else load_library_index()
    for album in albums:
        if isinstance(album, dict):
            title = album.get("title") or ""
            album["in_library"] = is_album_in_library(artist_name, title, index=idx, artist_id=artist_id)
    return albums


def annotate_tracks_with_library(artist_name, tracks, album_title=None, index=None, artist_id=None):
    """Mark each Deezer track dict with 'in_library': True/False."""
    if not tracks:
        return tracks
    idx = index if index is not None else load_library_index()
    for tr in tracks:
        if isinstance(tr, dict):
            title = tr.get("title") or ""
            tr_album = album_title or ((tr.get("album") or {}).get("title") if isinstance(tr.get("album"), dict) else "")
            tr["in_library"] = is_track_in_library(
                artist_name,
                title,
                album_title=tr_album,
                index=idx,
                artist_id=artist_id,
            )
    return tracks


def get_artist_library_stats(artist_name, artist_id=None, index=None):
    """Return local library counts and disk size for a single artist."""
    idx = index if index is not None else load_library_index()
    entry = _find_artist_entry(idx, artist_name=artist_name, artist_id=artist_id)
    if not entry:
        return {"in_library": False, "albums_count": 0, "tracks_count": 0, "size_bytes": 0}

    albums = entry.get("albums") or {}
    tracks_count = int(entry.get("tracks_count") or sum(int(a.get("tracks") or 0) for a in albums.values()))
    size_bytes = int(entry.get("size_bytes") or sum(int(a.get("size_bytes") or 0) for a in albums.values()))
    return {
        "in_library": True,
        "albums_count": len(albums),
        "tracks_count": tracks_count,
        "size_bytes": size_bytes,
    }


def load_artist_overrides(path=ARTIST_OVERRIDES_PATH):
    """Load persistent manual artist -> Deezer ID overrides from /data/artist_overrides.json."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            cleaned = {}
            for k, v in data.items():
                norm = normalize_name(k)
                sv = str(v or "").strip()
                if norm and sv.isdigit():
                    cleaned[norm] = int(sv)
            return cleaned
    except Exception:
        pass
    return {}


def save_artist_override(artist_name, deezer_id, overrides_path=ARTIST_OVERRIDES_PATH, index_path=LIBRARY_INDEX_PATH):
    """
    Persist a manual Deezer artist ID override and sync library_index.json.
    Returns (norm_name, new_id_str, old_id_str).
    """
    norm_name = normalize_name(artist_name)
    new_id_str = str(deezer_id).strip()
    if not norm_name or not new_id_str.isdigit():
        raise ValueError("Invalid artist name or numeric Deezer ID")

    overrides = load_artist_overrides(overrides_path)
    old_id_str = str(overrides.get(norm_name) or "")
    overrides[norm_name] = int(new_id_str)

    os.makedirs(os.path.dirname(overrides_path), exist_ok=True)
    tmp_ov = f"{overrides_path}.tmp"
    with open(tmp_ov, "w", encoding="utf-8") as f:
        json.dump(overrides, f, indent=2, ensure_ascii=False)
    os.replace(tmp_ov, overrides_path)

    # Also update cached deezer_id in library_index.json if present
    if os.path.exists(index_path):
        try:
            idx = load_library_index(index_path)
            entry = (idx.get("artists") or {}).get(norm_name)
            if entry is not None:
                if not old_id_str:
                    old_id_str = str(entry.get("deezer_id") or "")
                entry["deezer_id"] = new_id_str
                tmp_idx = f"{index_path}.tmp"
                with open(tmp_idx, "w", encoding="utf-8") as f:
                    json.dump(idx, f, indent=2, ensure_ascii=False)
                os.replace(tmp_idx, index_path)
        except Exception as e:
            print(f"[save_artist_override] Warning updating library_index.json: {e}")

    return norm_name, new_id_str, old_id_str
