
from flask import Blueprint, jsonify, current_app
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, date, timezone
import os, json, requests

future_bp = Blueprint("future_api", __name__)

def _data_dir():
    return os.environ.get("DATA_DIR", "/data")

def _cfg_path(): return os.path.join(_data_dir(), "config.json")
def _future_cache(): return os.path.join(_data_dir(), "future.json")

DEEZE_API = "https://api.deezer.com"
_scheduler = None

def _load_cfg():
    try:
        with open(_cfg_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _save_future(items):
    os.makedirs(_data_dir(), exist_ok=True)
    with open(_future_cache(), "w", encoding="utf-8") as f:
        json.dump({"items": items, "last_update": datetime.now(timezone.utc).isoformat()}, f, indent=2)

def _load_future():
    p = _future_cache()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"items": [], "last_update": None}

def _deezer_get(path, **params):
    r = requests.get(DEEZE_API + path, params=params or None, timeout=12)
    r.raise_for_status()
    return r.json()

def _load_monitors():
    # monitors.json is produced by your /api/monitors integration
    p = os.path.join(_data_dir(), "monitors.json")
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"artists": [], "playlists": [], "albums": []}
    return {"artists": [], "playlists": [], "albums": []}

def _compute_future():
    today = date.today().isoformat()
    mons = _load_monitors()
    artist_ids = mons.get("artists", [])
    items = []
    for aid in artist_ids:
        try:
            albs = _deezer_get(f"/artist/{aid}/albums", limit=50).get("data", [])
        except Exception:
            continue
        for a in albs[:50]:
            rel = (a.get("release_date") or "").strip()
            if rel and rel >= today:
                items.append({
                    "album_id": str(a.get("id")),
                    "title": a.get("title"),
                    "artist": a.get("artist", {}).get("name"),
                    "artist_id": str(a.get("artist", {}).get("id") or aid),
                    "cover": a.get("cover_medium") or a.get("cover") or a.get("cover_small"),
                    "release_date": rel,
                    "link": a.get("link"),
                    "type": a.get("record_type", "album"),
                })
    items.sort(key=lambda x: x.get("release_date") or "9999-12-31")
    return items

def _refresh_job():
    try:
        items = _compute_future()
        _save_future(items)
        print(f"[future] cached {len(items)} upcoming releases")
    except Exception as e:
        print("[future] refresh error:", e)

def _ensure_scheduler():
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler()
        _scheduler.start()
        _scheduler.add_job(_refresh_job, 'date', run_date=datetime.now(timezone.utc))
    cfg = _load_cfg()
    for j in list(_scheduler.get_jobs()):
        if j.id.startswith("future-interval"):
            _scheduler.remove_job(j.id)
    if cfg.get("auto_check"):
        hours = int(cfg.get("check_frequency", 24))
        _scheduler.add_job(_refresh_job, 'interval', hours=hours, id="future-interval-hrs", replace_existing=True)

@future_bp.before_app_first_request
def _boot():
    try:
        _ensure_scheduler()
    except Exception as e:
        print("[future] boot error:", e)

@future_bp.route("/api/future_releases", methods=["GET"])
def api_future_releases():
    data = _load_future()
    if not data.get("items"):
        try:
            items = _compute_future()
            _save_future(items)
            data = {"items": items, "last_update": datetime.now(timezone.utc).isoformat()}
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 500
    return jsonify({"ok": True, "items": data.get("items", []), "last_update": data.get("last_update")})

@future_bp.route("/api/future_releases/refresh", methods=["POST"])
def api_future_releases_refresh():
    try:
        items = _compute_future()
        _save_future(items)
        return jsonify({"ok": True, "count": len(items)})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
