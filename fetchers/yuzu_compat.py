#!/usr/bin/env python3
"""Yuzu (Switch) compat source: archived official compatibility list.

The yuzu service shut down; the official JSON shipped with the last releases
survives in the flathub packaging repo. Each entry: title + compatibility
rating + release title-ids (16-hex, same format as RomM title_id).

Rating enum (yuzu CompatibilityStates):
  0 Perfect | 1 Great | 2 Okay | 3 Bad | 4 Unplayable | 5 Crashes | 99 Not-tested
Verified against known titles (MK8D=2/Okay, ARMS=0/Perfect, BotW=1/Great).

Output: cache/yuzu_compat.json
"""
import json, os, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

URL = "https://raw.githubusercontent.com/flathub/org.yuzu_emu.yuzu/master/compatibility_list.json"

def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with NOPROXY.open(req, timeout=60) as r:
        data = json.load(r)
    out = f"{ROOT}/cache/yuzu_compat.json"
    os.makedirs(f"{ROOT}/cache", exist_ok=True)
    json.dump(data, open(out, "w"))
    from collections import Counter
    print(f"yuzu: {len(data)} entries -> {out}")
    print("rating distribution:", dict(Counter(e.get("compatibility") for e in data)))

if __name__ == "__main__":
    main()
