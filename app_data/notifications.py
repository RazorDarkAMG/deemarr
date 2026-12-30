"""
Modular notification dispatcher for Deemarr (Gotify, Discord, Generic Webhook).

Configuration is persisted in /data/notifications.json (or $DATA_DIR/notifications.json).
All outbound HTTP calls use a short timeout=(3, 5) and silent exception handling so
an unreachable notification endpoint never blocks or breaks an import.
"""
import copy
import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .constants import NOTIFICATIONS_PATH

try:
    import requests as _requests
except ImportError:
    _requests = None

HTTP_TIMEOUT = (3, 5)  # (connect_timeout, read_timeout) in seconds
DEFAULT_UID = 1000
DEFAULT_GID = 100

VALID_EVENTS = ("import_complete", "import_failed", "cron_updates")

_CONFIG_LOCK = threading.Lock()


def get_default_notifications_config():
    """Return default notifications configuration with no hardcoded secrets."""
    return {
        "events": {
            "import_complete": True,
            "import_failed": True,
            "cron_updates": True,
        },
        "gotify": {
            "enabled": False,
            "url": "",
            "token": "",
            "priority": 5,
        },
        "discord": {
            "enabled": False,
            "webhook_url": "",
        },
        "webhook": {
            "enabled": False,
            "url": "",
        },
    }


def _clamp_priority(value, default=5):
    try:
        p = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(10, p))


def normalize_notifications_config(raw):
    """Normalize and validate notifications configuration dict."""
    cfg = get_default_notifications_config()
    if not isinstance(raw, dict):
        return cfg

    raw_events = raw.get("events")
    if isinstance(raw_events, dict):
        for ev in VALID_EVENTS:
            if ev in raw_events:
                cfg["events"][ev] = bool(raw_events[ev])

    raw_gotify = raw.get("gotify")
    if isinstance(raw_gotify, dict):
        cfg["gotify"]["enabled"] = bool(raw_gotify.get("enabled"))
        cfg["gotify"]["url"] = str(raw_gotify.get("url") or "").strip().rstrip("/")
        cfg["gotify"]["token"] = str(raw_gotify.get("token") or "").strip()
        cfg["gotify"]["priority"] = _clamp_priority(raw_gotify.get("priority", 5))

    raw_discord = raw.get("discord")
    if isinstance(raw_discord, dict):
        cfg["discord"]["enabled"] = bool(raw_discord.get("enabled"))
        cfg["discord"]["webhook_url"] = str(raw_discord.get("webhook_url") or "").strip()

    raw_webhook = raw.get("webhook")
    if isinstance(raw_webhook, dict):
        cfg["webhook"]["enabled"] = bool(raw_webhook.get("enabled"))
        cfg["webhook"]["url"] = str(raw_webhook.get("url") or "").strip()

    return cfg


def load_notifications_config(path=None):
    """Load notifications configuration from disk, falling back to safe defaults."""
    target = path or NOTIFICATIONS_PATH
    with _CONFIG_LOCK:
        if not os.path.exists(target):
            return get_default_notifications_config()
        try:
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            return normalize_notifications_config(data)
        except Exception as e:
            print(f"[notifications] Failed to load {target}: {e}")
            return get_default_notifications_config()


def save_notifications_config(raw_cfg, path=None):
    """Persist notifications configuration atomically with restrictive permissions."""
    target = path or NOTIFICATIONS_PATH
    normalized = normalize_notifications_config(raw_cfg)
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)

    tmp_path = f"{target}.tmp"
    with _CONFIG_LOCK:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(normalized, f, indent=2)
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            try:
                os.chown(tmp_path, DEFAULT_UID, DEFAULT_GID)
            except OSError:
                pass
        os.replace(tmp_path, target)

    return normalized


def _post_json(url, payload, headers=None, timeout=HTTP_TIMEOUT):
    """POST JSON payload with short timeout; returns (ok, status_code, error_msg)."""
    req_headers = {"Content-Type": "application/json", "User-Agent": "Deemarr-Notifications/1.0"}
    if headers:
        req_headers.update(headers)

    if _requests is not None:
        try:
            resp = _requests.post(url, json=payload, headers=req_headers, timeout=timeout)
            if 200 <= resp.status_code < 300:
                return True, resp.status_code, ""
            snippet = (resp.text or resp.reason or "").strip()[:200]
            return False, resp.status_code, snippet or f"HTTP {resp.status_code}"
        except _requests.exceptions.Timeout:
            return False, 0, "Connection timed out"
        except _requests.exceptions.RequestException as e:
            return False, 0, str(e)[:200]

    # Fallback using stdlib urllib when requests is unavailable
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    read_timeout = timeout[1] if isinstance(timeout, tuple) else timeout
    try:
        with urllib.request.urlopen(req, timeout=read_timeout) as resp:
            code = getattr(resp, "status", 200)
            return 200 <= code < 300, code, ""
    except urllib.error.HTTPError as e:
        return False, e.code, (str(e.reason) or f"HTTP {e.code}")[:200]
    except Exception as e:
        return False, 0, str(e)[:200]


def _send_gotify(gotify_cfg, title, message):
    url = (gotify_cfg.get("url") or "").strip().rstrip("/")
    token = (gotify_cfg.get("token") or "").strip()
    if not url or not token:
        return False, 0, "Missing Gotify server URL or application token"
    endpoint = f"{url}/message"
    payload = {
        "title": title,
        "message": message,
        "priority": _clamp_priority(gotify_cfg.get("priority", 5)),
        "extras": {
            "client::display": {
                "contentType": "text/markdown",
            }
        },
    }
    return _post_json(endpoint, payload, headers={"X-Gotify-Key": token})


def _send_discord(discord_cfg, title, message, event, timestamp_iso):
    webhook_url = (discord_cfg.get("webhook_url") or "").strip()
    if not webhook_url:
        return False, 0, "Missing Discord webhook URL"
    color_map = {
        "import_complete": 0x10B981,  # green
        "import_failed": 0xEF4444,    # red
        "cron_updates": 0x3B82F6,     # blue
        "test": 0x8B5CF6,             # purple
    }
    payload = {
        "username": "Deemarr",
        "embeds": [
            {
                "title": title,
                "description": message,
                "color": color_map.get(event, 0xDC2626),
                "timestamp": timestamp_iso,
                "footer": {"text": f"Deemarr • {event}"},
            }
        ],
    }
    return _post_json(webhook_url, payload)


def _send_generic_webhook(webhook_cfg, title, message, event, timestamp_iso):
    url = (webhook_cfg.get("url") or "").strip()
    if not url:
        return False, 0, "Missing Webhook URL"
    payload = {
        "app": "Deemarr",
        "title": title,
        "message": message,
        "event": event,
        "timestamp": timestamp_iso,
    }
    return _post_json(url, payload)


def _dispatch_to_providers(cfg, event, title, message):
    """Send notification to all enabled providers and collect per-provider results."""
    timestamp_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    results = []

    if cfg.get("gotify", {}).get("enabled"):
        try:
            ok, status_code, err = _send_gotify(cfg["gotify"], title, message)
        except Exception as e:
            ok, status_code, err = False, 0, str(e)[:200]
        results.append({
            "service": "gotify",
            "ok": ok,
            "status_code": status_code,
            "error": err,
        })

    if cfg.get("discord", {}).get("enabled"):
        try:
            ok, status_code, err = _send_discord(cfg["discord"], title, message, event, timestamp_iso)
        except Exception as e:
            ok, status_code, err = False, 0, str(e)[:200]
        results.append({
            "service": "discord",
            "ok": ok,
            "status_code": status_code,
            "error": err,
        })

    if cfg.get("webhook", {}).get("enabled"):
        try:
            ok, status_code, err = _send_generic_webhook(cfg["webhook"], title, message, event, timestamp_iso)
        except Exception as e:
            ok, status_code, err = False, 0, str(e)[:200]
        results.append({
            "service": "webhook",
            "ok": ok,
            "status_code": status_code,
            "error": err,
        })

    return results


def has_any_provider_enabled(cfg):
    """Return True if at least one notification provider is enabled."""
    if not isinstance(cfg, dict):
        return False
    return bool(
        cfg.get("gotify", {}).get("enabled")
        or cfg.get("discord", {}).get("enabled")
        or cfg.get("webhook", {}).get("enabled")
    )


def notify_event(event, title, message, async_send=True, path=None):
    """
    Trigger a notification for a given event if enabled in configuration.
    Never raises exceptions and never blocks imports when async_send=True.
    """
    try:
        cfg = load_notifications_config(path=path)
        if not has_any_provider_enabled(cfg):
            return []
        if event in VALID_EVENTS and not cfg.get("events", {}).get(event, False):
            return []

        cfg_copy = copy.deepcopy(cfg)

        def _worker():
            try:
                results = _dispatch_to_providers(cfg_copy, event, title, message)
                for r in results:
                    if not r["ok"]:
                        print(f"[notifications] {r['service']} failed ({r['status_code']}): {r['error']}")
            except Exception as exc:
                print(f"[notifications] Dispatch error: {exc}")

        if async_send:
            t = threading.Thread(target=_worker, name=f"notify-{event}", daemon=True)
            t.start()
            return []

        return _dispatch_to_providers(cfg_copy, event, title, message)
    except Exception as e:
        print(f"[notifications] notify_event error: {e}")
        return []


def send_test_notification(override_cfg=None, path=None):
    """
    Send an immediate test notification from Deemarr.
    Returns (all_ok, results, error_message).
    """
    cfg = normalize_notifications_config(override_cfg) if override_cfg else load_notifications_config(path=path)
    if not has_any_provider_enabled(cfg):
        return False, [], "No notification service is enabled"

    title = "Deemarr — Test Notification"
    message = "Notifications are properly configured and working on your Deemarr instance."
    results = _dispatch_to_providers(cfg, "test", title, message)
    all_ok = bool(results) and all(r["ok"] for r in results)
    error_msg = ""
    if not all_ok:
        failed = [f"{r['service']} ({r['status_code'] or 'err'}: {r['error']})" for r in results if not r["ok"]]
        error_msg = "; ".join(failed)
    return all_ok, results, error_msg


def notify_deemon_failure(status_dict, async_send=True, path=None):
    """
    Dispatch an 'import_failed' notification (Gotify / Discord / Webhook) with a
    clear summary of a Deemon scan/download failure if failure notifications are enabled.
    """
    if not isinstance(status_dict, dict):
        return []
    error_type = status_dict.get("error_type")
    raw_msg = (status_dict.get("message") or "").strip()
    excerpt = (status_dict.get("log_excerpt") or "").strip()

    if error_type == "arl":
        title = "Deemarr — Échec du scan Deemon (ARL)"
        arl_prefix = "ARL expiré ou qualité limitée"
        if raw_msg and raw_msg.lower().startswith(arl_prefix.lower()):
            summary = f"Échec du scan Deemon : {raw_msg[:260]}"
        elif raw_msg:
            summary = f"Échec du scan Deemon : {arl_prefix}\n{raw_msg[:260]}"
        else:
            summary = f"Échec du scan Deemon : {arl_prefix}"
    elif error_type == "cli":
        title = "Deemarr — Échec du scan Deemon (CLI)"
        summary = f"Échec du scan Deemon : {raw_msg[:260] or 'erreur de commande CLI'}"
    else:
        title = "Deemarr — Échec du scan Deemon"
        summary = f"Échec du scan Deemon : {raw_msg[:260] or 'erreur inconnue'}"

    if excerpt and excerpt not in summary:
        summary = f"{summary}\n\nExtrait :\n{excerpt[:300]}"

    return notify_event("import_failed", title, summary, async_send=async_send, path=path)
