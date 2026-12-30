<p align="center">
  <img src="static/images/logo-banner.png" width="420" alt="Deemarr" />
</p>

<p align="center">
  <a href="https://github.com/RazorDarkAMG/deemarr/actions/workflows/docker.yml">
    <img src="https://github.com/RazorDarkAMG/deemarr/actions/workflows/docker.yml/badge.svg" alt="Build and Push Docker Image" />
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white" alt="Python 3.11" />
  </a>
  <a href="https://github.com/RazorDarkAMG/deemarr/pkgs/container/deemarr">
    <img src="https://img.shields.io/badge/GHCR-ghcr.io%2Frazordarkamg%2Fdeemarr-2496ED?logo=docker&logoColor=white" alt="GHCR Docker Image" />
  </a>
  <a href="https://ko-fi.com/razoramg">
    <img src="https://img.shields.io/badge/Ko--fi-Support%20me-FF5E5B?logo=ko-fi&logoColor=white" alt="Ko-fi" />
  </a>
</p>

## Overview

**Deemarr** is a self-hosted web interface powered by **Flask** and **Waitress** (port `9444`), designed to centralize music library management in a lightweight, production-ready Docker container:

- **Music Library Management**: Organizes audio files in `/music` using a clean `Artist / Album` directory structure.
- **Metadata & Audio Tagging**: Edit ID3/FLAC tags, album artwork, and `.lrc` lyrics files.
- **Audio Uploads & FFmpeg Processing**: Batch upload support (MP3, FLAC, WAV), WAV-to-MP3 conversion, and volume normalization powered by FFmpeg.
- **Automation & Monitoring**: Manage monitored artists and playlists, track history, schedule background jobs, and configure everything from the web UI.
- **Built-in Security**: First-run setup wizard (`/welcome`), session authentication, CSRF protection, IP allow/deny lists, and 2FA (TOTP) support.

---

## ✨ Key Features

- 🔄 **Smart Monitoring & Sync (`deemon` + `deemix`)**: Follow artists and automatically download missing releases (albums, EPs, singles) using your existing Deemix configuration and ARL stored securely in `/data`.
- 🔍 **Track-by-Track Local Library Matching**: Indexes your `/music` library via `mutagen` (`library_index.json`) to accurately mark releases as **In Library**, skip already-owned tracks, and avoid duplicates.
- 🏷️ **Metadata Rules & `Force Album Artist`**: Override `GENRE` and force `ALBUMARTIST` per artist (while preserving featuring credits in `ARTIST`). Automatically moves credited releases into the target artist's folder, renames folder prefixes, and applies the same rules to both automatic and manual downloads.
- 📊 **Live Activity & Paginated History**: Real-time **Downloads / Activity** dashboard showing global batch progress (`X / Y releases`, total tracks) and full support for manual downloads, backed by a 1,000-entry history paginated by 25 items with direct links to artist pages.
- 🔔 **Rich Notifications (Web & Gotify)**: In-app notification center and structured Gotify summaries with release breakdown (albums, EPs, singles), track count, total downloaded size (`MB`/`GB`/`TB`), and artist-prefixed alerts.
- 🌙 **Modern Dark UI**: Unified dark interface across dashboard, artist pages, album modals, and settings, featuring strict single-row dashboard grids, quick-download hover actions on missing releases, and toast notifications.
- 🐳 **Self-Hosted & Ready for Docker**: Multi-arch image (`linux/amd64`, `linux/arm64`) with clean volumes (`/data`, `/logs`, `/music`), non-root execution (`1000:1000`), automatic `APP_SECRET_KEY` persistence, and zero paid third-party dependencies (Last.fm removed).

---

## Quick Start (Docker Compose / Arcane)

Create a `docker-compose.yml` file:

```yaml
services:
  deemarr:
    image: ghcr.io/razordarkamg/deemarr:latest
    container_name: deemarr
    user: "1000:1000"
    ports:
      - "9444:9444"
    environment:
      - TZ=Europe/Paris
    volumes:
      - ./data:/data
      - ./logs:/logs
      - /path/to/music:/music
      # Optional: share Deemix ARL and download/naming config automatically (read-only)
      - ./deemix-config/login.json:/deemix-config/login.json:ro
      - ./deemix-config/config.json:/deemix-config/config.json:ro
    restart: unless-stopped

  deemix:
    image: ghcr.io/razordarkamg/deemix:latest
    container_name: deemix
    restart: unless-stopped
    user: "1000:1000"
    ports:
      - "6595:6595"
    environment:
      - DEEMIX_SINGLE_USER=true
      - DEEMIX_HOST=0.0.0.0
    volumes:
      - ./deemix-config:/config
      - /path/to/music:/music
```

### Configuration Parameters

| Parameter | Description | Default |
| --- | --- | --- |
| `ports` | Exposed port for the web interface | `9444:9444` |
| `user` | Non-root UID:GID used inside the container | `1000:1000` |
| `TZ` | Container timezone | `Europe/Paris` |
| `APP_SECRET_KEY` | Optional Flask secret key (auto-generated and persisted in `/data/.secret_key` if omitted) | *(auto-generated)* |
| `./data:/data` | Persistent volume for configuration, cache, secret key, and temp uploads | `/data` |
| `./logs:/logs` | Persistent volume for Deemon and application logs (`/logs/deemon.log`) | `/logs` |
| `/path/to/music:/music` | Host music library directory shared with `deemix` | `/music` |
| `./deemix-config/login.json:/deemix-config/login.json:ro` | Optional read-only mount to auto-detect the Deezer ARL from Deemix (priority: `DEEZER_ARL` env → UI → `login.json`) | `/deemix-config/login.json` |
| `./deemix-config/config.json:/deemix-config/config.json:ro` | Optional read-only mount using your Deemix `config.json` as the single source of truth for folder structure, file naming, bitrate, and download settings (never modified; `downloadLocation` is automatically forced to `/music` internally) | `/deemix-config/config.json` |

### First Launch

1. Deploy the stack from **Arcane** (or run `docker compose up -d`).
2. Make sure the host directories mounted to `/data`, `/logs`, and `/music` are owned by `1000:1000` (or writable by that UID:GID).
3. Open your browser and navigate to:

```text
http://<server-address>:9444/welcome
```

Follow the initial setup wizard to create your administrator account and save your settings.

---

## Structure & Persistence

Application code (`/app`) is strictly separated from runtime data (`/data`), allowing safe container image updates without losing configuration or history:

```text
/app                  # Python application code (Flask, templates, static)
/data                 # Persistent application data (config.json, .secret_key, cache, uploads)
├── .secret_key       # Auto-generated secret key (0600)
├── .deezer_arl.enc   # Encrypted Deezer ARL token (0600)
├── config.json       # Application and security settings
├── library_index.json # Read-only local /music library index
├── cache.json        # Homepage cache
├── monitored.json    # Monitored artists and playlists
├── artists.csv       # Optional artist list / CSV import
├── download_history.json
├── uploads/          # Temporary folder for audio uploads
└── temp/             # Temporary processing folder
/logs                 # Persistent log volume (deemon.log)
/music                # Organized music library (shared with deemix)
```

---

## Build & CI

On every push to the `main` branch, the GitHub Actions workflow [`.github/workflows/docker.yml`](.github/workflows/docker.yml) automatically builds and publishes the container image to GitHub Container Registry:

```text
ghcr.io/razordarkamg/deemarr:latest
```

---

## Credits

This project builds upon the work of the open-source community:

- **[deemon](https://github.com/digitalec/deemon)** — automated artist release monitoring tool
- **[bambanah/deemix](https://github.com/bambanah/deemix)** — revived Deemix project maintained by Bambanah (originally created by RemixDev)
- **[Flask](https://flask.palletsprojects.com/)** & **[Waitress](https://docs.pylonsproject.org/projects/waitress/)** — Python web framework and WSGI server
- **[FFmpeg](https://ffmpeg.org/)**, **[Mutagen](https://mutagen.readthedocs.io/)** & **[eyeD3](https://eyed3.readthedocs.io/)** — audio processing and metadata tagging

---

## Support

If you find this project useful, you can support its development on Ko-fi:

<p>
  <a href="https://ko-fi.com/razoramg" target="_blank">
    <img height="36" src="https://storage.ko-fi.com/cdn/kofi6.png?v=6" alt="Support me on Ko-fi" />
  </a>
</p>
