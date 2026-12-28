"""
Configuration management for Deemon Remote application.
"""
import os
import json
from datetime import datetime
from werkzeug.security import generate_password_hash
from .constants import (
    CONFIG_PATH,
    DATA_DIR,
    DEFAULT_MUSIC_DIR,
    DEFAULT_TEMP_DIR,
    DEFAULT_UPLOADS_DIR,
)


def config_exists():
    """Check if config file exists"""
    return os.path.exists(CONFIG_PATH)


def load_cfg():
    """Load configuration from JSON file"""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_cfg(cfg):
    """Save configuration to JSON file"""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def create_initial_config(form_data):
    """Create initial config from welcome form data"""
    config = {
        "port": int(form_data.get("port", 9444)),
        "host": "0.0.0.0",
        "theme": form_data.get("theme", "dark"),
        "artist_theme": "standard",
        "playlist_theme": "standard",
        "album_theme": "standard",
        "deezer_arl": form_data.get("deezer_arl", ""),
        "integrations": {
            "lastfm_api_key": form_data.get("lastfm_api_key", ""),
            "lastfm_shared_secret": form_data.get("lastfm_shared_secret", ""),
        },
        "featured_playlists": [],
        "featured_spotify_playlists": [],
        "themes": [
            "dark",
            "light", 
            "matrix-rain",
            "cosmic-drift",
            "cyber-grid"
        ],
        "auto_new_releases": True,
        "paths": {
            "deemon_log": form_data.get("deemon_log", ""),
            "deemix_cmd": "",
            "deemon_workdir": form_data.get("deemon_workdir", ""),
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
    
    cfg.setdefault("featured_playlists", [])
    cfg.setdefault("artist_theme", "standard")
    cfg.setdefault("playlist_theme", "standard")
    cfg.setdefault("album_theme", "standard")
    
    youtube = cfg.setdefault("youtube", {})
    youtube.setdefault("base_music_dir", DEFAULT_MUSIC_DIR)
    youtube.setdefault("naming_pattern", "{artist} - {title}")
    youtube.setdefault("audio_quality", "192")
    youtube.setdefault("audio_format", "mp3")
    
    paths = cfg.setdefault("paths", {})
    paths.setdefault("deemon_log", "")
    paths.setdefault("deemix_cmd", "")
    paths.setdefault("deemon_workdir", "")
    paths.setdefault("temp_download_folder", DEFAULT_TEMP_DIR)
    
    upload_cfg = cfg.setdefault("upload", {})
    upload_cfg.setdefault("music_library_path", DEFAULT_MUSIC_DIR)
    upload_cfg.setdefault("temp_upload_folder", DEFAULT_UPLOADS_DIR)
    upload_cfg.setdefault("max_file_size_mb", 100)
    upload_cfg.setdefault("allowed_extensions", ["mp3", "flac", "wav"])
    
    return cfg
