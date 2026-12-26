#!/usr/bin/env python3
"""Xenia (Xbox 360) compat source: xenia-manager community database.

https://github.com/xenia-manager/database  data/game-compatibility/canary.json
Serial-keyed (8-hex title id) with states: Playable / Gameplay / Loads /
Unplayable / Unknown. Derived from xenia-canary game-compatibility issues.
Output: cache/xenia_canary.json
"""
import json, os, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

URLS = {"canary": "https://raw.githubusercontent.com/xenia-manager/database/main/data/game-compatibility/canary.json",
        "stable": "https://raw.githubusercontent.com/xenia-manager/database/main/data/game-compatibility/stable.json"}

def main():
    merged = {}
    for name in ("stable", "canary"):  # canary wins on conflicts (fresher)
        req = urllib.request.Request(URLS[name], headers={"User-Agent": "Mozilla/5.0"})
        with NOPROXY.open(req, timeout=60) as r:
            data = json.load(r)
        for e in data:
            e2 = dict(e); e2["channel"] = name
            merged[e["id"].upper()] = e2
    data = list(merged.values())
    out = f"{ROOT}/cache/xenia_canary.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"xenia merged: {len(data)} entries -> {out}")
    print("state distribution:", dict(Counter(e.get("state") for e in data)))

if __name__ == "__main__":
    main()
