"""Visual Pinball X 10.9: installs, settings files and their folders.

VPMU's own search (its setup's /DETECTVPX, and VPMU.exe --find-vpx once installed) says which VPX is used; this module
only lists what else is on the computer and reads the folders the settings files name.
"""

from __future__ import annotations

import os
import string
from pathlib import Path
from typing import Any

import vm_common as common

FOLDERS = ("Visual Pinball", "Visual Pinball X", "VisualPinball", "VPinball", "VPinballX", "vPinball\\VisualPinball",
           "vPinball\\VPinballX", "Virtual Pinball", "Games\\Visual Pinball", "Program Files\\VPinballX",
           "Program Files (x86)\\Visual Pinball")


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


def install_in(folder: Path) -> dict[str, Any] | None:
    """A 64-bit VPX 10.9 or newer in the folder; None otherwise (10.8 and older are ignored)."""
    try:
        exes = [p for p in folder.glob("VPinballX*.exe") if is_x64(p)]
    except OSError:
        return None
    best = max(((exe_version(p), p) for p in exes), default=None)
    if best is None or (best[0] and best[0][:2] < (10, 9)):
        return None
    return {"dir": str(folder), "exe": best[1].name, "version": ".".join(map(str, best[0][:3]))}


def find_installs(extra: list[str] = ()) -> list[dict[str, Any]]:
    places = [Path(p) for p in extra if p]
    if common.WINDOWS:
        for letter in string.ascii_uppercase[2:]:
            places += [Path(f"{letter}:\\{f}") for f in FOLDERS]
    out: dict[str, dict[str, Any]] = {}
    for p in places:
        dirs = [p]
        try:
            dirs += [d for d in p.iterdir() if d.is_dir()]
        except OSError:
            continue
        for d in dirs:
            found = install_in(d)
            if found:
                out.setdefault(os.path.normcase(str(d)), found)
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


def user_folder() -> Path | None:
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


def folders(vpx_dir: str, inis: list[str]) -> list[dict[str, str]]:
    """Every folder that goes with this VPX and its settings files: tables, ROMs, plugins, scripts."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, path: str | Path, source: str) -> None:
        p = str(path)
        k = (kind, os.path.normcase(p))
        if p and k not in seen and Path(p).is_dir():
            seen.add(k)
            out.append({"kind": kind, "path": p, "from": source})

    user = user_folder()
    for base, source in ((Path(vpx_dir) if vpx_dir else None, "program folder"), (user, "settings folder")):
        if base:
            add("Tables", base / "Tables", source)
            add("Tables", base / "tables", source)
            add("Plugins", base / "plugins", source)
            add("Scripts", base / "scripts", source)
    for ini in inis:
        data = read_ini(Path(ini))
        name = Path(ini).name
        for folder in data.get("frontend", {}).get("tablefolders", "").split(";"):
            add("Tables", folder.strip(), name)
        add("Tables", data.get("recentdir", {}).get("loaddir", ""), name)
        for section in ("plugin.vpmu", "plugin.pinmame"):
            vpm = data.get(section, {}).get("pinmamepath", "")
            if vpm:
                add("PinMAME", vpm, f"{name} [{section}]")
                add("ROMs", Path(vpm) / "roms", f"{name} [{section}]")
    return out
