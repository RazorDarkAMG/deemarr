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
from .constants import DOWNLOAD_LINE_RE, DATE_PREFIX_RE


def _deemon_env(extra=None, cfg=None):
    """Build subprocess environment redirecting deemon CLI config/logs to /data and /logs and passing resolved ARL."""
    from .config import ensure_deemon_paths, get_deemon_xdg_config_home, get_effective_deezer_arl
    ensure_deemon_paths()
    env = os.environ.copy()
    xdg_home = get_deemon_xdg_config_home()
    if xdg_home:
        env["XDG_CONFIG_HOME"] = xdg_home
    resolved_arl = get_effective_deezer_arl(cfg)
    if resolved_arl and not env.get("DEEZER_ARL"):
        env["DEEZER_ARL"] = resolved_arl
    if extra:
        env.update(extra)
    return env


def run_cmd(command, env=None, live_echo=True, cwd=None):
    """Execute shell command and return exit code, stdout, stderr"""
    import time
    effective_env = _deemon_env(env) if env is None else env
    print(f"CMD @ {time.strftime('%Y-%m-%d %H:%M:%S')}] {command}")
    if cwd:
        print(f"CWD: {cwd}")
    sys.stdout.flush()

    if live_echo:
        proc = subprocess.Popen(
            command, shell=True,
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
        proc.stdout.close()
        code = proc.wait()
        out = ''.join(out_lines)
        err = ''
        print(f"[CMD DONE] exit={code}\n")
        sys.stdout.flush()
        return code, out[-2000:], err
    else:
        completed = subprocess.run(
            command, shell=True, capture_output=True, text=True, env=effective_env, cwd=cwd
        )
        return completed.returncode, completed.stdout, completed.stderr


def deemix_download(url, arl, cfg):
    """Download content using deemix"""
    from .config import get_effective_deezer_arl
    deemix_cmd = (cfg.get("paths", {}).get("deemix_cmd") or "").strip()
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    effective_arl = (arl or "").strip() or get_effective_deezer_arl(cfg)
    extra = {"DEEZER_ARL": effective_arl} if effective_arl else None
    cmd = f'{deemix_cmd} {shlex.quote(url)}' if deemix_cmd else f'deemix {shlex.quote(url)}'
    return run_cmd(cmd, env=_deemon_env(extra, cfg=cfg), cwd=workdir if workdir else None)


def deemix_download_album(playlist_url, output_path, arl, cfg):
    """Download playlist as album using deemix -p command with proper Windows path handling"""
    from .config import get_effective_deezer_arl
    deemix_cmd = (cfg.get("paths", {}).get("deemix_cmd") or "").strip()
    workdir = (cfg.get("paths", {}).get("deemon_workdir") or "").strip()
    effective_arl = (arl or "").strip() or get_effective_deezer_arl(cfg)
    extra = {"DEEZER_ARL": effective_arl} if effective_arl else None
    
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
    
    return run_cmd(cmd, env=_deemon_env(extra, cfg=cfg), cwd=workdir if workdir else None)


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
    return run_cmd(cmd, cwd=workdir if workdir else None)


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
    return run_cmd(cmd, cwd=workdir if workdir else None)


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