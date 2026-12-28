"""
Download history tracking for YouTube downloads in Deemon Remote application.
"""
import os
import json
from datetime import datetime
from .constants import DATA_DIR

DOWNLOAD_HISTORY_FILE = os.path.join(DATA_DIR, "download_history.json")

def load_download_history():
    """Load download history from JSON file"""
    if not os.path.exists(DOWNLOAD_HISTORY_FILE):
        return []
    
    try:
        with open(DOWNLOAD_HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def save_download_history(history):
    """Save download history to JSON file"""
    try:
        with open(DOWNLOAD_HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception as e:
        print(f"Warning: Could not save download history: {str(e)}")

def track_download(file_path, metadata):
    """Track a new download"""
    history = load_download_history()
    
    download_record = {
        "id": len(history) + 1,
        "file_path": file_path,
        "filename": os.path.basename(file_path),
        "title": metadata.get("title", "Unknown"),
        "artist": metadata.get("artist", "Unknown"),
        "album": metadata.get("album", "Unknown"),
        "url": metadata.get("url", ""),
        "download_time": metadata.get("download_time", datetime.now().isoformat()),
        "file_size": get_file_size(file_path)
    }
    
    # Add to beginning of list (most recent first)
    history.insert(0, download_record)
    
    # Keep only last 100 downloads
    if len(history) > 100:
        history = history[:100]
    
    save_download_history(history)
    return download_record

def get_recent_youtube_downloads(limit=20):
    """Get recent YouTube downloads limited by count"""
    history = load_download_history()
    
    # If no real history exists, load demo data for testing
    if not history:
        try:
            demo_file = os.path.join(DATA_DIR, "demo_download_history.json")
            if os.path.exists(demo_file):
                with open(demo_file, "r", encoding="utf-8") as f:
                    history = json.load(f)
        except Exception:
            pass
    
    # Filter out files that no longer exist (skip for demo data)
    valid_downloads = []
    for download in history[:limit]:
        file_path = download.get("file_path", "")
        # For demo data (paths starting with /demo), always include
        if file_path.startswith("/demo") or os.path.exists(file_path):
            valid_downloads.append(download)
    
    return valid_downloads

def get_file_size(file_path):
    """Get file size in human readable format"""
    try:
        size_bytes = os.path.getsize(file_path)
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024**2:
            return f"{size_bytes/1024:.1f} KB"
        elif size_bytes < 1024**3:
            return f"{size_bytes/(1024**2):.1f} MB"
        else:
            return f"{size_bytes/(1024**3):.1f} GB"
    except Exception:
        return "Unknown"

def clear_download_history():
    """Clear all download history"""
    try:
        if os.path.exists(DOWNLOAD_HISTORY_FILE):
            os.remove(DOWNLOAD_HISTORY_FILE)
        return True
    except Exception:
        return False
