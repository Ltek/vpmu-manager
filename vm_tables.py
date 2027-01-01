"""The audit: the user's tables and ROM sets against the list of rows."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import vm_common as common
import vm_install as install
import vm_scriptfix as scriptfix
import vm_vpx_script as vpxs

SKIP = {"_previous", "vpxwiz-backup", "$recycle.bin", "system volume information"}


def find_tables(folders: list[Path], known_sets: set[str]) -> list[dict[str, Any]]:
    """Every .vpx under the folders that names one of VPMU's sets. Scripts are read once per change."""
    cache = common.load_json(common.mode_file("tables-cache.json"), {})
    new_cache: dict[str, Any] = {}
    out, seen = [], set()
    sig_sets = f"{len(known_sets)}.2"  # the number goes up when the reading changes
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP]
            if len(Path(root).relative_to(folder).parts) >= 3:
                dirs[:] = []
            for f in files:
                if not f.lower().endswith(".vpx"):
                    continue
                path = Path(root) / f
                k = os.path.normcase(str(path))
                forms = common.path_forms(str(path))
                if k in seen or any(form in seen for form in forms):
                    continue
                seen.add(k)
                seen.update(forms)
                try:
                    st = path.stat()
                    side = path.with_suffix(".vbs")
                    sig = f"{st.st_size}:{int(st.st_mtime)}:{int(side.stat().st_mtime) if side.is_file() else 0}:{sig_sets}"
                    info = cache.get(k)
                    if not info or info.get("sig") != sig:
                        info = {"sig": sig, **vpxs.analyse(vpxs.read_script(path), known_sets, vpxs.aliases(path.parent))}
                except Exception as exc:  # noqa: BLE001 - one broken table does not stop the audit
                    info = {"sig": "", "sets": [], "old_script": False, "error": str(exc)}
                new_cache[k] = info
                if info["sets"]:
                    local = install.local_roms(path)
                    out.append({"path": str(path), "name": path.stem, "sets": info["sets"], "old_script": info["old_script"],
                                "fix": scriptfix.status(path),
                                "local": None if local is None else sorted(install.with_clones(install.sets_in(local)))})
    common.save_json(common.mode_file("tables-cache.json"), new_cache)
    return out


def audit(rows: list[dict[str, Any]], tables: list[dict[str, Any]], sets: dict[str, dict[str, str]],
          popper: set[str] | None, marks: dict[str, Any]) -> list[dict[str, Any]]:
    """Each row with what the user has of it and its status chips.

    ``sets``: VPMU's own check, {set: {status, where}}. ``popper``: lower-case file names in Popper, or None without Popper.
    A same-card clone (bm66_114s) counts as there when its parent's files are (VPMU plays it from them).
    """
    sets = {**{clone: sets[parent] for clone, parent in install.SAME_CARD.items()
               if sets.get(parent, {}).get("status") not in (None, "", "Missing")
               and sets.get(clone, {}).get("status") in (None, "", "Missing")}, **{k: v for k, v in sets.items()
               if not (k in install.SAME_CARD and v.get("status") in (None, "", "Missing")
                       and sets.get(install.SAME_CARD[k], {}).get("status") not in (None, "", "Missing"))}}
    def shared(name: str) -> bool:
        """Whether a table without its own roms folder finds the set: VPMU saw it somewhere else than a table's."""
        have = sets.get(name, {})
        if have.get("status") in (None, "", "Missing"):
            return False
        where = have.get("where", "")
        return not where or any(p == "roms folder" or "/" in p or "\\" in p for p in where.split(", "))

    def one(entry: dict[str, Any], own_sets: list[dict[str, str]], support: bool, mark_id: str,
            maker_version: str) -> dict[str, Any]:
        names = [s["set"] for s in own_sets]
        mine = [t for t in tables if set(t["sets"]) & set(names)]
        have = [s for s in own_sets if sets.get(s["set"], {}).get("status") not in (None, "", "Missing")
                or any(s["set"] in (t.get("local") or []) for t in mine)]
        misplaced: list[dict[str, str]] = []
        wrong = [s["set"] for s in have if "wrong" in sets.get(s["set"], {}).get("status", "").lower()]
        newest = own_sets[-1] if own_sets else None
        mark = marks.get(mark_id, {})
        flags: list[str] = []
        issues: list[str] = []
        if not support:
            flags.append("nosupport")
        if mark.get("dnt"):
            flags.append("dnt")
        if mark.get("hidden"):
            flags.append("hidden")
        if support and not mark.get("dnt"):
            if not have:
                flags.append("needs_rom" if mine else "not_installed")
                if mine:
                    issues.append(f"The table needs the ROM set {mine[0]['sets'][0]}: add it with Add the ROM set below.")
            if wrong:
                flags.append("problem")
                issues.append(f"{', '.join(wrong)}: ROM files are wrong. Build the set again with Repair this table below.")
            if have and not mine:
                flags.append("needs_table")
                issues.append("You have the ROM set but no table (.vpx) for it.")
            if have and newest and newest not in have:
                flags.append("update")
                issues.append(f"VPMU supports {newest['version']}; you have {have[-1]['version']}.")
            for t in mine:
                wanted = [s for s in t["sets"] if s in names]
                if have and wanted and not any(s["set"] in wanted for s in have):
                    flags.append("problem")
                    issues.append(f"{t['name']}.vpx asks for {wanted[0]}, which you do not have.")
                elif wanted and t.get("local") is not None and not set(wanted) & set(t["local"]):
                    there = [s for s in wanted if any(h["set"] == s for h in have)]
                    if there:
                        flags.append("problem")
                        misplaced.append({"table": t["path"], "set": there[0]})
                        issues.append(f"{there[0]} is not in {t['name']}'s own pinmame\\roms, the only place VPMU looks for it.")
            for t in mine:  # without its own roms folder a table loads from the shared one only
                wanted = [s for s in t["sets"] if s in names]
                there = [s for s in wanted if any(h["set"] == s for h in have)]
                if sets and there and t.get("local") is None and not any(shared(s) for s in wanted):
                    flags.append("problem")
                    misplaced.append({"table": t["path"], "set": there[0]})
                    issues.append(f"{there[0]} is only in another table's folder. {t['name']} has no roms folder of its own, "
                                  "and the shared one does not have the set.")
            if any(t["old_script"] for t in mine):
                flags.append("old_script")
                issues.append("Works now. The table's script starts VPMU the old way, which a future VPMU version will drop. Fix script below updates it, or get a newer version of the table.")
            for t in mine:
                if t.get("fix") == "stale":
                    flags.append("problem")
                    issues.append(f"{t['name']}.vpx changed after its script was fixed, and the old script still runs instead of the new one: press Undo script fix.")
            if popper is not None and mine and not any(Path(t["path"]).name.lower() in popper for t in mine):
                flags.append("not_popper")
                issues.append("The table is not in PinUP Popper.")
            if mine and have and "problem" not in flags:
                flags.append("installed")
        for key in ("needs_nix", "needs_ini"):
            why = next((t[key] for t in mine if t.get(key)), "")
            if why and not mark.get("dnt"):
                flags.append(key)
                issues.append(why)
        own_version = have[-1]["version"] if have else ""
        if support and maker_version and newest and not mark.get("dnt") \
                and common.version_key(maker_version) > common.version_key(newest["version"]):
            flags.append("maker_newer")
        return {**entry, "mark_id": mark_id, "keys": install.keys_needed(newest["set"]) if newest else 0, "flags": sorted(set(flags)), "issues": issues, "your_version": own_version,
                "tables": [t["path"] for t in mine],
                "files": [{"path": t["path"], "nix": bool(t.get("nix")), "ini": bool(t.get("ini")),
                           "old_script": bool(t.get("old_script")), "fix": t.get("fix", "")} for t in mine], "note_text": mark.get("note", ""),
                "misplaced": misplaced, "nix": any(t.get("nix") for t in mine), "ini": any(t.get("ini") for t in mine),
                "where": sorted({sets[s["set"]]["where"] for s in have if sets.get(s["set"], {}).get("where")})}

    out = []
    for r in rows:
        row = one({k: v for k, v in r.items() if k != "mods"}, r["sets"], r["support"], r["id"], r["maker_version"])
        row["mods"] = [one({"id": c["id"], "name": c["name"], "sets": c["sets"],
                            "vpmu_version": c["sets"][-1]["version"]}, c["sets"], True, c["id"], "") for c in r["mods"]]
        out.append(row)
    return out
