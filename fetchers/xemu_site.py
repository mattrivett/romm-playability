#!/usr/bin/env python3
"""xemu (original Xbox) compat source: https://xemu.app/compat.json

Machine-readable list rendered by the xemu.app site (discovered via the
homepage JS: $.getJSON(`compat.json`)). 1000+ entries: name, status
(Perfect/Playable/Starts/Intro/Broken), and the 8-hex title id inside the
url field (/titles/5443000d#...). Output: cache/xemu_compat.json
"""
import json, os, re, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def main():
    req = urllib.request.Request("https://xemu.app/compat.json",
                                 headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    for e in data:
        m = re.search(r"/titles/([0-9A-Fa-f]{8})", e.get("url") or "")
        e["title_id"] = m.group(1).upper() if m else None
    out = f"{ROOT}/cache/xemu_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"xemu: {len(data)} entries -> {out}")
    print("status distribution:", dict(Counter(e.get("status") for e in data)))

if __name__ == "__main__":
    main()
