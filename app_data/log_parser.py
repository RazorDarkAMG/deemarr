# app_data/log_parser.py - Parse Deemon logs to extract recently downloaded tracks
import re
import os
from datetime import datetime, timedelta
from pathlib import Path

def get_default_log_path():
    """Get the default Deemon log path based on OS"""
    if os.name == 'nt':  # Windows
        appdata = os.environ.get('APPDATA', '')
        if appdata:
            return os.path.join(appdata, 'deemon', 'logs', 'deemon.log')
    else:  # Linux/Mac
        home = os.path.expanduser('~')
        return os.path.join(home, '.config', 'deemon', 'logs', 'deemon.log')
    return None


def parse_deemon_log(log_path=None, days=2):
    """
    Parse Deemon log file and extract recently downloaded tracks.
    
    Args:
        log_path: Path to deemon.log file (if None, uses default path)
        days: Number of days to look back (default: 2)
    
    Returns:
        List of dicts with track info: [{"track_id": "...", "artist": "...", "title": "...", "timestamp": ...}, ...]
    """
    # Use provided path or fall back to default
    if not log_path:
        log_path = get_default_log_path()
    
    if not log_path or not os.path.exists(log_path):
        print(f"[log_parser] Log file not found: {log_path}")
        return []
    
    # Calculate cutoff date
    cutoff_date = datetime.now() - timedelta(days=days)
    
    # Regex pattern to match download completion lines
    # Example: 2025-08-11 16:04:45 [DEBUG] deemon.core.dmi: [DEEMIX] [track_3503115791_3] Sir J - Please, Bliss, Chris :: Track downloaded.
    pattern = r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}).*?\[track_(\d+)_\d+\]\s+(.+?)\s+-\s+(.+?)\s+::\s+Track downloaded\.$'
    
    tracks = []
    seen_track_ids = set()
    
    try:
        with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                match = re.match(pattern, line.strip())
                if match:
                    timestamp_str, track_id, artist, title = match.groups()
                    
                    # Parse timestamp
                    try:
                        timestamp = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        continue
                    
                    # Check if within date range
                    if timestamp < cutoff_date:
                        continue
                    
                    # Avoid duplicates
                    if track_id in seen_track_ids:
                        continue
                    
                    seen_track_ids.add(track_id)
                    
                    tracks.append({
                        'track_id': track_id,
                        'artist': artist.strip(),
                        'title': title.strip(),
                        'timestamp': timestamp
                    })
        
        # Sort by timestamp (newest first)
        tracks.sort(key=lambda x: x['timestamp'], reverse=True)
        
        print(f"[log_parser] Found {len(tracks)} tracks downloaded in last {days} days from {log_path}")
        return tracks
        
    except Exception as e:
        print(f"[log_parser] Error parsing log file: {e}")
        import traceback
        traceback.print_exc()
        return []


def enrich_tracks_with_deezer(tracks, deezer_get_func):
    """
    Enrich track data with full Deezer metadata (album art, preview, etc.)
    
    Args:
        tracks: List of track dicts from parse_deemon_log
        deezer_get_func: Function to call Deezer API (e.g., deezer_get)
    
    Returns:
        List of enriched track dicts with full Deezer data
    """
    enriched = []
    
    for track in tracks:
        track_id = track['track_id']
        
        try:
            # Fetch full track data from Deezer
            track_data = deezer_get_func(f"/track/{track_id}")
            
            if track_data and not track_data.get('error'):
                enriched.append(track_data)
            else:
                print(f"[log_parser] Could not fetch data for track {track_id}")
                
        except Exception as e:
            print(f"[log_parser] Error fetching track {track_id}: {e}")
            continue
    
    print(f"[log_parser] Enriched {len(enriched)} tracks with Deezer metadata")
    return enriched


def get_recent_downloads(log_path=None, deezer_get_func=None, days=2, limit=12):
    """
    Get recently downloaded tracks with full metadata.
    
    Args:
        log_path: Path to deemon.log (if None, uses default)
        deezer_get_func: Function to call Deezer API
        days: Days to look back
        limit: Max number of tracks to return
    
    Returns:
        List of enriched track dicts
    """
    # Parse log file
    tracks = parse_deemon_log(log_path, days=days)
    
    if not tracks:
        print("[log_parser] No tracks found in log")
        return []
    
    # Limit to requested number
    tracks = tracks[:limit]
    
    # Enrich with Deezer data if function provided
    if deezer_get_func:
        enriched = enrich_tracks_with_deezer(tracks, deezer_get_func)
        return enriched
    else:
        print("[log_parser] Warning: No deezer_get_func provided, returning raw track data")
        return tracks


# For testing
if __name__ == "__main__":
    # Test with default log path
    test_log = get_default_log_path()
    
    print(f"Testing with log path: {test_log}")
    
    if test_log and os.path.exists(test_log):
        tracks = parse_deemon_log(test_log, days=7)
        print(f"\nFound {len(tracks)} tracks in last 7 days:")
        for track in tracks[:10]:
            print(f"  - {track['artist']} - {track['title']} (ID: {track['track_id']}, {track['timestamp']})")
    else:
        print(f"Log file not found: {test_log}")
