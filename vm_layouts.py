"""Whether a table needs its own ``.nix`` (screen layout) or ``.ini`` to show the game's LCD on the DMD screen.

From VPX 10.9's Nixie plugin: beside the table it loads ``<table>.nix``, then ``<folder>.nix``; else its own layouts.
A layout's Screen is used only when its Size has exactly the display's shape. The plugin's LCD layout is 16:9, so a
1360x768 SPIKE 2 screen (and Pedretti's wide panels) match none of them and need a ``.nix``. An ``.ini`` is needed when
Nixie is off, or another renderer with something to draw outranks it on the ScoreView window.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import vm_vpx as vpx
import vpx109_nix as nix

SPIKE2 = (1360, 768)
SIZES = {"whirltc_": (1280, 390), "fh2_": (1280, 390), "totanr_": (1920, 445)}  # VPMU's README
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


def outranking(table: Path, sets: list[str], settings: dict[str, dict[str, str]], pup_roots: list[Path]) -> list[str]:
    """Renderers that would draw on the DMD screen instead of the layout."""
    view = settings.get("scoreview", {})
    rank = lambda name: _number(view.get("priority." + name, ""), PRIORITY[name])  # noqa: E731
    has = {
        "pup": any((root / s).is_dir() for root in [table.parent / "pupvideos", *pup_roots] for s in sets),
        "b2s": table.with_suffix(".directb2s").is_file(),
        "medialoop": settings.get("plugin.medialoop", {}).get("enable") == "1"
        and any((table.parent / "medias").glob("(ScoreView)*")),
    }
    names = {"pup": "the PuP pack", "b2s": "the B2S backglass", "medialoop": "MediaLoop"}
    return [names[k] for k in has if has[k] and rank(k) > rank("nixie")]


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
    if not own and size[0] * 9 != size[1] * 16:  # VPX's own LCD layout is for exactly 16:9
        out["needs_nix"] = (f"The game's screen is {size[0]}x{size[1]}, which VPX's own layouts do not show: "
                            + ("its .nix does not fit it." if found else "it needs a .nix."))
    if settings.get("plugin.nixie", {}).get("enable") == "0":
        out["needs_ini"] = "The Nixie plugin, which draws the game's screen, is switched off: the table's .ini has to switch it on."
    else:
        above = outranking(path, sets, settings, pup_roots)
        if above:
            out["needs_ini"] = (f"{' and '.join(above)} would draw on the DMD screen instead of the game's screen: the "
                                "table's .ini has to give Nixie the higher priority.")
    return out
