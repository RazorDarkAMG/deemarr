"""
Lightweight read-only music library scanner using mutagen.
Indexes local artists and albums in /music into /data/library_index.json
to avoid duplicate downloads.
"""
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timezone

from mutagen import File as MutagenFile

from .constants import DEFAULT_MUSIC_DIR, LIBRARY_INDEX_PATH

AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".ogg", ".wav"}

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_YEAR_RE = re.compile(r"(\d{4})")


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
    """Read local tags in read-only mode, falling back to folder structure if missing."""
    artist = ""
    album = ""
    year = ""

    try:
        audio = MutagenFile(filepath, easy=True)
        if audio is not None and getattr(audio, "tags", None):
            tags = audio.tags
            artist = _first_tag(tags, "albumartist", "artist")
            album = _first_tag(tags, "album")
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

    return artist.strip(), album.strip(), year


def _empty_index(music_dir=DEFAULT_MUSIC_DIR):
    return {
        "last_scan": None,
        "music_dir": music_dir,
        "duration_ms": 0,
        "counts": {"artists": 0, "albums": 0, "tracks": 0},
        "artists": {},
    }


def scan_library(music_dir=None, index_path=LIBRARY_INDEX_PATH):
    """
    Walk music_dir read-only, extract tags via mutagen, normalize names,
    and persist the index atomically to library_index.json.
    """
    target_dir = (music_dir or DEFAULT_MUSIC_DIR).strip() or DEFAULT_MUSIC_DIR
    started = time.monotonic()

    artists_map = {}
    track_count = 0

    if os.path.isdir(target_dir):
        for root, dirs, files in os.walk(target_dir):
            # Skip hidden folders
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for filename in files:
                if filename.startswith("."):
                    continue
                ext = os.path.splitext(filename)[1].lower()
                if ext not in AUDIO_EXTENSIONS:
                    continue

                filepath = os.path.join(root, filename)
                artist_raw, album_raw, year = _read_audio_tags(filepath, target_dir)
                norm_artist = normalize_name(artist_raw)
                norm_album = normalize_name(album_raw)
                if not norm_artist:
                    continue

                track_count += 1
                artist_entry = artists_map.setdefault(
                    norm_artist,
                    {"name": artist_raw, "albums": {}},
                )
                if norm_album:
                    album_entry = artist_entry["albums"].get(norm_album)
                    if album_entry is None:
                        artist_entry["albums"][norm_album] = {
                            "title": album_raw,
                            "year": year,
                            "tracks": 1,
                        }
                    else:
                        album_entry["tracks"] += 1
                        if year and not album_entry.get("year"):
                            album_entry["year"] = year

    album_count = sum(len(a["albums"]) for a in artists_map.values())
    duration_ms = int((time.monotonic() - started) * 1000)

    index_data = {
        "last_scan": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "music_dir": target_dir,
        "duration_ms": duration_ms,
        "counts": {
            "artists": len(artists_map),
            "albums": album_count,
            "tracks": track_count,
        },
        "artists": artists_map,
    }

    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    tmp_path = f"{index_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(index_data, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, index_path)

    return index_data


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
    """Return lightweight status summary of the last library scan."""
    data = load_library_index(index_path)
    counts = data.get("counts") or {}
    return {
        "scanned": bool(data.get("last_scan")),
        "last_scan": data.get("last_scan"),
        "music_dir": data.get("music_dir") or DEFAULT_MUSIC_DIR,
        "duration_ms": data.get("duration_ms", 0),
        "counts": {
            "artists": int(counts.get("artists", 0)),
            "albums": int(counts.get("albums", 0)),
            "tracks": int(counts.get("tracks", 0)),
        },
    }


def is_album_in_library(artist_name, album_title, index=None):
    """Check whether (artist_name, album_title) exists in the local library index."""
    norm_artist = normalize_name(artist_name)
    norm_album = normalize_name(album_title)
    if not norm_artist or not norm_album:
        return False

    idx = index if index is not None else load_library_index()
    artist_entry = (idx.get("artists") or {}).get(norm_artist)
    if not artist_entry:
        return False

    return norm_album in (artist_entry.get("albums") or {})


def annotate_albums_with_library(artist_name, albums, index=None):
    """Mark each Deezer album dict with 'in_library': True/False."""
    if not albums:
        return albums
    idx = index if index is not None else load_library_index()
    for album in albums:
        if isinstance(album, dict):
            title = album.get("title") or ""
            album["in_library"] = is_album_in_library(artist_name, title, index=idx)
    return albums
