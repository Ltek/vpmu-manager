#!/usr/bin/env python3
"""VPMU Manager: install, update and audit VPMU for Visual Pinball X 10.9, in the browser."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

import vm_archive as archive
import vm_catalog as catalog
import vm_common as common
import vm_disk as disk
import vm_install as installer
import vm_layouts as layouts
import vm_lookin as lookin
import vm_makers as makers
import vm_news as news
import vm_popper as popper
import vm_vpx_script as vpxs
import vm_scores as scores
import vm_scriptfix as scriptfix
import vm_selfupdate as selfupdate
import vm_tables as tables
import vm_vpmu as vpmu
import vm_vpx as vpx
import vm_vpuniverse as vpuniverse
import vm_workspace as workspace
from vm_version import VERSION

PAGE = common.APP_DIR / "page.html"
IDLE_STOP = 300


class State:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.job: dict[str, Any] = {"running": False, "name": "", "text": "", "fraction": -1, "error": "", "done": "", "n": 0}
        self.cancel = threading.Event()
        self.stop = threading.Event()
        self.last_ping = time.time()
        self.data: dict[str, Any] = common.load_json(common.mode_file("last-check.json"), {})
        self.vpu_fresh = False  # VPUniverse is read again once each time the app starts, not only on Refresh All

    def progress(self, text: str, fraction: float = -1) -> None:
        with self.lock:
            self.job.update(text=text, fraction=fraction)

    def step(self, text: str, fraction: float = -1) -> None:
        """Progress that also stops the work when Cancel was pressed (used where stopping leaves nothing half done)."""
        if self.cancel.is_set():
            raise common.Cancelled("Cancelled. What the last check found is kept.")
        self.progress(text, fraction)

    def start(self, name: str, work: Callable[[], str]) -> bool:
        with self.lock:
            if self.job["running"]:
                return False
            self.job = {"running": True, "name": name, "text": name, "fraction": -1, "error": "", "done": "",
                        "n": self.job["n"] + 1}
            self.cancel = threading.Event()

        def body() -> None:
            done, error = "", ""
            try:
                done = work() or ""
            except common.Cancelled as exc:
                done = str(exc)
                common.log(f"{name}: cancelled")
            except common.Blocked as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown on the page, with the trace in the log
                traceback.print_exc()
                error = f"{name} failed: {type(exc).__name__}: {exc}"
                # the trace goes in the history too (Save report): the app runs without a console window, so
                # what printed it was lost (a MemoryError while installing Scooby-Doo said nothing else)
                common.log(f"{name} failed, where: " + " | ".join(
                    line.strip() for line in traceback.format_exc().splitlines()[-12:] if line.strip()))
            if error:
                common.log(error)
            with self.lock:
                self.job.update(running=False, done=done, error=error)

        threading.Thread(target=body, daemon=True).start()
        return True


# ---------------------------------------------------------------- the work

def primary(st: State) -> dict[str, Any] | None:
    """The settings folder ROMs are added for: the chosen VPX's, else the settings file VPX wrote last."""
    return primary_of(st.data.get("targets", []))


def primary_of(found: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not found:
        return None
    chosen = common.settings().get("vpx_dir", "")
    if chosen:
        return next((t for t in found if Path(t["app"]) == Path(chosen)), found[0])
    return max(found, key=lambda t: max((Path(i).stat().st_mtime for i in t["inis"] if Path(i).is_file()), default=0))


def merge_sets(into: dict[str, Any], more: dict[str, Any]) -> None:
    for name, info in more.items():
        have = into.get(name)
        if have is None or have["status"] == "Missing" or info["status"] == "Ready":
            into[name] = info


def expected_removed(checks: list[dict[str, str]], states: list[dict[str, Any]]) -> list[dict[str, str]]:
    """With several settings folders, each has its own copy of VPMU, and VPMU's setup remembers only the last one, so
    its check reports the others as "Other VPMU copies". That is expected while they are all the same version."""
    if len(states) > 1 and states[0]["version"] and len({t["version"] for t in states}) == 1:
        return [c for c in checks if c["id"] != "shadow"]
    return checks


def check(st: State, install: bool = True, force: bool = False, rescan: bool = False) -> str:
    """The whole round: every VPX 10.9 on the drives, VPMU in each and current, tables, sets and the makers.

    ``install=False`` stays off the internet: what was last read about releases and makers is used.
    """
    online = install
    data: dict[str, Any] = {"when": time.strftime("%Y-%m-%d %H:%M"), "problems": []}
    found = None if rescan else vpx.cached_scan()
    if found is None or (online and time.time() - (common.DATA / common.mode_file("scan.json")).stat().st_mtime > 7 * 86400):
        st.step("Searching the drives for Visual Pinball X")
        found = vpx.scan(st.step)
    chosen = common.settings().get("vpx_dir", "")
    all_targets = vpx.targets(found["installs"], chosen)

    blocked, done = "", "Checked."
    release: dict[str, Any] = {}
    if install:
        try:
            release = vpmu.ensure(all_targets, st.progress, force)
            done = release["done"]
        except common.Blocked as exc:
            blocked = str(exc)
        except OSError as exc:
            blocked = f"VPMU could not be installed or updated: {exc}"
    old = st.data.get("vpmu", {})
    if online and not release:  # blocked: the latest release is still worth showing
        try:
            r = vpmu.latest_release()
            release = {"latest": r["version"], "notes": r["notes"], "published": r["published"]}
        except (OSError, ValueError, KeyError):
            pass
    version = release.get("latest") or old.get("latest", "")
    states = [vpmu.target_state(t) for t in all_targets]
    have = sorted({t["version"] for t in states if t["version"]}, key=common.version_key)
    data["vpmu"] = {"installed": have[0] if have else "", "latest": version, "blocked": blocked,
                    "notes": release.get("notes", old.get("notes", "")),
                    "published": release.get("published", old.get("published", ""))}
    data.update(installs=found["installs"], loose_inis=found["loose_inis"], targets=states,
                folders=vpx.folders(all_targets), popper_dbs=found["popper"])
    prune_redundant_table_folders(data["folders"])

    checks: list[dict[str, str]] = []
    sets: dict[str, Any] = {}
    reports: list[str] = []
    for t in states:
        if not t["version"] or not vpmu.installed():
            continue
        st.step(f"Asking VPMU to check {t['user']}")
        try:
            r = vpmu.inspect(t)
        except (common.Blocked, OSError) as exc:
            data["problems"].append(f"VPMU's app could not be asked about {t['user']}: {exc}")
            continue
        checks += [{**c, "user": t["user"]} for c in r["checks"]]
        reports.append(r["text"])
        merge_sets(sets, r["sets"])
    data.update(checks=expected_removed(checks, states), report="\n\n".join(reports), sets=sets)

    st.step("Reading what VPMU supports")
    supported = vpmu.supported(version if online else "") + catalog.SPIKE1
    data["supported"] = [{"set": s["set"], "title": s["title"]} for s in supported]

    cached = common.load_json("makers.json", {})
    entries = cached.get("entries", [])
    failed, failed_when = st.data.get("maker_problems", []), st.data.get("maker_problems_when", data["when"])
    if online or not entries:
        st.step("Reading the makers' pages")
        fresh, failed, read_ok = makers.read_all(common.fetch)
        failed_when = data["when"]
        if read_ok:
            common.log(f"Makers' pages read: {', '.join(read_ok)} ({failed_when})")
        if fresh:
            entries = fresh
            common.save_json("makers.json", {"entries": entries, "when": data["when"]})
    data["maker_problems"] = failed
    data["maker_problems_when"] = failed_when
    data["problems"] += [f"{p} ({failed_when})" for p in failed]
    # which makers' pages could not be read just now, by name, so a row whose maker has no download can say why
    data["makers_unread"] = sorted({p.split(":", 1)[0].strip() for p in failed})
    data["online_when"] = data["when"] if online else st.data.get("online_when", "")

    st.step("Looking at your tables")
    db = popper.find_database(found["popper"])
    folders = [Path(f["path"]) for f in data["folders"] if f["kind"] == "Tables"]
    folders += [Path(common.to_here(p)) for p in common.settings().get("table_folders", [])]
    data["tables"] = tables.find_tables(folders, {s["set"] for s in supported})
    data["popper"] = str(db or "")
    look_at_screens(data, supported, db, all_targets)
    disk_sets(data, sets)
    games = popper.games(db)
    data["popper_games"] = None if games is None else sorted(games)
    data["emulators"] = []
    if db:
        for inst in found["installs"]:
            data["emulators"].append(popper.emulator_status(db, popper.layout_for(inst, tables_folder(inst, data))))
    data["rows"] = catalog.build(supported, entries, makers.PAGES, data["makers_unread"])

    cached_vpu = common.load_json("vpuniverse.json", {})
    # what is known: the list bundled with this release, then what this computer has read before (newer wins)
    vpu_entries = vpuniverse.merge(vpuniverse.bundled(), cached_vpu.get("entries", []) if cached_vpu.get("parser") == vpuniverse.PARSER else [])
    vpu_problems, vpu_notes = cached_vpu.get("problems", []), cached_vpu.get("notes", [])
    vpu_when = cached_vpu.get("when", "")
    # read again on Refresh All, on the first check after each start (the user's choice: the saved copy is never
    # what a fresh start shows), and when the cache was written by an older parser; a read that fails keeps the
    # last good copy, so a start with no internet still has its links
    if online or not st.vpu_fresh or cached_vpu.get("parser") != vpuniverse.PARSER:
        st.vpu_fresh = True
        st.step("Reading VPUniverse (tables tagged vpmu)")
        began = time.time()
        fresh, vpu_problems, vpu_notes = read_vpuniverse(st)
        st.step("Matching VPUniverse's files")
        took = time.time() - began
        if fresh:  # added to what was known, never replacing it: the feed holds only the newest files
            vpu_entries, vpu_when = vpuniverse.merge(vpu_entries, fresh), data["when"]
        common.save_json("vpuniverse.json", {"entries": vpu_entries, "problems": vpu_problems, "notes": vpu_notes,
                                             "when": vpu_when, "parser": vpuniverse.PARSER})
        common.log(f"VPUniverse read: {len(fresh)} file(s) in {took:.0f} s, {len(vpu_entries)} known ({data['when']})"
                   + "".join(f"; {p}" for p in vpu_problems + vpu_notes))
    data["problems"] += [f"VPUniverse: {p} ({data['when']})" for p in vpu_problems]
    data["vpuniverse"] = {"count": len(vpu_entries), "when": vpu_when, "problems": vpu_problems, "notes": vpu_notes}
    vpuniverse.match_rows(vpu_entries, data["rows"])

    st.step("Putting it together")
    st.data = data
    rows = audited(st)
    st.step("Looking in your workspace folder")
    data["files"] = workspace.scan(search_folders(), {s["set"] for s in supported})
    data["workspace_state"] = workspace_state()
    common.save_json(common.mode_file("last-check.json"), data)
    if not common.load_json("seen.json", {}):  # the first look is what "new" is measured from
        common.save_json("seen.json", current(st, rows))
    if blocked:
        raise common.Blocked(blocked)
    return done


def workspace_folder() -> str:
    """The workspace in use: the one set in Setup's Workspace section for now, else the default from Folders and options."""
    s = common.settings()
    return s.get("workspace_now") or s.get("workspace", "")


def workspace_state() -> dict[str, str]:
    """Whether the workspace folder itself works (set, there, readable): the only thing Setup flags about it.  What the
    files in it are for is a table matter, shown on Tables and What's new."""
    path = workspace_folder()
    if not path:
        return {"path": "", "problem": ""}
    try:
        if not Path(path).is_dir():
            return {"path": path, "problem": "The folder is not there, or the network path cannot be reached."}
        next(iter(Path(path).iterdir()), None)
    except OSError as exc:
        return {"path": path, "problem": f"The folder cannot be read: {exc.strerror or exc}"}
    return {"path": path, "problem": ""}


def search_folders() -> list[str]:
    """Where the user's files are: the workspace folder, then the app's downloads and sets built before their table."""
    return [workspace_folder(), str(installer.download_folder()), str(common.ROMS)]


def rescan_files(st: State) -> str:
    st.progress("Looking in your workspace folder")
    st.data["files"] = workspace.scan(search_folders(), {s["set"] for s in st.data.get("supported", [])})
    st.data["workspace_state"] = workspace_state()
    common.save_json(common.mode_file("last-check.json"), st.data)
    return ""


def files_view(st: State, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tables_ = st.data.get("tables", [])
    have = {name for name, info in st.data.get("sets", {}).items() if info.get("status") != "Missing"}
    for t in tables_:
        have.update(t.get("local") or [])
    files = [f for f in st.data.get("files", []) if Path(f["path"]).is_file()]
    return workspace.view(files, rows, [t["path"] for t in tables_], have)


def current(st: State, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return news.snapshot(rows, st.data.get("supported", []), st.data.get("vpmu", {}).get("latest", ""))


def whats_new(st: State, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    v = st.data.get("vpmu", {})
    return news.news(common.load_json("seen.json", {}), rows, st.data.get("supported", []), v.get("latest", ""), v.get("notes", ""))


def game_of(st: State, mark_id: str) -> dict[str, Any]:
    x = next((x for x in news.flat(audited(st)) if x["mark_id"] == mark_id), None)
    if x is None:
        raise ValueError("That table is not in the list any more; press Refresh All.")
    return x


def shared(st: State) -> tuple[Path | None, Path | None]:
    return installer.shared_folders((primary(st) or {}).get("inis", []))


def back_up(st: State, mark_id: str, why: str = "backup") -> str:
    x = game_of(st, mark_id)
    made = scores.backup(mark_id, x["tables"], shared(st), [s["set"] for s in x["sets"]], why)
    if made is None:
        return f"{x['label']} has saved no scores or settings yet."
    said = f"Backed up the scores and settings of {x['label']} to {made}"
    common.log(said)
    return said


def back_up_all(st: State) -> str:
    done = 0
    for x in news.flat(audited(st)):
        if news.owned(x) and x.get("sets"):
            st.progress(f"Backing up {x['label']}")
            done += bool(scores.backup(x["mark_id"], x["tables"], shared(st), [s["set"] for s in x["sets"]]))
    said = f"Backed up the scores and settings of {done} game(s) to {scores.BACKUPS}."
    common.log(said)
    return said


def disk_report(st: State) -> dict[str, Any]:
    games = [x for x in news.flat(audited(st)) if x.get("sets")]
    asked: set[str] = set()
    for t in st.data.get("tables", []):
        asked.update(t["sets"])
        if t.get("fix"):  # undoing its script fix brings the older version back, so keep them all
            asked.update(s["set"] for g in games if set(t["sets"]) & {x["set"] for x in g["sets"]} for s in g["sets"])
    return disk.report(roms_folders(st), games, asked)


def update_wants(st: State) -> list[dict[str, Any]]:
    """Every installed table with a newer set in VPMU, with what installing it would take: a file already in the
    folder last looked in, else the maker's download."""
    out = []
    rows = audited(st)
    for x in news.flat(rows):
        if "update" not in x["flags"] or {"dnt", "hidden"} & set(x["flags"]):
            continue
        newest = x["sets"][-1]
        for folder in list(dict.fromkeys(str(Path(t).parent) for t in x["tables"])):
            want = {"game": x["mark_id"], "folder": folder, "newest": "yes", "anyway": "yes"}
            looked = workspace_folder()
            if looked and Path(looked).is_dir():
                pick = lookin.scan(looked, x["mark_id"], rows)["pick"]
                if pick["rom"] and Path(pick["rom"]).stem.lower() == newest["set"]:
                    want["rom"] = pick["rom"]
                elif pick["software"]:
                    want["software"] = pick["software"]
            plan = make_plan(st, want)
            got = next((s["version"] for s in x["sets"] if s["set"] == plan.get("set")), "")
            why = list(plan["problems"])
            if plan["ok"] and common.version_key(got) <= common.version_key(x["your_version"]):
                why = [f"No file or download for {newest['version']} was found."]
            out.append({"id": x["mark_id"], "name": x["label"], "folder": folder, "from": x["your_version"],
                        "to": got or newest["version"], "ok": plan["ok"] and not why, "why": " ".join(why),
                        "steps": plan["steps"], "want": want})
    return out


def update_all(st: State, chosen: list[str]) -> str:
    said = []
    for u in [u for u in update_wants(st) if u["ok"] and u["id"] + "|" + u["folder"] in chosen]:
        if st.cancel.is_set():
            break
        try:
            install_table(st, u["want"])
            said.append(f"{u['name']}: updated to {u['to']}")
        except (common.Blocked, OSError) as exc:
            said.append(f"{u['name']}: {exc}")
            common.log(said[-1])
    return "; ".join(said) or "Nothing was ticked that can be updated."


def look_at_screens(data: dict[str, Any], supported: list[dict[str, Any]], db: Path | None,
                    all_targets: list[dict[str, Any]]) -> None:
    """Each table's .nix / .ini: whether it has one and whether the game's screen needs it."""
    main = primary_of(all_targets)
    settings = vpx.read_ini(Path(main["inis"][0])) if main and main["inis"] else {}
    pups = [db.parent / "PUPVideos"] if db else []
    sizes = {s["set"]: layouts.lcd_size(s["set"], s["maker"]) for s in supported}
    for t in data["tables"]:
        size = next((sizes[s] for s in t["sets"] if sizes.get(s)), None)
        t.update(layouts.inspect(t["path"], t["sets"], size, settings, pups))


def disk_sets(data: dict[str, Any], sets: dict[str, Any]) -> None:
    """SPIKE 1 sets are not VPMU's, so its check does not list them: look in the roms folders."""
    roms = [Path(f["path"]) for f in data.get("folders", []) if f["kind"] == "ROMs"]
    for s in catalog.SPIKE1:
        found = installer.find_set(s["set"], roms)
        if found:
            sets[s["set"]] = {"status": "Ready", "title": s["title"], "where": str(found.parent)}


def tables_folder(install: dict[str, Any], data: dict[str, Any]) -> str:
    """Of this install's Tables folders, the one with the most tables."""
    mine = vpx.folders(vpx.targets([install]))
    options = [f["path"] for f in mine if f["kind"] == "Tables"]
    paths = [Path(t["path"]) for t in data.get("tables", [])]
    return max(options, key=lambda o: (sum(vpx.under(p, o) for p in paths), sum(1 for _ in Path(o).glob("*/*.vpx"))),
               default="")


VPU_LIMIT = 40  # seconds: the most a check ever waits for VPUniverse, its feed and the VPS database together


def read_vpuniverse(st: State, limit: float = VPU_LIMIT) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """VPUniverse's tables, never holding the check up for more than ``limit`` seconds: a socket timeout alone does
    not bound it (a slow server can keep each read just under it), so the read runs on its own thread and is given
    up on, with a problem saying so, when it takes longer. Its late result is thrown away."""
    out: list[Any] = []
    done = threading.Event()
    stop = threading.Event()

    def work() -> None:
        try:
            out.append(vpuniverse.read_all(lambda url, **kw: common.fetch(url, timeout=10, **kw), stop))
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, the check goes on without VPUniverse
            out.append(([], [f"could not be read ({type(exc).__name__}: {exc})"], []))
        finally:
            done.set()

    threading.Thread(target=work, daemon=True).start()
    began = time.time()
    while not done.wait(0.5):
        if st.cancel.is_set() or time.time() - began > limit:
            stop.set()
            why = "cancelled" if st.cancel.is_set() else f"took longer than {limit:.0f} s, so it was skipped this time"
            return [], [f"not read: it {why}"], []
    return out[0]


def import_vpuniverse(st: State, path: str) -> str:
    """A VPUniverse page the user saved from their browser (the tag page, or the search page for tag vpmu), read
    as if it had been downloaded: its tables join what is known, the newest of each file winning as always."""
    p = Path(path)
    if not p.is_file():
        raise common.Blocked(f"There is no such file: {path}")
    if p.stat().st_size > 50_000_000:
        raise common.Blocked("That file is too big to be a saved VPUniverse page.")
    found = [{**e, "source": "import"} for e in vpuniverse.parse_tag_page(p.read_text(encoding="utf-8", errors="replace"))]
    if not found:
        raise common.Blocked("No VPMU tables were found in that file. Save VPUniverse's vpmu page (Ctrl+S, "
                             "\"Webpage, HTML only\" or \"complete\") and import that .html file.")
    cached = common.load_json("vpuniverse.json", {})
    known = cached.get("entries", []) if cached.get("parser") == vpuniverse.PARSER else []
    when = time.strftime("%Y-%m-%d %H:%M")
    common.save_json("vpuniverse.json", {**cached, "entries": vpuniverse.merge(vpuniverse.bundled(), known, found),
                                         "when": when, "parser": vpuniverse.PARSER})
    common.log(f"VPUniverse page imported: {len(found)} table(s) from {p.name}")
    st.vpu_fresh = True  # what was just imported is what the next check shows, not a new read over it
    check(st, install=False)
    return f"Read {len(found)} VPMU table(s) from {p.name}."


def audited(st: State) -> list[dict[str, Any]]:
    d = st.data
    games = d.get("popper_games")
    rows = tables.audit(d.get("rows", []), d.get("tables", []), d.get("sets", {}),
                        None if games is None else set(games), common.load_json("marks.json", {}))
    for x in [y for r in rows for y in [r, *r.get("mods", [])]]:  # Ready: an update whose files are at hand
        if "update" in x["flags"] and "problem" not in x["flags"] and workspace.can_update(x, d.get("files", []), rows):
            x["flags"] = sorted([*x["flags"], "ready"])
    if installer.look_for_built():
        found_before(rows, d.get("tables", []), d.get("sets", {}))
    return rows


def found_before(rows: list[dict[str, Any]], tables_: list[dict[str, Any]], sets: dict[str, dict[str, str]]) -> None:
    """A table that needs its ROM set, when the set was already built (left in the download folder's ready folder, or
    kept in the app's roms folder) or the maker's file was already downloaded: say so, and offer to put the set in."""
    index: dict[str, list[Path]] | None = None
    by_path = {t["path"]: t for t in tables_}
    for x in [y for r in rows for y in [r, *r.get("mods", [])]]:
        if not x.get("tables") or {"dnt", "hidden"} & set(x["flags"]):
            continue
        names = [s["set"] for s in x.get("sets", [])]
        left: list[dict[str, str]] = []
        for path in x["tables"]:
            t = by_path.get(path, {})
            wanted = [s for s in t.get("sets", []) if s in names]
            there = set(t.get("local") or []) if t.get("local") is not None else {
                s for s in wanted if sets.get(s, {}).get("status") not in (None, "", "Missing")}
            if not wanted or any(p in there for s in wanted for p in installer.plays_from(s)):
                continue
            if index is None:
                index = installer.built_index()
            source = installer.built_set(wanted, index)
            if source is not None:
                left.append({"table": path, "set": installer.source_set(source), "source": str(source)})
        if left:
            x["leftover"] = left
            x["issues"] = [i for i in x["issues"] if not i.startswith("The table needs the ROM set")] + [
                f"The ROM set {o['set']} is already built, in {Path(o['source']).parent}, but it is not in "
                f"{Path(o['table']).stem}'s folder: press Put the built ROM set in place." for o in left]
            x["flags"] = sorted({*x["flags"], "rom_built"} - {"needs_rom"})  # one chip: what it needs is to be put in place
        elif "needs_rom" in x["flags"]:
            got = installer.downloaded_before(x.get("url", ""))
            if got is not None:
                x["downloaded"] = str(got)
                x["issues"] = x["issues"] + [f"The maker's file is already downloaded ({got}): Add the ROM set builds from "
                                             "it without downloading it again."]


def use_built(st: State, mark_id: str) -> str:
    """Put a ROM set built earlier into the table folders that need it (a leftover in ready is then removed)."""
    row = find_row(st, mark_id)
    if not row.get("leftover"):
        raise common.Blocked("No ROM set built earlier was found for this table. Press Refresh All and look again.")
    folders = roms_folders(st)
    shared = installer.shared_folders((primary(st) or {}).get("inis", []))
    done, moved = [], []
    for need in row["leftover"]:
        source = Path(need["source"])
        if not source.exists():
            raise common.Blocked(f"{source} is not there any more. Press Refresh All.")
        roms = Path(need["table"]).parent / "pinmame" / "roms"
        first = not roms.is_dir()
        common.check_space(roms.parent, installer._size(source), f"copying the ROM set {need['set']} into the table's folder",
                           " Free some up on the table's drive, then try again.", "Nothing was copied.")
        roms.mkdir(parents=True, exist_ok=True)
        how = installer.put_set(source, roms / source.name, folders) or f"{source.name} was already there and is kept"
        if not installer.find_set(need["set"], [roms]):
            raise common.Blocked(f"{need['set']} is not in {roms} after the copy; the built set is kept in {source.parent}.")
        said = installer.carry_saved(shared, roms.parent, [s["set"] for s in row["sets"]]) if first else []
        done.append(f"{'; '.join([how] + said)}: {roms}.")
        if installer.left_in_ready(source):
            moved.append(source)
    for source in dict.fromkeys(moved):
        installer.clear_ready(source)
        done.append(f"Removed the leftover copy in {source.parent}.")
    common.log(f"Put the built ROM set in place for {title(row)}:")
    for text in done:
        common.log(text)
    check(st, install=False)
    return " ".join(done)


def find_row(st: State, mark_id: str) -> dict[str, Any]:
    for r in audited(st):
        for x in [r, *r["mods"]]:
            if x["mark_id"] == mark_id:
                return x
    raise ValueError("That table is not in the list any more; press Refresh All.")


def title(row: dict[str, Any]) -> str:
    return f"{row.get('name', '')} {row.get('edition', '')}".strip()


def to_popper(st: State, row: dict[str, Any]) -> list[str]:
    db = popper.find_database(st.data.get("popper_dbs", []))
    if db is None:
        raise common.Blocked("PinUP Popper's database was not found. Give its path under PinUP Popper on Setup & Maintenance.")
    have = set(st.data.get("popper_games") or [])
    done = []
    for table in row["tables"]:
        if Path(table).name.lower() in have:
            continue
        sets = next((t["sets"] for t in st.data.get("tables", []) if t["path"] == table), [""])
        inst = next((e["install"] for e in st.data.get("emulators", [])), "")
        done.append(popper.add_game(db, table, sets[0], inst))
    for text in done:
        common.log(text)
    return done


def where_running() -> dict[str, Any]:
    """Whether the app runs on the cabinet or from its folder over the network, for the page."""
    import socket
    local, net = common.cabinet_roots()
    return {"network": common.on_network(), "local": local, "net": net, "app": str(common.APP_DIR),
            "computer": os.environ.get("COMPUTERNAME") or socket.gethostname()}


def tables_root(st: State) -> str:
    """Where a new table folder is made: the user's choice, else the main install's Tables folder with the most tables."""
    chosen = common.settings().get("tables_root", "")
    if chosen:
        return common.to_here(chosen)
    target = primary(st)
    for inst in st.data.get("installs", []):
        if target and Path(inst["dir"]) == Path(target["app"]):
            return tables_folder(inst, st.data)
    return ""


def screen_needs(st: State, sets: list[str]) -> tuple[tuple[int, int] | None, dict[str, Any], list[Path], list[str]]:
    """The game's LCD size, VPX's settings (the main install's), where PuP packs are, and every settings file."""
    makers_of = {s["set"]: r["maker"] for r in st.data.get("rows", []) for x in [r, *r.get("mods", [])] for s in x["sets"]}
    size = next((layouts.lcd_size(s, makers_of.get(s, "")) for s in sets if layouts.lcd_size(s, makers_of.get(s, ""))), None)
    main = primary(st)
    settings = vpx.read_ini(Path(main["inis"][0])) if main and main["inis"] else {}
    db = st.data.get("popper", "")
    pups = [Path(db).parent / "PUPVideos"] if db else []
    return size, settings, pups, [i for t in st.data.get("targets", []) for i in t["inis"]]


def write_screens(st: State, table: str, sets: list[str]) -> list[str]:
    size, settings, pups, files = screen_needs(st, sets)
    return layouts.write(table, sets, size, settings, pups, files)


def screens(st: State, mark_id: str) -> str:
    """The row's button: write the .nix / .ini its tables need."""
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first: it writes the table's settings when it quits.")
    row = find_row(st, mark_id)
    said = []
    for t in st.data.get("tables", []):
        if t["path"] in row["tables"]:
            said += [f"{Path(t['path']).stem}: {x}" for x in write_screens(st, t["path"], t["sets"])]
    for text in said:
        common.log(text)
    check(st, install=False)
    return "; ".join(said) or "Nothing needed writing."


def prune_redundant_table_folders(folders: list[dict[str, Any]]) -> list[str]:
    """A folder saved under Folders and options that is really inside one VPX uses already (the same place under
    another name: a table installed by its network path, say) is dropped, not kept forever as its own entry.
    Returns what is kept (also saved as the new setting, only when something changed)."""
    auto_tables = [f["path"] for f in folders if f["kind"] == "Tables"]
    saved = common.settings().get("table_folders", [])
    kept = [p for p in saved if not any(vpx.under(p, k) for k in auto_tables)]
    if kept != saved:
        common.set_setting("table_folders", kept)
    return kept


def known_tables_folders(st: State) -> list[str]:
    """Every Tables folder VPX uses: the ones found plus any the user added under Folders and options."""
    known = [f["path"] for f in st.data.get("folders", []) if f["kind"] == "Tables"]
    return known + [p for p in common.settings().get("table_folders", []) if not any(vpx.under(p, k) for k in known)]


def make_plan(st: State, want: dict[str, Any]) -> dict[str, Any]:
    db = popper.find_database(st.data.get("popper_dbs", []))
    plan = installer.plan(want, st.data.get("rows", []), tables_root(st), str(db or ""), known_tables_folders(st))
    size, settings, _, _ = screen_needs(st, [plan.get("set", "")])
    if size and plan.get("folder") and settings.get("scoreview", {}).get("scoreviewoutput") != "0":
        plan["steps"].insert(-1, "Write the .nix (and .ini if needed) that shows the game's screen on the DMD screen")
    for x in plan.get("files", []):
        if size and x["to"].lower().endswith(".nix") and x["ticked"]:
            used = Path(x["id"]) if x["state"] in ("copy", "replace") else Path(plan["folder"]) / x["to"]
            if not layouts.shows(used, size):
                x["note"] = "does not show this game's screen: a new one is written, this one kept as a backup"
    if db and plan.get("popper") and plan.get("folder"):
        try:
            popper.check_folder(db, str(Path(plan["folder"]) / "table.vpx"),
                                next((e["install"] for e in st.data.get("emulators", [])), ""))
        except common.Blocked as exc:
            plan["steps"].append(f"Popper will not take it from this folder: {exc}")
    return plan


def install_table(st: State, want: dict[str, Any]) -> str:
    # what was asked for and what was planned go in the log, so a failure can be read from it (never the key)
    asked = {k: v for k, v in want.items() if k not in ("key", "key2") and v not in ("", [], None, False)}
    common.log("Install asked: " + json.dumps(asked, ensure_ascii=False))
    plan = make_plan(st, want)
    common.log("Install plan: " + json.dumps({k: plan.get(k) for k in ("game", "set", "wanted", "sets", "folder", "table", "software",
                                                                      "download", "rom", "anyway", "problems") if plan.get(k)}, ensure_ascii=False))
    db = popper.find_database(st.data.get("popper_dbs", []))
    vpx_dir = next((e["install"] for e in st.data.get("emulators", [])), "")
    for k in ("folder", "vpx", "rom", "software"):
        for p in str(want.get(k) or "").split(";"):
            installer.remember_place(p)
    game = next((x for x in news.flat(audited(st)) if x["mark_id"] == plan.get("game_id")), None)
    if plan.get("ok") and game and news.owned(game):  # before anything of an installed game is changed
        st.progress("Backing up scores and settings")
        back_up(st, game["mark_id"], "before-install")
    keys = "\n".join(str(want.get(k) or "").strip() for k in ("key", "key2") if want.get(k))  # VPMU takes a line each
    given = [plan.get("vpx", ""), plan.get("rom", ""), *plan.get("software", [])]
    sizes = [p for p in given if p and Path(p).is_file()]
    said = installer.run(plan, keys, st.progress, st.cancel, primary(st), db,
                       set(st.data.get("popper_games") or []), vpx_dir,
                       lambda table, name: write_screens(st, table, [name]), roms_folders(st))
    workspace.used(sizes, plan.get("game_id", ""))
    if plan["folder"]:
        known = known_tables_folders(st)
        if not any(vpx.under(plan["folder"], k) for k in known):  # or the Tables page would not see it
            common.set_setting("table_folders", common.settings().get("table_folders", []) + [plan["folder"]])
    check(st, install=False)
    return said


def add_popper(st: State, mark_id: str) -> str:
    row = find_row(st, mark_id)
    done = to_popper(st, row)
    check(st, install=False)
    return " ".join(done) or "Already in Popper."


def not_in_popper(st: State) -> dict[str, Any]:
    """The Setup & Maintenance "Not in Popper" list, for the main install's VPX 10.9."""
    db = popper.find_database(st.data.get("popper_dbs", []))
    if db is None:
        return {"ok": False, "reason": "Popper's database was not found.", "tables": [], "counts": {}}
    vpx_dir = next((e["install"] for e in st.data.get("emulators", [])), "")
    plan = popper.not_in_popper(db, vpx_dir)
    known = {s["set"] for s in st.data.get("supported", [])}
    for r in plan.get("tables", []):
        if r["status"] != "missing":
            continue
        try:
            sets = vpxs.analyse(vpxs.read_script(Path(plan["folder"]) / r["file"]), known,
                                vpxs.aliases(Path(plan["folder"]) / r["folder"]))["sets"]
            r["rom"] = sets[0] if sets else ""
        except Exception:  # noqa: BLE001 - a table that cannot be read: offered with no ROM guessed
            pass
    return plan


def add_popper_missing(st: State, stems: list[str]) -> str:
    db = popper.find_database(st.data.get("popper_dbs", []))
    if db is None:
        raise common.Blocked("Popper's database was not found.")
    vpx_dir = next((e["install"] for e in st.data.get("emulators", [])), "")
    plan = not_in_popper(st)
    roms = {r["stem"]: r["rom"] for r in plan.get("tables", [])}
    message = popper.add_missing(db, vpx_dir, stems, roms)
    check(st, install=False)
    return message


def roms_folders(st: State) -> list[Path]:
    """Every roms folder known: the shared ones and each table's own."""
    home = installer.shared_folders((primary(st) or {}).get("inis", []))[0]
    out = [Path(f["path"]) for f in st.data.get("folders", []) if f["kind"] == "ROMs"] + ([home / "roms"] if home else [])
    out += [r for r in (installer.local_roms(t["path"]) for t in st.data.get("tables", [])) if r]
    return list(dict.fromkeys(out))


def copy_rom(st: State, mark_id: str) -> str:
    """Put a set VPMU cannot see into the table folder that needs it."""
    row = find_row(st, mark_id)
    folders = roms_folders(st)
    shared = installer.shared_folders((primary(st) or {}).get("inis", []))
    done = []
    for need in row["misplaced"]:
        source = installer.find_set(need["set"], folders)
        if source is None:
            raise common.Blocked(f"{need['set']} was not found in any roms folder.")
        roms = Path(need["table"]).parent / "pinmame" / "roms"
        first = not roms.is_dir()
        roms.mkdir(parents=True, exist_ok=True)
        how = installer.put_set(source, roms / source.name, folders) or f"{source.name} was already there and is kept"
        said = installer.carry_saved(shared, roms.parent, [s["set"] for s in row["sets"]]) if first else []
        done.append(f"{'; '.join([how] + said)}: {roms}.")
    for text in done:
        common.log(text)
    check(st, install=False)
    return " ".join(done) or "Nothing to copy."


def add_emulator(st: State, install_dir: str) -> str:
    db = popper.find_database(st.data.get("popper_dbs", []))
    inst = next((i for i in st.data.get("installs", []) if i["dir"] == install_dir), None)
    if db is None or inst is None:
        raise common.Blocked("Press Refresh All first.")
    message = popper.add_emulator(db, popper.layout_for(inst, tables_folder(inst, st.data)))
    common.log(message)
    check(st, install=False)
    return message


def fix(st: State, what: str, user: str) -> str:
    target = next((t for t in st.data.get("targets", []) if t["user"] == user), None) or primary(st)
    if target is None:
        raise common.Blocked("Press Refresh All first.")
    vpmu.fix(what, target)
    check(st, install=False)
    return "Fixed."


def report_text(st: State) -> str:
    parts = [f"VPMU Manager {VERSION}, checked {st.data.get('when', '')}",
             json.dumps(common.settings(), indent=1),
             json.dumps({k: st.data.get(k) for k in ("vpmu", "installs", "loose_inis", "targets", "emulators",
                                                     "popper", "problems")}, indent=1),
             st.data.get("report", "")]
    parts += [f"--- {f.name}\n" + f.read_text(encoding="utf-8", errors="replace")[-20000:]
              for f in sorted(common.DATA.glob("*.log"))]
    parts.append("--- history\n" + "\n".join(f"{h['when']} {h['text']}" for h in common.load_json("history.json", [])))
    return "\n\n".join(parts)


def fix_script(st: State, table: str, undo: bool) -> str:
    if table not in [t["path"] for t in st.data.get("tables", [])]:  # only a table the app itself found is changed
        raise common.Blocked("That table is not one the app found: press Refresh All.")
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first.")
    said = scriptfix.undo(table) if undo else scriptfix.apply(table)
    common.log(said)
    check(st, install=False)
    return said


def handle(st: State, path: str, body: dict[str, Any]) -> dict[str, Any]:
    if path == "/api/ping":
        st.last_ping = time.time()
        return {}
    if path == "/api/state":
        st.last_ping = time.time()
        d = {k: v for k, v in st.data.items() if k not in ("rows", "tables", "sets", "popper_games", "supported", "files")}
        with st.lock:
            job = dict(st.job)
        rows = audited(st)
        return {"job": job, "data": d, "rows": rows, "news": whats_new(st, rows), "files": files_view(st, rows), "history": common.load_json("history.json", [])[-100:],
                "settings": common.settings(), "version": VERSION, "where": where_running(), "tables_root": tables_root(st),
                "download_folder": str(installer.download_folder()), "maker_files": makers.MAKER_FILES}
    if path == "/api/seen":  # What's new: the ticked items read, or everything (the snapshot taken again)
        keys = [str(k) for k in body.get("keys") or []]
        rows = audited(st)
        if keys:
            seen = common.load_json("seen.json", {})
            v = st.data.get("vpmu", {})
            every = news.news({**seen, "read": []}, rows, st.data.get("supported", []), v.get("latest", ""), v.get("notes", ""))
            common.save_json("seen.json", news.mark_read(seen, keys, every))
        else:
            common.save_json("seen.json", current(st, rows))
        return {}
    if path == "/api/files-seen":  # the workspace's new files, on Setup
        workspace.mark_seen(st.data.get("files", []))
        return {}
    if path == "/api/update-plan":
        return {"updates": [{k: v for k, v in u.items() if k != "want"} for u in update_wants(st)]}
    if path == "/api/disk":
        return disk_report(st)
    if path == "/api/not-in-popper":
        return not_in_popper(st)
    if path == "/api/scores":
        return {"backups": scores.listing(str(body.get("id") or ""))}
    if path == "/api/report":
        return {"text": report_text(st)}
    if path == "/api/play":
        return {"text": play(st, str(body.get("table") or ""))}
    if path == "/api/browse":
        kinds = [str(k).lower() for k in body.get("kinds") or []][:10]
        return installer.browse(str(body.get("path") or ""), kinds)
    if path == "/api/look-in":
        folder = installer.normal(str(body.get("path") or ""))
        said = lookin.scan(folder, str(body.get("game") or ""), st.data.get("rows", []))
        installer.remember_place(folder)
        return said
    if path == "/api/plan":
        return make_plan(st, body)
    if path == "/api/pref":  # what was chosen on the page: filters, sections, the installer's folders
        key, value = str(body.get("key") or ""), str(body.get("value") or "")
        if not re.fullmatch(r"[a-z0-9-]{1,40}", key) or len(value) > 20000:
            raise ValueError("Unknown setting.")
        common.set_ui(key, value)
        return {}
    if path == "/api/mark":
        marks = common.load_json("marks.json", {})
        mark = marks.setdefault(str(body["id"]), {})
        for k in ("dnt", "hidden"):
            if k in body:
                mark[k] = bool(body[k])
        if "note" in body:
            mark["note"] = str(body["note"])[:500]
        common.save_json("marks.json", marks)
        return {}
    if path == "/api/cancel":
        st.cancel.set()
        return {}
    if path == "/api/stop":
        st.stop.set()
        return {}
    text = {k: str(body.get(k) or "") for k in ("what", "value", "user", "install", "id")}
    if path == "/api/setting":
        text["value"] = ";".join(installer.normal(v) for v in text["value"].split(";"))
    if path == "/api/check":
        started = st.start("Checking", lambda: check(st) and "")
    elif path == "/api/refresh-files":
        started = st.start("Looking in your workspace folder", lambda: rescan_files(st))
    elif path == "/api/scan":
        started = st.start("Searching the drives", lambda: check(st, rescan=True) and "")
    elif path == "/api/repair":
        started = st.start("Installing VPMU again", lambda: check(st, force=True))
    elif path == "/api/fix":
        started = st.start("Fixing", lambda: fix(st, text["what"], text["user"]))
    elif path == "/api/install":
        want = dict(body)
        started = st.start("Installing the table", lambda: install_table(st, want))
    elif path == "/api/popper":
        started = st.start("Adding to Popper", lambda: add_popper(st, text["id"]))
    elif path == "/api/vpuniverse-import":
        started = st.start("Reading the VPUniverse page", lambda: import_vpuniverse(st, text["value"]))
    elif path == "/api/screens":
        started = st.start("Writing the screen files", lambda: screens(st, text["id"]))
    elif path == "/api/fix-script":
        table, undo = str(body.get("table") or ""), bool(body.get("undo"))
        started = st.start("Undoing the script fix" if undo else "Fixing the table's script", lambda: fix_script(st, table, undo))
    elif path == "/api/use-built":
        started = st.start("Putting the built ROM set in place", lambda: use_built(st, text["id"]))
    elif path == "/api/copy-rom":
        started = st.start("Copying the ROM set", lambda: copy_rom(st, text["id"]))
    elif path == "/api/add-popper-missing":
        stems = [str(s) for s in body.get("stems") or []]
        started = st.start("Adding to Popper", lambda: add_popper_missing(st, stems))
    elif path == "/api/update-all":
        chosen = [str(c) for c in body.get("chosen") or []]
        started = st.start("Updating", lambda: update_all(st, chosen))
    elif path == "/api/disk-change":
        what, file = text["what"], str(body.get("path") or "")

        def change() -> str:
            said = (disk.link if what == "link" else disk.delete)(file, disk_report(st))
            common.log(said)
            check(st, install=False)
            return said
        started = st.start("Freeing disk space", change)
    elif path == "/api/scores-backup":
        started = st.start("Backing up scores", lambda: back_up(st, text["id"]))
    elif path == "/api/scores-backup-all":
        started = st.start("Backing up scores", lambda: back_up_all(st))
    elif path == "/api/scores-restore":
        name = str(body.get("file") or "")

        def bring_back() -> str:
            said = scores.restore(text["id"], name, game_of(st, text["id"])["tables"], shared(st))
            common.log(said)
            return said
        started = st.start("Restoring scores", bring_back)
    elif path == "/api/emulator":
        started = st.start("Adding the Popper emulator", lambda: add_emulator(st, text["install"]))
    elif path == "/api/setting":
        key, value = text["what"], text["value"].strip().strip('"')
        if key in ("vpx_dir", "vpx_dirs") and value and not vpx.install_in(Path(value)):
            raise ValueError("That folder holds no 64-bit Visual Pinball X 10.9 or newer.")
        if key == "popper_db" and value and not Path(value).is_file():
            raise ValueError("There is no such file.")
        if key == "table_folders":
            common.set_setting(key, [v.strip() for v in value.split(";") if v.strip()])
        elif key == "download_folder":
            if value and not Path(value).is_absolute():
                raise ValueError("Give the full path of the folder.")
            if value:
                try:
                    Path(value).mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    raise ValueError(f"That folder cannot be made: {exc}") from exc
            common.set_setting(key, "" if value and Path(value) == common.DOWNLOADS else value)
        elif key in ("workspace", "workspace_now"):
            if value and not Path(value).is_dir():
                raise ValueError("There is no such folder.")
            default = common.settings().get("workspace", "")
            if key == "workspace_now" and not default:  # the first folder ever chosen is the default
                key = "workspace"
            elif key == "workspace_now" and value and Path(value) == Path(default):
                value = ""
            common.set_setting(key, value)
            if key == "workspace" and value and common.settings().get("workspace_now") \
                    and Path(common.settings()["workspace_now"]) == Path(value):
                common.set_setting("workspace_now", "")
        elif key == "tables_root":
            if value and not Path(value).is_dir():
                raise ValueError("There is no such folder.")
            common.set_setting(key, value)
        elif key == "start_delay":
            try:
                seconds = int(float(value or 0))
            except ValueError:
                raise ValueError("Give the seconds as a number, 0 to 60.") from None
            if not 0 <= seconds <= 60:
                raise ValueError("Give the seconds as a number, 0 to 60.")
            common.set_setting(key, str(seconds))
        elif key == "look_for_built":  # on unless switched off, so off is stored
            common.set_setting(key, "yes" if value == "yes" else "no")
        elif key in ("keep_downloads", "fetch_parts", "check_at_start"):
            common.set_setting(key, "yes" if value == "yes" else "")
        elif key == "cabinet_local":
            if value and not re.match(r"^[A-Za-z]:\\", value):
                raise ValueError("Write the cabinet's folder as the cabinet itself has it, with its drive: C:\\vPinball.")
            common.set_setting(key, value)
        elif key == "cabinet_network":
            if value and not value.startswith("\\\\"):
                raise ValueError("Write the network path of the same folder: \\\\ARCADE-PIN\\vPinball.")
            common.set_setting(key, value)
        elif key == "vpx_dirs":
            common.set_setting(key, sorted(set(common.settings().get(key, []) + ([value] if value else []))))
        elif key in ("vpx_dir", "popper_db"):
            common.set_setting(key, value)
        elif key == "this_computer_name":
            common.set_setting(key, value)
        else:
            raise ValueError("Unknown setting.")
        common.log(f"Setting changed: {key}")
        if key in ("download_folder", "tables_root", "vpx_dirs", "popper_db", "table_folders"):
            for v in value.split(";"):
                installer.remember_place(v)
        if key in ("download_folder", "tables_root", "keep_downloads", "fetch_parts", "check_at_start", "look_for_built", "start_delay"):
            return {}  # nothing on the computer changes: no new check
        if key in ("workspace", "workspace_now"):
            installer.remember_place(value)
            if not st.start("Looking in your workspace folder", lambda: rescan_files(st)):
                raise ValueError("Something else is still running; wait for it to finish.")
            return {}
        started = st.start("Checking", lambda: check(st, rescan=key == "vpx_dirs") and "")
    else:
        raise ValueError("Unknown request.")
    if not started:
        raise ValueError("Something else is still running; wait for it to finish.")
    return {}


def update_app(st: State, port: int) -> str:
    """"Check for app update": install a newer VPMU Manager and restart into it."""
    st.progress("Looking for a newer VPMU Manager")
    said = selfupdate.run()
    if not selfupdate.staged():
        return said
    common.log(said)
    if not common.WINDOWS:
        return said + " Start the app again to finish."
    selfupdate.restart(port)
    threading.Timer(3, st.stop.set).start()  # after the page has read the message
    return said + " It restarts by itself; this page reloads."


def launch_command(st: State, table: str) -> tuple[list[str], str]:
    """How VPX 10.9 starts this table: the install that holds it (else the main one), with its -PrefPath settings folder
    for a Unified install, the way Popper's emulator does."""
    installs = [i for i in st.data.get("installs", []) if i.get("targets")]
    main = primary(st)
    inst = next((i for i in installs if vpx.under(table, i["dir"])), None) \
        or next((i for i in installs if main and Path(i["dir"]) == Path(main["app"])), None) \
        or (installs[0] if installs else None)
    if inst is None:
        raise common.Blocked("No VPX 10.9 is known; press Refresh All.")
    pref = next((t["user"] for t in inst["targets"] if "PrefPath" in t["why"]), "")
    exe = str(Path(inst["dir"]) / inst["exe"])
    return [exe, *(["-PrefPath", pref] if pref else []), "-minimized", "-play", table], inst["dir"]


def play(st: State, table: str) -> str:
    if common.on_network():
        raise ValueError("The app is running over the network: Play starts a table on the cabinet only. Start the app "
                         "on the cabinet to play from it.")
    if table not in [t["path"] for t in st.data.get("tables", [])]:  # only a table the app itself found is started
        raise ValueError("That table is not in the list any more; press Refresh All.")
    if not Path(table).is_file():
        raise ValueError(f"The table is not there: {table}")
    if common.vpx_running():
        raise ValueError("Visual Pinball X is already running. Close it first.")
    args, folder = launch_command(st, table)
    try:
        subprocess.Popen(args, cwd=folder, close_fds=True)
    except OSError as exc:
        raise ValueError(f"Visual Pinball X did not start: {exc}") from exc
    common.log(f"Started {Path(table).stem}")
    return "Starting " + Path(table).stem


def start_work(st: State, port: int, first_start: bool) -> str:
    """What happens when the app opens. Off the internet unless the user asked for checks at start, except to install
    VPMU where there is none yet (the first run)."""
    # a pause first (Setup: "Wait ... seconds"), so the page is up and Cancel can be pressed before anything starts
    try:
        delay = max(0.0, min(60.0, float(common.settings().get("start_delay", 3))))
    except (TypeError, ValueError):
        delay = 3.0
    began = time.time()
    while time.time() - began < delay:
        st.step(f"Starting the check in {max(1, round(delay - (time.time() - began)))} s (Cancel to skip it)")
        time.sleep(0.1)
    wanted = bool(common.settings().get("check_at_start"))
    # not after a restart for an update: a copy that failed would otherwise restart for ever
    if wanted and first_start:
        said = update_app(st, port)
        if selfupdate.staged():
            return said
    check(st, install=wanted or not vpmu.installed() or not st.data.get("rows"))
    return ""


def make_handler(st: State) -> type[BaseHTTPRequestHandler]:
    class H(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            return

        def _send(self, code: int, data: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _local(self) -> bool:  # another site's name pointing here (DNS rebinding) is refused
            port = self.server.server_address[1]
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self) -> None:  # noqa: N802
            if not self._local() or self.path.split("?")[0] != "/":
                self._send(404, b"not found", "text/plain")
                return
            page = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", st.token).replace("__VERSION__", VERSION)
            page = page.replace("__PREFS__", json.dumps(common.load_json("ui.json", {})).replace("<", "\\u003c"))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            if not self._local() or not secrets.compare_digest(self.headers.get("X-Token", ""), st.token):
                self._send(403, b'{"error": "bad token"}', "application/json")
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 65536:
                    raise ValueError("Too large.")
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                if self.path == "/api/self-update":
                    port = self.server.server_address[1]
                    if not st.start("Updating VPMU Manager", lambda: update_app(st, port)):
                        raise ValueError("Something else is still running; wait for it to finish.")
                    out = {}
                else:
                    out = handle(st, self.path, body if isinstance(body, dict) else {})
                self._send(200, json.dumps(out).encode(), "application/json")
            except (ValueError, KeyError) as exc:
                self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._send(500, json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode(), "application/json")

    return H


def serve(port: int, browser: bool) -> int:
    try:
        common.tidy_old_downloads()
    except OSError as exc:
        print(f"Old downloads were not moved: {exc}", flush=True)
    archive.tidy()  # archives unpacked for a plan that was not started
    st = State()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(st))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"VPMU Manager {VERSION}: {url}", flush=True)
    st.start("Checking", lambda: start_work(st, httpd.server_address[1], browser))
    if browser:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        while not st.stop.wait(2):
            with st.lock:
                busy = st.job["running"]
            if not busy and time.time() - st.last_ping > IDLE_STOP:
                break
    except KeyboardInterrupt:
        pass
    httpd.shutdown()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--self-update", action="store_true", help="does nothing; older launchers pass it")
    p.add_argument("--version", action="version", version=VERSION)
    a = p.parse_args(argv)
    if a.self_update:  # launchers up to 2026.12.26.8 ask at start: no check there any more (the page has a button)
        return 0
    if sys.stdout is None or sys.stderr is None:  # pythonw: no window, write to the log
        common.DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(common.DATA / "vpmu-manager.log", "a", encoding="utf-8", buffering=1)
    return serve(a.port, not a.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
