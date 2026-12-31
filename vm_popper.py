"""PinUP Popper: which tables it has, and adding one to its Visual Pinball X 10.9 emulator.

The database is backed up and checked before every change, and put back if the check fails afterwards.
"""

from __future__ import annotations

import ntpath
import os
import sqlite3
import string
import time
from pathlib import Path
from typing import Any

import vm_common as common
import vpx109_layout as lay
import vpx109_popper as wizard


def usual_places() -> list[Path]:
    """Where Popper normally is, for a quick look when the last drive search did not have it (installed since)."""
    if not common.WINDOWS:
        return []
    return [Path(f"{c}:\\{base}\\PUPDatabase.db") for c in string.ascii_uppercase[2:]
            for base in ("PinUPSystem", "vPinball\\PinUPSystem", "Pinball\\PinUPSystem", "Games\\PinUPSystem")]


def find_database(scanned: list[str] = ()) -> Path | None:
    """Found by itself: of the copies on the drives, the one in a PinUPSystem folder that was written last (the one
    Popper is using). A path typed on the page, when nothing was found, counts while that file is there."""
    chosen = common.settings().get("popper_db")
    if chosen and Path(chosen).is_file():
        return Path(chosen)
    found = [p for p in map(Path, scanned) if p.is_file()] or [p for p in usual_places() if p.is_file()]
    return min(found, key=lambda p: (p.parent.name.lower() != "pinupsystem", -p.stat().st_mtime), default=None)


def layout_for(install: dict[str, Any], tables: str) -> lay.Vpx109Layout:
    """The Wizard's layout for this install: Unified when it runs with -PrefPath, else the default (%APPDATA%) one."""
    pref = next((t["user"] for t in install["targets"] if "PrefPath" in t["why"]), "")
    if pref:
        return lay.layout_from_values(install["dir"], pref, tables)
    return lay.layout_from_values(install["dir"], lay.APPDATA_VALUE, tables)


def emulator_status(db: Path, layout: lay.Vpx109Layout) -> dict[str, Any]:
    """Whether Popper has an emulator that starts this VPX 10.9, and what is wrong with its launch scripts."""
    out: dict[str, Any] = {"install": layout.root, "name": "", "issues": [], "can_add": False, "changes": [],
                           "manual": "", "launch_line": layout.launch_line()}
    try:
        con = _open(db)
        try:
            rows = emulators(con)
        finally:
            con.close()
    except sqlite3.Error as exc:
        out["manual"] = f"Popper's database could not be read ({exc})."
        return out
    exe_dir = _norm(layout.root)

    def runs(e: dict[str, Any]) -> bool:
        text = " ".join(str(v) for k, v in e.items() if "script" in k.lower()).lower()
        if _norm(str(e.get("EmuLaunchDir") or "")) == exe_dir:
            return "vpinball" in (text + str(e.get("EmuName", ""))).lower()
        return (layout.root.lower() + "\\vpinballx") in text

    ours = next((e for e in rows if runs(e)), None) or next((e for e in rows if e.get("EmuName") == wizard.EMU_NAME), None)
    if ours:
        out["name"] = str(ours.get("EmuName"))
        for col, value in ours.items():
            if "script" in col.lower() and "vpinballx" in str(value or "").lower():
                out["issues"] += [f"{col}: {i}" for i in wizard.script_issues(str(value), layout)]
    if not ours or (out["issues"] and out["name"] == wizard.EMU_NAME):
        plan = wizard.plan_popper(db, layout, _media(db))
        out["can_add"] = plan.can_auto
        out["changes"] = [{"column": c, "before": b, "after": a} for c, b, a in plan.changes]
        if not plan.can_auto:
            out["manual"] = f"{plan.reason}. Add it in Popper's setup; it starts a table with: {layout.launch_line()}"
    return out


def _media(db: Path) -> str:
    media = db.parent / "POPMedia" / "Visual Pinball X"
    return str(media) if media.is_dir() else ""


def add_emulator(db: Path, layout: lay.Vpx109Layout) -> str:
    """Add (or repair) the "Visual Pinball X 10.9" emulator and its launch scripts, as the VPX Migration Wizard does."""
    if not Path(layout.exe).is_file():
        raise common.Blocked(f"{layout.exe} is not there; the Wizard's Popper setup starts that program.")
    if not layout.tables:
        raise common.Blocked("No Tables folder was found for this VPX.")
    try:
        _, message = wizard.apply_popper(wizard.plan_popper(db, layout, _media(db)))
    except OSError as exc:
        raise common.Blocked(str(exc)) from exc
    return message.split(" Then move")[0]


def _open(db: Path, write: bool = False) -> sqlite3.Connection:
    return sqlite3.connect(common.sqlite_uri(db, "rw" if write else "ro"), uri=True, timeout=10)


def _cols(con: sqlite3.Connection, table: str) -> dict[str, tuple[str, int, Any]]:
    return {r[1]: (r[2], r[3], r[4]) for r in con.execute(f"PRAGMA table_info({table})")}


def _norm(p: str) -> str:
    return ntpath.normcase(ntpath.normpath(p)).rstrip("\\")


def emulators(con: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = con.execute("SELECT * FROM Emulators")
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _forms(path: str) -> list[str]:
    """A path as written, and (Windows) the same place written as a mapped drive or as a network path: Popper may
    know the games folder as ``Z:\\...`` while the table was chosen as ``\\\\nas\\...``."""
    out = [_norm(path)]
    if os.name != "nt" or not path:
        return out
    try:
        import ctypes
        import string
        remotes: dict[str, str] = {}
        for c in string.ascii_uppercase:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            if ctypes.windll.mpr.WNetGetConnectionW(f"{c}:", buf, ctypes.byref(size)) == 0:
                remotes[c] = buf.value
        norm = _norm(path)
        if len(norm) > 1 and norm[1] == ":" and norm[0].upper() in remotes:
            out.append(_norm(remotes[norm[0].upper()] + norm[2:]))
        else:
            for c, unc in remotes.items():
                u = _norm(unc)
                if norm == u or norm.startswith(u + "\\"):
                    out.append(_norm(f"{c}:" + norm[len(u):]))
    except (OSError, AttributeError, ImportError):
        pass
    return out


def _inside(table: str, folder: str) -> str:
    """The table's path inside the games folder (""  when it is not inside), whichever way each is written."""
    orig = table.replace("/", "\\").rstrip("\\")
    for t in _forms(table):
        for f in _forms(folder):
            if f and t.startswith(f + "\\"):
                return orig[len(orig) - (len(t) - len(f) - 1):]
    return ""


def emulator_for(con: sqlite3.Connection, table: str, vpx_dir: str) -> tuple[dict[str, Any], str]:
    """The VPX 10.9 emulator whose games folder holds the table, and the table's path inside it."""
    fits = []
    games: list[str] = []
    for e in emulators(con):
        folder = _norm(str(e.get("DirGames") or ""))
        words = " ".join(str(e.get(k) or "") for k in ("EmuName", "EmuDisplay", "EmuLaunchDir", "LaunchScript")).lower()
        if "vpinball" not in words and "visual pinball" not in words:
            continue
        if folder:
            games.append(str(e.get("DirGames")))
        inside = _inside(table, str(e.get("DirGames") or ""))
        if not folder or not inside:
            continue
        score = 2 if vpx_dir and _norm(str(e.get("EmuLaunchDir") or "")) == _norm(vpx_dir) else 1 if "10.9" in words else 0
        fits.append((score, e, inside))
    if not fits:
        known = ("Popper's Visual Pinball X games folders are: " + "; ".join(dict.fromkeys(games)) + ". Put the table's folder inside one of them, or add its parent folder as a games folder in Popper (Setup & Maintenance)."
                 if games else "Popper has no Visual Pinball X emulator yet: add the 10.9 emulator under PinUP Popper on Setup & Maintenance, then try again.")
        raise common.Blocked(f"The table is not inside any games folder of Popper's Visual Pinball X emulators ({table}). " + known)
    best = max(f[0] for f in fits)
    top = [f for f in fits if f[0] == best]
    if len(top) > 1:
        raise common.Blocked("Popper has more than one VPX emulator for this folder and none is clearly 10.9: "
                             + ", ".join(str(f[1].get("EmuName")) for f in top))
    return top[0][1], top[0][2]


def games(db: Path | None) -> set[str] | None:
    """Lower-case .vpx file names Popper has; None without Popper."""
    if db is None:
        return None
    try:
        con = _open(db)
        try:
            return {ntpath.basename(str(r[0] or "")).lower() for r in con.execute("SELECT GameFileName FROM Games")}
        finally:
            con.close()
    except sqlite3.Error:
        return None


def check_folder(db: Path, table: str, vpx_dir: str) -> None:
    """Raises Blocked when no VPX emulator in Popper has a games folder holding this table."""
    try:
        con = _open(db)
        try:
            emulator_for(con, table, vpx_dir)
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise common.Blocked(f"Popper's database could not be read ({exc}).") from exc


# ---------------------------------------------------------------- Not in Popper

def table_files(folder: str) -> list[tuple[str, str, str]]:
    """``(subfolder, file name, relative path)`` of every ``.vpx`` one level down in a games folder."""
    out: list[tuple[str, str, str]] = []
    try:
        subs = sorted((e for e in os.scandir(folder) if e.is_dir(follow_symlinks=False)), key=lambda e: e.name.casefold())
    except OSError:
        return out
    for d in subs:
        try:
            names = sorted(n for n in os.listdir(d.path) if n.casefold().endswith(".vpx"))
        except OSError:
            continue
        out += [(d.name, n, f"{d.name}\\{n}") for n in names]
    return out


def not_in_popper(db: Path, vpx_dir: str, roms: dict[str, str] | None = None) -> dict[str, Any]:
    """Every ``.vpx`` in the VPX 10.9 emulator's games folder, against Popper's ``Games``: each table's status is
    ``in_popper`` (a game of this emulator has it already), ``other_emulator`` (another emulator has it: do not add
    twice), ``name_taken`` (this emulator already has another game with this name: do not add), or ``missing`` (can
    be added). Reads only. ``roms``: ``{table stem: rom}`` from the tables' own scripts, for the ROM column.
    """
    roms = roms or {}
    out: dict[str, Any] = {"ok": False, "reason": "", "emu_id": None, "folder": "", "tables": [], "counts": {}}
    try:
        con = _open(db)
    except sqlite3.Error as exc:
        out["reason"] = f"Popper's database could not be read ({exc})."
        return out
    try:
        rows = emulators(con)
        vpx_words = [e for e in rows if "vpinball" in str(e.get("EmuName") or "").lower().replace(" ", "")
                     or "visual pinball" in str(e.get("EmuName") or "").lower()]
        mine = next((e for e in rows if _norm(str(e.get("EmuLaunchDir") or "")) == _norm(vpx_dir)), None)             or next((e for e in vpx_words if "10.9" in str(e.get("EmuName") or "")), None)
        if mine is None:
            out["reason"] = "Popper has no Visual Pinball X 10.9 emulator yet: add it above first."
            return out
        folder = str(mine.get("DirGames") or "")
        if not folder:
            out["reason"] = f"'{mine.get('EmuName')}' has no Games Folder set in Popper."
            return out
        out["emu_id"], out["folder"] = mine["EMUID"], folder
        games = con.execute("SELECT GameID, EMUID, GameName, GameFileName FROM Games").fetchall()
    except sqlite3.Error as exc:
        out["reason"] = f"Popper's database could not be read ({exc})."
        return out
    finally:
        con.close()
    have = {_norm(str(fn or "")) for _g, emu, _n, fn in games if emu == out["emu_id"]}
    names = {str(n or "").casefold() for _g, emu, n, _fn in games if emu == out["emu_id"]}
    elsewhere = {_norm(str(fn or "")).rsplit("\\", 1)[-1][:-4].casefold() for _g, emu, _n, fn in games
                if emu != out["emu_id"] and str(fn or "").casefold().endswith(".vpx")}
    rows_out: list[dict[str, Any]] = []
    for sub, name, rel in table_files(folder):
        stem = name[:-4]
        row = {"stem": stem, "folder": sub, "file": rel, "rom": roms.get(stem) or "", "status": "missing", "ticked": True, "why": ""}
        if _norm(rel) in have:
            row["status"], row["ticked"], row["why"] = "in_popper", False, "In Popper already."
        elif stem.casefold() in elsewhere:
            row["status"], row["ticked"], row["why"] = "other_emulator", False, "Popper has it under another emulator: not added."
        elif stem.casefold() in names:
            row["status"], row["ticked"], row["why"] = "name_taken", False, "Popper already has another game with this name: not added."
        else:
            row["why"] = "Not in Popper: can be added."
        rows_out.append(row)
    out["tables"] = rows_out
    out["counts"] = {s: sum(1 for r in rows_out if r["status"] == s) for s in ("missing", "in_popper", "other_emulator", "name_taken")}
    out["ok"] = True
    return out


def add_missing(db: Path, vpx_dir: str, stems: list[str], roms: dict[str, str] | None = None) -> str:
    """Add the named ``missing`` tables from :func:`not_in_popper` as games of the VPX 10.9 emulator, one transaction
    after a backup; the backup is put back if the check afterwards fails."""
    if common.popper_running():
        raise common.Blocked("Close PinUP Popper first.")
    plan = not_in_popper(db, vpx_dir, roms)
    if not plan["ok"]:
        raise common.Blocked(plan["reason"])
    want = {str(s).casefold() for s in stems}
    todo = [r for r in plan["tables"] if r["status"] == "missing" and r["stem"].casefold() in want]
    if not todo:
        raise common.Blocked("Nothing to add: tick at least one table that is not in Popper.")
    con = _open(db)
    try:
        cols = _cols(con, "Games")
    finally:
        con.close()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    saved = wizard.backup_database(db)
    con = _open(db, write=True)
    try:
        with con:
            for r in todo:
                values = {"EMUID": plan["emu_id"], "GameName": r["stem"], "GameDisplay": r["stem"], "GameFileName": r["file"],
                          "ROM": r["rom"], "Visible": 1, "DateAdded": now, "DateUpdated": now}
                values = {k: v for k, v in values.items() if k in cols}
                for c, (kind, notnull, default) in cols.items():
                    if notnull and default is None and c not in values and c != "GameID":
                        values[c] = 0 if "INT" in str(kind).upper() else ""
                con.execute(f"INSERT INTO Games ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                            list(values.values()))
        sound = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        if sound:
            for r in todo:
                if con.execute("SELECT 1 FROM Games WHERE EMUID = ? AND GameFileName = ?",
                               (plan["emu_id"], r["file"])).fetchone() is None:
                    sound = False
                    break
    finally:
        con.close()
    if not sound:
        os.replace(saved, db)
        raise common.Blocked("Popper's database failed its check after the change; the backup was put back.")
    return f"Added {len(todo)} table(s) to Popper. Backup: {saved.name}"


def add_game(db: Path, table: str, rom: str, vpx_dir: str, name: str = "") -> str:
    if common.popper_running():
        raise common.Blocked("Close PinUP Popper first.")
    con = _open(db)
    try:
        emu, relative = emulator_for(con, table, vpx_dir)
        name = name or ntpath.splitext(ntpath.basename(table))[0]
        if con.execute("SELECT 1 FROM Games WHERE EMUID = ? AND lower(GameFileName) = lower(?)",
                       (emu["EMUID"], relative)).fetchone():
            return f"{name} is already in Popper."
        if con.execute("SELECT 1 FROM Games WHERE EMUID = ? AND lower(GameName) = lower(?)",
                       (emu["EMUID"], name)).fetchone():
            raise common.Blocked(f"Popper already has another table called {name}: choose another name.")
        cols = _cols(con, "Games")
    finally:
        con.close()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    values = {"EMUID": emu["EMUID"], "GameName": name, "GameDisplay": name, "GameFileName": relative, "ROM": rom,
              "Visible": 1, "DateAdded": now, "DateUpdated": now}
    values = {k: v for k, v in values.items() if k in cols}
    for c, (kind, notnull, default) in cols.items():
        if notnull and default is None and c not in values and c != "GameID":
            values[c] = 0 if "INT" in str(kind).upper() else ""
    saved = wizard.backup_database(db)
    con = _open(db, write=True)
    try:
        with con:
            con.execute(f"INSERT INTO Games ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                        list(values.values()))
        sound = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()
    if not sound:
        os.replace(saved, db)
        raise common.Blocked("Popper's database failed its check after the change; the backup was put back.")
    return f"Added {name} to Popper ({emu.get('EmuName')}). Backup: {saved.name}"
