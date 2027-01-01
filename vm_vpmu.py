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
    path = common.download(asset["browser_download_url"], common.DOWNLOADS / "vpmu" / name, progress, unpacked=1.0)
    have = hashlib.sha256(path.read_bytes()).hexdigest()
    digest = str(asset.get("digest") or "").removeprefix("sha256:").lower()
    if have != want or (digest and have != digest):
        path.unlink()
        raise OSError(f"{name} does not match its release's SHA-256; it was deleted and nothing was run.")
    return path


def _plugin(folder: Path) -> tuple[Path, str] | None:
    """VPMU's plugin folder in ``<folder>/plugins`` and its version."""
    try:
        dirs = [d for d in (folder / "plugins").iterdir() if d.is_dir()]
    except OSError:
        return None
    for d in dirs:
        try:
            cfg = (d / "plugin.cfg").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r'(?im)^\s*id\s*=\s*"?VPMU"?\s*$', cfg):
            m = re.search(r'(?im)^\s*version\s*=\s*"?([^"\r\n]+)', cfg)
            return d, m.group(1).strip() if m else "0"
    return None


def plugin_version(folder: Path) -> str:
    found = _plugin(folder)
    return found[1] if found else ""


def plugin_dir(target: dict[str, Any]) -> Path | None:
    found = _plugin(Path(target["app"])) or _plugin(Path(target["user"]))
    return found[0] if found else None


def target_state(target: dict[str, Any]) -> dict[str, Any]:
    """The VPMU that VPX loads for this settings folder (its program folder first), and where it is turned off."""
    version = plugin_version(Path(target["app"])) or plugin_version(Path(target["user"]))
    off = [i for i in target["inis"] if vm_vpx.read_ini(Path(i)).get("plugin.vpmu", {}).get("enable") != "1"]
    return {**target, "version": version, "off": off}


def ensure(all_targets: list[dict[str, Any]], progress: Progress, force: bool = False) -> dict[str, Any]:
    """Hands-off: VPMU's latest release in every settings folder, turned on in every settings file."""
    progress("Checking VPMU's latest release", -1)
    release = latest_release()
    state = {"latest": release["version"], "notes": release["notes"], "published": release["published"]}
    if not all_targets:
        raise common.Blocked("No Visual Pinball X 10.9 with a settings file was found. Install VPX 10.9, start it once "
                             "and quit it, then press Refresh All. (Setup & Maintenance can point to a folder.)")
    wanted = common.version_key(release["version"])
    todo = [t for t in map(target_state, all_targets)
            if force or t["off"] or common.version_key(t["version"]) < wanted]
    if not todo:
        return {**state, "done": f"VPMU {release['version']} is up to date in every VPX 10.9 found."}
    if common.vpx_running():
        raise common.Blocked("Visual Pinball X is running. Close it, then press Refresh All.")
    setup = _verified(release, f"VPMU-{release['tag']}-windows-x64-setup.exe", progress)
    failed = []
    for n, t in enumerate(todo):
        logfile = common.DATA / f"vpmu-setup-{n + 1}.log"
        progress(f"Installing VPMU {release['version']} for {t['user']}", -1)
        code, _ = common.run([str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={logfile}",
                              f"/VPXAPP={t['app']}", f"/VPXUSER={t['user']}", "/VPXINI=" + "|".join(t["inis"])],
                             timeout=900)
        if code != 0:
            why = ""
            if logfile.is_file():
                lines = logfile.read_text(encoding="utf-8", errors="replace").splitlines()
                why = next((l.split("Not installed:", 1)[1].strip() for l in reversed(lines) if "Not installed:" in l), "")
            failed.append(f"{t['user']}: VPMU's setup did not finish (code {code}). {why} Its log: {logfile}")
        else:
            common.log(f"Installed VPMU {release['version']} for {t['app']} (settings: {', '.join(t['inis'])})")
    if failed:
        raise common.Blocked(" ".join(failed))
    return {**state, "done": f"VPMU {release['version']} is installed."}


# ---------------------------------------------------------------- VPMU's own app

def where(target: dict[str, Any] | None) -> list[str]:
    if not target:
        return []
    out = ["--vpx-app", target["app"], "--vpx-user", target["user"]]
    for ini in target["inis"]:
        out += ["--vpx-ini", ini]
    return out


def app(args: list[str], target: dict[str, Any] | None = None, timeout: int = 600) -> tuple[int, str]:
    have = installed()
    if not have:
        raise common.Blocked("VPMU is not installed yet.")
    return common.run([have["exe"], *args, *where(target)], "", timeout)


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


def inspect(target: dict[str, Any]) -> dict[str, Any]:
    """VPMU's own checks and set status for one settings folder."""
    report = common.DATA / "report.txt"
    report.unlink(missing_ok=True)
    app(["--report", "--out", str(report)], target)
    r = parse_report(report.read_text(encoding="utf-8", errors="replace") if report.is_file() else "")
    code, games = app(["--games"], target)
    return {**r, "sets": parse_games(games) if code == 0 else {}}


def fix(what: str, target: dict[str, Any]) -> str:
    if what not in ("enable", "pinmame", "roms", "repair"):
        raise ValueError("Not a VPMU fix: " + what)
    if common.vpx_running():
        raise common.Blocked("Close Visual Pinball X first.")
    code, text = app(["--fix", what], target)
    if code != 0:
        raise common.Blocked(text.strip() or "VPMU's fix failed.")
    common.log("VPMU fix: " + what)
    return text.strip()


def build_set(sources: list[Path], key: str, may_download: bool, progress: Progress, cancel: threading.Event,
              target: dict[str, Any] | None = None, out: Path | None = None) -> str:
    """Make a ROM set from the game's software with VPMU's own builder (--build)."""
    have = installed()
    if not have:
        raise common.Blocked("VPMU is not installed yet.")
    args = [have["exe"]]
    for source in sources:
        args += ["--build", str(source)]
    if may_download:
        args.append("--download")
    if key:
        args += ["--key-file", "-"]  # through standard input: a key is never written to disk
    args += where(target)
    if out is not None:
        args += ["--out", str(out)]
        # with --out the builder no longer looks beside the plugin for the parts it fetched before
        plugin = plugin_dir(target) if target else None
        if plugin is not None:
            for name in ("python", "unity", "godot"):
                args += [f"--{name}", str(plugin / name)]
    print("VPMU builder: " + subprocess.list2cmdline([str(x) for x in args]), flush=True)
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
        if line and key.strip():
            line = line.replace(key.strip(), "<key>")
        if line:
            print("  " + line, flush=True)
            lines.append(line)
            progress(line, -1)
    code = p.wait()
    if code != 0:
        given = "; ".join(str(s) for s in sources)
        common.log(f"VPMU builder failed (exit code {code}) for {given}. Its last lines: " + " | ".join(lines[-15:]))
        raise common.Blocked("The ROM set was not built: " + " ".join(lines[-4:]) + f" (files given: {given}). "
                             "Save report holds the builder's full output.")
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
