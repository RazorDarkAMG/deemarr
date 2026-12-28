"""
Constants and shared paths for Deemon Remote application.
"""
import os

# Directory paths
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("DATA_DIR", "/data")
DEEMON_CONFIG_DIR = (
    os.environ.get("DEEMON_CONFIG_DIR")
    or os.environ.get("CONFIG_DIR")
    or DATA_DIR
)
DEEMON_LOG_DIR = os.environ.get("LOGS_DIR", "/logs")
DEEMON_LOG_PATH = os.path.join(DEEMON_LOG_DIR, "deemon.log")
SECRET_KEY_PATH = os.path.join(DATA_DIR, ".secret_key")
ENCRYPTED_ARL_PATH = os.path.join(DATA_DIR, ".deezer_arl.enc")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
CACHE_PATH = os.path.join(DATA_DIR, "cache.json")
MONITORED_PATH = os.path.join(DATA_DIR, "monitored.json")
ARTISTS_CSV_PATH = os.path.join(DATA_DIR, "artists.csv")
DOWNLOAD_HISTORY_PATH = os.path.join(DATA_DIR, "download_history.json")
LIBRARY_INDEX_PATH = os.path.join(DATA_DIR, "library_index.json")
DEEMIX_CONFIG_PATH = os.environ.get("DEEMIX_CONFIG_PATH", "/deemix-config")
DEFAULT_UPLOADS_DIR = os.path.join(DATA_DIR, "uploads")
DEFAULT_TEMP_DIR = os.path.join(DATA_DIR, "temp")
DEFAULT_MUSIC_DIR = "/music"

# API endpoints
DEEZER_API = "https://api.deezer.com"

# Regex patterns
DOWNLOAD_LINE_RE = r"\[(?:DEEMIX|DL)\]\s*\[track_(\d+)_\d+\]\s*(.*?)\s*::\s*Track downloaded\."
DATE_PREFIX_RE = r"^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})"

# Homepage ticker subjects
HOME_TICKER_SUBJECTS = [
    ("New today", "new releases"),
    ("Top 100 Mix", "top 100"),
    ("Latin Hits", "latin hits"),
    ("Throwback Vibes", "throwback"),
    ("Chill Nights", "chill"),
    ("Puerto Rico Vibes", "puerto rico"),
    ("Reggaeton Heat", "reggaeton"),
    ("Salsa Classics", "salsa classics"),
    ("Lo-Fi Beats", "lofi"),
    ("Holiday Cheer", "christmas"),
    ("Workout Energy", "workout"),
    ("Romantic Nights", "romantic"),
    ("Trending Now", "trending"),
    ("Jazz Essentials", "jazz"),
    ("Hip Hop 2000s", "hip hop 2000s"),
    ("Afrobeats Wave", "afrobeats"),
    ("Dance Party", "dance"),
    ("Sunday Morning", "sunday morning"),
    ("Mood Boosters", "happy vibes"),
    ("Sad Bops", "sad"),
    ("Rock Legends", "rock classics"),
    ("Indie Fresh", "indie"),
    ("EDM Drops", "edm"),
    ("Country Roads", "country"),
    ("Caribbean Flow", "caribbean"),
    ("Bachata Nights", "bachata"),
    ("Trap Anthems", "trap"),
    ("Road Trip", "road trip"),
    ("Viral Tracks", "viral"),
    ("Golden Oldies", "oldies"),
    ("RnB Slow Jamz", "rnb"),
    ("Festival Fever", "festival"),
    ("Morning Coffee", "coffee"),
    ("Late Night Drive", "late night"),
    ("Study Focus", "study"),
    ("Dinner Time", "dinner"),
    ("Gospel Spirit", "gospel"),
    ("K-Pop Stars", "kpop"),
    ("Bollywood Beats", "bollywood"),
    ("Meditation Flow", "meditation"),
    ("Acoustic Chill", "acoustic"),
    ("Club Bangers", "club"),
    ("Funk Grooves", "funk"),
    ("Disco Fever", "disco"),
    ("Summer Heat", "summer"),
    ("Winter Warmth", "winter"),
    ("Piano Calm", "piano"),
    ("Guitar Vibes", "guitar"),
    ("Epic Soundtracks", "soundtracks"),
    ("Gaming Mode", "gaming"),
    ("Workout Pump", "pump"),
    ("Feel Good Pop", "pop"),
    ("90s Hip Hop", "hip hop 90s"),
    ("80s Flashback", "80s"),
    ("70s Groove", "70s"),
    ("Freestyle Party", "freestyle"),
    ("Cumbia Fiesta", "cumbia"),
    ("Merengue Power", "merengue"),
    ("Tropical Nights", "tropical"),
    ("Romantic Boleros", "boleros"),
    ("Opera Essentials", "opera"),
    ("Metal Madness", "metal"),
    ("Soul Classics", "soul"),
    ("Blues Roots", "blues"),
    ("House Vibes", "house"),
    ("Techno Pulse", "techno"),
]

# Theme template mappings
THEME_TEMPLATE_MAP = {
    'playlist': {
        'standard': 'playlist.html',
        'minimal': 'playlist1.html', 
        'grid': 'playlist3.html',
        'dynamic': 'playlist4.html',
        'dark-glitch': 'playlist5.html'
    },
    'album': {
        'standard': 'album.html',
        'enhanced': 'album1.html',
        'animated': 'album2.html', 
        'studio': 'album3.html'
    },
    'artist': {
        'standard': 'artist.html',
        'spotlight': 'artist2.html',
        'studio': 'artist3.html',
        'backstage': 'artist4.html',
        'concert-hall': 'artist5.html'
    }
}