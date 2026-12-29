"""
Lightweight per-artist metadata rules (Genre & Album Artist) for Deemarr.

Persists rules in /data/metadata_rules.json (or $DATA_DIR/metadata_rules.json)
and surgically updates ONLY ALBUMARTIST (TPE2 / ALBUMARTIST / aART) and GENRE
(TCON / GENRE / ©gen) via mutagen without touching ARTIST (featurings),
cover art, other tags, or .lrc files.
"""
import json
import os
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone

from .constants import DEFAULT_MUSIC_DIR, METADATA_RULES_PATH, LIBRARY_GENRES_PATH

TAGGABLE_EXTENSIONS = {".mp3", ".flac", ".m4a", ".mp4", ".ogg", ".opus"}
DEFAULT_UID = 1000
DEFAULT_GID = 100

_RULES_LOCK = threading.Lock()
_GENRE_SCAN_LOCK = threading.Lock()
_GENRE_SCAN_RUNNING = False
_GENRE_CACHE = {"ts": 0.0, "genres": []}
_GENRE_CACHE_TTL = 300  # 5 minutes

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def _norm_key(text):
    """Normalize artist name for case/accent-insensitive matching."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = _PUNCT_RE.sub(" ", no_accents.lower())
    return _SPACE_RE.sub(" ", cleaned).strip()


def get_default_rules_store():
    """Return empty metadata rules store."""
    return {
        "global": {
            "force_album_artist_on_download": True,
        },
        "artists": {},
    }


def load_metadata_rules_store(path=None):
    """Load full metadata_rules.json store from disk."""
    target = path or METADATA_RULES_PATH
    with _RULES_LOCK:
        if not os.path.exists(target):
            return get_default_rules_store()
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return get_default_rules_store()
            store = get_default_rules_store()
            if isinstance(data.get("global"), dict):
                store["global"]["force_album_artist_on_download"] = bool(
                    data["global"].get("force_album_artist_on_download", True)
                )
            if isinstance(data.get("artists"), dict):
                store["artists"] = data["artists"]
            return store
        except Exception as e:
            print(f"[metadata_rules] Failed to load {target}: {e}")
            return get_default_rules_store()


def save_metadata_rules_store(store, path=None):
    """Persist metadata_rules.json atomically with non-root compatible permissions."""
    target = path or METADATA_RULES_PATH
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)

    tmp_path = f"{target}.tmp"
    with _RULES_LOCK:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(store, f, indent=2, ensure_ascii=False)
        try:
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            try:
                os.chown(tmp_path, DEFAULT_UID, DEFAULT_GID)
            except OSError:
                pass
        os.replace(tmp_path, target)
    return store


def get_global_force_album_artist(cfg=None, path=None):
    """Return whether global 'Force Album Artist on downloads' is enabled."""
    if isinstance(cfg, dict):
        lib_cfg = cfg.get("library")
        if isinstance(lib_cfg, dict) and "force_album_artist_on_download" in lib_cfg:
            return bool(lib_cfg["force_album_artist_on_download"])
    store = load_metadata_rules_store(path=path)
    return bool(store.get("global", {}).get("force_album_artist_on_download", True))


def set_global_force_album_artist(enabled, path=None):
    """Persist global 'Force Album Artist on downloads' toggle."""
    store = load_metadata_rules_store(path=path)
    store.setdefault("global", {})["force_album_artist_on_download"] = bool(enabled)
    save_metadata_rules_store(store, path=path)
    return bool(enabled)


def _lookup_artist_entry(store, artist_key="", artist_name=""):
    """Find an artist rule entry by exact key or normalized artist name."""
    artists = store.get("artists") or {}
    key_str = str(artist_key or "").strip()
    if key_str and key_str in artists:
        return key_str, artists[key_str]

    norm_target = _norm_key(artist_name or key_str)
    if not norm_target:
        return None, None

    for k, entry in artists.items():
        if not isinstance(entry, dict):
            continue
        if _norm_key(k) == norm_target or _norm_key(entry.get("artist_name")) == norm_target:
            return k, entry
    return None, None


def get_artist_metadata_rule(artist_key, artist_name="", cfg=None, path=None):
    """Return normalized metadata rule for a given artist."""
    store = load_metadata_rules_store(path=path)
    global_force = get_global_force_album_artist(cfg=cfg, path=path)
    _, entry = _lookup_artist_entry(store, artist_key=artist_key, artist_name=artist_name)

    key_str = str(artist_key or "").strip()
    resolved_name = (artist_name or (entry.get("artist_name") if entry else "") or key_str).strip()

    if isinstance(entry, dict):
        return {
            "artist_key": key_str or str(entry.get("artist_key") or ""),
            "artist_name": resolved_name,
            "custom_genre": str(entry.get("custom_genre") or "").strip(),
            "force_album_artist": bool(entry.get("force_album_artist", global_force)),
            "custom_album_artist": str(entry.get("custom_album_artist") or resolved_name).strip(),
            "has_rule": True,
            "updated_at": entry.get("updated_at"),
        }

    return {
        "artist_key": key_str,
        "artist_name": resolved_name,
        "custom_genre": "",
        "force_album_artist": global_force,
        "custom_album_artist": resolved_name,
        "has_rule": False,
        "updated_at": None,
    }


def save_artist_metadata_rule(artist_key, payload, path=None):
    """Save or update metadata rule for a specific artist."""
    key_str = str(artist_key or "").strip()
    if not key_str:
        raise ValueError("Missing artist key")

    store = load_metadata_rules_store(path=path)
    artists = store.setdefault("artists", {})

    artist_name = str(payload.get("artist_name") or "").strip()
    custom_genre = str(payload.get("custom_genre") or "").strip()
    force_album_artist = bool(payload.get("force_album_artist", False))
    custom_album_artist = str(payload.get("custom_album_artist") or artist_name).strip()

    entry = {
        "artist_key": key_str,
        "artist_name": artist_name or key_str,
        "custom_genre": custom_genre,
        "force_album_artist": force_album_artist,
        "custom_album_artist": custom_album_artist,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    artists[key_str] = entry
    save_metadata_rules_store(store, path=path)

    # Invalidate genre cache so newly entered custom genres appear immediately in datalist
    _GENRE_CACHE["ts"] = 0.0

    result = dict(entry)
    result["has_rule"] = True
    return result


def apply_tags_to_file(filepath, album_artist=None, genre=None):
    """
    Surgically update ONLY ALBUMARTIST and/or GENRE on a single audio file
    using mutagen. Leaves ARTIST (with featurings), cover art, all other tags,
    and .lrc files completely untouched.

    Returns (modified: bool, error: str).
    """
    album_artist = (album_artist or "").strip()
    genre = (genre or "").strip()
    if not album_artist and not genre:
        return False, ""

    if not filepath or not os.path.isfile(filepath):
        return False, "File not found"

    ext = os.path.splitext(filepath)[1].lower()
    if ext not in TAGGABLE_EXTENSIONS:
        return False, ""

    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, ID3NoHeaderError, TPE2, TCON

            try:
                tags = ID3(filepath)
            except ID3NoHeaderError:
                tags = ID3()

            changed = False
            if album_artist:
                existing = [str(t) for frame in tags.getall("TPE2") for t in getattr(frame, "text", [])]
                if existing != [album_artist]:
                    tags.setall("TPE2", [TPE2(encoding=3, text=[album_artist])])
                    changed = True
            if genre:
                existing = [str(t) for frame in tags.getall("TCON") for t in getattr(frame, "text", [])]
                if existing != [genre]:
                    tags.setall("TCON", [TCON(encoding=3, text=[genre])])
                    changed = True

            if changed:
                tags.save(filepath)
            return changed, ""

        if ext == ".flac":
            from mutagen.flac import FLAC

            audio = FLAC(filepath)
            changed = False
            if album_artist:
                if audio.get("ALBUMARTIST") != [album_artist]:
                    audio["ALBUMARTIST"] = [album_artist]
                    changed = True
            if genre:
                if audio.get("GENRE") != [genre]:
                    audio["GENRE"] = [genre]
                    changed = True

            if changed:
                audio.save()
            return changed, ""

        if ext in (".m4a", ".mp4"):
            from mutagen.mp4 import MP4

            audio = MP4(filepath)
            changed = False
            if album_artist:
                if audio.get("aART") != [album_artist]:
                    audio["aART"] = [album_artist]
                    changed = True
            if genre:
                if audio.get("\xa9gen") != [genre]:
                    audio["\xa9gen"] = [genre]
                    changed = True

            if changed:
                audio.save()
            return changed, ""

        # OGG / Opus (Vorbis comments)
        from mutagen import File as MutagenFile

        audio = MutagenFile(filepath)
        if audio is None:
            return False, "Unsupported audio file"
        changed = False
        if album_artist:
            if audio.get("ALBUMARTIST") != [album_artist]:
                audio["ALBUMARTIST"] = [album_artist]
                changed = True
        if genre:
            if audio.get("GENRE") != [genre]:
                audio["GENRE"] = [genre]
                changed = True
        if changed:
            audio.save()
        return changed, ""

    except Exception as e:
        return False, str(e)[:200]


def _resolve_music_dir(music_dir=None, cfg=None):
    if music_dir:
        return music_dir
    if isinstance(cfg, dict):
        path = (cfg.get("upload", {}).get("music_library_path") or "").strip()
        if path:
            return path
    return DEFAULT_MUSIC_DIR


def find_artist_audio_files(artist_key="", artist_name="", music_dir=None, cfg=None):
    """Find all local audio files belonging to an artist under music_dir."""
    base_dir = _resolve_music_dir(music_dir=music_dir, cfg=cfg)
    if not os.path.isdir(base_dir):
        return []

    candidate_norms = set()
    if artist_name:
        candidate_norms.add(_norm_key(artist_name))
    if artist_key and not str(artist_key).isdigit():
        candidate_norms.add(_norm_key(artist_key))

    # Also check library_index.json to map Deezer ID -> local artist folder name
    try:
        from .library_scanner import load_library_index
        idx = load_library_index()
        artists_idx = (idx or {}).get("artists") or {}
        key_str = str(artist_key or "").strip()
        for norm_name, entry in artists_idx.items():
            if not isinstance(entry, dict):
                continue
            if key_str and str(entry.get("deezer_id") or "").strip() == key_str:
                candidate_norms.add(norm_name)
                if entry.get("name"):
                    candidate_norms.add(_norm_key(entry["name"]))
    except Exception:
        pass

    candidate_norms.discard("")
    if not candidate_norms:
        return []

    found = []
    seen = set()

    # Match top-level artist directories inside /music
    try:
        for entry in os.scandir(base_dir):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if _norm_key(entry.name) in candidate_norms:
                for root, dirs, files in os.walk(entry.path):
                    dirs[:] = [d for d in dirs if not d.startswith(".")]
                    for fname in files:
                        if fname.startswith("."):
                            continue
                        ext = os.path.splitext(fname)[1].lower()
                        if ext in TAGGABLE_EXTENSIONS:
                            full = os.path.join(root, fname)
                            real = os.path.realpath(full)
                            if real not in seen:
                                seen.add(real)
                                found.append(full)
    except OSError as e:
        print(f"[metadata_rules] Error scanning {base_dir}: {e}")

    found.sort()
    return found


def apply_rules_to_artist_files(artist_key, artist_name="", rule_override=None, music_dir=None, cfg=None, path=None):
    """Batch-apply ALBUMARTIST and GENRE rules to all local audio files of an artist."""
    if isinstance(rule_override, dict):
        rule = {
            "custom_genre": str(rule_override.get("custom_genre") or "").strip(),
            "force_album_artist": bool(rule_override.get("force_album_artist", False)),
            "custom_album_artist": str(rule_override.get("custom_album_artist") or artist_name).strip(),
        }
    else:
        rule = get_artist_metadata_rule(artist_key, artist_name=artist_name, cfg=cfg, path=path)

    target_album_artist = (rule.get("custom_album_artist") or artist_name).strip() if rule.get("force_album_artist") else ""
    target_genre = (rule.get("custom_genre") or "").strip()

    files = find_artist_audio_files(
        artist_key=artist_key,
        artist_name=artist_name or rule.get("artist_name") or target_album_artist,
        music_dir=music_dir,
        cfg=cfg,
    )

    if not target_album_artist and not target_genre:
        return {
            "ok": True,
            "modified": 0,
            "scanned": len(files),
            "errors": [],
            "album_artist": "",
            "genre": "",
        }

    modified = 0
    errors = []
    for fpath in files:
        changed, err = apply_tags_to_file(fpath, album_artist=target_album_artist, genre=target_genre)
        if err:
            errors.append(f"{os.path.basename(fpath)}: {err}")
        elif changed:
            modified += 1

    return {
        "ok": True,
        "modified": modified,
        "scanned": len(files),
        "errors": errors[:10],
        "album_artist": target_album_artist,
        "genre": target_genre,
    }


def apply_rules_after_download(
    artist_name="",
    artist_id=None,
    target_paths=None,
    since_ts=None,
    music_dir=None,
    cfg=None,
    path=None,
):
    """
    Automatically apply metadata rules after a Deezer/Deemon download or local import.
    Never raises exceptions so it can never break a download or import.
    """
    try:
        base_dir = _resolve_music_dir(music_dir=music_dir, cfg=cfg)
        store = load_metadata_rules_store(path=path)
        global_force = get_global_force_album_artist(cfg=cfg, path=path)

        files_to_process = []
        if target_paths:
            for p in target_paths:
                if p and os.path.isfile(p) and os.path.splitext(p)[1].lower() in TAGGABLE_EXTENSIONS:
                    files_to_process.append(p)
        elif since_ts is not None and os.path.isdir(base_dir):
            cutoff = float(since_ts) - 2.0
            for root, dirs, files in os.walk(base_dir):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for fname in files:
                    if fname.startswith("."):
                        continue
                    if os.path.splitext(fname)[1].lower() not in TAGGABLE_EXTENSIONS:
                        continue
                    full = os.path.join(root, fname)
                    try:
                        if os.path.getmtime(full) >= cutoff:
                            files_to_process.append(full)
                    except OSError:
                        continue

        if not files_to_process:
            return 0

        modified_count = 0
        for fpath in files_to_process:
            # Determine primary artist name from argument or top-level /music/<Artist>/ folder
            file_artist = (artist_name or "").strip()
            if not file_artist:
                try:
                    rel = os.path.relpath(fpath, base_dir)
                    parts = [p for p in rel.split(os.sep) if p and p != "."]
                    if len(parts) >= 2:
                        file_artist = parts[0]
                except Exception:
                    pass

            _, entry = _lookup_artist_entry(store, artist_key=artist_id or file_artist, artist_name=file_artist)
            if isinstance(entry, dict):
                force_aa = bool(entry.get("force_album_artist", global_force))
                aa_val = (entry.get("custom_album_artist") or file_artist).strip() if force_aa else ""
                genre_val = str(entry.get("custom_genre") or "").strip()
            else:
                aa_val = file_artist if (global_force and file_artist) else ""
                genre_val = ""

            if not aa_val and not genre_val:
                continue

            changed, err = apply_tags_to_file(fpath, album_artist=aa_val, genre=genre_val)
            if err:
                print(f"[metadata_rules] Post-download tag warning for {fpath}: {err}")
            elif changed:
                modified_count += 1

        if modified_count > 0:
            print(f"[metadata_rules] Applied metadata rules to {modified_count} downloaded/imported file(s)")
        return modified_count
    except Exception as e:
        print(f"[metadata_rules] apply_rules_after_download error: {e}")
        return 0


def load_cached_library_genres(genres_path=None):
    """Read cached genres list from /data/library_genres.json (never scans /music)."""
    target = genres_path or LIBRARY_GENRES_PATH
    if not os.path.exists(target):
        return None
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("genres"), list):
            return [str(g).strip() for g in data["genres"] if str(g).strip()]
        if isinstance(data, list):
            return [str(g).strip() for g in data if str(g).strip()]
    except Exception as e:
        print(f"[metadata_rules] Failed to load {target}: {e}")
    return None


def save_cached_library_genres(genres, genres_path=None):
    """Persist sorted distinct library genres atomically to /data/library_genres.json."""
    target = genres_path or LIBRARY_GENRES_PATH
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)

    dedup = {}
    for raw in (genres or []):
        for part in str(raw or "").split(";"):
            s = part.strip()
            if s and s.lower() not in dedup:
                dedup[s.lower()] = s
    sorted_genres = sorted(dedup.values(), key=lambda s: s.lower())

    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "genres": sorted_genres,
    }
    tmp_path = f"{target}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    try:
        os.chmod(tmp_path, 0o644)
    except OSError:
        pass
    os.replace(tmp_path, target)

    _GENRE_CACHE["ts"] = time.time()
    _GENRE_CACHE["genres"] = sorted_genres
    return sorted_genres


def scan_library_genres_from_disk(music_dir=None, cfg=None, genres_path=None, max_files=1500):
    """
    Scan audio files in /music (sampling up to 2 tracks per album folder) to collect
    all distinct GENRE tags and persist them to /data/library_genres.json.
    Intended ONLY for background threads or library scans — NEVER called synchronously in GET /library.
    """
    scanned_by_lower = {}
    base_dir = _resolve_music_dir(music_dir=music_dir, cfg=cfg)
    if os.path.isdir(base_dir):
        try:
            from mutagen import File as MutagenFile
            count = 0
            for root, dirs, files in os.walk(base_dir):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                audio_files = [
                    fname for fname in files
                    if not fname.startswith(".")
                    and os.path.splitext(fname)[1].lower() in TAGGABLE_EXTENSIONS
                ]
                if not audio_files:
                    continue
                for fname in audio_files[:2]:
                    fpath = os.path.join(root, fname)
                    try:
                        audio = MutagenFile(fpath, easy=True)
                        if audio is not None and getattr(audio, "tags", None):
                            raw_g = audio.tags.get("genre")
                            items = raw_g if isinstance(raw_g, (list, tuple)) else [raw_g]
                            for item in items:
                                if not item:
                                    continue
                                for part in str(item).split(";"):
                                    s = part.strip()
                                    if s and s.lower() not in scanned_by_lower:
                                        scanned_by_lower[s.lower()] = s
                    except Exception:
                        pass
                    count += 1
                    if count >= max_files:
                        break
                if count >= max_files:
                    break
        except Exception as e:
            print(f"[metadata_rules] Background genre scan error: {e}")

    try:
        return save_cached_library_genres(scanned_by_lower.values(), genres_path=genres_path)
    except Exception as e:
        print(f"[metadata_rules] Failed to save library_genres.json: {e}")
        return sorted(scanned_by_lower.values(), key=lambda s: s.lower())


def start_library_genres_scan_async(music_dir=None, cfg=None, genres_path=None, max_files=1500):
    """Trigger a non-blocking background genre cache rebuild if one is not already running."""
    global _GENRE_SCAN_RUNNING
    with _GENRE_SCAN_LOCK:
        if _GENRE_SCAN_RUNNING:
            return False
        _GENRE_SCAN_RUNNING = True

    def _worker():
        global _GENRE_SCAN_RUNNING
        try:
            t0 = time.monotonic()
            genres = scan_library_genres_from_disk(
                music_dir=music_dir,
                cfg=cfg,
                genres_path=genres_path,
                max_files=max_files,
            )
            dt_ms = (time.monotonic() - t0) * 1000.0
            print(f"[metadata_rules] Background genre cache updated: {len(genres)} genre(s) in {dt_ms:.1f} ms")
        finally:
            with _GENRE_SCAN_LOCK:
                _GENRE_SCAN_RUNNING = False

    t = threading.Thread(target=_worker, name="library-genres-scan", daemon=True)
    t.start()
    return True


def collect_library_genres(music_dir=None, cfg=None, path=None, genres_path=None, trigger_bg_if_missing=True):
    """
    Collect distinct genres from lightweight JSON caches ONLY:
      1. /data/metadata_rules.json (custom_genre values, preferred casing)
      2. /data/library_index.json (genres recorded during library scan)
      3. /data/library_genres.json (cached genres from audio tags)

    NEVER scans /music synchronously. If /data/library_genres.json does not exist yet
    and trigger_bg_if_missing is True, kicks off a background scan thread to populate it.
    """
    genres_by_lower = {}

    def _add_genre(raw_val, prefer=False):
        if not raw_val:
            return
        for part in str(raw_val).split(";"):
            s = part.strip()
            if not s:
                continue
            low = s.lower()
            if prefer or low not in genres_by_lower:
                genres_by_lower[low] = s

    # 1. Always include custom genres from metadata_rules.json (preferred casing)
    try:
        store = load_metadata_rules_store(path=path)
        for entry in (store.get("artists") or {}).values():
            if isinstance(entry, dict):
                _add_genre(entry.get("custom_genre"), prefer=True)
    except Exception:
        pass

    # 2. Include any genres already stored in /data/library_index.json
    try:
        from .library_scanner import load_library_index
        idx = load_library_index() or {}
        for g in (idx.get("genres") or []):
            _add_genre(g)
        for artist_entry in (idx.get("artists") or {}).values():
            if not isinstance(artist_entry, dict):
                continue
            _add_genre(artist_entry.get("genre"))
            for g in (artist_entry.get("genres") or []):
                _add_genre(g)
            for alb_entry in (artist_entry.get("albums") or {}).values():
                if not isinstance(alb_entry, dict):
                    continue
                _add_genre(alb_entry.get("genre"))
                for g in (alb_entry.get("genres") or []):
                    _add_genre(g)
    except Exception:
        pass

    # 3. Read cached genres from /data/library_genres.json (never walk /music synchronously)
    cached_genres = load_cached_library_genres(genres_path=genres_path)
    if cached_genres is not None:
        for g in cached_genres:
            _add_genre(g)
    elif trigger_bg_if_missing:
        # Populate /data/library_genres.json asynchronously without blocking this HTTP request
        base_dir = _resolve_music_dir(music_dir=music_dir, cfg=cfg)
        if os.path.isdir(base_dir):
            start_library_genres_scan_async(music_dir=base_dir, cfg=cfg, genres_path=genres_path)

    return sorted(genres_by_lower.values(), key=lambda s: s.lower())
