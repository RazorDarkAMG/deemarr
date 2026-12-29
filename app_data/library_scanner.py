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

from concurrent.futures import ThreadPoolExecutor
from mutagen import File as MutagenFile

from .constants import (
    DEFAULT_MUSIC_DIR,
    LIBRARY_INDEX_PATH,
    ARTIST_OVERRIDES_PATH,
    ALBUM_TRACKS_CACHE_PATH,
)

AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".wav"}

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"(\d{4})")
_LEADING_TRACK_NUM_RE = re.compile(r"^\s*\d{1,3}\s*[-._)]\s*")

_SCAN_LOCK = threading.Lock()
_ALBUM_TRACKS_LOCK = threading.Lock()
_ALBUM_TRACKS_CACHE = None
_SCAN_STATE = {
    "running": False,
    "mode": "full",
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
    "last_diff": None,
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
    genre = ""

    try:
        audio = MutagenFile(filepath, easy=True)
        if audio is not None and getattr(audio, "tags", None):
            tags = audio.tags
            artist = _first_tag(tags, "albumartist", "artist")
            album = _first_tag(tags, "album")
            title = _first_tag(tags, "title")
            genre = _first_tag(tags, "genre")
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

    return artist.strip(), album.strip(), year, title.strip(), genre.strip()


def _empty_index(music_dir=DEFAULT_MUSIC_DIR):
    return {
        "last_scan": None,
        "music_dir": music_dir,
        "duration_ms": 0,
        "counts": {"artists": 0, "albums": 0, "tracks": 0, "size_bytes": 0},
        "artists": {},
        "files": {},
        "last_diff": None,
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


def scan_library(music_dir=None, index_path=LIBRARY_INDEX_PATH, update_live_state=True, incremental=False):
    """
    Walk music_dir read-only and persist the index atomically to library_index.json.
    When incremental=True, compares (rel_path, mtime, size) against the persisted
    file cache so unchanged files skip mutagen tag reads completely.
    Always preserves cached deezer_id values and prioritizes /data/artist_overrides.json.
    """
    target_dir = (music_dir or DEFAULT_MUSIC_DIR).strip() or DEFAULT_MUSIC_DIR
    started = time.monotonic()
    mode = "incremental" if incremental else "full"

    existing_index = load_library_index(index_path)
    existing_artists = existing_index.get("artists") or {}
    prev_files = (existing_index.get("files") or {}) if incremental else {}

    # Track previous (norm_artist, norm_album) keys for accurate album diffing
    prev_album_keys = set()
    for n_art, art_entry in existing_artists.items():
        for n_alb in (art_entry.get("albums") or {}).keys():
            prev_album_keys.add((n_art, n_alb))

    audio_files = _collect_audio_files(target_dir)
    total_files = len(audio_files)

    if update_live_state:
        with _SCAN_LOCK:
            _SCAN_STATE["mode"] = mode
            _SCAN_STATE["total_files"] = total_files
            _SCAN_STATE["scanned_files"] = 0
            _SCAN_STATE["artists_count"] = 0
            _SCAN_STATE["albums_count"] = 0
            _SCAN_STATE["current_file"] = ""
            _SCAN_STATE["percent"] = 0 if total_files > 0 else 100
            _SCAN_STATE["music_dir"] = target_dir

    new_files = {}
    files_added = 0
    files_modified = 0
    files_unchanged = 0
    touched_album_keys = set()

    for idx, filepath in enumerate(audio_files, start=1):
        try:
            st = os.stat(filepath)
            file_size = int(st.st_size)
            file_mtime = round(float(st.st_mtime), 3)
        except OSError:
            file_size = 0
            file_mtime = 0.0

        try:
            rel_path = os.path.relpath(filepath, target_dir)
        except Exception:
            rel_path = os.path.basename(filepath)

        cached = prev_files.get(rel_path) if incremental else None
        if (
            isinstance(cached, dict)
            and int(cached.get("size", -1)) == file_size
            and abs(float(cached.get("mtime", -1.0)) - file_mtime) <= 1e-3
        ):
            # Unchanged file: reuse cached tags without touching mutagen
            artist_raw = str(cached.get("artist_raw") or "")
            album_raw = str(cached.get("album_raw") or "")
            year = str(cached.get("year") or "")
            title_raw = str(cached.get("title_raw") or "")
            genre_raw = str(cached.get("genre_raw") or "")
            files_unchanged += 1
        else:
            artist_raw, album_raw, year, title_raw, genre_raw = _read_audio_tags(filepath, target_dir)
            if cached is None:
                files_added += 1
            else:
                files_modified += 1
            n_art = normalize_name(artist_raw)
            n_alb = normalize_name(album_raw)
            if n_art and n_alb:
                touched_album_keys.add((n_art, n_alb))

        new_files[rel_path] = {
            "mtime": file_mtime,
            "size": file_size,
            "artist_raw": artist_raw,
            "album_raw": album_raw,
            "year": year,
            "title_raw": title_raw,
            "genre_raw": genre_raw,
        }

        if update_live_state and (idx % 25 == 0 or idx == total_files):
            pct = int((idx / total_files) * 100) if total_files else 100
            with _SCAN_LOCK:
                _SCAN_STATE["scanned_files"] = idx
                _SCAN_STATE["current_file"] = _short_rel_path(filepath, target_dir)
                _SCAN_STATE["percent"] = pct

    # Detect removed files and mark their parent albums as touched
    removed_rel_paths = set(prev_files.keys()) - set(new_files.keys()) if incremental else set()
    files_removed = len(removed_rel_paths)
    for rel_path in removed_rel_paths:
        old_entry = prev_files.get(rel_path) or {}
        n_art = normalize_name(old_entry.get("artist_raw") or "")
        n_alb = normalize_name(old_entry.get("album_raw") or "")
        if n_art and n_alb:
            touched_album_keys.add((n_art, n_alb))

    # Rebuild artists_map cleanly in memory from new_files
    artists_map = {}
    genres_by_lower = {}
    album_count = 0
    track_count = 0
    total_size_bytes = 0

    for meta in new_files.values():
        file_size = int(meta.get("size") or 0)
        total_size_bytes += file_size
        artist_raw = meta.get("artist_raw") or ""
        album_raw = meta.get("album_raw") or ""
        year = meta.get("year") or ""
        title_raw = meta.get("title_raw") or ""
        genre_raw = meta.get("genre_raw") or ""
        if genre_raw:
            for part in str(genre_raw).split(";"):
                gs = part.strip()
                if gs and gs.lower() not in genres_by_lower:
                    genres_by_lower[gs.lower()] = gs

        norm_artist = normalize_name(artist_raw)
        norm_album = normalize_name(album_raw)
        norm_title = normalize_name(title_raw)
        if not norm_artist:
            continue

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

    # Preserve previously cached deezer_id values and always prioritize manual overrides
    overrides = load_artist_overrides()
    for norm_artist, entry in artists_map.items():
        if norm_artist in overrides:
            entry["deezer_id"] = str(overrides[norm_artist])
        elif norm_artist in existing_artists and existing_artists[norm_artist].get("deezer_id"):
            entry["deezer_id"] = str(existing_artists[norm_artist]["deezer_id"])

    # Compute album-level diff summary
    new_album_keys = set()
    for n_art, art_entry in artists_map.items():
        for n_alb in (art_entry.get("albums") or {}).keys():
            new_album_keys.add((n_art, n_alb))

    albums_added = len(new_album_keys - prev_album_keys)
    albums_removed = len(prev_album_keys - new_album_keys)
    albums_modified = len((touched_album_keys & prev_album_keys) & new_album_keys)

    duration_ms = int((time.monotonic() - started) * 1000)
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    diff_summary = {
        "mode": mode,
        "duration_ms": duration_ms,
        "albums_added": albums_added,
        "albums_modified": albums_modified,
        "albums_removed": albums_removed,
        "files_added": files_added,
        "files_modified": files_modified,
        "files_removed": files_removed,
        "files_unchanged": files_unchanged,
    }

    sorted_genres = sorted(genres_by_lower.values(), key=lambda s: s.lower())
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
        "genres": sorted_genres,
        "artists": artists_map,
        "files": new_files,
        "last_diff": diff_summary,
    }

    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    tmp_path = f"{index_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(index_data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, index_path)

    # Keep lightweight /data/library_genres.json cache in sync after every scan
    try:
        from .metadata_rules import save_cached_library_genres
        save_cached_library_genres(sorted_genres)
    except Exception as e:
        print(f"[library_scanner] Failed to update library_genres.json: {e}")

    if update_live_state:
        with _SCAN_LOCK:
            _SCAN_STATE["mode"] = mode
            _SCAN_STATE["total_files"] = total_files
            _SCAN_STATE["scanned_files"] = total_files
            _SCAN_STATE["artists_count"] = len(artists_map)
            _SCAN_STATE["albums_count"] = album_count
            _SCAN_STATE["current_file"] = ""
            _SCAN_STATE["percent"] = 100
            _SCAN_STATE["error"] = None
            _SCAN_STATE["finished_at"] = finished_at
            _SCAN_STATE["last_diff"] = diff_summary

    return index_data


def scan_library_incremental(music_dir=None, index_path=LIBRARY_INDEX_PATH, update_live_state=True):
    """Convenience wrapper for fast incremental differential library scan."""
    return scan_library(
        music_dir=music_dir,
        index_path=index_path,
        update_live_state=update_live_state,
        incremental=True,
    )


def rescan_artist_folder(
    artist_name,
    artist_id=None,
    music_dir=None,
    cfg=None,
    index_path=LIBRARY_INDEX_PATH,
):
    """
    Fast targeted rescan of ONLY a single artist's folder under /music (e.g. /music/Alkpote)
    and atomic update of /data/library_index.json without walking the entire library.
    Immediately updates 'In library' / 'Missing' badges after a download.
    """
    started = time.monotonic()
    target_music_dir = (
        (music_dir or "").strip()
        or ((cfg or {}).get("upload", {}).get("music_library_path") or "").strip()
        or DEFAULT_MUSIC_DIR
    )
    if not target_music_dir or not os.path.isdir(target_music_dir):
        return None

    candidate_names = []
    if artist_name:
        candidate_names.append(str(artist_name).strip())
    try:
        from .metadata_rules import get_artist_metadata_rule
        rule = get_artist_metadata_rule(artist_id or artist_name, artist_name=artist_name, cfg=cfg)
        if isinstance(rule, dict) and rule.get("force_album_artist") and (rule.get("custom_album_artist") or "").strip():
            candidate_names.insert(0, rule["custom_album_artist"].strip())
    except Exception:
        pass

    candidate_norms = {normalize_name(n) for n in candidate_names if n}
    candidate_norms.discard("")
    if not candidate_norms:
        return None

    # Find matching top-level artist folder(s) inside target_music_dir
    matched_dirs = []
    try:
        for entry in os.scandir(target_music_dir):
            if entry.is_dir() and not entry.name.startswith(".") and normalize_name(entry.name) in candidate_norms:
                matched_dirs.append((entry.name, entry.path))
    except OSError as e:
        print(f"[library_scanner] rescan_artist_folder scandir error: {e}")
        return None

    if not matched_dirs:
        return None

    # Collect & read audio files ONLY inside the matched artist folder(s)
    existing_index = load_library_index(index_path=index_path)
    prev_files = existing_index.get("files") if isinstance(existing_index.get("files"), dict) else {}
    existing_artists = existing_index.get("artists") if isinstance(existing_index.get("artists"), dict) else {}

    folder_prefixes = tuple(f"{folder_name}{os.sep}" for folder_name, _ in matched_dirs)
    updated_files = {
        rel_p: meta
        for rel_p, meta in prev_files.items()
        if not any(rel_p.startswith(pref) or rel_p.replace("\\", "/").startswith(pref.replace("\\", "/")) for pref in folder_prefixes)
    }

    scanned_count = 0
    for folder_name, folder_path in matched_dirs:
        for filepath in _collect_audio_files(folder_path):
            scanned_count += 1
            try:
                st = os.stat(filepath)
                file_size = int(st.st_size)
                file_mtime = round(float(st.st_mtime), 3)
            except OSError:
                continue
            try:
                rel_path = os.path.relpath(filepath, target_music_dir)
            except ValueError:
                rel_path = filepath

            cached = prev_files.get(rel_path)
            if (
                isinstance(cached, dict)
                and cached.get("mtime") == file_mtime
                and cached.get("size") == file_size
                and cached.get("artist_raw") is not None
            ):
                updated_files[rel_path] = cached
            else:
                artist_raw, album_raw, year, title_raw, genre_raw = _read_audio_tags(filepath, target_music_dir)
                updated_files[rel_path] = {
                    "mtime": file_mtime,
                    "size": file_size,
                    "artist_raw": artist_raw or folder_name,
                    "album_raw": album_raw,
                    "year": year,
                    "title_raw": title_raw,
                    "genre_raw": genre_raw,
                }

    # Rebuild artists_map cleanly in memory from updated_files (zero disk I/O outside artist folder)
    artists_map = {}
    genres_by_lower = {}
    album_count = 0
    track_count = 0
    total_size_bytes = 0

    for meta in updated_files.values():
        file_size = int(meta.get("size") or 0)
        total_size_bytes += file_size
        artist_raw = meta.get("artist_raw") or ""
        album_raw = meta.get("album_raw") or ""
        year = meta.get("year") or ""
        title_raw = meta.get("title_raw") or ""
        genre_raw = meta.get("genre_raw") or ""
        if genre_raw:
            for part in str(genre_raw).split(";"):
                gs = part.strip()
                if gs and gs.lower() not in genres_by_lower:
                    genres_by_lower[gs.lower()] = gs

        norm_artist = normalize_name(artist_raw)
        norm_album = normalize_name(album_raw)
        norm_title = normalize_name(title_raw)
        if not norm_artist:
            continue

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

    # Preserve existing deezer_id values, apply overrides, and link artist_id for rescanned artist
    overrides = load_artist_overrides()
    for norm_artist, entry in artists_map.items():
        if norm_artist in overrides:
            entry["deezer_id"] = str(overrides[norm_artist])
        elif artist_id and norm_artist in candidate_norms:
            entry["deezer_id"] = str(artist_id)
        elif norm_artist in existing_artists and existing_artists[norm_artist].get("deezer_id"):
            entry["deezer_id"] = str(existing_artists[norm_artist]["deezer_id"])

    duration_ms = int((time.monotonic() - started) * 1000)
    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sorted_genres = sorted(genres_by_lower.values(), key=lambda s: s.lower())

    index_data = {
        "last_scan": finished_at,
        "music_dir": target_music_dir,
        "duration_ms": duration_ms,
        "counts": {
            "artists": len(artists_map),
            "albums": album_count,
            "tracks": track_count,
            "size_bytes": total_size_bytes,
        },
        "genres": sorted_genres,
        "artists": artists_map,
        "files": updated_files,
        "last_diff": existing_index.get("last_diff"),
    }

    with _SCAN_LOCK:
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        tmp_path = f"{index_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(index_data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, index_path)

    folder_labels = ", ".join(name for name, _ in matched_dirs)
    print(
        f"[library_scanner] Rescanned artist folder(s) [{folder_labels}]: "
        f"{scanned_count} file(s) checked in {duration_ms}ms"
    )
    return index_data


def _scan_worker(target_dir, index_path, incremental=False):
    try:
        scan_library(
            music_dir=target_dir,
            index_path=index_path,
            update_live_state=True,
            incremental=incremental,
        )
    except Exception as e:
        print(f"[library_scanner] Background scan error: {e}")
        with _SCAN_LOCK:
            _SCAN_STATE["error"] = str(e)
            _SCAN_STATE["finished_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    finally:
        with _SCAN_LOCK:
            _SCAN_STATE["running"] = False
            _SCAN_STATE["current_file"] = ""


def start_library_scan(music_dir=None, index_path=LIBRARY_INDEX_PATH, incremental=False):
    """Start a background library scan thread (full or incremental). Returns (started: bool, status: dict)."""
    target_dir = (music_dir or DEFAULT_MUSIC_DIR).strip() or DEFAULT_MUSIC_DIR
    mode = "incremental" if incremental else "full"
    with _SCAN_LOCK:
        if _SCAN_STATE["running"]:
            return False, get_library_status(index_path)
        _SCAN_STATE.update({
            "running": True,
            "mode": mode,
            "total_files": 0,
            "scanned_files": 0,
            "artists_count": 0,
            "albums_count": 0,
            "current_file": "Counting audio files…",
            "percent": 0,
            "error": None,
            "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "music_dir": target_dir,
            "last_diff": None,
        })

    thread = threading.Thread(
        target=_scan_worker,
        args=(target_dir, index_path, incremental),
        name=f"library-scanner-{mode}",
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
            "mode": live.get("mode", "full"),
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
            "last_diff": live.get("last_diff"),
            "counts": {
                "artists": live["artists_count"],
                "albums": live["albums_count"],
                "tracks": live["scanned_files"],
                "size_bytes": 0,
            },
        }

    data = load_library_index(index_path)
    counts = data.get("counts") or {}
    artists_c = int(counts.get("artists", 0))
    albums_c = int(counts.get("albums", 0))
    tracks_c = int(counts.get("tracks", 0))
    size_bytes = int(counts.get("size_bytes", 0))
    last_scan = data.get("last_scan")

    return {
        "running": False,
        "mode": live.get("mode", "full"),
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
        "last_diff": live.get("last_diff") or data.get("last_diff"),
        "counts": {
            "artists": artists_c,
            "albums": albums_c,
            "tracks": tracks_c,
            "size_bytes": size_bytes,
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


_ALBUM_CONNECTOR_RE = re.compile(r"\b(and|et)\b", re.IGNORECASE)
_ALBUM_QUALITY_SUFFIX_RE = re.compile(
    r"\b(flac|mp3|320|320kbps|24bit|16bit|web|cd|explicit|clean)\b",
    re.IGNORECASE,
)
_ALBUM_DISC_SUFFIX_RE = re.compile(r"\b(disc|disk|cd)\s*\d+\b", re.IGNORECASE)
_LEADING_YEAR_RE = re.compile(r"^\s*(?:19|20)\d{2}\s+")
_TRAILING_YEAR_RE = re.compile(r"\s+(?:19|20)\d{2}\s*$")
_ROMAN_NUMERAL_MAP = {
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}
_ROMAN_WORD_RE = re.compile(r"\b(ii|iii|iv|vi|vii|viii|ix|x)\b", re.IGNORECASE)
_VOL_ONE_RE = re.compile(r"\b(vol|volume|tome|part|pt)\s+i\b", re.IGNORECASE)


def _normalize_roman_to_arabic(text):
    """Convert common album volume Roman numerals (II, III, IV, Vol I...) to Arabic digits."""
    s = _VOL_ONE_RE.sub(r"\1 1", text)
    return _ROMAN_WORD_RE.sub(lambda m: _ROMAN_NUMERAL_MAP.get(m.group(1).lower(), m.group(1)), s)


def _album_match_variants(title, artist_name=""):
    """
    Build harmonized normalized variants of an album title (handling case, accents,
    '&' / 'and' / 'et', punctuation '.' / ',' / '-', Roman/Arabic numerals, disc suffixes,
    multiple spaces, and folder-style prefixes/suffixes like
    'Alonzo - 2021 - Capo Dei Capi Vol. II & III - FLAC').
    """
    raw = str(title or "").strip()
    if not raw:
        return set()

    # Variant 1: standard normalize_name
    base = normalize_name(raw)
    # Variant 2: replace & / + with ' and ' before stripping punctuation
    amp_as_and = normalize_name(raw.replace("&", " and ").replace("+", " and "))
    # Variant 3: remove standalone 'and' / 'et' connectors as well
    no_conn = _SPACE_RE.sub(" ", _ALBUM_CONNECTOR_RE.sub(" ", amp_as_and)).strip()

    variants = {v for v in (base, amp_as_and, no_conn) if v}

    # Strip optional folder-derived noise (leading artist name, year, disc suffix, trailing FLAC/MP3/etc.)
    norm_artist = normalize_name(artist_name)
    for v in list(variants):
        cleaned = v
        if norm_artist and cleaned.startswith(norm_artist + " "):
            cleaned = cleaned[len(norm_artist):].strip()
        cleaned = _LEADING_YEAR_RE.sub("", cleaned).strip()
        cleaned = _TRAILING_YEAR_RE.sub("", cleaned).strip()
        cleaned = _SPACE_RE.sub(" ", _ALBUM_DISC_SUFFIX_RE.sub(" ", cleaned)).strip()
        cleaned = _SPACE_RE.sub(" ", _ALBUM_QUALITY_SUFFIX_RE.sub(" ", cleaned)).strip()
        cleaned = _TRAILING_YEAR_RE.sub("", cleaned).strip()
        if cleaned:
            variants.add(cleaned)
            cleaned_no_conn = _SPACE_RE.sub(" ", _ALBUM_CONNECTOR_RE.sub(" ", cleaned)).strip()
            if cleaned_no_conn:
                variants.add(cleaned_no_conn)

    # Also add Roman -> Arabic numeral variants (e.g. 'vol ii iii' <-> 'vol 2 3')
    for v in list(variants):
        arabic = _normalize_roman_to_arabic(v)
        if arabic and arabic != v:
            variants.add(arabic)

    return variants


def _artist_local_folder_names(idx, artist_name="", artist_entry=None):
    """Extract distinct local album folder names for an artist from index['files']."""
    files = (idx or {}).get("files")
    if not isinstance(files, dict) or not files:
        return set()
    target_norms = set()
    if artist_name:
        target_norms.add(normalize_name(artist_name))
    if isinstance(artist_entry, dict) and artist_entry.get("name"):
        target_norms.add(normalize_name(artist_entry["name"]))
    target_norms.discard("")
    if not target_norms:
        return set()

    folders = set()
    for rel_path, meta in files.items():
        if not isinstance(rel_path, str):
            continue
        norm_path = rel_path.replace("\\", "/")
        parts = [p for p in norm_path.split("/") if p and p != "."]
        if len(parts) < 3:
            continue
        folder_artist_norm = normalize_name(parts[0])
        meta_artist_norm = normalize_name((meta or {}).get("artist_raw") or "") if isinstance(meta, dict) else ""
        if folder_artist_norm in target_norms or meta_artist_norm in target_norms:
            folders.add(parts[1])
    return folders


_TRACK_OWNERSHIP_THRESHOLD = 0.8


def _load_album_tracks_cache(path=ALBUM_TRACKS_CACHE_PATH):
    """Load persisted Deezer album_id -> [track_titles] cache from /data/album_tracks_cache.json."""
    global _ALBUM_TRACKS_CACHE
    with _ALBUM_TRACKS_LOCK:
        if isinstance(_ALBUM_TRACKS_CACHE, dict):
            return _ALBUM_TRACKS_CACHE
        data = {}
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    data = loaded
            except Exception as e:
                print(f"[library_scanner] Failed to read {path}: {e}")
        _ALBUM_TRACKS_CACHE = data
        return _ALBUM_TRACKS_CACHE


def _save_album_tracks_cache(cache_dict, path=ALBUM_TRACKS_CACHE_PATH):
    """Persist Deezer album_id -> [track_titles] cache atomically."""
    if not path or not isinstance(cache_dict, dict):
        return
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cache_dict, f, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception as e:
        print(f"[library_scanner] Failed to persist {path}: {e}")


def cache_album_track_titles(album_id, track_titles, path=ALBUM_TRACKS_CACHE_PATH):
    """Store track titles for a Deezer album_id in the lightweight cache."""
    sid = str(album_id or "").strip()
    cleaned = [str(t or "").strip() for t in (track_titles or []) if str(t or "").strip()]
    if not sid or not cleaned:
        return
    cache = _load_album_tracks_cache(path=path)
    with _ALBUM_TRACKS_LOCK:
        if cache.get(sid) != cleaned:
            cache[sid] = cleaned
            _save_album_tracks_cache(cache, path=path)


def _fetch_album_tracks_batch(album_ids, path=ALBUM_TRACKS_CACHE_PATH):
    """
    Fetch missing Deezer album tracklists in parallel (max 6 workers) and persist them
    to /data/album_tracks_cache.json. Returns dict {album_id: [track_titles]}.
    """
    cache = _load_album_tracks_cache(path=path)
    missing_ids = []
    with _ALBUM_TRACKS_LOCK:
        for raw_id in album_ids:
            sid = str(raw_id or "").strip()
            if sid and sid not in cache:
                missing_ids.append(sid)

    if not missing_ids:
        return cache

    try:
        from .deezer import deezer_get
    except Exception:
        return cache

    def _fetch_one(aid):
        try:
            res = deezer_get(f"/album/{aid}/tracks", params={"limit": 100}, timeout=6)
            data = (res or {}).get("data") or []
            titles = [str(t.get("title") or "").strip() for t in data if isinstance(t, dict) and (t.get("title") or "").strip()]
            return aid, titles
        except Exception:
            return aid, None

    fetched = {}
    with ThreadPoolExecutor(max_workers=min(6, len(missing_ids))) as pool:
        for aid, titles in pool.map(_fetch_one, missing_ids):
            if titles:
                fetched[aid] = titles

    if fetched:
        with _ALBUM_TRACKS_LOCK:
            cache.update(fetched)
            _save_album_tracks_cache(cache, path=path)
    return cache


def _collect_artist_local_track_titles(artist_entry):
    """Collect all normalized local track titles across all local albums of an artist."""
    local_titles = set()
    if not isinstance(artist_entry, dict):
        return local_titles
    for alb_entry in (artist_entry.get("albums") or {}).values():
        if not isinstance(alb_entry, dict):
            continue
        for t in (alb_entry.get("track_titles") or []):
            nt = normalize_name(t)
            if nt:
                local_titles.add(nt)
    return local_titles


def _tracks_match_library(artist_entry, track_titles, local_titles_cache=None):
    """
    Single source of truth for track-level album ownership.
    Returns True if all tracks (when <= 2) or >= 80% of tracks exist locally for this artist.
    """
    valid = [normalize_name(t) for t in (track_titles or []) if normalize_name(t)]
    if not valid:
        return False
    local_titles = (
        local_titles_cache
        if local_titles_cache is not None
        else _collect_artist_local_track_titles(artist_entry)
    )
    if not local_titles:
        return False

    owned = 0
    for nt in valid:
        if nt in local_titles or any((nt in lt or lt in nt) for lt in local_titles):
            owned += 1

    total = len(valid)
    if total <= 2:
        return owned == total
    return (owned / total) >= _TRACK_OWNERSHIP_THRESHOLD


def is_album_in_library(artist_name, album_title, index=None, artist_id=None, tracks=None, album_id=None):
    """
    Check whether (artist_name, album_title) exists in the local library index.
    Uses harmonized album title/folder matching AND track-level matching (>= 80% of tracks
    present locally for the artist, using provided `tracks` or cached tracklist for `album_id`).
    """
    norm_album = normalize_name(album_title)
    if not norm_album and not tracks and not album_id:
        return False

    idx = index if index is not None else load_library_index()
    artist_entry = _find_artist_entry(idx, artist_name=artist_name, artist_id=artist_id)
    if not artist_entry:
        return False

    albums = artist_entry.get("albums") or {}
    if norm_album and norm_album in albums:
        return True

    # Harmonized comparison against all local album keys, titles, and folder names for this artist
    target_variants = _album_match_variants(album_title, artist_name=artist_name)
    if target_variants:
        candidate_strings = []
        for local_key, local_entry in albums.items():
            candidate_strings.append(local_key)
            if isinstance(local_entry, dict) and local_entry.get("title"):
                candidate_strings.append(local_entry.get("title"))
        for folder_name in _artist_local_folder_names(idx, artist_name=artist_name, artist_entry=artist_entry):
            candidate_strings.append(folder_name)

        for cand in candidate_strings:
            local_variants = _album_match_variants(cand, artist_name=artist_name)
            if target_variants & local_variants:
                return True
            # Whole-word containment for folder-derived names (e.g. 'artist 2021 album flac')
            for tv in target_variants:
                if len(tv) < 6:
                    continue
                for lv in local_variants:
                    if len(lv) > len(tv) and (f" {tv} " in f" {lv} "):
                        return True

    # Track-level ownership check (single source of truth shared between album page, artist page, and sync)
    track_titles = []
    if tracks:
        for tr in tracks:
            if isinstance(tr, dict):
                t_name = str(tr.get("title") or "").strip()
                if t_name:
                    track_titles.append(t_name)
            elif isinstance(tr, str) and tr.strip():
                track_titles.append(tr.strip())
    elif album_id:
        cache = _load_album_tracks_cache()
        cached_titles = cache.get(str(album_id).strip())
        if cached_titles:
            track_titles = list(cached_titles)

    if track_titles and _tracks_match_library(artist_entry, track_titles):
        return True

    return False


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


def annotate_albums_with_library(artist_name, albums, index=None, artist_id=None, check_tracks=True):
    """
    Mark each Deezer album dict with 'in_library': True/False using title/folder matching
    PLUS track-level ownership matching (>= 80% of tracks present in library_index.json),
    backed by /data/album_tracks_cache.json for fast repeated lookups.
    """
    if not albums:
        return albums
    idx = index if index is not None else load_library_index()
    artist_entry = _find_artist_entry(idx, artist_name=artist_name, artist_id=artist_id)

    unmatched = []
    for album in albums:
        if not isinstance(album, dict):
            continue
        if not artist_entry:
            album["in_library"] = False
            continue
        title = album.get("title") or ""
        aid = str(album.get("id") or "").strip()
        owned = is_album_in_library(
            artist_name,
            title,
            index=idx,
            artist_id=artist_id,
            album_id=aid or None,
        )
        album["in_library"] = owned
        if not owned and check_tracks and aid:
            unmatched.append(album)

    if unmatched and artist_entry:
        local_titles = _collect_artist_local_track_titles(artist_entry)
        if local_titles:
            cache = _fetch_album_tracks_batch([a.get("id") for a in unmatched])
            for album in unmatched:
                aid = str(album.get("id") or "").strip()
                track_titles = cache.get(aid) or []
                if track_titles and _tracks_match_library(artist_entry, track_titles, local_titles_cache=local_titles):
                    album["in_library"] = True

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
