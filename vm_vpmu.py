"""VPMU itself: its releases, its silent install and update, and its app's command line."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

import vm_catalog as catalog
import vm_common as common
import vm_vpx

REPO = "VPMUnleashed/vpmu"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download/"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{346FABBE-4FB7-43BF-B145-3C9D53E00803}_is1"
SNAPSHOT = common.APP_DIR / "snapshot" / "supported.md"
Progress = Callable[[str, float], None]


def latest_release(fetch: Callable[[str], str] = common.fetch) -> dict[str, Any]:
    r = json.loads(fetch(LATEST))
    assets = {a["name"]: a for a in r.get("assets", [])}
    return {"tag": r["tag_name"], "version": r["tag_name"].lstrip("v"), "notes": r.get("body") or "",
            "published": r.get("published_at", "")[:10], "assets": assets}


def installed() -> dict[str, str]:
    """VPMU as its setup recorded it: {version, app} ; empty if it is not installed."""
    app = ""
    version = ""
    if common.WINDOWS:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, UNINSTALL) as k:
                    app = winreg.QueryValueEx(k, "InstallLocation")[0]
                    version = winreg.QueryValueEx(k, "DisplayVersion")[0]
                    break
            except OSError:
                continue
    if not app:
        app = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "VPMU")
    exe = Path(app) / "VPMU.exe"
    if not exe.is_file():
        return {}
    return {"version": version, "app": app.rstrip("\\"), "exe": str(exe)}


def _verified(release: dict[str, Any], name: str, progress: Progress) -> Path:
    """The release's file, its SHA-256 the one the release lists."""
    asset, sums = release["assets"].get(name), release["assets"].get("SHA256SUMS.txt")
    if not asset or not sums:
        raise common.Blocked(f"VPMU {release['version']} has no {name}: its release may still be building.")
    for a in (asset, sums):
        if not a["browser_download_url"].startswith(DOWNLOAD):
            raise OSError("The release names a file outside VPMU's repository.")
    want = next((line.split()[0].lower() for line in common.fetch(sums["browser_download_url"]).splitlines()
                 if line.split()[-1:] and line.split()[-1].lstrip("*") == name), "")
    path = common.download(asset["browser_download_url"], common.DOWNLOADS / "vpmu" / name, progress)
    have = hashlib.sha256(path.read_bytes()).hexdigest()
    digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
    if have != want or (digest and have != digest):
        path.unlink()
        raise OSError(f"{name} does not match its release's SHA-256; it was deleted and nothing was run.")
    return path


def detect(setup: Path) -> tuple[str, list[str]]:
    """The VPX and settings files VPMU's setup would install for (it installs nothing)."""
    out = common.DATA / "detect.txt"
    out.unlink(missing_ok=True)
    common.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DETECTVPX={out}"], timeout=180)
    try:
        return parse_found(out.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return "", []


def parse_found(text: str) -> tuple[str, list[str]]:
    lines = text.splitlines()
    vpx = next((l[4:].strip() for l in reversed(lines) if l.startswith("vpx=")), "")
    return vpx, [l[4:].strip() for l in lines if l.startswith("ini=")]


def ensure(progress: Progress, force: bool = False) -> dict[str, Any]:
    """Hands-off: install or update VPMU to the latest release, unless the user has to do something first."""
    progress("Checking VPMU's latest release", -1)
    release = latest_release()
    have = installed()
    state = {"latest": release["version"], "installed": have.get("version", ""), "notes": release["notes"],
             "published": release["published"]}
    if not force and have and common.version_key(have["version"]) >= common.version_key(release["version"]):
        return {**state, "done": f"VPMU {have['version']} is up to date."}
    if common.vpx_running():
        raise common.Blocked("Visual Pinball X is running. Close it, then press Check again.")
    if vm_vpx.user_folder() is None:
        raise common.Blocked("Start Visual Pinball X 10.9 once and quit it (it makes its settings folder), "
                             "then press Check again.")
    setup = _verified(release, f"VPMU-{release['tag']}-windows-x64-setup.exe", progress)
    chosen = common.settings().get("vpx_dir", "")
    if not have and not chosen:
        progress("Looking for Visual Pinball X", -1)
        found, _ = detect(setup)
        installs = vm_vpx.find_installs([found])
        common.save_json("installs.json", installs)
        if len(installs) > 1:
            raise common.Blocked("More than one VPX 10.9 is on this computer. Pick the one you play with on the Install "
                                 "tab (VPMU would pick " + (found or "none") + ").")
    logfile = common.DATA / "vpmu-setup.log"
    args = [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={logfile}"]
    if chosen:
        args.append(f"/VPXAPP={chosen}")
    progress(f"Installing VPMU {release['version']}", -1)
    code, _ = common.run(args, timeout=900)
    if code != 0:
        why = ""
        if logfile.is_file():
            lines = logfile.read_text(encoding="utf-8", errors="replace").splitlines()
            why = next((l.split("Not installed:", 1)[1].strip() for l in reversed(lines) if "Not installed:" in l), "")
        raise common.Blocked(f"VPMU's setup did not finish (code {code}). {why} Its log: {logfile}")
    common.log(f"Installed VPMU {release['version']}" + (f" (was {have['version']})" if have else ""))
    return {**state, "installed": release["version"], "done": f"VPMU {release['version']} is installed."}


# ---------------------------------------------------------------- VPMU's own app

def app(args: list[str], input_text: str = "", timeout: int = 600) -> tuple[int, str]:
    have = installed()
    if not have:
        raise common.Blocked("VPMU is not installed yet.")
    chosen = common.settings().get("vpx_dir", "")
    return common.run([have["exe"], *args] + (["--vpx-app", chosen] if chosen else []), input_text, timeout)


def parse_games(text: str) -> dict[str, dict[str, str]]:
    out = {}
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0]:
            out[parts[0].lower()] = {"status": parts[1], "title": parts[2], "where": parts[3] if len(parts) > 3 else ""}
    return out


def parse_report(text: str) -> dict[str, Any]:
    checks = [{"level": m[0].strip(), "id": m[1], "title": m[2], "text": m[3]}
              for m in re.findall(r"^\[([^\]]*)\] (\S+): ([^:]+): (.*)$", text, re.M)]
    head = {k: v for k, v in re.findall(r"^(Visual Pinball X|Settings|VPMU plugin|PinMAME folder): (.*)$", text, re.M)}
    return {"checks": checks, "head": head, "text": text}


def inspect() -> dict[str, Any]:
    """The VPX in use, its settings files, VPMU's checks and its set status."""
    out = common.DATA / "found.txt"
    out.unlink(missing_ok=True)
    app(["--find-vpx", "--out", str(out)], timeout=180)
    vpx, inis = parse_found(out.read_text(encoding="utf-8", errors="replace")) if out.is_file() else ("", [])
    report = common.DATA / "report.txt"
    report.unlink(missing_ok=True)
    app(["--report", "--out", str(report)])
    r = parse_report(report.read_text(encoding="utf-8", errors="replace") if report.is_file() else "")
    code, games = app(["--games"])
    return {"vpx": common.settings().get("vpx_dir") or vpx, "inis": inis, **r, "sets": parse_games(games) if code == 0 else {}}


def fix(what: str) -> str:
    if what not in ("enable", "pinmame", "roms", "repair"):
        raise ValueError("Not a VPMU fix: " + what)
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first.")
    code, text = app(["--fix", what])
    if code != 0:
        raise common.Blocked(text.strip() or "VPMU's fix failed.")
    common.log("VPMU fix: " + what)
    return text.strip()


def build_set(source: Path, key: str, may_download: bool, progress: Progress, cancel: threading.Event) -> str:
    """Make a ROM set from the game's software with VPMU's own builder (--build)."""
    have = installed()
    if not have:
        raise common.Blocked("VPMU is not installed yet.")
    args = [have["exe"], "--build", str(source)]
    if may_download:
        args.append("--download")
    if key:
        args += ["--key-file", "-"]  # through standard input: a key is never written to disk
    chosen = common.settings().get("vpx_dir", "")
    if chosen:
        args += ["--vpx-app", chosen]
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         creationflags=common.NO_WINDOW)
    if key:
        p.stdin.write((key.strip() + "\n").encode())
    p.stdin.close()
    lines: list[str] = []

    def stop() -> None:
        while p.poll() is None:
            if cancel.wait(0.5):
                p.terminate()
                return

    threading.Thread(target=stop, daemon=True).start()
    for raw in p.stdout:
        line = raw.decode("utf-8", errors="replace").strip()
        if line:
            lines.append(line)
            progress(line, -1)
    if p.wait() != 0:
        raise common.Blocked("The ROM set was not built: " + " ".join(lines[-4:]))
    return "\n".join(lines[-6:])


def supported(version: str) -> list[dict[str, Any]]:
    """The sets the release supports, from its README; the copy that came with this app when offline."""
    cache = common.load_json("supported.json", {})
    if version and cache.get("version") == version:
        return cache["sets"]
    if version:
        try:
            sets = catalog.parse_supported(common.fetch(f"https://raw.githubusercontent.com/{REPO}/v{version}/README.md"))
            if sets:
                common.save_json("supported.json", {"version": version, "sets": sets})
                return sets
        except OSError:
            pass
    return cache.get("sets") or catalog.parse_supported("## Supported machines\n" + SNAPSHOT.read_text(encoding="utf-8")
                                                        .replace("## Supported machines", ""))
