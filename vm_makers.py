"""The makers' latest software and download links, read from their own pages (never guessed).

A page that cannot be read gives no version; the row then only links to the maker.
"""

from __future__ import annotations

import html
import re
from typing import Any, Callable
from urllib.parse import urljoin

import vm_catalog as catalog

STERN = "https://www.sternpinball.com/support/sd-cards/"
SPOOKY = "https://www.spookypinball.com/game-support/"
CHICAGO = "https://www.chicago-gaming.com/coinop/{}/update"
CHICAGO_GAMES = {"pulp-fiction": "Pulp Fiction", "cactus-canyon": "Cactus Canyon", "medieval-madness": "Medieval Madness",
                 "attack-from-mars": "Attack From Mars", "monster-bash": "Monster Bash"}
# Chicago Gaming's help article: every game's software in one place, with newer files than the pages above
CHICAGO_ALL = ("https://chicagogamingcompany.freshdesk.com/support/solutions/articles/"
               "12000108289-how-do-i-update-my-game-with-the-current-code-")
# as the article names a game -> the game. "Cactus Canyon Remake" is the original code, which VPMU cannot build.
CHICAGO_ARTICLE = {"Attack from Mars": "attack-from-mars", "Pulp Fiction": "pulp-fiction", "Medieval Madness": "medieval-madness",
                   "Monster Bash": "monster-bash", "Lyman Sheats": "cactus-canyon"}
BOF_ALL = "https://shop.kollectfun.com/code-update/"  # links to one update page per game
BOF_GAMES = {"labyrinth": "Labyrinth", "dune": "Dune", "winchester": "Winchester Mystery House", "bon-jovi": "Bon Jovi"}
BOF_PAGE = "https://shop.kollectfun.com/{}-code-update/"
SPOOKY_GAMES = {"beetlejuice": "Beetlejuice", "evil_dead": "Evil Dead", "halloween": "Halloween",
                "looneytoons": "Looney Tunes", "rick_and_morty": "Rick and Morty", "scooby": "Scooby-Doo, Where Are You!",
                "texaschainsaw": "Texas Chainsaw Massacre", "ultraman": "Ultraman: Kaiju Rumble!",
                "alice_cooper": "Alice Cooper's Nightmare Castle", "tna": "Total Nuclear Annihilation",
                "jetsons": "The Jetsons", "dominos": "Domino's Spectacular Pinball Adventure"}
AMERICAN = "https://americanpinball.com/support/updates/"
# the start of a download's file name -> the game
AMERICAN_GAMES = {"tank": "Galactic Tank Force", "hotwheels": "Hot Wheels", "houdini": "Houdini", "okto": "Oktoberfest",
                  "lov": "Legends of Valhalla", "bbq": "Barry O's BBQ Challenge"}
# a maker's page, for rows nothing else gave one
PAGES = {"American Pinball": AMERICAN, "Dutch Pinball": "https://dutchpinball.com/support",
         "Pinball Brothers": "https://www.pinballbrothers.com/support/",
         "Pedretti Gaming": "https://www.pinballremakes.com/downloads/", "Spooky Pinball": SPOOKY,
         "Chicago Gaming": "https://www.chicago-gaming.com/", "Barrels of Fun": BOF_ALL, "Stern SPIKE 2": STERN, "Stern SPIKE 1": STERN, "Stern SPIKE 3": STERN}
DUTCH = "https://dutchpinball.com/games/{}"
DUTCH_GAMES = {"the-big-lebowski": "The Big Lebowski", "bride-of-pinbot-2-0": "Bride of Pinbot 2.0",
               "alices-adventures-in-wonderland": "Alice's Adventures in Wonderland"}
PB = "https://pinballbrothers.freshdesk.com/support/solutions/folders/{}"
PB_GAMES = {"80000525388": "Alien", "80000701916": "Queen", "80000721281": "ABBA", "80000726819": "Predator"}
TOTAN = "https://pedrettigaming.freshdesk.com/support/solutions/folders/101000449430"


def parse_dutch(page: str, slug: str) -> list[dict[str, Any]]:
    links = re.findall(r'href="(https://dutchpinball\.com/[^"]+?-v(\d+\.\d+)\.zip)"', page)
    url, version = max(links, key=lambda x: catalog._vkey(x[1])) if links else ("", "")
    return [{"maker": "Dutch Pinball", "name": DUTCH_GAMES[slug], "edition": "", "version": version, "url": url,
             "page": DUTCH.format(slug)}]


def parse_pb(page: str, folder: str) -> list[dict[str, Any]]:
    """The newest "Game Update N" article of a Pinball Brothers game. VPMU builds Alien from the disc image, not from
    these updates, so no direct download is offered."""
    versions = re.findall(r">[^<]*Game Update\s+(\d+\.\d+(?:\.\d+)?[A-Z]?)", page, re.I)
    return [{"maker": "Pinball Brothers", "name": PB_GAMES[folder], "edition": "",
             "version": max(versions, key=catalog._vkey) if versions else "", "url": "", "page": PB.format(folder)}]


def parse_totan(page: str) -> list[dict[str, Any]]:
    """Pedretti writes 0.9.92 as "0-992" in its update articles' addresses."""
    found = [f"0.9.{v[1:]}" for v in re.findall(r"how-to-update-game-code-from-[0-9x-]+-0-(9\d\d)\b", page)]
    return [{"maker": "Pedretti Gaming", "name": "Tales of the Arabian Nights", "edition": "",
             "version": max(found, key=catalog._vkey) if found else "", "url": "", "page": TOTAN}]


def parse_stern(page: str) -> list[dict[str, Any]]:
    out = []
    for url, label in re.findall(r'data-url="([^"]+)"[^>]*>([^<]+)</a>', page):
        label = html.unescape(label).replace("\u2019", "'").strip()
        m = re.match(r"^(.*?)\s*[\u2013-]?\s*\b[vV](\d+\.\d+(?:\.\d+)?)\s*$", label)
        if not m or not url.startswith("https://"):
            continue
        name, version = m.group(1).strip(" \u2013-"), m.group(2)
        edition = ""
        for written, shown in catalog.EDITIONS:
            found = re.search(rf"\s+{written}$", name, re.IGNORECASE)
            if found:
                name, edition = name[: found.start()].strip(), shown
                break
        system = "3" if "spike3" in url else "1" if url.endswith(".iso.zip") else "2"
        out.append({"maker": f"Stern SPIKE {system}", "name": name, "edition": edition, "version": version, "url": url, "page": STERN})
    return out


def parse_spooky(page: str) -> list[dict[str, Any]]:
    out = []
    for url in sorted(set(re.findall(r'https://spookypinball\.s3[^"\'<> ]+', page))):
        parts = url.split("/")
        folder = parts[3] if len(parts) > 4 else ""
        if folder not in SPOOKY_GAMES or url.endswith((".iso", ".img")) or "_image" in url:
            continue
        tail = url[url.index(folder) + len(folder):]
        m = re.search(r"(\d{4}\.\d\d\.\d\d)", tail) or re.search(r"/v(\d+\.\d+(?:\.\d+)?)/", tail) \
            or re.search(r"(20\d{6})", tail)
        version = m.group(1) if m else ""
        if re.fullmatch(r"20\d{6}", version):
            version = f"{version[:4]}.{version[4:6]}.{version[6:]}"
        out.append({"maker": "Spooky Pinball", "name": SPOOKY_GAMES[folder], "edition": "", "version": version,
                    "url": url, "page": SPOOKY})
    return out


def parse_chicago(page: str, slug: str) -> list[dict[str, Any]]:
    versions = re.findall(r"[Vv](\d+\.\d+(?:\.\d+)?[a-z]?)\s+RELEASE NOTES", page)
    page_url = CHICAGO.format(slug)
    link = re.search(r'href="([^"]*/update/latest)"', page)
    return [{"maker": "Chicago Gaming", "name": CHICAGO_GAMES[slug], "edition": "",
             "version": max(versions, key=catalog._vkey) if versions else "",
             "url": urljoin(page_url, link.group(1)) if link else "", "page": page_url}]


def parse_chicago_all(page: str) -> list[dict[str, Any]]:
    """The "download the .img files" list of the article: name, version, file type and size, then the link."""
    text = re.sub(r'<a\b[^>]*?href="([^"]+)"[^>]*>', r" [\1] ", page)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
    out = []
    for shown, slug in CHICAGO_ARTICLE.items():
        m = re.search(re.escape(shown) + r" v(\d+(?:\.\d+)+) \.(?:7z|zip), [\d.]+ [GM]B \[(https://[^\]]+)\]", text)
        if not m or not m.group(2).startswith(("https://drive.usercontent.google.com/", "https://www.chicago-gaming.com/")):
            continue
        version = m.group(1)
        if slug == "pulp-fiction":  # Chicago Gaming writes 1.0.4 for the code VPMU calls 1.04
            version = re.sub(r"^(\d+)\.0\.(\d)$", r"\1.0\2", version)
        out.append({"maker": "Chicago Gaming", "name": CHICAGO_GAMES[slug], "edition": "", "version": version,
                    "url": m.group(2), "page": CHICAGO_ALL})
    return out


def parse_american(page: str) -> list[dict[str, Any]]:
    """Each download is named ``<game>-gamecode_<version>.pkg``; older versions are listed too."""
    out = []
    for url, game, version in re.findall(r'href="(https://[^"]+/([a-z]+)-gamecode_(\d+(?:\.\d+)+[A-Za-z]?)\.pkg)"', page):
        if game in AMERICAN_GAMES:
            out.append({"maker": "American Pinball", "name": AMERICAN_GAMES[game], "edition": "", "version": version,
                        "url": html.unescape(url), "page": AMERICAN})
    return out


def parse_bof(page: str, slug: str) -> list[dict[str, Any]]:
    """A Barrels of Fun game's update page: the Dropbox link to ``BOF_<game>_<yyyymmdd>.zip``, whose date is the
    version.  Without a link the row still gets the page."""
    link = re.search(r'href="(https://www\.dropbox\.com/[^"]+?/BOF_[A-Za-z]+_(\d{4})(\d\d)(\d\d)\.zip[^"]*)"', page)
    text = re.search(r"Version:?\s*(\d{4}\.\d\d\.\d\d)", re.sub(r"<[^>]+>", " ", page))
    url, version = "", text.group(1) if text else ""
    if link:
        url = html.unescape(link.group(1)).replace("dl=0", "dl=1")
        version = ".".join(link.group(2, 3, 4))
    if not url and not version:
        return []
    return [{"maker": "Barrels of Fun", "name": BOF_GAMES[slug], "edition": "", "version": version, "url": url,
             "page": BOF_PAGE.format(slug)}]


def read_all(fetch: Callable[[str], str]) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Every maker entry that could be read, the pages that could not, and the labels that were read fine."""
    jobs: list[tuple[str, str, Callable[[str], list[dict[str, Any]]]]] = [
        ("Stern", STERN, parse_stern), ("Spooky", SPOOKY, parse_spooky)]
    jobs += [("Barrels of Fun " + BOF_GAMES[s], BOF_PAGE.format(s), lambda p, s=s: parse_bof(p, s)) for s in BOF_GAMES]
    jobs.append(("Pedretti", TOTAN, parse_totan))
    jobs.append(("American Pinball", AMERICAN, parse_american))
    jobs += [("Dutch Pinball " + DUTCH_GAMES[s], DUTCH.format(s), lambda p, s=s: parse_dutch(p, s)) for s in DUTCH_GAMES]
    jobs += [("Pinball Brothers " + PB_GAMES[f], PB.format(f), lambda p, f=f: parse_pb(p, f)) for f in PB_GAMES]
    entries: list[dict[str, Any]] = []
    failed: list[str] = []
    ok: list[str] = []
    try:
        entries += parse_chicago_all(fetch(CHICAGO_ALL))
        if entries:
            ok.append("Chicago Gaming")
        else:
            failed.append(f"Chicago Gaming: nothing found on {CHICAGO_ALL} (the page may have changed)")
    except Exception as exc:  # noqa: BLE001 - the game pages below stand in
        failed.append(f"Chicago Gaming: could not be read ({exc})")
    have = {e["name"] for e in entries}
    jobs += [("Chicago Gaming " + CHICAGO_GAMES[s], CHICAGO.format(s), lambda p, s=s: parse_chicago(p, s))
             for s in CHICAGO_GAMES if CHICAGO_GAMES[s] not in have]
    for label, url, parse in jobs:
        try:
            found = parse(fetch(url))
        except Exception as exc:  # noqa: BLE001 - offline, a changed page: said, not fatal
            failed.append(f"{label}: could not be read ({exc})")
            continue
        if not found:
            failed.append(f"{label}: nothing found on {url} (the page may have changed)")
        else:
            ok.append(label)
        entries += found
    return entries, failed, ok


# What each maker's software looks like, from VPMU's own README ("Making a ROM set" and its table of updates) and the
# makers' pages.  Longest ending wins (".img.gz" before ".gz").  A maker not listed shows every file.
STERN_FILES = [".spk", ".img", ".iso", ".zip", ".7z"]
MAKER_FILES: dict[str, list[str]] = {
    "Stern SPIKE 1": STERN_FILES, "Stern SPIKE 2": STERN_FILES, "Stern SPIKE 3": STERN_FILES,
    "Chicago Gaming": [".img", ".zip", ".7z", ".iso"],
    "Pedretti Gaming": [".code", ".zip", ".7z", ".img"],
    # Spooky names each game's update after the game: 2026.10.30.ed, v2026.09.30.14.scooby, ...beetlejuice
    "Spooky Pinball": [".pkg", ".zip", ".7z", ".ed", ".scooby", ".beetlejuice"],
    "American Pinball": [".pkg"],
    "Dutch Pinball": [".zip"],
    "Barrels of Fun": [".fun", ".zip"],  # the .fun file; the maker's BOF_<game>_<date>.zip holds it (unpacked for you)
    "Pinball Brothers": [".iso", ".upd", ".img", ".gz", ".zip"],
    "Heighway Pinball": [".iso", ".upd", ".img", ".gz", ".zip"],
    "Haggis Pinball": [".iso", ".img", ".zip"],
    "HEXA Pinball": [".zip"],
}


def maker_files(maker: str) -> list[str]:
    """The file endings a maker's software has; ``["*"]`` (every file) for a maker not known here."""
    return list(MAKER_FILES.get(maker, ["*"]))


def has_ending(name: str, endings: list[str]) -> bool:
    """The file name ends with one of the endings (``*`` takes every file)."""
    low = name.lower()
    return "*" in endings or any(low.endswith(e) for e in endings)
