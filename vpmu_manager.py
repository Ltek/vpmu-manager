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

def check(st: State, install: bool = True, force: bool = False) -> str:
    """The whole round: VPMU installed and current, then what is on the computer and what the makers have."""
    data: dict[str, Any] = {"when": time.strftime("%Y-%m-%d %H:%M"), "problems": []}
    blocked = ""
    release: dict[str, Any] = {}
    if install:
        try:
            release = vpmu.ensure(st.progress, force)
        except common.Blocked as exc:
            blocked = str(exc)
        except OSError as exc:
            blocked = f"VPMU's release could not be fetched: {exc}"
    have = vpmu.installed()
    version = release.get("latest") or st.data.get("vpmu", {}).get("latest", "")
    data["vpmu"] = {"installed": have.get("version", ""), "latest": version, "blocked": blocked,
                    "notes": release.get("notes", st.data.get("vpmu", {}).get("notes", "")),
                    "published": release.get("published", st.data.get("vpmu", {}).get("published", ""))}

    st.progress("Reading Visual Pinball X, its settings and VPMU's checks")
    found: dict[str, Any] = {"vpx": "", "inis": [], "checks": [], "head": {}, "sets": {}, "text": ""}
    if have:
        try:
            found = vpmu.inspect()
            off = any(c["id"] == "enable" and c["level"].lower() != "ok" for c in found["checks"])
            if off and install and not common.vpx_running():  # hands-off: on in every settings file
                vpmu.fix("enable")
                found = vpmu.inspect()
        except (common.Blocked, OSError) as exc:
            data["problems"].append(f"VPMU's app could not be asked: {exc}")
    user = vpx.user_folder()
    inis = found["inis"] or ([str(user / "VPinballX.ini")] if user else [])
    vpx_dir = found["vpx"] or common.settings().get("vpx_dir", "")
    installs = common.load_json("installs.json", [])
    data.update(vpx=vpx_dir, inis=inis, checks=found["checks"], report=found["text"], installs=installs,
                folders=vpx.folders(vpx_dir, inis), settings_folder=str(user or ""))

    st.progress("Reading what VPMU supports")
    supported = vpmu.supported(version)
    st.progress("Reading the makers' pages")
    cached = common.load_json("makers.json", {})
    entries, failed = makers.read_all(common.fetch)
    if entries:
        common.save_json("makers.json", {"entries": entries, "when": data["when"]})
    else:
        entries = cached.get("entries", [])
    data["problems"] += failed

    st.progress("Looking at your tables")
    db = popper.find_database()
    folders = [Path(f["path"]) for f in data["folders"] if f["kind"] == "Tables"]
    folders += [Path(p) for p in common.settings().get("table_folders", [])]
    known = {s["set"] for s in supported}
    data["tables"] = tables.find_tables(folders, known)
    data["popper"] = str(db or "")
    data["popper_games"] = sorted(popper.games(db) or []) if db else None
    data["rows"] = catalog.build(supported, entries)
    data["sets"] = found["sets"]
    st.data = data
    common.save_json("last-check.json", data)
    if blocked:
        raise common.Blocked(blocked)
    return release.get("done", "Checked.")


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


def add_rom(st: State, mark_id: str, source: str, key: str, may_download: bool) -> str:
    """Build the row's ROM set from the user's file, or from the maker's download when it is VPMU's version."""
    row = find_row(st, mark_id)
    if source:
        path = Path(source.strip().strip('"'))
        if not path.exists():
            raise common.Blocked(f"There is no file {path}")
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
        path = common.download(url, common.DOWNLOADS / "software" / common.file_name(url), st.progress, st.cancel)
        if path.suffix.lower() == ".zip" and "BOF_" in path.name:
            with zipfile.ZipFile(path) as z:
                name = next((n for n in z.namelist() if n.rsplit("/", 1)[-1].lower() == "lab.fun"), "")
                if name:
                    target = path.parent / "lab.fun"
                    target.write_bytes(z.read(name))
                    path = target
    st.progress("Building the ROM set")
    result = vpmu.build_set(path, key, may_download, st.progress, st.cancel)
    common.log(f"Added the ROM set for {row.get('name', '')} {row.get('edition', '')} from {path.name}")
    check(st, install=False)
    return result


def add_popper(st: State, mark_id: str) -> str:
    row = find_row(st, mark_id)
    db = popper.find_database()
    if db is None:
        raise common.Blocked("PinUP Popper's database was not found. Give its path on the Install tab.")
    have = set(st.data.get("popper_games") or [])
    done = []
    for table in row["tables"]:
        if Path(table).name.lower() in have:
            continue
        sets = next((t["sets"] for t in st.data.get("tables", []) if t["path"] == table), [""])
        done.append(popper.add_game(db, table, sets[0], st.data.get("vpx", "")))
    for text in done:
        common.log(text)
    check(st, install=False)
    return " ".join(done) or "Already in Popper."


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
    text = {k: str(body.get(k) or "") for k in ("id", "source", "key", "what", "value")}
    if path == "/api/check":
        started = st.start("Checking", lambda: check(st))
    elif path == "/api/repair":
        started = st.start("Installing VPMU again", lambda: check(st, force=True))
    elif path == "/api/fix":
        started = st.start("Fixing", lambda: (vpmu.fix(text["what"]), check(st, install=False))[0])
    elif path == "/api/add-rom":
        started = st.start("Adding the ROM set",
                           lambda: add_rom(st, text["id"], text["source"], text["key"], bool(body.get("may_download"))))
    elif path == "/api/popper":
        started = st.start("Adding to Popper", lambda: add_popper(st, text["id"]))
    elif path == "/api/setting":
        key, value = text["what"], text["value"].strip().strip('"')
        if key == "vpx_dir" and value and not vpx.install_in(Path(value)):
            raise ValueError("That folder holds no 64-bit Visual Pinball X 10.9 or newer.")
        if key == "popper_db" and value and not Path(value).is_file():
            raise ValueError("There is no such file.")
        if key == "table_folders":
            common.set_setting(key, [v.strip() for v in value.split(";") if v.strip()])
        elif key in ("vpx_dir", "popper_db"):
            common.set_setting(key, value)
        else:
            raise ValueError("Unknown setting.")
        common.log(f"Setting changed: {key}")
        # a newly picked VPX is installed into at once
        started = st.start("Checking", lambda: check(st, force=key == "vpx_dir" and bool(value)))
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
    st.start("Checking", lambda: check(st))  # hands-off: every start installs or updates VPMU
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
