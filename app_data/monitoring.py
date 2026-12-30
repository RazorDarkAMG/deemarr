"""
Artist and playlist monitoring management for Deemon Remote application.
"""
import os
import re
import json
import time
import shutil
import threading
from datetime import datetime, timezone
from .constants import MONITORED_PATH, DATA_DIR, LAST_DEEMON_STATUS_PATH, DOWNLOADS_HISTORY_PATH
from .deemix import run_cmd, _deemon_env

# Module-level monitor cache
MONITOR_CACHE = {"artists": set(), "playlists": set()}

VALID_RELEASE_TYPES = ("album", "ep", "single")
DEFAULT_RELEASE_TYPES = ["album", "ep", "single"]
_MONITORED_LOCK = threading.Lock()


def normalize_release_types(raw):
    """
    Normalize per-artist release types into an ordered list subset of ['album', 'ep', 'single'].
    Accepts list/tuple/set, dict ({'album': True, ...}), or string ('all' / 'album').
    Defaults to ['album', 'ep', 'single'] when raw is None.
    """
    if raw is None:
        return list(DEFAULT_RELEASE_TYPES)
    selected = set()
    if isinstance(raw, str):
        val = raw.strip().lower()
        if val == "all" or not val:
            return list(DEFAULT_RELEASE_TYPES)
        for part in val.split(","):
            p = part.strip().lower()
            if p in VALID_RELEASE_TYPES:
                selected.add(p)
    elif isinstance(raw, dict):
        for k in VALID_RELEASE_TYPES:
            if raw.get(k):
                selected.add(k)
    elif isinstance(raw, (list, tuple, set)):
        for item in raw:
            p = str(item or "").strip().lower()
            if p == "all":
                return list(DEFAULT_RELEASE_TYPES)
            if p in VALID_RELEASE_TYPES:
                selected.add(p)
    ordered = [k for k in VALID_RELEASE_TYPES if k in selected]
    return ordered or ["album"]


def release_types_to_deemon_record_types(release_types):
    """Convert normalized release types list to deemon --record-type value(s)."""
    norm = normalize_release_types(release_types)
    if len(norm) == len(VALID_RELEASE_TYPES):
        return ["all"]
    return norm

# Cron presets for automatic Deemon refresh/download checks
CRON_PRESETS = {
    "disabled": "",
    "every_6h": "0 */6 * * *",
    "every_12h": "0 */12 * * *",
    "daily": "0 4 * * *",
    "weekly": "0 4 * * 0",
}
DEEMON_CRON_JOB_ID = "deemon_cron_refresh"

_REFRESH_LOCK = threading.Lock()
_REFRESH_STATE = {
    "running": False,
    "started_at": None,
    "finished_at": None,
    "last_code": None,
    "last_error": None,
    "last_error_type": None,
}
_LAST_DEEMON_STATUS = None

_ARL_ERROR_MARKERS = (
    "[x] arl expired",
    "arl expired",
    "invalid arl",
    "arl is invalid",
    "only allows low quality",
    "deezer account only allows low quality",
    "free account",
    "account is free",
    "deezer free",
    "subscription required",
    "cannot download in flac",
    "cannot download high quality",
    "your account can't stream",
    "can't stream at",
    "check_account_status",
    "arl not set",
    "no arl",
    "missing arl",
    "arl required",
    "failed to login",
    "unable to login",
)

_CLI_ERROR_MARKERS = (
    "no such command",
    "no such option",
    "got unexpected extra argument",
    "unrecognized arguments",
    "usage: deemon",
)

_RUNTIME_ERROR_MARKERS = (
    "traceback (most recent call last)",
    "traceback:",
    "exception:",
    "error:",
    "[x] ",
    "critical:",
    "fatal:",
    "connectionerror",
    "modulenotfounderror",
    "importerror",
    "permission denied",
)

_WARNING_MARKERS = (
    "[!] ",
    "warning:",
)

_TRANSIENT_NETWORK_ERROR_MARKERS = (
    "connectionerror",
    "readtimeout",
    "connecttimeout",
    "max retries exceeded",
    "dzcdn.net",
    "remotedisconnected",
    "connection reset by peer",
    "connection aborted",
    "timed out",
    "chunkedencodingerror",
    "sslerror",
)

_SYNC_RETRY_BACKOFFS = (2, 5)


def _is_transient_network_error(text):
    """Return True if output text indicates a transient network / Deezer CDN error."""
    low = _ANSI_ESCAPE_RE.sub("", str(text or "")).lower()
    if not low:
        return False
    return any(marker in low for marker in _TRANSIENT_NETWORK_ERROR_MARKERS)


def _default_deemon_status():
    return {
        "status": "ok",
        "error_type": None,
        "message": "",
        "log_excerpt": "",
        "exit_code": 0,
        "action": "",
        "timestamp": None,
        "dismissed": False,
    }


def _extract_log_excerpt(text, focus_line=None, max_chars=500):
    """Return a concise excerpt of stdout/stderr centered around the error line."""
    lines = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    if focus_line:
        focus_clean = focus_line.strip()
        for idx, ln in enumerate(lines):
            if focus_clean in ln:
                start = max(0, idx - 2)
                end = min(len(lines), idx + 4)
                excerpt = "\n".join(lines[start:end])
                return excerpt[-max_chars:]
    excerpt = "\n".join(lines[-6:])
    return excerpt[-max_chars:]


def detect_deemon_arl_error(output_text):
    """Return the matching ARL error line from deemon output, or None if no ARL error."""
    text = (output_text or "").strip()
    if not text:
        return None
    for line in text.splitlines():
        cleaned = line.strip()
        lower = cleaned.lower()
        if any(marker in lower for marker in _ARL_ERROR_MARKERS):
            return cleaned[:300]
    lower_all = text.lower()
    if any(marker in lower_all for marker in _ARL_ERROR_MARKERS):
        return text[-300:]
    return None


def analyze_deemon_output(exit_code, stdout="", stderr="", action="deemon refresh"):
    """
    Analyze deemon exit code + stdout/stderr to detect ARL, CLI, runtime errors or warnings
    even when deemon exits with code 0.
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    combined = "\n".join(part for part in (stderr, stdout) if part and part.strip())
    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]

    # 1. ARL / Deezer account errors (highest priority)
    arl_line = detect_deemon_arl_error(combined)
    if arl_line:
        arl_prefix = "ARL expiré ou qualité limitée"
        arl_msg = (
            arl_line[:260]
            if arl_line.lower().startswith(arl_prefix.lower())
            else f"{arl_prefix} : {arl_line}"
        )
        return {
            "status": "error",
            "error_type": "arl",
            "message": arl_msg,
            "log_excerpt": _extract_log_excerpt(combined, focus_line=arl_line),
            "exit_code": int(exit_code) if exit_code is not None else 1,
            "action": action,
            "timestamp": now_iso,
            "dismissed": False,
        }

    # 2. CLI syntax / command errors (e.g. No such command)
    for ln in lines:
        low = ln.lower()
        if any(marker in low for marker in _CLI_ERROR_MARKERS):
            return {
                "status": "error",
                "error_type": "cli",
                "message": f"Erreur de commande Deemon : {ln[:240]}",
                "log_excerpt": _extract_log_excerpt(combined, focus_line=ln),
                "exit_code": int(exit_code) if exit_code is not None else 2,
                "action": action,
                "timestamp": now_iso,
                "dismissed": False,
            }

    # 3. Runtime / Python / Deemon [X] errors in stdout/stderr
    for idx, ln in enumerate(lines):
        low = ln.lower()
        if any(marker in low for marker in _RUNTIME_ERROR_MARKERS):
            # If it's a Python Traceback, prefer the final exception line for the summary
            summary_line = lines[-1] if "traceback" in low and lines else ln
            return {
                "status": "error",
                "error_type": "runtime",
                "message": summary_line[:260],
                "log_excerpt": _extract_log_excerpt(combined, focus_line=ln),
                "exit_code": int(exit_code) if exit_code is not None else 1,
                "action": action,
                "timestamp": now_iso,
                "dismissed": False,
            }

    # 4. Non-zero exit code without a recognized pattern
    if exit_code not in (0, None):
        fallback_line = lines[-1][:260] if lines else f"Deemon exited with code {exit_code}"
        return {
            "status": "error",
            "error_type": "runtime",
            "message": fallback_line,
            "log_excerpt": _extract_log_excerpt(combined),
            "exit_code": int(exit_code),
            "action": action,
            "timestamp": now_iso,
            "dismissed": False,
        }

    # 5. Warnings with exit_code == 0
    for ln in lines:
        low = ln.lower()
        if any(marker in low for marker in _WARNING_MARKERS):
            return {
                "status": "warning",
                "error_type": "warning",
                "message": ln[:260],
                "log_excerpt": _extract_log_excerpt(combined, focus_line=ln),
                "exit_code": 0,
                "action": action,
                "timestamp": now_iso,
                "dismissed": False,
            }

    # 6. Clean success
    return {
        "status": "ok",
        "error_type": None,
        "message": "",
        "log_excerpt": _extract_log_excerpt(combined, max_chars=300),
        "exit_code": 0,
        "action": action,
        "timestamp": now_iso,
        "dismissed": False,
    }


def load_last_deemon_status():
    """Return last Deemon execution status from memory or /data/last_deemon_status.json."""
    global _LAST_DEEMON_STATUS
    with _REFRESH_LOCK:
        if isinstance(_LAST_DEEMON_STATUS, dict):
            return dict(_LAST_DEEMON_STATUS)

    data = _default_deemon_status()
    if os.path.exists(LAST_DEEMON_STATUS_PATH):
        try:
            with open(LAST_DEEMON_STATUS_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception as e:
            print(f"[monitoring] Failed to read {LAST_DEEMON_STATUS_PATH}: {e}")

    with _REFRESH_LOCK:
        _LAST_DEEMON_STATUS = dict(data)
    return data


def save_last_deemon_status(status_dict):
    """Store last Deemon execution status in memory and persist atomically to /data/last_deemon_status.json."""
    global _LAST_DEEMON_STATUS
    merged = _default_deemon_status()
    if isinstance(status_dict, dict):
        merged.update(status_dict)
    if not merged.get("timestamp"):
        merged["timestamp"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with _REFRESH_LOCK:
        _LAST_DEEMON_STATUS = dict(merged)

    try:
        parent = os.path.dirname(LAST_DEEMON_STATUS_PATH)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp_path = f"{LAST_DEEMON_STATUS_PATH}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2)
        os.replace(tmp_path, LAST_DEEMON_STATUS_PATH)
    except Exception as e:
        print(f"[monitoring] Failed to persist {LAST_DEEMON_STATUS_PATH}: {e}")
    return merged


def dismiss_last_deemon_status():
    """Mark the current Deemon alert status as dismissed by the user."""
    current = load_last_deemon_status()
    current["dismissed"] = True
    return save_last_deemon_status(current)


def get_default_cron_config():
    """Return default Deemon cron configuration."""
    return {
        "enabled": False,
        "preset": "disabled",
        "expression": "0 */12 * * *",
        "last_run": None,
        "last_status": None,
        "last_error": None,
        "last_error_type": None,
    }


def normalize_cron_config(raw):
    """Normalize cron configuration dict with safe defaults."""
    base = get_default_cron_config()
    if isinstance(raw, dict):
        preset = str(raw.get("preset") or base["preset"]).strip().lower()
        if preset not in CRON_PRESETS and preset != "custom":
            preset = "disabled"
        expr = str(raw.get("expression") or "").strip()
        if preset in CRON_PRESETS and preset != "disabled":
            expr = CRON_PRESETS[preset]
        enabled = bool(raw.get("enabled")) and preset != "disabled" and bool(expr)
        base.update({
            "enabled": enabled,
            "preset": preset,
            "expression": expr or "0 */12 * * *",
            "last_run": raw.get("last_run"),
            "last_status": raw.get("last_status"),
            "last_error": raw.get("last_error"),
            "last_error_type": raw.get("last_error_type"),
        })
    return base


def validate_cron_expression(expression):
    """
    Validate a standard 5-field cron expression (minute hour day month day_of_week).
    Returns (is_valid, error_message).
    """
    expr = str(expression or "").strip()
    parts = expr.split()
    if len(parts) != 5:
        return False, "Cron expression must have exactly 5 fields (e.g. 0 */12 * * *)"
    try:
        from apscheduler.triggers.cron import CronTrigger
        CronTrigger.from_crontab(expr)
        return True, ""
    except ImportError:
        # Fallback basic validation when apscheduler isn't installed (e.g. bare test env)
        import re
        field_re = re.compile(r"^[\d\*\/,\-]+$")
        if all(field_re.match(p) for p in parts):
            return True, ""
        return False, "Invalid cron field syntax"
    except Exception as e:
        return False, str(e)


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TRACK_DOWNLOADED_LOG_RE = re.compile(
    r"\[(?:DEEMIX|DL)\]\s*\[track_\d+_\d+\]\s*(.+?)\s*::\s*Track downloaded\.",
    re.IGNORECASE,
)
_TRACK_DOWNLOADED_GENERIC_RE = re.compile(
    r"(?:^|\s)([^\r\n:\[\]]+?\s+-\s+[^\r\n:\[\]]+?)\s*::\s*Track downloaded\.",
    re.IGNORECASE,
)
_RELEASE_DOWNLOAD_PATTERNS = (
    re.compile(
        r"(?:^|\]\s*|::\s*)(?:downloading|downloaded|finished downloading)"
        r"(?:\s+(?:album|release|single|ep|playlist))?\s*:\s*(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:^|\]\s*|::\s*)downloading\s+([^\r\n]+?\s+-\s+[^\r\n]+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:^|\]\s*|::\s*)new releases?\s+found\s*:\s*(.+)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\[(?:DEEMIX|DL)\]\s*\[album_\d+[^\]]*\]\s*(.+?)\s*::\s*(?:album|download)\s+(?:completed|downloaded|finished)",
        re.IGNORECASE,
    ),
)
_NOISE_LINE_MARKERS = (
    "checking for new releases",
    "no new releases",
    "no new releases were found",
    "0 new release",
    "nothing to download",
    "already exists",
    "already in library",
    "skipping ",
    "skipped",
    "failed to",
    "traceback",
)

_PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
_SCANNING_MARKERS = (
    "checking for new releases",
    "checking artists",
    "checking playlists",
    "checking ",
    "refreshing",
    "scanning",
    "monitoring ",
    "fetching ",
)
_DOWNLOAD_HISTORY_MAX_ITEMS = 1000
_ACTIVITY_LOCK = threading.Lock()
_UNSET = object()


def _default_active_job():
    return {
        "active": False,
        "status": "idle",
        "action": "",
        "artist": "",
        "title": "",
        "item": "",
        "progress": None,
        "downloaded_count": 0,
        "total_releases": 0,
        "completed_releases": 0,
        "total_tracks": None,
        "started_at": None,
        "updated_at": None,
        "last_completed_at": None,
        "last_downloaded_count": 0,
        "last_action": "",
        "last_line": "",
        "error": None,
    }


_ACTIVE_JOB = _default_active_job()


def _split_artist_title(label):
    """Split 'Artist - Title' into (artist, title), or ('', label) when no separator is present."""
    clean = _clean_release_label(label)
    if not clean:
        return "", ""
    if " - " in clean:
        artist, title = clean.split(" - ", 1)
        return artist.strip(), title.strip()
    return "", clean


def _build_artist_name_to_id_map(existing_entries=None):
    """
    Build a case-insensitive / normalized lookup map {artist_name_key: artist_id}
    from local caches (artist_names_cache.json, artist_overrides.json,
    library_index.json, artists.csv, and existing history entries).
    """
    from .library_scanner import normalize_name, load_library_index, load_artist_overrides

    lookup = {}

    def _register(name, aid):
        sid = str(aid or "").strip()
        sname = str(name or "").strip()
        if not sid or not sname or sname.lower() == "deemon":
            return
        low = sname.lower()
        norm = normalize_name(sname)
        if low and low not in lookup:
            lookup[low] = sid
        if norm and norm not in lookup:
            lookup[norm] = sid

    # 1. Existing history entries that already carry artist_id
    for entry in (existing_entries or []):
        if isinstance(entry, dict) and entry.get("artist_id") and entry.get("artist"):
            _register(entry.get("artist"), entry.get("artist_id"))

    # 2. Manual overrides (/data/artist_overrides.json)
    try:
        for norm_name, did in (load_artist_overrides() or {}).items():
            _register(norm_name, did)
    except Exception:
        pass

    # 3. /data/artist_names_cache.json (id -> name or id -> {name: ...})
    cache_file = os.path.join(DATA_DIR, "artist_names_cache.json")
    if os.path.isfile(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                raw_cache = json.load(f)
            if isinstance(raw_cache, dict):
                for aid, val in raw_cache.items():
                    if isinstance(val, dict):
                        _register(val.get("name"), aid)
                    elif isinstance(val, str):
                        _register(val, aid)
        except Exception:
            pass

    # 4. /data/library_index.json (artists -> {name, deezer_id})
    try:
        lib_idx = load_library_index()
        for norm_name, art in ((lib_idx or {}).get("artists") or {}).items():
            if not isinstance(art, dict):
                continue
            did = str(art.get("deezer_id") or "").strip()
            if did:
                _register(art.get("name") or norm_name, did)
                _register(norm_name, did)
    except Exception:
        pass

    # 5. /data/artists.csv (optional CSV with id,name)
    csv_file = os.path.join(DATA_DIR, "artists.csv")
    if os.path.isfile(csv_file):
        try:
            import csv as _csv
            with open(csv_file, "r", encoding="utf-8") as f:
                for row in _csv.DictReader(f):
                    _register(row.get("name"), row.get("id"))
        except Exception:
            pass

    return lookup


def _enrich_history_with_artist_ids(entries):
    """Resolve missing artist_id on legacy history entries using local caches (in-place on copies)."""
    if not entries:
        return entries
    needs_lookup = any(
        isinstance(e, dict)
        and not str(e.get("artist_id") or "").strip()
        and str(e.get("artist") or "").strip().lower() not in ("", "deemon")
        for e in entries
    )
    if not needs_lookup:
        return entries

    from .library_scanner import normalize_name
    lookup = _build_artist_name_to_id_map(existing_entries=entries)
    if not lookup:
        return entries

    enriched = []
    for entry in entries:
        if not isinstance(entry, dict):
            enriched.append(entry)
            continue
        item = dict(entry)
        if not str(item.get("artist_id") or "").strip():
            aname = str(item.get("artist") or "").strip()
            if aname and aname.lower() != "deemon":
                resolved = lookup.get(aname.lower()) or lookup.get(normalize_name(aname))
                if resolved:
                    item["artist_id"] = str(resolved)
        enriched.append(item)
    return enriched


def load_downloads_history(limit=_DOWNLOAD_HISTORY_MAX_ITEMS):
    """Load persisted Deemon download activity entries from /data/downloads_history.json."""
    if not os.path.exists(DOWNLOADS_HISTORY_PATH):
        return []
    try:
        with open(DOWNLOADS_HISTORY_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            sliced = data[:max(1, int(limit))] if limit else data
            return _enrich_history_with_artist_ids(sliced)
    except Exception as e:
        print(f"[monitoring] Failed to read {DOWNLOADS_HISTORY_PATH}: {e}")
    return []


def append_downloads_history(entries):
    """Prepend new download/error entries to /data/downloads_history.json atomically."""
    if not entries:
        return
    with _ACTIVITY_LOCK:
        existing = load_downloads_history(limit=_DOWNLOAD_HISTORY_MAX_ITEMS)
        combined = list(entries) + existing
        combined = combined[:_DOWNLOAD_HISTORY_MAX_ITEMS]
        try:
            parent = os.path.dirname(DOWNLOADS_HISTORY_PATH)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_path = f"{DOWNLOADS_HISTORY_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(combined, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, DOWNLOADS_HISTORY_PATH)
        except Exception as e:
            print(f"[monitoring] Failed to persist {DOWNLOADS_HISTORY_PATH}: {e}")


def clear_downloads_history():
    """Clear /data/downloads_history.json atomically by writing an empty list."""
    with _ACTIVITY_LOCK:
        try:
            parent = os.path.dirname(DOWNLOADS_HISTORY_PATH)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_path = f"{DOWNLOADS_HISTORY_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump([], f)
            os.replace(tmp_path, DOWNLOADS_HISTORY_PATH)
            return True
        except Exception as e:
            print(f"[monitoring] Failed to clear {DOWNLOADS_HISTORY_PATH}: {e}")
            return False


def is_deemon_activity_active():
    """Return True if a Deemon activity job is currently marked active."""
    with _ACTIVITY_LOCK:
        return bool(_ACTIVE_JOB.get("active"))


def begin_deemon_activity(action="deemon refresh", initial_status="scanning"):
    """Mark a live Deemon job as active in memory."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = initial_status if initial_status in ("scanning", "downloading") else "scanning"
    with _ACTIVITY_LOCK:
        prev_completed = _ACTIVE_JOB.get("last_completed_at")
        prev_dl_count = _ACTIVE_JOB.get("last_downloaded_count", 0)
        prev_action = _ACTIVE_JOB.get("last_action", "")
        _ACTIVE_JOB.clear()
        _ACTIVE_JOB.update({
            "active": True,
            "status": status,
            "action": str(action or "deemon refresh"),
            "artist": "",
            "title": "",
            "item": "",
            "progress": None,
            "downloaded_count": 0,
            "total_releases": 0,
            "completed_releases": 0,
            "total_tracks": None,
            "started_at": now_iso,
            "updated_at": now_iso,
            "last_completed_at": prev_completed,
            "last_downloaded_count": prev_dl_count,
            "last_action": prev_action,
            "last_line": "",
            "error": None,
        })


def update_deemon_activity_from_line(raw_line, allow_progress_override=True, allow_error_override=True):
    """Stream-parse a single stdout/stderr line from deemon and update _ACTIVE_JOB."""
    cleaned = _ANSI_ESCAPE_RE.sub("", str(raw_line or "")).strip()
    if not cleaned:
        return
    low = cleaned.lower()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    pct = None
    m_pct = _PERCENT_RE.search(cleaned)
    if m_pct:
        try:
            val = int(m_pct.group(1))
            if 0 <= val <= 100:
                pct = val
        except ValueError:
            pass

    with _ACTIVITY_LOCK:
        if not _ACTIVE_JOB.get("active"):
            return
        _ACTIVE_JOB["updated_at"] = now_iso
        _ACTIVE_JOB["last_line"] = cleaned[:240]
        is_batch = int(_ACTIVE_JOB.get("total_releases") or 0) > 0
        if pct is not None and allow_progress_override and not is_batch:
            _ACTIVE_JOB["progress"] = pct

        # Track downloaded confirmation
        m_track = _TRACK_DOWNLOADED_LOG_RE.search(cleaned) or _TRACK_DOWNLOADED_GENERIC_RE.search(cleaned)
        if m_track:
            label = _clean_release_label(m_track.group(1))
            artist, title = _split_artist_title(label)
            _ACTIVE_JOB["status"] = "downloading"
            _ACTIVE_JOB["downloaded_count"] = int(_ACTIVE_JOB.get("downloaded_count") or 0) + 1
            if not is_batch:
                if artist:
                    _ACTIVE_JOB["artist"] = artist
                if title:
                    _ACTIVE_JOB["title"] = title
                if label:
                    _ACTIVE_JOB["item"] = label
            return

        # Release download line
        if not any(marker in low for marker in _NOISE_LINE_MARKERS):
            for pat in _RELEASE_DOWNLOAD_PATTERNS:
                m_rel = pat.search(cleaned)
                if m_rel:
                    label = _clean_release_label(m_rel.group(1))
                    if label:
                        artist, title = _split_artist_title(label)
                        _ACTIVE_JOB["status"] = "downloading"
                        if not is_batch:
                            if artist:
                                _ACTIVE_JOB["artist"] = artist
                            if title:
                                _ACTIVE_JOB["title"] = title
                            _ACTIVE_JOB["item"] = label
                    return

        # Scanning / checking progress line
        if any(marker in low for marker in _SCANNING_MARKERS):
            if _ACTIVE_JOB.get("status") != "downloading":
                _ACTIVE_JOB["status"] = "scanning"
            if not is_batch:
                _ACTIVE_JOB["item"] = cleaned[:180]
            return

        # Error marker line (only fatal/blocking errors; never transient network warnings)
        if any(marker in low for marker in _ARL_ERROR_MARKERS):
            _ACTIVE_JOB["error"] = cleaned[:240]
        elif (
            allow_error_override
            and any(marker in low for marker in _RUNTIME_ERROR_MARKERS)
            and not _is_transient_network_error(cleaned)
        ):
            _ACTIVE_JOB["error"] = cleaned[:240]


def update_deemon_activity_progress(
    status=None,
    artist=None,
    title=None,
    item=None,
    progress=None,
    downloaded_count=None,
    action=None,
    total_releases=None,
    completed_releases=None,
    total_tracks=None,
    error=_UNSET,
):
    """Update live _ACTIVE_JOB fields directly during multi-step missing-releases sync."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _ACTIVITY_LOCK:
        if not _ACTIVE_JOB.get("active"):
            return
        _ACTIVE_JOB["updated_at"] = now_iso
        if status in ("scanning", "downloading"):
            _ACTIVE_JOB["status"] = status
        if action is not None:
            _ACTIVE_JOB["action"] = str(action)
        if artist is not None:
            _ACTIVE_JOB["artist"] = str(artist)
        if title is not None:
            _ACTIVE_JOB["title"] = str(title)
        if item is not None:
            _ACTIVE_JOB["item"] = str(item)
        if total_releases is not None:
            _ACTIVE_JOB["total_releases"] = max(0, int(total_releases))
        if completed_releases is not None:
            _ACTIVE_JOB["completed_releases"] = max(0, int(completed_releases))
        if total_tracks is not None:
            _ACTIVE_JOB["total_tracks"] = max(0, int(total_tracks)) if int(total_tracks) > 0 else None
        if progress is not None:
            _ACTIVE_JOB["progress"] = max(0, min(100, int(progress)))
        elif int(_ACTIVE_JOB.get("total_releases") or 0) > 0 and completed_releases is not None:
            tot = int(_ACTIVE_JOB["total_releases"])
            done = int(_ACTIVE_JOB.get("completed_releases") or 0)
            _ACTIVE_JOB["progress"] = max(0, min(100, round((done / tot) * 100)))
        if downloaded_count is not None:
            _ACTIVE_JOB["downloaded_count"] = int(downloaded_count)
        if error is not _UNSET:
            _ACTIVE_JOB["error"] = str(error)[:240] if error else None


def find_missing_monitored_releases(cfg=None, lib_idx=None):
    """
    Sonarr/Radarr-style discography check across all monitored artists.
    For each monitored artist, strictly respects their selected release types
    ('album', 'ep', 'single' in monitored.json), fetches their deduplicated Deezer
    discography (identical to artist_page), compares against library_index.json,
    and returns the ordered list of missing releases to download.
    """
    from .deezer import deezer_get_artist, deduplicate_releases
    from .library_scanner import load_library_index, annotate_albums_with_library

    monitored_artists, _ = load_monitored()
    if not monitored_artists:
        return []

    artist_rt_map = load_monitored_release_types()
    if lib_idx is None:
        lib_idx = load_library_index()

    missing = []
    seen_album_ids = set()
    total_artists = len(monitored_artists)

    for idx, raw_aid in enumerate(monitored_artists, start=1):
        aid = str(raw_aid or "").strip()
        if not aid:
            continue

        allowed_types = set(normalize_release_types(artist_rt_map.get(aid)))
        update_deemon_activity_progress(
            status="scanning",
            artist="",
            title="",
            item=f"Analyse discographie ({idx}/{total_artists})…",
            progress=int(((idx - 1) / max(1, total_artists)) * 100),
        )

        try:
            meta, albums, _, _ = deezer_get_artist(aid)
        except Exception as e:
            print(f"[sync] Failed to fetch Deezer discography for artist {aid}: {e}")
            continue

        artist_name = ((meta or {}).get("name") or f"Artist {aid}").strip()
        all_releases = list(albums or [])
        annotate_albums_with_library(artist_name, all_releases, index=lib_idx, artist_id=aid)

        buckets = {
            "album": [
                r for r in all_releases
                if str(r.get("record_type") or "album").strip().lower() not in ("ep", "single")
            ],
            "ep": [
                r for r in all_releases
                if str(r.get("record_type") or "").strip().lower() == "ep"
            ],
            "single": [
                r for r in all_releases
                if str(r.get("record_type") or "").strip().lower() == "single"
            ],
        }

        for rtype in ("album", "ep", "single"):
            if rtype not in allowed_types:
                continue
            deduped = sorted(
                deduplicate_releases(buckets[rtype]),
                key=lambda r: (str(r.get("release_date") or ""), int(r.get("id") or 0)),
                reverse=True,
            )
            for rel in deduped:
                if rel.get("in_library"):
                    continue
                alb_id = str(rel.get("id") or "").strip()
                if not alb_id or alb_id in seen_album_ids:
                    continue
                seen_album_ids.add(alb_id)
                title = str(rel.get("title") or "").strip() or f"Album {alb_id}"
                cover_url = (
                    rel.get("cover_medium")
                    or rel.get("cover_big")
                    or rel.get("cover")
                    or rel.get("cover_xl")
                    or ""
                )
                try:
                    nb_tracks = int(rel.get("nb_tracks") or 0)
                except (TypeError, ValueError):
                    nb_tracks = 0
                missing.append({
                    "artist_id": aid,
                    "artist": artist_name,
                    "album_id": alb_id,
                    "title": title,
                    "record_type": rtype,
                    "release_date": str(rel.get("release_date") or ""),
                    "cover_url": str(cover_url).strip(),
                    "nb_tracks": nb_tracks,
                    "url": f"https://www.deezer.com/album/{alb_id}",
                })

    return missing


def finish_deemon_activity(
    status="idle",
    error=None,
    dl_info=None,
    action="deemon refresh",
    already_recorded_count=0,
    record_empty_scan=True,
):
    """Finalize the active Deemon job and persist real downloads/scans/errors into /data/downloads_history.json."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    final_status = "error" if status == "error" else "idle"
    action_str = str(action or "deemon refresh")

    history_entries = []
    downloaded_items_count = int(already_recorded_count or 0)
    if isinstance(dl_info, dict) and dl_info.get("has_downloads"):
        releases = dl_info.get("releases") or []
        if releases:
            downloaded_items_count += len(releases)
            for label in releases:
                artist, title = _split_artist_title(label)
                history_entries.append({
                    "timestamp": now_iso,
                    "artist": artist or "Deemon",
                    "title": title or label,
                    "status": "ok",
                    "error": "",
                    "action": action_str,
                })
        else:
            # Never create one row per track: collapse track-only downloads into one summary entry
            t_count = int(dl_info.get("track_count") or len(dl_info.get("tracks") or []))
            if t_count > 0:
                downloaded_items_count += 1
                history_entries.append({
                    "timestamp": now_iso,
                    "artist": "Deemon",
                    "title": f"{t_count} piste(s) téléchargée(s)",
                    "status": "ok",
                    "error": "",
                    "action": action_str,
                    "track_count": t_count,
                })

    if final_status == "error" and error:
        history_entries.append({
            "timestamp": now_iso,
            "artist": "Deemon",
            "title": action_str,
            "status": "error",
            "error": str(error)[:260],
            "action": action_str,
        })
    elif (
        record_empty_scan
        and final_status == "idle"
        and downloaded_items_count == 0
        and (action_str.startswith("deemon refresh") or action_str.startswith("sync"))
    ):
        # Record completed scan with 0 new releases as an informative entry
        history_entries.append({
            "timestamp": now_iso,
            "artist": "Deemon",
            "title": "Aucune nouvelle sortie trouvée",
            "status": "info",
            "error": "",
            "action": action_str,
        })

    if history_entries:
        append_downloads_history(history_entries)

    with _ACTIVITY_LOCK:
        _ACTIVE_JOB.update({
            "active": False,
            "status": final_status,
            "updated_at": now_iso,
            "last_completed_at": now_iso,
            "last_downloaded_count": downloaded_items_count,
            "last_action": action_str,
            "progress": None,
            "total_releases": 0,
            "completed_releases": 0,
            "total_tracks": None,
            "error": str(error)[:260] if (final_status == "error" and error) else None,
        })


def get_downloads_status(limit=_DOWNLOAD_HISTORY_MAX_ITEMS):
    """Return live active_job state and recent_downloads history."""
    recent = load_downloads_history(limit=limit)
    with _ACTIVITY_LOCK:
        active_snapshot = dict(_ACTIVE_JOB)
    if not active_snapshot.get("last_completed_at") and recent:
        latest = recent[0]
        if isinstance(latest, dict):
            active_snapshot["last_completed_at"] = latest.get("timestamp")
            active_snapshot["last_action"] = latest.get("action") or "deemon refresh"
            if latest.get("status") == "ok":
                ts = latest.get("timestamp")
                active_snapshot["last_downloaded_count"] = sum(
                    1 for item in recent if isinstance(item, dict) and item.get("timestamp") == ts and item.get("status") == "ok"
                )
            else:
                active_snapshot["last_downloaded_count"] = 0
    return {
        "active_job": active_snapshot,
        "recent_downloads": recent,
    }


_DEEMIX_SUCCESS_MARKERS = (
    "finished downloading",
    "all done!",
    "completed download of",
    "track downloaded.",
    "track tagged.",
)

_AUDIO_FILE_EXTENSIONS = (
    ".flac",
    ".mp3",
    ".m4a",
    ".mp4",
    ".ogg",
    ".opus",
    ".wav",
    ".aac",
    ".wma",
    ".alac",
)

_NO_AUDIO_DOWNLOADED_ERROR = (
    "Aucun fichier audio téléchargé (compte Free, ARL limité ou sortie indisponible)"
)


def _resolve_music_dir(cfg=None, music_dir=None):
    """Resolve the target music directory where deemix writes downloaded audio files."""
    from .constants import DEFAULT_MUSIC_DIR

    if music_dir and str(music_dir).strip():
        return str(music_dir).strip()

    deemix_cmd = ((cfg or {}).get("paths", {}).get("deemix_cmd") or "").strip()
    if deemix_cmd:
        try:
            import shlex
            parts = shlex.split(deemix_cmd)
            for idx, token in enumerate(parts):
                if token in ("-p", "--path") and idx + 1 < len(parts):
                    candidate = parts[idx + 1].strip()
                    if candidate:
                        return candidate
        except Exception:
            pass

    return (
        ((cfg or {}).get("upload", {}).get("music_library_path") or "").strip()
        or ((cfg or {}).get("youtube", {}).get("base_music_dir") or "").strip()
        or DEFAULT_MUSIC_DIR
    )


def _find_downloaded_audio_files(since_ts, cfg=None, music_dir=None, exclude_paths=None):
    """
    Scan the target music directory for real audio files (> 0 bytes) created or modified
    since since_ts, excluding any paths already accounted for in exclude_paths.
    Returns (file_count, total_bytes, new_paths_set).
    """
    if since_ts is None:
        return 0, 0, set()
    try:
        base_dir = _resolve_music_dir(cfg=cfg, music_dir=music_dir)
        if not base_dir or not os.path.isdir(base_dir):
            return 0, 0, set()

        cutoff = float(since_ts) - 0.5
        excluded = set(exclude_paths) if exclude_paths else set()
        found_paths = set()
        total_bytes = 0
        for root, dirs, files in os.walk(base_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fname in files:
                if fname.startswith("."):
                    continue
                if os.path.splitext(fname)[1].lower() not in _AUDIO_FILE_EXTENSIONS:
                    continue
                full = os.path.join(root, fname)
                try:
                    st = os.stat(full)
                    size = int(st.st_size or 0)
                    if size <= 0:
                        continue
                    if max(st.st_mtime, st.st_ctime) < cutoff:
                        continue
                    real = os.path.realpath(full)
                    if real in excluded or real in found_paths:
                        continue
                    found_paths.add(real)
                    total_bytes += size
                except OSError:
                    continue
        return len(found_paths), total_bytes, found_paths
    except Exception as e:
        print(f"[monitoring] _find_downloaded_audio_files error: {e}")
        return 0, 0, set()


def _is_deemix_download_successful(
    exit_code,
    combined_output="",
    dl_analysis=None,
    downloaded_files_count=None,
):
    """
    Determine whether a deemix download succeeded.
    Requires at least 1 real audio file written to disk when downloaded_files_count is provided,
    and always fails on ARL/account-limitation errors when no audio file was actually downloaded.
    """
    low = (combined_output or "").lower()
    has_success_marker = any(marker in low for marker in _DEEMIX_SUCCESS_MARKERS)
    is_arl_error = (dl_analysis or {}).get("error_type") == "arl" or bool(
        detect_deemon_arl_error(combined_output)
    )
    if downloaded_files_count is not None:
        if int(downloaded_files_count) <= 0:
            return False
        if is_arl_error:
            return False
        return True
    if is_arl_error:
        return False
    if exit_code == 0 or has_success_marker:
        return True
    return False


def _read_log_slice(log_path, start_offset=0):
    """Read only the bytes appended to deemon.log since start_offset."""
    if not log_path or not os.path.isfile(log_path):
        return ""
    try:
        size = os.path.getsize(log_path)
        offset = start_offset if 0 <= start_offset <= size else 0
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            f.seek(offset)
            return f.read()
    except OSError:
        return ""


def _clean_release_label(raw):
    """Normalize a parsed release/track label and drop empty or non-title artifacts."""
    label = _ANSI_ESCAPE_RE.sub("", str(raw or "")).strip()
    label = re.sub(r"\s*\[\d+%\]\s*$", "", label).strip()
    label = re.sub(r"\s*\(\d+/\d+\)\s*$", "", label).strip()
    label = label.strip(" .:-\t")
    low = label.lower()
    if not label or len(label) < 2:
        return ""
    if low in ("new releases", "releases", "tracks", "track", "album", "albums", "none", "0"):
        return ""
    if label.isdigit():
        return ""
    return label


def parse_deemon_refresh_downloads(stdout_text="", log_slice=""):
    """
    Parse deemon refresh stdout and the newly appended deemon.log slice to extract
    the real downloaded releases and tracks (avoiding false positives like
    'Checking for new releases...' or 'No new releases found').
    """
    releases = []
    seen_releases = set()
    tracks = []
    seen_tracks = set()

    combined_sources = (
        _ANSI_ESCAPE_RE.sub("", stdout_text or ""),
        _ANSI_ESCAPE_RE.sub("", log_slice or ""),
    )

    for source in combined_sources:
        for raw_line in source.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            low = line.lower()

            # 1. Track-level confirmations (most reliable signal from deemon/deemix)
            m_track = _TRACK_DOWNLOADED_LOG_RE.search(line) or _TRACK_DOWNLOADED_GENERIC_RE.search(line)
            if m_track:
                track_label = _clean_release_label(m_track.group(1))
                if track_label and track_label.lower() not in seen_tracks:
                    seen_tracks.add(track_label.lower())
                    tracks.append(track_label)
                continue

            if any(marker in low for marker in _NOISE_LINE_MARKERS):
                continue

            # 2. Release-level download lines
            for pat in _RELEASE_DOWNLOAD_PATTERNS:
                m_rel = pat.search(line)
                if m_rel:
                    rel_label = _clean_release_label(m_rel.group(1))
                    if rel_label and rel_label.lower() not in seen_releases:
                        seen_releases.add(rel_label.lower())
                        releases.append(rel_label)
                    break

    return {
        "releases": releases,
        "tracks": tracks,
        "release_count": len(releases),
        "track_count": len(tracks),
        "has_downloads": bool(releases or tracks),
    }


def format_download_size(num_bytes):
    """Format byte count into Mo (< 1 Go), Go (< 1 To), or To (>= 1 To) with 2 decimals."""
    try:
        val = float(num_bytes or 0)
    except (TypeError, ValueError):
        val = 0.0
    if val < 0:
        val = 0.0

    tb = 1024 ** 4
    gb = 1024 ** 3
    mb = 1024 ** 2

    if val >= tb:
        return f"{val / tb:.2f}".replace(".", ",") + " To"
    if val >= gb:
        return f"{val / gb:.2f}".replace(".", ",") + " Go"
    return f"{val / mb:.2f}".replace(".", ",") + " Mo"


def _format_int_fr(value):
    """Format an integer with French space thousand separators (e.g. 2 041)."""
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        n = 0
    return f"{n:,}".replace(",", " ")


def _measure_downloaded_audio_bytes(since_ts, cfg=None, music_dir=None):
    """
    Compute total size in bytes of audio files created/modified/moved under music_dir
    since since_ts (using max(mtime, ctime) so relocated files are always included).
    """
    if since_ts is None:
        return 0
    try:
        from .constants import DEFAULT_MUSIC_DIR
        from .metadata_rules import TAGGABLE_EXTENSIONS

        base_dir = (
            music_dir
            or ((cfg or {}).get("upload", {}).get("music_library_path") or "").strip()
            or DEFAULT_MUSIC_DIR
        )
        if not base_dir or not os.path.isdir(base_dir):
            return 0

        cutoff = float(since_ts) - 2.0
        total_bytes = 0
        seen = set()
        for root, dirs, files in os.walk(base_dir):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fname in files:
                if fname.startswith("."):
                    continue
                if os.path.splitext(fname)[1].lower() not in TAGGABLE_EXTENSIONS:
                    continue
                full = os.path.join(root, fname)
                try:
                    st = os.stat(full)
                    if max(st.st_mtime, st.st_ctime) < cutoff:
                        continue
                    real = os.path.realpath(full)
                    if real in seen:
                        continue
                    seen.add(real)
                    total_bytes += int(st.st_size or 0)
                except OSError:
                    continue
        return total_bytes
    except Exception as e:
        print(f"[monitoring] _measure_downloaded_audio_bytes error: {e}")
        return 0


def format_deemon_download_summary(dl_info, max_items=8):
    """
    Format a structured Markdown summary notification (Gotify / Discord / Webhook)
    with emojis, per-type release breakdown (Albums/EPs/Singles), total tracks,
    total downloaded size, preview list (max 8 items), and optional error count.
    """
    if not isinstance(dl_info, dict):
        return ""

    releases = dl_info.get("releases") or []
    tracks = dl_info.get("tracks") or []
    r_count = len(releases)
    t_count = int(dl_info.get("track_count") or len(tracks))
    total_bytes = int(dl_info.get("total_bytes") or 0)
    error_count = int(dl_info.get("error_count") or 0)
    type_counts = dl_info.get("type_counts") if isinstance(dl_info.get("type_counts"), dict) else None
    refresh_error = str(dl_info.get("refresh_error") or "").strip()

    if not dl_info.get("has_downloads") and r_count == 0 and t_count == 0 and error_count == 0 and not refresh_error:
        return ""

    blocks = []

    # Top metrics block
    metric_lines = []
    if r_count > 0:
        sortie_word = "sortie téléchargée" if r_count == 1 else "sorties téléchargées"
        metric_lines.append(f"✅ **{_format_int_fr(r_count)} {sortie_word}**")
        if type_counts and sum(int(type_counts.get(k) or 0) for k in ("album", "ep", "single")) > 0:
            metric_lines.append(f"• 💿 Albums : {_format_int_fr(type_counts.get('album', 0))}")
            metric_lines.append(f"• 📀 EPs : {_format_int_fr(type_counts.get('ep', 0))}")
            metric_lines.append(f"• 🎵 Singles : {_format_int_fr(type_counts.get('single', 0))}")
    if t_count > 0:
        piste_word = "piste" if t_count == 1 else "pistes"
        metric_lines.append(f"🎶 **{_format_int_fr(t_count)} {piste_word}** au total")
    if total_bytes > 0:
        metric_lines.append(f"💾 **{format_download_size(total_bytes)}** téléchargés")

    if metric_lines:
        blocks.append("  \n".join(metric_lines))

    # Release preview block (max 8 examples)
    if r_count > 0:
        preview_lines = ["📋 Aperçu :"]
        for name in releases[:max_items]:
            pretty_name = name.replace(" - ", " — ", 1) if " - " in name else name
            preview_lines.append(f"• {pretty_name}")
        if r_count > max_items:
            preview_lines.append(f"... et {_format_int_fr(r_count - max_items)} autre(s)")
        blocks.append("  \n".join(preview_lines))

    # Optional error footer
    footer_lines = []
    if error_count > 0:
        footer_lines.append(f"⚠️ {_format_int_fr(error_count)} sortie(s) en erreur")
    if refresh_error:
        footer_lines.append(f"⚠️ Refresh Deemon en échec : {refresh_error[:240]}")
    if footer_lines:
        blocks.append("  \n".join(footer_lines))

    return "\n\n".join(blocks)


_SANITIZE_FOLDER_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _sanitize_artist_folder(name):
    """Sanitize an artist name for safe use as a single directory component."""
    cleaned = _SANITIZE_FOLDER_RE.sub("", str(name or "")).strip().strip(".")
    return cleaned


def _relocate_release_to_monitored_artist(
    artist_name,
    artist_id=None,
    since_ts=None,
    source_artist_name="",
    cfg=None,
    music_dir=None,
):
    """
    Delegate to the unified relocate_downloaded_release helper in metadata_rules.
    Returns list of (src_dir, dst_dir) moves performed.
    """
    from .metadata_rules import relocate_downloaded_release

    res = relocate_downloaded_release(
        artist_name=artist_name,
        artist_id=artist_id,
        since_ts=since_ts,
        source_artist_name=source_artist_name,
        music_dir=music_dir,
        cfg=cfg,
    )
    return list((res or {}).get("moved") or [])


def run_deemon_refresh_job(cfg=None):
    """Execute 'deemon refresh' to check & download new/missing releases (serialized)."""
    from .config import (
        load_cfg,
        save_cfg,
        config_exists,
        sync_deemon_config,
        compute_deemon_record_types,
        ensure_writable_deemon_log_dir,
        log_deemon_config_debug,
    )

    with _REFRESH_LOCK:
        if _REFRESH_STATE["running"]:
            return False, "already_running"
        _REFRESH_STATE["running"] = True
        _REFRESH_STATE["started_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        _REFRESH_STATE["last_error"] = None
        _REFRESH_STATE["last_error_type"] = None

    start_ts = None
    downloaded_releases = []
    total_tracks_downloaded = 0
    type_counts = {"album": 0, "ep": 0, "single": 0}
    failed_releases_count = 0

    try:
        if cfg is None and config_exists():
            cfg = load_cfg()
        cfg = cfg or {}
        workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip() or DATA_DIR
        os.makedirs(workdir, exist_ok=True)

        # Sync deemon's /data/config.json with effective ARL, check_account_status & global record_type='all'
        # so per-artist record_type settings in deemon are respected.
        effective_arl, _ = sync_deemon_config(cfg, record_type_override="all")
        if not effective_arl:
            finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            err_msg = "ARL expiré ou manquant : configurez votre token ARL dans Paramètres > ARL ou montez /deemix-config/login.json."
            status_record = save_last_deemon_status({
                "status": "error",
                "error_type": "arl",
                "message": err_msg,
                "log_excerpt": err_msg,
                "exit_code": 1,
                "action": "deemon refresh",
                "timestamp": finished_at,
                "dismissed": False,
            })
            with _REFRESH_LOCK:
                _REFRESH_STATE["running"] = False
                _REFRESH_STATE["finished_at"] = finished_at
                _REFRESH_STATE["last_code"] = 1
                _REFRESH_STATE["last_error"] = err_msg
                _REFRESH_STATE["last_error_type"] = "arl"
            if config_exists():
                try:
                    latest_cfg = load_cfg()
                    cron_cfg = normalize_cron_config(latest_cfg.get("deemon_cron"))
                    cron_cfg["last_run"] = finished_at
                    cron_cfg["last_status"] = "error"
                    cron_cfg["last_error"] = err_msg
                    cron_cfg["last_error_type"] = "arl"
                    latest_cfg["deemon_cron"] = cron_cfg
                    save_cfg(latest_cfg)
                except Exception as e:
                    print(f"[cron] Failed to persist ARL error status: {e}")
            try:
                from .notifications import notify_deemon_failure
                notify_deemon_failure(status_record)
            except Exception as e:
                print(f"[cron] Notification dispatch warning: {e}")
            return False, "error"

        start_ts = datetime.now(timezone.utc).timestamp()
        all_out = []
        all_err = []
        code = 0
        analysis = None

        _, active_log_path = ensure_writable_deemon_log_dir()
        log_start_offset = (
            os.path.getsize(active_log_path)
            if active_log_path and os.path.isfile(active_log_path)
            else 0
        )
        run_env = _deemon_env(cfg=cfg)
        log_deemon_config_debug(run_env, action="sync missing releases")
        begin_deemon_activity("sync missing releases", initial_status="scanning")

        # Phase 1: Discover all missing monitored releases (strictly respecting per-artist types)
        missing_releases = find_missing_monitored_releases(cfg=cfg)
        downloaded_releases = []
        downloaded_labels_lower = set()
        total_tracks_downloaded = 0
        type_counts = {"album": 0, "ep": 0, "single": 0}
        failed_releases_count = 0
        arl_aborted = False
        refresh_out = ""

        # Phase 2: Download every missing release via deemix with live activity tracking
        total_missing = len(missing_releases)
        completed_releases = 0
        estimated_total_tracks = None
        batch_seen_audio_paths = set()
        if missing_releases:
            from .deemix import deemix_download
            known_track_counts = [int(r.get("nb_tracks") or 0) for r in missing_releases]
            if known_track_counts and all(c > 0 for c in known_track_counts):
                estimated_total_tracks = sum(known_track_counts)
            print(f"[sync] Found {total_missing} missing release(s) across monitored artists")
            update_deemon_activity_progress(
                status="downloading",
                progress=0,
                downloaded_count=0,
                total_releases=total_missing,
                completed_releases=0,
                total_tracks=estimated_total_tracks,
                action="sync missing releases",
            )
            for idx, rel in enumerate(missing_releases, start=1):
                rel_label = f"{rel['artist']} - {rel['title']}"
                pct = round((completed_releases / total_missing) * 100)
                update_deemon_activity_progress(
                    status="downloading",
                    artist=rel["artist"],
                    title=rel["title"],
                    item=f"{rel_label} ({idx}/{total_missing})",
                    progress=pct,
                    total_releases=total_missing,
                    completed_releases=completed_releases,
                    total_tracks=estimated_total_tracks,
                    error=None,
                )
                rel_start_ts = datetime.now(timezone.utc).timestamp()
                streamed_tracks = {"count": 0}

                def _on_rel_line(line):
                    update_deemon_activity_from_line(
                        line,
                        allow_progress_override=False,
                        allow_error_override=False,
                    )
                    low_ln = _ANSI_ESCAPE_RE.sub("", str(line or "")).lower()
                    if "track downloaded." in low_ln:
                        streamed_tracks["count"] += 1

                max_retries = len(_SYNC_RETRY_BACKOFFS)
                c_dl, o_dl, e_dl = 1, "", ""
                dl_analysis = {}
                combined_dl_output = ""
                dl_succeeded = False
                disk_audio_count = 0
                new_audio_paths = set()

                for attempt in range(max_retries + 1):
                    streamed_tracks["count"] = 0
                    c_dl, o_dl, e_dl = deemix_download(
                        rel["url"],
                        effective_arl,
                        cfg,
                        on_line=_on_rel_line,
                    )
                    dl_analysis = analyze_deemon_output(
                        c_dl,
                        stdout=o_dl,
                        stderr=e_dl,
                        action=f"download {rel_label}",
                    )
                    combined_dl_output = _ANSI_ESCAPE_RE.sub(
                        "",
                        "\n".join(part.strip() for part in (o_dl, e_dl) if part and part.strip()),
                    ).strip()
                    disk_audio_count, _, new_audio_paths = _find_downloaded_audio_files(
                        rel_start_ts,
                        cfg=cfg,
                        exclude_paths=batch_seen_audio_paths,
                    )
                    dl_succeeded = _is_deemix_download_successful(
                        c_dl,
                        combined_dl_output,
                        dl_analysis,
                        downloaded_files_count=disk_audio_count,
                    )
                    if dl_succeeded:
                        batch_seen_audio_paths.update(new_audio_paths)
                        break
                    if dl_analysis.get("error_type") == "arl":
                        break
                    if attempt < max_retries and _is_transient_network_error(combined_dl_output):
                        backoff = _SYNC_RETRY_BACKOFFS[attempt]
                        print(
                            f"[sync] Transient network error for {rel_label} "
                            f"(attempt {attempt + 1}/{max_retries + 1}), retrying in {backoff}s..."
                        )
                        update_deemon_activity_progress(
                            status="downloading",
                            artist=rel["artist"],
                            title=rel["title"],
                            item=f"{rel_label} ({idx}/{total_missing}) — nouvelle tentative {attempt + 2}/{max_retries + 1}…",
                            error=None,
                        )
                        time.sleep(backoff)
                        continue
                    break

                if o_dl:
                    all_out.append(o_dl)
                if e_dl:
                    all_err.append(e_dl)
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                final_rel_error = None
                if not dl_succeeded and dl_analysis.get("error_type") == "arl":
                    failed_releases_count += 1
                    err_detail = dl_analysis.get("message") or (
                        combined_dl_output[-600:] if combined_dl_output else "ARL error"
                    )
                    final_rel_error = dl_analysis.get("message") or err_detail
                    update_deemon_activity_progress(error=final_rel_error)
                    append_downloads_history([{
                        "timestamp": now_iso,
                        "artist": rel["artist"],
                        "artist_id": rel.get("artist_id") or "",
                        "title": rel["title"],
                        "cover_url": rel.get("cover_url") or "",
                        "status": "error",
                        "error": err_detail,
                        "action": "sync missing releases",
                    }])
                    analysis = dl_analysis
                    code = c_dl or 1
                    arl_aborted = True
                    break
                elif not dl_succeeded:
                    failed_releases_count += 1
                    if disk_audio_count <= 0 and (
                        c_dl == 0
                        or _is_deemix_download_successful(c_dl, combined_dl_output, dl_analysis)
                    ):
                        err_detail = _NO_AUDIO_DOWNLOADED_ERROR
                        final_rel_error = _NO_AUDIO_DOWNLOADED_ERROR
                    else:
                        err_detail = (
                            combined_dl_output[-600:]
                            if combined_dl_output
                            else (dl_analysis.get("message") or _NO_AUDIO_DOWNLOADED_ERROR)
                        )
                        final_rel_error = dl_analysis.get("message") or _NO_AUDIO_DOWNLOADED_ERROR
                    print(f"[sync] Download failed for {rel_label} (exit={c_dl}, files={disk_audio_count}): {err_detail}")
                    append_downloads_history([{
                        "timestamp": now_iso,
                        "artist": rel["artist"],
                        "artist_id": rel.get("artist_id") or "",
                        "title": rel["title"],
                        "cover_url": rel.get("cover_url") or "",
                        "status": "error",
                        "error": err_detail,
                        "action": "sync missing releases",
                    }])
                else:
                    rel_track_count = disk_audio_count or streamed_tracks["count"] or int(rel.get("nb_tracks") or 0)
                    total_tracks_downloaded += rel_track_count
                    rtype = str(rel.get("record_type") or "album").strip().lower()
                    if rtype not in type_counts:
                        rtype = "album"
                    type_counts[rtype] += 1
                    title_display = (
                        f"{rel['title']} ({rel_track_count} pistes)"
                        if rel_track_count > 0
                        else rel["title"]
                    )
                    downloaded_releases.append(rel_label)
                    downloaded_labels_lower.add(rel_label.lower())
                    append_downloads_history([{
                        "timestamp": now_iso,
                        "artist": rel["artist"],
                        "artist_id": rel.get("artist_id") or "",
                        "title": title_display,
                        "cover_url": rel.get("cover_url") or "",
                        "status": "ok",
                        "error": "",
                        "action": "sync missing releases",
                        "track_count": rel_track_count,
                    }])
                    try:
                        from .metadata_rules import apply_rules_after_download
                        apply_rules_after_download(
                            artist_name=rel["artist"],
                            artist_id=rel["artist_id"],
                            since_ts=rel_start_ts,
                            cfg=cfg,
                        )
                    except Exception as e:
                        print(f"[sync] apply_rules_after_download warning ({rel_label}): {e}")
                    try:
                        from .library_scanner import rescan_artist_folder
                        rescan_artist_folder(
                            rel["artist"],
                            artist_id=rel["artist_id"],
                            cfg=cfg,
                        )
                    except Exception as e:
                        print(f"[sync] rescan_artist_folder warning ({rel_label}): {e}")

                completed_releases += 1
                update_deemon_activity_progress(
                    item=f"{rel_label} ({idx}/{total_missing})",
                    progress=round((completed_releases / total_missing) * 100),
                    completed_releases=completed_releases,
                    total_releases=total_missing,
                    downloaded_count=total_tracks_downloaded,
                    error=None if dl_succeeded else final_rel_error,
                )

        # Phase 3: Run deemon refresh afterward to keep Deemon DB aligned (unless ARL already failed)
        if not arl_aborted:
            update_deemon_activity_progress(
                status="scanning",
                artist="",
                title="",
                item="Synchronisation de la base Deemon (deemon refresh)…",
                action="deemon refresh",
                progress=100 if total_missing > 0 else None,
                completed_releases=completed_releases,
                total_releases=total_missing,
                downloaded_count=total_tracks_downloaded,
                error=None,
            )
            log_deemon_config_debug(run_env, action="deemon refresh")
            refresh_log_offset = (
                os.path.getsize(active_log_path)
                if active_log_path and os.path.isfile(active_log_path)
                else log_start_offset
            )
            c, o, e_out = run_cmd(
                "deemon refresh",
                env=run_env,
                live_echo=True,
                cwd=workdir,
                on_line=update_deemon_activity_from_line,
            )
            refresh_out = o or ""
            if o:
                all_out.append(o)
            if e_out:
                all_err.append(e_out)
            refresh_analysis = analyze_deemon_output(c, stdout=o, stderr=e_out, action="deemon refresh")
            if analysis is None or refresh_analysis.get("status") == "error":
                analysis = refresh_analysis
                code = c
        else:
            refresh_log_offset = log_start_offset

        out = "\n".join(all_out)
        err = "\n".join(all_err)
        if analysis is None:
            analysis = analyze_deemon_output(code, stdout=out, stderr=err, action="deemon refresh")
        status = analysis["status"]
        error_type = analysis["error_type"]
        error_msg = analysis["message"] if status in ("error", "warning") else None
        effective_ok = status != "error"
        finished_at = analysis["timestamp"]

        save_last_deemon_status(analysis)

        if effective_ok:
            try:
                from .metadata_rules import apply_rules_after_download
                apply_rules_after_download(since_ts=start_ts, relocate=False, cfg=cfg)
            except Exception as e:
                print(f"[cron] apply_rules_after_download warning: {e}")

        if downloaded_releases:
            try:
                from .library_scanner import rescan_artist_folder
                rescanned_artists = set()
                for rel in missing_releases:
                    key = (rel.get("artist_id") or "", rel.get("artist") or "")
                    if key in rescanned_artists:
                        continue
                    rescanned_artists.add(key)
                    rescan_artist_folder(rel.get("artist") or "", artist_id=rel.get("artist_id"), cfg=cfg)
            except Exception as e:
                print(f"[sync] Post-batch artist rescan warning: {e}")

        try:
            refresh_monitors_cache(cfg)
        except Exception as e:
            print(f"[cron] refresh_monitors_cache warning: {e}")

        with _REFRESH_LOCK:
            _REFRESH_STATE["running"] = False
            _REFRESH_STATE["finished_at"] = finished_at
            _REFRESH_STATE["last_code"] = code if effective_ok else (code or 1)
            _REFRESH_STATE["last_error"] = error_msg
            _REFRESH_STATE["last_error_type"] = error_type

        if config_exists():
            try:
                latest_cfg = load_cfg()
                cron_cfg = normalize_cron_config(latest_cfg.get("deemon_cron"))
                cron_cfg["last_run"] = finished_at
                cron_cfg["last_status"] = status
                cron_cfg["last_error"] = error_msg
                cron_cfg["last_error_type"] = error_type
                latest_cfg["deemon_cron"] = cron_cfg
                save_cfg(latest_cfg)
            except Exception as e:
                print(f"[cron] Failed to persist last_run status: {e}")

        # Parse ONLY additional releases downloaded by Phase 3 (deemon refresh),
        # never re-parsing Phase 2 deemix outputs or logging per-track rows.
        log_slice = _read_log_slice(active_log_path, refresh_log_offset)
        refresh_dl_info = parse_deemon_refresh_downloads(stdout_text=refresh_out, log_slice=log_slice)
        extra_releases = [
            r for r in (refresh_dl_info.get("releases") or [])
            if r.lower() not in downloaded_labels_lower
        ]
        extra_dl_info = {
            "releases": extra_releases,
            "tracks": [],
            "release_count": len(extra_releases),
            "track_count": 0,
            "has_downloads": bool(extra_releases),
        }
        finish_deemon_activity(
            status="idle" if effective_ok else "error",
            error=error_msg if not effective_ok else None,
            dl_info=extra_dl_info if extra_dl_info["has_downloads"] else None,
            action="sync missing releases",
            already_recorded_count=len(downloaded_releases),
            record_empty_scan=True,
        )

        # Combine Phase 2 + Phase 3 release-level downloads for a single Gotify notification
        combined_releases = list(downloaded_releases) + extra_releases
        combined_track_count = total_tracks_downloaded + len(refresh_dl_info.get("tracks") or [])
        total_bytes_downloaded = (
            _measure_downloaded_audio_bytes(start_ts, cfg=cfg)
            if (combined_releases or combined_track_count > 0)
            else 0
        )
        combined_dl_info = {
            "releases": combined_releases,
            "tracks": [],
            "release_count": len(combined_releases),
            "track_count": combined_track_count,
            "type_counts": type_counts,
            "total_bytes": total_bytes_downloaded,
            "error_count": failed_releases_count,
            "refresh_error": (error_msg or "erreur inconnue").strip() if not effective_ok else "",
            "has_downloads": bool(combined_releases),
        }

        # Notify on cron updates or failures (non-blocking, silent on errors)
        try:
            from .notifications import notify_event, notify_deemon_failure
            if effective_ok:
                if combined_dl_info["has_downloads"] or failed_releases_count > 0:
                    summary = format_deemon_download_summary(combined_dl_info)
                    if summary:
                        notify_event("cron_updates", "Deemarr — Synchro terminée", summary)
                else:
                    print("[cron] No new releases downloaded; skipping notification dispatch.")
            elif combined_dl_info["has_downloads"]:
                summary = format_deemon_download_summary(combined_dl_info)
                if summary:
                    notify_event("cron_updates", "Deemarr — Synchro terminée", summary)
            else:
                notify_deemon_failure(analysis)
        except Exception as e:
            print(f"[cron] Notification dispatch warning: {e}")

        return effective_ok, status
    except Exception as e:
        finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        finish_deemon_activity(status="error", error=str(e)[:260], action="deemon refresh")
        exc_status = save_last_deemon_status({
            "status": "error",
            "error_type": "runtime",
            "message": str(e)[:260],
            "log_excerpt": str(e)[:500],
            "exit_code": 1,
            "action": "deemon refresh",
            "timestamp": finished_at,
            "dismissed": False,
        })
        with _REFRESH_LOCK:
            _REFRESH_STATE["running"] = False
            _REFRESH_STATE["finished_at"] = finished_at
            _REFRESH_STATE["last_code"] = 1
            _REFRESH_STATE["last_error"] = str(e)
            _REFRESH_STATE["last_error_type"] = "runtime"
        try:
            from .notifications import notify_event, notify_deemon_failure
            if downloaded_releases:
                total_bytes_downloaded = _measure_downloaded_audio_bytes(start_ts, cfg=cfg)
                summary = format_deemon_download_summary({
                    "releases": list(downloaded_releases),
                    "tracks": [],
                    "release_count": len(downloaded_releases),
                    "track_count": total_tracks_downloaded,
                    "type_counts": type_counts,
                    "total_bytes": total_bytes_downloaded,
                    "error_count": failed_releases_count,
                    "refresh_error": str(e)[:240],
                    "has_downloads": True,
                })
                if summary:
                    notify_event("cron_updates", "Deemarr — Synchro terminée", summary)
            else:
                notify_deemon_failure(exc_status)
        except Exception:
            pass
        print(f"[cron] run_deemon_refresh_job exception: {e}")
        return False, str(e)


def start_deemon_refresh_async():
    """Start a manual 'deemon refresh' in a background daemon thread."""
    with _REFRESH_LOCK:
        if _REFRESH_STATE["running"]:
            return False
    t = threading.Thread(target=run_deemon_refresh_job, name="deemon-manual-refresh", daemon=True)
    t.start()
    return True


def apply_deemon_cron_schedule(scheduler, cfg):
    """Register or remove the persistent Deemon cron job on APScheduler."""
    cron_cfg = normalize_cron_config((cfg or {}).get("deemon_cron"))
    try:
        if scheduler.get_job(DEEMON_CRON_JOB_ID) is not None:
            scheduler.remove_job(DEEMON_CRON_JOB_ID)
    except Exception:
        pass

    if not cron_cfg["enabled"]:
        print("[scheduler] Deemon cron job disabled")
        return cron_cfg

    ok, err = validate_cron_expression(cron_cfg["expression"])
    if not ok:
        print(f"[scheduler] Invalid Deemon cron expression '{cron_cfg['expression']}': {err}")
        return cron_cfg

    try:
        from apscheduler.triggers.cron import CronTrigger
        trigger = CronTrigger.from_crontab(cron_cfg["expression"])
        scheduler.add_job(
            run_deemon_refresh_job,
            trigger=trigger,
            id=DEEMON_CRON_JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        print(f"[scheduler] Scheduled Deemon cron job: '{cron_cfg['expression']}' (preset={cron_cfg['preset']})")
    except Exception as e:
        print(f"[scheduler] Failed to schedule Deemon cron job: {e}")
    return cron_cfg


def get_cron_status(scheduler, cfg):
    """Return live Deemon cron config, next scheduled run time, and running state."""
    cron_cfg = normalize_cron_config((cfg or {}).get("deemon_cron"))
    next_run = None
    if cron_cfg["enabled"] and scheduler is not None:
        try:
            job = scheduler.get_job(DEEMON_CRON_JOB_ID)
            if job is not None and getattr(job, "next_run_time", None):
                next_run = job.next_run_time.isoformat()
        except Exception:
            next_run = None

    with _REFRESH_LOCK:
        running = bool(_REFRESH_STATE["running"])
        last_error = _REFRESH_STATE["last_error"] if _REFRESH_STATE["finished_at"] else cron_cfg.get("last_error")
        last_error_type = (
            _REFRESH_STATE["last_error_type"]
            if _REFRESH_STATE["finished_at"]
            else cron_cfg.get("last_error_type")
        )

    return {
        "enabled": cron_cfg["enabled"],
        "preset": cron_cfg["preset"],
        "expression": cron_cfg["expression"],
        "next_run": next_run,
        "last_run": cron_cfg.get("last_run"),
        "last_status": cron_cfg.get("last_status"),
        "running": running,
        "last_error": last_error,
        "last_error_type": last_error_type,
    }


def _read_monitored_raw():
    """Read raw monitored.json dict safely."""
    if os.path.exists(MONITORED_PATH):
        try:
            with open(MONITORED_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def load_monitored():
    """Load monitored items from JSON file."""
    data = _read_monitored_raw()
    return data.get("artists", []), data.get("playlists", [])


def load_monitored_release_types():
    """Load per-artist release types map {artist_id: ['album', 'ep', 'single']} from monitored.json."""
    data = _read_monitored_raw()
    raw_map = data.get("artist_release_types")
    if not isinstance(raw_map, dict):
        return {}
    cleaned = {}
    for k, v in raw_map.items():
        sid = str(k or "").strip()
        if sid:
            cleaned[sid] = normalize_release_types(v)
    return cleaned


def get_artist_release_types(artist_id):
    """Return normalized release types list for a specific artist (defaults to all 3)."""
    sid = str(artist_id or "").strip()
    if not sid:
        return list(DEFAULT_RELEASE_TYPES)
    rt_map = load_monitored_release_types()
    return list(rt_map.get(sid, DEFAULT_RELEASE_TYPES))


def save_monitored(artists, playlists, artist_release_types=None):
    """Save monitored items to JSON file atomically, preserving per-artist release_types."""
    with _MONITORED_LOCK:
        try:
            os.makedirs(os.path.dirname(MONITORED_PATH), exist_ok=True)
            if artist_release_types is None:
                existing = _read_monitored_raw()
                rt_map = existing.get("artist_release_types") if isinstance(existing.get("artist_release_types"), dict) else {}
            else:
                rt_map = {
                    str(k): normalize_release_types(v)
                    for k, v in artist_release_types.items()
                    if str(k or "").strip()
                }
            data = {
                "artists": list(artists),
                "playlists": list(playlists),
                "artist_release_types": rt_map,
                "last_updated": datetime.now().isoformat(),
            }
            tmp_path = f"{MONITORED_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, MONITORED_PATH)
        except Exception as e:
            print(f"[monitoring] Failed to save {MONITORED_PATH}: {e}")


def set_artist_release_types(artist_id, release_types):
    """Persist release_types for a single monitored artist in monitored.json."""
    sid = str(artist_id or "").strip()
    if not sid:
        return list(DEFAULT_RELEASE_TYPES)
    norm = normalize_release_types(release_types)
    with _MONITORED_LOCK:
        try:
            os.makedirs(os.path.dirname(MONITORED_PATH), exist_ok=True)
            data = _read_monitored_raw()
            artists = list(data.get("artists") or [])
            playlists = list(data.get("playlists") or [])
            rt_map = data.get("artist_release_types") if isinstance(data.get("artist_release_types"), dict) else {}
            rt_map[sid] = norm
            payload = {
                "artists": artists,
                "playlists": playlists,
                "artist_release_types": rt_map,
                "last_updated": datetime.now().isoformat(),
            }
            tmp_path = f"{MONITORED_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            os.replace(tmp_path, MONITORED_PATH)
        except Exception as e:
            print(f"[monitoring] Failed to save release types for artist {sid}: {e}")
    return norm


def remove_artist_release_types(artist_id):
    """Remove persisted release_types entry when an artist is unmonitored."""
    sid = str(artist_id or "").strip()
    if not sid:
        return
    with _MONITORED_LOCK:
        try:
            data = _read_monitored_raw()
            rt_map = data.get("artist_release_types")
            if not isinstance(rt_map, dict) or sid not in rt_map:
                return
            rt_map.pop(sid, None)
            data["artist_release_types"] = rt_map
            data["last_updated"] = datetime.now().isoformat()
            tmp_path = f"{MONITORED_PATH}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, MONITORED_PATH)
        except Exception as e:
            print(f"[monitoring] Failed to remove release types for artist {sid}: {e}")


def get_monitored_sets():
    """Return monitored artists and playlists as sets."""
    artists, playlists = load_monitored()
    return set(artists), set(playlists)


_PLAYLIST_NAME_CACHE = {}


def _extract_playlist_id(raw):
    text = str(raw or "").strip()
    if not text:
        return ""
    m = re.search(r"/playlist/(\d+)", text)
    if m:
        return m.group(1)
    m2 = re.search(r"(\d+)", text)
    return m2.group(1) if m2 else text


def _read_deemon_db_playlists(cfg=None):
    """
    Read monitored playlists directly from Deemon's SQLite database (deemon.db) if present.
    Returns dict {playlist_id: playlist_title_or_empty}.
    """
    import sqlite3

    found = {}
    workdir = ((cfg or {}).get("paths", {}).get("deemon_workdir") or "").strip()
    candidates = []
    for base in (workdir, DATA_DIR):
        if base:
            p = os.path.join(base, "deemon.db")
            if p not in candidates:
                candidates.append(p)

    for db_path in candidates:
        if not os.path.isfile(db_path):
            continue
        conn = None
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            cur = conn.cursor()
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND lower(name)='playlists'")
            row = cur.fetchone()
            if not row:
                continue
            table_name = row[0]
            cur.execute(f"PRAGMA table_info({table_name})")
            cols = [c[1] for c in cur.fetchall()]
            if not cols:
                continue
            cols_low = {c.lower(): c for c in cols}
            id_col = cols_low.get("id") or cols_low.get("playlist_id") or cols_low.get("url")
            title_col = cols_low.get("title") or cols_low.get("name")
            if not id_col:
                continue
            if title_col:
                cur.execute(f"SELECT {id_col}, {title_col} FROM {table_name}")
                for r in cur.fetchall():
                    pid = _extract_playlist_id(r[0])
                    if pid:
                        found[pid] = str(r[1] or "").strip()
            else:
                cur.execute(f"SELECT {id_col} FROM {table_name}")
                for r in cur.fetchall():
                    pid = _extract_playlist_id(r[0])
                    if pid:
                        found.setdefault(pid, "")
            break
        except Exception as e:
            print(f"[monitoring] Could not read playlists from {db_path}: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return found


def get_monitored_playlists_details(cfg=None):
    """
    Return the list of followed playlists from Deemon DB / monitored.json / MONITOR_CACHE
    with id, name (resolved from deemon.db or Deezer API with lightweight cache), and Deezer URL.
    """
    db_playlists = _read_deemon_db_playlists(cfg=cfg)
    _, json_playlists = load_monitored()

    ordered_ids = []
    seen = set()
    for raw in list(db_playlists.keys()) + list(json_playlists or []) + list(MONITOR_CACHE.get("playlists") or []):
        pid = _extract_playlist_id(raw)
        if pid and pid not in seen:
            seen.add(pid)
            ordered_ids.append(pid)

    results = []
    for pid in ordered_ids:
        name = (db_playlists.get(pid) or _PLAYLIST_NAME_CACHE.get(pid) or "").strip()
        if not name and pid.isdigit():
            try:
                from .deezer import deezer_get
                meta = deezer_get(f"/playlist/{pid}", timeout=4) or {}
                fetched_title = str(meta.get("title") or "").strip()
                if fetched_title:
                    name = fetched_title
                    _PLAYLIST_NAME_CACHE[pid] = fetched_title
            except Exception:
                pass
        results.append({
            "id": pid,
            "name": name or f"Playlist #{pid}",
            "url": f"https://www.deezer.com/playlist/{pid}",
        })

    results.sort(key=lambda item: (item["name"].lower(), item["id"]))
    return results


def run_deemon_show(kind: str, cfg):
    """Run 'deemon show' command to get monitored items"""
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    
    try:
        cmd = "deemon show artists" if kind == "artists" else "deemon show playlists"
        code, out, err = run_cmd(cmd, live_echo=False, cwd=workdir if workdir else None)
        if code != 0:
            print(f"[run_deemon_show] Command failed with code {code}")
            print(f"[run_deemon_show] stdout: {out}")
            print(f"[run_deemon_show] stderr: {err}")
            return set()
        items = set()
        for line in (out or "").splitlines():
            line = line.strip()
            if not line: 
                continue
            if kind == "artists":
                items.add(line)
            else:
                import re
                m = re.search(r"([A-Za-z0-9]+)$", line)
                items.add(m.group(1) if m else line)
        return items
    except Exception as e:
        print(f"[run_deemon_show] Exception: {e}")
        return set()


def refresh_monitors_cache(cfg):
    """Refresh MONITOR_CACHE using Deemon with proper working directory."""
    try:
        workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
        if not workdir:
            workdir = DATA_DIR
            os.makedirs(workdir, exist_ok=True)
            
        print(f"[refresh_monitors_cache] Using workdir: {workdir}")
        
        export_file = os.path.join(workdir, "MonitoredArtist.txt")
        
        artists_ids = set()
        cmd = f"deemon show artists --export MonitoredArtist.txt --filter id"
        print(f"[refresh_monitors_cache] Running: {cmd}")
        code, out, err = run_cmd(cmd, live_echo=False, cwd=workdir)
        
        print(f"[refresh_monitors_cache] Export command result: code={code}")
        if out:
            print(f"[refresh_monitors_cache] stdout: {out[:1000]}")
        if err:
            print(f"[refresh_monitors_cache] stderr: {err[:1000]}")
        
        if code == 0 and os.path.exists(export_file):
            print(f"[refresh_monitors_cache] Reading export file: {export_file}")
            try:
                with open(export_file, "r", encoding="utf-8") as f:
                    for i, line in enumerate(f):
                        line = (line or "").strip()
                        if i == 0 and line.lower() == "id":
                            continue
                        if line and line.isdigit():
                            artists_ids.add(line)
                            print(f"[refresh_monitors_cache] Found artist ID: {line}")
            except Exception as e:
                print(f"[refresh_monitors_cache] Error reading export file: {e}")

        if not artists_ids:
            print("[refresh_monitors_cache] Export was empty, trying fallback")
            artists_ids = run_deemon_show("artists", cfg) or set()

        playlists_cli = run_deemon_show("playlists", cfg) or set()

        print(f"[refresh_monitors_cache] Found {len(artists_ids)} artists, {len(playlists_cli)} playlists")

        MONITOR_CACHE["artists"] = set(artists_ids)
        MONITOR_CACHE["playlists"] = set(playlists_cli)
        
        save_monitored(artists_ids, playlists_cli)
        
        return MONITOR_CACHE
    except Exception as e:
        print(f"[refresh_monitors_cache] error: {e}")
        return MONITOR_CACHE


def refresh_monitors_job():
    """Scheduled job to refresh monitor cache"""
    from .config import load_cfg, config_exists
    
    try:
        if not config_exists():
            return
        cfg = load_cfg()
        refresh_monitors_cache(cfg)
        print(f"[monitors] artists={len(MONITOR_CACHE['artists'])} playlists={len(MONITOR_CACHE['playlists'])}")
    except Exception as e:
        print(f"[monitors] refresh error: {e}")


def initialize_monitor_cache():
    """Initialize monitor cache on startup"""
    try:
        artists, playlists = load_monitored()
        MONITOR_CACHE["artists"] = set(artists)
        MONITOR_CACHE["playlists"] = set(playlists)
        print(f"[startup] Loaded {len(MONITOR_CACHE['artists'])} monitored artists from file")
    except Exception as e:
        print(f"[startup] Failed to load monitored items: {e}")