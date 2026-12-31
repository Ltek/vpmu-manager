"""The list of tables: what VPMU supports (from its release's README) merged with what the makers publish.

One row per game and edition (Pro, LE, ... are separate tables). A MOD of the same game is a child of that row;
a MOD with a name of its own (Beastie Boys) is its own row.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any

EDITIONS = (  # as written -> as shown; longest first
    ("home edition plus", "Home Edition Plus"), ("home edition", "Home Edition"), ("limited edition", "LE"),
    ("30th le", "30th LE"), ("blood red kiss", "Blood Red Kiss"), ("premium", "Premium"), ("platinum", "Platinum"),
    ("diamond", "Diamond"), ("gold", "Gold"), ("pro", "Pro"), ("sle", "SLE"), ("le", "LE"), ("se", "SE"), ("40th", "40th"),
)
# The SPIKE 1 sets VPMU's app builds (src/vpmu-app/rombuild/sets_data.cpp). PinMAME plays these games, not VPMU.
SPIKE1 = [{"maker": "Stern SPIKE 1", "set": s, "title": f"{n} ({e + ' ' if e else ''}{v})"} for s, n, e, v in (
    ("gbust_117h", "Ghostbusters", "Limited Edition", "1.17.0"), ("gbust_117", "Ghostbusters", "Pro", "1.17.0"),
    ("got_137h", "Game of Thrones", "Limited Edition", "1.37.0"), ("got_137", "Game of Thrones", "Pro", "1.37.0"),
    ("kiss15_141h", "KISS", "Limited Edition", "1.41.0"), ("kiss15_141", "KISS", "Pro", "1.41.0"),
    ("wwe_135h", "WWE WrestleMania", "Limited Edition", "1.35.0"), ("wwe_135", "WWE WrestleMania", "Pro", "1.35.0"),
    ("wnbjm_155", "Whoa Nellie! Big Juicy Melons", "", "1.55.0"), ("primus_103", "Primus", "", "1.03.0"),
    ("primus_104", "Primus", "", "1.04.0"), ("pabst_101", "Pabst Can Crusher", "", "1.01.0"),
    ("pabst_102", "Pabst Can Crusher", "", "1.02.0"), ("heavym20_102", "Heavy Metal", "", "1.02.0"),
    ("supreme_101", "Supreme", "", "1.01.0"), ("smancp_101", "Spider-Man CP", "", "1.01"),
    ("tfcp_1018", "Transformers The Pin", "", "1.0.18"), ("avscp_103", "Avengers The Pin", "", "1.0.3"))]

ALIASES = {  # a maker's name -> VPMU's name
    "whoa nellie": "Whoa Nellie! Big Juicy Melons",
    "wwe": "WWE WrestleMania",
    "iron maiden": "Iron Maiden: Legacy of the Beast",
    "james bond": "James Bond 007",
    "james bond 60th": "James Bond 007 60th Anniversary",
    "dungeons dragons tyrants eye": "Dungeons & Dragons",
    "batman 66": "Batman 66",
}


def key(name: str) -> str:
    """A name as it is compared: letters and digits, without "the"."""
    words = re.sub(r"['\u2019]", "", name.lower().replace("\u2019", "'"))
    words = re.sub(r"[^a-z0-9]+", " ", words).split()
    return " ".join(w for w in words if w != "the")


def split_title(title: str) -> tuple[str, str, str, str]:
    """VPMU's "Name (Limited Edition 1.17.0)" -> (name, edition, version, mod)."""
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", title)
    if not m:
        return title.strip(), "", "", ""
    name, inside = m.group(1), m.group(2)
    mod = ""
    mm = re.search(r",\s*(unofficial[^,]*MOD)\s*$", inside)
    if mm:
        mod, inside = mm.group(1), inside[: mm.start()]
    edition = next((shown for written, shown in EDITIONS
                    if re.search(rf"\b{written}\b", inside.lower())), "")
    versions = re.findall(r"v?(\d+(?:\.\d+)+[A-Z]?)", inside)
    if "unofficial MOD" in inside:  # a MOD with its own name: "(Iron Maiden: ... LE 1.16.0 unofficial MOD)"
        mod_note = "unofficial MOD of " + re.sub(r"\s*(Limited Edition|Pro)?\s*\d+\.\d+.*$", "", inside)
        return name.strip(), edition, versions[-1] if versions else "", "own:" + mod_note
    return name.strip(), edition, versions[-1] if versions else "", mod


def parse_supported(markdown: str) -> list[dict[str, Any]]:
    """The "Supported machines" tables of VPMU's README -> [{maker, title, set}]."""
    out: list[dict[str, Any]] = []
    maker = ""
    inside = False
    for line in markdown.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Supported machines"
        elif inside and line.startswith("### "):
            maker = line[4:].strip()
        elif inside:
            m = re.match(r"^\|\s*(.+?)\s*\|\s*`([a-z0-9_]+)`\s*\|\s*$", line)
            if m:
                out.append({"maker": maker, "title": m.group(1), "set": m.group(2)})
    return out


def _row_id(name: str, edition: str) -> str:
    return key(name) + ("|" + edition.lower() if edition else "")


def vpuniverse_query_word(name: str) -> str:
    """The word of a game's name most likely to find it on VPUniverse: the search there does not match a query of
    several words against a title reliably (confirmed: "Galactic Tank Force" finds nothing, "Galactic" finds the
    table), so one word is used, the longest (ties go to the first): a short, common word like "Hot" finds the
    table too but mixed in with unrelated hits, more than a longer, more particular one like "Wheels" does."""
    words = [w for w in re.findall(r"[A-Za-z0-9']+", name) if len(w) > 2]
    if not words:
        return name.strip()
    return max(words, key=len)


def vpuniverse_search_url(name: str) -> str:
    """A search for a VPMU-tagged VPX table on VPUniverse: scoped by category (Visual Pinball, node 82, from
    VPMU's own repository) and the ``vpmu`` tag, matching both the query word and the tag (confirmed against the
    live site). Not a guaranteed find: VPUniverse's own title for a game does not always spell it the way VPMU
    does, and the single-word query can bring in an unrelated result or two."""
    q = urllib.parse.quote_plus(vpuniverse_query_word(name))
    return (f"https://vpuniverse.com/search/?q={q}&type=downloads_file&downloads_file_node=82&tags=vpmu"
            "&eitherTermsOrTags=and&updated_after=any&sortby=relevancy")


def build(supported: list[dict[str, Any]], makers: list[dict[str, Any]],
          pages: dict[str, str] | None = None, unread: list[str] = ()) -> list[dict[str, Any]]:
    """Rows for the Tables tab. ``makers``: [{maker, name, edition, version, url, page}] from vm_makers. ``unread``:
    maker names whose page could not be read just now, so a row with no download can say that, not just "none"."""
    rows: dict[str, dict[str, Any]] = {}
    unread_set = set(unread)

    def new_row(rid: str, maker: str, name: str, edition: str, support: bool) -> dict[str, Any]:
        return rows.setdefault(rid, {"id": rid, "maker": maker, "name": name, "edition": edition, "support": support,
                                     "sets": [], "mods": [], "maker_version": "", "url": "", "page": "", "note": "",
                                     "page_unread": maker in unread_set})

    for s in supported:
        name, edition, version, mod = split_title(s["title"])
        row = new_row(_row_id(name, edition), s["maker"], name, edition, True)
        entry = {"set": s["set"], "version": version}
        if mod.startswith("own:"):
            row["note"] = mod[4:]
            row["sets"].append(entry)
        elif mod:
            child = next((c for c in row["mods"] if c["name"] == mod), None)
            if child is None:
                child = {"id": row["id"] + "|" + key(mod), "name": mod, "sets": []}
                row["mods"].append(child)
            child["sets"].append(entry)
        else:
            row["sets"].append(entry)

    for m in makers:
        name = ALIASES.get(key(m["name"]), m["name"])
        edition = m.get("edition", "")
        rid = _row_id(name, edition)
        if rid not in rows:
            same = [r for r in rows.values() if key(r["name"]) == key(name) and r["support"]]
            if len(same) == 1 and not same[0]["edition"]:  # VPMU has one row without editions (The Beatles)
                rid = same[0]["id"]
            elif same and not edition:
                for r in same:  # the maker has one code for all of VPMU's editions of the game
                    _take(r, m)
                continue
        if rid not in rows:
            new_row(rid, m["maker"], name, edition, False)
        _take(rows[rid], m)
    for r in rows.values():
        le = rows.get(_row_id(r["name"], "LE"))
        if r["edition"] == "Premium" and le and le["support"] and r["url"] and r["url"] == le["url"]:
            r["note"] = f"Same software as {le['name']} LE"
        r["page"] = r["page"] or (pages or {}).get(r["maker"], "")
        r["vpuniverse_search"] = vpuniverse_search_url(r["name"]) if r["support"] else ""
        # a maker's "1.0.0" is VPMU's "1.0": spelled VPMU's way, so the download is offered for that set
        same = [s["version"] for s in r["sets"] if r["maker_version"] and _same(s["version"], r["maker_version"])]
        if same:
            r["maker_version"] = same[0]
        r["sets"].sort(key=lambda s: _vkey(s["version"]))
        r["vpmu_version"] = r["sets"][-1]["version"] if r["sets"] else ""
    return sorted(rows.values(), key=lambda r: (key(r["name"]), r["edition"]))


def _vkey(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", v or "")) or (0,)


def _same(a: str, b: str) -> bool:
    """The same version but for trailing ".0"s."""
    x, y = list(_vkey(a)), list(_vkey(b))
    for v in (x, y):
        while len(v) > 1 and not v[-1]:
            v.pop()
    return x == y


def _take(row: dict[str, Any], m: dict[str, Any]) -> None:
    if _vkey(m.get("version", "")) >= _vkey(row["maker_version"]):
        row["maker_version"] = m.get("version", "") or row["maker_version"]
        row["url"] = m.get("url", "") or row["url"]
        row["page"] = m.get("page", "") or row["page"]
