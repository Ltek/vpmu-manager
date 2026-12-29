"""Back up and restore a game's scores and settings: PinMAME's nvram, cfg and hi files for its ROM sets.

A backup is a ZIP in ``score-backups\\<game>`` beside the app, holding the files and where each one came from.
"""

from __future__ import annotations

import json
import os
import re
import time
import zipfile
from pathlib import Path

import vm_common as common

BACKUPS = common.HOME / "score-backups"
KINDS = ("nvram", "cfg", "hi")
NAME = re.compile(r"\d{8}-\d{6}(-\d+)?-[a-z-]+\.zip")


def saved_files(tables: list[str], shared: tuple[Path | None, Path | None], sets: list[str]) -> list[Path]:
    """The game's saved files in each table's own PinMAME folder and in the shared one."""
    home, nvram = shared
    folders = [Path(t).parent / "pinmame" / kind for t in tables for kind in KINDS]
    folders += ([nvram] if nvram else []) + ([home / "cfg", home / "hi"] if home else [])
    out: dict[str, Path] = {}
    for folder in folders:
        if not folder.is_dir():
            continue
        for p in sorted(folder.iterdir()):
            if not any(p.name.lower() == s or p.name.lower().startswith(s + ".") for s in sets):
                continue
            for f in (sorted(p.rglob("*")) if p.is_dir() else [p]):
                if f.is_file():
                    out[os.path.normcase(os.path.abspath(f))] = Path(os.path.abspath(f))
    return list(out.values())


def _folder(game: str) -> Path:
    return BACKUPS / (re.sub(r"[^A-Za-z0-9._ -]+", "_", game).strip(" .") or "game")


def _write(game: str, files: list[Path], why: str) -> Path | None:
    if not files:
        return None
    folder = _folder(game)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest, n = folder / f"{stamp}-{why}.zip", 1
    while dest.exists():
        n += 1
        dest = folder / f"{stamp}-{n}-{why}.zip"
    part = dest.with_name(dest.name + ".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("files.json", json.dumps([str(f) for f in files], indent=1))
        for i, f in enumerate(files):
            z.write(f, str(i))
    os.replace(part, dest)
    return dest


def backup(game: str, tables: list[str], shared: tuple[Path | None, Path | None], sets: list[str],
           why: str = "backup") -> Path | None:
    """None when the game has saved nothing yet."""
    return _write(game, saved_files(tables, shared, sets), why)


def listing(game: str) -> list[str]:
    folder = _folder(game)
    return sorted((p.name for p in folder.glob("*.zip") if NAME.fullmatch(p.name)), reverse=True) if folder.is_dir() else []


def restore(game: str, name: str, tables: list[str], shared: tuple[Path | None, Path | None]) -> str:
    """Put a backup's files back where they were; what is there now is backed up first."""
    if not NAME.fullmatch(name) or name not in listing(game):
        raise common.Blocked("That backup is not there.")
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first: it writes the scores when it quits.")
    with zipfile.ZipFile(_folder(game) / name) as z:
        files = [Path(p) for p in json.loads(z.read("files.json"))]
        home, nvram = shared
        allowed = [Path(os.path.abspath(Path(t).parent / "pinmame" / kind)) for t in tables for kind in KINDS]
        allowed += [Path(os.path.abspath(p)) for p in ([nvram] if nvram else []) + ([home / "cfg", home / "hi"] if home else [])]
        if not all(".." not in f.parts and any(a in f.parents for a in allowed) for f in files):
            raise common.Blocked("This backup is for folders this game no longer uses; nothing was restored.")
        _write(game, [f for f in files if f.is_file()], "before-restore")
        for i, f in enumerate(files):
            f.parent.mkdir(parents=True, exist_ok=True)
            part = f.with_name(f.name + ".part")
            part.write_bytes(z.read(str(i)))
            os.replace(part, f)
    return f"Restored {len(files)} file(s) from {name}."
