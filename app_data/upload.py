"""
Music file upload and tag editing functionality for Deemon Remote.
Enhanced with WAV support, audio conversion, and volume processing.
"""
import os
import re
import shutil
import tempfile
import subprocess
from typing import Dict, List, Optional, Tuple
import uuid
from werkzeug.utils import secure_filename

# Try to import music tag libraries (optional dependencies)
try:
    import mutagen
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3, TIT2, TALB, TPE1, TPE2, TCON, TDRC
    from mutagen.wave import WAVE
    from mutagen.flac import FLAC
    HAS_MUTAGEN = True
except ImportError:
    HAS_MUTAGEN = False

try:
    import eyed3
    HAS_EYED3 = True
except ImportError:
    HAS_EYED3 = False

# Audio processing libraries
try:
    from pydub import AudioSegment
    from pydub.utils import which
    HAS_PYDUB = True
    print("[audio] Successfully imported pydub")
except ImportError as e:
    HAS_PYDUB = False
    print(f"[audio] Failed to import pydub: {e}")

try:
    import ffmpeg
    HAS_FFMPEG = True
    print("[audio] Successfully imported ffmpeg-python")
except ImportError as e:
    HAS_FFMPEG = False
    print(f"[audio] Failed to import ffmpeg-python: {e}")

# Check for system ffmpeg availability
SYSTEM_FFMPEG_AVAILABLE = False
try:
    if HAS_PYDUB:
        ffmpeg_path = which("ffmpeg")
        if ffmpeg_path:
            SYSTEM_FFMPEG_AVAILABLE = True
            print(f"[audio] Found system FFmpeg at: {ffmpeg_path}")
        else:
            print("[audio] Warning: FFmpeg not found in system PATH")
            print("[audio] WAV conversion may not work without FFmpeg")
            print("[audio] Download FFmpeg from: https://ffmpeg.org/download.html")
except Exception as e:
    print(f"[audio] Error checking for system FFmpeg: {e}")


def is_allowed_file(filename: str, allowed_extensions: List[str]) -> bool:
    """Check if file extension is allowed"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in [ext.lower() for ext in allowed_extensions]


def is_audio_file(filename: str) -> bool:
    """Check if file is a supported audio file"""
    audio_extensions = ['mp3', 'wav', 'flac', 'm4a', 'ogg']
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in audio_extensions


def is_wav_file(filename: str) -> bool:
    """Check if file is a WAV file"""
    return filename.lower().endswith('.wav')


def convert_audio_to_mp3(input_path: str, output_path: str = None, bitrate: str = "320k", 
                        normalize_volume: bool = False, volume_adjustment_db: float = 0) -> Dict:
    """
    Convert any audio file to MP3 with optional volume processing.
    Supports WAV, FLAC, M4A, AAC, OGG, WMA, and more.
    
    Args:
        input_path: Path to source audio file
        output_path: Output MP3 path (if None, replaces extension with .mp3)
        bitrate: MP3 bitrate (default 320kbps)
        normalize_volume: Whether to normalize audio volume
        volume_adjustment_db: Volume adjustment in dB (positive = louder, negative = quieter)
    
    Returns:
        Dict with success status, output path, and any error messages
    """
    # Get FFmpeg capabilities first
    capabilities = get_audio_capabilities()
    if not capabilities.get('ffmpeg_available', False):
        return {
            "success": False,
            "error": "FFmpeg not found - required for audio conversion. Please install FFmpeg and ensure it's in your PATH."
        }
    
    # Set output path if not provided
    if output_path is None:
        output_path = input_path.rsplit('.', 1)[0] + '.mp3'
    
    # Try pydub first (preferred method)
    if HAS_PYDUB:
        try:
            return convert_with_pydub(input_path, output_path, bitrate, normalize_volume, volume_adjustment_db, capabilities)
        except Exception as pydub_error:
            print(f"[audio] pydub conversion failed: {pydub_error}")
            print("[audio] Falling back to direct FFmpeg conversion...")
    
    # Fallback: Direct FFmpeg conversion
    return convert_with_ffmpeg(input_path, output_path, bitrate, normalize_volume, volume_adjustment_db, capabilities)


def convert_with_pydub(input_path: str, output_path: str, bitrate: str, 
                      normalize_volume: bool, volume_adjustment_db: float, capabilities: Dict) -> Dict:
    """Convert audio using pydub library"""
    # Set FFmpeg path for pydub if we have a specific path
    ffmpeg_path = capabilities.get('ffmpeg_path')
    if ffmpeg_path and ffmpeg_path != 'ffmpeg':
        from pydub.utils import which
        from pydub import AudioSegment
        # Tell pydub where to find FFmpeg
        AudioSegment.converter = ffmpeg_path
        AudioSegment.ffmpeg = ffmpeg_path
        AudioSegment.ffprobe = ffmpeg_path.replace('ffmpeg', 'ffprobe')
        print(f"[audio] Using FFmpeg at: {ffmpeg_path}")
    
    try:
        input_ext = get_file_extension(input_path)
        print(f"[audio] Converting {input_ext.upper()} to MP3 (pydub): {input_path}")
        print(f"[audio] Settings - Bitrate: {bitrate}, Normalize: {normalize_volume}, Volume adjust: {volume_adjustment_db}dB")
        
        # Load the audio file based on its format
        try:
            if input_ext.lower() == 'wav':
                audio = AudioSegment.from_wav(input_path)
            elif input_ext.lower() == 'flac':
                audio = AudioSegment.from_file(input_path, "flac")
            elif input_ext.lower() in ['m4a', 'aac']:
                audio = AudioSegment.from_file(input_path, "m4a")
            elif input_ext.lower() == 'ogg':
                audio = AudioSegment.from_ogg(input_path)
            elif input_ext.lower() == 'wma':
                audio = AudioSegment.from_file(input_path, "wma")
            elif input_ext.lower() == 'mp3':
                # Already MP3, but might want to re-encode with different settings
                audio = AudioSegment.from_mp3(input_path)
            else:
                # Try generic approach
                audio = AudioSegment.from_file(input_path)
            
            print(f"[audio] Successfully loaded {input_ext.upper()} file: {len(audio)}ms duration, {audio.frame_rate}Hz")
        except Exception as load_error:
            print(f"[audio] Failed to load {input_ext.upper()} file: {load_error}")
            return {
                "success": False,
                "error": f"Could not load {input_ext.upper()} file: {str(load_error)}"
            }
        
        # Apply volume processing if requested
        if normalize_volume:
            print("[audio] Normalizing volume...")
            try:
                # Simple normalization - amplify to just below clipping
                max_possible_val = audio.max_possible_amplitude
                current_max = audio.max
                if current_max > 0:
                    normalization_factor = (max_possible_val * 0.95) / current_max
                    audio = audio.apply_gain(20 * (normalization_factor ** 0.5 - 1))
                    print("[audio] Volume normalization applied")
            except Exception as norm_error:
                print(f"[audio] Warning: Volume normalization failed: {norm_error}")
        
        if volume_adjustment_db != 0:
            print(f"[audio] Adjusting volume by {volume_adjustment_db}dB...")
            try:
                audio = audio.apply_gain(volume_adjustment_db)
                print("[audio] Volume adjustment applied")
            except Exception as vol_error:
                print(f"[audio] Warning: Volume adjustment failed: {vol_error}")
        
        # Export as MP3
        print(f"[audio] Exporting MP3 to: {output_path}")
        try:
            # Try exporting with specific parameters for best quality
            audio.export(
                output_path, 
                format="mp3", 
                bitrate=bitrate,
                parameters=["-ar", "44100", "-ac", "2"]  # 44.1kHz, stereo
            )
            print(f"[audio] MP3 export completed")
        except Exception as export_error:
            print(f"[audio] Export failed with advanced settings: {export_error}")
            # Try basic export without parameters
            try:
                audio.export(output_path, format="mp3", bitrate=bitrate)
                print(f"[audio] MP3 export completed with basic settings")
            except Exception as basic_export_error:
                return {
                    "success": False,
                    "error": f"Failed to export MP3: {str(basic_export_error)}"
                }
        
        # Verify the output file was created
        if os.path.exists(output_path):
            file_size = os.path.getsize(output_path)
            print(f"[audio] ✅ Conversion successful! Output file: {file_size} bytes")
            return {
                "success": True,
                "output_path": output_path,
                "source_format": input_ext,
                "target_format": "mp3",
                "bitrate": bitrate,
                "file_size": file_size,
                "method": "pydub"
            }
        else:
            return {
                "success": False,
                "error": "Output file was not created"
            }
            
    except Exception as e:
        print(f"[audio] pydub conversion error: {e}")
        return {
            "success": False,
            "error": f"Conversion failed: {str(e)}"
        }


def convert_with_ffmpeg(input_path: str, output_path: str, bitrate: str, 
                       normalize_volume: bool, volume_adjustment_db: float, capabilities: Dict) -> Dict:
    """Convert audio using FFmpeg directly"""
    try:
        input_ext = get_file_extension(input_path)
        print(f"[audio] Converting {input_ext.upper()} to MP3 (FFmpeg direct): {input_path}")
        print(f"[audio] Settings - Bitrate: {bitrate}, Normalize: {normalize_volume}, Volume adjust: {volume_adjustment_db}dB")
        
        ffmpeg_path = capabilities.get('ffmpeg_path', 'ffmpeg')
        
        # Build FFmpeg command
        cmd = [ffmpeg_path, '-i', input_path]
        
        # Audio codec and bitrate
        cmd.extend(['-codec:a', 'libmp3lame', '-b:a', bitrate])
        
        # Sample rate and channels
        cmd.extend(['-ar', '44100', '-ac', '2'])
        
        # Volume processing
        filters = []
        
        if normalize_volume:
            # Add normalization filter
            filters.append('loudnorm=I=-16:TP=-1.5:LRA=11')
        
        if volume_adjustment_db != 0:
            # Add volume adjustment filter
            filters.append(f'volume={volume_adjustment_db}dB')
        
        if filters:
            cmd.extend(['-af', ','.join(filters)])
        
        # Overwrite output file
        cmd.extend(['-y', output_path])
        
        print(f"[audio] FFmpeg command: {' '.join(cmd)}")
        
        # Execute conversion
        result = subprocess.run(
            cmd, 
            capture_output=True, 
            text=True, 
            timeout=300,  # 5 minute timeout
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        )
        
        if result.returncode == 0:
            if os.path.exists(output_path):
                file_size = os.path.getsize(output_path)
                print(f"[audio] ✅ FFmpeg conversion successful! Output file: {file_size} bytes")
                return {
                    "success": True,
                    "output_path": output_path,
                    "source_format": input_ext,
                    "target_format": "mp3",
                    "bitrate": bitrate,
                    "file_size": file_size,
                    "method": "ffmpeg_direct"
                }
            else:
                return {
                    "success": False,
                    "error": "FFmpeg completed but output file not found"
                }
        else:
            error_msg = result.stderr if result.stderr else result.stdout
            print(f"[audio] FFmpeg conversion failed: {error_msg}")
            return {
                "success": False,
                "error": f"FFmpeg conversion failed: {error_msg}"
            }
            
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": "Conversion timed out (file too large or system too slow)"
        }
    except Exception as e:
        print(f"[audio] FFmpeg direct conversion error: {e}")
        return {
            "success": False,
            "error": f"FFmpeg conversion failed: {str(e)}"
        }
        
        # Apply volume processing if requested
        if normalize_volume:
            print("[audio] Normalizing volume...")
            try:
                # Simple normalization - amplify to just below clipping
                max_possible_val = audio.max_possible_amplitude
                current_max = audio.max
                if current_max > 0:
                    normalization_factor = (max_possible_val * 0.95) / current_max
                    audio = audio.apply_gain(20 * (normalization_factor ** 0.5 - 1))
                    print("[audio] Volume normalization applied")
            except Exception as norm_error:
                print(f"[audio] Warning: Volume normalization failed: {norm_error}")
        
        if volume_adjustment_db != 0:
            print(f"[audio] Adjusting volume by {volume_adjustment_db}dB...")
            try:
                audio = audio.apply_gain(volume_adjustment_db)
                print("[audio] Volume adjustment applied")
            except Exception as vol_error:
                print(f"[audio] Warning: Volume adjustment failed: {vol_error}")
        
        # Export as MP3
        print(f"[audio] Exporting MP3 to: {output_path}")
        try:
            # Try exporting with specific parameters for best quality
            audio.export(
                output_path, 
                format="mp3", 
                bitrate=bitrate,
                parameters=["-ar", "44100", "-ac", "2"]  # 44.1kHz, stereo
            )
            print(f"[audio] MP3 export completed")
        except Exception as export_error:
            print(f"[audio] Export failed with advanced settings: {export_error}")
            # Try basic export without parameters
            try:
                audio.export(output_path, format="mp3", bitrate=bitrate)
                print(f"[audio] MP3 export completed with basic settings")
            except Exception as basic_export_error:
                return {
                    "success": False,
                    "error": f"MP3 export failed: {str(basic_export_error)}. FFmpeg may not be available on your system."
                }
        
        # Verify the output file was created
        if not os.path.exists(output_path):
            return {
                "success": False,
                "error": "MP3 file was not created - conversion may have failed silently"
            }
        
        # Get file sizes for comparison
        original_size = os.path.getsize(input_path)
        converted_size = os.path.getsize(output_path)
        
        print(f"[audio] ✅ Conversion successful!")
        print(f"[audio] Original {input_ext.upper()}: {original_size / 1024 / 1024:.1f}MB")
        print(f"[audio] Converted MP3: {converted_size / 1024 / 1024:.1f}MB")
        
        size_change = "reduced" if converted_size < original_size else "increased"
        size_ratio = abs(1 - converted_size/original_size) * 100
        
        return {
            "success": True,
            "output_path": output_path,
            "original_size": original_size,
            "converted_size": converted_size,
            "size_change": f"File size {size_change} by {size_ratio:.1f}%",
            "source_format": input_ext.upper(),
            "target_format": "MP3",
            "bitrate": bitrate,
            "volume_processed": normalize_volume or volume_adjustment_db != 0
        }
        
    except Exception as e:
        print(f"[audio] Error converting {input_ext.upper()} to MP3: {e}")
        import traceback
        traceback.print_exc()
        return {
            "success": False,
            "error": f"Conversion failed: {str(e)}. This may be due to missing FFmpeg on your system."
        }


# Compatibility alias for existing code
def convert_wav_to_mp3(wav_path: str, output_path: str = None, bitrate: str = "320k", 
                      normalize_volume: bool = False, volume_adjustment_db: float = 0) -> Dict:
    """Compatibility wrapper for convert_audio_to_mp3"""
    return convert_audio_to_mp3(wav_path, output_path, bitrate, normalize_volume, volume_adjustment_db)


def read_audio_tags(filepath: str) -> Dict[str, str]:
    """Read tags from various audio formats (MP3, WAV, FLAC)"""
    tags = {
        'title': '',
        'album': '',
        'artist': '',
        'albumartist': '',
        'genre': '',
        'year': ''
    }
    
    if not HAS_MUTAGEN:
        print(f"[audio] Mutagen not available, cannot read tags from {filepath}")
        return tags
    
    try:
        extension = get_file_extension(filepath)
        print(f"[audio] Reading tags from {extension.upper()} file: {filepath}")
        
        audio_file = None
        
        if extension == 'mp3':
            audio_file = MP3(filepath, ID3=ID3)
        elif extension == 'wav':
            audio_file = WAVE(filepath)
        elif extension == 'flac':
            audio_file = FLAC(filepath)
        else:
            # Try generic mutagen
            audio_file = mutagen.File(filepath)
        
        if audio_file is None:
            print(f"[audio] Could not read audio file: {filepath}")
            return tags
        
        # Extract common tags based on file type
        if extension == 'mp3':
            if audio_file.tags:
                tags['title'] = str(audio_file.tags.get('TIT2', [''])[0]) if audio_file.tags.get('TIT2') else ''
                tags['album'] = str(audio_file.tags.get('TALB', [''])[0]) if audio_file.tags.get('TALB') else ''
                tags['artist'] = str(audio_file.tags.get('TPE1', [''])[0]) if audio_file.tags.get('TPE1') else ''
                tags['albumartist'] = str(audio_file.tags.get('TPE2', [''])[0]) if audio_file.tags.get('TPE2') else ''
                tags['genre'] = str(audio_file.tags.get('TCON', [''])[0]) if audio_file.tags.get('TCON') else ''
                year_tag = audio_file.tags.get('TDRC')
                if year_tag:
                    tags['year'] = str(year_tag[0]).split('-')[0] if '-' in str(year_tag[0]) else str(year_tag[0])
        else:
            # For WAV, FLAC and other formats, use generic approach
            if hasattr(audio_file, 'tags') and audio_file.tags:
                # Common tag mappings
                tag_mappings = {
                    'title': ['TITLE', 'TIT2'],
                    'album': ['ALBUM', 'TALB'],
                    'artist': ['ARTIST', 'TPE1'],
                    'albumartist': ['ALBUMARTIST', 'TPE2'],
                    'genre': ['GENRE', 'TCON'],
                    'year': ['YEAR', 'DATE', 'TDRC']
                }
                
                for field, possible_keys in tag_mappings.items():
                    for key in possible_keys:
                        if key in audio_file.tags:
                            value = audio_file.tags[key]
                            if isinstance(value, list) and value:
                                tags[field] = str(value[0])
                            elif value:
                                tags[field] = str(value)
                            break
        
        print(f"[audio] Extracted tags: {tags}")
        
    except Exception as e:
        print(f"[audio] Error reading tags from {filepath}: {e}")
        import traceback
        traceback.print_exc()
    
    return tags


def write_audio_tags(filepath: str, tags: Dict[str, str]) -> bool:
    """Write tags to various audio formats"""
    try:
        extension = get_file_extension(filepath)
        print(f"[audio] Writing tags to {extension.upper()} file: {filepath}")
        print(f"[audio] Tags to write: {tags}")
        
        if extension == 'mp3':
            return write_mp3_tags(filepath, tags)
        
        elif extension in ['wav', 'flac']:
            if not HAS_MUTAGEN:
                print("[audio] Mutagen not available for tag writing")
                return False
            
            try:
                if extension == 'wav':
                    audio_file = WAVE(filepath)
                    if audio_file.tags is None:
                        audio_file.add_tags()
                elif extension == 'flac':
                    audio_file = FLAC(filepath)
                
                # Write tags using generic approach
                if tags.get('title'):
                    audio_file.tags['TITLE'] = tags['title']
                if tags.get('album'):
                    audio_file.tags['ALBUM'] = tags['album']
                if tags.get('artist'):
                    audio_file.tags['ARTIST'] = tags['artist']
                if tags.get('albumartist'):
                    audio_file.tags['ALBUMARTIST'] = tags['albumartist']
                if tags.get('genre'):
                    audio_file.tags['GENRE'] = tags['genre']
                if tags.get('year'):
                    audio_file.tags['YEAR'] = tags['year']
                
                audio_file.save()
                print(f"[audio] ✅ Tags written successfully to {extension.upper()} file")
                return True
                
            except Exception as e:
                print(f"[audio] Error writing tags to {extension} file: {e}")
                return False
        
        else:
            print(f"[audio] Unsupported format for tag writing: {extension}")
            return False
            
    except Exception as e:
        print(f"[audio] Error in write_audio_tags: {e}")
        import traceback
        traceback.print_exc()
        return False


def embed_album_cover(audio_file_path: str, cover_image_path: str) -> bool:
    """Embed album cover into audio file"""
    try:
        extension = get_file_extension(audio_file_path)
        print(f"[cover] Embedding cover art in {extension.upper()} file: {audio_file_path}")
        
        if extension == 'mp3' and HAS_MUTAGEN:
            from mutagen.mp3 import MP3
            from mutagen.id3 import ID3, APIC, ID3NoHeaderError
            
            try:
                # Load the MP3 file
                audio_file = MP3(audio_file_path, ID3=ID3)
                
                # Create ID3 tags if they don't exist
                if audio_file.tags is None:
                    audio_file.add_tags()
                
                # Read the cover image
                with open(cover_image_path, 'rb') as cover_file:
                    cover_data = cover_file.read()
                
                # Determine MIME type based on file extension
                cover_ext = get_file_extension(cover_image_path).lower()
                mime_types = {
                    'jpg': 'image/jpeg',
                    'jpeg': 'image/jpeg',
                    'png': 'image/png',
                    'webp': 'image/webp',
                    'gif': 'image/gif',
                    'bmp': 'image/bmp'
                }
                mime_type = mime_types.get(cover_ext, 'image/jpeg')
                
                # Add the cover art
                audio_file.tags.add(
                    APIC(
                        encoding=3,  # UTF-8
                        mime=mime_type,
                        type=3,  # Cover (front)
                        desc=u'Cover',
                        data=cover_data
                    )
                )
                
                # Save the changes
                audio_file.save()
                print(f"[cover] ✅ Successfully embedded cover art in MP3: {audio_file_path}")
                return True
                
            except ID3NoHeaderError:
                print(f"[cover] No ID3 header found, adding tags to MP3: {audio_file_path}")
                audio_file = MP3(audio_file_path)
                audio_file.add_tags()
                return embed_album_cover(audio_file_path, cover_image_path)
                
        elif extension == 'flac' and HAS_MUTAGEN:
            from mutagen.flac import FLAC, Picture
            import base64
            
            try:
                audio_file = FLAC(audio_file_path)
                
                # Read the cover image
                with open(cover_image_path, 'rb') as cover_file:
                    cover_data = cover_file.read()
                
                # Create picture object
                picture = Picture()
                picture.data = cover_data
                picture.type = 3  # Cover (front)
                picture.mime = f"image/{get_file_extension(cover_image_path).lower()}"
                picture.desc = "Cover"
                
                # Clear existing pictures and add new one
                audio_file.clear_pictures()
                audio_file.add_picture(picture)
                
                audio_file.save()
                print(f"[cover] ✅ Successfully embedded cover art in FLAC: {audio_file_path}")
                return True
                
            except Exception as flac_error:
                print(f"[cover] Error embedding cover in FLAC: {flac_error}")
                return False
        
        else:
            print(f"[cover] Cover embedding not supported for {extension} format or missing libraries")
            return False
            
    except Exception as e:
        print(f"[cover] Error embedding album cover: {e}")
        import traceback
        traceback.print_exc()
        return False
    """Get status of audio processing capabilities"""
    capabilities = {
        'mutagen': HAS_MUTAGEN,
        'eyed3': HAS_EYED3,
        'pydub': HAS_PYDUB,
        'ffmpeg': HAS_FFMPEG,
        'wav_conversion': HAS_PYDUB,
        'volume_processing': HAS_PYDUB,
        'tag_support': HAS_MUTAGEN or HAS_EYED3,
        'system_ffmpeg': False
    }
    
    # Check for system ffmpeg
    if HAS_PYDUB:
        try:
            ffmpeg_path = which("ffmpeg")
            capabilities['system_ffmpeg'] = ffmpeg_path is not None
            if ffmpeg_path:
                print(f"[audio] Found system ffmpeg at: {ffmpeg_path}")
            else:
                print("[audio] Warning: System FFmpeg not found in PATH")
                capabilities['wav_conversion'] = False  # Disable WAV conversion if no FFmpeg
        except Exception as e:
            print(f"[audio] Error checking for FFmpeg: {e}")
            capabilities['system_ffmpeg'] = False
            capabilities['wav_conversion'] = False
    
    return capabilities


def is_lrc_file(filename: str) -> bool:
    """Check if file is an LRC lyrics file"""
    return filename.lower().endswith('.lrc')


def get_base_filename(filename: str) -> str:
    """Get filename without extension"""
    return os.path.splitext(filename)[0]


def save_lrc_to_final_location(lrc_file, mp3_library_path: str, artist: str, album: str, title: str) -> Dict:
    """Save LRC file directly to the final library location where MP3 is stored"""
    try:
        print(f"[lrc] Saving LRC directly to final location for: {title} by {artist}")
        
        if not lrc_file or not lrc_file.filename:
            return {"ok": False, "error": "No LRC file provided"}
        
        if not is_lrc_file(lrc_file.filename):
            return {"ok": False, "error": "File must be an LRC file"}
        
        # Read and validate LRC content first
        lrc_content = lrc_file.read()
        
        # Validate LRC content (basic check for LRC format)
        if isinstance(lrc_content, bytes):
            try:
                lrc_content = lrc_content.decode('utf-8')
            except UnicodeDecodeError:
                try:
                    lrc_content = lrc_content.decode('latin-1')
                except UnicodeDecodeError:
                    return {"ok": False, "error": "Could not decode LRC file. Please use UTF-8 encoding."}
        
        # Basic LRC format validation
        if not ('[' in lrc_content and ']' in lrc_content):
            return {"ok": False, "error": "Invalid LRC format. LRC files should contain timestamp markers like [00:12.34]"}
        
        # Get the config to determine the library path
        from .config import load_cfg
        from .constants import DEFAULT_MUSIC_DIR
        cfg = load_cfg()
        upload_cfg = cfg.get("upload", {})
        library_path = upload_cfg.get('music_library_path', DEFAULT_MUSIC_DIR)
        
        # Create the same directory structure that the MP3 file would use
        def sanitize_path(text: str) -> str:
            if not text:
                return "Unknown"
            invalid_chars = '<>:"/\\|?*'
            for char in invalid_chars:
                text = text.replace(char, '_')
            text = text.strip('. ')
            return text.strip() or "Unknown"
        
        safe_artist = sanitize_path(artist)
        safe_album = sanitize_path(album)
        safe_title = sanitize_path(title)
        
        # Use the same Artist/Artist - Album structure
        album_folder_name = f"{safe_artist} - {safe_album}"
        final_dir = os.path.join(library_path, safe_artist, album_folder_name)
        
        # Create LRC filename to match the MP3 file
        lrc_filename = f"{safe_title}.lrc"
        lrc_path = os.path.join(final_dir, lrc_filename)
        
        print(f"[lrc] Target directory: {final_dir}")
        print(f"[lrc] Target LRC file: {lrc_path}")
        
        # Ensure directory exists
        os.makedirs(final_dir, exist_ok=True)
        
        # Save LRC file directly to final location
        with open(lrc_path, 'w', encoding='utf-8') as f:
            f.write(lrc_content)
        
        print(f"[lrc] ✅ LRC file saved directly to final location: {lrc_path}")
        
        return {
            "ok": True,
            "lrc_path": lrc_path,
            "original_name": lrc_file.filename,
            "renamed_to": lrc_filename,
            "final_directory": final_dir
        }
        
    except Exception as e:
        print(f"[lrc] Error saving LRC to final location: {e}")
        import traceback
        traceback.print_exc()
        return {"ok": False, "error": f"Error saving LRC file: {str(e)[:200]}"}


def process_lrc_file(lrc_file, target_music_file_path: str) -> Dict:
    """Process LRC file and save it next to the music file with matching name"""
    try:
        print(f"[lrc] Processing LRC file: {lrc_file.filename} for target: {target_music_file_path}")
        
        if not lrc_file or not lrc_file.filename:
            return {"ok": False, "error": "No LRC file provided"}
        
        if not is_lrc_file(lrc_file.filename):
            return {"ok": False, "error": "File must be an LRC file"}
        
        # Get the directory and base name of the music file
        music_dir = os.path.dirname(target_music_file_path)
        music_base_name = get_base_filename(os.path.basename(target_music_file_path))
        
        print(f"[lrc] Music directory: {music_dir}")
        print(f"[lrc] Music base name: {music_base_name}")
        
        # Create LRC filename to match the music file
        lrc_filename = f"{music_base_name}.lrc"
        lrc_path = os.path.join(music_dir, lrc_filename)
        
        print(f"[lrc] Target LRC path: {lrc_path}")
        
        # Read and save LRC content
        lrc_content = lrc_file.read()
        
        # Validate LRC content (basic check for LRC format)
        if isinstance(lrc_content, bytes):
            try:
                lrc_content = lrc_content.decode('utf-8')
            except UnicodeDecodeError:
                try:
                    lrc_content = lrc_content.decode('latin-1')
                except UnicodeDecodeError:
                    return {"ok": False, "error": "Could not decode LRC file. Please use UTF-8 encoding."}
        
        # Basic LRC format validation
        if not ('[' in lrc_content and ']' in lrc_content):
            return {"ok": False, "error": "Invalid LRC format. LRC files should contain timestamp markers like [00:12.34]"}
        
        # Ensure directory exists
        os.makedirs(music_dir, exist_ok=True)
        
        # Save LRC file
        with open(lrc_path, 'w', encoding='utf-8') as f:
            f.write(lrc_content)
        
        print(f"[lrc] ✅ LRC file saved successfully to: {lrc_path}")
        
        return {
            "ok": True,
            "lrc_path": lrc_path,
            "original_name": lrc_file.filename,
            "renamed_to": lrc_filename
        }
        
    except Exception as e:
        print(f"[lrc] Error processing LRC file: {e}")
        import traceback
        traceback.print_exc()
        return {"ok": False, "error": f"Error processing LRC file: {str(e)[:200]}"}


def get_lrc_file_for_music(music_file_path: str) -> Optional[str]:
    """Check if an LRC file exists for the given music file"""
    music_dir = os.path.dirname(music_file_path)
    music_base_name = get_base_filename(os.path.basename(music_file_path))
    lrc_path = os.path.join(music_dir, f"{music_base_name}.lrc")
    
    return lrc_path if os.path.exists(lrc_path) else None


def get_file_extension(filename: str) -> str:
    """Get file extension"""
    return filename.rsplit('.', 1)[1].lower() if '.' in filename else ''


def create_safe_filename(artist: str, album: str, title: str, extension: str) -> str:
    """Create a safe filename from metadata - just the title with extension"""
    def sanitize(text: str) -> str:
        if not text:
            return "Unknown"
        # Remove or replace invalid filename characters
        invalid_chars = '<>:"/\\|?*'
        for char in invalid_chars:
            text = text.replace(char, '_')
        # Remove leading/trailing dots and spaces which can be problematic on Windows
        text = text.strip('. ')
        return text.strip() or "Unknown"
    
    safe_title = sanitize(title)
    return f"{safe_title}.{extension}"


def create_directory_structure(base_path: str, artist: str, album: str) -> str:
    """Create artist/artist - album directory structure"""
    def sanitize_path(text: str) -> str:
        if not text:
            return "Unknown"
        # Remove or replace invalid path characters
        invalid_chars = '<>:"/\\|?*'
        for char in invalid_chars:
            text = text.replace(char, '_')
        # Also remove leading/trailing dots and spaces which can be problematic on Windows
        text = text.strip('. ')
        return text.strip() or "Unknown"
    
    safe_artist = sanitize_path(artist)
    safe_album = sanitize_path(album)
    
    # Create Artist - Album format for the album directory
    album_folder_name = f"{safe_artist} - {safe_album}"
    
    # Normalize base path
    base_path = os.path.normpath(base_path)
    
    artist_dir = os.path.join(base_path, safe_artist)
    album_dir = os.path.join(artist_dir, album_folder_name)
    
    # Normalize final paths
    artist_dir = os.path.normpath(artist_dir)
    album_dir = os.path.normpath(album_dir)
    
    print(f"[upload] Creating directory structure: {album_dir}")
    os.makedirs(album_dir, exist_ok=True)
    return album_dir


def read_mp3_tags(filepath: str) -> Dict[str, str]:
    """Read tags from MP3 file"""
    tags = {
        'title': '',
        'album': '',
        'artist': '',
        'albumartist': '',
        'genre': '',
        'year': ''
    }
    
    if not HAS_MUTAGEN and not HAS_EYED3:
        print("[upload] Warning: No tag reading library available. Install mutagen or eyed3.")
        return tags
    
    try:
        if HAS_MUTAGEN:
            audio = MP3(filepath)
            if audio.tags:
                # Handle title
                title_tag = audio.tags.get('TIT2')
                if title_tag and len(title_tag.text) > 0:
                    tags['title'] = str(title_tag.text[0])
                
                # Handle album
                album_tag = audio.tags.get('TALB')
                if album_tag and len(album_tag.text) > 0:
                    tags['album'] = str(album_tag.text[0])
                
                # Handle artist
                artist_tag = audio.tags.get('TPE1')
                if artist_tag and len(artist_tag.text) > 0:
                    tags['artist'] = str(artist_tag.text[0])
                
                # Handle album artist
                albumartist_tag = audio.tags.get('TPE2')
                if albumartist_tag and len(albumartist_tag.text) > 0:
                    tags['albumartist'] = str(albumartist_tag.text[0])
                
                # Handle genre
                genre_tag = audio.tags.get('TCON')
                if genre_tag and len(genre_tag.text) > 0:
                    tags['genre'] = str(genre_tag.text[0])
                
                # Handle year - this was causing the error
                year_tag = audio.tags.get('TDRC')
                if year_tag:
                    try:
                        # TDRC can be a timestamp, extract just the year
                        year_str = str(year_tag.text[0]) if hasattr(year_tag, 'text') and year_tag.text else str(year_tag)
                        # Extract year from various formats (YYYY, YYYY-MM-DD, etc.)
                        year_match = re.match(r'(\d{4})', year_str)
                        if year_match:
                            tags['year'] = year_match.group(1)
                    except (IndexError, AttributeError, ValueError):
                        pass
                        
        elif HAS_EYED3:
            audio = eyed3.load(filepath)
            if audio and audio.tag:
                tags['title'] = audio.tag.title or ''
                tags['album'] = audio.tag.album or ''
                tags['artist'] = audio.tag.artist or ''
                tags['albumartist'] = audio.tag.album_artist or ''
                tags['genre'] = audio.tag.genre.name if audio.tag.genre else ''
                tags['year'] = str(audio.tag.recording_date.year) if audio.tag.recording_date else ''
    except Exception as e:
        print(f"[upload] Error reading tags from {filepath}: {e}")
    
    return tags


def write_mp3_tags(filepath: str, tags: Dict[str, str]) -> bool:
    """Write tags to MP3 file"""
    if not HAS_MUTAGEN and not HAS_EYED3:
        print("[upload] Warning: No tag writing library available. Install mutagen or eyed3.")
        return False
    
    try:
        if HAS_MUTAGEN:
            audio = MP3(filepath)
            if audio.tags is None:
                audio.add_tags()
            
            # Write tags
            if tags.get('title'):
                audio.tags['TIT2'] = TIT2(encoding=3, text=tags['title'])
            if tags.get('album'):
                audio.tags['TALB'] = TALB(encoding=3, text=tags['album'])
            if tags.get('artist'):
                audio.tags['TPE1'] = TPE1(encoding=3, text=tags['artist'])
            if tags.get('albumartist'):
                audio.tags['TPE2'] = TPE2(encoding=3, text=tags['albumartist'])
            if tags.get('genre'):
                audio.tags['TCON'] = TCON(encoding=3, text=tags['genre'])
            if tags.get('year'):
                audio.tags['TDRC'] = TDRC(encoding=3, text=tags['year'])
            
            audio.save()
            return True
            
        elif HAS_EYED3:
            audio = eyed3.load(filepath)
            if not audio:
                return False
                
            if not audio.tag:
                audio.initTag()
            
            # Write tags
            if tags.get('title'):
                audio.tag.title = tags['title']
            if tags.get('album'):
                audio.tag.album = tags['album']
            if tags.get('artist'):
                audio.tag.artist = tags['artist']
            if tags.get('albumartist'):
                audio.tag.album_artist = tags['albumartist']
            if tags.get('genre'):
                audio.tag.genre = tags['genre']
            if tags.get('year'):
                try:
                    year = int(tags['year'])
                    audio.tag.recording_date = year
                except ValueError:
                    pass
            
            audio.tag.save()
            return True
            
    except Exception as e:
        print(f"[upload] Error writing tags to {filepath}: {e}")
        return False
    
    return False


def move_associated_files(source_path: str, destination_path: str) -> None:
    """Move associated files (like LRC) when moving the main music file"""
    try:
        source_dir = os.path.dirname(source_path)
        source_base = get_base_filename(os.path.basename(source_path))
        
        dest_dir = os.path.dirname(destination_path)
        dest_base = get_base_filename(os.path.basename(destination_path))
        
        print(f"[upload] Looking for associated files for: {source_base}")
        print(f"[upload] Source directory: {source_dir}")
        print(f"[upload] Destination directory: {dest_dir}")
        
        # Try multiple patterns to find LRC file
        lrc_patterns = [
            f"{source_base}.lrc",  # Original filename pattern
            f"{dest_base}.lrc",    # Destination filename pattern
        ]
        
        # Also try to find any .lrc file in the source directory
        try:
            files_in_source = os.listdir(source_dir)
            lrc_files = [f for f in files_in_source if f.lower().endswith('.lrc')]
            print(f"[upload] All LRC files in source directory: {lrc_files}")
            
            # Add any found LRC files to patterns
            for lrc_file in lrc_files:
                lrc_base = get_base_filename(lrc_file)
                if f"{lrc_base}.lrc" not in lrc_patterns:
                    lrc_patterns.append(f"{lrc_base}.lrc")
        except Exception as list_error:
            print(f"[upload] Could not list source directory: {list_error}")
        
        moved_lrc = False
        for pattern in lrc_patterns:
            source_lrc = os.path.join(source_dir, pattern)
            print(f"[upload] Checking for LRC file: {source_lrc}")
            
            if os.path.exists(source_lrc):
                dest_lrc = os.path.join(dest_dir, f"{dest_base}.lrc")
                print(f"[upload] Found LRC file! Moving: {source_lrc} -> {dest_lrc}")
                
                # Ensure destination directory exists
                os.makedirs(dest_dir, exist_ok=True)
                
                # Move the LRC file
                shutil.move(source_lrc, dest_lrc)
                print(f"[upload] ✅ LRC file moved successfully to: {dest_lrc}")
                moved_lrc = True
                break
        
        if not moved_lrc:
            print(f"[upload] No LRC file found with any of these patterns: {lrc_patterns}")
        
        # Look for other common associated file types if needed
        # (cover art, etc. can be added here later)
        
    except Exception as e:
        print(f"[upload] Warning: Failed to move associated files: {e}")
        import traceback
        traceback.print_exc()


def move_file_to_library(
    source_path: str, 
    library_path: str, 
    artist: str = None, 
    album: str = None, 
    title: str = None
) -> Tuple[bool, str, str]:
    """
    Move file to organized library structure.
    Returns (success, destination_path, message)
    """
    try:
        # Normalize paths for Windows
        source_path = os.path.normpath(source_path)
        library_path = os.path.normpath(library_path)
        
        filename = os.path.basename(source_path)
        extension = get_file_extension(filename)
        
        # If we have metadata, create organized structure
        if artist and album and title:
            album_dir = create_directory_structure(library_path, artist, album)
            safe_filename = create_safe_filename(artist, album, title, extension)
            destination = os.path.join(album_dir, safe_filename)
            destination = os.path.normpath(destination)
            # Use the new Artist/Artist - Album format for relative path
            relative_path = os.path.join(artist, f"{artist} - {album}", safe_filename)
        else:
            # Fallback to a general upload folder
            upload_dir = os.path.join(library_path, "Uploads")
            upload_dir = os.path.normpath(upload_dir)
            os.makedirs(upload_dir, exist_ok=True)
            destination = os.path.join(upload_dir, secure_filename(filename))
            destination = os.path.normpath(destination)
            relative_path = os.path.join("Uploads", secure_filename(filename))
        
        # Handle duplicate filenames
        counter = 1
        original_destination = destination
        while os.path.exists(destination):
            name, ext = os.path.splitext(original_destination)
            destination = f"{name}_{counter}{ext}"
            counter += 1
        
        # Ensure destination directory exists
        dest_dir = os.path.dirname(destination)
        os.makedirs(dest_dir, exist_ok=True)
        
        # Move the main file
        print(f"[upload] Moving {source_path} to {destination}")
        shutil.move(source_path, destination)
        
        return True, destination, f"File moved to: {relative_path}"
        
    except Exception as e:
        print(f"[upload] Error moving file: {str(e)}")
        return False, "", f"Failed to move file: {str(e)}"


def process_uploaded_file(
    file_path: str, 
    original_filename: str, 
    upload_config: Dict
) -> Dict:
    """
    Process an uploaded file and return metadata.
    Enhanced to support WAV files with optional MP3 conversion.
    """
    print(f"[upload] process_uploaded_file called with: {file_path}, {original_filename}")
    
    result = {
        'success': True,
        'filepath': file_path,
        'filename': original_filename,
        'extension': get_file_extension(original_filename).lower(),
        'tags': {},
        'error': None,
        'conversion_info': None
    }
    
    print(f"[upload] File extension detected: {result['extension']}")
    
    try:
        # Generate unique ID for this file
        result['id'] = str(uuid.uuid4())[:8]
        print(f"[upload] Generated ID: {result['id']}")
        
        # Check if this is an audio file that should be converted to MP3
        audio_extensions = ['wav', 'flac', 'm4a', 'aac', 'ogg', 'wma']
        if result['extension'] in audio_extensions:
            print(f"[upload] Processing {result['extension'].upper()} file: {file_path}")
            
            # Check if conversion is requested in config
            audio_config = upload_config.get('audio_processing', {})
            convert_to_mp3 = audio_config.get('convert_all_to_mp3', True)
            target_bitrate = audio_config.get('target_bitrate', '320k')
            normalize_volume = audio_config.get('normalize_volume', False)
            volume_adjustment_db = audio_config.get('volume_adjustment_db', 0.0)
            
            # Check if conversion is possible
            capabilities = get_audio_capabilities()
            can_convert = capabilities.get('wav_conversion', False) and capabilities.get('ffmpeg_available', False)
            
            if convert_to_mp3 and can_convert:
                print(f"[upload] Converting {result['extension'].upper()} to MP3...")
                
                # Create output path for MP3
                mp3_path = file_path.rsplit('.', 1)[0] + '_converted.mp3'
                
                # Convert audio to MP3
                conversion_result = convert_audio_to_mp3(
                    input_path=file_path,
                    output_path=mp3_path,
                    bitrate=target_bitrate,
                    normalize_volume=normalize_volume,
                    volume_adjustment_db=volume_adjustment_db
                )
                
                if conversion_result['success']:
                    print(f"[upload] ✅ {result['extension'].upper()} converted to MP3: {mp3_path}")
                    
                    # Update result to point to the MP3 file
                    result['conversion_info'] = conversion_result
                    result['original_filepath'] = file_path  # Keep reference to original
                    result['filepath'] = mp3_path
                    result['extension'] = 'mp3'
                    result['filename'] = original_filename.rsplit('.', 1)[0] + '.mp3'
                    
                    # Try to read tags from the converted MP3
                    result['tags'] = read_audio_tags(mp3_path)
                    
                    # If no tags were found, try reading from the original file
                    if not any(result['tags'].values()):
                        print(f"[upload] No tags in converted MP3, trying original {result['extension'].upper()}...")
                        original_tags = read_audio_tags(file_path)
                        if any(original_tags.values()):
                            result['tags'] = original_tags
                            # Write the tags to the MP3 file
                            write_audio_tags(mp3_path, original_tags)
                else:
                    print(f"[upload] ❌ {result['extension'].upper()} to MP3 conversion failed: {conversion_result.get('error')}")
                    # Fall back to processing as original format
                    print(f"[upload] Fallback: Keeping as {result['extension'].upper()} file...")
                    result['tags'] = read_audio_tags(file_path)
                    result['error'] = f"{result['extension'].upper()} conversion failed: {conversion_result.get('error')}. File processed as {result['extension'].upper()}."
                    result['conversion_info'] = {'success': False, 'error': conversion_result.get('error')}
            else:
                # Keep as original format, just read tags
                if convert_to_mp3 and not can_convert:
                    print(f"[upload] {result['extension'].upper()} conversion requested but not available - processing as {result['extension'].upper()}...")
                    result['error'] = f"{result['extension'].upper()} conversion not available - missing FFmpeg. File processed as {result['extension'].upper()}."
                else:
                    print(f"[upload] Keeping as {result['extension'].upper()} file, reading tags...")
                result['tags'] = read_audio_tags(file_path)
        
        # Handle MP3 files (existing logic)
        elif result['extension'] == 'mp3':
            print(f"[upload] Reading MP3 tags from: {file_path}")
            result['tags'] = read_audio_tags(file_path)
            print(f"[upload] Read tags: {result['tags']}")
        
        # Handle other audio formats
        elif result['extension'] in ['flac', 'm4a', 'ogg']:
            print(f"[upload] Reading tags from {result['extension'].upper()} file: {file_path}")
            result['tags'] = read_audio_tags(file_path)
        
        else:
            print(f"[upload] Unsupported audio format: {result['extension']}")
        
        # Use filename as title if no title tag exists
        if not result['tags'].get('title'):
            name_without_ext = os.path.splitext(original_filename)[0]
            result['tags']['title'] = name_without_ext
            print(f"[upload] Used filename as title: {name_without_ext}")
                
    except Exception as e:
        print(f"[upload] Error in process_uploaded_file: {str(e)}")
        result['success'] = False
        result['error'] = str(e)
    
    print(f"[upload] Final result: {result}")
    return result


def get_audio_capabilities() -> Dict[str, bool]:
    """Get the current audio processing capabilities of the system"""
    capabilities = {
        'wav_conversion': False,
        'flac_conversion': False,
        'volume_normalization': False,
        'batch_processing': True,
        'tag_editing': HAS_MUTAGEN,
        'ffmpeg_available': False,
        'ffmpeg_path': None,
        'mutagen': HAS_MUTAGEN,
        'eyed3': HAS_EYED3,
        'pydub': False,
        'ffmpeg': False,
        'tag_support': HAS_MUTAGEN or HAS_EYED3,
        'volume_processing': False,
        'system_ffmpeg': False
    }
    
    # Check for FFmpeg availability with multiple methods
    ffmpeg_paths_to_check = [
        'ffmpeg',  # System PATH
        'ffmpeg.exe',  # Windows
        r'C:\ffmpeg\bin\ffmpeg.exe',  # Common Windows install
        r'C:\Program Files\ffmpeg\bin\ffmpeg.exe',  # Program Files
        r'C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe',  # Program Files x86
        '/usr/local/bin/ffmpeg',  # macOS Homebrew
        '/usr/bin/ffmpeg',  # Linux system
        '/opt/homebrew/bin/ffmpeg',  # macOS Apple Silicon
    ]
    
    print("[capabilities] Checking for FFmpeg...")
    
    for ffmpeg_path in ffmpeg_paths_to_check:
        try:
            # Try to run ffmpeg -version
            result = subprocess.run(
                [ffmpeg_path, '-version'], 
                capture_output=True, 
                text=True, 
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )
            
            if result.returncode == 0 and 'ffmpeg version' in result.stdout.lower():
                capabilities['ffmpeg_available'] = True
                capabilities['ffmpeg_path'] = ffmpeg_path
                capabilities['ffmpeg'] = True
                capabilities['system_ffmpeg'] = True
                capabilities['wav_conversion'] = True
                capabilities['flac_conversion'] = True
                capabilities['volume_normalization'] = True
                capabilities['volume_processing'] = True
                
                print(f"[capabilities] ✅ FFmpeg found at: {ffmpeg_path}")
                # Extract version info
                version_line = result.stdout.split('\n')[0]
                print(f"[capabilities] FFmpeg version: {version_line}")
                break
                
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, FileNotFoundError, OSError) as e:
            continue
    
    if not capabilities['ffmpeg_available']:
        print("[capabilities] ❌ FFmpeg not found in any common locations")
        print("[capabilities] Checked paths:")
        for path in ffmpeg_paths_to_check:
            print(f"[capabilities]   - {path}")
    
    # Additional checks for other audio libraries
    try:
        import pydub
        capabilities['pydub'] = True
    except ImportError:
        capabilities['pydub'] = False
    
    print(f"[capabilities] Audio capabilities: {capabilities}")
    return capabilities


def get_tag_library_requirements() -> Dict[str, bool]:
    """Get status of tag editing library dependencies"""
    capabilities = get_audio_capabilities()
    return {
        'mutagen': capabilities['mutagen'],
        'eyed3': capabilities['eyed3'],
        'has_tag_support': capabilities['tag_support'],
        'pydub': capabilities['pydub'],
        'ffmpeg': capabilities['ffmpeg'],
        'wav_conversion': capabilities['wav_conversion'],
        'volume_processing': capabilities['volume_processing'],
        'system_ffmpeg': capabilities.get('system_ffmpeg', False)
    }
