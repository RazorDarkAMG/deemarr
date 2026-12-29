"""
Artist and playlist monitoring management for Deemon Remote application.
"""
import os
import json
import threading
from datetime import datetime, timezone
from .constants import MONITORED_PATH, DATA_DIR
from .deemix import run_cmd

# Module-level monitor cache
MONITOR_CACHE = {"artists": set(), "playlists": set()}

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

_ARL_ERROR_MARKERS = (
    "arl expired",
    "invalid arl",
    "arl is invalid",
    "deezer account only allows low quality",
    "check_account_status",
    "arl not set",
    "no arl",
    "missing arl",
    "arl required",
    "failed to login",
    "unable to login",
)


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


def run_deemon_refresh_job(cfg=None):
    """Execute 'deemon refresh' to check & download new/missing releases (serialized)."""
    from .config import load_cfg, save_cfg, config_exists, sync_deemon_config

    with _REFRESH_LOCK:
        if _REFRESH_STATE["running"]:
            return False, "already_running"
        _REFRESH_STATE["running"] = True
        _REFRESH_STATE["started_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        _REFRESH_STATE["last_error"] = None
        _REFRESH_STATE["last_error_type"] = None

    try:
        if cfg is None and config_exists():
            cfg = load_cfg()
        cfg = cfg or {}
        workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip() or DATA_DIR
        os.makedirs(workdir, exist_ok=True)

        # Ensure deemon's /data/config.json has the effective ARL and check_account_status synced
        effective_arl, _ = sync_deemon_config(cfg)
        if not effective_arl:
            finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            err_msg = "Deezer ARL missing. Configure your ARL in Settings > ARL or mount /deemix-config/login.json."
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
            return False, "error"

        start_ts = datetime.now(timezone.utc).timestamp()
        code, out, err = run_cmd("deemon refresh", live_echo=True, cwd=workdir)
        combined_output = "\n".join(part for part in (err, out) if part)
        arl_error = detect_deemon_arl_error(combined_output)

        if arl_error:
            status = "error"
            error_type = "arl"
            error_msg = arl_error
            effective_ok = False
        elif code != 0:
            status = "error"
            error_type = "error"
            error_msg = (err or out or f"exit {code}").strip()[-300:]
            effective_ok = False
        else:
            status = "ok"
            error_type = None
            error_msg = None
            effective_ok = True

        finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        if effective_ok:
            try:
                from .metadata_rules import apply_rules_after_download
                apply_rules_after_download(since_ts=start_ts, cfg=cfg)
            except Exception as e:
                print(f"[cron] apply_rules_after_download warning: {e}")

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

        # Notify on cron updates or failures (non-blocking, silent on errors)
        try:
            from .notifications import notify_event
            if effective_ok:
                output_text = out or ""
                dl_count = output_text.lower().count("track downloaded")
                has_new = dl_count > 0 or any(
                    kw in output_text.lower()
                    for kw in ("new release", "downloading ", "downloaded:")
                )
                if has_new:
                    summary = (
                        f"Deemon auto-monitoring downloaded {dl_count} track(s)."
                        if dl_count > 0
                        else "Deemon auto-monitoring detected and downloaded new releases."
                    )
                    notify_event("cron_updates", "Deemarr — New Releases", summary)
            else:
                err_snippet = (error_msg or err or out or f"exit {code}").strip()[-200:]
                title = (
                    "Deemarr — Deezer ARL Error"
                    if error_type == "arl"
                    else "Deemarr — Auto-monitoring failed"
                )
                notify_event(
                    "import_failed",
                    title,
                    f"Deemon refresh failed: {err_snippet}",
                )
        except Exception as e:
            print(f"[cron] Notification dispatch warning: {e}")

        return effective_ok, status
    except Exception as e:
        finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with _REFRESH_LOCK:
            _REFRESH_STATE["running"] = False
            _REFRESH_STATE["finished_at"] = finished_at
            _REFRESH_STATE["last_code"] = 1
            _REFRESH_STATE["last_error"] = str(e)
            _REFRESH_STATE["last_error_type"] = "error"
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


def load_monitored():
    """Load monitored items from JSON file."""
    if os.path.exists(MONITORED_PATH):
        try:
            with open(MONITORED_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("artists", []), data.get("playlists", [])
        except Exception:
            pass
    return [], []


def save_monitored(artists, playlists):
    """Save monitored items to JSON file."""
    try:
        os.makedirs(os.path.dirname(MONITORED_PATH), exist_ok=True)
        data = {
            "artists": list(artists),
            "playlists": list(playlists),
            "last_updated": datetime.now().isoformat()
        }
        with open(MONITORED_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def get_monitored_sets():
    """Return monitored artists and playlists as sets."""
    artists, playlists = load_monitored()
    return set(artists), set(playlists)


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