"""Whether a table needs its own ``.nix`` (screen layout) or ``.ini`` to show the game's LCD on the DMD screen.

From VPX 10.9's Nixie plugin: beside the table it loads ``<table>.nix``, then ``<folder>.nix``; else its own layouts.
A layout's Screen is used only when its Size has exactly the display's shape. The plugin's LCD layout is 16:9, so a
1360x768 SPIKE 2 screen (and Pedretti's wide panels) match none of them and need a ``.nix``. An ``.ini`` is needed when
Nixie is off, or another renderer with something to draw outranks it on the ScoreView window.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import vm_vpx as vpx
import vpx109_nix as nix

SPIKE2 = (1360, 768)
SIZES = {"whirltc_": (1280, 390), "fh2_": (1280, 390), "totanr_": (1920, 445),  # VPMU's README
         **{k: (1280, 720) for k in ("evildead_", "scooby_", "halloween_", "ultraman_", "beetlejuice_", "tcm_", "looney_")}}  # VPMU's spooky.c
PRIORITY = {"pup": 45, "nixie": 30, "b2s": 20, "medialoop": 0}  # when no settings file names one


def lcd_size(name: str, maker: str) -> tuple[int, int] | None:
    """The game's LCD; None when it is not known (nothing is claimed about it then)."""
    if maker == "Stern SPIKE 2":
        return SPIKE2
    return next((v for k, v in SIZES.items() if name.startswith(k)), None)


def nix_file(table: Path) -> Path | None:
    for p in (table.with_suffix(".nix"), table.parent / (table.parent.name + ".nix")):
        if p.is_file():
            return p
    return None


def shows(path: Path, size: tuple[int, int]) -> bool:
    """The layout file loads and has a ScoreView Screen of the display's shape."""
    try:
        result = nix.check_text(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return False
    return result["ok"] and any(
        v["type"] == "Screen" and v.get("size") and size[0] * v["size"][1] == v["size"][0] * size[1]
        for layout in result["layouts"] if layout["target"] == "ScoreView" for v in layout["visuals"])


def merged(global_ini: dict[str, dict[str, str]], table_ini: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    out = {k: dict(v) for k, v in global_ini.items()}
    for section, values in table_ini.items():
        out.setdefault(section, {}).update({k: v for k, v in values.items() if v != ""})
    return out


def _number(value: str, default: int) -> int:
    try:
        return int(float(value))
    except ValueError:
        return default


def rivals(table: Path, sets: list[str], settings: dict[str, dict[str, str]], pup_roots: list[Path]) -> list[tuple[str, int]]:
    """``[(what, its priority)]``: what would draw on the DMD screen instead of the game's screen, the layout Nixie
    draws from the .nix.

    A PuP pack counts when one is found for the game's sets, or when the table's own .ini gives PuP a priority (its
    pack may be named after an older version of the table: Batman 66 SLE's is b66_orig, made for a 128x32 DMD, and
    squeezed the game's screen into its DMD slot). MediaLoop does not count: from 2027.01.01.9 it leaves the DMD
    screen to a table's own .nix, whatever its priority, and its priority above Nixie is what puts a FullDMD video
    behind an ordinary table's DMD."""
    view = settings.get("scoreview", {})
    rank = lambda name: _number(view.get("priority." + name, ""), PRIORITY[name])  # noqa: E731
    own = vpx.read_ini(table.with_suffix(".ini")).get("scoreview", {})
    has = {
        "pup": any((root / s).is_dir() for root in [table.parent / "pupvideos", *pup_roots] for s in sets)
        or bool(own.get("priority.pup")),
        "b2s": table.with_suffix(".directb2s").is_file(),
    }
    names = {"pup": "the PuP pack", "b2s": "the B2S backglass"}
    return [(names[k], rank(k)) for k in has if has[k] and rank(k) >= rank("nixie")]


def nixie_needed(settings: dict[str, dict[str, str]]) -> int:
    """The Priority.Nixie that puts the game's screen above every other renderer of the DMD screen (50 at least)."""
    view = settings.get("scoreview", {})
    return max(50, max(_number(view.get("priority." + n, ""), d) for n, d in PRIORITY.items() if n != "nixie") + 5)


def outranking(table: Path, sets: list[str], settings: dict[str, dict[str, str]], pup_roots: list[Path]) -> list[str]:
    return [name for name, _ in rivals(table, sets, settings, pup_roots)]


def inspect(table: str, sets: list[str], size: tuple[int, int] | None, global_ini: dict[str, dict[str, str]],
            pup_roots: list[Path]) -> dict[str, Any]:
    path = Path(table)
    found = nix_file(path)
    ini = path.with_suffix(".ini")
    settings = merged(global_ini, vpx.read_ini(ini))
    out: dict[str, Any] = {"nix": found is not None, "ini": ini.is_file(), "needs_nix": "", "needs_ini": ""}
    # no DMD screen (ScoreView switched off): neither file is needed for it
    if size is None or settings.get("scoreview", {}).get("scoreviewoutput", "") == "0":
        return out
    own = found is not None and shows(found, size)
    wide = size[0] * 9 == size[1] * 16  # VPX's own LCD layout is for exactly 16:9
    if not own and (found is not None or not wide):  # a .nix that does not fit leaves the screen blank, even at 16:9
        out["needs_nix"] = (f"The game's screen is {size[0]}x{size[1]}: "
                            + (f"its {found.name} is for another size, so nothing is shown." if found
                               else "VPX's own layouts do not show that, so it needs a .nix."))
    if settings.get("plugin.nixie", {}).get("enable") == "0":
        out["needs_ini"] = "The Nixie plugin, which draws the game's screen, is switched off: it has to be switched on."
    else:
        above = rivals(path, sets, settings, pup_roots)
        if above:
            now = _number(settings.get("scoreview", {}).get("priority.nixie", ""), PRIORITY["nixie"])
            who = " and ".join(f"{name} ({rank})" for name, rank in above)
            out["needs_ini"] = (f"Nixie's priority is too low: it is {now}, and {who} would draw on the DMD screen "
                                f"instead. Set Priority.Nixie = {nixie_needed(settings)} under [ScoreView] in "
                                f"{ini.name} so the game's own screen fills the DMD screen (Write the screen files "
                                "does it).")
    return out


# ---------------------------------------------------------------- writing them

def nix_text(size: tuple[int, int]) -> str:
    """The game's screen filling the DMD screen, kept in shape."""
    w, h = size
    return "".join(line + "\r\n" for line in (
        "- ScoreView", f"\tWidth: {w}", f"\tHeight: {h}", "\tFit: Contain", "\tVisuals:", "\t\t- Screen:",
        f"\t\t\tRect: [0, 0, {w}, {h}]", f"\t\t\tSize: [{w}, {h}]", "\t\t\tStyle: LCD",
        "\t\t\tSrc: ctrl://VPMU/display?id=0"))


def backup(path: Path) -> str:
    copy = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(path, copy)
    return copy.name


def set_ini(path: Path, changes: dict[str, dict[str, str]]) -> str:
    """Set these keys and leave every other line as it is; the backup's name, or "" for a new file."""
    old = path.read_bytes() if path.is_file() else b""
    saved = backup(path) if old else ""
    eol = b"\r\n" if b"\r\n" in old or not old else b"\n"
    lines = old.split(eol) if old else []
    if lines and not lines[-1]:
        lines.pop()
    for section, values in changes.items():
        head = f"[{section}]".lower().encode()
        start = next((i for i, l in enumerate(lines) if l.strip().lstrip(b"\xef\xbb\xbf").lower() == head), None)
        if start is None:
            lines += ([b""] if lines else []) + [f"[{section}]".encode()]
            start = len(lines) - 1
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith(b"[")), len(lines))
        for key, value in values.items():
            line = f"{key} = {value}".encode()
            at = next((i for i in range(start + 1, end) if lines[i].split(b"=")[0].strip().lower() == key.lower().encode()), None)
            if at is None:
                lines.insert(end, line)
                end += 1
            else:
                lines[at] = line
    path.write_bytes(eol.join(lines) + eol)
    return saved


def write(table: str, sets: list[str], size: tuple[int, int] | None, global_ini: dict[str, dict[str, str]],
          pup_roots: list[Path], settings_files: list[str]) -> list[str]:
    """Write what the table needs to show the game's screen; says what was done."""
    need = inspect(table, sets, size, global_ini, pup_roots)
    path = Path(table)
    said = []
    if need["needs_nix"] and size:
        target = path.with_suffix(".nix")
        saved = backup(target) if target.is_file() else ""
        target.write_bytes(nix_text(size).encode("utf-8"))
        said.append(f"wrote {target.name}" + (f" (the old one is {saved})" if saved else ""))
    if need["needs_ini"]:
        ini = path.with_suffix(".ini")
        settings = merged(global_ini, vpx.read_ini(ini))
        changes: dict[str, dict[str, str]] = {}
        if settings.get("plugin.nixie", {}).get("enable") == "0":
            changes["Plugin.Nixie"] = {"Enable": "1"}
            for name in settings_files:  # VPX loads plugins from its own settings: switch it on there too
                if vpx.read_ini(Path(name)).get("plugin.nixie", {}).get("enable") == "0":
                    saved = set_ini(Path(name), changes)
                    said.append(f"switched the Nixie plugin on in {name} (the old file is {saved})")
        if rivals(path, sets, settings, pup_roots):
            changes["ScoreView"] = {"Priority.Nixie": str(nixie_needed(settings))}
        if changes:
            saved = set_ini(ini, changes)
            said.append(f"wrote {ini.name}" + (f" (the old one is {saved})" if saved else ""))
    return said
