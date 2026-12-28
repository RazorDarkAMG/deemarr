"""
MP3 metadata handling for Deemon Remote application.
"""
import os
import base64
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, APIC, ID3NoHeaderError, TIT2, TPE1, TALB, TPE2, TCON, TDRC, TRCK


def update_mp3_metadata(file_path, album_name, artist_name, genre=None, year=None, track_title=None, track_number=None):
    """Update MP3 ID3 tags with new album information"""
    try:
        try:
            audio = MP3(file_path, ID3=ID3)
        except ID3NoHeaderError:
            audio = MP3(file_path)
            audio.add_tags()
        
        if track_title:
            audio["TIT2"] = TIT2(encoding=3, text=track_title)
        if artist_name:
            audio["TPE1"] = TPE1(encoding=3, text=artist_name)
            audio["TPE2"] = TPE2(encoding=3, text=artist_name)
        if album_name:
            audio["TALB"] = TALB(encoding=3, text=album_name)
        if genre:
            audio["TCON"] = TCON(encoding=3, text=genre)
        if year:
            audio["TDRC"] = TDRC(encoding=3, text=str(year))
        if track_number:
            audio["TRCK"] = TRCK(encoding=3, text=str(track_number))
        
        audio.save()
        print(f"[update_mp3_metadata] Updated metadata for: {os.path.basename(file_path)}")
        return True
    except Exception as e:
        print(f"[update_mp3_metadata] Error updating {file_path}: {e}")
        return False


def apply_album_art_to_files(file_paths, album_art_data):
    """Apply album art to a list of MP3 files"""
    try:
        # Handle base64 data URL format
        if isinstance(album_art_data, str):
            if album_art_data.startswith('data:image'):
                header, encoded = album_art_data.split(',', 1)
                image_data = base64.b64decode(encoded)
            else:
                image_data = base64.b64decode(album_art_data)
        else:
            # Already bytes
            image_data = album_art_data
        
        # Detect MIME type from image data
        mime_type = 'image/jpeg'
        if image_data.startswith(b'\x89PNG'):
            mime_type = 'image/png'
        elif image_data.startswith(b'GIF'):
            mime_type = 'image/gif'
        
        success_count = 0
        for file_path in file_paths:
            try:
                audio = MP3(file_path, ID3=ID3)
                
                # Remove existing album art
                for key in list(audio.keys()):
                    if key.startswith("APIC"):
                        del audio[key]
                
                # Add new album art
                audio.add(APIC(
                    encoding=3,
                    mime=mime_type,
                    type=3,  # Cover (front)
                    desc='Cover',
                    data=image_data
                ))
                
                audio.save()
                success_count += 1
                print(f"[apply_album_art_to_files] Applied album art to: {os.path.basename(file_path)}")
            except Exception as e:
                print(f"[apply_album_art_to_files] Error applying art to {file_path}: {e}")
        
        print(f"[apply_album_art_to_files] Successfully applied art to {success_count}/{len(file_paths)} files")
        return True
    except Exception as e:
        print(f"[apply_album_art_to_files] Error: {e}")
        return False
