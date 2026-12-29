"""The disk space VPMU's ROM sets take: duplicates that can share one copy, and old versions no table asks for.

Only sets VPMU knows are listed, so PinMAME's other ROMs are never touched.
"""

from __future__ import annotations

import filecmp
import os
import shutil
from pathlib import Path
from typing import Any

import vm_common as common


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def report(folders: list[Path], games: list[dict[str, Any]], asked: set[str]) -> dict[str, Any]:
    """``games``: ``[{label, sets: [{set, version}]}]``; ``asked``: the sets the tables' scripts name.
    Returns ``{total, games: [{name, size, files: [{path, set, version, size, linked, twin, old}]}]}``."""
    known = {s["set"]: (g["label"], s["version"]) for g in games for s in g["sets"]}
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for folder in folders:
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for p in entries:
            name = (p.stem if p.suffix.lower() in (".zip", ".7z") else p.name).lower()
            key = os.path.normcase(os.path.abspath(p))
            if name not in known or key in seen:
                continue
            seen.add(key)
            try:
                st, size = p.stat(), _size(p)
            except OSError:
                continue
            found.append({"path": str(p), "set": name, "version": known[name][1], "size": size,
                          "id": (st.st_dev, st.st_ino), "file": p.is_file()})
    out: dict[str, list[dict[str, Any]]] = {}
    newest: dict[str, tuple[int, ...]] = {}
    for f in found:
        game = known[f["set"]][0]
        newest[game] = max(newest.get(game, (0,)), common.version_key(f["version"]))
    counted: set[tuple[int, int]] = set()
    firsts: dict[tuple[str, int], dict[str, Any]] = {}
    total = 0
    for f in found:
        game = known[f["set"]][0]
        if f["id"] not in counted:
            total += f["size"]
        first = firsts.setdefault((Path(f["path"]).name.lower(), f["size"]), f)
        linked = f["id"] in counted
        counted.add(f["id"])
        # a second copy on the same drive can become a second name for the first
        twin = first["path"] if first is not f and f["file"] and not linked and first["id"][0] == f["id"][0] else ""
        old = f["set"] not in asked and common.version_key(f["version"]) < newest[game]
        out.setdefault(game, []).append({**{k: f[k] for k in ("path", "set", "version", "size")},
                                         "linked": linked, "twin": twin, "old": old})
    rows = [{"name": g, "size": sum(f["size"] for f in files if not f["linked"]), "files": files} for g, files in out.items()]
    return {"total": total, "games": sorted(rows, key=lambda r: -r["size"])}


def _entry(path: str, found: dict[str, Any]) -> dict[str, Any]:
    entry = next((f for g in found["games"] for f in g["files"] if f["path"] == path), None)
    if entry is None:
        raise common.Blocked("That file is not in the list any more; press Show again.")
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first.")
    return entry


def link(path: str, found: dict[str, Any]) -> str:
    """Replace a duplicate with a hard link to the other copy, after comparing every byte."""
    entry = _entry(path, found)
    if not entry["twin"]:
        raise common.Blocked("There is no other copy on the same drive to link to.")
    dest, twin = Path(path), Path(entry["twin"])
    if not filecmp.cmp(twin, dest, shallow=False):
        raise common.Blocked(f"{dest.name} differs from the one in {twin.parent}; both are kept.")
    part = dest.with_name(dest.name + ".link")
    try:
        os.link(twin, part)
        os.replace(part, dest)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise common.Blocked(f"This drive cannot link the two copies: {exc}") from exc
    return f"{dest} now shares the copy in {twin.parent}: {entry['size'] / 1e9:.1f} GB freed."


def delete(path: str, found: dict[str, Any]) -> str:
    """Delete a set of an old version that no table's script asks for."""
    entry = _entry(path, found)
    if not entry["old"]:
        raise common.Blocked("Only an old version that no table asks for can be deleted here.")
    target = Path(path)
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return f"Deleted {target}."
