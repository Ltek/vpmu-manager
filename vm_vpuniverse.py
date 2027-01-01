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
# every file tagged vpmu in VPX - Pinball Tables (category 82) on one page, newest first: no search text, only the
# tag and the category (confirmed live: 15 tables, the same set as the tag page's tables plus ones it had paged off)
SEARCH_PAGE = ("https://vpuniverse.com/search/?tags=vpmu&type=downloads_file&nodes=82"
               "&updated_after=any&sortby=newest")
PAGES = (SEARCH_PAGE, TAG_PAGE)
TABLE_CATEGORY = "files/category/82-vpx-pinball-tables/"
# bumped whenever parse_tag_page changes: a cache written by an older parser is read again, not trusted (an older
# one read the guest page as zero tables, and that empty result was kept and used on every start after it)
PARSER = 2


def parse_tag_page(page: str) -> list[dict[str, str]]:
    """``[{id, title, url, version, posted}]`` of every VPX - Pinball Tables entry on the page; others (PuP-Packs,
    ROM colour, media, ...) are left out. ``version`` is the file's own version string (free text, not always
    semver: "0.98", "1.0.0", "2.5", ...); ``posted`` is the page's own ISO timestamp for the post, which moves
    when the file is edited or a new version is uploaded, not only when it is first published -- exactly the
    signal needed to say "this changed since you last looked". The page lists only the items on it (VPUniverse
    pages its own tag listing); reading more than the first page is not done here.

    VPUniverse renders this page differently for a logged-in member (double-quoted attributes, lower-case
    ``data-linktype="link" data-searchable=""``) and a guest (single-quoted, ``data-linkType="link"
    data-searchable`` with no value) -- confirmed live: a guest fetch of the real page parsed to zero entries
    with the double-quote-only, lower-case-only patterns this used to have, even though the fetch itself
    succeeded with no error. Every pattern below accepts either quote style and either attribute case."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for block in re.split(r"""ipsStreamItem_container ipsClearfix['"]""", page)[1:]:
        if TABLE_CATEGORY not in block:
            continue
        m = re.search(r"""href=['"](https://vpuniverse\.com/files/file/(\d+)-[^'"]+)['"]\s+"""
                      r"""data-link[Tt]ype=['"]?link['"]?\s+data-searchable[^>]*>\s*([^<]+)</a>""", block)
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        v = re.search(r"""ipsType_normal['"]?>Version ([^<]+)</p>""", block)
        t = re.search(r"""<time datetime=['"]([^'"]+)['"]""", block)
        out.append({"id": m.group(2), "url": m.group(1), "title": html.unescape(m.group(3)).strip(),
                    "version": html.unescape(v.group(1)).strip() if v else "", "posted": t.group(1) if t else ""})
    return out


def read_all(fetch, stop=None) -> tuple[list[dict[str, str]], list[str]]:
    """Every table, merged by file id: ``(entries, problems)``. The search page first; the tag page only when the
    search page gave nothing (each page read costs a connection or two, and the app waits for them while it starts).
    A page that cannot be read, or is read but holds no table this parser recognises, is a problem, never a silent
    empty list. ``stop``: an Event; set (Cancel pressed), no further page is read."""
    entries: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for url in PAGES:
        if entries or (stop is not None and stop.is_set()):
            break
        try:
            page = fetch(url)
        except OSError as exc:
            problems.append(f"{url}: could not be read ({exc})")
            continue
        found = parse_tag_page(page)
        if not found:
            problems.append(f"{url}: read, but no tables were recognised in it (VPUniverse may have changed the page)")
        for e in found:
            entries.setdefault(e["id"], e)
    return sorted(entries.values(), key=lambda e: e.get("posted", ""), reverse=True), problems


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
    """Sets ``vpuniverse_url``/``vpuniverse_title``/``vpuniverse_version``/``vpuniverse_posted`` on each
    VPMU-supported row (and its mods) that one of ``entries`` names clearly; the best-scoring entry wins when
    more than one is close. Rows this does not touch keep whatever they had."""
    for r in rows:
        for x in [r, *r.get("mods", [])]:
            if not x.get("support", r.get("support")):
                continue
            scored = [(_score(e["title"], r["name"], r.get("edition", "")), e) for e in entries]
            scored = [s for s in scored if s[0] > 0]
            if scored:
                best = max(scored, key=lambda s: s[0])[1]
                x["vpuniverse_url"] = best["url"]
                x["vpuniverse_title"] = best["title"]
                x["vpuniverse_version"] = best.get("version", "")
                x["vpuniverse_posted"] = best.get("posted", "")


def self_test() -> None:
    sample = (
        'id="x"><div class="ipsStreamItem_container ipsClearfix">'
        'posted a file in  <a href="https://vpuniverse.com/files/category/82-vpx-pinball-tables/">VPX - Pinball Tables</a>'
        '<span class="ipsContained ipsType_break">'
        '<a href="https://vpuniverse.com/files/file/34157-black-knight-sword-of-rage-le-stern-2019-vr-tfc-mod-vpmu/" '
        'data-linktype="link" data-searchable=""> Black Knight Sword of Rage LE (Stern 2019) VR TFC MOD VPMU</a></span>'
        '<p class="ipsType_reset ipsType_normal">Version 0.98</p>'
        '<time datetime="2026-12-30T00:32:32Z" title="12/29/26 05:32 PM">Tuesday at 05:32 PM</time>'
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
    assert found[0]["version"] == "0.98", found
    assert found[0]["posted"] == "2026-12-30T00:32:32Z", found

    rows = [{"name": "Black Knight: Sword of Rage", "edition": "LE", "support": True, "mods": []},
            {"name": "Godzilla", "edition": "LE", "support": True, "mods": []},
            {"name": "Nightmare Before Pinball", "edition": "", "support": False, "mods": []}]
    match_rows(found, rows)
    assert rows[0].get("vpuniverse_url") == found[0]["url"], rows[0]
    assert rows[0].get("vpuniverse_version") == "0.98", rows[0]
    assert rows[0].get("vpuniverse_posted") == "2026-12-30T00:32:32Z", rows[0]
    assert "vpuniverse_url" not in rows[1], rows[1]  # no entry speaks for Godzilla: left alone
    assert "vpuniverse_url" not in rows[2], rows[2]  # not supported: never matched even if a title were close
    print("vm_vpuniverse self-test passed")


if __name__ == "__main__":
    self_test()
