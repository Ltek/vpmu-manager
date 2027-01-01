"""VPUniverse's own "vpmu" tag: real table files, with their own titles, matched to VPMU's games -- not a text
search, which does not reliably find a game by its name (confirmed: "Galactic Tank Force" finds nothing there,
"Galactic" alone does, and a short, common word like "Knight" or "Nightmare" finds an unrelated table too).

Reading the tag page itself (no search, no query text) gives every VPMU-tagged item with its real title and a
direct link; filtering to the VPX - Pinball Tables category (82) keeps only the tables. Matching that title to a
VPMU game reuses the same word-overlap scoring vm_lookin.py already uses for a downloaded file's own name.
"""

from __future__ import annotations

import email.utils
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import vm_catalog as catalog
import vm_common as common

TAG_PAGE = "https://vpuniverse.com/tags/vpmu/"
# every file tagged vpmu in VPX - Pinball Tables (category 82) on one page, newest first: no search text, only the
# tag and the category (confirmed live: 15 tables, the same set as the tag page's tables plus ones it had paged off)
SEARCH_PAGE = ("https://vpuniverse.com/search/?tags=vpmu&type=downloads_file&nodes=82"
               "&updated_after=any&sortby=newest")
PAGES = (SEARCH_PAGE, TAG_PAGE)
# VPUniverse's own RSS feed for Visual Pinball: the 25 newest files, with title, link, description and date. The
# one source here that Cloudflare lets a program read on every computer tried (the user's cabinet is given a
# challenge, HTTP 403, for both pages above, and 200 for this feed); no version number and no tags, so a file
# counts when its title or description names VPMU
RSS = "https://vpuniverse.com/rss/2-vpuniverse-visual-pinball.xml/"
# the Virtual Pinball Spreadsheet database: what VPin Studio's update notices come from (VPS.java), kept by the
# community on GitHub (no Cloudflare), with each table file's game, edition, version and VPUniverse link. It can
# trail VPUniverse (Elvira LE: 1.3 there, 1.4 on VPUniverse), and its updatedAt is when the entry was edited, not
# when the file was posted, so a higher version elsewhere always wins over its date (see newer())
VPS = "https://virtualpinballspreadsheet.github.io/vps-db/db/vpsdb.json"
# where each entry came from, as the page says it; the better source wins a tie
SOURCES = {"page": "VPUniverse's page", "import": "the page you imported", "vps": "the Virtual Pinball Spreadsheet",
           "rss": "VPUniverse's feed", "bundled": "the list bundled with this release"}
_RANK = ["rss", "vps", "bundled", "import", "page"]
# every table the pages above list, as read when this release was made: what a computer that is refused the
# pages starts from (the feed only has the newest files). Made by tools/refresh-vpuniverse.py
BUNDLED = Path(__file__).resolve().parent / "snapshot" / "vpuniverse.json"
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


def parse_rss(xml: str) -> list[dict[str, str]]:
    """``[{id, url, title, version, posted}]`` of the feed's files that name VPMU in their title or description;
    ``version`` is always "" (the feed has none), ``posted`` is the feed's date as the pages write it (the two were
    compared for the 9 files in both: equal to the second)."""
    out = []
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return []
    for item in root.iter("item"):
        link, title = item.findtext("link") or "", (item.findtext("title") or "").strip()
        m = re.match(r"https://vpuniverse\.com/files/file/(\d+)-", link)
        if not m or "vpmu" not in (title + " " + (item.findtext("description") or "")).lower():
            continue
        try:
            posted = email.utils.parsedate_to_datetime(item.findtext("pubDate") or "").strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            posted = ""
        out.append({"id": m.group(1), "url": link, "title": html.unescape(title), "version": "", "posted": posted, "source": "rss"})
    return out


def parse_vps(text: str) -> list[dict[str, str]]:
    """The VPS database's VPX table files on VPUniverse that are VPMU ones ("VPMU" in their link, comment or
    features): ``[{id, url, title, version, posted, source}]``. ``posted`` is the entry's updatedAt."""
    try:
        games = json.loads(text)
    except ValueError:
        return []
    out = []
    for g in games if isinstance(games, list) else []:
        for t in g.get("tableFiles") or []:
            if (t.get("tableFormat") or "VPX") != "VPX":
                continue
            urls = [u.get("url", "") for u in t.get("urls") or [] if isinstance(u, dict)]
            url = next((u for u in urls if re.match(r"https://vpuniverse\.com/files/file/\d+-", u)), "")
            text_of = " ".join([url, t.get("comment") or "", *(t.get("features") or [])]).lower()
            if not url or "vpmu" not in text_of:
                continue
            edition = t.get("edition") or ""
            edition = "LE" if edition.lower().startswith("limited") else edition
            made = " ".join(str(x) for x in (g.get("manufacturer"), g.get("year")) if x)
            try:
                posted = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(t.get("updatedAt") or t.get("createdAt")) / 1000))
            except (TypeError, ValueError):
                posted = ""
            out.append({"id": re.search(r"/file/(\d+)-", url).group(1), "url": url, "source": "vps", "edition": edition,
                        "title": f"{g.get('name', '')} {edition}".strip() + (f" ({made})" if made else ""),
                        "version": str(t.get("version") or ""), "posted": posted})
    return out


def page_sets(page: str, known: set[str]) -> list[str]:
    """The ROM sets a table file's own VPUniverse page names in its "About This File" text, of those VPMU knows
    (King Kong's: "running the kkong_101h game code", VPMU's LE 1.01.0 set). The surest match there is: better
    than its title, which may say "Premium" for Premium/LE software."""
    text = re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S))
    i = text.find("About This File")
    about = html.unescape(text[i:i + 20000]) if i >= 0 else ""
    return sorted({w.lower() for w in re.findall(r"[A-Za-z0-9]+_[A-Za-z0-9]+", about) if w.lower() in known})


def _vkey(v: str) -> tuple[int, ...]:
    """A version to compare: "1.0" and "1.0.0" are the same."""
    k = list(common.version_key(v))
    while len(k) > 1 and k[-1] == 0:
        k.pop()
    return tuple(k)


def newer(a: dict[str, str], b: dict[str, str]) -> bool:
    """Is ``a`` a newer release of the file than ``b``? By the version when both have one (a later date with the
    same version is an edit of a listing, as VPS's updatedAt often is, not a new file); by the date only when one
    of them has no version (the feed never has one)."""
    va, vb = a.get("version", ""), b.get("version", "")
    if va and vb:
        return _vkey(va) > _vkey(vb)
    return a.get("posted", "") > b.get("posted", "")


def merge(*lists: list[dict[str, str]]) -> list[dict[str, str]]:
    """One entry per file id, the newest release winning (see newer()); on a tie, the one with a version, then the
    better source (the page over VPS over the feed). The title is the best source's, whichever entry won (the
    pages and the feed have VPUniverse's own title; VPS's is made up from the game's name)."""
    out: dict[str, dict[str, str]] = {}
    for entries in lists:
        for e in entries:
            e = {**e, "source": e.get("source", "page")}
            old = out.get(e["id"])
            if old is None:
                out[e["id"]] = e
                continue
            tie = not newer(e, old) and not newer(old, e)
            rank = lambda x: (bool(x.get("version")), _RANK.index(x["source"]) if x["source"] in _RANK else 0)  # noqa: E731
            win = e if newer(e, old) or (tie and rank(e) >= rank(old)) else old
            lose = old if win is e else e
            title = max((win, lose), key=lambda x: _RANK.index(x["source"]) if x["source"] in _RANK and x["source"] != "vps" else -1)["title"]
            out[e["id"]] = {**win, "title": title, "edition": win.get("edition") or lose.get("edition", ""),
                            "sets": win.get("sets") or lose.get("sets") or []}
    return sorted(out.values(), key=lambda e: e.get("posted", ""), reverse=True)


def bundled() -> list[dict[str, str]]:
    try:
        return [{**e, "source": "bundled"} for e in json.loads(BUNDLED.read_text(encoding="utf-8")).get("entries", [])]
    except (OSError, ValueError):
        return []


def read_all(fetch, stop=None) -> tuple[list[dict[str, str]], list[str], list[str]]:
    """What VPUniverse gives now, merged by file id: ``(entries, problems, notes)``. The feed always (it is the one
    every computer may read); then the search page, and the tag page only when the search page gave nothing (they
    carry the version numbers, but may be refused). A source that cannot be read, or holds nothing this recognises,
    is a problem -- unless another one gave tables, when a refused page is only a note (expected on a computer
    Cloudflare challenges). ``stop``: an Event; set (Cancel pressed), nothing more is read."""
    found: list[list[dict[str, str]]] = []
    failed: list[str] = []
    try:
        rss = parse_rss(fetch(RSS))
        found.append(rss)
        if not rss:
            failed.append(f"{RSS}: read, but no VPMU files were recognised in it")
    except OSError as exc:
        failed.append(f"{RSS}: could not be read ({exc})")
    if not (stop is not None and stop.is_set()):
        try:
            vps = parse_vps(fetch(VPS, gzip=True))
            found.append(vps)
            if not vps:
                failed.append(f"{VPS}: read, but no VPMU table files were recognised in it")
        except OSError as exc:
            failed.append(f"{VPS}: could not be read ({exc})")
    pages_ok = False
    for url in PAGES:
        if pages_ok or (stop is not None and stop.is_set()):
            break
        try:
            page = fetch(url)
        except OSError as exc:
            failed.append(f"{url}: could not be read ({exc})")
            continue
        listed = [{**e, "source": "page"} for e in parse_tag_page(page)]
        if not listed:
            failed.append(f"{url}: read, but no tables were recognised in it (VPUniverse may have changed the page)")
        pages_ok = bool(listed)
        found.insert(0, listed)  # the feed is as new, and the pages carry the version: they go first
    entries = merge(*found)
    if entries:  # a refused page is expected (Cloudflare) when another source gave tables: a note, not a problem
        return entries, [f for f in failed if f.startswith((RSS, VPS))], [f for f in failed if not f.startswith((RSS, VPS))]
    return entries, failed, []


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
    # the game's main name, before a subtitle: VPMU's "Scooby-Doo, Where Are You!" is VPUniverse's "Scooby-Doo".
    # Only a main name of two words or more, and scored low, so a title naming the whole game always wins
    main = re.split(r"[:,]", name)[0]
    main_words = [w for w in catalog.key(main).split() if len(w) > 2] or catalog.key(main).split()
    if main != name and len(main_words) >= 2 and all(w in title_words for w in main_words):
        return 5 * len(main_words)
    return 0


# how a file's title or link names an edition, longest first ("super limited edition" before "limited edition");
# Super LE is LE's software, so it counts as LE
_EDITIONS = [("super limited edition", "LE"), ("limited edition", "LE"), ("home edition", "Home Edition"),
             ("premium", "Premium"), ("sle", "LE"), ("le", "LE"), ("pro", "Pro"), ("home", "Home Edition"),
             ("se", "SE"), ("40th", "40th")]


def file_edition(e: dict[str, str]) -> str:
    """The edition a VPUniverse file is for: named in its title, else in its link, else VPS's edition field; ""
    when none says (Deadpool's file, for one)."""
    for text in (e.get("title", ""), re.sub(r"^.*/file/\d+-", "", e.get("url", "")).replace("-", " ")):
        words = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
        for said, edition in _EDITIONS:
            if f" {said} " in words:
                return edition
    edition = e.get("edition", "")
    return "LE" if edition.lower().startswith(("limited", "super limited")) else edition


def edition_fit(file_ed: str, row_ed: str, game_eds: set[str]) -> str:
    """Whether a file for ``file_ed`` goes on a row for ``row_ed`` of a game VPMU lists in ``game_eds``: "" for
    no, "yes", "premium" (a Premium file on the LE row of a game VPMU has no Premium row for: Stern's Premium and
    LE run the same software), or "unknown" (the file does not say its edition, the game has several)."""
    if game_eds <= {""}:
        return "yes"  # VPMU lists one table for the game, with no edition: any file of it fits
    if not file_ed:
        return "unknown"
    if file_ed == row_ed:
        return "yes"
    if file_ed == "Premium" and row_ed == "LE" and "Premium" not in game_eds:
        return "premium"
    return ""


def match_rows(entries: list[dict[str, str]], rows: list[dict[str, Any]]) -> None:
    """Sets ``vpuniverse_url``/``vpuniverse_title``/``vpuniverse_version``/``vpuniverse_posted`` on each
    VPMU-supported row (and its mods) that one of ``entries`` names clearly; the best-scoring entry wins when
    more than one is close. Rows this does not touch keep whatever they had."""
    # each file goes only to the game whose name it fits best: "Avengers Infinity Quest LE" names both VPMU's
    # "Avengers: Infinity Quest" and its "Avengers" (The Pin, Stern 2012) -- only the first is that table
    names = {r["name"] for r in rows if r.get("support") or any(m.get("support") for m in r.get("mods", []))}

    def fit(title: str, name: str) -> tuple[int, float]:
        """The score, then how much of the game's own name the title has: "James Bond 007 LE" is James Bond 007's
        file, all of its name, not James Bond 007 60th Anniversary's, three words of five."""
        s = _score(title, name, "")
        words = [w for w in catalog.key(name).split() if len(w) > 2] or catalog.key(name).split()
        title_words = set(catalog.key(title).split())
        return s, (sum(w in title_words for w in words) / len(words) if words else 0)
    best_name = {e["id"]: max((fit(e["title"], n) for n in names), default=(0, 0)) for e in entries}
    # the editions VPMU lists for each game: a file goes only on the row of its own edition (the user's LE table
    # is not the Pro row, and a Pro row must not show the LE file as if it were its own)
    game_eds: dict[str, set[str]] = {}
    for r in rows:
        if r.get("support"):
            game_eds.setdefault(r["name"], set()).add(r.get("edition", ""))
    editions = {e["id"]: file_edition(e) for e in entries}
    # a file whose page names its ROM set goes on the row (or MOD) that owns that set, and nowhere else
    by_set = {s["set"].lower(): x for r in rows for x in [r, *r.get("mods", [])] for s in x.get("sets", [])}
    placed: dict[int, dict[str, str]] = {}
    for e in entries:
        for s in e.get("sets") or []:
            x = by_set.get(s.lower())
            if x is not None and (id(x) not in placed or newer(e, placed[id(x)])):
                placed[id(x)] = e
    by_sets = {e["id"] for e in entries if e.get("sets")}
    for r in rows:
        for x in [r, *r.get("mods", [])]:
            if not x.get("support", r.get("support")):
                continue
            if id(x) in placed:
                e = placed[id(x)]
                x.update(vpuniverse_url=e["url"], vpuniverse_title=e["title"], vpuniverse_version=e.get("version", ""),
                         vpuniverse_posted=e.get("posted", ""), vpuniverse_source=SOURCES.get(e.get("source", "page"), ""),
                         vpuniverse_fit="set", vpuniverse_file_edition=editions[e["id"]])
                continue
            fits = {e["id"]: edition_fit(editions[e["id"]], r.get("edition", ""), game_eds.get(r["name"], {""}))
                    for e in entries}
            scored = [(_score(e["title"], r["name"], r.get("edition", "")) + (20 if fits[e["id"]] == "yes" else 0), e)
                      for e in entries
                      if e["id"] not in by_sets and fits[e["id"]] and fit(e["title"], r["name"]) >= best_name[e["id"]]
                      and _score(e["title"], r["name"], "") > 0]
            if scored:
                best = max(scored, key=lambda s: s[0])[1]
                x["vpuniverse_fit"] = fits[best["id"]]
                x["vpuniverse_file_edition"] = editions[best["id"]]
                x["vpuniverse_url"] = best["url"]
                x["vpuniverse_title"] = best["title"]
                x["vpuniverse_version"] = best.get("version", "")
                x["vpuniverse_posted"] = best.get("posted", "")
                x["vpuniverse_source"] = SOURCES.get(best.get("source", "page"), "")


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
