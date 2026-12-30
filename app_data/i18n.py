"""
Lightweight i18n helper for Deemarr UI strings.

STRICT RULE:
Only static UI labels, buttons, navigation, forms, badges, and notifications
may be translated via t(). NEVER pass Deezer artist names, album titles,
track titles, or local file/folder names through translation.
"""
import json
import os

from .constants import APP_DIR

TRANSLATIONS_DIR = os.path.join(APP_DIR, "translations")

SUPPORTED_LANGUAGES = [
    ("en", "English"),
    ("fr", "Français"),
    ("es", "Español"),
    ("de", "Deutsch"),
    ("it", "Italiano"),
    ("pt", "Português"),
]
SUPPORTED_LANGUAGE_CODES = {code for code, _ in SUPPORTED_LANGUAGES}
DEFAULT_LANGUAGE = "en"

_CACHE = {}

JS_KEYS = (
    "artist.monitor",
    "artist.monitored",
    "artist.unmonitor",
    "artist.updating",
    "artist.now_monitoring",
    "artist.already_monitoring",
    "artist.stopped_monitoring",
    "artist.in_library",
    "artist.missing",
    "artist.refreshing",
    "artist.rescan_done",
    "artist.rescan_error",
    "library.tracks_count",
    "settings.scan_library",
    "settings.scanning",
    "settings.not_scanned",
    "settings.last_scan",
    "settings.scan_complete",
    "settings.counting_files",
    "settings.files",
    "settings.scan_already_running",
    "settings.scan_failed",
    "settings.notif_saved",
    "settings.notif_save_error",
    "settings.notif_testing",
    "settings.notif_test_btn",
    "settings.notif_test_success",
    "settings.notif_test_failed",
    "settings.notif_no_service",
    "settings.notif_show_secret",
    "settings.notif_hide_secret",
    "metadata.local_metadata",
    "metadata.saved",
    "metadata.save_error",
    "metadata.applying",
    "metadata.apply_btn",
    "metadata.applied_count",
    "metadata.applied_none",
    "metadata.apply_error",
    "monitoring.remove",
    "monitoring.no_artists_found",
    "monitoring.try_different_search",
    "monitoring.no_artists_monitored",
    "monitoring.page_of",
    "monitoring.albums_count",
    "monitoring.removed_ok",
    "monitoring.error_occurred",
    "monitoring.monitoring_all_progress",
    "monitoring.monitor_all_done",
    "monitoring.id_unresolved",
    "monitoring.manual_verified",
    "monitoring.fix_id",
    "monitoring.override_select",
    "monitoring.override_searching",
    "monitoring.override_no_results",
    "monitoring.override_saved",
    "monitoring.override_fans",
    "monitoring.not_in_library",
    "monitoring.cron_active",
    "monitoring.cron_inactive",
    "monitoring.cron_next_run",
    "monitoring.cron_run_now",
    "monitoring.cron_running",
    "monitoring.cron_saved",
    "monitoring.cron_started",
    "monitoring.cron_already_running",
    "monitoring.cron_invalid",
    "monitoring.cron_completed",
    "monitoring.cron_failed",
    "monitoring.cron_arl_error",
    "monitoring.cron_arl_missing",
    "monitoring.cron_fix_arl",
    "monitoring.alert_error_title",
    "monitoring.alert_warning_title",
    "monitoring.alert_dismiss",
    "monitoring.alert_arl_link",
    "monitoring.playlists_modal_title",
    "monitoring.playlists_loading",
    "monitoring.playlists_empty",
    "monitoring.playlist_open_deezer",
    "monitoring.playlist_unfollow",
    "monitoring.playlist_unfollowed",
    "library.refresh_btn",
    "library.refreshing",
    "library.full_scan_btn",
    "library.refresh_summary",
    "library.refresh_no_changes",
    "follow_modal.title",
    "follow_modal.hint",
    "follow_modal.albums",
    "follow_modal.eps",
    "follow_modal.singles",
    "follow_modal.save_btn",
    "follow_modal.select_at_least_one",
    "follow_modal.edit_types",
    "follow_modal.edit_types_tooltip",
    "follow_modal.updated",
    "footer.check_now",
    "downloads.status_idle",
    "downloads.status_scanning",
    "downloads.status_downloading",
    "downloads.status_error",
    "downloads.tracks_downloaded",
    "downloads.tracks_progress",
    "downloads.releases_progress",
    "downloads.idle_message",
    "downloads.last_check_none",
    "downloads.last_check_downloaded",
    "downloads.badge_ok",
    "downloads.badge_info",
    "downloads.badge_error",
    "downloads.history_cleared",
    "downloads.prev_page",
    "downloads.next_page",
    "downloads.page_of",
    "downloads.toast_added",
    "downloads.toast_downloaded",
    "downloads.toast_failed",
    "notifications_ui.empty",
)


def _load_locale(lang):
    code = lang if lang in SUPPORTED_LANGUAGE_CODES else DEFAULT_LANGUAGE
    if code in _CACHE:
        return _CACHE[code]
    path = os.path.join(TRANSLATIONS_DIR, f"{code}.json")
    data = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
    except Exception:
        data = {}
    _CACHE[code] = data
    return data


def get_current_language(cfg=None):
    """Return active UI language code from config (defaults to 'en')."""
    try:
        if cfg is None:
            from .config import config_exists, load_cfg
            if config_exists():
                cfg = load_cfg()
            else:
                cfg = {}
        lang = (cfg.get("language") or DEFAULT_LANGUAGE).strip().lower()
        return lang if lang in SUPPORTED_LANGUAGE_CODES else DEFAULT_LANGUAGE
    except Exception:
        return DEFAULT_LANGUAGE


def translate(key, lang=None, **kwargs):
    """Translate a static UI key to the active language with English fallback."""
    active = lang if lang in SUPPORTED_LANGUAGE_CODES else get_current_language()
    catalog = _load_locale(active)
    text = catalog.get(key)
    if text is None and active != DEFAULT_LANGUAGE:
        text = _load_locale(DEFAULT_LANGUAGE).get(key)
    if text is None:
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def get_js_translations(lang=None):
    """Return subset of UI strings needed by client-side JavaScript."""
    active = lang if lang in SUPPORTED_LANGUAGE_CODES else get_current_language()
    return {k: translate(k, lang=active) for k in JS_KEYS}
