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
SPLIT = re.compile(r"^(.+\.(?:zip|7z))\.(\d{3})$", re.IGNORECASE)  # an archive cut into numbered parts


def is_archive(path: Path) -> bool:
    return path.suffix.lower() in ARCHIVES or bool(SPLIT.match(path.name))


def parts(path: Path) -> list[Path]:
    """The archive itself, or every part of a split one, in order."""
    m = SPLIT.match(path.name)
    if not m:
        return [path]
    found = {}
    for p in _files(path.parent):
        n = SPLIT.match(p.name)
        if n and n.group(1).lower() == m.group(1).lower():
            found[int(n.group(2))] = p
    last = max(found)
    missing = [f"{m.group(1)}.{i:03d}" for i in range(1, last + 1) if i not in found]
    if missing:
        raise common.Blocked("A part of the archive is missing: " + ", ".join(missing))
    return [found[i] for i in range(1, last + 1)]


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
    all_parts = parts(path)
    marks = "".join(f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns};" for p in all_parts)
    done = root_dir() / hashlib.sha1(marks.encode()).hexdigest()[:16]
    split = SPLIT.match(path.name)
    with _lock:
        if done.is_dir():
            return done
        part = done.with_name(done.name + ".part")
        joined = done.with_name(done.name + ".joined")
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        try:
            source = path
            if split:
                need = sum(p.stat().st_size for p in all_parts) * 3
                if shutil.disk_usage(part).free < need:
                    raise common.Blocked(f"There is not enough free space to join and unpack the parts ({need / 1e9:.1f} GB).")
                with open(joined, "wb") as out:
                    for p in all_parts:
                        with open(p, "rb") as src:
                            shutil.copyfileobj(src, out, 1024 * 1024)
                source = joined
            name = split.group(1) if split else path.name
            (_unzip if name.lower().endswith(".zip") else _untar)(source, part)
            for p in part.rglob("*"):
                if p.is_symlink():
                    p.unlink()
        except BaseException:
            shutil.rmtree(part, ignore_errors=True)
            raise
        finally:
            joined.unlink(missing_ok=True)
        os.replace(part, done)
    return done


def root_dir() -> Path:
    return Path(common.to_here(common.settings().get("download_folder") or "") or common.DOWNLOADS) / "unpacked"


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


def dif_files(table: Path, root: Path | None, chosen: Path) -> list[Path]:
    """The patch files beside the file you chose, and anywhere in it when that is an archive."""
    inside = [] if root is None else [p for p in root.rglob("*") if p.is_file() and "__MACOSX" not in p.parts]
    return sorted(p for p in [*inside, *_files(chosen.parent)] if p.suffix.lower() == ".dif")


def companions(table: Path, dest: Path, root: Path | None, picks: list[str], use_new: list[str],
               name: str = "", rename: str = "") -> list[dict[str, Any]]:
    """The files that go with ``table`` into the folder ``dest``, and what happens to each.

    Same name as the table: copied. ``<folder>.nix``: copied under the new folder's name. Any other .nix or .ini beside
    it: only offered, and renamed to the table's name when ticked.  ``name``: the file the table is installed as, when a
    patch makes a new one: the files then take that name, and the old table's .vbs stays behind (VPX would run it
    instead of the patched script).  ``rename``: the name the user chose for the table: what would take the table's
    name takes that one.
    """
    stem = Path(name).stem if name else table.stem
    patched = stem.lower() != table.stem.lower()
    src = table.parent
    here = _files(src) + (_files(root) if root and root != src else [])
    other_tables = {p.stem.lower() for p in here if p.suffix.lower() == ".vpx"} - {table.stem.lower()}
    out: list[dict[str, Any]] = []

    def add(p: Path, to: str, offered: bool) -> None:
        if rename and Path(to).stem.lower() == stem.lower():
            to = rename + Path(to).suffix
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

    skip = (".vpx", ".dif", *ARCHIVES)
    mine = [p for p in _files(src) if p.stem.lower() == stem.lower() and p.suffix.lower() not in skip]
    for p in mine:
        add(p, p.name, False)
    if patched:
        named = {p.suffix.lower() for p in mine}
        old = [p for p in _files(src) if p.stem.lower() == table.stem.lower() and p.suffix.lower() not in (".vbs", *skip, *named)]
        for p in old:
            add(p, stem + p.suffix, False)
        mine += old
    folder_nix = {f"{src.name}.nix".lower(), f"{dest.name}.nix".lower()}
    for p in _files(src):
        if p.name.lower() in folder_nix and p.stem.lower() not in (table.stem.lower(), stem.lower()):
            add(p, f"{dest.name}.nix", False)
            break
    taken = {x["id"] for x in out}
    have = {p.suffix.lower() for p in mine}
    others = 0
    for p in here:
        low, suffix = p.name.lower(), p.suffix.lower()
        if (suffix not in SCREEN_FILES or suffix in have or str(p) in taken or p.stem.lower() in other_tables
                or low.startswith("vpinballx") or (patched and p.stem.lower() == table.stem.lower()) or low == "desktop.ini" or (low in folder_nix)):
            continue
        add(p, stem + suffix, True)
        others += 1
        if others >= OTHERS_SHOWN:
            break
    return out


def place(table: Path, folder: Path, root: Path | None, files: list[dict[str, Any]], made: Path | None = None,
          name: str = "") -> list[str]:
    """Copy the table and its files into ``folder``. From an archive, everything beside the table goes along.
    ``made``: the patched table, copied instead of ``table``. ``name``: the file name it gets in ``folder``."""
    said: list[str] = []
    folder.mkdir(parents=True, exist_ok=True)
    handled = {os.path.normcase(x["id"]) for x in files}
    src = table.parent
    one = made or table
    if made is not None or src.resolve() != folder.resolve():
        target = folder / (name or one.name)
        if target.exists():
            if not _same(one, target):
                said.append(f"{target.name} was already there and is kept")
        else:
            shutil.copy2(one, target)
    if src.resolve() != folder.resolve():
        if root is not None:
            others = {p.stem.lower() for p in _files(src) if p.suffix.lower() == ".vpx"} - {table.stem.lower()}
            for p in sorted(src.rglob("*")):
                rel = p.relative_to(src)
                if (not p.is_file() or "__MACOSX" in rel.parts or os.path.normcase(str(p)) in handled
                        or p.suffix.lower() in (".vpx", ".dif") or (len(rel.parts) == 1 and p.stem.lower() in others)
                        or (made is not None and p.suffix.lower() == ".vbs" and p.stem.lower() == table.stem.lower())):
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
