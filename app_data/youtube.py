"""
YouTube download integration using yt-dlp for Deemon Remote application.
"""
import os
import base64
import requests
from yt_dlp import YoutubeDL
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3, APIC, ID3NoHeaderError, TIT2, TPE1, TALB, TPE2, TCON, TDRC
from mutagen.mp3 import MP3
from mutagen import File as MFile
from .utils import safe_name
from datetime import datetime
from .download_history import track_download


def get_youtube_metadata(url):
    """Get YouTube video metadata with enhanced playlist support"""
    try:
        ydl_opts = {
            'quiet': True,
            'no_warnings': False,
            'extract_flat': False,
            'force_generic_extractor': False,
            'cookiefile': 'cookies.txt',
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'no_check_certificate': True,
            'age_limit': None,
            'ignoreerrors': False,
        }
        
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            if not info:
                return {"ok": False, "error": "Could not extract video information"}
            
            if 'entries' in info and info.get('_type') == 'playlist':
                entries = []
                for entry in info['entries'][:50]:
                    if entry:
                        entries.append({
                            "id": entry.get("id"),
                            "title": entry.get("title") or "Untitled",
                            "thumbnail": entry.get("thumbnail"),
                            "duration": entry.get("duration", 0),
                            "uploader": entry.get("uploader", "Unknown"),
                            "url": entry.get("webpage_url") or f"https://www.youtube.com/watch?v={entry.get('id')}"
                        })
                
                return {
                    "ok": True,
                    "is_playlist": True,
                    "playlist_title": info.get("title") or "Untitled Playlist",
                    "playlist_id": info.get("id"),
                    "uploader": info.get("uploader", "Unknown"),
                    "thumbnail": info.get("thumbnail"),
                    "description": info.get("description", ""),
                    "entries": entries,
                    "entry_count": len(entries)
                }
            else:
                return {
                    "ok": True,
                    "is_playlist": False,
                    "title": info.get("title") or "Untitled",
                    "thumbnail": info.get("thumbnail"),
                    "uploader": info.get("uploader", "Unknown"),
                    "duration": info.get("duration", 0),
                    "view_count": info.get("view_count", 0),
                    "description": info.get("description", ""),
                    "upload_date": info.get("upload_date", "")
                }
                
    except Exception as e:
        error_msg = str(e)
        
        if "Precondition check failed" in error_msg:
            return {
                "ok": False, 
                "error": "YouTube API error. Please update yt-dlp: pip install --upgrade yt-dlp"
            }
        elif "Video unavailable" in error_msg:
            return {
                "ok": False,
                "error": "Video is unavailable or private"
            }
        elif "Sign in to confirm your age" in error_msg:
            return {
                "ok": False,
                "error": "Age-restricted video. YouTube cookies may be required."
            }
        elif "HTTP Error 429" in error_msg:
            return {
                "ok": False,
                "error": "Too many requests. Please wait a moment and try again."
            }
        else:
            return {
                "ok": False,
                "error": f"Error: {error_msg[:200]}"
            }


def download_youtube_with_tags(url, tags, cover_mode, youtube_thumb_url=None, trim_start=None, trim_end=None, cover_file_data=None):
    """Enhanced download with custom cover support and robust format selection"""
    from .config import load_cfg, ensure_security_defaults
    from .constants import DEFAULT_MUSIC_DIR
    
    cfg = load_cfg()
    ensure_security_defaults(cfg)
    youtube_cfg = cfg.get("youtube", {})
    base_dir = youtube_cfg.get("base_music_dir", DEFAULT_MUSIC_DIR)
    
    artist = tags.get("artist", "Unknown Artist")
    album = tags.get("album", "Unknown Album") 
    track_name = tags.get("track_name", "Untitled")
    album_artist = tags.get("album_artist", artist)
    genre = tags.get("genre", "")
    year = tags.get("year", "")
    
    safe_artist = safe_name(artist)
    safe_album = safe_name(album)
    # Use Artist/Artist - Album directory structure to match upload functionality
    album_folder_name = f"{safe_artist} - {safe_album}"
    folder_path = os.path.join(base_dir, safe_artist, album_folder_name)
    
    try:
        os.makedirs(folder_path, exist_ok=True)
    except Exception as e:
        return {"ok": False, "error": f"Could not create directory: {str(e)}"}
    
    pattern = youtube_cfg.get("naming_pattern", "{artist} - {title}")
    filename = pattern.format(artist=safe_artist, title=safe_name(track_name))
    
    outtmpl = os.path.join(folder_path, f"{filename}.%(ext)s")
    quality = youtube_cfg.get("audio_quality", "192")
    format_type = youtube_cfg.get("audio_format", "mp3")
    
    # Try multiple format configurations for better compatibility
    format_options = [
        'bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio/best[height<=720]/best',
        'bestaudio/best[height<=480]/best',
        'best[height<=360]/worst'
    ]
    
    for i, format_selector in enumerate(format_options):
        ydl_opts = {
            'format': format_selector,
            'outtmpl': outtmpl,
            'quiet': i > 0,  # Be quiet for fallback attempts
            'no_warnings': i > 0,
            'extract_audio': True,
            'audio_format': format_type,
            'audio_quality': quality,
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': format_type,
                'preferredquality': quality,
            }],
            'prefer_ffmpeg': True,
            'keepvideo': False,
            'cookiefile': 'cookies.txt',
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'retries': 2,
            'fragment_retries': 2,
            'continuedl': True,
            'noprogress': True,
            'ignoreerrors': False,
            'no_check_certificate': True,
            'age_limit': None,
            'writeinfojson': False,
            'writethumbnail': False,
        }
        
        if trim_start or trim_end:
            trim_args = []
            if trim_start:
                trim_args.extend(['-ss', str(trim_start)])
            if trim_end:
                trim_args.extend(['-to', str(trim_end)])
            if trim_args:
                ydl_opts['postprocessor_args'] = trim_args + ydl_opts.get('postprocessor_args', [])
        
        if format_type == 'mp3':
            ydl_opts['postprocessor_args'] = ['-ar', '44100', '-ac', '2', '-b:a', f'{quality}k']
        elif format_type == 'flac':
            ydl_opts['postprocessors'][0]['preferredquality'] = '0'
            
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                
                if not info:
                    if i < len(format_options) - 1:
                        continue  # Try next format
                    return {"ok": False, "error": "Failed to download video"}
                
                # If we get here, download was successful
                break
                    
        except Exception as e:
            error_msg = str(e)
            
            # If this is a format error and we have more options, try the next one
            if ("requested format is not available" in error_msg.lower() or 
                "kc3gmtun5so" in error_msg.lower() or
                "no video formats found" in error_msg.lower()) and i < len(format_options) - 1:
                continue  # Try next format
            
            # For the last attempt or other errors, return appropriate message
            if "requested format is not available" in error_msg.lower() or "kc3gmtun5so" in error_msg.lower():
                return {
                    "ok": False,
                    "error": "YouTube format error. This video may use a format that's not supported. Try updating yt-dlp: pip install --upgrade yt-dlp"
                }
            elif "ffmpeg" in error_msg.lower() or "ffprobe" in error_msg.lower():
                return {
                    "ok": False,
                    "error": "FFmpeg not found. Please install FFmpeg and add it to PATH"
                }
            elif "Precondition check failed" in error_msg:
                return {
                    "ok": False,
                    "error": "YouTube API changed. Update yt-dlp: pip install --upgrade yt-dlp"
                }
            elif "HTTP Error 403" in error_msg:
                return {
                    "ok": False,
                    "error": "Access forbidden. Video may be region-locked or require login"
                }
            elif "Video unavailable" in error_msg:
                return {
                    "ok": False,
                    "error": "Video is unavailable, private, or deleted"
                }
            elif "sign in to confirm your age" in error_msg.lower():
                return {
                    "ok": False,
                    "error": "Age-restricted video. You may need to sign in to YouTube or provide cookies."
                }
            else:
                return {
                    "ok": False,
                    "error": f"Download failed: {error_msg[:200]}"
                }
    
    audio_path = os.path.join(folder_path, f"{filename}.{format_type}")
    
    if not os.path.exists(audio_path):
        possible_files = []
        for file in os.listdir(folder_path):
            if filename in file and file.endswith(f".{format_type}"):
                possible_files.append(file)
        
        if possible_files:
            audio_path = os.path.join(folder_path, possible_files[0])
        else:
            return {"ok": False, "error": f"Downloaded file not found at {audio_path}"}
    
    try:
        try:
            audio_file = EasyID3(audio_path)
        except Exception:
            audio = MFile(audio_path, easy=True)
            if audio is None:
                return {"ok": False, "error": "Could not open audio file for tagging"}
            audio.add_tags()
            audio.save()
            audio_file = EasyID3(audio_path)
        
        if track_name:
            audio_file["title"] = [track_name]
        if artist:
            audio_file["artist"] = [artist]
        if album:
            audio_file["album"] = [album]
        if album_artist:
            audio_file["albumartist"] = [album_artist]
        if genre:
            audio_file["genre"] = [genre]
        if year:
            audio_file["date"] = [str(year)]
            
        audio_file.save()
        
    except Exception as e:
        print(f"Warning: Could not apply tags: {str(e)}")
    
    cover_bytes = None
    
    if cover_mode == "upload" and cover_file_data:
        try:
            cover_bytes = base64.b64decode(cover_file_data.split(',')[1])
        except Exception as e:
            print(f"Warning: Could not decode custom cover: {str(e)}")
    elif cover_mode == "youtube" and youtube_thumb_url:
        try:
            response = requests.get(youtube_thumb_url, timeout=10)
            if response.ok:
                cover_bytes = response.content
        except Exception as e:
            print(f"Warning: Could not download thumbnail: {str(e)}")
    
    if cover_bytes:
        try:
            try:
                audio = ID3(audio_path)
            except ID3NoHeaderError:
                audio = ID3()
            
            for key in list(audio.keys()):
                if key.startswith("APIC"):
                    del audio[key]
            
            mime_type = 'image/jpeg'
            if cover_bytes.startswith(b'\x89PNG'):
                mime_type = 'image/png'
            elif cover_bytes.startswith(b'GIF'):
                mime_type = 'image/gif'
            
            audio.add(APIC(
                encoding=3,
                mime=mime_type,
                type=3,
                desc='Cover',
                data=cover_bytes
            ))
            
            audio.save(v2_version=3)
            
        except Exception as e:
            print(f"Warning: Could not embed cover art: {str(e)}")
    
    # Track the download for history
    try:
        track_download(audio_path, {
            'title': track_name,
            'artist': artist,
            'album': album,
            'url': url,
            'download_time': datetime.now().isoformat()
        })
    except Exception as e:
        print(f"Warning: Could not track download: {str(e)}")
    
    return {
        "ok": True,
        "file": audio_path,
        "message": f"Successfully downloaded: {track_name} by {artist}"
    }


def download_youtube_playlist(url, playlist_data, cover_mode="youtube"):
    """Download entire YouTube playlist"""
    results = {
        "ok": True,
        "downloaded": [],
        "failed": [],
        "total": 0
    }
    
    try:
        metadata = get_youtube_metadata(url)
        if not metadata.get("ok") or not metadata.get("is_playlist"):
            return {"ok": False, "error": "Invalid playlist URL"}
        
        entries = metadata.get("entries", [])
        results["total"] = len(entries)
        
        playlist_title = playlist_data.get("playlist_title", "Unknown Playlist")
        artist = playlist_data.get("artist", "Unknown Artist")
        album_artist = playlist_data.get("album_artist", artist)
        album_name = playlist_data.get("album", playlist_title)
        genre = playlist_data.get("genre", "")
        year = playlist_data.get("year", "")
        
        for i, entry in enumerate(entries):
            try:
                video_url = entry.get("url")
                video_title = entry.get("title", f"Track {i+1}")
                
                tags = {
                    "track_name": video_title,
                    "artist": artist,
                    "album": album_name,
                    "album_artist": album_artist,
                    "genre": genre,
                    "year": year
                }
                
                result = download_youtube_with_tags(
                    video_url, 
                    tags, 
                    cover_mode, 
                    entry.get("thumbnail")
                )
                
                if result.get("ok"):
                    results["downloaded"].append({
                        "title": video_title,
                        "file": result.get("file")
                    })
                else:
                    results["failed"].append({
                        "title": video_title,
                        "error": result.get("error", "Unknown error")
                    })
                    
            except Exception as e:
                results["failed"].append({
                    "title": entry.get("title", f"Track {i+1}"),
                    "error": str(e)
                })
        
        success_count = len(results["downloaded"])
        fail_count = len(results["failed"])
        
        if success_count > 0:
            results["message"] = f"Downloaded {success_count} tracks successfully"
            if fail_count > 0:
                results["message"] += f" ({fail_count} failed)"
        else:
            results["ok"] = False
            results["error"] = f"Failed to download any tracks from playlist"
            
        return results
        
    except Exception as e:
        return {"ok": False, "error": f"Playlist download failed: {str(e)}"}