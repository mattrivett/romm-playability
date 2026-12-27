#!/usr/bin/env python3
"""xemu (original Xbox) compat source: https://xemu.app/compat.json

Machine-readable list rendered by the xemu.app site (discovered via the
homepage JS: $.getJSON(`compat.json`)). 1000+ entries: name, status
(Perfect/Playable/Starts/Intro/Broken), and the 8-hex title id inside the
url field (/titles/5443000d#...). Output: cache/xemu_compat.json
"""
import json, os, re, urllib.request, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SOURCE = "xemu_site"
MIN_RATED = 700  # about 60% of the Dec 2026 count; see common.write_source
RAW = f"{ROOT}/cache/xemu_compat.json"
TIER_MAP = {"Perfect": "playable", "Playable": "playable", "Starts": "partial",
            "Intro": "broken", "Broken": "broken"}

def normalize(raw):
    return [common.entry([e.get("name")], e.get("status"), TIER_MAP.get(e.get("status"), "untested"),
                         ids=[e.get("title_id")])
            for e in raw if e.get("name")]

def main():
    if common.from_cache_requested():
        common.write_source(SOURCE, normalize(common.load_raw(RAW)), minimum=MIN_RATED); return
    req = urllib.request.Request("https://xemu.app/compat.json",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    for e in data:
        m = re.search(r"/titles/([0-9A-Fa-f]{8})", e.get("url") or "")
        e["title_id"] = m.group(1).upper() if m else None
    out = f"{ROOT}/cache/xemu_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    common.save_raw(out, data)
    common.write_source(SOURCE, normalize(data), minimum=MIN_RATED)
    from collections import Counter
    print(f"xemu: {len(data)} entries -> {out}")
    print("status distribution:", dict(Counter(e.get("status") for e in data)))

if __name__ == "__main__":
    main()
