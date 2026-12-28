"""
Music file upload and tag editing functionality for Deemon Remote.
Windows-compatible version with proper path handling.
"""
import os
import shutil
from typing import Dict, List, Optional, Tuple
import uuid
from werkzeug.utils import secure_filename

# Try to import music tag libraries (optional dependencies)
try:
    import mutagen
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3, TIT2, TALB, TPE1, TPE2, TCON, TDRC
    HAS_MUTAGEN = True
except ImportError:
    HAS_MUTAGEN = False

try:
    import eyed3
    HAS_EYED3 = True
except ImportError:
    HAS_EYED3 = False


def is_allowed_file(filename: str, allowed_extensions: List[str]) -> bool:
    """Check if file extension is allowed"""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in [ext.lower() for ext in allowed_extensions]


def get_file_extension(filename: str) -> str:
    """Get file extension"""
    return filename.rsplit('.', 1)[1].lower() if '.' in filename else ''


def create_safe_filename(artist: str, album: str, title: str, extension: str) -> str:
    """Create a safe filename from metadata"""
    def sanitize(text: str) -> str:
        if not text:
            return "Unknown"
        # Remove or replace invalid filename characters for Windows
        invalid_chars = '<>:"/\\|?*'
        for char in invalid_chars:
            text = text.replace(char, '_')
        # Remove leading/trailing dots and spaces
        text = text.strip('. ')
        # Limit length to avoid Windows path limits
        if len(text) > 100:
            text = text[:100]
        return text if text else "Unknown"
    
    safe_title = sanitize(title)
    return f"{safe_title}.{extension}"


def create_directory_structure(base_path: str, artist: str, album: str) -> str:
    """Create artist/album directory structure with Windows path handling"""
    def sanitize_path(text: str) -> str:
        if not text:
            return "Unknown"
        # Remove or replace invalid path characters for Windows
        invalid_chars = '<>:"/\\|?*'
        for char in invalid_chars:
            text = text.replace(char, '_')
        # Remove leading/trailing dots and spaces
        text = text.strip('. ')
        # Limit length to avoid Windows path limits
        if len(text) > 50:
            text = text[:50]
        return text if text else "Unknown"
    
    safe_artist = sanitize_path(artist)
    safe_album = sanitize_path(album)
    
    # Use os.path.join for proper Windows path handling
    artist_dir = os.path.join(base_path, safe_artist)
    album_dir = os.path.join(artist_dir, safe_album)
    
    try:
        os.makedirs(album_dir, exist_ok=True)
        print(f"[upload] Created directory: {album_dir}")
        return album_dir
    except Exception as e:
        print(f"[upload] Failed to create directory {album_dir}: {e}")
        # Fallback to base path
        return base_path


def read_mp3_tags(filepath: str) -> Dict[str, str]:
    """Read tags from MP3 file with Windows path handling"""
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
    
    # Ensure file exists
    if not os.path.exists(filepath):
        print(f"[upload] File not found for tag reading: {filepath}")
        return tags
    
    try:
        # Normalize path for Windows
        filepath = os.path.normpath(filepath)
        print(f"[upload] Reading tags from: {filepath}")
        
        if HAS_MUTAGEN:
            audio = MP3(filepath)
            if audio.tags:
                tags['title'] = str(audio.tags.get('TIT2', [''])[0])
                tags['album'] = str(audio.tags.get('TALB', [''])[0])
                tags['artist'] = str(audio.tags.get('TPE1', [''])[0])
                tags['albumartist'] = str(audio.tags.get('TPE2', [''])[0])
                tags['genre'] = str(audio.tags.get('TCON', [''])[0])
                year_tag = audio.tags.get('TDRC')
                if year_tag and len(year_tag) > 0:
                    tags['year'] = str(year_tag[0]).split('-')[0]  # Extract year from date
        elif HAS_EYED3:
            audio = eyed3.load(filepath)
            if audio and audio.tag:
                tags['title'] = audio.tag.title or ''
                tags['album'] = audio.tag.album or ''
                tags['artist'] = audio.tag.artist or ''
                tags['albumartist'] = audio.tag.album_artist or ''
                tags['genre'] = audio.tag.genre.name if audio.tag.genre else ''
                tags['year'] = str(audio.tag.recording_date.year) if audio.tag.recording_date else ''
                
        print(f"[upload] Read tags: {tags}")
    except Exception as e:
        print(f"[upload] Error reading tags from {filepath}: {e}")
    
    return tags


def write_mp3_tags(filepath: str, tags: Dict[str, str]) -> bool:
    """Write tags to MP3 file with Windows path handling"""
    if not HAS_MUTAGEN and not HAS_EYED3:
        print("[upload] Warning: No tag writing library available. Install mutagen or eyed3.")
        return False
    
    # Ensure file exists
    if not os.path.exists(filepath):
        print(f"[upload] File not found for tag writing: {filepath}")
        return False
    
    try:
        # Normalize path for Windows
        filepath = os.path.normpath(filepath)
        print(f"[upload] Writing tags to: {filepath}")
        print(f"[upload] Tags to write: {tags}")
        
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
            print(f"[upload] Successfully wrote tags using mutagen")
            return True
            
        elif HAS_EYED3:
            audio = eyed3.load(filepath)
            if not audio:
                print(f"[upload] Could not load audio file with eyed3: {filepath}")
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
            print(f"[upload] Successfully wrote tags using eyed3")
            return True
            
    except Exception as e:
        print(f"[upload] Error writing tags to {filepath}: {e}")
        import traceback
        traceback.print_exc()
        return False
    
    return False


def move_file_to_library(
    source_path: str, 
    library_path: str, 
    artist: str = None, 
    album: str = None, 
    title: str = None
) -> Tuple[bool, str, str]:
    """
    Move file to organized library structure with Windows path handling.
    Returns (success, destination_path, message)
    """
    try:
        # Normalize paths for Windows
        source_path = os.path.normpath(source_path)
        library_path = os.path.normpath(library_path)
        
        print(f"[upload] Moving file from: {source_path}")
        print(f"[upload] To library: {library_path}")
        
        # Ensure source file exists
        if not os.path.exists(source_path):
            return False, "", f"Source file not found: {source_path}"
        
        # Ensure library directory exists
        os.makedirs(library_path, exist_ok=True)
        
        filename = os.path.basename(source_path)
        extension = get_file_extension(filename)
        
        # If we have metadata, create organized structure
        if artist and album and title:
            album_dir = create_directory_structure(library_path, artist, album)
            safe_filename = create_safe_filename(artist, album, title, extension)
            destination = os.path.join(album_dir, safe_filename)
            # Create relative path for display
            relative_path = os.path.join(
                os.path.basename(os.path.join(library_path, artist)), 
                album, 
                safe_filename
            )
        else:
            # Fallback to a general upload folder
            upload_dir = os.path.join(library_path, "Uploads")
            os.makedirs(upload_dir, exist_ok=True)
            destination = os.path.join(upload_dir, secure_filename(filename))
            relative_path = os.path.join("Uploads", secure_filename(filename))
        
        # Handle duplicate filenames
        counter = 1
        original_destination = destination
        while os.path.exists(destination):
            name, ext = os.path.splitext(original_destination)
            destination = f"{name}_{counter}{ext}"
            counter += 1
        
        print(f"[upload] Final destination: {destination}")
        
        # Move the file
        shutil.move(source_path, destination)
        
        print(f"[upload] Successfully moved file to: {destination}")
        return True, destination, f"File moved to: {relative_path}"
        
    except Exception as e:
        print(f"[upload] Error moving file: {e}")
        import traceback
        traceback.print_exc()
        return False, "", f"Failed to move file: {str(e)}"


def process_uploaded_file(
    file_path: str, 
    original_filename: str, 
    upload_config: Dict
) -> Dict:
    """
    Process an uploaded file and return metadata with Windows path handling.
    """
    # Normalize path for Windows
    file_path = os.path.normpath(file_path)
    
    result = {
        'success': True,
        'filepath': file_path,
        'filename': original_filename,
        'extension': get_file_extension(original_filename).lower(),
        'tags': {},
        'error': None
    }
    
    try:
        # Generate unique ID for this file
        result['id'] = str(uuid.uuid4())[:8]
        
        print(f"[upload] Processing file: {file_path}")
        
        # Ensure file exists
        if not os.path.exists(file_path):
            result['success'] = False
            result['error'] = f"File not found: {file_path}"
            return result
        
        # Read tags if it's an MP3 file
        if result['extension'] == 'mp3':
            result['tags'] = read_mp3_tags(file_path)
            
            # Use filename as title if no title tag exists
            if not result['tags']['title']:
                name_without_ext = os.path.splitext(original_filename)[0]
                result['tags']['title'] = name_without_ext
                
        print(f"[upload] Processed file successfully: {result}")
                
    except Exception as e:
        print(f"[upload] Error processing file: {e}")
        import traceback
        traceback.print_exc()
        result['success'] = False
        result['error'] = str(e)
    
    return result


def get_tag_library_requirements() -> Dict[str, bool]:
    """Get status of tag editing library dependencies"""
    return {
        'mutagen': HAS_MUTAGEN,
        'eyed3': HAS_EYED3,
        'has_tag_support': HAS_MUTAGEN or HAS_EYED3
    }
