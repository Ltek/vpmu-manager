#!/usr/bin/env python3
"""VPMU Manager: install, update and audit VPMU for Visual Pinball X 10.9, in the browser."""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
import time
import traceback
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

import vm_catalog as catalog
import vm_common as common
import vm_makers as makers
import vm_popper as popper
import vm_selfupdate as selfupdate
import vm_tables as tables
import vm_vpmu as vpmu
import vm_vpx as vpx
from vm_version import VERSION

PAGE = common.APP_DIR / "page.html"
IDLE_STOP = 300


class State:
    def __init__(self) -> None:
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.job: dict[str, Any] = {"running": False, "name": "", "text": "", "fraction": -1, "error": "", "done": ""}
        self.cancel = threading.Event()
        self.stop = threading.Event()
        self.last_ping = time.time()
        self.data: dict[str, Any] = common.load_json("last-check.json", {})

    def progress(self, text: str, fraction: float = -1) -> None:
        with self.lock:
            self.job.update(text=text, fraction=fraction)

    def start(self, name: str, work: Callable[[], str]) -> bool:
        with self.lock:
            if self.job["running"]:
                return False
            self.job = {"running": True, "name": name, "text": name, "fraction": -1, "error": "", "done": ""}
            self.cancel = threading.Event()

        def body() -> None:
            done, error = "", ""
            try:
                done = work() or ""
            except common.Blocked as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - shown on the page, with the trace in the log
                traceback.print_exc()
                error = f"{name} failed: {type(exc).__name__}: {exc}"
            if error:
                common.log(error)
            with self.lock:
                self.job.update(running=False, done=done, error=error)

        threading.Thread(target=body, daemon=True).start()
        return True


# ---------------------------------------------------------------- the work

def primary(st: State) -> dict[str, Any] | None:
    """The settings folder ROMs are added for: the chosen VPX's, else the settings file VPX wrote last."""
    found = st.data.get("targets", [])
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


def check(st: State, install: bool = True, force: bool = False, rescan: bool = False) -> str:
    """The whole round: every VPX 10.9 on the drives, VPMU in each and current, tables, sets and the makers."""
    data: dict[str, Any] = {"when": time.strftime("%Y-%m-%d %H:%M"), "problems": []}
    found = None if rescan else vpx.cached_scan()
    if found is None or time.time() - (common.DATA / "scan.json").stat().st_mtime > 7 * 86400:
        st.progress("Searching the drives for Visual Pinball X")
        found = vpx.scan(st.progress)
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
    if not release:  # blocked: the latest release is still worth showing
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

    checks: list[dict[str, str]] = []
    sets: dict[str, Any] = {}
    reports: list[str] = []
    for t in states:
        if not t["version"] or not vpmu.installed():
            continue
        st.progress(f"Asking VPMU to check {t['user']}")
        try:
            r = vpmu.inspect(t)
        except (common.Blocked, OSError) as exc:
            data["problems"].append(f"VPMU's app could not be asked about {t['user']}: {exc}")
            continue
        checks += [{**c, "user": t["user"]} for c in r["checks"]]
        reports.append(r["text"])
        merge_sets(sets, r["sets"])
    data.update(checks=checks, report="\n\n".join(reports), sets=sets)

    st.progress("Reading what VPMU supports")
    supported = vpmu.supported(version)
    known = common.load_json("known.json", {})
    names = [s["set"] for s in supported]
    if known and set(names) - set(known.get("sets", [])):
        known["new"] = [s["title"] for s in supported if s["set"] not in known["sets"]]
    common.save_json("known.json", {"sets": names, "new": known.get("new", [])})
    data["new_games"] = known.get("new", [])

    st.progress("Reading the makers' pages")
    cached = common.load_json("makers.json", {})
    entries, failed = makers.read_all(common.fetch)
    if entries:
        common.save_json("makers.json", {"entries": entries, "when": data["when"]})
    else:
        entries = cached.get("entries", [])
    data["problems"] += failed

    st.progress("Looking at your tables")
    db = popper.find_database(found["popper"])
    folders = [Path(f["path"]) for f in data["folders"] if f["kind"] == "Tables"]
    folders += [Path(p) for p in common.settings().get("table_folders", [])]
    data["tables"] = tables.find_tables(folders, set(names))
    data["popper"] = str(db or "")
    games = popper.games(db)
    data["popper_games"] = None if games is None else sorted(games)
    data["emulators"] = []
    if db:
        for inst in found["installs"]:
            data["emulators"].append(popper.emulator_status(db, popper.layout_for(inst, tables_folder(inst, data))))
    data["rows"] = catalog.build(supported, entries, makers.PAGES)
    st.data = data
    common.save_json("last-check.json", data)
    if blocked:
        raise common.Blocked(blocked)
    return done


def tables_folder(install: dict[str, Any], data: dict[str, Any]) -> str:
    """Of this install's Tables folders, the one with the most tables."""
    mine = vpx.folders(vpx.targets([install]))
    options = [f["path"] for f in mine if f["kind"] == "Tables"]
    paths = [Path(t["path"]) for t in data.get("tables", [])]
    return max(options, key=lambda o: (sum(vpx.under(p, o) for p in paths), sum(1 for _ in Path(o).glob("*/*.vpx"))),
               default="")


def audited(st: State) -> list[dict[str, Any]]:
    d = st.data
    games = d.get("popper_games")
    return tables.audit(d.get("rows", []), d.get("tables", []), d.get("sets", {}),
                        None if games is None else set(games), common.load_json("marks.json", {}))


def find_row(st: State, mark_id: str) -> dict[str, Any]:
    for r in audited(st):
        for x in [r, *r["mods"]]:
            if x["mark_id"] == mark_id:
                return x
    raise ValueError("That table is not in the list any more; press Check again.")


def title(row: dict[str, Any]) -> str:
    return f"{row.get('name', '')} {row.get('edition', '')}".strip()


def build_rom(st: State, row: dict[str, Any], source: str, key: str, may_download: bool) -> None:
    """Build the row's ROM set from the user's files, or from the maker's download when it is VPMU's version."""
    if source:
        paths = [Path(p.strip().strip('"')) for p in source.split(";") if p.strip()]
        for p in paths:
            if not p.exists():
                raise common.Blocked(f"There is no file {p}")
    else:
        url = row.get("url", "")
        versions = {s["version"] for s in row.get("sets", [])}
        if not url:
            raise common.Blocked("The maker gives no direct download for this table: get it from the maker, then give "
                                 "its path here.")
        if row.get("maker_version") not in versions:
            raise common.Blocked(f"The maker's download is {row.get('maker_version') or 'a version not stated'}, and "
                                 f"VPMU supports {', '.join(sorted(versions))}. It would not run, so it was not "
                                 "downloaded. If you have the supported version, give its path here.")
        path = common.download(url, common.DOWNLOADS / "software" / common.final_name(url), st.progress, st.cancel)
        if path.suffix.lower() == ".zip" and "BOF_" in path.name:
            with zipfile.ZipFile(path) as z:
                name = next((n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == "lab.fun"), "")
                if name:
                    (path.parent / "lab.fun").write_bytes(z.read(name))
                    path = path.parent / "lab.fun"
        paths = [path]
    st.progress("Building the ROM set")
    vpmu.build_set(paths, key, may_download, st.progress, st.cancel, primary(st))
    common.log(f"Added the ROM set for {title(row)} from {', '.join(p.name for p in paths)}")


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


def add_tables(st: State, ids: list[str], source: str, key: str, may_download: bool) -> str:
    """For each chosen table: its ROM set (if missing), then into Popper (if its .vpx is there)."""
    results = []
    for n, mark_id in enumerate(ids):
        if st.cancel.is_set():
            break
        row = find_row(st, mark_id)
        said = []
        try:
            if row.get("sets") and (source or "not_installed" in row["flags"] or "needs_rom" in row["flags"]
                                    or "update" in row["flags"] or "problem" in row["flags"]):
                st.progress(f"{title(row)} ({n + 1} of {len(ids)})")
                build_rom(st, row, source, key, may_download)
                said.append("ROM set added")
            if not row["tables"]:
                said.append("no table (.vpx) yet: get it, then press Check again and add it to Popper")
            elif st.data.get("popper"):
                said += to_popper(st, row) or ["already in Popper"]
        except (common.Blocked, OSError) as exc:
            said.append(str(exc))
        results.append(f"{title(row)}: {'; '.join(said) or 'nothing to do'}.")
    for text in results:
        common.log(text)
    check(st, install=False)
    return " ".join(results)


def add_emulator(st: State, install_dir: str) -> str:
    db = popper.find_database(st.data.get("popper_dbs", []))
    inst = next((i for i in st.data.get("installs", []) if i["dir"] == install_dir), None)
    if db is None or inst is None:
        raise common.Blocked("Press Check again first.")
    message = popper.add_emulator(db, popper.layout_for(inst, tables_folder(inst, st.data)))
    common.log(message)
    check(st, install=False)
    return message


def fix(st: State, what: str, user: str) -> str:
    target = next((t for t in st.data.get("targets", []) if t["user"] == user), None) or primary(st)
    if target is None:
        raise common.Blocked("Press Check again first.")
    vpmu.fix(what, target)
    check(st, install=False)
    return "Fixed."


def report_text(st: State) -> str:
    parts = [f"VPMU Manager {VERSION}, checked {st.data.get('when', '')}",
             json.dumps({k: st.data.get(k) for k in ("vpmu", "installs", "loose_inis", "targets", "emulators",
                                                     "popper", "problems")}, indent=1),
             st.data.get("report", "")]
    parts += [f"--- {f.name}\n" + f.read_text(encoding="utf-8", errors="replace")[-20000:]
              for f in sorted(common.DATA.glob("*.log"))]
    parts.append("--- history\n" + "\n".join(f"{h['when']} {h['text']}" for h in common.load_json("history.json", [])))
    return "\n\n".join(parts)


def handle(st: State, path: str, body: dict[str, Any]) -> dict[str, Any]:
    if path == "/api/ping":
        st.last_ping = time.time()
        return {}
    if path == "/api/state":
        st.last_ping = time.time()
        d = {k: v for k, v in st.data.items() if k not in ("rows", "tables", "sets", "popper_games")}
        with st.lock:
            job = dict(st.job)
        return {"job": job, "data": d, "rows": audited(st), "history": common.load_json("history.json", [])[-100:],
                "settings": common.settings(), "version": VERSION}
    if path == "/api/report":
        return {"text": report_text(st)}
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
    text = {k: str(body.get(k) or "") for k in ("source", "key", "what", "value", "user", "install")}
    ids = [str(i) for i in body.get("ids") or []][:200]
    if path == "/api/check":
        started = st.start("Checking", lambda: check(st) and "")
    elif path == "/api/scan":
        started = st.start("Searching the drives", lambda: check(st, rescan=True) and "")
    elif path == "/api/repair":
        started = st.start("Installing VPMU again", lambda: check(st, force=True))
    elif path == "/api/fix":
        started = st.start("Fixing", lambda: fix(st, text["what"], text["user"]))
    elif path == "/api/add":
        if not ids or (text["source"] or text["key"]) and len(ids) != 1:
            raise ValueError("Choose one table for your own file or key, or one or more without.")
        started = st.start("Adding", lambda: add_tables(st, ids, text["source"], text["key"],
                                                        bool(body.get("may_download"))))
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
        elif key == "vpx_dirs":
            common.set_setting(key, sorted(set(common.settings().get(key, []) + ([value] if value else []))))
        elif key in ("vpx_dir", "popper_db"):
            common.set_setting(key, value)
        else:
            raise ValueError("Unknown setting.")
        common.log(f"Setting changed: {key}")
        started = st.start("Checking", lambda: check(st, rescan=key == "vpx_dirs") and "")
    else:
        raise ValueError("Unknown request.")
    if not started:
        raise ValueError("Something else is still running; wait for it to finish.")
    return {}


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
                out = handle(st, self.path, body if isinstance(body, dict) else {})
                self._send(200, json.dumps(out).encode(), "application/json")
            except (ValueError, KeyError) as exc:
                self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._send(500, json.dumps({"error": f"{type(exc).__name__}: {exc}"}).encode(), "application/json")

    return H


def serve(port: int, browser: bool) -> int:
    st = State()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(st))
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    print(f"VPMU Manager {VERSION}: {url}", flush=True)
    st.start("Checking", lambda: check(st) and "")  # hands-off: every start installs or updates VPMU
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
    p.add_argument("--self-update", action="store_true", help="download a newer VPMU Manager, then exit")
    p.add_argument("--version", action="version", version=VERSION)
    a = p.parse_args(argv)
    if a.self_update:
        print(selfupdate.run())
        return 0
    if sys.stdout is None or sys.stderr is None:  # pythonw: no window, write to the log
        common.DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(common.DATA / "vpmu-manager.log", "a", encoding="utf-8", buffering=1)
    return serve(a.port, not a.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
