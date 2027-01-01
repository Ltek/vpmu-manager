"""VPMU Manager's own update: the newest ZIP on the ``release-files`` branch of Ltek/vpmu-manager.

Only when "Check for app update" is pressed, never at start (no network there to wait for). The launcher copies
``_update\\ready`` over the app before starting Python, so nothing running is replaced.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Callable

import vm_common as common
from vm_version import VERSION

API = "https://api.github.com/repos/Ltek/vpmu-manager/contents/?ref=release-files"
PREFIX = "https://raw.githubusercontent.com/Ltek/vpmu-manager/release-files/"
NAME = re.compile(r"^vpmu-manager-v([0-9][0-9.]*)-win64-portable\.zip$")


def newest(listing: list[dict]) -> dict | None:
    fits = []
    for f in listing:
        m = NAME.match(str(f.get("name", "")))
        if m and str(f.get("download_url", "")).startswith(PREFIX):
            fits.append((common.version_key(m.group(1)), m.group(1), f))
    if not fits:
        return None
    _, version, f = max(fits, key=lambda x: x[0])
    return {"version": version, "name": f["name"], "url": f["download_url"], "sha": f.get("sha", "")}


def git_hash(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()  # noqa: S324 - git's own file hash


def stage(zip_path: Path, app_dir: Path) -> Path:
    target = app_dir / "_update" / "ready"
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = [p for p in re.split(r"[\\/]+", info.filename) if p][1:]  # without the ZIP's top folder
            if not parts or any(p in ("..", ".") or ":" in p for p in parts):
                raise OSError("The update ZIP holds an unsafe path: " + info.filename)
            dest = target.joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    if not (target / "vpmu_manager.py").is_file():
        shutil.rmtree(target)
        raise OSError("The update ZIP is not a VPMU Manager build.")
    return target


def staged(app_dir: Path = common.APP_DIR) -> bool:
    return (app_dir / "_update" / "ready" / "vpmu_manager.py").is_file()


def restart_script(app_dir: Path, pid: int, port: int) -> str:
    """A ``.bat`` that waits for the app to close, then starts ``run_manager.bat`` again (which copies the staged
    update in), on the same port and without a new browser tab: the open page reloads itself."""
    lines = [
        "@echo off",
        "set /a WAITED=0",
        ":wait",
        f'tasklist /FI "PID eq {int(pid)}" 2>nul | find " {int(pid)} " >nul',
        "if errorlevel 1 goto go",
        "set /a WAITED+=1",
        "if %WAITED% GEQ 60 goto go",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":go",
        f'start "VPMU Manager" /min /D "{app_dir}" cmd /c ""{app_dir}\\run_manager.bat" --no-browser --port {int(port)}"',
        'del "%~f0" >nul 2>&1 & exit',
    ]
    return "\r\n".join(lines) + "\r\n"


def restart(port: int, app_dir: Path = common.APP_DIR) -> None:
    helper = Path(tempfile.gettempdir()) / f"vpmu-manager-update-{os.getpid()}.bat"
    helper.write_bytes(restart_script(app_dir, os.getpid(), port).encode("mbcs" if common.WINDOWS else "utf-8", errors="replace"))
    flags = 0x00000008 | 0x00000200 if common.WINDOWS else 0  # detached, its own process group
    subprocess.Popen(["cmd", "/c", "start", "VPMU Manager update", "/min", "cmd", "/c", str(helper)], creationflags=flags,
                     close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(app_dir: Path = common.APP_DIR, fetch: Callable[[str], str] = common.fetch) -> str:
    """Download and stage a newer version; says what happened. Never stops the app from starting."""
    try:
        info = newest(json.loads(fetch(API)))
        if not info or common.version_key(info["version"]) <= common.version_key(VERSION):
            return f"VPMU Manager {VERSION} is up to date."
        path = common.DOWNLOADS / info["name"]
        path.unlink(missing_ok=True)
        common.download(info["url"], path, unpacked=1.0)
        if info["sha"] and git_hash(path.read_bytes()) != info["sha"]:
            path.unlink()
            return "The update did not match the file on GitHub; it was deleted."
        stage(path, app_dir)
        path.unlink()
        return f"Updating VPMU Manager to {info['version']}."
    except Exception as exc:  # noqa: BLE001
        return f"Could not check for a newer VPMU Manager ({exc})."
