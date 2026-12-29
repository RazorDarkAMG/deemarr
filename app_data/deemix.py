"""
Deemix/Deemon CLI integration and log parsing for Deemon Remote application.
"""
import os
import re
import shlex
import platform
import subprocess
import sys
from datetime import datetime, timedelta
from .constants import DOWNLOAD_LINE_RE, DATE_PREFIX_RE, DEFAULT_MUSIC_DIR, DEFAULT_TEMP_DIR


def _deemon_env(extra=None, cfg=None):
    """Build subprocess environment redirecting deemon/deemix config, temp, and logs to writable /data paths."""
    from .config import ensure_deemon_paths, get_deemon_xdg_config_home, get_effective_deezer_arl
    ensure_deemon_paths()
    env = os.environ.copy()
    xdg_home = get_deemon_xdg_config_home()
    if xdg_home:
        env["XDG_CONFIG_HOME"] = xdg_home

    # Ensure TMPDIR/TEMP/TMP point to a writable /data/temp dir so deemix never hits
    # PermissionError on shared /tmp/deemix-imgs/*.jpg under non-root UID/GID (e.g. 1000:100).
    temp_dir = (
        ((cfg or {}).get("paths", {}).get("temp_download_folder") or "").strip()
        or DEFAULT_TEMP_DIR
    )
    try:
        os.makedirs(temp_dir, exist_ok=True)
        os.makedirs(os.path.join(temp_dir, "deemix-imgs"), exist_ok=True)
        if os.access(temp_dir, os.W_OK | os.X_OK):
            env["TMPDIR"] = temp_dir
            env["TEMP"] = temp_dir
            env["TMP"] = temp_dir
    except OSError:
        pass

    resolved_arl = get_effective_deezer_arl(cfg)
    if resolved_arl and not env.get("DEEZER_ARL"):
        env["DEEZER_ARL"] = resolved_arl
    if extra:
        env.update(extra)
    return env


def run_cmd(command, env=None, live_echo=True, cwd=None, on_line=None):
    """Execute shell command and return exit code, stdout, stderr"""
    import time
    effective_env = _deemon_env(env) if env is None else env
    print(f"CMD @ {time.strftime('%Y-%m-%d %H:%M:%S')}] {command}")
    if cwd:
        print(f"CWD: {cwd}")
    sys.stdout.flush()

    auto_track = False
    cmd_str = str(command or "").strip()
    if on_line is None and cmd_str.startswith("deemon download"):
        try:
            from .monitoring import begin_deemon_activity, update_deemon_activity_from_line
            begin_deemon_activity("deemon download", initial_status="downloading")
            on_line = update_deemon_activity_from_line
            auto_track = True
        except Exception:
            auto_track = False

    if live_echo:
        proc = subprocess.Popen(
            command, shell=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=effective_env,
            cwd=cwd
        )
        out_lines = []
        for line in iter(proc.stdout.readline, ''):
            if not line:
                break
            print(line, end='')
            out_lines.append(line)
            if on_line is not None:
                try:
                    on_line(line)
                except Exception:
                    pass
        proc.stdout.close()
        code = proc.wait()
        out = ''.join(out_lines)
        err = ''
        print(f"[CMD DONE] exit={code}\n")
        sys.stdout.flush()
        if auto_track:
            try:
                from .monitoring import parse_deemon_refresh_downloads, finish_deemon_activity
                dl_info = parse_deemon_refresh_downloads(stdout_text=out)
                finish_deemon_activity(
                    status="idle" if code == 0 else "error",
                    error=None if code == 0 else f"deemon download exited with code {code}",
                    dl_info=dl_info,
                    action="deemon download",
                )
            except Exception:
                pass
        return code, out[-2000:], err
    else:
        completed = subprocess.run(
            command, shell=True, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=effective_env, cwd=cwd
        )
        if on_line is not None:
            for line in (completed.stdout or "").splitlines():
                try:
                    on_line(line)
                except Exception:
                    pass
        if auto_track:
            try:
                from .monitoring import parse_deemon_refresh_downloads, finish_deemon_activity
                dl_info = parse_deemon_refresh_downloads(stdout_text=completed.stdout or "")
                finish_deemon_activity(
                    status="idle" if completed.returncode == 0 else "error",
                    error=None if completed.returncode == 0 else (completed.stderr or f"exit {completed.returncode}")[:240],
                    dl_info=dl_info,
                    action="deemon download",
                )
            except Exception:
                pass
        return completed.returncode, completed.stdout, completed.stderr


def deemix_download(url, arl, cfg, on_line=None):
    """Download content using deemix CLI non-interactively into the music library."""
    from .config import (
        get_effective_deezer_arl,
        sync_deemix_arl_file,
        sync_deemix_config_file,
        get_deemix_configured_bitrate,
    )
    deemix_cmd = (cfg.get("paths", {}).get("deemix_cmd") or "").strip()
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    music_dir = (
        (cfg.get("upload", {}).get("music_library_path") or "").strip()
        or (cfg.get("youtube", {}).get("base_music_dir") or "").strip()
        or DEFAULT_MUSIC_DIR
    )
    effective_arl = (arl or "").strip() or get_effective_deezer_arl(cfg)
    extra = {"DEEZER_ARL": effective_arl} if effective_arl else None
    run_env = _deemon_env(extra, cfg=cfg)
    xdg_home = run_env.get("XDG_CONFIG_HOME")
    sync_deemix_config_file(xdg_home=xdg_home, download_location=music_dir)
    if effective_arl:
        sync_deemix_arl_file(effective_arl, xdg_home=xdg_home)

    cli_bitrate, _ = get_deemix_configured_bitrate(xdg_home=xdg_home)
    bitrate_flag = f" -b {shlex.quote(cli_bitrate)}" if cli_bitrate else ""

    quoted_url = shlex.quote(url)
    if deemix_cmd:
        has_path_flag = (" -p " in f" {deemix_cmd} ") or (" --path " in f" {deemix_cmd} ")
        has_br_flag = (" -b " in f" {deemix_cmd} ") or (" --bitrate " in f" {deemix_cmd} ")
        path_part = "" if has_path_flag else f" -p {shlex.quote(music_dir)}"
        br_part = "" if has_br_flag else bitrate_flag
        cmd = f'{deemix_cmd}{path_part}{br_part} {quoted_url}'
    else:
        cmd = f'deemix -p {shlex.quote(music_dir)}{bitrate_flag} {quoted_url}'
    return run_cmd(cmd, env=run_env, cwd=workdir if workdir else None, on_line=on_line)


def deemix_download_album(playlist_url, output_path, arl, cfg):
    """Download playlist as album using deemix -p command with proper Windows path handling"""
    from .config import get_effective_deezer_arl, sync_deemix_arl_file
    deemix_cmd = (cfg.get("paths", {}).get("deemix_cmd") or "").strip()
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    effective_arl = (arl or "").strip() or get_effective_deezer_arl(cfg)
    extra = {"DEEZER_ARL": effective_arl} if effective_arl else None
    run_env = _deemon_env(extra, cfg=cfg)
    if effective_arl:
        sync_deemix_arl_file(effective_arl, xdg_home=run_env.get("XDG_CONFIG_HOME"))
    
    if platform.system() == "Windows":
        normalized_path = output_path.replace('/', '\\')
        quoted_path = f'"{normalized_path}"'
    else:
        quoted_path = shlex.quote(output_path)
    
    quoted_url = shlex.quote(playlist_url)
    
    if deemix_cmd:
        cmd = f'{deemix_cmd} -p {quoted_path} {quoted_url}'
    else:
        cmd = f'deemix -p {quoted_path} {quoted_url}'
    
    return run_cmd(cmd, env=run_env, cwd=workdir if workdir else None)


def monitor_artist(name_or_id, action="add", cfg=None, release_types=None):
    """Add, update, or remove artist monitoring via deemon with optional per-artist record_type."""
    if cfg is None:
        from .config import load_cfg
        cfg = load_cfg()

    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()

    target = str(name_or_id).strip()
    m = re.search(r"/artist/(\d+)", target)
    if m:
        target = m.group(1)
    m2 = re.search(r"(\d+)", target)
    aid = m2.group(1) if m2 else target

    if (action or "").lower() == "remove":
        cmd = f"deemon monitor --remove --artist-id {aid}"
    else:
        record_type_flag = ""
        if release_types is not None:
            from .monitoring import release_types_to_deemon_record_types
            deemon_rts = release_types_to_deemon_record_types(release_types)
            if deemon_rts:
                record_type_flag = f" --record-type {deemon_rts[0]}"
        cmd = f"deemon monitor --artist-id {aid}{record_type_flag}"
    from .monitoring import (
        is_deemon_activity_active,
        begin_deemon_activity,
        update_deemon_activity_from_line,
        finish_deemon_activity,
        parse_deemon_refresh_downloads,
    )
    should_track = not is_deemon_activity_active()
    if should_track:
        begin_deemon_activity("deemon monitor", initial_status="scanning")
    code, out, err = run_cmd(
        cmd,
        cwd=workdir if workdir else None,
        on_line=update_deemon_activity_from_line if should_track else None,
    )
    if should_track:
        dl_info = parse_deemon_refresh_downloads(stdout_text=out or "")
        finish_deemon_activity(
            status="idle" if code == 0 else "error",
            error=None if code == 0 else (err or out or f"deemon monitor exited with code {code}").strip()[-240:],
            dl_info=dl_info if dl_info.get("has_downloads") else None,
            action="deemon monitor",
        )
    return code, out, err


def monitor_playlist(link_or_id, action="add", cfg=None):
    """Add or remove playlist monitoring via deemon"""
    if cfg is None:
        from .config import load_cfg
        cfg = load_cfg()
    
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    
    raw = str(link_or_id).strip()
    pid = None
    m = re.search(r"/playlist/(\d+)", raw)
    if m:
        pid = m.group(1)
    else:
        m2 = re.search(r"^(\d+)$", raw)
        if m2:
            pid = m2.group(1)
    link = f"https://www.deezer.com/playlist/{pid}" if pid else raw

    if (action or "").lower() == "remove":
        cmd = f"deemon monitor --remove --playlist {shlex.quote(link)}"
    else:
        cmd = f"deemon monitor --playlist {shlex.quote(link)}"
    from .monitoring import (
        is_deemon_activity_active,
        begin_deemon_activity,
        update_deemon_activity_from_line,
        finish_deemon_activity,
        parse_deemon_refresh_downloads,
    )
    should_track = not is_deemon_activity_active()
    if should_track:
        begin_deemon_activity("deemon monitor", initial_status="scanning")
    code, out, err = run_cmd(
        cmd,
        cwd=workdir if workdir else None,
        on_line=update_deemon_activity_from_line if should_track else None,
    )
    if should_track:
        dl_info = parse_deemon_refresh_downloads(stdout_text=out or "")
        finish_deemon_activity(
            status="idle" if code == 0 else "error",
            error=None if code == 0 else (err or out or f"deemon monitor exited with code {code}").strip()[-240:],
            dl_info=dl_info if dl_info.get("has_downloads") else None,
            action="deemon monitor",
        )
    return code, out, err


def parse_recent_tracks(days=2, limit=24):
    """Parse deemon/deemix log and return a list of recent track dicts."""
    from .config import load_cfg, config_exists
    from .deezer import deezer_search_tracks
    
    if not config_exists():
        return []
    cfg = load_cfg()
    log_path = cfg.get("paths", {}).get("deemon_log") or ""
    results = []
    if not os.path.exists(log_path): 
        return results
    cutoff = datetime.now() - timedelta(days=days)
    
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "Track downloaded." not in line:
                continue
            mdate = re.search(DATE_PREFIX_RE, line)
            if not mdate:
                continue
            dt_str = mdate.group(1) + " " + mdate.group(2)
            try:
                dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
            if dt < cutoff:
                continue
            m = re.search(DOWNLOAD_LINE_RE, line)
            human = m.group(2).strip() if m else None
            if not human or " - " not in human:
                continue
            artist, title = [t.strip() for t in human.split(" - ", 1)]
            tr = deezer_search_tracks(f'artist:"{artist}" track:"{title}"') or deezer_search_tracks(f'{artist} {title}')
            if tr:
                results.append(tr)
            if len(results) >= limit:
                break
    return results


def parse_recent_albums(days=2, limit=50):
    """Parse deemon/deemix log and return a list of recent album dicts."""
    from .config import load_cfg, config_exists
    from .deezer import deezer_search_tracks
    
    if not config_exists():
        return []
    cfg = load_cfg()
    log_path = cfg.get("paths", {}).get("deemon_log") or ""
    results, albums = [], {}
    if not os.path.exists(log_path): 
        return results
    cutoff = datetime.now() - timedelta(days=days)
    
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "Track downloaded." not in line: 
                continue
            mdate = re.search(DATE_PREFIX_RE, line)
            if not mdate: 
                continue
            dt_str = mdate.group(1) + " " + mdate.group(2)
            try: 
                dt = datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
            except: 
                continue
            if dt < cutoff: 
                continue
            m = re.search(DOWNLOAD_LINE_RE, line)
            human = m.group(2).strip() if m else None
            if not human or " - " not in human: 
                continue
            artist, title = [t.strip() for t in human.split(" - ", 1)]
            tr = deezer_search_tracks(f'artist:"{artist}" track:"{title}"') or deezer_search_tracks(f'{artist} {title}')
            if not tr: 
                continue
            album = tr.get("album") or {}
            alb_id = album.get("id")
            if not alb_id: 
                continue
            key = str(alb_id)
            if key not in albums:
                albums[key] = {
                    "album_id": key,
                    "title": album.get("title") or "Unknown Album",
                    "cover": album.get("cover_xl") or album.get("cover_big") or album.get("cover"),
                    "artist": tr.get("artist", {}).get("name") or artist,
                    "date": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "tracks": set([title])
                }
            else:
                albums[key]["tracks"].add(title)
                if dt.strftime("%Y-%m-%d %H:%M:%S") > albums[key]["date"]:
                    albums[key]["date"] = dt.strftime("%Y-%m-%d %H:%M:%S")
    
    for a in albums.values():
        a["track_count"] = len(a["tracks"])
        a["tracks"] = sorted(list(a["tracks"]))[:10]
        results.append(a)
    results.sort(key=lambda x: x["date"], reverse=True)
    return results[:limit]