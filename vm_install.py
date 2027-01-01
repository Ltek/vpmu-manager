"""Install a new table: from what the user already has, work out the steps, then run them.

A table folder is ``<Tables>\\<name of the .vpx>``; its ROM sets go in ``pinmame\\roms`` inside it, where VPMU's plugin
looks first (and then nowhere else). The user's files are copied, never moved. Media is not handled.
"""

from __future__ import annotations

import os
import re
import shutil
import threading
import zipfile
from pathlib import Path
from typing import Any, Callable

import vm_archive as archive
import vm_common as common
import vm_dif
import vm_makers as makers
import vm_popper as popper
import vm_scriptfix as scriptfix
import vm_vpmu as vpmu
import vm_vpx
import vm_vpx_script as vpxs

Progress = Callable[[str, float], None]
# encrypted updates (VPMU's README, "Making a ROM set"); the second group is locked twice and needs two keys
TWO_KEYS = ("dune_", "winchester_")
NEEDS_KEY = ("halloween_", "ultraman_", "acnc_", "rickmorty_", "houdini_", "hotwheels_", "tank_", "labyrinth_") + TWO_KEYS


def keys_needed(set_name: str) -> int:
    """How many keys building this set from the maker's file asks for."""
    name = set_name.lower()
    return 2 if name.startswith(TWO_KEYS) else 1 if name.startswith(NEEDS_KEY) else 0
# what VPMU fetches once for a game, after you agree (VPMU's README, "Making a ROM set")
_PY27 = "Python 2.7 and its packages ({} MB, from python.org, PyPI and libsdl-org)"
_UNITY = "Unity {}'s player ({} MB, from Unity)"
PARTS = {
    "evildead_": _UNITY.format("2022.3.6f1", 18),
    **{k: _UNITY.format("2022.3.36f1", 18) for k in ("scooby_", "halloween_", "ultraman_", "beetlejuice_")},
    "tcm_": _UNITY.format("2019.3.0b10", 11),
    "acnc_": _UNITY.format("2019.3.0b10", 11) + " and " + _PY27.format(31),
    "rickmorty_": _PY27.format(31), "houdini_": _PY27.format(32), "hotwheels_": _PY27.format(32),
    "tbl_": _PY27.format(43), "bop2_": _PY27.format(43),
    "looney_": "Godot 4.1.2 (a download of about 1 GB, from Godot; only the one program is kept)",
    "labyrinth_": "Godot 4.4.1's export templates (33 MB, from Godot's GitHub release)",
    "tank_": "Python 3.14 with PyYAML and oscpy (about 13 MB, from python.org and PyPI)",
}
# games VPMU's builder takes several files for; every other game is built from one
MULTI_FILE = ("fh2_", "whirltc_", "evildead_", "scooby_", "halloween_", "ultraman_", "acnc_", "rickmorty_", "beetlejuice_", "tcm_",
              "looney_", "houdini_", "hotwheels_", "tank_", "tbl_", "bop2_", "labyrinth_")
ANYWAY = "Install even if the version differs"
BUILD_ANYWAY = "Build the ROM even though this table does not name it"
SECOND_FILE = {"tbl_": "The Big Lebowski also needs a ZIP of the machine's game folder: choose both files."}
SET_FILES = (".zip", ".7z")
# sets VPMU plays from another set's files: the same card as another model, with its own NVRAM. VPMU 1.4.6's
# src/wpc/spike2.c: "#define rom_bm66_114s rom_bm66_114h", and spike2_find_set takes the parent's zip or folder (and
# bm66_114h_tv) when the clone has none of its own. So a table asking for the SLE needs only the LE's set, unrenamed
SAME_CARD = {"bm66_114s": "bm66_114h"}


def plays_from(name: str) -> list[str]:
    """The sets whose files can play ``name``: itself, and its parent when it is a same-card clone."""
    return [name] + ([SAME_CARD[name]] if name in SAME_CARD else [])


def with_clones(names: set[str] | list[str]) -> set[str]:
    """``names`` and every same-card clone they make playable (bm66_114h gives bm66_114s too)."""
    have = {n.lower() for n in names}
    return have | {clone for clone, parent in SAME_CARD.items() if parent in have}
NOT_SOFTWARE = {".vpx", ".directb2s", ".nix", ".ini", ".vbs", ".txt", ".pdf", ".jpg", ".jpeg", ".png", ".mp4", ".mp3", ".url", ".nfo", ".info", ".dif", ".exe", ".dll"}
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"{d}{n}" for d in ("COM", "LPT") for n in range(1, 10))}


SPACE_HINT = (" Free some up, or set Maker downloads (Setup & Maintenance, Folders and options) to a folder on a drive"
              " with room: the download and the ROM set built from it go there.")


def _size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else 0


def download_folder() -> Path:
    return Path(common.to_here(common.settings().get("download_folder") or "") or common.DOWNLOADS)


# ---------------------------------------------------------------- ROM sets on disk

def sets_in(folder: Path) -> list[str]:
    """The set names in a roms folder (``<set>.zip``, ``<set>.7z`` or a ``<set>`` folder), lower case."""
    try:
        return sorted({(p.stem if p.suffix.lower() in SET_FILES else p.name).lower() for p in folder.iterdir()
                       if p.is_dir() or p.suffix.lower() in SET_FILES})
    except OSError:
        return []


def look_for_built() -> bool:
    """Setting (on unless switched off): before building or downloading, use a ROM set or maker download already here."""
    return common.settings().get("look_for_built", "yes") != "no"


def built_places() -> list[Path]:
    """Where a ROM set built earlier can be left: the download folder's ``ready`` folder (a build whose last step, the
    move into the table's folder, did not happen), the app's own roms folder (built before there was a table) and the
    download folder itself."""
    d = download_folder()
    return [d / "ready", common.ROMS, d]


def built_index(places: list[Path] | None = None, depth: int = 2) -> dict[str, list[Path]]:
    """``{set: [files or folders]}`` for every ROM set in those places, newest first.  A folder named after a set is
    the set itself when it holds no ``<set>.zip`` of its own (a set kept as a folder of ROM files), else it is looked
    into."""
    found: dict[str, list[Path]] = {}

    def walk(folder: Path, level: int) -> None:
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            return
        for p in entries:
            if p.name.endswith(".part"):
                continue
            if p.is_file():
                if p.suffix.lower() in SET_FILES and whole_set(p):
                    found.setdefault(p.stem.lower(), []).append(p)
            elif p.is_dir() and p.name.lower() not in ("unpacked", "_previous"):
                inner = sets_in(p)
                if p.name.lower() not in inner and level > 0 and any(True for _ in p.iterdir()) \
                        and not any(q.suffix.lower() in SET_FILES or q.is_dir() for q in p.iterdir()):
                    found.setdefault(p.name.lower(), []).append(p)  # a set as a folder of ROM files
                elif level < depth:
                    walk(p, level + 1)

    for place in dict.fromkeys(places if places is not None else built_places()):
        walk(place, 0)
    for name, paths in found.items():
        paths.sort(key=lambda p: -_mtime(p))
    return found


def whole_set(p: Path) -> bool:
    """A set file that looks complete: a ZIP whose list of files can be read and is not empty (a build that stopped
    half way leaves a broken one), or a 7z with something in it.  Only the list is read, not the files."""
    try:
        if p.stat().st_size == 0:
            return False
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                return bool(z.namelist())
        return True
    except (OSError, zipfile.BadZipFile):
        return False


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def built_set(names: list[str], index: dict[str, list[Path]] | None = None) -> Path | None:
    """The newest ROM set already built for the first of ``names`` that has one (with a same-card parent's)."""
    index = built_index() if index is None else index
    for name in names:
        for s in plays_from(name.lower()):
            if index.get(s):
                return index[s][0]
    return None


def source_set(p: Path) -> str:
    return (p.stem if p.suffix.lower() in SET_FILES else p.name).lower()


def left_in_ready(p: Path) -> bool:
    """The set is a leftover in the download folder's ``ready`` folder (not the user's own file, not the app's roms)."""
    try:
        return p.resolve().is_relative_to((download_folder() / "ready").resolve())
    except (OSError, ValueError):
        return False


def clear_ready(p: Path) -> None:
    """Remove a leftover once it is in the table's folder, with its ``ready\\<set>`` folder when that is left empty."""
    shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    ready = (download_folder() / "ready").resolve()
    parent = p.parent
    while parent.resolve() != ready and parent.resolve().is_relative_to(ready):
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def downloaded_before(url: str) -> Path | None:
    """The maker's file for ``url`` when it was downloaded in full before (a ``.part`` is not).  Nothing is fetched:
    the name each download got is remembered (``downloads.json``), else the name in the link is tried."""
    if not url:
        return None
    names = [common.load_json("downloads.json", {}).get(url, ""), common.file_name(url)]
    return next((download_folder() / n for n in names if n and (download_folder() / n).is_file()), None)


def local_roms(table: str | Path) -> Path | None:
    """The table folder's own ``pinmame\\roms``; None if it has none (VPMU then uses the shared folder)."""
    roms = Path(table).parent / "pinmame" / "roms"
    return roms if roms.is_dir() else None


def find_set(name: str, folders: list[Path]) -> Path | None:
    for folder in folders:
        for p in (folder / f"{name}.zip", folder / f"{name}.7z", folder / name):
            if p.exists():
                return p
    return None


def put_set(source: Path, dest: Path, others: list[Path]) -> str:
    """Put a ROM set into a table's roms folder.  The same set already in another roms folder (same name and size) is
    linked, so two tables with one ROM take its space once.  "" if something was already there."""
    if dest.exists():
        return ""
    if source.is_file():
        for folder in others:
            twin = folder / source.name
            try:
                if twin == dest or not twin.is_file() or twin.stat().st_size != source.stat().st_size:
                    continue
                os.link(twin, dest)
                return f"linked {source.name} to the one in {folder} (no extra space)"
            except OSError:
                continue
    copy_new(source, dest)
    return "copied the ROM set"


def shared_folders(inis: list[str]) -> tuple[Path | None, Path | None]:
    """``(PinMAME folder, NVRAM folder)`` a table without its own roms folder uses, as VPMU's plugin picks them:
    ``[Plugin.VPMU] PinMAMEPath``, else on Windows Visual PinMAME's folder and its own NVRAM setting."""
    for ini in inis:
        given = vm_vpx.read_ini(Path(ini)).get("plugin.vpmu", {}).get("pinmamepath", "").strip()
        if given:
            return Path(common.to_here(given)), Path(common.to_here(given)) / "nvram"
    if common.on_network():  # this PC's registry is not the cabinet's
        return None, None
    try:
        import winreg
    except ImportError:
        return None, None

    def value(root: int, key: str, name: str) -> str:
        try:
            with winreg.OpenKey(root, key) as k:
                return str(winreg.QueryValueEx(k, name)[0])
        except OSError:
            return ""

    globals_key = r"Software\Freeware\Visual PinMame\globals"
    dll = value(winreg.HKEY_CLASSES_ROOT, r"CLSID\{F389C8B7-144F-4C63-A2E3-246D168F9D39}\InprocServer32", "")
    roms = value(winreg.HKEY_CURRENT_USER, globals_key, "rompath").split(";")[0].strip()
    home = Path(dll).parent if dll else Path(roms).parent if roms else None
    nvram = value(winreg.HKEY_CURRENT_USER, globals_key, "nvram_directory").split(";")[0].strip()
    return home, Path(nvram) if nvram else home / "nvram" if home else None


def carry_saved(shared: tuple[Path | None, Path | None], own: Path, sets: list[str]) -> list[str]:
    """When a table gets its own PinMAME folder, VPMU keeps its scores and settings there from then on: copy what the
    shared folder has for this game (all its versions).  The originals stay; nothing is written over."""
    home, nvram = shared
    copied = 0
    for folder, kind in ((nvram, "nvram"), (home / "cfg" if home else None, "cfg"), (home / "hi" if home else None, "hi")):
        if folder is None or not folder.is_dir() or folder == own / kind:
            continue
        for name in sets:
            for p in sorted(folder.iterdir()):
                if p.name.lower() != name and not p.name.lower().startswith(name + "."):
                    continue
                dest = own / kind / p.name
                if dest.exists():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                if p.is_dir():
                    shutil.copytree(p, dest)
                else:
                    shutil.copyfile(p, dest)
                copied += 1
    said = [f"copied this game's saved scores and settings from {nvram.parent if nvram else home}"] if copied else []
    if home is not None and (home / "alias.txt").is_file() and copy_new(home / "alias.txt", own / "alias.txt"):
        said.append("copied alias.txt")
    return said


def copy_new(source: Path, dest: Path) -> bool:
    """Copy unless something is already there: the user's files are never written over."""
    if dest.exists():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, dest)
    else:
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(source, part)
        os.replace(part, dest)
    return True


def same_folder(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# ---------------------------------------------------------------- the table file

# ---------------------------------------------------------------- Barrels of Fun's updates

def bof_update(path: Path, dest: Path) -> Path | None:
    """VPMU's builder takes the ``.fun`` file inside ``BOF_<game>_<date>.zip``: unpack it into ``dest``.
    None for any other file."""
    if path.suffix.lower() != ".zip" or not path.name.upper().startswith("BOF_"):
        return None
    with zipfile.ZipFile(path) as z:
        inside = [i for i in z.infolist() if i.filename.lower().endswith(".fun") and not i.filename.startswith("__MACOSX")]
        if len(inside) != 1:
            return None
        out = dest / inside[0].filename.rsplit("/", 1)[-1]
        if out.is_file() and out.stat().st_size == inside[0].file_size:
            return out
        dest.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(dest).free < inside[0].file_size + 512 * 1024 * 1024:
            raise common.Blocked(f"Not enough free space on {dest.anchor or dest} to unpack {path.name}: "
                                 f"it needs {inside[0].file_size / 1e9:.1f} GB.")
        part = out.with_name(out.name + ".part")
        with z.open(inside[0]) as src, open(part, "wb") as f:
            shutil.copyfileobj(src, f, 1 << 20)
        os.replace(part, out)
    return out


# ---------------------------------------------------------------- the plan

def name_problem(name: str) -> str:
    """Why Windows would not take this as a file or folder name; "" if it would."""
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return 'The table name cannot hold any of these characters: < > : " / \\ | ? *'
    if name.endswith(".") or name.split(".")[0].strip().upper() in RESERVED_NAMES:
        return f"Windows does not allow {name} as a file name."
    return "The table name is too long." if len(name) > 150 else ""


def plan(want: dict[str, Any], rows: list[dict[str, Any]], tables_root: str, popper_db: str,
         known_tables: list[str] = ()) -> dict[str, Any]:
    """``want``: {game (row id), folder, vpx, rom, software (";" list), key}; blank is "I do not have it".
    For the table's files: ``inner`` (which table of an archive holding several), ``picks`` (other-named .nix / .ini to
    use) and ``use_new`` (files that replace the ones already there).
    Edits to the steps: ``name`` (what the table is installed as: its folder, its files and Popper), ``target`` (another
    table folder) and ``popper`` ("no": leave Popper alone). ``known_tables``: every Tables folder VPX uses, so a
    folder outside all of them (picked by hand, or a leftover network path) is caught before Start.

    Returns the steps in words, what stands in the way, and what ``run`` needs.
    """
    clean = {k: str(want.get(k) or "").strip().strip('"') for k in ("game", "folder", "vpx", "rom", "software", "key")}
    clean["key2"] = str(want.get("key2") or "").strip()
    for k in ("folder", "vpx", "rom"):
        clean[k] = normal(clean[k])
    steps: list[str] = []
    problems: list[str] = []
    out: dict[str, Any] = {"steps": steps, "problems": problems, "ok": False}
    software = [Path(p) for p in dict.fromkeys(normal(p) for p in clean["software"].split(";") if p.strip())]
    anyway = str(want.get("anyway") or "") not in ("", "0", "False")
    out["anyway"] = anyway
    folder = Path(clean["folder"]) if clean["folder"] else None
    vpx = Path(clean["vpx"]) if clean["vpx"] else None
    rom = Path(clean["rom"]) if clean["rom"] else None
    for label, p in (("Existing Table Folder", folder), ("Table File", vpx), ("Premade ROM file", rom), *(("Maker File", s) for s in software)):
        if p is not None and not p.exists():
            problems.append(f"The {label} is not there: {p}")
    if problems:
        return out
    if folder is not None and vpx is None:
        found = sorted(folder.glob("*.vpx"), key=lambda p: p.stat().st_mtime, reverse=True)
        if found:
            vpx = found[0]
    if vpx is not None and vpx.suffix.lower() != ".vpx" and not archive.is_archive(vpx):
        problems.append("The table file has to be a .vpx, or a ZIP, 7z or RAR holding one.")
        return out
    table, root = vpx, None  # the .vpx itself, and the unpacked archive it came out of
    if vpx is not None and archive.is_archive(vpx):
        try:
            root = archive.unpack(vpx)
        except (common.Blocked, OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
            problems.append(str(exc) if isinstance(exc, common.Blocked) else f"{vpx.name} could not be unpacked: {exc}")
            return out
        inside_it = archive.tables_in(root)
        if not inside_it:
            problems.append(f"{vpx.name} holds no .vpx table.")
            return out
        inner = str(want.get("inner") or "")
        if len(inside_it) > 1:
            out.update(tables=inside_it, inner=inner if inner in inside_it else "")
            if inner not in inside_it:
                problems.append(f"{vpx.name} holds {len(inside_it)} tables: choose one.")
                return out
        table = root / (inner if inner in inside_it else inside_it[0])

    # a patch beside the table: the patched copy is what gets installed, and its script says which set it needs
    base, dif, script_file = table, None, None
    if table is not None:
        difs = archive.dif_files(table, root, vpx)
        asked = str(want.get("dif") or "")
        dif = next((d for d in difs if str(d) == asked), None)
        if not asked and len(difs) == 1 and len(list(table.parent.glob("*.vpx"))) == 1:
            # one beside an archive may belong to another download: its name has to start with the table's
            if root is None or root in difs[0].parents or difs[0].stem.lower().startswith(table.stem.lower()):
                dif = difs[0]
        if difs:
            out.update(difs=[str(d) for d in difs], dif=str(dif or ""))
    if dif is not None:
        stem = dif.stem + (" (patched)" if dif.stem.lower() == base.stem.lower() else "")
        try:
            table = vm_dif.patched(base, dif, archive.root_dir(), stem + ".vpx")
        except (common.Blocked, OSError) as exc:
            problems.append(f"{dif.name} could not be applied to {base.name}: {exc}")
            return out
        script_file = next((p for p in (base.parent / f"{stem}.vbs", dif.parent / f"{stem}.vbs") if p.is_file()), None)

    # which game, and which set the table asks for
    items = [(x, r) for r in rows for x in [r, *r.get("mods", [])] if x.get("sets")]
    known = {s["set"] for x, _ in items for s in x["sets"]}
    script_sets: list[str] = []
    foreign = ""  # the table asks for no set VPMU supports: the ROM can still be built, if wanted
    if vpx is not None:
        try:
            text = script_file.read_text(encoding="utf-8", errors="replace") if script_file else vpxs.read_script(table)
            script_sets = vpxs.analyse(text, known, vpxs.aliases(folder, vpx.parent, table.parent, root))["sets"]
        except Exception as exc:  # noqa: BLE001 - a table that cannot be read
            problems.append(f"The table's script could not be read: {exc}")
            return out
        if not script_sets:
            asks = ", ".join(f'"{n}"' for n in vpxs.game_names(text))
            meant = next((x for x, _ in items if x["id"] == clean["game"]), None)
            why = (f"This table's script asks for {asks}, which is not one of VPMU's set names." if asks
                   else "This table's script names no ROM set.")
            if meant is None:
                problems.append(why + " It is not a VPMU table. To build a ROM all the same, choose the game above.")
                return out
            need = ", ".join(s["set"] for s in meant["sets"])
            if "vpmu.controller" in text.lower():  # it runs VPMU; only the set's name is not to be read from it
                foreign = f"{why} The table starts VPMU itself, so {need} is built; start the table afterwards to check it."
                out["runs_vpmu"] = True
            else:
                foreign = (f"{why} It may not use {need}: check that the table starts afterwards, and if not, that you have "
                           "the VPMU version of the table and its alias.txt.")
                out["foreign"] = True
                if not anyway:
                    problems.append(f"{foreign} Tick \"{BUILD_ANYWAY}\" to build the ROM set all the same.")
    chosen = next(((x, r) for x, r in items if x["id"] == clean["game"]), None)
    switched = ""
    if script_sets and (chosen is None or not {s["set"] for s in chosen[0]["sets"]} & set(script_sets)):
        # the table decides: it runs one edition's code, whatever the table or the choice is called
        was = "" if chosen is None else f"{chosen[1]['name']} {chosen[1].get('edition', '')}".strip()
        chosen = next(((x, r) for x, r in items if script_sets[0] in {s["set"] for s in x["sets"]}), None)
        if was and chosen is not None:
            switched = (f"This table runs {chosen[1]['name']} {chosen[1].get('edition', '')}".rstrip()
                        + f" ({script_sets[0]}), not {was}, so that is what is installed")
    if chosen is None:
        problems.append("Choose the game, or point to its table file.")
        return out
    item, row = chosen
    versions = {s["set"]: s["version"] for s in item["sets"]}
    name = f"{row.get('name', '')} {row.get('edition', '')}".strip() + ("" if item is row else f" ({item['name']})")
    chosen_name = str(want.get("name") or "").strip()
    if chosen_name.lower().endswith(".vpx"):
        chosen_name = chosen_name[:-4].strip()
    if chosen_name and name_problem(chosen_name):
        problems.append(name_problem(chosen_name))
        chosen_name = ""
    table_name = chosen_name or (table.stem if table is not None else "")
    # the maker file has to be the kind of file this maker gives out
    expected = makers.maker_files(row.get("maker", ""))
    for s_ in software:
        if s_.is_dir() or makers.has_ending(s_.name, expected):
            continue
        shown = " or ".join(expected)
        if s_.suffix.lower() in NOT_SOFTWARE:
            problems.append(f"{s_.name} is not {row.get('maker', 'the maker')}'s software ({shown}). Choose the file you downloaded from the maker.")
        else:
            steps.append(f"Check: {s_.name} does not end like {row.get('maker', 'the maker')}'s files ({shown}); VPMU's builder says if it cannot use it")
    wanted = next((s for s in script_sets if s in versions), "")

    if folder is None and vpx is not None:
        if not tables_root:
            problems.append("No Tables folder is known: set it under Folders and options.")
            return out
        stem = table.stem
        inside = vpx.suffix.lower() == ".vpx" and (vpx.parent.name.lower() == stem.lower()
                                                   or same_folder(vpx.parent.parent, Path(tables_root)))
        # a table that already has a folder keeps it: never a second one beside it
        there = next((p.parent for p in sorted(Path(tables_root).glob("*/*.vpx"))
                      if p.stem.lower() == table_name.lower()), None)
        folder = vpx.parent if inside else there or Path(tables_root) / table_name

    target = normal(str(want.get("target") or ""))
    if target:  # the user's own choice of table folder
        folder = Path(target)
        if not folder.is_absolute() or folder.is_file():
            problems.append(f"The table folder has to be a full path to a folder: {folder}")
            return out
    if folder is not None and known_tables and not any(vm_vpx.under(folder, k) for k in known_tables):
        problems.append(f"{folder} is not inside a Tables folder VPX uses ({'; '.join(known_tables)}). "
                        "Choose a folder there, or add this one under Folders and options.")
        return out
    add_to_popper = bool(popper_db) and str(want.get("popper") or "") != "no"

    # the ROM set
    rom_set, build, download = "", [], ""
    if rom is not None:
        rom_set = (rom.stem if rom.suffix.lower() in SET_FILES else rom.name).lower()
        if rom_set not in versions:
            problems.append(f"{rom.name} is not a set VPMU knows for {name} ({', '.join(versions)}). A set's file is named <set>.zip.")
        elif wanted and rom_set != wanted and rom_set not in plays_from(wanted) and not anyway:
            problems.append(f"The table asks for {wanted} ({versions[wanted]}), and this set is {rom_set} ({versions[rom_set]}). "
                            f"Tick \"{ANYWAY}\" to use it.")
    elif folder is not None and wanted and any(find_set(s, [folder / "pinmame" / "roms"]) for s in plays_from(wanted)) \
            and not want.get("newest"):
        rom_set = next(s for s in plays_from(wanted) if find_set(s, [folder / "pinmame" / "roms"]))
    elif folder is not None and wanted and not software and not want.get("rebuild") and look_for_built() \
            and built_set([wanted]) is not None:
        rom = built_set([wanted])
        rom_set = (rom.stem if rom.suffix.lower() in SET_FILES else rom.name).lower()
        steps.append(f"Use the ROM set {rom_set} already built, in {rom.parent} (nothing is downloaded or built)")
    else:
        rom_set = wanted
        if software:
            build = software
            if not wanted and len(versions) == 1:  # one set for this game: that is what the file builds
                rom_set = next(iter(versions))
            if want.get("newest"):  # an update: the file is for the newest set, whatever the script asks for now
                rom_set = max(versions, key=lambda s: common.version_key(versions[s]))
        else:
            url, latest = row.get("url", "") if item is row else "", row.get("maker_version", "")
            target = versions[wanted] if wanted else latest
            if url and latest in versions.values() and (latest == target or anyway):
                download = url
                rom_set = rom_set if rom_set and versions.get(rom_set) == latest else next(s for s, v in versions.items() if v == latest)
            elif not url:
                if row.get("page_unread"):
                    problems.append(f"{row.get('maker') or 'The maker'}'s page could not be read just now (not that it has no "
                                    f"download): get the software yourself ({row.get('page') or 'see its site'}) and tick Maker "
                                    "File, or press Refresh All and try again.")
                else:
                    problems.append("The maker gives no direct download for this game: get the software from the maker "
                                    f"({row.get('page') or 'see its site'}) and tick Maker File.")
            else:
                problems.append(f"The maker's download is {latest or 'a version not stated'}; this table needs "
                                f"{target or ', '.join(sorted(set(versions.values())))}. Get that version yourself and tick Maker File, "
                                f"or tick \"{ANYWAY}\".")
    probe = (rom_set or next(iter(versions))).lower()
    building = bool(build or download)
    out["multi"] = probe.startswith(MULTI_FILE)
    if len(build) > 1 and not out["multi"]:
        problems.append(f"This game is built from one file, and {len(build)} are given: {'; '.join(p.name for p in build)}. "
                        "Leave only one in Maker File.")
    out["keys"] = keys_needed(probe) if building else 0
    if out["keys"] and not clean["key"]:
        what = "passphrase" if probe.startswith(("labyrinth_", *TWO_KEYS)) else "key"
        problems.append(f"This game's update is encrypted: enter its {what} (it is used once and not saved).")
    if out["keys"] == 2 and not clean["key2"]:
        problems.append("This game's update is locked twice: also enter the game key (64 characters).")
    part = next((v for k, v in PARTS.items() if probe.startswith(k)), "")
    if building and part:
        out["part"] = part
        out["part_allowed"] = bool(common.settings().get("fetch_parts"))
        if not out["part_allowed"]:
            problems.append(f"This game also needs {part}. Tick \"Let VPMU download it\" below.")
    second = next((v for k, v in SECOND_FILE.items() if probe.startswith(k)), "")
    if building and second and len(build) < 2:
        problems.append(second)

    # the steps, in words
    if switched:
        steps.append(switched)
    if foreign and (anyway or out.get("runs_vpmu")):
        steps.append("Warning: " + foreign)
    if anyway and wanted and rom_set and rom_set not in plays_from(wanted):
        steps.append(f"Change the table's script to use {rom_set} instead of {wanted} (a .vbs beside the table; the .vpx is not changed)")
    if folder is None and rom is not None:
        problems.append("With only a ROM set there is nothing to do yet: also point to its table file or folder.")
    elif folder is None:
        steps.append(f"No table yet: the ROM set is built and kept in {common.ROMS}. Come back with the table and tick "
                     "Premade ROM file.")
    else:
        steps.append(("Use the folder " if folder.is_dir() else "Create the folder ") + str(folder))
    files: list[dict[str, Any]] = []
    file = table.name if table is not None else ""
    # a table already in its folder keeps its file names (the user's files are never renamed); Popper gets the name
    copied = table is not None and folder is not None and (dif is not None or root is not None or vpx.parent != folder)
    rename = table_name if copied and table_name.lower() != table.stem.lower() else ""
    if rename:
        file = rename + table.suffix
    if table is not None and folder is not None:
        picks, use_new = ([str(v) for v in want.get(k) or []] for k in ("picks", "use_new"))
        files = archive.companions(base, folder, root, picks, use_new, table.name, rename)
        twice = [x["to"] for x in files if x["ticked"]]
        for to in sorted({t for t in twice if twice.count(t) > 1}):
            problems.append(f"Two files would become {to}: tick only one.")
        if dif is not None:
            steps.append(f"Apply {dif.name} to {base.name} and put the result, {file}, in the folder ({base.name} is not changed)")
        elif root is not None:
            steps.append(f"Unpack {vpx.name} and copy {table.name}{f' as {file}' if rename else ''} and what comes with it "
                         "into the folder")
        elif vpx.parent != folder:
            steps.append(f"Copy the table ({vpx.name}) into it" + (f" as {file}" if rename else ""))
        for x in files:
            # the table's step covers what goes along under its own name; say what is renamed or replaced
            if x["ticked"] and x["state"] in ("copy", "replace") and (x["state"] == "replace" or x["to"] != x["name"]):
                renamed = f" as {x['to']}" if x["to"] != x["name"] else ""
                steps.append(f"Copy {x['name']}{renamed}" + (", backing up yours first" if x["state"] == "replace" else ""))
    if download:
        steps.append(f"Use the maker's download already in {download_folder()} ({common.final_name(download)})"
                     if downloaded_before(download) else
                     f"Download {row.get('maker_version')} from the maker into {download_folder()}")
    if building and part and out["part_allowed"]:
        steps.append(f"VPMU downloads {part}, unless it already has it")
    if building:
        parent = SAME_CARD.get(rom_set, "")
        steps.append(f"Build the ROM set {parent} with VPMU: {rom_set}, which the table asks for, plays from its files "
                     "(the same card, with its own scores and settings)" if parent
                     else f"Build the ROM set {rom_set or 'the files give'} with VPMU")
    if folder is not None:
        have = find_set(rom_set, [folder / "pinmame" / "roms"]) if rom_set else None
        steps.append(f"{rom_set} is already in {folder / 'pinmame' / 'roms'}" if have and not rom else
                     f"Put {rom_set or 'the set'} in {folder / 'pinmame' / 'roms'}")
        if not any(folder.glob("*.vpx")) and vpx is None:
            steps.append("The folder has no .vpx yet: add the table to Popper once it does")
        elif add_to_popper:
            steps.append(f"Add the table to PinUP Popper as {table_name}" if table_name else "Add the table to PinUP Popper")
    steps.append("Have VPMU check the set")
    out.update(ok=not problems, name=table_name, file=file, game_id=item["id"], popper=add_to_popper, game=name, set=rom_set, wanted=wanted, folder=str(folder or ""), vpx=str(vpx or ""),
               table=str(table or ""), foreign=bool(out.get("foreign")), unnamed=bool(foreign), base=str(base or ""), root=str(root or ""), files=files,
               rom=str(rom or ""), software=[str(p) for p in build], download=download, sets=sorted(versions))
    return out


# ---------------------------------------------------------------- the run

def run(p: dict[str, Any], key: str, progress: Progress, cancel: threading.Event, target: dict[str, Any] | None,
        popper_db: Path | None, have_popper: set[str], vpx_dir: str,
        screens: Callable[[str, str], list[str]] | None = None, others: list[Path] | None = None) -> str:
    if not p.get("ok"):
        raise common.Blocked(" ".join(p.get("problems") or ["There is nothing to do."]))
    said: list[str] = []  # one item each, "SUCCESS: ..." or "FAILED: ...": the page shows them on separate lines

    def ok(text: str) -> None:
        said.append("SUCCESS: " + text[:1].upper() + text[1:])

    def bad(text: str) -> None:
        said.append("FAILED: " + text[:1].upper() + text[1:])

    folder = Path(p["folder"]) if p["folder"] else None
    table_file = Path(p["table"]) if p.get("table") else None
    root = Path(p["root"]) if p.get("root") else None
    base = Path(p["base"]) if p.get("base") else table_file
    patched = table_file if table_file != base else None
    software = [Path(s) for s in p["software"]]
    downloaded: Path | None = None
    if p["download"]:
        downloaded = download_folder() / common.final_name(p["download"])
        existed = downloaded.is_file()
        # before any of it is fetched: room for the rest of the download and for building the set from it (about the
        # download's own size: Batman 66's 7.5 GB card image gives a 5.8 GB set), with 10% to spare
        size = downloaded.stat().st_size if existed else common.remote_size(p["download"])
        part = downloaded.with_name(downloaded.name + ".part")
        left = 0 if existed else max(size - (part.stat().st_size if part.is_file() else 0), 0)
        if size and not existed:  # one already there: the build's own check below covers it
            progress("Checking the free space", -1)
            common.check_space(download_folder(), left + size,
                               f"{p['game']}'s download ({common.gb(size)}) and building its ROM set (about {common.gb(size)})",
                               SPACE_HINT)
        common.download(p["download"], downloaded, progress, cancel, unpacked=1.0, hint=SPACE_HINT)
        common.save_json("downloads.json", {**common.load_json("downloads.json", {}), p["download"]: downloaded.name})
        software = [downloaded]
        ok("downloaded the maker's file" if not existed else "used the maker's download already there")

    if software:  # unpacking and building take about as much again as the maker's files (a download already counted)
        common.check_space(download_folder(), sum(_size(s) for s in software),
                           f"building {p['game']}'s ROM set from {', '.join(s.name for s in software)}", SPACE_HINT,
                           "Nothing was built or changed; the maker's files are kept, so it is not downloaded again.")

    unpacked: list[Path] = []
    for i, source in enumerate(software):
        progress(f"Unpacking {source.name}", -1)
        try:
            inner = bof_update(source, download_folder() / "unpacked" / source.stem)
        except (OSError, zipfile.BadZipFile) as exc:
            raise common.Blocked(f"{source.name} could not be unpacked: {exc}") from exc
        if inner is not None:
            software[i] = inner
            unpacked.append(inner)

    built: Path | None = None
    if software:
        # built apart first, so it is known what came out before anything goes into the table's folder
        built = download_folder() / "ready" / (p["set"] or "new")
        shutil.rmtree(built, ignore_errors=True)  # an earlier try's output is not this one's
        built.mkdir(parents=True, exist_ok=True)
        progress("Building the ROM set", -1)
        vpmu.build_set(software, key, bool(common.settings().get("fetch_parts")), progress, cancel, target, built)
        made = sets_in(built)
        if not made:
            raise common.Blocked("VPMU's builder gave no ROM set.")
        expected = p["wanted"] or p["set"]
        parent = SAME_CARD.get(expected, "")
        if expected and expected not in made and parent in made:
            ok(f"{expected} plays from {parent}'s files in VPMU (the same card, its own scores and settings): nothing to rename")
            expected = parent
        if expected and expected not in made:
            usable = [s for s in made if s in p["sets"]]
            if not (p.get("anyway") and usable):
                raise common.Blocked(f"The files gave {', '.join(made)}, and this table needs {expected}. Nothing was put in "
                                     f"the table's folder; the set is in {built}."
                                     + (f" Tick \"{ANYWAY}\" and press Start again to use it." if usable else ""))
            expected = usable[-1]
        if not set(made) & set(p["sets"]):
            raise common.Blocked(f"The files gave {', '.join(made)}, which is not {p['game']}. The set is in {built}.")
        ok(f"built the ROM set {', '.join(made)}")
        p = {**p, "set": expected or next(s for s in made if s in p["sets"])}

    if folder is None:
        keep = common.ROMS / built.name
        shutil.rmtree(keep, ignore_errors=True)
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(built), str(keep))
        ok(f"no table yet: the ROM set is kept in {keep}")
    else:
        if table_file is not None:
            progress("Copying the table", -1)
            moved = table_file.parent != folder
            placed = (archive.place(base, folder, root, p["files"], patched, p.get("file", ""))
                      or ([f"copied the table to {folder}"] if moved else []))
            for text in ([f"applied {Path(p['dif']).name}"] if patched is not None else []) + placed:
                ok(text)
        roms = folder / "pinmame" / "roms"
        progress("Putting the ROM set in the table's folder", -1)
        first = not roms.is_dir()  # until now this table used the shared folder, scores and settings included
        roms.mkdir(parents=True, exist_ok=True)
        source = Path(p["rom"]) if p["rom"] else None
        if source is not None:
            ok(put_set(source, roms / source.name, others or []) or f"{source.name} was already there and is kept")
        elif built is not None:
            try:
                other_drive = os.stat(built).st_dev != os.stat(roms).st_dev  # a move to another drive is a copy
            except OSError:
                other_drive = True
            if other_drive:
                common.check_space(roms, _size(built), f"copying the ROM set {p['set']} into the table's folder",
                                   " Free some up on the table's drive, then press Start again.",
                                   f"The table's folder was not changed; the built set is kept in {built}.")
            for f in list(built.iterdir()):
                dest = roms / f.name
                if dest.exists():
                    ok(f"{f.name} was already there and is kept")
                else:
                    shutil.move(str(f), str(dest))
            shutil.rmtree(built, ignore_errors=True)
        if not find_set(p["set"], [roms]) and not (source is not None and find_set(source_set(source), [roms])):
            raise common.Blocked(f"{p['set']} is not in {roms} after the copy.")
        if source is not None and left_in_ready(source):
            clear_ready(source)
            ok(f"removed the leftover copy in {source.parent}")
        if first:
            try:
                for text in carry_saved(shared_folders((target or {}).get("inis", [])), roms.parent, p["sets"]):
                    ok(text)
            except OSError as exc:
                bad(f"the saved scores and settings could not be copied: {exc}")
        table = folder / (p.get("file") or table_file.name) if table_file is not None else None
        if table is None or not table.is_file():
            table = next(iter(sorted(folder.glob("*.vpx"), key=lambda f: f.stat().st_mtime, reverse=True)), None)
        if table is not None and p.get("anyway") and p.get("wanted") and p["set"] not in plays_from(p["wanted"]):
            try:
                ok(scriptfix.point_at(table, p["wanted"], p["set"]))
            except (common.Blocked, OSError) as exc:
                bad(f"the table still asks for {p['wanted']}: its script could not be changed ({exc})")
        if table is not None and screens is not None and not p.get("foreign"):
            progress("Checking what the game's screen needs", -1)
            try:
                for text in screens(str(table), p["set"]):
                    (bad if "could not" in text or "not written" in text else ok)(text)
            except OSError as exc:
                bad(f"the screen files could not be written: {exc}")
        if table is None:
            bad("Popper: the folder has no .vpx yet, so there is nothing to add")
        elif p["popper"] and popper_db is not None and table.name.lower() in have_popper:
            ok(f"{table.name} is already in Popper")
        elif p["popper"] and popper_db is not None:
            try:
                ok(popper.add_game(popper_db, str(table), p["set"], vpx_dir, p.get("name", "")))
            except common.Blocked as exc:
                bad(f"not added to Popper: {exc}")

    # the unpacked copies and what this run downloaded are removed, and only after the set was built
    if built is not None:
        for f in unpacked:
            shutil.rmtree(f.parent, ignore_errors=True)
    if downloaded is not None and built is not None and not common.settings().get("keep_downloads"):
        for f in {downloaded, *(s for s in software if s not in unpacked)}:
            f.unlink(missing_ok=True)
        ok("removed the download")
    if root is not None:
        shutil.rmtree(root, ignore_errors=True)
    if patched is not None:
        shutil.rmtree(patched.parent, ignore_errors=True)
    common.log(f"Installed {p['game']}: {'; '.join(said)}")
    return "\n".join([f"{p['game']}:", *(said or ["SUCCESS: Done"])])


# ---------------------------------------------------------------- the folder picker

def normal(path: str) -> str:
    """A path as typed or pasted: without quotes, and a network path with backslashes."""
    p = path.strip().strip('"').strip()
    if p.startswith(("\\\\", "//")):
        p = "\\\\" + p.lstrip("\\/").replace("/", "\\").rstrip("\\")
    return p


def unc_parts(path: str) -> list[str]:
    """[server, share, folder, ...] of a network path; [] for any other."""
    return [x for x in path.split("\\") if x] if path.startswith("\\\\") else []


def unc_parent(path: str) -> str:
    """Up from a share is the server's list of shares; up from that is this computer."""
    parts = unc_parts(path)
    return "\\\\" + "\\".join(parts[:-1]) if len(parts) > 1 else ""


def server_shares(server: str) -> list[str]:
    """The folders a server shares (Windows), without the hidden administrative ones."""
    import ctypes
    from ctypes import wintypes

    class Share(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("type", wintypes.DWORD), ("remark", wintypes.LPWSTR)]

    api = ctypes.WinDLL("netapi32")
    api.NetShareEnum.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                                 ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                                 ctypes.POINTER(wintypes.DWORD)]
    api.NetApiBufferFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.c_void_p()
    read, total, resume = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    code = api.NetShareEnum("\\\\" + server, 1, ctypes.byref(buf), 0xFFFFFFFF, ctypes.byref(read), ctypes.byref(total),
                            ctypes.byref(resume))
    if code != 0:
        raise OSError(f"Windows error {code}")
    try:
        items = ctypes.cast(buf, ctypes.POINTER(Share * read.value)).contents
        return sorted((i.name for i in items if i.type & 0xFFFF == 0 and not i.name.endswith("$")), key=str.lower)
    finally:
        api.NetApiBufferFree(buf)


def remember_place(path: str) -> None:
    """Keep the network folders used, as shortcuts in the picker."""
    parts = unc_parts(normal(path))
    if len(parts) < 2:
        return
    folder = "\\\\" + "\\".join(parts)
    if Path(folder).suffix and not Path(folder).is_dir():
        folder = unc_parent(folder)
    places = [p for p in common.settings().get("places", []) if p.lower() != folder.lower()]
    common.set_setting("places", [folder, *places][:6])


def browse(path: str, kinds: list[str]) -> dict[str, Any]:
    """One folder's sub-folders, and its files with the wanted extensions. ``\\\\server`` lists its shares."""
    path = normal(path)
    out: dict[str, Any] = {"path": path, "parent": "", "dirs": [], "files": [], "error": "",
                           "places": common.settings().get("places", [])}
    if not path:
        if common.WINDOWS:
            import string
            out["dirs"] = [{"name": f"{c}:\\", "path": f"{c}:\\"} for c in string.ascii_uppercase
                           if os.path.isdir(f"{c}:\\")]
            return out
        path = "/"
    unc = unc_parts(path)
    if len(unc) == 1:
        try:
            out["dirs"] = [{"name": n, "path": f"{path}\\{n}"} for n in server_shares(unc[0])]
        except (OSError, AttributeError, ImportError) as exc:
            out["error"] = (f"The shares of {path} could not be listed ({exc}). Type the whole path, such as "
                            f"{path}\\Share\\Folder.")
        return out
    here = Path(path)
    if not here.is_dir():
        out["error"] = (f"{path} cannot be opened. Check the path; a network folder that asks for a password has to be "
                        "opened once in File Explorer (and the password saved).")
        if unc:  # no walking up: each try on an unreachable server takes a long time
            out["parent"] = unc_parent(path)
            return out
        while not here.is_dir() and here != here.parent:
            here = here.parent
    try:
        for p in sorted(here.iterdir(), key=lambda p: p.name.lower()):
            try:
                if p.is_dir():
                    out["dirs"].append({"name": p.name, "path": str(p)})
                elif kinds and makers.has_ending(p.name, kinds):
                    out["files"].append({"name": p.name, "path": str(p), "size": p.stat().st_size})
            except OSError:
                continue
    except OSError as exc:
        out["error"] = f"{here} cannot be listed: {exc}"
    out["path"] = str(here)
    out["parent"] = unc_parent(path) if unc else ("" if here == here.parent else str(here.parent))
    return out
