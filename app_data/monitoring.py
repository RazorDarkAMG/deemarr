"""
Artist and playlist monitoring management for Deemon Remote application.
"""
import os
import json
from datetime import datetime
from .constants import MONITORED_PATH, DATA_DIR
from .deemix import run_cmd

# Module-level monitor cache
MONITOR_CACHE = {"artists": set(), "playlists": set()}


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
        cmd = "deemon show artists" if kind == "artists" else "deemon show playlist"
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

        playlists_cli = run_deemon_show("playlist", cfg) or set()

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