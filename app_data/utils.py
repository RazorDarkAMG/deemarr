"""
Utility helper functions for Deemon Remote application.
"""
import re
import os
import shutil


def safe_name(name: str) -> str:
    """Return a filesystem-safe name from the given string."""
    if not name:
        return "unknown"
    n = str(name).strip()
    n = n.replace('\\', ' ').replace('/', ' ')
    n = re.sub(r'[^A-Za-z0-9 .\-\_]', '_', n)
    n = re.sub(r'[\s\.]+', '_', n)
    n = re.sub(r'_+', '_', n)
    n = n.strip(' _.-')
    return n or "unknown"


def sanitize_filename(filename):
    """Remove or replace characters that are invalid for Windows/Unix filesystems"""
    if not filename:
        return "Unknown"
    filename = str(filename).strip()
    invalid_chars = r'[<>:"/\\|?*]'
    filename = re.sub(invalid_chars, '_', filename)
    filename = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', filename)
    filename = re.sub(r'[_\s]+', '_', filename)
    filename = filename.strip('. ')
    if not filename:
        return "Unknown"
    if len(filename) > 100:
        filename = filename[:100].rstrip('_. ')
    return filename


def get_theme_template_map():
    """Map theme names to their corresponding template files"""
    from .constants import THEME_TEMPLATE_MAP
    return THEME_TEMPLATE_MAP


def clean_temp_folder(temp_path):
    """Clean all files and folders in temp directory"""
    try:
        if os.path.exists(temp_path):
            shutil.rmtree(temp_path)
        os.makedirs(temp_path, exist_ok=True)
        print(f"[clean_temp_folder] Cleaned and recreated: {temp_path}")
        return True
    except Exception as e:
        print(f"[clean_temp_folder] Error: {e}")
        return False


def find_mp3_files(directory):
    """Recursively find all MP3 files in directory and subdirectories"""
    mp3_files = []
    try:
        for root, dirs, files in os.walk(directory):
            for file in files:
                if file.lower().endswith('.mp3'):
                    mp3_files.append(os.path.join(root, file))
        print(f"[find_mp3_files] Found {len(mp3_files)} MP3 files in {directory}")
        return mp3_files
    except Exception as e:
        print(f"[find_mp3_files] Error: {e}")
        return []


def organize_album_files(mp3_files, music_dir, artist_name, album_name):
    """Move MP3 files to organized directory structure"""
    try:
        safe_artist = sanitize_filename(artist_name)
        safe_album = sanitize_filename(album_name)
        target_dir = os.path.join(music_dir, safe_artist, safe_album)
        os.makedirs(target_dir, exist_ok=True)
        
        moved_files = []
        for mp3_file in mp3_files:
            try:
                filename = os.path.basename(mp3_file)
                target_path = os.path.join(target_dir, filename)
                
                counter = 1
                original_target = target_path
                while os.path.exists(target_path):
                    name, ext = os.path.splitext(original_target)
                    target_path = f"{name} ({counter}){ext}"
                    counter += 1
                
                shutil.move(mp3_file, target_path)
                moved_files.append(target_path)
                print(f"[organize_album_files] Moved: {filename} -> {target_path}")
            except Exception as e:
                print(f"[organize_album_files] Error moving {mp3_file}: {e}")
        
        print(f"[organize_album_files] Successfully moved {len(moved_files)} files to {target_dir}")
        return {"ok": True, "target_dir": target_dir, "moved_files": moved_files}
    except Exception as e:
        print(f"[organize_album_files] Error: {e}")
        return {"ok": False, "error": str(e)}