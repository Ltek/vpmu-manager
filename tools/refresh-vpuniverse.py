"""Writes snapshot/vpuniverse.json: every VPMU table VPUniverse lists, with version and date, bundled with a
release so a computer that VPUniverse's pages refuse (Cloudflare) still starts with every link. Run before
tools/package.sh; needs a computer the pages answer."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vm_catalog as catalog, vm_common as common, vm_vpuniverse as vpu  # noqa: E402

pages = []
for url in vpu.PAGES:  # VPUniverse's own pages only: the feed and VPS are read by the app itself, live
    pages += [{**e, "source": "page"} for e in vpu.parse_tag_page(common.fetch(url))]
if not pages:
    sys.exit("not written: no page was read")
out = [{k: v for k, v in e.items() if k != "source"} for e in vpu.merge(vpu.bundled(), pages)]
# each file's own page: the ROM set it names, the surest match (a page that cannot be read keeps what it had)
known = {s["set"].lower() for s in catalog.parse_supported((Path(__file__).resolve().parent.parent / "snapshot" / "supported.md").read_text(encoding="utf-8")) + catalog.SPIKE1}
for e in out:
    try:
        e["sets"] = vpu.page_sets(common.fetch(e["url"], timeout=15), known) or e.get("sets", [])
    except OSError as exc:
        print(f"{e['url']}: not read ({exc})")
    time.sleep(0.5)  # one page at a time, gently
vpu.BUNDLED.write_text(json.dumps({"entries": out, "when": time.strftime("%Y-%m-%d")}, indent=1) + "\n", encoding="utf-8")
print(f"{vpu.BUNDLED}: {len(out)} tables")
