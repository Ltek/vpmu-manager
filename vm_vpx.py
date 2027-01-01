"""Visual Pinball X 10.9: every install on every fixed drive, the settings files each one reads, and their folders.

The VPX Migration Wizard's two layouts are both covered: *default* (settings in ``%APPDATA%\\VPinballX\\10.9``) and
*Unified* (``<root>\\Settings\\10.9`` used with ``-PrefPath``). ``-PrefPath`` and ``-Ini`` are also read from batch files,
shortcuts and PinUP Popper's launch scripts.
"""

from __future__ import annotations

import os
import re
import sqlite3
import string
from pathlib import Path
from typing import Any, Callable, Iterable

import vm_common as common
from vm_version import VERSION

SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "recovery", "$windows.~bt", "$winreagent",
             "windows.old", "node_modules", ".git", "winsxs", "_previous", "vpxwiz-backup", "_update", "msocache",
             "windowsapps", "$extend", "temp", "tmp"}  # temp: unpacked and throwaway copies
MAX_DEPTH = 9
SCRIPTS = (".cmd", ".bat", ".lnk")
_ARG = r'[-/](?P<opt>PrefPath|Ini)[ \t]+(?:"(?P<q>[^"\r\n]+)"|(?P<b>[^\s"]+))'


def is_x64(exe: Path) -> bool:
    try:
        with open(exe, "rb") as f:
            head = f.read(4096)
        at = int.from_bytes(head[0x3C:0x40], "little")
        return head[at:at + 6] == b"PE\0\0\x64\x86"
    except OSError:
        return False


def exe_version(exe: Path) -> tuple[int, ...]:
    if not common.WINDOWS:
        return ()
    import ctypes
    from ctypes import wintypes
    dll = ctypes.windll.version
    size = dll.GetFileVersionInfoSizeW(str(exe), None)
    if not size:
        return ()
    buf = ctypes.create_string_buffer(size)
    dll.GetFileVersionInfoW(str(exe), 0, size, buf)
    p, n = ctypes.c_void_p(), wintypes.UINT()
    if not dll.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(n)):
        return ()
    v = ctypes.cast(p, ctypes.POINTER(wintypes.DWORD * 4)).contents
    return (v[2] >> 16, v[2] & 0xFFFF, v[3] >> 16, v[3] & 0xFFFF)


def install_in(folder: Path) -> dict[str, str] | None:
    """A 64-bit VPX 10.9 or newer in the folder; None otherwise (10.8 and older are ignored)."""
    try:
        exes = [p for p in folder.glob("VPinballX*.exe") if is_x64(p)]
    except OSError:
        return None
    best = max(((exe_version(p), p) for p in exes), default=None)
    if best is None or (best[0] and best[0][:2] < (10, 9)):
        return None
    return {"dir": str(folder), "exe": best[1].name, "version": ".".join(map(str, best[0][:3]))}


def fixed_drives() -> list[Path]:
    if not common.WINDOWS:
        return []
    import ctypes
    return [Path(f"{c}:\\") for c in string.ascii_uppercase
            if ctypes.windll.kernel32.GetDriveTypeW(f"{c}:\\") == 3]  # DRIVE_FIXED: not network, optical or USB stick


def walk(roots: Iterable[Path], progress: Callable[[str, float], None] | None = None) -> dict[str, list[Path]]:
    """Everything of interest under the roots."""
    found: dict[str, list[Path]] = {"exe": [], "ini": [], "script": [], "popper": []}
    isjunction = getattr(os.path, "isjunction", lambda p: False)
    count = 0
    for root in roots:
        base_depth = len(Path(root).parts)
        for here, dirs, files in os.walk(root, onerror=lambda e: None):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not isjunction(os.path.join(here, d))]
            if len(Path(here).parts) - base_depth >= MAX_DEPTH:
                dirs[:] = []
            count += 1
            if progress and count % 500 == 0:
                progress(f"Searching the drives for Visual Pinball X: {here[:80]}", -1)
            for f in files:
                low = f.lower()
                if low.startswith("vpinballx") and low.endswith(".exe"):
                    found["exe"].append(Path(here) / f)
                elif low.startswith("vpinballx") and low.endswith(".ini"):
                    found["ini"].append(Path(here) / f)
                elif low.endswith(SCRIPTS):
                    found["script"].append(Path(here) / f)
                elif low == "pupdatabase.db":
                    found["popper"].append(Path(here) / f)
    return found


def script_args(path: Path) -> list[dict[str, str]]:
    """``-PrefPath`` / ``-Ini`` in a batch file or shortcut that starts VPX: [{opt, value, exe}]."""
    try:
        if path.stat().st_size > 512 * 1024:
            return []
        raw = path.read_bytes()
    except OSError:
        return []
    if path.suffix.lower() == ".lnk":  # its arguments are stored as UTF-16 or ANSI text inside
        text = "\n".join([raw.decode("latin-1"), raw.decode("utf-16-le", errors="ignore"),
                          raw[1:].decode("utf-16-le", errors="ignore")])
        text = re.sub(r"[\x00-\x08\x0b-\x1f]", "\n", text)
    else:
        text = raw.decode("utf-8", errors="replace")
    if "vpinballx" not in text.lower():
        return []
    return args_in(text, str(path.parent))


def args_in(text: str, here: str) -> list[dict[str, str]]:
    exe = re.search(r'([A-Za-z]:\\[^"\r\n]*?VPinballX\w*\.exe|%~dp0VPinballX\w*\.exe)', text, re.I)
    base = here.rstrip("\\/") + "\\"
    expand = lambda s: os.path.expandvars(s.replace("%~dp0", base))  # noqa: E731
    out = []
    for m in re.finditer(_ARG, text, re.I):
        value = expand(m.group("q") or m.group("b"))
        if "%" in value or "[" in value:
            continue
        entry = {"opt": m.group("opt").lower(), "value": value.rstrip("\\"), "exe": expand(exe.group(1)) if exe else ""}
        if entry not in out:
            out.append(entry)
    return out


def popper_args(db: Path) -> list[dict[str, str]]:
    """The same from PinUP Popper's emulator launch scripts."""
    out: list[dict[str, str]] = []
    try:
        con = sqlite3.connect(common.sqlite_uri(db, "ro"), uri=True, timeout=10)
        try:
            cur = con.execute("SELECT * FROM Emulators")
            names = [d[0] for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
        finally:
            con.close()
    except sqlite3.Error:
        return out
    for row in rows:
        launch = str(row.get("EmuLaunchDir") or "")
        for col, value in row.items():
            if "script" not in col.lower() or "vpinballx" not in str(value or "").lower():
                continue
            for a in args_in(str(value).replace("[DIREMU]", launch), launch):
                a["exe"] = a["exe"] or launch + "\\VPinballX_BGFX64.exe"
                out.append(a)
    return out


def _key(p: str | Path) -> str:
    """One spelling per place: the cabinet's own form (``\\\\ARCADE-PIN\\vPinball\\X`` and ``C:\\vPinball\\X`` are one)."""
    return os.path.normcase(os.path.normpath(common.to_cabinet(str(p)))).replace("\\", "/").rstrip("/").lower()


def under(child: str | Path, parent: str | Path) -> bool:
    """Whether ``child`` is ``parent`` or inside it, whichever way either is written (a mapped drive, the same
    machine's own share over the network, or plain case/separator differences): the same place can arrive at this
    app under more than one name (an install found locally, a table installed by its network path, ...), and
    comparing only the literal strings missed that, counting one folder as two and installing outside the Tables
    folder it really is inside."""
    child_forms = [f.replace("\\", "/") for f in common.path_forms(str(child))]
    parent_forms = [f.replace("\\", "/") for f in common.path_forms(str(parent))]
    return any(c == p or c.startswith(p + "/") for c in child_forms for p in parent_forms)


def appdata_folder() -> Path | None:
    """%APPDATA%\\VPinballX\\<newest 10.9 or later with a VPinballX.ini>."""
    base = os.environ.get("APPDATA")
    if not base:
        return None
    best = None
    try:
        for d in (Path(base) / "VPinballX").iterdir():
            v = common.version_key(d.name)
            if d.is_dir() and v[:2] >= (10, 9) and (d / "VPinballX.ini").is_file() and (best is None or v > best[0]):
                best = (v, d)
    except OSError:
        return None
    return best[1] if best else None


def associate(installs: list[dict[str, str]], inis: list[Path], args: list[dict[str, str]],
              appdata: Path | None) -> tuple[list[dict[str, Any]], list[str]]:
    """Each install with the settings files it reads, and the VPinballX*.ini files no install reads.

    A *target* is one settings folder VPX can run with (the ``-PrefPath`` folder, else %APPDATA%), with its ini files.
    """
    out = []
    used: set[str] = set()
    for inst in installs:
        root = Path(inst["dir"])
        mine = [a for a in args if a["exe"] and _key(Path(a["exe"].replace("\\", "/")).parent) == _key(root)]
        prefs = [common.to_here(a["value"]) for a in mine if a["opt"] == "prefpath"]
        unified = root / "Settings" / "10.9"
        if (unified / "VPinballX.ini").is_file():
            prefs.append(str(unified))
        targets: dict[str, dict[str, Any]] = {}

        def add(user: str | Path, ini: str | Path, why: str) -> None:
            if not Path(ini).is_file():
                return
            t = targets.setdefault(_key(user), {"user": str(user), "why": why, "inis": []})
            if _key(ini) not in [_key(i) for i in t["inis"]]:
                t["inis"].append(str(ini))
                used.add(_key(ini))

        for p in prefs:
            add(p, Path(p) / "VPinballX.ini", "-PrefPath (Unified layout)")
        beside = root / "VPinballX.ini"
        if beside.is_file():
            add(appdata or root, beside, "settings file beside the program")
        elif appdata is not None:
            add(appdata, appdata / "VPinballX.ini", "%APPDATA% (default layout)")
        for a in mine:  # -Ini files: in the settings folder of that start, else the first
            if a["opt"] != "ini" or not targets:
                continue
            ini = Path(common.to_here(a["value"]))
            home = next((t for t in targets.values() if under(ini, t["user"])), next(iter(targets.values())))
            add(home["user"], ini, home["why"])
        for t in list(targets.values()):  # the Wizard's Popper copy of the settings
            popper_ini = Path(t["user"]) / "VPinballX_Popper.ini"
            add(t["user"], popper_ini, t["why"])
        out.append({**inst, "targets": list(targets.values())})
    loose = [str(i) for i in inis if _key(i) not in used]
    return out, loose


def scan(progress: Callable[[str, float], None] | None = None, roots: list[Path] | None = None) -> dict[str, Any]:
    """Search every fixed drive (and %APPDATA%, the user's desktop and Start menu) for VPX 10.9."""
    if roots is not None:
        places = roots
    elif common.on_network():  # started from the cabinet's folder over the network: look at the cabinet, not this PC
        places = [Path(common.cabinet_roots()[1])]
    else:
        places = fixed_drives()
    found = walk(places, progress)
    seen: dict[str, dict[str, str]] = {}
    for exe in found["exe"]:
        inst = install_in(exe.parent)
        if inst:
            seen.setdefault(_key(exe.parent), inst)
    for extra in common.settings().get("vpx_dirs", []):
        inst = install_in(Path(common.to_here(extra)))
        if inst:
            seen.setdefault(_key(extra), inst)
    args: list[dict[str, str]] = []
    for s in found["script"]:
        args += script_args(s)
    for db in found["popper"]:
        args += popper_args(db)
    # over the network this PC's own %APPDATA% is not the cabinet's
    installs, loose = associate(list(seen.values()), found["ini"], args, None if common.on_network() else appdata_folder())
    result = {"version": VERSION, "installs": installs, "loose_inis": loose, "popper": [str(p) for p in found["popper"]]}
    common.save_json(common.mode_file("scan.json"), result)
    return result


def cached_scan() -> dict[str, Any] | None:
    """The last search, while every install it found is still there."""
    result = common.load_json(common.mode_file("scan.json"), None)
    if not result or result.get("version") != VERSION or not result.get("installs"):  # an update searches again
        return None
    if all(Path(i["dir"], i["exe"]).is_file() and i["targets"] for i in result["installs"]):
        return result
    return None


def targets(installs: list[dict[str, Any]], primary_dir: str = "") -> list[dict[str, Any]]:
    """One entry per settings folder, {app, user, inis}; the primary install's first."""
    out: dict[str, dict[str, Any]] = {}
    ordered = sorted(installs, key=lambda i: (bool(primary_dir) and _key(i["dir"]) != _key(primary_dir),
                                              [-n for n in common.version_key(i["version"])]))
    for inst in ordered:
        for t in inst["targets"]:
            k = _key(t["user"])
            if k not in out:
                out[k] = {"app": inst["dir"], "user": t["user"], "inis": list(t["inis"]), "why": t["why"]}
            else:
                out[k]["inis"] += [i for i in t["inis"] if _key(i) not in [_key(x) for x in out[k]["inis"]]]
    return list(out.values())


def read_ini(path: Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    section = ""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].lower()
        elif "=" in line and not line.startswith((";", "#")):
            k, v = line.split("=", 1)
            out.setdefault(section, {})[k.strip().lower()] = v.strip().strip('"')
    return out


def folders(all_targets: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Every folder that goes with the installs and their settings files: tables, ROMs, plugins, scripts."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, path: str | Path, source: str) -> None:
        p = common.to_here(str(path))
        k = (kind, _key(p))
        if p and k not in seen and Path(p).is_dir():
            seen.add(k)
            out.append({"kind": kind, "path": p, "from": source})

    for t in all_targets:
        for base, source in ((Path(t["app"]), "program folder"), (Path(t["user"]), "settings folder")):
            for kind, name in (("Tables", "Tables"), ("Tables", "tables"), ("Plugins", "plugins"), ("Scripts", "scripts")):
                add(kind, base / name, source)
        for ini in t["inis"]:
            data = read_ini(Path(ini))
            for folder in data.get("frontend", {}).get("tablefolders", "").split(";"):
                add("Tables", folder.strip(), ini)
            add("Tables", data.get("recentdir", {}).get("loaddir", ""), ini)
            for section in ("plugin.vpmu", "plugin.pinmame"):
                vpm = data.get(section, {}).get("pinmamepath", "")
                if vpm:
                    add("PinMAME", vpm, f"{ini} [{section}]")
                    add("ROMs", Path(vpm) / "roms", f"{ini} [{section}]")
    return out
