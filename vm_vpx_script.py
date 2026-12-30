"""Read a .vpx table's script.

``CompoundFileReader`` is from sharkusk/vpx109-migrator (MIT, (c) 2026 Marcus Kellerman), by way of
Ltek/vpx-migration-wizard.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import BinaryIO, Sequence


class CompoundFileReader:
    """Minimal zero-dependency MS-CFB v3/v4 (OLE Compound File) reader.

    Reads streams from ``.vpx`` tables (both v3 512-byte and v4 4096-byte
    sectors, including DIFAT chains for 100+ MB tables) and ``VPReg.stg``
    without external packages. Only seeks to the sectors of requested streams.
    """

    MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    FREESECT = 0xFFFFFFFF
    ENDOFCHAIN = 0xFFFFFFFE
    NOSTREAM = 0xFFFFFFFF

    def __init__(self, path: Path) -> None:
        self._fp: BinaryIO = path.open("rb")
        try:
            header = self._fp.read(512)
            if len(header) < 512 or header[:8] != self.MAGIC:
                raise ValueError("not an OLE compound file")
            self.major_version = struct.unpack_from("<H", header, 26)[0]
            sector_shift = struct.unpack_from("<H", header, 30)[0]
            mini_shift = struct.unpack_from("<H", header, 32)[0]
            if sector_shift not in (9, 12) or mini_shift != 6:
                raise ValueError(f"unsupported CFB sector shift {sector_shift}/{mini_shift}")
            self.sector_size = 1 << sector_shift
            self.mini_sector_size = 1 << mini_shift
            self.first_dir_sector = struct.unpack_from("<I", header, 48)[0]
            self.mini_cutoff = struct.unpack_from("<I", header, 56)[0]
            self.first_minifat_sector = struct.unpack_from("<I", header, 60)[0]
            self.first_difat_sector = struct.unpack_from("<I", header, 68)[0]
            self.difat_count = struct.unpack_from("<I", header, 72)[0]

            # Build DIFAT -> FAT sector ID list
            fat_sector_ids = [
                sid
                for sid in struct.unpack_from("<109I", header, 76)
                if sid < 0xFFFFFFFA
            ]
            difat_sec = self.first_difat_sector
            seen_difat: set[int] = set()
            entries_per_difat = (self.sector_size // 4) - 1
            while difat_sec < 0xFFFFFFFA and difat_sec not in seen_difat and len(seen_difat) <= self.difat_count + 16:
                seen_difat.add(difat_sec)
                raw = self._read_sector(difat_sec)
                vals = struct.unpack_from(f"<{entries_per_difat + 1}I", raw, 0)
                fat_sector_ids.extend(sid for sid in vals[:-1] if sid < 0xFFFFFFFA)
                difat_sec = vals[-1]

            # Load FAT
            per_fat = self.sector_size // 4
            self._fat: list[int] = []
            for fsid in fat_sector_ids:
                raw = self._read_sector(fsid)
                self._fat.extend(struct.unpack_from(f"<{per_fat}I", raw, 0))

            # Load Directory entries
            dir_bytes = self._read_regular_chain(self.first_dir_sector)
            self._dir_entries: list[tuple[str, int, int, int, int, int, int]] = []
            for off in range(0, len(dir_bytes), 128):
                chunk = dir_bytes[off : off + 128]
                if len(chunk) < 128:
                    break
                name_len = struct.unpack_from("<H", chunk, 64)[0]
                obj_type = chunk[66]
                left_id, right_id, child_id = struct.unpack_from("<3I", chunk, 68)
                start_sec = struct.unpack_from("<I", chunk, 116)[0]
                if self.major_version >= 4:
                    size = struct.unpack_from("<Q", chunk, 120)[0]
                else:
                    size = struct.unpack_from("<I", chunk, 120)[0]
                if 2 <= name_len <= 64:
                    raw_name = chunk[: name_len - 2]
                    name = raw_name.decode("utf-16-le", errors="replace")
                else:
                    name = ""
                self._dir_entries.append((name, obj_type, left_id, right_id, child_id, start_sec, size))

            if not self._dir_entries or self._dir_entries[0][1] != 5:
                raise ValueError("missing CFB root entry")
            self._root_start = self._dir_entries[0][5]
            self._root_size = self._dir_entries[0][6]
            self._minifat: list[int] | None = None
            self._ministream: bytes | None = None

            # Walk directory tree into {path_tuple: (start_sector, size)}
            self._streams: dict[tuple[str, ...], tuple[int, int]] = {}
            self._walk_dir(self._dir_entries[0][4], (), set())
        except BaseException:
            self._fp.close()
            raise

    def __enter__(self) -> "CompoundFileReader":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._fp.close()

    def _read_sector(self, sector_id: int) -> bytes:
        self._fp.seek((sector_id + 1) * self.sector_size)
        return self._fp.read(self.sector_size)

    def _read_regular_chain(self, start_sector: int, max_bytes: int | None = None) -> bytes:
        if start_sector >= 0xFFFFFFFA:
            return b""
        chunks: list[bytes] = []
        total = 0
        sec = start_sector
        seen: set[int] = set()
        fat_len = len(self._fat)
        while sec < 0xFFFFFFFA and sec < fat_len and sec not in seen:
            seen.add(sec)
            data = self._read_sector(sec)
            chunks.append(data)
            total += len(data)
            if max_bytes is not None and total >= max_bytes:
                break
            sec = self._fat[sec]
        joined = b"".join(chunks)
        return joined[:max_bytes] if max_bytes is not None else joined

    def _ensure_mini(self) -> None:
        if self._minifat is not None:
            return
        if self.first_minifat_sector >= 0xFFFFFFFA or self._root_start >= 0xFFFFFFFA:
            self._minifat = []
            self._ministream = b""
            return
        mf_bytes = self._read_regular_chain(self.first_minifat_sector)
        count = len(mf_bytes) // 4
        self._minifat = list(struct.unpack_from(f"<{count}I", mf_bytes, 0))
        self._ministream = self._read_regular_chain(self._root_start, self._root_size)

    def _walk_dir(self, entry_id: int, prefix: tuple[str, ...], visited: set[int]) -> None:
        if entry_id == self.NOSTREAM or entry_id >= len(self._dir_entries) or entry_id in visited:
            return
        visited.add(entry_id)
        name, obj_type, left_id, right_id, child_id, start_sec, size = self._dir_entries[entry_id]
        self._walk_dir(left_id, prefix, visited)
        if obj_type == 1:  # storage
            self._walk_dir(child_id, prefix + (name,), set())
        elif obj_type == 2:  # stream
            self._streams[prefix + (name,)] = (start_sec, size)
        self._walk_dir(right_id, prefix, visited)

    def listdir(self) -> list[list[str]]:
        return [list(key) for key in self._streams]

    def get_size(self, entry: Sequence[str]) -> int:
        return self._streams[tuple(entry)][1]

    def read_stream(self, entry: Sequence[str]) -> bytes:
        start_sec, size = self._streams[tuple(entry)]
        if size == 0 or start_sec >= 0xFFFFFFFA:
            return b""
        if size < self.mini_cutoff:
            self._ensure_mini()
            assert self._minifat is not None and self._ministream is not None
            chunks: list[bytes] = []
            total = 0
            sec = start_sec
            seen: set[int] = set()
            msize = self.mini_sector_size
            mf_len = len(self._minifat)
            while sec < 0xFFFFFFFA and sec < mf_len and sec not in seen and total < size:
                seen.add(sec)
                off = sec * msize
                chunks.append(self._ministream[off : off + msize])
                total += msize
                sec = self._minifat[sec]
            return b"".join(chunks)[:size]
        return self._read_regular_chain(start_sec, size)


def script_from_gamedata(data: bytes) -> str:
    return script_bytes(data).decode("utf-8", errors="replace")


def script_bytes(data: bytes) -> bytes:
    """The CODE record of the GameData stream: BIFF records of <int32 length><4-byte tag><data>."""
    pos = 0
    while pos + 8 <= len(data):
        length = struct.unpack_from("<i", data, pos)[0]
        tag = data[pos + 4: pos + 8]
        if length < 4:
            break
        if tag == b"CODE":
            n = struct.unpack_from("<i", data, pos + 8)[0]
            return data[pos + 12: pos + 12 + max(n, 0)]
        pos += 4 + length
    return b""


def read_script(vpx: Path) -> str:
    """The table's script: the .vbs beside it (VPX runs that one), else the one inside the .vpx."""
    side = vpx.with_suffix(".vbs")
    if side.is_file():
        return side.read_text(encoding="utf-8", errors="replace")
    with CompoundFileReader(vpx) as c:
        for entry in c.listdir():
            if entry[-1] == "GameData":
                return script_from_gamedata(c.read_stream(entry))
    return ""


def _code(script: str) -> str:
    """The script without its comments."""
    return "\n".join(line.split("'", 1)[0] if line.count('"') % 2 == 0 else line
                     for line in script.splitlines() if not line.lstrip().startswith("'"))


def game_names(script: str) -> list[str]:
    """Every ROM set name the script gives, supported or not."""
    found = re.findall(r'(?i)\b(?:cGameName|GameName)\s*=\s*"([^"\r\n]+)"', _code(script))
    return list(dict.fromkeys(found))


def aliases(*folders: Path | None) -> dict[str, str]:
    """``{table's name: set}`` from the ``alias.txt`` beside these table folders, as VPMU reads it."""
    out: dict[str, str] = {}
    for folder in folders:
        for f in (folder / "pinmame" / "alias.txt", folder / "alias.txt") if folder else ():
            try:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                parts = re.split(r"[ ,#;']+", line.strip())
                if len(parts) > 1 and parts[0] and not line.startswith("#"):
                    out.setdefault(parts[0].lower(), parts[1].lower())
    return out


def analyse(script: str, known_sets: set[str], alias: dict[str, str] | None = None) -> dict[str, object]:
    """Which of VPMU's sets the table names, and whether it still loads the old system script itself."""
    code = _code(script)
    names = game_names(script)
    named = [(alias or {}).get(n.lower(), n.lower()) for n in names]
    sets = list(dict.fromkeys(n for n in named if n in known_sets))
    if not sets:  # some tables keep the set under another variable, and use cGameName for the backglass or PuP pack
        literals = (n.lower() for n in re.findall(r'"([A-Za-z0-9_]+)"', code))
        sets = list(dict.fromkeys(n for n in literals if n in known_sets))
    old = bool(re.search(r'(?i)LoadVPMALT\s+[^\r\n]*"(?:spike2|cgc)\.vbs"', code))
    return {"sets": sets, "old_script": old and bool(sets)}
