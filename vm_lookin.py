"""One folder to look in: which files there are the table, the maker's software and a ready ROM set.

Nothing is changed. A file is picked only when it is clearly the game's: its script or name says so, or it is the only
one of its kind.
"""

from __future__ import annotations

import os
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import vm_archive as archive
import vm_catalog as catalog
import vm_common as common
import vm_vpx_script as vpxs

MAKER_MIN = 20 * 1024 * 1024  # a maker's software is large; smaller files are notes, pictures and the like
NOT_MAKER = {".vpx", ".directb2s", ".nix", ".ini", ".vbs", ".txt", ".pdf", ".jpg", ".jpeg", ".png", ".mp4", ".mp3",
             ".url", ".nfo", ".info", ".part", ".crdownload", ".tmp", ".bak", ".dif"}
MAX_FILES = 3000
DEPTH = 2


def files_in(folder: Path) -> list[Path]:
    out: list[Path] = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [] if len(Path(root).relative_to(folder).parts) >= DEPTH else sorted(
            d for d in dirs if d.lower() not in {"unpacked", "ready", "_previous", "$recycle.bin"})
        out += [Path(root) / f for f in sorted(files)]
        if len(out) >= MAX_FILES:
            break
    return out[:MAX_FILES]


def holds_table(path: Path) -> bool:
    """The archive holds a .vpx."""
    try:
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as z:
                return any(n.lower().endswith(".vpx") and not n.startswith("__MACOSX") for n in z.namelist())
        tool = archive.tar_tool()
        if not tool:
            return False
        r = subprocess.run([tool, "-tf", str(path)], capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return any(line.lower().endswith(".vpx") for line in r.stdout.decode(errors="replace").splitlines())
    except (OSError, zipfile.BadZipFile, subprocess.TimeoutExpired):
        return False


def split_holds_table(first: Path) -> bool:
    """The first part of a split archive; a ZIP lists its files at the end of the last part."""
    try:
        with open(archive.parts(first)[-1], "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 65536))
            return b".vpx" in f.read().lower()
    except (OSError, common.Blocked):
        return False


def _score(path: Path, name: str, edition: str, versions: list[str]) -> int:
    """How much a file name speaks for this game: 0 when it does not name it."""
    flat = catalog.key(path.stem.replace("_", " ").replace(".", " ").replace("-", " "))
    joined = flat.replace(" ", "")
    words = [w for w in catalog.key(name).split() if len(w) > 2] or catalog.key(name).split()
    hits = sum(w in joined for w in words)
    if not words or hits * 2 < len(words):
        return 0
    score = 10 * hits
    if edition and re.search(rf"\b{edition.lower()}\b", flat):
        score += 5
    digits = re.sub(r"\D", " ", path.stem).split()
    if any(" ".join(re.findall(r"\d+", v)) in " ".join(digits) for v in versions if v):
        score += 3
    return score


def scan(folder: str, game: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """``{game, found: {vpx, software, rom: [paths]}, pick: {vpx, software, rom: path or ""}}``."""
    top = Path(folder)
    if not folder or not top.is_dir():
        raise ValueError("Choose a folder that exists.")
    items = [(x, r) for r in rows for x in [r, *r.get("mods", [])] if x.get("sets")]
    known = {s["set"] for x, _ in items for s in x["sets"]}
    found: dict[str, list[Path]] = {"vpx": [], "software": [], "rom": []}
    for p in files_in(top):
        suffix = p.suffix.lower()
        try:
            size = p.stat().st_size
        except OSError:
            continue
        split = archive.SPLIT.match(p.name)
        if split:
            if int(split.group(2)) == 1 and split_holds_table(p):
                found["vpx"].append(p)
        elif suffix in (".zip", ".7z") and p.stem.lower() in known:
            found["rom"].append(p)
        elif suffix == ".vpx" or (suffix in archive.ARCHIVES and holds_table(p)):
            found["vpx"].append(p)
        elif suffix not in NOT_MAKER and size >= MAKER_MIN:
            found["software"].append(p)

    def newest(paths: list[Path]) -> list[Path]:
        return sorted(paths, key=lambda p: -p.stat().st_mtime)

    sets_of: dict[Path, list[str]] = {}
    for p in found["vpx"]:
        if p.suffix.lower() == ".vpx":
            try:
                sets_of[p] = vpxs.analyse(vpxs.read_script(p), known)["sets"]
            except Exception:  # noqa: BLE001 - a table that cannot be read is still listed
                sets_of[p] = []
    chosen = next(((x, r) for x, r in items if x["id"] == game), None)
    if chosen is None:  # one VPMU table in the folder says which game this is
        said = {s for sets in sets_of.values() for s in sets[:1]}
        hits = [(x, r) for x, r in items if said & {s["set"] for s in x["sets"]}]
        if len({x["id"] for x, _ in hits}) == 1:
            chosen = hits[0]

    pick = {"vpx": "", "software": "", "rom": ""}
    if chosen is None:
        for k, paths in found.items():
            if len(paths) == 1:
                pick[k] = str(paths[0])
    else:
        item, row = chosen
        sets = {s["set"] for s in item["sets"]}
        versions = [s["version"] for s in item["sets"]]
        score = {p: _score(p, row.get("name", ""), row.get("edition", ""), versions) for k in found for p in found[k]}
        tables = [p for p in newest(found["vpx"]) if sets & set(sets_of.get(p, []))]
        tables = tables or sorted([p for p in newest(found["vpx"]) if score[p] and not sets_of.get(p)], key=lambda p: -score[p])
        roms = [p for p in newest(found["rom"]) if p.stem.lower() in sets]
        roms.sort(key=lambda p: catalog._vkey(next(s["version"] for s in item["sets"] if s["set"] == p.stem.lower())), reverse=True)
        makers = sorted([p for p in newest(found["software"]) if score[p]], key=lambda p: -score[p])
        if not makers and len(found["software"]) == 1 and len(found["vpx"]) <= 1:
            makers = found["software"]
        pick = {"vpx": str(tables[0]) if tables else "", "rom": str(roms[0]) if roms else "",
                "software": str(makers[0]) if makers and not roms else ""}
    return {"game": chosen[0]["id"] if chosen else "", "pick": pick,
            "found": {k: [str(p) for p in newest(v)[:50]] for k, v in found.items()}}


def ready(folders: list[str], rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Games not set up yet whose ROM set or maker download is already in one of the folders:
    ``[{file, name, id}]``.  ``rows``: the audited rows."""
    items = [(x, r) for r in rows for x in [r, *r.get("mods", [])] if x.get("sets")]
    known = {s["set"] for x, _ in items for s in x["sets"]}
    out: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for folder in folders:
        if not folder or not Path(folder).is_dir():
            continue
        for p in files_in(Path(folder)):
            suffix = p.suffix.lower()
            if str(p) in seen:
                continue
            seen.add(str(p))
            try:
                if suffix in (".zip", ".7z") and p.stem.lower() in known:
                    best = [(x, r) for x, r in items if p.stem.lower() in {s["set"] for s in x["sets"]}]
                elif suffix not in NOT_MAKER and suffix != ".vpx" and p.stat().st_size >= MAKER_MIN:
                    score = [(_score(p, r.get("name", ""), r.get("edition", ""), [s["version"] for s in x["sets"]]), x, r)
                             for x, r in items]
                    top = max((n for n, _, _ in score), default=0)
                    best = [(x, r) for n, x, r in score if n == top and top]
                else:
                    continue
            except OSError:
                continue
            # a file of a game already set up is not news; one that could be several editions is listed once
            if not best or any(x.get("tables") or x.get("your_version") or {"dnt", "hidden"} & set(x.get("flags", []))
                               for x, _ in best):
                continue
            x, r = best[0]
            name = r.get("name", "") + ("" if len(best) > 1 else " " + r.get("edition", ""))
            out.setdefault(x["mark_id"], {"file": str(p), "name": name.strip(), "id": x["mark_id"]})
    return list(out.values())
