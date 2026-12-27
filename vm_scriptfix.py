"""Fix a table that loads VPMU's system script itself (the older start of a table's script).

The .vpx is never changed: the fixed script goes into ``<table>.vbs`` beside it, which VPX runs instead. Undo removes
that file (or puts back the one that was there).
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

import vm_common as common
import vm_layouts as layouts
import vm_vpx_script as vpxs

RECORD = "scriptfix.json"
NEW = 'Set Controller = CreateObject("VPMU.Controller") : Controller.GameName = cGameName'
# a whole line that only loads the system script (a comment may follow)
OLD = re.compile(r'(?im)^([ \t]*)LoadVPMALT[ \t]+[^,:\r\n]*,[ \t]*"(?:spike2|cgc)\.vbs"[ \t]*(?:,[ \t]*[\w.]+[ \t]*)?(\'[^\r\n]*)?(?=\r?$)')
ANY = re.compile(r"(?i)\bLoadVPM(?:ALT)?[ \t]+[^\r\n]*\"")
BY_HAND = " This table's script is not the simple case, so it was left alone: wait for a newer table, or edit it by hand."


def fix_text(script: str) -> str:
    """The script with the one old line replaced; Blocked when it is not the plain case."""
    code = "\n".join(x for x in script.splitlines() if not x.lstrip().startswith("'"))
    found = list(OLD.finditer(script))
    if len(found) != 1 or len(ANY.findall(code)) != 1:
        raise common.Blocked("The line that loads the system script was not found on its own." + BY_HAND)
    m = found[0]
    before = "\n".join(x.split("'", 1)[0] for x in script[:m.start()].splitlines())
    if "controller.vbs" not in script[:m.start()].lower() or not re.search(r'(?i)\bcGameName[ \t]*=[ \t]*"', before):
        raise common.Blocked("The script does not load controller.vbs and name its game before that line." + BY_HAND)
    comment = f"   {m.group(2)}" if m.group(2) else ""
    return script[:m.start()] + m.group(1) + NEW + comment + script[m.end():]


def _source(table: Path) -> bytes:
    """The script VPX runs now, byte for byte."""
    side = table.with_suffix(".vbs")
    if side.is_file():
        return side.read_bytes()
    with vpxs.CompoundFileReader(table) as c:
        for entry in c.listdir():
            if entry[-1] == "GameData":
                return vpxs.script_bytes(c.read_stream(entry))
    return b""


def _sig(table: Path) -> str:
    st = table.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def _sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def status(table: str | Path) -> str:
    """"" (not fixed here), "fixed", or "stale" (the .vpx changed since, and the old fix still overrides it)."""
    entry = common.load_json(RECORD, {}).get(os.path.normcase(str(table)))
    path = Path(table)
    if not entry or not path.with_suffix(".vbs").is_file():
        return ""
    try:
        return "fixed" if entry["sig"] == _sig(path) else "stale"
    except OSError:
        return ""


def apply(table: str | Path) -> str:
    path = Path(table)
    # latin-1 maps every byte to itself, so nothing else in the script changes
    fixed = fix_text(_source(path).decode("latin-1")).encode("latin-1")
    saved = _write(path, fixed)
    side = path.with_suffix(".vbs")
    return f"{path.stem}: wrote the fixed script to {side.name}" + (f" (the old one is {saved})" if saved else "")


def point_at(table: str | Path, old: str, new: str) -> str:
    """Make the table's script name another ROM set, in a .vbs beside it."""
    path = Path(table)
    text = _source(path).decode("latin-1")
    name = re.compile(r'(?i)(\b(?:cGameName|GameName)[ \t]*=[ \t]*")' + re.escape(old) + '(")')
    lines = text.split("\n")
    changed = 0
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("'"):
            lines[i], n = name.subn(lambda m: m.group(1) + new + m.group(2), line)
            changed += n
    if not changed:
        raise common.Blocked(f'No line naming "{old}" was found in the script.')
    _write(path, "\n".join(lines).encode("latin-1"))
    return f"the table's script now uses {new} instead of {old} (Undo script fix takes it back)"


def _write(path: Path, data: bytes) -> str:
    """Write the .vbs and remember how to undo it; a second change keeps the first one's way back."""
    side = path.with_suffix(".vbs")
    record = common.load_json(RECORD, {})
    key = os.path.normcase(str(path))
    before = record.get(key)
    if before and side.is_file() and _sha(side) == before["sha"]:
        created, saved = before["created"], before["backup"]
    else:
        created = not side.is_file()
        saved = "" if created else layouts.backup(side)
    side.write_bytes(data)
    record[key] = {"created": created, "backup": saved, "sig": _sig(path), "sha": _sha(side)}
    common.save_json(RECORD, record)
    return saved


def undo(table: str | Path) -> str:
    path = Path(table)
    record = common.load_json(RECORD, {})
    entry = record.pop(os.path.normcase(str(path)), None)
    if not entry:
        raise common.Blocked("This app did not fix that table's script.")
    side = path.with_suffix(".vbs")
    said = []
    if side.is_file() and _sha(side) != entry["sha"]:  # edited since: keep a copy
        said.append(f"your changes to {side.name} are saved as {layouts.backup(side)}")
    if entry["created"]:
        side.unlink(missing_ok=True)
        said.insert(0, f"removed {side.name}")
    else:
        shutil.copy2(side.with_name(entry["backup"]), side)
        said.insert(0, f"put back the earlier {side.name}")
    common.save_json(RECORD, record)
    return f"{path.stem}: " + "; ".join(said)
