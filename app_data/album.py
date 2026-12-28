"""
Enhanced album download functionality for Deemon Remote application.
"""
import os
import platform
import shlex
import re
import requests
from .config import load_cfg, ensure_security_defaults
from .constants import DEFAULT_TEMP_DIR, DEFAULT_MUSIC_DIR
from .utils import sanitize_filename, clean_temp_folder, find_mp3_files, organize_album_files
from .metadata import update_mp3_metadata, apply_album_art_to_files
from .deemix import run_cmd


def download_playlist_as_album_enhanced(playlist_url, album_name, artist_name, genre=None, year=None, album_art_data=None, playlist_meta=None):
    """Enhanced album download with full playlist metadata support"""
    try:
        cfg = load_cfg()
        ensure_security_defaults(cfg)
        
        temp_folder = cfg.get("paths", {}).get("temp_download_folder", DEFAULT_TEMP_DIR)
        music_dir = cfg.get("youtube", {}).get("base_music_dir", DEFAULT_MUSIC_DIR).replace("\\\\", "/")
        from .config import get_effective_deezer_arl
        arl = get_effective_deezer_arl(cfg)
        deemix_cmd = (cfg.get("paths", {}).get("deemix_cmd") or "deemix").strip()
        workdir = cfg.get("paths", {}).get("deemon_workdir", "")
        
        print(f"[download_playlist_as_album_enhanced] Starting enhanced download")
        print(f"[download_playlist_as_album_enhanced] Album: '{album_name}' by '{artist_name}'")
        
        # Step 1: Clean temp folder
        abs_temp_path = os.path.abspath(temp_folder)
        if not clean_temp_folder(abs_temp_path):
            return {"ok": False, "error": "Failed to prepare temporary folder"}
        
        # Step 2: Download to temp
        env = os.environ.copy()
        if arl:
            env["DEEZER_ARL"] = arl
            
        if platform.system() == "Windows":
            quoted_temp_path = f'"{abs_temp_path}"'
        else:
            quoted_temp_path = shlex.quote(abs_temp_path)
            
        quoted_url = shlex.quote(playlist_url)
        
        if deemix_cmd:
            cmd = f'{deemix_cmd} --path {quoted_temp_path} {quoted_url}'
        else:
            cmd = f'deemix --path {quoted_temp_path} {quoted_url}'
        
        print(f"[download_playlist_as_album_enhanced] Running: {cmd}")
        code, out, err = run_cmd(cmd, env=env, cwd=workdir if workdir else None)
        
        if code != 0:
            return {"ok": False, "error": f"Deemix download failed: {err[-500:] if err else 'Unknown error'}"}
        
        # Step 3: Find MP3s
        mp3_files = find_mp3_files(abs_temp_path)
        if not mp3_files:
            clean_temp_folder(abs_temp_path)
            return {"ok": False, "error": "No MP3 files found after download"}
        
        # Sort files to maintain track order
        mp3_files.sort()
        print(f"[download_playlist_as_album_enhanced] Found {len(mp3_files)} MP3 files")
        
        # Step 4: Update metadata with track numbers
        updated_count = 0
        for idx, mp3_file in enumerate(mp3_files, start=1):
            original_filename = os.path.splitext(os.path.basename(mp3_file))[0]
            track_title = original_filename
            
            # Extract track number if present in filename (e.g., "01 - Title" or "1. Title")
            match = re.match(r'^(\d+)[.\s-]+(.+)$', original_filename)
            if match:
                track_title = match.group(2).strip()
            # If no track number found, extract title after " - "
            elif " - " in original_filename:
                parts = original_filename.split(" - ", 1)
                if len(parts) == 2:
                    track_title = parts[1]
            
            print(f"[download_playlist_as_album_enhanced] Track {idx}: {track_title}")
            if update_mp3_metadata(mp3_file, album_name, artist_name, genre, year, track_title, track_number=idx):
                updated_count += 1
        
        print(f"[download_playlist_as_album_enhanced] Updated metadata for {updated_count}/{len(mp3_files)} files")
        
        # Step 5: Organize files
        organize_result = organize_album_files(mp3_files, music_dir, artist_name, album_name)
        if not organize_result.get("ok"):
            clean_temp_folder(abs_temp_path)
            return {"ok": False, "error": f"Failed to organize files: {organize_result.get('error')}"}
        
        target_album_dir = organize_result["target_dir"]
        print(f"[download_playlist_as_album_enhanced] Files organized to: {target_album_dir}")
        
        # Step 6: Download and save playlist cover art as cover.jpg (HIGHEST QUALITY)
        if playlist_meta:
            # Get the base cover URL from any available source
            cover_url = (playlist_meta.get("picture_xl") or 
                        playlist_meta.get("picture_big") or 
                        playlist_meta.get("picture_medium") or 
                        playlist_meta.get("picture_small") or
                        playlist_meta.get("picture"))
            
            if cover_url:
                # Force maximum quality by modifying URL
                # Deezer URLs follow pattern: https://e-cdns-images.dzcdn.net/images/cover/{id}/{size}x{size}-...
                # Replace any size with 1000x1000 for maximum quality
                original_url = cover_url
                cover_url = re.sub(r'/(\d+)x(\d+)(-|\.)', r'/1000x1000\3', cover_url)
                
                if original_url != cover_url:
                    print(f"[download_playlist_as_album_enhanced] Upgraded cover quality: {original_url.split('/')[-1]} -> 1000x1000")
                else:
                    print(f"[download_playlist_as_album_enhanced] Using highest quality cover art")
                
                try:
                    print(f"[download_playlist_as_album_enhanced] Downloading HQ cover from: {cover_url}")
                    response = requests.get(cover_url, timeout=15)
                    
                    if response.status_code == 200:
                        cover_path = os.path.join(target_album_dir, "cover.jpg")
                        with open(cover_path, 'wb') as f:
                            f.write(response.content)
                        
                        # Log the size for verification
                        size_kb = len(response.content) / 1024
                        print(f"[download_playlist_as_album_enhanced] Saved HQ cover art: {cover_path} ({size_kb:.1f} KB)")
                        
                        # Use this as album art data for MP3 files
                        album_art_data = response.content
                    else:
                        print(f"[download_playlist_as_album_enhanced] Failed to download cover: HTTP {response.status_code}")
                        
                except Exception as e:
                    print(f"[download_playlist_as_album_enhanced] Failed to download cover art: {e}")
            else:
                print(f"[download_playlist_as_album_enhanced] No cover art URL found in playlist metadata")
            
            # Save playlist description as description.txt
            description = playlist_meta.get("description", "")
            if description:
                try:
                    desc_path = os.path.join(target_album_dir, "description.txt")
                    with open(desc_path, 'w', encoding='utf-8') as f:
                        f.write(description)
                    print(f"[download_playlist_as_album_enhanced] Saved description to: {desc_path}")
                except Exception as e:
                    print(f"[download_playlist_as_album_enhanced] Failed to save description: {e}")
        
        # Step 7: Apply album art to MP3 files
        if album_art_data:
            try:
                print(f"[download_playlist_as_album_enhanced] Applying HQ album art to MP3 files")
                apply_album_art_to_files(organize_result["moved_files"], album_art_data)
                print(f"[download_playlist_as_album_enhanced] Album art applied successfully")
            except Exception as e:
                print(f"[download_playlist_as_album_enhanced] Album art error: {e}")
        
        # Step 8: Clean temp
        clean_temp_folder(abs_temp_path)
        
        return {
            "ok": True,
            "album_name": album_name,
            "artist_name": artist_name,
            "target_directory": target_album_dir,
            "files_processed": len(organize_result["moved_files"]),
            "message": f"Album '{album_name}' by {artist_name} successfully downloaded to {target_album_dir}"
        }
    except Exception as e:
        try:
            if 'abs_temp_path' in locals():
                clean_temp_folder(abs_temp_path)
        except:
            pass
        print(f"[download_playlist_as_album_enhanced] Critical error: {e}")
        import traceback
        traceback.print_exc()
        return {"ok": False, "error": f"Critical error: {str(e)}"}
