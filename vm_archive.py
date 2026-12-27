"""A table's archive (ZIP, 7z, RAR) and the files that come with a table (.nix, .ini, .vbs, .directb2s).

An archive is unpacked once into ``<downloads>/unpacked`` and read from there. ZIP is read by Python; 7z and RAR by
Windows' own tar.exe (libarchive), so nothing is bundled.
"""

from __future__ import annotations

import filecmp
import hashlib
import os
import re
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Any

import vm_common as common
import vm_layouts as layouts

ARCHIVES = (".zip", ".7z", ".rar")
SCREEN_FILES = (".nix", ".ini")  # the ones you may have tuned: never replaced unless you say so
OTHERS_SHOWN = 20
_lock = threading.Lock()


def tar_tool() -> str:
    if os.name == "nt":  # Windows' own, not whatever "tar" is first on PATH
        exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"
        return str(exe) if exe.is_file() else ""
    return shutil.which("bsdtar") or shutil.which("tar") or ""


def _unzip(path: Path, dest: Path) -> None:
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            parts = [p for p in re.split(r"[\\/]+", info.filename) if p]
            if not parts or any(p in (".", "..") or ":" in p for p in parts):
                raise common.Blocked("The ZIP holds an unsafe path: " + info.filename)
            out = dest.joinpath(*parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(out, "wb") as f:
                shutil.copyfileobj(src, f)


def _untar(path: Path, dest: Path) -> None:
    tool = tar_tool()
    hint = f"{path.name} could not be unpacked. Unzip it yourself and choose the .vpx."
    if not tool:
        raise common.Blocked(hint)
    try:
        r = subprocess.run([tool, "-xf", str(path), "-C", str(dest)], capture_output=True, timeout=1800,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise common.Blocked(f"{hint} ({exc})") from exc
    if r.returncode:
        raise common.Blocked(f"{hint} ({r.stderr.decode(errors='replace').strip()[:200]})")


def unpack(path: Path) -> Path:
    """The folder holding the archive's content; unpacked again only when the archive changed."""
    st = path.stat()
    key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    done = root_dir() / key
    with _lock:
        if done.is_dir():
            return done
        part = root_dir() / (key + ".part")
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        try:
            (_unzip if path.suffix.lower() == ".zip" else _untar)(path, part)
            for p in part.rglob("*"):
                if p.is_symlink():
                    p.unlink()
        except BaseException:
            shutil.rmtree(part, ignore_errors=True)
            raise
        os.replace(part, done)
    return done


def root_dir() -> Path:
    return Path(common.settings().get("download_folder") or common.DOWNLOADS) / "unpacked"


def tidy() -> None:
    shutil.rmtree(root_dir(), ignore_errors=True)


def tables_in(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.vpx")
                  if p.is_file() and "__MACOSX" not in p.parts)


def _files(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir() if p.is_file())
    except OSError:
        return []


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b) or filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def companions(table: Path, dest: Path, root: Path | None, picks: list[str], use_new: list[str]) -> list[dict[str, Any]]:
    """The files that go with ``table`` into the folder ``dest``, and what happens to each.

    Same name as the table: copied. ``<folder>.nix``: copied under the new folder's name. Any other .nix or .ini beside
    it: only offered, and renamed to the table's name when ticked.
    """
    src = table.parent
    here = _files(src) + (_files(root) if root and root != src else [])
    other_tables = {p.stem.lower() for p in here if p.suffix.lower() == ".vpx"} - {table.stem.lower()}
    out: list[dict[str, Any]] = []

    def add(p: Path, to: str, offered: bool) -> None:
        d = dest / to
        ticked = not offered or str(p) in picks
        if not d.exists():
            state = "copy"
        elif _same(p, d):
            state = "same"
        elif p.suffix.lower() in SCREEN_FILES:
            state = "replace" if to in use_new else "keep"
        else:
            state = "keep"
        out.append({"id": str(p), "name": p.name, "to": to, "offered": offered, "ticked": ticked, "state": state})

    mine = [p for p in _files(src) if p.stem.lower() == table.stem.lower() and p.suffix.lower() not in (".vpx", *ARCHIVES)]
    for p in mine:
        add(p, p.name, False)
    folder_nix = {f"{src.name}.nix".lower(), f"{dest.name}.nix".lower()}
    for p in _files(src):
        if p.name.lower() in folder_nix and p.stem.lower() != table.stem.lower():
            add(p, f"{dest.name}.nix", False)
            break
    taken = {x["id"] for x in out}
    have = {p.suffix.lower() for p in mine}
    others = 0
    for p in here:
        low, suffix = p.name.lower(), p.suffix.lower()
        if (suffix not in SCREEN_FILES or suffix in have or str(p) in taken or p.stem.lower() in other_tables
                or low.startswith("vpinballx") or low == "desktop.ini" or (low in folder_nix)):
            continue
        add(p, table.stem + suffix, True)
        others += 1
        if others >= OTHERS_SHOWN:
            break
    return out


def place(table: Path, folder: Path, root: Path | None, files: list[dict[str, Any]]) -> list[str]:
    """Copy the table and its files into ``folder``. From an archive, everything beside the table goes along."""
    said: list[str] = []
    folder.mkdir(parents=True, exist_ok=True)
    handled = {os.path.normcase(x["id"]) for x in files}
    src = table.parent
    if src.resolve() != folder.resolve():
        target = folder / table.name
        if target.exists():
            if not _same(table, target):
                said.append(f"{table.name} was already there and is kept")
        else:
            shutil.copy2(table, target)
        if root is not None:
            others = {p.stem.lower() for p in _files(src) if p.suffix.lower() == ".vpx"} - {table.stem.lower()}
            for p in sorted(src.rglob("*")):
                rel = p.relative_to(src)
                if (not p.is_file() or "__MACOSX" in rel.parts or os.path.normcase(str(p)) in handled
                        or p.suffix.lower() == ".vpx" or (len(rel.parts) == 1 and p.stem.lower() in others)):
                    continue
                dest = folder / rel
                if dest.exists():
                    said.append(f"{p.name} was already there and is kept")
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
    for x in files:
        if not x["ticked"] or x["state"] == "same":
            continue
        source, dest = Path(x["id"]), folder / x["to"]
        if x["state"] == "keep":
            said.append(f"your {x['to']} is kept")
            continue
        saved = layouts.backup(dest) if x["state"] == "replace" and dest.is_file() else ""
        shutil.copy2(source, dest)
        said.append(f"copied {x['to']}" + (f" (the old one is {saved})" if saved else ""))
    return said
