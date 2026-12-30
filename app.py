# app.py - MODULAR VERSION with split modules
# ---------------------------------------------------------------------------------
import os
import re
import csv
import json
import time
import random
import requests
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, jsonify, make_response, Response, send_file
from flask_login import LoginManager, login_user, logout_user, current_user, login_required
from flask_wtf import CSRFProtect
from flask_wtf.csrf import generate_csrf
from werkzeug.security import generate_password_hash
from apscheduler.schedulers.background import BackgroundScheduler
import pyotp
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from werkzeug.utils import secure_filename

# Import from app_data modules
from app_data import (
    # Config
    load_cfg, save_cfg, config_exists, create_initial_config, ensure_security_defaults,
    ensure_deemon_paths, get_or_create_secret_key,
    resolve_deezer_arl, get_effective_deezer_arl, sync_deemix_config_file, sync_deemon_config,
    log_deemon_config_debug,
    normalize_monitoring_releases,
    # Cache
    load_cache, prewarm_cache, cached_home_context, refresh_home_cache_background,
    home_cache_key, invalidate_home_cache,
    # Deezer
    deezer_get_playlist, deezer_get_album, deezer_get_artist,
    deezer_genres, find_genre_by_name, get_similar_albums_for_album,
    deezer_discover_recommended_artists, deduplicate_releases,
    # YouTube
    get_youtube_metadata, download_youtube_with_tags, download_youtube_playlist,
    get_recent_youtube_downloads, clear_download_history,
    # Library Scanner
    start_library_scan, load_library_index, get_library_status,
    rescan_artist_folder,
    is_album_in_library, annotate_albums_with_library,
    annotate_tracks_with_library, get_artist_library_stats, format_bytes,
    compute_directory_size_bytes, load_artist_overrides, save_artist_override,
    # i18n
    SUPPORTED_LANGUAGES, SUPPORTED_LANGUAGE_CODES, get_current_language,
    translate, get_js_translations,
    # Deemix
    deemix_download, monitor_artist, monitor_playlist,
    # Monitoring
    MONITOR_CACHE, CRON_PRESETS, DEFAULT_RELEASE_TYPES,
    initialize_monitor_cache, refresh_monitors_cache, refresh_monitors_job,
    load_monitored, save_monitored, get_monitored_sets,
    get_monitored_playlists_details,
    normalize_release_types, load_monitored_release_types,
    get_artist_release_types, set_artist_release_types, remove_artist_release_types,
    normalize_cron_config, validate_cron_expression,
    apply_deemon_cron_schedule, get_cron_status, start_deemon_refresh_async,
    detect_deemon_arl_error, analyze_deemon_output,
    load_last_deemon_status, save_last_deemon_status, dismiss_last_deemon_status,
    get_downloads_status, clear_downloads_history, append_downloads_history,
    # Auth
    User, verify_user_credentials, client_ip, check_ip_access,
    # Notifications
    load_notifications_config, save_notifications_config,
    notify_event, notify_deemon_failure, send_test_notification,
    # Metadata Rules
    get_global_force_album_artist, set_global_force_album_artist,
    get_artist_metadata_rule, save_artist_metadata_rule,
    apply_rules_to_artist_files, apply_rules_after_download,
    collect_library_genres,
    # Upload
    is_allowed_file, process_lrc_file, save_lrc_to_final_location, get_lrc_file_for_music,
    read_mp3_tags, write_audio_tags, embed_album_cover, move_file_to_library,
    process_uploaded_file, get_tag_library_requirements,
)
from app_data.constants import (
    DATA_DIR,
    ARTISTS_CSV_PATH,
    DEFAULT_UPLOADS_DIR,
    DEFAULT_TEMP_DIR,
    DEFAULT_MUSIC_DIR,
)
from app_data.album import download_playlist_as_album_enhanced

# ---------------------------------------------------------------------------------
# Flask App Setup
app = Flask(__name__)
ensure_deemon_paths()
sync_deemix_config_file()
app.config['SECRET_KEY'] = get_or_create_secret_key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')

# Upload optimizations for batch processing
app.config['MAX_CONTENT_LENGTH'] = 1024 * 1024 * 1024  # 1GB max upload
app.config['UPLOAD_TIMEOUT'] = 3600  # 1 hour timeout
app.config['BATCH_SIZE_LIMIT'] = 25  # Process max 25 files at once

# Thread pool for file processing
upload_executor = ThreadPoolExecutor(max_workers=4)

# === Security setup
login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.init_app(app)

csrf = CSRFProtect(app)
app.jinja_env.globals['csrf_token'] = lambda: generate_csrf()


def get_app_version():
    """Return application version from APP_VERSION env var or root VERSION file."""
    env_ver = (os.environ.get("APP_VERSION") or "").strip()
    if env_ver and env_ver.lower() != "dev":
        return env_ver.lstrip("vV")
    version_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")
    try:
        with open(version_path, "r", encoding="utf-8") as f:
            ver = f.read().strip()
            if ver:
                return ver.lstrip("vV")
    except Exception:
        pass
    return env_ver.lstrip("vV") if env_ver else "1.0.0"


@app.context_processor
def inject_i18n():
    """Expose UI-only translation helper, active language, and app version to all Jinja2 templates."""
    lang = get_current_language()
    return {
        "t": lambda key, **kwargs: translate(key, lang=lang, **kwargs),
        "current_lang": lang,
        "supported_languages": SUPPORTED_LANGUAGES,
        "i18n_js": get_js_translations(lang=lang),
        "app_version": get_app_version(),
    }

# ---------------------------------------------------------------------------------
# Helper Functions

def load_artists_from_csv():
    """Load artist data from CSV file in DATA_DIR"""
    csv_path = ARTISTS_CSV_PATH
    artists = []
    playlists = []
    
    try:
        if os.path.exists(csv_path):
            with open(csv_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    # Assuming CSV has 'id', 'name', and optionally 'picture_hash'
                    artist_id = row.get('id', '').strip()
                    artist_name = row.get('name', f'Artist {artist_id}').strip()
                    
                    # Generate picture hash from ID (Deezer's format)
                    # Artist pictures follow pattern: artist/{id}/picture_hash
                    picture_hash = f"{artist_id}"  # Simplified - Deezer will use the ID
                    
                    if artist_id:
                        artists.append({
                            'id': artist_id,
                            'name': artist_name,
                            'picture_hash': picture_hash
                        })
            print(f"[load_artists_from_csv] Loaded {len(artists)} artists from CSV")
        else:
            print(f"[load_artists_from_csv] CSV file not found at {csv_path}")
            # Fallback to loading from monitored.json via API
            try:
                monitored_artists, monitored_playlists = load_monitored()
                for artist_id in monitored_artists:
                    artists.append({
                        'id': str(artist_id),
                        'name': f'Artist {artist_id}',
                        'picture_hash': str(artist_id)
                    })
                playlists = [{'id': str(p)} for p in monitored_playlists]
                print(f"[load_artists_from_csv] Fallback: Loaded {len(artists)} artists from monitored.json")
            except Exception as e:
                print(f"[load_artists_from_csv] Fallback failed: {e}")
                
    except Exception as e:
        print(f"[load_artists_from_csv] Error loading CSV: {e}")
        
    return artists, playlists

# ---------------------------------------------------------------------------------
# Login Manager User Loader
@login_manager.user_loader
def load_user(uid):
    if not config_exists():
        return None
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    for u in cfg["security"]["users"]:
        if u["username"] == uid:
            return User(uid)
    return None

# ---------------------------------------------------------------------------------
# Before Request Hooks
@app.before_request
def check_initial_setup():
    """Check if initial setup is needed"""
    if request.endpoint in ("static", "welcome"):
        return
    if not config_exists():
        return redirect(url_for("welcome"))

@app.before_request
def security_before_request():
    """Enhanced security check with welcome page support"""
    if request.endpoint in ("static", "welcome", "login", "logout"):
        return
    if not config_exists():
        return redirect(url_for("welcome"))
    
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    ip = client_ip(request)
    
    allowed, error_msg = check_ip_access(ip, cfg)
    if not allowed:
        return make_response(f"Forbidden ({error_msg})", 403)
    
    if cfg["security"].get("require_login", True) and not current_user.is_authenticated:
        return redirect(url_for("login", next=request.path))

# ---------------------------------------------------------------------------------
# Background Scheduler
scheduler = BackgroundScheduler(daemon=True)

def start_scheduler():
    if not config_exists():
        return
    cfg = load_cfg()
    sync_deemon_config(cfg)
    mins = int(cfg.get("cache", {}).get("prewarm_minutes", 5))
    homepage_refresh_mins = int(cfg.get("cache", {}).get("homepage_refresh_minutes", 180))
    
    scheduler.add_job(prewarm_cache, "interval", minutes=mins, args=[cfg], id="prewarm_home", replace_existing=True)
    scheduler.add_job(refresh_monitors_job, "interval", minutes=15, id="refresh_monitors", replace_existing=True)
    
    # Add background job to refresh homepage cache using configurable interval
    scheduler.add_job(
        refresh_home_cache_background, 
        "interval", 
        minutes=homepage_refresh_mins, 
        args=[cfg], 
        id="refresh_homepage", 
        replace_existing=True
    )
    print(f"[scheduler] Added background cache refresh job (every {homepage_refresh_mins} minutes)")
    
    # Restore persistent Deemon cron schedule from /data/config.json
    apply_deemon_cron_schedule(scheduler, cfg)

    scheduler.start()

# ---------------------------------------------------------------------------------
# Routes

@app.route("/welcome", methods=["GET", "POST"])
def welcome():
    """Welcome page for first-time setup"""
    if config_exists():
        return redirect(url_for("home"))
    
    if request.method == "POST":
        try:
            is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            
            required_fields = ["deezer_arl", "admin_username", "admin_password"]
            for field in required_fields:
                if not request.form.get(field, "").strip():
                    error_msg = f"Missing required field: {field}"
                    if is_ajax:
                        return jsonify({"success": False, "error": error_msg}), 400
                    return render_template("welcome.html", error=error_msg)
            
            password = request.form.get("admin_password")
            confirm_password = request.form.get("confirm_password")
            if password != confirm_password:
                error_msg = "Passwords do not match"
                if is_ajax:
                    return jsonify({"success": False, "error": error_msg}), 400
                return render_template("welcome.html", error=error_msg)
            
            username = request.form.get("admin_username")
            if not re.match(r'^[a-zA-Z0-9_-]+$', username) or len(username) < 3:
                error_msg = "Username must be at least 3 characters and contain only letters, numbers, hyphens, and underscores"
                if is_ajax:
                    return jsonify({"success": False, "error": error_msg}), 400
                return render_template("welcome.html", error=error_msg)
            
            config = create_initial_config(request.form)
            cfg = load_cfg()
            prewarm_cache(cfg)
            start_scheduler()
            
            success_msg = "Setup completed successfully!"
            if is_ajax:
                return jsonify({
                    "success": True,
                    "message": success_msg,
                    "redirect": url_for("login")
                })
            return redirect(url_for("login"))
            
        except Exception as e:
            error_msg = f"Setup failed: {str(e)}"
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({"success": False, "error": error_msg}), 500
            return render_template("welcome.html", error=error_msg)
    
    return render_template("welcome.html")

def _get_home_context(cfg):
    """Return cached homepage context (30-min TTL) or rebuild from disk cache."""
    from app_data.cache import _home_cache
    from datetime import datetime, timedelta

    now = datetime.now()
    expected_key = home_cache_key(cfg)
    if (
        _home_cache.get("data")
        and _home_cache.get("ts")
        and _home_cache.get("key") == expected_key
        and now - _home_cache["ts"] < timedelta(minutes=30)
    ):
        return _home_cache["data"]

    cache = load_cache()
    return cached_home_context(cfg, cache)


@app.route("/")
def home():
    if not config_exists():
        return redirect(url_for("welcome"))
    cfg = load_cfg()

    lib_status = get_library_status()
    library_scanned = bool(lib_status.get("scanned") or lib_status.get("finished_at"))
    library_scan_running = bool(lib_status.get("running"))

    ctx = _get_home_context(cfg)
    return render_template(
        "home.html",
        library_scanned=library_scanned,
        library_scan_running=library_scan_running,
        **ctx
    )


@app.route("/discover/<section>")
@login_required
def discover_section(section):
    """Full multi-row grid view for a homepage discovery section (artists, albums, playlists)."""
    if not config_exists():
        return redirect(url_for("welcome"))
    section_key = str(section or "").strip().lower()
    section_meta = {
        "artists": ("home.trending_artists", "trending_artists"),
        "albums": ("home.trending_now", "trending_albums"),
        "playlists": ("home.community_playlists", "community_playlists"),
    }
    if section_key not in section_meta:
        return redirect(url_for("home"))

    cfg = load_cfg()
    ctx = _get_home_context(cfg)
    title_i18n_key, ctx_key = section_meta[section_key]
    items = ctx.get(ctx_key) or []
    return render_template(
        "discover_section.html",
        section=section_key,
        title_i18n_key=title_i18n_key,
        items=items,
    )

@app.route("/youtube")
def youtube():
    """YouTube download page"""
    if not config_exists():
        return redirect(url_for("welcome"))
    cfg = load_cfg()
    youtube_cfg = cfg.get("youtube", {})
    return render_template("youtube.html", youtube_cfg=youtube_cfg)

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    """File upload page with batch optimization"""
    if not config_exists():
        return redirect(url_for("welcome"))
    
    cfg = load_cfg()
    upload_cfg = cfg.get("upload", {})
    
    if request.method == "GET":
        return render_template("upload.html")
    
    # Handle file upload with batch processing optimizations
    try:
        uploaded_files = request.files.getlist('files')
        album_cover_file = request.files.get('album_cover')
        
        if not uploaded_files or all(file.filename == '' for file in uploaded_files):
            return jsonify({
                'success': False,
                'error': 'No files selected'
            }), 400
        
        # Save album cover if provided
        cover_path = None
        if album_cover_file and album_cover_file.filename:
            print(f"[upload] Processing album cover: {album_cover_file.filename}")
            try:
                temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
                os.makedirs(temp_upload_dir, exist_ok=True)
                
                cover_filename = f"album_cover_{uuid.uuid4()}_{secure_filename(album_cover_file.filename)}"
                cover_path = os.path.join(temp_upload_dir, cover_filename)
                cover_path = os.path.normpath(cover_path)
                
                album_cover_file.save(cover_path)
                print(f"[upload] Album cover saved to: {cover_path}")
            except Exception as cover_error:
                print(f"[upload] Warning: Failed to save album cover: {cover_error}")
                cover_path = None
        
        # Check batch size limits
        total_files = len([f for f in uploaded_files if f.filename != ''])
        batch_size_limit = app.config.get('BATCH_SIZE_LIMIT', 25)
        
        if total_files > batch_size_limit:
            return jsonify({
                'success': False,
                'error': f'Too many files ({total_files}). Please upload max {batch_size_limit} files at a time.',
                'suggested_batches': (total_files + batch_size_limit - 1) // batch_size_limit,
                'batch_size_limit': batch_size_limit
            }), 400
        
        print(f"[upload] Processing {total_files} files in batch...")
        
        # Create upload temp directory
        temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
        os.makedirs(temp_upload_dir, exist_ok=True)
        
        allowed_extensions = upload_cfg.get('allowed_extensions', ['mp3', 'wav', 'flac', 'm4a', 'aac', 'ogg', 'wma'])
        max_size_mb = upload_cfg.get('max_file_size_mb', 100)
        max_size_bytes = max_size_mb * 1024 * 1024
        
        # Universal audio processing configuration
        audio_config = upload_cfg.get('audio_processing', {
            'convert_all_to_mp3': True,
            'target_bitrate': '320k',
            'normalize_volume': False,
            'volume_adjustment_db': 0.0,
            'preserve_originals': False
        })
        
        processed_files = []
        mp3_files = []
        
        for i, file in enumerate(uploaded_files):
            if file.filename == '':
                continue
                
            print(f"[upload] Processing file {i+1}/{total_files}: {file.filename}")
                
            # Check file extension
            if not is_allowed_file(file.filename, allowed_extensions):
                processed_files.append({
                    'success': False,
                    'filename': file.filename,
                    'error': f'File type not allowed. Allowed: {", ".join(allowed_extensions)}'
                })
                continue
            
            # Check file size (approximate)
            file.seek(0, os.SEEK_END)
            file_size = file.tell()
            file.seek(0)  # Reset file pointer
            
            if file_size > max_size_bytes:
                processed_files.append({
                    'success': False,
                    'filename': file.filename,
                    'error': f'File too large. Maximum size: {max_size_mb}MB'
                })
                continue
            
            # Save file to temp directory with chunked writing for large files
            safe_filename = secure_filename(file.filename)
            unique_filename = f"{uuid.uuid4()}_{safe_filename}"
            temp_filepath = os.path.join(temp_upload_dir, unique_filename)
            temp_filepath = os.path.normpath(temp_filepath)  # Normalize path for Windows
            
            print(f"[upload] Saving file to: {temp_filepath}")
            
            try:
                # Save in chunks to handle large files
                with open(temp_filepath, 'wb') as f:
                    while True:
                        chunk = file.stream.read(8192)  # 8KB chunks
                        if not chunk:
                            break
                        f.write(chunk)
                
                # Process the file
                print(f"[upload] Processing file: {temp_filepath}")
                file_info = process_uploaded_file(temp_filepath, file.filename, upload_cfg)
                print(f"[upload] File info: {file_info}")
                
                # Embed album cover if provided and file is audio
                if (cover_path and file_info['success'] and 
                    file_info['extension'] in ['mp3', 'flac'] and 
                    os.path.exists(cover_path)):
                    try:
                        from app_data.upload import embed_album_cover
                        cover_success = embed_album_cover(file_info['filepath'], cover_path)
                        if cover_success:
                            file_info['album_cover_embedded'] = True
                            print(f"[upload] ✅ Album cover embedded in: {file_info['filename']}")
                        else:
                            print(f"[upload] ⚠️ Failed to embed cover in: {file_info['filename']}")
                    except Exception as embed_error:
                        print(f"[upload] Error embedding cover: {embed_error}")
                
                processed_files.append(file_info)
                
                # If it's an MP3 (including converted files), add to list for tag editing
                if file_info['extension'] == 'mp3' and file_info['success']:
                    print(f"[upload] Adding MP3 file to tag editor list: {file_info['filename']}")
                    mp3_files.append(file_info)
                # Also add other audio files that need tag editing (WAV, FLAC, etc.)
                elif file_info['extension'] in ['wav', 'flac', 'm4a', 'ogg'] and file_info['success']:
                    print(f"[upload] Adding audio file to tag editor list: {file_info['filename']}")
                    # Treat as MP3 for tag editing purposes if conversion failed but file is valid
                    mp3_files.append(file_info)
                else:
                    print(f"[upload] File not added to tag editor - extension: {file_info['extension']}, success: {file_info['success']}")
                
                # Clean up original audio file if it was converted
                if (file_info.get('conversion_info') and 
                    file_info.get('original_filepath') and 
                    file_info.get('original_filepath') != file_info.get('filepath')):
                    try:
                        original_file = file_info['original_filepath']
                        preserve_originals = audio_config.get('preserve_originals', False)
                        
                        if not preserve_originals and os.path.exists(original_file):
                            os.remove(original_file)
                            print(f"[upload] Cleaned up original {file_info.get('conversion_info', {}).get('source_format', 'audio')} file: {original_file}")
                    except Exception as cleanup_err:
                        print(f"[upload] Warning: Could not clean up original file: {cleanup_err}")
                
                # Brief pause every 5 files to prevent overload
                if i % 5 == 0 and i > 0:
                    import time
                    time.sleep(0.1)
                    
            except Exception as e:
                print(f"[upload] Error processing {file.filename}: {e}")
                processed_files.append({
                    'success': False,
                    'filename': file.filename,
                    'error': str(e)
                })
        
        print(f"[upload] Total processed files: {len(processed_files)}")
        print(f"[upload] Total MP3 files for editing: {len(mp3_files)}")
        
        successful_files = [f for f in processed_files if f.get('success', False)]
        
        if not successful_files:
            return jsonify({
                'success': False,
                'error': 'No valid files uploaded',
                'files': processed_files
            }), 400
        
        response_data = {
            'success': True,
            'message': f'Successfully uploaded {len(successful_files)} out of {len(processed_files)} file(s)',
            'files': processed_files,
            'mp3_files': mp3_files,
            'batch_info': {
                'total_attempted': len(processed_files),
                'successful': len(successful_files),
                'failed': len(processed_files) - len(successful_files)
            }
        }
        
        # Include album cover info in response if used
        if cover_path and os.path.exists(cover_path):
            files_with_cover = [f for f in successful_files if f.get('album_cover_embedded')]
            response_data['album_cover_info'] = {
                'cover_provided': True,
                'files_with_cover': len(files_with_cover),
                'cover_filename': os.path.basename(cover_path)
            }
            
            # Clean up the cover file
            try:
                os.remove(cover_path)
                print(f"[upload] Cleaned up album cover file: {cover_path}")
            except Exception as cleanup_error:
                print(f"[upload] Warning: Could not clean up cover file: {cleanup_error}")
        else:
            response_data['album_cover_info'] = {'cover_provided': False}
        
        print(f"[upload] Response data: {response_data}")
        
        return jsonify(response_data)
        
    except Exception as e:
        print(f"[upload] Critical error: {e}")
        return jsonify({
            'success': False,
            'error': f'Upload failed: {str(e)}'
        }), 500

@app.route("/api/upload/lrc", methods=["POST"])
@login_required
def upload_lrc():
    """Upload LRC lyrics file for a specific music file"""
    try:
        if 'lrc_file' not in request.files:
            return jsonify({
                'success': False,
                'error': 'No LRC file provided'
            }), 400
        
        lrc_file = request.files['lrc_file']
        target_music_path = request.form.get('target_music_path', '').strip()
        
        if not target_music_path:
            return jsonify({
                'success': False,
                'error': 'Target music file path not provided'
            }), 400
        
        if not os.path.exists(target_music_path):
            return jsonify({
                'success': False,
                'error': 'Target music file does not exist'
            }), 400
        
        # Process the LRC file
        print(f"[lrc] Processing LRC file for: {target_music_path}")
        result = process_lrc_file(lrc_file, target_music_path)
        print(f"[lrc] LRC processing result: {result}")
        
        if result['ok']:
            return jsonify({
                'success': True,
                'message': f'LRC file uploaded and renamed to {result["renamed_to"]}',
                'original_name': result['original_name'],
                'renamed_to': result['renamed_to'],
                'lrc_path': result['lrc_path']
            })
        else:
            return jsonify({
                'success': False,
                'error': result['error']
            }), 400
            
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)[:200]}'
        }), 500

@app.route("/api/upload/lrc-final", methods=["POST"])
@login_required
def upload_lrc_final():
    """Upload LRC lyrics file directly to final library location using metadata"""
    try:
        if 'lrc_file' not in request.files:
            return jsonify({
                'success': False,
                'error': 'No LRC file provided'
            }), 400
        
        lrc_file = request.files['lrc_file']
        
        # Get metadata from form
        artist = request.form.get('artist', '').strip()
        album = request.form.get('album', '').strip()
        title = request.form.get('title', '').strip()
        
        if not all([artist, album, title]):
            return jsonify({
                'success': False,
                'error': 'Artist, album, and title are required'
            }), 400
        
        # Save LRC directly to final location
        print(f"[lrc] Saving LRC directly to final location: {title} by {artist}")
        result = save_lrc_to_final_location(lrc_file, '', artist, album, title)
        print(f"[lrc] Direct save result: {result}")
        
        if result['ok']:
            return jsonify({
                'success': True,
                'message': f'LRC file saved to library as {result["renamed_to"]}',
                'original_name': result['original_name'],
                'renamed_to': result['renamed_to'],
                'lrc_path': result['lrc_path'],
                'final_directory': result['final_directory']
            })
        else:
            return jsonify({
                'success': False,
                'error': result['error']
            }), 400
            
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)[:200]}'
        }), 500

@app.route("/api/upload/lrc/<path:music_file_id>", methods=["DELETE"])
@login_required  
def delete_lrc(music_file_id):
    """Delete LRC file for a specific music file"""
    try:
        # This would need to be implemented based on how you track file IDs
        # For now, we'll accept the full path in the music_file_id
        music_path = music_file_id.replace('|', '/')  # Simple encoding for path separators
        
        if not os.path.exists(music_path):
            return jsonify({
                'success': False,
                'error': 'Music file not found'
            }), 404
        
        lrc_path = get_lrc_file_for_music(music_path)
        
        if not lrc_path:
            return jsonify({
                'success': False,
                'error': 'No LRC file found for this music file'
            }), 404
        
        os.remove(lrc_path)
        
        return jsonify({
            'success': True,
            'message': 'LRC file deleted successfully'
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Server error: {str(e)[:200]}'
        }), 500

@app.route("/save_tags", methods=["POST"])
@login_required
def save_tags():
    """Save tags to MP3 file and move to library"""
    if not config_exists():
        return jsonify({'success': False, 'error': 'Configuration not found'}), 400
    
    try:
        cfg = load_cfg()
        upload_cfg = cfg.get("upload", {})
        
        filepath = request.form.get('filepath')
        if not filepath:
            return jsonify({'success': False, 'error': 'No filepath provided'}), 400
        
        # Normalize path for Windows
        filepath = os.path.normpath(filepath)
        print(f"[upload] Processing file: {filepath}")
        print(f"[upload] File exists: {os.path.exists(filepath)}")
        
        if not os.path.exists(filepath):
            # Try to find the file in the upload directory
            temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
            filename = os.path.basename(filepath)
            alternative_path = os.path.join(temp_upload_dir, filename)
            alternative_path = os.path.normpath(alternative_path)
            
            print(f"[upload] Trying alternative path: {alternative_path}")
            print(f"[upload] Alternative exists: {os.path.exists(alternative_path)}")
            
            if os.path.exists(alternative_path):
                filepath = alternative_path
            else:
                return jsonify({'success': False, 'error': f'File not found: {filepath}'}), 400
        
        # Get tag data from form
        tags = {
            'title': request.form.get('title', '').strip(),
            'album': request.form.get('album', '').strip(),
            'artist': request.form.get('artist', '').strip(),
            'albumartist': request.form.get('albumartist', '').strip(),
            'genre': request.form.get('genre', '').strip(),
            'year': request.form.get('year', '').strip()
        }
        
        print(f"[upload] Tags to save: {tags}")
        
        # Write tags to file
        tag_success = write_audio_tags(filepath, tags)
        if not tag_success:
            print(f"[upload] Warning: Failed to write tags to {filepath}")
        
        # Move file to library
        library_path = upload_cfg.get('music_library_path', DEFAULT_MUSIC_DIR)
        success, destination, message = move_file_to_library(
            filepath, 
            library_path,
            tags.get('artist'),
            tags.get('album'),
            tags.get('title')
        )
        
        if success:
            print(f"[upload] Successfully moved file to: {destination}")
            
            # Clean up the temp file - no longer needed
            try:
                temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
                if filepath.startswith(os.path.normpath(temp_upload_dir)):
                    print(f"[upload] Cleaning up temp file: {filepath}")
                    if os.path.exists(filepath):
                        os.remove(filepath)
                        print(f"[upload] Temp file cleaned up successfully")
            except Exception as cleanup_error:
                print(f"[upload] Warning: Failed to cleanup temp file {filepath}: {cleanup_error}")
            
            apply_rules_after_download(artist_name=tags.get('artist'), target_paths=[destination], cfg=cfg)
            item_label = " - ".join(p for p in [tags.get('artist'), tags.get('title')] if p) or os.path.basename(destination)
            notify_event("import_complete", "Deemarr — Import completed", f"Local import saved: {item_label}")
            return jsonify({
                'success': True,
                'message': message,
                'destination': destination
            })
        else:
            print(f"[upload] Failed to move file: {message}")
            notify_event("import_failed", "Deemarr — Import failed", f"Local import failed ({os.path.basename(filepath)}): {message}")
            return jsonify({
                'success': False,
                'error': message
            }), 500
            
    except Exception as e:
        print(f"[upload] Exception in save_tags: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route("/move_to_library", methods=["POST"])
@login_required
def move_to_library():
    """Move file to library without editing tags"""
    if not config_exists():
        return jsonify({'success': False, 'error': 'Configuration not found'}), 400
    
    try:
        cfg = load_cfg()
        upload_cfg = cfg.get("upload", {})
        
        filepath = request.form.get('filepath')
        if not filepath:
            return jsonify({'success': False, 'error': 'No filepath provided'}), 400
        
        # Normalize path for Windows
        filepath = os.path.normpath(filepath)
        print(f"[upload] Moving file: {filepath}")
        
        if not os.path.exists(filepath):
            # Try to find the file in the upload directory
            temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
            filename = os.path.basename(filepath)
            alternative_path = os.path.join(temp_upload_dir, filename)
            alternative_path = os.path.normpath(alternative_path)
            
            if os.path.exists(alternative_path):
                filepath = alternative_path
            else:
                return jsonify({'success': False, 'error': f'File not found: {filepath}'}), 400
        
        # Try to read existing tags for organization
        tags = {}
        if filepath.lower().endswith('.mp3'):
            tags = read_mp3_tags(filepath)
        
        # Move file to library
        library_path = upload_cfg.get('music_library_path', DEFAULT_MUSIC_DIR)
        success, destination, message = move_file_to_library(
            filepath,
            library_path,
            tags.get('artist'),
            tags.get('album'),
            tags.get('title')
        )
        
        if success:
            print(f"[upload] Successfully moved file to: {destination}")
            
            # Clean up the temp file - no longer needed
            try:
                temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
                if filepath.startswith(os.path.normpath(temp_upload_dir)):
                    print(f"[upload] Cleaning up temp file: {filepath}")
                    if os.path.exists(filepath):
                        os.remove(filepath)
                        print(f"[upload] Temp file cleaned up successfully")
            except Exception as cleanup_error:
                print(f"[upload] Warning: Failed to cleanup temp file {filepath}: {cleanup_error}")
            
            apply_rules_after_download(artist_name=tags.get('artist'), target_paths=[destination], cfg=cfg)
            item_label = " - ".join(p for p in [tags.get('artist'), tags.get('title')] if p) or os.path.basename(destination)
            notify_event("import_complete", "Deemarr — Import completed", f"Local file moved to library: {item_label}")
            return jsonify({
                'success': True,
                'message': message,
                'destination': destination
            })
        else:
            print(f"[upload] Failed to move file: {message}")
            notify_event("import_failed", "Deemarr — Import failed", f"Failed to move file ({os.path.basename(filepath)}): {message}")
            return jsonify({
                'success': False,
                'error': message
            }), 500
            
    except Exception as e:
        print(f"[upload] Exception in move_to_library: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route("/api/upload/audio-capabilities", methods=["GET"])
@login_required
def audio_capabilities():
    """Get current audio processing capabilities"""
    try:
        from app_data.upload import get_audio_capabilities
        capabilities = get_audio_capabilities()
        
        return jsonify({
            "success": True,
            "capabilities": capabilities
        })
        
    except Exception as e:
        print(f"[audio-capabilities] Error: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/cleanup_uploads", methods=["POST"])
@login_required
def cleanup_uploads():
    """Clean up any remaining temporary upload files"""
    try:
        cfg = load_cfg()
        upload_cfg = cfg.get("upload", {})
        temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
        temp_upload_dir = os.path.normpath(temp_upload_dir)
        
        if not os.path.exists(temp_upload_dir):
            return jsonify({'success': True, 'message': 'No temp files to clean'})
        
        cleaned_files = []
        for filename in os.listdir(temp_upload_dir):
            filepath = os.path.join(temp_upload_dir, filename)
            if os.path.isfile(filepath):
                try:
                    os.remove(filepath)
                    cleaned_files.append(filename)
                    print(f"[upload] Cleaned up temp file: {filename}")
                except Exception as e:
                    print(f"[upload] Failed to clean temp file {filename}: {e}")
        
        return jsonify({
            'success': True,
            'message': f'Cleaned up {len(cleaned_files)} temp files',
            'files': cleaned_files
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

def _load_artist_name_cache():
    cache_file = os.path.join(DATA_DIR, "artist_names_cache.json")
    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_artist_name_cache(cache_dict):
    cache_file = os.path.join(DATA_DIR, "artist_names_cache.json")
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = f"{cache_file}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache_dict, f, indent=2, ensure_ascii=False)
        os.replace(tmp, cache_file)
    except Exception as e:
        print(f"[_save_artist_name_cache] Warning: {e}")


@app.route("/monitoring")
def monitoring_redirect():
    """Preserve legacy /monitoring bookmarks with a permanent redirect to /library."""
    return redirect(url_for("library_dashboard"), code=301)


def _resolve_missing_artist_names_async(missing_ids):
    """Resolve missing monitored artist names from Deezer API in a background thread."""
    ids = [str(x).strip() for x in (missing_ids or []) if str(x).strip()]
    if not ids:
        return

    def _worker():
        from app_data.deezer import deezer_get
        cache = _load_artist_name_cache()
        dirty = False
        for aid in ids:
            if cache.get(aid):
                continue
            try:
                dz = deezer_get(f"/artist/{aid}", timeout=5)
                resolved = ((dz or {}).get("name") or "").strip()
                if resolved:
                    cache[aid] = resolved
                    dirty = True
            except Exception as e:
                print(f"[library_dashboard] Background Deezer lookup failed for artist {aid}: {e}")
        if dirty:
            _save_artist_name_cache(cache)

    t = threading.Thread(target=_worker, name="library-artist-names", daemon=True)
    t.start()


@app.route("/library")
@login_required
def library_dashboard():
    """Library Dashboard - manage local library artists, monitored artists, playlists, and metadata rules"""
    t0 = time.monotonic()
    if not config_exists():
        return redirect(url_for("welcome"))

    from app_data.library_scanner import normalize_name
    from app_data.metadata_rules import load_metadata_rules_store, _lookup_artist_entry

    csv_artists, playlists = load_artists_from_csv()
    monitored_artists_raw, monitored_playlists_raw = load_monitored()
    release_types_map = load_monitored_release_types()

    lib_idx = load_library_index()
    lib_id_to_name = {}
    for _, entry in (lib_idx.get("artists") or {}).items():
        did = str(entry.get("deezer_id") or "").strip()
        if did and entry.get("name"):
            lib_id_to_name[did] = entry["name"]

    name_cache = _load_artist_name_cache()
    cache_dirty = False
    unresolved_ids = []

    # Build deduplicated map of monitored artists by ID
    artists_by_id = {}
    for a in csv_artists:
        aid = str(a.get("id") or "").strip()
        if aid:
            artists_by_id[aid] = dict(a, id=aid)
    for raw_id in monitored_artists_raw:
        aid = str(raw_id or "").strip()
        if aid and aid not in artists_by_id:
            artists_by_id[aid] = {"id": aid, "name": f"Artist {aid}", "picture_hash": aid}

    # Resolve real artist names from local caches only (never block GET /library on external HTTP)
    artists = []
    for aid, artist_obj in artists_by_id.items():
        current_name = (artist_obj.get("name") or "").strip()
        needs_resolve = (not current_name) or (current_name == f"Artist {aid}")
        if needs_resolve:
            resolved = name_cache.get(aid) or lib_id_to_name.get(aid) or ""
            if resolved:
                if aid not in name_cache:
                    name_cache[aid] = resolved
                    cache_dirty = True
            else:
                unresolved_ids.append(aid)
            artist_obj["name"] = resolved or f"Artist {aid}"
        elif aid not in name_cache:
            name_cache[aid] = current_name
            cache_dirty = True
        artists.append(artist_obj)

    if cache_dirty:
        _save_artist_name_cache(name_cache)
    if unresolved_ids:
        _resolve_missing_artist_names_async(unresolved_ids)

    overrides = load_artist_overrides()
    rules_store = load_metadata_rules_store()
    monitored_ids = set(artists_by_id.keys())
    monitored_names_norm = {normalize_name(a.get("name", "")) for a in artists if a.get("name")}

    library_artists = []
    unified_artists = []
    seen_deezer_ids = set()
    seen_norm_names = set()

    for norm_name, entry in sorted(
        (lib_idx.get("artists") or {}).items(),
        key=lambda kv: (kv[1].get("name") or kv[0]).lower(),
    ):
        display_name = entry.get("name") or norm_name
        albums_dict = entry.get("albums") or {}
        override_id = str(overrides.get(norm_name) or "").strip()
        deezer_id = override_id or str(entry.get("deezer_id") or "").strip()
        manual_override = bool(override_id)
        is_mon = (bool(deezer_id) and deezer_id in monitored_ids) or (not deezer_id and norm_name in monitored_names_norm)
        _, rule_entry = _lookup_artist_entry(rules_store, artist_key=deezer_id or display_name, artist_name=display_name)
        custom_genre = str((rule_entry or {}).get("custom_genre") or "").strip()
        artist_rts = list(release_types_map.get(deezer_id, DEFAULT_RELEASE_TYPES)) if deezer_id else list(DEFAULT_RELEASE_TYPES)
        item = {
            "norm_name": norm_name,
            "name": display_name,
            "albums_count": len(albums_dict),
            "in_library": True,
            "deezer_id": deezer_id,
            "is_monitored": is_mon,
            "monitored": is_mon,
            "manual_override": manual_override,
            "custom_genre": custom_genre,
            "release_types": artist_rts,
        }
        library_artists.append(item)
        unified_artists.append(item)
        seen_norm_names.add(norm_name)
        if deezer_id:
            seen_deezer_ids.add(deezer_id)

    # Also include manually monitored artists not yet present in the local library scan
    for artist_obj in artists:
        aid = str(artist_obj.get("id") or "").strip()
        aname = (artist_obj.get("name") or f"Artist {aid}").strip()
        anorm = normalize_name(aname) or f"id_{aid}"
        if (aid and aid in seen_deezer_ids) or (anorm in seen_norm_names):
            continue
        override_id = str(overrides.get(anorm) or "").strip()
        resolved_did = override_id or aid
        _, rule_entry = _lookup_artist_entry(rules_store, artist_key=resolved_did or aname, artist_name=aname)
        custom_genre = str((rule_entry or {}).get("custom_genre") or "").strip()
        artist_rts = list(release_types_map.get(resolved_did, DEFAULT_RELEASE_TYPES)) if resolved_did else list(DEFAULT_RELEASE_TYPES)
        unified_artists.append({
            "norm_name": anorm,
            "name": aname,
            "albums_count": 0,
            "in_library": False,
            "deezer_id": resolved_did,
            "is_monitored": True,
            "monitored": True,
            "manual_override": bool(override_id),
            "custom_genre": custom_genre,
            "release_types": artist_rts,
        })
        if aid:
            seen_deezer_ids.add(aid)
        seen_norm_names.add(anorm)

    cfg = load_cfg()
    cron_status = get_cron_status(scheduler, cfg)
    deemon_status = load_last_deemon_status()

    # Build initial artist_key -> custom_genre map & preloaded library genres list (cache-only)
    metadata_genres_map = {}
    for rk, rentry in (rules_store.get("artists") or {}).items():
        if not isinstance(rentry, dict):
            continue
        cg = str(rentry.get("custom_genre") or "").strip()
        if not cg:
            continue
        rk_str = str(rk or "").strip()
        if rk_str:
            metadata_genres_map[rk_str] = cg
            rk_norm = normalize_name(rk_str)
            if rk_norm:
                metadata_genres_map[rk_norm] = cg
        rname = str(rentry.get("artist_name") or "").strip()
        if rname:
            rname_norm = normalize_name(rname)
            if rname_norm:
                metadata_genres_map[rname_norm] = cg

    try:
        library_genres = collect_library_genres(cfg=cfg)
    except Exception:
        library_genres = []

    lib_counts = lib_idx.get("counts") or {}
    total_local_albums = int(lib_counts.get("albums") or sum(a["albums_count"] for a in library_artists))
    total_local_tracks = int(lib_counts.get("tracks") or 0)
    # Never synchronously walk /music during GET /library; rely on cached size_bytes from library_index.json
    total_disk_bytes = int(lib_counts.get("size_bytes") or 0)
    lang = get_current_language(cfg)
    library_stats = {
        "albums": total_local_albums,
        "tracks": total_local_tracks,
        "size_bytes": total_disk_bytes,
        "disk_formatted": format_bytes(total_disk_bytes, lang=lang),
    }

    html = render_template(
        "monitoring.html",
        artists=artists,
        playlists=playlists or [{"id": str(p)} for p in monitored_playlists_raw],
        library_artists=library_artists,
        unified_artists=unified_artists,
        library_scanned=bool(lib_idx.get("last_scan")),
        library_stats=library_stats,
        cron_status=cron_status,
        deemon_status=deemon_status,
        metadata_genres_map=metadata_genres_map,
        library_genres=library_genres,
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    print(f"[library_dashboard] GET /library rendered in {elapsed_ms:.1f} ms ({len(unified_artists)} artists, {len(library_genres)} genres)")
    return html


@app.route("/api/monitoring/status", methods=["GET"])
@login_required
def api_monitoring_status():
    """Return last Deemon execution status (/data/last_deemon_status.json) and live cron state."""
    cfg = load_cfg()
    return jsonify({
        "ok": True,
        "status": load_last_deemon_status(),
        "cron": get_cron_status(scheduler, cfg),
    })


@app.route("/api/monitoring/status/dismiss", methods=["POST"])
@login_required
def api_monitoring_status_dismiss():
    """Dismiss the current Deemon alert banner until the next error/warning occurs."""
    updated = dismiss_last_deemon_status()
    return jsonify({"ok": True, "status": updated})


@app.route("/api/monitoring/cron", methods=["GET", "POST"])
@login_required
def api_monitoring_cron():
    """Get or update the persistent Deemon cron schedule in /data/config.json."""
    cfg = load_cfg()
    if request.method == "GET":
        return jsonify({"ok": True, "cron": get_cron_status(scheduler, cfg)})

    data = request.json or {}
    preset = str(data.get("preset") or "disabled").strip().lower()
    raw_expr = str(data.get("expression") or "").strip()

    if preset not in CRON_PRESETS and preset != "custom":
        return jsonify({"ok": False, "error": f"Unknown preset: {preset}"}), 400

    if preset == "disabled":
        enabled = False
        expression = raw_expr or normalize_cron_config(cfg.get("deemon_cron"))["expression"]
    elif preset == "custom":
        ok, err = validate_cron_expression(raw_expr)
        if not ok:
            return jsonify({"ok": False, "error": err or "Invalid cron expression"}), 400
        enabled = True
        expression = raw_expr
    else:
        enabled = True
        expression = CRON_PRESETS[preset]

    existing = normalize_cron_config(cfg.get("deemon_cron"))
    cfg["deemon_cron"] = {
        "enabled": enabled,
        "preset": preset,
        "expression": expression,
        "last_run": existing.get("last_run"),
        "last_status": existing.get("last_status"),
        "last_error": existing.get("last_error"),
        "last_error_type": existing.get("last_error_type"),
    }
    save_cfg(cfg)
    apply_deemon_cron_schedule(scheduler, cfg)
    return jsonify({"ok": True, "cron": get_cron_status(scheduler, cfg)})


@app.route("/api/monitoring/run-now", methods=["POST"])
@login_required
def api_monitoring_run_now():
    """Trigger an immediate manual Deemon refresh/download check in the background."""
    cfg = load_cfg()
    effective_arl, _ = sync_deemon_config(cfg)
    status = get_cron_status(scheduler, cfg)
    if not effective_arl:
        err_msg = translate("monitoring.cron_arl_missing", lang=get_current_language(cfg))
        deemon_status = save_last_deemon_status({
            "status": "error",
            "error_type": "arl",
            "message": err_msg,
            "log_excerpt": err_msg,
            "exit_code": 1,
            "action": "deemon refresh",
            "dismissed": False,
        })
        notify_deemon_failure(deemon_status)
        return jsonify({
            "ok": False,
            "error_type": "arl",
            "error": err_msg,
            "status": deemon_status,
            "cron": status,
        }), 400
    started = start_deemon_refresh_async()
    status = get_cron_status(scheduler, cfg)
    if not started:
        return jsonify({"ok": False, "already_running": True, "cron": status}), 409
    return jsonify({"ok": True, "started": True, "cron": status})


@app.route("/downloads")
@login_required
def downloads_page():
    """Live downloads and Deemon activity page."""
    if not config_exists():
        return redirect(url_for("welcome"))
    initial_status = get_downloads_status(limit=1000)
    return render_template("downloads.html", initial_status=initial_status)


@app.route("/api/downloads/status", methods=["GET"])
@login_required
def api_downloads_status():
    """Return current live Deemon activity and recent downloads history."""
    try:
        limit = int(request.args.get("limit", 1000))
    except (TypeError, ValueError):
        limit = 1000
    limit = max(1, min(1000, limit))
    return jsonify(get_downloads_status(limit=limit))


@app.route("/api/monitoring/playlists", methods=["GET"])
@login_required
def api_monitoring_playlists():
    """Return followed playlists from Deemon DB/config with ID, name, and Deezer URL."""
    try:
        cfg = load_cfg() if config_exists() else {}
        playlists = get_monitored_playlists_details(cfg=cfg)
        return jsonify({
            "ok": True,
            "playlists": playlists,
            "count": len(playlists),
        })
    except Exception as e:
        print(f"[api_monitoring_playlists] Error: {e}")
        return jsonify({"ok": False, "error": str(e), "playlists": [], "count": 0}), 500


@app.route("/api/artist/<artist_id>/rescan", methods=["POST"])
@login_required
def api_artist_rescan(artist_id):
    """Targeted rescan of a single artist's local folder in /music + live library badges & stats."""
    try:
        cfg = load_cfg() if config_exists() else {}
        meta, albums, _, _ = deezer_get_artist(artist_id)
        artist_name = ((meta or {}).get("name") or "").strip()

        lib_idx = None
        if artist_name:
            lib_idx = rescan_artist_folder(artist_name, artist_id=artist_id, cfg=cfg)
        if not lib_idx:
            lib_idx = load_library_index()

        all_releases = list(albums or [])
        annotate_albums_with_library(artist_name, all_releases, index=lib_idx, artist_id=artist_id)
        owned_release_ids = [
            str(r.get("id"))
            for r in all_releases
            if r.get("id") and r.get("in_library")
        ]

        artist_lib_stats = get_artist_library_stats(artist_name, artist_id=artist_id, index=lib_idx)
        artist_lib_size = (
            format_bytes(artist_lib_stats["size_bytes"], lang=get_current_language(cfg))
            if artist_lib_stats.get("size_bytes", 0) > 0
            else ""
        )

        monitored_artists, _ = load_monitored()
        is_monitored = str(artist_id) in {str(a) for a in monitored_artists}

        return jsonify({
            "ok": True,
            "artist_id": str(artist_id),
            "artist_name": artist_name,
            "is_monitored": is_monitored,
            "owned_release_ids": owned_release_ids,
            "stats": {
                "in_library": bool(artist_lib_stats.get("in_library")),
                "albums_count": int(artist_lib_stats.get("albums_count") or 0),
                "tracks_count": int(artist_lib_stats.get("tracks_count") or 0),
                "size_bytes": int(artist_lib_stats.get("size_bytes") or 0),
                "size_formatted": artist_lib_size,
            },
        })
    except Exception as e:
        print(f"[api_artist_rescan] Error rescanning artist {artist_id}: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/downloads/history/clear", methods=["POST"])
@login_required
def api_downloads_history_clear():
    """Clear recent Deemon downloads history in /data/downloads_history.json."""
    ok = clear_downloads_history()
    if not ok:
        return jsonify({"status": "error", "ok": False, "error": "Failed to clear history"}), 500
    return jsonify({"status": "ok", "ok": True})

@app.route("/genres")
@app.route("/discover")
def genres_home():
    """Discover page: personalized artist recommendations + compact genre explorer."""
    cfg = load_cfg() if config_exists() else {}
    try:
        recommended_artists = deezer_discover_recommended_artists(cfg=cfg, limit=16)
    except Exception as e:
        print(f"[discover] Failed to load recommended artists: {e}")
        recommended_artists = []
    try:
        genres = deezer_genres() or []
    except Exception as e:
        print(f"[discover] Failed to load genres: {e}")
        genres = []
    return render_template(
        "genres_home.html",
        genres=genres,
        recommended_artists=recommended_artists,
    )

@app.route("/genre/<name>")
def genre_page(name):
    """Build a rich genre view from Deezer data with proper genre filtering."""
    from app_data.deezer import deezer_get
    
    genres = deezer_genres()
    g = find_genre_by_name(name)
    genre_name = g.get("name") if g else (name or "Genre")
    gid = g.get("id") if g else None

    genre_search_terms = [genre_name.lower()]
    
    genre_aliases = {
        'rock': ['rock music', 'rock band', 'classic rock', 'hard rock'],
        'pop': ['pop music', 'popular music', 'pop hits'],
        'hip hop': ['rap', 'hip-hop', 'rap music', 'hip hop music'],
        'electronic': ['edm', 'dance', 'techno', 'house', 'electronic music'],
        'jazz': ['jazz music', 'smooth jazz', 'jazz fusion'],
        'classical': ['classical music', 'orchestra', 'symphony'],
        'country': ['country music', 'nashville', 'country western'],
        'reggae': ['reggae music', 'jamaican music', 'bob marley'],
        'blues': ['blues music', 'rhythm and blues', 'r&b'],
        'folk': ['folk music', 'acoustic', 'singer songwriter'],
        'metal': ['heavy metal', 'death metal', 'black metal', 'metalcore'],
        'punk': ['punk rock', 'punk music'],
        'funk': ['funk music', 'groove'],
        'soul': ['soul music', 'motown'],
        'reggaeton': ['latino', 'latin music', 'spanish music'],
        'afrobeat': ['african music', 'afrobeats', 'african'],
        'world': ['world music', 'ethnic', 'traditional'],
        'ambient': ['ambient music', 'atmospheric', 'chillout'],
        'disco': ['disco music', '70s disco', 'dance music']
    }
    
    genre_lower = genre_name.lower()
    for key, aliases in genre_aliases.items():
        if key in genre_lower or genre_lower in key:
            genre_search_terms.extend(aliases)
            break

    top_artists = []
    if gid:
        try:
            j = deezer_get(f"/genre/{gid}/artists", params={"limit": 50})
            top_artists = j.get("data", [])
        except Exception as e:
            print(f"[genre_page] Genre API failed for {genre_name}: {e}")
    
    if len(top_artists) < 10:
        try:
            all_artists = []
            seen_ids = set()
            
            for search_term in genre_search_terms[:3]:
                try:
                    j = deezer_get("/search/artist", params={
                        "q": search_term, 
                        "limit": 20,
                        "order": "RANKING"
                    })
                    artists = j.get("data", [])
                    
                    for artist in artists:
                        aid = artist.get("id")
                        fans = artist.get("nb_fan", 0)
                        if aid not in seen_ids and fans > 1000:
                            all_artists.append(artist)
                            seen_ids.add(aid)
                            
                except Exception as e:
                    continue
            
            all_artists.sort(key=lambda x: x.get("nb_fan", 0), reverse=True)
            top_artists = all_artists[:30]
        except Exception as e:
            print(f"[genre_page] Enhanced artist search failed: {e}")

    suggested_albums = []
    try:
        if top_artists:
            albums_from_artists = []
            for artist in top_artists[:10]:
                try:
                    artist_id = artist.get("id")
                    j = deezer_get(f"/artist/{artist_id}/albums", params={"limit": 5})
                    artist_albums = j.get("data", [])
                    
                    for album in artist_albums:
                        if not album.get("artist"):
                            album["artist"] = {
                                "id": artist.get("id"),
                                "name": artist.get("name", "Unknown Artist"),
                                "picture": artist.get("picture"),
                                "picture_small": artist.get("picture_small"),
                                "picture_medium": artist.get("picture_medium"),
                                "picture_big": artist.get("picture_big"),
                                "picture_xl": artist.get("picture_xl")
                            }
                        albums_from_artists.append(album)
                        
                except Exception as e:
                    continue
            
            albums_from_artists.sort(key=lambda x: x.get("fans", 0), reverse=True)
            suggested_albums = albums_from_artists[:20]
        
        if len(suggested_albums) < 15:
            try:
                search_term = genre_search_terms[0] + " album"
                j = deezer_get("/search/album", params={
                    "q": search_term, 
                    "limit": 25,
                    "order": "RANKING"
                })
                search_albums = j.get("data", [])
                
                existing_ids = {a.get("id") for a in suggested_albums}
                for album in search_albums:
                    album_id = album.get("id")
                    if album_id not in existing_ids and album.get("fans", 0) > 500:
                        if not album.get("artist"):
                            album["artist"] = {"name": "Unknown Artist", "id": None}
                        suggested_albums.append(album)
                        existing_ids.add(album_id)
                        if len(suggested_albums) >= 25:
                            break
            except Exception as e:
                print(f"[genre_page] Album search failed: {e}")
                
    except Exception as e:
        print(f"[genre_page] Album collection failed: {e}")

    curated_playlists = []
    try:
        playlist_searches = [
            f"{genre_name} playlist",
            f"best {genre_name}",
            f"{genre_name} hits",
            f"top {genre_name}"
        ]
        
        all_playlists = []
        seen_playlist_ids = set()
        
        for search_term in playlist_searches[:2]:
            try:
                j = deezer_get("/search/playlist", params={
                    "q": search_term, 
                    "limit": 15,
                    "order": "RANKING"
                })
                playlists = j.get("data", [])
                
                for playlist in playlists:
                    pid = playlist.get("id")
                    fans = playlist.get("nb_tracks", 0)
                    if pid not in seen_playlist_ids and fans > 10:
                        all_playlists.append(playlist)
                        seen_playlist_ids.add(pid)
                        
            except Exception as e:
                continue
        
        all_playlists.sort(key=lambda x: (x.get("nb_tracks", 0), x.get("fans", 0)), reverse=True)
        curated_playlists = all_playlists[:20]
        
    except Exception as e:
        print(f"[genre_page] Playlist collection failed: {e}")

    featured_artist = top_artists[0] if top_artists else None
    genre_image = None
    if featured_artist:
        genre_image = featured_artist.get("picture_xl") or featured_artist.get("picture_big") or featured_artist.get("picture")

    related_genres = []
    if genres:
        pool = [x for x in genres if (x.get("name") or "").lower() != (genre_name or "").lower()]
        random.shuffle(pool)
        related_genres = pool[:12]

    color_pairs = [
        ("#3a1a6f", "#1a4a6f"), ("#6f1a3a", "#6f4a1a"), ("#1a6f5a", "#1a376f"),
        ("#5a1a6f", "#1a6f6f"), ("#6f1a1a", "#1a6f2e"), ("#1a3a6f", "#5a1a6f")
    ]
    hero_g1, hero_g2 = random.choice(color_pairs)

    return render_template(
        "genre.html",
        genre_name=genre_name,
        featured_artist=featured_artist,
        suggested_albums=suggested_albums,
        top_artists=top_artists,
        curated_playlists=curated_playlists,
        related_genres=related_genres,
        genre_image=genre_image,
        hero_g1=hero_g1,
        hero_g2=hero_g2
    )

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    saved = False
    err = None

    if request.method == "POST":
        action = (request.form.get("__action") or "").strip()
        print(f"[settings] Processing action: {action}")
        
        try:
            if action == "save-general":
                lang = (request.form.get("language") or cfg.get("language") or "en").strip().lower()
                if lang in SUPPORTED_LANGUAGE_CODES:
                    cfg["language"] = lang

                raw_playlists = (request.form.get("featured_playlists") or "").strip()
                if raw_playlists:
                    parts = [p.strip() for p in re.split(r"[,\s]+", raw_playlists) if p.strip()]
                    cfg["featured_playlists"] = parts
                else:
                    cfg["featured_playlists"] = []
                invalidate_home_cache()
                    
            elif action == "save-youtube":
                youtube = cfg.setdefault("youtube", {})
                youtube["base_music_dir"] = request.form.get("youtube_base_dir", DEFAULT_MUSIC_DIR).strip()
                youtube["naming_pattern"] = request.form.get("youtube_naming_pattern", "{artist} - {title}").strip()
                youtube["audio_quality"] = request.form.get("youtube_audio_quality", "192").strip()
                youtube["audio_format"] = request.form.get("youtube_audio_format", "mp3").strip()
                
            elif action == "save-upload":
                upload_cfg = cfg.setdefault("upload", {})
                
                # Music library path
                library_path = request.form.get("music_library_path", DEFAULT_MUSIC_DIR).strip()
                upload_cfg["music_library_path"] = library_path
                
                # Maximum file size
                try:
                    max_size = int(request.form.get("max_file_size_mb", 100))
                    upload_cfg["max_file_size_mb"] = max(1, min(500, max_size))
                except ValueError:
                    upload_cfg["max_file_size_mb"] = 100
                
                # Temporary upload folder
                temp_folder = request.form.get("temp_upload_folder", DEFAULT_UPLOADS_DIR).strip()
                upload_cfg["temp_upload_folder"] = temp_folder
                
                # Allowed extensions
                allowed_extensions = request.form.getlist("allowed_extensions")
                if allowed_extensions:
                    upload_cfg["allowed_extensions"] = allowed_extensions
                else:
                    upload_cfg["allowed_extensions"] = ["mp3"]  # At least MP3 should be allowed

                # Audio processing settings
                wav_processing = upload_cfg.setdefault("wav_processing", {})
                
                # Convert WAV to MP3
                wav_processing["convert_to_mp3"] = request.form.get("convert_wav_to_mp3") == "on"
                
                # Volume normalization
                wav_processing["normalize_volume"] = request.form.get("normalize_volume") == "on"
                
                # Volume adjustment
                try:
                    volume_adjustment = float(request.form.get("volume_adjustment_db", 0))
                    # Validate range
                    volume_adjustment = max(-20, min(20, volume_adjustment))
                    wav_processing["volume_adjustment_db"] = volume_adjustment
                except (ValueError, TypeError):
                    wav_processing["volume_adjustment_db"] = 0.0
                
                print(f"[settings] Saved audio processing settings: {wav_processing}")
                    
            elif action == "save-monitoring":
                auto_releases = request.form.get("auto_new_releases") == "true"
                cfg["auto_new_releases"] = auto_releases
                
            elif action == "save-paths":
                paths = cfg.setdefault("paths", {})
                
                deemon_workdir = (request.form.get("deemon_workdir") or "").strip()
                paths["deemon_workdir"] = deemon_workdir
                
                deemon_log = (request.form.get("deemon_log") or "").strip()
                paths["deemon_log"] = deemon_log
                
                temp_download_folder = (request.form.get("temp_download_folder") or DEFAULT_TEMP_DIR).strip()
                paths["temp_download_folder"] = temp_download_folder
                
            elif action == "save-integrations":
                cfg["deezer_arl"] = (request.form.get("deezer_arl") or "").strip()
                cfg["deemon_check_account_status"] = (
                    request.form.get("deemon_check_account_status") == "true"
                )
                invalidate_home_cache()
                    
            elif action == "save-cache":
                cache_config = cfg.setdefault("cache", {})
                
                try:
                    prewarm_mins = int(request.form.get("prewarm_minutes") or 5)
                    cache_config["prewarm_minutes"] = max(1, min(120, prewarm_mins))
                except ValueError:
                    cache_config["prewarm_minutes"] = 5
                
                try:
                    homepage_refresh_mins = int(request.form.get("homepage_refresh_minutes") or 180)
                    cache_config["homepage_refresh_minutes"] = max(15, min(1440, homepage_refresh_mins))
                except ValueError:
                    cache_config["homepage_refresh_minutes"] = 180
                
                try:
                    homepage_limit = int(request.form.get("homepage_limit") or 12)
                    cache_config["homepage_limit"] = max(5, min(50, homepage_limit))
                except ValueError:
                    cache_config["homepage_limit"] = 12
                
                # Restart scheduler with new cache refresh interval
                try:
                    scheduler.remove_job("refresh_homepage")
                    homepage_refresh_mins = cache_config["homepage_refresh_minutes"]
                    scheduler.add_job(
                        refresh_home_cache_background, 
                        "interval", 
                        minutes=homepage_refresh_mins, 
                        args=[cfg], 
                        id="refresh_homepage", 
                        replace_existing=True
                    )
                    print(f"[settings] Updated homepage cache refresh interval to {homepage_refresh_mins} minutes")
                except Exception as e:
                    print(f"[settings] Failed to update scheduler: {e}")
                    
            elif action == "save-library":
                force_aa = request.form.get("force_album_artist_on_download") == "true"
                cfg.setdefault("library", {})["force_album_artist_on_download"] = force_aa
                set_global_force_album_artist(force_aa)

            elif action == "save-security":
                security = cfg.setdefault("security", {})
                security["require_login"] = request.form.get("require_login") == "true"
                
            elif action == "save-credentials":
                new_username = (request.form.get("new_username") or "").strip()
                new_password = (request.form.get("new_password") or "").strip()
                confirm_password = (request.form.get("confirm_password") or "").strip()
                
                security = cfg.setdefault("security", {})
                users = security.setdefault("users", [])
                
                if not users:
                    users.append({"username": "admin", "password_hash": generate_password_hash("changeme")})
                
                current_user_data = users[0]
                
                if new_password:
                    if new_password != confirm_password:
                        raise ValueError("Passwords do not match")
                    if len(new_password) < 6:
                        raise ValueError("Password must be at least 6 characters long")
                
                if new_username:
                    if len(new_username) < 3:
                        raise ValueError("Username must be at least 3 characters long")
                    if not re.match(r'^[a-zA-Z0-9_-]+$', new_username):
                        raise ValueError("Username can only contain letters, numbers, hyphens, and underscores")
                    current_user_data["username"] = new_username
                
                if new_password:
                    current_user_data["password_hash"] = generate_password_hash(new_password)
                
                if new_username or new_password:
                    save_cfg(cfg)
                    logout_user()
                    return redirect(url_for("login", next=url_for("settings")))
                
            else:
                raw_playlists = (request.form.get("featured_playlists") or "").strip()
                if raw_playlists:
                    parts = [p.strip() for p in re.split(r"[,\s]+", raw_playlists) if p.strip()]
                    cfg["featured_playlists"] = parts

                deemon_workdir = (request.form.get("deemon_workdir") or "").strip()
                if deemon_workdir:
                    cfg.setdefault("paths", {})["deemon_workdir"] = deemon_workdir
            
            save_cfg(cfg)
            sync_deemon_config(cfg)
            prewarm_cache(cfg)
            saved = True
            
        except ValueError as ve:
            err = str(ve)
        except Exception as e:
            print(f"[settings] Error saving: {e}")
            err = f"Unexpected error: {str(e)}"

    _, arl_source = resolve_deezer_arl(cfg)
    notif_cfg = load_notifications_config()
    force_album_artist_on_download = get_global_force_album_artist(cfg)
    return render_template(
        "settings.html",
        cfg=cfg,
        saved=saved,
        error=err,
        arl_source=arl_source,
        notif_cfg=notif_cfg,
        force_album_artist_on_download=force_album_artist_on_download,
        get_tag_library_requirements=get_tag_library_requirements,
    )


@app.route("/api/notifications", methods=["GET", "POST"])
@login_required
def api_notifications():
    """Read or update notification service settings stored in /data/notifications.json."""
    if request.method == "GET":
        return jsonify({"ok": True, "config": load_notifications_config()})
    try:
        payload = request.get_json(silent=True) or {}
        saved_cfg = save_notifications_config(payload)
        return jsonify({"ok": True, "config": saved_cfg})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/notifications/test", methods=["POST"])
@login_required
def api_notifications_test():
    """Send an immediate test notification using submitted or saved configuration."""
    try:
        payload = request.get_json(silent=True)
        override_cfg = payload if isinstance(payload, dict) and payload else None
        all_ok, results, error_msg = send_test_notification(override_cfg=override_cfg)
        if not results and error_msg:
            return jsonify({"ok": False, "error": error_msg, "results": []}), 400
        return jsonify({"ok": all_ok, "results": results, "error": error_msg})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "results": []}), 500


@app.route("/api/artists/<path:artist_key>/metadata-rules", methods=["GET", "POST"])
@login_required
def api_artist_metadata_rules(artist_key):
    """Read or save per-artist Genre & Album Artist metadata rules."""
    cfg = load_cfg() if config_exists() else {}
    if request.method == "GET":
        artist_name = (request.args.get("artist_name") or "").strip()
        rule = get_artist_metadata_rule(artist_key, artist_name=artist_name, cfg=cfg)
        genres = collect_library_genres(cfg=cfg)
        return jsonify({"ok": True, "rule": rule, "genres": genres})

    try:
        payload = request.get_json(silent=True) or {}
        saved_rule = save_artist_metadata_rule(artist_key, payload)
        return jsonify({"ok": True, "rule": saved_rule})
    except ValueError as ve:
        return jsonify({"ok": False, "error": str(ve)}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/artists/<path:artist_key>/apply-metadata-rules", methods=["POST"])
@login_required
def api_apply_artist_metadata_rules(artist_key):
    """Batch-apply ALBUMARTIST and GENRE tags to local files of this artist in /music."""
    try:
        cfg = load_cfg() if config_exists() else {}
        payload = request.get_json(silent=True) or {}
        artist_name = (payload.get("artist_name") or "").strip()
        rule_override = None
        if any(k in payload for k in ("custom_genre", "force_album_artist", "custom_album_artist")):
            # Persist the rule alongside applying so future downloads stay consistent
            saved_rule = save_artist_metadata_rule(artist_key, payload)
            rule_override = saved_rule
        result = apply_rules_to_artist_files(
            artist_key,
            artist_name=artist_name,
            rule_override=rule_override,
            cfg=cfg,
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "modified": 0, "scanned": 0, "errors": [str(e)]}), 500

@app.route("/secrets", methods=["GET", "POST"])
@login_required
def secrets_vault():
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    msg = None
    if request.method == "POST":
        new_arl = (request.form.get("deezer_arl") or "").strip()
        if new_arl:
            cfg["deezer_arl"] = new_arl
            save_cfg(cfg)
            sync_deemon_config(cfg)
            invalidate_home_cache()
            msg = "Deezer ARL saved."
    masked = lambda v: (v[:4] + "..." + "*" * max(0, len(v)-5)) if v else ""
    return render_template("secrets.html", masked_arl=masked(cfg.get("deezer_arl","")), msg=msg)

@app.route("/search")
def search_view():
    from app_data.deezer import deezer_get
    
    q = request.args.get("q","").strip()
    results = {"artists":[], "albums":[], "playlists":[]}
    if q:
        try: 
            results["artists"] = deezer_get("/search/artist", params={"q": q, "limit": 25}).get("data",[])
        except Exception: 
            pass
        try: 
            results["albums"] = deezer_get("/search/album", params={"q": q, "limit": 25}).get("data",[])
        except Exception: 
            pass
        try: 
            results["playlists"] = deezer_get("/search/playlist", params={"q": q, "limit": 25}).get("data",[])
        except Exception: 
            pass
    return render_template("search.html", q=q, results=results)

@app.route("/artist/<aid>")
def artist_page(aid):
    cfg = load_cfg()
    ensure_security_defaults(cfg)

    meta, albums, top, similar = deezer_get_artist(aid)
    artist_name = (meta or {}).get("name", "")
    lib_idx = load_library_index()
    annotate_albums_with_library(artist_name, albums, index=lib_idx, artist_id=aid)
    annotate_tracks_with_library(artist_name, top, index=lib_idx, artist_id=aid)

    # Split into 3 distinct sections matching follow options (Albums, EPs, Singles),
    # deduplicate editions per section, then sort strictly by release_date descending
    all_releases = albums or []
    raw_albums = [
        r for r in all_releases
        if str(r.get("record_type") or "album").strip().lower() not in ("ep", "single")
    ]
    raw_eps = [
        r for r in all_releases
        if str(r.get("record_type") or "").strip().lower() == "ep"
    ]
    raw_singles = [
        r for r in all_releases
        if str(r.get("record_type") or "").strip().lower() == "single"
    ]

    def _sort_releases_desc(items):
        return sorted(
            items,
            key=lambda r: (str(r.get("release_date") or ""), int(r.get("id") or 0)),
            reverse=True,
        )

    artist_albums = _sort_releases_desc(deduplicate_releases(raw_albums))
    artist_eps = _sort_releases_desc(deduplicate_releases(raw_eps))
    artist_singles = _sort_releases_desc(deduplicate_releases(raw_singles))
    artist_lib_stats = get_artist_library_stats(artist_name, artist_id=aid, index=lib_idx)
    artist_lib_size = (
        format_bytes(artist_lib_stats["size_bytes"], lang=get_current_language(cfg))
        if artist_lib_stats.get("size_bytes", 0) > 0
        else ""
    )
    bio_text = (meta or {}).get("bio", "")
    
    try:
        monitored_artists, monitored_playlists = load_monitored()
        MONITOR_CACHE['artists'].update(str(a) for a in monitored_artists)
        MONITOR_CACHE['playlists'].update(str(p) for p in monitored_playlists)
        if not MONITOR_CACHE['artists'] and shutil.which("deemon"):
            refresh_monitors_cache(cfg)
        is_monitored = str(aid) in MONITOR_CACHE['artists']
    except Exception as e:
        print(f"[artist_page] Error checking monitor state: {e}")
        is_monitored = False
        
    artist_release_types = get_artist_release_types(aid)

    return render_template(
        "artist.html",
        meta=meta,
        albums=artist_albums,
        eps=artist_eps,
        singles=artist_singles,
        top=top,
        similar=similar,
        bio=bio_text,
        is_monitored=is_monitored,
        artist_release_types=artist_release_types,
        artist_lib_stats=artist_lib_stats,
        artist_lib_size=artist_lib_size,
    )

@app.route("/album/<aid>")
def album_page(aid):
    meta = deezer_get_album(aid)
    similar = get_similar_albums_for_album(meta)
    lib_idx = load_library_index()
    artist_obj = (meta or {}).get("artist") or {}
    artist_name = artist_obj.get("name", "")
    artist_id = artist_obj.get("id")
    from_artist_id = (request.args.get("artist_id") or "").strip()
    from_artist_name = (request.args.get("artist_name") or "").strip()
    target_artist_id = from_artist_id or (str(artist_id) if artist_id is not None else "")
    target_artist_name = from_artist_name or artist_name
    album_title = (meta or {}).get("title", "")
    tracks = ((meta or {}).get("tracks") or {}).get("data") or []
    if tracks:
        try:
            from app_data.library_scanner import cache_album_track_titles
            cache_album_track_titles(aid, [t.get("title") for t in tracks if isinstance(t, dict)])
        except Exception:
            pass
    annotate_tracks_with_library(
        target_artist_name,
        tracks,
        album_title=album_title,
        index=lib_idx,
        artist_id=target_artist_id or artist_id,
    )
    album_in_library = is_album_in_library(
        target_artist_name,
        album_title,
        index=lib_idx,
        artist_id=target_artist_id or artist_id,
        tracks=tracks,
        album_id=aid,
    )
    if not album_in_library and from_artist_id and target_artist_name != artist_name:
        album_in_library = is_album_in_library(
            artist_name,
            album_title,
            index=lib_idx,
            artist_id=artist_id,
            tracks=tracks,
            album_id=aid,
        )
    return render_template(
        "album.html",
        meta=meta,
        similar_albums=similar,
        album_in_library=album_in_library,
        target_artist_id=target_artist_id,
        target_artist_name=target_artist_name,
    )

@app.route("/playlist/<pid>")
def playlist_page(pid):
    meta, tracks = deezer_get_playlist(pid)
    return render_template("playlist1.html", meta=meta, tracks=tracks)

@app.route("/login", methods=["GET","POST"])
def login():
    if not config_exists():
        return redirect(url_for("welcome"))
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    err = None

    if request.method == "POST":
        uname = (request.form.get("username") or "").strip()
        pw = request.form.get("password") or ""
        otp = (request.form.get("otp") or "").strip()
        
        user = verify_user_credentials(uname, pw, cfg)
        
        if user:
            if cfg["security"].get("twofa_enabled"):
                secret = cfg["security"].get("twofa_secret") or ""
                try:
                    totp = pyotp.TOTP(secret)
                    if not otp or not totp.verify(otp, valid_window=1):
                        err = "Invalid or missing 2FA code."
                    else:
                        login_user(User(uname))
                        return redirect(request.args.get("next") or url_for("home"))
                except Exception:
                    err = "2FA misconfigured."
            else:
                login_user(User(uname))
                return redirect(request.args.get("next") or url_for("home"))
        else:
            err = "Invalid username or password."

    return render_template(
        "login.html",
        twofa_enabled=cfg.get("security", {}).get("twofa_enabled", False),
        error=err
    )

@app.route("/logout")
def logout():
    logout_user()
    return redirect(url_for("login"))

# ---------------------------------------------------------------------------------
# API Routes

@app.route("/api/youtube/download", methods=["POST"])
def api_youtube_download():
    """Enhanced download with custom cover support"""
    try:
        data = request.json or {}
        url = (data.get("url") or "").strip()
        
        if not url:
            return jsonify({"ok": False, "error": "Please enter a YouTube URL"}), 400
        
        if not data.get("artist"):
            return jsonify({"ok": False, "error": "Artist name is required"}), 400
            
        if not data.get("track_name"):
            return jsonify({"ok": False, "error": "Track name is required"}), 400
        
        tags = {
            "artist": data.get("artist", "Unknown Artist"),
            "album": data.get("album", "Unknown Album"),
            "track_name": data.get("track_name", "Untitled"),
            "album_artist": data.get("album_artist", ""),
            "genre": data.get("genre", ""),
            "year": data.get("year", "")
        }
        
        cover_mode = data.get("cover_mode", "youtube")
        youtube_thumb_url = data.get("youtube_thumb_url")
        trim_start = data.get("trim_start")
        trim_end = data.get("trim_end")
        
        cover_file_data = None
        if cover_mode == "upload" and data.get("custom_cover_data"):
            cover_file_data = data.get("custom_cover_data")
        
        result = download_youtube_with_tags(
            url, tags, cover_mode, youtube_thumb_url, 
            trim_start, trim_end, cover_file_data
        )
        
        if not result.get("ok"):
            notify_event(
                "import_failed",
                "Deemarr — YouTube download failed",
                f"{tags['artist']} - {tags['track_name']}: {result.get('error', 'Unknown error')}",
            )
            return jsonify(result), 400

        notify_event(
            "import_complete",
            "Deemarr — YouTube download completed",
            f"Downloaded: {tags['artist']} - {tags['track_name']}",
        )
        return jsonify(result)
        
    except Exception as e:
        notify_event("import_failed", "Deemarr — YouTube download failed", f"Server error: {str(e)[:200]}")
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/youtube/download-playlist", methods=["POST"])
def api_youtube_download_playlist():
    """Download YouTube playlist"""
    try:
        data = request.json or {}
        url = (data.get("url") or "").strip()
        
        if not url:
            return jsonify({"ok": False, "error": "Please enter a YouTube playlist URL"}), 400
        
        if not data.get("artist"):
            return jsonify({"ok": False, "error": "Artist name is required"}), 400
        
        cover_mode = data.get("cover_mode", "youtube")
        
        result = download_youtube_playlist(url, data, cover_mode)
        
        if not result.get("ok"):
            notify_event(
                "import_failed",
                "Deemarr — YouTube playlist failed",
                f"{data.get('artist')} ({url}): {result.get('error', 'Unknown error')}",
            )
            return jsonify(result), 400

        pl_label = f"{data.get('artist')} - {data.get('album')}" if data.get('album') else data.get('artist')
        notify_event(
            "import_complete",
            "Deemarr — YouTube playlist completed",
            f"Downloaded playlist: {pl_label}",
        )
        return jsonify(result)
        
    except Exception as e:
        notify_event("import_failed", "Deemarr — YouTube playlist failed", f"Server error: {str(e)[:200]}")
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/youtube/upload-cover", methods=["POST"])
def api_upload_cover():
    """Handle cover art file uploads"""
    import base64
    
    try:
        if 'cover_file' not in request.files:
            return jsonify({"ok": False, "error": "No file uploaded"}), 400
        
        file = request.files['cover_file']
        if file.filename == '':
            return jsonify({"ok": False, "error": "No file selected"}), 400
        
        if not file.content_type.startswith('image/'):
            return jsonify({"ok": False, "error": "File must be an image"}), 400
        
        file.seek(0, 2)
        size = file.tell()
        file.seek(0)
        
        if size > 10 * 1024 * 1024:
            return jsonify({"ok": False, "error": "File must be smaller than 10MB"}), 400
        
        file_data = file.read()
        encoded_data = base64.b64encode(file_data).decode('utf-8')
        
        mime_type = file.content_type
        data_url = f"data:{mime_type};base64,{encoded_data}"
        
        return jsonify({
            "ok": True,
            "data_url": data_url,
            "size": size,
            "mime_type": mime_type
        })
        
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Upload failed: {str(e)}"
        }), 500

@app.route("/api/youtube/metadata", methods=["POST"])
def api_youtube_metadata():
    """Get YouTube video metadata with enhanced playlist support"""
    try:
        data = request.json or {}
        url = (data.get("url") or "").strip()
        
        if not url:
            return jsonify({"ok": False, "error": "Please enter a YouTube URL"}), 400
        
        if not ("youtube.com/watch" in url or "youtu.be/" in url or "youtube.com/playlist" in url):
            return jsonify({"ok": False, "error": "Invalid YouTube URL format"}), 400
        
        result = get_youtube_metadata(url)
        
        if not result.get("ok"):
            return jsonify(result), 400
            
        return jsonify(result)
        
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/youtube/downloads", methods=["GET"])
@login_required
def api_youtube_downloads():
    """Get list of recent YouTube downloads"""
    try:
        limit = request.args.get('limit', 20, type=int)
        downloads = get_recent_youtube_downloads(limit)
        
        return jsonify({
            "ok": True,
            "downloads": downloads
        })
        
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/youtube/download/<int:download_id>", methods=["GET"])
@login_required
def api_youtube_download_file(download_id):
    """Download a specific YouTube file by ID"""
    try:
        downloads = get_recent_youtube_downloads(100)  # Get more to find the ID
        download = None
        
        for d in downloads:
            if d.get("id") == download_id:
                download = d
                break
        
        if not download:
            return jsonify({"ok": False, "error": "Download not found"}), 404
        
        file_path = download.get("file_path")
        
        # Handle demo files differently
        if file_path and file_path.startswith("/demo"):
            return jsonify({
                "ok": False,
                "error": "This is a demo file",
                "suggestion": "This is demo data to show the interface. In a real setup, this would download the actual music file from your local storage.",
                "download_info": {
                    "title": download.get("title"),
                    "artist": download.get("artist"),
                    "url": download.get("url")
                }
            }), 404
        
        if not file_path or not os.path.exists(file_path):
            # If file doesn't exist, return the download info so user can re-download
            return jsonify({
                "ok": False, 
                "error": "File no longer exists on disk",
                "suggestion": "The original file has been moved or deleted. You can re-download it using the YouTube URL.",
                "download_info": {
                    "title": download.get("title"),
                    "artist": download.get("artist"),
                    "url": download.get("url")
                }
            }), 404
        
        filename = download.get("filename", os.path.basename(file_path))
        
        # Return file as download
        return send_file(
            file_path,
            as_attachment=True,
            download_name=filename,
            mimetype='audio/mpeg'
        )
        
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/youtube/downloads/clear", methods=["POST"])
@login_required  
def api_youtube_clear_downloads():
    """Clear YouTube download history"""
    try:
        success = clear_download_history()
        
        if success:
            return jsonify({"ok": True, "message": "Download history cleared"})
        else:
            return jsonify({"ok": False, "error": "Failed to clear history"}), 500
            
    except Exception as e:
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)[:200]}"
        }), 500

@app.route("/api/artist-image/<artist_id>")
def api_artist_image(artist_id):
    """
    Fetch artist image directly from Deezer
    """
    import requests
    from flask import Response

    try:
        from app_data.deezer import deezer_get
        artist_data = deezer_get(f"/artist/{artist_id}")

        img_url = (
            (artist_data or {}).get("picture_xl")
            or (artist_data or {}).get("picture_big")
            or (artist_data or {}).get("picture_medium")
        )
        if img_url:
            img_response = requests.get(img_url, timeout=10)
            if img_response.status_code == 200:
                return Response(
                    img_response.content,
                    mimetype=img_response.headers.get('Content-Type', 'image/jpeg')
                )
    except Exception as e:
        print(f"[api_artist_image] Deezer fetch failed for {artist_id}: {e}")

    return Response("Image not found", status=404)

@app.route("/api/library/status", methods=["GET"])
@login_required
def api_library_status():
    """Return status and counts of the last local music library scan."""
    status = get_library_status()
    try:
        cfg = load_cfg() if config_exists() else {}
        lang = get_current_language(cfg)
    except Exception:
        lang = "en"
    size_bytes = int((status.get("counts") or {}).get("size_bytes", 0))
    status["disk_formatted"] = format_bytes(size_bytes, lang=lang)
    return jsonify({"ok": True, "status": status})


@app.route("/api/library/scan", methods=["POST"])
@login_required
def api_library_scan():
    """Start a non-blocking read-only local music library scan (full or incremental)."""
    try:
        cfg = load_cfg()
        music_dir = (
            cfg.get("upload", {}).get("music_library_path")
            or cfg.get("youtube", {}).get("base_music_dir")
            or DEFAULT_MUSIC_DIR
        )
        payload = request.get_json(silent=True) or {}
        mode = str(payload.get("mode") or request.args.get("mode") or "full").strip().lower()
        incremental = (mode == "incremental")
        started, status = start_library_scan(music_dir=music_dir, incremental=incremental)
        if not started:
            return jsonify({
                "ok": False,
                "error": "A library scan is already running",
                "status": status,
            }), 409
        return jsonify({"ok": True, "status": status}), 202
    except Exception as e:
        print(f"[api_library_scan] Error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/library/refresh", methods=["POST"])
@login_required
def api_library_refresh():
    """Start a fast incremental (differential) local library refresh scan."""
    try:
        cfg = load_cfg()
        music_dir = (
            cfg.get("upload", {}).get("music_library_path")
            or cfg.get("youtube", {}).get("base_music_dir")
            or DEFAULT_MUSIC_DIR
        )
        started, status = start_library_scan(music_dir=music_dir, incremental=True)
        if not started:
            return jsonify({
                "ok": False,
                "error": "A library scan is already running",
                "status": status,
            }), 409
        return jsonify({"ok": True, "status": status}), 202
    except Exception as e:
        print(f"[api_library_refresh] Error: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/download", methods=["POST"])
def api_download():
    from datetime import timezone
    from app_data.monitoring import (
        _is_deemix_download_successful,
        _find_downloaded_audio_files,
        _NO_AUDIO_DOWNLOADED_ERROR,
        _ANSI_ESCAPE_RE,
        is_deemon_activity_active,
        begin_deemon_activity,
        update_deemon_activity_from_line,
        update_deemon_activity_progress,
        finish_deemon_activity,
    )

    data = request.json or {}
    url = (data.get("url") or "").strip()
    force = bool(data.get("force", False))
    target_artist_id = str(data.get("artist_id") or data.get("target_artist_id") or "").strip() or None
    target_artist_name = (data.get("artist_name") or data.get("target_artist_name") or "").strip()
    if not url:
        return jsonify({"ok": False, "error": "Missing url"}), 400

    cfg = load_cfg()
    if target_artist_id and not target_artist_name:
        try:
            rule = get_artist_metadata_rule(target_artist_id, cfg=cfg)
            if isinstance(rule, dict) and rule.get("artist_name") and str(rule["artist_name"]).strip() != target_artist_id:
                target_artist_name = str(rule["artist_name"]).strip()
        except Exception:
            pass
        if not target_artist_name:
            try:
                from app_data.deezer import deezer_get
                a_meta = deezer_get(f"/artist/{target_artist_id}", timeout=6) or {}
                target_artist_name = (a_meta.get("name") or "").strip()
            except Exception:
                pass

    label = url
    deezer_artist_name = ""
    resolved_artist_name = target_artist_name
    resolved_artist_id = target_artist_id
    resolved_title = ""
    resolved_cover_url = ""
    resolved_nb_tracks = 0

    m_alb = re.search(r"deezer\.com/(?:[a-z]{2}/)?album/(\d+)", url)
    m_trk = re.search(r"deezer\.com/(?:[a-z]{2}/)?track/(\d+)", url)
    m_art = re.search(r"deezer\.com/(?:[a-z]{2}/)?artist/(\d+)", url)

    if m_alb:
        try:
            album_meta = deezer_get_album(m_alb.group(1))
            artist_obj = (album_meta or {}).get("artist") or {}
            deezer_artist_name = (artist_obj.get("name") or "").strip()
            deezer_artist_id = artist_obj.get("id")
            if not resolved_artist_name:
                resolved_artist_name = deezer_artist_name
            if not resolved_artist_id and deezer_artist_id is not None:
                resolved_artist_id = str(deezer_artist_id)
            resolved_title = ((album_meta or {}).get("title") or "").strip()
            resolved_cover_url = (
                (album_meta or {}).get("cover_medium")
                or (album_meta or {}).get("cover_big")
                or (album_meta or {}).get("cover")
                or (album_meta or {}).get("cover_xl")
                or ""
            )
            try:
                resolved_nb_tracks = int((album_meta or {}).get("nb_tracks") or 0)
            except (TypeError, ValueError):
                resolved_nb_tracks = 0
            if resolved_artist_name and resolved_title:
                label = f"{resolved_artist_name} — {resolved_title}"
            elif resolved_title:
                label = resolved_title
            if not force and is_album_in_library(
                resolved_artist_name,
                resolved_title,
                artist_id=resolved_artist_id,
                album_id=m_alb.group(1),
            ):
                print(f"[api_download] Skipping album already in library: {label}")
                return jsonify({
                    "ok": True,
                    "skipped": True,
                    "in_library": True,
                    "label": label,
                    "message": f"Album '{resolved_title}' by {resolved_artist_name} is already in your local library."
                })
        except Exception as e:
            print(f"[api_download] Album metadata/library check warning: {e}")
    elif m_trk:
        try:
            from app_data.deezer import deezer_get
            tr_meta = deezer_get(f"/track/{m_trk.group(1)}", timeout=6) or {}
            artist_obj = tr_meta.get("artist") or {}
            alb_obj = tr_meta.get("album") or {}
            deezer_artist_name = (artist_obj.get("name") or "").strip()
            deezer_artist_id = artist_obj.get("id")
            if not resolved_artist_name:
                resolved_artist_name = deezer_artist_name
            if not resolved_artist_id and deezer_artist_id is not None:
                resolved_artist_id = str(deezer_artist_id)
            resolved_title = (tr_meta.get("title") or "").strip()
            resolved_cover_url = (
                alb_obj.get("cover_medium")
                or alb_obj.get("cover_big")
                or alb_obj.get("cover")
                or ""
            )
            resolved_nb_tracks = 1
            if resolved_artist_name and resolved_title:
                label = f"{resolved_artist_name} — {resolved_title}"
            elif resolved_title:
                label = resolved_title
        except Exception as e:
            print(f"[api_download] Track metadata warning: {e}")

    if m_art and not resolved_artist_id:
        resolved_artist_id = m_art.group(1)

    lang = get_current_language(cfg)
    start_ts = time.time()
    streamed_tracks = {"count": 0}
    should_track_activity = not is_deemon_activity_active()

    def _on_manual_line(line):
        if should_track_activity:
            update_deemon_activity_from_line(line)
        low_ln = _ANSI_ESCAPE_RE.sub("", str(line or "")).lower()
        if "track downloaded." in low_ln:
            streamed_tracks["count"] += 1
            if should_track_activity:
                pct = (
                    min(99, int((streamed_tracks["count"] / resolved_nb_tracks) * 100))
                    if resolved_nb_tracks > 0
                    else None
                )
                update_deemon_activity_progress(
                    status="downloading",
                    artist=resolved_artist_name,
                    title=resolved_title or label,
                    item=label,
                    progress=pct,
                    downloaded_count=streamed_tracks["count"],
                    action="manual download",
                )

    if should_track_activity:
        begin_deemon_activity("manual download", initial_status="downloading")
        update_deemon_activity_progress(
            status="downloading",
            artist=resolved_artist_name,
            title=resolved_title or label,
            item=label,
            progress=0 if resolved_nb_tracks > 0 else None,
            downloaded_count=0,
            action="manual download",
        )

    code = 1
    out = ""
    err = ""
    dl_ok = False
    err_detail = ""
    activity_finished = False
    try:
        # For full artist downloads, deduplicate editions (Clean/Explicit, Standard/Deluxe)
        # before invoking deemix so duplicate releases aren't downloaded back-to-back.
        if m_art:
            artist_urls_to_download = []
            try:
                art_meta, art_releases, _, _ = deezer_get_artist(resolved_artist_id)
                resolved_artist_name = (art_meta or {}).get("name", "") or resolved_artist_name
                if resolved_artist_name:
                    label = resolved_artist_name
                if art_releases:
                    lib_idx = load_library_index()
                    annotate_albums_with_library(
                        resolved_artist_name, art_releases, index=lib_idx, artist_id=resolved_artist_id
                    )
                    deduped = deduplicate_releases(art_releases)
                    if not force:
                        deduped = [r for r in deduped if not r.get("in_library")]
                        if not deduped:
                            if should_track_activity:
                                finish_deemon_activity(
                                    status="idle",
                                    action="manual download",
                                    already_recorded_count=0,
                                    record_empty_scan=False,
                                )
                                activity_finished = True
                            return jsonify({
                                "ok": True,
                                "skipped": True,
                                "in_library": True,
                                "label": label,
                                "message": f"All releases by {label} are already in your local library.",
                            })
                    artist_urls_to_download = [
                        f"https://www.deezer.com/album/{r['id']}"
                        for r in deduped
                        if r.get("id")
                    ]
            except Exception as e:
                print(f"[api_download] Artist deduplication warning: {e}")

            if artist_urls_to_download:
                arl = get_effective_deezer_arl(cfg)
                all_out = []
                all_err = []
                code = 0
                for album_url in artist_urls_to_download:
                    c, o, e_out = deemix_download(album_url, arl, cfg, on_line=_on_manual_line)
                    if o:
                        all_out.append(o)
                    if e_out:
                        all_err.append(e_out)
                    if c != 0:
                        code = c
                out = "\n".join(all_out)
                err = "\n".join(all_err)
            else:
                code, out, err = deemix_download(url, get_effective_deezer_arl(cfg), cfg, on_line=_on_manual_line)
        else:
            code, out, err = deemix_download(url, get_effective_deezer_arl(cfg), cfg, on_line=_on_manual_line)

        combined_out = _ANSI_ESCAPE_RE.sub(
            "",
            "\n".join(part.strip() for part in (out, err) if part and part.strip()),
        ).strip()
        disk_audio_count, _, _ = _find_downloaded_audio_files(start_ts, cfg=cfg)
        dl_analysis = analyze_deemon_output(code, stdout=out, stderr=err, action=f"manual download {label}")
        dl_ok = _is_deemix_download_successful(
            code,
            combined_out,
            dl_analysis,
            downloaded_files_count=disk_audio_count,
        )
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        tracks_count = (disk_audio_count or streamed_tracks["count"] or resolved_nb_tracks) if dl_ok else 0
        if dl_ok:
            err_detail = ""
        elif dl_analysis.get("error_type") == "arl":
            err_detail = dl_analysis.get("message") or (combined_out[-600:] if combined_out else _NO_AUDIO_DOWNLOADED_ERROR)
        elif disk_audio_count <= 0 and (
            code == 0 or _is_deemix_download_successful(code, combined_out, dl_analysis)
        ):
            err_detail = _NO_AUDIO_DOWNLOADED_ERROR
        else:
            err_detail = combined_out[-600:] if combined_out else (dl_analysis.get("message") or f"exit {code}")

        # Persist manual download entry in /data/downloads_history.json
        base_title = resolved_title or label
        title_display = f"{base_title} ({tracks_count} pistes)" if (dl_ok and tracks_count > 0) else base_title
        append_downloads_history([{
            "timestamp": now_iso,
            "date": now_iso,
            "artist": resolved_artist_name or "Deemon",
            "artist_id": str(resolved_artist_id) if resolved_artist_id else "",
            "title": title_display,
            "cover_url": resolved_cover_url,
            "tracks_count": tracks_count,
            "track_count": tracks_count,
            "status": "ok" if dl_ok else "error",
            "error": err_detail,
            "source": "manual",
            "action": "manual download",
        }])

        if should_track_activity:
            finish_deemon_activity(
                status="idle" if dl_ok else "error",
                error=None if dl_ok else err_detail,
                dl_info=None,
                action="manual download",
                already_recorded_count=1 if dl_ok else 0,
                record_empty_scan=False,
            )
            activity_finished = True

        if dl_ok:
            apply_rules_after_download(
                artist_name=resolved_artist_name,
                artist_id=resolved_artist_id,
                source_artist_name=deezer_artist_name,
                since_ts=start_ts,
                cfg=cfg,
            )
            if resolved_artist_name:
                try:
                    rescan_artist_folder(
                        resolved_artist_name,
                        artist_id=resolved_artist_id,
                        cfg=cfg,
                    )
                except Exception as e:
                    print(f"[api_download] rescan_artist_folder warning: {e}")
            notify_event(
                "import_complete",
                translate("downloads.notif_complete_title", lang=lang),
                translate("downloads.toast_downloaded", lang=lang, item=label),
            )
        else:
            notify_event(
                "import_failed",
                translate("downloads.notif_failed_title", lang=lang),
                f"{translate('downloads.toast_failed', lang=lang, item=label)}: {err_detail[:200]}",
            )
        return jsonify({
            "ok": dl_ok,
            "label": label,
            "artist": resolved_artist_name,
            "title": resolved_title,
            "stdout": out[-2000:],
            "stderr": err[-2000:],
        })
    except Exception as exc:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        exc_msg = str(exc)[:260]
        try:
            append_downloads_history([{
                "timestamp": now_iso,
                "date": now_iso,
                "artist": resolved_artist_name or "Deemon",
                "artist_id": str(resolved_artist_id) if resolved_artist_id else "",
                "title": resolved_title or label,
                "cover_url": resolved_cover_url,
                "tracks_count": 0,
                "track_count": 0,
                "status": "error",
                "error": exc_msg,
                "source": "manual",
                "action": "manual download",
            }])
        except Exception:
            pass
        if should_track_activity and not activity_finished:
            finish_deemon_activity(
                status="error",
                error=exc_msg,
                dl_info=None,
                action="manual download",
                already_recorded_count=0,
                record_empty_scan=False,
            )
            activity_finished = True
        return jsonify({"ok": False, "error": exc_msg}), 500
    finally:
        if should_track_activity and not activity_finished:
            finish_deemon_activity(
                status="idle",
                action="manual download",
                already_recorded_count=1 if dl_ok else 0,
                record_empty_scan=False,
            )

@app.route("/api/download-playlist-as-album", methods=["POST"])
def api_download_playlist_as_album():
    """Download playlist as album with proper metadata handling"""
    try:
        data = request.json or {}
        
        playlist_id = data.get("playlist_id")
        album_name = (data.get("album_name") or "").strip()
        artist_name = (data.get("artist_name") or "").strip()
        tracks = data.get("tracks", [])
        
        if not playlist_id:
            return jsonify({"ok": False, "error": "Playlist ID is required"}), 400
        
        if not album_name or not artist_name:
            return jsonify({"ok": False, "error": "Album name and artist name are required"}), 400
        
        genre = (data.get("genre") or "").strip()
        year = data.get("year")
        album_art_data = data.get("album_art_data")
        
        # Fetch playlist metadata to get cover art and description
        from app_data.deezer import deezer_get_playlist
        try:
            print(f"[api_download_playlist_as_album] Fetching playlist metadata for ID: {playlist_id}")
            playlist_meta, tracks = deezer_get_playlist(playlist_id)
        except Exception as e:
            print(f"[api_download_playlist_as_album] Failed to fetch playlist metadata: {e}")
            playlist_meta = None
        
        playlist_url = f"https://www.deezer.com/playlist/{playlist_id}"
        
        print(f"[api_download_playlist_as_album] Starting enhanced album download")
        print(f"[api_download_playlist_as_album] Album: '{album_name}' by '{artist_name}'")
        
        start_ts = time.time()
        result = download_playlist_as_album_enhanced(
            playlist_url=playlist_url,
            album_name=album_name,
            artist_name=artist_name,
            genre=genre,
            year=year,
            album_art_data=album_art_data,
            playlist_meta=playlist_meta
        )
        
        if not result.get("ok"):
            notify_event(
                "import_failed",
                "Deemarr — Playlist import failed",
                f"{artist_name} - {album_name}: {result.get('error', 'Unknown error')}",
            )
            return jsonify(result), 400

        apply_rules_after_download(artist_name=artist_name, since_ts=start_ts, cfg=load_cfg())
        notify_event(
            "import_complete",
            "Deemarr — Playlist imported",
            f"Imported playlist as album: {artist_name} - {album_name}",
        )
        return jsonify(result)
        
    except Exception as e:
        print(f"[api_download_playlist_as_album] Exception: {str(e)}")
        notify_event("import_failed", "Deemarr — Playlist import failed", f"Server error: {str(e)[:200]}")
        return jsonify({
            "ok": False,
            "error": f"Server error: {str(e)}"
        }), 500

@app.route("/api/refresh_cache", methods=["POST"])
def api_refresh_cache():
    """Called from base.html to rebuild homepage cache on demand."""
    cfg = load_cfg()
    prewarm_cache(cfg)
    return jsonify({"ok": True, "refreshed_at": datetime.now().isoformat(timespec="seconds")})

@app.route("/api/deezer/search-artist", methods=["GET"])
@login_required
def api_deezer_search_artist():
    """Search Deezer artists for manual ID disambiguation (homonyms)."""
    from app_data.deezer import deezer_get
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"ok": True, "results": []})
    try:
        res = deezer_get("/search/artist", params={"q": q, "limit": 8}, timeout=8)
        items = []
        for a in (res or {}).get("data") or []:
            if not a or not a.get("id"):
                continue
            items.append({
                "id": a["id"],
                "name": a.get("name") or "",
                "picture_small": a.get("picture_small") or a.get("picture") or "",
                "nb_fan": int(a.get("nb_fan") or 0),
                "nb_album": int(a.get("nb_album") or 0),
            })
        return jsonify({"ok": True, "results": items})
    except Exception as e:
        print(f"[api_deezer_search_artist] Error searching '{q}': {e}")
        return jsonify({"ok": False, "error": str(e), "results": []}), 502


@app.route("/api/library/artist-override", methods=["POST"])
@login_required
def api_library_artist_override():
    """Save a manual artist -> Deezer ID override and swap monitoring if old ID was monitored."""
    data = request.json or {}
    artist_name = (data.get("name") or "").strip()
    deezer_id = str(data.get("deezer_id") or "").strip()

    if not artist_name or not deezer_id.isdigit():
        return jsonify({"ok": False, "error": "Valid artist name and numeric deezer_id are required"}), 400

    try:
        norm_name, new_id, old_id = save_artist_override(artist_name, deezer_id)
    except ValueError as ve:
        return jsonify({"ok": False, "error": str(ve)}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

    # If the artist was already monitored under a different old_id, cleanly replace it
    replaced_monitor = False
    try:
        monitored_artists_raw, _ = load_monitored()
        monitored_set = {str(a) for a in monitored_artists_raw} | set(MONITOR_CACHE.get("artists") or set())
        if old_id and old_id != new_id and old_id in monitored_set:
            with app.test_request_context("/api/monitor", method="POST", json={"kind": "artist", "target": old_id, "action": "remove"}):
                api_monitor()
            with app.test_request_context("/api/monitor", method="POST", json={"kind": "artist", "target": new_id, "action": "add"}):
                api_monitor()
            replaced_monitor = True
    except Exception as e:
        print(f"[api_library_artist_override] Monitor swap warning: {e}")

    # Update artist name cache if Deezer name available
    try:
        from app_data.deezer import deezer_get
        dz = deezer_get(f"/artist/{new_id}", timeout=5)
        if dz and dz.get("name"):
            nc = _load_artist_name_cache()
            nc[new_id] = dz["name"]
            _save_artist_name_cache(nc)
    except Exception:
        pass

    return jsonify({
        "ok": True,
        "norm_name": norm_name,
        "deezer_id": new_id,
        "old_id": old_id,
        "manual_override": True,
        "replaced_monitor": replaced_monitor,
    })


@app.route("/api/monitor/by-name", methods=["POST"])
@login_required
def api_monitor_by_name():
    """Resolve a local library artist name to a Deezer ID (if needed) and add/remove monitoring."""
    from app_data.deezer import deezer_get
    from app_data.library_scanner import normalize_name
    from app_data.constants import LIBRARY_INDEX_PATH

    data = request.json or {}
    artist_name = (data.get("name") or "").strip()
    deezer_id = str(data.get("deezer_id") or "").strip()
    action = (data.get("action") or "add").strip().lower()
    release_types = data.get("release_types")

    if not artist_name and not deezer_id:
        return jsonify({"ok": False, "error": "Missing artist name or ID"}), 400
    if action not in ("add", "remove", "update"):
        return jsonify({"ok": False, "error": f"Unsupported action: {action}"}), 400

    # Check persistent manual overrides first (never overridden by automatic matching)
    if not deezer_id and artist_name:
        overrides = load_artist_overrides()
        ov = overrides.get(normalize_name(artist_name))
        if ov:
            deezer_id = str(ov)

    # Resolve Deezer artist ID if not already known
    if not deezer_id:
        try:
            res = deezer_get("/search/artist", params={"q": artist_name, "limit": 5}, timeout=8)
            candidates = (res or {}).get("data") or []
            target_norm = normalize_name(artist_name)
            chosen = None
            for cand in candidates:
                if normalize_name(cand.get("name", "")) == target_norm:
                    chosen = cand
                    break
            if chosen is None and candidates:
                chosen = candidates[0]
            if not chosen or not chosen.get("id"):
                return jsonify({"ok": False, "error": f"Artist not found on Deezer: {artist_name}"}), 404
            deezer_id = str(chosen["id"])

            # Cache resolved deezer_id in library_index.json for future fast toggles
            try:
                lib_idx = load_library_index()
                if target_norm in (lib_idx.get("artists") or {}):
                    lib_idx["artists"][target_norm]["deezer_id"] = deezer_id
                    tmp = f"{LIBRARY_INDEX_PATH}.tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        import json
                        json.dump(lib_idx, f, indent=2, ensure_ascii=False)
                    os.replace(tmp, LIBRARY_INDEX_PATH)
            except Exception as cache_err:
                print(f"[api_monitor_by_name] Failed to cache deezer_id: {cache_err}")
        except Exception as e:
            print(f"[api_monitor_by_name] Deezer lookup failed for '{artist_name}': {e}")
            return jsonify({"ok": False, "error": f"Deezer lookup failed for {artist_name}: {str(e)}"}), 502

    # Reuse /api/monitor logic via internal call
    monitor_payload = {"kind": "artist", "target": deezer_id, "action": action}
    if release_types is not None:
        monitor_payload["release_types"] = release_types
    with app.test_request_context(
        "/api/monitor",
        method="POST",
        json=monitor_payload,
    ):
        resp = api_monitor()
    if isinstance(resp, tuple):
        response_obj, status_code = resp
    else:
        response_obj, status_code = resp, 200
    payload = response_obj.get_json(silent=True) or {}
    payload["deezer_id"] = deezer_id
    return jsonify(payload), status_code


@app.route("/api/monitor", methods=["POST"])
def api_monitor():
    """Add/update/remove artist or playlist monitoring via 'deemon monitor' CLI or monitored.json."""
    data = request.json or {}
    kind = (data.get("kind") or "artist").strip().lower()
    target = (data.get("target") or "").strip()
    action = (data.get("action") or "add").strip().lower()
    raw_release_types = data.get("release_types")

    if not target:
        return jsonify({"ok": False, "error": "Missing target"}), 400
    if kind not in ("artist", "playlist"):
        return jsonify({"ok": False, "error": f"Unsupported monitor kind: {kind}"}), 400
    if action not in ("add", "remove", "update"):
        return jsonify({"ok": False, "error": f"Unsupported monitor action: {action}"}), 400

    # Normalize entity ID for cache/storage comparison
    if kind == "artist":
        m = re.search(r"/artist/(\d+)", target) or re.search(r"(\d+)", target)
        entity_id = m.group(1) if m else target
    else:
        m = re.search(r"/playlist/(\d+)", target) or re.search(r"^(\d+)$", target)
        entity_id = m.group(1) if m else target

    norm_release_types = normalize_release_types(raw_release_types) if kind == "artist" else None
    print(f"[api_monitor] {action} {kind} target={target} entity_id={entity_id} release_types={norm_release_types}")

    try:
        cfg = load_cfg()
        monitored_artists, monitored_playlists = load_monitored()
        MONITOR_CACHE["artists"].update(str(a) for a in monitored_artists)
        MONITOR_CACHE["playlists"].update(str(p) for p in monitored_playlists)

        cache_key = "artists" if kind == "artist" else "playlists"
        was_monitored = entity_id in MONITOR_CACHE[cache_key]

        # Idempotent handling: already monitored (without release_types update) or already removed
        if action == "add" and was_monitored and raw_release_types is None:
            return jsonify({
                "ok": True,
                "already_monitored": True,
                "release_types": get_artist_release_types(entity_id) if kind == "artist" else None,
                "message": f"{kind.capitalize()} {entity_id} is already monitored",
                "stdout": "",
                "stderr": ""
            })
        if action == "remove" and not was_monitored:
            return jsonify({
                "ok": True,
                "already_removed": True,
                "message": f"{kind.capitalize()} {entity_id} is not monitored",
                "stdout": "",
                "stderr": ""
            })

        deemon_bin = shutil.which("deemon")
        out = ""
        err = ""
        already_monitored = False
        effective_action = "add" if action == "update" else action

        if deemon_bin:
            if kind == "artist":
                code, out, err = monitor_artist(
                    target,
                    action=effective_action,
                    cfg=cfg,
                    release_types=norm_release_types if effective_action != "remove" else None,
                )
            else:
                code, out, err = monitor_playlist(target, action=effective_action, cfg=cfg)

            combined = f"{out or ''}\n{err or ''}".strip()
            combined_lower = combined.lower()

            if code != 0:
                print(f"[api_monitor] deemon failed (code={code}) for {action} {kind} {entity_id}")
                if out:
                    print(f"[api_monitor] stdout:\n{out}")
                if err:
                    print(f"[api_monitor] stderr:\n{err}")

                # Treat "already monitored" CLI responses as idempotent success
                if effective_action == "add" and (
                    "already monitored" in combined_lower
                    or "already exists" in combined_lower
                    or "already being monitored" in combined_lower
                ):
                    already_monitored = True
                else:
                    lines = [ln.strip() for ln in combined.splitlines() if ln.strip()]
                    real_error = lines[-1] if lines else f"deemon exited with code {code}"
                    return jsonify({
                        "ok": False,
                        "error": real_error,
                        "code": code,
                        "stdout": (out or "")[-2000:],
                        "stderr": (err or "")[-2000:]
                    }), 400
        else:
            print(f"[api_monitor] 'deemon' CLI not found in PATH; updating monitored.json directly for {action} {kind} {entity_id}")

        # Persist state in MONITOR_CACHE and /data/monitored.json
        if effective_action == "add":
            MONITOR_CACHE[cache_key].add(entity_id)
        else:
            MONITOR_CACHE[cache_key].discard(entity_id)
        save_monitored(sorted(MONITOR_CACHE["artists"]), sorted(MONITOR_CACHE["playlists"]))

        if kind == "artist":
            if effective_action == "add":
                set_artist_release_types(entity_id, norm_release_types)
            else:
                remove_artist_release_types(entity_id)

        if deemon_bin:
            try:
                refresh_monitors_cache(cfg)
                if effective_action == "add":
                    MONITOR_CACHE[cache_key].add(entity_id)
                else:
                    MONITOR_CACHE[cache_key].discard(entity_id)
                save_monitored(sorted(MONITOR_CACHE["artists"]), sorted(MONITOR_CACHE["playlists"]))
            except Exception as e:
                print(f"[api_monitor] Cache refresh warning: {e}")

        return jsonify({
            "ok": True,
            "already_monitored": already_monitored,
            "updated": action == "update" or (was_monitored and raw_release_types is not None),
            "release_types": norm_release_types if (kind == "artist" and effective_action == "add") else None,
            "message": "Already monitored" if already_monitored else f"Monitor {action} succeeded",
            "stdout": (out or "")[-2000:],
            "stderr": (err or "")[-2000:]
        })
    except Exception as e:
        print(f"[api_monitor] Unexpected exception for {action} {kind} {target}: {e}")
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/refresh_monitors", methods=["POST"])
@login_required
def api_refresh_monitors():
    try:
        cfg = load_cfg()
        workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
        
        import shutil
        deemon_path = shutil.which("deemon")
        print(f"[api_refresh_monitors] deemon executable: {deemon_path}")
        
        refreshed = refresh_monitors_cache(cfg)
        
        return jsonify({
            "ok": True,
            "counts": {
                "artists": len(refreshed.get("artists", [])),
                "playlists": len(refreshed.get("playlists", []))
            },
            "debug": {
                "workdir": workdir,
                "cwd": os.getcwd(),
                "deemon_path": deemon_path,
                "artists_sample": sorted(list(refreshed.get("artists", [])))[:10],
                "playlists_sample": sorted(list(refreshed.get("playlists", [])))[:10]
            }
        })
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500

@app.route("/api/debug_monitors", methods=["GET"])
@login_required
def api_debug_monitors():
    a_set, p_set = get_monitored_sets()
    data = {"artists": sorted(list(a_set))[:200], "playlists": sorted(list(p_set))[:200]}
    try:
        raw = {}
        from app_data.constants import MONITORED_PATH
        if os.path.exists(MONITORED_PATH):
            import json
            with open(MONITORED_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
        return jsonify({
            "ok": True, 
            "monitored_file": raw, 
            "computed_sets": data,
            "cache_state": {
                "artists": sorted(list(MONITOR_CACHE["artists"]))[:50],
                "playlists": sorted(list(MONITOR_CACHE["playlists"]))[:50]
            }
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route("/api/monitors", methods=["GET"])
@login_required
def api_monitors():
    cfg = load_cfg()
    if not MONITOR_CACHE["artists"] and not MONITOR_CACHE["playlists"]:
        try:
            monitored_artists, monitored_playlists = load_monitored()
            MONITOR_CACHE['artists'] = set(monitored_artists)
            MONITOR_CACHE['playlists'] = set(monitored_playlists)
        except Exception as e:
            refresh_monitors_cache(cfg)
            
    release_types_map = load_monitored_release_types()
    return jsonify({
        "ok": True,
        "artists": sorted(list(MONITOR_CACHE["artists"])),
        "playlists": sorted(list(MONITOR_CACHE["playlists"])),
        "artist_release_types": release_types_map,
        "data": {
            "artists": sorted(list(MONITOR_CACHE["artists"])),
            "playlists": sorted(list(MONITOR_CACHE["playlists"])),
            "artist_release_types": release_types_map,
        }
    })

@app.route("/api/refresh_by_date", methods=["POST"])
@login_required
def api_refresh_by_date():
    """Refresh releases from a specific date using deemon time-machine"""
    try:
        data = request.json or {}
        date_str = (data.get("date") or "").strip()
        
        if not date_str:
            return jsonify({"ok": False, "error": "Date is required"}), 400
        
        # Validate date format (YYYY-MM-DD)
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            return jsonify({"ok": False, "error": "Invalid date format. Use YYYY-MM-DD"}), 400
        
        cfg = load_cfg()
        sync_deemon_config(cfg)
        workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
        from app_data.deemix import _deemon_env
        run_env = _deemon_env(cfg=cfg)
        log_deemon_config_debug(run_env, action=f"deemon refresh --time-machine {date_str}")
        
        import subprocess
        cmd = ["deemon", "refresh", "--time-machine", date_str]
        
        print("=" * 60)
        print(f"CHECK BY DATE - {date_str}")
        print("=" * 60)
        print(f"Command: {' '.join(cmd)}")
        print(f"Working directory: {workdir if workdir else '(current directory)'}")
        print("Running command...")
        print("-" * 60)
        
        result = subprocess.run(
            cmd,
            cwd=workdir if workdir else None,
            env=run_env,
            capture_output=True,
            text=True,
            timeout=300
        )
        
        # Print output to console
        if result.stdout:
            print("STDOUT:")
            print(result.stdout)
        if result.stderr:
            print("STDERR:")
            print(result.stderr)
        
        analysis = analyze_deemon_output(
            result.returncode,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
            action=f"deemon refresh --time-machine {date_str}",
        )
        save_last_deemon_status(analysis)
        ok = analysis["status"] != "error"
        if not ok:
            notify_deemon_failure(analysis)

        print("-" * 60)
        print(f"Return code: {result.returncode}")
        print(f"Status: {'Success' if ok else 'Failed'}")
        print("=" * 60)
        
        resp = {
            "ok": ok,
            "status": analysis,
            "stdout": result.stdout[-2000:],
            "stderr": result.stderr[-2000:],
            "date": date_str
        }
        if not ok:
            resp["error_type"] = analysis.get("error_type") or "runtime"
            resp["error"] = analysis.get("message") or f"exit {result.returncode}"
        return jsonify(resp)
        
    except subprocess.TimeoutExpired:
        print("Command timed out after 5 minutes")
        return jsonify({"ok": False, "error": "Command timed out after 5 minutes"}), 500
    except Exception as e:
        print(f"Error: {str(e)}")
        return jsonify({"ok": False, "error": str(e)}), 500

# ---------------------------------------------------------------------------------
# Main
if __name__ == "__main__":
    os.makedirs(DATA_DIR, exist_ok=True)
    
    if not config_exists():
        print("=" * 60)
        print("DEEMON REMOTE - FIRST TIME SETUP")
        print("=" * 60)
        print(f"No configuration found. Starting setup wizard...")
        print(f"Open your browser and go to: http://localhost:9444/welcome")
        print(f"Complete the setup to configure Deemon Remote.")
        print("=" * 60)
        
        from waitress import serve
        try:
            serve(app, host="0.0.0.0", port=9444)
        except KeyboardInterrupt:
            print("\nSetup interrupted by user")
        except Exception as e:
            print(f"Setup server failed: {e}")
    else:
        cfg = load_cfg()
        ensure_security_defaults(cfg)
        save_cfg(cfg)
        
        # Create upload temp directory
        upload_cfg = cfg.get("upload", {})
        temp_upload_dir = upload_cfg.get('temp_upload_folder', DEFAULT_UPLOADS_DIR)
        temp_upload_dir = os.path.normpath(temp_upload_dir)
        os.makedirs(temp_upload_dir, exist_ok=True)
        print(f"[startup] Upload temp directory: {temp_upload_dir}")
        
        # Debug: Check audio capabilities at startup
        try:
            from app_data.upload import get_audio_capabilities
            print("\n🔧 Deemarr Audio Capabilities Check:")
            print("=" * 50)
            capabilities = get_audio_capabilities()
            
            if capabilities.get('ffmpeg_available'):
                print(f"✅ FFmpeg Status: AVAILABLE at {capabilities.get('ffmpeg_path')}")
                print("✅ WAV Conversion: ENABLED")
            else:
                print("❌ FFmpeg Status: NOT FOUND")
                print("❌ WAV Conversion: DISABLED")
                print("\n🛠️ To fix: Run 'python ffmpeg_diagnostic.py' for help")
            
            print("=" * 50)
            print()
        except Exception as e:
            print(f"Could not check audio capabilities: {e}")
        
        # Initialize monitoring cache
        initialize_monitor_cache()
        
        # Preload full home cache at boot time for faster homepage loading
        print("[startup] Preloading homepage cache...")
        cache = load_cache()
        cached_home_context(cfg, cache)
        print("[startup] Homepage cache preloaded successfully")
        
        # Start scheduler (prewarm_cache is now handled by cached_home_context above)
        start_scheduler()
        
        print("=" * 60)
        print("DEEMON REMOTE - STARTING")
        print("=" * 60)
        print(f"Server: http://{cfg.get('host', '0.0.0.0')}:{cfg.get('port', 9444)}")
        print(f"Login Required: {'Yes' if cfg.get('security', {}).get('require_login', True) else 'No'}")
        
        featured = cfg.get('featured_playlists', [])
        if featured:
            print(f"Featured Playlists: {len(featured)} configured")
        
        paths = cfg.get('paths', {})
        if paths.get('deemon_workdir'):
            print(f"Deemon Workdir: {paths['deemon_workdir']}")
        if paths.get('deemon_log'):
            print(f"Deemon Log: {paths['deemon_log']}")
        
        yt = cfg.get('youtube', {})
        if yt:
            print("YouTube Base Dir: " + str(yt.get('base_music_dir', DEFAULT_MUSIC_DIR)))
            
        print("=" * 60)
        
        from waitress import serve
        
        # Optimized server configuration for large uploads
        serve_config = {
            'host': cfg.get("host", "0.0.0.0"),
            'port': int(cfg.get("port", 9444)),
            'threads': 8,                    # Increase thread pool
            'channel_timeout': 600,          # 10 minute timeout
            'cleanup_interval': 30,          # Cleanup every 30 seconds
            'recv_bytes': 131072,            # 128KB receive buffer
            'send_bytes': 131072,            # 128KB send buffer
            'asyncore_use_poll': True,       # Use more efficient polling
            'ident': 'Deemarr/2.1-BatchOptimized'
        }
        
        try:
            print(f"Starting optimized server with {serve_config['threads']} threads...")
            serve(app, **serve_config)
        except KeyboardInterrupt:
            print("\nDeemon Remote stopped by user")
        except Exception as e:
            print(f"Server failed: {e}")
