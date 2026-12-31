"""VPUniverse's own "vpmu" tag: real table files, with their own titles, matched to VPMU's games -- not a text
search, which does not reliably find a game by its name (confirmed: "Galactic Tank Force" finds nothing there,
"Galactic" alone does, and a short, common word like "Knight" or "Nightmare" finds an unrelated table too).

Reading the tag page itself (no search, no query text) gives every VPMU-tagged item with its real title and a
direct link; filtering to the VPX - Pinball Tables category (82) keeps only the tables. Matching that title to a
VPMU game reuses the same word-overlap scoring vm_lookin.py already uses for a downloaded file's own name.
"""

from __future__ import annotations

import html
import re
from typing import Any

import vm_catalog as catalog

TAG_PAGE = "https://vpuniverse.com/tags/vpmu/"
TABLE_CATEGORY = "files/category/82-vpx-pinball-tables/"


def parse_tag_page(page: str) -> list[dict[str, str]]:
    """``[{id, title, url}]`` of every VPX - Pinball Tables entry on the page; others (PuP-Packs, ROM colour,
    media, ...) are left out. The page lists only the items on it (VPUniverse pages its own tag listing); reading
    more than the first page is not done here."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for block in re.split(r'ipsStreamItem_container ipsClearfix"', page)[1:]:
        if TABLE_CATEGORY not in block:
            continue
        m = re.search(r'href="(https://vpuniverse\.com/files/file/(\d+)-[^"]+)"\s+data-linktype="link"'
                      r'\s+data-searchable="">\s*([^<]+)</a>', block)
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        out.append({"id": m.group(2), "url": m.group(1), "title": html.unescape(m.group(3)).strip()})
    return out


def _score(title: str, name: str, edition: str) -> int:
    """How much a VPUniverse file's own title speaks for this game: 0 when it does not name it. Whole words first
    (a per-word substring check, as vm_lookin._score does for a downloaded file's squashed-together name, wrongly
    matches Evil Dead to someone else's Deadpool: "dead" is inside "deadpool"); a title that runs the game's own
    name together as one word without a space ("HotWheels" for "Hot Wheels") is still caught, by squashing the
    whole game name the same way and checking that, not each word on its own, against the squashed title."""
    key_name = catalog.key(name)
    words = [w for w in key_name.split() if len(w) > 2] or key_name.split()
    if not words:
        return 0
    title_words = set(catalog.key(title).split())
    hits = sum(w in title_words for w in words)
    if hits * 2 >= len(words):
        score = 10 * hits
        if edition and edition.lower() in title_words:
            score += 5
        return score
    squashed_name, squashed_title = key_name.replace(" ", ""), catalog.key(title).replace(" ", "")
    if len(squashed_name) > 4 and squashed_name in squashed_title:
        return 10
    return 0


def match_rows(entries: list[dict[str, str]], rows: list[dict[str, Any]]) -> None:
    """Sets ``vpuniverse_url`` on each VPMU-supported row (and its mods) that one of ``entries`` names clearly;
    the best-scoring entry wins when more than one is close. Rows this does not touch keep whatever they had."""
    for r in rows:
        for x in [r, *r.get("mods", [])]:
            if not x.get("support", r.get("support")):
                continue
            scored = [(_score(e["title"], r["name"], r.get("edition", "")), e) for e in entries]
            scored = [s for s in scored if s[0] > 0]
            if scored:
                best = max(scored, key=lambda s: s[0])
                x["vpuniverse_url"] = best[1]["url"]
                x["vpuniverse_title"] = best[1]["title"]


def self_test() -> None:
    sample = (
        'id="x"><div class="ipsStreamItem_container ipsClearfix">'
        'posted a file in  <a href="https://vpuniverse.com/files/category/82-vpx-pinball-tables/">VPX - Pinball Tables</a>'
        '<span class="ipsContained ipsType_break">'
        '<a href="https://vpuniverse.com/files/file/34157-black-knight-sword-of-rage-le-stern-2019-vr-tfc-mod-vpmu/" '
        'data-linktype="link" data-searchable=""> Black Knight Sword of Rage LE (Stern 2019) VR TFC MOD VPMU</a></span>'
        '<div class="ipsStreamItem_container ipsClearfix">'  # a non-table item: no category 82 link: skipped
        'posted a file in  <a href="https://vpuniverse.com/files/category/120-pup-packs/">PuP-Packs</a>'
        '<span class="ipsContained ipsType_break">'
        '<a href="https://vpuniverse.com/files/file/1-some-pup-pack/" data-linktype="link" data-searchable="">'
        'Some PuP-Pack</a></span>'
    )
    found = parse_tag_page(sample)
    assert len(found) == 1 and found[0]["id"] == "34157", found
    assert found[0]["title"] == "Black Knight Sword of Rage LE (Stern 2019) VR TFC MOD VPMU", found
    assert found[0]["url"].startswith("https://vpuniverse.com/files/file/34157-"), found

    rows = [{"name": "Black Knight: Sword of Rage", "edition": "LE", "support": True, "mods": []},
            {"name": "Godzilla", "edition": "LE", "support": True, "mods": []},
            {"name": "Nightmare Before Pinball", "edition": "", "support": False, "mods": []}]
    match_rows(found, rows)
    assert rows[0].get("vpuniverse_url") == found[0]["url"], rows[0]
    assert "vpuniverse_url" not in rows[1], rows[1]  # no entry speaks for Godzilla: left alone
    assert "vpuniverse_url" not in rows[2], rows[2]  # not supported: never matched even if a title were close
    print("vm_vpuniverse self-test passed")


if __name__ == "__main__":
    self_test()
