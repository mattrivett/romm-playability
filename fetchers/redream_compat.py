#!/usr/bin/env python3
"""Redream (Dreamcast) compat source: https://redream.io/compatibility

Server-rendered HTML table: region flag | title | issues | status.
Statuses: Playable / Starts / Broken / Menus. Same title repeats per region.
Output: cache/redream_compat.json  [{title, region, status}]
"""
import html, json, os, re, urllib.request, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SOURCE = "redream_compat"
MIN_RATED = 600  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/redream_compat.json"
TIER_MAP = {"Playable": "playable", "Starts": "partial", "Menus": "partial", "Broken": "broken"}

def normalize(raw):
    return [common.entry([e.get("title")], e.get("status"), TIER_MAP.get(e.get("status"), "untested"),
                         region=e.get("region"))
            for e in raw if e.get("title")]

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    req = urllib.request.Request("https://redream.io/compatibility",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        page = r.read().decode("utf-8", "ignore")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S)
    entries = []
    for row in rows[1:]:
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        if len(cells) < 4 or cells[3] not in ("Playable", "Starts", "Broken", "Menus"):
            continue
        region = cells[0]
        entries.append({"title": cells[1], "region": region, "status": cells[3],
                        "issues": cells[2]})
    out = f"{ROOT}/cache/redream_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, entries)
    common.write_source(SOURCE, normalize(entries), minimum=MIN_RATED)
    from collections import Counter
    uniq = len({e["title"] for e in entries})
    print(f"redream: {len(entries)} rows ({uniq} unique titles) -> {out}")
    print("status distribution:", dict(Counter(e["status"] for e in entries)))

if __name__ == "__main__":
    main()
