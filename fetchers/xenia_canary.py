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

URL = "https://raw.githubusercontent.com/xenia-manager/database/main/data/game-compatibility/canary.json"

def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    out = f"{ROOT}/cache/xenia_canary.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"xenia: {len(data)} entries -> {out}")
    print("state distribution:", dict(Counter(e.get("state") for e in data)))

if __name__ == "__main__":
    main()
