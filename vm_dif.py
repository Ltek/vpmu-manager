"""Apply a table patch (``.dif``, as the VPURemix System publishes) to a ``.vpx``.

The patch is in the JojoDiff format. The original table is only read; the result is a new file. The format has no check
that the patch belongs to this table, so what comes out is checked to still be a readable table.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import BinaryIO

import vm_common as common
import vm_vpx_script as vpxs

ESC, MOD, INS, DEL, EQL, BKT = 0xA7, 0xA6, 0xA5, 0xA4, 0xA3, 0xA2
OPS = (MOD, INS, DEL, EQL, BKT)
CHUNK = 1024 * 1024
WRONG = "The patch does not fit this table: it was made for another file (usually another version of the table)."


def _number(p: bytes, i: int) -> tuple[int, int]:
    """A length as JojoDiff writes it -> (value, next position)."""
    if i >= len(p):
        raise common.Blocked("The .dif file is cut short.")
    first = p[i]
    if first < 252:
        return first + 1, i + 1
    size = {252: 1, 253: 2, 254: 4, 255: 8}[first]
    if i + 1 + size > len(p):
        raise common.Blocked("The .dif file is cut short.")
    value = int.from_bytes(p[i + 1:i + 1 + size], "big")
    return (253 + value if first == 252 else value), i + 1 + size


def _data(p: bytes, i: int, op: int, out: BinaryIO) -> tuple[int, int]:
    """Write the bytes of an insert or modify run that starts at ``i`` -> (bytes written, where the next operator is)."""
    written = 0
    while True:
        j = p.find(ESC, i)
        if j < 0:
            j = len(p)
        out.write(p[i:j])
        written += j - i
        if j >= len(p):
            return written, j
        if j + 1 >= len(p):
            raise common.Blocked("The .dif file is cut short.")
        nxt = p[j + 1]
        if nxt in OPS and nxt != op:
            return written, j
        piece = bytes((ESC,)) if nxt == ESC else bytes((ESC, nxt))  # a doubled ESC is one; else both are data
        out.write(piece)
        written += len(piece)
        i = j + 2


def patch_stream(source: BinaryIO, size: int, p: bytes, out: BinaryIO) -> None:
    at = i = 0  # position in the original, position in the patch
    while i < len(p):
        if p[i] == ESC and i + 1 < len(p) and p[i + 1] in OPS:
            op, i = p[i + 1], i + 2
        else:
            op = MOD  # data with no operator
        if op in (MOD, INS):
            written, i = _data(p, i, op, out)
            if op == MOD:
                at += written
            continue
        n, i = _number(p, i)
        if op == DEL:
            at += n
        elif op == BKT:
            at -= n
            if at < 0:
                raise common.Blocked(WRONG)
        else:
            if at + n > size:
                raise common.Blocked(WRONG)
            source.seek(at)
            left = n
            while left:
                block = source.read(min(left, CHUNK))
                if not block:
                    raise common.Blocked(WRONG)
                out.write(block)
                left -= len(block)
            at += n


def check_table(path: Path) -> None:
    """Every part of the file can be read, and it holds a table script."""
    try:
        with vpxs.CompoundFileReader(path) as c:
            entries = c.listdir()
            for entry in entries:
                if len(c.read_stream(entry)) != c.get_size(entry):
                    raise ValueError("a part is shorter than it should be")
        if not any(e[-1] == "GameData" for e in entries) or not vpxs.read_script(path):
            raise ValueError("no table script")
    except Exception as exc:  # noqa: BLE001 - any damage means the same to the user
        raise common.Blocked(f"{WRONG} The result is not a readable table ({exc}).") from exc


def patched(table: Path, dif: Path, folder: Path, name: str) -> Path:
    """``table`` with ``dif`` applied, as ``name`` in a working folder under ``folder``; made once per pair of files."""
    marks = [f"{p}|{p.stat().st_size}|{p.stat().st_mtime_ns}" for p in (table, dif)]
    done = folder / ("patch-" + hashlib.sha1("|".join(marks).encode()).hexdigest()[:16]) / name
    if done.is_file():
        return done
    if shutil.disk_usage(folder.parent if folder.parent.exists() else done.anchor).free < table.stat().st_size * 2 + dif.stat().st_size:
        raise common.Blocked("There is not enough free space to patch the table.")
    done.parent.mkdir(parents=True, exist_ok=True)
    part = done.with_name(done.name + ".part")
    try:
        with open(table, "rb") as src, open(part, "wb") as out:
            patch_stream(src, table.stat().st_size, dif.read_bytes(), out)
        check_table(part)
        os.replace(part, done)
    finally:
        part.unlink(missing_ok=True)
    return done
