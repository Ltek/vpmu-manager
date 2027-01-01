"""Writes snapshot/vpuniverse.json: every VPMU table VPUniverse lists, with version and date, bundled with a
release so a computer that VPUniverse's pages refuse (Cloudflare) still starts with every link. Run before
tools/package.sh; needs a computer the pages answer."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import vm_common as common, vm_vpuniverse as vpu  # noqa: E402

pages = []
for url in vpu.PAGES:  # VPUniverse's own pages only: the feed and VPS are read by the app itself, live
    pages += [{**e, "source": "page"} for e in vpu.parse_tag_page(common.fetch(url))]
if not pages:
    sys.exit("not written: no page was read")
out = [{k: v for k, v in e.items() if k != "source"} for e in vpu.merge(vpu.bundled(), pages)]
vpu.BUNDLED.write_text(json.dumps({"entries": out, "when": time.strftime("%Y-%m-%d")}, indent=1) + "\n", encoding="utf-8")
print(f"{vpu.BUNDLED}: {len(out)} tables")
