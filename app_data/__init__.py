"""
Deemon Remote - Modular application package
"""

# Version info
__version__ = "2.0.0"
__author__ = "Deemon Remote Team"

# Import key functions for easy access
from .config import (
    load_cfg,
    save_cfg,
    config_exists,
    create_initial_config,
    ensure_security_defaults,
    ensure_deemon_paths,
    ensure_writable_deemon_log_dir,
    get_deemon_xdg_config_home,
    get_effective_deemon_config_path,
    log_deemon_config_debug,
    get_or_create_secret_key,
    mask_arl,
    read_deemix_login_arl,
    resolve_deezer_arl,
    get_effective_deezer_arl,
    sync_deemix_config_file,
    sync_deemix_arl_file,
    sync_deemon_config,
    normalize_monitoring_releases,
    compute_deemon_record_types,
)
from .cache import (
    load_cache,
    save_cache,
    prewarm_cache,
    cached_home_context,
    refresh_home_cache_background,
    home_cache_key,
    invalidate_home_cache,
)
from .deezer import (
    deezer_get_playlist, 
    deezer_get_album, 
    deezer_get_artist,
    deezer_search_tracks,
    deezer_chart_albums,
    deezer_country_chart_albums,
    deezer_trending_albums,
    deezer_chart_artists,
    deezer_country_chart_artists,
    deezer_trending_artists,
    deezer_chart_playlists,
    deezer_genres,
    find_genre_by_name,
    get_similar_albums_for_album,
    deezer_discover_recommended_artists,
    normalize_release_title,
    deduplicate_releases,
)
from .youtube import get_youtube_metadata, download_youtube_with_tags, download_youtube_playlist
from .download_history import get_recent_youtube_downloads, clear_download_history
from .library_scanner import (
    scan_library,
    scan_library_incremental,
    start_library_scan,
    load_library_index,
    get_library_status,
    is_album_in_library,
    is_track_in_library,
    annotate_albums_with_library,
    annotate_tracks_with_library,
    get_artist_library_stats,
    format_bytes,
    compute_directory_size_bytes,
    load_artist_overrides,
    save_artist_override,
)
from .i18n import (
    SUPPORTED_LANGUAGES,
    SUPPORTED_LANGUAGE_CODES,
    get_current_language,
    translate,
    get_js_translations,
)
from .deemix import deemix_download, monitor_artist, monitor_playlist, parse_recent_tracks
from .log_parser import get_recent_downloads, parse_deemon_log  # NEW: Log parser for recent downloads
from .monitoring import (
    MONITOR_CACHE,
    CRON_PRESETS,
    DEFAULT_RELEASE_TYPES,
    initialize_monitor_cache,
    refresh_monitors_cache,
    refresh_monitors_job,
    load_monitored,
    save_monitored,
    get_monitored_sets,
    normalize_release_types,
    load_monitored_release_types,
    get_artist_release_types,
    set_artist_release_types,
    remove_artist_release_types,
    normalize_cron_config,
    validate_cron_expression,
    apply_deemon_cron_schedule,
    get_cron_status,
    start_deemon_refresh_async,
    detect_deemon_arl_error,
    analyze_deemon_output,
    load_last_deemon_status,
    save_last_deemon_status,
    dismiss_last_deemon_status,
    load_downloads_history,
    get_downloads_status,
    begin_deemon_activity,
    update_deemon_activity_from_line,
    finish_deemon_activity,
)
from .auth import User, verify_user_credentials, client_ip, check_ip_access
from .notifications import (
    load_notifications_config,
    save_notifications_config,
    notify_event,
    notify_deemon_failure,
    send_test_notification,
)
from .metadata_rules import (
    get_global_force_album_artist,
    set_global_force_album_artist,
    get_artist_metadata_rule,
    save_artist_metadata_rule,
    apply_tags_to_file,
    apply_rules_to_artist_files,
    apply_rules_after_download,
    collect_library_genres,
    load_cached_library_genres,
    save_cached_library_genres,
    start_library_genres_scan_async,
)
from .upload import (
    is_allowed_file,
    is_lrc_file,
    process_lrc_file,
    save_lrc_to_final_location,
    get_lrc_file_for_music,
    read_mp3_tags,
    write_mp3_tags,
    write_audio_tags,
    embed_album_cover,
    move_file_to_library,
    process_uploaded_file,
    get_tag_library_requirements
)

__all__ = [
    # Config
    'load_cfg',
    'save_cfg', 
    'config_exists',
    'create_initial_config',
    'ensure_security_defaults',
    'ensure_deemon_paths',
    'ensure_writable_deemon_log_dir',
    'get_deemon_xdg_config_home',
    'get_effective_deemon_config_path',
    'log_deemon_config_debug',
    'get_or_create_secret_key',
    'read_deemix_login_arl',
    'resolve_deezer_arl',
    'get_effective_deezer_arl',
    'sync_deemix_config_file',
    'sync_deemix_arl_file',
    'sync_deemon_config',
    'normalize_monitoring_releases',
    'compute_deemon_record_types',
    
    # Cache
    'load_cache',
    'save_cache',
    'prewarm_cache',
    'cached_home_context',
    'refresh_home_cache_background',
    'home_cache_key',
    'invalidate_home_cache',
    
    # Deezer
    'deezer_get_playlist',
    'deezer_get_album',
    'deezer_get_artist',
    'deezer_search_tracks',
    'deezer_chart_albums',
    'deezer_country_chart_albums',
    'deezer_trending_albums',
    'deezer_chart_artists',
    'deezer_country_chart_artists',
    'deezer_trending_artists',
    'deezer_chart_playlists',
    'deezer_genres',
    'find_genre_by_name',
    'get_similar_albums_for_album',
    'deezer_discover_recommended_artists',
    'normalize_release_title',
    'deduplicate_releases',
    
    # YouTube
    'get_youtube_metadata',
    'download_youtube_with_tags',
    'download_youtube_playlist',
    # Download History
    'get_recent_youtube_downloads',
    'clear_download_history',
    # Library Scanner
    'scan_library',
    'scan_library_incremental',
    'start_library_scan',
    'load_library_index',
    'get_library_status',
    'is_album_in_library',
    'is_track_in_library',
    'annotate_albums_with_library',
    'annotate_tracks_with_library',
    'get_artist_library_stats',
    'format_bytes',
    'compute_directory_size_bytes',
    'load_artist_overrides',
    'save_artist_override',
    # i18n
    'SUPPORTED_LANGUAGES',
    'SUPPORTED_LANGUAGE_CODES',
    'get_current_language',
    'translate',
    'get_js_translations',
    
    # Deemix
    'deemix_download',
    'monitor_artist',
    'monitor_playlist',
    'parse_recent_tracks',
    
    # Log Parser
    'get_recent_downloads',
    'parse_deemon_log',
    
    # Monitoring
    'MONITOR_CACHE',
    'CRON_PRESETS',
    'initialize_monitor_cache',
    'refresh_monitors_cache',
    'refresh_monitors_job',
    'load_monitored',
    'save_monitored',
    'get_monitored_sets',
    'normalize_cron_config',
    'validate_cron_expression',
    'apply_deemon_cron_schedule',
    'get_cron_status',
    'start_deemon_refresh_async',
    'detect_deemon_arl_error',
    'analyze_deemon_output',
    'load_last_deemon_status',
    'save_last_deemon_status',
    'dismiss_last_deemon_status',
    'load_downloads_history',
    'get_downloads_status',
    'begin_deemon_activity',
    'update_deemon_activity_from_line',
    'finish_deemon_activity',
    
    # Auth
    'User',
    'verify_user_credentials',
    'client_ip',
    'check_ip_access',

    # Notifications
    'load_notifications_config',
    'save_notifications_config',
    'notify_event',
    'notify_deemon_failure',
    'send_test_notification',

    # Metadata Rules
    'get_global_force_album_artist',
    'set_global_force_album_artist',
    'get_artist_metadata_rule',
    'save_artist_metadata_rule',
    'apply_tags_to_file',
    'apply_rules_to_artist_files',
    'apply_rules_after_download',
    'collect_library_genres',
    
    # Upload
    'is_allowed_file',
    'is_lrc_file',
    'process_lrc_file',
    'get_lrc_file_for_music',
    'save_lrc_to_final_location',
    'read_mp3_tags',
    'write_mp3_tags',
    'write_audio_tags',
    'embed_album_cover',
    'move_file_to_library',
    'process_uploaded_file',
    'get_tag_library_requirements',
]
