"""What changed since the user last pressed "Mark as seen": their tables, VPMU's supported list and VPMU itself."""

from __future__ import annotations

from typing import Any

import vm_common as common
import vm_vpuniverse as vpuniverse


def flat(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every row and MOD, each with the name the page shows."""
    out = []
    for r in rows:
        base = f"{r.get('name', '')} {r.get('edition', '')}".strip()
        out.append({**r, "label": base})
        out += [{**m, "label": f"{base} ({m.get('name', '')})"} for m in r.get("mods", [])]
    return out


def owned(x: dict[str, Any]) -> bool:
    return bool(x.get("tables") or x.get("your_version"))


def snapshot(rows: list[dict[str, Any]], supported: list[dict[str, Any]], vpmu: str) -> dict[str, Any]:
    return {"vpmu": vpmu, "sets": {s["set"]: s["title"] for s in supported},
            "games": {x["mark_id"]: {"vpmu": x.get("vpmu_version", ""), "maker": x.get("maker_version", ""),
                                     "ready": "installed" in x.get("flags", [])} for x in flat(rows)},
            "vpuniverse": sorted(x["mark_id"] for x in flat(rows) if x.get("vpuniverse_url")),
            "vpuniverse_files": {x["mark_id"]: {"version": x.get("vpuniverse_version", ""),
                                                "posted": x.get("vpuniverse_posted", "")}
                                 for x in flat(rows) if x.get("vpuniverse_url")}}


def news(seen: dict[str, Any], rows: list[dict[str, Any]], supported: list[dict[str, Any]], vpmu: str,
         notes: str) -> list[dict[str, Any]]:
    """``[{title, items: [{text, id, key}]}]``, only the parts that have something.  ``key`` names the item and the
    change it reports, so an item marked read (``seen["read"]``) stays hidden until something newer replaces it."""
    if not seen:
        return []
    items = flat(rows)
    mine, stopped, vpu_updated = [], [], []
    for x in items:
        was = seen.get("games", {}).get(x["mark_id"])
        was_vpu = seen.get("vpuniverse_files", {}).get(x["mark_id"])
        if was_vpu and x.get("vpuniverse_url") and not {"dnt", "hidden"} & set(x["flags"]):
            now_v, now_p = x.get("vpuniverse_version", ""), x.get("vpuniverse_posted", "")
            if (was_vpu.get("version") or was_vpu.get("posted")) and vpuniverse.newer({"version": now_v, "posted": now_p}, was_vpu):
                note = f" to {now_v}" if now_v and now_v != was_vpu.get("version") else ""
                have = " (you have this game)" if owned(x) else ""
                vpu_updated.append({"text": f"{x['label']}: the VPUniverse file was updated{note}{have}", "id": x["mark_id"],
                                    "key": f"vpufile:{x['mark_id']}:{now_v}|{now_p}"})
        if was is None or not owned(x) or {"dnt", "hidden"} & set(x["flags"]):
            continue
        now = x.get("vpmu_version", "")
        if was["vpmu"] and now and common.version_key(now) > common.version_key(was["vpmu"]):
            mine.append({"text": f"{x['label']}: VPMU now supports {now} (you have {x.get('your_version') or 'none'})",
                         "id": x["mark_id"], "key": f"vpmu:{x['mark_id']}:{now}"})
        made = x.get("maker_version", "")
        if was["maker"] and made and common.version_key(made) > common.version_key(was["maker"]):
            waiting = "; VPMU does not support it yet" if "maker_newer" in x["flags"] else ""
            mine.append({"text": f"{x['label']}: the maker released {made}{waiting}", "id": x["mark_id"],
                         "key": f"maker:{x['mark_id']}:{made}"})
        if was["ready"] and "installed" not in x["flags"] and x.get("issues"):
            stopped.append({"text": f"{x['label']}: {x['issues'][0]}", "id": x["mark_id"],
                            "key": f"stopped:{x['mark_id']}:{x['issues'][0]}"})

    by_set = {s["set"]: x for x in items for s in x.get("sets", [])}
    added: dict[str, dict[str, str]] = {}
    for s in supported:
        if s["set"] in seen.get("sets", {}):
            continue
        x = by_set.get(s["set"])
        have = " (you have this game)" if x and owned(x) else ""
        added[s["title"]] = {"text": s["title"] + have, "id": x["mark_id"] if x else "", "key": f"added:{s['set']}"}
    current = {s["set"] for s in supported}
    gone = [{"text": title, "id": "", "key": f"gone:{name}"} for name, title in seen.get("sets", {}).items() if name not in current and current]

    had_vpu = set(seen.get("vpuniverse", []))
    vpu_new = [{"text": f"{x['label']}: now on VPUniverse ({x.get('vpuniverse_title', '')})", "id": x["mark_id"],
                "key": f"vpunew:{x['mark_id']}"}
               for x in items if x.get("vpuniverse_url") and x["mark_id"] not in had_vpu and not owned(x)
               and not {"dnt", "hidden"} & set(x["flags"])]

    version = []
    if vpmu and seen.get("vpmu") and common.version_key(vpmu) > common.version_key(seen["vpmu"]):
        version.append({"text": f"VPMU {seen['vpmu']} is now {vpmu}", "id": "", "key": f"vpmuver:{vpmu}"})
        names = {x.get("name", "").lower() for x in items if owned(x) and x.get("name")}
        version += [{"text": line.strip(" -*#"), "id": "", "key": f"vpmunote:{vpmu}:{line.strip(' -*#')}"} for line in (notes or "").splitlines()
                    if any(n in line.lower() for n in names)][:12]

    out = [{"title": "Stopped working", "items": stopped}, {"title": "Your tables", "items": mine},
           {"title": "New in VPMU", "items": list(added.values())}, {"title": "On VPUniverse", "items": vpu_new},
           {"title": "VPUniverse file updated", "items": vpu_updated},
           {"title": "No longer supported", "items": gone},
           {"title": "VPMU", "items": version}]
    read = set(seen.get("read", []))
    out = [{**s, "items": [i for i in s["items"] if i["key"] not in read]} for s in out]
    return [s for s in out if s["items"]]


def mark_read(seen: dict[str, Any], keys: list[str], current: list[dict[str, Any]]) -> dict[str, Any]:
    """``seen`` with ``keys`` marked read.  ``current`` is the news with nothing hidden: a read key no longer in it is
    dropped, so the list never outgrows what is new."""
    now = {i["key"] for s in current for i in s["items"]}
    return {**seen, "read": sorted((set(seen.get("read", [])) | set(keys)) & now)}
