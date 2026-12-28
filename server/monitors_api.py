# server/monitors_api.py
from flask import Blueprint, jsonify, current_app
import subprocess, os, json

monitors_bp = Blueprint("monitors_api", __name__)

def _run(args):
    try:
        res = subprocess.run(args, capture_output=True, text=True, check=False)
        return res.returncode, (res.stdout or "").strip(), (res.stderr or "").strip()
    except Exception as e:
        return 1, "", str(e)

def _extract_ids(stdout: str):
    # CSV one-value-per-line because we use --csv --filter id -H
    ids = []
    for line in stdout.splitlines():
        v = line.strip().strip(",")
        if v:
            ids.append(v)
    return sorted(set(ids), key=lambda x: int(x) if x.isdigit() else x)

def _app_data_dir():
    p = os.environ.get("DATA_DIR", "/data")
    os.makedirs(p, exist_ok=True)
    return p

def _cache_path():
    return os.path.join(_app_data_dir(), "monitors.json")

def _read_cache():
    p = _cache_path()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None

def _write_cache(data):
    with open(_cache_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def _deemon_bin():
    # Set in app.py like: app.config["DEEMON_BIN"] = r"N:\Software\Deemon\deemon.exe"
    return getattr(current_app, "config", {}).get("DEEMON_BIN", "deemon")

def _fetch_all():
    exe = _deemon_bin()

    # Monitored ARTISTS → IDs
    a_rc, a_out, a_err = _run([exe, "show", "artists", "--csv", "--filter", "id", "-H"])
    if a_rc != 0:
        raise RuntimeError(f"deemon show artists failed: {a_err or a_out}")

    # Monitored PLAYLISTS → IDs
    p_rc, p_out, p_err = _run([exe, "show", "playlists", "--csv", "--filter", "id", "-H"])
    if p_rc != 0:
        raise RuntimeError(f"deemon show playlists failed: {p_err or p_out}")

    artists = _extract_ids(a_out)
    playlists = _extract_ids(p_out)

    # Albums aren’t monitored by deemon; keep an empty list for backward compatibility
    return {"artists": artists, "playlists": playlists, "albums": []}

@monitors_bp.route("/api/monitors", methods=["GET"])
def get_monitors():
    cached = _read_cache()
    if cached:
        return jsonify({"ok": True, "data": cached, "source": "cache"})
    try:
        data = _fetch_all()
        _write_cache(data)
        return jsonify({"ok": True, "data": data, "source": "cli"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@monitors_bp.route("/api/monitors/refresh", methods=["POST"])
def refresh_monitors():
    try:
        data = _fetch_all()
        _write_cache(data)
        return jsonify({"ok": True, "data": data, "counts": {k: len(v) for k, v in data.items()}})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
