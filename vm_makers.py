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
BOF_LAB = "https://shop.kollectfun.com/labyrinth-code-update/"
BOF_ALL = "https://shop.kollectfun.com/code-update/"
SPOOKY_GAMES = {"beetlejuice": "Beetlejuice", "evil_dead": "Evil Dead", "halloween": "Halloween",
                "looneytoons": "Looney Tunes", "rick_and_morty": "Rick and Morty", "scooby": "Scooby-Doo, Where Are You!",
                "texaschainsaw": "Texas Chainsaw Massacre", "ultraman": "Ultraman: Kaiju Rumble!",
                "alice_cooper": "Alice Cooper's Nightmare Castle", "tna": "Total Nuclear Annihilation",
                "jetsons": "The Jetsons", "dominos": "Domino's Spectacular Pinball Adventure"}
# a maker's page, for rows nothing else gave one
PAGES = {"American Pinball": "https://americanpinball.com/support/", "Dutch Pinball": "https://dutchpinball.com/support",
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


def parse_bof_labyrinth(page: str) -> list[dict[str, Any]]:
    version = re.search(r"Version:\s*(\d{4}\.\d\d\.\d\d)", re.sub(r"<[^>]+>", " ", page))
    link = re.search(r'href="(https://www\.dropbox\.com/[^"]+BOF_LAB[^"]+)"', page)
    if not version and not link:
        return []
    url = html.unescape(link.group(1)).replace("dl=0", "dl=1") if link else ""
    return [{"maker": "Barrels of Fun", "name": "Labyrinth", "edition": "", "version": version.group(1) if version else "",
             "url": url, "page": BOF_LAB}]


def parse_bof_all(page: str) -> list[dict[str, Any]]:
    """Barrels of Fun's other games (no VPMU support): the links to their update pages."""
    out = []
    for slug, name in (("dune-code-update", "Dune"), ("winchester-code-update", "Winchester Mystery House"),
                       ("bon-jovi-code-update", "Bon Jovi")):
        if slug in page:
            out.append({"maker": "Barrels of Fun", "name": name, "edition": "", "version": "", "url": "",
                        "page": "https://shop.kollectfun.com/" + slug})
    return out


def read_all(fetch: Callable[[str], str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Every maker entry that could be read, and the pages that could not."""
    jobs: list[tuple[str, str, Callable[[str], list[dict[str, Any]]]]] = [
        ("Stern", STERN, parse_stern), ("Spooky", SPOOKY, parse_spooky),
        ("Barrels of Fun", BOF_LAB, parse_bof_labyrinth), ("Barrels of Fun", BOF_ALL, parse_bof_all)]
    jobs.append(("Pedretti", TOTAN, parse_totan))
    jobs += [("Dutch Pinball " + DUTCH_GAMES[s], DUTCH.format(s), lambda p, s=s: parse_dutch(p, s)) for s in DUTCH_GAMES]
    jobs += [("Pinball Brothers " + PB_GAMES[f], PB.format(f), lambda p, f=f: parse_pb(p, f)) for f in PB_GAMES]
    jobs += [("Chicago Gaming " + CHICAGO_GAMES[s], CHICAGO.format(s), lambda p, s=s: parse_chicago(p, s))
             for s in CHICAGO_GAMES]
    entries: list[dict[str, Any]] = []
    failed: list[str] = []
    for label, url, parse in jobs:
        try:
            found = parse(fetch(url))
        except Exception as exc:  # noqa: BLE001 - offline, a changed page: said, not fatal
            failed.append(f"{label}: could not be read ({exc})")
            continue
        if not found:
            failed.append(f"{label}: nothing found on {url} (the page may have changed)")
        entries += found
    return entries, failed
