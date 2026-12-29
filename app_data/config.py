"""
Configuration management for Deemon Remote application.
"""
import os
import json
import base64
import hashlib
import secrets
from datetime import datetime
from cryptography.fernet import Fernet, InvalidToken
from werkzeug.security import generate_password_hash
from .constants import (
    CONFIG_PATH,
    DATA_DIR,
    DEEMON_CONFIG_DIR,
    DEEMON_XDG_HOME,
    DEEMON_LOG_DIR,
    DEEMON_LOG_PATH,
    SECRET_KEY_PATH,
    ENCRYPTED_ARL_PATH,
    DEEMIX_CONFIG_PATH,
    DEFAULT_MUSIC_DIR,
    DEFAULT_TEMP_DIR,
    DEFAULT_UPLOADS_DIR,
)

_PLACEHOLDER_SECRETS = {"", "dev-secret-change-me", "change-me-in-production"}
_LAST_LOG_FALLBACK_WARN = None


def _is_dir_writable(dir_path, log_filename="deemon.log"):
    """Return True if dir_path exists and is genuinely writable (including deemon.log if present)."""
    if not dir_path or not os.path.isdir(dir_path):
        return False
    if not os.access(dir_path, os.W_OK | os.X_OK):
        return False
    log_file = os.path.join(dir_path, log_filename)
    if os.path.exists(log_file):
        if not os.access(log_file, os.W_OK):
            return False
        try:
            with open(log_file, "a", encoding="utf-8"):
                pass
            return True
        except OSError:
            return False
    probe = os.path.join(dir_path, f".deemarr_write_probe_{os.getpid()}")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        os.unlink(probe)
        return True
    except OSError:
        try:
            if os.path.exists(probe):
                os.unlink(probe)
        except OSError:
            pass
        return False


def ensure_writable_deemon_log_dir():
    """
    Ensure the log directory used by deemon (<DEEMON_CONFIG_DIR>/logs -> /logs or fallback)
    is genuinely writable by the current UID/GID.
    If DEEMON_LOG_DIR (/logs) is not writable (e.g. root-owned host volume with user: 1000:100),
    automatically fall back to a real directory at <DEEMON_CONFIG_DIR>/logs (/data/logs/deemon.log)
    or /tmp/deemon-logs/deemon.log (/tmp/deemon.log) as a last resort, logging a clear warning.
    Returns (writable_log_dir, writable_log_path).
    """
    global _LAST_LOG_FALLBACK_WARN
    data_logs_path = os.path.join(DEEMON_CONFIG_DIR, "logs")

    # 1. Primary: configured DEEMON_LOG_DIR (/logs)
    try:
        os.makedirs(DEEMON_LOG_DIR, exist_ok=True)
    except OSError:
        pass
    if _is_dir_writable(DEEMON_LOG_DIR):
        _ensure_symlink(data_logs_path, DEEMON_LOG_DIR)
        _LAST_LOG_FALLBACK_WARN = None
        return DEEMON_LOG_DIR, os.path.join(DEEMON_LOG_DIR, "deemon.log")

    # Primary /logs is not writable — prepare fallback candidates
    uid = os.getuid() if hasattr(os, "getuid") else "?"
    gid = os.getgid() if hasattr(os, "getgid") else "?"

    # 2. Fallback 1: real directory inside DEEMON_CONFIG_DIR (/data/logs/deemon.log)
    try:
        if os.path.islink(data_logs_path):
            os.unlink(data_logs_path)
        os.makedirs(data_logs_path, exist_ok=True)
    except OSError:
        pass
    if _is_dir_writable(data_logs_path):
        fallback_log = os.path.join(data_logs_path, "deemon.log")
        warn_key = (DEEMON_LOG_DIR, fallback_log)
        if _LAST_LOG_FALLBACK_WARN != warn_key:
            print(
                f"[deemon-logs] WARNING: '{DEEMON_LOG_DIR}' is not writable by current user "
                f"(uid={uid}, gid={gid}). Falling back to '{fallback_log}'."
            )
            _LAST_LOG_FALLBACK_WARN = warn_key
        return data_logs_path, fallback_log

    # 3. Fallback 2 (last resort): /tmp/deemon-logs/deemon.log or /tmp/deemon.log
    tmp_logs_dir = "/tmp/deemon-logs"
    try:
        os.makedirs(tmp_logs_dir, exist_ok=True)
    except OSError:
        pass
    if _is_dir_writable(tmp_logs_dir):
        _ensure_symlink(data_logs_path, tmp_logs_dir)
        fallback_log = os.path.join(tmp_logs_dir, "deemon.log")
        warn_key = (DEEMON_LOG_DIR, fallback_log)
        if _LAST_LOG_FALLBACK_WARN != warn_key:
            print(
                f"[deemon-logs] WARNING: '{DEEMON_LOG_DIR}' and '{data_logs_path}' are not writable "
                f"(uid={uid}, gid={gid}). Falling back to '{fallback_log}'."
            )
            _LAST_LOG_FALLBACK_WARN = warn_key
        return tmp_logs_dir, fallback_log

    fallback_log = "/tmp/deemon.log"
    warn_key = (DEEMON_LOG_DIR, fallback_log)
    if _LAST_LOG_FALLBACK_WARN != warn_key:
        print(
            f"[deemon-logs] WARNING: '{DEEMON_LOG_DIR}' and '{data_logs_path}' are not writable "
            f"(uid={uid}, gid={gid}). Falling back to '{fallback_log}'."
        )
        _LAST_LOG_FALLBACK_WARN = warn_key
    return "/tmp", fallback_log


def _ensure_symlink(link_path, target_path):
    """Create or repair a symlink link_path -> target_path without destroying non-empty real dirs."""
    if os.path.abspath(link_path) == os.path.abspath(target_path):
        return
    try:
        parent = os.path.dirname(link_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if os.path.islink(link_path):
            if os.readlink(link_path) != target_path:
                os.unlink(link_path)
                os.symlink(target_path, link_path)
        elif not os.path.exists(link_path):
            os.symlink(target_path, link_path)
        elif os.path.isdir(link_path) and not os.listdir(link_path):
            os.rmdir(link_path)
            os.symlink(target_path, link_path)
    except OSError:
        pass


def ensure_deemon_paths():
    """
    Ensure Deemon data, temp, uploads, XDG, and logs directories exist,
    link /data/.xdg/deemon -> /data (and /app/.xdg/deemon -> /data if writable),
    and link /data/logs -> /logs.
    """
    for directory in (
        DATA_DIR,
        DEFAULT_TEMP_DIR,
        DEFAULT_UPLOADS_DIR,
        DEEMON_CONFIG_DIR,
        DEEMON_XDG_HOME,
        DEEMON_LOG_DIR,
    ):
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError:
            pass

    # Link <DATA_DIR>/.xdg/deemon -> DEEMON_CONFIG_DIR (/data) so XDG_CONFIG_HOME=/data/.xdg
    # always resolves deemon's config.json & deemon.db directly inside the persistent /data volume.
    _ensure_symlink(os.path.join(DEEMON_XDG_HOME, "deemon"), DEEMON_CONFIG_DIR)

    # Keep /app/.xdg/deemon aligned with DEEMON_CONFIG_DIR when /app/.xdg exists
    if os.path.isdir("/app/.xdg"):
        _ensure_symlink("/app/.xdg/deemon", DEEMON_CONFIG_DIR)

    # Ensure <DEEMON_CONFIG_DIR>/logs points to a genuinely writable log dir (/logs, /data/logs, or /tmp)
    _, effective_log_path = ensure_writable_deemon_log_dir()

    return DEEMON_CONFIG_DIR, effective_log_path


def get_deemon_xdg_config_home():
    """
    Return the XDG_CONFIG_HOME directory to pass to deemon CLI so that
    $XDG_CONFIG_HOME/deemon/config.json resolves to /data/config.json
    and deemon state is persisted in /data.
    """
    ensure_deemon_paths()
    data_xdg_deemon = os.path.join(DEEMON_XDG_HOME, "deemon")
    if os.path.exists(data_xdg_deemon) and os.path.realpath(data_xdg_deemon) == os.path.realpath(DEEMON_CONFIG_DIR):
        return DEEMON_XDG_HOME
    if os.path.isdir("/app/.xdg") and os.path.exists("/app/.xdg/deemon"):
        return "/app/.xdg"
    return (os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")).strip()


def get_effective_deemon_config_path(env=None):
    """Return (xdg_config_path, real_path) of the config.json file deemon will read."""
    source_env = env if env is not None else os.environ
    xdg_home = (source_env.get("XDG_CONFIG_HOME") or "").strip() or get_deemon_xdg_config_home()
    cfg_path = os.path.join(xdg_home, "deemon", "config.json")
    return cfg_path, os.path.realpath(cfg_path)


def log_deemon_config_debug(run_env=None, action="deemon refresh"):
    """
    Log a safe debug line before running deemon indicating the exact config.json path
    read by deemon and the effective check_account_status value (never logs ARL in cleartext).
    """
    cfg_path, real_path = get_effective_deemon_config_path(run_env)
    check_status = None
    arl_present = False
    exists = os.path.exists(real_path)
    if exists:
        try:
            with open(real_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                deemix_block = data.get("deemix")
                if isinstance(deemix_block, dict):
                    check_status = deemix_block.get("check_account_status")
                    arl_present = bool((deemix_block.get("arl") or data.get("arl") or "").strip())
                else:
                    arl_present = bool((data.get("arl") or "").strip())
        except Exception as e:
            print(f"[deemon-debug] Failed to read {cfg_path} ({real_path}): {e}")
    _, effective_log_path = ensure_writable_deemon_log_dir()
    xdg_val = (run_env or os.environ).get("XDG_CONFIG_HOME", "")
    print(
        f"[deemon-debug] Pre-{action}: XDG_CONFIG_HOME={xdg_val}, "
        f"config_path={cfg_path} (realpath={real_path}, exists={exists}), "
        f"check_account_status={check_status}, arl_configured={arl_present}, "
        f"log_path={effective_log_path}"
    )
    return cfg_path, real_path, check_status


def get_or_create_secret_key():
    """Return APP_SECRET_KEY from env, or auto-generate and persist in /data/.secret_key (0600)."""
    env_key = (os.environ.get("APP_SECRET_KEY") or "").strip()
    if env_key and env_key not in _PLACEHOLDER_SECRETS:
        return env_key

    try:
        if os.path.exists(SECRET_KEY_PATH):
            with open(SECRET_KEY_PATH, "r", encoding="utf-8") as f:
                stored = f.read().strip()
            if stored:
                return stored
        os.makedirs(os.path.dirname(SECRET_KEY_PATH), exist_ok=True)
        generated = secrets.token_urlsafe(32)
        fd = os.open(SECRET_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(generated + "\n")
        try:
            os.chmod(SECRET_KEY_PATH, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return secrets.token_urlsafe(32)


def _get_fernet():
    secret = get_or_create_secret_key()
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_arl(arl):
    """Encrypt Deezer ARL token and persist encrypted copy in /data/.deezer_arl.enc (0600)."""
    value = (arl or "").strip()
    if not value:
        return ""
    if value.startswith("enc:"):
        token = value
    else:
        token = "enc:" + _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")

    try:
        os.makedirs(os.path.dirname(ENCRYPTED_ARL_PATH), exist_ok=True)
        fd = os.open(ENCRYPTED_ARL_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        try:
            os.chmod(ENCRYPTED_ARL_PATH, 0o600)
        except OSError:
            pass
    except OSError:
        pass

    return token


def decrypt_arl(value):
    """Decrypt Deezer ARL token from config or /data/.deezer_arl.enc."""
    raw = (value or "").strip()
    if not raw and os.path.exists(ENCRYPTED_ARL_PATH):
        try:
            with open(ENCRYPTED_ARL_PATH, "r", encoding="utf-8") as f:
                raw = f.read().strip()
        except OSError:
            raw = ""
    if not raw:
        return ""
    if raw.startswith("enc:"):
        try:
            return _get_fernet().decrypt(raw[4:].encode("utf-8")).decode("utf-8")
        except (InvalidToken, ValueError):
            return ""
    return raw


def mask_arl(arl):
    """Return a log-safe masked fingerprint of an ARL token (never reveals the full secret)."""
    val = str(arl or "").strip()
    if not val:
        return "<empty>"
    digest = hashlib.sha256(val.encode("utf-8")).hexdigest()[:8]
    if len(val) > 14:
        return f"{val[:6]}...{val[-6:]} (sha256:{digest})"
    return f"*** (sha256:{digest})"


def read_deemix_login_arl(config_path=None):
    """Read Deezer ARL in read-only mode from Deemix login.json (never raises)."""
    raw_path = (config_path or os.environ.get("DEEMIX_CONFIG_PATH") or DEEMIX_CONFIG_PATH or "/deemix-config").strip()
    candidates = [raw_path] if raw_path.endswith(".json") else [os.path.join(raw_path, "login.json"), raw_path]
    for path in candidates:
        try:
            if not path or not os.path.isfile(path):
                continue
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                arl = str(data.get("arl") or "").strip()
                if arl:
                    return arl
        except Exception:
            continue
    return ""


def resolve_deezer_arl(cfg=None):
    """
    Resolve Deezer ARL in priority order:
      1. DEEZER_ARL environment variable
      2. Manual UI setting in config.json (Settings > Integrations)
      3. Read-only /deemix-config/login.json (or DEEMIX_CONFIG_PATH)
    Returns (arl, source) where source is 'env' | 'ui' | 'deemix_login_json' | 'none'.
    """
    env_arl = (os.environ.get("DEEZER_ARL") or "").strip()
    if env_arl:
        return env_arl, "env"

    if cfg is None and config_exists():
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
    ui_arl = decrypt_arl((cfg or {}).get("deezer_arl") or "")
    if ui_arl:
        return ui_arl, "ui"

    file_arl = read_deemix_login_arl()
    if file_arl:
        return file_arl, "deemix_login_json"

    return "", "none"


def get_effective_deezer_arl(cfg=None):
    """Return resolved Deezer ARL string using standard priority order."""
    arl, _ = resolve_deezer_arl(cfg)
    return arl


def normalize_monitoring_releases(raw):
    """Normalize auto-download release type preferences (album, ep, single)."""
    defaults = {"album": True, "ep": True, "single": True}
    if not isinstance(raw, dict):
        return defaults
    result = {
        "album": bool(raw.get("album", True)),
        "ep": bool(raw.get("ep", True)),
        "single": bool(raw.get("single", True)),
    }
    if not any(result.values()):
        result["album"] = True
    return result


def compute_deemon_record_types(raw):
    """Return list of deemon record_type values ('all' or subset of ['album', 'ep', 'single'])."""
    prefs = normalize_monitoring_releases(raw)
    selected = [k for k in ("album", "ep", "single") if prefs.get(k)]
    if len(selected) == 3:
        return ["all"]
    return selected or ["album"]


_DEEMIX_BITRATE_TO_DEEMON = {
    "9": "FLAC",
    "flac": "FLAC",
    "3": "320",
    "320": "320",
    "mp3_320": "320",
    "1": "128",
    "128": "128",
    "mp3_128": "128",
}

_DEEMIX_BITRATE_TO_CLI = {
    "9": "flac",
    "flac": "flac",
    "3": "320",
    "320": "320",
    "mp3_320": "320",
    "1": "128",
    "128": "128",
    "mp3_128": "128",
}


def get_deemix_configured_bitrate(xdg_home=None):
    """
    Read maxBitrate from the synced Deemix config.json (or mounted /deemix-config/config.json).
    Returns (cli_bitrate, deemon_bitrate) e.g. ('flac', 'FLAC') or ('', '') if unset.
    """
    candidates = []
    target_xdg = (xdg_home or "").strip() or get_deemon_xdg_config_home()
    if target_xdg:
        candidates.append(os.path.join(target_xdg, "deemix", "config.json"))
    mounted = _resolve_mounted_deemix_config_path()
    if mounted:
        candidates.append(mounted)
    for path in candidates:
        if not path or not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("maxBitrate") is not None:
                raw = str(data.get("maxBitrate")).strip().lower()
                cli_br = _DEEMIX_BITRATE_TO_CLI.get(raw, "")
                deemon_br = _DEEMIX_BITRATE_TO_DEEMON.get(raw, "")
                if cli_br or deemon_br:
                    return cli_br, deemon_br
        except Exception:
            continue
    return "", ""


def _build_deemon_global_block(cfg, record_type_override=None):
    """Build/update the 'global' block expected by deemon CLI in /data/config.json."""
    existing = dict((cfg or {}).get("global") or {})
    record_types = compute_deemon_record_types((cfg or {}).get("monitoring_releases"))
    existing["record_type"] = record_type_override or record_types[0]
    _, deemon_br = get_deemix_configured_bitrate()
    if deemon_br:
        existing["bitrate"] = deemon_br
    return existing


def _build_deemon_deemix_block(cfg, effective_arl=None):
    """Build the 'deemix' config block expected by deemon CLI in /data/config.json."""
    existing = dict((cfg or {}).get("deemix") or {})
    if effective_arl is None:
        effective_arl = get_effective_deezer_arl(cfg)
    # Default check_account_status to False unless explicitly enabled in Deemarr settings
    check_status = bool((cfg or {}).get("deemon_check_account_status", False))
    deemix_cfg_dir = os.path.join(DEEMON_XDG_HOME, "deemix")
    if not existing.get("path"):
        existing["path"] = deemix_cfg_dir
    existing["arl"] = effective_arl or ""
    existing["check_account_status"] = check_status
    existing.setdefault("halt_download_on_error", False)
    return existing


def _sync_single_deemon_config_file(path, desired_deemix, desired_global):
    """Update a standalone deemon config.json file (not CONFIG_PATH) with ARL & settings."""
    alt_data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, dict):
                alt_data = loaded
    alt_deemix = dict(alt_data.get("deemix") or {})
    alt_deemix.setdefault("path", "")
    alt_deemix["arl"] = desired_deemix["arl"]
    alt_deemix["check_account_status"] = desired_deemix["check_account_status"]
    alt_deemix.setdefault("halt_download_on_error", False)
    alt_global = dict(alt_data.get("global") or {})
    alt_global["record_type"] = desired_global["record_type"]
    if (
        alt_data.get("arl") != desired_deemix["arl"]
        or alt_data.get("deemix") != alt_deemix
        or alt_data.get("global") != alt_global
    ):
        alt_data["arl"] = desired_deemix["arl"]
        alt_data["deemix"] = alt_deemix
        alt_data["global"] = alt_global
        with open(path, "w", encoding="utf-8") as f:
            json.dump(alt_data, f, indent=2)


def _resolve_mounted_deemix_config_path():
    """Return path to read-only mounted /deemix-config/config.json if present."""
    src_base = (os.environ.get("DEEMIX_CONFIG_PATH") or DEEMIX_CONFIG_PATH or "/deemix-config").strip()
    if src_base.endswith("config.json"):
        candidates = [src_base]
    elif src_base.endswith(".json"):
        candidates = [os.path.join(os.path.dirname(src_base), "config.json")]
    else:
        candidates = [os.path.join(src_base, "config.json")]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return ""


def sync_deemix_config_file(xdg_home=None, download_location=None):
    """
    Read-only sync of mounted /deemix-config/config.json as the single source of truth
    for folder structure, file naming, bitrate, and deemix download settings.
    Never modifies the mounted source file; writes an internal copy to
    <XDG_CONFIG_HOME>/deemix/config.json with downloadLocation forced to /music.
    Returns the internal config.json path if synced, else "".
    """
    src_cfg = _resolve_mounted_deemix_config_path()
    if not src_cfg:
        return ""

    target_xdg = (xdg_home or "").strip() or get_deemon_xdg_config_home()
    if not target_xdg:
        return ""

    deemix_dir = os.path.join(target_xdg, "deemix")
    target_cfg = os.path.join(deemix_dir, "config.json")
    forced_location = (download_location or "").strip() or DEFAULT_MUSIC_DIR

    try:
        with open(src_cfg, "r", encoding="utf-8") as sf:
            loaded = json.load(sf)
        if not isinstance(loaded, dict):
            return ""
    except Exception as e:
        print(f"[deemix-config] Warning reading mounted {src_cfg}: {e}")
        return ""

    merged = dict(loaded)
    merged["downloadLocation"] = forced_location

    try:
        os.makedirs(deemix_dir, exist_ok=True)
        existing = None
        if os.path.isfile(target_cfg):
            try:
                with open(target_cfg, "r", encoding="utf-8") as df:
                    existing = json.load(df)
            except Exception:
                existing = None
        if existing != merged:
            tmp_path = f"{target_cfg}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as df:
                json.dump(merged, df, indent=2, ensure_ascii=False)
            os.replace(tmp_path, target_cfg)
            print(
                f"[deemix-config] Synced mounted {src_cfg} -> {target_cfg} "
                f"(downloadLocation={forced_location})"
            )
        return target_cfg
    except OSError as e:
        print(f"[deemix-config] Warning writing {target_cfg}: {e}")
        return ""


def sync_deemix_arl_file(effective_arl, xdg_home=None):
    """
    Ensure <XDG_CONFIG_HOME>/deemix/.arl contains the active Deezer ARL (0600) so
    non-interactive `deemix` CLI invocations never prompt via Click ('Paste here your arl: Aborted!').
    Also applies mounted /deemix-config/config.json (read-only) with downloadLocation=/music.
    """
    target_xdg = (xdg_home or "").strip() or get_deemon_xdg_config_home()
    if target_xdg:
        sync_deemix_config_file(xdg_home=target_xdg)

    arl_val = str(effective_arl or "").strip()
    if not arl_val or not target_xdg:
        return ""
    deemix_dir = os.path.join(target_xdg, "deemix")
    arl_file = os.path.join(deemix_dir, ".arl")
    try:
        os.makedirs(deemix_dir, exist_ok=True)
        existing = ""
        if os.path.isfile(arl_file):
            try:
                with open(arl_file, "r", encoding="utf-8") as f:
                    existing = f.read().strip()
            except OSError:
                existing = ""
        if existing != arl_val:
            tmp_path = f"{arl_file}.tmp"
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(arl_val)
            os.replace(tmp_path, arl_file)
            try:
                os.chmod(arl_file, 0o600)
            except OSError:
                pass
    except OSError as e:
        print(f"[deemix-config] Warning syncing {arl_file}: {e}")
    return arl_file


def sync_deemon_config(cfg=None, record_type_override=None):
    """
    Ensure deemon's config.json (/data/config.json, plus workdir/XDG config.json if distinct)
    contains the effective Deezer ARL (env > UI > Deemix login.json) in both top-level `arl`
    and `deemix.arl`, along with `deemix.check_account_status` (default False) and
    `global.record_type`.
    Returns (effective_arl, source).
    """
    ensure_deemon_paths()
    if cfg is None and config_exists():
        try:
            cfg = load_cfg()
        except Exception:
            cfg = {}
    cfg = cfg or {}
    arl, source = resolve_deezer_arl(cfg)
    desired_deemix = _build_deemon_deemix_block(cfg, effective_arl=arl)
    desired_global = _build_deemon_global_block(cfg, record_type_override=record_type_override)

    # 1. Sync main /data/config.json (symlinked to /app/.xdg/deemon/config.json)
    if config_exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                raw_disk = json.load(f)
            disk_deemix = raw_disk.get("deemix") if isinstance(raw_disk, dict) else None
            disk_global = raw_disk.get("global") if isinstance(raw_disk, dict) else None
            if (
                not isinstance(disk_deemix, dict)
                or raw_disk.get("arl") != desired_deemix["arl"]
                or disk_deemix.get("arl") != desired_deemix["arl"]
                or disk_deemix.get("check_account_status") != desired_deemix["check_account_status"]
                or not isinstance(disk_global, dict)
                or disk_global.get("record_type") != desired_global["record_type"]
            ):
                cfg["arl"] = desired_deemix["arl"]
                cfg["deemix"] = desired_deemix
                cfg["global"] = desired_global
                save_cfg(cfg, record_type_override=record_type_override)
        except Exception as e:
            print(f"[config] sync_deemon_config warning (CONFIG_PATH): {e}")

    # 2. Sync any distinct deemon config.json (workdir, /data/.xdg/deemon, /app/.xdg/deemon, XDG_CONFIG_HOME, ~/.config/deemon)
    candidate_dirs = []
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    if workdir:
        candidate_dirs.append(workdir)
    candidate_dirs.append(os.path.join(DEEMON_XDG_HOME, "deemon"))
    candidate_dirs.append("/app/.xdg/deemon")
    xdg_home = (os.environ.get("XDG_CONFIG_HOME") or "").strip()
    if xdg_home:
        candidate_dirs.append(os.path.join(xdg_home, "deemon"))
    candidate_dirs.append(os.path.expanduser("~/.config/deemon"))

    seen_realpaths = {os.path.realpath(CONFIG_PATH)}
    for d in candidate_dirs:
        if not d or not os.path.isdir(d):
            continue
        alt_cfg_path = os.path.join(d, "config.json")
        try:
            rp = os.path.realpath(alt_cfg_path)
            if rp in seen_realpaths:
                continue
            seen_realpaths.add(rp)
            _sync_single_deemon_config_file(alt_cfg_path, desired_deemix, desired_global)
        except Exception as e:
            print(f"[config] sync_deemon_config warning ({alt_cfg_path}): {e}")

    # 2b. Always sync mounted /deemix-config/config.json (read-only) + <XDG_CONFIG_HOME>/deemix/.arl
    sync_deemix_config_file()
    if arl:
        sync_deemix_arl_file(arl)

    # 3. Safe masked diagnostic log comparing deemon ARL vs Deemix login.json
    deemix_file_arl = read_deemix_login_arl()
    if deemix_file_arl:
        matches_deemix = (arl == deemix_file_arl)
        match_label = "yes" if matches_deemix else "NO (MISMATCH)"
    else:
        matches_deemix = None
        match_label = "n/a (login.json not found)"

    print(
        f"[deemon-config] Synced {CONFIG_PATH} "
        f"(source={source}, arl={mask_arl(arl)}, "
        f"check_account_status={desired_deemix['check_account_status']}, "
        f"matches_deemix_login={match_label})"
    )
    if matches_deemix is False:
        print(
            f"[deemon-config] WARNING: Active deemon ARL (source={source}, {mask_arl(arl)}) "
            f"differs from Deemix login.json ({mask_arl(deemix_file_arl)}). "
            "Update or clear the manual ARL in Settings > ARL (or DEEZER_ARL env) to use Deemix's active ARL."
        )

    return arl, source


def config_exists():
    """Check if config file exists"""
    return os.path.exists(CONFIG_PATH)


def load_cfg():
    """Load configuration from JSON file"""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if "deezer_arl" in cfg:
        cfg["deezer_arl"] = decrypt_arl(cfg.get("deezer_arl", ""))
    return cfg


def save_cfg(cfg, record_type_override=None):
    """Save configuration to JSON file, keeping deemon's arl, deemix & global blocks in sync."""
    to_save = dict(cfg)
    effective_arl = get_effective_deezer_arl(cfg)
    to_save["monitoring_releases"] = normalize_monitoring_releases(to_save.get("monitoring_releases"))
    to_save["arl"] = effective_arl or ""
    to_save["deemix"] = _build_deemon_deemix_block(cfg, effective_arl=effective_arl)
    to_save["global"] = _build_deemon_global_block(to_save, record_type_override=record_type_override)
    if "deezer_arl" in to_save:
        to_save["deezer_arl"] = encrypt_arl(to_save.get("deezer_arl", ""))
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(to_save, f, indent=2)


def create_initial_config(form_data):
    """Create initial config from welcome form data"""
    deemon_workdir, deemon_log = ensure_deemon_paths()
    config = {
        "port": int(form_data.get("port", 9444)),
        "host": "0.0.0.0",
        "language": "en",
        "arl": (form_data.get("deezer_arl") or "").strip(),
        "deezer_arl": (form_data.get("deezer_arl") or "").strip(),
        "deemon_check_account_status": False,
        "monitoring_releases": {"album": True, "ep": True, "single": True},
        "global": {
            "record_type": "all",
        },
        "deemix": {
            "path": "",
            "arl": (form_data.get("deezer_arl") or "").strip(),
            "check_account_status": False,
            "halt_download_on_error": False,
        },
        "integrations": {},
        "featured_playlists": [],
        "featured_spotify_playlists": [],
        "auto_new_releases": True,
        "paths": {
            "deemon_log": deemon_log,
            "deemix_cmd": "",
            "deemon_workdir": deemon_workdir,
            "temp_download_folder": DEFAULT_TEMP_DIR
        },
        "youtube": {
            "base_music_dir": DEFAULT_MUSIC_DIR,
            "naming_pattern": "{artist} - {title}",
            "audio_quality": "192",
            "audio_format": "mp3"
        },
        "cache": {
            "prewarm_minutes": 5,
            "homepage_limit": 12,
            "homepage_refresh_minutes": 180
        },
        "upload": {
            "music_library_path": DEFAULT_MUSIC_DIR,
            "temp_upload_folder": DEFAULT_UPLOADS_DIR,
            "max_file_size_mb": 100,
            "allowed_extensions": ["mp3", "flac", "wav"]
        },
        "update_log": [
            {
                "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                "text": "Initial setup completed via welcome wizard."
            }
        ],
        "security": {
            "require_login": form_data.get("require_login") == "true",
            "ip_allowlist": [],
            "ip_denylist": [],
            "twofa_enabled": False,
            "twofa_secret": "",
            "users": [
                {
                    "username": form_data.get("admin_username"),
                    "password_hash": generate_password_hash(form_data.get("admin_password"))
                }
            ]
        }
    }
    
    os.makedirs(DATA_DIR, exist_ok=True)
    save_cfg(config)
    return config


def ensure_security_defaults(cfg):
    """Ensure all security and default settings exist in config"""
    sec = cfg.setdefault("security", {})
    sec.setdefault("require_login", True)
    sec.setdefault("ip_allowlist", [])
    sec.setdefault("ip_denylist", [])
    sec.setdefault("twofa_enabled", False)
    sec.setdefault("twofa_secret", "")
    users = sec.setdefault("users", [])
    if not users:
        users.append({"username": "admin", "password_hash": generate_password_hash("changeme")})
    
    cache_cfg = cfg.setdefault("cache", {})
    cache_cfg.setdefault("homepage_limit", 12)
    cache_cfg.setdefault("homepage_refresh_minutes", 180)
    
    cfg.setdefault("language", "en")
    cfg.setdefault("featured_playlists", [])
    cfg.setdefault("deemon_check_account_status", False)
    cfg["monitoring_releases"] = normalize_monitoring_releases(cfg.get("monitoring_releases"))
    
    youtube = cfg.setdefault("youtube", {})
    youtube.setdefault("base_music_dir", DEFAULT_MUSIC_DIR)
    youtube.setdefault("naming_pattern", "{artist} - {title}")
    youtube.setdefault("audio_quality", "192")
    youtube.setdefault("audio_format", "mp3")
    
    deemon_workdir, deemon_log = ensure_deemon_paths()
    paths = cfg.setdefault("paths", {})
    if not paths.get("deemon_log") or paths.get("deemon_log") == "/config/logs/deemon.log":
        paths["deemon_log"] = deemon_log
    paths.setdefault("deemix_cmd", "")
    if not paths.get("deemon_workdir") or paths.get("deemon_workdir") == "/config":
        paths["deemon_workdir"] = deemon_workdir
    paths.setdefault("temp_download_folder", DEFAULT_TEMP_DIR)
    
    upload_cfg = cfg.setdefault("upload", {})
    upload_cfg.setdefault("music_library_path", DEFAULT_MUSIC_DIR)
    upload_cfg.setdefault("temp_upload_folder", DEFAULT_UPLOADS_DIR)
    upload_cfg.setdefault("max_file_size_mb", 100)
    upload_cfg.setdefault("allowed_extensions", ["mp3", "flac", "wav"])
    
    return cfg
