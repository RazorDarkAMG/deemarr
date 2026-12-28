
import subprocess, re, time
from flask import Blueprint, jsonify

bp_future_cli = Blueprint("future_cli", __name__)

_cache = {"ts": 0, "items": []}

def _run_cli():
    # Executes: deemon show releases --future
    # Make sure 'deemon' is in PATH for the server process.
    return subprocess.run(
        ["deemon", "show", "releases", "--future"],
        capture_output=True, text=True, check=True
    )

@bp_future_cli.route("/api/future_releases_cli")
def future_releases_cli():
    now = time.time()
    if now - _cache["ts"] < 60 and _cache["items"]:
        return jsonify({"ok": True, "items": _cache["items"], "source": "cache"})
    try:
        proc = _run_cli()
        items = []
        # Expected "Artist - Album (YYYY-MM-DD)" but tolerate missing date
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line: 
                continue
            m = re.match(r"^(.*?)\s*-\s*(.*?)\s*(?:\((\d{4}-\d{2}-\d{2})\))?$", line)
            if m:
                items.append({
                    "artist": m.group(1).strip(),
                    "album":  m.group(2).strip(),
                    "release_date": (m.group(3) or "").strip()
                })
        _cache["ts"] = now
        _cache["items"] = items
        return jsonify({"ok": True, "items": items, "source": "cli"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
