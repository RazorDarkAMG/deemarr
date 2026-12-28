# DeemonWeb

[![Docker Image](https://img.shields.io/badge/GHCR-ghcr.io%2Frazordarkamg%2Fdeemonweb-2496ED?logo=docker&logoColor=white)](https://github.com/RazorDarkAMG/deemonweb/pkgs/container/deemonweb)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Build and Push Docker Image](https://github.com/RazorDarkAMG/deemonweb/actions/workflows/docker.yml/badge.svg)](https://github.com/RazorDarkAMG/deemonweb/actions/workflows/docker.yml)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support%20me-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/razoramg)

<p>
  <a href="https://ko-fi.com/razoramg" target="_blank">
    <img height="36" src="https://storage.ko-fi.com/cdn/kofi6.png?v=6" alt="Support me on Ko-fi" />
  </a>
</p>

## Présentation

**DeemonWeb** est une interface web auto-hébergée propulsée par **Flask** et **Waitress** (port `9444`), conçue pour centraliser la gestion d'une bibliothèque musicale dans un conteneur Docker léger et prêt pour la production :

- **Gestion de bibliothèque musicale** : organisation des fichiers dans `/music` selon une arborescence propre (`Artiste / Album`).
- **Métadonnées & tags audio** : édition des tags ID3/FLAC, pochettes d'albums et fichiers de paroles `.lrc`.
- **Upload audio & conversion FFmpeg** : import par lot (MP3, FLAC, WAV), conversion WAV vers MP3 et normalisation de volume via FFmpeg.
- **Automatisation & suivi** : gestion des artistes/playlists suivis, historique, planification des tâches et interface de configuration complète.
- **Sécurité intégrée** : assistant de premier démarrage (`/welcome`), authentification par session, protection CSRF, filtrage IP et support 2FA (TOTP).

---

## Déploiement rapide (Docker Compose / Arcane)

Créez un fichier `docker-compose.yml` :

```yaml
services:
  deemonweb:
    image: ghcr.io/razordarkamg/deemonweb:latest
    container_name: deemonweb
    user: "1000:100"
    ports:
      - "9444:9444"
    environment:
      - TZ=Europe/Paris
      - DATA_DIR=/data
      - APP_SECRET_KEY=remplacez-moi-par-une-cle-secrete-longue
    volumes:
      - ./data:/data
      - /chemin/vers/ta/musique:/music
    restart: unless-stopped
```

### Paramètres

| Paramètre | Description | Valeur par défaut |
| --- | --- | --- |
| `ports` | Port exposé pour l'interface web | `9444:9444` |
| `user` | UID:GID non-root utilisé dans le conteneur | `1000:100` |
| `TZ` | Fuseau horaire du conteneur | `Europe/Paris` |
| `DATA_DIR` | Répertoire de stockage des données runtime | `/data` |
| `APP_SECRET_KEY` | Clé secrète Flask pour sécuriser les sessions | *(à définir)* |
| `./data:/data` | Volume persistant (configuration, cache, uploads temporaires) | `/data` |
| `/chemin/vers/ta/musique:/music` | Volume pointant vers votre bibliothèque musicale | `/music` |

### Premier lancement

1. Démarrez la stack depuis **Arcane** (ou avec `docker compose up -d`).
2. Assurez-vous que les répertoires hôtes montés sur `/data` et `/music` appartiennent bien à l'utilisateur `1000:100` (ou disposent des droits d'écriture).
3. Ouvrez votre navigateur sur :

```text
http://<adresse-du-serveur>:9444/welcome
```

Suivez l'assistant de configuration initiale pour créer votre compte administrateur et enregistrer vos paramètres.

---

## Structure & persistance

Le code de l'application (`/app`) est strictement séparé des données runtime (`/data`), ce qui permet de mettre à jour l'image Docker sans perte de configuration ni d'historique :

```text
/app                  # Code source Python (Flask, templates, static)
/data                 # Volume persistant (DATA_DIR)
├── config.json       # Configuration de l'application et sécurité
├── cache.json        # Cache de la page d'accueil
├── monitored.json    # Suivi des artistes et playlists
├── artists.csv       # Import/liste d'artistes (optionnel)
├── download_history.json
├── uploads/          # Dossier temporaire pour les uploads audio
└── temp/             # Dossier temporaire de traitement
/music                # Bibliothèque musicale organisée
```

---

## Build & CI

À chaque `push` sur la branche `main`, le workflow GitHub Actions [`.github/workflows/docker.yml`](.github/workflows/docker.yml) construit et publie automatiquement l'image sur GitHub Container Registry :

```text
ghcr.io/razordarkamg/deemonweb:latest
```

---

## Crédits

Ce projet s'appuie sur le travail de la communauté open-source :

- **[deemon](https://github.com/digitalec/deemon)** — outil de suivi des nouvelles sorties d'artistes
- **[bambanah/deemix](https://github.com/bambanah/deemix)** — projet Deemix maintenu par Bambanah (initialement créé par RemixDev)
- **[Flask](https://flask.palletsprojects.com/)** & **[Waitress](https://docs.pylonsproject.org/projects/waitress/)** — serveur web Python
- **[FFmpeg](https://ffmpeg.org/)**, **[Mutagen](https://mutagen.readthedocs.io/)** & **[eyeD3](https://eyed3.readthedocs.io/)** — traitement audio et métadonnées
