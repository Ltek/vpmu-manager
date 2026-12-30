"""The workspace: a folder the user drops table files, maker downloads and ROM sets into.

Every file is matched to a game, and what the app has seen and installed is remembered in ``data\\workspace.json``.
Files are only read.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

import vm_archive as archive
import vm_catalog as catalog
import vm_common as common
import vm_lookin as lookin
import vm_vpx_script as vpxs

STORE = "workspace.json"


def _key(path: Path, size: int) -> str:
    """A file is known by its name and size, so moving it inside the workspace does not make it new."""
    return f"{path.name.lower()}|{size}"


def _kind(path: Path, size: int, known: set[str]) -> tuple[str, list[str]] | None:
    """``(vpx | rom | software, sets the table's script names)``; None for a file that is none of these."""
    suffix = path.suffix.lower()
    split = archive.SPLIT.match(path.name)
    if split:
        return ("vpx", []) if int(split.group(2)) == 1 and lookin.split_holds_table(path) else None
    if suffix in (".zip", ".7z") and path.stem.lower() in known:
        return "rom", [path.stem.lower()]
    if suffix == ".vpx":
        try:
            return "vpx", vpxs.analyse(vpxs.read_script(path), known)["sets"]
        except Exception:  # noqa: BLE001 - a table that cannot be read is still listed
            return "vpx", []
    if suffix in archive.ARCHIVES and lookin.holds_table(path):
        return "vpx", []
    if suffix not in lookin.NOT_MAKER and size >= lookin.MAKER_MIN:
        return "software", []
    return None


def scan(folders: list[str], known: set[str]) -> list[dict[str, Any]]:
    """Every table file, maker download and ROM set in the folders, newest first.  A file is read once: what it is,
    is remembered until its size or date changes."""
    store = common.load_json(STORE, {})
    cache, records = store.get("cache", {}), store.get("files", {})
    fresh: dict[str, Any] = {}
    out: list[dict[str, Any]] = []
    for folder in dict.fromkeys(f for f in folders if f and Path(f).is_dir()):
        for p in lookin.files_in(Path(folder)):
            path = str(p)
            if path in fresh:
                continue
            try:
                stat = p.stat()
            except OSError:
                continue
            sig = f"{stat.st_size}:{int(stat.st_mtime)}:{len(known)}"
            entry = cache.get(path)
            if not entry or entry["sig"] != sig:
                entry = {"sig": sig, "is": _kind(p, stat.st_size, known)}
            fresh[path] = entry
            if not entry["is"]:
                continue
            record = records.setdefault(_key(p, stat.st_size), {"found": time.strftime("%Y-%m-%d")})
            out.append({"path": path, "name": p.name, "kind": entry["is"][0], "sets": entry["is"][1], "size": stat.st_size,
                        "key": _key(p, stat.st_size), "found": record["found"], "mtime": stat.st_mtime})
    common.save_json(STORE, {"cache": fresh, "files": records})
    return sorted(out, key=lambda f: -f["mtime"])


def used(paths: list[str], game: str) -> None:
    """These files went into an install of ``game``."""
    store = common.load_json(STORE, {})
    records = store.setdefault("files", {})
    for raw in paths:
        p = Path(raw)
        if not raw or not p.is_file():
            continue
        record = records.setdefault(_key(p, p.stat().st_size), {"found": time.strftime("%Y-%m-%d")})
        record.update(installed=time.strftime("%Y-%m-%d"), game=game, seen=True)
    common.save_json(STORE, store)


def mark_seen(files: list[dict[str, Any]]) -> None:
    store = common.load_json(STORE, {})
    for f in files:
        store.setdefault("files", {}).setdefault(f["key"], {"found": f["found"]})["seen"] = True
    common.save_json(STORE, store)


def _games(f: dict[str, Any], items: list[tuple[dict[str, Any], dict[str, Any]]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The rows a file belongs to: by the sets a script or ROM file names, else by the maker's own file name, else by
    the best match of the name.  Several when the name does not say which edition."""
    if f["sets"]:
        first = f["sets"][0]
        return [(x, r) for x, r in items if first in {s["set"] for s in x["sets"]}][:1]
    exact = [(x, r) for x, r in items if x.get("url") and common.file_name(x["url"]).lower() == f["name"].lower()]
    if exact:
        return exact
    path = Path(f["path"])
    scored = [(lookin._score(path, r.get("name", ""), r.get("edition", ""), [s["version"] for s in x["sets"]]), x, r)
              for x, r in items]
    top = max((n for n, _, _ in scored), default=0)
    return [(x, r) for n, x, r in scored if top and n == top]


def can_update(x: dict[str, Any], files: list[dict[str, Any]], rows: list[dict[str, Any]]) -> bool:
    """Whether what the newest set needs is at hand: the maker's direct download of that version, or in the user's
    folders its ROM file or a maker file of this game that names the version."""
    newest = x["sets"][-1]
    if x.get("url") and x.get("maker_version") == newest["version"]:
        return True
    items = [(y, r) for r in rows for y in [r, *r.get("mods", [])] if y.get("sets")]
    wanted = re.findall(r"\d+", newest["version"])
    while len(wanted) > 2 and wanted[-1] == "0":
        wanted.pop()
    for f in files:
        if f["kind"] == "rom" and newest["set"] in f["sets"]:
            return True
        if f["kind"] == "software" and f" {' '.join(wanted)} " in f" {' '.join(re.findall(r'[0-9]+', f['name']))} " \
                and any(y["mark_id"] == x["mark_id"] for y, _ in _games(f, items)):
            return True
    return False


def view(files: list[dict[str, Any]], rows: list[dict[str, Any]], tables: list[str], have: set[str]) -> list[dict[str, Any]]:
    """Each file with the game it is for and how it stands.  ``rows``: the audited rows; ``tables``: the installed
    ``.vpx`` paths; ``have``: the ROM sets the user already has.  ``state``: installed, have, update, owned, new_game,
    unknown."""
    records = common.load_json(STORE, {}).get("files", {})
    items = [(x, r) for r in rows for x in [r, *r.get("mods", [])] if x.get("sets")]
    installed = set()
    for t in tables:
        try:
            installed.add(_key(Path(t), os.path.getsize(t)))
        except OSError:
            continue
    out = []
    for f in files:
        record = records.get(f["key"], {})
        games = _games(f, items)
        game, label = "", ""
        if games:
            x, r = games[0]
            game = x["mark_id"] if len(games) == 1 else ""
            edition = r.get("edition", "") if len(games) == 1 else ""
            label = f"{r.get('name', '')} {edition}".strip() + ("" if x is r or x["mark_id"] == r.get("mark_id") else f" ({x.get('name', '')})")
        owned = any(x.get("tables") or x.get("your_version") for x, _ in games)
        if record.get("installed"):
            state = "installed"
        elif (f["kind"] == "rom" and set(f["sets"]) & have) or (f["kind"] == "vpx" and f["key"] in installed):
            state = "have"
        elif not games:
            state = "unknown"
        elif not owned:
            state = "new_game"
        else:
            state = "update" if any("update" in x.get("flags", []) for x, _ in games) else "owned"
        out.append({**{k: f[k] for k in ("path", "name", "kind", "found", "size")}, "game": game, "label": label,
                    "state": state, "when": record.get("installed", ""), "new": not record.get("seen")})
    return out
